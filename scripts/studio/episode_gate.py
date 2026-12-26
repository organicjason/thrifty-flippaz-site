"""The lock on hand-made episodes. render.py runs this before it draws one frame of a full video.

Jay, 2026-12-25: make it impossible to drift. A finished subject is never remade, every video belongs to a
documented story and follows another one, one visual idea is planned, and plain caption-and-card cuts stop here.
There is no switch to skip it. Changing a rule means changing this file and its test, where Jay can see it.
"""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
LEDGER = ROOT/'config'/'finished_videos.json'
PLAIN = {'hook', 'photo_card', 'footage'}      # captions, cards and clips: the base, never the whole idea
DECISIONS = ('order', 'subject', 'graphics', 'pace', 'music', 'words', 'ending')
TOOL_SHOTS = 3                                 # shots drawn by the owner's own effects library
PLAIN_RUN, FULL_SECONDS, REUSE_SECONDS, HOOK_FRAMES = 3, 12, 1.0, 75
SMALL = {'the', 'a', 'an', 'and', 'with', 'of', 'to', 'in', 'on', 'my', 'i', 'thrifty', 'flippaz', 'department', 'episode'}


def words(text):
    return {w for w in re.findall(r"[a-z0-9$]+", text.lower().replace("'", '')) if w not in SMALL}


def clip_key(name):
    """Clip names stay private: the public ledger holds only a fingerprint."""
    return hashlib.sha256(name.strip().upper().encode()).hexdigest()[:16]


def is_full_video(plan):
    if 'episode' in plan:
        return True
    return bool(plan.get('owner_original_audio')) and sum(float(s.get('dur') or 0) for s in plan.get('shots', [])) >= FULL_SECONDS


def packet_problems(ep, shots):
    """Jay's story has to be what the video is made of, not a note beside it."""
    import sys
    sys.path.insert(0, str(ROOT/'scripts'/'editorial'))
    from next_episode import seal
    packet, out = ep.get('packet') or {}, []
    if not packet:
        return ['no story packet: run scripts/editorial/next_episode.py on the story map first']
    if packet.get('id') != seal(packet):
        return ['the story packet was changed after it was picked']
    if 'slot' in packet:
        book = json.loads((ROOT/'config'/'content_calendar.json').read_text())
        if not any(x['title'] == packet['title'] and x['slot'] == (packet['slot'] or {}).get('slot') for x in book['story']):
            out.append('this episode has no slot on the content calendar')
    if packet.get('jay_rules'):
        # Every decision names the rule of his it follows. A choice with no rule is a guess, and a guess stops here.
        covers, why = {r['id']: r['covers'] for r in packet['jay_rules']}, ep.get('because') or {}
        for decision in DECISIONS:
            if not any(covers.get(r) == decision for r in why.get(decision, [])):
                out.append(f"because.{decision}: no rule of Jay's is behind this choice")
    for field in ('title', 'beat', 'follows'):
        if ep.get(field) != packet.get(field):
            out.append(f"episode.{field} is not what the story picked ({packet.get(field)!r})")
    pools = {'said': packet['said'], 'fact': packet['facts'], 'line': packet['line'],
             'callback': [c['words']+' '+c['screen'] for c in packet.get('callbacks', [])]}
    used = set()
    for i, s in enumerate(shots):
        if not s.get('lines'):
            continue
        kind, _, n = str(s.get('from', '')).partition(':')
        if kind not in pools or not n.isdigit() or int(n) >= len(pools[kind]):
            out.append(f"shot {i}: the words on screen do not say which part of Jay's story they come from")
            continue
        used.add((kind, n))
        if kind != 'line' and not words(' '.join(s['lines'])) & words(pools[kind][int(n)]):
            out.append(f"shot {i}: the words on screen do not match {s['from']}")
    if packet['said'] and sum(k == 'said' for k, _ in used) < min(3, len(packet['said'])):
        out.append("fewer than three of Jay's own lines are used")
    if packet['facts'] and not any(k == 'fact' for k, _ in used):
        out.append('no fact from the story is used')
    if packet.get('callbacks') and not any(k == 'callback' for k, _ in used):
        out.append('nothing calls back to a finished video, and this story has '+str(len(packet['callbacks']))+' to choose from')
    known, tricks = {r['video'] for r in packet.get('examples', [])}, {t['id'] for t in packet.get('techniques', [])}
    learned, moves = ep.get('learned') or {}, set(ep.get('techniques') or [])
    if known and (len(learned) < 3 or set(learned)-known or not all(str(v).strip() for v in learned.values())):
        out.append('episode.learned must say what it takes from at least three finished videos')
    if tricks and (len(moves) < 3 or moves-tricks):
        out.append('episode.techniques must name at least three moves from the edit library')
    names = {str(v[0]).upper() for v in (ep.get('clips') or {}).values()}
    strange = names-{c.upper() for c in packet['clips']}
    if strange:
        out.append(f'{len(strange)} clips are not part of this story')
    if len(names) < min(4, len(packet['clips'])):
        out.append('uses the bare minimum of the footage')
    return out


def problems(plan, ledger=None):
    ledger = ledger or json.loads(LEDGER.read_text())
    jokes = json.loads((ROOT/'config'/'running_jokes.json').read_text())
    ep, shots, out = plan.get('episode') or {}, plan.get('shots') or [], []
    for field, why in (('title', 'its name'), ('beat', 'its story and beat from docs/RUNNING_JOKES.md, as story/beat'),
                       ('follows', 'the finished video it comes after'), ('idea', 'the one visual idea that runs through it'),
                       ('payoff', 'what the ending pays off'), ('clips', 'which original clip each source is')):
        if not ep.get(field):
            out.append(f'episode.{field} is missing: {why}')
    out += packet_problems(ep, shots)
    beats = {f"{t['id']}/{b['id']}" for t in jokes['threads'] for b in t.get('beats', [])}
    if ep.get('beat') and ep['beat'] not in beats:
        out.append(f"{ep['beat']} is not a documented story beat")
    titles = {v['title'] for v in ledger['videos']}
    if ep.get('follows') and ep['follows'] not in titles:
        out.append(f"follows {ep['follows']!r}, which is not a finished video")
    text = ' '.join([str(ep.get('title', '')), str(ep.get('subject', ''))] + [l for s in shots for l in s.get('lines', [])])
    mine = words(str(ep.get('title', '')))
    for v in ledger['videos']:
        theirs = words(v['title'])
        if v['title'] != ep.get('revises') and mine and theirs and len(mine & theirs) >= max(2, .7*min(len(mine), len(theirs))):
            out.append(f"already made: {v['title']}")
        for subject in v.get('subjects', []):
            if v['title'] != ep.get('revises') and re.search(subject, text, re.I):
                out.append(f"already made: {v['title']} covers this subject")
    clips = ep.get('clips') or {}
    for i, s in enumerate(shots):
        if s.get('piece') == 'photo_card' or not s.get('src'):
            continue
        if s['src'] not in clips:
            out.append(f"shot {i}: {s['src']} is not matched to an original clip")
            continue
        name, offset = clips[s['src']]
        a = float(offset)+float(s.get('at', 0)); b = a+float(s.get('source_dur') or s.get('dur') or 0)
        for v in ledger['videos']:
            if v['title'] == ep.get('revises'):
                continue
            for lo, hi in v.get('used', {}).get(clip_key(name), []):
                if min(b, hi)-max(a, lo) > REUSE_SECONDS:
                    out.append(f"shot {i}: this footage is already in {v['title']}")
                    break
    kinds = [s.get('piece') for s in shots]
    if not set(kinds)-PLAIN and not any(s.get('vfx') for s in shots):
        out.append('only captions, cards and clips: the visual idea is not on screen')
    drawn = [s for s in shots if (s.get('vfx') or {}).get('nodes')]
    if len(drawn) < TOOL_SHOTS:
        out.append(f'only {len(drawn)} shots use the effects library; the graphics have to come from it')
    if not any((s.get('vfx') or {}).get('analysis') or (s.get('vfx') or {}).get('projection') or s.get('native_scene') for s in shots):
        out.append('nothing is tracked to the footage and no Blender scene is used')
    run = 0
    for i, k in enumerate(kinds):
        run = run+1 if k in ('hook', 'photo_card') else 0
        if run == PLAIN_RUN+1:
            out.append(f'shot {i}: more than {PLAIN_RUN} caption or card shots in a row')
    effects = {n.get('id') for s in shots for n in (s.get('vfx') or {}).get('nodes', [])}
    joins = {b.get('picture') for b in plan.get('boundaries', [])}-{'cut', None}
    if len(effects)+len(joins) > 2:
        out.append('too many different effects: one idea, not a pile')
    if shots:
        first = shots[0]
        if not first.get('lines') or not first.get('kicker') or first.get('graphic_attack_frame', 0) > HOOK_FRAMES:
            out.append('no hook with a kicker in the first 2.5 seconds')
        if not shots[-1].get('lines'):
            out.append('the ending has no payoff line')
    records = ep.get('records') or {}
    for i, s in enumerate(shots):
        for n in re.findall(r'\$\d[\d,.]*\d|\$\d', ' '.join(map(str, s.get('lines', [])))):
            if n not in records:
                out.append(f'shot {i}: {n} has no record behind it')
    return out


def check(plan):
    if not is_full_video(plan):
        return
    found = problems(plan)
    try:
        from effects_library import root_from_env
        root_from_env()
    except Exception:
        found.append('the toolset is not installed here: send it through .github/workflows/studio-episode.yml')
    if found:
        raise SystemExit('EPISODE LOCK: not rendering.\n- '+'\n- '.join(dict.fromkeys(found)))
