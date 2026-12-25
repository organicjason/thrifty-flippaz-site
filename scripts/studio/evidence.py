"""Add up what the instruments already measured. No model, no new measurement.

One signal is a coincidence. A hand on an object that stays there across samples
AND moves with it, or agrees on mask and depth, is a moment worth showing the
Director. The result is still a candidate with its proof attached, never a fact
about identity, ownership or a purchase. Disagreements become questions.
"""
import math

HAND, OBJECT = .65, .50
TIPS = (4, 8, 12, 16, 20)
CLOCK_MS = 70           # landmark frames are 15 fps, detector samples are every half second
GAP_MS = 600
EDGE = .02
STEADY, MOVING = .08, .25   # frame widths per second; not yet tuned on real footage
MAX_OBJECT = .5         # a box over half the frame is the room, not something in a hand
HANDLING = {'reaching', 'grasping', 'holding', 'lifting', 'lowering', 'placing', 'turning', 'opening', 'closing', 'carrying', 'packing'}


def detections(data):
    """Both existing detectors on one clock: (ms, boxes)."""
    rows = [(r['at']*1000, r['detections']) for r in data.get('subjects', [])]
    # The general detector has no word for a jacket or a price tag. The resale vocabulary does, when provisioned.
    samples = (data.get('perception') or {}).get('world', {}).get('samples', [])
    world = [(r['at_ms'], [dict(label=c['label'], confidence=c['confidence'], x=(c['box'][0]+c['box'][2])/2, y=(c['box'][1]+c['box'][3])/2,
                                w=c['box'][2]-c['box'][0], h=c['box'][3]-c['box'][1]) for c in r['candidates']]) for r in samples]
    return rows, world


def visible(rows, world, ms):
    """Objects at one instant. Two of the same thing in view means which one matters is not known."""
    seen = {}
    for source in (rows, world):
        near = min(source, key=lambda r: abs(r[0]-ms), default=None)
        if near and abs(near[0]-ms) <= CLOCK_MS:
            for d in near[1]:
                seen.setdefault(d['label'], []).append(d)
    return [d for same in seen.values() if len(same) == 1 for d in same]


def object_views(data, limit=24):
    """Stretches where one object is wholly inside the frame, not cut off by its edge."""
    rows, world = detections(data)
    runs_, active = [], {}
    for ms in sorted({m for m, _ in rows}):
        now = {}
        for d in visible(rows, world, ms):
            whole = (min(d['x']-d['w']/2, d['y']-d['h']/2) >= EDGE and max(d['x']+d['w']/2, d['y']+d['h']/2) <= 1-EDGE)
            if d['label'] == 'person' or d['confidence'] < OBJECT or not whole or not .01 <= d['w']*d['h'] <= MAX_OBJECT:
                continue
            run = active.get(d['label'])
            if run and ms-run['end_ms'] <= GAP_MS and scene(data, ms) == scene(data, run['end_ms']):
                run['end_ms'] = round(ms)
            else:
                run = dict(object_candidate=d['label'], start_ms=round(ms), end_ms=round(ms), status='whole_box_in_frame_not_identity')
                runs_.append(run)
            now[d['label']] = run
        active = now
    keep = sorted((r for r in runs_ if r['end_ms'] > r['start_ms']), key=lambda r: r['start_ms']-r['end_ms'])[:limit]
    return sorted(keep, key=lambda r: (r['start_ms'], r['object_candidate']))


def camera_states(data, limit=48):
    """Runs of the measured camera: steady, drifting, moving or not_measured."""
    out = []
    for i, v in enumerate(data.get('camera_speed') or []):
        state = 'not_measured' if v is None else 'steady' if v <= STEADY else 'moving' if v >= MOVING else 'drifting'
        a, b = i*500, min(round(data['seconds']*1000), (i+1)*500)
        if out and out[-1]['state'] == state:
            out[-1]['end_ms'] = b
        else:
            out.append(dict(state=state, start_ms=a, end_ms=b))
    return out[:limit]


def contacts(data):
    """Fingertips of a confident hand inside a detected object's box, on matching samples."""
    p = data.get('perception') or {}
    land = p.get('landmarks', {})
    if land.get('status') != 'measured_candidates':
        return []
    rows, world = detections(data)
    out = []
    for s in land['samples']:
        seen = visible(rows, world, s['at_ms'])
        for hand in s['hands']:
            if hand['confidence'] < HAND:
                continue
            tips = [hand['points'][k] for k in TIPS]
            for d in seen:
                if d['label'] == 'person' or d['confidence'] < OBJECT or d['w']*d['h'] > MAX_OBJECT:
                    continue
                inside = sum(abs(x-d['x']) <= d['w']/2 and abs(y-d['y']) <= d['h']/2 for x, y in tips)
                if inside >= 2:
                    out.append(dict(at_ms=s['at_ms'], side=hand['side'], label=d['label'], tips=inside,
                                    object=(d['x'], d['y']), size=(d['w'], d['h']), wrist=tuple(hand['points'][0])))
    return out


def scene(data, ms):
    return next((i for i, (a, b) in enumerate(data.get('scenes', [])) if a*1000 <= ms < b*1000), None)


def runs(data):
    """The same hand and object kept together over neighboring samples in one scene."""
    active, done = [], []
    for c in sorted(contacts(data), key=lambda c: (c['at_ms'], -c['tips'])):
        match = None
        for r in active:
            last = r[-1]
            if (0 < c['at_ms']-last['at_ms'] <= GAP_MS and c['side'] == last['side'] and c['label'] == last['label']
                    and scene(data, c['at_ms']) == scene(data, last['at_ms'])
                    and all(.6 <= c['size'][k]/last['size'][k] <= 1.67 for k in (0, 1))
                    and math.dist(c['object'], last['object']) <= .3):
                match = r
                break
        if match:
            match.append(c)
        elif not any(r[-1]['at_ms'] == c['at_ms'] and r[-1]['side'] == c['side'] and r[-1]['label'] == c['label'] for r in active):
            active.append([c])
        done += [r for r in active if c['at_ms']-r[-1]['at_ms'] > GAP_MS]
        active = [r for r in active if c['at_ms']-r[-1]['at_ms'] <= GAP_MS]
    return [r for r in done+active if len(r) >= 2]


def dense(data):
    """The existing mask, point track and relative depth agreement for one short window."""
    d = (data.get('perception') or {}).get('dense', {})
    if d.get('status') != 'measured_candidates':
        return []
    from perception import events
    return events(d['samples'], d['target'])


def combine(data):
    found, single = [], []
    close = dense(data)
    used = set()
    for r in runs(data):
        a, b = r[0], r[-1]
        signals = ['fingertips_in_object_box']
        # Compare every step, so out-and-back movement still counts.
        steps = [([q['object'][k]-p['object'][k] for k in (0, 1)], [q['wrist'][k]-p['wrist'][k] for k in (0, 1)]) for p, q in zip(r, r[1:])]
        moved = [(o, w) for o, w in steps if math.hypot(*o) >= .03]
        if moved and all(math.dist(o, w) <= .05 for o, w in moved):
            signals.append('hand_and_object_move_together')
        for i, e in enumerate(close):
            if (e['object_candidate'] == a['label'] and e['hand_side'] == a['side']
                    and e['start_ms'] <= b['at_ms'] and e['end_ms'] >= a['at_ms']):
                signals += [s for s in e['signals'] if s not in signals]
                used.add(i)
        row = dict(kind='handling_candidate', object_candidate=a['label'], hand_side=a['side'], start_ms=a['at_ms'],
                   end_ms=b['at_ms'], sample_count=len(r), signals=signals, status='combined_measurements_not_verified_action')
        (found if len(signals) >= 2 else single).append(row)
    for i, e in enumerate(close):
        if i not in used:
            found.append(dict(kind='handling_candidate', object_candidate=e['object_candidate'], hand_side=e['hand_side'],
                              start_ms=e['start_ms'], end_ms=e['end_ms'], sample_count=e['sample_count'],
                              signals=list(e['signals']), status='combined_measurements_not_verified_action'))
    order = lambda m: (m['start_ms'], m['end_ms'], m['object_candidate'], m['hand_side'])
    return sorted(found, key=order), sorted(single, key=order)


def moments(data, limit=24):
    return combine(data)[0][:limit]


def questions(data, row, possible=(), limit=12):
    """Only what the instruments cannot settle. Recorded for a narrow later look; nothing is asked here."""
    found, single = combine(data)
    out = []
    def ask(reason, a, b, text):
        out.append(dict(reason=reason, window_ms=[a, b], ask=text))
    windows = row.get('windows') or []
    for m in found:
        covered = any(w['start']*1000 < m['end_ms'] and w['end']*1000 > m['start_ms'] for w in windows)
        if row.get('subject', 'unknown') == 'unknown' or (windows and not covered):
            ask('instruments_see_handling_label_does_not', m['start_ms'], m['end_ms'], 'What is in the hand?')
    for m in single:
        ask('one_signal_only', m['start_ms'], m['end_ms'], 'Is the hand touching the object?')
    land = (data.get('perception') or {}).get('landmarks', {})
    if land.get('status') == 'measured_candidates':
        for w in windows:
            v = w.get('visual_candidate') or {}
            samples = [s for s in land['samples'] if w['start']*1000 <= s['at_ms'] < w['end']*1000]
            if v.get('action') in HANDLING and samples and not any(s['hands'] for s in samples):
                ask('label_says_handling_no_hand_measured', round(w['start']*1000), round(w['end']*1000), 'Is a hand visible here?')
    for c in possible:
        ask('possible_phone_number', c*1000, (c+1)*1000, 'Is this a phone number or a product number?')
    return sorted(out, key=lambda q: (q['window_ms'], q['reason']))[:limit]


# Direct lookups on a Director source row or a sealed shot, for any module.

def saved(src):
    return (src.get('technical_analysis') or {}).get('evidence_moments') or []


def near(src, start, end):
    return [m for m in saved(src) if m['start_ms'] < end*1000 and m['end_ms'] > start*1000]


def held_label(src, start, end):
    """The one object the instruments place in a hand for this whole interval, else None."""
    labels = {m['object_candidate'] for m in saved(src)
              if m['start_ms'] <= start*1000+CLOCK_MS and m['end_ms'] >= end*1000-CLOCK_MS}
    return labels.pop() if len(labels) == 1 else None


def price(src, start, end):
    """Where a printed price is legible, one at a time. A rack of tags names none of them."""
    rows = [r for r in (src.get('technical_analysis') or {}).get('readable_prices') or [] if start <= r['at'] < end]
    return [r for r in rows if sum(o['at'] == r['at'] for o in rows) == 1]


def roles(src, ref, start, end):
    """Capability groups the measurements support when no label names the action. Ambiguity supports none."""
    out = []
    if near(src, start, end):
        out.append(('inspection', 'measured_handling'))
    if price(src, start, end):
        out.append(('inspection', 'readable_price'))
    if (src.get('policy') or {}).get('subject') == 'unknown' or (src.get('policy') or {}).get('access') == 'measured':
        kinds = {h['kind'] for h in ref.get('native_ocr_hints', []) if h.get('match') == 'verified_text'}
        if len(kinds) == 1:
            out.append(({'brand': 'inspection', 'store': 'place_context'}[kinds.pop()], 'verified_text'))
    return out


def camera(src, start, end):
    """What the source camera does inside one shot."""
    states = [(max(start*1000, r['start_ms']), min(end*1000, r['end_ms']), r['state'])
              for r in (src.get('technical_analysis') or {}).get('camera_motion') or [] if r['start_ms'] < end*1000 and r['end_ms'] > start*1000]
    time = lambda *names: sum(b-a for a, b, s in states if s in names)
    length = (end-start)*1000
    if time('steady', 'drifting', 'moving') < length*.7:
        return 'not_measured'
    if states[-1][2] == 'steady' and time('moving') and states[-1][1]-states[-1][0] >= length*.25:
        return 'settles'
    if time('moving') >= length*.5 or states[-1][2] == 'moving':
        return 'moving'
    return 'steady' if time('steady') >= length*.7 else 'drifting'


def interest(src, start, end):
    """How much of a cut shows something measured: a handled object, a whole object, readable text."""
    t = src.get('technical_analysis') or {}
    def cover(rows):
        at, total = start*1000, 0
        for r in sorted(rows, key=lambda r: r['start_ms']):
            a, b = max(at, r['start_ms']), min(end*1000, r['end_ms'])
            if b > a:
                total, at = total+b-a, b
        return total/((end-start)*1000)
    text = any(start <= t_ < end for t_ in t.get('ocr_candidate_seconds') or [])
    still = [dict(start_ms=a*1000, end_ms=b*1000) for a, b in t.get('inactive_ranges') or []]
    return round(cover(saved(src))+.5*cover(t.get('object_views') or [])+.25*text-.25*cover(still), 1)


# Where render.py puts words on each piece, as shares of the frame: (top edge, bottom edge) low and high.
TEXT_BANDS = dict(hook=((.55, .76), (.20, .40)), callout=((.74, .81), (.18, .25)))


def clear_side(data, held, start, end, piece):
    """Move words off the hands and the object when the usual place covers them and the other one does not."""
    if piece not in TEXT_BANDS:
        return None
    covered = [0, 0]
    shown = 0
    marks = {round(s['at_ms']/500): [p for h in s['hands'] if h['confidence'] >= HAND for p in h['points']]
             for s in (data.get('perception') or {}).get('landmarks', {}).get('samples', [])}
    for i, row in enumerate(data.get('subjects', [])):
        if not start <= row['at'] < end:
            continue
        shown += 1
        boxes = [d for d in row['detections'] if d['label'] == held]
        for side, (a, b) in enumerate(TEXT_BANDS[piece]):
            box = max((max(0, min(b, d['y']+d['h']/2)-max(a, d['y']-d['h']/2))/(b-a) for d in boxes), default=0)
            hand = any(a <= p[1] <= b for p in marks.get(i, []))
            covered[side] += max(box, .5 if hand else 0)
    if not shown or covered[0]/shown < .3 or covered[1] > covered[0]*.5:
        return None
    return 'top'
