#!/usr/bin/env python3
"""Every photo of every shop item, on our own domain, for the item page gallery and Google Images.

  python3 scripts/fetch_item_photos.py            (run in CI after src/data/ebay-items.json is loaded)

Reads the eBay audit (src/data/ebay-items.json: item id -> images) and each product's ebayUrl, downloads
each listing photo (Jay's own photos) once, and saves public/assets/items/<slug>-<n>.jpg (longest side
1600 px, progressive JPEG). The product's own main photo (frontmatter `image`) stays first; eBay photos
that look the same as it (perceptual hash) are skipped, so the gallery never shows a photo twice.
Writes src/data/item-photos.json: {slug: [{src, width, height}]} (main photo first).
Both outputs are build products (gitignored); a missing eBay capture or a failed download just means
a shorter gallery, never a broken page. Already-downloaded files are reused (CI caches the folder).
"""
import concurrent.futures, glob, io, json, os, re, sys, urllib.request

from PIL import Image, ImageOps

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
OUT_DIR = P("public", "assets", "items")
MAX_PHOTOS = 12
UA = "ThriftyFlippazSite/1.0 (+https://thriftyflippaz.com)"


def frontmatter(path):
    raw = open(path, encoding="utf-8").read()
    fm = raw[4:raw.index("\n---\n", 4)]
    g = lambda k: (re.search(rf'^{k}:\s*"?(.*?)"?\s*$', fm, re.M) or [None, None])[1]
    return {"slug": g("slug") or os.path.basename(path)[:-3], "image": g("image"), "ebayUrl": g("ebayUrl")}


def dhash(im, size=8):
    g = im.convert("L").resize((size + 1, size), Image.LANCZOS)
    px = list(g.tobytes())
    bits = 0
    for r in range(size):
        for c in range(size):
            bits = (bits << 1) | (px[r * (size + 1) + c] > px[r * (size + 1) + c + 1])
    return bits


def same(a, b):
    return bin(a ^ b).count("1") <= 10


def load(src):
    if re.match(r"https?://", src):
        data = urllib.request.urlopen(urllib.request.Request(src, headers={"User-Agent": UA}), timeout=30).read()
        return Image.open(io.BytesIO(data))
    return Image.open(src if os.path.isabs(src) else P(src))


def save(im, dst):
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((1600, 1600), Image.LANCZOS)
    im.save(dst, "JPEG", quality=84, optimize=True, progressive=True)
    return im.size


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    try:
        audit = json.load(open(P("src", "data", "ebay-items.json")))
    except (FileNotFoundError, json.JSONDecodeError):
        audit = {}
    out, jobs = {}, []
    for path in sorted(glob.glob(P("src", "content", "products", "*.md"))):
        f = frontmatter(path)
        slug = f["slug"]
        photos = []
        main_hash = None
        if f["image"]:
            local = P("public", f["image"].lstrip("/"))
            if os.path.exists(local):
                im = Image.open(local)
                photos.append({"src": f["image"], "width": im.width, "height": im.height})
                main_hash = dhash(im)
        eid = re.search(r"/itm/(\d+)", f["ebayUrl"] or "")
        urls = [u for u in (audit.get(eid.group(1), {}).get("images") or [])] if eid else []
        urls = [u for u in urls if re.match(r"https://i\.ebayimg\.com/images/g/", u) or os.path.exists(str(u))][:MAX_PHOTOS]
        out[slug] = photos
        jobs.append((slug, urls, main_hash))

    def fetch(job):
        slug, urls, main_hash = job
        got, seen = [], ([main_hash] if main_hash is not None else [])
        for n, u in enumerate(urls, 1):
            dst = os.path.join(OUT_DIR, f"{slug}-{n}.jpg")
            try:
                if os.path.exists(dst) and os.path.getsize(dst) > 0:
                    im = Image.open(dst)
                    size = im.size
                else:
                    im = load(u)
                    size = save(im, dst)
                    im = Image.open(dst)
                h = dhash(im)
                if any(same(h, s) for s in seen):
                    continue
                seen.append(h)
                got.append({"src": f"/assets/items/{slug}-{n}.jpg", "width": size[0], "height": size[1]})
            except Exception as e:  # one bad photo never stops the gallery
                print(f"  ! {slug} photo {n}: {type(e).__name__}: {str(e)[:120]}")
        return slug, got

    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        for slug, got in ex.map(fetch, jobs):
            out[slug] = out[slug] + got
    json.dump(out, open(P("src", "data", "item-photos.json"), "w"), indent=1)
    multi = sum(1 for v in out.values() if len(v) > 1)
    print(f"item photos: {len(out)} items, {sum(len(v) for v in out.values())} photos, {multi} items with 2+")


if __name__ == "__main__":
    main()
