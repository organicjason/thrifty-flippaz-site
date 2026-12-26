import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import icloud_phone_bridge as bridge


class Album:
    def __init__(self, assets):
        self.assets = assets
        self.fetches = 0

    def list(self):
        return [{'Path': f, 'Size': len(b), 'ID': f, 'ModTime': '2026-12-15T00:00:00Z'}
                for f, b in self.assets.items()]

    def fetch(self, row, path):
        self.fetches += 1
        path.write_bytes(self.assets[row['Path']])


class Drive:
    folder = 'intake'

    def __init__(self):
        self.state = {'version': 1, 'records': {}, 'sources': {}}
        self.files = {}
        self.allocations = 0
        self.writes = 0
        self.fail_after_create = False
        self.fail_before_create = False
        self.fail_save = False

    def load(self):
        return copy.deepcopy(self.state)

    def save(self, state):
        if self.fail_save:
            raise bridge.Pending('unverified ledger')
        self.state = copy.deepcopy(state)

    def get(self, id):
        return copy.deepcopy(self.files.get(id))

    def list(self):
        return copy.deepcopy(list(self.files.values()))

    def reserve_id(self):
        self.allocations += 1
        return str(self.allocations)

    def upload(self, record, path, mime):
        if self.fail_before_create:
            raise bridge.Pending('interrupted')
        assert record['id'] in [r['id'] for r in self.state['records'].values()]
        assert record['id'] not in self.files
        self.writes += 1
        data = bridge.fingerprint(path)
        self.files[record['id']] = {'id': record['id'], 'name': record['name'],
            'parents': [self.folder], 'size': str(data['size']), 'md5Checksum': data['md5'],
            'sha256Checksum': data['sha256'], 'mimeType': mime}
        if self.fail_after_create:
            raise bridge.Pending('lost final reply')


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        self.src = Album({f'IMG_{i:04d}.MOV': bytes([i])*100 for i in range(10)})
        self.dest = Drive()

    def tearDown(self):
        self.tmp.cleanup()

    def run_sync(self, **kw):
        return bridge.sync(self.src, self.dest, self.work, **kw)

    def test_mixed_originals_and_live_pair(self):
        expected = set(".mov .mp4 .m4v .heic .heif .jpeg .jpg .png .webp .dng".split())
        self.assertEqual(set(bridge.MEDIA), expected)
        assets = {'IMG_0001' + ext.upper(): ext.encode() for ext in bridge.MEDIA}
        self.src = Album(dict(assets, other=b'ignore'))
        self.assertEqual(self.run_sync(check=True)['selected'], len(assets))
        self.assertEqual(self.run_sync()['uploaded'], len(assets))
        self.assertEqual(self.run_sync()['already_verified'], len(assets))
        self.assertEqual(self.dest.writes, len(assets))
        for row in self.dest.files.values():
            ext = Path(row['name']).suffix
            self.assertEqual(row['sha256Checksum'], bridge.hashlib.sha256(ext.encode()).hexdigest())
            self.assertEqual(row['mimeType'], bridge.MEDIA[ext])

    def test_unverified_still_alias_blocks_new_id(self):
        self.src = Album({'screen.PNG': b'original'})
        self.run_sync()
        self.dest.files['1'].pop('sha256Checksum')
        self.dest.state = Drive().state
        self.assertEqual(self.run_sync()['pending'], 1)
        self.assertEqual(self.dest.allocations, 1)

    def test_complete_then_repeat(self):
        a = self.run_sync()
        b = self.run_sync()
        self.assertEqual((a['uploaded'], b['already_verified'], self.dest.writes, self.src.fetches),
                         (10, 10, 10, 10))

    def test_crash_before_upload_reuses_id(self):
        self.dest.fail_before_create = True
        self.assertEqual(self.run_sync()['pending'], 1)
        self.assertEqual(self.dest.allocations, 1)
        self.dest.fail_before_create = False
        self.assertEqual(self.run_sync()['uploaded'], 10)
        self.assertEqual(self.dest.allocations, 10)

    def test_lost_final_reply_reuses_id(self):
        self.dest.fail_after_create = True
        self.assertEqual(self.run_sync()['pending'], 1)
        self.assertEqual(self.dest.writes, 1)
        self.dest.fail_after_create = False
        self.assertEqual(self.run_sync()['already_verified'], 1)
        self.assertEqual((self.dest.writes, self.dest.allocations), (10, 10))

    def test_save_failure_never_sends(self):
        self.dest.fail_save = True
        self.assertEqual(self.run_sync()['pending'], 1)
        self.assertEqual(self.dest.writes, 0)

    def test_existing_bytes_different_names(self):
        self.run_sync(limit=1)
        self.dest.state = {'version': 1, 'records': {}, 'sources': {}}
        self.dest.files['1']['name'] = 'already-existing.MOV'
        r = self.run_sync()
        self.assertEqual((r['already_verified'], r['uploaded'], self.dest.writes), (1, 9, 10))

    def test_selected_duplicate_content(self):
        self.src.assets['same_content.MOV'] = self.src.assets['IMG_0000.MOV']
        self.assertEqual(self.run_sync()['already_verified'], 1)
        self.assertEqual(self.dest.writes, 10)

    def test_changed_destination_fails_closed(self):
        self.run_sync(limit=1)
        self.dest.files['1']['sha256Checksum'] = 'bad'
        self.assertEqual(self.run_sync()['pending'], 1)
        self.assertEqual(self.dest.allocations, 1)

    def test_removed_verified_file_fails_closed(self):
        self.run_sync(limit=1)
        del self.dest.files['1']
        self.assertEqual(self.run_sync()['pending'], 1)
        self.assertEqual(self.dest.allocations, 1)

    def test_read_only_does_not_upload(self):
        self.assertEqual(self.run_sync(check=True)['selected'], 10)
        self.assertEqual((self.dest.writes, self.dest.allocations, self.src.fetches), (0, 0, 0))

    def test_source_length_changed(self):
        class Changed(Album):
            def fetch(self, row, path):
                path.write_bytes(b'short')
        self.src = Changed(self.src.assets)
        self.assertEqual(self.run_sync()['pending'], 1)
        self.assertEqual(self.dest.writes, 0)

    def test_preserves_screen_filename_prefix(self):
        self.assertTrue(bridge.safe_name({'Path':'ScreenRecording_123.MOV'}, 'a'*64).startswith('ScreenRecording'))

    def test_upload_status_query_after_disconnect(self):
        # Exercise actual Google upload protocol state machine, not Google.
        p = self.work/'clip.mov'
        p.write_bytes(b'0123456789')
        g = bridge.Google(None, 'intake', 'state')
        g.get = lambda _: None
        record = dict(bridge.fingerprint(p), name='clip.mov', id='id')
        answers = iter([(200, {'Location':'https://www.googleapis.com/upload/session'}, b''),
                        (503, {}, b''), (308, {'Range':'bytes=0-3'}, b''),
                        (200, {}, b'')])
        calls = []
        def request(method, url, data=None, headers=None):
            calls.append((method, data, headers))
            return next(answers)
        g.request = request
        with patch.object(bridge.time, 'sleep'):
            g.upload(record, p, 'video/quicktime')
        self.assertEqual(calls[2][2]['Content-Range'], 'bytes */10')
        self.assertEqual(calls[3][1], b'456789')
        self.assertEqual(calls[3][2]['Content-Range'], 'bytes 4-9/10')


if __name__ == '__main__':
    unittest.main()
