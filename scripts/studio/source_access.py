"""What the Director may cut from: measured footage, not the contact-sheet label.

The label model sees one small frame per second and none of the measurements.
Its answer is kept as a note with its own time ranges. It cannot hold an
original, shorten it or decide its use. Jay's reviewed labels, screens, test
exclusions and sensitive seconds keep their existing authority.
"""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from video_labels import measured_row
from video_tools import sensitive_text

FLAT = 1.0          # variance of Laplacian on the saved grid; black or featureless frames
MIN_SECONDS = .25
OPEN_USE = 'review'
# Pieces that show the moment without claiming an item, price or sale.
OPEN_PIECES = ('hook', 'title_card', 'footage', 'callout', 'gag_card', 'sticker', 'signoff')


def sensitive(row, data):
    """Text reader and label both add cuts. Neither can remove the other's."""
    found = data.get('sensitive_text') or sensitive_text.from_saved_words(data.get('text', []), data['seconds'])
    cut = set(found['seconds']) | set(row.get('sensitive_seconds') or [])
    return sorted(cut), found['possible'], found['status']


def measured_ranges(data, cut):
    """Whole original minus sensitive seconds and flat frames. Blur, stillness and silence stay usable."""
    end = data['seconds']
    blocked = [(c, c+1) for c in cut]
    blocked += [(i/2, (i+1)/2) for i, v in enumerate(data['sharp']['series']) if v < FLAT]
    out, at = [], 0.
    for a, b in sorted(blocked):
        if a-at >= MIN_SECONDS:
            out.append((at, min(a, end)))
        at = max(at, b)
    if end-at >= MIN_SECONDS:
        out.append((at, end))
    return out


def open_policy(policy, row, data):
    """Widen a model-labeled original to everything measured. None means no measurements to rely on."""
    if row.get('origin') != 'vision':
        return policy
    if data is None:
        return None if measured_row(row) else policy
    cut, possible, status = sensitive(row, data)
    windows = [dict(start=a, end=b, use=OPEN_USE, evergreen=False, access='measured')
               for a, b in measured_ranges(data, cut)]
    if not windows:
        return None
    # The label's own ranges stay, unchanged, as named suggestions on top of the open footage.
    return dict(policy, windows=windows+list(row.get('windows') or []), sensitive_seconds=cut,
                access='measured', sensitive_check=status, possible_number_seconds=possible,
                label_note=row.get('hold_reason') or 'label is a suggestion')


def total(ranges):
    merged = []
    for a, b in sorted(ranges):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(b, merged[-1][1])
        else:
            merged.append([a, b])
    return sum(b-a for a, b in merged)


def compare(labels, analysis, inputs):
    """Old label gate against measured access on the same saved receipts. Counts only, no names or text."""
    from evidence import moments
    rows = []
    for n, (name, meta) in enumerate(inputs.items(), 1):
        data = analysis[name]['analysis']
        if 'seconds' not in data:
            continue
        row = labels.get(meta['sha256'], {})
        old = [] if not row or measured_row(row) else [(w['start'], w['end']) for w in row.get('windows') or [dict(start=0, end=data['seconds'])]]
        policy = open_policy(dict(windows=row.get('windows')), row, data) if row else None
        new = [(w['start'], w['end']) for w in (policy or {}).get('windows') or []] or old
        found = moments(data)
        seen = lambda ranges: sum(any(a*1000 < m['end_ms'] and b*1000 > m['start_ms'] for a, b in ranges) for m in found)
        rows.append(dict(clip=n, seconds=round(data['seconds'], 2), held_before=not old, usable_before=round(total(old), 2),
                         usable_now=round(total(new), 2), moments=len(found), moments_visible_before=seen(old),
                         moments_visible_now=seen(new), cut_seconds=len((policy or {}).get('sensitive_seconds') or []),
                         sensitive_check=(policy or {}).get('sensitive_check', 'reviewed label')))
    return rows


def main():
    p = argparse.ArgumentParser(description=compare.__doc__)
    for name in ('labels', 'analysis', 'inputs'):
        p.add_argument('--'+name, type=Path, default=Path(f'studio-{name}.json'))
    a = p.parse_args()
    rows = compare(json.loads(a.labels.read_text())['labels'], json.loads(a.analysis.read_text()), json.loads(a.inputs.read_text()))
    for r in rows:
        print(json.dumps(r))
    keys = ('seconds', 'usable_before', 'usable_now', 'moments', 'moments_visible_before', 'moments_visible_now')
    print('TOTAL', json.dumps({k: round(math.fsum(r[k] for r in rows), 2) for k in keys}))


if __name__ == '__main__':
    main()
