"""Manual decisions, measured timing, optional groups and private preview gates."""
from copy import deepcopy
import unittest

import edit_examples as edit


class Examples(unittest.TestCase):
    def setUp(self):
        self.groups = edit.catalog()
        self.haul = self.groups['the_hunt']['goodwill_haul_v1']
        self.proof = self.groups['results_followups']['major_score_v4']
        self.story = self.groups['the_find']['patina_v6']

    @staticmethod
    def bound(example, **options):
        data = edit.sheet(example, **options)
        for key, shot in data['slots'].items():
            shot.update(src=key + '.mov', start=5, reviewed_end=5 + shot['frames'],
                        decision='Reviewed test window')
            for field in shot['evidence']:
                shot['evidence'][field] = 'fixture/' + field
        return data

    def test_before_after(self):
        for before, cuts in [
            (True, [0,90,180,222,264,306,348,438,510,580,694,722,765,840]),
            (False, [0,90,180,250,320,390,488,578,650,720,834,862,905,980])
        ]:
            plan = edit.timeline(self.haul, before=before)
            self.assertEqual([s['start'] for s in plan['shots']] + [plan['frames']], cuts)
            self.assertFalse(plan['publish'])
        self.assertEqual(plan['shots'][5]['cues']['punchline'], 418)
        self.assertEqual(plan['shots'][6]['cues']['switch_to_sold'], 527)

    def test_benchmark_cues(self):
        for example, starts, onsets in [
            (self.story, list(range(0, 721, 60)),
             [12,24,69,180,420,425,434,490,511,541,601,661,681]),
            (self.proof, [0,60,120,240,300,390,480],
             [12,30,120,123,150,151,153,180,181,183,210,213,246,331,397,407,436])
        ]:
            plan = edit.timeline(example)
            self.assertEqual([s['start'] for s in plan['shots']] + [plan['frames']], starts)
            self.assertEqual(sorted(v for s in plan['shots'] for v in s['cues'].values()), onsets)

    def test_manual_only(self):
        blank = edit.sheet(self.haul)
        with self.assertRaises(ValueError):
            edit.timeline(self.haul, blank)
        with self.assertRaises(ValueError):
            edit.timeline(self.proof, blank)
        self.assertFalse(any(s['src'] for s in blank['slots'].values()))

    def test_two_finds_first_trip_only(self):
        omit = ['joke','return_trip','comparison_pair']
        data = self.bound(self.haul, omit=omit, repeats={'comparison': 2})
        plan = edit.timeline(self.haul, data)
        self.assertEqual(plan['frames'], 467)
        self.assertEqual([s['id'] for s in plan['shots']],
                         ['arrival','question','comparison.1','comparison.2','subtotal','close'])
        with self.assertRaises(ValueError):
            edit.sheet(self.haul, omit, {'comparison': 1})

    def test_private_inputs(self):
        data = self.bound(self.proof)
        for patch in ({'evidence':{}}, {'decision':' '}, {'src':'../a.mov'},
                      {'reviewed_end':64}, {'frames':55}, {'cues':{}}):
            bad = deepcopy(data)
            bad['slots']['sale'].update(patch)
            with self.assertRaises(ValueError):
                edit.timeline(self.proof, bad)
        del data['slots']['pricing']
        with self.assertRaises(ValueError):
            edit.timeline(self.proof, data)

    def test_retime_to_real_discovery(self):
        data = self.bound(self.haul)
        found = data['slots']['discovery']
        found.update(frames=102, cues={'first_mark':12, 'second_item':81})
        self.assertEqual(edit.timeline(self.haul, data)['frames'], 968)
        for cue in (4, 12, 102):
            found['cues']['second_item'] = cue
            with self.assertRaises(ValueError):
                edit.timeline(self.haul, data)

    def test_explicit_revision_only(self):
        patch = dict(id='fixture_review_v2', source='offline example',
                     changes={'comparison':{'frames':72,'direction':'Hold for two more frames.'}})
        revised = edit.revise(self.haul, patch)
        self.assertEqual(edit.timeline(revised)['frames'], 986)
        self.assertEqual(edit.timeline(revised, before=True)['frames'], 980)
        self.assertEqual(edit.timeline(self.haul)['frames'], 980)
        patch['changes']['comparison']['src'] = 'private.mp4'
        with self.assertRaises(ValueError):
            edit.revise(self.haul, patch)

    def test_message_crop_only(self):
        plan = edit.timeline(self.story, self.bound(self.story, omit=['exchange']))
        self.assertEqual(plan['frames'], 660)
        data = self.bound(self.story)
        data['slots']['meetup']['evidence']['redacted_original'] = ''
        with self.assertRaises(ValueError):
            edit.timeline(self.story, data)
