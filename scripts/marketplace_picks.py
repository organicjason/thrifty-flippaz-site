#!/usr/bin/env python3
"""Today's Facebook Marketplace picks from the site feed. Standard library only, so Dash
(Jay's Meta assistant, Muse) can download and run it as is.

  python3 marketplace_picks.py [--feed URL_OR_FILE] [--live live.json] [--limit 8] [--out picks.json]

--feed  default https://www.thriftyflippaz.com/ops/local-feed.json (available items only; rebuilt every deploy)
--live  Jay's live Marketplace listings as Dash sees them: [{"title": "...", "price": 50, "listing_id": "...",
        "url": "https://www.facebook.com/marketplace/item/<id>/"}]. Optional, but without it items Jay
        already has up but the repo doesn't know about come back as picks.

An item is a pick when: the feed says it isn't on Marketplace (platforms.facebook_marketplace.status is not
posted/draft), it doesn't match a live listing by title, it isn't restricted imagery (drug-related or nude:
Facebook bans it; those are eBay-only), and it has a photo. Highest price first, then most photos.

Prints JSON:
  picks        the day's list (max --limit; Jay caps new Marketplace listings at 8 a day)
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


def load(src):
    if re.match(r"https?://", src):
        req = urllib.request.Request(src, headers={"User-Agent": "ThriftyFlippazPicks/1.0"})
        return json.load(urllib.request.urlopen(req, timeout=60))
    return json.load(open(src, encoding="utf-8"))


def norm(title):
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def match_live(title, live):
    """A live listing with the same title, or one title containing the other (40+ characters)."""
    t = norm(title)
    for row in live:
        l = norm(row.get("title"))
        if not l:
            continue
        if l == t or (min(len(l), len(t)) >= 40 and (l in t or t in l)):
            return row
    return None


def hand_pick(item):
    title = item.get("title", "")
    if "sticker" in title.lower():
        return "sticker: pick the category by hand"
    if CLOTHES.search(title) and not GENDER.search(title):
        return "clothing with no men's/women's in the title: pick the category by hand"
    return None


def picks(feed, live, limit):
    out = {"date": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "feed_items": len(feed.get("items", [])),
           "picks": [], "already_up": [], "mismatches": [], "restricted": []}
    pool = []
    for item in feed.get("items", []):
        status = (item.get("platforms", {}).get("facebook_marketplace") or {}).get("status")
        title = item.get("title", "")
        hit = match_live(title, live)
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
    for item in pool[:limit]:
        pick = {k: item.get(k) for k in ("slug", "title", "price", "category", "condition", "description", "images")}
        pick["shop_url"] = f"https://www.thriftyflippaz.com/shop/{item['slug']}/"
        note = hand_pick(item)
        if note:
            pick["category_note"] = note
        out["picks"].append(pick)
    out["left_after_today"] = max(0, len(pool) - limit)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--feed", default=FEED)
    ap.add_argument("--live")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--out")
    a = ap.parse_args()
    feed = load(a.feed)
    if not feed.get("items"):
        sys.exit("feed has no items: the site build had no eBay data; don't treat this as 'nothing to list'")
    live = load(a.live) if a.live else []
    result = picks(feed, live, min(a.limit, 8))
    text = json.dumps(result, indent=2, ensure_ascii=False)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
