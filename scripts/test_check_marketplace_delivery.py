#!/usr/bin/env python3
"""Offline tests for check_marketplace_delivery.py and the apply step it re-runs (#164).

  python3 scripts/test_check_marketplace_delivery.py
"""
import copy, json, os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import apply_marketplace_posted as amp  # noqa: E402
import check_marketplace_delivery as qc  # noqa: E402

PRODUCTS = {"tripod", "churn", "medals"}
NOW = "2026-12-15T00:00:00Z"
LINK = qc.LINK


def row(slug, lid, date="2026-12-14", **kw):
    return {"slug": slug, "listing_id": lid, "url": LINK.format(lid), "date": date, **kw}


def applied(src):
    """Ledger + map exactly as the apply step leaves them."""
    ledger, mapping = {"version": 1, "items": {}}, {"map": {}}
    amp.apply(src, ledger, mapping, NOW)
    return ledger, mapping


class Base(unittest.TestCase):
    def setUp(self):
        self._listdir = amp.os.listdir
        amp.os.listdir = lambda p: [s + ".md" for s in PRODUCTS] if p.endswith("products") else self._listdir(p)

    def tearDown(self):
        amp.os.listdir = self._listdir

    def run_qc(self, src, ledger=None, mapping=None, feed=None):
        if ledger is None:
            ledger, mapping = applied(src)
        return qc.check(src, ledger, mapping, PRODUCTS, feed, NOW)

    def codes(self, checks, status):
        return sorted({c["code"] for c in checks if c["status"] == status})


class DeliveryQC(Base):
    def test_correct_delivery_all_pass(self):
        src = {"posted": [row("tripod", "1111111"), row("churn", "2222222")]}
        checks, worst = self.run_qc(src)
        self.assertEqual(worst, "ok")
        self.assertEqual(self.codes(checks, "critical"), [])

    def test_ledger_wrong_listing_id_is_critical(self):
        src = {"posted": [row("tripod", "1111111")]}
        ledger, mapping = applied(src)
        ledger["items"]["tripod"]["facebook_marketplace"]["listingId"] = "9999999"
        checks, worst = self.run_qc(src, ledger, mapping)
        self.assertEqual(worst, "critical")
        self.assertIn("ledger_status", self.codes(checks, "critical"))

    def test_map_mismatch_is_critical(self):
        src = {"posted": [row("tripod", "1111111")]}
        ledger, mapping = applied(src)
        mapping["map"]["1111111"] = "churn"
        checks, worst = self.run_qc(src, ledger, mapping)
        self.assertEqual(worst, "critical")
        self.assertIn("map_match", self.codes(checks, "critical"))

    def test_missing_ledger_record_is_critical_and_retry_dirty(self):
        src = {"posted": [row("tripod", "1111111")]}
        checks, worst = self.run_qc(src, {"version": 1, "items": {}}, {"map": {}})
        self.assertEqual(worst, "critical")
        self.assertIn("retry_clean", self.codes(checks, "critical"))

    def test_same_slug_two_listing_ids_is_duplicate(self):
        src = {"posted": [row("tripod", "1111111"), row("tripod", "3333333")]}
        checks, worst = self.run_qc(src)
        self.assertEqual(worst, "critical")
        self.assertEqual(self.codes(checks, "critical"), ["duplicate_slug"])

    def test_one_listing_id_two_slugs_is_duplicate(self):
        src = {"posted": [row("tripod", "1111111"), row("churn", "1111111")]}
        checks, _ = self.run_qc(src)
        self.assertIn("duplicate_id", self.codes(checks, "critical"))

    def test_unknown_slug_and_missing_id_are_warnings(self):
        src = {"posted": [row("nope", "1111111"), {"slug": "churn", "url": "https://example.com/x"}]}
        checks, worst = self.run_qc(src)
        self.assertEqual(worst, "warning")
        self.assertEqual(self.codes(checks, "warning"), ["unknown_row"])

    def test_posted_then_ended_expects_ended(self):
        src = {"posted": [row("tripod", "1111111")], "ended": [row("tripod", "1111111", why="deleted")]}
        checks, worst = self.run_qc(src)
        self.assertEqual(worst, "ok")

    def test_feed_status_pass_mismatch_and_missing(self):
        src = {"posted": [row("tripod", "1111111"), row("churn", "2222222")]}
        good = {"platforms": {"facebook_marketplace": {"status": "posted", "url": LINK.format("1111111")}}}
        bad = {"platforms": {"facebook_marketplace": {"status": "unknown"}}}
        checks, worst = self.run_qc(src, feed={"tripod": good, "churn": bad})
        self.assertEqual(worst, "critical")
        feed = [c for c in checks if c["code"] == "feed_status"]
        self.assertEqual(sorted(c["status"] for c in feed), ["critical", "pass"])
        checks, worst = self.run_qc(src, feed={"tripod": good})
        self.assertEqual(worst, "warning")


class ApplyIdempotent(Base):
    def test_duplicate_slug_does_not_rewrite_every_run(self):
        src = {"posted": [row("tripod", "1111111"), row("tripod", "3333333")]}
        ledger, mapping = applied(src)
        self.assertEqual(ledger["items"]["tripod"]["facebook_marketplace"]["listingId"], "3333333")
        self.assertEqual(mapping["map"], {"1111111": "tripod", "3333333": "tripod"})
        changed, _ = amp.apply(src, copy.deepcopy(ledger), copy.deepcopy(mapping), "2026-12-16T00:00:00Z")
        self.assertEqual(changed, [])

    def test_map_only_change_is_reported(self):
        src = {"posted": [row("tripod", "1111111")]}
        ledger, mapping = applied(src)
        del mapping["map"]["1111111"]
        changed, _ = amp.apply(src, ledger, mapping, NOW)
        self.assertEqual(changed, ["map: 1111111 -> tripod"])


class Alerts(Base):
    def fails(self):
        src = {"posted": [row("tripod", "1111111"), row("tripod", "3333333")]}
        checks, _ = self.run_qc(src)
        return qc.fingerprints(checks)

    def test_posts_once_per_fingerprint(self):
        posted, existing = [], []

        def api(args, stdin=None):
            if stdin is None:
                return json.dumps(existing)
            body = json.loads(stdin)["body"]
            posted.append(body)
            existing.append(body)
            return "{}"

        fails = self.fails()
        self.assertEqual([fp for fp, _ in fails], ["MARKETPLACE-QC:tripod:duplicate_slug"])
        self.assertEqual(len(qc.post_alerts(fails, 5, {}, "o/r", api)), 1)
        self.assertEqual(len(qc.post_alerts(fails, 5, {}, "o/r", api)), 0)  # unchanged failure: no repeat
        self.assertEqual(len(posted), 1)
        self.assertIn("MARKETPLACE-QC:tripod:duplicate_slug", posted[0])

    def test_reads_every_page_of_comments(self):
        fp = "MARKETPLACE-QC:tripod:duplicate_slug"
        pages = {1: ["x"] * 100, 2: [f"old alert {fp}"]}

        def api(args, stdin=None):
            if stdin is not None:
                raise AssertionError("must not post: fingerprint is on page 2")
            return json.dumps(pages.get(int(args[0].split("&page=")[1]), []))

        self.assertEqual(qc.post_alerts(self.fails(), 5, {}, "o/r", api), [])

    def fake_issue(self, existing):
        posted = []

        def api(args, stdin=None):
            if stdin is None:
                return json.dumps(existing)
            body = json.loads(stdin)["body"]
            posted.append(body)
            existing.append(body)
            return "{}"
        return api, posted

    def test_recovery_posted_once_then_realert(self):
        existing = []
        api, posted = self.fake_issue(existing)
        fp = "MARKETPLACE-QC:tripod:duplicate_slug"
        self.assertEqual(qc.sync_alerts(self.fails(), 5, {}, "o/r", api), ([fp], []))
        self.assertEqual(qc.sync_alerts([], 5, {"syncRunId": "9"}, "o/r", api), ([], [fp]))
        self.assertTrue(posted[-1].startswith("**Marketplace QC recovered** `" + fp + "`"))
        self.assertIn("Sync run: 9", posted[-1])
        self.assertEqual(qc.sync_alerts([], 5, {}, "o/r", api), ([], []))  # no repeat recovery
        self.assertEqual(qc.sync_alerts(self.fails(), 5, {}, "o/r", api), ([fp], []))  # fails again: alerts again
        self.assertEqual(len(posted), 3)

    def test_summary_mention_never_triggers_recovery(self):
        fp = "MARKETPLACE-QC:tripod:duplicate_slug"
        existing = [f"Nightly: found `{fp}`"]
        api, posted = self.fake_issue(existing)
        self.assertEqual(qc.sync_alerts([], 5, {}, "o/r", api), ([], []))
        self.assertEqual(qc.sync_alerts(self.fails(), 5, {}, "o/r", api), ([], []))  # already reported
        existing.append(f"**Marketplace QC critical** `{fp}`\n- Item: tripod")
        existing.append(f"Summary after the fix still names {fp}")
        self.assertEqual(qc.sync_alerts([], 5, {}, "o/r", api), ([], [fp]))
        self.assertEqual(posted, [existing[-1]])


if __name__ == "__main__":
    unittest.main(verbosity=1)
