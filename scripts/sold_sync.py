"""Monotonic sold receipt handoff using the existing overrides and inventory."""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

from ledger_adapter import atomic_json, sold_products

OVERRIDES = Path("src/data/sold-overrides.json")
PRODUCTS = Path("src/content/products")
ROOT = Path(__file__).resolve().parents[1]


def normalize(data):
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("items"), dict):
        raise ValueError("INVALID_SOLD_RECORDS")
    items = {}
    for key, receipt in data["items"].items():
        # Old phone app used slug:<slug>; the storefront expects the raw slug.
        canonical = key.removeprefix("slug:")
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", canonical) or not isinstance(receipt, dict):
            raise ValueError("INVALID_SOLD_RECORD")
        date = receipt.get("soldAt")
        if not isinstance(date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            raise ValueError("INVALID_SOLD_DATE")
        dt.date.fromisoformat(date)
        if receipt.get("source") not in (None, "ebay-email", "local", "manual"):
            raise ValueError("INVALID_SOLD_SOURCE")
        if canonical in items and items[canonical] != receipt:
            raise ValueError("CONFLICTING_SOLD_RECEIPT")
        items[canonical] = receipt
    return {"version": 1, "items": items}


def from_ref(root, ref):
    return normalize(json.loads(subprocess.check_output(
        ["git", "-C", str(root), "show", f"{ref}:{OVERRIDES.as_posix()}"])))


def from_worktree(root):
    return normalize(json.loads((root / OVERRIDES).read_text(encoding="utf-8")))


def union(existing, incoming):
    result = dict(existing["items"])
    for key, receipt in incoming["items"].items():
        if key in result and result[key] != receipt:
            raise ValueError("CONFLICTING_SOLD_RECEIPT")
        result[key] = receipt
    return {"version": 1, "items": result}


def merge(root, source):
    path = root / OVERRIDES
    original = json.loads(path.read_text(encoding="utf-8"))
    merged = union(normalize(original), from_ref(root, source))
    if merged != original:
        atomic_json(path, merged)
    return len(merged["items"])


def sold_at_ref(root, ref):
    """Use the existing inventory parser against a read-only pinned Git tree."""
    raw = subprocess.check_output(["git", "-C", str(root), "archive", "--format=tar",
                                  ref, str(OVERRIDES), str(PRODUCTS)])
    with tempfile.TemporaryDirectory() as temp:
        snapshot = Path(temp)
        (snapshot / PRODUCTS).mkdir(parents=True)
        (snapshot / OVERRIDES.parent).mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
            for member in archive.getmembers():
                path = Path(member.name)
                if not member.isfile() or not (path == OVERRIDES or
                         (path.parent == PRODUCTS and path.suffix == ".md")):
                    continue
                (snapshot / path).write_bytes(archive.extractfile(member).read())
        atomic_json(snapshot / OVERRIDES, from_worktree(snapshot))
        return sold_products(snapshot)


def require_contains(prior, current):
    if any(current["items"].get(key) != value for key, value in prior["items"].items()):
        raise ValueError("SOLD_RECEIPT_LOST_OR_CHANGED")


def verify(root, before, required_ref=None):
    current = from_worktree(root)
    require_contains(from_ref(root, before), current)
    if required_ref is not None:
        require_contains(from_ref(root, required_ref), current)
    # A stale product file may have status=sold even without an override.
    if not sold_at_ref(root, before).issubset(sold_products(root)):
        raise ValueError("SOLD_PRODUCT_REOPENED")


def mirror_check(root, production):
    # Do not overwrite main when a new owner/email receipt is still in transit.
    require_contains(from_ref(root, "HEAD"), from_ref(root, production))
    if not sold_at_ref(root, "HEAD").issubset(sold_at_ref(root, production)):
        raise ValueError("UNSYNCED_SOLD_PRODUCT")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("operation", choices=("merge", "verify", "mirror-check"))
    parser.add_argument("ref")
    parser.add_argument("--required-ref")
    args = parser.parse_args()
    try:
        if args.operation == "merge":
            count = merge(args.root, args.ref)
            print(f"COMPLETED sold-sync: merged {count} existing/verified receipts")
        elif args.operation == "verify":
            verify(args.root, args.ref, args.required_ref)
            print("COMPLETED sold-sync: no sold receipt or product reopened")
        else:
            mirror_check(args.root, args.ref)
            print("COMPLETED sold-sync: no unsynced sold receipt on main")
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError, tarfile.TarError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) and re.fullmatch(r"[A-Z_]+", str(exc)) else type(exc).__name__
        print(f"FAILED sold-sync: {reason}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
