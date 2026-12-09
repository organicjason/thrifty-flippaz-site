"""Guide identification photos, step 3: put reviewed picks into the guides.

  python3 scripts/guide_images/apply.py --data gi [--slug one-guide]

Reads <data>/<slug>/r<N>/candidates.json + picks.json (written by the Claude review):
  {"figures": [{"code": "2B", "caption": "What the photo shows, tied to the guide's point",
                "alt": "Plain description of the image", "anchor": "exact words from the paragraph it belongs after",
                "verdict": "correct"}  |  {"verdict": "wrong", "why": "what image search shows here and why it's not it"}]}
Downloads each picked image, saves public/assets/guide-photos/<slug>/r<N>-<code>.webp (max 1200 px), and inserts a
<figure class="tf-idfig"> right after the paragraph holding the anchor (or under a closing
"Photo guide" section). Every figure carries its credit line + license link. Writes applied.json.
"""
import argparse, glob, html, io, json, os, re, urllib.request
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UA = "ThriftyFlippazGuidePhotos/1.0 (https://thriftyflippaz.com; thriftyflippaz@gmail.com)"


def fetch_image(url):
    if os.path.exists(url):  # local file (tests)
        return Image.open(url)
    data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60).read()
    return Image.open(io.BytesIO(data))


def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[*_`>#\[\]()]", "", s)).strip().lower()


def figure(slug, code, c, f, w, h):
    e = html.escape
    wrong = f.get("verdict") == "wrong"
    cap = (f"<b>Not this:</b> {e(f.get('why', ''))} " if wrong else "") + e(f.get("caption", ""))
    who = e(c.get("creator") or c.get("title") or "Photo")
    lic = f'<a href="{e(c["license_url"])}" rel="license noopener" target="_blank">{e(c["license"])}</a>' if c.get("license_url") else e(c["license"])
    credit = f'Photo: <a href="{e(c.get("page") or "")}" rel="noopener" target="_blank">{who}</a>, {lic}, via {e(c.get("source", ""))}'
    cls = "tf-idfig tf-idfig--wrong" if wrong else "tf-idfig"
    return (f'<figure class="{cls}"><img src="/assets/guide-photos/{slug}/{code}.webp" alt="{e(f.get("alt", ""))}" width="{w}" height="{h}" loading="lazy" />'
            f'<figcaption>{cap}<span class="tf-idfig__credit">{credit}</span></figcaption></figure>')


def insert(body, anchor, block):
    paras = re.split(r"(\n\s*\n)", body)
    want = norm(anchor or "")
    if want:
        for i in range(0, len(paras), 2):
            if want[:60] in norm(paras[i]):
                paras[i] = paras[i].rstrip() + "\n\n" + block
                return "".join(paras), True
    return body, False


def apply_one(d):
    slug = os.path.basename(os.path.dirname(d))
    rnd = os.path.basename(d)
    if not os.path.exists(os.path.join(d, "picks.json")) or os.path.exists(os.path.join(d, "applied.json")):
        return 0
    cand = json.load(open(os.path.join(d, "candidates.json")))
    picks = json.load(open(os.path.join(d, "picks.json")))
    by_code = {c["code"]: c for p in cand["points"] for c in p["candidates"] if c.get("code")}
    path = os.path.join(ROOT, cand["guide"])
    jpath = os.path.join(ROOT, "src", "content", "guide-data", slug + ".json")
    if os.path.exists(jpath):  # guide moved to JSON (2026-12-07): add figure objects, the template draws them
        return apply_json(d, rnd, slug, jpath, picks, by_code)
    raw = open(path, encoding="utf-8").read()
    fm_end = raw.index("\n---\n", 4) + 5
    fm, body = raw[:fm_end], raw[fm_end:]
    out_dir = os.path.join(ROOT, "public", "assets", "guide-photos", slug)
    os.makedirs(out_dir, exist_ok=True)
    leftovers, n = [], 0
    for f in picks.get("figures", []):
        c = by_code.get(f["code"])
        if not c:
            print(f"  ! {slug}: no candidate {f['code']}")
            continue
        im = fetch_image(c["image"]).convert("RGB")
        im.thumbnail((1200, 1200))
        name = f"{rnd}-{f['code']}"
        im.save(os.path.join(out_dir, name + ".webp"), "WEBP", quality=82)
        block = figure(slug, name, c, f, im.width, im.height)
        body, ok = insert(body, f.get("anchor"), block)
        if not ok:
            leftovers.append(block)
        n += 1
    if leftovers:
        sec = "## Photo guide\n\n" + "\n\n".join(leftovers) + "\n"
        m = re.search(r"\n## (Sources|Sources and further reading)\b", body)
        body = body[:m.start()] + "\n\n" + sec + body[m.start():] if m else body.rstrip() + "\n\n" + sec
    open(path, "w", encoding="utf-8").write(fm + body)
    json.dump({"figures": n}, open(os.path.join(d, "applied.json"), "w"))
    print(f"{slug}: {n} photos in")
    return n


def apply_json(d, rnd, slug, jpath, picks, by_code):
    """Put picks into a JSON guide: each photo goes into the check whose text holds its anchor,
    only where that check has no photo yet (two photos in one check must be a tagged Older/Later
    pair, which only a reviewer can decide). Photos with no free matching check are reported, not forced."""
    g = json.load(open(jpath, encoding="utf-8"))
    out_dir = os.path.join(ROOT, "public", "assets", "guide-photos", slug)
    os.makedirs(out_dir, exist_ok=True)
    n, skipped = 0, []
    for f in picks.get("figures", []):
        c = by_code.get(f["code"])
        if not c:
            print(f"  ! {slug}: no candidate {f['code']}")
            continue
        want = norm(f.get("anchor") or "")[:60]
        text_of = lambda ch: norm(" ".join([ch["title"], ch["lead"], ch.get("note", "")] + [r["see"] + " " + r["means"] for r in ch["rows"]]))
        hits = [ch for ch in g["checks"] if want and want in text_of(ch)]
        free = [ch for ch in hits if not ch.get("figures")]
        if not free:
            skipped.append(f"{f['code']} (anchor {'matched a check that already has a photo' if hits else 'matched no check'})")
            continue
        im = fetch_image(c["image"]).convert("RGB")
        im.thumbnail((1200, 1200))
        name = f"{rnd}-{f['code']}"
        im.save(os.path.join(out_dir, name + ".webp"), "WEBP", quality=82)
        caption = f.get("caption", "")
        if f.get("verdict") == "wrong":
            caption = f"Not this: {f.get('why', '')} {caption}".strip()
        free[0]["figures"] = [{
            "src": f"/assets/guide-photos/{slug}/{name}.webp", "alt": f.get("alt", ""), "caption": caption,
            "width": im.width, "height": im.height,
            "credit": {"name": (re.split(r"\s*\n", (c.get("creator") or c.get("title") or "Photo").strip())[0].strip() or "Photo")[:120], "url": c.get("page") or c["image"],
                       "license": c["license"], "licenseUrl": c.get("license_url") or c.get("page") or c["image"],
                       "via": c.get("source", "")[:60] or "the source"},
        }]
        n += 1
    with open(jpath, "w", encoding="utf-8") as fh:
        json.dump(g, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    json.dump({"figures": n, "skipped": skipped}, open(os.path.join(d, "applied.json"), "w"))
    print(f"{slug}: {n} photos in" + (f"; not placed: {', '.join(skipped)}" if skipped else ""))
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--slug")
    a = ap.parse_args()
    rounds = sorted(os.path.dirname(p) for p in glob.glob(os.path.join(a.data, a.slug or "*", "r*", "picks.json")))
    total = sum(apply_one(r) for r in rounds)
    print(f"total photos added: {total}")


if __name__ == "__main__":
    main()
