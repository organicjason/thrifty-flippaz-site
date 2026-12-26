"""Saved-record and fixture-only checks. No footage, model or render invocation."""
import hashlib
import json
from pathlib import Path
from contextlib import chdir
import tempfile
import unittest
from unittest.mock import patch
import sys

from workspace import stage_index_context, validate_captures
from video_tools.entity_ocr import saved_word_candidates
import source_analysis as A
import edit_compiler as EC
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'story_history'))
from mobile_bundles import project_index, project_report


class ContextHandoffs(unittest.TestCase):
    def setUp(self):
        self.h='a'*64
        self.other='b'*64
        self.mapping={'source.jpg':{'sha256':self.h, 'id':'private-drive-id-00001'}}
        self.memory={'labels':{self.h:{'private':False,'description':'Chair','objects':['chair'],'thread':'inventory'},
                               self.other:{'private':True,'description':'not editorial'}},
                     'moment_index':{'by':{'source':{self.h:['moment']}},
                         'moments':{'moment':{'source':self.h,'start_ms':0,'end_ms':1000,'use':'inspection',
                             'scope':'review','tags':{'unit':['u'],'place':['Goodwill']},'evidence':'reviewed'}},
                         'retention':{self.h:{'unclassified_ms':[[1000,2000]]}}},
                     'sales':{'u':{'price':25,'shipping':5,'date':'2026-12-10'}},
                     'candidates':[{'sources':[self.h,self.other]}]}
        self.timeline={'files':{'private-drive-id-00001':{'sha256':self.h,'kind':'video','captured':1234,'basis':'creation_time','cells':['private-token']}},
                       'days':{'2026-12-10':[{'start':1234,'end':1240,'sources':[self.h]}]}}
        self.key='day-memory/'+hashlib.sha256(json.dumps(self.memory,sort_keys=True,allow_nan=False).encode()).hexdigest()+'.json'

    def test_same_projected_index_owner_and_ordinary(self):
        raw={self.key:json.dumps(self.memory).encode(),'capture-timeline.json':json.dumps(self.timeline).encode()}
        def read(cmd,remote,*args):
            if cmd=='lsjson':
                return json.dumps([dict(Path=k,Size=len(v),ModTime='2026-12-24') for k,v in raw.items()]).encode()
            return raw[remote.split('_pipeline/',1)[1]]

        report=project_report(self.memory,[self.h],timeline=self.timeline,memory_key=self.key)
        report[self.h]['id']=self.mapping['source.jpg']['id']
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            ordinary=stage_index_context(self.mapping,read=read)
            owner=stage_index_context(self.mapping,report,read)
            Path('studio-inputs.json').write_text(json.dumps(self.mapping))
            Path('studio-index-context.json').write_text(json.dumps(owner))
            self.assertEqual(validate_captures()['source.jpg']['position'],0)
            Path('studio-captures.json').write_text('[]')
            with self.assertRaises(ValueError):
                validate_captures()
            report[self.h]['id']='wrong-source'
            with self.assertRaises(ValueError):
                stage_index_context(self.mapping,report,read)
            with self.assertRaises(ValueError):
                stage_index_context({'source.jpg':dict(id='private-drive-id-00001',sha256=self.other)},read=read)
        self.assertEqual(ordinary,owner)
        row=owner['source.jpg']
        self.assertEqual(row['moments'][0]['tags']['unit'],['u'])
        self.assertEqual(row['confirmed_sales']['u']['price'],25)
        self.assertEqual(row['coverage']['unclassified_ms'],[[1000,2000]])
        self.assertEqual(row['visual_candidates'],[])
        self.assertNotIn('private-token',json.dumps(row))
        self.assertNotIn('private-drive-id',json.dumps(row))
        with self.assertRaisesRegex(ValueError,'snapshot hash'):project_index(self.memory,self.timeline,[self.h],'day-memory/'+self.other+'.json')

    def test_history_and_studio_keep_screen_only_day_and_aliases(self):
        from datetime import date
        from history import build, ROOT, read
        from capture_context import connect, records
        a, b, c, d = (ch*24 for ch in "abcd")
        def row(sha, kind, offset):
            return dict(sha256=sha, kind=kind, captured=1797611258+86400*offset, basis="exif")
        timeline = dict(files={b:row(self.other,"video",3), c:row("c"*64,"screenshot",2),
                               a:row(self.h,"photo",0), d:row(self.h,"photo",0)})
        scan = dict(media={}, indexes=[], graphs={}, plans={}, capture_timeline=timeline)
        result = build(scan, [], date(2026,12,21), read(ROOT/"config/story_bible.json"))
        mapping = {"last":dict(id=b,sha256=self.other), "first":dict(id=a,sha256=self.h)}
        rows, context = connect(records(timeline), mapping)
        self.assertEqual(rows, result["capture_records"])
        self.assertEqual([r["id"] for r in rows], [a,d,c,b])
        self.assertEqual(context["first"]["daily_records"]["2026-12-20"], {"screenshot":1})
        self.assertFalse(result["assets"])
        self.assertEqual(context["last"]["position"], 3)
        from direct import capture_sequence
        sources, pictures = capture_sequence([dict(src=k) for k in mapping], ["B","A"], context)
        self.assertEqual(pictures, ["A","B"])
        self.assertEqual([(s["src"],s["capture_order"]) for s in sources], [("first",1),("last",2)])
        self.assertNotEqual(connect([r for r in rows if r["id"]!=c], mapping)[1], context)

    def test_exact_ocr_is_candidate_not_identity(self):
        rows=[{'at':1,'words':['Adidas','untrusted text']},{'at':2,'words':['ADIDAS','secret']}]
        out=saved_word_candidates(rows)
        self.assertEqual(out,[dict(canonical='Adidas',kind='brand',at_seconds=[1,2],status='repeated_exact_candidate',provider='tesseract_saved_words')])
        self.assertNotIn('secret',json.dumps(out))

    def test_shot_context_full_window_and_stable_geometry(self):
        data={'seconds':6,'text':[{'at':1,'words':['Adidas']},{'at':5,'words':['Adidas']}],
              'subjects':[dict(at=i/2,detections=[dict(label='chair',confidence=.9,x=.7,y=.4,w=.2,h=.2)]) for i in range(12)],
              'scenes':[[0,3],[3,6]],'talk':[[2,3]],'dead':[[4,5]],'sharp':{'series':[10]*12}}
        src=dict(src='source.jpg',kind='video',digest=self.h,policy={'subject':'object','use':'inspection'},
                 indexed_context={'moments':self.memory['moment_index']['moments'].values()})
        src['indexed_context']['moments']=[dict(self.memory['moment_index']['moments']['moment'],moment_id='moment')]
        plan=dict(motion='b',story=dict(beats=[dict(beat='detail',effect='emphasis')]),shots=[dict(src='source.jpg',piece='footage',beat='detail',at=1,dur=2),dict(piece='signoff',dur=1)],
                  source_context_handoff={'binding':{'sources':{'source.jpg':{'analysis_sha256':self.other,'working_sha256':self.h}}}})
        with patch.object(A,'load_manifest',return_value={'source.jpg':data}):
            A.shot_context(plan,'unused',self.mapping,[src],apply=True)
            shot=plan['shots'][0]
            self.assertEqual(shot['source_context_ref']['ocr_sample_indices'],[0])
            self.assertEqual(shot['source_context_ref']['object_sample_indices'],[2,3,4,5])
            self.assertNotIn('focal',shot) # source-wide chair words cannot qualify unrelated samples
            self.assertEqual(plan['shots'][1]['source_context_ref']['status'],'generated_graphic_no_source')
            self.assertTrue(A.shot_context(plan,'unused',self.mapping,[src]))
            shot['source_context_ref']['ocr_sample_indices']=[]
            with self.assertRaisesRegex(ValueError,'Shot context'):A.shot_context(plan,'unused',self.mapping,[src])
        self.assertFalse(EC.eligible({'at':1,'dur':2},{'technical_analysis':{'audio_activity':[[2,3]]},'policy':{}}))

    def test_standalone_replay_checks_exact_working_bytes_without_rendering(self):
        import render
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'source.jpg';p.write_bytes(b'fixture bytes')
            working=hashlib.sha256(p.read_bytes()).hexdigest()
            bound=dict(sha256=self.h,working_sha256=working,analysis_sha256=self.other)
            shot=dict(src=p.name,source_context_ref=dict(source_sha256=self.h,working_sha256=working,analysis_sha256=self.other))
            plan=dict(shots=[shot],source_context_handoff=dict(binding=dict(sources={p.name:bound})))
            render.verify_context_inputs(plan,tmp)
            p.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'bytes changed'):render.verify_context_inputs(plan,tmp)

    def test_native_ocr_receipt_binding_has_explicit_missing_state(self):
        self.assertEqual(A.entity_projection(None,self.h,{} )['status'],'no_saved_native_ocr_receipt')
        raw={'source_sha256':{'0':self.h}}
        bound=dict(source_sha256=self.h,receipt=raw,receipt_sha256=A.checksum(A.encoded(raw)),source=0)
        with patch.object(A.entity_ocr,'enrich_telemetry',return_value={'verified_ocr_hints':[{'canonical':'Adidas','at_ms':500}]}):
            row=A.entity_projection(bound,self.h,{'seconds':4})
            self.assertEqual(row['verified_ocr_hints'][0]['at_ms'],500)
            self.assertEqual(row['receipt_sha256'],bound['receipt_sha256'])
        with self.assertRaisesRegex(ValueError,'binding changed'):A.entity_projection(bound,self.other,{'seconds':4})


class CachedSpatialReceipt(unittest.TestCase):
    def test_saved_npz_is_reused_without_decoding_and_checksum_is_verified(self):
        import external_vfx as V
        import numpy as np
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'analysis').mkdir()
            src=root/'sample.mp4';src.write_bytes(b'fixture bytes not footage')
            renderer=SimpleNamespace(__file__=str(root/'renderer.py'),shot_duration=lambda shot:shot['dur'],TONEMAP=None)
            Path(renderer.__file__).write_text('# fixture only')
            renderer.shot_frames_b=lambda *_:self.fail('Never decode or infer on a cache hit')
            base=dict(src=src.name,piece='footage',dur=1,at=0)
            spec=dict(track_points=[[.5,.5]])
            from effects_library import quality_profile
            identity=dict(quality=quality_profile()['analysis'],source=V.hash_file(src),shot=base,analysis=spec,registry=V.hash_file(V.LOCK),
                          provider=V.hash_file(V.__file__),tonemap=None,renderer=V.hash_file(renderer.__file__),
                          motion=V.hash_file(V.HERE/'motion.py'))
            key=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
            dest=root/'analysis'/(key+'.npz')
            np.savez_compressed(dest,tracks=np.ones((1,30,2),dtype=np.float32)*.5,visible=np.ones((1,30),dtype=bool))
            shot=dict(base,vfx={'analysis':spec},source_context_ref={'working_sha256':V.hash_file(src)})
            receipt={}
            with patch.object(V,'cache_root',return_value=root):
                V.prepare(shot,root,renderer,receipt)
                self.assertEqual(receipt['fields'],['tracks','visible'])
                self.assertTrue(V.validate_receipt(receipt))
                again={}
                V.prepare(shot,root,renderer,again)
                self.assertEqual(receipt,again)
                dest.write_bytes(b'corrupted')
                with self.assertRaisesRegex(ValueError,'missing or changed'):V.validate_receipt(receipt)


if __name__=='__main__':unittest.main()
