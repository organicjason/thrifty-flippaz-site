#!/usr/bin/env python3
"""Find and (optionally) delete duplicate Instagram + Facebook Page posts.

Jay, 2026-11-30: "erase all the duplicate posts". A duplicate = the same item posted more
than once on the same channel (same caption first line, or same opening text). The OLDEST
copy is kept; later copies are duplicates.

DRY RUN by default: lists what it would delete. Deletes only with DELETE=1.
Token: env META (secret METATOKEN2). Never printed.
Output: data/ig/dedupe-report.md and .json (committed to ig-data by the workflow).
"""
import json, os, re, sys, time, urllib.parse, urllib.request

FB = "https://graph.facebook.com/v21.0"
FB_DEL = "https://graph.facebook.com/v26.0"   # Meta's IG Media delete docs use v26.0
TOK = os.environ["META"]
DELETE = os.environ.get("DELETE") == "1"
SINCE = "2026-11-20"   # posting started 2026-11-29; anything older is left alone


def call(url, method="GET"):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": "tf-dedupe"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return {"error": json.loads(e.read()).get("error", {"code": e.code})}
        except Exception:
            return {"error": {"code": e.code}}


def q(path, **params):
    params["access_token"] = TOK
    return f"{FB}/{path}?{urllib.parse.urlencode(params)}"


def all_pages(url):
    out = []
    while url and len(out) < 2000:
        j = call(url)
        if "error" in j:
            print("list error:", j["error"].get("message", j["error"]), file=sys.stderr)
            break
        out += j.get("data", [])
        url = j.get("paging", {}).get("next")
    return out


def key(text):
    t = (text or "").strip().lower()
    first = t.split("\n", 1)[0]
    first = re.sub(r"#\w+|https?://\S+|[^\w\s$]", " ", first)
    first = re.sub(r"\s+", " ", first).strip()
    return first[:90]


def find_dups(items, text_field, time_field):
    groups = {}
    for it in items:
        if (it.get(time_field) or "") < SINCE:
            continue
        k = key(it.get(text_field))
        if not k:
            continue  # no caption: can't tell, never delete
        groups.setdefault(k, []).append(it)
    dups = []
    for k, g in groups.items():
        if len(g) > 1:
            g.sort(key=lambda x: x.get(time_field) or "")
            for d in g[1:]:
                dups.append({"key": k, "keep": g[0], "delete": d})
    return dups


def main():
    acc = call(q("me/accounts", fields="name,access_token,instagram_business_account"))
    page = next((a for a in acc.get("data", []) if a.get("instagram_business_account")), None)
    if not page:
        sys.exit("No Facebook Page with a linked Instagram account found for this token.")
    ptok = page["access_token"]
    ig = page["instagram_business_account"]["id"]

    igm = all_pages(q(f"{ig}/media", fields="id,caption,timestamp,media_type,permalink", limit=100))
    fbp = all_pages(f"{FB}/{page['id']}/posts?" + urllib.parse.urlencode(
        {"fields": "id,message,created_time,permalink_url", "limit": 100, "access_token": ptok}))

    ig_d = find_dups(igm, "caption", "timestamp")
    fb_d = find_dups(fbp, "message", "created_time")

    results = []
    for chan, dups in (("instagram", ig_d), ("facebook", fb_d)):
        for d in dups:
            item = d["delete"]
            row = {"channel": chan, "id": item["id"], "key": d["key"],
                   "when": item.get("timestamp") or item.get("created_time"),
                   "link": item.get("permalink") or item.get("permalink_url"),
                   "kept": d["keep"].get("permalink") or d["keep"].get("permalink_url")}
            if DELETE:
                tok = TOK if chan == "instagram" else ptok
                r = call(f"{FB_DEL}/{item['id']}?" + urllib.parse.urlencode({"access_token": tok}), method="DELETE")
                row["deleted"] = bool(r.get("success")) and "error" not in r
                if "error" in r:
                    row["error"] = r["error"].get("message", str(r["error"]))
                time.sleep(2)
            results.append(row)

    os.makedirs("data/ig", exist_ok=True)
    mode = "DELETED" if DELETE else "DRY RUN (nothing deleted)"
    md = [f"# Duplicate posts: {mode} {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}", "",
          f"Instagram posts read: {len(igm)} · duplicates: {len(ig_d)}",
          f"Facebook Page posts read: {len(fbp)} · duplicates: {len(fb_d)}", "",
          "| Channel | Posted | Item | Duplicate | Kept (oldest) | Result |", "|---|---|---|---|---|---|"]
    for r in results:
        res = ("deleted" if r.get("deleted") else f"FAILED: {r.get('error','')}") if DELETE else "would delete"
        md.append(f"| {r['channel']} | {r['when']} | {r['key'][:50]} | [link]({r['link']}) | [link]({r['kept']}) | {res} |")
    open("data/ig/dedupe-report.md", "w").write("\n".join(md) + "\n")
    json.dump(results, open("data/ig/dedupe-report.json", "w"), indent=1)
    print("\n".join(md[:6]))


if __name__ == "__main__":
    main()
