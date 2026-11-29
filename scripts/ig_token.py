"""Swap the short-lived user token for a non-expiring Page token, store it
encrypted (key = METAAPPSECRET) at data/ig/token.enc. Prints status only."""
import json, os, subprocess, sys, urllib.error, urllib.parse, urllib.request
G = "https://graph.facebook.com/v21.0"
short, app, sec = (os.environ.get(k, "").strip() for k in ("SHORT", "APPID", "APPSECRET"))
if not (short and app and sec):
    print("missing:", [k for k, v in (("METATOKEN2", short), ("METAAPPID", app), ("METAAPPSECRET", sec)) if not v]); sys.exit(1)
def get(path, **q):
    try:
        return json.load(urllib.request.urlopen(f"{G}/{path}?" + urllib.parse.urlencode(q), timeout=30))
    except urllib.error.HTTPError as e:
        b = json.loads(e.read() or b"{}"); print("error:", e.code, (b.get("error") or {}).get("message", "")[:200]); sys.exit(1)
mask = lambda t: print(f"::add-mask::{t}")
long_user = get("oauth/access_token", grant_type="fb_exchange_token", client_id=app, client_secret=sec, fb_exchange_token=short)["access_token"]
mask(long_user); print("long-lived user token: ok")
pages = get("me/accounts", fields="name,access_token,instagram_business_account", access_token=long_user)["data"]
page = next((p for p in pages if p.get("instagram_business_account")), None)
if not page:
    print("no page with Instagram found"); sys.exit(1)
mask(page["access_token"])
dbg = get("debug_token", input_token=page["access_token"], access_token=f"{app}|{sec}")["data"]
print("page:", page["name"].strip(), "| ig:", page["instagram_business_account"]["id"], "| valid:", dbg.get("is_valid"), "| expires_at:", dbg.get("expires_at"), "(0 = never)")
os.makedirs("data/ig", exist_ok=True)
blob = json.dumps({"page_id": page["id"], "ig_user_id": page["instagram_business_account"]["id"], "page_token": page["access_token"], "user_token": long_user})
subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-pass", "env:APPSECRET", "-out", "data/ig/token.enc"], input=blob.encode(), check=True)
print("stored encrypted: data/ig/token.enc")
