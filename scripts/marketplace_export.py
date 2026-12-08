"""Build a Facebook Marketplace bulk-upload spreadsheet from the site.

Reads dist/feeds/instagram.json (run `npm run build` first), skips items already
on Marketplace (data/marketplace/already-listed.txt, or marketplaceUrl in the item),
and writes:
  data/marketplace/marketplace_bulk_N.xlsx -> upload (50 per file) at facebook.com/marketplace/create/bulk
                                            ("Upload a spreadsheet")
  data/marketplace/photos.json           -> item id, title, photo URL, for adding photos
Facebook's bulk upload takes text only; photos are added per draft afterwards.
"""
import csv, glob, json, os, re
from openpyxl import Workbook

OUT = "data/marketplace"
# Facebook Marketplace prohibits drug-related and nude imagery (Jay: these designs are eBay-only).
# One list, shared with Dash's daily picks.
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from marketplace_picks import RESTRICTED

COND = [("like new", "Used - Like New"), ("excellent", "Used - Like New"), ("new", "New"),
        ("very good", "Used - Good"), ("good", "Used - Good"), ("fair", "Used - Fair")]

def listed_ids():
    ids = {l.strip() for l in open(f"{OUT}/already-listed.txt") if l.strip() and not l.startswith("#")}
    for f in glob.glob("src/content/products/*.md"):
        head = open(f).read().split("---")[1]
        if re.search(r'^marketplaceUrl:\s*"?https?://', head, re.M):
            ids.add(os.path.basename(f)[:-3])
    return ids

def main():
    queue = json.load(open("dist/feeds/instagram.json"))
    skip = listed_ids()
    rows, photos = [], []
    for x in queue:
        if x["id"] in skip or RESTRICTED.search(x["caption"].split("\n")[0]):
            continue
        lines = x["caption"].split("\n")
        title = lines[0].split(" — for sale in Santa Cruz")[0][:150]
        body = [l for l in lines[1:] if not l.startswith("#") and not l.startswith("Shop it:")]
        desc = re.sub(r"\n{3,}", "\n\n", "\n".join(body)).strip()[:4900]
        c = next((l for l in lines if l.startswith("Condition:")), "").lower().split("—")[0]
        cond = next((v for k, v in COND if k in c), "Used - Good")
        rows.append({"TITLE": title, "PRICE": int(round(float(x.get("price") or 0))),
                     "CONDITION": cond, "DESCRIPTION": desc, "CATEGORY": ""})
        photos.append({"id": x["id"], "title": title, "photo": x["image_url"]})
    os.makedirs(OUT, exist_ok=True)
    # Facebook's template: 4 header rows, data from row 5, max 50 listings per file.
    for old in glob.glob(f"{OUT}/marketplace_bulk_*.xlsx"):
        os.remove(old)
    cols = ["TITLE", "PRICE", "CONDITION", "DESCRIPTION", "CATEGORY"]
    rules = ["REQUIRED | Plain text (up to 150 characters", "REQUIRED | A whole number in $",
             'REQUIRED | Supported values: "New"; "Used - Like New"; "Used - Good"; "Used - Fair"',
             "OPTIONAL | Plain text (up to 5000 characters)", "OPTIONAL | Type of listing"]
    for n in range(0, len(rows), 50):
        wb = Workbook(); ws = wb.active; ws.title = "Bulk Upload Template"
        ws.append(["Facebook Marketplace Bulk Upload Template"])
        ws.append(["You can create up to 50 listings at once. When you are finished, be sure to save or export this as an XLS/XLSX file."])
        ws.append(rules); ws.append(cols)
        for r in rows[n:n + 50]:
            ws.append([r[c] for c in cols])
        wb.save(f"{OUT}/marketplace_bulk_{n // 50 + 1}.xlsx")
    json.dump(photos, open(f"{OUT}/photos.json", "w"), indent=1)
    print(f"{len(queue)} items, {len(skip)} already on Marketplace, {len(rows)} in the upload file")

if __name__ == "__main__":
    main()
