"""Thrifty Flippaz studio renderer (Jay 2026-12-13, docs/VIDEO_BENCHMARKS.md).

Plan JSON in, finished 1080x1920 24 fps silent MP4 out. Deterministic: same plan + same
footage = same video. The AI director only writes the plan; every pixel comes from here.

    python3 scripts/studio/render.py plan.json media_dir out.mp4

Pieces (the capability library): title_card, hook, tag, callout, reveal, gag_card, chat,
ladder, stat, sticker, signoff. See PIECES below for each piece's fields.
"""
import json, os, subprocess, sys, tempfile
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'hunt_reels'))
from tf_style import J, M, logo  # house fonts (Plus Jakarta Sans 800, JetBrains Mono 700) + badge

W, H, FPS, GRID = 1080, 1920, 24, 1.25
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
    'signoff':    'footage strip + cream panel headline + mono sign-off. fields: lines, foot',
}


def snap(d):
    return max(GRID, round(float(d) / GRID) * GRID)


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


def panel(color, logo_on_rule=True):
    """Card layout: transparent strip on top, gold rule, colored panel below."""
    img = canvas()
    ImageDraw.Draw(img).rectangle([0, STRIP, W, H], fill=color + (255,))
    ImageDraw.Draw(img).rectangle([0, STRIP - 4, W, STRIP + 6], fill=GOLD + (255,))
    if logo_on_rule:
        put_logo(img, y=STRIP - 120, w=200)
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
    base = panel(GREEN)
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
            d.rectangle([0, y - 30, W, y + 170], fill=GOLD)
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
            d.rectangle([X, y + 185, W - X, y + 187], fill=(255, 255, 255, 60))
        layers.append((L, 0.4 + step * i))
        y += 220
    return STRIP, base, layers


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


BUILD = {k: globals()['p_' + k] for k in PIECES}


# ---------- footage + compositing (ffmpeg) ----------

def is_video(p):
    return p.lower().endswith(('.mp4', '.mov', '.m4v'))


def hdr(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                          'stream=color_transfer', '-of', 'csv=p=0', path], capture_output=True, text=True).stdout
    return any(t in out for t in ('arib-std-b67', 'smpte2084'))


TONEMAP = ('zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,'
           'zscale=t=bt709:m=bt709:r=tv,format=yuv420p,')


def shot_cmd(shot, media, tmp, idx):
    piece = shot['piece']
    dur = snap(shot['dur'])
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
        tm = TONEMAP if hdr(src) else ''
        foot = f'[0:v]{tm}fps={FPS},scale={W}:{fh}:force_original_aspect_ratio=increase,crop={W}:{fh},setsar=1,eq=contrast=1.04:saturation=1.08[f];'
    elif src:
        args += ['-loop', '1', '-t', str(dur), '-i', src]
        n = int(dur * FPS)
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
    args += ['-filter_complex', g.rstrip(';'), '-map', f'[{cur}]', '-t', str(dur), '-r', str(FPS),
             '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-pix_fmt', 'yuv420p', '-an', out]
    return args, out


def render(plan, media, out):
    shots = plan['shots']
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        global TONEMAP
        for i, s in enumerate(shots):
            cmd, f = shot_cmd(s, media, tmp, i)
            try:
                subprocess.run(cmd, check=True)
            except subprocess.CalledProcessError:
                if not TONEMAP:
                    raise
                print('tone map unavailable, rendering without it')
                TONEMAP = ''
                cmd, f = shot_cmd(s, media, tmp, i)
                subprocess.run(cmd, check=True)
            files.append(f)
        lst = os.path.join(tmp, 'list.txt')
        open(lst, 'w').write(''.join(f"file '{f}'\n" for f in files))
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst,
                        '-c', 'copy', '-movflags', '+faststart', out], check=True)
    return out


if __name__ == '__main__':
    plan = json.load(open(sys.argv[1]))
    render(plan, sys.argv[2], sys.argv[3])
    print('rendered', sys.argv[3])
