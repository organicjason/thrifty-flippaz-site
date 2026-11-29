"""DeepSeek lists Thrifty Flippaz items on Facebook Marketplace through the "DeepSeek Chrome" profile.

Pacing (Jay's rule): max 8 a day, 3-10 random minutes apart. Restricted designs never go on Marketplace.
Source: live site feed. Skips: repo already-listed.txt + items this script already listed (listed.json).
Run: "DeepSeek Marketplace" desktop shortcut, or the daily "TF DeepSeek Marketplace" scheduled task.
Flags: --scheduled (adds a random 0-40 min start delay), --dry (print the queue, list nothing), --max N.
"""
import asyncio, datetime, json, os, pathlib, random, re, socket, subprocess, sys, time, urllib.request

HOME = pathlib.Path(os.environ["USERPROFILE"]) / "tf-deepseek"
REPO = pathlib.Path(os.environ["USERPROFILE"]) / "thrifty-flippaz-site"
PROFILE = pathlib.Path(os.environ["LOCALAPPDATA"]) / "DeepSeekChrome"
PHOTOS = HOME / "photos"
STATE = HOME / "listed.json"
LOG = HOME / "marketplace.log"
FEED = "https://www.thriftyflippaz.com/feeds/instagram.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; tf-marketplace/1.0; +https://www.thriftyflippaz.com)"}
DAILY_MAX = 8

RESTRICTED = re.compile(r"cannabis|marijuana|weed|\b420\b|mushroom|shroom|psychedel|third.eye|nude|naked|topless|bong|pot leaf|hemp", re.I)
COND = [("like new", "Used - Like New"), ("excellent", "Used - Like New"), ("new", "New"),
        ("very good", "Used - Good"), ("good", "Used - Good"), ("fair", "Used - Fair")]
CATEGORIES = ["Antiques & Collectibles", "Arts & Crafts", "Men's clothing & shoes", "Women's clothing & shoes",
              "Jewelry & Accessories", "Toys & Games", "Hobbies", "Bags & Luggage", "Clothing & Accessories"]


def log(msg):
    line = f"{datetime.datetime.now():%Y-%m-%d %H:%M} {msg}"
    print(line)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()


def skip_ids(state):
    ids = set(state)
    f = REPO / "data" / "marketplace" / "already-listed.txt"
    if f.exists():
        ids |= {l.strip() for l in f.read_text().splitlines() if l.strip() and not l.startswith("#")}
    return ids


def queue(state):
    skip = skip_ids(state)
    out = []
    for x in json.loads(get(FEED)):
        lines = x["caption"].split("\n")
        if x["id"] in skip or RESTRICTED.search(x["caption"]):
            continue
        title = lines[0].split(" — for sale in Santa Cruz")[0][:150]
        body = [l for l in lines[1:] if not l.startswith("#") and not l.startswith("Shop it:")]
        desc = re.sub(r"\n{3,}", "\n\n", "\n".join(body)).strip()[:4900]
        c = next((l for l in lines if l.startswith("Condition:")), "").lower().split("—")[0]
        cond = next((v for k, v in COND if k in c), "Used - Good")
        price = int(round(float(x.get("price") or 0)))
        if price <= 0:
            continue
        out.append({"id": x["id"], "title": title, "price": price, "condition": cond, "desc": desc, "photo": x["image_url"]})
    return out


def ensure_chrome():
    try:
        socket.create_connection(("127.0.0.1", 9222), timeout=2).close()
        return
    except OSError:
        pass
    subprocess.Popen([os.environ["TF_CHROME"], "--remote-debugging-port=9222", f"--user-data-dir={PROFILE}",
                      "https://www.facebook.com/marketplace/you/selling"])
    time.sleep(8)


def task_for(item, photo_path):
    return f"""You are listing ONE item on Facebook Marketplace for the logged-in personal profile (Jay Sunshine).
Rules: do not message anyone, do not change any other listing or setting, do not list anything else.
If Facebook shows a login, checkpoint, captcha or verification screen, STOP and answer exactly: LOGIN_NEEDED

1. Go to https://www.facebook.com/marketplace/you/selling and look for a DRAFT whose title starts with:
   "{item['title'][:60]}"
   If found, open that draft to edit it. If not found, go to https://www.facebook.com/marketplace/create/item
2. Make the listing match exactly:
   Title: {item['title']}
   Price: {item['price']}
   Category: pick the closest of {CATEGORIES}
   Condition: {item['condition']}
   Description (paste exactly):
<<<
{item['desc']}
>>>
3. Upload this photo file (use the photo upload input): {photo_path}
   Wait until the photo preview shows.
4. Location: Santa Cruz, CA if asked. Leave delivery/shipping options as they are.
5. Click Next, then Publish. Wait until Facebook confirms it is listed.
Answer exactly DONE when published, or FAILED: <reason>."""


async def list_one(item):
    from browser_use import Agent
    try:
        from browser_use import Browser
    except ImportError:
        from browser_use import BrowserSession as Browser
    try:
        from browser_use import ChatDeepSeek
    except ImportError:
        from browser_use.llm import ChatDeepSeek

    PHOTOS.mkdir(parents=True, exist_ok=True)
    p = PHOTOS / (item["id"] + os.path.splitext(item["photo"].split("?")[0])[1])
    if not p.exists():
        p.write_bytes(get(item["photo"]))
    llm = ChatDeepSeek(model=os.environ.get("TF_DS_MODEL", "deepseek-chat"), api_key=os.environ["DEEPSEEK_API_KEY"])
    agent = Agent(task=task_for(item, str(p)), llm=llm, browser=Browser(cdp_url="http://127.0.0.1:9222", keep_alive=True),
                  use_vision=False, available_file_paths=[str(p)])
    hist = await agent.run(max_steps=60)
    return (hist.final_result() or "FAILED: no answer").strip()


def main():
    HOME.mkdir(parents=True, exist_ok=True)
    args = sys.argv[1:]
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    today = datetime.date.today().isoformat()
    left = DAILY_MAX - sum(1 for v in state.values() if v.get("date") == today and v.get("status") == "DONE")
    if "--max" in args:
        left = min(left, int(args[args.index("--max") + 1]))
    if REPO.exists():
        subprocess.run(["git", "-C", str(REPO), "pull", "--ff-only", "-q"])
    q = queue(state)
    log(f"{len(q)} items not on Marketplace yet; {max(left, 0)} slots today")
    if "--dry" in args:
        for i in q[:max(left, 0)]:
            print(f"  ${i['price']:>4}  {i['condition']:<16} {i['title']}")
        return
    if left <= 0 or not q:
        return
    if "--scheduled" in args:
        time.sleep(random.randint(0, 40 * 60))
    ensure_chrome()
    for n, item in enumerate(q[:left]):
        if n:
            gap = random.randint(180, 600)
            log(f"waiting {gap // 60} min")
            time.sleep(gap)
        log(f"listing {item['id']} (${item['price']})")
        try:
            res = asyncio.run(list_one(item))
        except Exception as e:  # keep going on one bad item
            res = f"FAILED: {e}"
        log(f"  -> {res[:200]}")
        if res.startswith("LOGIN_NEEDED"):
            log("Facebook wants a login/check. Open 'DeepSeek Chrome', sort it out, run again.")
            break
        state[item["id"]] = {"date": today, "status": "DONE" if res.startswith("DONE") else "FAILED", "note": res[:200]}
        STATE.write_text(json.dumps(state, indent=1))


if __name__ == "__main__":
    main()
