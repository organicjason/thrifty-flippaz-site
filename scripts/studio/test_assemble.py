"""The video is built from evidence. A Director adds intent and can never switch the other modules off.

Each case changes one piece of evidence, or breaks the Director in one way, and checks what production does.
"""
from copy import deepcopy
import json
import os
import re
import unittest
from unittest.mock import patch

import assemble
import context_vfx as V
import creative_brief as cb
import diagnostics
import direct
import edit_compiler as EC
import evidence
import test_evidence_behavior as T
import video_labels as L

LINE = "Supposed to be working in the storage unit, but I think you know where this is headed."


def original(n, *, said=None, at=None, subject=None, speed=None, light=None, seconds=8, talk=None):
    data = T.clip(seconds, camera_speed=speed or [.05]*(seconds*2), talk=talk if talk is not None else [[0, seconds]])
    if light: data['sharp']['light'] = light
    src = T.source(data)
    src.update(src=f'c{n}.mov', digest=str(n)*64, capture_order=n, capture_clock=dict(captured=float(at if at is not None else n*3600), basis='x'))
    src['unattributed_speech_context'] = [dict(start_ms=500, end_ms=4500, text=said)] if said else []
    if subject: src['policy'] = dict(src['policy'], subject=subject)
    return src


ENTER = dict(speed=[.05, .6, .7, .8, .9, .9, .8, .7, .5, .1]+[.05]*6, light=[[60, 0.]]*5+[[130, 0.]]*11)


def day(note=''):
    rows = [original(1, subject='coffee'), original(2, said=LINE, at=9000, subject='storefront'), original(3, at=9030, subject='storefront', **ENTER),
            original(4), original(5, said='Got some dope vintage stuff, going to do some work.')]
    return evidence.correlate(rows, note)


def make(sources, *, proposal=None, outcome=None, facts='', **k):
    sharp = {s['src']: [100.]*int(s['seconds']*2) for s in sources}
    slots, aliases, _ = direct.owner_slot_catalog(sources, sharp)
    with patch.dict(os.environ, {}, clear=False), patch('builtins.print'):
        os.environ.pop('TF_OWNER_BUNDLE', None)
        return assemble.build(sources, facts, sharp, (slots, aliases), proposal=proposal, outcome=outcome, **k), slots, aliases


def kinds(src, status='event'):
    return {e['kind'] for e in src['evidence_events'] if e['status'] == status}


class Events(unittest.TestCase):
    def test_a_hand_is_one_kind_of_event_not_the_only_one(self):
        rows = day()
        self.assertEqual([evidence.saved(s) for s in rows], [[]]*5)
        self.assertIn('turn', kinds(rows[1]))
        self.assertIn('passage', kinds(rows[2]))

    def test_one_kind_of_evidence_is_only_a_lead(self):
        src = evidence.correlate([original(1, said=LINE, speed=[.9]*16)])[0]
        self.assertEqual((kinds(src), kinds(src, 'lead')), (set(), {'turn'}))
        src = evidence.correlate([original(1, said=LINE)])[0]     # and the camera holds while he says it
        self.assertEqual(kinds(src), {'turn'})

    def test_the_clock_connects_a_line_to_what_happened_next(self):
        near, far = day(), None
        self.assertIn('time:next_clip_follows', near[1]['evidence_events'][0]['signals']+near[1]['evidence_events'][-1]['signals'])
        self.assertEqual(near[2]['same_moment_as'], dict(before='c2.mov'))
        far = evidence.correlate([original(2, said=LINE, at=9000), original(3, at=99999, **ENTER)])
        self.assertNotIn('same_moment_as', far[1])
        self.assertFalse(any('time:' in x for s in far for e in s['evidence_events'] for x in e['signals']))

    def test_a_flicker_is_not_a_change_of_place(self):
        flicker = dict(ENTER, light=[[60, 0.], [140, 0.]]*8)
        self.assertNotIn('passage', kinds(evidence.correlate([original(1, **flicker)])[0]))
        self.assertIn('passage', kinds(evidence.correlate([original(1, **ENTER)])[0]))

    def test_a_note_belongs_to_the_clip_it_describes(self):
        note = 'About the vintage clip: "got some dope vintage stuff and going to do some work at the storage unit"'
        rows = day(note)
        tagged = [s['src'] for s in rows if any('note:same_words' in e['signals'] for e in s['evidence_events'])]
        self.assertEqual(tagged, ['c5.mov'])

    def test_nothing_measured_stays_nothing(self):
        src = evidence.correlate([original(1, speed=[.15]*16)])[0]
        self.assertEqual(src['evidence_events'], [])

    def test_private_seconds_and_screens_never_become_events(self):
        src = original(1, said=LINE)
        src['policy'] = dict(src['policy'], windows=[dict(start=5, end=8, use='review', access='measured')])
        self.assertEqual(evidence.correlate([src])[0]['evidence_events'], [])
        self.assertEqual(evidence.correlate([original(1, said=LINE, subject='screen')])[0]['evidence_events'], [])


class Modules(unittest.TestCase):
    """The same shot with and without the evidence. Only the evidence differs."""
    def test_editing_offers_the_whole_event(self):
        def best(src):
            slots = direct.owner_slot_catalog([src], {src['src']: [100.]*16})[0]
            return {(s['at'], s['dur']) for s in slots.values()}
        a = evidence.correlate([original(1, **ENTER)])[0]; b = dict(a, evidence_events=[])
        self.assertGreater(evidence.interest(a, 1, 3), evidence.interest(b, 1, 3))
        self.assertNotEqual(best(a), best(b))

    def test_motion_leans_in_on_a_point_and_not_on_a_plain_hold(self):
        def camera(src):
            plan = dict(shots=[dict(src=src['src'], piece='footage', at=.5, dur=4., beat='e', source_use='review')]*1, boundaries=[],
                        story=dict(beats=[dict(beat='e', effect='continuity', purpose='x')]))
            return EC.editorial_intent(plan, [src], cb.brief_for('The_Hunt'))['shots'][0].get('camera')
        src = evidence.correlate([original(1, said=LINE)])[0]
        self.assertEqual(camera(src), 'push')
        self.assertIsNone(camera(dict(src, evidence_events=[])))

    def test_transition_uses_the_motion_that_is_really_there(self):
        def join(speed):
            rows = evidence.correlate([original(1, speed=speed), original(2, speed=speed)])
            shots = [dict(src=s['src'], piece='footage', at=1., dur=2., beat='e', source_use='review') for s in rows]
            plan = dict(shots=shots, boundaries=[dict(picture='auto', why='x', sound='cut', frames=0)], story=dict(beats=[dict(beat='e', effect='continuity', purpose='x')]))
            return EC.editorial_intent(plan, rows, cb.brief_for('The_Hunt'))['boundaries'][0]['picture']
        self.assertEqual(join([.9]*16), 'whip_pan')
        self.assertNotEqual(join([.05]*16), 'whip_pan')

    def test_street_noise_is_not_speech_but_still_protects_sound(self):
        quiet = original(1)
        self.assertFalse(V.words_over(quiet, 0, 3))
        self.assertTrue(V.overlapping_speech(quiet, 0, 3))          # muting and room tone stay careful
        self.assertTrue(V.words_over(original(1, said=LINE), 1, 3))
        never_examined = dict(quiet); never_examined.pop('unattributed_speech_context')
        self.assertTrue(V.words_over(never_examined, 0, 3))

    def test_effects_know_an_arrival_from_an_unremarkable_view(self):
        src = evidence.correlate([original(1, **ENTER)])[0]
        self.assertIn(('place_context', 'correlated_event'), evidence.roles(src, {}, 1, 3))
        self.assertEqual(evidence.roles(dict(src, evidence_events=[]), {}, 1, 3), [])

    def test_sound_of_the_line_leads_in_over_a_quiet_picture(self):
        a, b = original(1), original(2, said=LINE)
        left, right = dict(src='c1.mov', at=0., dur=2.), dict(src='c2.mov', at=.6, dur=4.)
        self.assertEqual(EC.event_sound(left, right, {'c1.mov': a, 'c2.mov': b}, 20, 20)[0], 'lead')
        self.assertEqual(EC.event_sound(left, right, {'c1.mov': a, 'c2.mov': original(2)}, 20, 20), ('cut', 0))


class Assembly(unittest.TestCase):
    def test_evidence_alone_builds_a_checked_cut(self):
        plan, _, _ = make(day())
        self.assertEqual(plan['assembly']['mode'], 'evidence')
        self.assertEqual({s['src'] for s in plan['shots']}, {f'c{n}.mov' for n in range(1, 6)})
        self.assertEqual([s['src'] for s in plan['shots'][:2]], ['c2.mov', 'c3.mov'])      # the line, then what it led to
        line = plan['shots'][0]
        self.assertLessEqual(line['at'], .5); self.assertGreaterEqual(line['at']+line['dur'], 4.5)
        self.assertLessEqual(sum(s['dur'] for s in plan['shots']), assemble.TARGET)

    def test_no_words_are_invented(self):
        plan, _, _ = make(day())
        self.assertTrue(all(not direct.strings({k: v for k, v in s.items() if k in ('lines', 'label', 'kicker', 'caption', 'tag', 'foot', 'rows')}) for s in plan['shots']))
        self.assertEqual((plan['assembly']['on_screen_words'], plan['assembly']['caption'], plan['story']['caption']), ('none written', 'needs writing', ''))

    def test_changing_the_evidence_changes_the_cut(self):
        plain = make(evidence.correlate([original(n) for n in range(1, 6)]))[0]
        told = make(day())[0]
        shape = lambda p: [(s['src'], s['at'], s['dur'], s.get('camera')) for s in p['shots']]
        self.assertNotEqual(shape(plain), shape(told))
        self.assertEqual([s['src'] for s in plain['shots']], [f'c{n}.mov' for n in range(1, 6)])

    def test_the_strongest_words_stay_when_time_is_short(self):
        rows = [original(n, said='Okay going to go look.' if n != 4 else LINE, seconds=8) for n in range(1, 9)]
        for r in rows: r['unattributed_speech_context'][0]['end_ms'] = 7600
        plan = make(evidence.correlate(rows))[0]
        self.assertLessEqual(sum(s['dur'] for s in plan['shots']), assemble.TARGET)
        self.assertEqual(plan['shots'][0]['src'], 'c4.mov')
        self.assertTrue(all(d['fix'] for d in plan['rejected_decisions']))

    def shot(self, slot, piece='footage', **k):
        return dict(beat='b', technique=None, selection=dict(slot=slot, piece=piece), **k)

    def story(self):
        return dict(series='The_Hunt', recipe='sourcing_run', profile='Story_Cut', setup='s', turn='t', payoff='p', journey='j', ending='e', caption='Back out again.', beats=[])

    def test_a_good_line_from_a_broken_plan_is_kept(self):
        rows = day(); sharp = {s['src']: [100.]*16 for s in rows}
        slots, aliases, _ = direct.owner_slot_catalog(rows, sharp)
        pick = lambda n, piece, dur=2.5: next(k for k, s in slots.items() if s['src'] == f'c{n}.mov' and s['dur'] == dur and piece in s['allowed_pieces'])
        cut = dict(shots=[self.shot(pick(4, 'hook'), 'hook', lines=['Just looking around.'], kicker='THE HUNT'),
                          self.shot(pick(1, 'ladder'), 'ladder'),                       # an empty graphic
                          self.shot('s99w99')])                                         # a slot that does not exist
        plan = make(rows, outcome=dict(story=self.story(), cut=cut))[0]
        self.assertEqual([s['lines'] for s in plan['shots'] if s['piece'] == 'hook'], [['Just looking around.']])
        self.assertEqual({s['src'] for s in plan['shots']}, {f'c{n}.mov' for n in range(1, 6)})
        self.assertEqual({d['code'] for d in plan['rejected_decisions']}, {'graphic_without_content', 'unknown_slot'})
        self.assertEqual((plan['assembly']['mode'], plan['story']['caption']), ('evidence_with_intent', 'Back out again.'))

    def test_the_director_cannot_cut_his_sentence_in_half(self):
        rows = day(); sharp = {s['src']: [100.]*16 for s in rows}
        slots, _, _ = direct.owner_slot_catalog(rows, sharp)
        half = next(k for k, s in slots.items() if s['src'] == 'c2.mov' and s['dur'] == 1.25)
        plan = make(rows, outcome=dict(story=self.story(), cut=dict(shots=[self.shot(half)])))[0]
        line = next(s for s in plan['shots'] if s['src'] == 'c2.mov')
        self.assertGreaterEqual(line['dur'], 4)
        self.assertEqual([d['code'] for d in plan['rejected_decisions']], ['cuts_spoken_event', 'story_not_used'])
        self.assertEqual(plan['story']['caption'], '')

    def test_a_fully_valid_direction_is_used_as_is(self):
        rows = day()
        proposal = dict(shots=[dict(src='c1.mov', at=0, dur=2.)], story=dict(series='The_Hunt'))
        plan = make(rows, proposal=deepcopy(proposal))[0]
        self.assertEqual((plan['shots'], plan['assembly']['mode']), (proposal['shots'], 'evidence_with_full_direction'))


class Sound(unittest.TestCase):
    def test_a_shot_chosen_by_exact_frames_keeps_his_voice(self):
        import subprocess, tempfile
        import render
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=s=90x160:r=30:d=2', '-f', 'lavfi', '-i', 'sine=d=2', '-shortest', tmp+'/a.mov'], check=True)
            exact = dict(src='a.mov', at=0, dur=1.5, source_dur=1.5)
            self.assertIsNotNone(render.audio_source(exact, tmp))
            self.assertIsNone(render.audio_source(dict(exact, source_dur=1.8), tmp))        # retimed
            self.assertIsNone(render.audio_source(dict(exact, owner_audio_mute=True), tmp))


class Reasons(unittest.TestCase):
    def test_every_problem_is_found_not_only_the_first(self):
        rows = day(); sharp = {s['src']: [100.]*16 for s in rows}
        slots, aliases, _ = direct.owner_slot_catalog(rows, sharp)
        one = next(iter(slots))
        raw = dict(shots=[dict(technique='montage', selection=dict(slot=one, piece='ladder')), dict(selection=dict(slot='nope', piece='footage')),
                          dict(selection=dict(source='s01', start_frame=99999, duration_frames=60, piece='footage'))])
        _, problems = direct.bind_frame_edit(raw, slots, aliases, rows)
        found = [diagnostics.explain(p) for p in problems]
        self.assertEqual([r['code'] for r in found], ['technique_not_executable', 'unknown_slot', 'invalid_source_range'])
        self.assertEqual([r['where'] for r in found], ['shot 0', 'shot 1', 'shot 2'])
        self.assertIn('possible', found[0])

    def test_handing_back_the_placeholder_is_not_looking(self):
        rows = [dict(src='a.mov'), dict(src='b.mov')]
        out = direct.observation_problems({'s01': 'Not named yet.  Use the frames and measurements.', 's02': 'A white sweatshirt on a sleeve.'}, rows, {'s01': 'a.mov', 's02': 'b.mov'})
        self.assertEqual([(p.code, p.detail['chose']) for p in out], [('source_not_observed', dict(source='s01'))])

    def test_every_sentence_the_checkers_can_say_has_a_reason_and_a_fix(self):
        root = direct.Path(direct.ROOT)/'scripts/studio'
        text = ''.join((root/n).read_text() for n in ('direct.py', 'edit_compiler.py', 'creative_brief.py'))
        said = [m[2] for m in re.finditer(r"(?:probs|problems|errors)(?:\.append\(|\+=\[)f?(['\"])(.+?)\1", text)]
        self.assertGreater(len(said), 60)
        unknown = [s for s in said if diagnostics.explain(re.sub(r'\{[^}]*\}', '1', s))['code'] == 'unclassified']
        self.assertEqual(unknown, [])

    def test_the_public_log_has_codes_only(self):
        rows = diagnostics.record([diagnostics.Problem('Shot 1: secret words here', 'cuts_spoken_event', chose='private')], 'cut')
        self.assertEqual(diagnostics.summary(rows), 'cuts_spoken_event=1')
        workflow = (direct.Path(direct.ROOT)/'.github/workflows/studio.yml').read_text()
        pattern = re.search(r"grep -E '(\^\(Director .+?\$)' \"\$RUNNER_TEMP/direct.log\"", workflow)[1]
        shown = lambda line: bool(re.fullmatch(pattern.strip('^$'), line))
        self.assertTrue(shown('Director decisions rejected: cuts_spoken_event=1 running_time=2'))
        self.assertTrue(shown('Evidence assembly: 10 shots, 8 on events, 0 from the Director'))
        self.assertFalse(shown('Director decisions rejected: He said something private'))


if __name__ == '__main__':
    unittest.main()
