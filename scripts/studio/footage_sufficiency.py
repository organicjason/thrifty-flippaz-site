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
MIN_FRAMES=30
MAX_FRAMES=102  # raw selects, not a final rhythm instruction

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

def run(rows,measurements,metadata,bible):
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
        shots=[]
        for n,s in morning.items():
            if s['policy']['subject'] not in ('coffee','road','approach','storage','work'):continue
            x=best(n,[(w['use'],*frames(w['start'],w['end'])) for w in s['policy']['windows']],sharp)
            if x:shots.append(x)
        results.append(episode('Morning_Grind',bible['series']['Morning_Grind']['seconds'],shots,morning,sharp,
                               required=('morning','travel'),present=[s['source_use'] for s in shots]))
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
    return dict(records=replay['records'],verified_editable_originals=len(sources),results=results)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest',required=True,type=Path)
    p.add_argument('--measurements',required=True,type=Path)
    p.add_argument('--metadata',required=True,type=Path)
    p.add_argument('--bible',required=True,type=Path)
    p.add_argument('--media',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    a=p.parse_args(); m=json.loads(a.measurements.read_text())
    for name,row in m.items():
        with (a.media/name).open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=row['sha256']:raise ValueError('Source bytes changed')
    r=run(json.loads(a.manifest.read_text()),m,json.loads(a.metadata.read_text()),json.loads(a.bible.read_text()))
    with a.output.open('x') as f:json.dump(r,f,indent=2)
    for x in r['results']:print({k:v for k,v in x.items() if k!='plan'})
if __name__=='__main__':main()
