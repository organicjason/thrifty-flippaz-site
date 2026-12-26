"""Shared Studio entry for Claude, Codex and local editors. No director calls."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))  # intake imports this file as studio.workspace
from motion import FPS, total_frames

ROOT = Path(__file__).resolve().parents[2]
REQUEST = ROOT / 'config/studio-request.txt'
BENCH = ROOT / 'docs/VIDEO_BENCHMARKS.md'
INPUTS = ('scripts/studio/render.py', 'scripts/studio/motion.py', 'scripts/studio/edit_compiler.py',
          'scripts/hunt_reels/tf_style.py', 'scripts/studio/effects_catalog.json',
          'reels/public/fonts/jakarta-800.woff2', 'reels/public/fonts/mono-700.woff2',
          'reels/public/logo.png')


VIDEOS = ('.mov', '.mp4', '.m4v')
NATIVE_STILLS = ('.jpg', '.jpeg', '.png')
CONVERT_STILLS = ('.heic', '.heif', '.webp')
STUDIO_MEDIA = VIDEOS + NATIVE_STILLS + CONVERT_STILLS


def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def vfx_receipt_summary(plan):
    # Compact technical account, not editorial approval or new factual evidence.
    # Full decisions (including private source evidence) remain in the sealed plan.
    rows=[]
    for i,shot in enumerate(plan.get('shots',[])):
        decision=shot.get('context_vfx_decision') or {}
        spec=shot.get('vfx') or {}
        if not decision and not spec:continue
        execution=shot.get('vfx_execution') or {}
        meaning=decision.get('meaning',{})
        rows.append(dict(shot=i,beat=meaning.get('beat',shot.get('beat')),
                         intended_effect=meaning.get('effect'),source_use=meaning.get('source_use',shot.get('source_use')),
                         context_role=meaning.get('context_role'),decision=decision.get('status','manual'),
                         recipe=decision.get('recipe',decision.get('candidate_recipe')),
                         nodes=[n['id'] for n in spec.get('nodes',[])],
                         execution_status=execution.get('status','not_reported'),
                         reported_applied_frames=len(execution.get('applied_frames') or []),
                         editorial_effect_verified=False))
    return rows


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


def selected_decision_paths(paths, selected):
    """Retain global exclusion notes, but only per-digest records for the requested originals."""
    if selected is None:
        return paths
    hashes=set(selected)
    md5s=set(selected.values())
    return {p for p in paths if re.fullmatch(r'editorial-notes-[0-9]{8}-[0-9]{2}\.json',p)
            or (p.startswith('pending/') and Path(p).stem in md5s)
            or (p.startswith('labels/') and Path(p).stem in hashes)}


def intake_ids(selected=None, inventory=None, reader=None):
    """Check current decisions. For a confirmed bundle use its digest set and one pinned inventory."""
    sys.path.insert(0, str(ROOT/'scripts'))
    from video_source import intake_remote
    from video_timeline import screen_name
    from video_labels import normalize_rows, open_to_measurement, measured_row
    def read(*args):
        if reader is not None:
            return json.loads(reader(*args,'--drive-skip-shortcuts'))
        return json.loads(subprocess.run(['rclone',*args,'--drive-skip-shortcuts'],
                          check=True,capture_output=True,timeout=150).stdout)
    work = 'tf:02_INDEXED_VAULT/_pipeline/'
    remote = inventory.source if inventory is not None else intake_remote(read('cat',work+'capture-source.json'))
    allowed = {}
    labels = {}
    blocked = set()
    restricted_md5 = set()
    phone_labels = {}
    def add(row,scope,sha=None):
        md5 = row.get('Hashes',{}).get('md5')
        if row.get('ID') and md5:
            allowed[row['ID']] = (scope,md5,sha)

    for r in (inventory.entries if inventory is not None else read('lsjson',remote,'--files-only','--hash-type','md5')):
        if re.fullmatch(r'TF-Intake-Labels-\d{8}\.json',r['Path']):
            if not 0 < r['Size'] < 4_000_000:
                raise ValueError('Invalid phone labels')
            doc = read('cat',remote+r['Path'])
            if doc['version']!=1:
                raise ValueError('Invalid phone label version')
            for h,v in normalize_rows(doc['labels']).items():
                if selected is not None and h not in selected: continue
                if phone_labels.setdefault(h,v)!=v or v.get('private',True) or v.get('candidate_unit') or v.get('decision','Candidate')!='Candidate':
                    blocked.add(h)
        elif Path(r['Path']).suffix.lower() in STUDIO_MEDIA:
            if screen_name(r['Path']) or r['Path'].lower().startswith(('studio-','copy_')):
                restricted_md5.add(r.get('Hashes',{}).get('md5'))
            else:
                add(r,'TF Intake')
    pipeline_rows=[dict(v,Path=k.split('/_pipeline/',1)[1]) for k,v in inventory.known.items()
                   if k.startswith('02_INDEXED_VAULT/_pipeline/')] if inventory is not None else None
    for r in (pipeline_rows if pipeline_rows is not None else read('lsjson',work,'--files-only','--include','media-labels-*.json')):
        if not re.fullmatch(r'media-labels-[A-Za-z0-9_.-]+\.json',r['Path']):
            continue
        if not 0 < r['Size'] < 4_000_000:
            raise ValueError('Invalid library labels')
        doc = read('cat',work+r['Path'])
        if doc['version']!=1:
            raise ValueError('Invalid library label version')
        for h,v in normalize_rows(doc['labels']).items():
            if selected is not None and h not in selected: continue
            if labels.setdefault(h,v)!=v or v.get('private',True) or v.get('candidate_unit'):
                blocked.add(h)
    # Never resurrect held aliases or tests in a separate Studio request or A/B replay.
    records=pipeline_rows if pipeline_rows is not None else read('lsjson',work,'-R','--files-only','--include','labels/v[234]/*.json','--include','labels/attempt-v4/*.json',
                 '--include','editorial-notes-*.json','--include','labels/attempt-v3/*.json',
                 '--include','pending/*.json')
    paths=selected_decision_paths({entry['Path'] for entry in records},selected)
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
            if row.get('source')!=h:
                blocked.add(h)
            elif row.get('label',{}).get('private',True):
                # An unsure or interrupted label is not a reason to lose the original.
                opened=open_to_measurement(row.get('label'))
                if opened is None: blocked.add(h)
                else: labels.setdefault(h,opened)
        elif re.fullmatch(r'pending/[a-f0-9]{32}\.json',key):
            row=read('cat',work+key)
            h=row['sha256']
            label=row.get('label',{})
            if h in cleared:
                continue
            if row['routing'].get('private',True):
                opened=open_to_measurement(label)
                if opened is None: blocked.add(h)
                else: labels.setdefault(h,opened)
            else:
                # A confident label without ranges used to vanish here.
                labels.setdefault(h,dict(label,kind='video'))
    for h,label in phone_labels.items():
        if h in labels and measured_row(labels[h]):
            labels[h]=label  # a reviewed label always wins over "not named yet"
        elif h in labels and (label.get('subject')!=labels[h].get('subject') or
                (label.get('windows') and label['windows']!=labels[h].get('windows'))):
            blocked.add(h)
        elif label.get('windows') or label.get('kind')=='photo':
            labels.setdefault(h,label)
    folders=('02_INDEXED_VAULT',) if inventory is not None else ('02_INDEXED_VAULT','Library','06 B-roll (thrift clips for reels)', '01 Inbox (drop new item photos here)')
    for folder in folders:
        rows=([dict(v,Path=k.removeprefix(folder+'/')) for k,v in inventory.library.items()]
              if inventory is not None else read('lsjson','tf:'+folder,'-R','--files-only','--hash-type','md5'))
        for r in rows:
            path = Path(r['Path'])
            if folder=='02_INDEXED_VAULT':
                m = re.fullmatch(r'[A-Za-z_]+/([a-f0-9]{64})/source\.MOV',r['Path'])
                if m and m[1] in labels and m[1] not in blocked:
                    add(r,'Thrifty Flippaz library',m[1])
            elif (path.suffix.lower() in STUDIO_MEDIA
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


def stage_index_context(mapping, report=None, read=None):
    """Both owner and ordinary requests join the same current private timeline."""
    sys.path.insert(0,str(ROOT/'scripts/story_history'))
    from mobile_bundles import project_index
    from capture_context import records, connect
    if read is None:
        def read(*args):
            return subprocess.check_output(['rclone',*args,'--drive-skip-shortcuts'],timeout=120)
    listings=json.loads(read('lsjson',STUDIO_STORE,'--recursive','--files-only',
                        '--include','/day-memory/*.json','--include','/capture-timeline.json'))
    paths={r['Path']:r for r in listings}
    keys=[k for k in paths if re.fullmatch(r'day-memory/[a-f0-9]{64}\.json',k)]
    key=max(keys,key=lambda k:(paths[k]['ModTime'],k)) if keys else None
    def saved(path):
        if not path:return {}
        if not 0<paths[path]['Size']<=64_000_000:raise ValueError('Private context index outside size bounds')
        raw=read('cat',STUDIO_STORE+'/'+path)
        if len(raw)!=paths[path]['Size']:raise ValueError('Private context index changed while reading')
        return json.loads(raw)
    timeline = saved('capture-timeline.json' if 'capture-timeline.json' in paths else None)
    window, context = connect(records(timeline), mapping)
    if report is not None:
        indexed = {}
        for name, meta in mapping.items():
            source = report[meta['sha256']]
            if source['id'] != meta['id']:
                raise ValueError('Owner source identity changed')
            indexed[name] = dict(source['indexed_context'])
    else:
        projected = project_index(saved(key), timeline, [m['sha256'] for m in mapping.values()], key)
        indexed = {name: projected[meta['sha256']] for name, meta in mapping.items()}
    snapshot = hashlib.sha256(json.dumps(timeline, sort_keys=True, allow_nan=False).encode()).hexdigest()
    for name, entry in indexed.items():
        if entry.get('timeline_sha256') != snapshot:
            raise ValueError('Capture timeline changed since projection')
        entry['capture_context'] = context[name]
    if any(row.get('source_sha256')!=mapping[name]['sha256'] for name,row in indexed.items()):
        raise ValueError('Staged context index source mismatch')
    Path('studio-captures.json').write_text(json.dumps(window))
    return indexed


def validate_captures():
    sys.path.insert(0, str(ROOT/'scripts/story_history'))
    from capture_context import connect
    mapping = json.loads(Path('studio-inputs.json').read_bytes())
    index = json.loads(Path('studio-index-context.json').read_bytes())
    rows = json.loads(Path('studio-captures.json').read_bytes())
    window, expected = connect(rows, mapping)
    if rows != window or expected != {k:v.get('capture_context') for k,v in index.items()}:
        raise ValueError('Capture evidence changed after staging')
    return expected


def stage(ids, media, transfers=1):
    """Separate each download. Vault originals frequently share the name source.MOV."""
    if not ids:
        raise ValueError('No footage IDs in Studio request')
    media.mkdir(parents=True, exist_ok=True)
    if any(media.iterdir()):
        raise ValueError('Use an empty staging directory')
    mapping = {}
    stems = set()
    from concurrent.futures import ThreadPoolExecutor
    with tempfile.TemporaryDirectory(dir=media) as scratch:
        def download(pair):
            index,file_id=pair
            folder=Path(scratch)/str(index)
            folder.mkdir()
            src=fetch(file_id,folder)
            return index,file_id,src,digest(src)
        # Keep the owner's chronological ordering, irrespective of transfer completion order.
        with ThreadPoolExecutor(max_workers=max(1,min(transfers,len(ids)))) as pool:
            for index,file_id,src,sha in pool.map(download,enumerate(ids,1)):
                name=src.name
                while Path(name).stem.casefold() in stems:
                    name=f'{index:03d}_'+name
                stems.add(Path(name).stem.casefold())
                mapping[name]=dict(id=file_id,sha256=sha)
                src.rename(media/name)
    return mapping


def check_format(name):
    suffix = Path(name).suffix.lower()
    if suffix not in STUDIO_MEDIA:
        raise ValueError('Unsupported Studio source format')
    converter = 'heif-convert' if suffix in ('.heic', '.heif') else 'ffmpeg'
    if suffix in CONVERT_STILLS and not shutil.which(converter):
        raise ValueError('Studio still converter unavailable')


def convert_still(src, target, suffix):
    """Make one decoded working JPEG, not a creative edit. Never modify the original."""
    if suffix not in CONVERT_STILLS:
        raise ValueError('Unsupported Studio still format')
    check_format('source'+suffix)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        output = Path(tmp)/'working.jpg'
        cmd = (['heif-convert', '-q', '95', str(src), str(output)]
               if suffix in ('.heic', '.heif') else
               ['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', str(src),
                '-frames:v', '1', '-q:v', '2', str(output)])
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        if list(Path(tmp).iterdir()) != [output] or not output.is_file() or output.stat().st_size == 0:
            raise ValueError('Studio still must decode to exactly one image')
        subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-xerror', '-i', str(output),
                        '-frames:v', '1', '-f', 'null', '-'], check=True, capture_output=True, timeout=120)
        output.rename(target)


def working_digest(meta):
    """Old plans refer to original bytes. Converted stills pin both byte identities."""
    original = meta['sha256']
    if not re.fullmatch(r'[a-f0-9]{64}', original):
        raise ValueError('Invalid original digest')
    if 'working_sha256' not in meta:
        if 'original_suffix' in meta:
            raise ValueError('Incomplete Studio working receipt')
        return original
    if meta.get('original_suffix') not in CONVERT_STILLS or not re.fullmatch(r'[a-f0-9]{64}', meta['working_sha256']):
        raise ValueError('Invalid Studio working receipt')
    return meta['working_sha256']


def verified_source_digest(path, meta):
    if digest(path) != working_digest(meta):
        raise ValueError('Staged working media changed')
    return meta['sha256']


def attach_capture_clocks(mapping, media):
    """Extract clock evidence from checksum-verified original bytes, before conversion."""
    sys.path.insert(0, str(ROOT/'scripts'))
    from video_timeline import capture_clock
    for name, record in mapping.items():
        record['capture_clock'] = capture_clock(media/name, record['sha256'])
    return mapping


def prepare_working_media(mapping, media):
    """After original eligibility/MD5 checks, hand verified working media to Studio."""
    prepared = {}
    for name, record in mapping.items():
        check_format(name)
        src = media/name
        verified_source_digest(src, record)
        suffix = src.suffix.lower()
        if suffix in CONVERT_STILLS:
            target = src.with_suffix('.jpg')
            if target.exists():
                raise ValueError('Studio working filename collision')
            convert_still(src,target,suffix)
            record = dict(record, original_suffix=suffix, working_sha256=digest(target))
            src.unlink()  # local staging copy only; Drive original is untouched
            name = target.name
        prepared[name] = record
    return prepared


def music_history(bundle, limit=16):
    """Songs on the latest private Studio films, newest first, as (bundle, sha256). Read only.
    Unreadable history is an empty history; it never blocks a film."""
    root='tf:02_INDEXED_VAULT/_pipeline/review'
    try:
        def rc(*args):
            return subprocess.check_output(['rclone',*args,'--drive-skip-shortcuts'],text=True,stderr=subprocess.DEVNULL,timeout=30)
        rows=[(x.get('ModTime',''),m[1],x['Name']) for x in json.loads(rc('lsjson',root,'--files-only'))
              if (m:=re.fullmatch(r'studio-bundle-([a-f0-9]{64})(?:-review-\d+)?\.json',x.get('Name','')))]
        rows.sort(reverse=True)
        used=[]
        for i,(_,key,name) in enumerate(rows):
            if i>=limit and key!=bundle: continue
            sha=(json.loads(rc('cat',root+'/'+name)).get('music') or {}).get('sha256')
            if sha: used.append((key,sha))
        return used
    except (OSError,ValueError,KeyError,TypeError,AttributeError,subprocess.SubprocessError):
        print('Owner music: earlier songs unavailable; choosing without history',flush=True)
        return []


def next_track(available, used, bundle):
    """A revision keeps its film's song. A new film takes the song heard longest ago, unheard songs first."""
    same=next((sha for key,sha in used if key==bundle),None)
    for t in available:
        if t['sha256']==same: return t
    age={}
    for i,(_,sha) in enumerate(used): age.setdefault(sha,i)
    rest=[t for t in available if t['sha256'] not in age]
    if rest: return rest[int(bundle,16)%len(rest)]
    return max(available,key=lambda t:age[t['sha256']])


def stage_owner_music(media, profile, bundle):
    """Read the owner's existing hash-pinned music rotation; stage the exact approved source.
    No candidate search, synthesized music, or extra AI calls. Missing audio stays explicit."""
    uploads=ROOT/'config/music_uploads.json'
    if not uploads.is_file() or not os.getenv('RCLONE_CONFIG'):
        return None
    tracks=[t for t in json.loads(uploads.read_text())['tracks'] if profile in t['styles']]
    # Jay uploads into this existing subfolder as well as its parent. Read both
    # without moving originals, copying duplicates, or changing Drive permissions.
    listing=[]
    for folder in ('tf:03_GOLDEN_SNAPSHOTS','tf:03_GOLDEN_SNAPSHOTS/music_candidates'):
        try:
            listing.extend(json.loads(subprocess.check_output(['rclone','lsjson',folder,
                '--files-only','--hash','--hash-type','MD5'],text=True,timeout=60)))
        except subprocess.CalledProcessError:
            if folder.endswith('/music_candidates'):
                continue
            raise
    by_md5={}
    for x in sorted(listing,key=lambda x:x.get('Name','')):
        md5=x.get('Hashes',{}).get('md5',x.get('Hashes',{}).get('MD5'))
        if x['Name'].lower().endswith('.mp3') and x.get('ID') and md5:
            by_md5.setdefault(md5,x)
    available=[t for t in tracks if t['md5'] in by_md5]
    if not available:
        print('Owner music: approved source MP3s not yet in Drive',flush=True)
        return None
    t=next_track(available,music_history(bundle),bundle)
    entry=by_md5[t['md5']]
    name='approved-music-'+t['sha256'][:16]+'.mp3'
    target=Path(media)/name
    with tempfile.TemporaryDirectory(dir=media) as temp:
        original=fetch(entry['ID'],Path(temp))
        if digest(original)!=t['sha256']:
            raise ValueError('Approved music checksum mismatch')
        original.rename(target)
    Path('studio-music.json').write_text(json.dumps({name:dict(id=entry['ID'],sha256=t['sha256'],source_scope='approved music')}))
    return dict(src=name,sha256=t['sha256'],title=t['title'],artist=t['artist'],at=0)



def music_edit_cues(path):
    """Read the approved recording locally; report measured audio attacks, not guessed BPM.
    45 seconds gives the Director possible start offsets and actual emphasis inside the
    30-second maximum reel. No paid analysis, source modification or new storage."""
    import numpy as np
    raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-t','45',
                                 '-ac','1','-ar','8000','-f','f32le','-'])
    samples=np.frombuffer(raw,dtype='<f4')
    # 20ms RMS energy and positive change; prominent attack candidates, not a beat tracker.
    n=len(samples)//160
    if n<2:
        return dict(analysis='no reliable audio attacks',attack_frames=[],start_frames=[0])
    energy=np.sqrt(np.mean(samples[:n*160].reshape(n,160)**2,axis=1))
    delta=np.maximum(np.diff(energy,prepend=energy[0]),0)
    threshold=max(float(np.quantile(delta,.90)),float(np.max(delta))*.12,1e-5)
    peaks=[i for i in range(1,n-1) if delta[i]>=threshold and
           delta[i]>=delta[i-1] and delta[i]>=delta[i+1]]
    chosen=[]
    for i in sorted(peaks,key=lambda i:(-delta[i],i)):
        if all(abs(i-k)>=6 for k in chosen): chosen.append(i)
        if len(chosen)>=160: break
    attacks=sorted(set(round(i*FPS/50) for i in chosen))
    # At most five actual onset candidates in the intro, and zero. A complete reel
    # can start here only if the decoded track extends at least another 30 seconds.
    starts=[0]+[f for f in attacks if 0<f<=FPS*5 and f+FPS*30<=n*FPS/50][:5]
    return dict(analysis='estimated prominent audio attacks from actual recording; not BPM/downbeat proof',
                fps=FPS,attack_frames=attacks,attacks=[dict(frame=f,strength=round(float(delta[i]/max(np.max(delta),1e-5)),4)) for i in chosen for f in [round(i*FPS/50)]],start_frames=starts)

def confirmed_films(posted):
    """Existing poster ledger, not draft or attempted remote IDs."""
    out={}
    for key,r in posted.items():
        if not isinstance(r,dict) or not re.fullmatch('film-[a-f0-9]{64}',key):continue
        proof=r.get('film_confirmed')
        if (not isinstance(proof,dict) or proof.get('sha256')!=key[5:]
                or proof.get('remote') not in (r.get('media_id'),r.get('fb_id'))
                or not isinstance(proof.get('remote'),str) or not proof['remote']
                or type(proof.get('at')) is not int or proof['at']<=0):continue
        out[key]=proof
    return out


def callback_candidates(posted, reviews, query):
    """Match up to two confirmed, hash-bound archive films; no AI or inferred sales."""
    known=confirmed_films(posted)
    words=lambda t:set(re.findall(r'[a-z]{4,}',t.lower()))-{'that','this','with','from','have','just','then','some','there','thrifty','flippaz','still','hunt','looking'}
    q=words(query)
    matches=[]
    for r in reviews:
        if not isinstance(r,dict):continue
        key='film-'+str(r.get('sha256',''));proof=known.get(key)
        creative=r.get('creative') or {}
        if not proof or r.get('qa',{}).get('technical_checks') is not True or not creative.get('series') or not creative.get('caption'):continue
        score=len(q & words(creative['caption']+' '+creative['series'].replace('_',' ')))
        if score:
            matches.append(dict(story_id=key,series=creative['series'],summary=creative['caption'][:360],beats=creative.get('beats',[]),
                                published_at=proof['at'],destination_id=proof['remote'],sha256=r['sha256'],receipt=r,score=score))
    return sorted(matches,key=lambda r:(-r['score'],-r['published_at'],r['story_id']))[:2]


def available_callbacks(query, history_out=None):
    """Read the live existing posting log and private review receipts; failure is explicit no candidate.
    No complete archive download, no new database or write."""
    if not os.getenv('RCLONE_CONFIG'):return []
    import urllib.request
    root='tf:02_INDEXED_VAULT/_pipeline/'
    try:
        with urllib.request.urlopen('https://tf-ig-poster.thriftyflippaz.workers.dev/posted.json',timeout=15) as response:
            posted=json.load(response)
        if not confirmed_films(posted):return []
        def rc(*args):return subprocess.check_output(['rclone',*args,'--drive-skip-shortcuts'],stderr=subprocess.DEVNULL,timeout=25)
        index=json.loads(rc('lsjson',root+'review','--files-only'))
        # Read only a bounded recent set. No draft is eligible unless a verified publication hash matches.
        rows=[]
        for item in sorted(index,key=lambda x:x.get('ModTime',''),reverse=True)[:40]:
            name=item.get('Name','')
            if not re.fullmatch(r'studio-bundle-[a-f0-9]{64}(?:-review-\d+)?\.json',name):continue
            row=json.loads(rc('cat',root+'review/'+name))
            if 'film-'+str(row.get('sha256','')) in confirmed_films(posted):
                row['_archive_name']=name[:-5];rows.append(row)
        if history_out is not None:
            # All confirmed creative receipts already read for the bounded archive
            # scan feed continuity, not just the two keyword-matched flashbacks.
            known=confirmed_films(posted)
            for r in rows:
                key='film-'+str(r.get('sha256',''));proof=known[key]
                creative=r.get('creative') or {}
                if r.get('qa',{}).get('technical_checks') is True and (creative.get('thread') or {}).get('beat'):
                    history_out.append(dict(story_id=key,published_at=proof['at'],
                        destination_id=proof['remote'],receipt=dict(creative=creative)))
            history_out.sort(key=lambda x:x['published_at'])
        return callback_candidates(posted,rows,query)
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
        print('Published callback history unavailable; no historical claim offered',flush=True)
        return []


def stage_callback(candidate, media):
    """Stage the exact previously published MP4 by its verified hash, never a re-render."""
    root='tf:02_INDEXED_VAULT/_pipeline/'
    rec=candidate['receipt'];name=rec['_archive_name']
    if not re.fullmatch(r'studio-bundle-[a-f0-9]{64}(?:-review-\d+)?',name):raise ValueError('Unsafe archive path')
    path=root+'previews/'+name+'.mp4'
    stat=json.loads(subprocess.check_output(['rclone','lsjson',path,'--stat','--hash-type','md5','--drive-skip-shortcuts'],timeout=30))
    if not rec.get('md5') or stat.get('Hashes',{}).get('md5')!=rec['md5']:raise ValueError('Callback receipt mismatch')
    # Use the source plan to find a meaningful reveal, otherwise use the verified opening.
    plan_raw=subprocess.check_output(['rclone','cat',root+'previews/'+name+'.plan.json','--drive-skip-shortcuts'],timeout=30)
    if hashlib.sha256(plan_raw).hexdigest()!=rec.get('plan_sha256'):raise ValueError('Callback plan mismatch')
    plan=json.loads(plan_raw);start=0;at=0
    for shot in plan.get('shots',[]):
        if shot['piece'] in ('tag','reveal','footage','ladder') and shot['dur']>=1.5 and not shot.get('owner_screen') and not shot.get('screen_crop'):
            at=start;break
        start+=shot['dur']
    filename='published-'+candidate['sha256'][:24]+'.mp4'
    target=Path(media)/filename
    with tempfile.TemporaryDirectory(dir=media) as tmp:
        src=fetch(stat['ID'],Path(tmp))
        if digest(src)!=candidate['sha256']:raise ValueError('Published callback bytes changed')
        src.rename(target)
    Path('studio-callback.json').write_text(json.dumps({filename:dict(id=stat['ID'],sha256=candidate['sha256'],source_scope='confirmed published film')}))
    return dict(src=filename,sha256=candidate['sha256'],at=at)

def names(plan):
    used = {s['src'] for s in plan['shots'] if s.get('src')}
    used.update(s['vfx']['secondary']['src'] for s in plan['shots'] if s.get('vfx',{}).get('secondary'))
    used.update(s['callback_media']['src'] for s in plan['shots'] if s.get('callback_media'))
    if isinstance(plan.get('audio_bed'),dict) and plan['audio_bed'].get('src'):
        used.add(plan['audio_bed']['src'])
    if isinstance(plan.get('music'),dict) and plan['music'].get('src'):
        used.add(plan['music']['src'])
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
    restore_sources(plan,media)


def restore_sources(plan,media):
    record = plan['studio']
    for name in names(plan):
        meta = record['sources'][name]
        target = media / name
        expected = working_digest(meta)
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=media) as tmp:
                src = fetch(meta['id'], Path(tmp))
                if digest(src) != meta['sha256']:
                    raise ValueError('Drive source changed: ' + name)
                if 'working_sha256' in meta:
                    converted = Path(tmp)/'replay.jpg'
                    convert_still(src,converted,meta['original_suffix'])
                    if digest(converted) != expected:
                        raise ValueError('Studio working conversion changed: ' + name)
                    converted.rename(target)
                else:
                    src.rename(target)
        elif target.is_symlink() or not target.is_file() or digest(target) != expected:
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
        restore_sources(plan,media)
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


# Keep the existing private locations and receipt format. Rclone calls are
# bounded; no fallback transfer or model invocation is allowed.
STUDIO_STORE = "tf:02_INDEXED_VAULT/_pipeline"


def drive_command(*args):
    return subprocess.check_output(["rclone", "--retries", "1", "--low-level-retries", "1",
                                    "--log-level", "ERROR", *args], stderr=subprocess.DEVNULL)


def remote_names(folder):
    return [row["Name"] for row in json.loads(drive_command("lsjson", folder, "--files-only"))]


def remote_digest(path):
    h = hashlib.sha256()
    with subprocess.Popen(["rclone", "--retries", "1", "--low-level-retries", "1", "--log-level", "ERROR",
                           "cat", path], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        for chunk in iter(lambda: proc.stdout.read(1024 * 1024), b""):
            h.update(chunk)
        if proc.wait():
            raise ValueError("REMOTE_READBACK_FAILED")
    return h.hexdigest()


def deliver_preview(out, name):
    """One immutable private MP4/plan/receipt delivery; receipt is written last.

    A failed attempt discards only names absent at preflight whose uploaded
    bytes exactly match this run. If ownership/readback is uncertain, leave
    the bytes alone and fail closed; the consumed bundle cannot be rerun.
    """
    if not re.fullmatch(r"studio-(?:[0-9]{8}-[0-9]+|bundle-[a-f0-9]{64}(?:-review-[0-9]+)?)", name):
        raise ValueError("INVALID_PREVIEW_NAME")
    out = Path(out)
    paths = [(out/"reel.mp4", "previews", name+".mp4"),
             (out/"plan.json", "previews", name+".plan.json"),
             (out/"receipt.json", "review", name+".json")]
    if any(not p.is_file() or p.is_symlink() or p.stat().st_size == 0 for p,_,_ in paths):
        raise ValueError("MISSING_SEALED_ARTIFACT")
    receipt=json.loads(paths[2][0].read_text())
    digests={p:digest(p) for p,_,_ in paths}
    if (receipt.get("version")!=1 or receipt.get("review_only") is not True or
            receipt.get("qa",{}).get("technical_checks") is not True or
            receipt.get("qa",{}).get("editorial_approval") is not None or
            receipt.get("run_id")!=os.environ.get("GITHUB_RUN_ID") or
            receipt.get("sha256")!=digests[paths[0][0]] or receipt.get("plan_sha256")!=digests[paths[1][0]]):
        raise ValueError("UNVERIFIED_SEALED_ARTIFACT")
    listing={folder:remote_names(STUDIO_STORE+"/"+folder) for folder in ("previews","review")}
    if any(filename in listing[folder] for _,folder,filename in paths):
        raise ValueError("PRIVATE_DESTINATION_EXISTS")
    attempted=[]
    try:
        for local,folder,filename in paths:
            remote=STUDIO_STORE+"/"+folder+"/"+filename
            attempted.append((local,folder,filename,remote))
            drive_command("copyto",str(local),remote,"--immutable","--checksum")
            if remote_digest(remote)!=digests[local]:
                raise ValueError("REMOTE_READBACK_MISMATCH")
    except Exception:
        uncertain=False
        for local,folder,filename,remote in reversed(attempted):
            try:
                count=remote_names(STUDIO_STORE+"/"+folder).count(filename)
                if count == 1 and remote_digest(remote)==digests[local]:
                    drive_command("deletefile",remote)
                    if filename in remote_names(STUDIO_STORE+"/"+folder):
                        uncertain=True
                elif count:
                    uncertain=True
            except Exception:
                uncertain=True
        raise ValueError("DELIVERY_FAILED_CLEANUP_UNVERIFIED" if uncertain else "DELIVERY_FAILED_DISCARDED") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action')
    sub.add_parser('stage')
    sub.add_parser('seal')
    delivery = sub.add_parser('deliver')
    delivery.add_argument('name')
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
        references=re.findall(r'^alternate:[ \t]*(.*)$',REQUEST.read_text(),re.M)
        if references:
            if len(references)!=1 or ids:
                raise SystemExit('Choose one draft without additional media')
            linked,base=alternate_inputs(references[0].strip())
            ids=list(linked)
        owner_file=os.environ.get('TF_OWNER_CONTEXT')
        owner = bool(re.search(r'^bundle: [a-f0-9]{64}$',REQUEST.read_text(),re.M))
        report=json.loads(Path(owner_file).read_text()) if owner and owner_file else {}
        if owner:
            if references or not report or list(ids)!=[v['id'] for v in report.values()]:
                raise SystemExit('Owner request and exact source report disagree')
            sys.path.insert(0,str(ROOT/'scripts/story_history'))
            from mobile_bundles import checked_review
            # Same-run manifest from the targeted catalog check. The downloaded bytes
            # are independently checked against both exact digests; no second library scan.
            live,labels,blocked={}, {}, set()
            for h,record in report.items():
                if not re.fullmatch(r'[a-f0-9]{64}',h) or not re.fullmatch(r'[a-f0-9]{32}',record.get('md5','')):
                    raise ValueError('Invalid verified manifest digests')
                if record.get('owner_review') is not None:
                    checked_review(record['owner_review'])
                else:
                    label=record.get('stage_label')
                    if not label or label.get('private') is not False:
                        raise ValueError('Missing same-run eligible source label')
                    labels[h]=label
                live[record['id']]=(record['source_scope'],record['md5'],h)
            print(f'Verified manifest: {len(live)} sources; staging only these originals',flush=True)
        else:
            live,labels,blocked=intake_ids()
        if not set(ids) <= live.keys():
            raise SystemExit('Studio request contains media outside the business library')
        mapping = stage(ids, Path('media'),transfers=3 if owner else 1)
        ordinary={}
        for name,record in mapping.items():
            if owner and (record['sha256'] not in report or report[record['sha256']]['id']!=record['id']):
                raise SystemExit('Owner source bytes changed')
            review=report.get(record['sha256'],{}).get('owner_review')
            if review:
                with (Path('media')/name).open('rb') as f:
                    if hashlib.file_digest(f,'md5').hexdigest()!=live[record['id']][1]:
                        raise SystemExit('Reviewed owner source changed')
                record['source_scope']='owner private preview'
                record['owner_review']=review
            else:
                ordinary[name]=record
        check_staged(ordinary,Path('media'),live,labels,blocked)
        attach_capture_clocks(mapping,Path('media'))
        mapping = prepare_working_media(mapping,Path('media'))
        if owner: print(f'Exactly {len(mapping)} originals staged and checksum verified',flush=True)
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
            labels={r['sha256']:labels[r['sha256']] for r in mapping.values() if not r.get('owner_review')})))
        indexed=stage_index_context(mapping,report if owner else None)
        Path('studio-index-context.json').write_text(json.dumps(indexed,sort_keys=True))
        Path('studio-inputs.json').write_text(json.dumps(mapping))
    elif args.action == 'seal':
        validate_captures()
        path = Path('out/plan.json')
        plan = json.loads(path.read_text())
        reel=Path('out/reel.mp4')
        mapping=json.loads(Path('studio-inputs.json').read_text())
        if os.environ.get('TF_VERIFIED_STAGE')=='1':
            from source_analysis import validate_handoff,shot_context
            validate_handoff(plan.get('source_context_handoff',{}),Path('media'),mapping)
            shot_context(plan,'studio-analysis.json',mapping,plan['source_context_handoff']['evidence'])
            if plan.get('context_vfx_policy'):
                from context_vfx import resolve
                resolve(plan,plan['source_context_handoff']['evidence'])
            for shot in plan['shots']:
                if shot.get('context_vfx_decision',{}).get('status')=='selected':
                    execution=shot.get('vfx_execution',{})
                    if execution.get('status')!='applied' or not execution.get('applied_frames'):
                        raise ValueError('Selected context VFX had no qualified visible effect; no delivery')
                    a,b=shot['context_vfx_decision']['window']
                    if any(not a<=f<b for f in execution['applied_frames']):
                        raise ValueError('Context VFX applied outside selected interval')
                if shot.get('vfx',{}).get('analysis'):
                    from external_vfx import validate_receipt
                    receipt=shot.get('vfx_analysis_receipt')
                    validate_receipt(receipt)
                    if receipt['source_sha256']!=shot['source_context_ref']['working_sha256']:
                        raise ValueError('VFX source binding changed')
        if Path('studio-music.json').is_file(): mapping.update(json.loads(Path('studio-music.json').read_text()))
        if Path('studio-callback.json').is_file(): mapping.update(json.loads(Path('studio-callback.json').read_text()))
        attach(plan, mapping, reel)
        if Path('studio-base.json').is_file():
            plan['studio']['alternate_of']=re.search(r'^alternate:[ \t]*([a-f0-9]{64})',REQUEST.read_text(),re.M)[1]
        count=frames(reel)
        acceptance=plan.get('technical_acceptance')
        if plan.get('quality_profile')!='final' or not acceptance or acceptance.get('errors')!=[]:
            raise SystemExit('Studio delivery needs a final-profile render that passed technical acceptance')
        if count<=0 or count!=total_frames(plan['shots']):
            raise SystemExit('Unexpected Studio output frame count')
        path.write_text(json.dumps(plan, indent=1))
        receipt=dict(version=1,run_id=os.environ.get('GITHUB_RUN_ID'),review_only=True,
                     sha256=digest(reel),plan_sha256=digest(path),sources=plan['studio']['sources'],
                     qa=dict(frames=count,technical_checks=True,technical_acceptance=acceptance,editorial_approval=None,
                             benchmark=plan.get('benchmark_review',{'status':'unavailable'})))
        bundle=os.getenv('TF_OWNER_BUNDLE','')
        story=plan.get('story',{})
        if (re.fullmatch(r'[a-f0-9]{64}',bundle) and plan.get('creative_brief_sha256')
                and isinstance(story.get('caption'),str) and story['caption'].strip()
                and len(story['caption'])<=2200):
            with reel.open('rb') as f:
                receipt['md5']=hashlib.file_digest(f,'md5').hexdigest()
            receipt['creative']=dict(bundle=bundle,series=story['series'],caption=story['caption'],
                                     brief_sha256=plan['creative_brief_sha256'],
                                     thread=story.get('thread_direction'),
                                     beats=[dict(beat=b['beat'],effect=b.get('effect'),purpose=b.get('purpose'))
                                            for b in story.get('beats',[])],
                                     arc={k:story.get(k) for k in ('setup','turn','payoff','journey')},
                                     techniques=sorted({tech for shot in plan.get('editorial_decisions',{}).get('shots',[])
                                                        for tech in shot['selected']}))
            receipt['creative']['context_vfx']=vfx_receipt_summary(plan)
            receipt['music']=plan.get('music')
            receipt['music_status']=plan.get('music_status','not requested')
        if 'source_context_handoff' in plan: receipt['source_context_handoff']=plan['source_context_handoff']['binding']
        speech=Path('studio-transcription-summary.json')
        if speech.is_file(): receipt['transcription']=json.loads(speech.read_text())
        Path('out/receipt.json').write_text(json.dumps(receipt,sort_keys=True))
    elif args.action == 'deliver':
        try:
            deliver_preview(Path('out'), args.name)
        except Exception as exc:
            reason = str(exc) if isinstance(exc, ValueError) and re.fullmatch(r'[A-Z_]+',str(exc)) else 'DELIVERY_FAILED'
            raise SystemExit('FAILED studio: '+reason) from None
        print('COMPLETED studio: verified one private draft and source receipt')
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
                        if source.get('source_scope')=='approved music':
                            tracks=json.loads((ROOT/'config/music_uploads.json').read_text())['tracks']
                            if not any(t['sha256']==source['sha256'] for t in tracks):
                                raise ValueError('Music no longer approved')
                            continue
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
