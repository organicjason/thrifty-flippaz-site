"""Tell Bing/Yahoo (IndexNow) about every page in the sitemap after each deploy."""
import json, re, sys, urllib.request
SITE = "https://thriftyflippaz.com"
KEY = "16b85b28459289745515f69d5fe74bc2"
UA = {"User-Agent": "Mozilla/5.0 (compatible; tf-indexnow/1.0; +https://thriftyflippaz.com)"}
def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read().decode()
urls = []
for sm in re.findall(r"<loc>([^<]+)</loc>", get(SITE + "/sitemap-index.xml")):
    urls += re.findall(r"<loc>([^<]+)</loc>", get(sm))
print(len(urls), "urls")
body = json.dumps({"host": "thriftyflippaz.com", "key": KEY,
                   "keyLocation": f"{SITE}/{KEY}.txt", "urlList": urls[:10000]}).encode()
req = urllib.request.Request("https://api.indexnow.org/indexnow", data=body, method="POST",
                             headers={**UA, "Content-Type": "application/json; charset=utf-8"})
try:
    r = urllib.request.urlopen(req, timeout=30); print("IndexNow:", r.status)
except urllib.error.HTTPError as e:
    print("IndexNow:", e.code, e.read()[:200]); sys.exit(0 if e.code in (200, 202) else 1)
