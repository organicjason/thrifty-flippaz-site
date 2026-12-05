"""What hits: pulls views/reach/engagement for every Instagram + Facebook post and ranks
posting hour, weekday, item type and price band.

Reads data/ig/posted.json (ig-data branch). For each post it takes one snapshot 24h after
posting and one at 3 days, saved into the post's record ("h24", "h72"). Writes
data/ig/report.md. Run nightly by ig-stats.yml. Never prints the token.
"""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

FB = "https://graph.facebook.com/v21.0"
TOKEN = (os.environ.get("IG_TOKEN") or "").strip()
SITE = os.environ.get("SITE", "https://www.thriftyflippaz.com")
STATE, REPORT = "data/ig/posted.json", "data/ig/report.md"
PT = ZoneInfo("America/Los_Angeles")
UA = {"User-Agent": "Mozilla/5.0 (compatible; tf-ig-stats/1.0; +https://www.thriftyflippaz.com)"}
IG_METRICS = ["views", "reach", "likes", "comments", "saved", "shares", "total_interactions"]


def call(url, data=None):
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    try:
        return json.load(urllib.request.urlopen(urllib.request.Request(url, data=body, headers=UA), timeout=60))
    except urllib.error.HTTPError as e:
        try:
            return {"error": json.loads(e.read().decode(errors="replace")).get("error", {"code": e.code})}
        except Exception:
            return {"error": {"code": e.code}}


def ig_insights(mid, notes):
    m = list(IG_METRICS)
    for _ in range(len(IG_METRICS)):
        r = call(f"{FB}/{mid}/insights?metric={','.join(m)}&access_token={TOKEN}")
        if "data" in r:
            return {x["name"]: (x.get("values") or [{}])[0].get("value", 0) for x in r["data"]}
        msg = json.dumps(r.get("error", {}))
        bad = next((x for x in m if x in msg), None)  # drop a metric Meta no longer supports
        if not bad:
            notes.add("Instagram insights blocked: " + msg[:160]); return None
        m.remove(bad)
    return None


def fb_stats(pid, page_tok):
    r = call(f"{FB}/{pid}?fields=reactions.summary(total_count),comments.summary(total_count),shares&access_token={page_tok}")
    if "error" in r:
        return None
    out = {"reactions": r.get("reactions", {}).get("summary", {}).get("total_count", 0),
           "comments": r.get("comments", {}).get("summary", {}).get("total_count", 0),
           "shares": (r.get("shares") or {}).get("count", 0)}
    v = call(f"{FB}/{pid}/insights?metric=post_impressions_unique&access_token={page_tok}")
    if "data" in v and v["data"]:
        out["reach"] = (v["data"][0].get("values") or [{}])[0].get("value", 0)
    return out


def band(price):
    p = float(price or 0)
    return "<$15" if p < 15 else "$15–39" if p < 40 else "$40–99" if p < 100 else "$100+"


def hours(h):
    return f"{h % 12 or 12}{'am' if h < 12 else 'pm'}–{(h + 2) % 12 or 12}{'am' if h + 2 < 12 else 'pm'}"


def main():
    posted = json.load(open(STATE)) if os.path.exists(STATE) else {}
    if not TOKEN:
        print("No IG_TOKEN"); sys.exit(1)
    notes = set()
    acc = call(f"{FB}/me/accounts?fields=access_token,instagram_business_account&access_token={TOKEN}")
    page = next((a for a in acc.get("data", []) if a.get("instagram_business_account")), {})
    ig_id = (page.get("instagram_business_account") or {}).get("id")
    perms = {x["permission"] for x in call(f"{FB}/me/permissions?access_token={TOKEN}").get("data", [])
             if x.get("status") == "granted"}
    if "instagram_manage_insights" not in perms:
        notes.add("Token lacks instagram_manage_insights: add it at https://developers.facebook.com/tools/explorer/ "
                  "(Permissions → instagram_manage_insights → Generate Access Token), then update METATOKEN2.")

    # Fill details for posts made before records were kept (time, item type, real media id).
    fq = call(f"{SITE}/feeds/instagram.json")
    feed = {q["id"]: q for q in fq if isinstance(q, dict)} if isinstance(fq, list) else {}
    if ig_id and any(not str(r.get("media_id", "")).isdigit() for r in posted.values() if r.get("media_id")):
        media = call(f"{FB}/{ig_id}/media?fields=id,permalink&limit=100&access_token={TOKEN}").get("data", [])
        byl = {m.get("permalink"): m["id"] for m in media}
        for r in posted.values():
            if r.get("media_id") and not str(r["media_id"]).isdigit() and r.get("permalink") in byl:
                r["media_id"] = byl[r["permalink"]]
    for k, r in posted.items():
        if r.get("at") and "hour_pt" not in r:
            t = datetime.fromtimestamp(r["at"], PT)
            q = feed.get(k, {})
            r.update({"hour_pt": t.hour, "weekday": t.strftime("%a"), "category": q.get("category"),
                      "price": q.get("price"), "tags": re.findall(r"#\w+", q.get("caption", ""))})

    now = time.time()
    for r in posted.values():
        age = now - r.get("at", now)
        for key, need in (("h24", 86400), ("h72", 3 * 86400)):
            if age >= need and key not in r and str(r.get("media_id", "")).isdigit():
                snap = {"ig": ig_insights(r["media_id"], notes)}
                if r.get("fb_id") and page.get("access_token"):
                    snap["fb"] = fb_stats(r["fb_id"], page["access_token"])
                if snap["ig"] is not None:
                    r[key] = snap

    # Rank: use the 3-day snapshot when there is one, else 24h.
    rows = []
    for k, r in posted.items():
        s = r.get("h72") or r.get("h24")
        if not s or not s.get("ig"):
            continue
        ig, fb = s["ig"], s.get("fb") or {}
        rows.append({"id": k, "views": ig.get("views", ig.get("reach", 0)), "reach": ig.get("reach", 0),
                     "eng": ig.get("total_interactions", sum(ig.get(x, 0) for x in ("likes", "comments", "saved", "shares"))),
                     "fb": fb.get("reach", 0) + fb.get("reactions", 0), "hour": r.get("hour_pt"),
                     "day": r.get("weekday"), "cat": r.get("category") or "?", "band": band(r.get("price")),
                     "link": r.get("permalink", ""), "pace": r.get("pace") or "1/hour", "format": r.get("format") or "?", "tagset": r.get("tagset") or "#santacruzvintage #bayareavintage", "at": r.get("at", 0)})

    out = [f"# What hits — {datetime.now(PT):%Y-%m-%d %H:%M} PT", "",
           f"{len(posted)} posts made, {len(rows)} with stats so far (each is measured 24h and 3 days after posting).", ""]
    out += [f"- {n}" for n in sorted(notes)]
    if notes:
        out.append("")
    if len(rows) < 15:
        out.append("Too few measured posts to call winners yet; rankings get trustworthy around 50+ posts.")
        out.append("")

    def table(title, keyf, order=None):
        g = defaultdict(list)
        for x in rows:
            g[keyf(x)].append(x)
        keys = order if order else sorted(g, key=lambda k: -sum(x["views"] for x in g[k]) / len(g[k]))
        out.extend([f"## {title}", "", "| | posts | avg IG views | avg IG reach | avg IG engagement | avg FB reach+reactions |",
                    "|---|---|---|---|---|---|"])
        for k in keys:
            if k in g:
                v = g[k]; n = len(v); a = lambda f: round(sum(x[f] for x in v) / n, 1)
                out.append(f"| {k} | {n} | {a('views')} | {a('reach')} | {a('eng')} | {a('fb')} |")
        out.append("")

    if rows:
        table("By time of day (Pacific)", lambda x: hours(x["hour"] - x["hour"] % 2) if x["hour"] is not None else "?")
        table("By weekday", lambda x: x["day"] or "?", ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
        table("By item type", lambda x: x["cat"])
        table("By price", lambda x: x["band"], ["<$15", "$15–39", "$40–99", "$100+"])
        table("By posting pace (B = 20–30 min apart, A = 30–45)", lambda x: x["pace"])
        table("By format (reel / carousel / photo)", lambda x: x["format"])
        table("By hashtag set", lambda x: x["tagset"])
        out += ["## Top 10 posts", "", "| views | item | when | link |", "|---|---|---|---|"]
        for x in sorted(rows, key=lambda x: -x["views"])[:10]:
            out.append(f"| {x['views']} | {x['id']} | {x['day']} {x['hour']}:00 | {x['link']} |")

    # Winners to repost: still for sale, first posted 30+ days ago, top quarter by views.
    live = set(feed)
    winners = []
    if rows:
        cut = sorted(x["views"] for x in rows)[int(len(rows) * 0.75)]
        winners = [x["id"] for x in sorted(rows, key=lambda x: -x["views"])
                   if x["views"] >= cut and x["id"] in live and now - (x["at"] or now) >= 30 * 86400
                   and now - (posted[x["id"]].get("at_last_repost") or 0) >= 30 * 86400][:20]
    if len(rows) < 15:
        # No usable stats (Instagram insights blocked, or too few posts yet): repost the best items
        # still for sale instead ($25+, 3+ photos, first posted 14+ days ago, not reposted in 14 days),
        # priciest first. Jay 2026-12-05: the good items posted once and never came back.
        def pr(q):
            try:
                return float(q.get("price") or 0)
            except (TypeError, ValueError):
                return 0.0
        winners = [k for k, q in sorted(feed.items(), key=lambda kv: -pr(kv[1]))
                   if q.get("kind", "item") == "item" and pr(q) >= 25 and len(q.get("images") or []) >= 3
                   and k in posted and posted[k].get("media_id")
                   and now - (posted[k].get("at") or now) >= 14 * 86400
                   and now - (posted[k].get("at_last_repost") or 0) >= 14 * 86400][:20]
    json.dump(winners, open("data/ig/reposts.json", "w"))
    out += ["", f"## Queued to repost ({len(winners)})", ""] + [f"- {w}" for w in winners]

    text = "\n".join(out) + "\n"
    open(REPORT, "w").write(text)
    json.dump(posted, open(STATE, "w"), indent=1)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a").write(text)
    print(text)


if __name__ == "__main__":
    main()
