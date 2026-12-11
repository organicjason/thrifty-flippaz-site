import unittest

from apply import choose_check, valid_pair_tags


class ApplyJsonTests(unittest.TestCase):
    def test_accepts_only_complete_comparison_pairs(self):
        self.assertTrue(valid_pair_tags(["Older", "Later"]))
        self.assertTrue(valid_pair_tags(["Fake", "Real"]))
        self.assertFalse(valid_pair_tags(["Older", "Older"]))

    def test_appends_complementary_second_photo(self):
        guide = {"checks": [{
            "title": "Read the label", "lead": "Compare labels", "rows": [],
            "figures": [{"tag": "Older"}]
        }]}
        plan = {"Read the label": {"requiredPhotos": 2, "comparisonRequired": True}}
        target, reason = choose_check(guide, {"section": "Read the label", "tag": "Later"}, plan)
        self.assertEqual(target["title"], "Read the label")
        self.assertIsNone(reason)

    def test_rejects_duplicate_or_unplanned_photo(self):
        guide = {"checks": [{
            "title": "Read the label", "lead": "Compare labels", "rows": [],
            "figures": [{"tag": "Older"}]
        }]}
        plan = {"Read the label": {"requiredPhotos": 2, "comparisonRequired": True}}
        self.assertIsNone(choose_check(guide, {"section": "Read the label", "tag": "Older"}, plan)[0])
        self.assertIsNone(choose_check(guide, {"section": "Other", "tag": "Later"}, plan)[0])


if __name__ == "__main__":
    unittest.main()
