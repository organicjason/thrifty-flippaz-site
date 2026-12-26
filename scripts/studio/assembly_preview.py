"""Explicit offline private Studio assembly test. Existing reviewed index and legal
slots only. No provider calls, approval writes, new render path or publishing."""
import argparse
from collections import defaultdict
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import direct
import edit_compiler as EC
import render
from video_memory import day_windows
from video_moments import matrix

PT=ZoneInfo('America/Los_Angeles')
# These are visible timed roles already used in the reviewed moment records;
# speech, research, candidates, transactions and source-wide tags are not pixels.
VISIBLE_ITEM_ROLES={'rack_find','rack_reveal','hanger_separation','label_check',
                    'carry','wordmark','paired_reveal','layer_reveal',
                    'paired_reappearance','wordmark_repeat'}
ITEM_DETAIL_ROLES={'wordmark','paired_reveal','layer_reveal',
                   'paired_reappearance','wordmark_repeat','label_check'}
HUNT_ROLES={'approach','storefront','entry','rack','fresh_rack','inspection'}
PREFERENCE={'approach':('approach',),'storefront':('location_only',),
            'entry':('interior',),'rack':('search',),'fresh_rack':('rollout','search'),
            'inspection':('denim_patch','inspection','search'),'coffee':('morning',)}

def day(stamp):
    return datetime.fromtimestamp(stamp,PT).date().isoformat()

def visible_nodes(index):
    for n in index['moments'].values():
        tags=n.get('tags',{})
        if (n.get('scope')=='review' and n.get('use') in VISIBLE_ITEM_ROLES
                and n.get('end_ms') is not None and n.get('start_ms') is not None
                and tags.get('unit') and tags.get('story')):
            yield n

def item_groups(index, labels, staged, timeline):
    """Only exact pre-existing timed unit/story labels can bridge dates.
    Merge equal member sets, never infer a sale or identity from a brand/date."""
    by=defaultdict(lambda:defaultdict(list))
    for n in visible_nodes(index):
        h=n['source']; r=labels[h]
        if h not in staged or h not in timeline or r.get('private',True):
            continue
        for unit in n['tags']['unit']:
            for story in n['tags']['story']:
                by[(story,unit)][h].append(n)
    result={}
    for (story,unit),members in sorted(by.items()):
        dates={day(timeline[h]['captured']) for h in members}
        # A detail and a separate visible action across days, not just two mentions.
        roles={n['use'] for nodes in members.values() for n in nodes}
        if len(members)<2 or len(dates)<2 or not roles.intersection(ITEM_DETAIL_ROLES):
            continue
        key=(story,tuple(sorted(members)))
        g=result.setdefault(key,dict(kind='item_continuity',story=story,units=[],members=sorted(members),nodes=defaultdict(list)))
        g['units'].append(unit)
        for h,ns in members.items():
            for n in ns:
                if n not in g['nodes'][h]:g['nodes'][h].append(n)
    return list(result.values())

def policy_for(row, nodes=()):
    """Preserve reviewed ranges. For this explicitly requested private diagnostic
    only, a visible, timed exact-item association in a review_for_specific_story
    source can offer its bound as a private candidate, never a reusable approval."""
    p=direct.source_policy(row,'video')
    if not p:
        return None,False
    if p['windows']:
        return deepcopy(p),False
    if row.get('display_rule')!='review_for_specific_story' or not nodes:
        return None,False
    p=deepcopy(p)
    p['windows']=[dict(start=n['start_ms']/1000,end=n['end_ms']/1000,
                       use=n['use'],evergreen=False) for n in nodes]
    return p,True

def union_coverage(spans, at, end):
    cursor=at; covered=0.
    for a,b in sorted((max(at,a),min(end,b)) for a,b in spans if a<end and b>at):
        covered += max(0.,b-max(cursor,a)); cursor=max(cursor,b)
    return covered

def choose_slot(slots, view, sharp, source, subject, nodes=(), units=(), *, only_use=None, before_at=None):
    """Rank only catalog-provided legal footage windows. A named unit must
    overlap its timed observation; source-wide terms never qualify."""
    rows=[r for r in view if r['image_stamp']==source]
    if len(rows)!=1:return None
    r=rows[0]; choices=[]
    prefs=PREFERENCE.get(subject,())
    for ref in r['slots']:
        key=ref['id']; s=slots[key]; a=s['at']; b=a+s['dur']
        if 'footage' not in s['allowed_pieces'] or s['dur']>2.5:continue
        if only_use and s['source_use']!=only_use:continue
        if before_at is not None and b>before_at+1e-7:continue
        hits=[];coverage=0.
        if nodes:
            relevant=[n for n in nodes if n['start_ms']/1000<b and n['end_ms']/1000>a]
            hits=sorted({u for n in relevant for u in n['tags']['unit'] if u in units})
            coverage=union_coverage([(n['start_ms']/1000,n['end_ms']/1000) for n in relevant],a,b)/s['dur']
            if not hits or coverage<.8:continue
            # Count multi-unit evidence and exact concurrent overlap, not mere names.
            paired=union_coverage([(n['start_ms']/1000,n['end_ms']/1000) for n in relevant
                                  if set(units).issubset(n['tags']['unit'])],a,b)
            detail=union_coverage([(n['start_ms']/1000,n['end_ms']/1000) for n in relevant
                                  if n['use'] in ITEM_DETAIL_ROLES],a,b)
            # Transition only: a short clear item-bearing moment is enough
            # before the next-day detail. A detail shot may retain more evidence.
            desired=1.25 if subject=='carry' else 2.5
            semantic=(len(hits),round(paired/s['dur'] if subject=='carry' else paired,6),
                      round(coverage,6),round(detail,6))
        else:
            if prefs and s['source_use'] not in prefs:continue
            priority=len(prefs)-prefs.index(s['source_use']) if prefs else 0
            desired=2.5 if subject in ('storefront','inspection','coffee') else 1.25
            semantic=(priority,0,0,0)
        v=sharp.get(source,[]); w=v[int(a*2):int(b*2)]; clarity=sum(w)/len(w) if w else 0
        rank=(*semantic,not s.get('soft'),-abs(s['dur']-desired),clarity,-a,key)
        choices.append((rank,dict(slot=key,source=source,at=a,dur=s['dur'],source_use=s['source_use'],
                                 subject=subject,units=hits,unit_coverage=round(coverage,4),
                                 owner_review=bool(s.get('soft')))))
    return max(choices,key=lambda x:x[0])[1] if choices else None

def assemble(rows, measurements, metadata, *, before=False):
    labels={};timeline={};context={};staged={};candidates={};all_holds={}
    by_id={m['id']:m for m in metadata if m}
    for row in rows:
        h=row['digest']; l=deepcopy(row['label']); capture=row.get('capture')
        name=row['local_name']
        if not name or Path(name).name!=name or h in labels:
            raise ValueError('Invalid or duplicate source identity')
        md=by_id.get(row.get('id')); measured=measurements.get(name)
        if capture and md and md['md5']==capture['md5'] and capture['sha256']==h:
            timeline[h]=capture;l['captured']=capture['captured']
        labels[h]=l;context[h]=dict(kind='video',related=[],acquisition='unconfirmed')
        if h not in timeline:all_holds[h]='original_not_located';continue
        if l.get('private',True):all_holds[h]='context_only';continue
        if not measured or measured['sha256']!=h:
            all_holds[h]='no_hash_verified_editable_original';continue
        if abs(measured['seconds']-l['duration'])>.05:
            all_holds[h]='duration_mismatch';continue
        staged[h]=dict(name=name,measured=measured)
        p,_=policy_for(l)
        if p:candidates[h]=True
        else:all_holds[h]='specific_story_review_required'
    # Same actual deterministic grouping and moment index as the current Studio flow.
    events=[]
    days=day_windows(labels,timeline,context,events,{}, {}, {}, candidates,[])
    index=matrix(labels,events,{})
    groups=[]
    for date,info in days.items():
        for window in info['windows']:
            members=[info['rows'][n-1]['source'] for n in window['rows']
                     if info['rows'][n-1]['status']=='candidate'
                     and labels[info['rows'][n-1]['source']]['subject'] in HUNT_ROLES]
            # Prevent one same-looking action from joining a different known session.
            sessions=defaultdict(list)
            unnamed=[]
            for h in members:
                if labels[h].get('session'):
                    sessions[labels[h]['session']].append(h)
                else:unnamed.append(h)
            # The native day-window already groups compatible actions. For an
            # unmarked outing use only consecutive candidates sharing actual
            # recorded location cells inside this one native hunt window.
            # Do not infer session membership across named sessions or gaps.
            if not before and not sessions and window.get('basis')=='activity' and window.get('key')=='hunt':
                clusters=[]
                for h in unnamed:
                    cells=set(timeline[h].get('cells') or [])
                    if clusters and cells and clusters[-1][1].intersection(cells):
                        clusters[-1][0].append(h)
                        clusters[-1][1].intersection_update(cells)
                    else:clusters.append(([h],cells))
                for j,(hs,cells) in enumerate(clusters):
                    if cells and len(hs)>=2:sessions[window['id']+'-'+str(j)].extend(hs)
            for key,hs in sorted(sessions.items()):
                if len(hs)>=2:groups.append(dict(kind='hunt',story=key,units=[],members=hs,nodes={}))
    if not before:groups.extend(item_groups(index,labels,staged,timeline))
    results=[];used=set()
    for g in groups:
        sources=[];sharp={};hashes={};nodes_by_src={};scope={}
        # Capture time, not input order or filename.
        for order,h in enumerate(sorted(g['members'],key=lambda h:(timeline[h]['captured'],h))):
            l=labels[h]; t=staged[h]; ns=g['nodes'].get(h,[])
            p,preview_only=policy_for(l,ns)
            if not p:continue
            name=t['name'];m=t['measured']
            sources.append(dict(src=name,digest=h,kind='video',seconds=m['seconds'],
                   captured=l['captured'],capture_order=order,has_audio=False,
                   description=l['description'],policy=p,moments=l.get('moments',[])))
            sharp[name]=m['sharp'];hashes[name]=h;nodes_by_src[name]=ns;scope[name]=preview_only
        slots,aliases,view=direct.owner_slot_catalog(sources,sharp)
        picks=[];shots=[]
        for src in sources:
            name=src['src'];h=hashes[name]; subject=labels[h]['subject']
            if before:
                # Replay existing draft context-slot selector, which has no timed
                # subject in legacy window-only labels.
                pick=EC.select_context_slot(slots,view,sharp,subject=subject,duration=1.25,
                                            used_sources=[x['source'] for x in picks])
            else:pick=choose_slot(slots,view,sharp,name,subject,nodes_by_src[name],g['units'])
            if not pick:continue
            slot=slots[pick['slot']]
            # In baseline helper a different source must never silently fill a requested source.
            if slot['src']!=name:continue
            picks.append(dict(pick,source_hash=h,private_preview_only=scope[name]))
            n=render.MO.to_frames(slot['dur']);dur=n/render.FPS
            shots.append(dict(src=name,piece='footage',at=slot['at'],dur=dur,
                      source_dur=dur,source_use=slot['source_use'],output_frames=n))
        if not before and g['kind']=='hunt':
            # A verified detail is a natural ending; don't dilute it with a
            # generic trailing rack. Preserve capture order, and use the existing
            # separate browse window before the detail if no browse beat precedes it.
            details=[i for i,p in enumerate(picks) if p['source_use'] in ('denim_patch','inspection')]
            if details:
                end=details[-1]
                if all(p['source_use']=='search' for p in picks[end+1:]):
                    picks=picks[:end+1];shots=shots[:end+1]
                d=picks[end]
                if not any(p['source_use']=='search' for p in picks[:end]):
                    browse=choose_slot(slots,view,sharp,d['source'],d['subject'],
                                       only_use='search',before_at=d['at'])
                    if browse:
                        picks.insert(end,dict(browse,source_hash=d['source_hash'],
                                              private_preview_only=scope[d['source']]))
                        s=slots[browse['slot']]
                        n=render.MO.to_frames(s['dur']);dur=n/render.FPS
                        shots.insert(end,dict(src=s['src'],piece='footage',at=s['at'],dur=dur,
                            source_dur=dur,source_use=s['source_use'],output_frames=n))
        # Source reuse is legal only as non-overlapping reviewed windows.
        for i,x in enumerate(shots):
            if any(x['src']==y['src'] and x['at']<y['at']+y['dur']-1e-7
                   and y['at']<x['at']+x['dur']-1e-7 for y in shots[:i]):
                raise ValueError('Overlapping source reuse')
        plan=dict(motion='b',frame_authored=True,shots=shots,
                  sources_seen={s['src']:s['description'] for s in sources})
        if len(shots)<2:
            results.append(dict(kind=g['kind'],status='HOLD_INSUFFICIENT_SELECTION',expected=len(sources),picks=picks));continue
        if g['kind']=='item_continuity':
            common=set(g['units'])
            if any(not common.intersection(p['units']) for p in picks):
                raise ValueError('Unbound item shot')
            common.intersection_update(*(set(p['units']) for p in picks))
            if not common:raise ValueError('No shared exact item in all shots')
        problems=direct.validate(plan,sources,'',sharp,activity_only=True,owner_bundle=True)
        if problems:raise ValueError(str(problems))
        for p in picks:used.add(p['source_hash'])
        result=dict(kind=g['kind'],status='READY_PRIVATE_PREVIEW',story=g['story'],
                    units=g['units'],expected=len(sources),picks=picks,plan=plan)
        results.append(result)
    for h in labels:
        if h in used:all_holds.pop(h,None)
        elif h not in all_holds:all_holds[h]='no_coherent_multi_source_sequence'
    return dict(records=len(rows),metadata_matches=len(timeline),staged=len(staged),
                indexed_moments=len(index['moments']),results=results,holds=all_holds)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest',required=True,type=Path)
    p.add_argument('--measurements',required=True,type=Path)
    p.add_argument('--metadata',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    p.add_argument('--before',action='store_true')
    a=p.parse_args()
    result=assemble(*(json.loads(x.read_text()) for x in (a.manifest,a.measurements,a.metadata)),before=a.before)
    with a.output.open('x') as f:json.dump(result,f,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k not in ('holds','results')},
        indent=2))
    print([(r['kind'],r['status'],len(r['picks']),[p.get('source') for p in r['picks']]) for r in result['results']])
if __name__=='__main__':main()
