"""Offline tests for B motion (issue #248). Run: python3 -m unittest discover -s scripts/studio -p 'test_motion.py'

V4 cue index (handoff, 24 fps): the stack scene starts at F120; rows F120/150/180/210,
jokes F123/153/183/213, strikes F151/181 (first two asks only). Tested relative to F120.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import motion as MO
import render as R

V4 = dict(piece='ladder', dur=5.0, kicker='EBAY / I PAID $29', header='My pricing strategy.', rows=[
    dict(label='First ask', price='$799', note="I know what I've got.", struck=True),
    dict(label='After a few cuts', price='$420', note="I'm flexible.", struck=True),
    dict(label='My offer / expired', price='$416.25', note='Firm on the quarter.'),
    dict(label='Buyer counter', price='$375', note='Keep the quarter.', gold=True)])
STACK = 120


class TestLadderCues(unittest.TestCase):
    def setUp(self):
        _, _, self.layers = R.p_ladder_b(V4)

    def starts(self, lift=None, wipe=False):
        return [STACK + l['start_f'] for l in self.layers[1:]
                if bool(l.get('wipe')) == wipe and (lift is None or l['lift'] == lift)]

    def test_rows(self):
        self.assertEqual(self.starts(MO.ROW_LIFT), [120, 150, 180, 210])

    def test_jokes(self):
        self.assertEqual(self.starts(MO.JOKE_LIFT), [123, 153, 183, 213])

    def test_strikes_only_superseded_asks(self):
        self.assertEqual(self.starts(wipe=True), [151, 181])

    def test_heading_is_there_from_frame_zero(self):
        self.assertEqual(self.layers[0]['start_f'], 0)
        self.assertEqual(MO.entrance(0, 0, 0), (1.0, 0.0))

    def test_strike_grows_then_holds(self):
        frames = list(R.shot_frames_b(V4, '/nonexistent'))
        self.assertEqual(len(frames), 120)
        y, x = R.STRIP + 110 + 98 + 3, R.X + 40          # inside the first strike
        self.assertNotEqual(tuple(frames[31 + 6][y, x]), tuple(frames[30][y, x]))
        self.assertEqual(tuple(frames[60][y, x]), tuple(frames[119][y, x]))


class TestEntrance(unittest.TestCase):
    def test_hidden_before_start_settled_after(self):
        self.assertEqual(MO.entrance(9, 10, 35)[0], 0.0)
        a, dy = MO.entrance(10 + 12, 10, 35)
        self.assertAlmostEqual(a, 1.0)
        self.assertAlmostEqual(dy, 0.0)

    def test_same_curve_as_render_cjs(self):
        # enter(): alpha = ease(u*1.65), 15 frames per unit in a 60-frame scene
        for t in (1, 3, 5, 8):
            self.assertAlmostEqual(MO.entrance(t, 0, 62)[0], MO.ease(t / 15 * 1.65), places=6)


class TestCamera(unittest.TestCase):
    def test_v4_defaults(self):
        self.assertEqual(MO.camera_params({'piece': 'tag'}), (1.12, 1.032, 0.5, 0.48))
        self.assertEqual(MO.zoom_at({'piece': 'tag'}, 0, 60), 1.12)
        self.assertAlmostEqual(MO.zoom_at({'piece': 'tag'}, 59, 60), 1.032)

    def test_plan_sets_focal_and_direction_only(self):
        z0, z1, fx, fy = MO.camera_params({'piece': 'hook', 'focal': [0.3, 0.6], 'camera': 'pull'})
        self.assertEqual((fx, fy), (0.3, 0.6))
        self.assertGreater(z0, z1)

    def test_parking_lot_pullback_is_fast(self):
        self.assertEqual(MO.zoom_at({'piece': 'gag_card'}, 24, 60), 1.0)


class TestControlUnchanged(unittest.TestCase):
    def test_a_is_default(self):
        cmd, _ = R.shot_cmd(dict(piece='hook', dur=2.5, lines=['a.']), '/tmp', '/tmp', 0)
        self.assertIn("40-40*(t-", ' '.join(cmd))   # A keeps its fade + linear 40 px rise


if __name__ == '__main__':
    unittest.main()
