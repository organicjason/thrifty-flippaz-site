import json
import unittest
from datetime import date

from history import ROOT, build, drive_scan, read

BIBLE = read(ROOT / "config/story_bible.json")
DAY = date(2026, 12, 14)


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.scan = dict(media={"rack": "source.MOV", "other": "source.MOV",
                                "a": "1.jpg", "b": "2.jpg", "search": "screen.png"},
                         indexes=[], graphs={}, plans={})
        for i, key in enumerate(("rack", "other")):
            self.scan["indexes"].append(dict(id=key, sha256=key, captured=1797196121 + i,
                                              routing={"series": "The_Hunt"}))
        self.trip = dict(id="old", date="2026-09-04", story="trip", evidence="log",
                         media=[dict(id="rack", role="context"), dict(id="search", role="research", unit="a")],
                         units={"a": {"paid_cents": 700}, "b": {"paid_cents": 700}})
        self.listing = dict(id="new", date="2026-12-13", story="listing", evidence="ledger",
                            units={k: dict(slug="sku-" + k, ebay=k) for k in "ab"},
                            media=[dict(id=k, role="product", unit=k) for k in "ab"])

    def replay(self, **kwargs):
        return build(self.scan, [self.listing, self.trip, self.trip], DAY, BIBLE,
                     active={"sku-a", "sku-b"}, **kwargs)

    def test_only_one_sold_across_months(self):
        out = self.replay(sales=[dict(slug="sku-a", price=25, date="2026-12-14")], posted={})
        self.assertEqual(out["week"], ["new", "sale/a"])
        self.assertEqual(out["units"]["a"]["events"], ["old", "new"])
        self.assertNotIn("shipping", out["units"]["a"]["sale"])
        sold = [o for o in out["outputs"] if o["series"] == "What_Sold"]
        self.assertEqual(sold[0]["sources"], ["a", "rack"])
        ads = [o for o in out["outputs"] if o["content_type"] == "the_shop"]
        self.assertEqual([(o["subject"], o["stage"], o["sources"]) for o in ads], [("b", "review", ["b"])])

    def test_holds_and_overrides(self):
        out = self.replay(holds=["a", "b"], overrides={"b": {"soldAt": "2026-12-12"}})
        self.assertEqual(out["units"]["b"]["status"], "sold")
        self.assertEqual(out["units"]["a"]["status"], "hold")
        self.assertFalse(any(o["stage"] == "review" for o in out["outputs"] if o["content_type"] == "the_shop"))

    def test_candidate_is_not_product(self):
        self.listing["media"][0]["role"] = "candidate"
        out = self.replay(posted={})
        self.assertFalse(out["units"]["a"]["product"])
        self.assertEqual(out["candidate_links"][0]["unit"], "a")

    def test_ambiguous_listing(self):
        self.listing["units"]["b"]["slug"] = "sku-a"
        with self.assertRaises(ValueError):
            self.replay()

    def test_conflicting_event(self):
        self.listing["id"] = "old"
        with self.assertRaises(ValueError):
            self.replay()

    def test_post_receipts_and_missing_log(self):
        out = self.replay(posted={"sku-a": {"fb_id": "receipt"}, "sold-prices-sku-b": {"media_id": "ig"}})
        for result in (out, self.replay()):
            self.assertTrue(all(o["stage"] == "hold" for o in result["outputs"] if o["content_type"] == "the_shop"))

    def test_same_filename_different_id(self):
        self.scan["plans"]["legacy"] = dict(shots=[dict(src="source.MOV")])
        self.scan["plans"]["saved"] = dict(shots=[dict(src="source.MOV")],
            studio=dict(sources={"source.MOV": dict(id="rack", sha256="rack")}))
        out = self.replay()
        self.assertEqual(out["unresolved"], [["legacy", 0]])
        self.assertEqual(len(out["assets"]["rack"]["edits"]), 1)
        self.assertFalse(out["assets"]["other"]["edits"])
        self.assertEqual(out["pending"]["2026-12-13"], ["other"])
        self.assertFalse(out["units"]["a"]["receipts"])

    def test_week_includes_only_context(self):
        self.trip["date"] = "2026-12-12"
        out = self.replay()
        self.assertEqual(out, self.replay())
        recap = [o for o in out["outputs"] if o["subject"].startswith("week/")]
        self.assertEqual(recap[0]["sources"], ["rack"])

    def test_unlinked_and_private(self):
        self.scan["indexes"][0]["routing"]["private"] = True
        out = build(self.scan, [self.trip], DAY, BIBLE)
        self.assertFalse(out["units"]["a"]["context"])
        self.assertEqual(out["units"]["a"]["status"], "unlinked")

    def test_read_only_drive_adapter(self):
        class Drive:
            root = 'tf:'
            def inventory(inner):
                inner.known = {"02_INDEXED_VAULT/_pipeline/story-events-01.json": {"Size": 300},
                               "01_RAW_INTAKE/photo.jpg": {"ID": "photo"}}

            def remote(inner, path):
                return path

            def rc(inner, cmd, *args):
                self.assertIn(cmd, ("cat", "lsjson"))
                return json.dumps({"events": [self.trip]} if cmd == "cat" else [])

        scan = drive_scan(Drive())
        self.assertEqual(scan["events"], [self.trip])
        self.assertEqual(scan["media"]["photo"], "photo.jpg")


if __name__ == "__main__":
    unittest.main()
