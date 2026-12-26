"""Jay, 2026-12-25: condense the journey, don't cut it out. Changed evidence must change the edit."""
import unittest

import edit_compiler as EC
import test_assemble as A
from motion import FPS, MIN_FOOTAGE_F


def walk(speed=.9, **k):
    return A.original(1, seconds=30, speed=[speed]*60, talk=[], **k)


def shot(at, dur, src='c1.mov', **k):
    return dict(piece='footage', src=src, at=at, dur=dur, output_frames=round(dur*FPS), beat='e01', **k)


def plan(*shots):
    return dict(motion='b', frame_authored=True, owner_original_audio=True, shots=list(shots), story=dict(beats=[]),
                boundaries=[dict(picture='cut', sound='cut', frames=0, why='') for _ in shots[1:]])


def build(p, *sources):
    out, problems = EC.compile_plan(p, list(sources))
    assert not problems, problems
    return out


class Travel(unittest.TestCase):
    def test_the_walk_between_two_moments_is_squeezed_not_dropped(self):
        out = build(plan(shot(0, 3), shot(20, 3)), walk())
        self.assertEqual([bool(s.get('travel')) for s in out['shots']], [False, True, False])
        a, t, b = out['shots']
        self.assertEqual((t['at'], round(t['at']+t['source_dur'], 3)), (3, 20))     # everything he walked through
        self.assertLess(t['dur'], 2.3); self.assertGreater(t['source_dur']/t['dur'], 3)
        self.assertTrue(t['owner_audio_mute'])
        self.assertEqual((a['dur'], b['dur']), (3, 3))                              # the moments stay at full speed
        self.assertEqual(len(out['boundaries']), 2)
        self.assertGreaterEqual(t['output_frames'], MIN_FOOTAGE_F)

    def test_it_lands_at_real_speed_so_the_hit_plays_clean(self):
        land, launch = EC.ramp_positions(48, 1100, 'land'), EC.ramp_positions(48, 1100, 'launch')
        steps = [b-a for a, b in zip(land, land[1:])]
        self.assertEqual((round(land[0]), round(land[-1]), round(launch[0]), round(launch[-1])), (0, 1099, 0, 1099))
        self.assertTrue(all(a > b for a, b in zip(steps, steps[1:])))
        self.assertLess(steps[-1], 1.2); self.assertGreater(steps[0], 40)
        self.assertLess(launch[1]-launch[0], 1.2)

    def test_a_camera_that_stood_still_has_no_journey_to_show(self):
        self.assertEqual(len(build(plan(shot(0, 3), shot(20, 3)), walk(.01))['shots']), 2)

    def test_two_clips_or_a_short_gap_or_reversed_order_add_nothing(self):
        other = A.original(2, seconds=30, speed=[.9]*60, talk=[])
        self.assertEqual(len(build(plan(shot(0, 3), shot(20, 3, 'c2.mov')), walk(), other)['shots']), 2)
        self.assertEqual(len(build(plan(shot(0, 3), shot(4, 3)), walk())['shots']), 2)
        self.assertEqual(len(build(plan(shot(20, 3), shot(0, 3)), walk())['shots']), 2)

    def test_held_back_seconds_are_never_shown_at_any_speed(self):
        src = walk(); src['policy'] = dict(src['policy'], sensitive_seconds=[10])
        self.assertEqual(len(build(plan(shot(0, 3), shot(20, 3)), src)['shots']), 2)

    def test_footage_already_used_is_not_repeated(self):
        out = build(plan(shot(0, 3), shot(20, 3), shot(8, 3)), walk())
        self.assertFalse(any(s.get('travel') for s in out['shots']))

    def test_travel_never_outweighs_the_moments(self):
        out = build(plan(shot(0, 1), shot(7, 1), shot(14, 1), shot(21, 1), shot(28, 1)), walk())
        extra = sum(s['output_frames'] for s in out['shots'] if s.get('travel'))
        self.assertTrue(0 < extra <= EC.TRAVEL_SHARE*5*FPS)

    def test_audit_rows_stay_with_their_shots(self):
        p = plan(shot(0, 3), shot(20, 3)); p['editorial_decisions'] = dict(shots=[dict(shot=0, matched=True, selected=[]), dict(shot=1, matched=True, selected=[])])
        rows = build(p, walk())['editorial_decisions']['shots']
        self.assertEqual([(r['shot'], r['resolved_at']) for r in rows], [(0, 0), (1, 3), (2, 20)])


if __name__ == '__main__':
    unittest.main()
