"""Effects for hunt videos, layered on the locked Reel look (tf_style.py). Used by render.py.

  captions   word-by-word captions from the analysis transcript (faster-whisper), current word gold
  reframe    vertical crop that follows the item (analysis subjects, YOLO) instead of the dead centre
  writer     frame sink that adds transitions between segments (whip or fade, with motion blur) and
             film grain to every frame
  zoom_blur  motion-blurred punch-in for hooks (3 sub-frames averaged)
  fit_size   biggest font size that keeps a title within N lines
  snap       segment lengths snapped to a beat grid (plan "bpm", or the music file's tempo)
Nothing here invents content: captions are only words the transcript heard, in the order heard.
"""
import io, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import tf_style as S

W, H = S.W, S.H


# ---------- text ----------

def fit_size(text, sizes, maxw, max_rows=3, font=None):
    font = font or S.J
    for s in sizes:
        if len(S.wrap(text, font(s), maxw)) <= max_rows:
            return s
    return sizes[-1]


# ---------- captions ----------

def caption_groups(words, max_words=3, max_gap=0.6):
    """Words -> short groups shown one at a time (reads well on a phone, matches spoken rhythm)."""
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or w["start"] - cur[-1]["end"] > max_gap or cur[-1]["w"][-1:] in ".?!,"):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    return groups


def words_between(transcript, t0, t1):
    out = []
    for seg in transcript or []:
        for w in seg.get("words") or []:
            if w["end"] > t0 and w["start"] < t1 and w["w"]:
                out.append(w)
    return out


def caption_layer(groups, t, y=1150):
    """Group under way at source time t; the word being said is gold, the rest white, thick dark outline."""
    L = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    g = None
    for i, grp in enumerate(groups):
        end = groups[i + 1][0]["start"] if i + 1 < len(groups) else grp[-1]["end"] + 0.4
        if grp[0]["start"] - 0.05 <= t < min(end, grp[-1]["end"] + 0.6):
            g = grp
            break
    if not g:
        return L
    text = " ".join(w["w"] for w in g).upper()
    size = fit_size(text, [76, 66, 58], W - 160, max_rows=2)
    fnt = S.J(size)
    d = ImageDraw.Draw(L)
    rows = S.wrap(text, fnt, W - 160)
    # place word by word so the current word can be coloured
    idx, yy = 0, y
    gap = d.textlength(" ", font=fnt) + 14 + size * 0.1  # stroke eats a normal space; keep words apart
    for row in rows:
        tokens = row.split()
        x = (W - sum(d.textlength(tk, font=fnt) for tk in tokens) - gap * (len(tokens) - 1)) / 2
        for tok in tokens:
            w = g[idx] if idx < len(g) else g[-1]
            now = w["start"] <= t < max(w["end"], w["start"] + 0.12)
            d.text((x, yy), tok, font=fnt, fill=S.GOLD if now else (255, 255, 255),
                   stroke_width=7, stroke_fill=(17, 17, 17))
            x += d.textlength(tok, font=fnt) + gap
            idx += 1
        yy += int(size * 1.12)
    return L


# ---------- reframe ----------

def frame_size(path):
    """Display size after rotation (phones store portrait video rotated)."""
    png = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
                         capture_output=True).stdout
    return Image.open(io.BytesIO(png)).size


def follow_x(subjects, t):
    """Smoothed subject centre x (0..1) at time t, linearly interpolated; 0.5 when unknown."""
    pts = [(s["at"], s.get("x_smooth")) for s in subjects or [] if s.get("x_smooth") is not None]
    if not pts:
        return 0.5
    if t <= pts[0][0]:
        return pts[0][1]
    for (a, xa), (b, xb) in zip(pts, pts[1:]):
        if a <= t <= b:
            return xa + (xb - xa) * (t - a) / max(b - a, 1e-6)
    return pts[-1][1]


def reframed_frames(path, start, dur, subjects, fps, push=1.0):
    """Like render.video_frames, but the 9:16 window follows the subject. Landscape footage gets the full
    width to travel across; portrait footage gets `push` (e.g. 1.15) so there is room to follow."""
    sw, sh = frame_size(path)
    scale = max(W * push / sw, H * push / sh)
    fw, fh = int(sw * scale) // 2 * 2, int(sh * scale) // 2 * 2
    n = round(dur * fps)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", str(start), "-i", path, "-t", str(dur + 0.3),
                          "-vf", f"fps={fps},scale={fw}:{fh}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    last = None
    top = (fh - H) // 2
    for i in range(n):
        buf = p.stdout.read(fw * fh * 3)
        if len(buf) == fw * fh * 3:
            last = Image.frombytes("RGB", (fw, fh), buf)
        if last is None:
            raise SystemExit(f"no frames from {path} at {start}s")
        cx = follow_x(subjects, start + i / fps) * fw
        left = int(min(max(cx - W / 2, 0), fw - W))
        yield last.crop((left, top, left + W, top + H))
    p.kill()


# ---------- motion ----------

def zoom_blur(base, z_now, z_prev):
    """Average 3 zoom steps between the previous and current scale: a real camera-style smear on fast zooms."""
    if abs(z_now - z_prev) < 0.01:
        return S.zoom(base, z_now)
    acc = None
    for k in (0.0, 0.5, 1.0):
        a = np.asarray(S.zoom(base, z_prev + (z_now - z_prev) * k).convert("RGB"), dtype=np.float32)
        acc = a if acc is None else acc + a
    return Image.fromarray((acc / 3).astype("uint8"))


# ---------- grain ----------

class Grain:
    def __init__(self, strength=5.0, tiles=6, seed=7):
        rng = np.random.default_rng(seed)
        small = [rng.normal(0, strength, (H // 2, W // 2)).astype(np.float32) for _ in range(tiles)]
        # half-res noise scaled up: film-sized grain, not pixel fizz
        self.tiles = [np.asarray(Image.fromarray(t).resize((W, H), Image.BILINEAR), dtype=np.float32) for t in small]
        self.i = 0

    def __call__(self, im):
        self.i = (self.i + 1) % len(self.tiles)
        a = np.asarray(im.convert("RGB"), dtype=np.float32)
        a += self.tiles[self.i][..., None]
        return Image.fromarray(a.clip(0, 255).astype("uint8"))


# ---------- transitions + output ----------

class Writer:
    """Frame sink for the encoder. Call cut(kind) at each segment start; the next `k` frames blend the
    previous segment's last frame into the new one. kind: "whip" (fast slide with motion blur),
    "fade", or "cut"."""

    def __init__(self, stdin, grain=None, k=7):
        self.stdin, self.grain, self.k = stdin, grain, k
        self.prev = None
        self.pending = None
        self.left = 0

    def cut(self, kind):
        if kind in ("whip", "fade") and self.prev is not None:
            self.pending, self.left = kind, self.k
        else:
            self.pending, self.left = None, 0

    def _blend(self, cur):
        f = self.k - self.left  # 0..k-1
        p = (f + 1) / (self.k + 1)
        p = 1 - (1 - p) ** 3  # ease out
        a = np.asarray(self.prev, dtype=np.float32)
        b = np.asarray(cur.convert("RGB"), dtype=np.float32)
        if self.pending == "fade":
            return Image.fromarray((a * (1 - p) + b * p).astype("uint8"))
        # whip: old frame leaves left, new one arrives from the right; 4 sub-positions averaged = motion blur
        acc = np.zeros_like(a)
        for s in range(4):
            q = min(1.0, p + (s - 1.5) * 0.04)
            dx = int(W * q)
            fr = np.zeros_like(a)
            fr[:, : W - dx] = a[:, dx:]
            fr[:, W - dx:] = b[:, : dx]
            acc += fr
        return Image.fromarray((acc / 4).astype("uint8"))

    def put(self, im):
        im = im.convert("RGB")
        if self.left > 0:
            out = self._blend(im)
            self.left -= 1
        else:
            out = im
        self.prev = np.asarray(out)
        if self.grain:
            out = self.grain(out)
        self.stdin.write(out.tobytes())


# ---------- beat grid ----------

def snap(dur, bpm, min_beats=1):
    if not bpm:
        return dur
    beat = 60.0 / float(bpm)
    return max(min_beats, round(dur / beat)) * beat


# ---------- masks (spotlight / cutout, from scripts/video_tools/masks.py) ----------

def load_mask(mask_dir, k):
    import os
    p = os.path.join(mask_dir, f"{k:05d}.png")
    if not os.path.exists(p):
        files = sorted(f for f in os.listdir(mask_dir) if f.endswith(".png"))
        if not files:
            return None
        p = os.path.join(mask_dir, files[min(k, len(files) - 1)])
    return Image.open(p).convert("L").resize((W, H))


def spotlight(fr, mask, f=0):
    """Background dimmed and softened, the item at full brightness with a gold glow round its edge."""
    fr = fr.convert("RGB")
    ramp = min(1.0, f / 8)  # eases in over the first 8 frames
    bg = Image.blend(fr, fr.filter(ImageFilter.GaussianBlur(6)), 0.6 * ramp)
    bg = Image.eval(bg, lambda v: int(v * (1 - 0.5 * ramp)))
    soft = mask.filter(ImageFilter.GaussianBlur(2))
    out = Image.composite(fr, bg, soft)
    edge = mask.filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.GaussianBlur(10))
    edge = Image.fromarray((np.clip(np.asarray(edge, dtype=np.float32) - np.asarray(mask, dtype=np.float32) * 0.85, 0, 255) * 0.8 * ramp).astype("uint8"))
    glow = Image.new("RGB", (W, H), S.GOLD)
    return Image.composite(glow, out, edge)


def cutout(fr, mask, f=0):
    """Item lifted off a heavily blurred, slightly darkened background, with a soft drop shadow."""
    fr = fr.convert("RGB")
    ramp = min(1.0, f / 8)
    bg = Image.eval(fr.filter(ImageFilter.GaussianBlur(int(4 + 18 * ramp))), lambda v: int(v * (1 - 0.3 * ramp)))
    shadow = mask.filter(ImageFilter.GaussianBlur(18)).point(lambda v: int(v * 0.55 * ramp))
    bg = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), bg, shadow.transform((W, H), Image.AFFINE, (1, 0, 0, 0, 1, -14)))
    return Image.composite(fr, bg, mask.filter(ImageFilter.GaussianBlur(1.5)))
