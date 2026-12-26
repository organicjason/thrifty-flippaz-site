"""Offline footage-only sufficiency benchmark. No editing, approvals, or AI.
Uses existing source policy, moment index, assembly preview, recipe durations,
and Studio authored-frame validator. A raw inventory pass is not episode approval.
"""
import argparse, json, math, hashlib
from collections import defaultdict
from pathlib import Path
from copy import deepcopy
import re
import assembly_preview as A
import direct, render

from motion import F
FPS=render.FPS
# Distinct weekly walkthrough visual beats; repeated views of the same item
# do not create extra footage capacity. Adjacent apparel reveals stay one beat.
HAUL_BEATS={
    'weekly_overview':'overview','wordmark':'garments','paired_reveal':'garments',
    'layer_reveal':'garments','box_detail':'box','bag_detail':'bag',
    'eyewear':'eyewear'}
# Unbound generic fabric and sorting views are activity context, not proof of
# another distinct haul subject. They may be useful to an editor but may not
# inflate this distinct-item footage readiness test.
MIN_FRAMES=F(30)
MAX_FRAMES=F(102)  # raw selects, not a final rhythm instruction

def frames(a,b):
    return math.ceil(a*FPS-1e-7),math.floor(b*FPS+1e-7)

def merged(ranges):
    out=[]
    for a,b in sorted(ranges):
        if out and a <= out[-1][1]:out[-1]=(out[-1][0],max(b,out[-1][1]))
        else:out.append((a,b))
    return out

def shot(src,use,a,b):
    return dict(src=src,piece='footage',at=a/FPS,dur=(b-a)/FPS,
                source_dur=(b-a)/FPS,source_use=use,output_frames=b-a)

def best(src,wins,sharp,*,cap=MAX_FRAMES,min_frames=MIN_FRAMES):
    """Choose one useful continuous window. Never manufacture seconds from overlap.
    Prefer available duration up to a bounded raw select, provided clarity passes."""
    v=sharp[src]; med=sorted(v)[len(v)//2] if v else 0
    choices=[]
    for use,a,b in wins:
        length=min(b-a,cap)
        if length<min_frames:continue
        for at in range(a,b-length+1):
            vals=v[int(at*2/FPS):max(int(at*2/FPS)+1,math.ceil((at+length)*2/FPS))]
            quality=sum(vals)/len(vals) if vals else 0
            if not med or quality<.5*med:continue
            choices.append(((length,quality,-at),shot(src,use,at,at+length)))
    return max(choices,key=lambda x:x[0])[1] if choices else None

def episode(kind,target,shots,sources,sharp,*,required=(),present=(),baseline=None):
    shots=sorted(shots,key=lambda s:(sources[s['src']]['capture_order'],s['at']))
    used=defaultdict(list)
    for s in shots:
        a,b=s['at'],s['at']+s['dur']
        if any(a<y-1e-7 and x<b-1e-7 for x,y in used[s['src']]):raise ValueError('overlap')
        used[s['src']].append((a,b))
    length=sum(s['output_frames'] for s in shots)
    source_seconds={k:sum(b-a for a,b in spans) for k,spans in used.items()}
    missing=sorted(set(required)-set(present))
    plan=dict(motion='b',frame_authored=True,shots=shots,
              sources_seen={k:v['description'] for k,v in sources.items()})
    if shots:
        problems=direct.validate(plan,list(sources.values()),'',sharp,activity_only=True,owner_bundle=True)
        if problems:raise ValueError(str(problems))
    min_frames=math.ceil(target[0]*FPS)
    max_frames=math.floor(target[1]*FPS)
    if length>max_frames:raise ValueError('selection exceeded episode target')
    raw_ready=length>=min_frames and not missing
    # The existing finished-video diversity rule is an independent signal.
    diversity=bool(length and len(used)>=2 and max(source_seconds.values())<=.6*length/FPS+.001)
    return dict(kind=kind,target=target,seconds=length/FPS,shortfall=max(0,min_frames-length)/FPS,
                raw_ready=raw_ready,multi_source_rule=diversity,episode_footage_ready=raw_ready and diversity,missing=missing,
                source_seconds=source_seconds,baseline_seconds=baseline,plan=plan)

def object_tokens(label):
    """First salient cached visible object, only a redundancy cue, not identity."""
    objects=label.get('objects') or []
    if not objects or not isinstance(objects[0],str):return set()
    return set(re.findall(r"[a-z0-9]+",objects[0].casefold()))-{'a','an','the','large','small','round','hand','person','floor','background'}

def visual_role(use):
    return {'location_only':'location','approach':'approach','interior':'entry',
            'search':'browse','rollout':'browse','denim_patch':'detail',
            'inspection':'detail'}.get(use,use)

def distinct_hunt_sources(group,sources,mapping,sharp,target):
    """Choose from all original sources in a native group, not only the short
    preview picks. Distinguish browsing subjects with cached visible object
    labels; suppress likely redundant views without claiming item identity."""
    candidates=[]
    for name in group:
        l=mapping[name]['label']; src=sources[name]
        wins=src['policy']['windows']
        ts=object_tokens(l)
        for w in wins:
            r=visual_role(w['use'])
            x=best(name,[(w['use'],*frames(w['start'],w['end']))],sharp)
            if x:candidates.append(dict(shot=x,role=r,tokens=ts,window=w))
    # Prefer specific inspection over generic browsing when object cues overlap.
    # Location beats are unique; browse beats can be distinct subjects.
    priority={'detail':4,'location':3,'entry':2,'approach':2,'browse':1}
    chosen=[]
    for c in sorted(candidates,key=lambda c:(-priority.get(c['role'],0),-c['shot']['dur'],
                                            sources[c['shot']['src']]['capture_order'])):
        a=c['role']; t=c['tokens']; name=c['shot']['src']
        if any(v['shot']['src']==name or
               (a in ('location','approach','entry') and a==v['role']) or
               (a in ('browse','detail') and v['role'] in ('browse','detail') and
                ((t and v['tokens'] and (t<=v['tokens'] or v['tokens']<=t)) or
                 (a==v['role'] and (not t or not v['tokens'])))) for v in chosen):continue
        chosen.append(c)
    available=max(2,math.floor(target[1]*FPS/MIN_FRAMES))
    chosen=chosen[:available]
    if not chosen:return []
    cap=min(MAX_FRAMES,math.floor(target[1]*FPS/len(chosen)))
    picks=[]
    for c in chosen:
        w=c['window'];x=best(c['shot']['src'],[(w['use'],*frames(w['start'],w['end']))],sharp,cap=cap)
        if x:picks.append(x)
    return picks

def inspect_edit_history(directory):
    """Read existing Studio plan/graph/delivery/history JSON records. This is
    a bounded receipt audit, not proof of global never-used status."""
    valid=lambda h:isinstance(h,str) and re.fullmatch('[0-9a-f]{64}',h)
    def digest(v):
        h=v.get('sha256') if isinstance(v,dict) else None
        return h if valid(h) else None
    used=set();exposed=set();documents=sorted(directory.glob('*.json'))
    def touch(h):
        if valid(h):used.add(h);exposed.add(h)
    for p in documents:
        x=json.loads(p.read_text())
        studio=x.get('studio') or {}
        for table in (x.get('sources'),studio.get('sources')):
            if isinstance(table,dict):
                exposed.update(h for v in table.values() if (h:=digest(v)))
        for s in x.get('shots',[]):
            name=s.get('src');h=digest((studio.get('sources') or {}).get(name))
            if not h and isinstance(name,str):
                match=re.fullmatch(r'([0-9a-f]{64})\.[a-zA-Z0-9]+',name)
                h=match.group(1) if match else None
            touch(h)
        graph=x.get('graph')
        if isinstance(graph,dict):
            for scene in graph.get('scenes',[]):touch(scene.get('sha256'))
            exposed.update(h for h in graph.get('source_ids',{}) if valid(h))
        if isinstance(x.get('assets'),dict):
            for v in x['assets'].values():
                h=digest(v)
                if h and v.get('edits'):touch(h)
        if p.name.startswith('delivered-'):touch(p.stem[10:])
    audit=dict(prior_used=sorted(used),prior_exposed=sorted(exposed),records=len(documents))
    history_exclusions(audit)
    return audit

def history_exclusions(audit):
    """Fail closed for explicit novelty tests; exclude even previously exposed
    sources, not only shots used in a rendered cut. Hashes, not file names."""
    if not isinstance(audit,dict) or not isinstance(audit.get('records'),int) or audit['records']<1:
        raise ValueError('Missing inspected edit history')
    lists=[audit.get(k) for k in ('prior_used','prior_exposed')]
    if any(not isinstance(xs,list) or any(not isinstance(h,str) or not re.fullmatch('[0-9a-f]{64}',h) for h in xs) for xs in lists):
        raise ValueError('Invalid edit history digest list')
    return set(lists[0])|set(lists[1])

def morning_role(s,label):
    subject=s['policy']['subject']
    if subject=='coffee':return 'morning'
    if subject=='road':return 'travel'
    if subject=='approach':return 'approach'
    if subject in ('storage','work'):return subject
    if subject=='storefront' and re.search(r'\b(?:coffee shop|caf[eé])\b',str(label.get('description',''))+' '+str(label.get('objects',[])),re.I):return 'cafe_exterior'
    return None

def morning_picks(pool,mapping,sharp,target):
    """One coffee anchor and optional earlier co-located arrival context.
    Keep distinct candidates, not an obligatory daily checklist. Same-day alone
    is not sufficient to link cafe/road footage; absent location leaves a solo
    coffee candidate. A short alternative doesn't inflate primary duration."""
    def role(n):return morning_role(pool[n],mapping[n]['label'])
    def cells(n):return set(mapping[n]['capture'].get('cells') or [])
    bank=[]
    for n,s in sorted(pool.items()):
        r=role(n)
        if not r:continue
        x=best(n,[(w['use'],*frames(w['start'],w['end'])) for w in s['policy']['windows']],sharp,min_frames=FPS)
        if x:bank.append((r,x))
    coffees=[x for r,x in bank if r=='morning' and x['output_frames']>=MIN_FRAMES]
    if not coffees:return [],[],[]
    def compatible(x,y):
        a,b=x['src'],y['src']
        return (pool[a]['captured']<=pool[b]['captured'] and
                pool[b]['captured']-pool[a]['captured']<=7200 and bool(cells(a)&cells(b)))
    choices=[]
    for coffee in coffees:
        picks=[coffee]; present=['morning']
        for r in ('travel','cafe_exterior','approach','storage','work'):
            usable=[x for rr,x in bank if rr==r and x['output_frames']>=MIN_FRAMES and
                    (compatible(x,coffee) if r in ('travel','cafe_exterior','approach') else
                     0<=pool[x['src']]['captured']-pool[coffee['src']]['captured']<=7200)]
            if usable:
                picks.append(max(usable,key=lambda x:(x['output_frames'],pool[x['src']]['captured'],x['src'])))
                present.append(r)
        choices.append((picks,present))
    picks,present=max(choices,key=lambda pair:(len(pair[1]),sum(x['output_frames'] for x in pair[0]),-pool[pair[0][0]['src']]['captured']))
    # Distribute remaining frame budget across distinct optional roles, never
    # stretch a short clip or exceed the recipe duration.
    budget=math.floor(target[1]*FPS)
    if sum(x['output_frames'] for x in picks)>budget:
        cap=budget//len(picks)
        picks=[best(x['src'],[(w['use'],*frames(w['start'],w['end'])) for w in pool[x['src']]['policy']['windows']],sharp,cap=cap) for x in picks]
        picks=[x for x in picks if x]
        present=[role(x['src']) for x in picks]
    chosen={x['src'] for x in picks}
    alternates=[dict(role=r,shot=x) for r,x in bank if x['src'] not in chosen and r=='morning']
    return picks,present,alternates

def run(rows,measurements,metadata,bible,*,exclude_history=None):
    input_count=len(rows)
    exclusions=history_exclusions(exclude_history) if exclude_history is not None else set()
    rows=[r for r in rows if r['digest'] not in exclusions]
    excluded=input_count-len(rows)
    # Reuse the same verified source identity/policy and previously established
    # groups. A context-only or absent source is never an editable candidate.
    replay=A.assemble(rows,measurements,metadata)
    mapping={r['local_name']:r for r in rows}; by_id={m['id']:m for m in metadata if m}
    sources={}; sharp={}
    for i,row in enumerate(sorted(rows,key=lambda r:((r.get('capture') or {}).get('captured',0),r['digest']))):
        name=row['local_name']; l=row['label']; m=measurements.get(name)
        c=row.get('capture'); md=by_id.get(row.get('id'))
        if not (m and c and md and m['sha256']==row['digest']==c['sha256'] and md['md5']==c['md5'] and abs(m['seconds']-l['duration'])<=.05):continue
        policy,private=A.policy_for(l)
        if not policy or private:continue
        sources[name]=dict(src=name,digest=row['digest'],kind='video',seconds=m['seconds'],
                           captured=c['captured'],capture_order=i,has_audio=False,
                           description=l['description'],policy=policy,moments=l.get('moments',[]))
        sharp[name]=m['sharp']
    results=[]
    for r in replay['results']:
        if not r.get('plan'):continue
        base=sum(x['dur'] for x in r['plan']['shots'])
        if r['kind']=='hunt':
            # Expand distinct previously selected beats to the real legal range;
            # never bring back the discarded trailing repeat.
            group=list(r['plan']['sources_seen'])
            orig={name:sources[name] for name in group}
            selected=[]
            for p,original in zip(r['picks'],r['plan']['shots']):
                name=p['source']; wins=[]
                for w in sources[name]['policy']['windows']:
                    if w['use']==p['source_use'] and w['start']<=p['at']+1e-7 and p['at']+p['dur']<=w['end']+1e-7:
                        wins.append((w['use'],*frames(w['start'],w['end'])))
                s=best(name,wins,sharp)
                # A previously legal 1.25s authored slot can begin off the frame
                # grid; inward rounding must not discard it.
                selected.append(s if s and s['dur']>=original['dur'] else deepcopy(original))
            target=bible['series']['The_Hunt']['seconds']
            if all(object_tokens(mapping[n]['label']) for n in group):
                selected=distinct_hunt_sources(group,sources,mapping,sharp,target)
            result=episode('The_Hunt',target,selected,orig,sharp,
                           required=('location','browse','detail'),
                           present=[visual_role(s['source_use']) for s in selected],baseline=base)
            result['capture_date']=A.day(min(v['captured'] for v in orig.values()))
            result['story']=r['story']
            results.append(result)
        elif r['kind']=='item_continuity':
            # Preserve exact existing, story-specific carry and detail choices.
            # A continuity insert is not a complete find-to-sale story.
            local={}; local_sharp={}
            for p in r['picks']:
                name=p['source']; row=mapping[name]; m=measurements[name]
                if name in sources:local[name]=sources[name]
                else:
                    l=row['label']; nodes=[n for n in A.visible_nodes(A.matrix({row['digest']:l},[],{})) if set(n['tags']['unit'])&set(r['units']) and r['story'] in n['tags']['story']]
                    pol,_=A.policy_for(l,nodes)
                    local[name]=dict(src=name,digest=row['digest'],kind='video',seconds=m['seconds'],capture_order=row['capture']['captured'],
                        captured=row['capture']['captured'],description=l['description'],policy=pol,has_audio=False)
                # Rebase all ordering to capture timestamps.
                local[name]=dict(local[name],capture_order=row['capture']['captured'])
                local_sharp[name]=m['sharp']
            results.append(episode('item_continuity',[15,30],r['plan']['shots'],local,local_sharp,
                                   required=('original_find','research','sale'),present=(),baseline=base))
    # Morning only; afternoon material or another day's coffee is not a morning beat.
    for date in sorted({A.day(s['captured']) for s in sources.values() if s['policy']['subject']=='coffee'}):
        morning={n:s for n,s in sources.items() if A.day(s['captured'])==date and
                 A.datetime.fromtimestamp(s['captured'],A.PT).hour<12}
        shots,present,alternates=morning_picks(morning,mapping,sharp,bible['series']['Morning_Grind']['seconds'])
        if not shots:continue
        names={x['src'] for x in shots}
        result=episode('Morning_Grind',bible['series']['Morning_Grind']['seconds'],shots,
                       {n:morning[n] for n in names},sharp,required=('morning','travel'),present=present)
        result.update(capture_date=date,roles=present,alternate_options=alternates)
        results.append(result)
    # A multi-item walkthrough is a different story from the same-item insert.
    # Only explicit weekly-haul visible moments inside listed review ranges count.
    haul=defaultdict(list)
    for n,s in sources.items():
        for m in s['moments']:
            use=m.get('use')
            if 'weekly-haul' not in m.get('stories',[]) or use not in HAUL_BEATS:continue
            for w in s['policy']['windows']:
                a=max(w['start'],m['start_ms']/1000); b=min(w['end'],m['end_ms']/1000)
                if b>a:haul[(HAUL_BEATS[use],n,w['use'])].append((a,b))
    selected={}
    for (beat,n,use),rs in sorted(haul.items()):
        x=best(n,[(use,*frames(a,b)) for a,b in merged(rs)],sharp)
        if x and (beat not in selected or x['dur']>selected[beat]['dur']):selected[beat]=x
    if selected:
        names={s['src'] for s in selected.values()}
        results.append(episode('weekly_haul',[15,30],list(selected.values()),
                               {n:sources[n] for n in names},sharp,
                               required=('overview','multiple_distinct_details'),
                               present=[*selected, *(['multiple_distinct_details'] if len(set(selected)-{'overview'})>=3 else [])]))
    return dict(records=replay['records'],input_records=input_count,excluded_prior_sources=excluded,
                history_records=exclude_history['records'] if exclude_history is not None else None,
                verified_editable_originals=len(sources),results=results)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest',required=True,type=Path)
    p.add_argument('--measurements',required=True,type=Path)
    p.add_argument('--metadata',required=True,type=Path)
    p.add_argument('--bible',required=True,type=Path)
    p.add_argument('--media',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    history=p.add_mutually_exclusive_group()
    history.add_argument('--exclude-history',type=Path,help='Existing inspected prior edit hash audit; no prior sources are eligible')
    history.add_argument('--history-dir',type=Path,help='Audit existing Studio receipt JSON files and exclude exposed hashes')
    a=p.parse_args(); m=json.loads(a.measurements.read_text())
    for name,row in m.items():
        with (a.media/name).open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=row['sha256']:raise ValueError('Source bytes changed')
    r=run(json.loads(a.manifest.read_text()),m,json.loads(a.metadata.read_text()),json.loads(a.bible.read_text()),
          exclude_history=(inspect_edit_history(a.history_dir) if a.history_dir else
                           json.loads(a.exclude_history.read_text()) if a.exclude_history else None))
    with a.output.open('x') as f:json.dump(r,f,indent=2)
    for x in r['results']:print({k:v for k,v in x.items() if k!='plan'})
if __name__=='__main__':main()
