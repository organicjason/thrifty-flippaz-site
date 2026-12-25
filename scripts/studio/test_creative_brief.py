"""Offline tests for the Director's creative brief (#315). Run with python3 -m unittest discover -s scripts/studio."""
import unittest

import creative_brief as cb


class TestCreativeBrief(unittest.TestCase):
    def test_every_series_gets_a_complete_brief(self):
        for name in cb.BIBLE['series']:
            brief = cb.brief_for(name)
            text = cb.as_prompt(brief)
            self.assertTrue(brief['threads'], name)
            self.assertTrue(brief['voice_references'], name)
            self.assertTrue(all(e['matches'] for e in brief['examples']), name)
            for needle in (cb.JOKES['voice'], cb.JOKES['catch_up'], cb.BIBLE['story'], 'HOW A CUT IS JUDGED',
                           'MEASURED EXAMPLES', name):
                self.assertIn(needle, text, name)

    def test_brief_carries_the_sources_it_claims(self):
        brief = cb.brief_for('What_Sold')
        self.assertEqual(brief['identity']['standards'], cb.STANDARDS)
        self.assertEqual({e['id'] for e in brief['examples']}, {'major_score_v4'})
        self.assertEqual(brief['examples'][0]['category'], 'results_followups')  # same kind of story first
        technique = brief['recipes']['sale_reveal'][0]
        self.assertTrue(technique['why'] and technique['avoid'])

    def test_current_thread_requires_real_evidence_and_confirmed_receipt(self):
        story=dict(series='Twenty_Dollar_Come_Up',thread_evidence=[
            dict(key='verified_twenty_start',source='owner_notes',quote='sold the knife for $20'),
            dict(key='actual_hunt_sequence',source='s01',quote='walk through thrift store')])
        facts='I sold the knife for $20.'
        punctuated=dict(story,thread_evidence=[dict(story['thread_evidence'][0],quote='sold the knife for $20.'),story['thread_evidence'][1]])
        self.assertEqual(cb.resolve_thread(punctuated,'I sold the knife for $20, then went hunting.',[dict(src='a.mp4',description='walk through thrift store')],{'s01':'a.mp4'},'bundle',[])['beat'],'twenty_come_up/start')
        self.assertIsNone(cb.resolve_thread(punctuated,'I sold the knife for $200, then went hunting.',[dict(src='a.mp4',description='walk through thrift store')],{'s01':'a.mp4'},'bundle',[]))
        src=[dict(src='a.mp4',description='walk through thrift store')]
        aliases={'s01':'a.mp4'}
        self.assertEqual(cb.resolve_thread(story,facts,src,aliases,'bundle',[])['beat'],'twenty_come_up/start')
        self.assertIsNone(cb.resolve_thread(story,'No verified sale',src,aliases,'bundle',[]))
        received=dict(story_id='film-receipt',published_at=1,destination_id='confirmed',
                      receipt=dict(creative=dict(bundle='bundle',thread=dict(beat='twenty_come_up/start'))))
        self.assertIsNone(cb.resolve_thread(story,facts,src,aliases,'bundle',[received]))
        received.pop('destination_id')
        self.assertEqual(cb.resolve_thread(story,facts,src,aliases,'bundle',[received])['beat'],'twenty_come_up/start')

    def test_actual_annotated_moments_reach_both_prompts_without_drive_ids(self):
        refs=cb.voice_references()
        self.assertEqual(len(refs),13)
        self.assertNotIn("voice-14-", cb.identity_prompt(cb.menu()))
        all_text=cb.identity_prompt(cb.menu())
        self.assertIn("HISTORICAL GOLDEN SNAPSHOTS",all_text)
        self.assertIn("voice-10-1",all_text)
        for row in cb._load("config/jays_voice.json"):
            self.assertNotIn(row["video_id"],all_text)
        selected=cb.as_prompt(cb.brief_for("Lowered_Expectations"))
        self.assertIn("voice-09-1",selected)
        self.assertNotIn("voice-13-1",selected)
        self.assertIn("[Expertise]",selected)
        self.assertIn("[Expertise]",all_text)

    def test_reference_selection_does_not_force_unrelated_examples(self):
        cases={'The_Hunt': (['goodwill_haul_v1'], []),
               'What_Sold': (['major_score_v4'], ['major-score-frames-2s.jpg']),
               'Treasure_Acquired': (['patina_v6'], ['patina-frames-1s.jpg']),
               'Morning_Grind': ([], [])}
        for series,(ids,sheets) in cases.items():
            brief=cb.brief_for(series)
            self.assertEqual([e['id'] for e in brief['examples']],ids)
            self.assertEqual(cb.benchmark_sheets_for(brief),sheets)
            self.assertTrue(brief['voice_references'])
        self.assertEqual(cb.full()['examples'],[])
        self.assertEqual(cb.benchmark_sheets_for(cb.full()),[])
        self.assertNotIn('voice-14-',cb.as_prompt(cb.brief_for('Morning_Grind')))

    def test_deterministic_visual_gate_accepts_evidence_not_a_forced_joke(self):
        import direct
        story=dict(setup="Pendleton jacket cuff",turn="woven tag",payoff="distinct weave",
                   journey="appreciate the jacket",beats=[])
        plan=dict(story=story,shots=[
            dict(src="jacket.mov",piece="footage",at=0,dur=2.5),
            dict(src="tag.mov",piece="tag",lines=["Woven label."],at=0,dur=2.5)],
            boundaries=[dict(why="The Pendleton jacket reveals its woven tag")])
        sources=[dict(src="jacket.mov",description="Pendleton jacket cuff"),
                 dict(src="tag.mov",description="woven tag")]
        self.assertEqual(direct.editorial_gate(plan,sources),[])
        wrong=[dict(src="jacket.mov",description="generic coffee cup"),
               dict(src="tag.mov",description="unrelated pavement")]
        bad=dict(plan,shots=[dict(plan["shots"][0]),dict(plan["shots"][1],lines=["Great stuff."])])
        self.assertTrue(any("hook must establish" in result for result in direct.editorial_gate(bad,wrong)))
        self.assertTrue(any("never communicate" in result for result in direct.editorial_gate(bad,wrong)))
        self.assertTrue(direct.editorial_gate(dict(plan,boundaries=[dict(why="next shot")]),sources))

    def test_no_find_owner_evidence_cannot_come_from_a_model_summary(self):
        story=dict(thread_evidence=[dict(key="owner_requested_empty_handed_story",
                                        source="owner_notes",quote="This specific pass is the story")])
        self.assertTrue(cb.owner_named_no_find_story(story,"This specific pass is the story."))
        self.assertFalse(cb.owner_named_no_find_story(story,"Routine trip, no purchase."))
        self.assertFalse(cb.owner_named_no_find_story(dict(thread_evidence=[dict(story["thread_evidence"][0],source="s01")]),"This specific pass is the story."))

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


class TestDirectorStoryFirst(unittest.TestCase):
    """The owner-bundle Director must return a story from the brief, and shots that carry it."""

    def plan(self, **change):
        story = dict(series='Forty_Dollars_Entered_Chat', recipe='sale_reveal', ending='Back to Goodwill.',
                     beats=[dict(beat='small_sale_payout', purpose='the $20 lands', source='s01'),
                            dict(beat='choice', purpose='what to do with it', source='s02'),
                            dict(beat='actual_decision', purpose='the next hunt', source='s03')])
        shots = [dict(slot='s01w01', piece='hook', beat='hook'), dict(slot='s01w02', piece='footage', beat='small_sale_payout'),
                 dict(slot='s02w01', piece='footage', beat='choice'), dict(slot='s03w01', piece='footage', beat='actual_decision'),
                 dict(slot='s03w02', piece='signoff', beat='ending')]
        story.update(profile='Story_Cut',setup='The sale',turn='A choice',payoff='A new hunt',
                     journey='The recurring hustle',caption='Still on the hunt.',
                     shot_roles=['Hook','Payout','Choice','Decision','Ending'])
        plan = dict(story=story, shots=shots,boundaries=[
            dict(picture='cut',why='Continue the story',sound='cut',frames=0) for _ in range(len(shots)-1)])
        plan.update(change)
        return plan

    def test_story_problems(self):
        aliases = {'s01', 's02', 's03'}
        self.assertEqual(cb.story_problems(self.plan(), aliases), [])
        self.assertTrue(cb.story_problems(self.plan(story=None), aliases)[0].startswith('Start with "story"'))
        shots = self.plan()['shots']
        out = cb.story_problems(self.plan(shots=[shots[0], shots[2], shots[1], shots[3], shots[4]]), aliases)
        self.assertIn('shots must follow the story beat order', out)
        out = cb.story_problems(self.plan(shots=[s for s in shots if s['beat'] != 'choice']), aliases)
        self.assertIn('story beat choice has no shot', out)
        self.assertIn('story beat sources must be source aliases: s03', cb.story_problems(self.plan(), {'s01', 's02'}))

    def test_director_rejects_a_plan_without_a_story(self):
        from unittest.mock import patch
        import direct
        slots = {f's0{i}w0{j}': dict(src=f'v{i}.MOV', at=0.0, dur=2.5, source_use='inspection') for i in (1, 2, 3) for j in (1, 2)}
        aliases = {'s01': 'v1.MOV', 's02': 'v2.MOV', 's03': 'v3.MOV'}
        replies = [self.plan(story=None), self.plan()]
        seen, schemas = [], []
        def reply(msgs, schema=None):
            schemas.append(schema)
            return replies.pop(0)
        with patch.object(direct, 'ai', reply), \
             patch.object(direct, 'validate', lambda *a, **k: []), \
             patch.object(direct, 'retain_owner_diagnostics', lambda d: seen.append(d)):
            msgs = []
            plan = direct.plan_until_valid(msgs, [], '', {}, owner_choices=(slots, aliases))
        self.assertTrue(all(schema and 'story' in schema['required'] for schema in schemas))
        self.assertIsNone(plan)
        self.assertEqual(len(schemas), 1)
        self.assertEqual(len(replies), 1)
        self.assertTrue(seen and seen[0][0]['errors'])


if __name__ == '__main__':
    unittest.main()
