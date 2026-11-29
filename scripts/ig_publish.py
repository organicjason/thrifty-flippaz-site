"""Instagram + Facebook Page publisher for Thriftyflippaz.

Each item goes to the @thriftyflippaz grid and, when the token has
pages_manage_posts, to the Thriftyflippaz Facebook Page as a photo post.

Reads the site's post queue (/feeds/instagram.json), skips anything already
posted (data/ig/posted.json on the ig-data branch), and takes the next few.

Dry run by default: it checks every photo URL and writes the plan, but posts
nothing. It posts only when IG_PUBLISH=1 (a repo variable Jay turns on).
Never prints the token.
"""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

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
    posted = json.load(open(STATE)) if os.path.exists(STATE) else {}
    queue = call(f"{SITE}/feeds/instagram.json")
    if not isinstance(queue, list):
        print("could not read the post queue:", queue); sys.exit(1)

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

    lim = call(f"{FB}/{ig_id}/content_publishing_limit?fields=quota_usage,config&access_token={TOKEN}")
    used = (lim.get("data") or [{}])[0].get("quota_usage", 0)
    lines.append(f"Posts used in the last 24h: {used}")
    lines.append("")

    for q in picks:
        lines.append(f"## {q['id']}  (${q.get('price')})")
        lines.append(f"Photo: {q['image_url']}")
        lines.append("```\n" + q["caption"] + "\n```")
        if not PUBLISH:
            continue
        rec = posted.setdefault(q["id"], {})
        if not rec.get("media_id"):
            link = post_instagram(q, ig_id, lines)
            if link is not None:
                rec.update({"media_id": link[0], "permalink": link[1], "at": int(time.time())})
                lines.append(f"INSTAGRAM: {link[1]}")
        if fb_ok and not rec.get("fb_id"):
            r = call(f"{FB}/{page['id']}/photos", {"url": q["image_url"], "message": fb_text(q["caption"]),
                                                    "access_token": page["access_token"]})
            if r.get("post_id") or r.get("id"):
                rec["fb_id"] = r.get("post_id") or r["id"]
                lines.append(f"FACEBOOK: https://www.facebook.com/{rec['fb_id']}")
            else:
                lines.append(f"FAILED on Facebook: {json.dumps(r.get('error'))[:200]}")
        if not rec:
            posted.pop(q["id"], None)

    finish(lines, posted)


def fb_text(caption):
    """Facebook links work in posts, so swap 'link in bio' for the real link."""
    return re.sub(r"Shop it: (thriftyflippaz\.com/\S+) \(link in bio\)", r"Shop it: https://\1", caption)


def post_instagram(q, ig_id, lines):
    params = {"image_url": q["image_url"], "caption": q["caption"],
              "alt_text": q.get("alt_text", ""), "access_token": TOKEN}
    c = call(f"{FB}/{ig_id}/media", params)
    if "error" in c and "alt_text" in json.dumps(c["error"]):
        params.pop("alt_text"); c = call(f"{FB}/{ig_id}/media", params)
    if "id" not in c:
        lines.append(f"FAILED to create: {json.dumps(c.get('error'))[:200]}"); return None
    st = None
    for _ in range(12):
        st = call(f"{FB}/{c['id']}?fields=status_code&access_token={TOKEN}").get("status_code")
        if st in ("FINISHED", "ERROR", "EXPIRED"):
            break
        time.sleep(5)
    if st != "FINISHED":
        lines.append(f"FAILED: container status {st}"); return None
    p = call(f"{FB}/{ig_id}/media_publish", {"creation_id": c["id"], "access_token": TOKEN})
    if "id" not in p:
        lines.append(f"FAILED to publish: {json.dumps(p.get('error'))[:200]}"); return None
    link = call(f"{FB}/{p['id']}?fields=permalink&access_token={TOKEN}").get("permalink", "")
    return p["id"], link


def finish(lines, posted):
    text = "\n".join(lines) + "\n"
    open(PLAN, "w").write(text)
    json.dump(posted, open(STATE, "w"), indent=1)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a").write(text)
    print(text)


if __name__ == "__main__":
    main()
