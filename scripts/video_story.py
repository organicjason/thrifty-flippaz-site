"""The Hunt inside the production graph. Use Studio B pieces with source-bound evidence."""
from collections import Counter
from datetime import datetime
import json
import math
from pathlib import Path
import re
import subprocess
import sys
from zoneinfo import ZoneInfo

from video_api import Hold, need, file_hash
from video_labels import HUNT_SHOTS, valid_windows
from video_rules import seconds_scores

FPS=24
GRID=30
WINDOWS={'approach','interior','location_only','search','rollout','inspection','denim_patch'}
DETAIL={'inspection','denim_patch','rollout','search'}


def verified_ranges(record,h):
    """Only explicit first-party, single-speaker intervals. No voice inference."""
    if (not re.fullmatch('[0-9a-f]{64}',h) or not isinstance(record,dict) or record.get('version')!=1 or
            record.get('sha256')!=h or record.get('approved_by')!='Jay' or
            record.get('private') is not False or record.get('speaker')!='Jay'):
        return []
    ranges=record.get('ranges')
    if not isinstance(ranges,list):
        return []
    result=[]
    for row in ranges:
        if not isinstance(row,dict) or row.get('only_speaker') is not True:
            return []
        a,b=row.get('start_ms'),row.get('end_ms')
        if type(a)!=int or type(b)!=int or not 0<=a<b or b-a>30000 or (result and a<result[-1][1]):
            return []
        result.append((a,b))
    return result


def captions(source,h,record,ai,temp):
    """Transcribe only ranges verified against these exact bytes. Keep words local."""
    from compile_scene_graph import safe_text
    spans=verified_ranges(record,h)
    if not spans:
        return []
    need(file_hash(source)==h,'voice source changed')
    words=[]
    for i,(a,b) in enumerate(spans):
        audio=temp/(h+f'-voice-{i}.m4a')
        subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-i',str(source),
                        '-af',f'atrim=start={a/1000}:end={b/1000},asetpts=PTS-STARTPTS',
                        '-vn','-ac','1','-ar','16000','-c:a','aac','-b:a','40k',str(audio)],
                       capture_output=True,check=True,timeout=60)
        for seg in ai.transcribe(audio,(b-a)/1000):
            lo=a+round(seg['start']*1000)
            hi=a+round(seg['end']*1000)
            text=seg['text'].strip()
            if not text or len(text)>65 or not a<=lo<hi<=b or len(text)*1000>(hi-lo)*22:
                continue
            try:
                safe_text(text)
            except Hold:
                continue
            words.append(dict(sha256=h,start_ms=lo,end_ms=hi,text=text))
    return words


def shot_caption(segments,h,start,n):
    end=start+n
    return [dict(text=s['text'],start=math.ceil(s['start_ms']*FPS/1000)-start,
                 end=math.floor(s['end_ms']*FPS/1000)-start,
                 source=h,start_ms=s['start_ms'],end_ms=s['end_ms'])
            for s in segments if s['sha256']==h and start*1000<=s['start_ms']*FPS
            and s['end_ms']*FPS<=end*1000 and (s['end_ms']-s['start_ms'])>=450]


def trimmed_broll(d,x,label):
    """Non-destructive edit decisions on the original frame clock. No export or source move."""
    from video_labels import unknown
    h=x['sha256']
    key='edits/broll-v1/'+h+'.json'
    previous=d.read_json(key)
    if previous is not None:
        need(previous['source']==h and previous['label']==label,'B-roll evidence changed')
        windows=previous['kept']
    else:
        import numpy as np
        import cv2
        source=d.fetch(x['media'],d.temp/(h+'.MOV'))
        need(file_hash(source)==h,'B-roll source changed')
        # Analyze small luminance samples at the output frame rate, never original audio.
        raw=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(source),
             '-an','-vf','fps=24,scale=72:128,format=gray','-f','rawvideo','-'],timeout=150,
             stderr=subprocess.DEVNULL)
        frames=np.frombuffer(raw,dtype=np.uint8).reshape((-1,128,72))
        ok=[]; last=None; still=0
        for a in frames:
            delta=cv2.absdiff(a,last).mean() if last is not None else 0
            still=still+1 if last is not None and delta<0.75 else 0
            good=(10<a.mean()<246 and a.std()>6 and delta<65 and
                  cv2.Laplacian(a,cv2.CV_32F).var()>5)
            ok.append(good)
            if still>=12:
                ok[-still:]=[False]*still
            last=a
        windows=[]
        for w in story_ranges(dict(x,label=label)):
            left=math.ceil(w['start']*FPS)
            right=min(len(ok),math.floor(w['end']*FPS))
            start=left
            for i in range(left,right+1):
                if i==right or not ok[i]:
                    if i-start>=12:
                        windows.append(dict(w,start=start/FPS,end=i/FPS))
                    start=i+1
        d.put_json(key,dict(source=h,label=label,fps=FPS,kept=windows,review_only=True))
    if not windows:
        return unknown()
    need(valid_windows(label['subject'],windows,x['seconds']) and all(
        any(v['start']<=w['start']<w['end']<=v['end'] and w['use']==v['use']
            for v in label['windows']) for w in windows),'invalid B-roll trim')
    return dict(label,windows=windows)


def story_ranges(x):
    l=x.get('label',{})
    morning=l.get('editorial_purpose')=='morning_open'
    allowed={'road','coffee'} if morning else HUNT_SHOTS
    if (l.get('private',True) or l.get('subject') not in allowed or
            l.get('origin') not in ('vision','reviewed') or x.get('sale_slug') or l.get('sequence') or l.get('crop') or
            not valid_windows(l['subject'],l.get('windows'),l.get('duration')) or
            abs(l['duration']-x['seconds'])>.05 or not x.get('captured')):
        return []
    uses={'morning','travel'} if morning else WINDOWS
    return [w for w in l['windows'] if w['use'] in uses]


def detail(label):
    # Visible nouns only. Never infer price, authenticity, purchase or sale.
    nouns=('jacket','sweatshirt','hoodie','jeans','shirt','pants','boots','shoes','dress',
           'sweater','sunglasses','glasses','belt','bag','tray','clock','plate','bottle',
           'vase','mug','hat','coat','shorts','books','bowl','camera','lamp','tags','rack')
    return next((w for w in nouns if any(re.search(r'\b'+w+r'\b',s) for s in
                label.get('objects',[]) if isinstance(s,str))),None)


def compile_story(indexes,sheets):
    """Allocate distinct, chronological sections of the approved windows, on the 24 fps grid."""
    from video_timeline import blocks
    need(len({x['label'].get('session') for x in indexes})==1,'mixed outings')
    need(len({x['sha256'] for x in indexes})==len(indexes),'duplicate story input')
    partition=blocks({x['sha256']:x for x in indexes})
    need(sum(map(len,partition['days'].values()))==1 and not partition['undated'],'mixed outings')
    morning=all(x['routing']['series']=='Morning_Grind' for x in indexes)
    if morning:
        need(all(x['label'].get('editorial_purpose')=='morning_open' for x in indexes),
             'missing morning context')
    limit=8 if morning else 7
    choices=[]
    for x,sheet in sorted(zip(indexes,sheets),key=lambda z:z[0]['captured']):
        need(not x['routing']['private'] and file_hash(sheet)==x['sheet_sha256'],'unverified sheet')
        scores=seconds_scores(sheet,x['seconds'])
        for w in story_ranges(x):
            left=math.ceil(w['start']*FPS)
            right=math.floor(min(w['end'],x['seconds'])*FPS)
            # One bounded run of good picture per window. Avoid black or clipped footage.
            best=None
            for start in range(left,right-GRID+1,6):
                capacity=min(limit,(right-start)//GRID)
                while capacity:
                    samples=scores[start//FPS:math.ceil((start+capacity*GRID)/FPS)]
                    if samples and all(12<=s['bright']<=245 and s['spread']>=6 for s in samples):
                        score=sum(s['score'] for s in samples)/len(samples)
                        candidate=(capacity,score,-start)
                        best=max(best,candidate) if best else candidate
                        break
                    capacity-=1
            if best:
                choices.append(dict(x=x,w=w,at=-best[2],limit=best[0],units=0))
    # Reserve enough time for both sides of the story.
    tally=Counter()
    for _ in range(limit):
        for choice in choices:
            h=choice['x']['sha256']
            if sum(tally.values())==12:
                break
            if choice['units']<choice['limit'] and tally[h]<limit:
                choice['units']+=1
                tally[h]+=1
    need(sum(tally.values())==12 and len(tally)>=2,'hunt needs footage')
    spans=[]
    for c in choices:
        remaining=c['units']
        start=c['at']
        while remaining:
            units=2 if remaining in (2,4) else min(3,remaining)
            x=c['x']
            spans.append(dict(sha256=x['sha256'],media_file=x['media'],source_frame=start,
                              frames=units*GRID,evidence=c['w']['use'],subject=x['label']['subject'],
                              object=detail(x['label']),capture_time=x['captured'],
                              window=[c['w']['start'],c['w']['end']]))
            start+=units*GRID
            remaining-=units
    need(len(spans)>=4,'missing beat evidence')
    date=datetime.fromtimestamp(spans[0]['capture_time'],ZoneInfo('America/Los_Angeles'))
    stamp=date.strftime('%b %d').upper()
    if morning:
        # Use the walk and the drink only in observed order. No prices, unrelated outings or synthetic speech.
        uses=[s['evidence'] for s in spans]
        need(uses[0]=='travel' and uses[-1]=='morning' and uses==sorted(uses,reverse=True)
             and uses.count('morning')>=2,'missing beat evidence')
        reveal=uses.index('morning')
        for i,s in enumerate(spans):
            s['scene_number']=i+1
            if i==0:
                card=dict(piece='hook',kicker='MORNING GRIND / '+stamp,
                          lines=['My commute.', 'On foot.'])
            elif i==len(spans)-1:
                card=dict(piece='signoff',lines=['I pay rent', 'by the cup.'],foot='THRIFTY FLIPPAZ')
            elif i==reveal:
                card=dict(piece='reveal',kicker='THE COFFEE SHOP',lines=['Made it to', 'the office.'])
            elif i==1:
                card=dict(piece='callout',pos='top',label=date.strftime('%I:%M %p').lstrip('0'))
            else:
                card=dict(piece='footage')
            s['card']=card
        return dict(series='Morning_Grind',version=1,story=True,review_only=True,style_profile='Story_Cut',
                    motion='b',fps=FPS,grid=GRID,scenes=spans,total_duration_sec=15,
                    audio_track=dict(music_bed='none',voice_clips=[]),qa_verification={})
    payoff=max((i for i,s in enumerate(spans) if s['evidence'] in DETAIL and 0<i<len(spans)-1),default=None)
    need(payoff is not None,'missing beat evidence')
    cues={'rack':'Down the rail.','fresh_rack':'Fresh rack.','entry':'In I go.',
          'storefront':'Here we go.','approach':'Almost there.','inspection':'Look closer.'}
    shown=set()
    for i,s in enumerate(spans):
        obj=s['object']
        s['scene_number']=i+1
        if i==0:
            card=dict(piece='hook',kicker='THE HUNT / '+stamp,
                      lines=['Just looking.', 'That’s my story.'])
        elif i==len(spans)-1:
            card=dict(piece='signoff',lines=['My willpower','waited outside.'],foot='THRIFTY FLIPPAZ')
        elif i==payoff:
            card=dict(piece='reveal',kicker='THE DOUBLE TAKE',
                      lines=['I stopped for',('the '+obj+'.') if obj else
                             ('that rack.' if s['subject'] in ('rack','fresh_rack') else 'this detail.')])
        else:
            line=cues[s['subject']]
            if obj and obj not in shown:
                line=obj.capitalize()+'.'
            if line in shown:
                card=dict(piece='footage')
            else:
                card=dict(piece='callout',label=line,pos='top')
                shown.add(line)
                if obj: shown.add(obj)
        s['card']=card
    return dict(series='The_Hunt',version=1,story=True,review_only=True,style_profile='Story_Cut',
                motion='b',fps=FPS,grid=GRID,scenes=spans,total_duration_sec=15,
                audio_track=dict(music_bed='none',voice_clips=[]),qa_verification={})


def finish_voice(d,graph,ai):
    if not graph.get('story'):
        return
    cache={}
    for s in graph['scenes']:
        h=s['sha256']
        if h not in cache:
            receipt=d.read_json('owner-speech-v1/'+h+'.json')
            cache[h]=[]
            if verified_ranges(receipt,h):
                source=d.fetch(s['media_file'],d.temp/(h+'.MOV'))
                cache[h]=captions(source,h,receipt,ai,d.temp)
        s['captions']=shot_caption(cache[h],h,s['source_frame'],s['frames'])
    graph['qa_verification']=dict(verified_caption_count=sum(len(s['captions']) for s in graph['scenes']),
        verified_sources=sum(bool(v) for v in cache.values()),silent=True,editorial_approval=None)


def render_story(d,graph,key):
    """Use the Studio B renderer inside deliver. All output stays under private previews."""
    from video_intake import WORK
    import os
    from render_video import scene_sources
    sys.path.insert(0,str(Path(__file__).resolve().parent/'studio'))
    import render as studio
    import cv2
    cv2.setNumThreads(1)
    graph=dict(graph,**scene_sources(d,graph['scenes']))
    scenes=graph['scenes']
    kinds=[s['card']['piece'] for s in scenes]
    need(kinds[0]=='hook' and kinds[-1]=='signoff' and 'reveal' in kinds and
         all(s['frames']%GRID==0 and s['frames']>0 for s in scenes) and
         360<=sum(s['frames'] for s in scenes)<=720 and graph['fps']==studio.FPS==24,
         'incomplete editorial draft')
    ready=WORK+'/previews/'+key+'.mp4'
    rec=d.read_json('review/'+key+'.json')
    if rec and ready in d.known:
        need(rec['graph']==graph and d.stat(ready)['Hashes']['md5']==rec['md5'],'changed story')
        return 'story verified'
    work=d.temp/key
    work.mkdir(exist_ok=True)
    shots=[]
    for s in scenes:
        h=s['sha256']
        file=d.fetch(s['media_file'],d.temp/(h+'.MOV'))
        need(file_hash(file)==h,'story source changed')
        a,b=s['window']
        need(a*FPS<=s['source_frame'] and s['source_frame']+s['frames']<=b*FPS,'outside evidence')
        shots.append(dict(s['card'],src=file.name,at=s['source_frame']/FPS,
                          dur=s['frames']/FPS,captions=s.get('captions',[])))
    output=work/'story.mp4'
    studio.render(dict(motion='b',shots=shots),str(d.temp),str(output))
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames',
          '-select_streams','v:0','-show_entries','stream=width,height,nb_read_frames,r_frame_rate',
          '-of','json',str(output)],timeout=100))['streams'][0]
    frames=int(probe['nb_read_frames'])
    need((probe['width'],probe['height'],probe['r_frame_rate'],frames)==
         (1080,1920,'24/1',sum(s['frames'] for s in scenes)),'story encode failed')
    preview=work/'proof.jpg'
    subprocess.run(['ffmpeg','-nostdin','-y','-v','error','-xerror','-i',str(output),'-vf',
                    'fps=2,scale=144:256,tile=6x5','-frames:v','1',str(preview)],
                   capture_output=True,check=True,timeout=90)
    d.put(WORK+'/previews/'+key+'.jpg',preview)
    context={s['sha256']:d.find_context[s['sha256']] for s in scenes
             if s['sha256'] in getattr(d,'find_context',{})}
    d.put_json('review/'+key+'.json',dict(graph=graph,sha256=file_hash(output),find_context=context,
        md5=file_hash(output,'md5'),preview_sha256=file_hash(preview),
        run_id=os.getenv('GITHUB_RUN_ID'),qa=dict(frames=frames,technical_checks=True,editorial_approval=None)))
    d.put(ready,output)
    return 'private story draft'


def transcribe_staged():
    """The standalone Studio request uses the same hash and speaker restrictions."""
    from video_intake import WORK
    from video_rules import ScriptProviders
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        tmp=Path(folder)
        records=tmp/'approvals'
        subprocess.run(['rclone','copy','tf:'+WORK,str(records),'--drive-skip-shortcuts',
                        '--include','/owner-speech-v1/*.json','--max-size','256k'],
                       check=True,capture_output=True,timeout=120)
        for stale in Path('media').glob('*.transcript.json'):
            stale.unlink()
        for source in Path('media').iterdir():
            if source.suffix.lower() not in ('.mov','.mp4','.m4v'):
                continue
            h=file_hash(source)
            record=records/'owner-speech-v1'/(h+'.json')
            if not record.is_file():
                continue
            segments=captions(source,h,json.loads(record.read_bytes()),ScriptProviders(),tmp)
            if segments:
                source.with_suffix('.transcript.json').write_text(json.dumps([
                    dict(start=s['start_ms']/1000,end=s['end_ms']/1000,text=s['text']) for s in segments]))


if __name__=='__main__' and sys.argv[1:]==['--verified-stage']:
    transcribe_staged()
