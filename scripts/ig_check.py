"""Read-only Instagram connection check. Prints account facts, never the token."""
import json, os, sys, urllib.error, urllib.request
names = json.loads(os.environ.get("ALL") or "{}")
print("secret names:", ", ".join(k for k in names if k.lower() != "github_token"))
tok = ""
for k, v in names.items():
    if k.upper() in ("IGTOKEN", "IG_TOKEN", "INSTAGRAM_TOKEN", "INSTAGRAMTOKEN", "IGACCESSTOKEN", "INSTAGRAM_ACCESS_TOKEN"):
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
for host in ("https://graph.instagram.com", "https://graph.facebook.com/v21.0"):
    me = get(f"{host}/me?fields=user_id,id,username,account_type,media_count&access_token={tok}")
    print(host, "->", json.dumps(me)[:400])
    if "username" in me or "user_id" in me:
        uid = me.get("user_id") or me.get("id")
        print("publish limit ->", json.dumps(get(f"{host}/{uid}/content_publishing_limit?access_token={tok}"))[:300])
        break
