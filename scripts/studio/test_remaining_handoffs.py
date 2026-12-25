"""Regression checks against the 19 previously partial rows. No user footage, paid calls or live writes."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import context_vfx as cv
import creative_brief as cb
import direct
import edit_compiler as ec
import render
import video_chapters as chapters
import video_labels as labels
import video_rules as rules
import video_story
import publisher_films
import source_analysis as sa
from mobile_bundles import project_index
from phone_upload import unpack, zed_handoff
from creative_library import CreativeLibrary

def src(name='sample.mp4'):
    return dict(src=name,kind='video',seconds=6,policy=dict(subject='object',use='inspection',windows=[]))

def shot(name='sample.mp4'):
    return dict(src=name,at=0,dur=2.5,piece='footage',source_use='inspection',beat='detail')

def evidence_plan():
    s=shot()
    return dict(story=dict(beats=[dict(beat='detail',effect='evidence',
        evidence_window=dict(src=s['src'],start=0,end=1.25,use='inspection'))]),
        shots=[s],boundaries=[])

class RemainingHandoffs(unittest.TestCase):
    def test_A01_private_chapter_reference_reaches_index_without_fact_promotion(self):
        h='a'*64;raw=b'HUNT | not a sale; keep the label.'
        note=chapters.read_notes([dict(Path='20261224_100000_HUNT.txt',ID='private-id',Size=len(raw))],lambda _:raw)[0]
        hint=chapters.assign({h:dict(captured=note['t']+1)},[note],note['t']+2000)[h]
        out=project_index(dict(labels={h:dict(private=False)},chapter_hints={h:hint}),{},[h])[h]
        c=out['chapter_context']
        self.assertEqual(c['chapter'],'HUNT')
        self.assertEqual(c['note_ref']['sha256'],hashlib.sha256(raw).hexdigest())
        self.assertNotIn('private-id',str(out));self.assertNotIn('not a sale',str(out))
        self.assertEqual(out['confirmed_sales'],{})

    def test_A04_worker_receipt_unpack_and_zed_share_exact_originals_and_note(self):
        # The real worker test optionally emits its fixture; do not require live storage.
        folder=os.environ.get('STUDIO_UPLOAD_TEST_DIR')
        if not folder:self.skipTest('run worker fixture with STUDIO_UPLOAD_TEST_DIR first')
        root=Path(folder);record_path=next(root.glob('*.json'));record=json.loads(record_path.read_bytes())
        lib=CreativeLibrary.__new__(CreativeLibrary)
        lib.studio_menu=cb.menu()
        lib.memory={};lib.refs=[];lib.catalog={};lib.hashes={};lib.names={}
        lib.ledger=[];lib.offers=[];lib.costs=[];lib.voice_moments=cb.voice_references()
        with tempfile.TemporaryDirectory() as td:
            dest=Path(td)
            assets=unpack(record,record_path.stem,lambda key:(root/key.split(':')[-1]).read_bytes(),dest)
            files=[]
            for asset in assets:
                local=asset.pop('path');name='TF_'+asset['sha256']+local.suffix
                local.rename(dest/name);files.append(dict(asset,intake_name=name))
            receipt=dict(id=record_path.stem,note=record['note'],files=files)
            with patch('phone_upload.creative_library',return_value=lib):
                packet=zed_handoff(receipt,dest,[])
                self.assertEqual(packet['owner_context'],record['note'])
                self.assertEqual([r['sha256'] for r in packet['media']],[r['sha256'] for r in files])
                (dest/files[0]['intake_name']).write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError,'Selected original changed'):zed_handoff(receipt,dest,[])

    def test_A06_window_vocabulary_producer_consumer(self):
        response=dict(subject='packing',confidence='high',description='Packing the item',objects=[],
            sensitive=[1],windows=[dict(start=0,end=3,use='fulfillment')])
        result=rules.checked_label(response,3.)
        self.assertEqual([w['use'] for w in result['windows']],['fulfillment','fulfillment'])
        self.assertEqual([(w['start'],w['end']) for w in result['windows']],[(0,1),(2,3.)])
        schema=rules.label_format()['json_schema']['schema']
        self.assertIn('fulfillment',schema['properties']['windows']['items']['properties']['use']['enum'])
        response['windows'][0]['use']='sale'
        self.assertEqual(rules.checked_label(response,3.)['subject'],'unknown')

    def test_A11_reviewed_hunt_detail_not_unassociated_purchase(self):
        l=dict(subject='inspection',private=False,duration=3.,windows=[dict(start=0,end=3,use='denim_patch',evergreen=False)])
        self.assertEqual(labels.hunt_ranges(l),[])
        l.update(origin='reviewed',sequence=dict(series='The_Hunt',roles=['hunt_moment'],item_slug='test_jacket'))
        self.assertEqual(labels.hunt_ranges(l),[(0,3)])
        self.assertEqual(labels.allowed_frames(l,90,30,'The_Hunt'),[(0,90)])

    def test_B04_detector_association_needs_matching_timed_object(self):
        s=src();s['indexed_context']=dict(moments=[dict(scope='review',use='inspection',start_ms=0,end_ms=2000,tags=dict(object=['chair']))])
        self.assertTrue(cv.timed_object_match(s,'chair',.5,1))
        self.assertFalse(cv.timed_object_match(s,'bag',.5,1))
        self.assertFalse(cv.timed_object_match(s,'chair',2,3))
        s['indexed_context']['moments'][0]['tags']['object'].append('bag')
        self.assertFalse(cv.timed_object_match(s,'chair',.5,1))

    def test_B05_legacy_recognition_gap_preserves_audio(self):
        s=src();s.update(unattributed_speech_context=[dict(start_ms=0,end_ms=400)],full_audio_activity=[[1,2]])
        self.assertTrue(cv.overlapping_speech(s,1,2))
        self.assertFalse(ec.eligible(dict(at=1,dur=1),s))
        self.assertTrue(ec.eligible(dict(at=3,dur=1),s))

    def test_B06_legacy_renderer_reads_exact_approved_receipts_only(self):
        p=Path(__file__).resolve().parents[1]/'hunt_reels'/'render.py'
        spec=importlib.util.spec_from_file_location('legacy_hunt_renderer',p);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);a=root/'approval';a.mkdir();c=root/'cache';c.mkdir()
            source=root/'fixture.mov';source.write_bytes(b'not footage; byte identity fixture')
            h=hashlib.sha256(source.read_bytes()).hexdigest()
            approval=dict(version=1,sha256=h,approved_by='Jay',private=False,speaker='Jay',ranges=[dict(start_ms=0,end_ms=2000,only_speaker=True)])
            (a/(h+'.json')).write_text(json.dumps(approval))
            self.assertIsNone(module.approved_caption_groups(source,0,2,a,c))
            class LocalCache:
                def read(self,key):return json.loads((c/key).read_text()) if (c/key).is_file() else None
                def write(self,key,value):(c/key).write_text(json.dumps(value))
            sa.cached_speech(LocalCache(),source,h,'caption',approval,
                lambda:[dict(sha256=h,text='Look at this.',start_ms=100,end_ms=800)])
            groups=module.approved_caption_groups(source,0,2,a,c)
            self.assertEqual(groups,[[dict(w='Look at this.',start=.1,end=.8)]])
            self.assertIsNone(module.approved_caption_groups(source,1,1,a,c))
            source.write_bytes(b'changed')
            self.assertIsNone(module.approved_caption_groups(source,0,2,a,c))

    def test_C03_timebases_are_distinct_and_cross_renderer_rejected(self):
        import render_video as legacy
        from video_api import Hold
        with self.assertRaisesRegex(Hold,'30fps'):legacy.render(dict(fps=24),{},None,None)
        with self.assertRaisesRegex(ValueError,'30fps'):render.render(dict(timeline_fps=24),None,None)

    def test_C04_existing_profile_selection_is_compatible_and_exact(self):
        self.assertEqual(cb.brief_for('From_The_Same_Box','Proof_Cut')['profile']['name'],'Proof_Cut')
        with self.assertRaises(ValueError):cb.brief_for('The_Hunt','Proof_Cut')
        self.assertIn('Proof_Cut',cb.menu()['series']['From_The_Same_Box']['profiles'])

    def test_C05_same_source_wrong_moment_is_not_evidence(self):
        p=evidence_plan();self.assertEqual(ec.evidence_window_problems(p,[src()]),[])
        p['shots'][0]['at']=2.5
        self.assertTrue(ec.evidence_window_problems(p,[src()]))

    def test_C06_sale_ledger_scope_is_unit_and_interval_bound(self):
        s=src();s['indexed_context']=dict(confirmed_sales={'u':dict(price=20),'v':dict(price=30)},
            moments=[dict(scope='review',start_ms=0,end_ms=1000,tags=dict(unit=['u'])),
                     dict(scope='review',start_ms=3000,end_ms=4000,tags=dict(unit=['v']))])
        self.assertFalse(direct.monetary_problems('Sold $20',direct.scoped_sale_facts(s,shot())))
        self.assertTrue(direct.monetary_problems('Sold $30',direct.scoped_sale_facts(s,shot())))
        both=dict(shot(),dur=4)
        self.assertEqual(direct.scoped_sale_facts(s,both),'')

    def test_C07_conditional_or_negated_quote_is_not_verified_thread(self):
        story=dict(series='Twenty_Dollar_Come_Up',thread_evidence=[
        dict(key='verified_twenty_start',source='owner_notes',quote='sold the knife for $20'),
        dict(key='actual_hunt_sequence',source='s01',quote='walk through thrift store')])
        sources=[dict(src='a.mp4',description='walk through thrift store')]
        aliases={'s01':'a.mp4'}
        for note in ('If I sold the knife for $20, I could go hunting.','I sold the knife for $20, not really.'):
            self.assertIsNone(cb.resolve_thread(story,note,sources,aliases,'bundle',[]))

    def test_C08_sourcewide_word_matches_cannot_substitute_timed_observations(self):
        p=dict(story=dict(setup='Brass lamp',beats=[]),shots=[shot()],boundaries=[])
        s=dict(src(),description='Brass lamp',moments=[dict(start=4,end=5,description='Brass lamp')])
        self.assertTrue(cb.editorial_problems(p,[s]))
        s['moments'][0].update(start=0,end=1)
        self.assertFalse(cb.editorial_problems(p,[s]))

    def test_C12_compiler_will_not_mark_altered_evidence_hold_valid(self):
        p=evidence_plan();p['shots'][0]['speed_ramp']='hero_slowmo'
        self.assertTrue(ec.compile_plan(p,[src()])[1])
        p=evidence_plan()
        self.assertFalse(ec.compile_plan(p,[src()])[1])

    def test_D02_registered_native_nodes_are_not_fabricated_automatic_capabilities(self):
        summary=cv.capability_summary(src())
        self.assertIn('inspection',summary['automatic_candidates'])
        self.assertEqual(summary['native_recipes']['ground-pulse']['selection'],'reviewed_manual_binding_only')
        self.assertNotIn('ground-pulse',summary['automatic_candidates'])
        s=src();s['indexed_context']=dict(moments=[dict(scope='review',use='inspection',start_ms=0,end_ms=2000,tags=dict(object=['chair']))])
        sh=dict(shot(),camera='static',source_context_ref=dict(source_sha256='a'*64,
            spatial_samples=[dict(at=t,sample_index=i,frame_width=540,frame_height=960,detections=[dict(label='chair',confidence=.92,x=.4,y=.5,w=.2,h=.3)]) for i,t in enumerate((.5,1))]))
        meaning=dict(context_role='inspection',effect='emphasis')
        proposal,result=cv.proposal(sh,s,meaning)
        self.assertEqual(result['recipe'],'existing_tracked_subject_depth_focus')
        self.assertEqual(proposal['analysis']['track_points'],[[.4,.5]])
        meaning['effect']='evidence'
        self.assertIsNone(cv.proposal(sh,s,meaning)[0])

    def test_D04_hsv_reticle_is_explicitly_manual_geometry(self):
        s=dict(shot(),vfx=dict(nodes=[dict(id='reticle.target',track_sign=True)]))
        p=dict(shots=[s],story=dict(beats=[dict(beat='detail',effect='place')]))
        cv.resolve(p,[src()],apply=True)
        self.assertEqual(s['context_vfx_decision']['semantic_status'],'manual_hsv_geometry_only')
        cv.resolve(p,[src()])

    def test_D09_join_context_reaches_effect_selection(self):
        s=shot();s['source_context_ref']=dict(source_sha256='a'*64)
        p=dict(shots=[s,shot('other.mp4')],story=dict(beats=[dict(beat='detail',effect='evidence')]),
               boundaries=[dict(picture='cross_dissolve',sound='cut',why='Continue the observed inspection',picture_frames=6)])
        meaning=cv.intent(p,s,0,src())
        self.assertEqual(meaning['continuity']['outgoing']['why'],'Continue the observed inspection')
        with patch.object(cv,'text_seed',return_value=dict(frame=12,kind='verified_timed_text')):
            _,decision=cv.proposal(s,src(),meaning)
        self.assertEqual(decision['status'],'continuity_transition_priority')

    def test_D10_legacy_frame_contract_does_not_silently_become_studio(self):
        import render_video as legacy
        from video_api import Hold
        with self.assertRaises(Hold):legacy.render(dict(timeline_fps=24),{},None,None)
        with self.assertRaises(ValueError):render.render(dict(timeline_fps=24),None,None)

    def test_F04_activity_preview_requires_explicit_companion_caption(self):
        with tempfile.TemporaryDirectory() as td:
            video=Path(td)/'fixture.mp4';video.write_bytes(b'fixture')
            h=hashlib.sha256(video.read_bytes()).hexdigest()
            plan=dict(shots=[dict(piece='hook',lines=['Opening only'])])
            receipt=dict(graph=dict(story=True,series='The_Hunt',review_only=True,studio_plan=plan),
                         qa=dict(technical_checks=True),sha256=h)
            self.assertIsNone(publisher_films.stage(receipt,video,0,lambda *_:None))
            plan['story']=dict(series='The_Hunt',caption_scope='activity_only',caption='Opening. Ending.')
            info=dict(streams=[dict(codec_type='video',codec_name='h264',width=1080,height=1920)])
            writes=[]
            with patch.object(publisher_films.subprocess,'check_output',return_value=json.dumps(info).encode()):
                result=publisher_films.stage(receipt,video,0,lambda *args:writes.append(args))
            self.assertEqual(result['caption'],'Opening. Ending.')
            self.assertEqual(len(writes),1)


class TechnicalAcceptance(unittest.TestCase):
    """Synthetic sources only: moving test pattern and a tone."""
    @classmethod
    def setUpClass(cls):
        import subprocess
        cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name)
        def make(name,video,audio='sine=frequency=440:sample_rate=48000',extra=()):
            subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i',video,'-f','lavfi','-i',audio,'-t','3','-c:v','libx264',
                '-preset','ultrafast','-pix_fmt','yuv420p',*extra,'-c:a','aac',str(cls.root/name)],check=True)
        make('move.mp4','testsrc2=s=540x960:r=30','anoisesrc=c=pink:r=48000:a=0.4:s=2')
        make('gap.mp4',"testsrc2=s=540x960:r=30,geq=lum='if(between(N,30,40),16,lum(X,Y))':cb='if(between(N,30,40),128,cb(X,Y))':cr='if(between(N,30,40),128,cr(X,Y))'")
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def plan(self,name='move.mp4',**extra):
        return dict(motion='b',owner_original_audio=True,boundaries=[],shots=[dict(piece='footage',src=name,at=0,dur=2,output_frames=60,camera='static')],**extra)

    def test_final_render_is_measured_and_recorded(self):
        plan=self.plan();out=self.root/'final.mp4';render.render(plan,str(self.root),str(out))
        report=plan['technical_acceptance']
        self.assertEqual((plan['quality_profile'],report['errors']),('final',[]))
        sound=report['metrics']['audio']['delivered']
        self.assertAlmostEqual(sound['integrated_lufs'],-14,delta=1);self.assertLessEqual(sound['true_peak_dbtp'],-1)
        self.assertEqual(report['metrics']['frames'],60)
        render.accept(plan,str(self.root),str(out),__import__('effects_library').quality_profile(),dict(status='mastered'))
        for change,reason in ((dict(shots=[dict(plan['shots'][0],output_frames=75,dur=2.5)]),'frames'),):
            with self.subTest(reason=reason):
                import shutil
                copy_=self.root/'bad.mp4';shutil.copyfile(out,copy_)
                with self.assertRaisesRegex(ValueError,reason):
                    render.accept(dict(plan,**change),str(self.root),str(copy_),__import__('effects_library').quality_profile(),dict(status='mastered'))
                self.assertFalse(copy_.exists());self.assertTrue((self.root/'bad.rejected.mp4').exists())

    def test_unplanned_black_frozen_corrupt_or_untagged_output_is_rejected(self):
        import subprocess
        from effects_library import quality_profile
        from video_tools.qa import acceptance
        q=quality_profile();plan=dict(shots=[dict(piece='footage',src='move.mp4',at=0,dur=2)])
        def make(name,video,args):
            subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i',video,'-frames:v','60',*args,'-movflags','+faststart',str(self.root/name)],check=True)
            return acceptance(str(self.root/name),plan,str(self.root),q['delivery'],None,render.measure_loudness)['errors']
        good=render.encode_args(q);pattern='testsrc2=s=1080x1920:r=30,format=rgb24'
        self.assertEqual(make('ok.mp4',pattern,good),[])
        self.assertIn('colour',' '.join(make('untagged.mp4',pattern,['-c:v','libx264','-pix_fmt','yuv420p'])))
        self.assertIn('black','; '.join(make('black.mp4',pattern+",geq=r='if(between(N,20,26),0,r(X,Y))':g='if(between(N,20,26),0,g(X,Y))':b='if(between(N,20,26),0,b(X,Y))'",good)))
        self.assertIn('freeze','; '.join(make('still.mp4','color=red:s=1080x1920:r=30,format=rgb24',good)))
        data=bytearray((self.root/'ok.mp4').read_bytes());start=data.index(b'mdat')+5000
        data[start:start+len(data)//3]=bytes(len(data)//3);(self.root/'corrupt.mp4').write_bytes(data)
        self.assertIn('corrupt','; '.join(acceptance(str(self.root/'corrupt.mp4'),plan,str(self.root),q['delivery'],None,None)['errors']))

    def test_quiet_original_sound_is_reported_but_planned_music_must_arrive(self):
        from effects_library import quality_profile
        from video_tools.qa import acceptance
        plan=self.plan('gap.mp4');out=self.root/'level.mp4';render.render(plan,str(self.root),str(out))
        q=quality_profile();low=lambda *_:dict(integrated_lufs=-30.,true_peak_dbtp=-9.)
        quiet=acceptance(str(out),plan,str(self.root),q['delivery'],dict(status='gain_bounded'),low)
        self.assertEqual(quiet['errors'],[]);self.assertIn('quiet original','; '.join(quiet['warnings']))
        for p,status in ((dict(plan,music={}|dict(src='m')),'gain_bounded'),(plan,'mastered')):
            self.assertIn('loudness','; '.join(acceptance(str(out),p,str(self.root),q['delivery'],dict(status=status),low)['errors']))

    def test_black_in_the_real_footage_is_reported_not_rejected(self):
        plan=self.plan('gap.mp4');render.render(plan,str(self.root),str(self.root/'gap-out.mp4'))
        self.assertIn('black','; '.join(plan['technical_acceptance']['warnings']))

    def test_delivery_colour_matches_the_brand_palette(self):
        import subprocess
        import numpy as np
        from effects_library import quality_profile
        out=self.root/'brand.mp4'
        plan=dict(motion='b',quality_profile='preview',shots=[dict(piece='footage',dur=.5,output_frames=15)])
        render.render(plan,str(self.root),str(out))
        self.assertNotIn('technical_acceptance',plan)
        raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(out),'-frames:v','1','-vf','scale=in_color_matrix=bt709:in_range=tv:out_range=pc,format=rgb24','-f','rawvideo','-'])
        shown=np.frombuffer(raw,np.uint8).reshape(1920,1080,3)[960,540].astype(int)
        self.assertLessEqual(np.abs(shown-np.array(render.GREEN)).max(),2)

    def test_mastering_never_boosts_silence_and_bounds_gain(self):
        import numpy as np
        from effects_library import quality_profile
        q=quality_profile();out=str(self.root/'a.wav')
        self.assertEqual(render.master_audio(np.zeros((96000,2),np.float32),out,q)['status'],'no_programme_sound')
        t=np.arange(144000)/48000;tone=np.stack([np.sin(2*np.pi*440*t)]*2,axis=1).astype(np.float32)
        self.assertEqual(render.master_audio(tone*.003,out,q)['status'],'gain_bounded')
        peaky=tone*.05;peaky[::4800]=.95
        report=render.master_audio(peaky,out,q)
        self.assertLessEqual(report['after']['true_peak_dbtp'],-1.0)
        self.assertEqual(len(render.get_samples(out,0,3)),144000)

    def test_music_duck_is_smooth_and_open_before_speech(self):
        import numpy as np
        bed=np.zeros((48000*4,2),np.float32);bed[48000:96000]=.1;bed[106000:144000]=.1
        g=render.duck_curve(bed,.22,.85)
        self.assertAlmostEqual(float(g[48000]),.22,places=2)          # already down when speech starts
        self.assertLess(float(g[96000:106000].max()),.23)              # holds through a short pause
        self.assertAlmostEqual(float(g[0]),.85,places=2);self.assertGreater(float(g[-1]),.8)
        self.assertLess(float(np.abs(np.diff(g)).max()),1e-4)


if __name__=='__main__':unittest.main()
