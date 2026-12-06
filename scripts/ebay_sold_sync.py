"""Sold on eBay -> sold on the site, automatically (AGENTS.md §7).

  python3 scripts/ebay_sold_sync.py [--items data/ebay/items.json] [--dry]

Reads the nightly eBay pull (items.json). Every product that is still "available" on the
site but whose eBay listing reports OUT_OF_STOCK gets an entry in src/data/sold-overrides.json
(the same file the Mark Sold app and Apps Script write). Only that positive eBay signal counts:
a listing that is missing/ended (missing.json) is NOT treated as sold, since it may have been
ended without a sale. Prints what it added; exit code 0 either way.
"""
import argparse, datetime, glob, json, re

ap = argparse.ArgumentParser()
ap.add_argument("--items", default="data/ebay/items.json")
ap.add_argument("--overrides", default="src/data/sold-overrides.json")
ap.add_argument("--dry", action="store_true")
a = ap.parse_args()

items = json.load(open(a.items))
ov = json.load(open(a.overrides))
today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-8))).date().isoformat()
added = []
for f in sorted(glob.glob("src/content/products/*.md")):
    t = open(f, encoding="utf-8").read()
    m = re.search(r"ebay\.com/itm/(\d+)", t)
    if not m or 'status: "available"' not in t:
        continue
    iid = m.group(1)
    if iid in ov["items"]:
        continue
    av = ((items.get(iid) or {}).get("estimatedAvailabilities") or [{}])[0]
    if av.get("estimatedAvailabilityStatus") != "OUT_OF_STOCK":
        continue
    slug = f.split("/")[-1][:-3]
    ov["items"][iid] = {"soldAt": today, "source": "ebay-audit", "qty": 1,
                        "note": f"{slug}: eBay Browse API reports OUT_OF_STOCK (nightly audit {today}); marked sold automatically"}
    added.append(f"{slug} (eBay {iid})")

if added and not a.dry:
    with open(a.overrides, "w", encoding="utf-8") as fh:
        json.dump(ov, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
print(("marked sold: " + ", ".join(added)) if added else "no new eBay sales to mark")
