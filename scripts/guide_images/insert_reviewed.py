"""Place reviewed candidates only. Run with the daily report and a JSON array
of {slug, page, section, caption, alt}. Use the exact heading or check title."""

from pathlib import Path
from PIL import Image, ImageOps
import datetime, hashlib, io, json, os, re, sys, urllib.request
import apply, daily, find


def download(c):
    req = urllib.request.Request(c["image"], headers={"User-Agent": find.UA})
    with urllib.request.urlopen(req, timeout=25) as response:
        if not daily.usable(dict(c, image=response.url)):
            raise ValueError("unexpected download destination")
        raw = response.read(16_000_001)
    if len(raw) > 16_000_000:
        raise ValueError("image too large")
    return raw


def convert(raw):
    with Image.open(io.BytesIO(raw)) as img:
        if (
            img.format not in ("JPEG", "PNG", "WEBP")
            or img.width * img.height > 24_000_000
            or getattr(img, "n_frames", 1) != 1
        ):
            raise ValueError("unsupported image")
        im = ImageOps.exif_transpose(img)
        im.thumbnail((1080, 1080))
        if min(im.size) < 150 or max(im.size) < 300:
            raise ValueError("too small for identification")
        buf = io.BytesIO()
        im.save(buf, "WEBP", quality=83)
        return buf.getvalue()


def place(text, is_json, slug, code, c, f, w, h):
    if not all(
        isinstance(f.get(k), str) and f[k].strip() and "\n" not in f[k]
        for k in ["section", "alt", "caption"]
    ):
        raise ValueError("missing visual review details")
    if not is_json:
        chunks = text.split("\n\n")
        hits = [
            i
            for i, p in enumerate(chunks)
            if re.search(r"(?:^|\n)#{2,3} " + re.escape(f["section"]) + r"$", p)
        ]
        if len(hits) != 1:
            raise ValueError("ambiguous heading: " + f["section"])
        i = hits[0] + 1
        if i >= len(chunks) or chunks[i].startswith(("#", "<figure")):
            raise ValueError("no distinct lead")
        chunks.insert(i + 1, apply.figure(slug, code, c, f, w, h))
        return "\n\n".join(chunks)
    g = json.loads(text)
    hits = [ch for ch in g["checks"] if ch["title"] == f["section"]]
    if len(hits) != 1 or hits[0].get("figures"):
        raise ValueError("check unavailable: " + f["section"])
    hits[0]["figures"] = [
        dict(
            src=f"/assets/guide-photos/{slug}/{code}.webp",
            alt=f["alt"],
            caption=f["caption"],
            width=w,
            height=h,
            credit=dict(
                name=c["creator"],
                url=c["page"],
                license=c["license"],
                licenseUrl=c["license_url"] or c["page"],
                via=c["source"],
            ),
        )
    ]
    return json.dumps(g, indent=2, ensure_ascii=False) + "\n"


def insert(report, approved, root, fetch=download):
    stamp = datetime.date.fromisoformat(report["day"]).strftime("%Y%m%d")
    changed = {}
    photos = {}
    seen = set()
    excluded = set(os.environ.get("GUIDE_PHOTO_EXCLUDE", "").split(","))
    for index, f in reversed(list(enumerate(approved, 1))):
        slug = f["slug"]
        if (
            not re.fullmatch("[a-z0-9-]+", slug)
            or slug in excluded
            or (root / "data/guide-quality" / f"{slug}.json").exists()
        ):
            raise ValueError("reserved guide: " + slug)
        entry = report["guides"][slug]
        if entry.get("held"):
            raise ValueError("held at search time")
        (c,) = [dict(c) for c in entry["candidates"] if c["page"] == f["page"]]
        if not daily.usable(c):
            raise ValueError("invalid photo source")
        c["creator"] = " ".join(c["creator"].split())
        c["license_url"] = {
            "CC0": "https://creativecommons.org/publicdomain/zero/1.0/",
            "Public domain": "",
        }.get(
            c["license"],
            c.get("license_url", "")
            .replace("http://", "https://")
            .split("deed.en")[0]
            .rstrip("/")
            + "/",
        )
        base = root / "src/content"
        files = [base / "guides" / f"{slug}.md", base / "guide-data" / f"{slug}.json"]
        (path,) = [p for p in files if p.is_file()]
        text = changed.get(path, path.read_text())
        if c["page"] in text or c["page"] in seen:
            raise ValueError("duplicate photo " + c["page"])
        seen.add(c["page"])
        code = f"r{stamp}-{index}A"
        dst = root / "public/assets/guide-photos" / slug / (code + ".webp")
        if dst.exists():
            raise ValueError("asset exists: " + str(dst))
        data = convert(fetch(c))
        digest = hashlib.sha256(data).hexdigest()
        if digest in seen:
            raise ValueError("duplicate image bytes")
        seen.add(digest)
        with Image.open(io.BytesIO(data)) as im:
            changed[path] = place(
                text, path.suffix == ".json", slug, code, c, f, *im.size
            )
        photos[dst] = data
    for path, data in photos.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    for path, body in changed.items():
        path.write_text(body)
    print(f"{len(photos)} photos staged on {len(changed)} guides")


if __name__ == "__main__":
    insert(
        json.loads(Path(sys.argv[1]).read_text()),
        json.loads(Path(sys.argv[2]).read_text()),
        Path(find.ROOT),
    )
