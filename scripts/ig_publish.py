"""Instagram + Facebook Page publisher for Thriftyflippaz.

Each item goes to the @thriftyflippaz grid and, when the token has
pages_manage_posts, to the Thriftyflippaz Facebook Page as a photo post.

Reads the site's post queue (/feeds/instagram.json), skips anything already
posted (data/ig/posted.json on the ig-data branch), and takes the next few.

Dry run by default: it checks every photo URL and writes the plan, but posts
nothing. It posts only when IG_PUBLISH=1 (a repo variable Jay turns on).
Pacing: the workflow wakes every 20 minutes (GitHub drops many scheduled runs, so
waking often keeps posts flowing), but this posts only when IG_MIN_GAP_MIN (default 50)
minutes have passed since the last post. Each item also goes up as an Instagram + Facebook
Story, tagged with the Page's location when it has one. Each post records its time, item
type, price and tags so scripts/ig_stats.py can learn which times and items get views.
Never prints the token.
"""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

SITE = os.environ.get("SITE", "https://www.thriftyflippaz.com")
FB = "https://graph.facebook.com/v21.0"
TOKEN = (os.environ.get("IG_TOKEN") or "").strip()
PUBLISH = os.environ.get("IG_PUBLISH", "0").strip() == "1"
FB_WANTED = os.environ.get("FB_PUBLISH", "1").strip() != "0"
PER_RUN = int(os.environ.get("IG_PER_RUN", "2") or 2)
STATE = "data/ig/posted.json"
PLAN = "data/ig/plan.md"
UA = {"User-Agent": "Mozilla/5.0 (compatible; tf-ig-publisher/1.0; +https://www.thriftyflippaz.com)"}
WARN_DAYS = 21  # warn this long before Meta's data-access window ends
MIN_GAP = int(os.environ.get("IG_MIN_GAP_MIN", "50") or 50) * 60
STORIES = os.environ.get("IG_STORIES", "1").strip() != "0"
PT = ZoneInfo("America/Los_Angeles")
EBAY_ITEMS = os.environ.get("EBAY_ITEMS", "/tmp/ebay_items.json")
MAX_PHOTOS = 10  # Instagram carousel limit


def call(url, data=None):
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    try:
        return json.load(urllib.request.urlopen(urllib.request.Request(url, data=body, headers=UA), timeout=60))
    except urllib.error.HTTPError as e:
        try:
            return {"error": json.loads(e.read().decode(errors="replace")).get("error", {"code": e.code})}
        except Exception:
            return {"error": {"code": e.code}}


def reachable(url):
    try:
        req = urllib.request.Request(url, method="HEAD", headers=UA)
        r = urllib.request.urlopen(req, timeout=30)
        return r.status == 200 and "image" in (r.headers.get("Content-Type") or "")
    except Exception:
        return False


def main():
    os.makedirs("data/ig", exist_ok=True)
    if os.path.exists("data/ig/worker.json"):
        print("The Cloudflare poster (workers/ig-poster) is live and does the posting. This job stands down.")
        return
    posted = json.load(open(STATE)) if os.path.exists(STATE) else {}
    queue = call(f"{SITE}/feeds/instagram.json")
    if not isinstance(queue, list):
        print("could not read the post queue:", queue); sys.exit(1)

    last = max((r.get("at", 0) for r in posted.values()), default=0)
    if PUBLISH and time.time() - last < MIN_GAP:
        print(f"Last post {int((time.time() - last) / 60)} min ago; waiting for the {MIN_GAP // 60}-min gap. Nothing posted.")
        return

    def done(q):
        r = posted.get(q["id"], {})
        return bool(r.get("media_id")) and (bool(r.get("fb_id")) or not FB_WANTED)
    todo = [q for q in queue if not done(q)]
    picks, skipped = [], []
    for q in todo:
        if len(picks) >= PER_RUN:
            break
        (picks if reachable(q["image_url"]) else skipped).append(q)

    lines = [f"# Instagram run {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}",
             f"Mode: **{'PUBLISH' if PUBLISH else 'dry run (nothing posted)'}**",
             f"Queue: {len(queue)} items, {len(posted)} already posted, {len(todo)} left.", ""]
    for s in skipped:
        lines.append(f"- skipped `{s['id']}`: photo did not load ({s['image_url']})")

    if not TOKEN:
        lines.append("No IG_TOKEN secret available, so nothing can post.")
        finish(lines, posted); sys.exit(1 if PUBLISH else 0)

    acc = call(f"{FB}/me/accounts?fields=name,access_token,instagram_business_account&access_token={TOKEN}")
    page = next((a for a in acc.get("data", []) if a.get("instagram_business_account")), None)
    ig_id = page["instagram_business_account"]["id"] if page else None
    perms = {x["permission"] for x in call(f"{FB}/me/permissions?access_token={TOKEN}").get("data", [])
             if x.get("status") == "granted"}
    fb_ok = FB_WANTED and page is not None and "pages_manage_posts" in perms and page.get("access_token")
    lines.append("Facebook Page: " + ("posting too" if fb_ok else
                 "skipped (token needs pages_manage_posts)" if FB_WANTED else "off"))
    if not ig_id:
        lines.append(f"Could not find the Instagram account through the token: {json.dumps(acc)[:200]}")
        finish(lines, posted); sys.exit(1)

    dbg = call(f"{FB}/debug_token?input_token={TOKEN}&access_token={TOKEN}").get("data", {})
    dax = dbg.get("data_access_expires_at") or 0
    if dax:
        days = int((dax - time.time()) / 86400)
        lines.append(f"Token data access ends in {days} days.")
        if days < WARN_DAYS:
            lines.append("**ACTION: open https://developers.facebook.com/tools/explorer/ and re-approve "
                         "the app, or posting stops.**")
            print(f"::warning::Instagram token data access ends in {days} days")
    if dbg and not dbg.get("is_valid", True):
        lines.append("**Token is no longer valid.** Posting stopped."); finish(lines, posted); sys.exit(1)

    loc_id = None
    if page:
        pg = call(f"{FB}/{page['id']}?fields=location&access_token={page.get('access_token') or TOKEN}")
        if (pg.get("location") or {}).get("city"):
            loc_id = page["id"]
    lines.append("Location tag: " + ("the Page's location" if loc_id else "none (the Facebook Page has no address set)"))

    lim = call(f"{FB}/{ig_id}/content_publishing_limit?fields=quota_usage,config&access_token={TOKEN}")
    used = (lim.get("data") or [{}])[0].get("quota_usage", 0)
    lines.append(f"Posts used in the last 24h: {used}")
    lines.append("")

    for q in picks:
        lines.append(f"## {q['id']}  (${q.get('price')})")
        lines.append(f"Photo: {q['image_url']}  (post gets {len(photos(q))} photo(s))")
        lines.append("```\n" + q["caption"] + "\n```")
        if not PUBLISH:
            continue
        rec = posted.setdefault(q["id"], {})
        if not rec.get("media_id"):
            link = post_instagram(q, ig_id, lines, loc_id)
            if link is not None:
                now = int(time.time()); t = datetime.fromtimestamp(now, PT)
                rec.update({"media_id": link[0], "permalink": link[1], "at": now,
                            "hour_pt": t.hour, "weekday": t.strftime("%a"), "category": q.get("category"),
                            "price": q.get("price"), "tags": re.findall(r"#\w+", q["caption"])})
                lines.append(f"INSTAGRAM: {link[1]}")
        if STORIES and rec.get("media_id") and not rec.get("story_id"):
            sid = post_story(q, ig_id, lines)
            if sid:
                rec["story_id"] = sid; lines.append("INSTAGRAM STORY: posted")
        if fb_ok and not rec.get("fb_id"):
            r = fb_post(q, page)
            if r.get("post_id") or r.get("id"):
                rec["fb_id"] = r.get("post_id") or r["id"]
                lines.append(f"FACEBOOK: https://www.facebook.com/{rec['fb_id']}")
            else:
                lines.append(f"FAILED on Facebook: {json.dumps(r.get('error'))[:200]}")
        if STORIES and fb_ok and rec.get("fb_id") and not rec.get("fb_story_id"):
            ph = call(f"{FB}/{page['id']}/photos", {"url": q["image_url"], "published": "false",
                                                    "access_token": page["access_token"]})
            st = call(f"{FB}/{page['id']}/photo_stories", {"photo_id": ph.get("id", ""),
                                                          "access_token": page["access_token"]}) if ph.get("id") else ph
            if st.get("post_id") or st.get("success"):
                rec["fb_story_id"] = st.get("post_id") or "ok"; lines.append("FACEBOOK STORY: posted")
            else:
                rec["fb_story_id"] = "failed"  # don't retry every run
                lines.append(f"Facebook story skipped: {json.dumps(st.get('error'))[:200]}")
        if not rec:
            posted.pop(q["id"], None)

    finish(lines, posted)


def fb_post(q, page):
    """One Facebook post with all the item's photos (falls back to a single photo post)."""
    tok = page["access_token"]
    imgs = photos(q)
    if len(imgs) > 1:
        ids = [x["id"] for x in (call(f"{FB}/{page['id']}/photos", {"url": u, "published": "false", "access_token": tok})
                                 for u in imgs) if x.get("id")]
        if len(ids) >= 2:
            data = {"message": fb_text(q["caption"]), "access_token": tok}
            for i, pid in enumerate(ids):
                data[f"attached_media[{i}]"] = json.dumps({"media_fbid": pid})
            r = call(f"{FB}/{page['id']}/feed", data)
            if r.get("id"):
                return r
    return call(f"{FB}/{page['id']}/photos", {"url": q["image_url"], "message": fb_text(q["caption"]), "access_token": tok})


def fb_text(caption):
    """Facebook links work in posts, so swap 'link in bio' for the real link."""
    return re.sub(r"Shop it: (thriftyflippaz\.com/\S+) \(link in bio\)", r"Shop it: https://\1", caption)


def photos(q):
    """All of the item's photos from its eBay listing (eBay API pull); site photo if none."""
    try:
        eb = json.load(open(EBAY_ITEMS)).get(str(q.get("ebay_id") or ""), {})
    except Exception:
        eb = {}
    imgs = [u for u in eb.get("images", []) if u][:MAX_PHOTOS]
    return imgs if len(imgs) >= 2 else [q["image_url"]]


def post_story(q, ig_id, lines):
    c = call(f"{FB}/{ig_id}/media", {"image_url": q["image_url"], "media_type": "STORIES", "access_token": TOKEN})
    if "id" not in c:
        lines.append(f"Story skipped: {json.dumps(c.get('error'))[:200]}"); return "failed"
    return publish(c["id"], ig_id, lines)


def publish(cid, ig_id, lines):
    st = None
    for _ in range(12):
        st = call(f"{FB}/{cid}?fields=status_code&access_token={TOKEN}").get("status_code")
        if st in ("FINISHED", "ERROR", "EXPIRED"):
            break
        time.sleep(5)
    if st != "FINISHED":
        lines.append(f"FAILED: container status {st}"); return None
    p = call(f"{FB}/{ig_id}/media_publish", {"creation_id": cid, "access_token": TOKEN})
    if "id" not in p:
        lines.append(f"FAILED to publish: {json.dumps(p.get('error'))[:200]}"); return None
    return p["id"]


def post_instagram(q, ig_id, lines, loc_id=None):
    params = {"image_url": q["image_url"], "caption": q["caption"],
              "alt_text": q.get("alt_text", ""), "access_token": TOKEN}
    if loc_id:
        params["location_id"] = loc_id
    imgs = photos(q)
    if len(imgs) > 1:
        kids = []
        for u in imgs:
            k = call(f"{FB}/{ig_id}/media", {"image_url": u, "is_carousel_item": "true", "access_token": TOKEN})
            if "id" in k:
                kids.append(k["id"])
        if len(kids) >= 2:
            cp = {k: v for k, v in params.items() if k not in ("image_url", "alt_text")}
            cp.update({"media_type": "CAROUSEL", "children": ",".join(kids)})
            c = call(f"{FB}/{ig_id}/media", cp)
            if "error" in c and "location" in json.dumps(c["error"]).lower():
                cp.pop("location_id", None); c = call(f"{FB}/{ig_id}/media", cp)
            if "id" in c:
                lines.append(f"Carousel: {len(kids)} photos")
                mid = publish(c["id"], ig_id, lines)
                if mid:
                    return mid, call(f"{FB}/{mid}?fields=permalink&access_token={TOKEN}").get("permalink", "")
        lines.append("Carousel failed; posting the single photo instead.")
    c = call(f"{FB}/{ig_id}/media", params)
    if "error" in c and "location" in json.dumps(c["error"]).lower():
        params.pop("location_id", None); c = call(f"{FB}/{ig_id}/media", params)
    if "error" in c and "alt_text" in json.dumps(c["error"]):
        params.pop("alt_text"); c = call(f"{FB}/{ig_id}/media", params)
    if "id" not in c:
        lines.append(f"FAILED to create: {json.dumps(c.get('error'))[:200]}"); return None
    mid = publish(c["id"], ig_id, lines)
    if not mid:
        return None
    link = call(f"{FB}/{mid}?fields=permalink&access_token={TOKEN}").get("permalink", "")
    return mid, link


def finish(lines, posted):
    text = "\n".join(lines) + "\n"
    open(PLAN, "w").write(text)
    json.dump(posted, open(STATE, "w"), indent=1)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a").write(text)
    print(text)


if __name__ == "__main__":
    main()
