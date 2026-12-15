"""Private, replayable day and item index. A visual match never grants sale or publishing rights."""
import base64
from collections import defaultdict
from datetime import datetime
import json
import math
import re
from pathlib import Path
import subprocess
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image, ImageOps

from video_api import ROOT, file_hash, fingerprint, need
from video_labels import crop_ok
from video_timeline import STILLS, blocks, memberships, still_time

PT = ZoneInfo('America/Los_Angeles')


def describe(rgb):
    import cv2
    cv2.setNumThreads(1)
    height, width = rgb.shape[:2]
    small = cv2.resize(rgb, (384, max(1, round(height * 384 / width))))
    keys, desc = cv2.SIFT_create(nfeatures=700, contrastThreshold=.02).detectAndCompute(
        cv2.cvtColor(small, cv2.COLOR_RGB2GRAY), None)
    if desc is None:
        return None
    hsv = cv2.cvtColor(cv2.resize(rgb,(128,192)),cv2.COLOR_RGB2HSV)
    vivid = hsv[(hsv[:,:,1]>104)&(hsv[:,:,2]>80)]
    hues = np.bincount((vivid[:,0].astype(int)+5)%180//10,minlength=18)
    color = (hues / max(1,len(vivid))).round(4) if len(vivid)>3000 else np.zeros(18)
    return dict(color=color.tolist(), points=[list(map(round, k.pt)) for k in keys],
                features=base64.b64encode(desc.astype('uint8').tobytes()).decode())


def compare(a, b):
    """Local features with ratio and geometry checks. Return evidence, never an identity."""
    import cv2
    if not a or not b or min(len(a['points']), len(b['points'])) < 8:
        return 0
    def unpack(row):
        return np.frombuffer(base64.b64decode(row['features']), dtype='uint8').reshape(-1,128)
    pairs = cv2.BFMatcher().knnMatch(unpack(a), unpack(b), k=2)
    good = {m.trainIdx:m for m,n in pairs if m.distance < .76*n.distance}
    if len(good)<8:
        return 0
    x = np.float32([a['points'][m.queryIdx] for m in good.values()])
    y = np.float32([b['points'][i] for i in good])
    transform, mask = cv2.estimateAffinePartial2D(x, y, ransacReprojThreshold=6)
    if transform is None or mask.sum()<8:
        return 0
    if min(np.linalg.norm(np.ptp(p[mask.ravel()>0],axis=0)) for p in (x,y)) < 25:
        return 0
    return int(mask.sum())


def sample(path, seconds=None):
    if seconds is None:
        if path.suffix.lower() in ('.heic','.heif'):
            converted = path.with_suffix('.converted.jpg')
            subprocess.run(['heif-convert',str(path),str(converted)],check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45)
            path = converted
        with Image.open(path) as im:
            return [(0, describe(np.asarray(ImageOps.exif_transpose(im).convert('RGB'))))]
    import cv2
    video = cv2.VideoCapture(str(path))
    try:
        result = []
        for second in sorted(set([0, 1] + [int(i*seconds/6) for i in range(1,6)])):
            if second >= seconds:
                continue
            video.set(cv2.CAP_PROP_POS_MSEC, second*1000)
            ok, frame = video.read()
            if ok:
                result.append((second,describe(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))))
        return result
    finally:
        video.release()


def palette(a, b):
    if not a or not b:
        return 0
    x,y = np.asarray(a['color']),np.asarray(b['color'])
    if min(np.sum(x>.06),np.sum(y>.06)) < 3:
        return 0
    score = np.sqrt(x*y).sum()
    return round(float(score),3) if score>=.93 else 0


def visual_links(features, known=None, checkpoint=lambda: None):
    """Only compare pairs affected by new media. One receipt per unordered pair."""
    previous = known or {}
    links = {}
    keys = sorted(features)
    for pos, one in enumerate(keys):
        for two in keys[pos+1:]:
            pair = one + '/' + two
            if pair in previous:
                links[pair] = previous[pair]
                continue
            checkpoint()
            best = max(((compare(a,b),t,u) for t,a in features[one] for u,b in features[two]),
                       default=(0,0,0))
            color = max(((palette(a,b),t,u) for t,a in features[one] for u,b in features[two]),
                        default=(0,0,0))
            links[pair] = (['geometry', *best] if best[0] else
                           ['color', *color] if color[0] else None)
    return links


def memory(labels, events, matches, sales, plans=()):
    days, threads, by_id, units = defaultdict(list), defaultdict(list), {}, defaultdict(list)
    source_events, suggestions = defaultdict(list), []
    for digest, item in labels.items():
        for source in item.get('ids', []):
            if source:
                need(by_id.setdefault(source,digest)==digest, 'source changed')
        if item.get('thread'):
            threads[item['thread']].append(digest)
    bindings, confirmed, seen = {}, {}, {}
    for event in events:
        if event['id'] in seen:
            need(seen[event['id']]==event,'event conflict')
            continue
        seen[event['id']] = event
        for unit, fields in event.get('units',{}).items():
            units[unit].append(event['id'])
            slug = fields.get('slug')
            if slug:
                need(bindings.setdefault(slug,unit)==unit and confirmed.setdefault(unit,slug)==slug,
                     'ambiguous inventory link')
        for ref in event.get('media',[]):
            digest = by_id.get(ref['id'])
            if digest:
                source_events[digest].append(dict(event=event['id'],role=ref['role'],unit=ref.get('unit')))
    evergreen, by_object = defaultdict(list), defaultdict(list)
    review = {}
    for digest,item in sorted(labels.items(),key=lambda p: (p[1].get('captured') or 0,p[0])):
        stamp = item.get('captured')
        day = datetime.fromtimestamp(stamp,PT).date().isoformat() if stamp else 'undated'
        subject = item.get('subject')
        for phrase in item.get('objects',[]):
            by_object[phrase].append(digest)
        if item.get('kind')=='video' and not item.get('private',True):
            use = {'coffee':'morning','approach':'approach','road':'travel','rack':'search',
                   'entry':'interior','fresh_rack':'search','storefront':'location_only'}.get(subject)
            # A pan and a tag reveal may share one file. Never offer the whole file
            # if reviewed ranges exist. Previously used shots sort behind fresh ones.
            windows = item.get('windows')
            if windows is None and use:
                review[digest] = 'missing reviewed archive range'
            for shot in windows or []:
                if not shot.get('evergreen'):
                    continue
                if 'windows' in item:
                    need(shot.get('illustrative_only') is True and
                         0 <= shot['start'] < shot['end'] <= item['duration'], 'bad archive window')
                evergreen[shot['use']].append(dict(source=digest, capture_day=day, evidence=False,
                    start=shot.get('start'), end=shot.get('end'), status='review',
                    previous_edits=len(item.get('edit_history',[])), session=item.get('session')))
        if item.get('issue') or item.get('use')=='review':
            review[digest] = item.get('issue','unresolved classification')
        if day == 'undated':
            review.setdefault(digest,'unknown capture day')
        days[day].append(dict(source=digest, captured=stamp, use=item['use'],
                              events=source_events.get(digest,[]),
                              selection='crop_only' if crop_ok(item) else
                              'context_only' if item.get('private',True) else 'review'))
    for shot, hit in matches.items():
        if not hit:
            continue
        a,b = shot.split('/')
        if a in labels and b in labels:
            suggestions.append(dict(sources=[a,b], at_seconds=hit[2:], method=hit[0], score=hit[1],
                                    references=source_events.get(a,[])+source_events.get(b,[]),
                                    status='visual_candidate'))
    # A possible visual match can retrieve prior research, never a price or proof of ownership.
    for suggestion in suggestions:
        related = {labels[k].get('candidate_unit') for k in suggestion['sources']} - {None}
        suggestion['research_events'] = sorted({e for u in related for e in units.get(u, [])})
    verified = {}
    for slug,unit in bindings.items():
        rows = [s for s in sales if s.get('slug')==slug]
        if len(rows)==1 and rows[0].get('date'):
            verified[unit] = {k:rows[0][k] for k in ('date','price','shipping') if k in rows[0]}
    # A plan is a request, never evidence of a completed scene or a sale.
    outlines = []
    for plan in plans:
        day = plan['date']
        for beat in plan['beats']:
            choices = [r for r in days.get(day,[]) if r['use']==beat['use']
                       and r['selection']!='context_only' and r['source'] not in review]
            if beat.get('thread'):
                choices = [r for r in choices if labels[r['source']].get('thread')==beat['thread']]
            if beat.get('unit'):
                choices = [r for r in choices if any(ref['unit']==beat['unit'] and ref['role']=='product'
                           for ref in r['events'])]
            fallback = []
            if not beat.get('unit') and not beat.get('thread') and beat.get('use') in ('morning','arrival','browsing','transition'):
                category = {'arrival':'approach','browsing':'search','morning':'morning','transition':'travel'}[beat['use']]
                fallback = [b for b in evergreen.get(category,[]) if b['capture_day'] < day]
            fallback.sort(key=lambda b: b['previous_edits'])
            outlines.append(dict(date=day, requested=beat, observations=choices, illustrative_only=fallback))
    return dict(capture_groups=blocks(labels), days=days, review=review, intent=list(plans), outlines=outlines, evergreen=evergreen,
                object_leads={k:v for k,v in by_object.items() if len(v)>1},
                copies={k:v['ids'] for k,v in labels.items() if len(v.get('ids',[]))>1},
                labels=labels, events=seen, threads=threads,
                units=units, sales=verified, candidates=suggestions)


def library_stills(d, work, checkpoint):
    """Read the two existing stills folders on the configured business drive only."""
    from video_intake import ROOT_ID, VAULT
    pinned = 'tf,root_folder_id='+ROOT_ID+':'
    if d.root not in ('tf:', pinned):
        return
    for folder in ('Library/Photos','Library/Screenshots'):
        checkpoint()
        entries = json.loads(d.rc('lsjson',d.remote(folder),'-R','--files-only',
                                  '--hash-type','md5','--drive-skip-shortcuts'))
        for row in entries:
            if not row.get('ID'):
                continue
            path = folder+'/'+row['Path']
            need(path not in d.known or d.known[path]['ID']==row['ID'],
                 'ambiguous library photo path')
            d.known[path] = row
    # Drive.warm already covers tf:. The pinned adapter skips that legacy scan.
    # Prefetch only immutable still receipts here. Drive.record verifies each MD5.
    prefix = work+'/visual/stills-v2/'
    receipts = sorted(k[len(prefix):] for k in d.known if k.startswith(prefix)
                      and re.fullmatch(r'[0-9a-f]{32}\.json',k[len(prefix):]))
    if d.root == pinned and receipts:
        checkpoint()
        manifest = d.temp/'still-receipts.txt'
        manifest.write_text(''.join(name+'\n' for name in receipts))
        cache = d.temp/'records'/prefix[len(VAULT)+1:]
        d.rc('copy',d.remote(prefix.rstrip('/')),str(cache),'--files-from-raw',str(manifest),
             '--drive-skip-shortcuts','--fast-list','--transfers','8','--retries','1')


def find_context(labels,timeline,screen_hashes,excluded,events,geometry,links):
    """Order observations before filtering pictures. Adjacency never grants edit rights."""
    by_id={i:h for h,r in labels.items() for i in r.get('ids',[]) if i}
    result={}
    confirmations=defaultdict(set)
    owners=defaultdict(set)
    for event in events:
        for ref in event.get('media',[]):
            h=by_id.get(ref.get('id'))
            uid=ref.get('unit')
            if h and uid and ref.get('role')=='product' and uid in event.get('units',{}):
                owners[h].add(uid)
        for uid,u in event.get('units',{}).items():
            if (event.get('evidence') and u.get('acquisition_source') in ('owner','purchase_record')
                    and u.get('acquisition') in ('bought','passed')):
                confirmations[uid].add(u['acquisition'])
    def place(a,b):
        left=timeline.get(a,{}).get('cells',[])
        right=timeline.get(b,{}).get('cells',[])
        if not left or not right:
            return 'unknown'
        return 'nearby' if set(left).intersection(right) else 'different area'
    def kind(h):
        if h in screen_hashes or (labels[h].get('kind')=='video' and labels[h].get('subject')=='screen'):
            return 'screen recording'
        return labels[h].get('kind','unknown')
    def status(h):
        unit=next(iter(owners[h])) if len(owners[h])==1 else None
        if not unit or not confirmations[unit]:
            return 'unconfirmed'
        if len(confirmations[unit])!=1:
            return 'conflicting evidence'
        return 'confirmed bought' if 'bought' in confirmations[unit] else 'confirmed pass'
    for day,groups in blocks(labels)['days'].items():
        for group in groups:
            sources=[h for h in group['sources'] if h not in excluded and
                     timeline.get(h,{}).get('basis')!='export']
            for i,h in enumerate(sources):
                stamp=labels[h]['captured']
                neighbors=[]
                for k in sources[max(0,i-4):i+5]:
                    if k==h:
                        continue
                    delta=labels[k]['captured']-stamp
                    neighbors.append(dict(source=k,kind=kind(k),offset_seconds=delta,
                                          place=place(h,k),scope='context_only'))
                result[h]=dict(kind=kind(h),day=day,neighbors=neighbors,related=[],
                               acquisition=status(h),scope='context_only')
    def connect(a,b,method):
        if a not in result or b not in result or a==b:
            return
        if labels[a]['captured']>labels[b]['captured']:
            a,b=b,a
        dt=labels[b]['captured']-labels[a]['captured']
        overlap=owners[a] and owners[b] and owners[a]!=owners[b]
        if overlap:
            return
        result[a]['related'].append(dict(source=b,method=method,offset_seconds=dt,place=place(a,b)))
        result[b]['related'].append(dict(source=a,method=method,offset_seconds=-dt,place=place(a,b)))
        # A follow-up must show the item outside or in the car. A later timestamp,
        # a location change, a search or matching store fixtures cannot establish a purchase.
        find=labels[a].get('setting')=='in_store' or labels[a].get('editorial_purpose')=='hunt_broll'
        outside=labels[b].get('setting') in ('car','outside_store')
        if (0<dt<=6*3600 and find and outside and kind(b)=='photo' and kind(a) in ('video','photo')
                and not labels[a].get('private',True) and not labels[b].get('private',True)
                and status(a)==status(b)=='unconfirmed'
                and (method=='same item' or
                     (labels[a].get('candidate_unit') and labels[a].get('candidate_unit')==labels[b].get('candidate_unit')))):
            result[a]['acquisition']='likely bought'
            result[b]['acquisition']='likely bought'
    units=defaultdict(list)
    for h in result:
        if len(owners[h])==1:
            units[next(iter(owners[h]))].append(h)
    for seq in units.values():
        for a,b in zip(seq,seq[1:]):
            connect(a,b,'same item')
    for pair,match in sorted(geometry.items()):
        if match and match[0]=='geometry' and match[1]>=14:
            connect(*pair.split('/'),'visual lead')
    for h,rows in links.items():
        for k in sorted({r['reference'] for r in rows if r.get('stable')}):
            connect(h,k,'frame match')
    return result


def record_memory(d, work, reviewed, observations, anchors=None, timeline=None, activity=None,
                  candidates=None, checkpoint=lambda: None):
    """Incrementally cache local features. Keep originals and review records immutable."""
    checkpoint()
    labels = dict(observations)
    for digest, label in reviewed.items():
        prior = labels.get(digest,{})
        ids = sorted(set(filter(None, prior.get('ids',[])+label.get('ids',[]))))
        labels[digest] = dict({**prior, **label},ids=ids)
    events, plans, features, failures = [], [], {}, []
    old = {}
    for key in sorted(d.known):
        if key.startswith(work+'/story-events-') and key.endswith('.json'):
            events.extend(d.read_json(key[len(work)+1:])['events'])
        elif key.startswith(work+'/day-plan-') and key.endswith('.json'):
            plans.append(d.read_json(key[len(work)+1:]))
    # Each source stays addressable after a rename. Include the still-photo collection.
    library_stills(d, work, checkpoint)
    original = {row['ID']:k for k,row in d.known.items() if row.get('ID')}
    # Keep all live IDs. Only a verified SHA-256 can join a library still to a
    # phone digest. A phone match keeps its existing review and privacy status.
    hashes = {row.get('ID'):row.get('Hashes',{}).get('md5') for row in d.known.values()}
    md5_index = {hashes[i]:k for k,label in labels.items() for i in label.get('ids',[]) if i and hashes.get(i)}
    for key,meta in sorted(d.known.items()):
        if key.startswith(work+'/') or not meta.get('ID'):
            continue
        suffix = Path(key).suffix.lower()
        if suffix not in STILLS or not key.startswith(('01_RAW_INTAKE/','Library/Photos/', 'Library/Screenshots/')):
            same = md5_index.get(meta.get('Hashes',{}).get('md5'))
            if same:
                ids = labels[same].setdefault('ids',[])
                if meta['ID'] not in ids:
                    ids.append(meta['ID'])
            continue
        md5 = meta['Hashes']['md5']
        cache_key = 'visual/stills-v2/'+md5+'.json'
        checkpoint()
        cached = d.read_json(cache_key)
        if not cached:
            path = d.fetch(key,d.temp/(md5+suffix))
            captured, basis = still_time(path)
            cached = dict(sha256=file_hash(path), captured=captured, basis=basis)
            d.put_json(cache_key,cached)
        h = cached['sha256']
        need(re.fullmatch('[0-9a-f]{64}',h), 'bad still digest')
        screen = suffix=='.png' or key.startswith('Library/Screenshots/')
        label = labels.setdefault(h,dict(ids=[],use='review',private=screen or h in (timeline or {}),
                            kind='screenshot' if screen else 'photo',captured=cached['captured']))
        label['ids'] = sorted(set(label.get('ids',[])+[meta['ID']]))
        if screen:
            label['private'] = True
    # Group every source before expensive matching. Only an undelivered edit and
    # the stills/research in its own capture block can affect this run's cuts.
    selectable = set(labels)
    for h, row in (timeline or {}).items():
        prior = labels.get(h, dict(use='review', private=True, kind=row['kind'], ids=[]))
        stamp = row['captured'] if row['captured'] is not None else prior.get('captured')
        labels[h] = dict(prior, captured=stamp, time_basis=row['basis'],
                         ids=sorted(set(filter(None, prior.get('ids', []) + row['ids']))))
        if row['kind'] in ('photo','screenshot'):
            hint = getattr(d,'phone_labels',{}).get(h)
            if row['kind']=='screenshot' or (hint and (hint.get('private',True) or
                                                      hint.get('kind')=='screenshot')):
                labels[h]['private'] = True
    membership = memberships(blocks(labels))
    if candidates is not None:
        active = {membership[h] for h in candidates if h in membership}
        selectable = {h for h in selectable if h in candidates or
                      (membership.get(h) in active and
                       (labels[h].get('kind') != 'video' or labels[h].get('use') == 'research'))}
    visual_labels = {h:labels[h] for h in sorted(selectable)}
    for digest,item in visual_labels.items():
        checkpoint()
        if item.get('private') or item.get('kind')=='screenshot':
            continue
        name = 'visual/v1/'+digest+'.json'
        try:
            data = d.read_json(name)
            if data is None:
                key = next((original[v] for v in item.get('ids',[]) if v in original),None)
                if not key:
                    continue
                path = d.fetch(key,d.temp/(digest+'.original'+Path(key).suffix.lower()))
                need(file_hash(path)==digest,'visual source changed')
                seconds = None
                if item['kind']=='video':
                    seconds = float(subprocess.check_output(['ffprobe','-v','error','-show_entries',
                        'format=duration','-of','csv=p=0',str(path)],timeout=30))
                data = sample(path,seconds)
                need(data,'no visual samples')
                d.put_json(name,data)
                path.unlink()
            features[digest] = data
        except Exception:
            failures.append(digest)
    # One immutable comparison cache per source set. New sources reuse old pair scores.
    cache = 'visual/pairs/'+fingerprint(sorted(features))+'.json'
    hits = d.read_json(cache)
    if hits is None:
        previous = [k for k in d.known if k.startswith(work+'/visual/pairs/')]
        if previous and features:
            newest = max(previous,key=lambda k:d.known[k].get('ModTime',''))
            old = d.read_json(newest[len(work)+1:])
        hits = visual_links(features, old, checkpoint)
        d.put_json(cache,hits)
    sales = json.loads((ROOT/'src/data/recent-sales.json').read_text())['sales']
    result = memory(labels, events, hits, sales, plans)
    if activity is not None:
        for h, group in memberships(result['capture_groups']).items():
            activity[h] = (group, labels[h]['captured'])
    from video_moments import connect, choose, matrix
    # Unlinked historical research is private context, never a required match source.
    for h, row in list(visual_labels.items()):
        if (row.get('use') == 'research' and row.get('private')
                and not any(i in original for i in row.get('ids', []))):
            result['review'][h] = 'unlinked research'
            del visual_labels[h]
    links,_=connect(d,visual_labels,original,features,events,checkpoint, membership)
    result['moment_index']=matrix(labels,events,links)
    result['match_ranges']=links
    if getattr(d,'story_context',False):
        excluded={h for h,k in d.intents.items() if k=='exclude_test'}
        d.find_context=find_context(labels,timeline or {},getattr(d,'screen_digests',set()),
                                    excluded,events,hits,links)
        result['find_context']=d.find_context
        result['location_summary']=dict(tagged=sum(bool(r.get('cells')) for r in (timeline or {}).values()),
                                         scanned=sum('cells' in r for r in (timeline or {}).values()))
    result['cut_targets']={k:target for k,hits in links.items()
        if (target:=choose(labels[k],hits,math.floor(labels[k]['duration']*30)))}
    if anchors is not None and not failures:
        anchors.update(result['cut_targets'])
    result['incomplete_visual_sources'] = failures
    key = 'day-memory/'+fingerprint(result)+'.json'
    if work+'/'+key not in d.known:
        d.put_json(key,result)
    need(not failures,'visual samples incomplete')
    return 'memory'
