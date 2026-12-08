"""Thrifty Flippaz reel look, shared by every hunt video.

Matches reels/src/Reel.jsx (the nightly Reel template): Plus Jakarta Sans 800 + JetBrains
Mono 700, green #0B3D24, gold #FFC72C, cream #FFF6E0, safe zones 230 px top / 440 px
bottom, spring-in hook, green/gold pill chips, gold price reveal, green end card with logo.
Do not add a second style here: one look for every video (Jay, 2026-12-01).
"""
import os
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
GREEN, GOLD, CREAM, WHITE = (11, 61, 36), (255, 199, 44), (255, 246, 224), (255, 255, 255)
SAFE_TOP, SAFE_BOTTOM = 230, 440
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FONT_DIR = os.path.join(ROOT, "reels", "public", "fonts")
LOGO_PATH = os.path.join(ROOT, "reels", "public", "logo.png")
CACHE = os.path.join(os.environ.get("RUNNER_TEMP", "/tmp"), "tf-fonts")


def _ttf(name):
    """The site ships woff2; Pillow needs ttf. Convert once (fontTools + brotli)."""
    os.makedirs(CACHE, exist_ok=True)
    out = os.path.join(CACHE, name + ".ttf")
    if not os.path.exists(out):
        from fontTools.ttLib import TTFont
        f = TTFont(os.path.join(FONT_DIR, name + ".woff2"))
        f.flavor = None
        f.save(out)
    return out


@lru_cache(None)
def J(size):
    return ImageFont.truetype(_ttf("jakarta-800"), size)


@lru_cache(None)
def M(size):
    return ImageFont.truetype(_ttf("mono-700"), size)


@lru_cache(None)
def logo():
    return Image.open(LOGO_PATH).convert("RGBA")


def spring(frame, damping=12, stiffness=200):
    """Remotion-style spring 0 -> 1 (overshoots like the template)."""
    if frame <= 0:
        return 0.0
    x = v = 0.0
    dt = 1 / FPS / 8
    for _ in range(int(frame * 8)):
        v += (-stiffness * (x - 1) - damping * v) * dt
        x += v * dt
    return x


def cover(im):
    """Scale and center-crop any image to fill 1080x1920."""
    s = max(W / im.width, H / im.height)
    im = im.resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.LANCZOS)
    l, t = (im.width - W) // 2, (im.height - H) // 2
    return im.crop((l, t, l + W, t + H))


def zoom(im, z):
    zz = im.resize((int(W * z), int(H * z)))
    l, t = (zz.width - W) // 2, (zz.height - H) // 2
    return zz.crop((l, t, l + W, t + H))


def shade(img, top=0.2, bottom=0.55):
    """Template's darkening gradient: top band + bottom band, middle clear."""
    import numpy as np
    y = np.linspace(0, 1, H)[:, None]
    g = np.where(y < 0.32, top * (1 - y / 0.32), 0) + np.where(y > 0.58, bottom * (y - 0.58) / 0.42, 0)
    a = np.asarray(img.convert("RGB")).astype(np.float32) * (1 - g[..., None])
    return Image.fromarray(a.clip(0, 255).astype("uint8"))


def wrap(text, font, maxw):
    d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    rows, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) > maxw and cur:
            rows.append(cur)
            cur = w
        else:
            cur = t
    return rows + [cur]


def shadow_text(base, xy, text, font, fill, blur=14, alpha=150, off=6):
    sh = Image.new("RGBA", base.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((xy[0], xy[1] + off), text, font=font, fill=(0, 0, 0, alpha))
    base.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)))
    ImageDraw.Draw(base).text(xy, text, font=font, fill=fill)


def centered(d, y, text, font, fill):
    d.text(((W - d.textlength(text, font=font)) / 2, y), text, font=font, fill=fill)


# ---------- layers (RGBA, full frame) ----------

def hook_layer(f, label, title, detail="", price=None):
    """Mono gold label, big white title, cream detail; optional gold price tag lower down."""
    L = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    y = SAFE_TOP + int((1 - (0.55 + 0.45 * spring(f, 14, 180))) * 120)
    ImageDraw.Draw(L).text((64, y), label, font=M(34), fill=GOLD)
    y += 48
    size = next((z for z in (92, 80, 70, 62) if len(wrap(title, J(z), W - 128)) <= 3), 62)  # long names shrink, never spill
    for r in wrap(title, J(size), W - 128):
        shadow_text(L, (64, y), r, J(size), WHITE)
        y += int(size * 1.02)
    y += 18
    for r in wrap(detail, J(44), W - 128) if detail else []:
        shadow_text(L, (64, y), r, J(44), CREAM, blur=10)
        y += 52
    t = spring(f - 10, 10, 200)
    if price and t > 0.01:
        fnt = J(72)
        bw = int(ImageDraw.Draw(L).textlength(price, font=fnt) + 60)
        tag = Image.new("RGBA", (bw + 40, 140), (0, 0, 0, 0))
        td = ImageDraw.Draw(tag)
        td.rounded_rectangle((20, 20, 20 + bw, 120), radius=16, fill=GOLD)
        td.text((50, 25), price, font=fnt, fill=GREEN)
        tag = tag.rotate(4, expand=True, resample=Image.BICUBIC)
        s = max(t, 0.05)
        tag = tag.resize((max(1, int(tag.width * s)), max(1, int(tag.height * s))))
        L.alpha_composite(tag, (44, 1280))
    return L


def chip_layer(f, text, top=False):
    """Green pill, gold border, gold mono text; slides in from the left."""
    L = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    p = spring(f - 2, 12, 220)
    fnt = M(50)
    rows = wrap(text, fnt, W - 192)
    d = ImageDraw.Draw(L)
    tw = max(d.textlength(r, font=fnt) for r in rows)
    bw, bh = int(tw + 64), int(62 * len(rows) + 32)
    x = 64 + int((1 - p) * -700)
    y = SAFE_TOP if top else H - SAFE_BOTTOM - 20 - bh
    r = min(bh // 2, 60)
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((x, y + 8, x + bw, y + bh + 8), radius=r, fill=(0, 0, 0, 115))
    L.alpha_composite(sh.filter(ImageFilter.GaussianBlur(13)))
    d.rounded_rectangle((x, y, x + bw, y + bh), radius=r, fill=GREEN, outline=GOLD, width=3)
    for i, row in enumerate(rows):
        d.text((x + 32, y + 16 + i * 62), row, font=fnt, fill=GOLD)
    return L


def reveal_layer(f, top, big, sub=""):
    """Template price reveal: green wash, mono label, huge gold figure, mono note."""
    L = Image.new("RGBA", (W, H), GREEN + (209,))
    p = min(spring(f, 9, 180), 1.25)
    a = int(255 * min(p, 1))
    d = ImageDraw.Draw(L)
    cx, cy = W // 2, H // 2
    d.text((cx - d.textlength(top, font=M(40)) / 2, cy - 230), top, font=M(40), fill=CREAM + (a,))
    size = 230 if len(big) <= 6 else 170
    bg = Image.new("RGBA", (W, 400), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bg)
    bd.text(((W - bd.textlength(big, font=J(size))) / 2, 50), big, font=J(size), fill=GOLD)
    bw, bh = int(W * max(p, 0.01)), int(400 * max(p, 0.01))
    if bw > 4:
        L.alpha_composite(bg.resize((bw, bh)), (int(cx - bw / 2), int(cy - 170 - (bh - 400) / 2)))
    if sub:
        d.text((cx - d.textlength(sub, font=M(40)) / 2, cy + 230), sub, font=M(40), fill=CREAM + (a,))
    return L


def tagline_layer(f, lines):
    """Centered lines; first white, the rest gold (site hero line style)."""
    L = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for i, t in enumerate(lines):
        p = min(spring(f - i * 8, 14, 180), 1.0)
        if p <= 0.01:
            continue
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        tw = ImageDraw.Draw(lay).textlength(t, font=J(96))
        shadow_text(lay, ((W - tw) / 2, 780 + i * 120 + int((1 - p) * 80)), t, J(96), WHITE if i == 0 else GOLD)
        lay.putalpha(lay.getchannel("A").point(lambda v: int(v * p)))
        L.alpha_composite(lay)
    return L


def end_card(f, line="Follow for the next hunt", sub="thriftyflippaz.com", extra=None):
    """Green card, logo springs in, white line, gold mono site (and optional extra line)."""
    img = Image.new("RGBA", (W, H), GREEN + (255,))
    p = min(spring(f, 12, 100), 1.0)
    lg0 = logo()
    full_h = int(640 * lg0.height / lg0.width)
    lw = int(640 * (0.8 + 0.2 * p))
    lg = lg0.resize((lw, int(lg0.height * lw / lg0.width)))
    lg.putalpha(lg.getchannel("A").point(lambda v: int(v * p)))
    y0 = 440
    img.alpha_composite(lg, ((W - lw) // 2, y0 + (full_h - lg.height) // 2))
    d = ImageDraw.Draw(img)
    y = y0 + full_h + 40
    for r in wrap(line, J(60), W - 160):
        centered(d, y, r, J(60), WHITE)
        y += 74
    centered(d, y + 16, sub, M(40), GOLD)
    if extra:
        centered(d, y + 76, extra, M(38), CREAM)
    return img.convert("RGB")


def proof_frame(f, shot, label="SOLD ON EBAY"):
    """A screenshot (already cropped to safe content) as a rounded card on green."""
    bg = Image.new("RGBA", (W, H), GREEN + (255,))
    p = min(spring(f, 12, 160), 1.05)
    if p > 0.02:
        cw = int(980 * p)
        card = shot.resize((cw, int(cw * shot.height / shot.width)))
        x, y = (W - card.width) // 2, 560
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((x, y + 10, x + card.width, y + card.height + 10), 24, fill=(0, 0, 0, 140))
        bg.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)))
        m = Image.new("L", card.size, 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, card.width, card.height), 24, fill=255)
        bg.paste(card, (x, y), m)
    centered(ImageDraw.Draw(bg), 440, label, M(40), GOLD)
    return bg.convert("RGB")
