"""Shared Studio entry for Claude, Codex and local editors. No director calls."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
REQUEST = ROOT / 'config/studio-request.txt'
BENCH = ROOT / 'docs/VIDEO_BENCHMARKS.md'
INPUTS = ('scripts/studio/render.py', 'scripts/studio/motion.py',
          'scripts/hunt_reels/tf_style.py',
          'reels/public/fonts/jakarta-800.woff2', 'reels/public/fonts/mono-700.woff2',
          'reels/public/logo.png')


def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def snapshot():
    rev = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    return dict(revision=rev, request=digest(REQUEST), benchmarks=digest(BENCH),
                director=digest(ROOT / 'scripts/studio/direct.py'),
                renderer={p: digest(ROOT / p) for p in INPUTS})


def fetch(file_id, directory):
    if not re.fullmatch(r'[A-Za-z0-9_-]{20,}', file_id):
        raise ValueError('Invalid Drive ID')
    subprocess.run(['rclone', 'backend', 'copyid', 'g:', file_id, str(directory) + '/'], check=True)
    files = list(directory.iterdir())
    if len(files) != 1 or not files[0].is_file():
        raise ValueError('Expected one original per Drive ID')
    return files[0]


def request_ids():
    return list(dict.fromkeys(re.findall(r'^[A-Za-z0-9_-]{20,}$', REQUEST.read_text(), re.M)))


def resolve_rechecks(paths, cat, labels, blocked):
    """Jay 2026-12-15: a valid v4 privacy re-check supersedes only the people/names hold it names.
    Same validation as intake and history (video_labels.recheck_state); invalid or interrupted blocks."""
    from video_labels import recheck_state
    rechecks={Path(k).stem for k in paths if re.fullmatch(r'labels/(?:v4|attempt-v4)/[a-f0-9]{64}\.json',k)}
    cleared=set()
    if not rechecks:
        return cleared
    index={}
    for key in sorted(paths):
        if re.fullmatch(r'pending/[a-f0-9]{32}\.json',key):
            row=cat(key)
            if row.get('sha256') in rechecks:
                index[row['sha256']]=row
    for h in sorted(rechecks):
        receipt=cat('labels/v4/'+h+'.json') if 'labels/v4/'+h+'.json' in paths else None
        earlier=None
        for sub in ('v3','v2'):
            if 'labels/'+sub+'/'+h+'.json' in paths:
                earlier=cat('labels/'+sub+'/'+h+'.json').get('label')
                break
        if earlier is None and h in index:
            earlier=index[h].get('label')
        if recheck_state(h,receipt,earlier,index.get(h,{}).get('sheet_sha256'))=='clear':
            cleared.add(h)
            v4=receipt['label']
            cut=sorted(set(v4.get('sensitive_seconds') or []))
            if h in labels:
                # An older label (e.g. a library row) may cover more time. Keep its ranges but
                # always carry the re-check's cut seconds, so allowed_frames drops them (#309).
                prior=labels[h]
                labels[h]=dict(prior,sensitive_seconds=sorted(set(prior.get('sensitive_seconds') or [])|set(cut)))
            elif v4.get('windows'):
                labels[h]=dict(v4,kind='video')
        else:
            blocked.add(h)
    return cleared


def intake_ids():
    """Check current membership before staging. Never stage outputs or working copies."""
    sys.path.insert(0, str(ROOT/'scripts'))
    from video_source import intake_remote
    from video_timeline import screen_name
    from video_labels import normalize_rows
    def read(*args):
        return json.loads(subprocess.run(['rclone',*args,'--drive-skip-shortcuts'],
                          check=True,capture_output=True,timeout=150).stdout)
    work = 'tf:02_INDEXED_VAULT/_pipeline/'
    remote = intake_remote(read('cat',work+'capture-source.json'))
    allowed = {}
    labels = {}
    blocked = set()
    restricted_md5 = set()
    phone_labels = {}
    def add(row,scope,sha=None):
        md5 = row.get('Hashes',{}).get('md5')
        if row.get('ID') and md5:
            allowed[row['ID']] = (scope,md5,sha)

    for r in read('lsjson',remote,'--files-only','--hash-type','md5'):
        if re.fullmatch(r'TF-Intake-Labels-\d{8}\.json',r['Path']):
            if not 0 < r['Size'] < 4_000_000:
                raise ValueError('Invalid phone labels')
            doc = read('cat',remote+r['Path'])
            if doc['version']!=1:
                raise ValueError('Invalid phone label version')
            for h,v in normalize_rows(doc['labels']).items():
                if phone_labels.setdefault(h,v)!=v or v.get('private',True) or v.get('candidate_unit') or v.get('decision','Candidate')!='Candidate':
                    blocked.add(h)
        elif Path(r['Path']).suffix.lower() in ('.mov','.mp4','.m4v','.jpg','.jpeg','.png'):
            if screen_name(r['Path']) or r['Path'].lower().startswith(('studio-','copy_')):
                restricted_md5.add(r.get('Hashes',{}).get('md5'))
            else:
                add(r,'TF Intake')
    for r in read('lsjson',work,'--files-only','--include','media-labels-*.json'):
        if not re.fullmatch(r'media-labels-[A-Za-z0-9_.-]+\.json',r['Path']):
            continue
        if not 0 < r['Size'] < 4_000_000:
            raise ValueError('Invalid library labels')
        doc = read('cat',work+r['Path'])
        if doc['version']!=1:
            raise ValueError('Invalid library label version')
        for h,v in normalize_rows(doc['labels']).items():
            if labels.setdefault(h,v)!=v or v.get('private',True) or v.get('candidate_unit'):
                blocked.add(h)
    # Never resurrect held aliases or tests in a separate Studio request or A/B replay.
    records=read('lsjson',work,'-R','--files-only','--include','labels/v[234]/*.json','--include','labels/attempt-v4/*.json',
                 '--include','editorial-notes-*.json','--include','labels/attempt-v3/*.json',
                 '--include','pending/*.json')
    paths={entry['Path'] for entry in records}
    # Jay 2026-12-15: a valid v4 privacy re-check supersedes only the people/names hold it names.
    # Same validation as intake (video_labels.recheck_state); an invalid or interrupted one blocks.
    cleared=resolve_rechecks(paths,lambda key:read('cat',work+key),labels,blocked)
    for key in sorted(paths):
        if key.startswith(('labels/v4/','labels/attempt-v4/')):
            continue
        if re.fullmatch(r'editorial-notes-[0-9]{8}-[0-9]{2}\.json',key):
            doc=read('cat',work+key)
            blocked.update(h for h,n in doc.get('notes',{}).items() if n['purpose']=='exclude_test')
            blocked.update(doc.get('boundaries',{}).get('exclude',[]))
        elif re.fullmatch(r'labels/(?:v[23]|attempt-v3)/[a-f0-9]{64}\.json',key):
            h=Path(key).stem
            if h in cleared or (not key.startswith('labels/v3/') and 'labels/v3/'+h+'.json' in paths):
                continue
            row=read('cat',work+key)
            if row.get('source')!=h or row.get('label',{}).get('private',True):
                blocked.add(h)
        elif re.fullmatch(r'pending/[a-f0-9]{32}\.json',key):
            row=read('cat',work+key)
            h=row['sha256']
            label=row.get('label',{})
            if h in cleared:
                continue
            if row['routing'].get('private',True) and (label.get('subject')!='unknown' or label.get('hold_reason')):
                blocked.add(h)
            elif not row['routing'].get('private',True) and label.get('windows'):
                labels.setdefault(h,dict(label,kind='video'))
    for h,label in phone_labels.items():
        if h in labels and (label.get('subject')!=labels[h].get('subject') or
                (label.get('windows') and label['windows']!=labels[h].get('windows'))):
            blocked.add(h)
        elif label.get('windows'):
            labels.setdefault(h,label)
    for folder in ('02_INDEXED_VAULT','Library','06 B-roll (thrift clips for reels)',
                   '01 Inbox (drop new item photos here)'):
        for r in read('lsjson','tf:'+folder,'-R','--files-only','--hash-type','md5'):
            path = Path(r['Path'])
            if folder=='02_INDEXED_VAULT':
                m = re.fullmatch(r'[A-Za-z_]+/([a-f0-9]{64})/source\.MOV',r['Path'])
                if m and m[1] in labels and m[1] not in blocked:
                    add(r,'Thrifty Flippaz library',m[1])
            elif (path.suffix.lower() in ('.mov','.mp4','.m4v','.jpg','.jpeg','.png')
                  and not path.name.lower().startswith(('studio-','copy_'))
                  and '_pipeline' not in path.parts):
                add(r,'Thrifty Flippaz library')
    return {i:v for i,v in allowed.items() if v[1] not in restricted_md5},labels,blocked


def check_staged(mapping, media, live, labels, blocked):
    """Recheck the actual bytes before local transcription or director access."""
    for name,record in mapping.items():
        origin,md5,expected = live[record['id']]
        h = record['sha256']
        kind = 'video' if Path(name).suffix.lower() in ('.mov','.mp4','.m4v') else 'photo'
        if h in blocked or labels.get(h,{}).get('kind')!=kind or labels[h].get('private',True):
            raise ValueError('Studio needs an eligible reviewed original')
        if expected and h!=expected:
            raise ValueError('Vault digest mismatch')
        with (media/name).open('rb') as f:
            if hashlib.file_digest(f,'md5').hexdigest()!=md5:
                raise ValueError('Studio source changed during staging')
        record['source_scope'] = origin


def story_choices(memory, labels, live, blocked):
    """Use the existing moment matrix, not filenames, proximity, or free-form visual guesses.

    A story needs an explicitly shared unit on at least two eligible original videos.
    Every proposed range is intersected with the current label's restrictions.
    This is a review request only: a match never creates a purchase or sale.
    """
    from collections import defaultdict
    import math
    matrix=memory['moment_index']
    moments=matrix['moments']
    aliased=defaultdict(list)
    for h,row in labels.items():
        if h in blocked or row.get('kind')!='video' or row.get('private',True) or row.get('candidate_unit'):
            continue
        for i in sorted(set(row.get('ids',[])+memory.get('labels',{}).get(h,{}).get('ids',[]))):
            if i in live and live[i][2] in (None,h):
                aliased[h].append(i)
    for i,entry in live.items():
        h=entry[2]
        if h in labels and h not in blocked and labels[h].get('kind')=='video' and not labels[h].get('private',True) and not labels[h].get('candidate_unit'):
            aliased[h].append(i)

    def windows(h,m, illustration=False):
        row=labels[h]
        a,b=m.get('start_ms'),m.get('end_ms')
        if type(a) is not int or type(b) is not int or not 0<=a<b:
            return []
        duration=row.get('duration')
        if not isinstance(duration,(int,float)) or not math.isfinite(duration) or duration<=0:
            return []
        a,b=a/1000,min(b/1000,duration)
        allowed=row.get('windows') or [dict(start=0,end=duration,use=row['use'],evergreen=False)]
        out=[]
        for w in allowed:
            if bool(w.get('evergreen'))!=illustration:
                continue # illustration is never proof of this unit
            pieces=[(max(a,w['start']),min(b,w['end']))]
            for c in row.get('sensitive_seconds') or []:
                pieces=[x for l,r in pieces for x in ((l,min(r,c)),(max(l,c+1),r)) if x[1]>x[0]] if any(l<c+1 and r>c for l,r in pieces) else pieces
            for l,r in pieces:
                if r-l>=.15:
                    out.append((l,r,w['use']))
        return out

    candidates=[]
    for story,ids in sorted(matrix['by']['story'].items()):
        by_unit=defaultdict(lambda: defaultdict(list))
        context=defaultdict(list)
        for mid in ids:
            m=moments[mid]
            h=m['source']
            if h not in aliased:
                continue
            if m.get('scope')=='illustration' and not m.get('tags',{}).get('unit') and m.get('use') in ('search','approach','location_only','interior','arrival'):
                for a,b,use in windows(h,m,illustration=True):
                    if b-a>=1.25: context[h].append(dict(start=a,end=b,use=use,evergreen=True,illustrative_only=True,moments=[mid]))
                continue
            if m.get('scope')!='review' or m.get('retain')!='protect':
                continue
            for unit in m.get('tags',{}).get('unit',[]):
                for a,b,use in windows(h,m):
                    by_unit[unit][h].append((a,b,use,mid))
        # Multiple explicitly related units may share sources; rank each unit independently.
        for unit,base_rows in by_unit.items():
            rows={h:list(v) for h,v in base_rows.items()}
            linked=[unit]
            for other,related in by_unit.items():
                if other!=unit and len(set(base_rows)&set(related))>=2:
                    linked.append(other)
                    for h,rs in related.items(): rows.setdefault(h,[]).extend(rs)
            eligible={}
            for h,rs in rows.items():
                merged=[]
                for a,b,use,mid in sorted(rs):
                    if merged and a<=merged[-1]['end'] and use==merged[-1]['use']:
                        merged[-1]['end']=max(b,merged[-1]['end'])
                        merged[-1]['moments'].append(mid)
                    elif not merged or a>=merged[-1]['end']:
                        merged.append(dict(start=a,end=b,use=use,evergreen=False,moments=[mid]))
                merged=[w for w in merged if w['end']-w['start']>=1.25]
                capacity=sum(int((w['end']-w['start']+1e-8)//1.25) for w in merged)
                if capacity:
                    eligible[h]=(merged,capacity)
            if len(eligible)<2:
                continue
            ranked=sorted(eligible,key=lambda h:(-eligible[h][1],-(labels[h].get('captured') or 0),h))[:3]
            # At most one same-story context insert, never item evidence.
            extra=[h for h in context if h not in eligible]
            if extra:
                h=max(extra,key=lambda h:(max(w['end']-w['start'] for w in context[h]),h))
                w=max(context[h],key=lambda w:w['end']-w['start'])
                eligible[h]=([w],min(2,int((w['end']-w['start'])//1.25)))
                ranked.append(h)
            capacities=[eligible[h][1] for h in ranked]
            # The same existing 60% source cap and 1.25-second grid.
            achievable=max((n for n in range(8,25) if sum(min(c,int(.6*n)) for c in capacities)>=n),default=0)
            if not achievable:
                continue
            n=min(achievable,16)
            selection={h:dict(id=sorted(aliased[h],key=lambda i:(live[i][2]!=h,i))[0],
                              windows=eligible[h][0]) for h in ranked}
            candidates.append(dict(story=story,unit=unit,linked_units=sorted(linked),source_count=len(selection),
                                   capacity=n,selection=selection))
    if not candidates:
        raise ValueError('No story has two eligible exact-unit videos and enough evidence')
    return max(candidates,key=lambda c:(c['capacity'],c['source_count'],c['story'],c['unit']))


def story_edit_slots(sources, sharp, fps, grid):
    """Pack valid frame-aligned intervals before the Director writes the edit.
    No new source, range, privacy or sharpness exception is introduced."""
    import math
    unit=int(grid*fps)
    choices={}
    for src in sources:
        if src['kind']!='video' or not src['policy'].get('selected_story'):
            continue
        name=src['src']; frames=[]; v=sharp.get(name) or []
        med=sorted(v)[len(v)//2] if v else 0
        for w in sorted(src['policy']['windows'],key=lambda m:m['start']):
            a=math.ceil(w['start']*fps)
            b=math.floor(min(w['end'],src['seconds'])*fps)
            if frames: a=max(a,frames[-1]['frame']+unit)
            while a+unit<=b:
                t, end=a/fps,(a+unit)/fps
                win=v[int(t*2):int(end*2)] or [med]
                if (w['start']<=t and t+unit/fps<=w['end'] and
                    not any(t<c+1 and end>c for c in src['policy'].get('sensitive_seconds',[])) and
                    sum(win)/len(win)>=.5*med):
                    frames.append(dict(frame=a,use=w['use'],role=src['story_role']))
                    a+=unit
                else:
                    a+=1
        if frames: choices[name]=frames[:1] if src['story_role']=='context only' else frames
    linked=[n for n,fs in choices.items() if fs[0]['role']=='linked item']
    if len(linked)<2:
        raise ValueError('Insufficient sharp linked-source edit slots')
    seconds=sum(w['end']-w['start'] for src in sources for w in src['policy'].get('windows',[]))
    floor=12 if seconds>=20 else 8
    for n in range(min(16,sum(map(len,choices.values()))),floor-1,-1):
        cap=int(.6*n); alloc={k:1 for k in linked}
        if len(alloc)>n: continue
        while sum(alloc.values())<n:
            candidates=[k for k,fs in choices.items() if alloc.get(k,0)<min(cap,len(fs))]
            if not candidates: break
            k=max(candidates,key=lambda k:(len(choices[k])-alloc.get(k,0),k))
            alloc[k]=alloc.get(k,0)+1
        if sum(alloc.values())==n: break
    else:
        raise ValueError('No legal runtime from sharp selected-source intervals')
    slots=[]
    for name,fs in choices.items():
        for f in fs[:alloc.get(name,0)]:
            if (slots and slots[-1]['src']==name and slots[-1]['source_use']==f['use']
                and slots[-1]['frame']+slots[-1]['frames']==f['frame'] and slots[-1]['frames']<unit*2):
                slots[-1]['frames']+=unit
            else:
                slots.append(dict(src=name,source_use=f['use'],story_role=f['role'],frame=f['frame'],frames=unit))
    while len(slots)<4:
        i=next(i for i,s in enumerate(slots) if s['frames']>unit)
        slot=slots[i]; slots[i:i+1]=[dict(slot,frames=unit),dict(slot,frame=slot['frame']+unit,frames=slot['frames']-unit)]
    if len(slots)>14:
        raise ValueError('Too many short edit slots for Studio')
    return [dict(id=f'S{i+1}',src=s['src'],source_use=s['source_use'],story_role=s['story_role'],
                 at=s['frame']/fps,dur=s['frames']/fps) for i,s in enumerate(slots)]


def bind_story_slots(plan, slots):
    """Bind the model-authored story and graphics to exact source intervals."""
    by_id={s['id']:s for s in slots}; used=set()
    for shot in plan.get('shots',[]):
        key=shot.pop('slot',None)
        if not isinstance(key,str) or key not in by_id or key in used:
            return ['Every shot must use one unique supplied slot ID']
        used.add(key)
        shot.update({k:by_id[key][k] for k in ('src','at','dur','source_use')})
    if used!=set(by_id):
        return ['Use all supplied slots exactly once']
    return []


def auto_story_request(live,labels,blocked):
    from video_api import fingerprint
    root='tf:02_INDEXED_VAULT/_pipeline/day-memory/'
    rows=json.loads(subprocess.run(['rclone','lsjson',root,'--files-only','--drive-skip-shortcuts'],
                                   capture_output=True,check=True,timeout=120).stdout)
    rows=[r for r in rows if re.fullmatch(r'[a-f0-9]{64}\.json',r['Path']) and 0<r['Size']<=8_000_000]
    if not rows:
        raise ValueError('No existing story memory')
    key=max(rows,key=lambda r:(r['ModTime'],r['Path']))['Path']
    mem=json.loads(subprocess.run(['rclone','cat',root+key,'--drive-skip-shortcuts'],
                                  capture_output=True,check=True,timeout=120).stdout)
    if fingerprint(mem)!=Path(key).stem:
        raise ValueError('Story memory fingerprint mismatch')
    picked=story_choices(mem,labels,live,blocked)
    picked['memory']=Path(key).stem
    return picked


def stage(ids, media):
    """Separate each download. Vault originals frequently share the name source.MOV."""
    if not ids:
        raise ValueError('No footage IDs in Studio request')
    media.mkdir(parents=True, exist_ok=True)
    if any(media.iterdir()):
        raise ValueError('Use an empty staging directory')
    mapping = {}
    stems = set()
    for index, file_id in enumerate(ids, 1):
        with tempfile.TemporaryDirectory(dir=media) as tmp:
            src = fetch(file_id, Path(tmp))
            # Transcript sidecars also share the stem across extensions.
            name = src.name
            while Path(name).stem.casefold() in stems:
                name = f'{index:03d}_' + name
            stems.add(Path(name).stem.casefold())
            mapping[name] = dict(id=file_id, sha256=digest(src))
            src.rename(media / name)
    return mapping


def names(plan):
    used = {s['src'] for s in plan['shots'] if s.get('src')}
    for name in used:
        if Path(name).name != name or name in {'.', '..'} or '\\' in name:
            raise ValueError('Expected a media filename')
    return sorted(used)


def attach(plan, mapping, reel):
    if not set(names(plan)) <= mapping.keys():
        raise ValueError('Plan references an unstaged file')
    plan['studio'] = dict(version=1, **snapshot(), sources=mapping, reel=digest(reel),
                          run=os.environ.get('GITHUB_RUN_ID'), attempt=os.environ.get('GITHUB_RUN_ATTEMPT'))


def restore(plan, media):
    record = plan.get('studio', {})
    if record.get('version') != 1:
        raise ValueError('Legacy plan without source IDs. Use render.py with the original named files.')
    if snapshot()['renderer'] != record['renderer']:
        raise ValueError('Renderer or brand assets changed. Use the recorded revision ' + record['revision'])
    for name in names(plan):
        meta = record['sources'][name]
        target = media / name
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=media) as tmp:
                src = fetch(meta['id'], Path(tmp))
                if digest(src) != meta['sha256']:
                    raise ValueError('Drive source changed: ' + name)
                src.rename(target)
        elif target.is_symlink() or not target.is_file() or digest(target) != meta['sha256']:
            raise ValueError('Local source changed: ' + name)


SAFE = ('Use an empty output directory', 'Drive source changed', 'Local source changed', 'Invalid Drive ID',
        'Expected one original per Drive ID', 'Expected a media filename', 'Legacy plan without a source record',
        'rendered file does not decode', 'ladder with', 'shot source missing', 'shot source decoded no frames')


def public_reason(message):
    """A fixed reason code for public logs: only our own message prefixes, never file names, IDs or tool output."""
    text = message.split(': ', 1)[1] if ': ' in message and message.split(': ', 1)[0].isidentifier() else message
    return next((p for p in SAFE if text.startswith(p)), 'other (see private compare.json)')


def frames(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries',
                          'stream=nb_read_frames', '-of', 'csv=p=0', str(path)], capture_output=True, text=True)
    try:
        return int(out.stdout.strip() or 0)
    except ValueError:
        return 0


def compare(plan, outdir, media):
    """Offline A/B: render one saved plan twice on identical sources, A and B (#248). No paid calls.
    Sources come from the plan's own record; a legacy plan without one is refused (its files can't be mapped).
    A renderer change since the plan is expected here."""
    import render
    outdir.mkdir(parents=True, exist_ok=True)
    if any(outdir.iterdir()):
        raise ValueError('Use an empty output directory (no stale A/B files)')
    record = plan.get('studio', {})
    if record.get('version') == 1:
        for name in names(plan):
            meta = record['sources'][name]
            target = media / name
            if not target.exists():
                with tempfile.TemporaryDirectory(dir=media) as tmp:
                    src = fetch(meta['id'], Path(tmp))
                    if digest(src) != meta['sha256']:
                        raise ValueError('Drive source changed: ' + name)
                    src.rename(target)
            elif target.is_symlink() or not target.is_file() or digest(target) != meta['sha256']:
                raise ValueError('Local source changed: ' + name)
    else:
        # Plans saved before Studio recorded its inputs downloaded every original into one folder by Drive name;
        # vault originals share names (source.MOV), so those files overwrote each other and the shot-to-file
        # mapping can't be rebuilt honestly.
        raise ValueError('Legacy plan without a source record; run Studio once to save a replayable plan')
    results = {}
    for mode in ('a', 'b'):
        variant = {k: v for k, v in plan.items() if k not in ('motion', 'studio')}
        if mode == 'b':
            variant['motion'] = 'b'
        out = outdir / f'{mode.upper()}.mp4'
        try:
            from direct import render_plan
            render_plan(variant, str(media), str(out))
            if frames(out) < 1:
                raise RuntimeError('rendered file does not decode')
            results[mode] = dict(file=out.name, sha256=digest(out))
        except (ValueError, RuntimeError, FileNotFoundError, subprocess.CalledProcessError) as e:
            results[mode] = dict(error=str(e))   # private diagnostics: compare.json only, never stdout
            if out.exists():
                out.unlink()
    (outdir / 'compare.json').write_text(json.dumps(dict(results, plan_shots=len(plan['shots'])), indent=1))
    return results


def alternate_inputs(key):
    """Resolve the exact rules draft from private review. Never choose the newest implicitly."""
    if not re.fullmatch('[0-9a-f]{64}',key):
        raise ValueError('Invalid private draft reference')
    root='tf:02_INDEXED_VAULT/_pipeline/'
    def read(path):
        return json.loads(subprocess.run(['rclone','cat',root+path,'--drive-skip-shortcuts'],
                          check=True,capture_output=True,timeout=90).stdout)
    review=read('review/'+key+'.json')
    graph=read('graphs/'+key+'.json')
    from video_api import fingerprint
    if (not graph.get('story') or not graph.get('review_only') or fingerprint(graph)!=key
            or not review['qa']['technical_checks'] or
            any(review['graph'].get(k)!=v for k,v in graph.items())):
        raise ValueError('Draft graph or receipt changed')
    actual=subprocess.run(['rclone','lsjson',root+'previews/'+key+'.mp4','--stat','--hash-type','md5',
                           '--drive-skip-shortcuts'],check=True,capture_output=True,timeout=90)
    if not review.get('md5') or json.loads(actual.stdout)['Hashes']['md5']!=review['md5']:
        raise ValueError('Private draft changed')
    ids=review['graph']['source_ids']
    if len(ids)!=len(graph['scenes']):
        raise ValueError('Incomplete draft provenance')
    linked={}
    for i,scene in zip(ids,graph['scenes']):
        if linked.setdefault(i,scene['sha256'])!=scene['sha256']:
            raise ValueError('Conflicting draft source')
    return linked,graph['studio_plan']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action')
    sub.add_parser('stage')
    sub.add_parser('seal')
    resume = sub.add_parser('resume')
    resume.add_argument('plan', type=Path)
    resume.add_argument('output', type=Path)
    resume.add_argument('--media', type=Path)
    cmp = sub.add_parser('compare')
    cmp.add_argument('plan', type=Path)
    cmp.add_argument('outdir', type=Path)
    cmp.add_argument('--media', type=Path, default=Path('media'))
    args = parser.parse_args()
    if args.action == 'stage':
        ids = request_ids()
        live, labels, blocked = intake_ids()
        auto=bool(re.search(r'^auto_story: *yes$',REQUEST.read_text(),re.M))
        picked=None
        if auto:
            if ids or re.search(r'^alternate:',REQUEST.read_text(),re.M):
                raise SystemExit('Auto story cannot be seeded with hand-picked media')
            picked=auto_story_request(live,labels,blocked)
            ids=[v['id'] for v in picked['selection'].values()]
        references=re.findall(r'^alternate:[ \t]*(.*)$',REQUEST.read_text(),re.M)
        if references:
            if len(references)!=1 or ids:
                raise SystemExit('Choose one draft without additional media')
            linked,base=alternate_inputs(references[0].strip())
            ids=list(linked)
        if not set(ids) <= live.keys():
            raise SystemExit('Studio request contains media outside the business library')
        mapping = stage(ids, Path('media'))
        check_staged(mapping,Path('media'),live,labels,blocked)
        if picked:
            selected=picked['selection']
            if {r['sha256'] for r in mapping.values()}!=set(selected) or any(
                    selected[r['sha256']]['id']!=r['id'] for r in mapping.values()):
                raise ValueError('Auto story source changed')
            for h,record in selected.items():
                labels[h]=dict(labels[h],selection_windows=record['windows'],
                    selection_story=picked['story'],selection_unit=picked['unit'])
            Path('studio-selection.json').write_text(json.dumps(picked))
        if references:
            name_by_hash={}
            for name,entry in mapping.items():
                if entry['sha256']!=linked[entry['id']]:
                    raise SystemExit('Alternate source changed')
                name_by_hash[entry['sha256']]=name
            # The provider receives scene timing and treatment, without Drive identifiers.
            selected=[]
            for s in base['shots']:
                shot={k:v for k,v in s.items() if k!='captions'}
                shot['src']=name_by_hash[Path(shot['src']).stem]
                selected.append(shot)
            for name,entry in mapping.items():
                label=labels[entry['sha256']]
                allowed=label.get('windows',[])
                if not allowed:
                    raise SystemExit('Missing current activity evidence')
                windows=[]
                for shot in selected:
                    if shot['src']!=name:
                        continue
                    a,b=shot['at'],shot['at']+shot['dur']
                    if not any(w['start']<=a<b<=w['end'] and w['use']==shot['source_use'] for w in allowed):
                        raise SystemExit('Draft window no longer eligible')
                    windows.append(dict(start=a,end=b,use=shot['source_use'],evergreen=False))
                label['windows']=windows
            Path('studio-base.json').write_text(json.dumps(dict(shots=selected,recipe=base['recipe'])))
        Path('studio-labels.json').write_text(json.dumps(dict(version=1,
            labels={r['sha256']:labels[r['sha256']] for r in mapping.values()})))
        Path('studio-inputs.json').write_text(json.dumps(mapping))
    elif args.action == 'seal':
        path = Path('out/plan.json')
        plan = json.loads(path.read_text())
        reel=Path('out/reel.mp4')
        attach(plan, json.loads(Path('studio-inputs.json').read_text()), reel)
        if Path('studio-selection.json').is_file():
            selection=json.loads(Path('studio-selection.json').read_text())
            plan['studio']['auto_story']={k:v for k,v in selection.items() if k!='selection'}
            plan['studio']['auto_story']['selected_sources']=sorted(selection['selection'])
        if Path('studio-base.json').is_file():
            plan['studio']['alternate_of']=re.search(r'^alternate:[ \t]*([a-f0-9]{64})',REQUEST.read_text(),re.M)[1]
        count=frames(reel)
        if count<=0 or count!=round(sum(s['dur'] for s in plan['shots'])*24):
            raise SystemExit('Unexpected Studio output frame count')
        path.write_text(json.dumps(plan, indent=1))
        receipt=dict(version=1,run_id=os.environ.get('GITHUB_RUN_ID'),review_only=True,
                     sha256=digest(reel),plan_sha256=digest(path),sources=plan['studio']['sources'],
                     qa=dict(frames=count,technical_checks=True,editorial_approval=None))
        Path('out/receipt.json').write_text(json.dumps(receipt,sort_keys=True))
    elif args.action == 'compare':
        args.media.mkdir(parents=True, exist_ok=True)
        args.outdir.mkdir(parents=True, exist_ok=True)
        if any(args.outdir.iterdir()):
            raise SystemExit('Use an empty output directory')
        # Everything this process and its children (ffmpeg, rclone) write goes to a private log at the
        # file-descriptor level, so source names and IDs never reach the public Actions log.
        private = Path(tempfile.mkdtemp()) / 'compare.log'
        saved = os.dup(1), os.dup(2)
        log = os.open(private, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        results, crash = None, None
        try:
            os.dup2(log, 1); os.dup2(log, 2)
            try:
                plan=json.loads(args.plan.read_text())
                if plan.get('studio',{}).get('version')!=1:
                    raise ValueError('Legacy plan without a source record; run Studio once to save a replayable plan')
                # A local replay verifies the recorded SHA-256 without needing a Drive account.
                # Production and every remote fetch must recheck live membership and restrictions.
                local=all((args.media/name).is_file() and not (args.media/name).is_symlink()
                          for name in names(plan))
                if not local or os.environ.get('RCLONE_CONFIG'):
                    live,labels,blocked=intake_ids()
                    for name in names(plan):
                        source=plan['studio']['sources'][name]
                        if (source['id'] not in live or source['sha256'] in blocked
                                or source['sha256'] not in labels or labels[source['sha256']].get('private',True)):
                            raise ValueError('Current source policy blocks replay')
                results = compare(plan, args.outdir, args.media)
            except Exception as e:
                crash = f'{type(e).__name__}: {e}'
        finally:
            sys.stdout.flush(); sys.stderr.flush()
            os.dup2(saved[0], 1); os.dup2(saved[1], 2)
            os.close(log)
        report = args.outdir / 'compare.json'
        data = json.loads(report.read_text()) if report.exists() else {}
        data.update(log=private.read_text(errors='replace')[-20000:], error=crash)
        report.write_text(json.dumps(data, indent=1))
        if crash:
            raise SystemExit('A/B replay could not stage or render (' + public_reason(crash) + '); '
                             'details are in the private compare.json')
        # Public logs get status only; source errors stay in the private compare.json.
        print(json.dumps({m: ('ok' if 'sha256' in r else 'failed: ' + public_reason(r.get('error', '')))
                          for m, r in results.items()}))
        if not all('sha256' in r for r in results.values()):
            raise SystemExit('A/B replay incomplete; nothing to upload')
    elif args.action == 'resume':
        import render
        plan = json.loads(args.plan.read_text())
        if args.output.exists() or args.output.is_symlink() or args.output.suffix.lower() != '.mp4':
            raise ValueError('Choose a fresh .mp4 preview path')
        with tempfile.TemporaryDirectory() as tmp:
            media = args.media or Path(tmp)
            media.mkdir(exist_ok=True, parents=True)
            restore(plan, media)
            from direct import render_plan
            render_plan(plan, str(media), str(args.output))
        print('Identical MP4' if digest(args.output) == plan['studio']['reel']
              else 'MP4 differs from saved export. Compare before use.')
    else:
        print(json.dumps(dict(**snapshot(), source_count=len(request_ids()),
                              entry='docs/NOW.md#studio', request_path='config/studio-request.txt',
                              workflow='.github/workflows/studio.yml', output='02_INDEXED_VAULT/_pipeline/previews'), indent=2))


if __name__ == '__main__':
    main()

