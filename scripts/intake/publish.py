#!/usr/bin/env python3
"""Intake step 3: approved drafts -> item pages on the site.

  python3 scripts/intake/publish.py --data <intake-data worktree> [--site <site checkout>] [--dry]

For each <data>/items/<id>/draft.json with "approved": true and no published.json:
  photos -> <site>/public/assets/<slug>-front.jpg (cover), <slug>-2.jpg, <slug>-3.jpg ...
  page   -> <site>/src/content/products/<slug>.md (status "available")
  marks  -> <data>/items/<id>/published.json
Refuses an item if open questions remain, a required field is missing, or the slug is taken.
Posting is separate: the Instagram/Facebook poster picks new items up only when it is unpaused.
"""
import argparse, json, os, re, shutil, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REQUIRED = ["slug", "title", "price", "category", "maker", "era", "keyMarks", "condition", "included", "body"]
CATEGORIES = {"clothes", "coins", "stickers", "antiques"}
OPTIONAL = ["stockNote", "bestOffer", "shipping", "soldCompRange", "priceWhy", "guideSlug", "comps", "valueGuide"]


def check(dr, site):
    errs = [f"missing {k}" for k in REQUIRED if dr.get(k) in (None, "")]
    if dr.get("category") not in CATEGORIES:
        errs.append(f"category must be one of {sorted(CATEGORIES)}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,90}", dr.get("slug", "")):
        errs.append("slug: lowercase letters, digits, dashes")
    elif os.path.exists(os.path.join(site, "src/content/products", dr["slug"] + ".md")):
        errs.append("slug already used by another item")
    if not isinstance(dr.get("price"), (int, float)) or dr["price"] <= 0:
        errs.append("price must be a number")
    open_q = [q for q in dr.get("questions", []) if not (isinstance(q, dict) and q.get("answer"))]
    if open_q:
        errs.append(f"{len(open_q)} question(s) for Jay still unanswered")
    return errs


def page(dr, image):
    fm = {k: dr[k] for k in REQUIRED if k != "body"}
    fm.update({"status": "available", "image": image, "soldCompRange": dr.get("soldCompRange", "")})
    fm.update({k: dr[k] for k in OPTIONAL if k in dr and dr[k] not in (None, "")})
    order = ["title", "slug", "price", "stockNote", "bestOffer", "status", "category", "shipping", "maker", "era",
             "keyMarks", "condition", "soldCompRange", "included", "image", "guideSlug", "priceWhy", "comps", "valueGuide"]
    lines = ["---"] + [f"{k}: {json.dumps(fm[k], ensure_ascii=False)}" for k in order if k in fm] + ["---", ""]
    return "\n".join(lines) + dr["body"].strip() + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--site", default=ROOT)
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    done, bad = [], 0
    for iid in sorted(os.listdir(os.path.join(a.data, "items"))):
        d = os.path.join(a.data, "items", iid)
        dp = os.path.join(d, "draft.json")
        if not os.path.exists(dp) or os.path.exists(os.path.join(d, "published.json")):
            continue
        dr = json.load(open(dp))
        if not dr.get("approved"):
            continue
        errs = check(dr, a.site)
        if errs:
            bad += 1
            print(f"{iid}: NOT published: " + "; ".join(errs))
            continue
        item = json.load(open(os.path.join(d, "item.json")))
        order = dr.get("photo_order") or item["photos"]  # cover first
        slug, assets = dr["slug"], os.path.join(a.site, "public/assets")
        names = [f"{slug}-front.jpg"] + [f"{slug}-{i}.jpg" for i in range(2, len(order) + 1)]
        if a.dry:
            print(f"{iid}: would publish /shop/{slug}/ (${dr['price']}, {len(order)} photos)")
            continue
        for src, name in zip(order, names):
            shutil.copy(os.path.join(d, "photos", src), os.path.join(assets, name))
        open(os.path.join(a.site, "src/content/products", slug + ".md"), "w").write(page(dr, "/assets/" + names[0]))
        json.dump({"slug": slug, "at": time.strftime("%Y-%m-%d"), "photos": names},
                  open(os.path.join(d, "published.json"), "w"), indent=1)
        done.append(slug)
        print(f"{iid}: published /shop/{slug}/")
    print(f"{len(done)} published, {bad} held back")
    if done:
        open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a").write("published=" + " ".join(done) + "\n")


if __name__ == "__main__":
    main()
