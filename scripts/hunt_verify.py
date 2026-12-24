"""Independent pre-render accounting from source records. No planner imports."""
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import json,sys
from collections import Counter,defaultdict

def verify(src,plan,day):
    clock,raw,excluded,intent,patches,version,limit=src
    assert plan['day']==day and plan['series']=='The_Hunt' and plan['render'] is False
    times=sorted((v['captured'],h) for h,v in clock.items() if v.get('captured') and datetime.fromtimestamp(v['captured'],ZoneInfo('America/Los_Angeles')).date().isoformat()==day)
    inputs={r[0]:r[1:] for r in raw}
    assert len(inputs)==len(raw)
    stops=set();manual={}
    for patch in patches:
        stops.update(patch.get('stop_after',[]));manual.update(patch.get('group',{}))
    prior=0;part=0
    expected=defaultdict(list);info={};videos=0;missing=0;waiting=[]
    for stamp,h in times:
        if stamp-prior>=3600:part+=1
        prior=stamp
        key=part,manual.get(h)
        if h in stops:part+=1
        item=clock[h]
        if item['kind']!='video':continue
        videos+=1
        if h in excluded or intent.get(h) in ('exclude_test','morning_open') or item['basis']!='com.apple.quicktime.creationdate':continue
        if h not in inputs:
            missing+=1
            continue
        x,override,phone=inputs[h]
        assert x['sha256']==h
        if x.get('sale_slug') or x['routing']['private']:continue
        lab=override or (x.get('label') if x.get('label_version')==version else None)
        if not lab or any(l is not None and (l.get('private',True) or l.get('issue') or l.get('candidate_unit') or l.get('decision','Candidate')!='Candidate' or l.get('subject') in ('screen','conflict')) for l in [lab,phone]):continue
        subject=lab['subject']
        if subject not in ('entry','approach','storefront','rack','fresh_rack','inspection'):continue
        if lab.get('sequence') and lab['sequence']['series']!='The_Hunt':continue
        windows=[[v['start'],v['end']] for v in lab.get('windows',[]) if v['use'] in ('interior','approach','location_only','search','rollout')]
        if not windows or abs(lab['duration']-x['seconds'])>.05:continue
        assert all(0<=a<b<=x['seconds']+.05 for a,b in windows)
        expected[key,lab.get('session')].append(h)
        info[h]=(stamp,subject,windows)
    actual=[];sections=0
    for batch in plan['batches']:
        ids=[]
        for sec in batch['sections']:
            assert sec['clips']
            sections+=1
            for clip in sec['clips']:
                h=clip['sha256'];ids.append(h)
                assert info[h]==(clip['captured'],sec['section'],clip['windows'])
        assert ids and len(ids)<=limit
        actual.append((batch['session'],tuple(ids)))
    want=[(session,tuple(ids[i:i+limit])) for (_,session),ids in expected.items() for i in range(0,len(ids),limit)]
    assert Counter(want)==Counter(actual)
    assert sum(plan['counts'].values())==videos and len(info)==plan['counts'].get('eligible',0)
    return dict(videos=videos,eligible=len(info),sessions=len(expected),sections=sections,batches=len(actual),unbound=missing)

if __name__=='__main__':
    snapshot,groups,day=sys.argv[1:]
    result=verify(json.loads(Path(snapshot).read_text()),json.loads(Path(groups).read_text()),day)
    print('Verified',json.dumps(result))
