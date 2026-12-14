"""Guide identification photos, step 1: find licensed candidates and lay them out for review.

  python3 scripts/guide_images/find.py --out gi --count 8 [--slug one-guide]

For each guide picked (fewest ID photos first, Identification guides first):
  1. ID points: the things a reader has to SEE (tags, labels, marks, stamps, stitching).
     DeepSeek writes them from the guide text (cheap); without a key, headings + bold terms.
  2. Search Wikimedia Commons and Openverse for each point. Keep ONLY licenses that allow
     commercial reuse: CC0, public domain, CC BY, CC BY-SA (credit line required). No NC/ND.
  3. Write <out>/<slug>/r<N>/sheet.jpg (every candidate numbered, e.g. 2B = point 2, option B)
     and candidates.json (urls, license, creator, source page).
Each run is one search round per unfinished guide: <out>/<slug>/r<N>/ (sheet + candidates), and
<out>/<slug>/state.json remembers every image already seen. A point is complete when 2 searches in
a row (next query variation each time) turn up nothing new; a guide is complete when all its points are
(Jay, 2026-12-02: there are only so many ID photos; stop when search stops yielding new ones).
A Claude review then writes <out>/<slug>/r<N>/picks.json (see apply.py); apply.py inserts them.
Never: rehost an image whose license isn't on the allow list; guess what a photo shows.
"""
import argparse, glob, html, io, json, os, re, sys, time, urllib.parse, urllib.request
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from deepseek_budget import complete

GUIDES = os.path.join(ROOT, "src", "content", "guides")
QUALITY = os.path.join(ROOT, "data", "guide-quality")
UA = "ThriftyFlippazGuidePhotos/1.0 (https://thriftyflippaz.com; thriftyflippaz@gmail.com)"
OK_LICENSE = re.compile(r"^(cc0|public domain|pd|pdm|cc by(-sa)?( \d(\.\d)?)?.*)$", re.I)
BAD_LICENSE = re.compile(r"\b(nc|nd|non-?commercial|no ?deriv|fair use|gfdl)\b", re.I)
PER_POINT = 4
# Real photos only: book/magazine scans (djvu, pdf), TIFF archive masters and archaeology finds
# (Portable Antiquities Scheme "FindID") kept filling review sheets with unusable candidates (2026-12-06).
PHOTO_MIME = {"image/jpeg", "image/png", "image/webp"}
JUNK_TITLE = re.compile(r"FindID|\.(djvu|pdf|tiff?)\b|\bpage \d+\b|\bvol(ume)?\.? ?\d+", re.I)
STOP = set("a an and the of for with on in to or vs old vintage antique real fake how what is are".split())


def relevant(title, query):
    """Keep a candidate only if its title shares a real word with the query (drops random hits)."""
    words = {w for w in re.findall(r"[a-z0-9']+", query.lower()) if len(w) > 2 and w not in STOP}
    have = set(re.findall(r"[a-z0-9']+", (title or "").lower()))
    return bool(words & have) and not JUNK_TITLE.search(title or "")


def get_json(url, tries=3, timeout=40):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            return json.load(urllib.request.urlopen(req, timeout=timeout))
        except Exception as e:  # rate limits / transient
            if i == tries - 1:
                print("  ! fetch failed:", url[:90], e)
                return None
            time.sleep(3 * (i + 1))


def read_guide(path):
    raw = open(path, encoding="utf-8").read()
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.S)
    fm, body = (m.group(1), m.group(2)) if m else ("", raw)
    meta = dict(re.findall(r'^(\w+):\s*"?(.*?)"?\s*$', fm, re.M))
    return meta, body


def figures_in(body):
    return len(re.findall(r'class="tf-idfig"|!\[', body))


def json_guides():
    """Guides written as data (src/content/guide-data/*.json) as (path, meta, body). The body is
    plain text in heading form ("## Check: title") so point-finding and anchors work as for Markdown."""
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, "src", "content", "guide-data", "*.json"))):
        g = json.load(open(p, encoding="utf-8"))
        parts = [g.get("intro", "")]
        for ch in g.get("checks", []):
            parts.append(f"## {ch['title']}\n\n{ch['lead']}\n\n" + "\n".join(f"**{r['see']}**: {r['means']}" for r in ch["rows"]))
            parts += ['<figure class="tf-idfig">'] * len(ch.get("figures") or [])
        out.append((p, {"title": g["title"], "slug": g["slug"], "category": g["category"]}, "\n\n".join(parts)))
    return out


def pick_guides(count, slug=None, done=()):
    rows = []
    for p, meta, body in json_guides():
        s = meta["slug"]
        if (slug and s != slug) or (not slug and s in done):
            continue
        rows.append((figures_in(body), meta.get("category") != "Identification", s, p, meta, body))
    for p in sorted(glob.glob(os.path.join(GUIDES, "*.md"))):
        meta, body = read_guide(p)
        s = meta.get("slug") or os.path.splitext(os.path.basename(p))[0]
        if slug and s != slug:
            continue
        if not slug and s in done:
            continue
        rows.append((figures_in(body), meta.get("category") != "Identification", s, p, meta, body))
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    return rows[:count]


def complete_targets(points, body):
    """Repair an old search brief only when its anchor resolves unambiguously."""
    sections = []
    for line in body.splitlines():
        heading = re.match(r"^#{2,3}\s+(.+)", line)
        if heading:
            sections.append([heading[1].strip(), []])
        if sections:
            sections[-1][1].append(line)
    def norm(s):
        return " ".join(re.sub(r"[*_#`]", "", s or "").casefold().split())
    for p in points:
        if p.get("tag") or all(p.get(k) for k in ("anchor","description","section")):
            continue
        anchor = p.get("anchor") or p.get("point")
        if not norm(anchor):
            continue
        hits = [title for title, lines in sections if norm(anchor) in norm(" ".join(lines))]
        if len(hits) == 1:
            p.update(section=hits[0], anchor=anchor,
                     description=p.get("description") or p.get("point") or p.get("query"))
    return [p for p in points if all(p.get(k) for k in ("section","anchor","description","query","point"))]


def points_deepseek(meta, body):
    key = (os.environ.get("DEEPSEEK_API_KEY") or "").strip()
    if not key:
        return None
    prompt = (
        "This is a buyer's guide from a vintage resale shop. List the 4 to 8 things a reader must SEE to "
        "identify or value the item (tags, labels, marks, stamps, stitching, logos, packaging details). "
        "Only things the guide itself says. For each give: point (short label), query (3-6 word image search "
        "query for Wikimedia Commons that would show it; it MUST include the item or brand name, e.g. "
        "'Pyrex backstamp' not 'glass bowl bottom'; no brand-new products), anchor (an exact phrase of "
        "6-12 words copied from the guide paragraph that discusses it). Reply as JSON {\"points\": [...]}.\n\n"
        f"TITLE: {meta.get('title')}\n\n{body[:9000]}")
    try:
        out = json.loads(complete(key, [{"role": "user", "content": prompt}]))
        pts = [p for p in out.get("points", []) if p.get("query") and p.get("point")]
        return complete_targets(pts, body)[:8] or None
    except Exception as e:
        print("  ! DeepSeek failed, using headings:", e)
        return None


def points_fallback(meta, body):
    pts = []
    for line in body.splitlines():
        h = re.match(r"^#{2,3}\s+(.*)", line)
        b = re.findall(r"\*\*(.+?)\*\*", line)
        for t in ([h.group(1)] if h else []) + b:
            t = re.sub(r"[*_`\[\]]", "", t).strip(" .:?")
            if 3 < len(t) < 60 and t.lower() not in {p["point"].lower() for p in pts}:
                pts.append({"point": t, "query": t[:80], "anchor": t})
    return complete_targets(pts, body)[:8]


def points_from_benchmark(slug):
    """Use the research worker's explicit section targets; no human pick list is needed."""
    path = os.path.join(QUALITY, slug + ".json")
    if not os.path.exists(path):
        return None
    record = json.load(open(path, encoding="utf-8"))
    points = []
    for section in record.get("sectionRequirements", []):
        for target in section.get("photoTargets", []):
            if not all(target.get(key) for key in ("query", "description")):
                continue
            points.append({
                "point": f"{section['title']} — {target.get('tag') or 'example'}",
                "section": section["title"],
                "query": target["query"],
                "description": target["description"],
                "alt": target.get("alt") or target["description"],
                "tag": target.get("tag"),
                "anchor": target.get("anchor") or section["title"]
            })
    return points or None


def commons(query, *, offset=0, attempts=3, timeout=40):
    q = urllib.parse.urlencode({"action": "query", "format": "json", "generator": "search", "gsrsearch": query,
                                "gsrnamespace": 6, "gsrlimit": 10, "gsroffset": offset, "prop": "imageinfo", "iiprop": "url|extmetadata|mime",
                                "iiurlwidth": 1200, "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist|ImageDescription"})
    out = []
    result = get_json("https://commons.wikimedia.org/w/api.php?" + q, tries=attempts, timeout=timeout)
    if not isinstance(result, dict) or "error" in result:
        return None
    pages = result.get("query", {}).get("pages")
    # MediaWiki can return just batchcomplete for zero generator matches.
    if pages is None and "batchcomplete" in result:
        return []
    if not isinstance(pages, dict):
        return None
    for p in pages.values():
        ii = (p.get("imageinfo") or [{}])[0]
        if ii.get("mime") not in PHOTO_MIME:
            continue
        em = ii.get("extmetadata", {})
        lic = em.get("LicenseShortName", {}).get("value", "")
        if not OK_LICENSE.match(lic.strip()) or BAD_LICENSE.search(lic):
            continue
        out.append({"source": "Wikimedia Commons", "page": ii.get("descriptionurl"), "image": ii.get("thumburl") or ii.get("url"),
                    "license": lic, "license_url": em.get("LicenseUrl", {}).get("value", ""),
                    "creator": html.unescape(re.sub("<[^>]+>", "", em.get("Artist", {}).get("value", ""))).strip()[:80],
                    "title": p.get("title", "").replace("File:", "")})
    return out


def openverse(query):
    q = urllib.parse.urlencode({"q": query, "license_type": "commercial", "page_size": 8, "mature": "false"})
    out = []
    result = get_json("https://api.openverse.org/v1/images/?" + q)
    time.sleep(1.2)
    if not isinstance(result, dict) or not isinstance(result.get("results"), list):
        return None
    for r in result["results"]:
        lic = (r.get("license") or "").lower()
        if lic not in ("cc0", "pdm", "by", "by-sa"):
            continue
        name = {"cc0": "CC0", "pdm": "Public domain"}.get(lic, f"CC {lic.upper()} {r.get('license_version') or ''}".strip())
        out.append({"source": r.get("source") or r.get("provider") or "Openverse", "page": r.get("foreign_landing_url"),
                    "image": r.get("url"), "license": name, "license_url": r.get("license_url", ""),
                    "creator": (r.get("creator") or "")[:80], "title": (r.get("title") or "")[:80]})
    return out


def thumb(url):
    try:
        data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=40).read()
        im = Image.open(io.BytesIO(data)).convert("RGB")
        im.thumbnail((300, 300))
        return im
    except Exception:
        return None


def sheet(slug, title, points, out_path):
    font = ImageFont.load_default(size=16) if hasattr(ImageFont, "load_default") else None
    rows = [p for p in points if p["candidates"]]
    W, CELL, LAB = 4 * 310 + 10, 310, 58
    H = 60 + sum(CELL + LAB + 10 for _ in rows) or 120
    img = Image.new("RGB", (W, max(H, 120)), (246, 235, 205))
    d = ImageDraw.Draw(img)
    d.text((10, 10), f"{title}  [{slug}]", fill=(11, 61, 36), font=font)
    y = 50
    for i, p in enumerate(rows, 1):
        d.text((10, y), f"{i}. {p['point']}   (search: {p['query']})", fill=(11, 61, 36), font=font)
        y += 26
        for j, c in enumerate(p["candidates"][:PER_POINT]):
            code = f"{i}{'ABCD'[j]}"
            c["code"] = code
            x = 10 + j * 310
            if c.get("_im"):
                img.paste(c["_im"], (x + (300 - c["_im"].width) // 2, y))
            d.rectangle((x, y, x + 300, y + 300), outline=(11, 61, 36))
            d.rectangle((x, y, x + 48, y + 24), fill=(11, 61, 36))
            d.text((x + 6, y + 3), code, fill=(255, 199, 44), font=font)
            d.text((x, y + 304), f"{c['license'][:22]} · {c['source'][:16]}", fill=(60, 60, 60), font=font)
        y += CELL + LAB - 26 + 10
    img.save(out_path, quality=85)


VARIANTS = ["", " label", " close up", " marking", " vintage example", " detail"]
DRY_LIMIT = 2  # two searches in a row with nothing new = that point is complete


def load_state(d):
    p = os.path.join(d, "state.json")
    return json.load(open(p)) if os.path.exists(p) else None


def pending_review(d):
    # Already-applied legacy rounds predate selection.json. An uncommitted
    # pick alone still waits for review. Never erase an unresolved round.
    return any(not os.path.exists(os.path.join(r, "selection.json"))
               and not os.path.exists(os.path.join(r, "applied.json"))
               for r in glob.glob(os.path.join(d, "r*") )
               if os.path.exists(os.path.join(r, "candidates.json")))


TARGET_FIELDS = ("point", "section", "query", "description", "alt", "tag", "anchor")


def reconcile_targets(st, targets):
    """Carry progress only across identical requirements. Never reuse a prior round number."""
    if not targets:
        return
    remaining = list(st["points"])
    points = []
    for target in targets:
        match = next((i for i, old in enumerate(remaining)
                      if all(old.get(k) == target.get(k) for k in TARGET_FIELDS)), None)
        points.append(remaining.pop(match) if match is not None else target)
    if points != st["points"]:
        st["points"] = points
        st["complete"] = all(p.get("done") for p in points)


def queue(out, count, slug=None):
    """Guides needing photos: never-searched first (fewest photos, Identification first), then unfinished ones.
    Skips complete guides and guides still waiting for review."""
    fresh, again, planned = [], [], []
    for figs, not_id, s, path, meta, body in pick_guides(10 ** 6, slug):
        d = os.path.join(out, s)
        st = load_state(d)
        targets = points_from_benchmark(s)
        if st:
            if pending_review(d):
                continue
            if targets:
                reconcile_targets(st, targets)
                st["guide"] = os.path.relpath(path, ROOT)
            else:
                # Never reset completed legacy searches or their history.
                complete_targets(st["points"], body)
            if st.get("complete"):
                continue
        (planned if targets else again if st else fresh).append((s, path, meta, body, st))
    again.sort(key=lambda r: r[4].get("round", 0))
    planned.sort(key=lambda r: (r[4] or {}).get("round", 0))
    return (planned + fresh + again)[:count]


def search_round(st):
    """One more search per unfinished point, with the next query variation. Returns new candidates per point."""
    found = []
    for p in st["points"]:
        if p.get("done"):
            continue
        if not all(p.get(k) for k in ("section","anchor","description","query")):
            print("  ~ no unique source section, waiting for a benchmark")
            continue
        tried = p.setdefault("tried", [])
        nxt = next((v for v in VARIANTS if (p["query"] + v) not in tried), None)
        if nxt is None:
            p["done"] = True
            continue
        q = p["query"] + nxt
        seen = set(p.setdefault("seen", []))
        sources = (commons(q), openverse(q))
        failed = any(rows is None for rows in sources)
        new = []
        for c in (candidate for rows in sources if rows for candidate in rows):
            if c["image"] and c["image"] not in seen and relevant(c.get("title"), q):
                c["_im"] = thumb(c["image"])
                if c["_im"]:
                    seen.add(c["image"])
                    new.append(c)
                else:
                    bad = p.setdefault("thumb_fail", {})
                    bad[c["image"]] = bad.get(c["image"], 0) + 1
                    if bad[c["image"]] >= 3:
                        seen.add(c["image"])
                    else:
                        failed = True
            if len(new) >= PER_POINT:
                break
        p["seen"] = sorted(seen)
        if failed and not new:
            p["inconclusive"] = p.get("inconclusive", 0) + 1
            print(f"  ~ {p['point']}: incomplete search, retaining query")
        else:
            tried.append(q)
            p["dry"] = 0 if new else p.get("dry", 0) + 1
            if p["dry"] >= DRY_LIMIT:
                p["done"] = True
        found.append({key: p.get(key) for key in
                      ("point", "section", "description", "alt", "tag", "anchor")} |
                     {"query": q, "candidates": new})
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--count", type=int, default=8)
    ap.add_argument("--slug")
    a = ap.parse_args()
    for slug, path, meta, body, st in queue(a.out, a.count, a.slug):
        d = os.path.join(a.out, slug)
        os.makedirs(d, exist_ok=True)
        if not st:
            pts = points_from_benchmark(slug) or points_deepseek(meta, body) or points_fallback(meta, body)
            st = {"slug": slug, "guide": os.path.relpath(path, ROOT), "title": meta.get("title"), "round": 0,
                  "points": [{key: p.get(key) for key in TARGET_FIELDS} for p in pts]}
        if not st["points"]:
            print(f"{slug}: no usable photo targets")
            continue
        st["round"] += 1
        found = search_round(st)
        st["complete"] = all(p.get("done") for p in st["points"])
        n = sum(len(f["candidates"]) for f in found)
        if n:
            r = os.path.join(d, f"r{st['round']}")
            os.makedirs(r, exist_ok=True)
            sheet(slug, f"{meta.get('title', slug)}  - round {st['round']}", found, os.path.join(r, "sheet.jpg"))
            for f in found:
                for c in f["candidates"]:
                    c.pop("_im", None)
            json.dump({"slug": slug, "guide": st["guide"], "round": st["round"], "points": found},
                      open(os.path.join(r, "candidates.json"), "w"), indent=1)
        json.dump(st, open(os.path.join(d, "state.json"), "w"), indent=1)
        left = sum(not p.get("done") for p in st["points"])
        print(f"{slug}: round {st['round']}, {n} new candidates, {left} points still searching" + (" - COMPLETE" if st["complete"] else ""))


if __name__ == "__main__":
    main()
