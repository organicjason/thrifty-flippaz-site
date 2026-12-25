"""What the Director may cut from: measured footage, not the contact-sheet label.

The label model sees one small frame per second and none of the measurements.
Its answer is kept as a note with its own time ranges. It cannot hold an
original, shorten it or decide its use. Jay's reviewed labels, screens, test
exclusions and sensitive seconds keep their existing authority. Only privacy removes footage here.
"""
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from video_labels import measured_row
from video_tools import sensitive_text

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
    """Whole original minus sensitive seconds. Quality is each module's own question (suitability.py)."""
    end = data['seconds']
    out, at = [], 0.
    for a, b in ((c, c+1) for c in cut):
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


def hear_private(policy, data, segments):
    """A phone or account number said out loud is cut like one on screen, for footage opened by measurement."""
    said = {c for s in segments if s.get('semantic_status') == 'private_detail_removed'
            for c in range(int(s['start_ms']/1000), min(math.ceil(data['seconds']), math.ceil(s['end_ms']/1000)))}
    if not policy or policy.get('access') != 'measured' or not said:
        return policy
    cut = sorted(said | set(policy['sensitive_seconds']))
    measured = [dict(start=a, end=b, use=OPEN_USE, evergreen=False, access='measured') for a, b in measured_ranges(data, cut)]
    if not measured:
        return None
    return dict(policy, sensitive_seconds=cut, windows=measured+[w for w in policy['windows'] if w.get('access') != 'measured'])


def check_private(src, data, start, end):
    """Last look before render and again at seal, straight from the saved reading, not from the plan."""
    if src.get('policy', {}).get('access') != 'measured':
        return
    found = data.get('sensitive_text') or sensitive_text.from_saved_words(data.get('text', []), data['seconds'])
    if any(start < c+1 and end > c for c in set(found['seconds']) | set(src['policy'].get('sensitive_seconds') or [])):
        raise ValueError('Final shot covers a sensitive second')
