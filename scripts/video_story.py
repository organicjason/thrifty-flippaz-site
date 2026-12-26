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

from video_api import Hold, need, file_hash, fingerprint
from video_labels import HUNT_SHOTS, valid_windows
from video_rules import seconds_scores

from studio.motion import F, FPS, GRID_S, to_frames
BEAT_F=math.ceil(GRID_S*FPS)   # source room one beat needs


def beats(frames):
    """How many 1.25 s benchmark beats a scene lasts, or 0 when it is not on the beat."""
    n=round(frames/(GRID_S*FPS))
    return n if n>0 and to_frames(n*GRID_S)==frames else 0


WINDOWS={'approach','interior','location_only','search','rollout','inspection','denim_patch'}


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
             '-an','-vf',f'fps={FPS},scale=72:128,format=gray','-f','rawvideo','-'],timeout=150,
             stderr=subprocess.DEVNULL)
        frames=np.frombuffer(raw,dtype=np.uint8).reshape((-1,128,72))
        ok=[]; last=None; still=0
        for a in frames:
            delta=cv2.absdiff(a,last).mean() if last is not None else 0
            still=still+1 if last is not None and delta<0.75 else 0
            good=(10<a.mean()<246 and a.std()>6 and delta<65 and
                  cv2.Laplacian(a,cv2.CV_32F).var()>5)
            ok.append(good)
            if still>=F(12):
                ok[-still:]=[False]*still
            last=a
        windows=[]
        for w in story_ranges(dict(x,label=label)):
            left=math.ceil(w['start']*FPS)
            right=min(len(ok),math.floor(w['end']*FPS))
            start=left
            for i in range(left,right+1):
                if i==right or not ok[i]:
                    if i-start>=F(12):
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
    """Allocate distinct, chronological sections of the approved windows, on the benchmark beat."""
    from video_timeline import blocks
    need(len({x['label'].get('session') for x in indexes})==1,'mixed outings')
    need(len({x['sha256'] for x in indexes})==len(indexes),'duplicate story input')
    partition=blocks({x['sha256']:x for x in indexes})
    need(len(partition['days'])==1 and not partition['undated'],'mixed outings')
    window=indexes[0].get('day_window')
    if window:
        need(window[0] in partition['days'] and all(x.get('day_window')==window and
             x.get('day_basis') in {'event','chapter','owner','note','match','activity'} for x in indexes),
             'mixed day windows')
    else:
        need(all(not x.get('day_window') for x in indexes) and
             sum(map(len,partition['days'].values()))==1,'mixed outings')
    morning=all(x['routing']['series']=='Morning_Grind' for x in indexes)
    if morning:
        need(all(x['label'].get('editorial_purpose')=='morning_open' for x in indexes),
             'missing morning context')
    from studio import direct
    limit=7  # Studio permits at most 60% of video time from one original.
    choices=[]
    sources=[]
    sharp={}
    for x,sheet in sorted(zip(indexes,sheets),key=lambda z:z[0]['captured']):
        need(not x['routing']['private'] and file_hash(sheet)==x['sheet_sha256'],'unverified sheet')
        scores=seconds_scores(sheet,x['seconds'])
        windows=story_ranges(x)
        name=x['sha256']+'.MOV'
        if not windows:
            continue
        sources.append(dict(src=name,kind='video',seconds=x['seconds'],digest=x['sha256'],
                            policy=dict(item_specific=False,windows=windows,use=x['label']['use'])))
        sharp[name]=[s['sharp'] for s in scores for _ in range(2)]
        median=sorted(s['sharp'] for s in scores)[len(scores)//2]
        for w in windows:
            left=math.ceil(w['start']*FPS)
            right=math.floor(min(w['end'],x['seconds'])*FPS)
            # One bounded run of good picture per window. Avoid black or clipped footage.
            best=None
            for start in range(left,right-BEAT_F+1,F(6)):
                capacity=min(limit,(right-start)//BEAT_F)
                while capacity:
                    samples=scores[start//FPS:math.ceil((start+capacity*BEAT_F)/FPS)]
                    if samples and all(12<=s['bright']<=245 and s['spread']>=6 for s in samples):
                        if sum(s['sharp'] for s in samples)/len(samples)<.5*median:
                            capacity-=1
                            continue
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
            # Keep the opening within the measured hook. Never pad a short original.
            hook=direct.EXAMPLES['patina_v6']['steps'][0]['frames']//30   # reference frames per beat
            units=min(remaining,hook) if not spans else (2 if remaining%2==0 else min(3,remaining))
            x=c['x']
            spans.append(dict(sha256=x['sha256'],media_file=x['media'],source_frame=start,
                              frames=to_frames(units*GRID_S),evidence=c['w']['use'],subject=x['label']['subject'],
                              object=detail(x['label']),capture_time=x['captured'],
                              confirmed_walk=x.get('day_basis')=='note' and morning,
                              window=[c['w']['start'],c['w']['end']]))
            start+=units*BEAT_F
            remaining-=units
    need(len(spans)>=4,'missing beat evidence')
    date=datetime.fromtimestamp(spans[0]['capture_time'],ZoneInfo('America/Los_Angeles'))
    from editorial.continuity import brief
    series=indexes[0]['routing']['series']
    direction=brief(dict(series=series,stage='review',story=date.date().isoformat(),
                         sources=sorted(tally)),[])
    need(direction['status']=='preview' and not direction['publish'],'missing editorial direction')
    plan=direct.activity_plan(spans,morning,date,sources,sharp)
    plan['editorial']=direction
    for i,(span,shot) in enumerate(zip(spans,plan['shots'])):
        span['scene_number']=i+1
        span['card']={k:v for k,v in shot.items() if k not in ('src','source_use','at','dur')}
    return dict(series=series,version=2,story=True,
                review_only=True,style_profile=direction['profile'],studio_plan=plan,day_window=list(window) if window else None,
                motion=plan['motion'],fps=FPS,grid=GRID_S,scenes=spans,total_duration_sec=15,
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
    for shot,scene in zip(graph['studio_plan']['shots'],graph['scenes']):
        shot['captions']=scene['captions']
    graph['qa_verification']=dict(verified_caption_count=sum(len(s['captions']) for s in graph['scenes']),
        verified_sources=sum(bool(v) for v in cache.values()),silent=True,editorial_approval=None)


def render_story(d,graph,key):
    """Use the Studio B renderer inside deliver. All output stays under private previews."""
    from video_intake import WORK
    import os
    from render_video import scene_sources
    from studio import direct
    import cv2
    cv2.setNumThreads(1)
    graph=dict(graph,**scene_sources(d,graph['scenes']))
    scenes=graph['scenes']
    kinds=[s['card']['piece'] for s in scenes]
    plan=graph['studio_plan']
    need(plan['benchmark']==direct.BENCHMARK and plan['motion']=='b' and
         kinds[0]=='hook' and kinds[-1] in ('sticker','signoff') and
         kinds[plan['payoff']] in ('callout','gag_card') and
         all(beats(s['frames']) for s in scenes) and
         12<=sum(beats(s['frames']) for s in scenes)<=24 and graph['fps']==direct.render.FPS==FPS,
         'incomplete editorial draft')
    ready=WORK+'/previews/'+key+'.mp4'
    rec=d.read_json('review/'+key+'.json')
    if rec and ready in d.known:
        need(rec['graph']==graph and d.stat(ready)['Hashes']['md5']==rec['md5'],'changed story')
        return 'story verified'
    need(not rec and ready not in d.known and WORK+'/previews/'+key+'.plan.json' not in d.known,
         'incomplete private draft needs reconciliation')
    work=d.temp/key
    work.mkdir(exist_ok=True)
    shots=[]
    for s in scenes:
        h=s['sha256']
        file=d.fetch(s['media_file'],d.temp/(h+'.MOV'))
        need(file_hash(file)==h,'story source changed')
        a,b=s['window']
        need(a*FPS<=s['source_frame'] and s['source_frame']+s['frames']<=b*FPS,'outside evidence')
        shots.append(dict(s['card'],src=file.name,source_use=s['evidence'],at=s['source_frame']/FPS,
                          dur=beats(s['frames'])*GRID_S,captions=s.get('captions',[])))
    output=work/'story.mp4'
    need(shots==plan['shots'],'Studio plan differs from verified scenes')
    direct.render_plan(plan,str(d.temp),str(output))
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames',
          '-select_streams','v:0','-show_entries','stream=width,height,nb_read_frames,r_frame_rate',
          '-of','json',str(output)],timeout=100))['streams'][0]
    frames=int(probe['nb_read_frames'])
    need((probe['width'],probe['height'],probe['r_frame_rate'],frames)==
         (1080,1920,f'{FPS}/1',sum(s['frames'] for s in scenes)),'story encode failed')
    preview=work/'proof.jpg'
    subprocess.run(['ffmpeg','-nostdin','-y','-v','error','-xerror','-i',str(output),'-vf',
                    'fps=2,scale=144:256,tile=6x5','-frames:v','1',str(preview)],
                   capture_output=True,check=True,timeout=90)
    # Use the same source manifest and replay format as an explicit Studio request.
    from studio.workspace import attach
    mapping={shot['src']:dict(id=file_id,sha256=scene['sha256'],source_scope=scope)
             for shot,scene,file_id,scope in zip(shots,scenes,graph['source_ids'],graph['source_origins'])}
    sealed=dict(plan)
    attach(sealed,mapping,output)
    sealed['studio'].update(graph=key,request=None)
    d.put_json('previews/'+key+'.plan.json',sealed)
    d.put(WORK+'/previews/'+key+'.jpg',preview)
    context={s['sha256']:d.find_context[s['sha256']] for s in scenes
             if s['sha256'] in getattr(d,'find_context',{})}
    d.put_json('review/'+key+'.json',dict(graph=graph,sha256=file_hash(output),find_context=context,
        day_memory=getattr(d,'memory_key',None),plan_fingerprint=fingerprint(sealed),
        md5=file_hash(output,'md5'),preview_sha256=file_hash(preview),
        run_id=os.getenv('GITHUB_RUN_ID'),qa=dict(frames=frames,technical_checks=True,editorial_approval=None)))
    d.put(ready,output)
    return 'private story draft'


PRIVATE_DETAIL=re.compile(r'\S+@\S+|\d(?:[ .()+-]*\d){6,}')


def context_segment(text,start_ms,end_ms):
    """Keep what was said (Jay, 2026-12-25). Only an email or a phone or account length number is blanked, never the sentence."""
    text=''.join(c if c.isprintable() else ' ' for c in text).strip()
    text,removed=PRIVATE_DETAIL.subn('[number or email]',text)
    money=re.search(r'[$€£]|\b(dollars?|bucks?|worth|comps?|sold for)\b',text,re.I)
    state=('private_detail_removed' if removed else 'unverified_monetary_context_only' if money else 'unattributed_context_only')
    return dict(start_ms=start_ms,end_ms=end_ms,text=text,speaker='unverified',semantic_status=state)


def saved_transcripts(folder='.'):
    """What intake already transcribed for these exact originals, by SHA-256."""
    path=Path(folder)/'studio-index-context.json'
    rows=json.loads(path.read_text()).values() if path.is_file() else []
    return {r['source_sha256']:r['transcript']['segments'] for r in rows if (r.get('transcript') or {}).get('status') in ('speech','no_speech')}


def owner_context_transcript(source,h,provider,tmp):
    """Local speech context only. Never assert speaker identity or create publishable captions."""
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=duration:format=duration','-of','json',str(source)]))
    if not info.get('streams'): return []
    stream_duration=info['streams'][0].get('duration')
    duration=float(stream_duration if stream_duration not in (None,'N/A') else info['format']['duration'])
    segments=[]
    for start in range(0,math.ceil(duration),30):
        length=min(30,duration-start)
        if length<0.1: continue
        p=tmp/(h+f'-context-{start}.m4a')
        subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-ss',str(start),'-i',str(source),'-t',str(length),'-vn','-map','0:a:0','-ac','1','-ar','16000','-c:a','aac','-b:a','40k',str(p)],capture_output=True,check=True,timeout=60)
        for seg in provider.transcribe(p,length):
            text=seg['text'].strip()
            a,b=round((start+seg['start'])*1000),round((start+seg['end'])*1000)
            if text and 0<=a<b:segments.append(context_segment(text,a,b))
    return segments


def transcribe_staged():
    """Use the exact verified manifest; only actual speech is transcribed, never re-label sources."""
    from video_rules import ScriptProviders
    import tempfile,os,time
    owner=bool(os.environ.get('TF_OWNER_BUNDLE'))
    mapping=json.loads(Path('studio-inputs.json').read_text()) if owner else {}
    saved=saved_transcripts()
    labels=json.loads(Path('studio-labels.json').read_text())['labels'] if Path('studio-labels.json').is_file() else {}
    report=json.loads(Path(os.environ['TF_OWNER_CONTEXT']).read_text()) if owner else {}
    if owner and set(report)!={r['sha256'] for r in mapping.values()}:
        raise ValueError('Staged speech manifest mismatch')
    summary=dict(context_ok=0,context_failed=0,context_skipped=0,caption_ok=0,caption_failed=0,errors={})
    provider=ScriptProviders()
    # Same immutable private receipt store as source analysis. Caption scope
    # includes the exact speaker approval; context stays unattributed.
    sys.path.insert(0,str(Path(__file__).resolve().parent/'studio'))
    from source_analysis import Cache,CACHE,cached_speech,speech_receipt_ref
    speech_cache=Cache(CACHE)
    staged=json.loads(Path('studio-inputs.json').read_text())
    speech_refs={name:{} for name in staged}
    def note_error(stage,exc):
        # Only fixed operation names and exception class, never captured speech, paths or tokens.
        name=stage+':'+type(exc).__name__
        summary['errors'][name]=summary['errors'].get(name,0)+1
        print(f'Studio transcription {name}',flush=True)
    # The existing provider loads lazily only on a cache miss.
    with tempfile.TemporaryDirectory() as folder:
        tmp=Path(folder)
        records=tmp/'approvals'
        if not owner:
            from video_intake import WORK
            subprocess.run(['rclone','copy','tf:'+WORK,str(records),'--drive-skip-shortcuts',
                            '--include','/owner-speech-v1/*.json','--max-size','256k'],
                           check=True,capture_output=True,timeout=120)
        for stale in list(Path('media').glob('*.transcript.json'))+list(Path('media').glob('*.context-transcript.json')):
            stale.unlink()
        for source in [Path('media')/name for name in staged]:
            if source.suffix.lower() not in ('.mov','.mp4','.m4v'):
                continue
            h=file_hash(source)
            if staged[source.name]['sha256']!=h:
                raise ValueError('Staged speech source changed')
            record=records/'owner-speech-v1'/(h+'.json')
            approval=report[h].get('speech_approval') if owner else (json.loads(record.read_bytes()) if record.is_file() else None)
            screen=(mapping[source.name].get('owner_review',{}).get('use') in ('buyer_message','account_check') if owner
                    else labels.get(h,{}).get('subject')=='screen')
            if not screen:
                started=time.monotonic()
                try:
                    context=cached_speech(speech_cache,source,h,'context',None,
                                          lambda:saved[h] if h in saved else owner_context_transcript(source,h,provider,tmp))
                    source.with_suffix('.context-transcript.json').write_text(json.dumps(dict(sha256=h,segments=context)))
                    speech_refs[source.name]['context']=speech_receipt_ref(h,'context',None,context)
                    summary['context_ok']+=1
                    print(f'Context transcribed: source {summary["context_ok"]+summary["context_failed"]}, {len(context)} usable segments, {time.monotonic()-started:.1f}s',flush=True)
                except Exception as exc:
                    summary['context_failed']+=1
                    note_error('context',exc)
            else:
                summary['context_skipped']+=1
            if approval is None or screen:
                continue
            try:
                segments=cached_speech(speech_cache,source,h,'caption',approval,
                                       lambda:captions(source,h,approval,provider,tmp))
                source.with_suffix('.transcript.json').write_text(json.dumps([
                    dict(s,start=s['start_ms']/1000,end=s['end_ms']/1000) for s in segments]))
                speech_refs[source.name]['caption']=speech_receipt_ref(h,'caption',approval,segments)
                summary['caption_ok']+=1
            except Exception as exc:
                if not owner: raise
                summary['caption_failed']+=1
                note_error('verified_caption',exc)
    Path('studio-speech-references.json').write_text(json.dumps(speech_refs,sort_keys=True))
    if owner:
        # A failed recognizer must not spend money on a plan missing requested speech evidence.
        # No fabricated captions; retain the per-source diagnostics for repair.
        Path('studio-transcription-summary.json').write_text(json.dumps(summary))
        print('Studio speech summary: '+json.dumps(summary,sort_keys=True),flush=True)
        if summary['context_failed'] or summary['caption_failed']:
            raise Hold('owner speech recognition incomplete')


if __name__=='__main__' and sys.argv[1:]==['--verified-stage']:
    transcribe_staged()

