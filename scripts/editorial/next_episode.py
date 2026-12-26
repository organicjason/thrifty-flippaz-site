"""Pick the next episode from Jay's own story, and hand over everything needed to make it.

    python3 scripts/editorial/next_episode.py STORY_MAP.json PACKET.json

The story map is private (Drive: "Story map (private).json", beside the camera-roll stories). This file and the
finished list hold no clip names. Approved videos count as told: a story moves on when Jay approves, not when it posts.
The packet is the only thing the Studio accepts (scripts/studio/episode_gate.py): no packet, no video.
"""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]


def seal(packet):
    body = {k: v for k, v in packet.items() if k != 'id'}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]


def choose(story, ledger, book):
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
    # The chain runs in date order: the earliest untold event that is ready comes next.
    ready.sort(key=lambda r: (r[0]['date'], -len(r[0].get('said', []))))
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
    packet['id'] = seal(packet)
    return packet, waiting


if __name__ == '__main__':
    read = lambda p: json.loads(Path(p).read_text())
    packet, waiting = choose(read(sys.argv[1]), read(ROOT/'config'/'finished_videos.json'), read(ROOT/'config'/'running_jokes.json'))
    for w in waiting:
        print('not ready:', w['date'], w['title'], '- needs', ' and '.join(w['needs']))
    if not packet:
        raise SystemExit('No untold event is ready')
    Path(sys.argv[2]).write_text(json.dumps(packet, indent=1))
    print('NEXT:', packet['title'], '|', packet['beat'], '| after', packet['follows'], '| before', packet['leads_to'])
    print('his words:', len(packet['said']), '| facts:', len(packet['facts']), '| clips:', len(packet['clips']), '| then:', [q['title'] for q in packet['queue']])
