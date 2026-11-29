"""Build a Facebook Marketplace bulk-upload spreadsheet from the site.

Reads dist/feeds/instagram.json (run `npm run build` first), skips items already
on Marketplace (data/marketplace/already-listed.txt, or marketplaceUrl in the item),
and writes:
  data/marketplace/marketplace_bulk.csv  -> upload at facebook.com/marketplace/create/bulk
                                            ("Upload a spreadsheet")
  data/marketplace/photos.json           -> item id, title, photo URL, for adding photos
Facebook's bulk upload takes text only; photos are added per draft afterwards.
"""
import csv, glob, json, os, re

OUT = "data/marketplace"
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
        if x["id"] in skip:
            continue
        lines = x["caption"].split("\n")
        title = lines[0].split(" — for sale in Santa Cruz")[0][:100]
        body = [l for l in lines[1:] if not l.startswith("#") and not l.startswith("Shop it:")]
        desc = re.sub(r"\n{3,}", "\n\n", "\n".join(body)).strip()[:4900]
        c = next((l for l in lines if l.startswith("Condition:")), "").lower().split("—")[0]
        cond = next((v for k, v in COND if k in c), "Used - Good")
        rows.append({"TITLE": title, "PRICE": int(round(float(x.get("price") or 0))),
                     "CONDITION": cond, "DESCRIPTION": desc, "CATEGORY": "", "OFFER SHIPPING": "Yes"})
        photos.append({"id": x["id"], "title": title, "photo": x["image_url"]})
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/marketplace_bulk.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["TITLE"]); w.writeheader(); w.writerows(rows)
    json.dump(photos, open(f"{OUT}/photos.json", "w"), indent=1)
    print(f"{len(queue)} items, {len(skip)} already on Marketplace, {len(rows)} in the upload file")

if __name__ == "__main__":
    main()
