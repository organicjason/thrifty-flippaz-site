"""Offline checks for private, silent Studio edits. Never publishes or edits source files."""

import argparse, json, os, re, subprocess, sys, tempfile
from fractions import Fraction
from pathlib import Path
from PIL import Image, ImageOps
import yaml

from edit_examples import frame
from workspace import digest as sha

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_item_photos as helper


def read(path):
    return json.loads(path.read_text())


def inventory(repo, audit):
    src = repo / "src"
    sold = read(src / "data/sold-overrides.json")["items"]
    holds = read(src / "data/availability-holds.json")["itemIds"]
    sales = {}
    for s in read(src / "data/recent-sales.json")["sales"]:
        if s.get("slug"):
            sales.setdefault(s["slug"], []).append(
                {k: s.get(k) for k in ("price", "paid", "date", "where")}
            )
    products = {}
    for f in sorted((src / "content/products").glob("*.md")):
        p = yaml.safe_load(f.read_text().split("\n---", 1)[0].removeprefix("---"))
        for field in ("listingUrl", "ebayUrl"):
            match = re.search(r"ebay\.com/itm/(?:[^/]+/)?(\d+)", str(p.get(field)))
            if match:
                products.setdefault(match[1], {})[f.name] = p
                break
    items = read(audit)
    if not items or not products:
        raise ValueError("Missing catalog")
    rows = {}
    for num, item in items.items():
        candidates = list(products.get(num, {}).values())
        p = candidates[0] if len(candidates) == 1 else {}
        slug = p.get("slug")
        status = "verify"
        if num in holds or p.get("status") == "hold":
            status = "hold"
        if num in sold or slug in sold or slug in sales or p.get("status") == "sold":
            status = "sold"
        if len(candidates) > 1:
            status = "ambiguous"
        links = list(
            dict.fromkeys(
                u
                for u in item.get("images", [])
                if isinstance(u, str) and u.startswith("https://i.ebayimg.com/")
            )
        )
        rows[num] = dict(
            title=item.get("title", ""),
            slug=slug,
            links=links,
            status=status,
            sales=sales.get(slug, []),
        )
        if slug:
            rows[num]["gallery"] = "https://thriftyflippaz.com/shop/" + slug + "/"
    return rows


def photos(directory, helper, cache):
    seen = {}
    hashes = {}
    records = []
    reused = 0
    for p in sorted(directory.iterdir()):
        if (
            p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp")
            or p.is_symlink()
            or not p.is_file()
        ):
            continue
        key = sha(p)
        row = dict(name=p.name, sha256=key)
        records.append(row)
        if key in seen:
            row["copy_of"] = seen[key]
            continue
        seen[key] = p.name
        if key in cache:
            reused += 1
        else:
            with Image.open(p) as im:
                im = ImageOps.exif_transpose(im)
                cache[key] = dict(size=im.size, dhash=helper.dhash(im))
        row.update(cache[key])
        row["compare"] = [
            name for name, h in hashes.items() if helper.same(h, row["dhash"])
        ]
        hashes[p.name] = row["dhash"]
    if not records:
        raise ValueError("No supported photos")
    print(
        "Photos:",
        len(records),
        "| copies:",
        len(records) - len(seen),
        "| similar:",
        sum(bool(r.get("compare")) for r in records),
        "| cached:",
        reused,
    )
    return records


def film(path, plan, cache):
    cursor = 0
    if (
        not isinstance(plan, dict)
        or plan.get("publish") is not False
        or plan.get("mode") != "private_preview"
        or not isinstance(plan.get("shots"), list)
        or not plan["shots"]
        or not frame(plan.get("frames"))
    ):
        raise ValueError("Expected private preview")
    for shot in plan["shots"]:
        if (
            not isinstance(shot, dict)
            or not frame(shot.get("start"))
            or not frame(shot.get("end"))
            or shot["start"] != cursor
            or shot["end"] <= cursor
            or not isinstance(shot.get("cues", {}), dict)
            or any(
                not frame(v) or not cursor <= v < shot["end"]
                for v in shot.get("cues", {}).values()
            )
        ):
            raise ValueError("Gap, overlap or invalid cue")
        cursor = shot["end"]
    if cursor != plan["frames"] or plan["fps"] not in (24, 30):
        raise ValueError("Invalid timeline")
    key = sha(path)
    cached = key in cache
    if not cached:
        r = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-count_frames",
                "-show_entries",
                "stream=codec_type,width,height,r_frame_rate,avg_frame_rate,nb_read_frames,duration",
                "-of",
                "json",
                str(path.resolve()),
            ],
            capture_output=True,
            check=True,
            timeout=300,
        )
        if r.stderr:
            raise ValueError("Decode errors")
        streams = json.loads(r.stdout)["streams"]
        if len(streams) != 1 or streams[0]["codec_type"] != "video":
            raise ValueError("Expected one silent video stream")
        cache[key] = streams[0]
    s = cache[key]
    if (s["width"], s["height"]) != (1080, 1920) or any(
        Fraction(s[k]) != plan["fps"] for k in ("r_frame_rate", "avg_frame_rate")
    ):
        raise ValueError("Wrong size or rate")
    if (
        int(s["nb_read_frames"]) != cursor
        or abs(float(s["duration"]) - cursor / plan["fps"]) > 0.001
    ):
        raise ValueError("Movie length differs from timeline")
    print("Video", cursor, "frames", "cached" if cached else "decoded")
    return dict(file=path.name, sha256=key, frames=cursor, timeline=plan.get("example"))


def main():
    a = argparse.ArgumentParser(description=__doc__)

    a.add_argument("--audit", type=Path)
    a.add_argument("--find", action="append", default=[])
    a.add_argument("--photos", type=Path)
    a.add_argument(
        "--film", action="append", nargs=2, default=[], metavar=("VIDEO", "TIMELINE")
    )
    a.add_argument("--report", type=Path, required=True)
    args = a.parse_args()
    out = args.report
    if not (args.audit or args.photos or args.film) or (args.find and not args.audit):
        a.error("Choose checks. Lookup requires --audit.")
    if out.suffix != ".json" or out.is_symlink():
        a.error("Use a private JSON report")
    if out.resolve().is_relative_to(ROOT):
        a.error("Choose a private report outside the checkout")
    old = read(out) if out.exists() else {}
    if out.exists() and old.get("format") != "TF-studio-1":
        a.error("Refusing to overwrite unrelated file")
    version = sha(Path(__file__))
    cache = old.get("cache", {}) if old.get("version") == version else {}
    result = dict(
        format="TF-studio-1", version=version, cache=cache, films=[], issues=[]
    )
    if args.audit:
        rows = inventory(ROOT, args.audit)
        result["catalog"] = rows
        print(
            len(rows),
            "listings |",
            len({u for x in rows.values() for u in x["links"]}),
            "distinct photo URLs",
        )
        for term in args.find:
            matches = [
                i
                for i, x in rows.items()
                if term in (i, x["slug"])
                or (not term.isdecimal() and term.casefold() in x["title"].casefold())
            ]
            if len(matches) != 1:
                result["issues"].append(f"{term}: {len(matches)} matches, use exact ID")
                continue
            item = rows[matches[0]]
            print(
                matches[0],
                item["status"],
                len(item["links"]),
                "links",
                item.get("gallery", "no local match"),
            )
            if not item["links"] or item["status"] == "ambiguous":
                result["issues"].append("Check " + term)
    if args.photos:
        root = ROOT / "scripts"
        result["photos"] = photos(
            args.photos,
            helper,
            cache.setdefault(sha(root / "fetch_item_photos.py"), {}),
        )
    for index, (movie, timeline) in enumerate(args.film, 1):
        try:
            result["films"].append(
                film(Path(movie), read(Path(timeline)), cache.setdefault("video", {}))
            )
        except (
            ValueError,
            KeyError,
            TypeError,
            OSError,
            subprocess.SubprocessError,
            ZeroDivisionError,
        ) as ex:
            result["issues"].append(
                "Video " + str(index) + ": " + str(ex)
                if isinstance(ex, ValueError)
                else "Video " + str(index) + ": " + type(ex).__name__
            )
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=out.parent, delete=False) as tmp:
        json.dump(result, tmp, indent=2)
    os.replace(tmp.name, out)
    if result["issues"]:
        print(len(result["issues"]), "issue(s), see private report")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        print("Input check failed:", type(exc).__name__, file=sys.stderr)
        sys.exit(1)
