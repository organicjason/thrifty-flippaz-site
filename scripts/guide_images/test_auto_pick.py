import unittest

from auto_pick import choose_candidate


class AutoPickTests(unittest.TestCase):
    def test_selects_clear_unused_winner(self):
        candidates = [{"code": "1A", "image": "a"}, {"code": "1B", "image": "b"}]
        winner, reason = choose_candidate(candidates, [0.51, 0.31], set())
        self.assertEqual(winner["code"], "1A")
        self.assertIsNone(reason)

    def test_rejects_low_or_ambiguous_scores(self):
        candidates = [{"code": "1A", "image": "a"}, {"code": "1B", "image": "b"}]
        self.assertIsNone(choose_candidate(candidates, [0.20, 0.10], set())[0])
        self.assertIsNone(choose_candidate(candidates, [0.50, 0.49], set())[0])

    def test_never_reuses_an_image(self):
        candidates = [{"code": "1A", "image": "a"}, {"code": "1B", "image": "b"}]
        winner, _ = choose_candidate(candidates, [0.90, 0.50], {"a"})
        self.assertEqual(winner["code"], "1B")


if __name__ == "__main__":
    unittest.main()
