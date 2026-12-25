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
Video-level options (all optional; scripts/video_tools/ and fx.py):
  transition  "whip" (default) | "fade" | "cut"      between segments (reveal/proof/end cards always fade in unless the
              segment says otherwise); a segment's own "transition" wins
  grain       film grain strength, default 5 (0 = off)
  bpm         snap every segment length to this beat grid; "beats": true uses the music file's tempo
              from the analysis. A segment with "keep_dur": true is left as written.
Segment options when render.py gets --analysis (analysis.json from scripts/video_tools/analyze.py):
  captions    clip/tagline: only source-bound approved first-party cues; legacy unverified transcript never becomes captions
  reframe     clip/tagline: the 9:16 crop follows the item (default on when subjects exist; false = off)
  push        how much extra room portrait footage gets for following (default 1.15)
  spotlight / cutout   clip/tagline: composite the masks made by scripts/video_tools/masks.py (--masks)
Silent on purpose: Jay adds music in the Instagram app. Nothing in a plan may be guessed:
prices, brands and names come from Jay or from what the footage shows.
"""
import argparse, json, os, subprocess, sys, html
from PIL import Image, ImageOps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tf_style as S
import fx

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


def approved_caption_groups(source, start, duration, approvals, cache_dir):
    if not approvals or not cache_dir:return None
    import sys
    from pathlib import Path
    scripts=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(scripts));sys.path.insert(0,str(scripts/'studio'))
    from video_api import file_hash
    from video_story import verified_ranges
    from source_analysis import cached_speech,speech_receipt_ref
    from compile_scene_graph import safe_text
    h=file_hash(Path(source));record=Path(approvals)/(h+'.json')
    if not record.is_file():return None
    approval=json.loads(record.read_text())
    ranges=verified_ranges(approval,h)
    if not ranges:return None
    # Same immutable receipt and claim Studio consumes. This offline adapter
    # must never analyze missing speech, create a receipt, or call a model.
    name=speech_receipt_ref(h,'caption',approval,[])['receipt']
    if not (Path(cache_dir)/name).is_file():return None
    class ReadOnly:
        def read(self,key):
            p=Path(cache_dir)/key
            return json.loads(p.read_text()) if p.is_file() else None
    def unavailable():raise ValueError('Caption receipt not available; no retry')
    cues=cached_speech(ReadOnly(),Path(source),h,'caption',approval,unavailable)
    groups=[]
    for cue in cues:
        a,b=cue['start_ms'],cue['end_ms']
        if not any(lo<=a<b<=hi for lo,hi in ranges):raise ValueError('Caption exceeds approved source interval')
        safe_text(cue['text'])
        if start*1000<=a<b<=(start+duration)*1000:
            # Segment timing is known; individual word timing is not. Do not
            # fabricate it. Existing renderer displays the complete cue together.
            groups.append([dict(w=cue['text'],start=a/1000,end=b/1000)])
    return groups or None


def render_video(v, src_dir, out_path, analysis=None, masks_dir=None, approvals=None, speech_cache=None):
    tmp = out_path + ".tmp.mp4"
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{S.W}x{S.H}",
                            "-r", str(S.FPS), "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-movflags", "+faststart", tmp], stdin=subprocess.PIPE)
    grain = float(v.get("grain", 5))
    out = fx.Writer(enc.stdin, fx.Grain(grain) if grain > 0 else None)
    put = out.put
    files = (analysis or {}).get("files", {})
    bpm = v.get("bpm") or ((analysis or {}).get("music") or {}).get("bpm") if (v.get("bpm") or v.get("beats")) else None
    total = 0.0
    for i, seg in enumerate(v["segments"]):
        t, dur = seg["type"], float(seg.get("dur", 1.5))
        if bpm and not seg.get("keep_dur"):
            dur = fx.snap(dur, bpm)
        n = round(dur * S.FPS)
        total += dur
        path = find(src_dir, seg["src"]) if seg.get("src") else None
        info = files.get(os.path.basename(path)) if path else None
        # text cards (reveal, proof, end) fade in: a whip drags their big text sideways and smears it
        out.cut("cut" if i == 0 else seg.get("transition", "fade" if t in ("end", "reveal", "proof") else v.get("transition", "whip")))

        def footage(start, d):
            """Video frames for a clip/tagline: reframed to follow the subject when the analysis has one."""
            subj = (info or {}).get("subjects")
            if seg.get("reframe", True) and subj and any(s.get("x") is not None for s in subj):
                return fx.reframed_frames(path, start, d, subj, S.FPS, float(seg.get("push", 1.15)))
            return video_frames(path, start, d)

        mdir = os.path.join(masks_dir, v["name"], str(i)) if masks_dir else None
        effect = (fx.spotlight if seg.get("spotlight") else fx.cutout if seg.get("cutout") else None) \
            if mdir and os.path.isdir(mdir) else None

        def fxed(fr, f):
            if not effect:
                return fr
            m = fx.load_mask(mdir, f)
            return effect(fr, m, f) if m is not None else fr

        def captions_for(start, d):
            if seg.get("captions") is False or not path:return None
            return approved_caption_groups(path,start,d,approvals,speech_cache)

        if t == "hook":
            base = still(path, seg.get("at", 0))
            zp = None
            for f in range(n):
                z = 1.35 - 0.29 * (1 - (1 - min(f / 10, 1)) ** 3) if f < 10 else 1.06 - 0.06 * (f - 10) / max(1, n - 10)
                fr = fx.zoom_blur(base, z, zp if zp is not None else z) if f < 10 else S.zoom(base, z)
                zp = z
                fr = S.shade(fr, 0.7, 0.65).convert("RGBA")
                fr.alpha_composite(S.hook_layer(f, seg.get("label", "GOODWILL HUNT"), seg["title"], seg.get("detail", ""), seg.get("price")))
                put(fr)
        elif t in ("clip", "photo"):
            caps = None
            if t == "clip" and is_video(path):
                start = seg.get("start", 0)
                frames = footage(start, dur)
                caps = captions_for(start, dur)
            else:
                base = still(path)
                frames = (S.zoom(base, 1.04 + 0.06 * f / n) for f in range(n))
            for f, fr in enumerate(frames):
                fr = S.shade(fxed(fr, f)).convert("RGBA")
                if caps:
                    fr.alpha_composite(fx.caption_layer(caps, seg.get("start", 0) + f / S.FPS))
                if seg.get("chip"):
                    fr.alpha_composite(S.chip_layer(f, seg["chip"], top=seg.get("chip_top", False) or bool(caps)))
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
            caps = captions_for(seg.get("start", 0), dur) if seg.get("captions") else None  # off unless asked: lines already cover it
            for f, fr in enumerate(footage(seg.get("start", 0), dur)):
                fr = S.shade(fxed(fr, f), 0.5, 0.5).convert("RGBA")
                fr.alpha_composite(S.tagline_layer(f, seg["lines"]))
                if caps:
                    fr.alpha_composite(fx.caption_layer(caps, seg.get("start", 0) + f / S.FPS, y=1420))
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
    ap.add_argument("--analysis", help="analysis.json from scripts/video_tools/analyze.py (context, reframe, beats; not caption approval)")
    ap.add_argument("--speech-approvals", help="Existing private owner-speech-v1 directory")
    ap.add_argument("--speech-cache", help="Existing private immutable Studio speech receipts; read only")
    ap.add_argument("--masks", help="masks/ from scripts/video_tools/masks.py (spotlight, cutout)")
    a = ap.parse_args()
    plan = json.load(open(a.plan))
    analysis = json.load(open(a.analysis)) if a.analysis and os.path.exists(a.analysis) else None
    os.makedirs(a.out, exist_ok=True)
    vids = [v for v in plan["videos"] if not a.only or v["name"] == a.only]
    for v in vids:
        path = os.path.join(a.out, v["name"] + ".mp4")
        secs = render_video(v, a.src, path, analysis, a.masks, a.speech_approvals, a.speech_cache)
        print(f"{v['name']}: {secs:.1f}s, {os.path.getsize(path) / 1e6:.1f} MB")
    page(plan.get("slug", "hunt"), plan["videos"], a.out)


if __name__ == "__main__":
    main()
