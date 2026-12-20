"""Offline tests through the existing SKU ledger and receipt adapter, no paid calls."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import csv
import tempfile
import unittest
from unittest.mock import patch

from ledger_adapter import (
    LEDGER, atomic_json, inferred_state, ledger_lock, read_json,
    reconcile, reconcile_rows, reject_parallel_stores, result, sold_products,
)
import apply_marketplace_posted as listing
import record_update as sale
import sold_sync


class Transitions(unittest.TestCase):
    def test_all_verified_steps_use_same_row(self):
        row = {}
        for s in ("RAW", "RESEARCHED", "READY_TO_LIST", "LISTED", "SOLD"):
            self.assertEqual(result(row, state=s), "COMPLETED")
            self.assertEqual(row, {"pipeline_state": s, "last_error": ""})
        with self.assertRaises(ValueError):
            result(row, state="RAW")
        self.assertEqual(result(row, state="LISTED", observed=True), "COMPLETED")
        self.assertEqual(row["pipeline_state"], "SOLD")

    def test_failed_early_stage_has_sanitized_terminal_error(self):
        row = {}
        self.assertEqual(result(row, error="research:MISSING_COMPS"), "FAILED")
        self.assertEqual(row, {"pipeline_state": "FAILED", "last_error": "research:MISSING_COMPS"})
        with self.assertRaises(ValueError):
            result(row, state="RESEARCHED")  # no replay or fabricated prior stage
        with self.assertRaises(ValueError):
            result(row, error="private raw provider response")

    def test_known_listing_and_sale_never_erase_business_truth_on_failure(self):
        for state in ("LISTED", "SOLD"):
            row = {"pipeline_state": state, "facebook_marketplace": {"status": "posted"}}
            self.assertEqual(result(row, error="listing:BAD_RECEIPT"), "FAILED")
            self.assertEqual(row["pipeline_state"], state)
            self.assertEqual(row["last_error"], "listing:BAD_RECEIPT")
            self.assertEqual(row["facebook_marketplace"], {"status": "posted"})

    def test_skipping_unverified_stages_fails(self):
        for state in ("RESEARCHED", "READY_TO_LIST", "LISTED", "SOLD"):
            with self.assertRaises(ValueError):
                result({}, state=state)
        self.assertEqual(result({}, state="LISTED", observed=True), "COMPLETED")
        self.assertEqual(result({}, state="SOLD", observed=True), "COMPLETED")

    def test_owner_priced_intake_can_bypass_research_only_from_raw(self):
        row = {}
        result(row, state="RAW")
        with self.assertRaises(ValueError):
            result(row, state="READY_TO_LIST")
        self.assertEqual(result(row, state="READY_TO_LIST", owner_priced=True), "COMPLETED")
        self.assertEqual(row, {"pipeline_state":"READY_TO_LIST","last_error":""})
        for prior in ({}, {"pipeline_state":"FAILED"}, {"pipeline_state":"SOLD"}):
            with self.assertRaises(ValueError):
                result(prior, state="READY_TO_LIST", owner_priced=True)
        with self.assertRaises(ValueError):
            result({"pipeline_state":"RAW"}, state="LISTED", owner_priced=True)

    def test_duplicate_storage_guard_rejects_new_parallel_files(self):
        reject_parallel_stores(["src/data/platform-listings.json", "data/sales/ledger.csv", "src/lib/inventory.ts"])
        for path in ("inventory.json", "data/parallel_inventory.json", "ops/ledger.csv", "state/cache.sqlite"):
            with self.assertRaises(ValueError):
                reject_parallel_stores([path])

    def test_backfill_only_verified_rows(self):
        ledger = {"version": 1, "items": {
            "listed": {"facebook_marketplace": {"status": "posted", "listingId": "123"}},
            "unknown": {"ebay": {"status": "unknown"}},
            "stale": {"facebook_marketplace": {"status": "posted"}},
        }}
        self.assertEqual(reconcile_rows(ledger, {"stale", "sale"}), 3)
        self.assertEqual(ledger["items"]["listed"]["pipeline_state"], "LISTED")
        self.assertNotIn("pipeline_state", ledger["items"]["unknown"])
        self.assertEqual(ledger["items"]["stale"]["pipeline_state"], "SOLD")
        self.assertEqual(ledger["items"]["sale"], {"pipeline_state": "SOLD", "last_error": ""})
        self.assertEqual(reconcile_rows(ledger, {"stale", "sale"}), 0)
        self.assertEqual(ledger["items"]["listed"]["facebook_marketplace"]["listingId"], "123")


class Checkout(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / "src/data").mkdir(parents=True)
        (self.root / "src/content/products").mkdir(parents=True)
        for slug, status, id_ in (("posted", "available", "111"), ("sold", "available", "222"), ("old", "sold", "333"), ("unknown", "hold", "444")):
            (self.root / f"src/content/products/{slug}.md").write_text(
                f'---\ntitle: "{slug}"\nslug: "{slug}"\nprice: 65\nimage: "/assets/{slug}.jpg"\nstatus: "{status}"\nebayUrl: "https://www.ebay.com/itm/{id_}"\n---\nBody\n')
        atomic_json(self.root / "src/data/sold-overrides.json", {"version": 1, "items": {"222": {"soldAt": "2026-12-19"}}})
        atomic_json(self.root / LEDGER, {"version": 1, "items": {
            "posted": {"facebook_marketplace": {"status": "posted"}},
            "sold": {"facebook_marketplace": {"status": "posted"}},
            "orphan": {"facebook_marketplace": {"status": "posted"}},
        }})

    def test_dry_readback_then_atomic_apply_and_replay(self):
        before = (self.root / LEDGER).read_bytes()
        self.assertEqual(reconcile(self.root, dry=True), 3)
        self.assertEqual((self.root / LEDGER).read_bytes(), before)
        self.assertEqual(reconcile(self.root), 3)
        self.assertEqual(reconcile(self.root), 0)
        rows = read_json(self.root / LEDGER)["items"]
        self.assertEqual(rows["posted"]["pipeline_state"], "LISTED")
        self.assertEqual(rows["sold"]["pipeline_state"], "SOLD")
        self.assertEqual(rows["old"]["pipeline_state"], "SOLD")
        self.assertNotIn("pipeline_state", rows["orphan"])
        self.assertNotIn("unknown", rows)

    def test_lock_rejects_second_writer_without_wait_or_mutation(self):
        before = (self.root / LEDGER).read_bytes()
        with ledger_lock(self.root):
            with self.assertRaisesRegex(RuntimeError, "LOCK_BUSY"):
                reconcile(self.root)
        self.assertEqual((self.root / LEDGER).read_bytes(), before)

    def test_invalid_input_never_replaces_ledger(self):
        path = self.root / LEDGER
        path.write_text('{"version": 99, "items": {}}')
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            reconcile(self.root)
        self.assertEqual(path.read_bytes(), before)

    def test_direct_sale_normal_entry_preserves_receipt_and_skips_exact_duplicate(self):
        source = self.root / "verified-update.json"
        source.write_text(json.dumps({"date":"2026-12-19","said":"sold in person","sold":[
            {"slug":"posted","price":65,"where":"Marketplace","payment":"cash","paid":12}
        ]}))
        with patch.object(sale, "ROOT", str(self.root)), patch.object(sys, "argv", ["record_update.py", str(source)]):
            sale.main()
            sale.main()
        rows = read_json(self.root / LEDGER)["items"]
        self.assertEqual(rows["posted"]["pipeline_state"], "SOLD")
        self.assertEqual(rows["posted"]["facebook_marketplace"]["status"], "posted")
        with (self.root / "data/sales/ledger.csv").open() as f:
            receipts = list(csv.DictReader(f))
        self.assertEqual(len(receipts), 1)
        self.assertEqual((receipts[0]["price"],receipts[0]["paid"]),("65","12"))
        self.assertIn("111", read_json(self.root / "src/data/sold-overrides.json")["items"])

    def test_listing_normal_entry_uses_same_row_and_sold_precedence(self):
        ledger = read_json(self.root / LEDGER)
        mapping = {"map": {}}
        input_ = {"posted": [
            {"slug": "posted", "listing_id": "1234567", "date": "2026-12-19"},
            {"slug": "sold", "listing_id": "2222222", "date": "2026-12-19"},
            {"slug": "unknown", "url": "invalid"},
            {"slug": "phantom", "listing_id": "3333333"}]}
        with patch.object(listing, "ROOT", str(self.root)):
            changed, skipped = listing.apply(input_, ledger, mapping, "now", sold_products(self.root))
            again = listing.apply(input_, ledger, mapping, "later", sold_products(self.root))
        self.assertTrue(changed)
        self.assertEqual(len(skipped), 2)
        self.assertEqual(again[0], [])
        rows = ledger["items"]
        self.assertEqual(rows["posted"]["pipeline_state"], "LISTED")
        self.assertEqual(rows["sold"]["pipeline_state"], "SOLD")
        self.assertEqual(rows["unknown"]["pipeline_state"], "FAILED")
        self.assertEqual(rows["unknown"]["last_error"], "listing:INVALID_RECEIPT")
        self.assertNotIn("phantom", rows)
        self.assertEqual(rows["sold"]["facebook_marketplace"]["listingId"], "2222222")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args], text=True).strip()

    def commit(self, message):
        self.git("add", ".")
        self.git("-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def make_branches(self, *, reopen=False, conflict=False):
        # Exact existing shop field names; local fixture never contacts a remote.
        prod = self.commit("production sale")
        self.git("checkout", "-qb", "incoming")
        receipts = {"slug:posted": {"soldAt": "2026-12-19", "source": "local", "qty": 1}}
        if conflict:
            receipts["222"] = {"soldAt": "2026-12-18", "source": "manual", "qty": 1}
        atomic_json(self.root / sold_sync.OVERRIDES, {"version": 1, "items": receipts})
        if reopen:
            path = self.root / "src/content/products/old.md"
            path.write_text(path.read_text().replace('status: "sold"', 'status: "available"'))
        incoming = self.commit("incoming phone receipt from stale base")
        self.git("checkout", "--detach", prod)
        return prod, incoming

    def sync_command(self, operation, ref, *extra):
        return subprocess.run([sys.executable, str(Path(sold_sync.__file__)), "--root",
                               str(self.root), operation, ref, *extra], text=True, capture_output=True)

    def test_sold_sync_normal_entry_preserves_existing_and_new_receipts(self):
        prod, incoming = self.make_branches()
        first = self.sync_command("merge", incoming)
        self.assertEqual(first.returncode, 0, first.stdout)
        self.assertEqual(set(read_json(self.root / sold_sync.OVERRIDES)["items"]), {"222", "posted"})
        self.git("checkout", incoming, "--", str(sold_sync.PRODUCTS))
        self.assertEqual(self.sync_command("verify", prod, "--required-ref", incoming).returncode, 0)
        reconcile(self.root)
        rows = read_json(self.root / LEDGER)["items"]
        self.assertEqual(rows["posted"]["pipeline_state"], "SOLD")
        self.assertEqual(rows["sold"]["pipeline_state"], "SOLD")
        self.assertEqual(rows["old"]["pipeline_state"], "SOLD")
        self.assertEqual(rows["posted"]["facebook_marketplace"]["status"], "posted")
        before = (self.root / sold_sync.OVERRIDES).read_bytes()
        self.assertEqual(self.sync_command("merge", incoming).returncode, 0)
        self.assertEqual((self.root / sold_sync.OVERRIDES).read_bytes(), before)
        self.assertEqual(reconcile(self.root), 0)
        merged = self.commit("verified sale sync")
        self.git("checkout", "--detach", incoming)
        self.assertEqual(self.sync_command("mirror-check", merged).returncode, 0)

    def test_sold_sync_rejects_reopening_product_before_push(self):
        prod, incoming = self.make_branches(reopen=True)
        self.assertEqual(self.sync_command("merge", incoming).returncode, 0)
        self.git("checkout", incoming, "--", str(sold_sync.PRODUCTS))
        failed = self.sync_command("verify", prod)
        self.assertEqual(failed.returncode, 1)
        self.assertIn("SOLD_PRODUCT_REOPENED", failed.stdout)

    def test_sold_sync_mirror_does_not_erase_unsynced_sale(self):
        prod, incoming = self.make_branches()
        self.git("checkout", "--detach", incoming)
        before = (self.root / sold_sync.OVERRIDES).read_bytes()
        failed = self.sync_command("mirror-check", prod)
        self.assertEqual(failed.returncode, 1)
        self.assertIn("SOLD_RECEIPT_LOST_OR_CHANGED", failed.stdout)
        self.assertEqual((self.root / sold_sync.OVERRIDES).read_bytes(), before)
        self.assertEqual(self.git("rev-parse", "HEAD"), incoming)

    def test_sold_sync_conflicting_receipt_fails_without_write(self):
        prod, incoming = self.make_branches(conflict=True)
        before = (self.root / sold_sync.OVERRIDES).read_bytes()
        failed = self.sync_command("merge", incoming)
        self.assertEqual(failed.returncode, 1)
        self.assertIn("CONFLICTING_SOLD_RECEIPT", failed.stdout)
        self.assertEqual((self.root / sold_sync.OVERRIDES).read_bytes(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
