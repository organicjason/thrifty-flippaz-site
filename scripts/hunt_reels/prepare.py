"""Step 1 of a hunt video: pull the hunt's clips and photos, write contact sheets + a manifest.

  python3 scripts/hunt_reels/prepare.py --folder <Drive folder link> --slug 2026-12-02-goodwill --out work/
  python3 scripts/hunt_reels/prepare.py --local <folder>             --slug ...                --out work/

The Drive folder must be shared "Anyone with the link" (no Google login needed this way).
Writes:
  <out>/raw/                 original files (not committed; render downloads again)
  <out>/sheets/*.jpg         one frame every 0.5 s (1 s for long clips), each stamped "name  12.5s"
  <out>/manifest.json        every file: kind, seconds, size, shot time, sheet pages
A Claude session reads the sheets and writes <out>/plan.json (see render.py); Jay approves it.
"""
import argparse, json, os, re, shutil, subprocess, sys, glob
from PIL import Image, ImageDraw, ImageOps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tf_style as S

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

VIDEO_EXT = (".mov", ".mp4", ".m4v", ".avi", ".mkv", ".webm")
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp")
TW, TH, COLS, ROWS = 270, 480, 6, 4


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:format_tags:stream=width,height",
                          "-of", "json", path], capture_output=True, text=True).stdout
    j = json.loads(out or "{}")
    fmt = j.get("format", {})
    tags = {k.lower(): v for k, v in fmt.get("tags", {}).items()}
    shot = tags.get("com.apple.quicktime.creationdate") or tags.get("creation_time")
    dims = next(((s.get("width"), s.get("height")) for s in j.get("streams", []) if s.get("width")), (None, None))
    return float(fmt.get("duration", 0) or 0), shot, dims


def label(im, text):
    d = ImageDraw.Draw(im)
    f = S.M(18)
    w = d.textlength(text, font=f)
    d.rectangle((0, 0, w + 12, 28), fill=(0, 0, 0))
    d.text((6, 4), text, font=f, fill=S.GOLD)
    return im


def tile(cells, path):
    sheet = Image.new("RGB", (COLS * TW, ROWS * TH), (20, 20, 20))
    for i, im in enumerate(cells):
        sheet.paste(im, ((i % COLS) * TW, (i // COLS) * TH))
    sheet.save(path, quality=82)


def video_sheets(path, name, sheets_dir, dur):
    step = 0.5 if dur <= 180 else 1.0
    tmp = os.path.join(sheets_dir, "_frames")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf",
                    f"fps={1 / step},scale={TW}:{TH}:force_original_aspect_ratio=increase,crop={TW}:{TH}",
                    "-q:v", "4", os.path.join(tmp, "%05d.jpg")], check=True)
    frames = sorted(glob.glob(os.path.join(tmp, "*.jpg")))
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", os.path.splitext(name)[0])
    pages, per = [], COLS * ROWS
    for p in range(0, len(frames), per):
        cells = [label(Image.open(f).convert("RGB"), f"{name}  {(p + i) * step:.1f}s") for i, f in enumerate(frames[p:p + per])]
        out = os.path.join(sheets_dir, f"{stem}_{p // per + 1:02d}.jpg")
        tile(cells, out)
        pages.append(os.path.basename(out))
    shutil.rmtree(tmp)
    return pages, step


def photo_sheets(photos, sheets_dir):
    pages, per = [], COLS * ROWS
    for p in range(0, len(photos), per):
        cells = []
        for path, name in photos[p:p + per]:
            im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
            im = S.cover(im).resize((TW, TH))
            cells.append(label(im, name))
        out = os.path.join(sheets_dir, f"photos_{p // per + 1:02d}.jpg")
        tile(cells, out)
        pages.append(os.path.basename(out))
    return pages


def fetch(folder, raw):
    import gdown
    os.makedirs(raw, exist_ok=True)
    got = gdown.download_folder(url=folder, output=raw, quiet=False, remaining_ok=True)
    if not got:
        sys.exit("Could not read the Drive folder. Share it as 'Anyone with the link' (Viewer) and try again.")


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--folder")
    g.add_argument("--local")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    raw = os.path.join(a.out, "raw")
    sheets = os.path.join(a.out, "sheets")
    os.makedirs(sheets, exist_ok=True)
    if a.folder:
        fetch(a.folder, raw)
    else:
        raw = a.local
    files, photos = [], []
    for root, _, names in os.walk(raw):
        for n in sorted(names):
            path = os.path.join(root, n)
            low = n.lower()
            if low.endswith(VIDEO_EXT):
                dur, shot, dims = probe(path)
                pages, step = video_sheets(path, n, sheets, dur)
                files.append({"name": n, "kind": "video", "seconds": round(dur, 2), "shot": shot, "size": dims,
                              "mb": round(os.path.getsize(path) / 1e6, 1), "sheet_step": step, "sheets": pages})
            elif low.endswith(IMAGE_EXT):
                photos.append((path, n))
                files.append({"name": n, "kind": "photo", "mb": round(os.path.getsize(path) / 1e6, 1)})
    photo_pages = photo_sheets(photos, sheets) if photos else []
    files.sort(key=lambda f: (f.get("shot") or "", f["name"]))
    manifest = {"slug": a.slug, "folder": a.folder, "files": files, "photo_sheets": photo_pages,
                "how": "Each sheet frame is stamped with its file and second. Write plan.json (see scripts/hunt_reels/render.py)."}
    json.dump(manifest, open(os.path.join(a.out, "manifest.json"), "w"), indent=1)
    print(f"{len(files)} files, {sum(len(f.get('sheets', [])) for f in files) + len(photo_pages)} sheets -> {a.out}")


if __name__ == "__main__":
    main()
