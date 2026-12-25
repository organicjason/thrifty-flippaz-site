"""Offline tests for B motion (issue #248). Run: python3 -m unittest discover -s scripts/studio -p 'test_motion.py'

V4 cue index (handoff, 24 fps): the stack scene starts at F120; rows F120/150/180/210,
jokes F123/153/183/213, strikes F151/181 (first two asks only). Tested relative to F120 in reference frames,
then on the 30 fps delivery clock: every cue must land at the same time, within one delivered frame.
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


def ref(start):
    """A delivered start, read back on the benchmark clock."""
    return start / MO.K


class TestLadderCues(unittest.TestCase):
    def setUp(self):
        _, _, self.layers = R.p_ladder_b(V4)

    def starts(self, lift=None, wipe=False):
        return [round(STACK + ref(l['start_f']), 6) for l in self.layers[1:]
                if bool(l.get('wipe')) == wipe and (lift is None or l['lift'] == lift)]

    def test_rows(self):
        self.assertEqual(self.starts(MO.ROW_LIFT), [120, 150, 180, 210])

    def test_jokes(self):
        # first whole frame with the joke visible: F123/153/183/213
        # and at 30 fps the first delivered frame at or after the same instant.
        firsts = [next(f for f in range(240) if MO.entrance(f, l['start_f'], l['lift'], l.get('fade_f'))[0] > 0)
                  for l in self.layers[1:] if l['lift'] == MO.JOKE_LIFT]
        for first, v4 in zip(firsts, [3, 33, 63, 93]):
            self.assertLess(abs(first / MO.FPS - v4 / MO.REF_FPS), 1 / MO.REF_FPS)

    def test_stack_fades_match_render_cjs(self):
        row = [l for l in self.layers if l.get('lift') == MO.ROW_LIFT][0]
        # rows: alpha = ease(elapsed_beats*1.6*1.65), 15 frames per beat
        for t in (1, 2, 4):
            self.assertAlmostEqual(MO.entrance(t * MO.K, 0, 35, row['fade_f'])[0], MO.ease(t / 15 * 1.6 * 1.65), places=6)

    def test_strikes_only_superseded_asks(self):
        self.assertEqual(self.starts(wipe=True), [151, 181])

    def test_heading_is_there_from_frame_zero(self):
        self.assertEqual(self.layers[0]['start_f'], 0)
        self.assertEqual(MO.entrance(0, 0, 0), (1.0, 0.0))

    def test_strike_grows_then_holds(self):
        frames = list(R.shot_frames_b(V4, '/nonexistent'))
        self.assertEqual(len(frames), 5 * MO.FPS)
        y, x = MO.LADDER_ROW0_Y + 98 + 3, R.X + 40          # inside the first strike
        self.assertNotEqual(tuple(frames[MO.F(31 + 6)][y, x]), tuple(frames[MO.F(30)][y, x]))
        self.assertEqual(tuple(frames[MO.F(60)][y, x]), tuple(frames[-1][y, x]))

    def test_settled_layout_matches_v4_master(self):
        # Codex's frame comparison: first strike top y=889 at F151+, counter band top y=1374 at F230.
        import numpy as np
        strike = [l for l in self.layers if l.get('wipe')][0]
        self.assertEqual(strike['img'].getbbox()[1], 889)
        cols = [np.asarray(l['img'])[:, 5, 3] for l in self.layers[1:] if 'img' in l]
        band = [c for c in cols if c.any()]
        self.assertEqual(len(band), 1)                     # only the gold counter row reaches the edge
        self.assertEqual(int(np.argmax(band[0] > 0)), 1374)

    def test_short_ladder_rejected(self):
        with self.assertRaises(ValueError):
            list(R.shot_frames_b(dict(V4, dur=1.25), '/nonexistent'))
        self.assertLessEqual(MO.ladder_min_frames(4), 5 * MO.FPS)   # the V4 fixture (5 s) still fits


class TestSourceErrors(unittest.TestCase):
    def test_missing_source_fails(self):
        with self.assertRaises(FileNotFoundError):
            next(R.shot_frames_b(dict(piece='hook', dur=1.25, src='missing.mp4', lines=['a.']), '/nonexistent'))

    def test_undecodable_video_fails(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'bad.mp4'), 'wb') as fh:
                fh.write(b'not a video at all' * 100)
            with self.assertRaises(RuntimeError):
                next(R.shot_frames_b(dict(piece='hook', dur=1.25, src='bad.mp4', lines=['a.']), d))


class TestEntrance(unittest.TestCase):
    def test_hidden_before_start_settled_after(self):
        self.assertEqual(MO.entrance(9, 10, 35)[0], 0.0)
        a, dy = MO.entrance(10 + MO.F(12), 10, 35)
        self.assertAlmostEqual(a, 1.0)
        self.assertAlmostEqual(dy, 0.0)

    def test_same_curve_as_render_cjs(self):
        # enter(): alpha = ease(u*1.65), 15 frames per unit in a 60-frame scene
        for t in (1, 3, 5, 8):
            self.assertAlmostEqual(MO.entrance(t * MO.K, 0, 62)[0], MO.ease(t / 15 * 1.65), places=6)


class TestDeliveryClock(unittest.TestCase):
    def test_whole_frames_never_leave_the_window(self):
        for seconds in (1.25, 2.5, 3.75, 5.0, 6.25, 0.2, 7.3):
            n = MO.to_frames(seconds)
            self.assertLessEqual(n / MO.FPS, seconds + 1e-6)
            self.assertLess(seconds - n / MO.FPS, 1 / MO.FPS)
        self.assertEqual([MO.to_frames(n / MO.FPS) for n in range(1, 900)], list(range(1, 900)))

    def test_one_clock_everywhere(self):
        import context_vfx, edit_compiler, external_vfx, footage_sufficiency, haul
        from effects_library import quality_profile
        clocks = [m.FPS for m in (R, context_vfx, edit_compiler, external_vfx, footage_sufficiency, haul)]
        self.assertEqual(set(clocks + [quality_profile()['delivery']['fps']]), {30})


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
        self.assertEqual(MO.zoom_at({'piece': 'gag_card'}, MO.F(25), MO.F(60)), 1.0)


class TestControlUnchanged(unittest.TestCase):
    def test_a_is_default(self):
        cmd, _ = R.shot_cmd(dict(piece='hook', dur=2.5, lines=['a.']), '/tmp', '/tmp', 0)
        self.assertIn("40-40*(t-", ' '.join(cmd))   # A keeps its fade + linear 40 px rise


if __name__ == '__main__':
    unittest.main()


class TestProofPieceTimings(unittest.TestCase):
    """V4 offsets from each shot's own start (handoff cue index): hook F12, sale F246 (=240+6),
    stat row 2 F330 (=300+30), gold line F397 (=390+7), last lines F407 (=390+17), sticker F436 (=390+45)."""

    def first_visible(self, layer):
        for f in range(0, 120):
            if MO.entrance(f, layer['start_f'], layer.get('lift', 0))[0] > 0:
                return f
        return None

    def test_hook_line2_at_12(self):
        _, _, L = R.p_hook_b(dict(piece='hook', lines=['This $29 coat', 'is a problem.'], kicker='Goodwill / Nov 5'))
        self.assertEqual([self.first_visible(l) for l in L], [0, 15])   # 0.50 s, as in V4

    def test_sale_line_at_6(self):
        _, _, L = R.p_reveal_b(dict(piece='reveal', lines=['Eight days later.', '$375. Sold.'], kicker='Nov 13 / eBay'))
        self.assertEqual([self.first_visible(l) for l in L], [0, 7])    # V4 0.25 s

    def test_stat_second_row_at_30_and_bars_grow(self):
        _, _, L = R.p_stat_b(dict(piece='stat', kicker='Nov 2026', rows=[
            dict(label='All month', value='$349.91', frac=0.93), dict(label='One coat', value='$375', frac=1, gold=True)]))
        rows = [l for l in L if l.get('lift') == MO.TEXT_LIFT and not l.get('wipe')]
        bars = [l for l in L if l.get('wipe')]
        self.assertEqual(ref(rows[0]['start_f']), 30)
        self.assertEqual([ref(b['start_f']) for b in bars], [0, 30])

    def test_sticker_lines_and_pop(self):
        _, _, L = R.p_sticker_b(dict(piece='sticker', lines=['This did', 'absolutely nothing', 'to discourage my shopping habits.'],
                                     tag='Anyway, back to Goodwill.'))
        text = [l for l in L if 'img' in l]
        self.assertEqual([self.first_visible(l) for l in text], [0, 8, 22])   # V4 0.29 s and 0.71 s
        tag = [l for l in L if 'tag' in l][0]
        self.assertEqual(ref(tag['start_f']), 45)
        self.assertAlmostEqual(MO.pop(0), 0.0)
        self.assertGreater(max(MO.pop(i / 10) for i in range(11)), 1.0)   # overshoots
        self.assertAlmostEqual(MO.pop(1), 1.0)


class TestDirectorGuards(unittest.TestCase):
    def test_short_ladder_is_a_plan_problem_not_a_crash(self):
        import direct
        short = dict(V4, dur=1.25)
        probs = direct.validate(dict(shots=[short]), [], '', {})
        self.assertTrue(any('ladder with 4 rows needs dur' in p for p in probs))
        ok = direct.validate(dict(shots=[dict(V4)]), [], '', {})
        self.assertFalse(any('ladder' in p for p in ok))


class TestMotionAuthority(unittest.TestCase):
    """Codex regressions on b2d8fd1: the request alone decides motion, for every render and the saved plan."""

    def run_director(self, motion, proposed, *, owner=False, deferred=False):
        import json, tempfile
        from contextlib import chdir
        from pathlib import Path
        from unittest import mock
        import direct
        from video_api import Hold
        shots = [dict(piece='hook', dur=2.5, lines=['a.'])]
        sources = [dict(kind='video', src=f'clip{i}.mov', digest=str(i)*64, seconds=4,
                        capture_order=i,has_audio=False,moments=[],
                        policy=dict(subject='object',use='inspection',item_specific=False,
                                    windows=[dict(start=0,end=4,use='inspection',evergreen=False)],
                                    sensitive_seconds=[])) for i in (1, 2)]
        seen = []
        rendered = b'mocked-render-output'
        def fake_render(plan, media, destination):
            seen.append(plan.get('motion', 'a'))
            Path(destination).write_bytes(rendered)
        with tempfile.TemporaryDirectory() as out, chdir(out), \
                mock.patch.dict(os.environ, {'TF_OWNER_BUNDLE': 'test' if owner else '',
                                             'TF_OWNER_CONTEXT': str(Path(out, 'context.json')),
                                             'TF_DRAFT_PLAN': ''}), \
                mock.patch.object(direct, 'survey', return_value=(sources, [], [], {})), \
                mock.patch.object(direct, 'studio_labels', return_value={}), \
                mock.patch.object(direct, 'direct_owner_episode' if owner else 'plan_until_valid', return_value=dict(shots=shots, story=dict(series='The_Hunt',profile='Story_Cut'), **proposed)) as plan, \
                mock.patch('workspace.stage_owner_music', return_value=None), \
                mock.patch.object(direct, 'shot_ends', return_value='sheet.jpg'), \
                mock.patch.object(direct, 'img_part', return_value={}), \
                mock.patch.object(direct, 'ai', return_value=dict(score=5, revisions=['x'])) as review, \
                mock.patch.object(direct.render, 'render', side_effect=fake_render):
            Path('studio-inputs.json').write_text(json.dumps({s['src']: {} for s in sources}))
            Path('context.json').write_text(json.dumps({s['digest']: {} for s in sources}))
            if deferred:
                review.side_effect = Hold('deferred: openai budget')
            direct.main('media', out, 'notes', motion)
            saved = json.loads(Path(out, 'plan.json').read_text()).get('motion', 'a')
            receipt = json.loads(Path(out, 'review.json').read_text())
            self.assertEqual(receipt['status'], 'awaiting_owner_review')
            self.assertEqual(receipt['reviews'], [])
            import hashlib
            self.assertEqual(receipt['benchmark']['status'],'awaiting_independent_voice_review')
            self.assertIsNone(receipt['benchmark']['score'])
            self.assertEqual(receipt['benchmark']['rendered_sha256'],hashlib.sha256(rendered).hexdigest())
            sealed=json.loads(Path(out,'plan.json').read_text())
            self.assertEqual(receipt['benchmark']['voice_brief_sha256'],sealed['creative_brief_sha256'])
            self.assertTrue(sealed['creative_brief'])
            self.assertEqual(json.loads(Path(out,'plan.json').read_text())['benchmark_review'],receipt['benchmark'])
            self.assertEqual(plan.call_count, 1)
            review.assert_not_called()
        return seen, saved

    def test_b_request_gives_b_everywhere(self):
        self.assertEqual(self.run_director('b', {}), (['b'], 'b'))

    def test_a_or_empty_request_overrides_model_b(self):
        for motion in ('a', ''):
            self.assertEqual(self.run_director(motion, dict(motion='b')), (['a'], 'a'))

    def test_default_without_proposal_is_a(self):
        self.assertEqual(self.run_director('', {}), (['a'], 'a'))

    def test_owner_bundle_does_not_invoke_paid_advisory_review(self):
        self.assertEqual(self.run_director('b', {}, owner=True), (['b'], 'b'))

    def test_render_without_advisory_preserves_first_valid_plan(self):
        self.assertEqual(self.run_director('b', {}, deferred=True), (['b'], 'b'))


def recorded(plan, media):
    import hashlib
    from pathlib import Path
    sha = hashlib.sha256(Path(media, 'still.jpg').read_bytes()).hexdigest()
    return dict(plan, studio=dict(version=1, sources={'still.jpg': dict(id='s' * 25, sha256=sha)}))


class TestOfflineCompare(unittest.TestCase):
    def test_same_plan_renders_a_and_b(self):
        import json, tempfile
        from pathlib import Path
        from PIL import Image
        import workspace
        with tempfile.TemporaryDirectory() as d:
            media, out = Path(d, 'media'), Path(d, 'out')
            media.mkdir()
            Image.new('RGB', (540, 960), (90, 70, 50)).save(media / 'still.jpg')
            plan = dict(motion='b', shots=[dict(piece='hook', src='still.jpg', dur=1.25, lines=['A coat.', 'Fur.']),
                                           dict(V4, src='still.jpg')])
            plan = recorded(plan, media)
            res = workspace.compare(plan, out, media)
            self.assertEqual(set(res), {'a', 'b'})
            self.assertTrue(all('sha256' in r for r in res.values()), res)
            self.assertNotEqual(res['a']['sha256'], res['b']['sha256'])
            self.assertTrue(Path(out, 'compare.json').exists())
            with self.assertRaises(ValueError):            # never reuse a directory with old A/B files
                workspace.compare(plan, out, media)

    def cli(self, plan, d):
        import json, subprocess, sys
        from pathlib import Path
        from PIL import Image
        media, out = Path(d, 'media'), Path(d, 'out')
        media.mkdir()
        Image.new('RGB', (540, 960), (90, 70, 50)).save(media / 'still.jpg')
        Path(d, 'p.json').write_text(json.dumps(recorded(plan, media)))
        script = Path(__file__).with_name('workspace.py')
        r = subprocess.run([sys.executable, str(script), 'compare', str(Path(d, 'p.json')), str(out), '--media', str(media)],
                           capture_output=True, text=True)
        return r, out

    def test_cli_short_ladder_fails_without_a_pair(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            r, out = self.cli(dict(shots=[dict(V4, src='still.jpg', dur=1.25)]), d)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('"b": "failed: ladder with"', r.stdout)      # fixed reason code only
            self.assertNotIn('needs at least', r.stdout + r.stderr)   # error text stays private
            self.assertFalse(Path(out, 'B.mp4').exists())
            self.assertIn('needs at least', Path(out, 'compare.json').read_text())

    def test_cli_keeps_source_names_out_of_public_output(self):
        import hashlib, json, subprocess, sys, tempfile
        from pathlib import Path
        sentinel = 'SENTINEL_private_clip_name.MOV'
        with tempfile.TemporaryDirectory() as d:
            media, out = Path(d, 'media'), Path(d, 'out')
            media.mkdir()
            bad = media / sentinel
            bad.write_bytes(b'not a movie' * 50)
            sha = hashlib.sha256(bad.read_bytes()).hexdigest()
            plan = dict(studio=dict(version=1, sources={sentinel: dict(id='x' * 25, sha256=sha)}),
                        shots=[dict(piece='hook', src=sentinel, dur=1.25, lines=['a.'])])
            Path(d, 'p.json').write_text(json.dumps(plan))
            r = subprocess.run([sys.executable, str(Path(__file__).with_name('workspace.py')), 'compare',
                                str(Path(d, 'p.json')), str(out), '--media', str(media)], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn('SENTINEL', r.stdout)
            self.assertNotIn('SENTINEL', r.stderr)
            self.assertIn('SENTINEL', Path(out, 'compare.json').read_text())   # kept privately

    def test_legacy_plan_is_refused_with_a_public_reason(self):
        import json, subprocess, sys, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'p.json').write_text(json.dumps(dict(shots=[dict(piece='hook', src='SENTINEL.MOV', dur=1.25, lines=['a.'])])))
            r = subprocess.run([sys.executable, str(Path(__file__).with_name('workspace.py')), 'compare',
                                str(Path(d, 'p.json')), str(Path(d, 'out')), '--media', str(Path(d, 'media'))],
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('Legacy plan without a source record', r.stderr)
            self.assertNotIn('SENTINEL', r.stdout + r.stderr)

    def test_public_reason_never_echoes_names(self):
        import workspace
        self.assertEqual(workspace.public_reason('ValueError: Drive source changed: IMG_6515.MOV'), 'Drive source changed')
        self.assertEqual(workspace.public_reason('CalledProcessError: rclone failed on IMG_1.MOV'),
                         'other (see private compare.json)')

    def test_cli_valid_replay_makes_two_files(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            r, out = self.cli(dict(shots=[dict(piece='hook', src='still.jpg', dur=1.25, lines=['A coat.', 'Fur.'])]), d)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(Path(out, 'A.mp4').stat().st_size and Path(out, 'B.mp4').stat().st_size)

