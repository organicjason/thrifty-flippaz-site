#!/usr/bin/env python3
"""Dash's Marketplace postings -> the crosslisting ledger, so posted items leave the to-list.

  python3 scripts/apply_marketplace_posted.py [--dry]

Reads data/marketplace/marketplace-posted.json (written by Dash, Jay's Meta assistant, on main):
{
  "updated": "2026-12-08",
  "posted": [{"slug": "fats-domino-blue-monday-sketch",          # the feed's slug (= sku)
              "url": "https://www.facebook.com/marketplace/item/1898397507806646/",  # or "listing_id"
              "date": "2026-12-08"}],
  "ended":  [{"slug": "...", "url": "...", "date": "...", "why": "deleted / expired"}]   # optional
}
Writes (deterministic; nothing guessed):
  src/data/platform-listings.json  items[slug].facebook_marketplace = posted (or ended), with the listing link.
                                   /ops/local-feed.json carries it, so Dash's to-list and the iPhone
                                   crosslister stop offering the item.
  data/sales/marketplace-map.json  listing id -> slug, so Dash's sold detection finds the shop product.
Unknown slugs or rows with no Marketplace listing id are skipped and printed. Safe to run every time.
"""
import json, os, re, sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
ITEM = re.compile(r"facebook\.com/marketplace/item/(\d+)", re.I)


def load(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except FileNotFoundError:
        return default


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def listing_id(row):
    lid = str(row.get("listing_id") or "").strip()
    if re.fullmatch(r"\d{6,}", lid):
        return lid
    m = ITEM.search(str(row.get("url") or ""))
    return m.group(1) if m else None


def apply(src, ledger, mapping, now):
    products = {n[:-3] for n in os.listdir(P("src/content/products")) if n.endswith(".md")}
    changed, skipped = [], []
    # The last row for a slug wins (posted rows first, then ended), decided before writing, so a slug
    # listed twice (e.g. posted under two listing ids) can't rewrite the ledger on every run.
    final = {}
    for status, rows in (("posted", src.get("posted", [])), ("ended", src.get("ended", []))):
        for row in rows:
            slug, lid = str(row.get("slug") or "").strip(), listing_id(row)
            if slug not in products:
                skipped.append(f"{status}: unknown slug '{slug}'")
                continue
            if not lid:
                skipped.append(f"{status}: {slug} has no Marketplace listing id or /marketplace/item/ link")
                continue
            if status == "posted" and mapping["map"].get(lid) != slug:
                mapping["map"][lid] = slug
                changed.append(f"map: {lid} -> {slug}")
            final.pop(slug, None)
            final[slug] = (status, row, lid)
    for slug, (status, row, lid) in final.items():
        old = ledger["items"].get(slug, {}).get("facebook_marketplace", {})
        rec = {
            "status": status,
            "url": f"https://www.facebook.com/marketplace/item/{lid}/",
            "listingId": lid,
            "postedAt": old.get("postedAt") if old.get("listingId") == lid and old.get("postedAt") else (row.get("date") or None),
            "verifiedAt": now,
            "evidence": ["data/marketplace/marketplace-posted.json (Dash)"],
        }
        if status == "ended" and row.get("why"):
            rec["note"] = str(row["why"])[:200]
        same = {k: v for k, v in old.items() if k != "verifiedAt"} == {k: v for k, v in rec.items() if k != "verifiedAt"}
        if not same:
            ledger["items"].setdefault(slug, {})["facebook_marketplace"] = rec
            changed.append(f"{status}: {slug} ({lid})")
    return changed, skipped


def main():
    dry = "--dry" in sys.argv
    src = load(P("data/marketplace/marketplace-posted.json"), None)
    if not src:
        print("No data/marketplace/marketplace-posted.json: nothing to do.")
        return
    ledger = load(P("src/data/platform-listings.json"), {"version": 1, "items": {}})
    mapping = load(P("data/sales/marketplace-map.json"), {"map": {}})
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    changed, skipped = apply(src, ledger, mapping, now)
    for line in changed:
        print("  +", line)
    for line in skipped:
        print("  ! skipped", line)
    print(f"{len(changed)} ledger change(s), {len(skipped)} skipped")
    if changed and not dry:
        ledger["items"] = dict(sorted(ledger["items"].items()))
        save(P("src/data/platform-listings.json"), ledger)
        save(P("data/sales/marketplace-map.json"), mapping)


if __name__ == "__main__":
    main()
