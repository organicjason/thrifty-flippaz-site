"""Build one video from shared evidence. This is the normal way Studio assembles an owner bundle (Jay, 2026-12-25).

Evidence decides what exists, when it happens and what belongs together. The existing modules then do their own work
on the same evidence: slots and cut points here, camera, transitions, grade and music hits in edit_compiler, sound
handles in the binder and renderer, tracking and highlights in context_vfx. The Director adds narrative intent: which
story, what order, which words. Each of its decisions is used if it can be built and set aside, with a reason, if not.
No model is called here and no words are invented. A cut without a usable Director has pictures, sound, music and
motion, and says plainly that nobody has written copy for it.
"""
from copy import deepcopy
import re

import diagnostics
from diagnostics import Problem
import edit_compiler as EC
import evidence
import motion as MO

TARGET = 30.0              # seconds, the longest the series run
QUIET = 1.5                # a clip with nothing said gets one short, clear look
EFFECT = dict(turn='deadpan_comedy', item='emphasis', named_item='evidence', work='momentum', going='momentum', place='place',
              named_place='place', passage='place', price='emphasis', handling='emphasis', two_views='continuity')
WORDS = ('turn', 'item', 'work', 'going', 'place')


def clock(src):
    return ((src.get('capture_clock') or {}).get('captured') or 0, src.get('capture_order', 0))


def spoken(src):
    rows = [e for e in src.get('evidence_events') or [] if e.get('said') and e['status'] == 'event']
    return max(rows, key=lambda e: (len(e['families']), e['kind'] == 'turn', -e['start_ms']), default=None)


def look(src, slots, sharp):
    """The best short view: something happening first, then something in view, then a clear picture."""
    v = sharp.get(src['src']) or []
    best = None
    for ident, s in slots.items():
        if s['src'] != src['src'] or 'footage' not in s['allowed_pieces'] or src['kind'] == 'video' and s['dur'] > 2.5:
            continue
        win = v[int(s['at']*2):int((s['at']+s['dur'])*2)]
        found = evidence.happening(src, s['at'], s['at']+s['dur']) if src['kind'] == 'video' else []
        specific = [e for e in found if e['kind'] not in ('place',)]
        rank = (not s.get('soft'), len(specific[0]['families']) if specific else 0, evidence.interest(src, s['at'], s['at']+s['dur']) if src['kind'] == 'video' else 0,
                sum(win)/len(win) if win else 0, -s['at'])
        if best is None or rank > best[0]:
            best = (rank, s, found)
    return best and best[1:]


def beat_shot(src, alias, slots, sharp):
    """One source becomes one shot: the whole thing he says, or one good look."""
    if src['policy'].get('subject') == 'screen':
        return None     # a private screen needs a chosen crop, which evidence cannot pick
    said = spoken(src) if src['kind'] == 'video' else None
    if said:
        windows = src['policy'].get('windows') or [dict(start=0, end=src['seconds'])]
        lo, hi = max(((w['start'], min(w['end'], src['seconds'])) for w in windows if w['start']*1000 <= said['start_ms'] and w['end']*1000 >= said['end_ms']-1), default=(None, None))
        if lo is not None:
            a = max(lo, said['start_ms']/1000-.15)
            b = min(hi, said['end_ms']/1000+.25)
            first = int(-(-a*MO.FPS//1))
            n = int(b*MO.FPS+1e-6)-first
            return dict(source=alias, src=src['src'], start_frame=first, frames=n, event=said, words=True, score=len(said['families'])+(said['kind'] == 'turn'))
    chosen = look(src, slots, sharp)
    if not chosen:
        return None
    slot, found = chosen
    event = next((e for e in found if e['kind'] != 'place'), found[0] if found else None)
    if src['kind'] != 'video':
        return dict(source=alias, src=src['src'], start_frame=0, frames=MO.to_frames(min(slot['dur'], 2.5)), event=None, words=False, score=1)
    n = MO.to_frames(min(slot['dur'], QUIET))
    first = int(-(-slot['at']*MO.FPS//1))
    return dict(source=alias, src=src['src'], start_frame=first, frames=min(n, int((slot['at']+slot['dur'])*MO.FPS+1e-6)-first), event=event, words=False,
                score=len(event['families']) if event else 0)


def fit(rows, sources, slots, sharp, aliases, notes):
    """Keep the length of the series: as much of what he says as fits, strongest first, beside a short look at the rest."""
    from itertools import combinations
    by = {s['src']: s for s in sources}
    quiet, least = MO.to_frames(QUIET), MO.to_frames(1.2)
    limit = round(TARGET*MO.FPS)
    talk = [r for r in rows if r['words']]
    cost = lambda kept: sum(r['frames'] for r in kept)+sum(min(r['frames'], least) if not r['words'] else least for r in rows if r not in kept)
    options = [k for n in range(len(talk)+1) for k in combinations(talk, n) if cost(k) <= limit] if len(talk) <= 12 else []
    keep = max(options, key=lambda k: (sum(r['score'] for r in k), -cost(k)), default=())
    for r in talk:
        if any(r is k for k in keep): continue
        chosen = look(by[r['src']], slots, sharp)
        if not chosen: continue
        slot = chosen[0]
        first = int(-(-slot['at']*MO.FPS//1))
        notes.append(Problem(f"Source {r['source']}: its words did not fit the running time", 'running_time', chose=dict(seconds=round(r['frames']/MO.FPS, 1)), used_instead='a short look without its sound'))
        r.update(start_frame=first, frames=min(quiet, int((slot['at']+slot['dur'])*MO.FPS+1e-6)-first), words=False, muted=True)
    total = lambda: sum(r['frames'] for r in rows)
    short = [r for r in rows if not r['words']]
    if total() > limit:
        for r in short: r['frames'] = min(r['frames'], least)
    while total() > limit and len(rows) > 2:
        weak = min((r for r in rows if not r['words']), key=lambda r: r['score'], default=None)
        if weak is None: break
        notes.append(Problem(f"Source {weak['source']}: left out to keep the running time", 'running_time'))
        rows.remove(weak)
    return rows


def moments_of_day(rows, sources):
    """Clips filmed within minutes stay together, in the order they happened."""
    by = {s['src']: s for s in sources}
    ordered = sorted(rows, key=lambda r: clock(by[r['src']]))
    groups = []
    for r in ordered:
        if groups and (by[r['src']].get('same_moment_as') or {}).get('before') == groups[-1][-1]['src']:
            groups[-1].append(r)
        else:
            groups.append([r])
    return groups


def sequence(rows, sources):
    """The day in order, opening on the line that sets it up. What happened right after that line follows it."""
    groups = moments_of_day(rows, sources)
    turn = max((g for g in groups if any(r['words'] and r['event']['kind'] == 'turn' for r in g)),
               key=lambda g: max(r['score'] for r in g if r['words'] and r['event']['kind'] == 'turn'), default=None)
    if turn:
        lead = max((r for r in turn if r['words'] and r['event']['kind'] == 'turn'), key=lambda r: r['score'])
        groups = [turn[turn.index(lead):]]+[g for g in (turn[:turn.index(lead)] if g is turn else g for g in groups) if g]
    return [r for g in groups for r in g]


def pick_series(sources, requested=None, story=None):
    """The owner's choice, then the Director's, then what the evidence shows most."""
    if requested:
        return requested, 'owner request'
    if story and story.get('series'):
        return story['series'], 'director intent'
    said = lambda *names: sum(bool(set(e.get('subjects') or []) & set(names)) for s in sources for e in s.get('evidence_events') or [])
    text = ' '.join(e.get('said', '') for s in sources for e in s.get('evidence_events') or []).casefold()
    shops = sum(s['policy'].get('subject') in ('storefront', 'entry', 'rack', 'fresh_rack', 'approach') for s in sources)+len(re.findall(r'goodwill|thrift|dollar tree|store', text))
    unit = sum(s['policy'].get('subject') in ('storage', 'packing', 'work') for s in sources)+text.count('storage unit')
    if unit > shops:
        return 'Inside_The_Storage_Unit', 'storage evidence'
    return 'The_Hunt', 'hunting evidence' if shops else 'no single subject stands out'


def connection(a, b, by):
    """Why these two pictures sit next to each other, from the evidence on each side."""
    left, right = by[a['src']], by[b['src']]
    if (right.get('same_moment_as') or {}).get('before') == left['src']:
        gap = round(clock(right)[0]-clock(left)[0])
        after = 'the camera moves inside' if b['event'] and b['event']['kind'] == 'passage' else 'the same outing continues'
        return f"filmed {gap} seconds apart; {after} after {a['event']['kind'].replace('_', ' ') if a['event'] else 'the previous view'}"
    name = lambda r: r['event']['kind'].replace('_', ' ') if r['event'] else 'a plain view of the day'
    return f"from {name(a)} to {name(b)}, in the order of the day"


def as_raw(rows, sources, music):
    """Rows become the same authored-shot structure the Director uses, for the same binder, checks and compiler."""
    by = {s['src']: s for s in sources}
    shots = []
    for i, r in enumerate(rows):
        shot = dict(beat=f'e{i+1:02d}', technique=None, sync_anchor='auto', **(r.get('extra') or {}))
        if not r['words'] and r['event'] and r['event'].get('name') and r['frames'] >= MO.to_frames(1.25) and not shot.get('label') and r.get('piece') is None:
            # A name the text reader verified in this very shot is the one thing evidence can put on screen.
            shot.update(label=r['event']['name'][:42])
            r['piece'] = 'callout'
        shot['selection'] = dict(source=r['source'], start_frame=r['start_frame'], duration_frames=r['frames'], piece=r.get('piece') or 'footage')
        shots.append(shot)
    joins = [dict(picture='auto', why=connection(a, b, by), sync_anchor='auto', sound='cut', frames=0) for a, b in zip(rows, rows[1:])]
    out = dict(shots=shots, boundaries=joins, ambience_slot=None)
    if music: out['music_start_frame'] = round(music.get('at', 0)*MO.FPS)
    return out


def take_intent(rows, outcome, slots, aliases, sources, rejected):
    """Use each Director decision that can be built. Copy and choice of moment stay his; whole sentences stay Jay's."""
    import direct
    cut = outcome.get('cut')
    if not outcome.get('story') or not isinstance(cut, dict) or not isinstance(cut.get('shots'), list):
        return rows, 0
    known = {s['src']: s for s in sources}
    names = {v: k for k, v in aliases.items()}
    base = {r['src']: r for r in rows}
    taken, order = 0, []
    for i, raw in enumerate(cut['shots']):
        shot = deepcopy(raw)
        if not isinstance(shot, dict) or shot.get('montage_slots') or shot.get('montage_curve') or shot.get('callback_flashback'):
            continue
        local = dict(slots)
        problem = direct.bind_shot(i, shot, local, aliases, known) or next(iter(direct.content_problems([{}]*i+[shot])), None)
        if problem:
            if not any(p.get('problem') == str(problem) for p in rejected):
                rejected += diagnostics.record([problem], 'intent', 'evidence for that part')
            continue
        sel = shot['selection']; slot = local[sel['slot']]
        first = int(-(-slot['at']*MO.FPS//1)); n = MO.to_frames(slot['dur'])
        extra = {k: v for k, v in shot.items() if k in ('kicker', 'pos', 'label', 'caption', 'header', 'foot', 'tag', 'lines', 'rows', 'camera', 'focal') and v is not None}
        row = base.get(slot['src'])
        if row and row['words'] and not (first <= row['start_frame']+5 and first+n >= row['start_frame']+row['frames']-8):
            # His sentence stays whole. The words the Director wrote can still go on top of it.
            if sel['piece'] == 'footage' or not extra:
                rejected += diagnostics.record([Problem(f'Shot {i}: would cut into a spoken event', 'cuts_spoken_event', chose=sel)], 'intent', 'the whole sentence')
            else:
                row.update(piece=sel['piece'], extra=extra); taken += 1
        elif row and not row.get('directed'):
            row.update(start_frame=first, frames=n, piece=sel['piece'], extra=extra, directed=True); taken += 1
        else:
            row = dict(source=names[slot['src']], src=slot['src'], start_frame=first, frames=n, event=next(iter(evidence.happening(known[slot['src']], slot['at'], slot['at']+slot['dur'])), None),
                       words=False, score=1, piece=sel['piece'], extra=extra, directed=True)
            rows.append(row); taken += 1
        if row not in order: order.append(row)
    if len({r['src'] for r in order}) >= max(3, len(base)/2):
        # Enough of the Director's order survived to follow it. The rest keeps its place in the day after it.
        rows[:] = order+[r for r in rows if r not in order]
        return rows, -taken
    return rows, taken


def staged_music(media, profile, brief):
    import os
    if media is None or not os.environ.get('TF_OWNER_BUNDLE'):
        return None
    from pathlib import Path
    from workspace import stage_owner_music, music_edit_cues
    try:
        music = stage_owner_music(media, profile, os.environ['TF_OWNER_BUNDLE'])
    except Exception as exc:
        print('Owner music: not available ('+type(exc).__name__+')', flush=True)
        return None
    if music:
        music['timing'] = music_edit_cues(Path(media)/music['src'])
        music['at'] = music['timing']['start_frames'][0]/MO.FPS
        music['profile_gain_db'] = brief['profile']['parameters']['quiet_bed_db']
    return music


def build(sources, facts, sharp, owner_choices, notes='', *, proposal=None, outcome=None, media=None, requested_series=None):
    """The production cut. Always starts from evidence, whatever the Director returned."""
    import creative_brief as cb
    import direct
    slots, aliases = owner_choices
    outcome = outcome if outcome is not None else {}
    rejected = list(outcome.get('rejected') or [])
    names = {v: k for k, v in aliases.items()}
    by = {s['src']: s for s in sources}
    if proposal:
        # Every decision held up, so the Director's own cut is the cut. The modules still read the evidence themselves.
        proposal['assembly'] = dict(mode='evidence_with_full_direction', director='all decisions used',
                                    events=[len(evidence.happening(by[s['src']], s.get('at', 0), s.get('at', 0)+s['dur'])) if s.get('src') in by else 0 for s in proposal['shots']])
        if rejected: proposal['rejected_decisions'] = rejected
        return proposal
    trimmed = []
    rows = [r for r in (beat_shot(s, names[s['src']], slots, sharp) for s in sources if s['src'] in names) if r]
    rows = sequence(fit(rows, sources, slots, sharp, aliases, trimmed), sources)
    rows, taken = take_intent(rows, outcome, slots, aliases, sources, rejected)
    rejected += diagnostics.record(trimmed, 'assembly')
    # Words about a story belong on this cut only when some of that story's pictures are in it.
    story = outcome.get('story') if taken else None
    if outcome.get('story') and not taken:
        rejected += diagnostics.record([Problem('Story set aside: none of its shots could be built', 'story_not_used')], 'intent', 'the evidence order, with no written caption')
    series, why = pick_series(sources, requested_series, story)
    brief = cb.brief_for(series, story.get('profile') if story and story.get('series') == series else None)
    music = outcome.get('music') or staged_music(media, brief['profile']['name'], brief)
    if music and 'at' not in music:
        music['at'] = music['timing']['start_frames'][0]/MO.FPS
        music['profile_gain_db'] = brief['profile']['parameters']['quiet_bed_db']
    while len(rows) >= 2:
        plan, problems = compose(rows, sources, facts, sharp, slots, aliases, notes, brief, story, music)
        if not problems:
            break
        where = {int(m[1]) for m in (re.match(r'shot (\d+)', p, re.I) for p in problems) if m and int(m[1]) < len(rows)}
        rejected += diagnostics.record(problems, 'assembly', 'the cut without that part')
        if not where:
            print('Evidence assembly stopped: '+diagnostics.summary(diagnostics.record(problems, 'assembly')), flush=True)
            outcome['rejected'] = rejected
            return None
        for i in sorted(where, reverse=True):
            if rows[i].get('piece') not in (None, 'footage'):
                rows[i].update(piece='footage', extra={})      # lose the graphic, keep the picture
            else:
                rows.pop(i)
    else:
        outcome['rejected'] = rejected
        return None
    written = [i for i, s in enumerate(plan['shots']) if s['piece'] != 'footage']
    plan['assembly'] = dict(mode='evidence_with_intent' if story or taken else 'evidence', series_from=why, director_shots_used=abs(taken), order='director' if taken < 0 else 'evidence',
                            events=[dict(shot=i, kind=r['event']['kind'], signals=r['event']['signals']) if r['event'] else dict(shot=i, kind=None) for i, r in enumerate(rows)],
                            on_screen_words='written' if any(rows[i].get('extra') for i in written) else 'verified names only' if written else 'none written',
                            caption='written' if plan['story']['caption'] else 'needs writing')
    if rejected: plan['rejected_decisions'] = rejected
    print(f"Evidence assembly: {len(plan['shots'])} shots, {sum(bool(r['event']) for r in rows)} on events, {abs(taken)} from the Director", flush=True)
    return plan


def compose(rows, sources, facts, sharp, slots, aliases, notes, brief, story, music):
    """One attempt through the existing binder, module decisions, checks and compiler."""
    import direct
    by = {s['src']: s for s in sources}
    raw = as_raw(rows, sources, music)
    beats = []
    for i, r in enumerate(rows):
        e = r['event']
        effect = 'stop_scroll' if i == 0 else 'ending' if i == len(rows)-1 and not e else EFFECT.get(e['kind'], 'continuity') if e else 'continuity'
        beats.append(dict(beat=f'e{i+1:02d}', purpose=(', '.join(e['signals']) if e else 'keeps the day in order'), source=r['source'], effect=effect))
    text = lambda k: str((story or {}).get(k) or '')
    locked = dict(series=brief['series']['name'], recipe=(story or {}).get('recipe') or brief['series'].get('recipe') or next(iter(brief['recipes'])), profile=brief['profile']['name'],
                  setup=text('setup'), turn=text('turn'), payoff=text('payoff'), journey=text('journey'), ending=text('ending'), caption=text('caption'),
                  beats=beats, callback=None, thread_direction=(story or {}).get('thread_direction'))
    seen = {}
    for alias, name in aliases.items():
        found = [e for e in by[name].get('evidence_events') or [] if e['status'] == 'event']
        seen[alias] = '; '.join(e['kind'].replace('_', ' ')+' ('+', '.join(e['signals'])+')' for e in found) or 'no correlated event'
    raw.update(story=locked, sources_seen=seen)
    raw.pop('music_start_frame', None)
    plan, problems = direct.bind_frame_edit(raw, slots, aliases, sources)
    if problems:
        return {}, problems
    for i, r in enumerate(rows):
        shot = plan['shots'][i]
        if r.get('muted'): shot['owner_audio_mute'] = True
        if r['words']:
            # Everything he says in this event stays on screen for its whole length.
            beats[i]['evidence_window'] = dict(src=shot['src'], start=shot['at'], end=shot['at']+shot['dur'], use=shot['source_use'])
    plan['story']['beats'] = beats
    for i, j in enumerate(plan['boundaries']):
        a, b = plan['shots'][i:i+2]
        if a.get('owner_audio_mute') or b.get('owner_audio_mute') or by[a['src']]['kind'] != 'video' or by[b['src']]['kind'] != 'video':
            continue
        handle = lambda s, side: room(by[s['src']], s, side)
        mode, n = EC.event_sound(a, b, by, handle(b, 'before'), handle(a, 'after'))
        j.update(sound=mode, frames=n)
    plan = EC.editorial_intent(plan, sources, brief, music)
    problems = direct.validate(plan, sources, facts, sharp, owner_bundle=True, owner_notes=notes)
    problems += direct.content_problems(plan['shots'])
    problems += direct.boundary_problems(plan['boundaries'], plan['shots'], by)
    if problems:
        return plan, problems
    plan, problems = EC.compile_plan(plan, sources, music)
    plan['edit_contract'] = dict(mode='evidence_assembled_frames', suggested_slots=len(slots), actual_shots=len(plan['shots']))
    if music:
        plan['music'] = music
        plan['music_status'] = 'approved source verified; timing measured before edit'
        plan.pop('audio_bed', None)
    else:
        plan['music_status'] = 'approved music unavailable; original sound only'
    return plan, problems


def room(src, shot, side):
    """Frames of original sound available just outside the picture, inside the same open window."""
    if not src.get('has_audio'):
        return 0
    cut = src['policy'].get('sensitive_seconds') or []
    windows = src['policy'].get('windows') or [dict(start=0, end=src['seconds'], use=shot.get('source_use'))]
    a, b = shot['at'], shot['at']+shot['dur']
    for n in range(MO.HANDLE_F[1], MO.HANDLE_F[0]-1, -1):
        lo, hi = (a-n/MO.FPS, a) if side == 'before' else (b, b+n/MO.FPS)
        if lo >= 0 and hi <= src['seconds']+1e-6 and any(w.get('use') == shot.get('source_use') and w['start'] <= lo+1e-6 and hi <= w['end']+1e-6 for w in windows) \
                and not any(lo < c+1 and hi > c for c in cut):
            return n
    return 0
