"""Permanent Studio rule (AGENTS.md section 14): change the evidence and the module must change what it does.

A field that arrives, or a render that finishes, proves nothing. Each case here runs a module's real decision
code twice on the same clip with one measurement changed. RESPONDS is the contract: anything offered to the
Director or attached to a shot needs a behavior named here, or a plain reason in NOT_ACTED_ON.
"""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import context_vfx as V
import direct
import edit_compiler as EC
import evidence
import evidence_report
import source_access
import source_analysis
import spatial_context
import suitability
import surface_material
import video_labels as L
from motion import F, FPS, zoom_at
from video_tools import analyze

SHA = 'a'*64
PORTRAIT = dict(streams=[dict(codec_type='video', width=1080, height=1920, sample_aspect_ratio='1:1')])

# field -> the behavior tests that prove something downstream acts on it
RESPONDS = dict(
    evidence_moments=['test_frame_selection_favors_the_handled_object', 'test_framing_follows_the_held_object', 'test_highlight_needs_the_hand_on_that_object'],
    object_views=['test_frame_selection_favors_the_whole_jacket'],
    camera_motion=['test_camera_settling_on_a_find_changes_the_push'],
    readable_prices=['test_readable_price_becomes_eligible_for_emphasis'],
    audio_activity=['test_speech_silences_effects_room_tone_and_retiming'],
    ocr_candidate_seconds=['test_frame_selection_favors_readable_text'],
    inactive_ranges=['test_dead_time_ranks_below_the_same_view_with_something_happening'],
    light=['test_a_tag_needs_light_and_a_dark_street_is_still_footage'],
    suitability=['test_blur_is_judged_per_piece_and_never_hides_footage'],
    evidence_events=['test_editing_offers_the_whole_event', 'test_motion_leans_in_on_a_point_and_not_on_a_plain_hold', 'test_effects_know_an_arrival_from_an_unremarkable_view'],
)
NOT_ACTED_ON = dict(
    stream_metadata='frame geometry guard, covered by test_context_vfx',
    visual_context='tracks, planes and dense masks, covered by test_spatial_context and test_context_vfx',
    scene_ranges='hard cuts bound every evidence run, covered by test_source_access',
    named_text_candidates='Director reads it; only verified native text drives an effect',
    object_candidates='Director reads it; modules use the per-shot samples',
    open_questions='recorded for review; nothing answers or acts on them yet',
)


def box(label, x=.5, y=.5, w=.3, h=.3, confidence=.9):
    return dict(label=label, confidence=confidence, x=x, y=y, w=w, h=h)


def clip(seconds=10, boxes=lambda t: [], hands=lambda t: None, sharp=None, **extra):
    """A saved source receipt. `boxes` and `hands` describe what is on screen at time t."""
    n = seconds*2
    subjects = [dict(at=i/2, detections=boxes(i/2), frame_width=540, frame_height=960) for i in range(n)]
    samples = []
    for i in range(n):
        where = hands(i/2)
        ms = round(round(i*7.5)*1000/15)
        samples.append(dict(frame=round(i*7.5), at_ms=ms, pose=[], hands=[dict(side='right', confidence=.9, points=[list(where)]*21)] if where else []))
    data = dict(seconds=float(seconds), has_audio=True, scenes=[[0., float(seconds)]], talk=[], dead=[], text=[], sharp=dict(series=sharp or [100.]*n),
                sensitive_text=dict(status='measured', seconds=[], possible=[]), subjects=subjects, stream_metadata=dict(PORTRAIT),
                perception=dict(landmarks=dict(status='measured_candidates', samples=samples), dense=dict(status='not_enabled', samples=[]),
                                surface_status='no_qualified_patch', surface_regions=[], world=dict(status='not_configured', samples=[])))
    data.update(extra)
    return data


def source(data, speech=()):
    row = L.open_to_measurement({})
    policy = source_access.open_policy(direct.source_policy(row, 'video'), row, data)
    return dict(src='a.mov', digest=SHA, kind='video', seconds=data['seconds'], policy=policy, has_audio=True, capture_order=1, moments=[], description='',
                unattributed_speech_context=[dict(start_ms=a, end_ms=b, text='x') for a, b in speech], full_audio_activity=data['talk'],
                technical_analysis=source_analysis.director_summary(data, 'video'))


def slots(data, **k):
    src = source(data, **k)
    return list(direct.owner_slot_catalog([src], {'a.mov': data['sharp']['series']})[0].values())


def seconds_covered(rows, a, b):
    return sum(max(0, min(b, s['at']+s['dur'])-max(a, s['at'])) for s in rows)/sum(s['dur'] for s in rows)


def effect(data, at=0, dur=5, intent='emphasis', speech=()):
    src = source(data, speech=speech)
    shot = dict(src='a.mov', piece='footage', at=at, dur=dur, beat='x', camera='static', source_use='review')
    rows = [dict(r, sample_index=i) for i, r in enumerate(data['subjects']) if at <= r['at'] < at+dur]
    shot['source_context_ref'] = dict(source_sha256=SHA, spatial_samples=rows, stream_metadata=data['stream_metadata'], native_ocr_hints=[],
                                      visual_context=spatial_context.context(data, round(at*1000), round((at+dur)*1000), src=src))
    plan = dict(shots=[shot], story=dict(beats=[dict(beat='x', effect=intent)]))
    return V.proposal(shot, src, V.intent(plan, shot, 0, src))


def sway(t):
    k = round(t*2) % 8
    return .32+.08*min(k, 8-k)


HELD = dict(boxes=lambda t: [box('jacket', x=sway(t))], hands=lambda t: (sway(t), .5))


class ChangedEvidenceChangesBehavior(unittest.TestCase):
    def test_frame_selection_favors_the_whole_jacket(self):
        def seen(t0):  # cut off by the frame edge, then wholly in view for two and a half seconds
            return clip(boxes=lambda t: [box('jacket', x=.5 if t0 <= t <= t0+2.5 else .05)])
        for start in (2, 6):
            data = seen(start)
            chosen = slots(data)
            other = 8-start
            self.assertGreater(seconds_covered(chosen, start, start+2.5), seconds_covered(chosen, other, other+2.5))
        never = clip(boxes=lambda t: [box('jacket', x=.05)])
        self.assertEqual(source_analysis.director_summary(never, 'video')['object_views'], [])

    def test_frame_selection_favors_the_handled_object(self):
        def held(t0):
            on = lambda t: t0 <= t <= t0+2
            return clip(boxes=lambda t: [box('jacket', x=.3+.06*(t-t0))] if on(t) else [], hands=lambda t: (.3+.06*(t-t0), .5) if on(t) else None)
        early, late = slots(held(1)), slots(held(7))
        self.assertGreater(seconds_covered(early, 1, 3), seconds_covered(late, 1, 3))
        self.assertGreater(seconds_covered(late, 7, 9), seconds_covered(early, 7, 9))
        # The same jacket, just as visible all along: the stretch where it is handled ranks higher.
        src = source(clip(boxes=lambda t: [box('jacket', x=sway(t))], hands=lambda t: (sway(t), .5) if t <= 3 else None))
        self.assertGreater(evidence.interest(src, .5, 3), evidence.interest(src, 6, 8.5))

    def test_frame_selection_favors_readable_text(self):
        src = lambda *at: source(clip(text=[dict(at=float(t), words=['WOOL']) for t in at]))
        self.assertGreater(evidence.interest(src(4), 4, 5.25), evidence.interest(src(), 4, 5.25))
        first = lambda s: min(direct.owner_slot_catalog([s], {'a.mov': [100.]*20})[0].values(), key=lambda v: (v['dur'], abs(v['at']+v['dur']/2-7)))
        self.assertLessEqual(abs(first(src(7))['at']-6.4), 1)

    def test_highlight_needs_the_hand_on_that_object(self):
        on, decision = effect(clip(**HELD))
        self.assertEqual((decision['status'], decision['recipe']), ('selected', 'existing_tracked_subject_depth_focus'))
        self.assertAlmostEqual(on['analysis']['track_points'][0][0], sway(0), delta=.01)
        off, decision = effect(clip(boxes=HELD['boxes']))
        self.assertEqual((off, decision['status']), (None, 'not_applicable_shot'))
        # The person holding it no longer hides it; a second jacket makes it ambiguous again.
        both = lambda *more: clip(boxes=lambda t: HELD['boxes'](t)+list(more), hands=HELD['hands'])
        self.assertIsNotNone(effect(both(box('person', w=.6, h=.7)))[0])
        self.assertIsNone(effect(both(box('jacket', x=.8, w=.2)))[0])

    def test_occlusion_shortens_then_suspends_the_highlight(self):
        def until(t0):
            return clip(boxes=lambda t: HELD['boxes'](t) if t < t0 else [], hands=lambda t: HELD['hands'](t) if t < t0 else None)
        whole, short = effect(clip(**HELD))[0], effect(until(1.5))[0]
        self.assertEqual(whole['analysis']['frame_window'][1]-whole['analysis']['frame_window'][0], F(48))
        self.assertLessEqual(short['analysis']['frame_window'][1], round(1.5*FPS))
        self.assertIsNone(effect(until(.5))[0])

    def test_camera_settling_on_a_find_changes_the_push(self):
        def move(speeds, intent='emphasis', **shot):
            src = source(clip(camera_speed=speeds))
            s = dict(src='a.mov', piece='footage', at=0, dur=2.5, beat='x', **shot)
            plan = dict(shots=[s], boundaries=[], story=dict(beats=[dict(beat='x', effect=intent)]))
            plan = EC.editorial_intent(plan, [src], dict(techniques=[], profile=dict(name='test')))
            s = plan['shots'][0]
            n = round(2.5*FPS)
            return s.get('camera'), round(zoom_at(s, n-1, n)-zoom_at(s, 0, n), 3), plan['editorial_decisions']['shots'][0]['source_camera']
        settles, moving, unknown = move([.6, .5, .3, .03, .02]+[.02]*15), move([.6]*20), move([None]*20)
        self.assertEqual((settles[0], settles[2]), ('push', 'settles'))
        self.assertGreater(settles[1], 0)
        self.assertEqual(moving, ('static', 0, 'moving'))
        self.assertEqual((unknown[0], unknown[2]), (None, 'not_measured'))
        self.assertEqual(move([.6]*20, camera='pull')[0], 'pull')  # a chosen direction wins

    def test_readable_price_becomes_eligible_for_emphasis(self):
        tag = lambda *at: [dict(at=float(t), x=x, y=.4, w=.1, h=.03) for t, x in at]
        legible, decision = effect(clip(price_text=tag((1, .4))))
        self.assertEqual(decision['recipe'], 'existing_hunt_optical_inspection')
        self.assertEqual(decision['window'][0], FPS)
        moved = effect(clip(price_text=tag((2, .7))))[1]
        self.assertEqual((moved['window'][0], moved['seed']['point'][0]), (2*FPS, .7))
        self.assertIsNone(effect(clip(price_text=[]))[0])
        self.assertIsNone(effect(clip(price_text=tag((1, .3), (1, .7))))[0])  # a rack of tags names none
        self.assertNotIn('$', str(legible)+str(decision))

    def test_surface_texture_changes_the_material(self):
        def material(noise):
            plate = np.clip(150+np.random.default_rng(8).normal(0, noise, (960, 540, 3)), 0, 255).astype(np.uint8)
            cap = MagicMock(); cap.read.return_value = (True, plate)
            with tempfile.TemporaryDirectory() as tmp, patch('surface_material.cv2.VideoCapture', return_value=cap):
                return surface_material.sample_surface('s.mp4', [[80, 200], [400, 200], [400, 600], [80, 600]], .8, 'concrete', tmp)
        smooth, rough = material(1), material(16)
        for k in ('measured_grain', 'bump_strength', 'relief', 'roughness'):
            self.assertLess(smooth[k], rough[k], k)
        preset = surface_material.PROFILES['concrete']['bump_strength']
        self.assertTrue(.6*preset-1e-3 <= smooth['bump_strength'] and rough['bump_strength'] <= 1.4*preset+1e-3)

    def test_speech_silences_effects_room_tone_and_retiming(self):
        self.assertIsNotNone(effect(clip(**HELD))[0])
        self.assertEqual(effect(clip(**HELD), speech=[(1000, 2000)])[1]['status'], 'speech_priority')
        self.assertTrue(any(s['ambience'] for s in slots(clip())))
        talk = slots(clip(), speech=[(3000, 5000)])
        self.assertTrue(all(not s['ambience'] for s in talk if s['at'] < 5 and s['at']+s['dur'] > 3))
        self.assertTrue(any(s['ambience'] for s in talk))
        self.assertFalse(any(s['ambience'] for s in slots(clip(talk=[[0., 10.]]))))
        shot = dict(src='a.mov', piece='footage', at=3, dur=2.5)
        self.assertTrue(EC.eligible(shot, source(clip())))
        self.assertFalse(EC.eligible(shot, source(clip(), speech=[(3000, 5000)])))

    def test_resale_word_detector_also_finds_the_handled_moment(self):
        data = clip(hands=HELD['hands'])
        self.assertEqual(evidence.moments(data), [])
        data['perception']['world'] = dict(status='evaluation_candidates', samples=[dict(at_ms=s['at_ms'], candidates=[
            dict(label='jacket', confidence=.8, box=[sway(i/2)-.15, .35, sway(i/2)+.15, .65])])
            for i, s in enumerate(data['perception']['landmarks']['samples'])])
        self.assertEqual({m['object_candidate'] for m in evidence.moments(data)}, {'jacket'})

    def test_cuts_follow_the_line_when_it_moves(self):
        for a, b in ((2100, 3300), (6100, 7300)):
            chosen = slots(clip(), speech=[(a, b)])
            self.assertTrue(any(s['at'] == a/1000 for s in chosen), (a, b))
            self.assertTrue(any(s['at'] <= a/1000 and b/1000 <= s['at']+s['dur'] for s in chosen))

    def test_blur_is_judged_per_piece_and_never_hides_footage(self):
        soft = clip(sharp=[100.]*12+[20.]*8)
        blurred = [s for s in slots(soft) if s['at'] >= 6]
        self.assertTrue(blurred)
        self.assertFalse(any(suitability.DETAIL & set(s['allowed_pieces']) for s in blurred))
        self.assertTrue(all('footage' in s['allowed_pieces'] for s in blurred))
        read = lambda d: suitability.profile(d, 6, 8, speech=False)
        self.assertEqual((read(soft)['identification'], read(soft)['motion_or_transition']), ('unsuitable', 'suitable'))
        self.assertEqual(read(clip())['identification'], 'suitable')
        flat = clip(sharp=[100.]*12+[0.]*8)
        self.assertEqual(read(flat)['motion_or_transition'], 'unsuitable')
        self.assertEqual([(w['start'], w['end']) for w in source(flat)['policy']['windows']], [(0, 10)])
        self.assertEqual(suitability.clarity([], 0, 1), 'not_measured')

    def bind(self, data, at=0, dur=2, policy=None, piece='footage', **shot):
        """The real last step before render, repeated the way sealing repeats it."""
        src = source(data)
        src['policy'].update(policy or {})
        plan = dict(motion='b', story=dict(beats=[dict(beat='x', effect='emphasis')]), shots=[dict(src='a.mov', piece=piece, beat='x', at=at, dur=dur, **shot)],
                    source_context_handoff=dict(binding=dict(sources={'a.mov': dict(analysis_sha256=SHA, working_sha256=SHA)})))
        with patch.object(source_analysis, 'load_manifest', return_value={'a.mov': data}):
            source_analysis.shot_context(plan, 'unused', {'a.mov': dict(sha256=SHA)}, [src], apply=True)
            source_analysis.shot_context(plan, 'unused', {'a.mov': dict(sha256=SHA)}, [src])
        return plan['shots'][0]

    def test_framing_follows_the_held_object(self):
        def at(x0):
            step = lambda t: x0+.04*(round(t*2) % 2)
            return clip(boxes=lambda t: [box('jacket', x=step(t)), box('person', w=.6, h=.7)], hands=lambda t: (step(t), .5))
        left, right = self.bind(at(.3)), self.bind(at(.65))
        self.assertAlmostEqual(left['focal'][0], .32, delta=.01)
        self.assertAlmostEqual(right['focal'][0], .67, delta=.01)
        crowd = clip(boxes=lambda t: [box('jacket', x=.3), box('person', w=.6, h=.7)])
        self.assertNotIn('focal', self.bind(crowd))

    def test_the_final_gate_stops_a_private_second(self):
        cut = clip(sensitive_text=dict(status='measured', seconds=[4], possible=[]))
        self.bind(cut, at=2)
        with self.assertRaisesRegex(ValueError, 'sensitive'):
            self.bind(cut, at=3, policy=dict(sensitive_seconds=[]))

    def test_dead_time_ranks_below_the_same_view_with_something_happening(self):
        jacket = lambda **k: source(clip(boxes=lambda t: [box('jacket')], **k))
        still = jacket(dead=[[5., 10.]])
        self.assertGreater(evidence.interest(still, 1, 3.5), evidence.interest(still, 6, 8.5))
        self.assertEqual(evidence.interest(jacket(), 1, 3.5), evidence.interest(jacket(), 6, 8.5))

    def test_a_tag_needs_light_and_a_dark_street_is_still_footage(self):
        def night(level, burned=0.):
            data = clip()
            data['sharp']['series'] = [90.]*12+[110.]*8
            data['sharp']['light'] = [[120., 0.]]*12+[[level, burned]]*8
            return [set(s['allowed_pieces']) for s in slots(data) if s['at'] >= 6]
        for pieces in (night(12.), night(200., .6)):
            self.assertTrue(pieces)
            self.assertTrue(all('footage' in p and not p & suitability.DETAIL for p in pieces))
        self.assertTrue(any(p & suitability.DETAIL for p in night(120.)))
        self.assertEqual(suitability.exposure(None, 0, 1), 'not_measured')

    def test_words_move_off_the_hand_and_object(self):
        def held_at(y):
            step = lambda t: .4+.04*(round(t*2) % 2)
            return clip(boxes=lambda t: [box('jacket', x=step(t), y=y)], hands=lambda t: (step(t), y))
        self.assertEqual(self.bind(held_at(.66), piece='hook').get('pos'), 'top')
        self.assertIsNone(self.bind(held_at(.3), piece='hook').get('pos'))
        self.assertIsNone(self.bind(clip(), piece='hook').get('pos'))
        self.assertEqual(self.bind(held_at(.66), piece='hook', pos='bottom')['pos'], 'bottom')  # a chosen place wins

    def test_a_number_said_out_loud_is_cut_like_one_on_screen(self):
        from video_story import context_segment
        data = clip()
        policy = source(data)['policy']
        cut = source_access.hear_private(policy, data, [context_segment('Call me at 831-555-0142', 3200, 4700)])
        self.assertEqual([(w['start'], w['end']) for w in cut['windows']], [(0, 3), (5, 10)])
        self.assertIs(source_access.hear_private(policy, data, [context_segment('Two jackets for 25 bucks', 3200, 4700)]), policy)
        self.assertIsNone(source_access.hear_private(policy, data, [context_segment('831-555-0142', 0, 10000)]))

    def test_private_seconds_leave_every_module_and_the_final_gate(self):
        cut = clip(sensitive_text=dict(status='measured', seconds=[4], possible=[]), **HELD)
        self.assertFalse(any(s['at'] < 5 and s['at']+s['dur'] > 4 for s in slots(cut)))
        src = source(cut)
        source_access.check_private(src, cut, 1, 4)
        # Even if the plan's own list were lost, the saved reading still stops it.
        lost = deepcopy(src); lost['policy']['sensitive_seconds'] = []
        for s in (src, lost):
            with self.assertRaisesRegex(ValueError, 'sensitive'):
                source_access.check_private(s, cut, 3.5, 4.5)


class Contract(unittest.TestCase):
    def test_every_offered_measurement_has_a_proven_use_or_a_stated_gap(self):
        offered = set(source_analysis.director_summary(clip(price_text=[]), 'video')) | {'suitability', 'open_questions', 'evidence_events'}
        from test_assemble import Modules
        self.assertEqual(offered, set(RESPONDS) | set(NOT_ACTED_ON))
        self.assertFalse(set(RESPONDS) & set(NOT_ACTED_ON))
        for field, tests in RESPONDS.items():
            for name in tests:
                self.assertTrue(callable(getattr(ChangedEvidenceChangesBehavior, name, None) or getattr(Modules, name, None)), (field, name))


class Instruments(unittest.TestCase):
    """The new readings on actual synthetic pixels."""
    def film(self, tmp, frame, seconds=4):
        path = str(Path(tmp)/'t.avi')
        out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*'MJPG'), 15, (360, 640))
        for i in range(15*seconds):
            out.write(frame(i))
        out.release()
        return path

    def test_camera_speed_sees_a_pan_settle_and_ignores_a_moving_hand(self):
        world = cv2.GaussianBlur(np.random.default_rng(3).integers(0, 255, (640, 1200, 3), dtype=np.uint8), (0, 0), 4)
        world = cv2.normalize(world, None, 0, 255, cv2.NORM_MINMAX)
        pan = lambda i: world[:, min(i, 30)*12:min(i, 30)*12+360].copy()
        def waving(i):
            f = world[:, :360].copy()
            cv2.circle(f, (60+i*4 % 240, 320), 50, (30, 60, 200), -1)
            return f
        blank = lambda i: np.zeros((640, 360, 3), np.uint8)
        with tempfile.TemporaryDirectory() as tmp:
            speed = analyze.camera_speed(self.film(tmp, pan), 4)
            self.assertAlmostEqual(speed[1], 12*15/360, delta=.05)
            self.assertLess(max(speed[5:]), evidence.STEADY)
            self.assertLess(max(analyze.camera_speed(self.film(tmp, waving), 4)), evidence.STEADY)
            self.assertEqual(analyze.camera_speed(self.film(tmp, blank), 4), [None]*8)

    def test_a_fast_pan_is_not_a_cut_and_an_uncut_take_is_one_scene(self):
        """Found on Jay's own clips: pans counted as cuts, and single takes had no scene, which hid them from tracking."""
        def room(seed):  # large colored areas, as in a shop: every frame of a fast pan changes a lot
            blocks = np.random.default_rng(seed).integers(0, 255, (4, 24, 3), dtype=np.uint8)
            return cv2.GaussianBlur(cv2.resize(blocks, (3600, 640), interpolation=cv2.INTER_NEAREST), (0, 0), 6)
        a, b = room(5), room(6)
        pan = lambda i: a[:, min(max(i-15, 0), 26)*110:][:, :360].copy()
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(analyze.scenes(self.film(tmp, pan), 4.), [[0., 4.]])
            two = analyze.scenes(self.film(tmp, lambda i: (a if i < 30 else b)[:, i:i+360].copy()), 4.)
        self.assertEqual([r[0] for r in two], [0., 2.])
        # Receipts saved before this fix still track.
        old = clip(scenes=[], **HELD)
        self.assertEqual(spatial_context.scene_at(old['scenes'], 1.), 0)
        self.assertTrue(spatial_context.tracklets(old))

    def test_a_clip_blurry_throughout_is_not_called_readable(self):
        self.assertEqual(suitability.clarity([30.]*20, 2, 4), 'soft')
        self.assertFalse(any(suitability.DETAIL & set(s['allowed_pieces']) for s in slots(clip(sharp=[30.]*20))))
        self.assertTrue(slots(clip(sharp=[30.]*20)))

    @unittest.skipUnless(__import__('shutil').which('tesseract'), 'needs the pinned text reader')
    def test_price_position_only_when_legible(self):
        def tag(i):
            f = np.full((640, 360, 3), 255, np.uint8)
            cv2.putText(f, '$24.99', (120, 330), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 3, cv2.LINE_AA)
            return cv2.GaussianBlur(f, (0, 0), 14) if i < 30 else f
        with tempfile.TemporaryDirectory() as tmp:
            prices = []
            analyze.text_frames(self.film(tmp, tag), 1.0, 1, None, prices)
        self.assertEqual([p['at'] for p in prices], [2., 3.])
        self.assertEqual(set(prices[0]), {'x', 'y', 'w', 'h', 'at'})
        self.assertAlmostEqual(prices[0]['y'], 318/640, delta=.03)


class Report(unittest.TestCase):
    def test_scores_against_known_events(self):
        data = clip(sensitive_text=dict(status='measured', seconds=[9], possible=[]), **HELD)
        truth = {'a.mov': dict(events=[dict(start=1, end=3, object='jacket')], private=[9, 2], good=[[0, 8]])}
        row = evidence_report.report({SHA: L.open_to_measurement({})}, {'a.mov': dict(analysis=data)}, {'a.mov': dict(sha256=SHA)}, truth)[0]
        self.assertEqual((row['usable_before'], row['usable_now'], row['moments_reachable_before'], row['moments_reachable_now']), (0, 9, 0, 1))
        self.assertEqual({k: row['truth'][k] for k in ('events_found', 'object_right', 'private_missed', 'good_seconds_lost')},
                         dict(events_found=1, object_right=1, private_missed=1, good_seconds_lost=0))
        self.assertEqual(row['modules'][0]['tracking_and_highlight'], 'selected')
        self.assertNotIn('a.mov', str(row))


if __name__ == '__main__':
    unittest.main()
