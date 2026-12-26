"""A change to one shot rebuilds one shot; anything that could change the picture misses the cache."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import render
from effects_library import quality_profile


class ShotCache(unittest.TestCase):
    def test_only_what_changed_is_rebuilt(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, dict(TF_SHOT_CACHE=str(Path(tmp)/'cache'))):
            for name, hue in (('a.mp4', 0), ('b.mp4', 90)):
                subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', f'testsrc2=s=540x960:r=30,hue=h={hue}', '-t', '1', '-pix_fmt', 'yuv420p', str(Path(tmp)/name)], check=True)
            real, built = render.render_shot_b, []
            def spy(shot, *a, **k):
                built.append(shot['src']); return real(shot, *a, **k)
            base = dict(piece='footage', src='a.mp4', at=0, dur=.4, output_frames=12, camera='static', beat='x')
            go = lambda shot, n: Path(render.cached_shot(shot, tmp, str(Path(tmp)/f'o{n}.mp4'), quality_profile())).read_bytes()
            with patch.object(render, 'render_shot_b', side_effect=spy):
                first = go(base, 1)
                self.assertEqual(go(dict(base, beat='renamed', owner_audio_mute=True), 2), first)
                self.assertEqual(built, ['a.mp4'])
                go(dict(base, at=.2), 3); go(dict(base, output_frames=15, dur=.5), 4); go(dict(base, src='b.mp4'), 5)
                self.assertEqual(len(built), 4)
                (Path(tmp)/'a.mp4').write_bytes((Path(tmp)/'b.mp4').read_bytes())
                go(base, 6)
                self.assertEqual(len(built), 5)

    def test_production_without_a_cache_folder_renders_as_before(self):
        with patch.dict(os.environ), patch.object(render, 'render_shot_b', return_value='t') as made:
            os.environ.pop('TF_SHOT_CACHE', None)
            render.cached_shot(dict(src='a.mp4'), '/nowhere', 't', {})
            made.assert_called_once()


if __name__ == '__main__':
    unittest.main()
