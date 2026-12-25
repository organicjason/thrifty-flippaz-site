"""Timed observations are the join between a source, its supporting media and each edit."""
from collections import defaultdict
import math
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from video_api import file_hash, fingerprint, need
from video_memory import describe, compare

PT = ZoneInfo('America/Los_Angeles')
HUNT = {'rack','fresh_rack','inspection'}
TRACK = HUNT | {'tag','object','haul','carry','storage','packing','handoff','listing','cleaning'}
STEP = 200  # ms. Include frame zero and continue to the tail.


def thumbnails(rgb):
    """Isolate the user's embedded photo on a dark research page. No OCR or UI features."""
    import cv2
    import numpy as np
    h,w = rgb.shape[:2]
    if h < 1.4*w:
        return
    im = cv2.resize(rgb,(400,round(h*400/w)))
    gray = cv2.cvtColor(im,cv2.COLOR_RGB2GRAY)
    edges = cv2.morphologyEx(cv2.Canny(gray,22,62),cv2.MORPH_CLOSE,np.ones((6,6),np.uint8))
    for c in cv2.findContours(edges,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]:
        x,y,b,a = cv2.boundingRect(c)
        if not (x>=202 and x+b>=365 and 48<=b<=179 and 55<=a<=245 and 70<y<len(im)*.42):
            continue
        patch = im[y:y+a,x:x+b]
        if np.mean(patch.std(axis=2)>8)<.06 or np.std(patch)<20:
            continue
        box = [round(z*w/400) for z in (x+5,y+5,x+b-5,y+a-5)]
        yield box, rgb[box[1]:box[3],box[0]:box[2]]


def frames(path, step=STEP):
    """Use timestamps, not frame number / nominal rate, for phone VFR."""
    import cv2
    cap = cv2.VideoCapture(str(path))
    try:
        due, prev = 0, -1
        while cap.grab():
            t = round(cap.get(cv2.CAP_PROP_POS_MSEC))
            if t < due:
                continue
            ok,frame = cap.retrieve()
            need(ok and t>prev, 'unreadable sample')
            yield t,cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
            due,prev = t+step-10,t
        need(prev>=0,'no timed samples')
    finally:
        cap.release()


def references(path, video):
    """Return private matching features only. A screen is never a rack or a product shot."""
    import cv2
    stream = frames(path,1000) if video else [(0,cv2.cvtColor(cv2.imread(str(path)),cv2.COLOR_BGR2RGB))]
    kept = []
    for t,rgb in stream:
        for box,patch in thumbnails(rgb):
            feature = describe(patch)
            if feature and len(feature['points'])>=14 and not any(
                    compare(feature,k['feature'])>=25 for k in kept):
                kept.append(dict(ms=t,box=box,feature=feature))
                if len(kept)>=12:
                    return kept
    return kept


def runs(samples, duration):
    """Group sustained detections. Isolated frames remain leads. Don't promote a flash."""
    groups = []
    for t,score in sorted(samples):
        if not groups or t-groups[-1][-1][0]>STEP*2:
            groups.append([])
        groups[-1].append((t,score))
    for group in groups:
        peak,count = max(group,key=lambda v:v[1])
        a,b = group[0][0],min(duration,group[-1][0]+STEP)
        if b>a:
            yield dict(start_ms=a,end_ms=b,peak_ms=peak,inliers=count,samples=len(group),
                       stable=len(group)>=2 and count>=14)


def scan(path, refs, seconds, checkpoint=lambda: None):
    """One decode for all new reference images. Record every occurrence, not just a file score."""
    seen=defaultdict(list)
    for t,rgb in frames(path):
        if t>=seconds*1000:
            break
        checkpoint()
        features = describe(rgb)
        for key,ref in refs.items():
            score = compare(ref,features)
            if score:
                seen[key].append((t,score))
    return {k:list(runs(seen[k],int(seconds*1000))) for k in refs}


def choose(row, links, frames30):
    """Find first sustained appearance and protect a legible view, plus adjacent speech."""
    if row.get('private',True) or row.get('subject') not in HUNT or row.get('candidate_unit'):
        return None
    ranges=[(math.ceil(w['start']*30),math.floor(w['end']*30)) for w in row.get('windows',[])
            if w['use']=='search' and not w.get('illustrative_only') and not w.get('evergreen')]
    choices=[]
    for hit in links:
        if not hit['stable'] or not hit.get('steer',True):
            continue
        for a,b in ranges:
            start=math.ceil(hit['start_ms']*.03)
            peak=round(hit['peak_ms']*.03)
            end=min(b,frames30-2,math.floor(hit['end_ms']*.03))
            if not a<=start<end or end-start<8:
                continue
            # Keep onset and a readable hold. Avoid jumping ahead to a later close-up.
            left=max(a,start-21)
            right=min(b,frames30-2,max(start+30,min(peak+12,start+51)))
            if right-left<18:
                continue
            for cue in row.get('speech_cues',[]) + row.get('segments',[]):
                x,y=math.floor(cue['start_ms']*.03),math.ceil(cue['end_ms']*.03)
                if a<=x<right and left<y<=min(b,frames30-2) and max(right,y)-min(left,x)<=135:
                    left,right=min(left,x),max(right,y)
            choices.append((start,-hit['inliers'],dict(start=left,end=right,
                            at=start,reference=hit['reference'],reference_ms=hit.get('reference_ms',0))))
    return min(choices,key=lambda x:x[:2])[2] if choices else None


def words(text):
    """Literal, case-insensitive tokens. Never infer an object from prose."""
    return ' '.join(re.findall(r'[a-z0-9]+',text.casefold())) if isinstance(text,str) else ''


def identification_leads(index, query):
    """Exact phrase leads from existing observations, not identity or edit clearance.

    Description and moment-basis text may contain negations or spoken claims. A
    text match is only a pointer for verification. Untimed hits have no cut bounds.
    """
    phrase=words(query)
    if not phrase:
        return []
    def contains(text):
        return ' '+phrase+' ' in ' '+words(text)+' '
    out=[]
    for node in index['moments'].values():
        tags=node['tags']
        if any(words(v)==phrase for v in tags.get('object',[])):
            match='object'
        elif node['use']=='source_context' and contains(node.get('evidence')):
            match='description'
        elif node['use']!='source_context' and node['end_ms'] is not None and contains(node.get('evidence')):
            match='moment_evidence'
        else:
            continue
        out.append(dict(source=node['source'],start_ms=node['start_ms'] if node['end_ms'] is not None else None,
                        end_ms=node['end_ms'],use=node['use'],match=match,scope='context_only',
                        evidence=node.get('evidence')))
    return out


def matrix(labels,events,links):
    """Inverted indexes join overlapping uses without turning coincidence into identity."""
    nodes, by = {},defaultdict(lambda:defaultdict(list))
    def remember(node):
        key=fingerprint(node)
        if key in nodes:
            return
        nodes[key]=node
        for dim,values in node['tags'].items():
            for value in values:
                by[dim][value].append(key)
    index={i:k for k,r in labels.items() for i in r.get('ids',[]) if i}
    associations=defaultdict(list)
    for e in events:
        for ref in e.get('media',[]):
            associations[index.get(ref['id'])].append((e,ref))
    for digest,r in labels.items():
        stamp=r.get('captured')
        # Descriptions and source-wide objects are searchable, but never describe
        # every timed slice. Do not add these context nodes to story/use indexes.
        description=r.get('description') if r.get('subject') not in (None,'unknown') else None
        terms=sorted({words(term) for term in r.get('objects',[]) if words(term)})
        if description or terms:
            tags={'source':[digest]}
            if terms:
                tags['object']=terms
            remember(dict(source=digest,start_ms=0,end_ms=None,use='source_context',
                          scope='context_only',tags=tags,evidence=description,retain='unresolved'))
        slices=list(r.get('moments',[]))+list(r.get('windows',[]))
        for hit in links.get(digest,[]):
            slices.append(dict(hit,use='visual_lead'))
        for cue in r.get('speech_cues',[]):
            slices.append(dict(cue,use='speech_cue'))
        for s in slices or [dict(use=r.get('use','review'))]:
            a=s.get('start_ms',round(s.get('start',0)*1000))
            b=s.get('end_ms',round(s['end']*1000) if 'end' in s else None)
            if b is not None:
                need(0<=a<b<=round(r['duration']*1000),'moment outside source')
            role=s['use']
            types=defaultdict(set)
            def add(k,v):
                if v:
                    types[k].add(v)
            add('source',digest)
            add('day',datetime.fromtimestamp(stamp+a/1000,PT).date().isoformat() if stamp else None)
            add('session',r.get('session') if r.get('session')!='reference_only' else None)
            add('thread',r.get('thread'))
            add('place',s.get('place',r.get('place')))
            add('use',role)
            add('subject',r.get('subject'))
            add('reference',s.get('reference'))
            if s.get('reference'):
                when=s.get('reference_ms',0)
                add('reference_at',s['reference']+'@'+str(when))
                ref=labels.get(s['reference'],{})
                for support in ref.get('moments',[]):
                    if support.get('start_ms',0)<=when<support.get('end_ms',float('inf')):
                        for unit in support.get('units',[]):
                            add('candidate',unit)
            if stamp and r.get('use') in ('morning','buyer_message','account_check','processing') and \
                    datetime.fromtimestamp(stamp,PT).hour<12:
                add('routine','morning')
            if r.get('use') in ('processing','storage','fulfillment','listing'):
                add('routine','inventory')
            from video_labels import checked_visual
            visual=checked_visual(s.get('visual_candidate'))
            if visual is not None:
                # Separate from reviewed object tags and source/story eligibility.
                add('visual_candidate_action',visual['action'])
                add('visual_candidate_relation',visual['relation'])
                add('visual_candidate_material',visual['material'])
                add('visual_candidate_material_region',visual.get('material_region','unknown'))
                for j,term in enumerate(visual['participants']):
                    add('visual_candidate_participant_'+str(j+1),term)
            for term in s.get('objects',[]):
                add('object',words(term))
            add('candidate',r.get('candidate_unit'))
            for unit in s.get('units',[]):
                add('unit',unit)
            for story in s.get('stories',[]):
                add('story',story)
            for e,ref in associations[digest]:
                add('event',e['id'])
                add('story',e.get('story'))
                if ref.get('role') in ('product','research') and not s.get('units') and not slices:
                    add('unit',ref.get('unit'))
            context=role in ('visual_lead','speech_cue') or r.get('private',True)
            node=dict(source=digest,start_ms=a,end_ms=b,use=role,
                      scope='context_only' if context else 'illustration' if s.get('evergreen') else 'review',
                      tags={k:sorted(v) for k,v in types.items()},evidence=s.get('basis'),
                      retain='evergreen' if s.get('evergreen') else 'protect' if b or types.get('unit') else 'unresolved')
            remember(node)
    # A missing match, unknown audio or a gap between observations is never deletion evidence.
    retention={}
    for digest,r in labels.items():
        if r.get('kind')!='video' or not r.get('duration'):
            continue
        covered=sorted((nodes[i]['start_ms'],nodes[i]['end_ms']) for i in by['source'][digest]
                       if nodes[i]['end_ms'] is not None)
        gaps=[]
        cursor=0
        for a,b in covered:
            if cursor<a:
                gaps.append([cursor,a])
            cursor=max(cursor,b)
        if cursor<round(r['duration']*1000):
            gaps.append([cursor,round(r['duration']*1000)])
        retention[digest]=dict(unclassified_ms=gaps,retain_original=True)
    return dict(moments=nodes,by=by,retention=retention)


def nearby(row,other):
    """An undated phone picture can yield a lead but never a date or a cut."""
    a,b=row.get('captured'),other.get('captured')
    if not a or not b:
        return True
    return abs(a-b)<=7*86400


def connect(d,labels,original,features,events,checkpoint=None,membership=None):
    """Incremental, hash-bound receipts. Late photos rescan only affected pairs."""
    refs,links={},{}
    def related_time(a,b):
        if membership is None:
            return nearby(labels[a],labels[b])
        return a in membership and membership[a]==membership.get(b)
    def source(k):
        from pathlib import Path
        key=next((original[v] for v in labels[k].get('ids',[]) if v in original),None)
        need(key,'missing moment source')
        path=d.fetch(key,d.temp/('moment-'+k+Path(key).suffix.lower()))
        need(file_hash(path)==k,'changed moment source')
        return path
    for k,row in labels.items():
        if checkpoint:
            checkpoint()
        if not any(r.get('kind')=='video' and r.get('subject') in TRACK
                and not r.get('private',True) and related_time(k,h) for h,r in labels.items()):
            continue
        if row.get('kind')=='photo' and k in features and features[k][0][1]:
            refs[k+'@0']=features[k][0][1]
        # A new screenshot need not have a manual label. Extract possible picture regions
        # locally and keep unknown UI out of both the renderer and the automatic selector.
        if ((row.get('subject')=='screen' and row.get('use')=='research') or
                (row.get('kind')=='screenshot' and row.get('use')=='review')):
            cache='moments/v1/photos/'+k+'.json'
            shots=d.read_json(cache)
            if shots is None:
                path=source(k)
                shots=references(path,row['kind']=='video')
                d.put_json(cache,shots)
                path.unlink()
            for i,s in enumerate(shots):
                refs[k+'@'+str(s['ms'])+'@'+str(i)]=s['feature']
    for k,row in labels.items():
        if row.get('kind')!='video' or row.get('subject') not in TRACK or row.get('private',True):
            continue
        if checkpoint:
            checkpoint()
        related={key:ref for key,ref in refs.items() if related_time(k,key.split('@')[0])}
        if not related:
            continue
        prefix='moments/v1/matches/'+k+'/'
        cache=prefix+fingerprint(sorted(related))+'.json'
        matches=d.read_json(cache)
        if matches is None:
            matches={}
            prior=[name.split('/_pipeline/',1)[1] for name in d.known if '/_pipeline/'+prefix in name]
            for name in sorted(prior,reverse=True):
                matches.update({p:v for p,v in d.read_json(name).items() if p in related})
                if len(matches)==len(related):
                    break
            todo={p:v for p,v in related.items() if p not in matches}
            if todo:
                path=source(k)
                args = (checkpoint,) if checkpoint else ()
                matches.update(scan(path,todo,row['duration'],*args))
                path.unlink()
            d.put_json(cache,matches)
        links[k]=[dict(h,reference=p.split('@')[0],reference_ms=int(p.split('@')[1]),
                       steer=bool(row.get('captured') and labels[p.split('@')[0]].get('captured')) and
                       labels[p.split('@')[0]].get('use')!='review' and
                       not labels[p.split('@')[0]].get('candidate_unit'))
                  for p,items in matches.items() for h in items]
    return links,matrix(labels,events,links)
