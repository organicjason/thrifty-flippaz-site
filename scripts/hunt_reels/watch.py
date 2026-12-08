#!/usr/bin/env python3
"""Watch Jay's Drive folder "TF Hunts" for new shoots. One subfolder = one hunt.

  python3 scripts/hunt_reels/watch.py --root <folder id> --state data/watch.json --ready ready.json

The folder is shared "Anyone with the link" (view), so no Google login or key is needed (gdown).
A subfolder is READY when its file list is the same on two checks in a row (the upload has finished)
and it hasn't been prepared yet. Writes ready.json: [{"slug", "name", "files": [{"id", "name"}]}].
The state file remembers every subfolder's last file list and which ones are done.
Slug = the subfolder name in lowercase with dashes ("2026-12-08 storage unit" -> 2026-12-08-storage-unit).
Drive folder pages list at most 50 files: keep each shoot under 50 clips/photos.
"""
import argparse, json, os, re, sys, time

MEDIA = re.compile(r"\.(mov|mp4|m4v|avi|mkv|webm|jpe?g|png|heic|heif|webp|mp3|m4a|wav|aac)$", re.I)


def slugify(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40].strip("-")
    return s if re.match(r"^[a-z0-9][a-z0-9-]{2,40}$", s) else None


def listing(root):
    import gdown
    files = gdown.download_folder(id=root, skip_download=True, quiet=True, remaining_ok=True) or []
    groups = {}
    for f in files:
        parts = [p for p in re.split(r"[\\/]", f.path) if p]
        # gdown paths may start with the root folder's own name; the hunt is the next level down
        if parts and parts[0] == "TF Hunts":
            parts = parts[1:]
        if len(parts) < 2 or not MEDIA.search(parts[-1]):
            continue  # loose files in the root, and non-media, are ignored
        groups.setdefault(parts[0], []).append({"id": f.id, "name": parts[-1]})
    return groups


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--ready", required=True)
    a = ap.parse_args()
    state = json.load(open(a.state)) if os.path.exists(a.state) else {"hunts": {}}
    try:
        groups = listing(a.root)
    except Exception as e:
        print(f"::warning::could not list TF Hunts: {type(e).__name__}: {e}")
        json.dump([], open(a.ready, "w"))
        return
    ready = []
    for name, files in sorted(groups.items()):
        slug = slugify(name)
        if not slug:
            print(f"::warning::folder name '{name}' can't become a hunt name (use letters, digits, spaces, dashes)")
            continue
        h = state["hunts"].setdefault(name, {"slug": slug, "done": False, "files": [], "checked": 0})
        ids = sorted(f["id"] for f in files)
        if h["done"]:
            if ids != h["files"]:
                print(f"{name}: new files after it was prepared; rename the folder (e.g. add 'part 2') to prepare them")
            continue
        if ids and ids == h["files"]:
            ready.append({"slug": slug, "name": name, "files": sorted(files, key=lambda f: f["name"])})
        else:
            print(f"{name}: {len(ids)} file(s), still uploading or first seen; ready on the next check if nothing changes")
        h["files"], h["checked"] = ids, int(time.time())
    json.dump(state, open(a.state, "w"), indent=1)
    json.dump(ready, open(a.ready, "w"), indent=1)
    print(f"{len(groups)} hunt folder(s), {len(ready)} ready")


if __name__ == "__main__":
    main()
