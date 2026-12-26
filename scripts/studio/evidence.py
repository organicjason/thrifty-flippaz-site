"""Add up what the instruments already measured. No model, no new measurement.

One signal is a coincidence. A hand on an object that stays there across samples
AND moves with it, or agrees on mask and depth, is a moment worth showing the
Director. The result is still a candidate with its proof attached, never a fact
about identity, ownership or a purchase. Disagreements become questions.
"""
import math
import re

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


# ---- Events: what several different kinds of evidence say about the same stretch of time. ----
# A hand on an object is one kind of event, not the only one. Words, the owner's note, the camera, the light,
# text, detected things, a saved label and the clock are separate families. Two families agreeing in time make an
# event. One alone is a lead: kept, visible, and never enough to drive a treatment by itself.
# These words sort what is said into subjects. They are not facts, copy or a limit on the story.
SUBJECTS = dict(
    turn=r"supposed to|but (?:then|i|here|first|look)|problem|unknown|instead|turns? out|except|where this is headed|plot twist",
    item=r"vintage|sweatshirt|hoodie|jacket|coat|shirt|tee|denim|jeans|sweater|leather|boots?|hat|tag|zipper|made in|single stitch|find|score",
    place=r"goodwill|storage unit|dollar tree|thrift|store|shop|rack|parking lot|coffee|salvation army|value village|estate sale|home depot",
    work=r"\bwork(?:ing)?\b|get(?:ting)? (?:it|her|this|stuff) done|round (?:two|2|three)|listing|photos?|pack(?:ing)?|unload|sort(?:ing)?|organiz",
    going=r"(?:gonna|going to|let'?s) (?:go|check|look|head)|heading|headed|on (?:my|the) way|here we go")
SUSTAINED_LIGHT = 25      # a lasting change of average brightness, out of 255
SAME_MOMENT = 180         # seconds between two originals that belong to one stretch of the day
WAIT = 1000


def subjects(text):
    text = str(text or '').casefold().replace('\u2019', "'")
    return {k for k, pattern in SUBJECTS.items() if re.search(r'(?<![a-z])(?:'+pattern+r')', text)}


def light_changes(tech):
    """Where brightness moves to a new level and stays, not a flicker as something passes the lens."""
    v = [r[0] for r in tech.get('light') or []]
    out = []
    for i in range(2, len(v)-1):
        a, b = v[i-2:i], v[i:i+2]
        if max(a)-min(a) <= 30 and max(b)-min(b) <= 30 and abs(sum(b)-sum(a))/2 >= SUSTAINED_LIGHT:
            if out and i*500-out[-1][1] <= WAIT:
                out[-1][1] = (i+1)*500
            else:
                out.append([max(0, (i-1)*500), (i+1)*500])
    return out


def two_views(tech):
    """Hold, move, hold: the camera shows one thing and then another."""
    rows = [dict(r) for r in tech.get('camera_motion') or []]
    out = []
    long = lambda r: r['end_ms']-r['start_ms']
    i = 0
    while i < len(rows):
        if rows[i]['state'] not in ('moving', 'not_measured'):
            i += 1; continue
        j = i
        while j < len(rows) and rows[j]['state'] in ('moving', 'not_measured'):
            j += 1
        move = dict(start_ms=rows[i]['start_ms'], end_ms=rows[j-1]['end_ms'])
        def hold(side):
            total = 0
            for r in side:
                if r['state'] not in ('steady', 'drifting'): break
                total += long(r)
            return total
        if (any(r['state'] == 'moving' for r in rows[i:j]) and long(move) <= 2500
                and hold(reversed(rows[:i])) >= WAIT and hold(rows[j:]) >= WAIT):
            out.append([move['start_ms'], move['end_ms']])
        i = j
    return out


def repeats(tech, minimum=4):
    """A thing one detector keeps seeing. Names stay candidates."""
    rows = (tech.get('object_candidates') or {}).get('samples') or []
    found = {}
    for r in rows:
        for label in {d['label'] for d in r['detections'] if d['label'] != 'person' and d['confidence'] >= OBJECT}:
            found.setdefault(label, []).append(round(r['at']*1000))
    return {k: [min(v), max(v)+500] for k, v in found.items() if len(v) >= minimum}


def shared_words(a, b):
    words = lambda t: {w for w in re.findall(r'[a-z]{4,}', str(t or '').casefold())
                       if w not in {'that', 'this', 'with', 'have', 'been', 'from', 'your', 'some', 'gonna', 'going', 'just', 'look', 'looking', 'more', 'what', 'where', 'there', 'here', 'then', 'know', 'think', 'clip', 'clips'}}
    return words(a) & words(b)


def quoted(note):
    """The part of the owner's note that is about one clip: his own quoted words, or the whole note."""
    parts = re.findall(r'"([^"]{12,})"', str(note or ''))
    return ' '.join(parts) or str(note or '')


def cut_to(windows, a, b):
    """Only footage the source allows. The longest allowed piece of the interval."""
    if not windows:
        return a, b
    pieces = [(max(a, w['start']*1000), min(b, w['end']*1000)) for w in windows]
    a, b = max(pieces, key=lambda p: p[1]-p[0])
    return (a, b) if b > a else (None, None)


def events(src, note='', before=None, after=None):
    """Every event and lead in one source, each with its time and the evidence behind it.

    before/after: neighboring sources as dicts(gap_s, speech_subjects) when they belong to the same stretch of the day.
    """
    if src.get('kind') != 'video' or (src.get('policy') or {}).get('subject') == 'screen':
        return []
    tech = src.get('technical_analysis') or {}
    policy = src.get('policy') or {}
    length = src.get('seconds', 0)*1000
    out = []
    def add(kind, a, b, signals, **more):
        a, b = cut_to(policy.get('windows'), max(0, a), min(length, b))
        if a is None or b-a < 250:
            return
        families = sorted({s.split(':')[0] for s in signals})
        out.append(dict(kind=kind, start_ms=round(a), end_ms=round(b), signals=sorted(signals), families=families,
                        status='event' if len(families) >= 2 else 'lead', **more))
    camera_rows = tech.get('camera_motion') or []
    share = lambda a, b, *names: sum(max(0, min(b, r['end_ms'])-max(a, r['start_ms'])) for r in camera_rows if r['state'] in names)/max(1, b-a)
    pans, lights, things = two_views(tech), light_changes(tech), repeats(tech)
    over = lambda ranges, a, b: any(x < b and y > a for x, y in ranges)
    label = policy.get('subject') if policy.get('subject') not in (None, 'unknown') else None
    labelled = [(w['start']*1000, w['end']*1000) for w in policy.get('windows') or [] if w.get('access') != 'measured']
    names = [h for h in (src.get('entity_ocr_context') or {}).get('verified_ocr_hints') or [] if h.get('match') == 'verified_text']
    about = quoted(note)
    for c in src.get('unattributed_speech_context') or []:
        text, a, b = c.get('text', ''), c['start_ms'], c['end_ms']
        found = subjects(text)
        if len(text.split()) < 4 or not found:
            continue
        kind = next(k for k in ('turn', 'item', 'work', 'place', 'going') if k in found)
        signals = ['words:'+k for k in sorted(found)]
        if len(shared_words(text, about)) >= 2:
            signals.append('note:same_words')
        if 'turn' in found and over(pans, a, b):
            signals.append('camera:one_view_then_another')
        elif share(a, b, 'steady', 'drifting') >= .6:
            signals.append('camera:holds_while_he_talks')
        if label and ('place' in found or 'going' in found or label == 'work'):
            signals.append('label:'+label)
        if 'work' in found and things:
            signals.append('picture:things_stay_in_view')
        if 'item' in found and any(m['start_ms'] < b and m['end_ms'] > a for m in (tech.get('evidence_moments') or [])+(tech.get('object_views') or [])):
            signals.append('picture:object_in_view')
        if any(a <= h['at_ms'] < b for h in names):
            signals.append('text:verified_name')
        if after and 'going' in found and after['gap_s'] <= SAME_MOMENT:
            signals.append('time:next_clip_follows')
        add(kind, a, b, signals, said=text, subjects=sorted(found), word_status='recognized_words_not_verified')
    for a, b in lights:
        signals = ['light:new_level_that_stays']
        if share(a-500, b+500, 'moving') >= .5:
            signals.append('camera:traveling')
        if label in ('entry', 'approach', 'storefront'):
            signals.append('label:'+label)
        if before and before['gap_s'] <= SAME_MOMENT and before.get('going'):
            signals.append('time:previous_clip_leads_here')
        add('passage', a-750, b+750, signals)
    for a, b in pans:
        if not any(e['kind'] == 'turn' and e['start_ms'] < b and e['end_ms'] > a for e in out):
            add('two_views', a-WAIT, b+WAIT, ['camera:one_view_then_another'])
    if label in ('storefront', 'entry', 'coffee', 'road', 'rack', 'storage'):
        a, b = labelled[0] if labelled else (0, length)
        signals = ['label:'+label]
        if share(a, b, 'steady', 'drifting') >= .5: signals.append('camera:holds')
        if things: signals.append('picture:things_stay_in_view')
        add('place', a, b, signals, place=label)
    for h in names:
        a = h['at_ms']
        signals = ['text:verified_name']
        if share(a-500, a+WAIT, 'steady', 'drifting') >= .5: signals.append('camera:holds')
        if label: signals.append('label:'+label)
        add('named_place' if h.get('kind') == 'store' else 'named_item', a-500, a+1500, signals, name=h['canonical'])
    for r in tech.get('readable_prices') or []:
        a = r['at']*1000
        add('price', a-500, a+1500, ['text:readable_price']+(['camera:holds'] if share(a-500, a+WAIT, 'steady', 'drifting') >= .5 else []))
    for m in tech.get('evidence_moments') or []:
        add('handling', m['start_ms'], m['end_ms'], ['picture:'+m['object_candidate'], 'hand:'+m['hand_side']], object_candidate=m['object_candidate'])
    return sorted(out, key=lambda e: (e['start_ms'], e['end_ms'], e['kind']))


def correlate(sources, note=''):
    """Read every source together, so words in one clip can explain the next. Saved on each source for every module."""
    def clock(s):
        capture = s.get('indexed_context', {}).get('capture_context')
        return capture['captured'] if capture else (s.get('capture_clock') or {}).get('captured')
    said = lambda s: set().union(set(), *(subjects(c.get('text')) for c in s.get('unattributed_speech_context') or []))
    ordered = sorted((s for s in sources if clock(s) is not None), key=clock)
    links = {}
    for a, b in zip(ordered, ordered[1:]):
        gap = max(0, clock(b)-clock(a)-a.get('seconds', 0))
        links.setdefault(a['src'], {})['after'] = dict(gap_s=gap, source=b['src'])
        links.setdefault(b['src'], {})['before'] = dict(gap_s=gap, source=a['src'], going=bool(said(a) & {'going', 'turn'}))
    # A note about one clip belongs to the clip whose words match it best, never to every clip that shares a word.
    match = {s['src']: max((len(shared_words(c.get('text'), quoted(note))) for c in s.get('unattributed_speech_context') or []), default=0) for s in sources}
    best = max(match.values(), default=0)
    owner = [k for k, v in match.items() if v == best and v >= 2]
    for s in sources:
        near_ = links.get(s['src'], {})
        s['evidence_events'] = events(s, note if owner == [s['src']] else '', near_.get('before'), near_.get('after'))
        joined = {k: v['source'] for k, v in near_.items() if v['gap_s'] <= SAME_MOMENT}
        if joined: s['same_moment_as'] = joined
    return sources


def happening(src, start, end, kinds=None, leads=False):
    """Correlated events overlapping one cut, strongest first. Every module asks this same question."""
    rows = [e for e in src.get('evidence_events') or [] if e['start_ms'] < end*1000 and e['end_ms'] > start*1000
            and (kinds is None or e['kind'] in kinds) and (leads or e['status'] == 'event')]
    return sorted(rows, key=lambda e: (-len(e['families']), e['start_ms'], e['kind']))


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
    for e in happening(src, start, end):
        role = {'item': 'inspection', 'named_item': 'inspection', 'place': 'place_context', 'named_place': 'place_context',
                'passage': 'place_context'}.get(e['kind'])
        if role and role not in {r for r, _ in out}:
            out.append((role, 'correlated_event'))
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
    """How much of a cut shows something measured: an event, a handled object, a whole object, readable text."""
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
    seen = [e for e in src.get('evidence_events') or [] if e['status'] == 'event']
    return round(cover(saved(src))+.75*cover(seen)+.5*cover(t.get('object_views') or [])+.25*text-.25*cover(still), 1)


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
