"""Thin shared SKU adapter contract. No second inventory, scheduler or model.

Product/override availability remains authoritative. The platform ledger stores
only the two optional lifecycle/error fields alongside existing channel records.
Run outcomes are binary; a failed operation cannot erase a proven sale/listing.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LEDGER = Path("src/data/platform-listings.json")
STATES = ("RAW", "RESEARCHED", "READY_TO_LIST", "LISTED", "SOLD", "FAILED")
PLATFORMS = ("ebay", "facebook_marketplace", "craigslist", "offerup", "nextdoor")
NEXT = dict(zip(STATES[:4], STATES[1:5]))
ERROR = re.compile(r"[a-z_]+:[A-Z][A-Z0-9_]{1,63}$")


def inferred_state(row):
    """Use observed channel receipts; never infer research or listing readiness."""
    state = row.get("pipeline_state")
    if state is not None and state not in STATES:
        raise ValueError("Invalid pipeline_state")
    if state == "SOLD":
        return "SOLD"
    if any(isinstance(row.get(p), dict) and row[p].get("status") == "posted" for p in PLATFORMS):
        return "LISTED"
    return state


def result(row, *, state=None, error=None, observed=False, owner_priced=False):
    """One terminal outcome; mutate only optional SKU metadata.

    Normal adapters advance one stage. Intake may bypass research only after
    validating the owner's explicit asking price and listing facts. Imported,
    verified listing/sale receipts
    may establish LISTED/SOLD directly without inventing the earlier stages.
    For FAILED retain proven LISTED/SOLD so operational errors never hide sales.
    Error values are stable machine codes, never raw provider/buyer text.
    """
    prior = inferred_state(row)
    # Disallow arbitrary transitions and silent overwrites of an existing sale.
    if error is not None:
        if state is not None or not isinstance(error, str) or not ERROR.fullmatch(error):
            raise ValueError("Expected a single sanitized terminal error code")
        row["pipeline_state"] = prior if prior in ("LISTED", "SOLD") else "FAILED"
        row["last_error"] = error
        return "FAILED"
    if state not in STATES[:-1]:
        raise ValueError("Expected a valid successful lifecycle state")
    if prior == "SOLD" and state != "SOLD":
        # A late listing receipt can update the channel record, not undo the sale.
        if observed and state == "LISTED":
            row["pipeline_state"] = "SOLD"
            row.setdefault("last_error", "")
            return "COMPLETED"
        raise ValueError("SOLD is terminal")
    if not (state == prior or (prior is None and state == "RAW") or
            NEXT.get(prior) == state or
            (owner_priced and prior == "RAW" and state == "READY_TO_LIST") or
            (observed and state in ("LISTED", "SOLD"))):
        raise ValueError("Pipeline transition lacks evidence")
    row["pipeline_state"] = state
    row["last_error"] = ""
    return "COMPLETED"


def read_json(path):
    with Path(path).open(encoding="utf-8") as f:
        return json.load(f)


@contextmanager
def ledger_lock(root):
    """No queued waits: one nonblocking checkout-local lock.

    Across independent Actions checkouts the existing non-forced production
    Git push is the compare-and-swap commit; a stale checkout fails, no retry.
    """
    gitdir = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "--absolute-git-dir"], text=True
    ).strip()
    with open(Path(gitdir) / "tf-ledger-adapter.lock", "a") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("ledger:LOCK_BUSY") from None
        yield


def atomic_json(path, data):
    path = Path(path)
    # Temporary file is not a data store; only the original file is committed.
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def sold_products(root):
    """Mirror inventory.ts sold precedence using the existing override + product sources."""
    overrides = read_json(root / "src/data/sold-overrides.json")["items"]
    sold = set()
    for path in sorted((root / "src/content/products").glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        if not raw.startswith("---\n"):
            raise ValueError(f"missing frontmatter: {path.name}")
        parts = raw.split("\n---\n", 1)
        if len(parts) != 2:
            raise ValueError(f"missing frontmatter end: {path.name}")
        fm = parts[0]
        slug = path.stem
        status = re.search(r'^status:\s*["\']?(available|hold|sold)["\']?[^\S\n]*(?:#.*)?$', fm, re.M)
        if not status:
            raise ValueError(f"invalid inventory status: {path.name}")
        item_id = None
        for field in ("listingUrl", "ebayUrl"):
            match = re.search(rf"^{field}:.*?ebay\.com/itm/(\d+)", fm, re.M)
            if match:
                item_id = match.group(1)
                break
        if status.group(1) == "sold" or slug in overrides or (item_id and item_id in overrides):
            sold.add(slug)
    return sold


def reconcile_rows(ledger, sold, only=None):
    """Backfill only proven lifecycle states, never guessed RAW/comps/ready."""
    if ledger.get("version") != 1 or not isinstance(ledger.get("items"), dict):
        raise ValueError("Unsupported existing platform ledger")
    changed = 0
    items = ledger["items"]
    candidates = set(items) | sold
    if only is not None:
        candidates &= set(only)
    for sku in sorted(candidates):
        row = items.get(sku, {})
        before = dict(row)
        if sku in sold:
            if row.get("pipeline_state") != "SOLD":
                result(row, state="SOLD", observed=True)
        elif not row.get("pipeline_state") and inferred_state(row) == "LISTED":
            # The posted receipt already exists; retain its original evidence.
            result(row, state="LISTED", observed=True)
        if before != row:
            items[sku] = row
            changed += 1
    return changed


def reconcile_locked(root, *, only=None, dry=False):
    """Caller already holds the checkout-local ledger lock."""
    root = Path(root)
    ledger = read_json(root / LEDGER)
    known = {p.stem for p in (root / "src/content/products").glob("*.md")}
    if only is not None:
        known &= set(only)
    changed = reconcile_rows(ledger, sold_products(root), known)
    if changed and not dry:
        ledger["items"] = dict(sorted(ledger["items"].items()))
        atomic_json(root / LEDGER, ledger)
    return changed


def reconcile(root=ROOT, *, only=None, dry=False):
    root = Path(root)
    with ledger_lock(root):
        return reconcile_locked(root, only=only, dry=dry)


def reject_parallel_stores(paths):
    """Prevent obvious checked-in parallel operational inventory databases."""
    canonical = {"data/sales/ledger.csv"}
    for name in paths:
        p = Path(name)
        if p.as_posix() in canonical:
            continue
        if p.suffix.lower() in (".json", ".csv", ".db", ".sqlite", ".sqlite3") and (
            re.search(r"(?:^|[-_])(?:inventory|ledger)(?:$|[-_])", p.stem, re.I)
            or p.suffix.lower() in (".db", ".sqlite", ".sqlite3")
        ):
            raise ValueError(f"Parallel inventory/ledger storage forbidden: {p}")


def verify_tracked_stores(root):
    # Git list only tracked paths: ignore temp files, build output and local caches.
    raw = subprocess.check_output(["git", "-C", str(root), "ls-files", "-z"])
    reject_parallel_stores(os.fsdecode(p) for p in raw.split(b"\0") if p)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--dry", action="store_true")
    args = p.parse_args()
    try:
        verify_tracked_stores(args.root)
        count = reconcile(args.root, dry=args.dry)
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"FAILED ledger: {type(exc).__name__}")
        return 1
    print(f"COMPLETED ledger: {count} verified state change(s)" + (" (dry run)" if args.dry else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
