"""Builds post media the Cloudflare poster uses, and hosts it at https://tf-media.pages.dev:

  reels/<id>.mp4   9:16 Reel rendered with Remotion (reels/src/Reel.jsx): 1.5 s hook with headline +
                   price, fast whip cuts through smart-cropped eBay photos with info chips, price
                   reveal, end card. Silent: Jay posts Reels himself and adds music in Instagram.
                   Picks (Jay 2026-12-05): his best available items, priced $REEL_MIN_PRICE+ (25)
                   with REEL_MIN_PHOTOS+ (3) photos, highest price first, up to REEL_MAX (10) a night,
                   whether or not the item was already posted as a photo.
  sold/<slug>.jpg  9:16 "SOLD" Story card for each verified sale in the last 14 days
  manifest.json    {"reels": {id: url}, "sold": [{slug, title, date, url}]}

Stateless: each night it renders the current picks again, so the Pages project only holds media
for items that are still for sale. Only real data is drawn:
title and price from the site feed, sale facts from /feeds/sold.json.
"""
import html, datetime, io, json, os, random, re, shutil, subprocess, sys, urllib.parse, urllib.request

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

SITE = "https://www.thriftyflippaz.com"
POSTER = "https://tf-ig-poster.thriftyflippaz.workers.dev"
MEDIA = "https://tf-media.pages.dev"
OUT = "out"
REEL_MAX = int(os.environ.get("REEL_MAX", "10"))            # Reels per night (each ~1–2 min to render)
REEL_MIN_PRICE = float(os.environ.get("REEL_MIN_PRICE", "25"))
REEL_MIN_PHOTOS = int(os.environ.get("REEL_MIN_PHOTOS", "3"))
REELS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "reels")
GENERIC = re.compile(r"^(vintage|used|pre-?owned|unknown|assorted|various|n/?a)$", re.I)
W, H = 1080, 1920
UA = {"User-Agent": "Mozilla/5.0 (compatible; tf-media/1.0; +https://www.thriftyflippaz.com)"}
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def get(url, raw=False):
    b = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
    return b if raw else json.loads(b)


def font(size):
    try:
        return ImageFont.truetype(FONT, size)
    except Exception:
        return ImageFont.load_default()


def frame(img_bytes):
    """Photo centered on a blurred fill of itself, 1080x1920."""
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(img_bytes))).convert("RGB")
    bg = ImageOps.fit(im, (W, H)).filter(ImageFilter.GaussianBlur(40))
    bg = Image.blend(bg, Image.new("RGB", (W, H), (20, 20, 20)), 0.35)
    fg = ImageOps.contain(im, (W - 60, H - 520))
    bg.paste(fg, ((W - fg.width) // 2, 260 + (H - 520 - fg.height) // 2))
    return bg


def wrap(d, text, f, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= width:
            cur = t
        else:
            lines.append(cur); cur = w
    lines.append(cur)
    return lines[:3]


def bar(im, title, line2, banner=None):
    d = ImageDraw.Draw(im)
    if banner:
        f = font(170)
        d.rectangle([0, 40, W, 240], fill=(200, 30, 30))
        d.text((W // 2, 140), banner, font=f, fill="white", anchor="mm")
    d.rectangle([0, H - 300, W, H], fill=(15, 15, 15))
    f1, f2 = font(46), font(40)
    y = H - 270
    for ln in wrap(d, title, f1, W - 80):
        d.text((40, y), ln, font=f1, fill="white"); y += 58
    d.text((40, H - 80), line2, font=f2, fill=(245, 190, 60))
    return im


def fit_frame(img_bytes):
    """Whole photo, nothing cut off: the photo fitted inside 1080x1920, centred on a blurred,
    darkened fill made from the same photo (Jay 2026-12-05: crops cut items and text off)."""
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(img_bytes))).convert("RGB")
    bg = ImageOps.fit(im, (W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(40))
    bg = Image.blend(bg, Image.new("RGB", (W, H), (0, 0, 0)), 0.45)
    fg = im.copy(); fg.thumbnail((W, H), Image.LANCZOS)
    if fg.width < W and fg.height < H:          # small photo: scale up to fill the width
        r = min(W / fg.width, H / fg.height); fg = im.resize((round(im.width * r), round(im.height * r)), Image.LANCZOS)
    bg.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
    return bg


def smart_crop(img_bytes):
    import smartcrop
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(img_bytes))).convert("RGB")
    im.thumbnail((1600, 1600))
    r = smartcrop.SmartCrop().crop(im, W, H)["top_crop"]
    return im.crop((r["x"], r["y"], r["x"] + r["width"], r["y"] + r["height"])).resize((W, H), Image.LANCZOS)


_tracks = None
def loud(data, path):
    """Write the track loudness-normalized to -14 LUFS so it plays at normal social-video volume."""
    raw = path + ".raw"
    open(raw, "wb").write(data)
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", raw, "-t", "40", "-af",
                        "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "44100", "-ac", "2", path])
    os.remove(raw)
    if r.returncode:
        open(path, "wb").write(data)


def audio_level(path):
    """Mean/max volume of a rendered video, or None if it has no audio."""
    r = subprocess.run(["ffmpeg", "-i", path, "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"mean_volume: (-?[\d.]+) dB", r.stderr); x = re.search(r"max_volume: (-?[\d.]+) dB", r.stderr)
    return (float(m.group(1)), float(x.group(1))) if m and x else None


# Jay, 2026-11-30: library music rejected ("same repeated audio"). Videos render SILENT; Jay saves them
# from the review page and adds music in the Instagram app. Nothing picks music automatically.
MUSIC = False


def music():
    """A CC0 (no credit needed, commercial OK) music track from Openverse; None if unavailable."""
    global _tracks
    if _tracks is None:
        _tracks = []
        searches = [({"q": q, "license": "cc0"}, True) for q in ("upbeat music loop", "funk loop", "hip hop beat", "groove loop", "retro music")]
        searches += [({"q": q, "license_type": "commercial", "category": "music"}, False) for q in ("upbeat", "funk", "lofi")]
        for params, cc0 in searches:
            q = params["q"]
            try:
                r = get("https://api.openverse.org/v1/audio/?" + urllib.parse.urlencode({**params, "filter_dead": "true", "page_size": 20}))
            except Exception as e:
                print(f"openverse '{q}': {e}"); continue
            res = r.get("results", [])
            print(f"openverse '{q}': {r.get('result_count')} found, {len(res)} returned, durations {[t.get('duration') for t in res[:5]]}")
            for t in res:
                tags = " ".join((x.get("name") or "") for x in (t.get("tags") or [])).lower() + " " + (t.get("title") or "").lower()
                if not t.get("url") or not (15000 <= (t.get("duration") or 0) <= 180000):
                    continue
                if t.get("license") not in ("cc0", "by"):          # by-sa/nc/nd excluded
                    continue
                if cc0 and not re.search(r"music|loop|beat|groove|funk|melod|song|instrumental", tags):
                    continue
                _tracks.append({**{k: t.get(k) for k in ("id", "title", "creator", "url", "license", "license_url", "foreign_landing_url")}, "cc0_first": cc0})
    random.shuffle(_tracks)
    _tracks.sort(key=lambda t: not t.get("cc0_first"))          # CC0 (no credit needed) before CC BY
    for t in list(_tracks):
        try:
            data = get(t["url"], raw=True)
            if len(data) > 50_000:
                print(f"music: {t['title']} by {t['creator']} ({t['license']})")
                return t, data
        except Exception as e:
            print(f"music download failed {t['url'][:60]}: {e}")
        _tracks.remove(t)
    return None, None


def remotion_reel(item, path):
    job = os.path.join(REELS, "public", "job"); shutil.rmtree(job, ignore_errors=True); os.makedirs(job)
    photos = []
    for i, u in enumerate((item.get("images") or [])[:7]):
        try:
            fit_frame(get(u, raw=True)).save(f"{job}/p{i}.jpg", quality=88); photos.append(f"job/p{i}.jpg")
        except Exception:
            continue
    if len(photos) < 3:
        return None
    r = item.get("reel") or {}
    chips = [c for c in (r.get("maker"), r.get("era"), r.get("condition") and f"{r['condition']} condition")
             if c and not GENERIC.match(c.replace(" condition", ""))]
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    for attempt in range(2):                     # a silent result gets one retry with another track
        track, data = music() if MUSIC else (None, None)
        if data:
            loud(data, f"{job}/music.mp3")
        props = {"title": r.get("title") or item["caption"].split(" — ")[0], "detail": r.get("detail"),
                 "price": item["price"], "chips": chips[:4], "photos": photos, "music": "job/music.mp3" if data else None}
        json.dump(props, open(f"{job}/props.json", "w"))
        cmd = ["npx", "remotion", "render", "src/index.jsx", "Reel", os.path.abspath(path),
               f"--props={job}/props.json", "--log=error", "--concurrency=2"] + ([f"--browser-executable={chrome}"] if chrome else [])
        if subprocess.run(cmd, cwd=REELS, stdout=subprocess.DEVNULL).returncode != 0:
            return None
        if not MUSIC:
            return {"music": None, "audio_db": None}   # silent on purpose
        lvl = audio_level(path)
        print(f"audio check {item['id']} (try {attempt + 1}): {lvl}")
        if lvl and lvl[0] > -35:
            return {"music": track, "audio_db": lvl}
        if track in (_tracks or []):
            _tracks.remove(track)                  # that track is dead air; never use it again this run
    print(f"dropped {item['id']}: still silent after retry")
    os.remove(path)
    return None


def sold_video(sale, path):
    job = os.path.join(REELS, "public", "job"); shutil.rmtree(job, ignore_errors=True); os.makedirs(job)
    try:
        fit_frame(get(sale["image"], raw=True)).save(f"{job}/sold.jpg", quality=88)
    except Exception:
        return False
    track, data = music() if MUSIC else (None, None)
    if data:
        loud(data, f"{job}/music.mp3")
    json.dump({"title": sale["title"], "photo": "job/sold.jpg", "music": "job/music.mp3" if data else None}, open(f"{job}/props.json", "w"))
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    cmd = ["npx", "remotion", "render", "src/index.jsx", "Sold", os.path.abspath(path), f"--props={job}/props.json",
           "--log=error", "--concurrency=2"] + ([f"--browser-executable={chrome}"] if chrome else [])
    ok = subprocess.run(cmd, cwd=REELS, stdout=subprocess.DEVNULL).returncode == 0
    if ok and MUSIC:
        lvl = audio_level(path)
        print(f"audio check sold {sale['slug']}: {lvl}")
        if not lvl or lvl[0] <= -35:
            print(f"sold video {sale['slug']} silent: Instagram gets the still card instead")
            os.remove(path); return False
    return ok


def reel(item, path):
    tmp = f"/tmp/reel_{item['id']}"
    os.makedirs(tmp, exist_ok=True)
    frames = []
    for i, u in enumerate((item.get("images") or [])[:6]):
        try:
            im = frame(get(u, raw=True))
        except Exception:
            continue
        title = item["caption"].split("\n")[0].split(" — for sale in Santa Cruz")[0]
        im = bar(im, title, f"${item['price']:g}  ·  thriftyflippaz.com")
        p = f"{tmp}/{i}.jpg"; im.save(p, quality=90); frames.append(p)
    if len(frames) < 3:
        return False
    per = 1.7
    inputs, filt = [], []
    for i, p in enumerate(frames):
        inputs += ["-loop", "1", "-t", str(per), "-i", p]
        filt.append(f"[{i}:v]scale=1188:2112,zoompan=z='min(zoom+0.0009,1.1)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                    f":d={int(per * 30)}:s={W}x{H}:fps=30,setsar=1[v{i}]")
    filt.append("".join(f"[v{i}]" for i in range(len(frames))) + f"concat=n={len(frames)}:v=1:a=0,format=yuv420p[v]")
    n = len(frames)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-f", "lavfi", "-t", str(per * n), "-i",
           "anullsrc=channel_layout=stereo:sample_rate=44100", "-filter_complex", ";".join(filt),
           "-map", "[v]", "-map", f"{n}:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
           "-c:a", "aac", "-shortest", "-movflags", "+faststart", path]
    return subprocess.run(cmd).returncode == 0


def main():
    if os.environ.get("GITHUB_REF_NAME", "").startswith("media-run/music"):
        for params in ({"q": "music", "license": "cc0"}, {"license": "cc0", "category": "music"},
                       {"q": "upbeat", "license": "cc0"}, {"q": "beat", "license": "cc0", "source": "freesound"},
                       {"q": "upbeat", "license_type": "commercial", "category": "music"},
                       {"q": "loop", "license": "cc0", "category": "music"}, {"q": "upbeat"}):
            try:
                r = get("https://api.openverse.org/v1/audio/?" + urllib.parse.urlencode({**params, "page_size": 5}))
                print("TEST", params, "->", r.get("result_count"), [(t.get("license"), t.get("category"), t.get("duration"), (t.get("source") or "")) for t in r.get("results", [])[:3]])
            except Exception as e:
                print("TEST", params, "-> error", e)
        return
    os.makedirs(f"{OUT}/reels", exist_ok=True); os.makedirs(f"{OUT}/sold", exist_ok=True)
    queue = get(f"{SITE}/feeds/instagram.json")
    def price(q):
        try:
            return float(q.get("price") or 0)
        except (TypeError, ValueError):
            return 0.0
    picks = sorted((q for q in queue if price(q) >= REEL_MIN_PRICE and len(q.get("images") or []) >= REEL_MIN_PHOTOS),
                   key=price, reverse=True)[:REEL_MAX]
    print(f"reel picks ({len(picks)}): " + ", ".join(f"{q['id']} ${q.get('price')}" for q in picks))
    manifest = {"built": datetime.datetime.utcnow().isoformat() + "Z", "reels": {}, "sold": []}
    for q in picks:
        res = remotion_reel(q, f"{OUT}/reels/{q['id']}.mp4")
        if res:
            manifest["reels"][q["id"]] = f"{MEDIA}/reels/{q['id']}.mp4"
            manifest.setdefault("music", {})[q["id"]] = res["music"]
            manifest.setdefault("captions", {})[q["id"]] = q.get("caption", "")
    cutoff = (datetime.date.today() - datetime.timedelta(days=14)).isoformat()
    for s in get(f"{SITE}/feeds/sold.json"):
        if s["date"] < cutoff:
            continue
        try:
            im = bar(frame(get(s["image"], raw=True)), s["title"], "More finds: thriftyflippaz.com", banner="SOLD")
        except Exception:
            continue
        im.save(f"{OUT}/sold/{s['slug']}.jpg", quality=90)
        entry = {**{k: s[k] for k in ("slug", "title", "date")}, "url": f"{MEDIA}/sold/{s['slug']}.jpg"}
        if sold_video(s, f"{OUT}/sold/{s['slug']}.mp4"):
            entry["video"] = f"{MEDIA}/sold/{s['slug']}.mp4"
        manifest["sold"].append(entry)
    try:
        ap = json.load(open("data/media-approved.json"))
        approved = ap.get("approved", [])
        if ap.get("auto_approve"):      # Jay approved the template: everything it makes is approved
            approved = sorted(set(approved) | set(manifest["reels"]) | {"sold:" + x["slug"] for x in manifest["sold"]})
    except Exception:
        approved = []
    manifest["approved"] = approved
    json.dump(manifest, open(f"{OUT}/manifest.json", "w"), indent=1)
    # Review page: everything waiting for Jay's OK (nothing here posts until approved)
    cards = []
    for i, (rid, url) in enumerate(manifest["reels"].items(), 1):
        ok = "APPROVED" if rid in approved else "waiting for review"
        m = (manifest.get("music") or {}).get(rid)
        credit = f'Music: {m["title"]} by {m["creator"]} ({m["license"].upper()}, <a href="{m["foreign_landing_url"]}">source</a>)' if m else "No music"
        cap = html.escape((manifest.get("captions") or {}).get(rid, ""))
        cards.append(f'<div class="c"><b>R{i}</b> · {rid}<video src="{url}" controls playsinline preload="metadata"></video>'
                     f'<a class="b" href="{url}" download="{rid}.mp4">Save video</a><textarea readonly rows="5">{cap}</textarea></div>')
    for i, s in enumerate(manifest["sold"], 1):
        ok = "APPROVED" if "sold:" + s["slug"] in approved else "waiting for review"
        media_html = (f'<video src="{s["video"]}" controls playsinline preload="metadata"></video><a class="b" href="{s["video"]}" download="sold-{s["slug"]}.mp4">Save video</a>'
                      if s.get("video") else f'<img src="{s["url"]}"><a class="b" href="{s["url"]}" download="sold-{s["slug"]}.jpg">Save image</a>')
        cards.append(f'<div class="c"><b>S{i}</b> · SOLD {s["slug"]}{media_html}</div>')
    open(f"{OUT}/index.html", "w").write(
        "<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'><title>Review: Reels and SOLD cards</title>"
        "<style>body{font:16px system-ui;margin:12px;background:#111;color:#eee}.c{margin:0 0 28px}video,img{width:100%;max-width:420px;"
        "display:block;margin-top:6px;border-radius:8px}small{color:#f5be3c}.b{display:inline-block;margin:8px 0;padding:10px 16px;background:#f5be3c;color:#111;border-radius:20px;font-weight:700;text-decoration:none}"
        "textarea{width:100%;max-width:420px;background:#222;color:#eee;border:0;border-radius:8px;padding:8px}</style>"
        "<h2>Your videos</h2><p>These are silent on purpose. Save one, open Instagram, make a Reel or Story from it, add a song from Instagram's music, "
        "and paste the caption. Nothing here posts by itself.</p>"
        + "".join(cards))
    print(f"reels: {len(manifest['reels'])}, sold cards: {len(manifest['sold'])}")


if __name__ == "__main__":
    main()
