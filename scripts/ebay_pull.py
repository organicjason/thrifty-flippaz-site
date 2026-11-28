"""Pull live listing details (condition notes, photos, price, status) from the
eBay Browse API for every id in data/ebay/item-ids.txt -> data/ebay/items.json.
Credentials come from env only; nothing secret is printed or written."""
import base64, json, os, sys, time, urllib.request, urllib.error, urllib.parse

def env(*names):
    for n in names:
        v = os.environ.get(n, "").strip()
        if v:
            return v
    return ""

app = env("EBAY_CLIENT_ID")
cert = env("EBAY_CLIENT_SECRET")
# Fall back to any eBay-looking secret names (EBAY_*, EPAPI_*, ...), matched by role.
allsec = json.loads(os.environ.get("ALL") or "{}")
def pick(words, avoid=()):
    for k, v in allsec.items():
        K = k.upper()
        if ("EBAY" in K or "EPAPI" in K or "EPN" in K) and any(w in K for w in words) and not any(a in K for a in avoid) and v:
            return v.strip()
    return ""
app = app or pick(("CLIENT_ID", "APP_ID", "APPID", "CLIENTID", "APP"), ("SECRET", "CERT", "DEV", "TOKEN"))
cert = cert or pick(("CLIENT_SECRET", "CERT", "SECRET"), ("TOKEN",))
if not app or not cert:
    print("Missing eBay client id/secret in environment"); sys.exit(1)

req = urllib.request.Request(
    "https://api.ebay.com/identity/v1/oauth2/token",
    data=urllib.parse.urlencode({"grant_type": "client_credentials",
                                 "scope": "https://api.ebay.com/oauth/api_scope"}).encode(),
    headers={"Authorization": "Basic " + base64.b64encode(f"{app}:{cert}".encode()).decode(),
             "Content-Type": "application/x-www-form-urlencoded"})
try:
    token = json.load(urllib.request.urlopen(req))["access_token"]
except urllib.error.HTTPError as e:
    print("Token request failed:", e.code, e.read()[:300].decode(errors="replace")); sys.exit(1)

ids = [l.strip() for l in open("data/ebay/item-ids.txt") if l.strip()]
out, missing = {}, {}
for i in ids:
    url = "https://api.ebay.com/buy/browse/v1/item/get_item_by_legacy_id?legacy_item_id=" + i
    r = urllib.request.Request(url, headers={"Authorization": "Bearer " + token,
                                             "X-EBAY-C-MARKETPLACE-ID": "EBAY_US"})
    try:
        d = json.load(urllib.request.urlopen(r))
    except urllib.error.HTTPError as e:
        missing[i] = e.code
        continue
    out[i] = {
        "title": d.get("title"),
        "condition": d.get("condition"),
        "conditionDescription": d.get("conditionDescription"),
        "conditionDescriptors": d.get("conditionDescriptors"),
        "price": (d.get("price") or {}).get("value"),
        "images": [d.get("image", {}).get("imageUrl")] + [x.get("imageUrl") for x in d.get("additionalImages", [])],
        "estimatedAvailabilities": d.get("estimatedAvailabilities"),
        "itemEndDate": d.get("itemEndDate"),
        "shortDescription": d.get("shortDescription"),
        "description": d.get("description"),
        "localizedAspects": d.get("localizedAspects"),
    }
    time.sleep(0.2)
json.dump(out, open("data/ebay/items.json", "w"), indent=1, sort_keys=True)
json.dump(missing, open("data/ebay/missing.json", "w"), indent=1, sort_keys=True)
print(f"pulled {len(out)} of {len(ids)}; not found/ended: {len(missing)}")
