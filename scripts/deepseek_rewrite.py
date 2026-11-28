"""Hand text cleanup to DeepSeek: strip hedge filler from listing descriptions
without adding facts. A script check rejects any rewrite that adds a number or
capitalized name that wasn't in the source. Output: data/ebay/rewrites.json
(review queue; nothing is published from here)."""
import csv, html, json, os, re, sys, urllib.error, urllib.request
keys = [k for k in ((os.environ.get("DEEPSEEK_API_KEY") or "").strip(), (os.environ.get("DEEPSEEK_API_KEY_2") or "").strip()) if k]
key = keys[0] if keys else ""
# pick the first key that authenticates
for k in keys:
    try:
        urllib.request.urlopen(urllib.request.Request("https://api.deepseek.com/user/balance", headers={"Authorization": "Bearer " + k}), timeout=30)
        key = k; print("key", keys.index(k) + 1, "ok"); break
    except urllib.error.HTTPError as e:
        print("key", keys.index(k) + 1, "rejected:", e.code)
if not key:
    print("No DeepSeek key"); sys.exit(1)
LIMIT = int(os.environ.get("REWRITE_LIMIT", "20"))
items = json.load(open("data/ebay/items.json"))
audit = list(csv.DictReader(open("data/ebay/audit.csv")))
T = lambda h: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h or ""))).strip()
try:
    done = json.load(open("data/ebay/rewrites.json"))
except (OSError, ValueError):
    done = {}
RULES = (
    "You edit resale listing descriptions. Rewrite the description so it states plainly what is known. "
    "Remove filler hedges such as 'please inspect photographs', 'not independently verified', "
    "'no X is claimed', 'is not confirmed'. If something is unknown, leave it out entirely, "
    "unless the unknown changes what a buyer gets (e.g. 'not tested', 'not authenticated', 'missing piece'): keep those, stated once and briefly. "
    "Do NOT add any fact, number, name, date, material, measurement or claim that is not in the input. "
    "Keep every concrete fact and every flaw. Plain, confident, specific; no hype, no exclamation marks. "
    'Return JSON only: {"description": "..."}'
)
def facts(s):
    return set(re.findall(r"\d+(?:\.\d+)?", s)) | set(re.findall(r"\b[A-Z][a-zA-Z']{2,}\b", s))
n = 0
fails = 0
for row in audit:
    if n >= LIMIT: break
    iid = row["item_id"]
    if "hedging" not in row["gaps"] or iid in done: continue
    v = items[iid]; src = T(v.get("description"))
    body = json.dumps({"model": "deepseek-chat", "temperature": 0.2, "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": RULES},
                     {"role": "user", "content": json.dumps({"title": v.get("title"), "condition": v.get("condition"), "description": src})}]}).encode()
    req = urllib.request.Request("https://api.deepseek.com/chat/completions", data=body,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        out = json.loads(json.load(urllib.request.urlopen(req, timeout=120))["choices"][0]["message"]["content"])["description"].strip()
    except urllib.error.HTTPError as e:
        print("fail", iid, e.code, e.read()[:200].decode(errors="replace")); fails += 1
        if fails >= 3: break
        continue
    except Exception as e:
        print("fail", iid, type(e).__name__); fails += 1
        if fails >= 3: break
        continue
    added = sorted(facts(out) - facts(src + " " + (v.get("title") or "")))
    done[iid] = {"title": v.get("title"), "before": src, "after": out,
                 "status": "rejected: added " + ", ".join(added) if added else "ready for review"}
    n += 1
json.dump(done, open("data/ebay/rewrites.json", "w"), indent=1, sort_keys=True)
print(f"rewrote {n}; ready {sum(d['status']=='ready for review' for d in done.values())}; rejected {sum(d['status'].startswith('rejected') for d in done.values())}")
