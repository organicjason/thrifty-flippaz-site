"""Motion graphics over real footage, in the house type and colors. Every value comes from the plan: his timed words,
real clock times, a box around something visible. Nothing here writes copy or decides a fact."""
import math
import os
import sys
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw

from motion import F, FPS

_fonts = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'hunt_reels')
if _fonts not in sys.path:
    sys.path.append(_fonts)          # behind this folder: hunt_reels has its own render.py
from tf_style import J, M

GOLD, WHITE = (255, 199, 44), (255, 255, 255)   # the same house values render.py uses
W, H = 1080, 1920
KINDS = ('words', 'clock', 'brackets', 'stamp')


def problems(items, frames):
    out = []
    for o in items:
        k = o.get('kind')
        if k not in KINDS:
            out.append('Unknown overlay')
        elif k == 'words' and (not o.get('words') or any(not 0 <= f < frames or not str(w).strip() for f, w in o['words'])
                               or [f for f, _ in o['words']] != sorted(f for f, _ in o['words'])):
            out.append('Overlay words need ordered frames inside the shot')
        elif k == 'clock' and not all(isinstance(o.get(x), (int, float)) and 0 <= o[x] < 1440 for x in ('start', 'end')):
            out.append('Overlay clock needs real minutes of the day')
        elif k == 'brackets' and not (len(o.get('box') or []) == 4 and all(0 <= v <= 1 for v in o['box']) and o['box'][0] < o['box'][2] and o['box'][1] < o['box'][3]):
            out.append('Overlay brackets need a visible box')
        elif k == 'stamp' and not str(o.get('text') or '').strip():
            out.append('Overlay stamp needs its word')
    return out


def back(t):
    """Fast in, slight overshoot, settle."""
    t = max(0., min(1., t)); c = 1.9
    return 1+(c+1)*(t-1)**3+c*(t-1)**2


@lru_cache(maxsize=256)
def word_tile(text, size, gold):
    font = J(size); box = font.getbbox(text)
    im = Image.new('RGBA', (box[2]+40, round(size*1.35)+20))
    ImageDraw.Draw(im).text((20, 8), text, font=font, fill=GOLD if gold else WHITE, stroke_width=round(size*.055), stroke_fill=(6, 26, 16))
    return im


def flow(words, size, width):
    font, space = J(size), J(size).getlength(' ')
    rows, x, y = [], 0, 0
    for f, w in words:
        n = font.getlength(w)
        if x and x+n > width:
            x, y = 0, y+1
        rows.append((f, w, x, y)); x += n+space
    return rows, y+1


def paste(frame, tile, x, y, alpha=1.):
    x, y = round(x), round(y); h, w = tile.shape[:2]
    a, b, c, d = max(0, y), min(H, y+h), max(0, x), min(W, x+w)
    if a >= b or c >= d or alpha <= 0:
        return
    t = tile[a-y:b-y, c-x:d-x].astype(np.float32); k = t[..., 3:4]/255*alpha
    frame[a:b, c:d] = (frame[a:b, c:d]*(1-k)+t[..., :3]*k+.5).astype(np.uint8)


@lru_cache(maxsize=4)
def scrim(top, strength):
    y = np.arange(H, dtype=np.float32); r = np.clip((y-top)/240, 0, 1)
    return (1-strength*r*r*(3-2*r))[:, None, None]


def draw(frame, items, f, n):
    """Draw every overlay for frame f of n, in place."""
    for o in items:
        k = o['kind']
        if k == 'words':
            size = o.get('size', 104); rows, lines = flow([tuple(w) for w in o['words']], size, W-150)
            step = size*1.18; top = o.get('y', 1400)-lines*step
            frame[:] = (frame*scrim(round(top-200), float(o.get('shade', .72)))).astype(np.uint8)
            now = max((i for i, r in enumerate(rows) if f >= r[0]), default=-1)
            for i, (at, w, x, y) in enumerate(rows):
                if f < at:
                    continue
                s = .55+.45*back((f-at+1)/F(6))
                tile = word_tile(w, size, i == now or bool(o.get('gold_all')))
                if abs(s-1) > .01:
                    tile = tile.resize((max(1, round(tile.width*s)), max(1, round(tile.height*s))), Image.BILINEAR)
                full = word_tile(w, size, True)
                paste(frame, np.asarray(tile), 75-20+x+(full.width-tile.width)/2, top+y*step+(full.height-tile.height)/2, min(1, (f-at+1)/F(3)))
        elif k == 'clock':
            u = f/max(1, n-1); u = u*u*(3-2*u); m = int(round(o['start']+(o['end']-o['start'])*u))
            text = f'{(m//60-1)%12+1}:{m%60:02d} {"AM" if m < 720 else "PM"}'
            im = Image.new('RGBA', (330, 92)); d = ImageDraw.Draw(im)
            d.rounded_rectangle((0, 0, 329, 91), 16, fill=(8, 34, 21, 225), outline=GOLD+(255,), width=3)
            if o['start'] == o['end'] and (f//(FPS//2)) % 2:
                text = text.replace(':', ' ')
            d.text((165, 46), text, font=M(48), fill=GOLD+(255,), anchor='mm')
            paste(frame, np.asarray(im), W-330-64, 250, 1)
        elif k == 'brackets':
            u = min(1, max(0, (f-o.get('at', 0))/F(9)))
            if u <= 0:
                continue
            g = (1-back(u))*170; x0, y0, x1, y1 = (o['box'][0]*W-g, o['box'][1]*H-g, o['box'][2]*W+g, o['box'][3]*H+g)
            im = Image.fromarray(frame); d = ImageDraw.Draw(im); L = 90
            for px, py, sx, sy in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
                for wide, col in ((20, (6, 26, 16)), (11, GOLD)):
                    d.line([(px+sx*L, py), (px, py), (px, py+sy*L)], fill=col, width=wide, joint='curve')
            frame[:] = np.asarray(im)
        elif k == 'stamp':
            t = f-o.get('at', 0)
            if t < 0:
                continue
            u = min(1, t/F(5)); s = 2.6-1.6*u*u
            tile = stamp_tile(o['text']); tile = tile.resize((round(tile.width*s), round(tile.height*s)), Image.BILINEAR)
            jolt = 12*math.exp(-(t-F(5))/3)*math.sin((t-F(5))*2.4) if t >= F(5) else 0
            paste(frame, np.asarray(tile), (W-tile.width)/2+jolt, o.get('y', 620)-tile.height/2+jolt/2, min(1, u*1.6))


@lru_cache(maxsize=8)
def stamp_tile(text):
    font = J(210); n = round(font.getlength(text))
    im = Image.new('RGBA', (n+150, 330)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((10, 10, n+139, 319), 30, fill=(8, 34, 21, 235), outline=GOLD+(255,), width=16)
    d.text(((n+150)/2, 165), text, font=font, fill=GOLD+(255,), anchor='mm')
    return im.rotate(8, Image.BICUBIC, expand=True)
