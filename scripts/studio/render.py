"""Thrifty Flippaz studio renderer (Jay 2026-12-13, docs/VIDEO_BENCHMARKS.md).

Plan JSON in, finished 1080x1920 30 fps silent MP4 out. Deterministic: same plan + same
footage = same video. The AI director only writes the plan; every pixel comes from here.

    python3 scripts/studio/render.py plan.json media_dir out.mp4

Pieces (the capability library): title_card, hook, tag, callout, reveal, gag_card, chat,
ladder, stat, sticker, signoff. See PIECES below for each piece's fields.
"""
import json, math, os, subprocess, sys, tempfile

import shutil
from functools import lru_cache

import motion as MO
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'hunt_reels'))
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tf_style import J, M, logo  # house fonts (Plus Jakarta Sans 800, JetBrains Mono 700) + badge

W, H, FPS, GRID = 1080, 1920, MO.FPS, MO.GRID_S
GREEN, GOLD, CREAM, WHITE, BLACK, INK = (11, 61, 36), (255, 199, 44), (255, 246, 224), (255, 255, 255), (0, 0, 0), (11, 61, 36)
X = 75                 # left text margin (benchmarks: 25/360 of width)
STRIP = 730            # photo strip height on card layouts
HEAD = 96              # headline size
KICK = 30              # mono kicker size

PIECES = {
    'title_card': 'green panel, logo, kicker; footage strip on top. fields: kicker',
    'hook':       'footage + bottom gradient, kicker + headline lines. fields: kicker, lines, pos(top|bottom)',
    'tag':        'label close-up, kicker + headline at top. fields: kicker, lines',
    'callout':    'short detail label with gold dash underline. fields: label, pos(top|bottom)',
    'reveal':     'payoff: kicker + big two-line headline, line 2 gold. fields: kicker, lines',
    'gag_card':   'footage strip with caption + cream panel kicker/headline. fields: caption, kicker, lines',
    'chat':       'footage strip with caption + black panel of chat bubbles. fields: caption, kicker, bubbles[{me,text}]',
    'ladder':     'green panel price ladder rows build in order. fields: kicker, header, rows[{label,price,note,struck,gold}]',
    'stat':       'cream panel totals with bars. fields: kicker, rows[{label,value,frac,gold}], foot',
    'sticker':    'footage + headline + tilted gold tag. fields: lines, tag',
    'photo_card': 'green brand card: framed photo, gold rule, kicker, white setup line, gold payoff line. fields: kicker, lines',
    'signoff':    'footage strip + cream panel headline + mono sign-off. fields: lines, foot',
}


def encode_args(profile):
    """One delivery encode: RGB is converted with the BT.709 matrix and tagged as such.
    An untagged encode uses FFmpeg's BT.601 default, which HD players display with shifted colour."""
    from effects_library import BT709
    e,d=profile['encode'],profile['delivery']
    rate=d['max_video_mbps']
    return ['-vf','scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p',
            '-c:v','libx264','-profile:v','high','-preset',e['preset'],'-crf',str(e['crf']),
            '-g',str(round(d['fps']*d['gop_seconds'])),'-flags','+cgop',
            '-maxrate',f'{rate}M','-bufsize',f'{2*rate}M','-pix_fmt','yuv420p',*BT709]


def source_filter(src):
    """Tone-map HDR; give untagged HD video its BT.709 meaning. Tagged SDR is untouched."""
    if hdr(src):return TONEMAP
    # An unreadable source still fails at decode, with that stage's own error.
    probe=subprocess.run(['ffprobe','-v','error','-select_streams','v:0','-show_entries',
        'stream=color_space,width,height','-of','json',src],capture_output=True).stdout
    out=json.loads(probe or '{}').get('streams') or [{}]
    v=out[0]
    if v.get('color_space','unknown') in ('unknown','unspecified') and min(v.get('width',0),v.get('height',0))>=720:
        return 'setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709,'
    return ''


def snap(d):
    return max(GRID, round(float(d) / GRID) * GRID)


def piece_min_frames(piece, *, rows=1, tag=False):
    """The same animation/readability limits at catalog, validator and renderer."""
    if piece == 'sticker' and tag:
        return MO.F(60)  # measured entrance at reference F45, then settle/read
    if piece == 'ladder':
        return MO.ladder_min_frames(rows)
    if piece == 'stat':
        return math.ceil((max(1, rows)-1)*MO.STAT_ROW_STEP_F +
                         MO.STAT_BAR_GROW_F[min(max(1, rows)-1,1)] + 6*MO.K)
    if piece == 'reveal':
        return MO.F(60)  # existing sold/reveal hold, not a flash of unreadable text
    return MO.to_frames(GRID)


def graphic_capacity(piece, frames):
    if piece in ('ladder','stat'):
        return max([0]+[n for n in range(1,6 if piece=='ladder' else 4)
                        if piece_min_frames(piece, rows=n)<=frames])
    return None


def shot_duration(s):
    if 'output_frames' in s:
        n=s['output_frames']
        if type(n) is not int or n<MO.MIN_FOOTAGE_F or abs(n/FPS-s['dur'])>1e-7:
            raise ValueError('Invalid compiled shot duration')
        return n/FPS
    return MO.to_frames(snap(s['dur']))/FPS


def canvas():
    return Image.new('RGBA', (W, H), (0, 0, 0, 0))


def text_block(img, x, y, lines, size=HEAD, colors=(WHITE, GOLD), maxw=W - 2 * X, shadow=True, lead=1.18):
    """Headline: line 1 white, line 2+ gold (or given colors). Returns bottom y."""
    f = J(size)
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        col = colors[min(i, len(colors) - 1)]
        for row in wrap(line, f, maxw, d):
            if shadow:
                sh = Image.new('RGBA', img.size, (0, 0, 0, 0))
                ImageDraw.Draw(sh).text((x, y + 5), row, font=f, fill=(0, 0, 0, 140))
                img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(10)))
                d = ImageDraw.Draw(img)
            d.text((x, y), row, font=f, fill=col)
            y += int(size * lead)
    return y


def wrap(text, f, maxw, d):
    rows, cur = [], ''
    for w in str(text).split():
        t = (cur + ' ' + w).strip()
        if d.textlength(t, font=f) > maxw and cur:
            rows.append(cur); cur = w
        else:
            cur = t
    return rows + [cur]


def kicker(img, x, y, text, col=GOLD, size=KICK):
    parts = [p.strip() for p in str(text).upper().split('/')]
    ImageDraw.Draw(img).text((x, y), '   /   '.join(parts), font=M(size), fill=col)
    return y + int(size * 1.9)


def headline_height(lines, size=HEAD):
    d = ImageDraw.Draw(Image.new('RGB', (1, 1)))
    return sum(len(wrap(l, J(size), W - 2 * X, d)) for l in lines) * int(size * 1.18)


def put_logo(img, cx=None, y=150, w=200):
    lg = logo()
    lg = lg.resize((w, int(lg.height * w / lg.width)))
    x = X if cx is None else cx - w // 2
    img.alpha_composite(lg, (int(x), int(y)))


def gradient(top=0.0, bottom=0.62, start=0.5):
    g = canvas()
    px = g.load()
    for yy in range(H):
        a = 0
        if yy > H * start:
            a = bottom * (yy - H * start) / (H * (1 - start))
        if yy < H * 0.18 and top:
            a = max(a, top * (1 - yy / (H * 0.18)))
        if a:
            for xx in range(0, W):
                px[xx, yy] = (0, 0, 0, int(255 * min(a, 1)))
    return g


_GRAD = {}
def grad(kind):
    if kind not in _GRAD:
        _GRAD[kind] = gradient(top=0.35) if kind == 'top' else gradient()
    return _GRAD[kind]


def panel(color, logo_on_rule=True, strip=STRIP):
    """Card layout: transparent strip on top, gold rule, colored panel below."""
    img = canvas()
    ImageDraw.Draw(img).rectangle([0, strip, W, H], fill=color + (255,))
    ImageDraw.Draw(img).rectangle([0, strip - 4, W, strip + 6], fill=GOLD + (255,))
    if logo_on_rule:
        put_logo(img, y=strip - 120, w=200)
    return img


# ---------- pieces: each returns (frame_h, base_layer, [(layer, start_s), ...]) ----------
# frame_h = height of the footage window (H = full frame, STRIP = card layout).

def p_title_card(s):
    base = panel(GREEN, logo_on_rule=False)
    put_logo(base, cx=W // 2, y=STRIP + 260, w=360)
    t = canvas()
    if s.get('kicker'):
        f = M(KICK)
        k = '   /   '.join(p.strip() for p in s['kicker'].upper().split('/'))
        d = ImageDraw.Draw(t)
        d.text(((W - d.textlength(k, font=f)) / 2, STRIP + 720), k, font=f, fill=GOLD)
    return STRIP, base, [(t, 0.25)]


def p_hook(s):
    lines = s.get('lines', [])
    top = s.get('pos') == 'top'
    base = grad('top' if top else 'bottom').copy()
    put_logo(base, y=150)
    t = canvas()
    if top:
        y = 420
    else:
        y = 1430 - headline_height(lines) - (KICK * 2 if s.get('kicker') else 0)
    if s.get('kicker'):
        y = kicker(t, X, y, s['kicker'])
    t2 = canvas()
    text_block(t2, X, y, lines)
    return H, base, [(t, 0.15), (t2, 0.25)]


def p_tag(s):
    base = grad('top').copy()
    t = canvas()
    y = 250
    if s.get('kicker'):
        y = kicker(t, X, y, s['kicker'])
    text_block(t, X, y, s.get('lines', []), size=88)
    return H, base, [(t, 0.2)]


def p_callout(s):
    base = grad('top' if s.get('pos') == 'top' else 'bottom').copy()
    t = canvas()
    d = ImageDraw.Draw(t)
    f = J(64)
    y = 1040 if s.get('pos') == 'top' else 1560 - 120
    if s.get('pos') == 'top':
        y = 360
    sh = Image.new('RGBA', t.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((X, y + 4), s['label'], font=f, fill=(0, 0, 0, 150))
    t.alpha_composite(sh.filter(ImageFilter.GaussianBlur(8)))
    d = ImageDraw.Draw(t)
    d.text((X, y), s['label'], font=f, fill=WHITE)
    w = d.textlength(s['label'], font=f)
    u = canvas()
    ud = ImageDraw.Draw(u)
    for i in range(3):  # gold dash underline
        x0 = X + i * (w * 0.36)
        ud.rectangle([x0, y + 92, x0 + w * 0.26, y + 98], fill=GOLD)
    return H, base, [(t, 0.15), (u, 0.45)]


def p_reveal(s):
    lines = s.get('lines', [])
    base = grad('bottom').copy()
    t = canvas()
    y = 1430 - headline_height(lines, 108) - KICK * 2
    if s.get('kicker'):
        y = kicker(t, X, y, s['kicker'])
    t1, t2 = canvas(), canvas()
    if lines:
        yy = text_block(t1, X, y, lines[:1], size=108)
        text_block(t2, X, yy, lines[1:], size=108, colors=(GOLD,))
    return H, base, [(t, 0.1), (t1, 0.2), (t2, 0.8)]


def strip_caption(t, caption):
    if caption:
        lines = caption if isinstance(caption, list) else [caption]
        text_block(t, X, 150, lines, size=72)


def p_gag_card(s):
    base = panel(CREAM, logo_on_rule=False)
    base.alpha_composite(grad('top').crop((0, 0, W, STRIP)), (0, 0))
    t, p = canvas(), canvas()
    strip_caption(t, s.get('caption'))
    y = STRIP + 140
    if s.get('kicker'):
        y = kicker(p, X, y, s['kicker'], col=INK, size=26)
    text_block(p, X, y, s.get('lines', []), size=80, colors=(INK,), shadow=False)
    return STRIP, base, [(t, 0.1), (p, 0.6)]


def p_chat(s):
    base = panel(BLACK, logo_on_rule=False)
    base.alpha_composite(grad('top').crop((0, 0, W, STRIP)), (0, 0))
    t = canvas()
    strip_caption(t, s.get('caption'))
    layers = [(t, 0.1)]
    k = canvas()
    if s.get('kicker'):
        kicker(k, X, STRIP + 90, s['kicker'], col=WHITE, size=24)
    layers.append((k, 0.2))
    y = STRIP + 200
    f = J(44)
    for i, b in enumerate(s.get('bubbles', [])[:4]):
        L = canvas()
        d = ImageDraw.Draw(L)
        w = d.textlength(b['text'], font=f) + 70
        x = W - X - w if b.get('me') else X
        d.rounded_rectangle([x, y, x + w, y + 100], radius=50, fill=(52, 120, 246) if b.get('me') else (58, 58, 60))
        d.text((x + 35, y + 22), b['text'], font=f, fill=WHITE)
        layers.append((L, 0.5 + 0.7 * i))
        y += 140
    return STRIP, base, layers


def p_ladder(s):
    base = panel(GREEN, strip=MO.LADDER_STRIP)
    t = canvas()
    y = 120
    if s.get('kicker'):
        y = kicker(t, X, y, s['kicker'])
    if s.get('header'):
        text_block(t, X, y, [s['header']], size=80, colors=(WHITE,))
    layers = [(t, 0.1)]
    rows = s.get('rows', [])[:5]
    step = (s['dur'] - 1.0) / max(len(rows), 1)
    y = STRIP + 110
    for i, r in enumerate(rows):
        L = canvas()
        d = ImageDraw.Draw(L)
        if r.get('gold'):
            d.rectangle([0, y - MO.LADDER_BAND_TOP, W, y - MO.LADDER_BAND_TOP + 200], fill=GOLD)
        ink = GREEN if r.get('gold') else WHITE
        d.text((X, y), str(r.get('label', '')).upper(), font=M(26), fill=GREEN if r.get('gold') else GOLD)
        pf = J(96)
        d.text((X, y + 42), r['price'], font=pf, fill=ink)
        if r.get('struck'):
            pw = d.textlength(r['price'], font=pf)
            d.rectangle([X - 6, y + 98, X + pw + 6, y + 106], fill=ink)
        if r.get('note'):
            d.text((X + 400, y + 72), r['note'], font=J(48), fill=ink)
        if not r.get('gold'):
            d.rectangle([X, y + 178, W - X, y + 180], fill=(255, 255, 255, 60))
        layers.append((L, 0.4 + step * i))
        y += MO.LADDER_ROW_STEP
    return MO.LADDER_STRIP, base, layers


def p_stat(s):
    base = panel(CREAM)
    t = canvas()
    y = STRIP + 170
    if s.get('kicker'):
        y = kicker(t, X, y, s['kicker'], col=INK, size=26)
    layers = [(t, 0.1)]
    for i, r in enumerate(s.get('rows', [])[:3]):
        L = canvas()
        d = ImageDraw.Draw(L)
        d.text((X, y), r['label'], font=J(60), fill=INK)
        d.text((X, y + 70), r['value'], font=J(130), fill=INK)
        bw = (W - 2 * X) * min(max(float(r.get('frac', 1)), 0), 1)
        d.rectangle([X, y + 235, W - X, y + 247], fill=(11, 61, 36, 40))
        d.rectangle([X, y + 235, X + bw, y + 247], fill=GOLD if r.get('gold') else INK)
        layers.append((L, 0.3 + 1.2 * i))
        y += 330
    if s.get('foot'):
        F = canvas()
        kicker(F, X, y, s['foot'], col=INK, size=26)
        layers.append((F, 0.3 + 1.2 * len(s.get('rows', [])[:3])))
    return STRIP, base, layers


def p_sticker(s):
    lines = s.get('lines', [])
    base = grad('bottom').copy()
    put_logo(base, y=150)
    t = canvas()
    y = 1300 - headline_height(lines)
    y = text_block(t, X, y, lines)
    layers = [(t, 0.2)]
    if s.get('tag'):
        f = M(36)
        d = ImageDraw.Draw(Image.new('RGB', (1, 1)))
        w = int(d.textlength(s['tag'].upper(), font=f)) + 70
        tag = Image.new('RGBA', (w, 100), GOLD + (255,))
        ImageDraw.Draw(tag).text((35, 28), s['tag'].upper(), font=f, fill=GREEN)
        tag = tag.rotate(4, expand=True, resample=Image.BICUBIC)
        L = canvas()
        L.alpha_composite(tag, (X + 40, y + 40))
        layers.append((L, 0.9))
    return H, base, layers


def p_signoff(s):
    base = panel(CREAM)
    t = canvas()
    y = text_block(t, X, STRIP + 170, s.get('lines', []), size=80, colors=(INK,), shadow=False)
    layers = [(t, 0.2)]
    if s.get('foot'):
        F = canvas()
        kicker(F, X, y + 50, s['foot'], col=INK, size=26)
        layers.append((F, 0.8))
    return STRIP, base, layers


BUILD = {k: globals()['p_' + k] for k in PIECES if k != 'photo_card'}


# ---------- B: frame-drawn motion (issue #248), opt-in with plan "motion": "b" ----------
# A (above + shot_cmd) stays the default and the control. B reuses every piece's layers,
# moves the photo around its focal point, and draws entrances per frame from motion.py.
# The price ladder gets its own B layout: rows, jokes and strikes as separate timed layers.

import numpy as np


def p_ladder_b(s):
    """V4 stack timing in reference frames: rows every 30, joke +3, strike on superseded asks at next row +1."""
    base = panel(GREEN, strip=MO.LADDER_STRIP)
    t = canvas()
    y = 120
    if s.get('kicker'):
        y = kicker(t, X, y, s['kicker'])
    if s.get('header'):
        text_block(t, X, y, [s['header']], size=80, colors=(WHITE,))
    layers = [dict(img=t, start_f=0, lift=0)]
    rows = s.get('rows', [])[:5]
    y = MO.LADDER_ROW0_Y
    pf = J(96)
    for i, r in enumerate(rows):
        start = i * MO.ROW_STEP_F
        L = canvas()
        d = ImageDraw.Draw(L)
        if r.get('gold'):
            d.rectangle([0, y - MO.LADDER_BAND_TOP, W, y - MO.LADDER_BAND_TOP + 200], fill=GOLD)
        ink = GREEN if r.get('gold') else WHITE
        d.text((X, y), str(r.get('label', '')).upper(), font=M(26), fill=GREEN if r.get('gold') else GOLD)
        d.text((X, y + 42), r['price'], font=pf, fill=ink)
        if not r.get('gold'):
            d.rectangle([X, y + 178, W - X, y + 180], fill=(255, 255, 255, 60))
        layers.append(dict(img=L, start_f=start, lift=MO.ROW_LIFT, fade_f=MO.ROW_FADE_F, move_f=MO.ROW_MOVE_F))
        if r.get('note'):
            N = canvas()
            ImageDraw.Draw(N).text((X + 400, y + 72), r['note'], font=J(48), fill=ink)
            layers.append(dict(img=N, start_f=start + MO.JOKE_DELAY_F, lift=MO.JOKE_LIFT,
                               fade_f=MO.JOKE_FADE_F, move_f=MO.JOKE_MOVE_F))
        if r.get('struck') and i + 1 < len(rows):
            pw = ImageDraw.Draw(Image.new('RGB', (1, 1))).textlength(r['price'], font=pf)
            S = canvas()
            sy = y + 98
            ImageDraw.Draw(S).rectangle([X - 6, sy, X + pw + 6, sy + MO.STRIKE_PX], fill=GOLD)
            layers.append(dict(img=S, start_f=(i + 1) * MO.ROW_STEP_F + MO.STRIKE_DELAY_F, lift=0,
                               wipe=(X - 6, pw + 12)))
        y += MO.LADDER_ROW_STEP
    return MO.LADDER_STRIP, base, layers


def _split_lines(lines, first=1):
    return lines[:first], lines[first:]


def p_hook_b(s):
    """V4 hook: kicker + line 1 present, line 2 (gold) rises at +12 frames."""
    lines = s.get('lines', [])
    top = s.get('pos') == 'top'
    base = grad('top' if top else 'bottom').copy()
    put_logo(base, y=150)
    y = 420 if top else 1430 - headline_height(lines) - (KICK * 2 if s.get('kicker') else 0)
    t = canvas()
    if s.get('kicker'):
        y = kicker(t, X, y, s['kicker'])
    a, b = _split_lines(lines)
    y = text_block(t, X, y, a)
    L = [dict(img=t, start_f=0, lift=0)]
    if b:
        t2 = canvas()
        text_block(t2, X, y, b, colors=(GOLD,))
        L.append(dict(img=t2, start_f=MO.HOOK_LINE2_F, lift=MO.TEXT_LIFT))
    return H, base, L


def p_reveal_b(s):
    """V4 price scene: kicker + line 1 present, the payoff line (gold) rises at +6 frames."""
    lines = s.get('lines', [])
    base = grad('bottom').copy()
    t = canvas()
    y = 1430 - headline_height(lines, 108) - KICK * 2
    if s.get('kicker'):
        y = kicker(t, X, y, s['kicker'])
    a, b = _split_lines(lines)
    y = text_block(t, X, y, a, size=108)
    L = [dict(img=t, start_f=0, lift=0)]
    if b:
        t2 = canvas()
        text_block(t2, X, y, b, size=108, colors=(GOLD,))
        L.append(dict(img=t2, start_f=MO.REVEAL_LINE2_F, lift=MO.TEXT_LIFT))
    return H, base, L


def p_stat_b(s):
    """V4 math scene: row 1 present with its bar growing; later rows every 30 frames, bars grow."""
    base = panel(CREAM)
    t = canvas()
    y = STRIP + 170
    if s.get('kicker'):
        y = kicker(t, X, y, s['kicker'], col=INK, size=26)
    L = [dict(img=t, start_f=0, lift=0)]
    rows = s.get('rows', [])[:3]
    for i, r in enumerate(rows):
        start = i * MO.STAT_ROW_STEP_F
        T = canvas()
        d = ImageDraw.Draw(T)
        d.text((X, y), r['label'], font=J(60), fill=INK)
        d.text((X, y + 70), r['value'], font=J(130), fill=INK)
        d.rectangle([X, y + 235, W - X, y + 247], fill=(11, 61, 36, 40))
        L.append(dict(img=T, start_f=start, lift=0 if i == 0 else MO.TEXT_LIFT))
        bw = (W - 2 * X) * min(max(float(r.get('frac', 1)), 0), 1)
        B = canvas()
        ImageDraw.Draw(B).rectangle([X, y + 235, X + bw, y + 247], fill=GOLD if r.get('gold') else INK)
        L.append(dict(img=B, start_f=start, lift=0, wipe=(X, bw),
                      grow_f=MO.STAT_BAR_GROW_F[min(i, 1)]))
        y += 330
    if s.get('foot'):
        F = canvas()
        kicker(F, X, y, s['foot'], col=INK, size=26)
        L.append(dict(img=F, start_f=(len(rows) - 1) * MO.STAT_ROW_STEP_F, lift=MO.TEXT_LIFT))
    return STRIP, base, L


def p_sticker_b(s):
    """V4 joke scene: line 1 present, gold line at +6.3, remaining lines at +16.9, sticker pops at +45."""
    lines = s.get('lines', [])
    base = grad('bottom').copy()
    put_logo(base, y=150)
    y = 1300 - headline_height(lines)
    L = []
    for i, line in enumerate(lines):
        T = canvas()
        y = text_block(T, X, y, [line], colors=(WHITE,) if i == 0 else (GOLD,) if i == 1 else (WHITE,))
        start = 0 if i == 0 else MO.STICKER_LINE2_F if i == 1 else MO.STICKER_LINE3_F
        L.append(dict(img=T, start_f=start, lift=0 if i == 0 else MO.TEXT_LIFT))
    if s.get('tag'):
        f = M(36)
        d = ImageDraw.Draw(Image.new('RGB', (1, 1)))
        w = int(d.textlength(s['tag'].upper(), font=f)) + 70
        tag = Image.new('RGBA', (w, 100), GOLD + (255,))
        ImageDraw.Draw(tag).text((35, 28), s['tag'].upper(), font=f, fill=GREEN)
        tag = tag.rotate(4, expand=True, resample=Image.BICUBIC)
        L.append(dict(tag=tag, center=(X + 40 + tag.width // 2, y + 40 + tag.height // 2),
                      start_f=MO.STICKER_TAG_F, lift=0))
    return H, base, L


B_PIECES = {'ladder': p_ladder_b, 'hook': p_hook_b, 'reveal': p_reveal_b, 'stat': p_stat_b,
            'sticker': p_sticker_b}


CARD_X, CARD_BOX, CARD_RULE = 78, (215, 1065), 1103   # measured on the approved Patina and Photography masters


@lru_cache(None)
def card_base():
    """The approved green card: lighter at the top, darker toward the bottom corners."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.clip(np.hypot((xx - W / 2) / (W * .95), (yy - H * .2) / (H * .75)), 0, 1)[..., None]
    return (np.array([20, 69, 45], np.float32) * (1 - r) + np.array([8, 40, 25], np.float32) * r + .5).astype(np.uint8)


def photo_card_frames(shot, media, n):
    """Framed photo (or up to three side by side), gold rule, kicker, white line, gold line.
    With no photo it is the closing card: logo, rule, centered lines, then the `after` lines."""
    import cv2
    names = shot.get('photos') or ([shot['src']] if shot.get('src') else [])
    if len(names) > 3:
        raise ValueError('photo_card holds at most three photos')
    y0, y1 = CARD_BOX
    gap = 14
    bw = (W - 2 * CARD_X - gap * (len(names) - 1)) // max(1, len(names))
    _, _, fx, fy = MO.camera_params(shot)
    pics = []
    for name in names:
        path = os.path.join(media, name)
        if is_video(path):
            raise ValueError('photo_card needs a still photo')
        with Image.open(path) as im:
            pics.append(MO.prescale(np.asarray(im.convert('RGB')), bw, y1 - y0))
    grade = shot.get('profile_grade') or {}
    mask = Image.new('L', (bw, y1 - y0), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, bw - 1, y1 - y0 - 1), 16, fill=255)
    mask = np.asarray(mask, np.float32)[..., None] / 255
    lines, layers = shot.get('lines', []), []
    a, b = _split_lines(lines, max(1, len(lines) - 1))
    # A line that nearly fits is set slightly smaller; only a truly long line wraps.
    size = HEAD
    while size > 84 and any(W - 2 * CARD_X < J(size).getlength(l) for l in lines if J(84).getlength(l) <= W - 2 * CARD_X):
        size -= 2
    if names:
        rule = (CARD_X, CARD_RULE, W - CARD_X)
        tile = canvas(); y = CARD_RULE + 48
        if shot.get('kicker'):
            y = kicker(tile, CARD_X, y, shot['kicker'], size=28)
        y = text_block(tile, CARD_X, y, a, size=size, colors=(WHITE,), shadow=False, maxw=W - 2 * CARD_X)
        layers.append((_arr(tile), MO.F(5), MO.TEXT_LIFT))
        if b:
            tile = canvas(); text_block(tile, CARD_X, y, b, size=size, colors=(GOLD,), shadow=False, maxw=W - 2 * CARD_X)
            layers.append((_arr(tile), shot.get('graphic_attack_frame', MO.F(16)), MO.TEXT_LIFT))
        badge = canvas(); put_logo(badge, cx=CARD_X + 86, y=y0 - 75, w=172)
        layers.append((_arr(badge), MO.F(2), MO.JOKE_LIFT))
    else:
        rule = (240, 840, W - 240)
        badge = canvas(); put_logo(badge, cx=W // 2, y=390, w=350)
        layers.append((_arr(badge), MO.F(1), MO.JOKE_LIFT))
        y = 900
        if shot.get('kicker'):
            tile = canvas()
            ImageDraw.Draw(tile).text((W // 2, 780), shot['kicker'], font=M(34), fill=GOLD, anchor='ma')
            layers.append((_arr(tile), MO.F(4), MO.TEXT_LIFT))
        a, b = _split_lines(lines, shot.get('white_lines', max(1, len(lines) - 1)))
        starts = [MO.F(7), shot.get('graphic_attack_frame', MO.F(18))]
        rows = ([(l, 84, WHITE, starts[0]) for l in a] + [(l, 96, GOLD, starts[1]) for l in b] +
                [(l, 60, WHITE, shot.get('after_frames', {}).get(str(i), starts[1] + MO.F(18) * (i + 1)))
                 for i, l in enumerate(shot.get('after', []))])
        for i, (line, size, col, start) in enumerate(rows):
            while J(size).getlength(line) > W - 2 * CARD_X:
                size -= 2
            tile = canvas()
            ImageDraw.Draw(tile).text((W // 2, y), line, font=J(size), fill=col, anchor='ma')
            layers.append((_arr(tile), start, MO.TEXT_LIFT))
            y += round(size * (1.7 if i == len(a) + len(b) - 1 else 1.25 if col == GOLD else 1.45))
    for f in range(n):
        frame = card_base().copy()
        for i, pic in enumerate(pics):
            al, dy = MO.entrance(f, 1 + i * MO.F(4), MO.TEXT_LIFT)
            if shot.get('hold_photo'):
                al, dy = 1.0, 0
            if al <= 0:
                continue
            view = MO.photo(pic, bw, y1 - y0, 1 + .045 * f / max(n - 1, 1), fx, fy).astype(np.float32) / 255
            if grade:
                view = (view - .5) * float(grade.get('contrast', 1)) + .5
                view[:, :, 0] += float(grade.get('red', 0)); view[:, :, 2] += float(grade.get('blue', 0))
            x, top = CARD_X + i * (bw + gap), y0 + round(dy)
            m = mask * al
            region = frame[top:top + y1 - y0, x:x + bw]
            region[:] = (np.clip(view, 0, 1) * 255 * m + region * (1 - m) + .5).astype(np.uint8)
        grow = MO.ease((f - MO.F(3)) / MO.STRIKE_GROW_F / 2)
        if grow > 0:
            frame[rule[1]:rule[1] + 4, rule[0]:rule[0] + round((rule[2] - rule[0]) * grow)] = GOLD
        for arr, start, lift in layers:
            al, dy = MO.entrance(f, start, lift)
            if arr and al > 0:
                _over(frame, arr, al, dy)
        yield frame


def _arr(img):
    bb = img.getbbox()
    if not bb:
        return None
    a = np.asarray(img.crop(bb), dtype=np.float32)
    return bb, a[..., :3], a[..., 3:4] / 255.0


def _over(frame, L, alpha=1.0, dy=0.0, wipe=None, f=0, start_f=0, grow_f=None):
    bb, rgb, a = L
    x0, y0, x1, y1 = bb
    y0 += int(round(dy)); y1 += int(round(dy))
    a = a * alpha
    if wipe:
        wx, ww = wipe
        grow = int(round(ww * MO.ease((f - start_f) / (grow_f or MO.STRIKE_GROW_F))))
        cut = max(0, min(x1, int(wx + grow)) - x0)
        a = a.copy(); a[:, cut:] = 0
    cy0, cy1 = max(y0, 0), min(y1, H)
    if cy1 <= cy0:
        return
    a, rgb = a[cy0 - y0:cy1 - y0], rgb[cy0 - y0:cy1 - y0]
    reg = frame[cy0:cy1, x0:x1].astype(np.float32)
    frame[cy0:cy1, x0:x1] = (reg * (1 - a) + rgb * a + 0.5).astype(np.uint8)


def valid_screen_crop(crop):
    """A bounded focus region on a 0–1000 source-relative grid, never a whole-screen insert."""
    if not isinstance(crop,dict) or set(crop)!={'x','y','w','h'} or any(type(v) is not int for v in crop.values()):
        return False
    x,y,w,h=(crop[k] for k in ('x','y','w','h'))
    return 0<=x and 0<=y and 100<=w and 100<=h and x+w<=1000 and y+h<=1000 and w*h<=850000


def screen_crop_filter(shot):
    crop=shot.get('screen_crop')
    if not shot.get('owner_screen') or not valid_screen_crop(crop):
        raise ValueError('Reviewed screen footage needs a bounded focus crop')
    x,y,w,h=(crop[k] for k in ('x','y','w','h'))
    # Round inwards to even pixels before scaling, so no pixels outside the selected region are shown.
    return (f'crop=w=2*floor(iw*{w}/2000)-2:h=2*floor(ih*{h}/2000)-2:'
            f'x=2*ceil(iw*{x}/2000):y=2*ceil(ih*{y}/2000),')


def _source_frames(shot, media, fh, n):
    """Yield n prescaled RGB frames (16-bit video decoded at the delivery rate, still repeated, or green when the
    shot has no src). A named source that is missing or decodes to no frames is an error, never
    black padding (#248)."""
    src = os.path.join(media, shot['src']) if shot.get('src') else None
    if src and not os.path.isfile(src):
        raise FileNotFoundError(f"shot source missing: {shot['src']}")
    pw, ph = int(W * MO.PRESCALE) // 2 * 2, int(fh * MO.PRESCALE) // 2 * 2
    if src and is_video(src):
        tm = source_filter(src)
        sws='flags=lanczos+accurate_rnd+full_chroma_int'
        # Retain the requested focal side in the original cover crop, before B motion.
        # Previous center-crop threw away off-centre subject pixels before camera_params ran.
        focal=shot.get('focal')
        crop=f'crop={pw}:{ph}'
        if focal is not None and shot.get('owner_screen') is not True:
            if not isinstance(focal,list) or len(focal)!=2 or any(
                    type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in focal):
                raise ValueError('Invalid normalized source focal')
            crop+=f':(iw-ow)*{focal[0]}:(ih-oh)*{focal[1]}'
        vf = (f'{tm}fps={FPS},{screen_crop_filter(shot)}scale={pw}:{ph}:force_original_aspect_ratio=decrease:{sws},pad={pw}:{ph}:(ow-iw)/2:(oh-ih)/2,format=rgb48le'
              if shot.get('owner_screen') is True else
              f'{tm}fps={FPS},scale={pw}:{ph}:force_original_aspect_ratio=increase:{sws},{crop},format=rgb48le')
        from edit_compiler import ramp_positions
        m=MO.to_frames(shot.get('source_dur',n/FPS))
        positions=(list(range(n)) if m==n and shot.get('speed_ramp') in (None,'none') else ramp_positions(n,m,shot.get('speed_ramp') or 'none'))
        p = subprocess.Popen(['ffmpeg', '-v', 'error', '-ss', str(float(shot.get('at', 0))), '-t', str(m/FPS+(0 if 'source_dur' in shot else .2)),
                              '-i', src, '-vf', vf, '-f', 'rawvideo', '-pix_fmt', 'rgb48le', '-'],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        def read():
            buf=p.stdout.read(pw*ph*6)
            return np.frombuffer(buf,'<u2').reshape(ph,pw,3) if len(buf)==pw*ph*6 else None
        try:
            prior=read()
            if prior is None:raise RuntimeError('shot source decoded no frames: '+shot['src'])
            current=prior; index=0
            for pos in positions:
                while index<min(m-1,math.ceil(pos)):
                    prior=current
                    frame=read()
                    if frame is not None:current=frame
                    index+=1
                frac=pos-math.floor(pos)
                yield ((prior.astype(np.float32)*(1-frac)+current*frac+.5).astype(np.uint16)
                       if frac>1e-6 else current)
        finally:
            p.stdout.close();p.stderr.close();p.wait()
    else:
        if src:
            still = MO.prescale(np.asarray(Image.open(src).convert('RGB')), W, fh)
        else:
            still = np.zeros((ph, pw, 3), np.uint8); still[:] = GREEN
        for _ in range(n):
            yield still


def shot_frames_b(shot, media, profile=None):
    """Every frame of one shot, B motion. Yields HxWx3 uint8."""
    original_shot=shot
    dur = shot_duration(shot)
    shot = dict(shot, dur=dur)
    n = int(round(dur * FPS))
    if shot['piece'] in ('ladder','stat','sticker','reveal'):
        need=piece_min_frames(shot['piece'], rows=len(shot.get('rows') or []),
                              tag=bool(shot.get('tag')))
        if n < need and shot['piece']=='ladder':
            raise ValueError(f"ladder with {len(shot.get('rows') or [])} rows needs at least {need} frames ({need / FPS:.2f} s); shot dur is {dur} s")
        if n < need:
            raise ValueError(f"{shot['piece']} needs at least {need} readable frames; got {n}")
    if shot['piece']=='photo_card':
        yield from photo_card_frames(shot,media,n)
        return
    if shot['piece']=='footage':
        fh, base, layers = H, None, []
    elif shot['piece'] in B_PIECES:
        fh, base, layers = B_PIECES[shot['piece']](shot)
    else:
        fh, base, raw = BUILD[shot['piece']](shot)
        layers = [dict(img=L, start_f=int(round(st * FPS)), lift=MO.TEXT_LIFT if st > 0 else 0) for L, st in raw]
    if 'graphic_attack_frame' in shot:
        from edit_compiler import graphic_anchor
        cue=graphic_anchor(shot)
        if cue is not None:
            shift=shot['graphic_attack_frame']-cue
            # Move the actual emphasis layer (and related later layers) as a group.
            for l in layers:
                if l['start_f']>=cue-1:
                    l['start_f']=max(1,round(l['start_f']+shift))
    caption_layers=[]
    for cue in shot.get('captions',[]):
        tile=canvas()
        draw=ImageDraw.Draw(tile)
        font=J(53)
        lines=wrap(cue['text'],font,890,draw)
        if len(lines)>3 or not 0<=cue['start']<cue['end']<=n:
            raise ValueError('caption outside visible interval')
        y=1070 if shot['piece']=='callout' else 410
        draw.rounded_rectangle((65,y-18,1015,y+70*len(lines)+9),radius=20,fill=(0,0,0,215))
        for j,line in enumerate(lines):
            draw.text((540,y+70*j),line,anchor='mt',font=font,fill=WHITE)
        caption_layers.append((cue['start'],cue['end'],_arr(tile)))
    if shot.get('overlays'):
        import overlays
        wrong=overlays.problems(shot['overlays'],n)
        if wrong:raise ValueError('; '.join(wrong))
    B = _arr(base) if base is not None else None
    Ls = [(_arr(l['img']) if 'img' in l else None, l) for l in layers]
    _, _, fx, fy = MO.camera_params(shot)
    callback=shot.get('callback_media')
    inset=None
    if callback:
        from pathlib import Path
        import hashlib
        path=Path(media)/callback['src']
        if hashlib.sha256(path.read_bytes()).hexdigest()!=callback['sha256']:
            raise ValueError('Published callback source changed')
        raw=subprocess.check_output(['ffmpeg','-v','error','-ss',str(callback['at']),'-i',str(path),
             '-t','1.5','-vf',f'fps={FPS},scale=324:576','-f','rawvideo','-pix_fmt','rgb24','-'])
        inset=np.frombuffer(raw,np.uint8).reshape(-1,576,324,3)
        if len(inset)!=MO.F(36):raise ValueError('Published callback needs 1.5 seconds of actual frames')
    bridge=None
    if shot.get('vfx') is not None:
        from effects_library import validate_shot
        from vfx_bridge import Bridge
        validate_shot(shot)
        secondary=shot['vfx'].get('secondary')
        bridge=Bridge(shot,media,shot_frames_b(dict(secondary),media,profile) if secondary else None,renderer=sys.modules[__name__],profile=profile)
    try:
        for f, src in enumerate(_source_frames(shot, media, fh, n)):
            frame = np.zeros((H, W, 3), np.uint8)
            # Camera and grade stay in floating point; the picture is rounded to 8 bit once.
            picture = MO.photo(src, W, fh, 1 if shot.get('owner_screen') is True else MO.zoom_at(shot, f, n), 0.5 if shot.get('owner_screen') is True else fx, 0.5 if shot.get('owner_screen') is True else fy).astype(np.float32)/(65535 if src.dtype==np.uint16 else 255)
            # Existing profile grades the photographic layer only. Brand typography
            # and the measured animation timings remain the benchmark's fixed tokens.
            grade=shot.get('profile_grade')
            if grade and not shot.get('owner_screen') and shot.get('src'):
                picture=(picture-.5)*float(grade.get('contrast',1))+.5
                picture[:,:,0]+=float(grade.get('red',0))
                picture[:,:,2]+=float(grade.get('blue',0))
            frame[:fh]=(np.clip(picture,0,1)*255+.5).astype(np.uint8)
            if B:
                _over(frame, B)
            for arr, l in Ls:
                if 'tag' in l:
                    if f >= l['start_f']:
                        sc = MO.pop((f - l['start_f']) / MO.STICKER_POP_F)
                        tg = l['tag'].resize((max(1, int(l['tag'].width * sc)), max(1, int(l['tag'].height * sc))))
                        full = canvas()
                        full.alpha_composite(tg, (int(l['center'][0] - tg.width / 2), int(l['center'][1] - tg.height / 2)))
                        ta = _arr(full)
                        if ta:
                            _over(frame, ta)
                    continue
                if arr is None:
                    continue
                al, dy = MO.entrance(f, l['start_f'], l['lift'], l.get('fade_f'), l.get('move_f'))
                if l.get('wipe'):
                    if f < l['start_f']:
                        continue
                    _over(frame, arr, 1.0, 0, l['wipe'], f, l['start_f'], l.get('grow_f'))
                elif al > 0:
                    _over(frame, arr, al, dy)
            for start,end,tile in caption_layers:
                if start<=f<end:
                    _over(frame,tile)
            if inset is not None and MO.F(6)<=f<MO.F(6)+len(inset):
                x,y=W-400,260
                frame[y-8:y+584,x-8:x+332]=GOLD
                frame[y:y+576,x:x+324]=inset[f-MO.F(6)]
                label=Image.fromarray(frame);ImageDraw.Draw(label).text((x,y-55),'PREVIOUSLY',font=M(30),fill=GOLD)
                frame=np.asarray(label).copy()
            if shot.get('overlays'):
                import overlays
                overlays.draw(frame,shot['overlays'],f,n)
            if bridge is not None:
                layer=bridge.apply(frame,f)
                if layer is not None:
                    overlay=_arr(Image.fromarray(layer))
                    if overlay is not None:_over(frame,overlay)
            yield frame
    finally:
        if bridge is not None:
            bridge.close()
            if bridge.analysis_receipt:
                original_shot['vfx_analysis_receipt']=bridge.analysis_receipt
            if bridge.logs:
                original_shot['vfx_geometry_trace']=bridge.logs
            original_shot['vfx_execution']=bridge.execution()


def transition_frame(old,new,kind,i,n,focal=None):
    """Quarter-second transition over existing outgoing tail and incoming head; no extra source reads."""
    t=(i+1)/n
    if kind=='cross_dissolve':
        return (old.astype(np.float32)*(1-t)+new*t+.5).astype(np.uint8)
    if kind=='flash_cut':
        alpha=.72*math.sin(math.pi*t)
        return (new.astype(np.float32)*(1-alpha)+255*alpha+.5).astype(np.uint8)
    if kind=='whip_pan':
        # Push both moving pictures with a blurred seam, not a blank screen.
        x=round(new.shape[1]*t)
        img=np.concatenate((old[:,x:],new[:,:x]),axis=1)
        from PIL import ImageFilter
        return np.asarray(Image.fromarray(img).filter(ImageFilter.GaussianBlur(8*math.sin(math.pi*t))))
    if kind=='zoom_punch':
        z=1+.18*(1-t);h,w=new.shape[:2]; fx,fy=focal or [.5,.5]
        cw,ch=round(w/z),round(h/z);x,y=round((w-cw)*fx),round((h-ch)*fy)
        return np.asarray(Image.fromarray(new[y:y+ch,x:x+cw]).resize((w,h),Image.BILINEAR))
    return new


def render_shot_b(shot, media, out, incoming=None, tail=None, profile=None):
    from effects_library import quality_profile
    profile=profile or quality_profile()
    enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
                            '-r', str(FPS), '-i', '-', '-an', *encode_args(profile), out], stdin=subprocess.PIPE)
    from collections import deque
    keep=deque(maxlen=MO.BRIDGE_F)
    for i,fr in enumerate(shot_frames_b(shot, media, profile)):
        if incoming and i<MO.BRIDGE_F:
            fr=transition_frame(incoming[0][i],fr,incoming[1],i,MO.BRIDGE_F,shot.get('focal'))
        enc.stdin.write(fr.tobytes())
        if tail is not None:keep.append(fr.copy())
    if tail is not None:tail.extend(keep)
    enc.stdin.close()
    if enc.wait():
        raise RuntimeError('encode failed: ' + out)
    return out


# ---------- footage + compositing (ffmpeg) ----------

def is_video(p):
    return p.lower().endswith(('.mp4', '.mov', '.m4v'))


def hdr(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                          'stream=color_transfer', '-of', 'csv=p=0', path], capture_output=True, text=True).stdout
    return any(t in out for t in ('arib-std-b67', 'smpte2084'))


TONEMAP = ('zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,'
           'zscale=t=bt709:m=bt709:r=tv,format=yuv444p10le,')


def shot_cmd(shot, media, tmp, idx, profile=None):
    from effects_library import quality_profile
    profile=profile or quality_profile()
    piece = shot['piece']
    original_shot=shot
    dur = shot_duration(shot)
    shot = dict(shot, dur=dur)
    fh, base, layers = BUILD[piece](shot)
    paths = []
    for i, L in enumerate([(base, 0.0)] + layers):
        pth = os.path.join(tmp, f's{idx}_{i}.png')
        L[0].save(pth)
        paths.append((pth, L[1]))
    src = os.path.join(media, shot['src']) if shot.get('src') else None
    args = ['ffmpeg', '-v', 'error', '-y']
    if src and is_video(src):
        args += ['-ss', str(float(shot.get('at', 0))), '-t', str(dur), '-i', src]
        tm = source_filter(src)
        foot = f'[0:v]{tm}fps={FPS},scale={W}:{fh}:force_original_aspect_ratio=increase,crop={W}:{fh},setsar=1,eq=contrast=1.04:saturation=1.08[f];'
    elif src:
        args += ['-loop', '1', '-t', str(dur), '-i', src]
        n = MO.to_frames(dur)
        # slow push-in on stills (Ken Burns), deterministic
        foot = (f"[0:v]scale={W*2}:{fh*2}:force_original_aspect_ratio=increase,crop={W*2}:{fh*2},"
                f"zoompan=z='1+0.0008*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{fh}:fps={FPS},setsar=1[f];")
    else:
        args += ['-f', 'lavfi', '-t', str(dur), '-i', f'color=c=0x0B3D24:s={W}x{fh}:r={FPS}']
        foot = '[0:v]setsar=1[f];'
    args += ['-f', 'lavfi', '-t', str(dur), '-i', f'color=c=black:s={W}x{H}:r={FPS}']
    for p, _ in paths:
        args += ['-loop', '1', '-t', str(dur), '-i', p]
    g = foot + '[1:v][f]overlay=0:0[v0];'
    cur = 'v0'
    for i, (p, start) in enumerate(paths):
        inp = i + 2
        if start <= 0:
            g += f'[{cur}][{inp}:v]overlay=0:0[v{i+1}];'
        else:
            # fade + 40 px rise, house motion
            g += (f"[{inp}:v]format=rgba,fade=in:st={start}:d=0.22:alpha=1[l{i}];"
                  f"[{cur}][l{i}]overlay=x=0:y='if(lt(t,{start}),40,max(0,40-40*(t-{start})/0.22))'[v{i+1}];")
        cur = f'v{i+1}'
    out = os.path.join(tmp, f'shot{idx:02d}.mp4')
    enc = encode_args(profile)
    g += f'[{cur}]{enc[1]}[vout];'   # the same delivery conversion, inside this graph
    enc = enc[2:]
    args += ['-filter_complex', g.rstrip(';'), '-map', '[vout]', '-t', str(dur), '-r', str(FPS), '-an',
             *enc, out]
    return args, out


def audio_source(shot,media):
    src=os.path.join(media,shot.get('src') or '')
    # Sound is dropped only when time was stretched or trimmed. A shot chosen by exact frames keeps its own sound.
    retimed=shot.get('source_dur') is not None and abs(shot['source_dur']-shot.get('dur',shot['source_dur']))>1/FPS/2
    if shot.get('owner_audio_mute') or retimed or not is_video(src) or not os.path.isfile(src):
        return None
    stream=subprocess.check_output(['ffprobe','-v','error','-select_streams','a:0',
                                    '-show_entries','stream=index','-of','csv=p=0',src])
    return src if stream.strip() else None


def get_samples(src,at,seconds):
    """Decode exact stereo PCM samples; no synthesized dialogue and no source mutation."""
    import numpy as np
    count=round(seconds*48000)
    if src is None:
        return np.zeros((count,2),dtype=np.float32)
    data=subprocess.check_output(['ffmpeg','-v','error','-ss',str(max(0,at)),'-i',src,
        '-map','0:a:0','-vn','-t',str(seconds),'-ar','48000','-ac','2',
        '-f','f32le','-acodec','pcm_f32le','-'])
    a=np.frombuffer(data,dtype='<f4').reshape(-1,2)
    out=np.zeros((count,2),dtype=np.float32)
    out[:min(len(a),count)]=a[:count]
    return out


def audio_gain(samples,target_db=-20.0,max_gain_db=8.0):
    """Match audible source levels by active RMS. Do not amplify digital silence."""
    import numpy as np
    if not len(samples):
        return 1.0
    full=len(samples)//4800*4800
    blocks=samples[:full].reshape(-1,4800,2) if full else samples[None,:,:]
    rms=np.sqrt(np.mean(blocks**2,axis=(1,2)))
    active=rms[rms>10**(-42/20)]
    if not len(active):
        return 1.0
    current=float(np.sqrt(np.mean(active**2)))
    gain_db=min(max_gain_db,max(-12.0,target_db-20*np.log10(current)))
    return float(10**(gain_db/20))


def duck_curve(bed,low,high,threshold_db=-36.0):
    """Gain for a bed under active original sound: opens before speech, holds through
    short gaps and moves on a smooth curve, so the bed neither steps nor pumps."""
    import numpy as np
    n=4800
    rms=np.array([np.sqrt(np.mean(bed[i:i+n]**2)) for i in range(0,len(bed),n)])
    active=rms>10**(threshold_db/20)
    held=active.copy()
    for shift in (-3,-2,-1,1,2,3,4):
        moved=np.zeros_like(active)
        if shift>0:moved[shift:]=active[:-shift]
        else:moved[:shift]=active[-shift:]
        held|=moved
    target=np.where(held,low,high)
    kernel=np.hanning(7)[1:-1];kernel/=kernel.sum()
    smooth=np.convolve(np.pad(target,2,mode='edge'),kernel,mode='valid')
    return np.interp(np.arange(len(bed)),np.arange(len(smooth))*n+n/2,smooth)


def measure_loudness(args):
    """ITU-R BS.1770 programme measurement by FFmpeg's EBU R128 meter."""
    import re
    log=subprocess.run(['ffmpeg','-nostdin','-hide_banner','-v','info',*args,'-map','0:a:0','-af','ebur128=peak=true','-f','null','-'],
                       capture_output=True,text=True,check=True).stderr
    summary=log.rsplit('Summary:',1)[1]
    number=lambda key:float(re.search(key+r':\s+(-?(?:[\d.]+|inf))',summary)[1])
    # The 3 s window reads as a floor value until it has filled.
    short=[x for v in re.findall(r' S:\s*(-?[\d.]+)',log.rsplit('Summary:',1)[0]) if (x:=float(v))>-70]
    return dict(integrated_lufs=number(r'I'),true_peak_dbtp=number(r'Peak'),
                loudness_range_lu=number(r'LRA'),max_short_term_lufs=max(short) if short else None)


def master_audio(samples,out,profile):
    """Bring the composed mix to the delivery loudness with a bounded gain and an
    oversampled peak limiter. Balance and timing are unchanged; silence is never boosted."""
    import numpy as np
    d=profile['delivery'];count=len(samples)
    raw=out+'.f32'
    np.asarray(samples,dtype='<f4').tofile(raw)
    source=['-f','f32le','-ar','48000','-ac','2','-i',raw]
    try:
        before=measure_loudness(source)
        if not np.any(samples) or not math.isfinite(before['integrated_lufs']) or before['integrated_lufs']<=-60:
            subprocess.run(['ffmpeg','-v','error','-y',*source,'-c:a','pcm_s24le',out],check=True)
            return dict(status='no_programme_sound',before=before,gain_db=0.0)
        gain=0.0;after=before
        for _ in range(3):                      # limiting can lower loudness slightly; correct it, bounded
            gain=max(-24.0,min(d['max_gain_db'],gain+d['integrated_lufs']-after['integrated_lufs']))
            limit=10**(d['limiter_dbtp']/20)
            chain=(f'volume={gain:.4f}dB:precision=float,aresample=192000,alimiter=limit={limit:.6f}:attack=5:release=80:level=0:latency=1,'
                   f'aresample=48000,apad,atrim=end_sample={count}')
            subprocess.run(['ffmpeg','-v','error','-y',*source,'-af',chain,'-c:a','pcm_s24le',out],check=True)
            after=measure_loudness(['-i',out])
            if abs(after['integrated_lufs']-d['integrated_lufs'])<=.3 or gain>=d['max_gain_db']:break
        return dict(status='gain_bounded' if gain>=d['max_gain_db'] and after['integrated_lufs']<d['integrated_lufs']-d['lufs_tolerance'] else 'mastered',
                    before=before,after=after,gain_db=round(gain,2))
    finally:os.remove(raw)


def room_tone(track,total):
    """Crossfade repetitions of an actual checked source interval; never generate sound."""
    import numpy as np
    if not len(track) or not np.any(track):
        return np.zeros((total,2),dtype=np.float32)
    fade=min(4800,len(track)//4)
    step=len(track)-fade
    mix=np.zeros((total+len(track),2),dtype=np.float32)
    mask=np.ones((len(track),1),dtype=np.float32)
    if fade:
        # Equal power: separate moments of room tone are uncorrelated, a linear blend dips.
        w=np.sin(np.linspace(0,np.pi/2,fade,dtype=np.float32))[:,None]
        mask[:fade]=w;mask[-fade:]=w[::-1]
    for offset in range(0,total,step):
        mix[offset:offset+len(track)]+=track*mask
    return mix[:total]


def compose_owner_audio(shots,boundaries,media,ambience=None,music=None):
    """One frame-aligned sound timeline. A J/L cut uses only validated source handles.

    The clip sound stays in sync with its picture. A lead starts the incoming clip's sound
    over the outgoing picture; a tail extends the outgoing sound under the incoming picture.
    No duplicate source phrase, time compression, or shortening of the picture timeline.
    """
    import numpy as np
    lengths=[round(shot_duration(s)*48000) for s in shots]
    edges=np.cumsum([0]+lengths)
    bed=np.zeros((int(edges[-1]),2),dtype=np.float32)
    sources=[audio_source(s,media) for s in shots]
    gains=[]
    # Short fades prevent clicks at unbridged cuts, without erasing meaningful speech/breaths.
    for i,(shot,src) in enumerate(zip(shots,sources)):
        a=get_samples(src,shot.get('at',0),shot_duration(shot))
        gain=audio_gain(a)
        gains.append(gain)
        a*=gain
        n=min(960,len(a)//2)
        if n:
            fade=np.linspace(0,1,n,dtype=np.float32)[:,None]
            if i==0 or boundaries[i-1]['sound']!='lead':
                a[:n]*=fade
            if i==len(shots)-1 or boundaries[i]['sound']!='tail':
                a[-n:]*=fade[::-1]
        bed[edges[i]:edges[i+1]]=a
    for i,join in enumerate(boundaries):
        mode=join['sound']
        if mode=='cut':
            continue
        frames=join['frames']
        n=round(frames*48000/FPS)
        if mode not in ('lead','tail') or type(frames) is not int or not MO.HANDLE_F[0]<=frames<=MO.HANDLE_F[1]:
            raise ValueError('Invalid planned audio handle')
        idx=i+1 if mode=='lead' else i
        if sources[idx] is None:
            # No audio stream: do not pretend a bridge was rendered.
            raise ValueError('Planned audio bridge has no usable source audio')
        cut=int(edges[i+1])
        at=shots[idx].get('at',0)
        if mode=='lead':
            start,end=cut-n,cut
            if start<edges[i] or at<n/48000:
                raise ValueError('Invalid audio lead range')
            handle=get_samples(sources[idx],at-n/48000,n/48000)
            t=np.linspace(0,np.pi/2,n,dtype=np.float32)[:,None]
        else:
            start,end=cut,cut+n
            if end>edges[i+2]:
                raise ValueError('Invalid audio tail range')
            handle=get_samples(sources[idx],at+shot_duration(shots[idx]),n/48000)
            t=np.linspace(np.pi/2,0,n,dtype=np.float32)[:,None]
        # Constant-duration equal-power crossfade; unvoiced/silent picture audio is naturally replaced.
        bed[start:end]=bed[start:end]*np.cos(t)+handle*gains[idx]*np.sin(t)
    if ambience:
        src=audio_source(ambience,media)
        if src is None:
            raise ValueError('Planned original room-tone source has no usable audio')
        original=get_samples(src,ambience.get('at',0),ambience['dur'])
        original*=audio_gain(original,target_db=-26.0,max_gain_db=6.0)
        tone=room_tone(original,len(bed))
        # Duck the bed underneath active original audio. Smooth the gain, not speech timing.
        bed+=(tone*duck_curve(bed,.24,1.0)[:,None]).astype(np.float32)
    if music:
        from pathlib import Path
        import hashlib
        path=Path(media)/music['src']
        with path.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=music['sha256']:
                raise ValueError('Approved music bytes changed')
        track=get_samples(str(path),music.get('at',0),len(bed)/48000)
        if not np.any(track):
            raise ValueError('Approved music decoded no sound')
        track*=audio_gain(track,target_db=-20,max_gain_db=6.0)*10**(float(music.get('profile_gain_db',0))/20)
        duck=duck_curve(bed,.22,.85)
        fade=min(24000,len(track)//2)
        if fade:
            track[:fade]*=np.linspace(0,1,fade,dtype=np.float32)[:,None]
            track[-fade:]*=np.linspace(1,0,fade,dtype=np.float32)[:,None]
        bed+=(track*duck[:,None]).astype(np.float32)
    peak=float(np.max(np.abs(bed))) if bed.size else 0
    if peak>0.95:
        bed*=0.95/peak
    return bed


def mix_continuity_audio(shots,boundaries,media,video,out,tmp,ambience=None,music=None,profile=None):
    from effects_library import quality_profile
    profile=profile or quality_profile()
    if len(boundaries)!=len(shots)-1:
        raise ValueError('Expected one audio decision per cut')
    samples=compose_owner_audio(shots,boundaries,media,ambience,music)
    path=os.path.join(tmp,'continuous.wav')
    return mux_audio(samples,video,out,path,profile)


def mux_audio(samples,video,out,path,profile):
    report=master_audio(samples,path,profile)
    subprocess.run(['ffmpeg','-v','error','-y','-i',video,'-i',path,'-map','0:v:0','-map','1:a:0',
                    '-c:v','copy','-c:a','aac','-b:a',f"{profile['encode']['audio_kbps']}k",'-movflags','+faststart',out],check=True)
    return report


def mix_owner_audio(shots,media,video,out,tmp,profile=None):
    """Deterministic source sound for owner-only drafts, using the Director's exact cut."""
    import numpy as np
    from effects_library import quality_profile
    parts=[]
    for shot in shots:
        src=os.path.join(media,shot.get('src') or '')
        audio=False
        if not shot.get('owner_audio_mute') and is_video(src) and os.path.isfile(src):
            stream=subprocess.check_output(['ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=index','-of','csv=p=0',src])
            audio=bool(stream.strip())
        parts.append(get_samples(src if audio else None,shot.get('at',0),shot_duration(shot)))
    return mux_audio(np.concatenate(parts),video,out,os.path.join(tmp,'owner.wav'),profile or quality_profile())


def verify_context_inputs(plan,media):
    """Standalone replay must consume the exact bound working bytes, not just
    a matching filename. Legacy explicitly authored plans remain supported."""
    handoff=plan.get('source_context_handoff')
    if handoff is None:return
    from pathlib import Path
    import hashlib
    bindings=handoff['binding']['sources']
    hashed={}
    secondary=[s['vfx']['secondary'] for s in plan['shots'] if s.get('vfx',{}).get('secondary')]
    for shot in plan['shots']+secondary:
        name=shot.get('src');ref=shot.get('source_context_ref',{})
        if not name:
            if ref!={'status':'generated_graphic_no_source'}:raise ValueError('Unbound generated shot')
            continue
        if name not in bindings or Path(name).name!=name:raise ValueError('Unbound Studio shot source')
        bound=bindings[name]
        if any(ref.get(k)!=bound.get(v) for k,v in (('source_sha256','sha256'),('working_sha256','working_sha256'),('analysis_sha256','analysis_sha256'))):
            raise ValueError('Render source context reference changed')
        if name not in hashed:
            with (Path(media)/name).open('rb') as f:hashed[name]=hashlib.file_digest(f,'sha256').hexdigest()
        if hashed[name]!=bound['working_sha256']:raise ValueError('Render source context bytes changed')


def accept(plan,media,out,profile,audio):
    """Final renders are complete only after the existing delivery checks pass. A failed
    file is kept beside the output for private diagnosis, never under the delivery name."""
    from video_tools.qa import acceptance
    report=acceptance(out,plan,media,profile['delivery'],audio,measure_loudness)
    plan['technical_acceptance']=dict(report,profile=profile['name'])
    if report['errors']:
        os.replace(out,os.path.splitext(out)[0]+'.rejected.mp4')
        raise ValueError('Technical acceptance failed: '+'; '.join(report['errors']))


# Fields that change the sound, the audit or the label of a shot, never its picture.
NOT_PICTURE=('beat','owner_audio_mute','sync_anchor','attack_status','why','travel','approved_interval','moment_center')


@lru_cache(maxsize=1)
def renderer_digest():
    import hashlib
    here=os.path.dirname(os.path.abspath(__file__));h=hashlib.sha256()
    for name in sorted(os.listdir(here)):
        if name.endswith(('.py','.json')) and not name.startswith('test_'):
            with open(os.path.join(here,name),'rb') as f:h.update(name.encode()+f.read())
    return h.hexdigest()


def cached_shot(shot,media,target,profile):
    """Reuse a finished shot when its picture, its originals and the renderer are all unchanged (TF_SHOT_CACHE folder).
    A change to one shot then rebuilds one shot. Jay, 2026-12-25: repeated work is not to be repeated."""
    import hashlib
    folder=os.environ.get('TF_SHOT_CACHE')
    if not folder or shot.get('vfx') is not None:return render_shot_b(shot,media,target,None,None,profile)
    h=hashlib.sha256(json.dumps([{k:v for k,v in shot.items() if k not in NOT_PICTURE},profile,renderer_digest()],sort_keys=True).encode())
    for name in sorted({shot.get('src'),*(shot.get('photos') or []),(shot.get('callback_media') or {}).get('src')}-{None}):
        with open(os.path.join(media,name),'rb') as f:h.update(hashlib.file_digest(f,'sha256').digest())
    os.makedirs(folder,exist_ok=True)
    saved=os.path.join(folder,h.hexdigest()+'.mp4')
    if not os.path.isfile(saved):
        part=saved[:-4]+f'.{os.getpid()}.part.mp4'
        render_shot_b(shot,media,part,None,None,profile);os.replace(part,saved)
    shutil.copy(saved,target)
    return target


def render(plan, media, out):
    from effects_library import quality_profile
    profile=quality_profile(plan.get('quality_profile'))
    plan['quality_profile']=profile['name']
    plan.pop('technical_acceptance',None)
    if plan.get('timeline_fps',plan.get('fps',FPS))!=FPS:raise ValueError('Studio requires a 30fps plan; frames from another clock are never reinterpreted')
    if plan.get('source_context_handoff'):
        from edit_compiler import evidence_window_problems
        if evidence_window_problems(plan,plan['source_context_handoff'].get('evidence',[])):raise ValueError('Locked evidence interval missing before render')
    verify_context_inputs(plan,media)
    shots = plan['shots']
    # Fail before encoding if an explicitly authored effect is unavailable.
    if any(s.get('vfx') is not None for s in shots):
        from effects_library import root_from_env, validate_shot
        root_from_env()
        for s in shots:validate_shot(s)
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        joins=plan.get('boundaries',[])
        prior=[]
        for i, s in enumerate(shots):
            incoming=(prior,joins[i-1]['picture']) if i and joins and joins[i-1].get('picture_frames')==MO.BRIDGE_F else None
            outgoing=[] if i<len(joins) and joins[i].get('picture_frames')==MO.BRIDGE_F else None
            if (plan.get('motion') == 'b' or s.get('owner_screen') is True or incoming or outgoing is not None
                    or any(k in s for k in ('output_frames','graphic_attack_frame','callback_media','profile_grade','vfx'))):
                target=os.path.join(tmp, f'shot{i:02d}.mp4')
                files.append(render_shot_b(s,media,target,incoming,outgoing,profile) if incoming or outgoing is not None else cached_shot(s,media,target,profile))
                prior=outgoing or []
                continue
            cmd, f = shot_cmd(s, media, tmp, i, profile)
            # A failed tone map is an error; never deliver HDR footage untreated instead.
            subprocess.run(cmd, check=True)
            files.append(f)
        lst = os.path.join(tmp, 'list.txt')
        open(lst, 'w').write(''.join(f"file '{f}'\n" for f in files))
        silent=os.path.join(tmp,'silent.mp4') if plan.get('owner_original_audio') is True else out
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst,
                        '-c', 'copy', '-movflags', '+faststart', silent], check=True)
        audio=None
        if plan.get('owner_original_audio') is True:
            if 'boundaries' in plan:
                audio=mix_continuity_audio(shots,plan['boundaries'],media,silent,out,tmp,plan.get('audio_bed'),plan.get('music'),profile)
            else:
                audio=mix_owner_audio(shots,media,silent,out,tmp,profile)
    if profile['gate']:accept(plan,media,out,profile,audio)
    return out


if __name__ == '__main__':
    plan = json.load(open(sys.argv[1]))
    render(plan, sys.argv[2], sys.argv[3])
    if len(sys.argv)>4:
        with open(sys.argv[4],'x') as f:json.dump(plan,f,indent=2)
    print('rendered', sys.argv[3])
