"""Offline, no model/Drive account. Exercise the actual rclone cache contract."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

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

    def test_failed_analysis_is_terminal(self):
        with patch.object(a,'calculate',side_effect=RuntimeError('provider unavailable')) as calc:
            with self.assertRaisesRegex(ValueError,'no retry'):
                a.collect(self.media,{self.name:self.meta},self.cache())
            with self.assertRaisesRegex(ValueError,'failed or identity changed'):
                a.collect(self.media,{self.name:self.meta},self.cache())
            self.assertEqual(calc.call_count,1)
        record=self.cache().read(self.meta['sha256']+'.json')
        self.assertEqual(record['state'],'FAILED')
        self.assertEqual(record['last_error'],'SOURCE_ANALYSIS_FAILED')

    def test_interrupted_claim_is_terminal(self):
        ident=a.identity(self.meta,self.name)
        self.cache().write(self.meta['sha256']+'.claim.json',
                           dict(ident,claim_id='interrupted',terminal_if_no_result='FAILED'))
        with patch.object(a,'calculate',side_effect=AssertionError('never retry')):
            with self.assertRaisesRegex(ValueError,'failed or was interrupted'):
                a.collect(self.media,{self.name:self.meta},self.cache())
        self.assertEqual(len(list(self.cache_root.iterdir())),1)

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


if __name__=='__main__':
    unittest.main()
