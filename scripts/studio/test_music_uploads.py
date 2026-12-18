"""Jay's uploaded music picks reach the rotation only by exact hash. Offline: no Drive."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import music_pull as m  # noqa: E402


class FakeDrive:
    def __init__(self, files):
        self.files = files            # Drive key -> local path
        self.known = {k: {'Hashes': {'md5': hashlib.md5(p.read_bytes()).hexdigest()}} for k, p in files.items()
                      if k.count('/') == 1}
        self.puts = []

    def remote(self, key):
        return key

    def rc(self, *args):
        self.assert_candidate(args)
        return json.dumps([{'Path':k.rsplit('/',1)[-1],'Hashes':{'md5':hashlib.md5(p.read_bytes()).hexdigest()}}
                           for k,p in self.files.items() if k.startswith(m.CANDIDATES+'/')])

    @staticmethod
    def assert_candidate(args):
        assert args[:2] == ('lsjson',m.CANDIDATES)

    def fetch(self, key, dest):
        shutil.copy(self.files[key], dest)
        return dest

    def put(self, key, path):
        self.puts.append(key)
        self.known[key] = {'Hashes': {'md5': hashlib.md5(Path(path).read_bytes()).hexdigest()}}


class TestMusicUploads(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.mp3 = self.dir / 'jay-drop.mp3'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=220:duration=1',
                        '-c:a', 'libmp3lame', str(self.mp3)], check=True)
        data = self.mp3.read_bytes()
        self.config = self.dir / 'uploads.json'
        self.config.write_text(json.dumps({'tracks': [dict(number=21, title='Soul Music', artist='x', styles=['Story_Cut', 'Proof_Cut'],
            md5=hashlib.md5(data).hexdigest(), sha256=hashlib.sha256(data).hexdigest())]}))

    def run_uploads(self, drive):
        work = self.dir / 'work'
        work.mkdir(exist_ok=True)
        with patch.object(m, 'UPLOADS', self.config):
            m.uploads(drive, work)

    def test_dropped_file_is_converted_into_both_rotations_once(self):
        drive = FakeDrive({m.GOLD + '/any name.mp3': self.mp3})
        self.run_uploads(drive)
        self.assertEqual(drive.puts, [m.GOLD + '/Story_Cut__21_Soul Music.m4a', m.GOLD + '/Proof_Cut__21_Soul Music.m4a'])
        self.run_uploads(drive)  # already in rotation: no second conversion
        self.assertEqual(len(drive.puts), 2)

    def test_other_or_missing_files_are_ignored(self):
        other = self.dir / 'other.mp3'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1',
                        '-c:a', 'libmp3lame', str(other)], check=True)
        drive = FakeDrive({m.GOLD + '/other.mp3': other, m.CANDIDATES + '/x.mp3': other})
        self.run_uploads(drive)
        self.assertEqual(drive.puts, [])

    def test_approved_upload_in_candidates_is_imported_once(self):
        drive=FakeDrive({m.CANDIDATES+'/approved.mp3':self.mp3, m.CANDIDATES+'/approved 2.mp3':self.mp3})
        self.run_uploads(drive)
        self.assertEqual(len(drive.puts),2)
        self.run_uploads(drive)
        self.assertEqual(len(drive.puts),2)

    def test_shipped_config_is_valid(self):
        tracks = json.loads(m.UPLOADS.read_text())['tracks']
        names = [m.upload_name(s, t) for t in tracks for s in t['styles']]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all(s in m.SEARCHES for t in tracks for s in t['styles']))


if __name__ == '__main__':
    unittest.main()

