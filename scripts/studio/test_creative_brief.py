"""Offline tests for the Director's creative brief (#315). Run with python3 -m unittest discover -s scripts/studio."""
import unittest

import creative_brief as cb


class TestCreativeBrief(unittest.TestCase):
    def test_every_series_gets_a_complete_brief(self):
        for name in cb.BIBLE['series']:
            brief = cb.brief_for(name)
            text = cb.as_prompt(brief)
            self.assertTrue(brief['threads'], name)
            self.assertTrue(brief['examples'], name)
            for needle in (cb.JOKES['voice'], cb.JOKES['catch_up'], cb.BIBLE['story'], 'HOW A CUT IS JUDGED',
                           'MEASURED EXAMPLES', name):
                self.assertIn(needle, text, name)

    def test_brief_carries_the_sources_it_claims(self):
        brief = cb.brief_for('What_Sold')
        self.assertEqual(brief['identity']['standards'], cb.STANDARDS)
        self.assertEqual({e['id'] for e in brief['examples']}, set(cb._examples()))
        self.assertEqual(brief['examples'][0]['category'], 'results_followups')  # same kind of story first
        technique = brief['recipes']['sale_reveal'][0]
        self.assertTrue(technique['why'] and technique['avoid'])

    def test_menu_offers_every_series(self):
        text = cb.as_prompt(cb.menu())
        for name in cb.BIBLE['series']:
            self.assertIn(name, text)

    def story(self, **change):
        plan = dict(series='What_Sold', recipe='sale_reveal', ending='Eight days later. Sold.',
                    beats=[dict(beat='original_find', purpose='show what stopped Jay', source='s01'),
                           dict(beat='verified_sale_and_shipping', purpose='the receipt closes the question', source='s04'),
                           dict(beat='packing_or_handoff', purpose='the dry last beat', source='s07')])
        plan.update(change)
        return plan

    def test_check_story_accepts_a_plan_that_follows_the_brief(self):
        self.assertEqual(cb.check_story(self.story(), cb.brief_for('What_Sold')), [])

    def test_check_story_names_what_is_wrong(self):
        brief = cb.brief_for('What_Sold')
        plan = self.story()
        swapped = self.story(beats=[plan['beats'][1], plan['beats'][0], plan['beats'][2]])
        self.assertIn('beats are out of series order', cb.check_story(swapped, brief))
        self.assertIn('missing beat: packing_or_handoff', cb.check_story(self.story(beats=plan['beats'][:2]), brief))
        self.assertIn('recipe must be one of ' + ', '.join(brief['recipes']), cb.check_story(self.story(recipe='montage'), brief))
        self.assertIn('every beat needs a purpose and a source',
                      cb.check_story(self.story(beats=[dict(plan['beats'][0], purpose='')] + plan['beats'][1:]), brief))
        self.assertIn('name the ending: the dry last beat or payoff', cb.check_story(self.story(ending=''), brief))

    def test_callback_needs_its_evidence(self):
        brief = cb.brief_for('What_Sold')
        thread = brief['threads'][0]
        beat = next(b for b in thread['beats'] if b['requires'])
        lacking = cb.check_story(self.story(callback=dict(thread=thread['id'], beat=beat['id'], evidence=[])), brief)
        self.assertTrue(any('lacks evidence' in p for p in lacking))
        ok = self.story(callback=dict(thread=thread['id'], beat=beat['id'], evidence=beat['requires']))
        self.assertEqual(cb.check_story(ok, brief), [])
        self.assertIn('callback must name a thread beat offered for this series',
                      cb.check_story(self.story(callback=dict(thread='nope', beat='x')), brief))

    def test_series_with_a_fixed_recipe_keeps_it(self):
        brief = cb.brief_for('The_Hunt')
        plan = dict(series='The_Hunt', recipe='sale_reveal', ending='Still hunting.',
                    beats=[dict(beat='hunt_opening', purpose='p', source='a'), dict(beat='hunt_moment', purpose='p', source='b')])
        self.assertIn('The_Hunt uses the sourcing_run recipe', cb.check_story(plan, brief))
        self.assertEqual(cb.check_story(dict(plan, recipe='sourcing_run'), brief), [])


if __name__ == '__main__':
    unittest.main()
