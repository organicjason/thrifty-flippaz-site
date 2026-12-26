"""The content calendar: which bucket goes in which slot, what fills it, and which slot is made next.

    python3 scripts/editorial/content_calendar.py                      # what is next, and rewrite docs/CONTENT_CALENDAR.md
    python3 scripts/editorial/content_calendar.py place 3 "The Storage Unit Build"   # approved: mark it in

Jay, 2026-12-25: we make content to fill a schedule. Story episodes go in order. Filler (evergreen pieces) only
covers a story slot that cannot be made in time. This file plans; it never posts. Posting stays with the approval page.
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
BOOK, PAGE = ROOT/'config'/'content_calendar.json', ROOT/'docs'/'CONTENT_CALENDAR.md'


def finished():
    return {v['title'] for v in json.loads((ROOT/'config'/'finished_videos.json').read_text())['videos']}


def next_slot(book, ready=None):
    """The earliest open story slot. `ready` is the set of titles whose words and footage are in hand."""
    done, skipped = finished(), []
    for slot in sorted(book['story'], key=lambda s: s['slot']):
        if slot['title'] in done or slot.get('covered_by'):
            continue
        if ready is None or slot['title'] in ready:
            return slot, skipped
        skipped.append(slot)
    return None, skipped


def filler_for(book):
    """Only called when no story slot can be made. There is no rule for anything wider."""
    used = {s.get('covered_by') for s in book['story']}
    return next((f for f in book['filler'] if f in finished() and f not in used), None)


def unruled(book):
    """Any choice on the calendar that Jay has not made."""
    rules = {r['id'] for r in json.loads((ROOT/'config'/'jay_rules.json').read_text())['rules']}
    return [s['title'] for s in book['story'] if not s.get('because') or set(s['because'])-rules or 'date' in s]


def place(book, number, title):
    slot = next((s for s in book['story'] if s['slot'] == int(number)), None)
    if not slot:
        raise SystemExit(f'No story slot {number}')
    if title not in finished():
        raise SystemExit(f'{title} is not in config/finished_videos.json: only approved videos are placed')
    if title != slot['title'] and title not in book['filler']:
        raise SystemExit(f"slot {number} is for {slot['title']}; only that or filler goes there")
    if title != slot['title']:
        slot['covered_by'] = title
    return slot


def page(book):
    done, up = finished(), next_slot(book)[0]
    out = ['# Content calendar', '', 'Made by `scripts/editorial/content_calendar.py`. Do not edit by hand.', '',
           f"**Every morning, {book['morning']['time']}:** {book['morning']['what']}", '',
           '| # | Episode | Bucket | Where it is |', '| --- | --- | --- | --- |']
    for s in sorted(book['story'], key=lambda s: s['slot']):
        state = 'filled' if s['title'] in done else f"filler: {s['covered_by']}" if s.get('covered_by') else '**make this next**' if s is up else s.get('needs', 'open')
        out.append(f"| {s['slot']} | {s['title']} | {s['bucket'].replace('_', ' ')} | {state} |")
    counts = {b: sum(s['bucket'] == b for s in book['story']) for b in json.loads((ROOT/'config'/'story_bible.json').read_text())['series']}
    out += ['', '**Not decided, because Jay has not said:** '+'; '.join(json.loads((ROOT/'config'/'jay_rules.json').read_text())['open'])+'.', '', '**Buckets with nothing planned yet:** '+', '.join(b.replace('_', ' ') for b, n in counts.items() if not n and b != 'Morning_Grind')+'.', '',
            '**Filler, only for a gap:** '+', '.join(book['filler'])+'.', '']
    return '\n'.join(out)


if __name__ == '__main__':
    book = json.loads(BOOK.read_text())
    if len(sys.argv) == 4 and sys.argv[1] == 'place':
        place(book, sys.argv[2], sys.argv[3]); BOOK.write_text(json.dumps(book, indent=1)+'\n')
    PAGE.write_text(page(book))
    slot = next_slot(book)[0]
    print('NEXT SLOT:', slot['slot'], slot['bucket'], '-', slot['title'] if slot else 'none')
