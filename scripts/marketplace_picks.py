#!/usr/bin/env python3
"""Today's Facebook Marketplace picks from the site feed. Standard library only, so Dash
(Jay's Meta assistant, Muse) can download and run it as is.

  python3 marketplace_picks.py [--feed URL_OR_FILE] [--live live.json] [--limit 8] [--out picks.json]

--feed  default https://www.thriftyflippaz.com/ops/local-feed.json (available items only; rebuilt every deploy)
--categories  data/marketplace/fb-categories.json: category per slug (overrides the title rules) and the
        category names facebook-cli has accepted ("verified"). Only verified names are posted.
--live  Jay's live Marketplace listings as Dash sees them: [{"title": "...", "price": 50, "listing_id": "...",
        "url": "https://www.facebook.com/marketplace/item/<id>/"}]. Optional, but without it items Jay
        already has up but the repo doesn't know about come back as picks.

An item is a pick when: the feed says it isn't on Marketplace (platforms.facebook_marketplace.status is not
posted/draft), it doesn't match a live listing by title, it isn't restricted imagery (drug-related or nude:
Facebook bans it; those are eBay-only), and it has a photo. Highest price first, then most photos.

Prints JSON:
  picks        the day's list (max --limit; Jay caps new Marketplace listings at 8 a day), each with the
               facebook-cli fields ready: fb_category, fb_condition, latitude/longitude (Santa Cruz)
  needs_hand_category  items whose Facebook category isn't confirmed yet (see --categories)
  A pick with "category_test": true tries one unconfirmed category name (max one a day); when it posts,
  Dash adds the name to "verified" in data/marketplace/fb-categories.json.
  already_up   feed items matching a live listing the repo doesn't have on record ->
               record them with mp_record.sh so they stop coming back
  mismatches   matched items whose live price differs from the site price (for the evening summary)
  restricted   skipped for Facebook's rules
Never changes a price or a fact: titles, prices, conditions, descriptions and photos are the feed's.
"""
import argparse, json, re, sys, urllib.request
from datetime import datetime, timezone

FEED = "https://www.thriftyflippaz.com/ops/local-feed.json"
# Facebook Marketplace prohibits drug-related and nude imagery (Jay: these designs are eBay-only).
# scripts/marketplace_export.py imports this, so there is one list.
RESTRICTED = re.compile(r"cannabis|marijuana|weed|\b420\b|mushroom|shroom|psychedel|third.eye|nude|naked|topless|bong|pot leaf|hemp", re.I)
CLOTHES = re.compile(r"shirt|tee\b|t-shirt|jacket|coat|jeans|denim|pants|shorts|dress|skirt|sweater|hoodie|sweatshirt|blouse|vest|boots|shoes|sneakers|hat|cap\b", re.I)
GENDER = re.compile(r"\b(men'?s|mens|women'?s|womens|ladies|unisex)\b", re.I)
ON_MARKETPLACE = {"posted", "draft"}
OLD = re.compile(r"vintage|antique|collect|signed|autograph|estate|retro|\b1[89]\d\d|\b(?:19)?[2-9]0s\b|medal|token|coin|stamp|lot of|depression|victorian|mid.century", re.I)
SANTA_CRUZ = (36.97424, -122.03098)
# facebook-cli `listing create --condition` values (Dash's --help, Dec 8).
def fb_condition(text):
    t = (text or "").lower()
    if t.startswith("new"):
        return "new"
    if "like new" in t or t.startswith("excellent") or t.startswith("mint"):
        return "used_like_new"
    if t.startswith("very good") or t.startswith("good"):
        return "used_good"
    if t.startswith("fair"):
        return "used_fair"
    return "used"
# Category names the CLI takes. Only "Antiques & Collectibles" is verified (Dash, Nov 18); the clothing
# names are the ones on Facebook's form (Crosslister 3.1). A failed create is skipped and reported.
def fb_category(item):
    cat, title = (item.get("category") or "").lower(), item.get("title") or ""
    if cat in ("antiques", "coins"):
        # The site's "antiques" group also holds modern gear; only titles that say old/collectible go here.
        if cat == "coins" or OLD.search(title):
            return "Antiques & Collectibles", None
        return None, "nothing in the title says antique or collectible: Jay picks the category"
    if cat == "clothes" or CLOTHES.search(title):
        g = GENDER.search(title)
        if g and g.group(1).lower().startswith(("women", "ladies")):
            return "Women's Clothing & Shoes", None
        if g and g.group(1).lower().startswith("men"):
            return "Men's Clothing & Shoes", None
        return None, "clothing with no men's/women's in the title: Jay picks the category"
    if cat == "stickers" or "sticker" in title.lower():
        return None, "sticker: Jay picks the category"
    return None, f"no category rule for '{cat}'"


def load(src):
    if re.match(r"https?://", src):
        req = urllib.request.Request(src, headers={"User-Agent": "ThriftyFlippazPicks/1.0"})
        return json.load(urllib.request.urlopen(req, timeout=60))
    return json.load(open(src, encoding="utf-8"))


def norm(title):
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def match_live(title, live, listing_id=None):
    """The live listing with the feed's listing id, else the same title, or one title containing the other (40+ characters)."""
    if listing_id:
        for row in live:
            if str(row.get("listing_id") or "") == str(listing_id):
                return row
    t = norm(title)
    for row in live:
        l = norm(row.get("title"))
        if not l:
            continue
        if l == t or (min(len(l), len(t)) >= 40 and (l in t or t in l)):
            return row
    return None


def picks(feed, live, limit, cats=None):
    cats = cats or {}
    chosen = cats.get("items", {})
    verified = set(cats.get("verified") or ["Antiques & Collectibles"])
    tested_today = set()
    out = {"date": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "feed_items": len(feed.get("items", [])),
           "picks": [], "needs_hand_category": [], "already_up": [], "mismatches": [], "restricted": []}
    pool = []
    for item in feed.get("items", []):
        status = (item.get("platforms", {}).get("facebook_marketplace") or {}).get("status")
        title = item.get("title", "")
        fbm = item.get("platforms", {}).get("facebook_marketplace") or {}
        hit = match_live(title, live, fbm.get("listingId"))
        if hit and hit.get("price") is not None and item.get("price") is not None and float(hit["price"]) != float(item["price"]):
            out["mismatches"].append({"slug": item["slug"], "title": title, "site_price": item["price"],
                                      "live_price": hit["price"], "url": hit.get("url")})
        if status in ON_MARKETPLACE:
            continue
        if hit:
            out["already_up"].append({"slug": item["slug"], "title": title, "listing_id": hit.get("listing_id"),
                                      "url": hit.get("url")})
            continue
        if RESTRICTED.search(title):
            out["restricted"].append({"slug": item["slug"], "title": title})
            continue
        if not item.get("images"):
            continue
        pool.append(item)
    pool.sort(key=lambda i: (-(i.get("price") or 0), -len(i.get("images") or [])))
    ready = []
    for item in pool:
        category, why = (chosen[item["slug"]], None) if item["slug"] in chosen else fb_category(item)
        test = False
        if category and category not in verified:
            if category not in tested_today and len(tested_today) < 1:
                # One item a day may try a new category name: its first real post is the only way to
                # confirm it (the CLI has no category list or dry run). Jay sees it marked in the picks.
                tested_today.add(category)
                test = True
            else:
                category, why = None, f"category '{category}' not yet confirmed with facebook-cli (one new name is tried a day)"
        if not category:
            out["needs_hand_category"].append({"slug": item["slug"], "title": item["title"], "price": item.get("price"), "why": why})
            continue
        pick = {k: item.get(k) for k in ("slug", "title", "price", "description", "images")}
        pick.update(fb_category=category, fb_condition=fb_condition(item.get("condition")), condition_text=item.get("condition"),
                    latitude=SANTA_CRUZ[0], longitude=SANTA_CRUZ[1],
                    shop_url=f"https://www.thriftyflippaz.com/shop/{item['slug']}/")
        if test:
            pick["category_test"] = True
        ready.append(pick)
    # The day's category test always gets a slot, so a new name doesn't wait behind pricier items.
    tests = [p for p in ready if p.get("category_test")]
    rest = [p for p in ready if not p.get("category_test")]
    out["picks"] = sorted(tests[:1] + rest[:limit - len(tests[:1])], key=lambda p: -(p.get("price") or 0))
    out["left_after_today"] = max(0, len(ready) - limit)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--feed", default=FEED)
    ap.add_argument("--live")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--out")
    ap.add_argument("--categories", help="data/marketplace/fb-categories.json (default: next to this script, if there)")
    a = ap.parse_args()
    import os
    cpath = a.categories or os.path.join(os.path.dirname(os.path.abspath(__file__)), "fb-categories.json")
    if not os.path.exists(cpath):
        cpath = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "marketplace", "fb-categories.json")
    cats = load(cpath) if os.path.exists(cpath) else {}
    feed = load(a.feed)
    if not feed.get("items"):
        sys.exit("feed has no items: the site build had no eBay data; don't treat this as 'nothing to list'")
    live = load(a.live) if a.live else []
    result = picks(feed, live, min(a.limit, 8), cats)
    text = json.dumps(result, indent=2, ensure_ascii=False)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
