"""House motion table for the Studio renderer (issue #248, joint Claude/Codex design).

Every constant names its source: the archived Major Score V4 renderer (render.cjs, in the
Drive handoff 00-Claude-Video-Reference-Logic.txt) or the handoff's Patina/V4 cue index.
Studio delivers at 30 fps (Jay, 2026-12-25). The benchmarks were measured at 24 fps, so every
frame count from them is written as measured and scaled by K: the same time on screen, more frames.
Never carry a raw frame count to another frame rate.

The plan may only choose content, focal point and push/pull direction. Easing and timing
live here, so the AI director cannot drift them.
"""
import math

import numpy as np

FPS = 30                # the one Studio delivery clock
REF_FPS = 24            # clock of the Patina and Major Score measurements
K = FPS / REF_FPS
GRID_S = 1.25           # benchmark beat


def F(n):
    """Whole delivery frame nearest to a benchmark frame count or cue."""
    return math.floor(n * K + .5)


def to_frames(seconds):
    """Whole frames inside a duration. Rounds down, so a cut never leaves its approved window."""
    return math.floor(float(seconds) * FPS + 1e-6)


def total_frames(shots):
    return sum(s['output_frames'] if 'output_frames' in s else to_frames(s['dur']) for s in shots)


MIN_FOOTAGE_F = F(4)    # shortest authored cut
BRIDGE_F = F(6)         # picture transition
HANDLE_F = (F(3), F(30))  # shortest and longest sound lead or tail


def clamp(x):
    return min(1.0, max(0.0, x))


def ease(x):
    """render.cjs ease: 1 - (1 - x)^4 (ease-out quart)."""
    return 1 - (1 - clamp(x)) ** 4


def pop(x):
    """render.cjs pop: overshoots then settles (sticker)."""
    x = clamp(x)
    return 1 + 2.55 * (x - 1) ** 3 + 1.55 * (x - 1) ** 2


# render.cjs enter(): alpha = ease(u*1.65), offset = dy*(1-ease(u*1.3)), u in scene units.
# In a 60-frame scene one unit is 15 frames, so alpha settles in 15/1.65 = 9 frames and the
# lift in 15/1.3 = 11.5 frames.
ENTER_FADE_F = 15 / 1.65 * K   # 9.09 reference frames
ENTER_MOVE_F = 15 / 1.3 * K    # 11.5 reference frames
TEXT_LIFT = 62          # render.cjs enter() default dy
ROW_LIFT = 35           # stack rows: enter(..., 35)
JOKE_LIFT = 22          # stack joke: enter(..., 22)
JOKE_DELAY_F = 0.19 * 15 * K  # enter((elapsed-.19)*2): 2.85 frames after its row (cue F123 = first whole frame)
ROW_STEP_F = 30 * K     # rows every 30 frames (beat 0,2,4,6 at 15 frames per beat)
STRIKE_DELAY_F = 1 * K  # strikes start F151/181: next row + 1
STRIKE_GROW_F = 7 * K   # ease((beat-start)*2.2) settles in 15/2.2 = 6.8 frames
STRIKE_PX = 7           # 7 px gold line

# Camera per piece: (zoom_start, zoom_end, focal_x, focal_y). Linear over the shot, as in
# render.cjs photo(..., 1 + k*u). Sources: V4 scene table and Patina cue index.
CAMERA = {
    'title_card': (1.000, 1.040, 0.50, 0.50),   # Patina rack strips settle; gentle push
    'hook':       (1.000, 1.071, 0.50, 0.42),   # Patina "$29 question" push ~7.1%
    'tag':        (1.120, 1.032, 0.50, 0.48),   # V4 lining: 1.120 -> 1.032 at .50/.48
    'callout':    (1.000, 1.042, 0.50, 0.48),   # Patina inspection pushes ~4.2%
    'reveal':     (1.000, 1.071, 0.50, 0.48),   # Patina "Sold for $80" push ~7.1%
    'gag_card':   (1.160, 1.000, 0.50, 0.50),   # Patina parking lot: fast ~14% pullback
    'chat':       (1.000, 1.040, 0.50, 0.40),   # Patina meetup: moving upper panel
    'ladder':     (1.025, 1.097, 0.50, 0.21),   # V4 stack header: 1.025 -> 1.097 at .50/.21
    'stat':       (1.030, 1.130, 0.50, 0.38),   # V4 comparison: 1.030 -> 1.130 at .50/.38
    'sticker':    (1.200, 1.016, 0.50, 0.42),   # V4 back to Goodwill: 1.200 -> 1.016
    'signoff':    (1.045, 1.081, 0.50, 0.56),   # V4 end card: 1.045 + .009u
}
# Patina's parking-lot pullback is faster than the detail pushes: it completes in 25 frames
# (F425 -> F450), then holds.
FAST_PULL_F = {'gag_card': 25 * K}

PRESCALE = 1.25         # decode sources at 1.25x cover size so the push never upsamples


def camera_params(shot):
    """Defaults from the table; the plan may override focal point and flip push/pull only."""
    z0, z1, fx, fy = CAMERA.get(shot['piece'], (1.0, 1.04, 0.5, 0.45))
    if shot.get('focal'):
        fx, fy = float(shot['focal'][0]), float(shot['focal'][1])
    if shot.get('camera') == 'static':
        return 1.0, 1.0, fx, fy
    if shot.get('camera') == 'pull' and z1 > z0 or shot.get('camera') == 'push' and z1 < z0:
        z0, z1 = z1, z0
    return z0, z1, fx, fy


def zoom_at(shot, f, n):
    z0, z1, _, _ = camera_params(shot)
    span = FAST_PULL_F.get(shot['piece'], n)
    return z0 + (z1 - z0) * clamp(f / max(span - 1, 1))


def photo(src, w, h, z, fx, fy):
    """render.cjs photo(): cover-fit w x h, times zoom z, crop placed at the focal point.
    src is an RGB array (8 or 16 bit) already at PRESCALE x cover size of (w, h)."""
    import cv2  # B only; the A path never needs OpenCV
    ih, iw = src.shape[:2]
    scale = max(w / iw, h / ih) * z
    sw, sh = w / scale, h / scale
    sx, sy = (iw - sw) * fx, (ih - sh) * fy
    m = np.float32([[scale, 0, -sx * scale], [0, scale, -sy * scale]])
    return cv2.warpAffine(src, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)


def prescale(rgb, w, h):
    """Resize once to PRESCALE x the cover size of (w, h)."""
    import cv2
    ih, iw = rgb.shape[:2]
    s = max(w / iw, h / ih) * PRESCALE
    return cv2.resize(rgb, (max(1, round(iw * s)), max(1, round(ih * s))), interpolation=cv2.INTER_AREA)


# Stack entrances are faster than the default: rows enter(elapsed*1.6, .., 35) and jokes
# enter((elapsed-.19)*2, .., 22), with elapsed in beats of 15 frames (120-frame stack scene).
ROW_FADE_F, ROW_MOVE_F = 15 / (1.6 * 1.65) * K, 15 / (1.6 * 1.3) * K     # 5.68 / 7.21 frames
JOKE_FADE_F, JOKE_MOVE_F = 15 / (2 * 1.65) * K, 15 / (2 * 1.3) * K       # 4.55 / 5.77 frames

# Ladder layout (V4 stack, settled positions measured on the archived master at F151/F230, #248):
# first strike top y=889, buyer-counter band top y=1374, rows 202 px apart.
LADDER_STRIP = 705        # V4 stack header: photo strip 705 px (other cards keep 730)
LADDER_ROW0_Y = 791        # row label top; price at +42, strike at +98 -> 889
LADDER_ROW_STEP = 202
LADDER_BAND_TOP = 23       # gold band starts 23 px above its row -> 791 + 3*202 - 23 = 1374


def ladder_min_frames(n_rows):
    """Frames a ladder shot needs so its last row and joke settle fully on screen."""
    if n_rows <= 0:
        return 1
    settle = max(ROW_MOVE_F, JOKE_DELAY_F + JOKE_MOVE_F)
    return int((n_rows - 1) * ROW_STEP_F + settle) + 2


def entrance(f, start_f, lift, fade_f=None, move_f=None):
    """(alpha 0..1, y offset px) for a layer that enters at start_f."""
    fade_f, move_f = fade_f or ENTER_FADE_F, move_f or ENTER_MOVE_F
    t = f - start_f
    if start_f <= 0 and not lift:
        return 1.0, 0.0        # static layer: on screen from the first frame
    if t < 0:
        return 0.0, lift
    return ease(t / fade_f), lift * (1 - ease(t / move_f))


# ---- Proof_Cut piece timings (V4 render.cjs, frames from each shot's own start; #248) ----
# hook: line b enter(u-.75) in a 60-frame scene -> 0.75*15 = 11.25 -> first visible F12
HOOK_LINE2_F = 11.25 * K
# price/reveal: line b enter(u-.35) -> 0.35*15 = 5.25 -> visible F6 (V4 F246 = 240 + 6)
REVEAL_LINE2_F = 5.25 * K
# math/stat (90 frames, beat = u*1.5 -> 15 frames per beat): row 2 enter((beat-2)*1.6) -> 30 frames;
# bar 1 ease(beat*.72) settles in 15/.72 = 20.8 frames; bar 2 ease((beat-2)*.62) in 15/.62 = 24.2
STAT_ROW_STEP_F = 30 * K
STAT_BAR_GROW_F = (15 / 0.72 * K, 15 / 0.62 * K)
# joke/sticker (90 frames, 22.5 frames per unit): gold line enter(u-.28) -> 6.3; last lines
# enter(u-.75) -> 16.9; sticker when u > 2 -> 45, scale pop((u-2)*3.7) settles in 22.5/3.7 = 6.1
STICKER_LINE2_F = 6.3 * K
STICKER_LINE3_F = 16.875 * K
STICKER_TAG_F = 45 * K
STICKER_POP_F = 22.5 / 3.7 * K


def entrance_at(f, start_f, lift):
    """entrance() with fractional starts (V4 offsets are not whole frames)."""
    return entrance(f, start_f, lift)
