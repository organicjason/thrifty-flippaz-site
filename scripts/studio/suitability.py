"""What a stretch of footage is good for. Never whether it may be used.

Privacy decides eligibility (source_access.py). Everything here is advice for one
purpose at a time: a blur is wrong for reading a tag and fine for a transition.
A property nobody measured is reported as not measured.
"""
import math

FLAT = 1.0                                  # variance of Laplacian: black or featureless
SOFT = .5                                   # against the clip's own median
READABLE = 80.                              # a clip that is blurry throughout has no sharp moment to compare with
DARK, BLOWN = 60., .3                       # Jay's night clips read 45 to 57, daylight 80 and up; share burned out is untuned
DETAIL = {'tag', 'callout', 'reveal'}       # the viewer must be able to read the object
SHOWS = DETAIL | {'footage', 'hook', 'title_card'}


def clarity(series, start, end):
    if not series:
        return 'not_measured'
    middle = sorted(series)[len(series)//2]
    window = series[int(start*2):max(int(start*2)+1, math.ceil(end*2-1e-6))]
    if not window:
        return 'not_measured'
    if sum(v < FLAT for v in window)*2 >= len(window):
        return 'flat'
    return 'soft' if sum(window)/len(window) < max(SOFT*middle, READABLE) else 'clear'


def exposure(light, start, end):
    window = (light or [])[int(start*2):max(int(start*2)+1, math.ceil(end*2-1e-6))]
    if not window:
        return 'not_measured'
    if sum(b >= BLOWN for _, b in window)*2 >= len(window):
        return 'burned_out'
    return 'dark' if sum(m for m, _ in window)/len(window) < DARK else 'readable'


def pieces(state, allowed, light='not_measured'):
    """Keep only the graphics this view can support. A dark street still works as footage, not as a tag close-up."""
    unfit = SHOWS if state == 'flat' else DETAIL if state == 'soft' or light in ('dark', 'burned_out') else set()
    return [p for p in allowed if p not in unfit]


def spans(series, seconds, state):
    """Half-second runs in one state, so a module can plan around them."""
    out = []
    for i in range(len(series or [])):
        a, b = i/2, min(seconds, (i+1)/2)
        if clarity(series, a, b) == state:
            if out and out[-1][1] == a:
                out[-1][1] = b
            else:
                out.append([a, b])
    return out


def profile(data, start, end, *, speech):
    """One shot, judged separately for each kind of work."""
    state = clarity(data.get('sharp', {}).get('series'), start, end)
    idle = sum(max(0, min(b, end)-max(a, start)) for a, b in data.get('dead') or [])
    return dict(clarity=state,
                identification={'clear': 'suitable', 'not_measured': 'not_measured'}.get(state, 'unsuitable'),
                motion_or_transition='unsuitable' if state == 'flat' else 'not_measured' if state == 'not_measured' else 'suitable',
                activity='still_and_silent' if idle >= (end-start)*.8 else 'motion_or_sound',
                room_tone='no_audio' if not data.get('has_audio') else 'speech_or_uncertain_sound' if speech else 'suitable',
                exposure=exposure(data.get('sharp', {}).get('light'), start, end))
