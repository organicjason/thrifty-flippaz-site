#!/usr/bin/env python3
"""Download a hunt's files from Drive by file id (public link, no login) into a folder.

  python3 scripts/hunt_reels/fetch.py --manifest hunts/<slug>/manifest.json --out raw/
  python3 scripts/hunt_reels/fetch.py --ready-item '{"files": [{"id": "...", "name": "IMG_1.MOV"}]}' --out raw/
Big videos are fine: gdown handles Drive's "can't scan this file for viruses" confirmation.
"""
import argparse, json, os, sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest")
    ap.add_argument("--ready-item")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    import gdown
    files = json.load(open(a.manifest)).get("drive_files") if a.manifest else json.loads(a.ready_item)["files"]
    if not files:
        sys.exit("no drive_files to fetch")
    os.makedirs(a.out, exist_ok=True)
    bad = []
    for f in files:
        dst = os.path.join(a.out, f["name"])
        if not gdown.download(id=f["id"], output=dst, quiet=True):
            bad.append(f["name"])
    print(f"fetched {len(files) - len(bad)}/{len(files)}" + (f"; failed: {', '.join(bad)}" if bad else ""))
    if bad:
        sys.exit(1)


if __name__ == "__main__":
    main()
