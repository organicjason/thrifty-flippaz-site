"""eBay stock conflict -> availability hold on the site (AGENTS.md §7, issue #137).

  python3 scripts/ebay_hold_sync.py [--items data/ebay/items.json] [--dry]

Reads the nightly eBay pull (items.json). Every product that is still "available" on the
site but whose eBay listing reports OUT_OF_STOCK goes on src/data/availability-holds.json:
the shop shows "Temporarily unavailable", hides buy/offer buttons and drops it from the
for-sale, social and sold feeds. It is NOT marked sold: a sale is recorded only from a
completed eBay order or Jay's word (sold-overrides.json via record_update.py / Mark Sold).

Never removes a hold (a restock is listed in audit.md for a person to verify). An empty or
missing pull changes nothing. Prints what it added; exit code 0 either way.
"""
import argparse, glob, json, os, re

ap = argparse.ArgumentParser()
ap.add_argument("--items", default="data/ebay/items.json")
ap.add_argument("--overrides", default="src/data/sold-overrides.json")
ap.add_argument("--holds", default="src/data/availability-holds.json")
ap.add_argument("--dry", action="store_true")
a = ap.parse_args()

items = json.load(open(a.items)) if os.path.exists(a.items) else {}
if not items:
    raise SystemExit("no eBay data: holds unchanged")
ov = json.load(open(a.overrides)).get("items", {})
holds = json.load(open(a.holds)) if os.path.exists(a.holds) else {"itemIds": []}
held = set(holds["itemIds"])
added = []
for f in sorted(glob.glob("src/content/products/*.md")):
    t = open(f, encoding="utf-8").read()
    fm = t.split("---", 2)[1] if t.startswith("---") else t
    m = re.search(r"^(?:listingUrl|ebayUrl):[^\n]*?ebay\.com/itm/(\d+)", fm, re.M) or re.search(r"ebay\.com/itm/(\d+)", fm)
    if not m or 'status: "available"' not in fm:
        continue
    iid, slug = m.group(1), os.path.basename(f)[:-3]
    if iid in ov or slug in ov or iid in held:
        continue
    av = ((items.get(iid) or {}).get("estimatedAvailabilities") or [{}])[0]
    if av.get("estimatedAvailabilityStatus") != "OUT_OF_STOCK":
        continue
    holds["itemIds"].append(iid); held.add(iid)
    added.append(f"{slug} (eBay {iid})")

if added and not a.dry:
    with open(a.holds, "w", encoding="utf-8") as fh:
        json.dump(holds, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
print(("held (eBay out of stock, no sale recorded): " + ", ".join(added)) if added else "no new eBay stock conflicts")
