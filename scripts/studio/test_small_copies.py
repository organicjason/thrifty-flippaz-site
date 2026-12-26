"""Small private copies: exact moments, small files, only library originals. Offline."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

sys.path.insert(0, str(Path(__file__).parent))
import small_copies as C

A, B = 'A'*28, 'B'*28


class TestSmallCopies(unittest.TestCase):
    def test_only_library_moments_are_copied_and_the_last_run_is_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/'big.mov'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=1080x1920:r=30', '-f', 'lavfi', '-i', 'sine=440',
                            '-t', '3', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', str(src)], check=True)
            request = Path(tmp)/'r.json'; request.write_text(json.dumps(dict(copies={A: [[0, 1], [1.5, 1]], B: [[0, 1]]})))
            kept, real = {}, subprocess.run

            def run(args, **kw):
                if args[0] != 'rclone':
                    return real(args, **kw)
                self.assertEqual((args[1], args[3]), ('sync', C.FOLDER))
                for p in Path(args[2]).iterdir():
                    kept[p.name] = float(real(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(p)], capture_output=True, text=True).stdout)
            said = io.StringIO()
            with patch.object(C, 'library', return_value={A}), patch.object(C.subprocess, 'run', side_effect=run), \
                 patch.object(C.workspace, 'fetch', side_effect=lambda _, d: Path(shutil.copy(src, d))), contextlib.redirect_stdout(said):
                C.run(request)
        self.assertEqual(sorted(kept), ['A'*12+'-000000.mp4', 'A'*12+'-001500.mp4'])
        self.assertTrue(all(abs(v-1) < .1 for v in kept.values()), kept)
        self.assertEqual(said.getvalue().strip(), 'COMPLETED small copies: 2 saved, 1 not in the library')

    def test_the_library_is_camera_clips_only(self):
        rows = [dict(Path='IMG_1.MOV', ID=A), dict(Path='ScreenRecording_12-23-2026 1.mp4', ID=B), dict(Path='x.png', ID='C'*28)]
        out = lambda args, **kw: subprocess.CompletedProcess(args, 0, json.dumps(rows if args[1] == 'lsjson' else dict(folder='f')).encode())
        with patch.object(C.subprocess, 'run', side_effect=out), patch('video_source.intake_remote', return_value='tf,root_folder_id=f:'):
            self.assertEqual(C.library(), {A})

    def test_it_runs_on_its_own_like_the_job_does(self):
        # The job starts this file directly, without the test runner's import paths.
        code = "import runpy,sys; m=runpy.run_path(sys.argv[1]); import video_source, video_timeline, render"
        done = subprocess.run([sys.executable, '-c', code, str(Path(C.__file__).resolve())], capture_output=True, text=True, cwd='/')
        self.assertEqual(done.returncode, 0, done.stderr[-400:])

    def test_long_or_malformed_requests_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            for bad in ({A: [[0, 30]]}, {'x': [[0, 1]]}, {A: []}, {A: [[0, 1]]*25}):
                p = Path(tmp)/'r.json'; p.write_text(json.dumps(dict(copies=bad)))
                with self.assertRaises(ValueError):
                    C.read_request(p)

    def test_the_job_stays_owner_only_and_cannot_direct_render_or_publish(self):
        raw = yaml.load((Path(__file__).resolve().parents[2]/'.github/workflows/studio-measure.yml').read_text(), Loader=yaml.BaseLoader)
        job = raw['jobs']['copies']; text = json.dumps(job)
        self.assertIn('github.actor == github.repository_owner', job['if'])
        self.assertNotRegex(text, r'OPENAI|CHATGBTAPI|direct\.py|METATOKEN|04_READY_TO_POST')
        self.assertEqual(raw['jobs']['measure']['needs'], 'copies')


if __name__ == '__main__':
    unittest.main()
