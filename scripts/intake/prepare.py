#!/usr/bin/env python3
"""Intake step 1: phone photos -> clean photos + one contact sheet per item.

Jay keeps one Google Drive folder ("TF Intake", shared "Anyone with the link", Viewer).
Inside it: ONE SUBFOLDER PER ITEM, any name ("levis", "lamp", "1"). Optional note.txt in a
subfolder: what he paid, where it came from, anything he knows. Loose photos in the top
folder are each treated as their own item.

  python3 scripts/intake/prepare.py --folder <drive link> --data <intake-data worktree>
  python3 scripts/intake/prepare.py --local <dir>         --data <dir>

For every item not seen before (state.json keyed by folder name + file list) it writes
  <data>/items/<id>/photos/1.jpg, 2.jpg ...   (auto-rotated, HEIC converted, long side 1600)
  <data>/items/<id>/sheet.jpg                 (numbered thumbnails, for identifying)
  <data>/items/<id>/item.json                 ({id, folder, photos, note, status: "new"})
Next: the nightly Claude run writes draft.json (see README), Jay answers, publish.py ships it.
"""
import argparse, hashlib, json, os, re, sys
from PIL import Image, ImageDraw, ImageFont, ImageOps

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp")
LONG = 1600


def font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/System/Library/Fonts/Helvetica.ttc"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "item"


def clean(src, dst):
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    im.thumbnail((LONG, LONG))
    im.save(dst, quality=88)
    return im


def sheet(images, title, out):
    cell, cols = 360, 4
    rows = (len(images) + cols - 1) // cols
    W, H = cols * (cell + 10) + 10, 60 + rows * (cell + 10)
    img = Image.new("RGB", (W, H), (246, 235, 205))
    d = ImageDraw.Draw(img)
    f = font(24)
    d.text((10, 14), title, fill=(11, 61, 36), font=f)
    for i, im in enumerate(images):
        t = im.copy()
        t.thumbnail((cell, cell))
        x, y = 10 + (i % cols) * (cell + 10), 60 + (i // cols) * (cell + 10)
        img.paste(t, (x + (cell - t.width) // 2, y + (cell - t.height) // 2))
        d.rectangle((x, y, x + 44, y + 32), fill=(11, 61, 36))
        d.text((x + 10, y + 3), str(i + 1), fill=(255, 199, 44), font=f)
    img.save(out, quality=85)


def groups(raw):
    """{item name: ([photo paths], note text)}: one per subfolder, plus one per loose photo."""
    out = {}
    for root, _, names in os.walk(raw):
        rel = os.path.relpath(root, raw)
        photos = sorted(os.path.join(root, n) for n in names if n.lower().endswith(IMAGE_EXT))
        note = ""
        for n in names:
            if n.lower().endswith((".txt", ".md")):
                note += open(os.path.join(root, n), errors="ignore").read().strip() + "\n"
        if rel == ".":
            for p in photos:
                out[os.path.splitext(os.path.basename(p))[0]] = ([p], "")
        elif photos:
            out[rel.split(os.sep)[0]] = (out.get(rel.split(os.sep)[0], ([], ""))[0] + photos, note.strip())
    return out


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--folder")
    g.add_argument("--local")
    ap.add_argument("--data", required=True)
    a = ap.parse_args()
    raw = a.local
    if a.folder:
        import gdown
        raw = "intake-raw"
        if not gdown.download_folder(url=a.folder, output=raw, quiet=True, remaining_ok=True):
            sys.exit("Could not read the Drive folder. Share it as 'Anyone with the link' (Viewer).")
    os.makedirs(os.path.join(a.data, "items"), exist_ok=True)
    sp = os.path.join(a.data, "state.json")
    state = json.load(open(sp)) if os.path.exists(sp) else {}
    new = 0
    for name, (photos, note) in sorted(groups(raw).items()):
        key = hashlib.sha1((name + "|" + "|".join(os.path.basename(p) for p in photos)).encode()).hexdigest()[:10]
        if state.get(name) == key:
            continue  # same folder, same photos: already done
        iid = slugify(name)
        if any(v == iid for k, v in ((k, slugify(k)) for k in state) if k != name):
            iid = f"{iid}-{key[:4]}"
        d = os.path.join(a.data, "items", iid)
        os.makedirs(os.path.join(d, "photos"), exist_ok=True)
        ims, kept = [], []
        for p in photos:
            try:
                dst = os.path.join(d, "photos", f"{len(kept) + 1}.jpg")
                ims.append(clean(p, dst))
                kept.append(os.path.basename(dst))
            except Exception as e:
                print(f"  ! {name}: skipped {os.path.basename(p)} ({e})")
        if not kept:
            continue
        sheet(ims, f"{name}  ({len(kept)} photos)", os.path.join(d, "sheet.jpg"))
        ip = os.path.join(d, "item.json")
        old = json.load(open(ip)) if os.path.exists(ip) else {}
        json.dump({**old, "id": iid, "folder": name, "photos": kept, "note": note,
                   "status": old.get("status", "new")}, open(ip, "w"), indent=1)
        state[name] = key
        new += 1
        print(f"{iid}: {len(kept)} photos" + (f", note: {note[:60]}" if note else ""))
    json.dump(state, open(sp, "w"), indent=1)
    print(f"{new} new or changed items")


if __name__ == "__main__":
    main()
