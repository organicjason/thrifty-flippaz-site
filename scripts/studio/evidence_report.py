"""Old label gate against measured evidence on the same saved receipts. Counts only: no names, text or media.

With a private truth file it also scores the reading. Each clip lists what Jay knows is there:
{"clip.mov": {"events": [{"start": 4, "end": 6, "object": "jacket"}], "private": [12], "good": [[0, 9]]}}
Whether a cut is better, and whether a render meets the house bar, still needs a render and Jay.
"""
import argparse
import json
from pathlib import Path

import context_vfx
import evidence
import source_access
import source_analysis
import spatial_context
from video_labels import measured_row


def total(ranges):
    out = 0
    at = 0
    for a, b in sorted(ranges):
        if b > max(a, at):
            out += b-max(a, at)
            at = b
    return out


def overlap(a, b, x, y):
    return a < y and b > x


def module_reach(src, data, moment):
    """What each module does on its own with one moment, using its real decision code."""
    a = max(0, min(moment['start_ms']/1000, src['seconds']-1.5))
    shot = dict(src=src['src'], piece='footage', at=a, dur=1.5, beat='x', camera='static', source_use='review')
    samples = [dict(r, sample_index=i) for i, r in enumerate(data.get('subjects', [])) if a <= r['at'] < a+1.5]
    shot['source_context_ref'] = dict(source_sha256=src['digest'], spatial_samples=samples, stream_metadata=data.get('stream_metadata', {}),
        native_ocr_hints=[], visual_context=spatial_context.context(data, round(a*1000), round((a+1.5)*1000), src=src))
    plan = dict(shots=[shot], story=dict(beats=[dict(beat='x', effect='emphasis')]))
    status = context_vfx.proposal(shot, src, context_vfx.intent(plan, shot, 0, src))[1]['status']
    return dict(framing=evidence.held_label(src, moment['start_ms']/1000, moment['end_ms']/1000) is not None, tracking_and_highlight=status,
                camera=evidence.camera(src, a, a+1.5), sound='speech_first' if context_vfx.overlapping_speech(src, a, a+1.5) else 'open')


def row(n, label, data, sha, truth=None):
    old = [] if not label or measured_row(label) else [(w['start'], w['end']) for w in label.get('windows') or [dict(start=0, end=data['seconds'])]]
    policy = source_access.open_policy(dict(subject=label.get('subject'), use=label.get('use'), windows=label.get('windows')), label, data) if label else None
    new = [(w['start'], w['end']) for w in (policy or {}).get('windows') or []] or old
    src = dict(src=f'clip{n}', digest=sha, kind='video', seconds=data['seconds'], policy=policy or {}, full_audio_activity=data['talk'],
               technical_analysis=source_analysis.director_summary(data, 'video'))
    found = evidence.moments(data)
    shown = lambda ranges, a, b: any(overlap(x, y, a, b) for x, y in ranges)
    out = dict(clip=n, seconds=round(data['seconds'], 2), held_before=not old, usable_before=round(total(old), 2), usable_now=round(total(new), 2),
               moments=len(found), moments_reachable_before=sum(shown(old, m['start_ms']/1000, m['end_ms']/1000) for m in found),
               moments_reachable_now=sum(shown(new, m['start_ms']/1000, m['end_ms']/1000) for m in found),
               private_seconds=len((policy or {}).get('sensitive_seconds') or []), private_check=(policy or {}).get('sensitive_check', 'reviewed label'),
               open_questions=len(evidence.questions(data, label or {}, (policy or {}).get('possible_number_seconds', []))),
               modules=[module_reach(src, data, m) for m in found] if data['seconds'] >= 1.5 else [])
    if truth is not None:
        events = truth.get('events', [])
        hit = lambda e, m: overlap(m['start_ms']/1000, m['end_ms']/1000, e['start'], e['end'])
        matched = [(e, m) for e in events for m in found if hit(e, m)]
        named = [(e, m) for e, m in matched if e.get('object')]
        cut = set((policy or {}).get('sensitive_seconds') or [])
        good = truth.get('good', [])
        out['truth'] = dict(events=len(events), events_found=sum(any(hit(e, m) for m in found) for e in events),
            false_moments=sum(not any(hit(e, m) for e in events) for m in found),
            object_named=len(named), object_right=sum(e['object'] == m['object_candidate'] for e, m in named),
            private=len(truth.get('private', [])), private_missed=sum(c not in cut for c in truth.get('private', [])),
            good_seconds=round(total(good), 2), good_seconds_lost=round(sum(total([(max(a, x), min(b, y)) for a, b in good if overlap(a, b, x, y)])
                for x, y in gaps(new, data['seconds'])), 2))
    return out


def gaps(ranges, end):
    out, at = [], 0
    for a, b in sorted(ranges):
        if a > at:
            out.append((at, a))
        at = max(at, b)
    return out+([(at, end)] if at < end else [])


def report(labels, analysis, inputs, truth=None):
    return [row(n, labels.get(meta['sha256'], {}), analysis[name]['analysis'], meta['sha256'], (truth or {}).get(name))
            for n, (name, meta) in enumerate(inputs.items(), 1) if 'seconds' in analysis[name]['analysis']]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('labels', 'analysis', 'inputs'):
        p.add_argument('--'+name, type=Path, default=Path(f'studio-{name}.json'))
    p.add_argument('--truth', type=Path)
    a = p.parse_args()
    read = lambda f: json.loads(f.read_text())
    for r in report(read(a.labels)['labels'], read(a.analysis), read(a.inputs), read(a.truth) if a.truth else None):
        print(json.dumps(r))


if __name__ == '__main__':
    main()
