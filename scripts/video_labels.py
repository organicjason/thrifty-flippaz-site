"""Shot-level labels. Editorial uses and the series assigned to an edit are separate."""
import math
import json
import re

from video_api import BIBLE, fingerprint, need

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
VERSION = 3
SCREEN_USES = {'private','research','buyer_message','account_check','automation'}
# A mixed source may contain a rack search followed by one specific tag.
RANGE_USES = {'approach':{'approach'}, 'storefront':{'location_only'}, 'entry':{'interior'},
              'rack':{'search'}, 'fresh_rack':{'rollout','search'}, 'inspection':{'search','denim_patch','inspection'},
              'road':{'travel'}, 'coffee':{'morning'}}
HUNT_RANGES = {'rollout','approach','location_only','interior','search'}

# Capability groupings preserve exact source use; never treat them as identical actions.
ARCHIVE_USES = {'arrival':('approach','location_only','interior'),
                'browsing':('search','rollout'),'morning':('morning',),
                'transition':('travel',)}
VFX_USE_GROUP = {'inspection':'inspection','identification':'inspection',
                 'denim_patch':'inspection','arrival':'place_context',
                 'approach':'place_context','location_only':'place_context',
                 'interior':'place_context'}

# Existing contact-sheet classifier vocabulary. These are visual hypotheses,
# not new editorial uses, permissions, verified interaction or material physics.
VISUAL_ACTIONS=('unknown','walking','reaching','grasping','holding','lifting','lowering',
                'placing','turning','opening','closing','browsing','reading','pointing',
                'carrying','packing','cleaning','stationary','other_visible')
VISUAL_RELATIONS=('unknown','near','overlapping','held_candidate','on_candidate',
                  'inside_candidate','attached_candidate')
VISUAL_MATERIALS=('unknown','concrete','asphalt','wood','metal','glass','plastic',
                  'fabric','leather','tile','paper','stone','cardboard','other_visible')

def checked_visual(value):
    if not isinstance(value,dict) or not {'action','relation','participants','material'}<=set(value)<= {'action','relation','participants','material','material_region'}:
        return None
    if value['action'] not in VISUAL_ACTIONS or value['relation'] not in VISUAL_RELATIONS or value['material'] not in VISUAL_MATERIALS:
        return None
    terms=value['participants']
    if not isinstance(terms,list) or len(terms)>2 or any(not isinstance(t,str) or not re.fullmatch('[a-z][a-z -]{1,32}',t) for t in terms):
        return None
    if value['relation']!='unknown' and len(terms)!=2:return None
    region=value.get('material_region','unknown')
    if region not in ('unknown','lower_center_patch') or (value['material']=='unknown' and region!='unknown'):return None
    return dict(action=value['action'],relation=value['relation'],participants=terms,material=value['material'],
                **({'material_region':region} if 'material_region' in value else {}))


def moment_use(moment):
    """An indexed authorization rewrite must not erase the observed action."""
    return moment.get('indexed_use',moment.get('use'))



def number(n):
    return type(n) in (int,float) and math.isfinite(n)


def valid_windows(subject, windows, duration):
    if not isinstance(windows,list) or not windows or not number(duration) or duration<=0:
        return False
    last = 0
    for w in windows:
        if not isinstance(w,dict) or not isinstance(w.get('use'),str):
            return False
        a,b = w.get('start'), w.get('end')
        if (w['use'] not in RANGE_USES.get(subject,{USES[subject]}) or
                not number(a) or not number(b) or not last<=a<b<=duration or
                type(w.get('evergreen')) is not bool):
            return False
        if 'visual_candidate' in w and checked_visual(w['visual_candidate']) is None:return False
        if w['evergreen'] and (w.get('illustrative_only') is not True or
                w['use'] not in HUNT_RANGES|{'morning','travel'}):
            return False
        last = b
    return True


def hunt_ranges(label):
    if label.get('private',True) or label.get('subject') not in HUNT_SHOTS:
        return []
    if not valid_windows(label['subject'],label.get('windows'),label.get('duration')):
        return []
    uses=set(HUNT_RANGES)
    sequence=label.get('sequence') or {}
    if label.get('origin')=='reviewed' and sequence.get('series')==HUNT and 'hunt_moment' in sequence.get('roles',[]):
        uses.update(('inspection','denim_patch'))
    return [(w['start'],w['end']) for w in label['windows'] if w['use'] in uses]


def without_seconds(ranges, cut, fps):
    """Remove only the seconds with a readable phone/account number or address (Jay 2026-12-15)."""
    out = []
    for a, b in ranges:
        for c in sorted(cut):
            x, y = math.floor(c*fps), math.ceil((c+1)*fps)
            if y <= a or x >= b:
                continue
            if x > a:
                out.append((a, x))
            a = max(a, y)
        if a < b:
            out.append((a, b))
    return out


def allowed_frames(label, frames, fps, series):
    cut = label.get('sensitive_seconds') or []
    if series != HUNT:
        if not label.get('windows'):return without_seconds([(0,frames)],cut,fps)
        if label.get('private',True) or not valid_windows(label['subject'],label['windows'],label.get('duration')):return []
        # A reviewed non-Hunt sequence keeps only its authorized action intervals.
        if label.get('origin')!='reviewed' or (label.get('sequence') or {}).get('series')!=series:return []
        return without_seconds([(math.ceil(w['start']*fps),min(frames,math.floor(w['end']*fps))) for w in label['windows'] if math.ceil(w['start']*fps)<min(frames,math.floor(w['end']*fps))],cut,fps)
    return without_seconds([(math.ceil(start*fps),min(frames,math.floor(end*fps)))
            for start,end in hunt_ranges(label) if math.ceil(start*fps)<min(frames,math.floor(end*fps))], cut, fps)


def crop_ok(row):
    c = row.get('crop')
    if not (isinstance(c,dict) and row.get('kind')=='video' and row.get('subject')=='screen'
            and row.get('use')=='buyer_message' and row.get('private') is True
            and c.get('reviewed') is True and c.get('source_only') is True):
        return False
    if not all(type(c.get(k)) is int and c[k]>=0 for k in ('x','y','w','h','start_ms','end_ms')):
        return False
    return (all(c[k]%2==0 for k in ('x','y','w','h')) and c['w']>0 and c['h']>0
            and number(row.get('duration')) and c['start_ms']<c['end_ms']<=row['duration']*1000)


# Reasons that mean only "the small model was unsure or answered badly". They say nothing
# against the footage, so Studio measures it instead of losing it (Jay 2026-12-25).
# A screen, a privacy verdict, a conflict with a reviewed hint and a test exclusion are not here.
MODEL_HOLDS = {'low confidence','unrecognized subject','invalid description','no evidence windows',
               'invalid timing','invalid visual candidate','unsupported or overlapping windows',
               'unexpected windows','invalid response','refusal or incomplete','service unavailable'}


def measured_row(row):
    """An original the model could not name. Studio opens it from measurements, never from this row."""
    return (isinstance(row,dict) and row.get('access')=='measured' and row.get('origin')=='vision'
            and row.get('kind')=='video' and row.get('subject')=='unknown' and row.get('private') is False)


def open_to_measurement(label):
    """The row for a clip with no label, or one held only by the model. None keeps every other hold."""
    label = label or {}
    reason = label.get('hold_reason')
    if reason not in MODEL_HOLDS and not (reason is None and label.get('subject','unknown')=='unknown'):
        return None
    row = dict(unknown(),private=False,kind='video',origin='vision',access='measured',
               description='Not named yet. Use the frames and measurements.')
    if reason: row['hold_reason'] = reason
    cut = label.get('sensitive_seconds')
    if isinstance(cut,list) and cut and all(type(c) is int and c>=0 for c in cut):
        row['sensitive_seconds'] = sorted(set(cut))
    return row


def audit_row(row):
    """An invalid record cannot silently become an asset or a fallback."""
    if not isinstance(row,dict):
        return 'malformed'
    s = row.get('subject')
    kind = row.get('kind')
    if not isinstance(s,str) or s not in USES or (s=='unknown' and not measured_row(row)):
        return 'unknown subject'
    if kind not in ('video','photo','screenshot') or type(row.get('private')) is not bool:
        return 'missing kind or privacy'
    if not isinstance(row.get('description'),str) or not 0<len(row['description'].strip())<=160:
        return 'missing visible action'
    if (kind=='screenshot' and s!='screen') or (kind=='photo' and s=='screen'):
        return 'screen type conflict'
    if s=='screen' and not row['private']:
        return 'unprotected screen'
    if row.get('display_rule') is not None:
        rule = ('reviewed_crop_only' if 'crop' in row else 'context_only' if row['private'] else
                'listed_ranges_only' if 'windows' in row else 'review_for_specific_story')
        if row['display_rule'] != rule:
            return 'conflicting display rule'
    if row.get('candidate_unit') and (row.get('sale_slug') or row.get('sequence')):
        return 'unresolved identity'
    if not valid_use(row):
        return 'conflicting use'
    if 'windows' in row and (kind!='video' or not valid_windows(s,row['windows'],row.get('duration'))):
        return 'invalid shot ranges'
    if 'crop' in row and not crop_ok(row):
        return 'invalid crop'
    if row.get('session') and not (isinstance(row['session'],str) and re.fullmatch('[a-z0-9_]{2,60}',row['session'])):
        return 'invalid session'
    return None


def valid_use(row):
    use = row.get('use')
    return (isinstance(use,str) and row.get('editorial_role',use)==use and
            (use in SCREEN_USES if row['subject']=='screen' else use==USES[row['subject']]))


def normalize_rows(rows):
    clean = {}
    for key, row in rows.items():
        reason = audit_row(row)
        if reason:
            clean[key] = dict(unknown(), kind='unknown', issue=reason, ids=[])
        else:
            clean[key] = row
    return clean


def reviewed_labels(drive, work):
    labels = {}
    for path, info in sorted(drive.known.items()):
        if not (path.startswith(work + '/media-labels-') and path.endswith('.json')):
            continue
        need(info['Size'] <= 4000000, 'oversize label file')
        doc = json.loads(drive.rc('cat', drive.remote(path)))
        need(doc['version'] == 1, 'unsupported label file')
        for digest, row in doc['labels'].items():
            need(re.fullmatch(r'[0-9a-f]{64}',digest),'invalid media label')
            need(labels.setdefault(digest, row) == row, 'conflicting media labels')
    return normalize_rows(labels)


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
    if reviewed and 'kind' in answer and audit_row(answer):
        return unknown()
    if not valid_use(answer) or subject=='unknown':
        return unknown()
    if 'windows' in answer and not valid_windows(subject,answer['windows'],answer.get('duration')):
        return unknown()
    if not reviewed and subject in HUNT_SHOTS and 'windows' not in answer:
        return unknown()
    text = answer.get('description')
    if not isinstance(text, str) or not 0 < len(text.strip()) <= 160:
        return unknown()
    label = dict(subject=subject, use=USES[subject], private=answer['private'] or
                 subject in ('screen', 'unknown'), description=text.strip(),
                 origin='reviewed' if reviewed else 'vision')
    if isinstance(answer.get('objects'), list):
        # Model/brand names can contain upper-case characters and numerals.
        # Normalize safe literal terms instead of silently discarding them.
        terms = [' '.join(v.casefold().split()) for v in answer['objects'][:6] if isinstance(v,str)]
        label['objects'] = list(dict.fromkeys(v for v in terms
                                if re.fullmatch('[a-z0-9][a-z0-9 -]{2,48}',v)))
    if 'windows' in answer:
        ranges = [dict(w) for w in answer['windows']]
        if not reviewed:
            for w in ranges:
                w['evergreen'] = False
        label.update(windows=ranges, duration=answer['duration'])
    cut = answer.get('sensitive_seconds')
    if isinstance(cut, list) and cut and all(type(c) is int and c >= 0 for c in cut):
        label['sensitive_seconds'] = sorted(set(cut))
    if reviewed:
        for k in ('use', 'thread', 'crop', 'candidate_unit', 'captured', 'ids', 'sequence', 'sale_slug'):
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
        if sale and label.get('origin')=='reviewed' and label.get('sale_slug')==sale:
            # An exact verified sale is necessary but cannot make every clip a handoff.
            roles = {'packing': ['packing_or_handoff'], 'handoff': ['packing_or_handoff'],
                     'object': ['original_find'], 'inspection': ['original_find'],
                     'tag': ['verified_sale_and_shipping'], 'listing': ['verified_sale_and_shipping']}.get(subject, [])
            if roles:
                series = 'What_Sold'
        elif sale:
            pass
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
        elif hunt_ranges(label):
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
    if label.get('windows') and abs(index['seconds']-label['duration']) > .05:
        label = unknown()
    if index.get('sale_slug') and (not sale or label.get('sale_slug') != index['sale_slug']):
        label = unknown()
    return dict(index, label=label, label_version=VERSION,
                routing=dict(route(label, old['clean'], sale), clear=old['clear']))


def privacy_hold(label):
    """A clip held only because people, faces or names were visible (rule removed by Jay 2026-12-15)."""
    return (isinstance(label,dict) and label.get('hold_reason')=='privacy' and
            label.get('privacy_status') in ('private','uncertain'))


def recheck_state(h, receipt, earlier, sheet):
    """One validation for intake, Studio and history. `earlier` is the label the re-check
    replaces (v3, else v2, else the index label). Returns 'clear', 'held' or 'invalid'."""
    if not (isinstance(receipt,dict) and receipt.get('version')==4 and receipt.get('source')==h
            and receipt.get('sheet')==sheet and privacy_hold(earlier)
            and receipt.get('parent')==fingerprint(earlier) and isinstance(receipt.get('label'),dict)):
        return 'invalid'
    return 'held' if receipt['label'].get('private',True) else 'clear'
