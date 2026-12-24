"""Private discovery before routing. Never promote review evidence to authorized edit windows."""
import time
from video_chapters import assign
from video_memory import day_windows
from video_timeline import blocks
from video_intake import WORK
from video_labels import HUNT_SHOTS

def review_day(d,clock,day):
    corrections=d.boundaries
    hints=assign(clock,d.chapter_notes(),time.time())
    evidence={}
    for h,item in clock.items():
        meta=d.known.get(next((k for k,v in d.inputs.items() if v==h),''),{})
        label=d.reviewed.get(h) or d.phone_labels.get(h) or {}
        if not label and meta:
            record=d.read_json('pending/'+meta['Hashes']['md5']+'.json')
            if record and record['sha256']==h:label=record.get('label') or {}
        evidence[h]=dict(label,ids=item['ids'],captured=item['captured'],kind=item['kind'])
    days=day_windows(evidence,clock,{},[],d.phone_labels,d.intents,hints,set(),corrections)
    rows={r['source']:r for r in days.get(day,{}).get('rows',[])}
    hunt_cells={cell for h,item in clock.items() if h not in rows and h not in d.denied and
                not evidence[h].get('private',True) and evidence[h].get('subject') in HUNT_SHOTS
                for cell in item.get('cells',[])}
    stopped=set(d.denied)|set(d.screen_digests)
    for h in rows:
        if any(WORK+'/'+k+'/'+h+'.json' in d.known for k in ('delivered','story-drafts')):stopped.add(h)
    ledger=[];sessions=[];current=None;prev=None
    for block in blocks(clock)['days'].get(day,[]):
        for h in block['sources']:
            r=rows[h];raw=clock[h];lab=evidence[h]
            if raw['kind'] not in ('video','photo'):continue
            phone=d.phone_labels.get(h,{})
            if (h in stopped or r['status']=='excluded' or raw['basis']=='export' or
                any(x.get('private') or x.get('issue') or x.get('subject') in ('screen','conflict') for x in (lab,phone))):
                ledger.append([h,'restricted']);continue
            if raw['kind']=='video' and (raw['basis']!='com.apple.quicktime.creationdate' or not
                 (raw.get('camera_upload') or h in d.inputs.values() or h in d.unclassified)):
                ledger.append([h,'unverified_origin']);continue
            chapter=hints.get(h,{})
            label=r['activity']
            if label=='Unclassified' and hunt_cells.intersection(raw.get('cells',[])):label='Prior Hunt area'
            key=(block['start'],r['part'],chapter.get('since'),lab.get('session'))
            fresh=key!=prev or (r['place_change']=='different area' and not chapter and not lab.get('session'))
            if fresh:
                current=[];sessions.append(current)
            prev=key
            if not current or current[-1]['activity']!=label:current.append(dict(activity=label,clips=[]))
            current[-1]['clips'].append(dict(sha256=h,captured=r['captured'],kind=r['kind']))
            ledger.append([h,'review'])
    return dict(sessions=sessions,render=False),dict(ledger=ledger,rows=rows,phone=d.phone_labels,labels=evidence,hints=hints,
            blocked=sorted(stopped),indexed=list(d.inputs.values())+list(d.unclassified))
