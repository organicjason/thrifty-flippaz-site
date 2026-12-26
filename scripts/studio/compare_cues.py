"""Cue-onset comparison for #248 (v2, after Codex's negative control on 035ee18).

Layouts differ between the V4 master and Studio B, so pixels are not compared. For each cue we
count *lettering-colored* pixels in a region (cream/white text, gold text, or dark-green ink on
the gold band) frame by frame, from the start of that cue's own shot (within-shot baseline).
The onset is the first frame where the count rises by at least a quarter of its final rise.
A rise smaller than MIN_RISE means the element never appeared (onset None).

    python3 compare_cues.py v4_master.mp4 b.mp4 out.json            # comparison table
    python3 compare_cues.py --control b_no_notes.mp4 out.json         # every joke must be None

Pass = both onsets present and within one frame. Cues marked * sit over moving photos
(indicative only).
"""
import json, subprocess, sys
import numpy as np

W, H, FPS = 1080, 1920, 24      # the archived V4 master's clock; both inputs are read on it
S = 4                    # decode at quarter size (270x480)
MIN_RISE = 40            # quarter-size pixels

# V4 shots (frames): hook 0-60, tag 60-120, stack 120-240, price 240-300, math 300-390, joke 390-480.
SHOT = {'hook': (0, 60), 'stack': (120, 240), 'price': (240, 300), 'math': (300, 390), 'joke': (390, 480)}
STRIP, X = 730, 75


def mask(fr, kind):
    r, g, b = fr[..., 0].astype(np.int16), fr[..., 1].astype(np.int16), fr[..., 2].astype(np.int16)
    if kind == 'cream':     # #FFF6E0 / white lettering
        return (r > 215) & (g > 210) & (b > 180)
    if kind == 'gold':      # #FFC72C lettering, bars, sticker
        return (r > 215) & (g > 160) & (g < 225) & (b < 110)
    if kind == 'ink':       # #0B3D24 lettering, counted only where the gold band is present
        gold = (r > 215) & (g > 160) & (g < 225) & (b < 110)
        if gold.mean() < 0.3:          # band not there yet: the panel itself is this green
            return np.zeros_like(gold)
        return (r < 50) & (g > 35) & (g < 95) & (b < 70)
    raise ValueError(kind)


# (name, V4 cue frame, shot, mask kind, V4 region, B region) in full-size px.
# V4 coordinates from render.cjs (rows y=812+202k, joke x>=439); B from render.py
# (rows y=791+202k since the #250 layout fix, joke x>=X+400). Joke 4 sits on the gold band, so it uses 'ink'.
CUES = []
for k, f in enumerate((120, 150, 180, 210)):
    vy, by = 812 + 202 * k, 791 + 202 * k
    price_kind = 'ink' if k == 3 else 'cream'
    CUES.append((f'row {k + 1}', f, 'stack', 'gold' if k == 3 else 'cream', (60, vy + 40, 430, vy + 120), (60, by + 40, 470, by + 150)))
    CUES.append((f'joke {k + 1}', f + 3, 'stack', price_kind, (439, vy + 50, 1000, vy + 110), (X + 400, by + 70, 1040, by + 130)))
for k, f in ((0, 151), (1, 181)):
    vy, by = 812 + 202 * k, 791 + 202 * k
    CUES.append((f'strike {k + 1}', f, 'stack', 'gold', (69, vy + 72, 300, vy + 88), (X - 6, by + 94, 340, by + 110)))
CUES += [
    ('hook gold line', 12, 'hook', 'gold', (60, 1370, 1000, 1500), (60, 1200, 1000, 1440)),
    ('sale gold line', 246, 'price', 'gold', (60, 1360, 1000, 1500), (60, 1200, 1000, 1460)),
    ('second stat bar', 331, 'math', 'gold', (75, 1430, 1000, 1460), (75, STRIP + 170 + 50 + 330 + 230, 1000, STRIP + 170 + 50 + 330 + 252)),
    ('sticker', 436, 'joke', 'gold', (120, 1390, 930, 1530), None),
]


def _b_sticker_box():
    """Exact tag box from the B renderer for the V4 fixture, so the gold text line is excluded."""
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import render as R
    fx = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'major_score_v4_b.json')))
    shot = [s for s in fx['shots'] if s['piece'] == 'sticker'][0]
    tag = [l for l in R.p_sticker_b(shot)[2] if 'tag' in l][0]
    (cx, cy), (w, h) = tag['center'], tag['tag'].size
    return (int(cx - w / 2), int(cy - h / 2), int(cx + w / 2), int(cy + h / 2))


CUES = [c if c[5] is not None else c[:5] + (_b_sticker_box(),) for c in CUES]
OVER_PHOTO = {'hook gold line', 'sale gold line', 'sticker'}


def frames(path, a, b):
    out = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vf',
                          f"fps={FPS},select='between(n\\,{a}\\,{b - 1})',scale={W // S}:{H // S},format=rgb24",
                          '-vsync', '0', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(out, np.uint8).reshape(-1, H // S, W // S, 3)


def onset(fr, box, kind, lo):
    x0, y0, x1, y1 = (v // S for v in box)
    counts = np.array([mask(f[y0:y1, x0:x1], kind).sum() for f in fr], dtype=np.int64)
    rise = counts - counts[0]
    total = rise.max()
    if total < MIN_RISE:
        return None
    hit = np.nonzero(rise >= max(MIN_RISE // 2, total // 4))[0]
    return lo + int(hit[0]) if len(hit) else None


def measure(path):
    cache, res = {}, {}
    for name, f, shot, kind, rv, rb in CUES:
        lo, hi = SHOT[shot]
        if shot not in cache:
            cache[shot] = frames(path, lo, hi)
        res[name] = (cache[shot], lo, kind, rv, rb)
    return res


def main(v4, b, out):
    A, B = measure(v4), measure(b)
    res = []
    for name, f, shot, kind, rv, rb in CUES:
        a = onset(A[name][0], rv, kind, A[name][1])
        c = onset(B[name][0], rb, kind, B[name][1])
        ok = a is not None and c is not None and abs(a - c) <= 1
        res.append(dict(cue=name, v4_cue=f, v4_onset=a, b_onset=c, indicative=name in OVER_PHOTO,
                        delta=None if None in (a, c) else c - a, pass_=ok))
    json.dump(res, open(out, 'w'), indent=1)
    for r in res:
        print(f"{'PASS' if r['pass_'] else 'FAIL'}{'*' if r['indicative'] else ' '} {r['cue']:<16} "
              f"V4 {r['v4_onset']}  B {r['b_onset']}  delta {r['delta']}")
    return res


def control(b, out):
    """Render of the V4 fixture with every price-row note removed: no joke may be detected."""
    B = measure(b)
    found = {}
    for name, f, shot, kind, rv, rb in CUES:
        if name.startswith('joke'):
            found[name] = onset(B[name][0], rb, kind, B[name][1])
    json.dump(found, open(out, 'w'), indent=1)
    bad = {k: v for k, v in found.items() if v is not None}
    print('CONTROL (notes removed):', 'PASS, no joke detected' if not bad else f'FAIL, detected {bad}')
    return not bad


if __name__ == '__main__':
    if sys.argv[1] == '--control':
        sys.exit(0 if control(sys.argv[2], sys.argv[3]) else 1)
    main(*sys.argv[1:4])
