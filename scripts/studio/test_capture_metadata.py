"""Offline capture-clock regression tests; no Drive writes or model calls."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from video_timeline import (blocks, by_digest, capture_clock, filename_date,
                            memberships, scan_sources, video_time)
from video_memory import merge_capture_clock, memory
from video_api import Hold
from studio.workspace import attach_capture_clocks


class CaptureMetadataTest(unittest.TestCase):
    def test_clock_precedence(self):
        stamp, basis = video_time(dict(creation_time='2026-12-18T01:00:01Z',
            **{'com.apple.quicktime.creationdate':'2026-12-17T17:00:00-0800'}))
        self.assertEqual(basis, 'com.apple.quicktime.creationdate')
        self.assertEqual(stamp, 1797555600)

    def test_date_only_cache_and_renames(self):
        old = dict(sha256='hash', md5='a'*32, captured=None, basis='undated', kind='video')
        entry = dict(ID='id', Path='2026-02-18_archive.mp4', Hashes=dict(md5='a'*32))
        def miss(_):
            self.fail('Cached original must not be downloaded again')
        files = scan_sources([entry], {'id':old}, miss)
        self.assertEqual(files['id']['filename_date'], '2026-02-18')
        self.assertIsNone(files['id']['captured'])
        self.assertEqual(by_digest(files)['hash']['filename_date'], '2026-02-18')
        self.assertNotIn('filename_date', scan_sources([dict(entry,Path='renamed.mp4')],files,miss)['id'])
        for name in ('2026-02-30_invalid.mp4','2026-02-18_photo.jpg','IMG_1234.mov'):
            self.assertIsNone(filename_date(name))

    def test_date_only_never_bridges_sequence_or_conflicting_aliases(self):
        row = dict(sha256='h', captured=None, basis='undated', kind='video', filename_date='2026-02-18')
        self.assertNotIn('filename_date',by_digest({'a':row,'b':dict(row,filename_date='2026-02-19')})['h'])
        group = blocks({'a':dict(captured=1797555600),'b':row,'c':dict(captured=None)})
        self.assertEqual(group['date_only'], {'2026-02-18':['b']})
        self.assertEqual(group['undated'], ['c'])
        self.assertEqual(set(memberships(group)), {'a'})

    def test_memory_keeps_original_policy_and_date_hint(self):
        prior = dict(kind='video', use='review', private=True, ids=[])
        row = dict(captured=None, basis='undated', ids=['id'], filename_date='2026-02-18')
        merged = merge_capture_clock(prior,row)
        self.assertIsNone(merged['captured'])
        self.assertTrue(merged['private'])
        self.assertEqual(merged['ids'], ['id'])
        output = memory({'h':merged},[],{},[],[])
        self.assertEqual(output['capture_groups']['date_only'], {'2026-02-18':['h']})
        self.assertEqual(output['days']['undated'][0]['filename_date'], '2026-02-18')

    def test_verified_studio_source_receives_clock(self):
        with tempfile.TemporaryDirectory() as directory:
            media=Path(directory)
            name='2026-02-18_archive.mp4'
            sha=hashlib.sha256(b'original').hexdigest()
            (media/name).write_bytes(b'original')
            with patch('video_timeline.metadata',return_value=dict(sha256=sha,captured=None,basis='undated',kind='video')):
                data=attach_capture_clocks({name:dict(sha256=sha)},media)
                self.assertEqual(data[name]['capture_clock'],
                                 dict(captured=None,basis='undated',filename_date='2026-02-18'))
                with self.assertRaises(Hold):
                    capture_clock(media/name,'1'*64)


if __name__ == '__main__':
    unittest.main()
