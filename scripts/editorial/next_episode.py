"""Pick the next episode from Jay's own story, and hand over everything needed to make it.

    python3 scripts/editorial/next_episode.py STORY_MAP.json PACKET.json

The story map is private (Drive: "Story map (private).json", beside the camera-roll stories). This file and the
finished list hold no clip names. Approved videos count as told: a story moves on when Jay approves, not when it posts.
The packet is the only thing the Studio accepts (scripts/studio/episode_gate.py): no packet, no video.
"""
import hashlib
import json
import re
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]


def seal(packet):
    body = {k: v for k, v in packet.items() if k != 'id'}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]


COMMON = set('the a an and with of to in on my i it is was he his him we you that this for from at be so but not are have has had as by or our out up there here some now then them they what who how all just one two get got go going into over after before when will can its if really little looked look bought took photo footage video sold real first buyer line still never place'.split())


def terms(text):
    found = re.findall(r"[a-z]{3,}", text.lower())
    return {w[:-1] if w.endswith('s') and not w.endswith('ss') else w for w in found}-COMMON


def references():
    """Every finished video the system has notes on: how it was built, and lines from it. Not two samples."""
    built = json.loads((ROOT/'scripts'/'story_history'/'approved_creative.json').read_text(encoding='utf-8-sig'))
    voice = {v['video']: v['moments'] for v in json.loads((ROOT/'config'/'jays_voice.json').read_text())}
    return [dict(video=re.sub(r'^Thrifty-Flippaz-|-(Approved|Final|Refresh|Review)?\.mp4$|\.mp4$', '', b['name']).replace('-', ' '),
                 seconds=round(b['seconds']), choice=b['notes']['creative_choice'],
                 lines=[dict(words=m['words'], screen=m['screen']) for m in voice.get(b['name'], [])]) for b in built]


def examples(event, refs):
    """All of them go in the packet. The ones sharing something concrete with this event come first, as callbacks."""
    mine = terms(' '.join([event['title'], *event.get('facts', []), *event.get('said', []), *map(str, event.get('clips', {}).values())]))
    for r in refs:
        r['shared'] = sorted(mine & terms(' '.join([r['choice'], *(l['words']+' '+l['screen'] for l in r['lines'])])))
    refs.sort(key=lambda r: -len(r['shared']))
    calls = [dict(video=r['video'], words=l['words'], screen=l['screen']) for r in refs for l in r['lines'] if mine & terms(l['words']+' '+l['screen'])]
    return refs, calls


def choose(story, ledger, book, calendar=None):
    told = {v['title'] for v in ledger['videos']}
    used = {v['beat'] for v in ledger['videos'] if v.get('beat')}
    last = max((v for v in ledger['videos'] if v.get('order')), key=lambda v: v['order'], default={'title': None})
    ready, waiting = [], []
    for event in story['events']:
        if event['title'] in told or event.get('told_by'):
            continue
        beats = []
        for thread in book['threads']:
            for depth, beat in enumerate(thread['beats']):
                key = f"{thread['id']}/{beat['id']}"
                if key not in used and all(str(event.get('evidence', {}).get(r, '')).strip() for r in beat['requires']):
                    beats.append((depth, key, thread, beat))
        missing = [n for n, ok in (('footage', event.get('clips')), ('a story beat', beats)) if not ok]
        (waiting if missing else ready).append((event, beats, missing))
    # The calendar decides. An event with no slot is never made ahead of one that has a slot.
    slots = {s['title']: s for s in (calendar or {}).get('story', []) if not s.get('covered_by')}
    if calendar:
        ready = [r for r in ready if r[0]['title'] in slots]
    ready.sort(key=lambda r: (slots[r[0]['title']]['slot'] if calendar else r[0]['date'], -len(r[0].get('said', []))))
    waiting = [dict(title=e['title'], date=e['date'], needs=m) for e, _, m in waiting]
    if not ready:
        return None, waiting
    event, beats, _ = ready[0]
    _, key, thread, beat = max(beats, key=lambda b: b[0])
    before = max((v for v in ledger['videos'] if v.get('date') and v['date'] <= event['date']), key=lambda v: v['date'], default=last)
    after = min((v for v in ledger['videos'] if v.get('date') and v['date'] > event['date']), key=lambda v: v['date'], default={'title': None})
    packet = dict(title=event['title'], date=event['date'], beat=key, stage=beat['stage'], follows=before['title'], leads_to=after['title'],
                  premise=thread['premise'], visual=thread['visual'],
                  line=[beat['example'], thread['bridge']], facts=event.get('facts', []), said=event.get('said', []),
                  clips=event['clips'], rules=book['rules'], voice=book['voice'],
                  queue=[dict(title=e['title'], date=e['date']) for e, _, _ in ready[1:]])
    packet['slot'] = {k: slots[event['title']][k] for k in ('slot', 'bucket')} if calendar else None
    packet['examples'], packet['callbacks'] = examples(event, references())
    packet['techniques'] = [dict(id=t['id'], what=t['what'], rule=t.get('rule')) for t in
                            json.loads((ROOT/'templates'/'edit_library.json').read_text())['techniques'] if t.get('status') == 'studio_b']
    packet['jay_rules'] = json.loads((ROOT/'config'/'jay_rules.json').read_text())['rules']
    packet['id'] = seal(packet)
    return packet, waiting


if __name__ == '__main__':
    read = lambda p: json.loads(Path(p).read_text())
    packet, waiting = choose(read(sys.argv[1]), read(ROOT/'config'/'finished_videos.json'), read(ROOT/'config'/'running_jokes.json'), read(ROOT/'config'/'content_calendar.json'))
    for w in waiting:
        print('not ready:', w['date'], w['title'], '- needs', ' and '.join(w['needs']))
    if not packet:
        raise SystemExit('No untold event is ready')
    Path(sys.argv[2]).write_text(json.dumps(packet, indent=1))
    print('NEXT:', packet['slot']['slot'], packet['slot']['bucket'], '|', packet['title'], '|', packet['beat'], '| after', packet['follows'], '| before', packet['leads_to'])
    print('his words:', len(packet['said']), '| facts:', len(packet['facts']), '| clips:', len(packet['clips']), '| examples:', len(packet['examples']), '| techniques:', len(packet['techniques']), '| then:', [q['title'] for q in packet['queue']])
    for c in packet['callbacks'][:6]:
        print('  calls back to', c['video']+':', c['words'])
