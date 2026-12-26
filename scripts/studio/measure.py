"""Measure named originals and report what each Studio module would do. No model, no story, no render.

The request is a private JSON file: {"clips": {"<Drive ID>": {optional truth, see evidence_report.py}}}.
Each original is measured once. This test and production read and write the same private receipts, so whatever is
measured here is ready for the next video, and whatever production measured is not measured again here.
Prints counts only; the detailed report, with what is said in each clip, goes to the private Drive folder.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import tempfile

import direct
import evidence
import evidence_report
import perception
import source_access
import source_analysis
import workspace
from video_rules import ScriptProviders
from video_story import owner_context_transcript, saved_transcripts

LIMIT = 24


def freeze(weights, output):
    """Fix the resale words into the detector once, so measuring never goes online."""
    from ultralytics import YOLOWorld
    model = YOLOWorld(str(weights))
    model.set_classes(list(perception.VOCABULARY))
    model.model.names = dict(enumerate(perception.VOCABULARY))
    model.save(str(output))
    return hashlib.sha256(Path(output).read_bytes()).hexdigest()


def read_request(path):
    clips = json.loads(Path(path).read_text())['clips']
    if not isinstance(clips, dict) or not 0 < len(clips) <= LIMIT or not all(re.fullmatch(r'[A-Za-z0-9_-]{20,}', k) for k in clips):
        raise ValueError('Request names no usable clips')
    return clips


def eligible(mapping, media, live, labels, blocked):
    """The normal staging check, one clip at a time, so one held clip does not stop the others."""
    kept = {}
    for name, record in mapping.items():
        try:
            workspace.check_staged({name: record}, media, live, labels, blocked)
        except (ValueError, KeyError):
            continue
        kept[name] = record
    return kept


def detail(name, meta, data, label, said=None, note=''):
    policy = source_access.open_policy(direct.source_policy(label, 'video'), label, data) or direct.source_policy(label, 'video')
    summary = source_analysis.director_summary(data, 'video')
    src = dict(src=name, digest=meta['sha256'], kind='video', seconds=data['seconds'], policy=policy, has_audio=data.get('has_audio'), capture_order=1,
               moments=[], description='', full_audio_activity=data['talk'], technical_analysis=summary)
    if said is not None:
        src['unattributed_speech_context'] = said
    if meta.get('capture_clock'):
        src['capture_clock'] = meta['capture_clock']
    evidence.correlate([src], note)
    slots = direct.owner_slot_catalog([src], {name: data['sharp']['series']})[0].values()
    p = data.get('perception') or {}
    count = lambda rows, key: dict(Counter(d['label'] for r in rows for d in r[key]))
    return dict(id=meta['id'], transcript=said, label=dict(subject=label.get('subject'), windows=label.get('windows'), origin=label.get('origin')),
                access=policy.get('access', 'label'), windows=policy.get('windows'), moments=evidence.moments(data), events=src['evidence_events'],
                questions=evidence.questions(data, label, policy.get('possible_number_seconds', [])),
                object_views=summary['object_views'], camera=summary['camera_motion'], speed=data.get('camera_speed'), prices=data.get('price_text'),
                text_seconds=summary['ocr_candidate_seconds'], sharp=data['sharp']['series'], flat_and_soft=summary.get('inactive_ranges'),
                objects=count(data['subjects'], 'detections'), resale_words=count(p.get('world', {}).get('samples', []), 'candidates'),
                resale_status=p.get('world', {}).get('status'), hand_status=p.get('landmarks', {}).get('status'),
                hands=[[s['at_ms'], [[h['side'], h['confidence']] for h in s['hands']]] for s in p.get('landmarks', {}).get('samples', []) if s['hands']],
                offered=[dict(at=s['at'], dur=s['dur'], pieces=s['allowed_pieces'], interest=evidence.interest(src, s['at'], s['at']+s['dur']),
                              camera=evidence.camera(src, s['at'], s['at']+s['dur']), room_tone=s['ambience'], soft=s.get('soft', False)) for s in slots])


def hear(path, sha, provider, tmp, store=None, saved=None):
    """Missing words are reported as missing. They never cost the measurements."""
    try:
        listen = lambda: saved[sha] if saved and sha in saved else owner_context_transcript(path, sha, provider, tmp)
        # The same receipt production uses for what is said.
        return source_analysis.cached_speech(store, path, sha, 'context', None, listen) if isinstance(store, source_analysis.Cache) else listen()
    except Exception as exc:
        print('Speech not available:', type(exc).__name__, flush=True)
        return None


def run(request, output, cache=None):
    clips = read_request(request)
    live, labels, blocked = workspace.intake_ids()
    ids = [i for i in clips if i in live]
    rows, failed = [], []
    held = []
    def save():
        # After every clip, so a late failure keeps what is already measured.
        Path(output).write_text(json.dumps(dict(version=1, not_in_library=[i for i in clips if i not in live],
                                                held=held, failed=failed, clips=rows)))
    save()
    with tempfile.TemporaryDirectory() as tmp:
        media = Path(tmp)/'media'
        staged = workspace.stage(ids, media) if ids else {}
        mapping = eligible(staged, media, live, labels, blocked)
        held += [r['id'] for n, r in staged.items() if n not in mapping]
        if mapping:
            mapping = workspace.prepare_working_media(mapping, media)
            store = cache or source_analysis.Cache(source_analysis.CACHE)
        # Words first: the detectors switch this process offline.
        provider = ScriptProviders()
        saved = saved_transcripts() if mapping else {}
        fresh = 0
        said = {name: None if labels[meta['sha256']].get('subject') == 'screen' else hear(media/name, meta['sha256'], provider, Path(tmp), store, saved)
                for name, meta in mapping.items()}
        for name, meta in mapping.items():
            try:
                records, new, _ = source_analysis.collect(media, {name: meta}, store)
                fresh += new
                data = records[name]['analysis']
                label = labels[meta['sha256']]
                if 'seconds' in data:
                    rows.append(dict(evidence_report.row(len(rows)+1, label, data, meta['sha256'], clips[meta['id']] or None),
                                     detail=detail(name, meta, data, label, said[name], clips[meta['id']].get('note', '') if clips[meta['id']] else '')))
            except Exception as exc:
                failed.append(dict(id=meta['id'], why=f'{type(exc).__name__}: {exc}'[:300]))
            save()
    save()
    if mapping:
        print(f'COMPLETED source analysis: {fresh} new, {len(rows)-fresh} reused')
    print(f"COMPLETED measure only: {len(rows)} measured, {len(held)} held, {len(clips)-len(ids)} not in the library, {len(failed)} failed")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--request', type=Path)
    p.add_argument('--output', type=Path)
    p.add_argument('--freeze', nargs=2, metavar=('WEIGHTS', 'OUTPUT'), help='Prepare the resale-word detector and print its checksum')
    a = p.parse_args()
    if a.freeze:
        print(freeze(*a.freeze))
        return
    if not a.request or not a.output or a.output.exists():
        p.error('Give a request and a new output path')
    run(a.request, a.output)


if __name__ == '__main__':
    main()
