"""Cue-onset comparison for #248: when does each animated element first appear?

Layouts differ between the V4 master and Studio B, so pixels are not compared. Each cue has a
region in each video; the onset is the first frame in a window where that region differs from
its state 6 frames before the cue. Pass = onsets within one frame (the joint test rule).

    python3 compare_cues.py v4_master.mp4 b.mp4 out.json
"""
import json, subprocess, sys
import numpy as np

W, H, FPS = 1080, 1920, 24
S = 4  # decode at quarter size (270x480)

# cue: (name, V4 frame, V4 region x0,y0,x1,y1, B region) in full-size px. V4 coordinates from
# render.cjs (rows y=812+202k, joke x>=439); B from render.py (rows y=STRIP+110+220k, joke x>=X+400).
STRIP, X = 730, 75
CUES = []
for k, f in enumerate((120, 150, 180, 210)):
    vy, by = 812 + 202 * k, STRIP + 110 + 220 * k
    CUES.append((f'row {k + 1}', f, (60, vy - 40, 430, vy + 120), (60, by - 10, 470, by + 150)))
    CUES.append((f'joke {k + 1}', f + 3, (439, vy + 40, 1000, vy + 115), (X + 400, by + 60, 1040, by + 140)))
for k, f in ((0, 151), (1, 181)):
    vy, by = 812 + 202 * k, STRIP + 110 + 220 * k
    CUES.append((f'strike {k + 1}', f, (69, vy + 70, 300, vy + 90), (X - 6, by + 92, 340, by + 112)))
CUES += [
    ('hook gold line', 12, (60, 1370, 1000, 1480), (60, 1250, 1000, 1440)),
    ('sale gold line', 246, (60, 1360, 1000, 1500), (60, 1250, 1000, 1440)),
    ('second stat bar', 331, (60, 1180, 1000, 1460), (60, 1300, 1000, 1660)),
    ('sticker', 436, (100, 1380, 950, 1540), (100, 1150, 950, 1500)),
]

# Text over a moving photo: the camera move also changes pixels, so these use a higher
# threshold and are marked * (indicative, not pass/fail evidence on their own).
OVER_PHOTO = {'hook gold line', 'sale gold line', 'sticker'}


def frames(path, a, b):
    out = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vf',
                          f"select='between(n\\,{a}\\,{b})',scale={W // S}:{H // S},format=gray",
                          '-vsync', '0', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(out, np.uint8).reshape(-1, H // S, W // S).astype(np.float32)


def onset(fr, base_idx, box, lo, thr=6.0):
    x0, y0, x1, y1 = (v // S for v in box)
    ref = fr[base_idx, y0:y1, x0:x1]
    for i in range(base_idx + 1, len(fr)):
        if np.abs(fr[i, y0:y1, x0:x1] - ref).mean() > thr:
            return lo + i
    return None


def main(v4, b, out):
    res = []
    for name, f, rv, rb in CUES:
        lo, hi = max(f - 6, 0), f + 30
        thr = 12.0 if name in OVER_PHOTO else 6.0
        a = onset(frames(v4, lo, hi), 0, rv, lo, thr)
        c = onset(frames(b, lo, hi), 0, rb, lo, thr)
        ok = a is not None and c is not None and abs(a - c) <= 1
        res.append(dict(indicative=name in OVER_PHOTO, cue=name, v4_cue=f, v4_onset=a, b_onset=c, delta=None if None in (a, c) else c - a, pass_=ok))
    json.dump(res, open(out, 'w'), indent=1)
    for r in res:
        tag = 'PASS' if r['pass_'] else 'FAIL'
        print(f"{tag}{'*' if r['indicative'] else ' '} {r['cue']:<16} V4 {r['v4_onset']}  B {r['b_onset']}  delta {r['delta']}")
    return res


if __name__ == '__main__':
    main(*sys.argv[1:4])
