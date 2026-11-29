"""Read-only Instagram connection check. Prints account facts, never the token."""
import json, os, sys, urllib.error, urllib.request
names = json.loads(os.environ.get("ALL") or "{}")
print("secret names:", ", ".join(k for k in names if k.lower() != "github_token"))
tok = ""
for k, v in names.items():
    if k.upper() in ("METATOKEN2", "IGTOKEN", "IG_TOKEN", "INSTAGRAM_TOKEN", "INSTAGRAMTOKEN", "IGACCESSTOKEN", "INSTAGRAM_ACCESS_TOKEN"):
        tok = (v or "").strip(); print("using secret", k)
if not tok:
    cand = [k for k in names if "IG" in k.upper() or "INSTA" in k.upper() or "META" in k.upper()]
    if cand: tok = names[cand[0]].strip(); print("using secret", cand[0])
if not tok:
    print("NO INSTAGRAM TOKEN SECRET FOUND"); sys.exit(1)
def get(url):
    try:
        return json.load(urllib.request.urlopen(url, timeout=30))
    except urllib.error.HTTPError as e:
        return {"error": e.code, "body": e.read()[:300].decode(errors="replace")}
ig = get(f"https://graph.instagram.com/me?fields=user_id,username,account_type,media_count&access_token={tok}")
print("instagram login ->", json.dumps(ig)[:300])
if "username" in ig:
    print("publish limit ->", json.dumps(get(f"https://graph.instagram.com/{ig.get('user_id')}/content_publishing_limit?access_token={tok}"))[:200])
    raise SystemExit(0)
fb = "https://graph.facebook.com/v21.0"
me = get(f"{fb}/me?fields=id,name&access_token={tok}")
print("facebook me ->", json.dumps(me)[:200])
perms = get(f"{fb}/me/permissions?access_token={tok}")
print("granted ->", ", ".join(p["permission"] for p in perms.get("data", []) if p.get("status") == "granted") or json.dumps(perms)[:200])
acc = get(f"{fb}/me/accounts?fields=name,instagram_business_account{{id,username}}&access_token={tok}")
print("pages ->", json.dumps([{"page": a.get("name"), "ig": a.get("instagram_business_account")} for a in acc.get("data", [])]) if "data" in acc else json.dumps(acc)[:300])
for a in acc.get("data", []):
    ig = a.get("instagram_business_account")
    if ig:
        print("ig account ->", json.dumps(get(f"{fb}/{ig['id']}?fields=username,media_count,followers_count&access_token={tok}"))[:200])
        d = get(f"{fb}/debug_token?input_token={tok}&access_token={tok}").get("data", {})
        print("token expires_at ->", d.get("expires_at"), "(0 = never) | data_access_expires_at ->", d.get("data_access_expires_at"))
        print("publish limit ->", json.dumps(get(f"{fb}/{ig['id']}/content_publishing_limit?access_token={tok}"))[:200])
