"""Offline, no model/Drive account. Exercise the actual rclone cache contract."""
import json
import base64
from contextlib import chdir
import io
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch,MagicMock

import source_analysis as a
from workspace import digest


class SourceAnalysis(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.media=self.root/'media'
        self.media.mkdir()
        self.name='original.jpg'
        self.path=self.media/self.name
        self.path.write_bytes(b'working still test fixture')
        self.meta=dict(id='a'*24,sha256=digest(self.path))
        self.cache_root=self.root/'private-cache'
        self.good=dict(width=100,height=120,sharp_score=123.0,text=[])

    def cache(self):
        return a.Cache(self.cache_root)

    def test_one_analysis_reused_across_processes_and_aliases(self):
        with patch.object(a,'calculate',return_value=self.good) as calculate:
            first,new,reused=a.collect(self.media,{self.name:self.meta},self.cache())
            self.assertEqual((new,reused),(1,0))
            alias='renamed.jpg'
            self.path.rename(self.media/alias)
            second,new,reused=a.collect(self.media,{alias:self.meta},self.cache())
            self.assertEqual((new,reused),(0,1))
            self.assertEqual(first[self.name],second[alias])
            self.assertEqual(calculate.call_count,1)
        self.assertEqual(len(list(self.cache_root.iterdir())),2)
        manifest=self.root/'analysis.json'
        manifest.write_text(json.dumps(second))
        self.assertEqual(a.load_manifest(manifest,{alias:self.meta})[alias],self.good)
        with self.assertRaisesRegex(ValueError,'source set mismatch'):
            a.load_manifest(manifest,{self.name:self.meta})

    def test_failed_or_interrupted_measuring_can_be_repeated_but_not_forever(self):
        ident=a.identity(self.meta,self.name);sha=self.meta['sha256']
        self.cache().write(sha+'.claim.json',dict(ident,claim_id='interrupted',terminal_if_no_result='FAILED'))
        with patch.object(a,'calculate',side_effect=RuntimeError('tool crashed')) as calc:
            with self.assertRaisesRegex(ValueError,'RuntimeError'):
                a.collect(self.media,{self.name:self.meta},self.cache())
        saved=self.cache().read(sha+'.r2.json')
        self.assertEqual((saved['state'],saved['why']),('FAILED','RuntimeError'))
        with patch.object(a,'calculate',return_value=self.good):
            records,new,reused=a.collect(self.media,{self.name:self.meta},self.cache())
        self.assertEqual((new,records[self.name]['receipt_name']),(1,sha+'.r3.json'))
        with patch.object(a,'calculate',side_effect=AssertionError('already measured')):
            self.assertEqual(a.collect(self.media,{self.name:self.meta},self.cache())[1:],(0,1))

    def test_three_failures_stop_and_say_so(self):
        with patch.object(a,'calculate',side_effect=RuntimeError('tool crashed')) as calc:
            for _ in range(3):
                with self.assertRaises(ValueError):a.collect(self.media,{self.name:self.meta},self.cache())
            with self.assertRaisesRegex(ValueError,'failed 3 times'):
                a.collect(self.media,{self.name:self.meta},self.cache())
        self.assertEqual(calc.call_count,3)

    def test_a_better_method_measures_once_more_and_keeps_the_old_receipt(self):
        sha=self.meta['sha256']
        with patch.object(a,'calculate',return_value=self.good):a.collect(self.media,{self.name:self.meta},self.cache())
        old=(self.cache_root/(sha+'.json')).read_bytes()
        with patch.object(a,'METHOD',a.METHOD+1),patch.object(a,'calculate',return_value=dict(self.good,sharp_score=9.0)) as calc:
            first=a.collect(self.media,{self.name:self.meta},self.cache())
            again=a.collect(self.media,{self.name:self.meta},self.cache())
        self.assertEqual((first[1:],again[1:],calc.call_count),((1,0),(0,1),1))
        self.assertEqual(again[0][self.name]['analysis']['sharp_score'],9.0)
        self.assertEqual((self.cache_root/(sha+'.json')).read_bytes(),old)

    def test_receipts_from_before_the_method_number_are_judged_by_content(self):
        self.assertEqual(a.method_of(dict(kind='video',analysis=dict(camera_speed=[.1],sharp=dict(light=[[1,0]])))),2)
        self.assertEqual(a.method_of(dict(kind='video',analysis=dict(sharp={}))),1)

    def test_modified_original_or_result_is_not_reanalyzed(self):
        with patch.object(a,'calculate',return_value=self.good) as calc:
            a.collect(self.media,{self.name:self.meta},self.cache())
            receipt=self.cache_root/(self.meta['sha256']+'.json')
            value=json.loads(receipt.read_bytes())
            value['analysis']['sharp_score']=42
            receipt.write_text(json.dumps(value))
            with self.assertRaisesRegex(ValueError,'receipt changed'):
                a.collect(self.media,{self.name:self.meta},self.cache())
            self.path.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'working media changed'):
                a.collect(self.media,{self.name:self.meta},self.cache())
            self.assertEqual(calc.call_count,1)

    def test_ocr_is_not_promoted_to_fact(self):
        self.good['text']=[{'at':0,'words':['unverified','text']}]
        summary=a.director_summary(self.good,'still')
        self.assertTrue(summary['ocr_candidate'])
        self.assertNotIn('unverified',json.dumps(summary))

    def test_detector_receipt_to_director_and_seal_binding(self):
        self.good['subjects']=[dict(at=0,detections=[dict(label='person',confidence=.8,x=.5,y=.5,w=.2,h=.4),
                                                       dict(label='chair',confidence=.6,x=.2,y=.2,w=.1,h=.2)])]
        with patch.object(a,'calculate',return_value=self.good) as calculate:
            records,_,_=a.collect(self.media,{self.name:self.meta},self.cache())
            manifest=self.root/'analysis.json';manifest.write_text(json.dumps(records))
            labels=self.root/'labels.json';labels.write_text(json.dumps(dict(version=1,labels={self.meta['sha256']:dict(description='A chair',objects=['chair'],moments=[])})))
            result=a.load_manifest(manifest,{self.name:self.meta})[self.name]
            summary=a.director_summary(result,'still')
            self.assertEqual([d['label'] for d in summary['object_candidates']['samples'][0]['detections']],['person','chair'])
            self.assertEqual(summary['object_candidates']['status'],'candidates_only')
            binding=a.handoff_manifest(self.media,{self.name:self.meta},manifest,labels)
            self.assertEqual(binding['sources'][self.name]['analysis_sha256'],records[self.name]['analysis_sha256'])
            handoff=dict(binding=binding,evidence=[dict(src=self.name,digest=self.meta['sha256'],kind='still',description='A chair',objects=['chair'],moments=[],technical_analysis=summary)])
            self.assertTrue(a.validate_handoff(handoff,self.media,{self.name:self.meta},manifest,labels))
            with self.assertRaisesRegex(ValueError,'omitted'):
                a.validate_handoff(dict(binding=binding,evidence=[]),self.media,{self.name:self.meta},manifest,labels)
            with self.assertRaisesRegex(ValueError,'measurement'):
                a.validate_handoff(dict(binding=binding,evidence=[dict(handoff['evidence'][0],technical_analysis={})]),self.media,{self.name:self.meta},manifest,labels)
            with self.assertRaisesRegex(ValueError,'reviewed source context'):
                a.validate_handoff(dict(binding=binding,evidence=[dict(handoff['evidence'][0],objects=[])]),self.media,{self.name:self.meta},manifest,labels)
            labels.write_text('{"changed":true}')
            self.assertNotEqual(binding,a.handoff_manifest(self.media,{self.name:self.meta},manifest,labels))
            with self.assertRaisesRegex(ValueError,'binding'):
                a.validate_handoff(handoff,self.media,{self.name:self.meta},manifest,labels)
            self.assertEqual(calculate.call_count,1)
        self.assertEqual(a.director_summary(dict(width=100,height=120,sharp_score=3,text=[]),'still')['object_candidates']['status'],'legacy_not_measured')

    def test_speech_context_and_approved_caption_scopes_reuse(self):
        h=self.meta['sha256']
        result=[dict(start_ms=0,end_ms=500,text='Hello',speaker='unverified')]
        first=MagicMock(return_value=result)
        self.assertEqual(a.cached_speech(self.cache(),self.path,h,'context',None,first),result)
        self.assertEqual(a.cached_speech(self.cache(),self.path,h,'context',None,first),result)
        first.assert_called_once()
        approved=[dict(start_ms=0,end_ms=500,text='Hello',sha256=h)]
        caption=MagicMock(return_value=approved)
        self.assertEqual(a.cached_speech(self.cache(),self.path,h,'caption',{'approved_by':'Jay'},caption),approved)
        self.assertEqual(a.cached_speech(self.cache(),self.path,h,'caption',{'approved_by':'Jay'},caption),approved)
        self.assertEqual(caption.call_count,1)

    def test_speech_reference_handoff_is_checked_without_reading_media(self):
        h=self.meta['sha256']
        segments=[dict(start_ms=0,end_ms=500,text='Hello',speaker='unverified')]
        with patch.object(a,'calculate',return_value=self.good):
            records,_,_=a.collect(self.media,{self.name:self.meta},self.cache())
        manifest=self.root/'analysis.json';manifest.write_text(json.dumps(records))
        labels=self.root/'labels.json';labels.write_text(json.dumps(dict(version=1,labels={})))
        side=self.path.with_suffix('.context-transcript.json')
        side.write_text(json.dumps(dict(sha256=h,segments=segments)))
        with chdir(self.root):
            ref=a.speech_receipt_ref(h,'context',None,segments)
            Path('studio-speech-references.json').write_text(json.dumps({self.name:dict(context=ref)}))
            binding=a.handoff_manifest(self.media,{self.name:self.meta},manifest,labels)
            self.assertEqual(binding['sources'][self.name]['context_speech_receipt'],ref)
            evidence=dict(src=self.name,digest=h,kind='still',technical_analysis=a.director_summary(self.good,'still'),
                          unattributed_speech_context=segments)
            self.assertTrue(a.validate_handoff(dict(binding=binding,evidence=[evidence]),self.media,{self.name:self.meta},manifest,labels))
            with self.assertRaisesRegex(ValueError,'speech context'):
                a.validate_handoff(dict(binding=binding,evidence=[dict(evidence,unattributed_speech_context=[])]),self.media,{self.name:self.meta},manifest,labels)
            side.write_text(json.dumps(dict(sha256=h,segments=[])))
            with self.assertRaisesRegex(ValueError,'sidecar data changed'):
                a.handoff_manifest(self.media,{self.name:self.meta},manifest,labels)

    def test_empty_timeline_and_scene_api_compatibility(self):
        failure=subprocess.CompletedProcess([],1,'','Error! Timeline is empty, nothing to do.\n')
        with patch.object(a.analyze.subprocess,'run',return_value=failure) as run:
            self.assertEqual(a.analyze.auto_ranges('never-opened.mp4','audio:0.04',False),[])
            run.assert_called_once()
        from types import SimpleNamespace
        with patch('scenedetect.detect',return_value=[(SimpleNamespace(get_seconds=lambda:0),SimpleNamespace(get_seconds=lambda:2))]):
            self.assertEqual(a.analyze.scenes('never-opened.mp4'),[[0,2]])
        with patch('scenedetect.detect',return_value=[(SimpleNamespace(seconds=0),SimpleNamespace(seconds=2))]):
            self.assertEqual(a.analyze.scenes('never-opened.mp4'),[[0,2]])



if __name__=='__main__':
    unittest.main()
