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
from video_labels import HUNT_SHOTS, crop_ok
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
        sources=[h for group in groups for h in group['sources'] if h not in excluded and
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
        if (dt>0 and result[a]['day']==result[b]['day'] and find and outside and kind(b)=='photo' and kind(a) in ('video','photo')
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


def day_windows(labels, timeline, context, events, phone, intents, hints, candidates, corrections):
    """One capture clock per Pacific day. Keep chronology separate from permission to cut."""
    by_id={i:h for h,r in labels.items() for i in r.get('ids',[]) if i}
    subjects={'coffee':'Morning Grind','rack':'Hunt','entry':'Hunt','fresh_rack':'Hunt',
              'storefront':'Hunt','inspection':'Inspection','approach':'Hunt','haul':'Haul',
              'storage':'Storage','road':'Travel','listing':'Listing','packing':'Packing',
              'handoff':'Handoff','object':'Item photo','tag':'Tag detail','work':'Work'}
    uses={'account_check':'Platform check','buyer_message':'Buyer messages','research':'Research',
          'automation':'Technical','processing':'Processing','fulfillment':'Fulfillment',
          'morning':'Morning Grind','browsing':'Hunt','listing':'Listing','hustle':'Work'}
    days=defaultdict(list)
    evidence=defaultdict(list)
    for event in sorted(events,key=lambda e:e['id']):
        for ref in event.get('media',[]):
            h=by_id.get(ref.get('id'))
            if h and ref.get('sha256',h)==h:
                evidence[h].append(event['id'])
    # An owner correction uses the hash of the last row in the version the owner saw.
    # Late arrivals cannot move the boundary by shifting row numbers.
    stops=set()
    excluded=set()
    joins={}
    assignments={}
    for patch in corrections:
        for h in patch.get('stop_after',[]):
            need(h in labels,'unknown corrected boundary')
            stops.add(h)
        for h in patch.get('exclude',[]):
            need(h in labels,'unknown correction')
            excluded.add(h)
        for h,activity in patch.get('activity',{}).items():
            need(h in labels and isinstance(activity,str) and activity.isprintable()
                 and 0<len(activity)<=48,'invalid activity correction')
            assignments[h]=activity
        for h,key in patch.get('group',{}).items():
            need(h in labels and isinstance(key,str) and re.fullmatch('[a-z0-9_-]{1,48}',key),
                 'invalid group correction')
            joins[h]=key
    for h,r in labels.items():
        stamp=r.get('captured')
        if not isinstance(stamp,(int,float)) or not math.isfinite(stamp) or stamp<=0:
            continue
        dt=datetime.fromtimestamp(stamp,PT)
        day=dt.date().isoformat()
        raw=timeline.get(h,{})
        info=context.get(h,{})
        hint=phone.get(h,{})
        category=uses.get(r.get('use')) or subjects.get(r.get('subject'))
        if not category and not hint.get('issue'):
            category=uses.get(hint.get('use')) or subjects.get(hint.get('subject'))
        purpose=intents.get(h)
        kind=info.get('kind',r.get('kind','unknown'))
        if purpose=='morning_open':
            category='Morning Grind'
        if purpose=='hunt_broll':
            category='Store B-roll'
        chapter=hints.get(h,{}).get('chapter')
        category=assignments.get(h) or category or (chapter.title() if chapter else None)
        skip=purpose=='exclude_test' or h in excluded or raw.get('basis')=='export'
        if skip:
            category='Test footage' if purpose=='exclude_test' else 'Excluded'
        eligible=(not skip and h in candidates and h in timeline and not r.get('private',True) and kind=='video'
                  and not hint.get('private') and not hint.get('issue') and h in context)
        days[day].append(dict(source=h,captured=stamp,time=dt.strftime('%H:%M:%S'),kind=kind,
                activity=category or 'Unclassified',events=sorted(set(evidence[h])),
                location=bool(raw.get('cells')),status='excluded' if skip else
                'candidate' if eligible else 'context',acquisition=info.get('acquisition','unconfirmed')))
    out={}
    for day,rows in sorted(days.items()):
        rows.sort(key=lambda r:(r['captured'],r['source']))
        segments=defaultdict(list)
        part=0
        prev=None
        last_location=None
        for n,r in enumerate(rows,1):
            h=r['source']
            r['number']=n
            if prev in stops:
                part+=1
                last_location=None
            r['part']=part
            a=timeline.get(last_location,{}).get('cells',[])
            b=timeline.get(h,{}).get('cells',[])
            r['place_change']=('unknown' if not a or not b else
                               'nearby' if set(a).intersection(b) else 'different area')
            if r['status']!='excluded':
                if b:
                    last_location=h
                segments[part].append(r)
            prev=h
        windows=[]
        for part,seq in segments.items():
            # A named event can cross hour gaps. An unrelated technical session or explicit
            # end note prevents a later isolated screen from extending the main story.
            seeds=defaultdict(list)
            phases={}
            phase=0
            walk=None
            hunt=None
            for i,r in enumerate(seq):
                h=r['source']
                if r['activity']=='Technical' and (not i or seq[i-1]['activity']!='Technical'):
                    phase+=1
                phases[h]=phase
                # Derive unmarked sequences only from compatible visible actions.
                # A screenshot or still can sit between actions without supplying pixels.
                label=labels[h]
                subject=label.get('subject')
                explicit=h in joins or r['events'] or hints.get(h,{}).get('since') or intents.get(h)
                if explicit or r['activity'] in ('Technical','Work','Storage','Processing','Fulfillment'):
                    walk=hunt=None
                elif r['status']=='candidate':
                    if subject=='road':
                        hunt=None
                        walk=i if r['time']<'12:00:00' else None
                    elif subject=='coffee' and walk is not None and r['time']<'12:00:00':
                        seeds[('activity','morning_open',walk)].extend([walk,i])
                        walk=None
                    elif subject in HUNT_SHOTS:
                        walk=None
                        if (hunt is None or r['place_change']=='different area' or
                                (subject in ('approach','storefront') and
                                 labels[seq[hunt]['source']].get('subject') not in ('storefront','approach')) or
                                (r['captured']-seq[hunt]['captured']>=3600 and
                                 r['place_change']!='nearby' and not label.get('session'))):
                            hunt=i
                        seeds[('activity','hunt',hunt)].append(i)
                    else:
                        walk=hunt=None
                if h in joins:
                    seeds[('owner',joins[h],0)].append(i)
                elif r['events']:
                    for e in r['events']:
                        seeds[('event',e,phase)].append(i)
                elif hints.get(h,{}).get('since'):
                    seeds[('chapter',str(hints[h]['since']),phase)].append(i)
                elif intents.get(h) in ('morning_open','hunt_broll'):
                    seeds[('note',intents[h],phase)].append(i)
            for (basis,key,phase),points in sorted(seeds.items(),key=lambda e:(e[0][0]!='owner',e[1][0])):
                if len(points)<2 and basis not in ('owner','chapter'):
                    continue
                first,last=points[0],points[-1]
                identity=fingerprint([day,part,basis,key,phase])[:16]
                members=[]
                for i in range(first,last+1):
                    r=seq[i]
                    if r.get('sequence') or (i not in points and (r['source'] in joins or
                            (r['events'] and key not in r['events']) or r['activity']=='Technical')):
                        continue
                    # Intervening evidence supplies context. Only shared anchors, a supported
                    # match or a common production role allow a clip to join the actual cut.
                    r['sequence']=identity
                    r['basis']=basis if i in points else 'between'
                    if r['basis']=='between':
                        # Time alone never grants eligibility. Keep an already cleared
                        # action when both event anchors show the same outing.
                        def same_hunt(other):
                            item=labels[other['source']]
                            return (other['status']=='candidate' and
                                    item.get('subject') in HUNT_SHOTS and
                                    item.get('origin') in ('vision','reviewed') and
                                    item.get('session')==labels[r['source']].get('session') and
                                    bool(item.get('windows')) and not item.get('private',True))
                        anchors=[j for j in points if same_hunt(seq[j])]
                        left=max((j for j in anchors if j<i),default=None)
                        right=min((j for j in anchors if j>i),default=None)
                        if (basis=='event' and same_hunt(r) and left is not None and right is not None
                                and all(seq[j]['place_change']!='different area' for j in range(left+1,right+1))
                                and set(timeline[seq[left]['source']].get('cells',[])).intersection(
                                    timeline[r['source']].get('cells',[]),timeline[seq[right]['source']].get('cells',[]))):
                            r['basis']='activity'
                        else:
                            r['status']='context'
                    members.append(r['number'])
                if members:
                    windows.append(dict(id=identity,basis=basis,key=key,rows=members))
            for i,r in enumerate(seq):
                if r.get('sequence'):
                    continue
                h=r['source']
                related={x['source'] for x in context.get(h,{}).get('related',[])
                         if x['method'] in ('same item','frame match')}
                prior=next((x for x in reversed(seq[:i]) if x['source'] in related and
                            x['activity']!='Technical' and x.get('sequence') and
                            phases[x['source']]==phases[h]),None)
                previous=seq[i-1] if i else None
                # Unanchored adjacent activities are descriptive context only.
                if r['status']=='candidate' and not prior:
                    previous=None
                if (not prior and previous and r['activity']==previous['activity'] and
                    r['activity']!='Unclassified' and r['place_change']!='different area' and
                    not r['events'] and not previous['events'] and previous.get('basis')=='activity'):
                    prior=previous
                if prior and not r['events'] and r['activity']!='Technical' and not (r['status']=='candidate' and prior.get('basis')=='between'):
                    r['sequence']=prior['sequence']
                    r['basis']='match' if related and prior['source'] in related else 'activity'
                    next(w for w in windows if w['id']==r['sequence'])['rows'].append(r['number'])
                else:
                    r['sequence']=fingerprint([day,part,h])[:16]
                    r['basis']='activity'
                    windows.append(dict(id=r['sequence'],basis='activity',key=r['activity'],rows=[r['number']]))
            for w in windows:
                w['rows'].sort()
        out[day]=dict(rows=rows,windows=sorted(windows,key=lambda w:w['rows'][0]))
    return out


def write_day_review(d,work,day,view,labels,events,live_ids):
    """A private, linked view of day memory. Reuse identical views without generating a second file."""
    from reportlab.pdfgen import canvas
    from reportlab.lib.colors import HexColor
    from math import ceil
    from urllib.parse import quote
    entries=view['rows']
    groups={w['id']:w for w in view['windows']}
    names={e['id']:e.get('story','').replace('-',' ').capitalize() for e in events if any(e['id'] in r['events'] for r in entries)}
    ids={r['source']:next((k for k in labels[r['source']].get('ids',[]) if k and k in live_ids and
          re.fullmatch('[A-Za-z0-9_-]+',k)),None) for r in entries}
    details=[(r,s) for r in entries if 'privacy_hold' in r
             for s in r['privacy_hold']['samples'] or [None]]
    pages=ceil(len(entries)/10)+ceil(len(details)/10)
    token=fingerprint([view,ids,names,1])[:16]
    path=work+'/review/day-'+day+'-'+token+'.pdf'
    if path in d.known:
        return path
    file=d.temp/'day.pdf'
    pdf=canvas.Canvas(str(file),pagesize=(420,712),invariant=1)
    pdf.setTitle('Thrifty Flippaz | '+day)
    ink='#103D2D'
    def rect(x,y,w,h,color):
        pdf.setFillColor(HexColor(color))
        pdf.rect(x,y,w,h,stroke=0,fill=1)
    def text(x,y,s,size=11,color=ink,bold=False,width=360):
        font='Helvetica-Bold' if bold else 'Helvetica'
        pdf.setFont(font,size)
        pdf.setFillColor(HexColor(color))
        s=str(s)
        if pdf.stringWidth(s,font,size)>width:
            while s and pdf.stringWidth(s+'...',font,size)>width:
                s=s[:-1]
            s+='...'
        pdf.drawString(x,y,s)
    for start in range(0,len(entries),10):
        rect(0,608,420,104,ink)
        text(20,685,'THRIFTY FLIPPAZ    /    DAILY REVIEW',10,'#FFCB42',True)
        text(20,651,datetime.fromisoformat(day).strftime('%A, %B %d'),23,'#FFFFFF',True)
        text(20,626,f'{len(entries)} captures    /    Pacific time    /    Tap rows with > for Drive',10,'#FFFFFF')
        for j,row in enumerate(entries[start:start+10]):
            h=row['source']
            y=553-j*54
            rect(0,y,420,54,'#F3F6F1' if j%2 else '#FFFFFF')
            rect(0,y,4,54,{'context':'#D3E0D9','excluded':'#B0B0B0','candidate':'#E6AB1B'}[row['status']])
            text(18,y+29,'%02d'%row['number'],15,ink,True)
            text(18,y+11,row['time'],9,'#46665C')
            text(81,y+32,row['activity'],12,ink,True,204)
            w=groups.get(row.get('sequence'),{})
            tag=names.get(w.get('key')) or {'morning_open':'Morning Grind','hunt':'Hunt'}.get(w.get('key'),'')
            if not tag and len(w.get('rows',[]))>1:
                tag='Group '+str(w['rows'][0])
            caption=row['kind'].capitalize()
            suggestion=row.get('timing_review')
            if row.get('privacy_hold'):
                caption+='  /  Whole clip held. See privacy notes.'
            elif suggestion:
                interval=next(iter(suggestion['intervals']),None)
                caption+='  /  '+(f'Check {interval[0]:g} to {interval[1]:g} s' if interval else 'Check timing')
            elif tag:
                caption+='  /  '+tag
            if row.get('basis')=='between': caption+='  /  possible'
            text(81,y+13,caption,9,'#46665C',False,216)
            text(306,y+32,row['status'].upper(),8,'#326B58',True)
            text(306,y+13,('Area change' if row['place_change']=='different area' else
                             'Nearby' if row['place_change']=='nearby' else 'GPS' if row['location'] else ''),9,'#46665C')
            if ids[h]:
                text(394,y+23,'>',12,ink,True)
                pdf.linkURL('https://drive.google.com/file/d/'+quote(ids[h],safe='')+'/view',
                            (8,y,416,y+54),relative=0,thickness=0)
        rect(0,0,420,63,'#FFF6DE')
        text(18,40,'Reply with the date and last row of a story.',11,ink,True)
        text(290,40,token[:6].upper(),9,ink)
        text(18,20,'Context stays off screen. Candidate means eligible for review.',9)
        text(365,40,f'{start//10+1}/{pages}',10,ink,True)
        pdf.showPage()
    for start in range(0,len(details),10):
        rect(0,608,420,104,ink)
        text(20,685,'PRIVATE    /    '+day,10,'#FFCB42',True)
        text(20,651,'Whole clips held',23,'#FFFFFF',True)
        text(20,626,'One sample per second. Possible matches do not explain the original hold.',10,'#FFFFFF')
        for j,(row,sample) in enumerate(details[start:start+10]):
            y=553-j*54
            hold=row['privacy_hold']
            rect(0,y,420,54,'#F3F6F1' if j%2 else '#FFFFFF')
            text(18,y+29,'%02d'%row['number'],15,ink,True)
            text(18,y+11,row['time'],9,'#46665C')
            text(81,y+32,f"{hold['reason'].capitalize()}  /  All {hold['seconds']:.2f} seconds held",11,ink,True)
            note='No specific cause or time recorded'
            if sample:
                prefix='Possible ' if sample['origin']=='local_hint' else 'Flagged '
                note=(f"{prefix}{sample['reason']}   {sample['start']:g}-{sample['end']:.2f} s"
                      f"   /   Frames {sample['start_frame']}-{sample['end_frame']-1}")
            text(81,y+13,note,9,'#46665C',False,305)
            if ids[row['source']]:
                text(394,y+23,'>',12,ink,True)
                pdf.linkURL('https://drive.google.com/file/d/'+quote(ids[row['source']],safe='')+'/view',
                            (8,y,416,y+54),relative=0,thickness=0)
        rect(0,0,420,63,'#FFF6DE')
        text(18,40,'Frame numbers use the 24 fps edit timeline.',11,ink,True)
        text(18,20,'A gap between samples never clears footage for a cut.',9)
        text(365,40,f'{ceil(len(entries)/10)+start//10+1}/{pages}',10,ink,True)
        pdf.showPage()
    pdf.save()
    d.put(path,file)
    return path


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
    # the stills/research in its own capture day can affect production matching.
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
    if getattr(d,'story_context',False):
        # Day-wide visual matching yields leads only. Editing boundaries are applied below.
        membership = {h:day for h,(day,_) in membership.items()}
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
        corrections=getattr(d,'boundaries',[])
        holds=getattr(d,'privacy_holds',{})
        windows=day_windows(labels,timeline or {},d.find_context,events,getattr(d,'phone_labels',{}),
                            d.intents,getattr(d,'hints',{}),(candidates or set())-holds.keys(),corrections)
        for view in windows.values():
            for row in view['rows']:
                hint=getattr(d,'review_timings',{}).get(row['source'])
                if row['source'] in holds:
                    need(row['status']!='candidate','privacy hold entered selection')
                    row['privacy_hold']=holds[row['source']]
                elif hint and row['status']=='context':
                    row['timing_review']=hint
        result['day_windows']=windows
        d.selection={}
        d.selection_basis={}
        for day,view in windows.items():
            for row in view['rows']:
                h=row['source']
                if row['status']!='candidate':
                    continue
                # Neighboring media can explain a moment without supplying its pixels.
                boundary=(day,row['part'],row['sequence'])
                d.selection[h]=boundary
                d.selection_basis[h]=row['basis']
                if activity is not None:
                    activity[h]=(boundary,row['captured'])
        # Both review and the director consume the identical ordered view.
        d.day_views=windows
    result['cut_targets']={k:target for k,hits in links.items()
        if (target:=choose(labels[k],hits,math.floor(labels[k]['duration']*30)))}
    if anchors is not None and not failures:
        anchors.update(result['cut_targets'])
    result['incomplete_visual_sources'] = failures
    key = 'day-memory/'+fingerprint(result)+'.json'
    if work+'/'+key not in d.known:
        d.put_json(key,result)
    if getattr(d,'story_context',False):
        d.memory_key=key
        held_days={day for day,view in d.day_views.items() if any('privacy_hold' in r for r in view['rows'])}
        d.review_days=sorted(held_days.union(sorted(d.day_views)[-2:]))
        live_ids=set(original)|{i for row in (timeline or {}).values() for i in row['ids']}
        for day in d.review_days:
            checkpoint()
            write_day_review(d,work,day,d.day_views[day],labels,events,live_ids)
    need(not failures,'visual samples incomplete')
    return 'memory'
