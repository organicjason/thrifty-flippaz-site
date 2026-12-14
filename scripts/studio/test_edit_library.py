"""Edit library (#258): data is consistent, the doc is current, and no recipe uses reconstructed chat."""
import copy, json, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import edit_library_md as lib


class EditLibrary(unittest.TestCase):
    def setUp(self):
        self.d = json.load(open(lib.SRC))

    def test_valid_and_doc_current(self):
        self.assertEqual(lib.validate(self.d), [])
        self.assertEqual(open(lib.OUT).read(), lib.render(self.d))

    def test_no_recipe_selects_reconstructed_chat(self):
        chat = next(t for t in self.d['techniques'] if t['id'] == 'chat_bubbles')
        self.assertIs(chat['eligible'], False)
        for r, ids in self.d['episode_recipes'].items():
            self.assertNotIn('chat_bubbles', ids, r)
        self.assertIn('message_crop', self.d['episode_recipes']['morning_grind'])

    def test_validator_rejects_chat_in_recipe(self):
        d = copy.deepcopy(self.d)
        d['episode_recipes']['morning_grind'].append('chat_bubbles')
        self.assertTrue(any('reconstructed chat' in e for e in lib.validate(d)))
        self.assertTrue(any('ineligible chat_bubbles' in e for e in lib.validate(d)))


if __name__ == '__main__':
    unittest.main()
