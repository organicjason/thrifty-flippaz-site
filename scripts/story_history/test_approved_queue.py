"""#264 acceptance tests for the approved queue (dry run only)."""
import copy
import json
import unittest
from datetime import date

from approved_queue import approve, plan
from history import ROOT, build, read

BIBLE = read(ROOT / "config/story_bible.json")
DAY = date(2026, 12, 14)


class ApprovedQueue(unittest.TestCase):
    def setUp(self):
        self.scan = dict(media={"rack": "r.MOV", "a": "1.jpg", "a2": "1b.jpg", "b": "2.jpg", "shot": "s.png"},
                         indexes=[], graphs={}, plans={})
        for key in ("rack", "a", "a2", "b", "shot"):
            self.scan["indexes"].append(dict(id=key, sha256="h-" + key, captured=1797196121,
                                              routing={"series": "The_Hunt", "private": key == "shot"}))
        self.listing = dict(id="new", date="2026-12-13", story="listing", evidence="ledger",
                            units={k: dict(slug="sku-" + k, ebay=k) for k in "ab"},
                            media=[dict(id="a", role="product", unit="a"), dict(id="a2", role="product", unit="a"),
                                   dict(id="b", role="product", unit="b"), dict(id="rack", role="context")])

    def history(self, **kw):
        kw.setdefault("posted", {})
        kw.setdefault("active", {"sku-a", "sku-b"})
        return json.loads(json.dumps(build(self.scan, [self.listing], DAY, BIBLE, **kw), default=list))

    def queue(self, *entries):
        return dict(version=1, approvals=list(entries))

    def shop_a(self, h, caption="Wool coat, $48.", media=("a", "a2"), on="2026-12-14"):
        return approve(h, "a", "instagram", "shop", caption, list(media), "Jay", on)

    def test_ready_and_replay_identical(self):
        h = self.history()
        q = self.queue(self.shop_a(h))
        first = plan(q, h, {}, DAY)
        self.assertEqual([r["id"] for r in first["ready"]], ["shop:a:instagram"])
        self.assertEqual(first, plan(copy.deepcopy(q), self.history(), {}, DAY))

    def test_sale_between_approval_and_dispatch(self):
        entry = self.shop_a(self.history())
        later = self.history(sales=[dict(slug="sku-a", price=60, date="2026-12-14")])
        self.assertEqual(plan(self.queue(entry), later, {}, DAY)["held"][0]["reason"], "sold")

    def test_hold_after_approval(self):
        entry = self.shop_a(self.history())
        self.assertEqual(plan(self.queue(entry), self.history(holds=["a"]), {}, DAY)["held"][0]["reason"], "hold")

    def test_edited_caption_or_reordered_carousel(self):
        h = self.history()
        edited = dict(self.shop_a(h), caption="Wool coat, $40.")
        swapped = self.shop_a(h)
        swapped["media"] = list(reversed(swapped["media"]))
        for e in (edited, swapped):
            self.assertEqual(plan(self.queue(e), h, {}, DAY)["held"][0]["reason"], "content changed after approval")

    def test_changed_source_hash(self):
        entry = self.shop_a(self.history())
        self.scan["indexes"][1]["sha256"] = "h-a-reexported"
        self.assertEqual(plan(self.queue(entry), self.history(), {}, DAY)["held"][0]["reason"],
                         "source changed after approval")

    def test_receipts_suppress_including_legacy(self):
        h = self.history()
        q = self.queue(self.shop_a(h))
        for key in ("shop:a:instagram", "sku-a", "sold-prices-sku-a"):
            self.assertEqual(plan(q, h, {key: {"media_id": "1"}}, DAY)["held"][0]["reason"], "already posted")
        self.assertEqual(plan(q, h, None, DAY)["held"][0]["reason"], "missing posting history")

    def test_absent_vs_malformed_queue(self):
        h = self.history()
        self.assertEqual(plan(None, h, {}, DAY)["mode"], "control")
        bad = self.queue(dict(self.shop_a(h), approved_on="yesterday"), self.shop_a(self.history()))
        for q in ("malformed", {"approvals": []}, bad):
            out = plan(q, h, {}, DAY)
            self.assertEqual((out["mode"], out["ready"]), ("hold", []))

    def test_seven_day_boundary(self):
        h = self.history()
        self.assertTrue(plan(self.queue(self.shop_a(h, on="2026-12-08")), h, {}, DAY)["ready"])
        self.assertEqual(plan(self.queue(self.shop_a(h, on="2026-12-07")), h, {}, DAY)["held"][0]["reason"],
                         "outside window")
        self.assertEqual(plan(self.queue(self.shop_a(h, on="2026-12-15")), h, {}, DAY)["held"][0]["reason"],
                         "outside window")

    def test_only_product_photos_in_shop(self):
        h = self.history()
        e = self.shop_a(h)
        e["media"] = e["media"] + [dict(id="rack", sha256="h-rack")]
        from approved_queue import digest
        e["digest"] = digest(e["subject"], e["channel"], e["purpose"], e["caption"], e["media"],
                             e["approved_by"], e["approved_on"])
        self.assertIn(plan(self.queue(e), h, {}, DAY)["held"][0]["reason"],
                      ("source not routed for this output", "only product photos can show the item"))

    def test_private_source_never_posts(self):
        self.listing["media"].append(dict(id="shot", role="product", unit="a"))
        h = self.history()
        self.assertNotIn("shot", h["units"]["a"]["product"])
        e = self.shop_a(h)
        e["media"].append(dict(id="shot", sha256="h-shot"))
        from approved_queue import digest
        e["digest"] = digest(e["subject"], e["channel"], e["purpose"], e["caption"], e["media"],
                             e["approved_by"], e["approved_on"])
        self.assertEqual(plan(self.queue(e), h, {}, DAY)["held"][0]["reason"], "private or unknown source")

    def test_what_sold_needs_verified_transaction(self):
        h = self.history(overrides={"sku-a": {"soldAt": "2026-12-13"}})
        with self.assertRaises(ValueError):    # history holds it ("verify transaction"), so it can't be approved
            approve(h, "a", "instagram", "what_sold", "Sold.", ["a"], "Jay", "2026-12-14")
        sold = self.history(sales=[dict(slug="sku-a", price=60, date="2026-12-13")])
        e = approve(sold, "a", "instagram", "what_sold", "Sold.", ["a"], "Jay", "2026-12-14")
        self.assertTrue(plan(self.queue(e), sold, {}, DAY)["ready"])
        self.assertEqual(plan(self.queue(e), h, {}, DAY)["held"][0]["reason"], "history: verify transaction")
        self.assertEqual(plan(self.queue(e), sold, {"sold-sku-a": {"media_id": "9"}}, DAY)["held"][0]["reason"],
                         "already posted")

    def test_exact_destination_and_revocation(self):
        from approved_queue import poster_queue
        h=self.history()
        h["assets"]["a"]["sha256"]="d"*64
        q=dict(id="sku-a",kind="item",caption="Coat",image_url="https://example.org/a.jpg")
        e=approve(h,"a","instagram","shop","Coat",["a"],"Jay","2026-12-14",destination=q)
        def export(entry, item=q):
            return poster_queue(self.queue(entry),h,{},DAY,{"sku-a":item})["approvals"]
        self.assertEqual(export(e)[0]["media"][0]["id"],q["image_url"])
        self.assertFalse(export(dict(e,revoked=True)))
        self.assertFalse(export(e,dict(q,caption="Other")))
        self.assertFalse(export(e,dict(q,image_url="https://example.org/b.jpg")))
        self.assertFalse(export(self.shop_a(h)))
        h["units"]["a"]["status"]="sold"
        self.assertFalse(export(e))

    def test_no_caption_or_approver(self):
        h = self.history()
        for e in (self.shop_a(h, caption=" "), approve(h, "a", "instagram", "shop", "x", ["a"], "", "2026-12-14")):
            self.assertEqual(plan(self.queue(e), h, {}, DAY)["held"][0]["reason"], "no approved caption")

    def test_duplicate_approval(self):
        h = self.history()
        out = plan(self.queue(self.shop_a(h), self.shop_a(h, caption="Other caption.")), h, {}, DAY)
        self.assertEqual((len(out["ready"]), out["held"][0]["reason"]), (1, "duplicate approval"))

    # Codex regressions on 2127850 (#264)
    def test_edited_receipt_id_cannot_bypass_posted(self):
        h = self.history()
        e = dict(self.shop_a(h), id="changed")
        self.assertEqual(plan(self.queue(e), h, {}, DAY)["held"][0]["reason"], "receipt id mismatch")
        good = self.shop_a(h)
        self.assertEqual(plan(self.queue(good), h, {"shop:a:instagram": {"media_id": "1"}}, DAY)["held"][0]["reason"],
                         "already posted")

    def test_missing_approver_or_bad_types_hold_the_queue(self):
        h = self.history()
        for field, value in (("approved_by", None), ("purpose", []), ("caption", 5), ("id", None)):
            out = plan(self.queue(dict(self.shop_a(h), **{field: value})), h, {}, DAY)
            self.assertEqual((out["mode"], out["ready"]), ("hold", []), field)

    def test_revived_date_or_changed_approver_breaks_digest(self):
        h = self.history()
        old = self.shop_a(h, on="2026-11-01")
        for change in (dict(approved_on="2026-12-14"), dict(approved_by="Someone")):
            self.assertEqual(plan(self.queue(dict(old, **change)), h, {}, DAY)["held"][0]["reason"],
                             "content changed after approval")

    def test_duplicate_media_in_carousel(self):
        h = self.history()
        e = self.shop_a(h, media=("a", "a"))
        self.assertEqual(plan(self.queue(e), h, {}, DAY)["held"][0]["reason"], "duplicate media")

    # Codex regressions on 4da41c0 (#264)
    def test_cli_omitted_vs_null_queue(self):
        import subprocess, sys, tempfile
        from pathlib import Path
        script = Path(__file__).with_name("approved_queue.py")
        with tempfile.TemporaryDirectory() as d:
            hist, null = Path(d, "h.json"), Path(d, "q.json")
            hist.write_text(json.dumps(self.history()))
            null.write_text("null")
            run = lambda *extra: json.loads(subprocess.run(
                [sys.executable, str(script), "--history", str(hist), "--as-of", "2026-12-14", *extra],
                check=True, capture_output=True, text=True).stdout)
            self.assertEqual(run()["mode"], "control")
            self.assertEqual(run("--queue", str(Path(d, "missing.json")))["mode"], "control")
            self.assertEqual(run("--queue", str(null))["mode"], "hold")

    def test_strict_version_type(self):
        h = self.history()
        for v in (True, 1.0, "1"):
            out = plan(dict(version=v, approvals=[self.shop_a(h)]), h, {}, DAY)
            self.assertEqual((out["mode"], out["ready"]), ("hold", []), v)

    def test_distinct_ids_identical_bytes(self):
        self.scan["indexes"][2]["sha256"] = "h-a"          # a2 is a byte copy of a
        h = self.history()
        self.assertEqual(plan(self.queue(self.shop_a(h)), h, {}, DAY)["held"][0]["reason"], "duplicate media")


if __name__ == "__main__":
    unittest.main()
