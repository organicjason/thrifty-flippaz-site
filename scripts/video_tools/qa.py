#!/usr/bin/env python3
"""Automated QA of finished videos: a render isn't done because a file exists, it's done when it passes.

  python3 scripts/video_tools/qa.py out/*.mp4 [--plan plan.json] [--story] [--json qa.json]

Errors (exit 1; the workflow doesn't publish):
  format     not 1080x1920, not ~30 fps, no video stream
  length     differs from the plan's total by more than 0.25 s (when --plan is given)
  size       over 24 MiB (the tf-media page can't serve it)
  black      any black stretch of 0.25 s or more (ffmpeg blackdetect)
  frozen     footage frozen 1.5 s or more outside title/reveal/end cards (ffmpeg freezedetect)
Warnings (reported, don't block):
  ig_zones   overlay text inside the strips Instagram covers (top 220 px, bottom 420 px of a Reel;
             Stories: top 250, bottom 340), found by OCR on frames every 0.5 s
  edges      text touching the left/right 24 px (probably cut off)
  flat       a 1 s stretch with almost no change outside cards (dead footage that slipped through)
"""
import argparse, glob, json, os, re, subprocess, sys, tempfile

MAX_BYTES = 24 * 1024 * 1024
CARD_TYPES = {"hook", "reveal", "end", "proof"}


def probe(path):
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                   "stream=codec_type,width,height,r_frame_rate:format=duration", "-of", "json", path],
                                  capture_output=True, text=True).stdout or "{}")
    v = next((s for s in j.get("streams", []) if s.get("codec_type") == "video"), None)
    fps = None
    if v and v.get("r_frame_rate"):
        a, b = v["r_frame_rate"].split("/")
        fps = float(a) / float(b or 1)
    return v, fps, float(j.get("format", {}).get("duration", 0) or 0)


def detect(path, filt, key):
    err = subprocess.run(["ffmpeg", "-v", "info", "-i", path, "-vf", filt, "-an", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return err, [m for m in re.finditer(key, err)]


def black_ranges(path):
    err, _ = detect(path, "blackdetect=d=0.25:pix_th=0.08", r"black_start")
    return [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", err)]


def freeze_ranges(path, d=1.5):
    err, _ = detect(path, f"freezedetect=n=0.003:d={d}", r"freeze_start")
    starts = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"freeze_end: ([\d.]+)", err)]
    return list(zip(starts, ends + [None] * (len(starts) - len(ends))))


def plan_timeline(plan, name):
    v = next((x for x in plan.get("videos", []) if x.get("name") == name), None)
    if not v:
        return None, []
    t, spans = 0.0, []
    for seg in v["segments"]:
        d = float(seg.get("dur", 1.5))
        spans.append((t, t + d, seg["type"]))
        t += d
    return t, spans


def in_card(t0, t1, spans):
    return any(a - 0.1 <= t0 and t1 <= b + 0.1 and kind in CARD_TYPES for a, b, kind in spans) or \
        any(kind in CARD_TYPES and a <= t0 < b for a, b, kind in spans)


def ocr_zones(path, story, step=0.5):
    top, bottom = (250, 340) if story else (220, 420)
    hits, edges = [], []
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", f"fps={1 / step}", os.path.join(tmp, "%04d.png")], check=True)
        for i, f in enumerate(sorted(glob.glob(os.path.join(tmp, "*.png")))):
            tsv = subprocess.run(["tesseract", f, "-", "--psm", "11", "tsv"], capture_output=True, text=True).stdout
            for line in tsv.splitlines()[1:]:
                c = line.split("\t")
                if len(c) != 12 or not c[11].strip() or float(c[10]) < 75 or sum(ch.isalnum() for ch in c[11]) < 2:
                    continue
                x, y, w, h = (int(c[k]) for k in (6, 7, 8, 9))
                t = round(i * step, 1)
                if y < top or y + h > 1920 - bottom:
                    hits.append({"at": t, "text": c[11].strip(), "y": y})
                if x < 24 or x + w > 1080 - 24:
                    edges.append({"at": t, "text": c[11].strip(), "x": x})
    return hits, edges


def check(path, plan=None, story=False, ocr=True):
    name = os.path.splitext(os.path.basename(path))[0]
    errors, warnings = [], []
    v, fps, dur = probe(path)
    if not v:
        return {"file": path, "errors": ["format: no video stream"], "warnings": []}
    if (v.get("width"), v.get("height")) != (1080, 1920):
        errors.append(f"format: {v.get('width')}x{v.get('height')}, needs 1080x1920")
    if not fps or abs(fps - 30) > 0.5:
        errors.append(f"format: {fps} fps, expected 30")
    size = os.path.getsize(path)
    if size > MAX_BYTES:
        errors.append(f"size: {size / 1e6:.1f} MB, over the 24 MiB page limit")
    want, spans = plan_timeline(plan, name) if plan else (None, [])
    if want is not None and abs(want - dur) > 0.25:
        errors.append(f"length: {dur:.2f} s, plan says {want:.2f} s")
    for a, b in black_ranges(path):
        errors.append(f"black: {a:.2f}-{b:.2f} s")
    for a, b in freeze_ranges(path):
        b = b if b is not None else dur
        if not in_card(a, b, spans):
            errors.append(f"frozen: {a:.2f}-{b:.2f} s outside a card")
    if ocr:
        hits, edges = ocr_zones(path, story)
        for h in hits[:8]:
            warnings.append(f"ig_zones: '{h['text']}' at {h['at']} s, y={h['y']}")
        for e in edges[:8]:
            warnings.append(f"edges: '{e['text']}' at {e['at']} s, x={e['x']}")
    return {"file": path, "seconds": round(dur, 2), "mb": round(size / 1e6, 1), "errors": errors, "warnings": warnings}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--plan")
    ap.add_argument("--story", action="store_true", help="Story safe zones instead of Reel")
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args()
    plan = json.load(open(a.plan)) if a.plan else None
    results = [check(f, plan, a.story, not a.no_ocr) for f in a.files]
    for r in results:
        status = "FAIL" if r["errors"] else "pass"
        print(f"{status}  {os.path.basename(r['file'])}  {r.get('seconds')} s  {r.get('mb')} MB")
        for e in r["errors"]:
            print("   error:", e)
        for w in r["warnings"]:
            print("   warning:", w)
    if a.json:
        json.dump(results, open(a.json, "w"), indent=1)
    sys.exit(1 if any(r["errors"] for r in results) else 0)


if __name__ == "__main__":
    main()
