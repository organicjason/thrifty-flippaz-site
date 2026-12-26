"""Chapter notes from Jay's one-tap phone Shortcut (#289).

A note named yyyyMMdd_HHmmss_<TYPE>.txt in TF Intake opens a chapter at the time in
its name (when Jay tapped, Pacific), never at Drive upload time. The chapter lasts
until the next note, DONE, or six hours. Clips join by original capture time.

Chapters are private hints. They never reroute a clip, name a price or claim a
sale. Unknown clips in one chapter get their own private review, so MORNING and
HUSTLE footage stays discoverable. Everything is recomputed on every run, so late
notes and late uploads regroup on the next pass.
"""
from datetime import datetime
import re
import hashlib

from video_timeline import PT

TYPES = ('MORNING', 'HUSTLE', 'HUNT', 'STORAGE', 'SUPPLIES', 'PREP', 'LISTING', 'SOLD', 'DONE')
NOTE = re.compile(r'(\d{8})_(\d{6})_(' + '|'.join(TYPES) + r')\.txt', re.I)
MAX_NOTE_BYTES = 64_000
MAX_SECONDS = 6 * 3600        # a chapter without a following note
ITEM_GAP = 240                # adjustable item boundary inside one hunt
SETTLE = 15 * 60              # wait for late notes before hinting a clip
LOOKBACK = 14 * 86400         # PREP / LISTING / SOLD look back this far for the hunt
SUGGEST = {'HUNT': 'The_Hunt', 'STORAGE': 'Inside_The_Storage_Unit'}
FOLLOW_UP = ('PREP', 'LISTING', 'SOLD')
STOP = {'the', 'and', 'for', 'with', 'from', 'this', 'that', 'some', 'our', 'your', 'are', 'was',
        'here', 'there', 'just', 'now', 'today', 'heading', 'going', 'doing', 'cleaning', 'prepping',
        'fixing', 'listing', 'listed', 'sold', 'selling', 'got', 'bucks', 'dollars', 'money', 'hand',
        'cash', 'time', 'work', 'done', 'car', 'coffee', 'shop', 'one', 'two', 'three', 'four', 'five', 'six',
        'seven', 'eight', 'nine', 'ten', 'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty',
        'ninety', 'hundred', 'thousand'}


def note_time(name):
    """(timestamp, TYPE) from a Shortcut file name, or None. The name is the clock."""
    m = NOTE.fullmatch(name)
    if not m:
        return None
    try:
        stamp = datetime.strptime(m[1] + m[2], '%Y%m%d%H%M%S').replace(tzinfo=PT)
    except ValueError:
        return None
    return stamp.timestamp(), m[3].upper()


def words(body, kind):
    """Item words from the dictated part only. Numbers, money and filler words are dropped."""
    text = body.strip()[:500]
    head, bar, detail = text.partition('|')
    if not bar or head.strip().upper() != kind:
        detail = text
    out = []
    for w in re.findall(r'[a-z]+', detail.lower()):
        if len(w) >= 3 and w not in STOP and w.lower() != kind.lower() and w not in out:
            out.append(w)
    return out


def read_notes(entries, cat):
    """Notes present directly in TF Intake. cat(name) returns the note bytes."""
    notes = []
    for item in entries:
        parsed = note_time(item['Path'])
        if not parsed:
            continue
        if not 0 < item.get('Size', 0) <= MAX_NOTE_BYTES:
            continue  # empty or oversized: not a Shortcut note
        stamp, kind = parsed
        raw = cat(item['Path'])
        body = raw.decode('utf8', 'replace')
        notes.append(dict(t=stamp, kind=kind, id=item.get('ID') or '', words=words(body, kind),
                          note_ref=dict(id=item.get('ID') or '',sha256=hashlib.sha256(raw).hexdigest(),scope='private_grouping_hint')))
    return sorted(notes, key=lambda n: (n['t'], n['id']))


def chapters(notes):
    out = []
    for i, n in enumerate(notes):
        if n['kind'] == 'DONE':
            continue
        end = n['t'] + MAX_SECONDS
        if i + 1 < len(notes):
            end = min(end, notes[i + 1]['t'])
        out.append(dict(n, end=end))
    return out


def assign(timeline, notes, now):
    """Private hint per SHA-256: chapter type, start, hunt item, suggestion, follow-up link."""
    chs = chapters(notes)
    hunts = [c for c in chs if c['kind'] == 'HUNT' and c['words']]
    hints = {}
    for c in chs:
        inside = sorted((row['captured'], h) for h, row in timeline.items()
                        if type(row.get('captured')) in (int, float)
                        and c['t'] <= row['captured'] < c['end'] and now - row['captured'] >= SETTLE)
        link = {}
        if c['kind'] in FOLLOW_UP and c['words']:
            prior = [p for p in hunts if 0 <= c['t'] - p['t'] <= LOOKBACK]
            exact = [p for p in prior if p['words'] == c['words']]
            overlap = [p for p in prior if set(p['words']) & set(c['words'])]
            if exact:
                link = dict(hunt=exact[-1]['t'])
            elif overlap:
                link = dict(lead=overlap[-1]['t'])  # a lead for review, never a match
        item, last = 0, None
        for stamp, h in inside:
            hint = dict(chapter=c['kind'], since=c['t'], **link)
            if c.get('note_ref'): hint['note_ref']=c['note_ref']
            if c['kind'] == 'HUNT':
                if last is None or stamp - last > ITEM_GAP:
                    item += 1
                last = stamp
                hint['item'] = item
            if c['kind'] in SUGGEST:
                hint['suggest'] = SUGGEST[c['kind']]
            hints[h] = hint
    return hints


def counts(hints):
    """Public-safe summary: chapter types only."""
    out = {}
    for hint in hints.values():
        out[hint['chapter']] = out.get(hint['chapter'], 0) + 1
    return dict(sorted(out.items()))


def review_batches(timeline, hints, indexed, reviewed, phone, known, work, fetchable, limit, denied=frozenset()):
    """Unknown, undelivered, non-private videos that share a chapter (or a hunt item).

    Each entry uses the same evidence as review_groups, so the review receipt key depends
    only on the ordered clips. A chapter hint alone never causes a second render.
    """
    groups = {}
    for h, hint in hints.items():
        row = timeline.get(h, {})
        x = indexed.get(h, {})
        label = x.get('label', {})
        if (row.get('kind') != 'video' or row.get('basis') != 'com.apple.quicktime.creationdate'
                or h in reviewed or h in phone or label.get('subject') not in (None, 'unknown')
                or x.get('sale_slug') or f'{work}/delivered/{h}.json' in known or h not in fetchable
                or h in denied):
            continue
        groups.setdefault((hint['since'], hint.get('item', 0), hint['chapter']), []).append(h)
    for key in sorted(groups):
        videos = sorted(groups[key], key=lambda h: (timeline[h]['captured'], h))
        for start in range(0, len(videos) - 1, limit):
            part = videos[start:start + limit]
            if len(part) >= 2:
                yield [(h, timeline[h]['captured'],
                        dict(source='TF Intake', subject=None) if timeline[h].get('ids') else None)
                       for h in part]
