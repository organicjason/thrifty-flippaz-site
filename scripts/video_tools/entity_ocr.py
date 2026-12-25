"""Opt-in, offline original-frame OCR evidence benchmark.
Uses the existing Studio media and observation intervals; never changes a source or grants edit clearance.
Install the pinned local OCR requirements before invocation. Run as a separate process (network denied).
"""
from collections import defaultdict
import re, unicodedata, math
STORES=("Goodwill Central Coast","Goodwill","Savers","Salvation Army","Grey Bears","Abbott's Thrift","Verve Coffee","Cat & Cloud")
BRANDS=("Adidas","Nike","Carhartt","Patagonia","The North Face","Levi's","Pendleton","Dooney & Bourke","Coach","Ghurka","Belstaff")
LEXICON={s:"store" for s in STORES}|{s:"brand" for s in BRANDS}

def norm(s):
    return ' '.join(re.findall(r'[a-z0-9]+',unicodedata.normalize('NFKC',s).casefold()))

def saved_word_candidates(rows):
    """Project the EXISTING Tesseract receipt through this exact lexicon.
    Tesseract's flat word list has no spatial grouping; even a repeat is only
    a text candidate, never verified brand/item/store identity. No inference.
    """
    readings=defaultdict(set)
    for frame in rows:
        tokens=norm(' '.join(frame['words'])).split()
        for canonical,kind in LEXICON.items():
            terms=norm(canonical).split()
            if any(tokens[i:i+len(terms)]==terms for i in range(len(tokens)-len(terms)+1)):
                readings[(canonical,kind)].add(frame['at'])
    return [dict(canonical=name,kind=kind,at_seconds=sorted(times),
                 status='repeated_exact_candidate' if len(times)>1 else 'single_exact_candidate',
                 provider='tesseract_saved_words')
            for (name,kind),times in sorted(readings.items())]


def rect(poly):
    x,y=zip(*poly);return min(x),min(y),max(x),max(y)

def adjacent(a,b):
    """Two OCR lines from the same view with aligned horizontal overlap and close vertical baselines."""
    x0,y0,x1,y1=rect(a['polygon']);u0,v0,u1,v1=rect(b['polygon'])
    h=max(y1-y0,v1-v0,1)
    overlap=max(0,min(x1,u1)-max(x0,u0))
    return (v0+v1>y0+y1 and overlap>=.50*min(x1-x0,u1-u0) and
            -.6*h<=v0-y1<=1.25*h and abs((v0+v1-y0-y1)/2)<=2*h)

def join_lines(rows):
    groups=defaultdict(list)
    for r in rows:groups[r['n'],r['ms'],r['tile']].append(r)
    for entries in groups.values():
        # Same frame AND same detector pass. No assembly from different places or samples.
        for a in entries:
            if len(norm(a['raw']))<3:continue
            for b in entries:
                if a is b or len(norm(b['raw']))<3 or not adjacent(a,b):continue
                for parts in ([a,b],*[ [a,b,c] for c in entries if c is not a and c is not b and len(norm(c['raw']))>=3 and adjacent(b,c)]):
                    raw=' '.join(p['raw'] for p in parts)
                    if len(norm(raw))>44:continue
                    x0,y0,x1,y1=rect([p for r in parts for p in r['polygon']])
                    yield dict(n=a['n'],ms=a['ms'],tile=a['tile'],raw=raw,confidence=min(p['confidence'] for p in parts),polygon=[[x0,y0],[x1,y0],[x1,y1],[x0,y1]],parts=[p['raw'] for p in parts],method='adjacent_lines',**{k:a[k] for k in ('frame_width','frame_height') if k in a})

def candidate(r):
    from rapidfuzz import fuzz
    q=norm(r['raw'])
    if len(q)<4 or not .85<=r['confidence']<=1:return None
    # Whole-string ratio instead of WRatio's high scores for arbitrary substrings.
    ranked=sorted(((fuzz.ratio(q,norm(k)),k) for k in LEXICON),reverse=True)
    score,name=ranked[0]; margin=score-ranked[1][0]
    # Nested exact "Goodwill" is a real parent name; never expand 'central' alone.
    if score==100:
        status='exact'
    elif score>=88 and margin>=12 and abs(len(q)-len(norm(name)))<=1 and len(q)>=5:
        status='near_full'
    elif score>=78 and margin>=20 and r.get('method')=='expanded_text_region' and len(q)>=4:
        status='partial_fuzzy'
    else:return None
    return {**r,'canonical':name,'kind':LEXICON[name],'match':status,'match_score':round(score,2),'margin':round(margin,2)}

def match(rows,recovery=()):
    # Return exact/near-full confirmed hits, and partial hypotheses separately.
    rr=list(rows)
    all_rows=rr+list(join_lines(rr))+list(recovery)
    hits=defaultdict(list)
    for r in all_rows:
        h=candidate(r)
        if h:hits[h['n'],h['canonical']].append(h)
    verified=[];leads=[]
    for (source,canonical),obs in sorted(hits.items()):
        # Tile duplicates are not independent evidence. Keep strongest detection per actual sample.
        by={}
        rank={'exact':3,'near_full':2,'partial_fuzzy':1}
        for h in obs:
            score=(rank[h['match']],h['confidence'],h['match_score'])
            if h['ms'] not in by or score>(rank[by[h['ms']]['match']],by[h['ms']]['confidence'],by[h['ms']]['match_score']):by[h['ms']]=h
        obs=[by[k] for k in sorted(by)]
        strong=[h for h in obs if h['match'] in ('exact','near_full')]
        # Require two independent frame samples, at least one literal exact read.
        if len(strong)>=2 and any(h['match']=='exact' for h in strong):
            verified.append(dict(n=source,canonical=canonical,kind=LEXICON[canonical],match='verified_text',observations=strong))
        elif len(obs)>=2:
            leads.append(dict(n=source,canonical=canonical,kind=LEXICON[canonical],match='corroborated_candidate',observations=obs))
        else:
            leads.append(dict(n=source,canonical=canonical,kind=LEXICON[canonical],match='single_candidate',observations=obs))
    # A more specific exact phrase wins at source level, without erasing raw parent observations.
    return verified,leads

def hints(verified,source,bounds):
    """Only safe canonical values at measured sample timestamps; no arbitrary OCR text in prompts."""
    out=[]
    for e in verified:
        if e['n']!=source or e['canonical'] not in LEXICON or e['match']!='verified_text':continue
        for o in e['observations']:
            t=o['ms']
            interval=next(([a,b] for a,b in bounds if a<=t<b),None)
            if interval:
                out.append(dict(canonical=e['canonical'],kind=LEXICON[e['canonical']],at_ms=t,observation_interval_ms=interval,match='verified_text'))
    return sorted(out,key=lambda x:(x['at_ms'],x['kind'],x['canonical']))



def enrich_telemetry(technical_analysis, ocr_receipt, source, source_sha256):
    """Use the existing observation packet, never untrusted OCR strings or match duration.
    Bind the receipt to the exact original verified on disk by run_batch.
    This prepares input for the existing one-shot model; it does not send a request.
    """
    if (ocr_receipt.get('source_sha256',{}).get(str(source))!=source_sha256
            or not re.fullmatch('[a-f0-9]{64}',source_sha256)):
        raise ValueError('OCR receipt source mismatch')
    bounds=technical_analysis['description_interval_bounds_ms']
    if not bounds or any(type(a) is not int or type(b) is not int or not 0<=a<b<=technical_analysis['duration_ms'] for a,b in bounds) or any(a[1]>b[0] for a,b in zip(bounds,bounds[1:])):
        raise ValueError('OCR observation bounds invalid')
    # Verify the allowlisted observations again, including repeat-frame evidence.
    accepted=[]
    for entry in ocr_receipt.get('verified',[]):
        if entry.get('n')!=source or entry.get('match')!='verified_text':continue
        name=entry.get('canonical')
        if name not in LEXICON:raise ValueError('non-lexicon OCR entity')
        observations=entry.get('observations',[])
        reads=[]
        for obs in observations:
            h=candidate(obs)
            if (not h or h['n']!=source or h['canonical']!=name or h['match'] not in ('exact','near_full')
                    or type(h['ms']) is not int or h['ms']<0 or h['ms']>=technical_analysis['duration_ms']):
                raise ValueError('invalid OCR text evidence')
            reads.append(h)
        if len({h['ms'] for h in reads})<2 or not any(h['match']=='exact' for h in reads):
            raise ValueError('OCR evidence not independently verified')
        accepted.append(dict(n=source,canonical=name,match='verified_text',observations=reads))
    return dict(technical_analysis,verified_ocr_hints=hints(accepted,source,bounds))

def merge_context_objects(row, technical_analysis, source_sha256, previous=None):
    """Attach verified OCR names without relying on a model to repeat them.

    The incoming row must already be validated against the same observation
    packet. A prior accepted context row may be reused only on identical source
    hash and exact ordered interval bounds. No prose, use, clearance or timing
    is inherited; only existing generic object terms. This helper is a draft
    offline context-index adapter, not an automatic production invocation.
    """
    import copy
    if not re.fullmatch('[a-f0-9]{64}',source_sha256):
        raise ValueError('invalid source hash')
    bounds=technical_analysis['description_interval_bounds_ms']
    if [[m['start_ms'],m['end_ms']] for m in row['moments']]!=bounds:
        raise ValueError('current context intervals differ')
    if previous is not None:
        if previous['source_sha256']!=source_sha256:
            raise ValueError('previous context source mismatch')
        old=previous['row']
        if [[m['start_ms'],m['end_ms']] for m in old['moments']]!=bounds:
            raise ValueError('previous context intervals differ')
    else:
        old={'objects':[],'moments':[{'objects':[]} for _ in bounds]}
    out=copy.deepcopy(row)
    verified=technical_analysis.get('verified_ocr_hints',[])
    seen=set()
    for h in verified:
        name=h['canonical']
        interval=h['observation_interval_ms']
        if (name not in LEXICON or h['kind']!=LEXICON[name] or h['match']!='verified_text'
                or interval not in bounds or type(h['at_ms']) is not int
                or not interval[0]<=h['at_ms']<interval[1]):
            raise ValueError('invalid timestamped OCR hint')
        key=(name,h['at_ms'])
        if key in seen:raise ValueError('duplicate OCR hint')
        seen.add(key)
    lex={norm(k) for k in LEXICON}
    def terms(current,prior,hints):
        # Named entities from the local lexicon must have verified text on
        # this source and interval. Human-reviewed identity/clearance is never
        # derived from this function. Generic prior context remains a lead.
        grouped={}
        for h in hints:grouped.setdefault(norm(h['canonical']),h['canonical'])
        for item in [*current,*prior]:
            val=norm(item)
            if val and val not in lex:grouped.setdefault(val,item)
        return list(grouped.values())
    out['objects']=terms(row['objects'],old['objects'],verified)
    for i,m in enumerate(out['moments']):
        here=[h for h in verified if h['observation_interval_ms']==bounds[i]]
        m['objects']=terms(row['moments'][i]['objects'],old['moments'][i]['objects'],here)
    return out


def lock_network():
    """Fail closed for the separate Linux OCR subprocess, including native libraries."""
    import ctypes,ctypes.util,errno,socket
    lib=ctypes.CDLL(ctypes.util.find_library('seccomp'),use_errno=True)
    lib.seccomp_init.argtypes=[ctypes.c_uint32];lib.seccomp_init.restype=ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p];lib.seccomp_syscall_resolve_name.restype=ctypes.c_int
    lib.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint]
    lib.seccomp_load.argtypes=[ctypes.c_void_p];lib.seccomp_release.argtypes=[ctypes.c_void_p]
    ctx=lib.seccomp_init(0x7fff0000)
    if not ctx:raise RuntimeError('OCR offline gate unavailable')
    try:
        for syscall in ('socket','socketpair','connect','sendto','sendmsg','sendmmsg'):
            nr=lib.seccomp_syscall_resolve_name(syscall.encode())
            if nr<0 or lib.seccomp_rule_add(ctx,0x00050000|errno.EPERM,nr,0)!=0:
                raise RuntimeError('OCR network denial setup failed')
        if lib.seccomp_load(ctx)!=0:raise RuntimeError('OCR offline gate failed')
    finally:lib.seccomp_release(ctx)
    try:s=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    except PermissionError:pass
    else:s.close();raise RuntimeError('OCR network gate failed')


def native_frame(path,at):
    import subprocess,cv2,numpy as np
    # Seek to the first actual frame at/after requested time; retain measured frame PTS.
    p=subprocess.run(['ffmpeg','-hide_banner','-loglevel','info','-nostdin','-ss',f'{at/1000:.3f}','-copyts','-i',str(path),
        '-map','0:v:0','-vf','showinfo','-frames:v','1','-f','image2pipe','-vcodec','png','-threads','1','pipe:1'],
        capture_output=True,check=True,timeout=20)
    m=re.search(rb'pts_time:([-+0-9.eE]+)',p.stderr)
    im=cv2.imdecode(np.frombuffer(p.stdout,np.uint8),cv2.IMREAD_COLOR)
    if m is None or im is None:raise ValueError('Unverified native sample')
    actual=round(float(m.group(1))*1000)
    if actual<0 or abs(actual-at)>150:raise ValueError('Sample timestamp mismatch')
    return im,actual


def tiles(im):
    h,w=im.shape[:2];yield 'full',0,0,im
    for iy,(a,b) in enumerate(((0,round(h*.6)),(round(h*.4),h))):
        for ix,(x,z) in enumerate(((0,round(w*.6)),(round(w*.4),w))):
            yield f'tile{iy}{ix}',x,a,im[a:b,x:z]


def read_tiles(ocr,im,n,ms):
    rows=[]
    for name,x,y,crop in tiles(im):
        result,_=ocr(crop,text_score=.35,box_thresh=.45)
        for box,raw,conf in result or []:
            rows.append(dict(n=n,ms=ms,tile=name,raw=str(raw),confidence=round(float(conf),4),
                polygon=[[round(p[0]+x),round(p[1]+y)] for p in box],frame_width=int(im.shape[1]),frame_height=int(im.shape[0])))
    return rows


def recover_regions(ocr,im,rows):
    """Bounded direct recognition for wide boxes containing suspiciously few readable letters.
    No brand-specific position, crop, text or expected result is used."""
    import cv2
    H,W=im.shape[:2]
    out=[]
    for r in rows:
        if r['tile']!='full' or r['confidence']>=.85 or len(r['raw'].strip())>4:continue
        x,y,x1,y1=rect(r['polygon']);w,h=x1-x,y1-y
        if h<=0 or w/h<3 or w<25:continue
        # Two geometries were exercised in the offline recovery test; run both rotations
        # and plain/contrast with 2x vertical expansion for foreshortened letters.
        for exp in (1.7,3.3):
            mid=(x+x1)/2;l=max(0,round(mid-w*exp/2));u=min(W,round(mid+w*exp/2))
            a=max(0,round(y-h*.35));b=min(H,round(y1+h*.35))
            if l>=u or a>=b:continue
            crop=im[a:b,l:u]
            for rotation in (0,180):
                frame=crop if not rotation else cv2.rotate(crop,cv2.ROTATE_180)
                g=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
                for variant,v in [('plain',g),('contrast',cv2.createCLAHE(3,(8,8)).apply(g))]:
                    z=cv2.cvtColor(cv2.resize(v,None,fx=1,fy=2,interpolation=cv2.INTER_CUBIC),cv2.COLOR_GRAY2BGR)
                    result,_=ocr(z,use_det=False,use_cls=False,text_score=.25)
                    for raw,confidence,*_ in result or []:
                        out.append(dict(n=r['n'],ms=r['ms'],tile='recovery',method='expanded_text_region',
                            raw=str(raw),confidence=round(float(confidence),4),polygon=[[l,a],[u,a],[u,b],[l,b]],
                            rotation=rotation,expansion=exp,variant=variant,stretch=2,frame_width=int(W),frame_height=int(H)))
    return out


def run_batch(sources):
    """Each entry: id, original path, expected SHA256, observation bounds in ms.
    No output includes raw unmatched OCR. Each source's model hints bind to actual frame PTS."""
    import hashlib,time,subprocess,json
    from pathlib import Path
    from threading import local
    from concurrent.futures import ThreadPoolExecutor
    import onnxruntime
    onnxruntime.disable_telemetry_events()
    import cv2
    from rapidocr_onnxruntime import RapidOCR
    cv2.setNumThreads(1)
    t0=time.monotonic();tls=local();tasks=[];seen=set()
    for s in sources:
        p=Path(s['path']);n=s['n']
        if n in seen or not p.is_file() or not re.fullmatch('[a-f0-9]{64}',s['sha256']):raise ValueError('bad source')
        seen.add(n)
        with p.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=s['sha256']:raise ValueError('original hash mismatch')
        dur=round(float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',str(p)]))*1000)
        if not 0<dur<=180000:raise ValueError('duration outside OCR benchmark bound')
        bounds=s['bounds']
        if not bounds or any(type(a) is not int or type(b) is not int or not 0<=a<b<=dur for a,b in bounds) or any(a[1]>b[0] for a,b in zip(bounds,bounds[1:])):raise ValueError('bad observation bounds')
        if dur>45000:
            samples=set(range(0,dur,math.ceil(dur/40)))
        else:samples=set(range(0,dur,1000))
        samples.update(t for t in (500,1500,2500) if t<dur)
        tasks.extend((s,t) for t in sorted(samples))
    def worker(task):
        s,at=task
        if not hasattr(tls,'ocr'):tls.ocr=RapidOCR(intra_op_num_threads=1,inter_op_num_threads=1)
        im,pts=native_frame(s['path'],at)
        rows=read_tiles(tls.ocr,im,s['n'],pts)
        recovery=recover_regions(tls.ocr,im,rows)
        return rows,recovery
    all_rows=[];recovered=[]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for rows,recovery in pool.map(worker,tasks):
            all_rows.extend(rows);recovered.extend(recovery)
    for s in sources:
        with open(s['path'],'rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=s['sha256']:raise ValueError('original changed')
    v,c=match(all_rows,recovered)
    return dict(engine='PP-OCRv4 local ONNX CPU',frame_count=len(tasks),text_regions=len(all_rows),
        recovery_regions=len(recovered),elapsed_seconds=round(time.monotonic()-t0,3),
        verified=v,candidates=c,model_packets={str(s['n']):{'verified_ocr_hints':hints(v,s['n'],s['bounds'])} for s in sources},
        api_calls=0,originals_verified=len(sources),source_sha256={str(s['n']):s['sha256'] for s in sources})


def check_runtime():
    """Verify the exact already benchmarked isolated runtime and packaged weights.
    No OCR engine construction, inference, media read or network request.
    """
    import hashlib,importlib.metadata,shutil
    from pathlib import Path
    lock_network()
    versions={'rapidocr-onnxruntime':'1.4.4','rapidfuzz':'4.0.1','onnxruntime':'1.32.0',
              'opencv-python':'5.1.0.95','numpy':'2.5.5'}
    for package,expected in versions.items():
        if importlib.metadata.version(package)!=expected:raise ValueError('Incorrect native OCR runtime: '+package)
    import rapidocr_onnxruntime,rapidfuzz,onnxruntime,cv2,numpy
    onnxruntime.disable_telemetry_events()
    root=Path(rapidocr_onnxruntime.__file__).parent/'models'
    locked={'ch_PP-OCRv4_det_infer.onnx':'d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9',
            'ch_PP-OCRv4_rec_infer.onnx':'48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b',
            'ch_ppocr_mobile_v2.0_cls_infer.onnx':'e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c'}
    for name,expected in locked.items():
        with (root/name).open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=expected:raise ValueError('Native OCR weights changed')
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):raise ValueError('Missing native OCR decoder')
    return True


def main():
    import argparse,json
    from pathlib import Path
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--manifest',type=Path);ap.add_argument('--out',type=Path);ap.add_argument('--check-runtime',action='store_true')
    args=ap.parse_args()
    if args.check_runtime:
        check_runtime();print('COMPLETED native OCR runtime and asset preflight');return
    if not args.manifest or not args.out:ap.error('manifest and out required')
    if args.out.exists():raise SystemExit('Refuse to overwrite existing evidence')
    check_runtime()
    result=run_batch(json.loads(args.manifest.read_text()))
    args.out.write_text(json.dumps(result,indent=2,allow_nan=False))
    print(f"COMPLETED OCR: {result['frame_count']} native samples, {len(result['verified'])} verified source entities, {len(result['candidates'])} candidates; 0 API calls")
if __name__=='__main__':main()

