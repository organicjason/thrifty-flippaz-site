"""Jay, 2026-12-25: the same song over and over gets annoying. Offline."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
import workspace

SONGS = [dict(title=c, sha256=c*64) for c in 'abcd']


class TestRotation(unittest.TestCase):
    def test_every_song_plays_before_one_repeats_and_never_back_to_back(self):
        used, heard = [], []
        for i in range(40):
            bundle = f'{i*7919:064x}'
            t = workspace.next_track(SONGS, used, bundle)
            heard.append(t['title']); used.insert(0, (bundle, t['sha256']))
        for i in range(0, 40, 4):
            self.assertEqual(set(heard[i:i+4]), set('abcd'))
        self.assertTrue(all(x != y for x, y in zip(heard, heard[1:])))

    def test_a_revision_keeps_its_song(self):
        used = [('2'*64, 'b'*64), ('1'*64, 'a'*64)]
        self.assertEqual(workspace.next_track(SONGS, used, '1'*64)['title'], 'a')

    def test_history_is_read_newest_first_and_failure_is_not_fatal(self):
        files = {'studio-bundle-'+'1'*64+'.json': ('2026-12-01', 'a'), 'studio-bundle-'+'2'*64+'-review-3.json': ('2026-12-02', 'b'),
                 'other.json': ('2026-12-03', 'c')}

        def out(args, **kwargs):
            if args[1] == 'lsjson':
                return json.dumps([dict(Name=n, ModTime=v[0]) for n, v in files.items()])
            return json.dumps(dict(music=dict(sha256=files[args[2].rsplit('/', 1)[-1]][1]*64)))
        with patch.object(workspace.subprocess, 'check_output', side_effect=out):
            self.assertEqual(workspace.music_history('9'*64), [('2'*64, 'b'*64), ('1'*64, 'a'*64)])
        with patch.object(workspace.subprocess, 'check_output', side_effect=OSError):
            self.assertEqual(workspace.music_history('9'*64), [])


if __name__ == '__main__':
    unittest.main()
