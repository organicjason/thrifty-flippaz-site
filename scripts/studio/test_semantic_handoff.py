"""Cross-module semantic checks over synthetic records, never user footage/models."""
import hashlib
import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import source_analysis, render
import numpy as np
import context_vfx as cvfx
import direct, edit_compiler, ig_audio_plan, workspace
import video_chapters, video_labels, video_story
from vfx_bridge import Bridge


class SemanticHandoff(unittest.TestCase):
    def test_note_preserves_exact_private_reference_not_grouping_words(self):
        raw=b'HUNT | Not $20, I paid $8. Keep the label.'
        n=video_chapters.read_notes([dict(Path='20261224_100000_HUNT.txt',Size=len(raw),ID='private-id')],lambda _:raw)[0]
        h=video_chapters.assign({'sha':dict(captured=n['t']+1)},[n],n['t']+2000)['sha']
        self.assertEqual(h['note_ref']['sha256'],hashlib.sha256(raw).hexdigest())
        self.assertEqual(h['note_ref']['scope'],'private_grouping_hint')
        self.assertNotIn('$8',str(h))

    def test_native_ocr_to_catalog_to_context_selector(self):
        src=dict(src='fixture.mp4',kind='video',seconds=6.,has_audio=False,
                 policy=dict(subject='entry',use='arrival',item_specific=False,
                   windows=[dict(start=0,end=3,use='interior',evergreen=False)],sensitive_seconds=[]),
                 entity_ocr_context=dict(verified_ocr_hints=[dict(canonical='Example Store',kind='store',match='verified_text',at_ms=500)]))
        slots,aliases,view=direct.owner_slot_catalog([src],{'fixture.mp4':[10]*12})
        p=edit_compiler.select_context_slot(slots,view,{},source_use='interior',duration=1.25,verified_text='Example Store')
        self.assertIsNotNone(p)
        self.assertEqual((p['source_use'],p['evidence_ms']),('interior',[500]))
        self.assertIsNone(edit_compiler.select_context_slot(slots,view,{},source_use='approach',duration=1.25,verified_text='Example Store'))
        view[0]['entity_ocr_context']['verified_ocr_hints'][0]['kind']='brand'
        self.assertIsNone(edit_compiler.select_context_slot(slots,view,{},source_use='interior',duration=1.25,verified_text='Example Store'))

    def test_observed_action_not_review_role(self):
        self.assertEqual(video_labels.moment_use(dict(use='inspection',indexed_use='search')),'search')
        self.assertEqual(video_labels.VFX_USE_GROUP['interior'],'place_context')
        self.assertNotIn('search',video_labels.VFX_USE_GROUP)
        self.assertIn('rollout',video_labels.ARCHIVE_USES['browsing'])
        self.assertIn('interior',video_labels.ARCHIVE_USES['arrival'])

    def test_amount_type_never_changes(self):
        self.assertFalse(direct.monetary_problems('PAID $8','Bought it for $8.'))
        self.assertTrue(direct.monetary_problems('Sold $8','Paid $8.'))
        self.assertTrue(direct.monetary_problems('Sold $20','Listed $20.'))
        self.assertTrue(direct.monetary_problems('$20','At 20 seconds.'))
        self.assertTrue(direct.monetary_problems('Paid $14','Paid $7.'))
        self.assertFalse(direct.monetary_problems('Sold $20','Verified sale: sold $20.00'))

    def test_speech_context_non_fact_and_withheld_interval(self):
        a=video_story.context_segment('I paid $8.',100,800)
        b=video_story.context_segment('My email is example@example.test',900,1300)
        self.assertEqual(a['semantic_status'],'unverified_monetary_context_only')
        self.assertEqual(a['speaker'],'unverified')
        self.assertEqual(b['text'],'My email is [number or email]')
        said="I'm on the street outside where you enter the building, got some cool vintage in this order, gonna go look at some more stuff."
        self.assertEqual(video_story.context_segment(said,0,900)['text'],said)
        self.assertEqual(video_story.context_segment('Call 831-555-0142 now',0,900)['text'],'Call [number or email] now')
        self.assertEqual(video_story.context_segment('Levis 501 from 1967',0,900)['text'],'Levis 501 from 1967')
        self.assertTrue(cvfx.overlapping_speech({'unattributed_speech_context':[b]},.8,1.5))
        self.assertTrue(cvfx.overlapping_speech({'unattributed_speech_context':[],'full_audio_activity':[[0,2]]},0,1))

    def test_generic_audio_uses_correct_category_from_menu(self):
        p=dict(studio=dict(version=1,run='1',attempt='1',reel='f'*64),story=dict(series='The_Hunt'),
               creative_brief=dict(series={'The_Hunt':dict(content_type='the_hunt')}),shots=[dict(dur=2)])
        self.assertEqual(ig_audio_plan.plan_brief(p,'1','1')['content_type'],'the_hunt')

    def test_nested_vfx_input_and_actual_effect_not_proxy(self):
        p=dict(shots=[dict(src='one.mp4',vfx=dict(secondary=dict(src='two.mp4')))])
        self.assertEqual(workspace.names(p),['one.mp4','two.mp4'])
        b=Bridge.__new__(Bridge);b.applied_frames=set()
        frame=np.zeros((2,2,3),np.uint8)
        layer=np.zeros((2,2,4),np.uint8);layer[0,0,:3]=255
        b.visible_layer(frame,0,layer)
        self.assertFalse(b.applied_frames)
        layer[0,0,3]=255
        b.visible_layer(frame,1,layer)
        self.assertEqual(b.applied_frames,{1})

    def test_secondary_window_binds_and_replay_rejects_changed_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            media=Path(tmp)
            sources=[];bindings={};data={}
            for name in ('one.mp4','two.mp4'):
                payload=('fixture:'+name).encode();(media/name).write_bytes(payload)
                h=hashlib.sha256(payload).hexdigest()
                sources.append(dict(src=name,kind='video',digest=h,policy=dict(subject='entry',use='arrival',
                   windows=[dict(start=0,end=4,use='interior')],sensitive_seconds=[])))
                bindings[name]=dict(sha256=h,working_sha256=h,analysis_sha256='b'*64)
                data[name]=dict(seconds=4,text=[],subjects=[],scenes=[[0,4]],talk=[],dead=[],sharp=dict(series=[2]*8))
            shot=dict(src='one.mp4',piece='footage',at=0,dur=2,source_use='interior')
            second=dict(src='two.mp4',piece='footage',at=1,dur=2,source_use='interior')
            shot['vfx']=dict(secondary=second)
            plan=dict(shots=[shot],source_context_handoff=dict(binding=dict(sources=bindings)))
            with patch.object(source_analysis,'load_manifest',return_value=data):
                source_analysis.shot_context(plan,'unused',{},sources,apply=True)
                self.assertEqual(second['source_context_ref']['source_window_ms'],[1000,3000])
                self.assertTrue(source_analysis.shot_context(plan,'unused',{},sources))
                render.verify_context_inputs(plan,media)
                (media/'two.mp4').write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError,'bytes changed'):render.verify_context_inputs(plan,media)
                second['at']=3
                with self.assertRaises(ValueError):source_analysis.shot_context(plan,'unused',{},sources)

    def test_typed_request_preserves_original_note_and_series(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'request.txt'
            exact='Hunt.\nNot $20, paid $8.'
            p.write_text('series: The_Hunt\nnotes_json: '+json.dumps(exact)+'\n')
            self.assertEqual(direct.request_context(p,'Hunt. Not $20, paid $8.'),(exact,'The_Hunt'))
            with self.assertRaisesRegex(ValueError,'disagree'):
                direct.request_context(p,'Hunt. Paid $20.')
