"""Render hunt videos from a plan file, in the Thrifty Flippaz Reel look.

  python3 scripts/hunt_reels/render.py --plan plan.json --src <folder of raw clips/photos> --out out/

Plan (JSON): {"slug": "...", "videos": [{"name": "hunt", "title": "...", "segments": [ ... ]}]}
Segment types (times in seconds; "src" is a file name from the hunt folder):
  hook    src, at (video only), dur, label, title, detail, price   - freeze + punch-in, hook text
  clip    src, start, dur, chip, chip_top                          - footage, optional chip
  photo   src, dur, chip, chip_top                                 - photo with slow push-in
  reveal  src, at, dur, top, big, sub                              - gold price/verdict reveal
  proof   src, at, crop [x0,y0,x1,y1], dur, label                  - screenshot card (crop to safe area)
  tagline src, start, dur, lines                                   - footage with centered lines
  end     dur, line, sub, extra                                    - green end card with logo
Silent on purpose: Jay adds music in the Instagram app. Nothing in a plan may be guessed:
prices, brands and names come from Jay or from what the footage shows.
"""
import argparse, json, os, subprocess, sys, html
from PIL import Image, ImageOps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tf_style as S

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

VIDEO_EXT = (".mov", ".mp4", ".m4v", ".avi", ".mkv", ".webm")
PAGES_CAP = 24 * 1024 * 1024  # Cloudflare Pages: 25 MiB per file


def find(src_dir, name):
    want = name.lower()
    files = os.listdir(src_dir)
    for f in files:
        if f.lower() == want:
            return os.path.join(src_dir, f)
    for f in files:  # uploads may carry a prefix like abcd1234-IMG_6237.mov
        if f.lower().endswith(want):
            return os.path.join(src_dir, f)
    sys.exit(f"plan names {name!r} but it is not in {src_dir}")


def is_video(path):
    return path.lower().endswith(VIDEO_EXT)


def video_frames(path, start, dur):
    n = round(dur * S.FPS)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", str(start), "-i", path, "-t", str(dur + 0.3),
                          "-vf", f"fps={S.FPS},scale={S.W}:{S.H}:force_original_aspect_ratio=increase,crop={S.W}:{S.H}",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    last = None
    for _ in range(n):
        buf = p.stdout.read(S.W * S.H * 3)
        if len(buf) == S.W * S.H * 3:
            last = Image.frombytes("RGB", (S.W, S.H), buf)
        if last is None:
            sys.exit(f"no frames from {path} at {start}s")
        yield last
    p.kill()


def raw_frame(path, at):
    """One full-resolution frame (no crop) - for proof screenshots."""
    out = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(at), "-i", path, "-frames:v", "1",
                          "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
    import io
    return Image.open(io.BytesIO(out)).convert("RGB")


def still(path, at=0.0):
    if is_video(path):
        return next(video_frames(path, at, 1 / S.FPS))
    return S.cover(ImageOps.exif_transpose(Image.open(path)).convert("RGB"))


def render_video(v, src_dir, out_path):
    tmp = out_path + ".tmp.mp4"
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{S.W}x{S.H}",
                            "-r", str(S.FPS), "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-movflags", "+faststart", tmp], stdin=subprocess.PIPE)
    put = lambda im: enc.stdin.write(im.convert("RGB").tobytes())
    total = 0.0
    for seg in v["segments"]:
        t, dur = seg["type"], float(seg.get("dur", 1.5))
        n = round(dur * S.FPS)
        total += dur
        path = find(src_dir, seg["src"]) if seg.get("src") else None
        if t == "hook":
            base = still(path, seg.get("at", 0))
            for f in range(n):
                z = 1.35 - 0.29 * (1 - (1 - min(f / 10, 1)) ** 3) if f < 10 else 1.06 - 0.06 * (f - 10) / max(1, n - 10)
                fr = S.shade(S.zoom(base, z), 0.7, 0.65).convert("RGBA")
                fr.alpha_composite(S.hook_layer(f, seg.get("label", "GOODWILL HUNT"), seg["title"], seg.get("detail", ""), seg.get("price")))
                put(fr)
        elif t in ("clip", "photo"):
            if t == "clip" and is_video(path):
                frames = video_frames(path, seg.get("start", 0), dur)
            else:
                base = still(path)
                frames = (S.zoom(base, 1.04 + 0.06 * f / n) for f in range(n))
            for f, fr in enumerate(frames):
                fr = S.shade(fr).convert("RGBA")
                if seg.get("chip"):
                    fr.alpha_composite(S.chip_layer(f, seg["chip"], top=seg.get("chip_top", False)))
                put(fr)
        elif t == "reveal":
            base = still(path, seg.get("at", 0))
            for f in range(n):
                fr = base.convert("RGBA")
                fr.alpha_composite(S.reveal_layer(f, seg.get("top", ""), seg["big"], seg.get("sub", "")))
                put(fr)
        elif t == "proof":
            shot = raw_frame(path, seg.get("at", 0)) if is_video(path) else ImageOps.exif_transpose(Image.open(path)).convert("RGB")
            if seg.get("crop"):
                shot = shot.crop(tuple(seg["crop"]))
            for f in range(n):
                put(S.proof_frame(f, shot, seg.get("label", "SOLD ON EBAY")))
        elif t == "tagline":
            for f, fr in enumerate(video_frames(path, seg.get("start", 0), dur)):
                fr = S.shade(fr, 0.5, 0.5).convert("RGBA")
                fr.alpha_composite(S.tagline_layer(f, seg["lines"]))
                put(fr)
        elif t == "end":
            for f in range(n):
                put(S.end_card(f, seg.get("line", "Follow for the next hunt"), seg.get("sub", "thriftyflippaz.com"), seg.get("extra")))
        else:
            sys.exit(f"unknown segment type {t!r}")
    enc.stdin.close()
    enc.wait()
    if enc.returncode:
        sys.exit("encode failed")
    # Keep every file under the Pages cap so the phone page can play it.
    if os.path.getsize(tmp) > PAGES_CAP:
        kbps = int(PAGES_CAP * 8 / 1000 / total * 0.92) - 64
        small = out_path + ".small.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp, "-c:v", "libx264", "-preset", "veryfast",
                        "-b:v", f"{kbps}k", "-maxrate", f"{kbps}k", "-bufsize", f"{2 * kbps}k", "-pix_fmt", "yuv420p",
                        "-c:a", "copy", "-movflags", "+faststart", small], check=True)
        os.replace(small, tmp)
    os.replace(tmp, out_path)
    return total


def page(slug, videos, out_dir):
    items = "".join(
        f'<section><h2>{html.escape(v.get("title", v["name"]))}</h2>'
        f'<video src="{v["name"]}.mp4" controls playsinline preload="metadata"></video>'
        f'<a href="{v["name"]}.mp4" download>Download {html.escape(v["name"])}.mp4</a></section>' for v in videos)
    doc = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Hunt {html.escape(slug)}</title><style>
body{{margin:0;background:#0B3D24;color:#FFF6E0;font:16px/1.5 system-ui,sans-serif;padding:21px}}
h1{{color:#FFC72C;font-size:22px}} h2{{font-size:18px;margin:34px 0 8px}}
video{{width:100%;max-width:420px;display:block;border-radius:13px;background:#000}}
a{{display:inline-block;margin-top:8px;color:#0B3D24;background:#FFC72C;padding:8px 13px;border-radius:21px;text-decoration:none;font-weight:700}}
p{{opacity:.8}}</style></head><body><h1>Hunt {html.escape(slug)}</h1>
<p>Silent on purpose: add music in Instagram. Save to Photos: tap a video, then Share, then Save Video.</p>{items}</body></html>"""
    open(os.path.join(out_dir, "index.html"), "w").write(doc)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", help="render just this video name")
    a = ap.parse_args()
    plan = json.load(open(a.plan))
    os.makedirs(a.out, exist_ok=True)
    vids = [v for v in plan["videos"] if not a.only or v["name"] == a.only]
    for v in vids:
        path = os.path.join(a.out, v["name"] + ".mp4")
        secs = render_video(v, a.src, path)
        print(f"{v['name']}: {secs:.1f}s, {os.path.getsize(path) / 1e6:.1f} MB")
    page(plan.get("slug", "hunt"), plan["videos"], a.out)


if __name__ == "__main__":
    main()
