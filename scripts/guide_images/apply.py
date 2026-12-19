"""Guide identification photos, step 3: put reviewed picks into the guides.

  python3 scripts/guide_images/apply.py --data gi [--slug one-guide]

Reads <data>/<slug>/r<N>/candidates.json + picks.json (written by the automatic visual selector):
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
PAIR_TAGS = ({"Older", "Later"}, {"Real", "Fake"})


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


def valid_pair_tags(tags):
    return len(tags) == 2 and any(set(tags) == pair for pair in PAIR_TAGS)


def section_plan(slug):
    path = os.path.join(ROOT, "data", "guide-quality", slug + ".json")
    if not os.path.exists(path):
        return {}
    record = json.load(open(path, encoding="utf-8"))
    return {item["title"]: item for item in record.get("sectionRequirements", [])}


def check_text(ch):
    return norm(" ".join([ch["title"], ch["lead"], ch.get("note", "")] +
                         [r["see"] + " " + r["means"] for r in ch["rows"]]))


def choose_check(g, f, plan):
    """Resolve exactly one section and enforce its photo count and comparison tags."""
    title = f.get("section")
    hits = [ch for ch in g["checks"] if title and ch.get("title") == title]
    if not hits:
        want = norm(f.get("anchor") or "")[:60]
        hits = [ch for ch in g["checks"] if want and want in check_text(ch)]
    if len(hits) != 1:
        return None, "matched no unique check"
    ch = hits[0]
    rule = plan.get(ch["title"])
    if not rule:
        return None, "has no section requirement"
    figures = ch.get("figures") or []
    required = rule.get("requiredPhotos")
    if not isinstance(required, int) or required < 1 or required > 2:
        return None, "has an invalid requiredPhotos value"
    if len(figures) >= required:
        return None, "already meets its required photo count"
    tag = f.get("tag")
    if rule.get("comparisonRequired"):
        if tag not in {"Older", "Later", "Real", "Fake"}:
            return None, "comparison photo has no valid tag"
        existing = [item.get("tag") for item in figures]
        if tag in existing:
            return None, "duplicates an existing comparison tag"
        future = existing + [tag]
        if len(future) == required == 2 and not valid_pair_tags(future):
            return None, "does not complete an Older/Later or Real/Fake pair"
    elif tag:
        return None, "non-comparison section unexpectedly has a comparison tag"
    return ch, None


def apply_json(d, rnd, slug, jpath, picks, by_code):
    """Put automatic, licensed picks into JSON sections without exceeding their benchmark plan."""
    g = json.load(open(jpath, encoding="utf-8"))
    plan = section_plan(slug)
    out_dir = os.path.join(ROOT, "public", "assets", "guide-photos", slug)
    os.makedirs(out_dir, exist_ok=True)
    n, skipped = 0, []
    for f in picks.get("figures", []):
        c = by_code.get(f["code"])
        if not c:
            print(f"  ! {slug}: no candidate {f['code']}")
            continue
        target, reason = choose_check(g, f, plan)
        if not target:
            skipped.append(f"{f['code']} ({reason})")
            continue
        im = fetch_image(c["image"]).convert("RGB")
        im.thumbnail((1200, 1200))
        name = f"{rnd}-{f['code']}"
        im.save(os.path.join(out_dir, name + ".webp"), "WEBP", quality=82)
        caption = f.get("caption", "")
        if f.get("verdict") == "wrong":
            caption = f"Not this: {f.get('why', '')} {caption}".strip()
        target.setdefault("figures", []).append({
            "src": f"/assets/guide-photos/{slug}/{name}.webp", "alt": f.get("alt", ""), "caption": caption,
            **({"tag": f["tag"]} if f.get("tag") else {}),
            "width": im.width, "height": im.height,
            "credit": {"name": (re.split(r"\s*\n", (c.get("creator") or c.get("title") or "Photo").strip())[0].strip() or "Photo")[:120], "url": c.get("page") or c["image"],
                       "license": c["license"], "licenseUrl": c.get("license_url") or c.get("page") or c["image"],
                       "via": c.get("source", "")[:60] or "the source"},
        })
        n += 1
    with open(jpath, "w", encoding="utf-8") as fh:
        json.dump(g, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    json.dump({"figures": n, "skipped": skipped}, open(os.path.join(d, "applied.json"), "w"))
    print(f"{slug}: {n} photos in" + (f"; not placed: {', '.join(skipped)}" if skipped else ""))
    return n


def assemble_comparisons(rounds, slug):
    """Stage complementary winners together. Replace an untagged example only
    after a complete pair has been downloaded. The original file stays intact."""
    from reuse import candidate_ok
    path = os.path.join(ROOT,"src","content","guide-data",slug+".json")
    guide = json.load(open(path))
    plan = section_plan(slug)
    pairs = {}
    for d in rounds:
        picks = json.load(open(os.path.join(d,"picks.json")))
        data = json.load(open(os.path.join(d,"candidates.json")))
        candidates = {c["code"]: c for point in data["points"] for c in point["candidates"]}
        for f in picks["figures"]:
            title = f.get("section")
            rule = plan.get(title,{})
            c = candidates.get(f["code"])
            if not (rule.get("comparisonRequired") and c and candidate_ok(c)):
                continue
            pairs.setdefault(title,{}).setdefault(f.get("tag"),(d,c,f))
    total = 0
    for ch in guide.get("checks",[]):
        group = pairs.get(ch["title"],{})
        if not valid_pair_tags(list(group)):
            continue
        if valid_pair_tags([f.get("tag") for f in ch.get("figures",[])]):
            continue
        if len({c["page"] for _,c,_ in group.values()}) != 2 or len({c["image"] for _,c,_ in group.values()}) != 2:
            continue
        figures = []
        for tag in (["Older","Later"] if "Older" in group else ["Real","Fake"]):
            d,c,f = group[tag]
            im = fetch_image(c["image"]).convert("RGB")
            im.thumbnail((1200,1200))
            import hashlib
            name = hashlib.sha256(c["image"].encode()).hexdigest()[:20]+".webp"
            target = os.path.join(ROOT,"public","assets","guide-photos",slug)
            os.makedirs(target,exist_ok=True)
            im.save(os.path.join(target,name),"WEBP",quality=82)
            figures.append(dict(src=f"/assets/guide-photos/{slug}/{name}",width=im.width,
                height=im.height,caption=f["caption"],alt=f["alt"],tag=tag,
                credit=dict(name=(c.get("creator") or c["title"])[:120],url=c["page"],
                    license=c["license"],licenseUrl=c.get("license_url") or c["page"],
                    via=c.get("source") or "the source")))
        ch["figures"] = figures
        total += 2
    if total:
        with open(path,"w") as out:
            json.dump(guide,out,indent=2,ensure_ascii=False)
            out.write("\n")
    return total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--slug")
    ap.add_argument("--writer", action="store_true")
    a = ap.parse_args()
    rounds = sorted(os.path.dirname(p) for p in glob.glob(os.path.join(a.data, a.slug or "*", "r*", "picks.json")))
    excluded = set(os.environ.get('GUIDE_PHOTO_EXCLUDE', '').split(','))
    total = 0
    if a.writer and a.slug and a.slug not in excluded:
        total = assemble_comparisons(rounds, a.slug)
    total += sum(apply_one(r) for r in rounds if os.path.basename(os.path.dirname(r)) not in excluded)
    print(f"total photos added: {total}")


if __name__ == "__main__":
    main()
