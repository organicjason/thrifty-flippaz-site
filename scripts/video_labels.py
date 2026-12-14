"""Shot-level labels. Editorial uses and the series assigned to an edit are separate."""
import json
import re

from video_api import BIBLE, need

FALLBACK = BIBLE['fallback']
HUNT = 'The_Hunt'
USES = {
    'coffee': 'morning', 'road': 'transition', 'carry': 'transition',
    'storefront': 'arrival', 'approach': 'arrival', 'entry': 'arrival',
    'rack': 'browsing', 'fresh_rack': 'browsing', 'inspection': 'inspection',
    'tag': 'identification', 'object': 'inspection', 'haul': 'processing',
    'storage': 'storage', 'packing': 'fulfillment', 'handoff': 'fulfillment',
    'listing': 'listing', 'cleaning': 'processing', 'work': 'hustle',
    'screen': 'private', 'unknown': 'review'
}
# Only these visible actions are evidence for a shopping sequence.
HUNT_SHOTS = {'storefront', 'approach', 'entry', 'rack', 'fresh_rack', 'inspection'}
OPENERS = {'storefront', 'approach', 'entry', 'rack', 'fresh_rack'}
VERSION = 2


def reviewed_labels(drive, work):
    labels = {}
    for path, info in sorted(drive.known.items()):
        if not (path.startswith(work + '/media-labels-') and path.endswith('.json')):
            continue
        need(info['Size'] <= 4000000, 'oversize label file')
        doc = json.loads(drive.rc('cat', drive.remote(path)))
        need(doc['version'] == 1, 'unsupported label file')
        for digest, row in doc['labels'].items():
            need(re.fullmatch(r'[0-9a-f]{64}', digest) and row['subject'] in USES
                 and type(row['private']) is bool, 'invalid media label')
            need(labels.setdefault(digest, row) == row, 'conflicting media labels')
    return labels


def unknown():
    return dict(subject='unknown', use='review', private=True, description='Needs review', objects=[])


def classify_shot(answer, reviewed=False):
    if not isinstance(answer, dict):
        return unknown()
    subject = answer.get('subject')
    if (not isinstance(subject, str) or subject not in USES
            or type(answer.get('private')) is not bool
            or (not reviewed and answer.get('confidence') != 'high')):
        return unknown()
    text = answer.get('description')
    if not isinstance(text, str) or not 0 < len(text.strip()) <= 160:
        return unknown()
    label = dict(subject=subject, use=USES[subject], private=answer['private'] or
                 subject in ('screen', 'unknown'), description=text.strip(),
                 origin='reviewed' if reviewed else 'vision')
    if isinstance(answer.get('objects'), list):
        label['objects'] = [v for v in answer['objects'][:6] if isinstance(v, str)
                            and re.fullmatch('[a-z][a-z -]{2,48}', v)]
    if reviewed:
        for k in ('use', 'thread', 'crop', 'candidate_unit', 'captured', 'ids', 'sequence'):
            if k in answer:
                label[k] = answer[k]
    if reviewed and answer.get('session'):
        need(re.fullmatch('[a-z0-9_]{2,60}', answer['session']), 'bad outing ID')
        label['session'] = answer['session']
    return label


def route(label, clean, sale=False):
    subject = label['subject']
    series, roles = FALLBACK, []
    if not label['private']:
        if sale:
            # An exact verified sale is necessary but cannot make every clip a handoff.
            roles = {'packing': ['packing_or_handoff'], 'handoff': ['packing_or_handoff'],
                     'object': ['original_find'], 'inspection': ['original_find'],
                     'tag': ['verified_sale_and_shipping'], 'listing': ['verified_sale_and_shipping']}.get(subject, [])
            if roles:
                series = 'What_Sold'
        elif label.get('sequence') and label.get('origin')=='reviewed':
            # Use an explicit reviewed sequence for series requiring evidence beyond the frame.
            seq = label['sequence']
            series = seq['series']
            need(series in BIBLE['series'] and series not in ('What_Sold','Forty_Dollars_Entered_Chat')
                 and BIBLE['series'][series]['seconds'], 'unsupported sequence')
            supported = {beat[2] for beat in BIBLE['series'][series]['beats']}
            need(seq['roles'] and set(seq['roles']) <= supported and
                 re.fullmatch(r'[a-z0-9]{1,28}(?:_[a-z0-9]{1,28}){1,2}',seq['item_slug']),
                 'unsupported sequence role')
            roles = seq['roles']
        elif subject in HUNT_SHOTS:
            series = HUNT
            roles = ['hunt_moment']
            if subject in OPENERS and clean:
                roles.insert(0, 'hunt_opening')
    slug = 'sale_item' if sale else 'shot_' + subject
    if not sale and roles and label.get('sequence') and label.get('origin')=='reviewed':
        slug = label['sequence']['item_slug']
    return dict(series=series, item_slug=slug, focus='center', clean=clean,
                private=label['private'], roles=roles)


def apply_label(index, label, sale):
    # Reinterpret a cached index in memory only. Keep immutable media paths and receipts.
    old = index['routing']
    return dict(index, label=label, label_version=VERSION,
                routing=dict(route(label, old['clean'], sale), clear=old['clear']))
