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
MAX_OBJECT = .5         # a box over half the frame is the room, not something in a hand
HANDLING = {'reaching', 'grasping', 'holding', 'lifting', 'lowering', 'placing', 'turning', 'opening', 'closing', 'carrying', 'packing'}


def contacts(data):
    """Fingertips of a confident hand inside a detected object's box, on matching samples."""
    p = data.get('perception') or {}
    land = p.get('landmarks', {})
    if land.get('status') != 'measured_candidates':
        return []
    rows = data.get('subjects', [])
    out = []
    for s in land['samples']:
        near = [r for r in rows if abs(r['at']*1000-s['at_ms']) <= CLOCK_MS]
        if not near:
            continue
        row = min(near, key=lambda r: abs(r['at']*1000-s['at_ms']))
        for hand in s['hands']:
            if hand['confidence'] < HAND:
                continue
            tips = [hand['points'][k] for k in TIPS]
            for d in row['detections']:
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
