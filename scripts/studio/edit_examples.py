"""Hand-authored Studio examples. Plan and splice reviewed picture only, offline."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / 'templates/edit_examples'
BIBLE = ROOT / 'config/story_bible.json'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def frame(value):
    return type(value) is int and value >= 0


def catalog():
    groups = {key: {} for key in json.loads(BIBLE.read_text())['content_types']}
    for path in sorted(EXAMPLES.glob('*.json')):
        example = json.loads(path.read_text())
        require(example['category'] in groups and example['id'] == path.stem, path.name)
        require(example['fps'] == 24 and example['steps'], path.name)
        for key in ('source', 'use_when', 'avoid_when', 'treatment'):
            require(filled(example[key]), key)
        seen = set()
        for step in example['steps']:
            name = step['id']
            require(re.fullmatch('[a-z][a-z_0-9]*', name) and name not in seen, name)
            seen.add(name)
            require(filled(step['direction']) and filled(step['technique']), name)
            require(step['technique'] != 'chat_bubbles', 'Reconstructed messages retired')
            require(step['requires'] and all(map(filled, step['requires'])), name)
            require(frame(step.get('repeat', 1)) and step.get('repeat', 1) > 0, name)
            for prefix in ('', 'before_'):
                size = step.get(prefix + 'frames', step['frames'])
                check_cues(size, step.get(prefix + 'cues', step.get('cues', {})), name)
        groups[example['category']][path.stem] = example
    return groups


def check_cues(size, cues, name):
    require(frame(size) and size > 0, name + ' needs positive frames')
    require(isinstance(cues, dict) and all(filled(k) and frame(v) and v < size
                                           for k, v in cues.items()), name + ' cue outside shot')


def expand(example, omit=(), repeats=None):
    groups = {s['optional'] for s in example['steps'] if 'optional' in s}
    require(set(omit) <= groups, 'Unknown optional group')
    repeatable = {s['id'] for s in example['steps'] if 'repeat' in s}
    require(set(repeats or {}) <= repeatable, 'Unknown repeating step')
    if example['treatment'] == 'sourcing_run' and 'comparison' in repeatable:
        finds = sum((repeats or {}).get(s['id'], s.get('repeat', 1)) for s in example['steps']
                    if s['id'] in ('comparison', 'joke', 'retail_sold') and s.get('optional') not in omit)
        require(finds >= 2, 'Single find needs a different treatment')
    for step in example['steps']:
        if step.get('optional') in omit:
            continue
        name = step['id']
        count = (repeats or {}).get(name, step.get('repeat', 1))
        require(frame(count) and count > 0, 'Use at least one ' + name)
        for index in range(count):
            yield (f'{name}.{index + 1}' if 'repeat' in step else name), step


def revise(example, changes):
    """Make a separately named timing variant only from explicit, shareable corrections."""
    require(set(changes) == {'id', 'source', 'changes'} and filled(changes['source']),
            'Use a public reference and named corrections only')
    require(re.fullmatch('[a-z][a-z_0-9]*', changes['id']) and changes['id'] != example['id'] and
            not (EXAMPLES / (changes['id'] + '.json')).exists(), 'Choose a fresh example ID')
    variant = deepcopy(example)
    variant.update(id=changes['id'], before=example['id'], source=changes['source'])
    steps = {s['id']: s for s in variant['steps']}
    require(changes['changes'] and set(changes['changes']) <= steps.keys(), 'Unknown or empty change')
    for step in steps.values():
        for key in ('before_frames', 'before_cues', 'before_direction'):
            step.pop(key, None)
    for name, patch in changes['changes'].items():
        require(set(patch) <= {'frames', 'cues', 'direction'} and filled(patch.get('direction')),
                name + ' needs a reusable instruction explaining the edit')
        step = steps[name]
        for field, value in patch.items():
            step['before_' + field] = step.get(field, {})
            step[field] = value
        check_cues(step['frames'], step.get('cues', {}), name)
        if step.get('retime'):
            require(step.get('cues'), name + ' requires real cues')
    return variant


def sheet(example, omit=(), repeats=None):
    slots = {}
    for name, step in expand(example, omit, repeats):
        slots[name] = dict(direction=step['direction'], frames=step['frames'],
                           cues=deepcopy(step.get('cues', {})), src='', start=None, reviewed_end=None,
                           evidence={k: '' for k in step['requires']}, decision='')
    return dict(example=example['id'], category=example['category'], omit=list(omit),
                repeats=repeats or {}, slots=slots)


def timeline(example, inputs=None, before=False):
    """Reference times are relative to each step. Only explicit inputs create a preview plan."""
    require(not before or (inputs is None and 'before' in example), 'No earlier reference')
    opts = {}
    if inputs is not None:
        require(inputs['example'] == example['id'] and inputs['category'] == example['category'],
                'Wrong example or category')
        opts = dict(omit=inputs['omit'], repeats=inputs['repeats'])
    steps = list(expand(example, **opts))
    if inputs is not None:
        require(set(inputs['slots']) == {name for name, _ in steps}, 'Missing or extra shots')
    shots = []
    cursor = 0
    for name, step in steps:
        size, cues = step['frames'], step.get('cues', {})
        shot = dict(id=name, technique=step['technique'], direction=step['direction'])
        if before:
            shot['direction'] = step.get('before_direction', step['direction'])
            size, cues = step.get('before_frames', size), step.get('before_cues', cues)
        if inputs is not None:
            slot = inputs['slots'][name]
            src, start, end = slot['src'], slot['start'], slot['reviewed_end']
            require(filled(src) and Path(src).name == src and '\\' not in src and
                    Path(src).suffix.lower() in ('.mp4', '.mov', '.mkv'), name + ' source')
            require(frame(start) and frame(end), name + ' needs a reviewed interval')
            require(all(filled(slot['evidence'].get(k)) for k in step['requires']),
                    name + ' missing evidence')
            require(filled(slot['decision']), name + ' needs a manual edit decision')
            if step.get('retime'):
                require(set(slot['cues']) == set(cues), name + ' needs each real cue')
                size, cues = slot['frames'], slot['cues']
                marks = [cues[key] for key in step['cues']]
                require(all(frame(v) for v in marks) and marks == sorted(set(marks)),
                        name + ' cue order')
            else:
                require((size, cues) == (slot['frames'], slot['cues']), name + ' needs a new revision')
            check_cues(size, cues, name)
            require(start + size <= end, name + ' exceeds reviewed interval')
            shot.update(src=src, source_frame=start, decision=slot['decision'],
                        evidence=slot['evidence'])
        shot.update(start=cursor, end=cursor + size,
                    cues={k: cursor + offset for k, offset in cues.items()})
        shots.append(shot)
        cursor += size
    return dict(example=example['id'], category=example['category'], fps=24, frames=cursor,
                mode='reference' if inputs is None else 'private_preview', publish=False, shots=shots)


def probe(path, fps=24):
    data = subprocess.check_output([
        'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames',
        '-show_entries', 'stream=nb_read_frames,r_frame_rate,avg_frame_rate,width,height',
        '-of', 'json', str(path)])
    stream = json.loads(data)['streams'][0]
    require(stream['r_frame_rate'] == stream['avg_frame_rate'] == f'{fps}/1',
            f'Prepare constant {fps} fps picture before trimming')
    require(stream['width'] * 16 == stream['height'] * 9, 'Prepare vertical 9 by 16 picture')
    return int(stream['nb_read_frames'])


def preview(plan, media, output):
    """Assemble editor-prepared shots without Studio's 30-frame snapping or any audio."""
    require(plan['mode'] == 'private_preview', 'Bind a private sheet first')
    require(output.suffix == '.mp4' and not output.exists(), 'Choose a fresh .mp4')
    paths = {}
    filters, joins = [], []
    for i, shot in enumerate(plan['shots']):
        path = media / shot['src']
        require(path.is_file() and not path.is_symlink(), 'Missing local picture ' + shot['id'])
        if path not in paths:
            paths[path] = probe(path)
        start = shot['source_frame']
        end = start + shot['end'] - shot['start']
        require(end <= paths[path], shot['id'] + ' source too short')
        filters.append(f'[{i}:v]trim=start_frame={start}:end_frame={end},setpts=N/(24*TB),'
                       f'scale=450:800,setsar=1,format=yuv420p[v{i}]')
        joins.append(f'[v{i}]')
    filters.append(''.join(joins) + f'concat=n={len(joins)}:v=1:a=0[out]')
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        dest = Path(tmp) / 'preview.mp4'
        cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-filter_complex_threads', '2']
        for shot in plan['shots']:
            cmd += ['-threads', '1', '-i', str(media / shot['src'])]
        subprocess.run(cmd + ['-filter_complex', ';'.join(filters), '-map', '[out]', '-an',
                               '-c:v', 'libx264', '-crf', '16', '-r', '24', str(dest)], check=True)
        require(probe(dest) == plan['frames'], 'Preview length differs from plan')
        output.hardlink_to(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    actions.add_parser('list')
    new = actions.add_parser('sheet')
    new.add_argument('--omit', action='append', default=[])
    new.add_argument('--repeat', nargs=2, action='append', default=[], metavar=('STEP', 'COUNT'))
    ref = actions.add_parser('reference')
    ref.add_argument('--before', action='store_true')
    revision = actions.add_parser('revise')
    revision.add_argument('example')
    revision.add_argument('corrections', type=Path)
    for sub in (new, ref):
        sub.add_argument('example')
    plan = actions.add_parser('plan')
    plan.add_argument('input', type=Path)
    plan.add_argument('--preview', type=Path, help='Fresh silent MP4 beside local prepared picture')
    args = parser.parse_args()
    groups = catalog()
    index = {k: v for group in groups.values() for k, v in group.items()}
    if args.action == 'list':
        result = {k: {n: e['use_when'] for n, e in g.items()} for k, g in groups.items()}
    elif args.action == 'revise':
        result = revise(index[args.example], json.loads(args.corrections.read_text()))
    elif args.action == 'plan':
        data = json.loads(args.input.read_text())
        result = timeline(index[data['example']], data)
        if args.preview:
            preview(result, args.input.resolve().parent, args.preview)
    elif args.action == 'reference':
        result = timeline(index[args.example], before=args.before)
    else:
        result = sheet(index[args.example], args.omit, {k: int(v) for k, v in args.repeat})
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (KeyError, TypeError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f'Edit held: {exc}')
