"""Verified Studio source adapter for the existing local video tools.

One immutable result per original in the private pipeline receipt store.
An interrupted claim is terminal FAILED; no rerun, no paid model, no publishing.
"""
import argparse
import base64
import hashlib
import io
import os
import shutil
import importlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid

from workspace import ROOT, STUDIO_STORE, VIDEOS, NATIVE_STILLS, verified_source_digest, working_digest
sys.path.insert(0,str(ROOT/'scripts'))
from video_tools import analyze, entity_ocr
import spatial_context
import evidence
import perception
import source_access
import suitability
from video_tools import sensitive_text

VERSION=1
# Raise this when a change makes older measurements wrong or incomplete. Saved receipts from an earlier method are
# measured once more and kept beside the old one. Receipts written before the number existed are judged by content.
METHOD=2
TRIES=3   # local measuring is free: an interrupted or failed attempt may be repeated, but not forever
CACHE=STUDIO_STORE+'/source-analysis-v1'
LIMIT=4_000_000
SHA=re.compile(r'[a-f0-9]{64}')
YOLO_SHA256='0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1'


def check_tools(with_vfx=False):
    """Read-only readiness gate before staging/claiming footage; no inference or render."""
    for name in ('ffmpeg','ffprobe','tesseract','auto-editor','rclone'):
        if not shutil.which(name):
            raise ValueError('Required Studio executable unavailable: '+name)
    subprocess.run(['auto-editor','--version'],check=True,capture_output=True,timeout=30)
    for name in ('cv2','scenedetect','ultralytics','faster_whisper','torch','PIL'):
        importlib.import_module(name)
    from huggingface_hub import snapshot_download
    speech=Path(snapshot_download('Systran/faster-whisper-base.en',revision='3d3d5dee26484f91867d81cb899cfcf72b96be6c',
                                  local_files_only=True))
    if not all((speech/name).is_file() for name in ('model.bin','config.json','vocabulary.txt','tokenizer.json')):
        raise ValueError('Required local base.en speech assets unavailable')
    model=Path(os.environ.get('YOLO_MODEL','yolo11n.pt'))
    if not model.is_file() or checksum(model.read_bytes())!=YOLO_SHA256:
        raise ValueError('Required pinned YOLO11n weights unavailable or changed')
    landmark=perception.landmark_config()
    if landmark and not with_vfx:
        subprocess.run([landmark[0],str(perception.WORKER),'--root',landmark[1],'--check-runtime'],
                       check=True,capture_output=True,timeout=90)
        print('Verified MediaPipe hand/pose local runtime (blank control)')
    if os.environ.get('TF_ENTITY_OCR_PYTHON'):
        subprocess.run([os.environ['TF_ENTITY_OCR_PYTHON'],str(ROOT/'scripts/video_tools/entity_ocr.py'),'--check-runtime'],
                       check=True,capture_output=True,timeout=45)
    if with_vfx:
        from effects_library import root_from_env
        from external_vfx import lock,verified
        library=root_from_env()
        for name in lock()['files']:
            verified(library/'external',name)
        for name in ('node','blender'):
            if not shutil.which(name):
                raise ValueError('Required Studio VFX executable unavailable: '+name)
        # A build without OpenImageDenoise cannot honour the final profile; stop before any media is staged.
        subprocess.run(['blender','-b','--factory-startup','--python-exit-code','1','--python-expr',
            "import bpy;bpy.context.scene.cycles.denoiser='OPENIMAGEDENOISE'"],check=True,capture_output=True,timeout=60)
        for name in ('hydra','iopath','einops','tree','einshape','easydict','transformers'):
            importlib.import_module(name)
        # Resolve the exact Canvas package and native library in the same kit context as Bridge.
        subprocess.run(['node','-e',
            'const r=require("module").createRequire(process.argv[1]);'
            'if(r("@napi-rs/canvas/package.json").version!=="0.1.100")process.exit(1);'
            'r("@napi-rs/canvas")',str(library/'kit/package.json')],
            check=True,capture_output=True,timeout=20)
    return True



def encoded(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def finite(x):
    return type(x) in (int,float) and math.isfinite(x)


def identity(meta,name):
    digest=meta['sha256']
    if not SHA.fullmatch(digest):
        raise ValueError('Invalid source identity')
    suffix=Path(name).suffix.lower()
    kind='video' if suffix in VIDEOS else 'still' if suffix in NATIVE_STILLS else None
    if not kind:
        raise ValueError('Unsupported analysis source')
    return dict(version=VERSION,sha256=digest,working_sha256=working_digest(meta),kind=kind)


def sheet_bytes(data):
    from PIL import Image
    raw=base64.b64decode(data['jpeg'],validate=True)
    if not 0<len(raw)<=2_000_000 or checksum(raw)!=data['sha256']:
        raise ValueError('Invalid cached source sheet')
    with Image.open(io.BytesIO(raw)) as im:
        if im.format!='JPEG' or im.width<=0 or im.height<=0:
            raise ValueError('Invalid source sheet format')
        im.verify()
    return raw


def validate(record, expected):
    if (not isinstance(record,dict) or any(record.get(k)!=v for k,v in expected.items())
            or record.get('state')!='COMPLETED'):
        raise ValueError('Source analysis failed or identity changed')
    data=record['analysis']
    if not isinstance(data,dict) or record.get('analysis_sha256')!=checksum(encoded(data)) or data.get('errors'):
        raise ValueError('Source analysis receipt changed')
    if expected['kind']=='video':
        seconds=data.get('seconds')
        if not finite(seconds) or seconds<=0 or type(data.get('has_audio')) is not bool:
            raise ValueError('Invalid cached video measurements')
        series=data.get('sharp',{}).get('series')
        if not isinstance(series,list) or len(series)!=math.ceil(seconds*2) or not all(finite(v) and v>=0 for v in series):
            raise ValueError('Invalid cached sharpness grid')
        for field in ('scenes','talk','dead'):
            ranges=data.get(field)
            if not isinstance(ranges,list) or any(not isinstance(r,list) or len(r)!=2
                     or not all(finite(v) for v in r) or not 0<=r[0]<r[1]<=seconds for r in ranges):
                raise ValueError('Invalid cached source ranges')
        sheet_bytes(data['sheet'])
        sensitive_text.validate(data)
        for r in data.get('price_text') or []:
            if set(r)!={'x','y','w','h','at'} or not all(finite(v) for v in r.values()) or not 0<=r['at']<=seconds or not all(0<=r[k]<=1 for k in 'xywh'):
                raise ValueError('Invalid cached price position')
        light=data['sharp'].get('light')
        if light is not None and (len(light)!=len(data['sharp']['series']) or not all(isinstance(r,list) and len(r)==2 and all(finite(v) for v in r) and 0<=r[0]<=255 and 0<=r[1]<=1 for r in light)):
            raise ValueError('Invalid cached light readings')
        speed=data.get('camera_speed')
        if speed is not None and (not isinstance(speed,list) or len(speed)!=math.ceil(seconds*2) or not all(v is None or finite(v) and v>=0 for v in speed)):
            raise ValueError('Invalid cached camera speed')
        spatial_context.validate_planes(data)
    else:
        if (any(type(data.get(k)) is not int or data[k]<=0 for k in ('width','height'))
                or not finite(data.get('sharp_score')) or data['sharp_score']<0):
            raise ValueError('Invalid cached still measurements')
    if 'subjects' in data:
        rows=data['subjects']
        duration=data['seconds'] if expected['kind']=='video' else 0
        expected_count=math.ceil(duration*2) if expected['kind']=='video' else 1
        if not isinstance(rows,list) or len(rows)!=expected_count:
            raise ValueError('Incomplete object candidate grid')
        for i,row in enumerate(rows):
            if not isinstance(row,dict) or not finite(row.get('at')) or abs(row['at']-i/2)>0.011 or not isinstance(row.get('detections'),list) or len(row['detections'])>8:
                raise ValueError('Invalid object candidate sample')
            for box in row['detections']:
                if (not isinstance(box,dict) or not isinstance(box.get('label'),str)
                        or not 0<len(box['label'])<=64 or not all(finite(box.get(k)) and 0<=box[k]<=1 for k in ('x','y','w','h','confidence'))
                        or min(box['w'],box['h'])<=0 or box['confidence']<.35
                        or box['x']-box['w']/2<-.001 or box['x']+box['w']/2>1.001
                        or box['y']-box['h']/2<-.001 or box['y']+box['h']/2>1.001):
                    raise ValueError('Invalid object candidate geometry')
    if 'perception' in data:
        if expected['kind']!='video':raise ValueError('Perception receipt is video-only')
        perception.validate(data,data['perception'])
    text=data.get('text')
    if not isinstance(text,list) or any(not isinstance(r,dict) or not finite(r.get('at'))
            or r['at']<0 or r['at']>(data['seconds'] if expected['kind']=='video' else 0)
            or not isinstance(r.get('words'),list) or not all(isinstance(w,str) for w in r['words'])
            for r in text):
        raise ValueError('Invalid cached OCR candidates')
    return data


class Cache:
    """Same rclone credential and private Drive root as Studio's saved receipts.

    List once, then read/write only exact requested original keys. The existing
    serialized Studio workflow owns the only writer; immutable writes/readback
    also reject conflicting claims rather than overwriting a prior result.
    """
    def __init__(self,root):
        self.root=str(root).rstrip('/')
        self.command('mkdir',self.root)
        listing=json.loads(self.command('lsjson',self.root,'--files-only'))
        self.names={r['Name'] for r in listing}
        if len(self.names)!=len(listing):
            raise ValueError('Ambiguous source analysis receipts')

    @staticmethod
    def command(*args):
        return subprocess.run(['rclone','--retries','1','--low-level-retries','1',
            '--log-level','ERROR','--drive-skip-shortcuts',*args],check=True,capture_output=True,timeout=90).stdout

    def read(self,name):
        if name not in self.names:
            return None
        raw=self.command('cat',self.root+'/'+name)
        if not 0<len(raw)<=LIMIT:
            raise ValueError('Source analysis receipt exceeds bounds')
        return json.loads(raw)

    def write(self,name,record):
        if name in self.names:
            raise ValueError('Source analysis receipt already exists')
        raw=encoded(record)
        if not 0<len(raw)<=LIMIT:
            raise ValueError('Source analysis receipt exceeds bounds')
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/name
            path.write_bytes(raw)
            self.command('copyto',str(path),self.root+'/'+name,'--immutable','--checksum')
        self.names.add(name)
        if self.command('cat',self.root+'/'+name)!=raw:
            raise ValueError('Source analysis readback mismatch')


def speech_receipt_ref(h,scope,approval,segments):
    ident=dict(version=VERSION,sha256=h,scope=scope,approval_sha256=checksum(encoded(approval)))
    return dict(receipt='speech-'+checksum(encoded(ident))+'.json',segments_sha256=checksum(encoded(segments)))


def cached_speech(cache,source,h,scope,approval,measure):
    """Scope-specific immutable subreceipt in the same private source cache.
    Context never establishes speaker identity. Caption reuse binds exact approval.
    Interrupted or failed claims are terminal; no model request on a cache hit.
    """
    if not SHA.fullmatch(h) or scope not in ('context','caption') or (scope=='context' and approval is not None):
        raise ValueError('Invalid speech receipt scope')
    def source_matches():
        with Path(source).open('rb') as f:
            return hashlib.file_digest(f,'sha256').hexdigest()==h
    if not source_matches(): raise ValueError('Speech source changed')
    ident=dict(version=VERSION,sha256=h,scope=scope,
               approval_sha256=checksum(encoded(approval)))
    key='speech-'+checksum(encoded(ident))
    claim=cache.read(key+'.claim.json'); result=cache.read(key+'.json')
    def validate_speech(record):
        if (not record or any(record.get(k)!=v for k,v in ident.items())
                or record.get('state')!='COMPLETED' or record.get('claim_id')!=claim.get('claim_id')):
            raise ValueError('Speech receipt failed or changed')
        segments=record.get('segments')
        if not isinstance(segments,list) or checksum(encoded(segments))!=record.get('segments_sha256'):
            raise ValueError('Speech receipt content changed')
        for seg in segments:
            if (not isinstance(seg,dict) or type(seg.get('start_ms')) is not int or type(seg.get('end_ms')) is not int
                    or not 0<=seg['start_ms']<seg['end_ms'] or not isinstance(seg.get('text'),str)
                    or not seg['text'] or (scope=='context' and seg.get('speaker')!='unverified')
                    or (scope=='caption' and seg.get('sha256')!=h)):
                raise ValueError('Invalid speech segment')
        return segments
    if result is not None:
        if not claim or any(claim.get(k)!=v for k,v in ident.items()) or claim.get('terminal_if_no_result')!='FAILED':
            raise ValueError('Speech receipt lacks exact claim')
        return validate_speech(result)
    if claim is not None: raise ValueError('Speech analysis previously interrupted')
    claim=dict(ident,claim_id=uuid.uuid4().hex,terminal_if_no_result='FAILED')
    cache.write(key+'.claim.json',claim)
    try:
        segments=measure()
        if not source_matches(): raise ValueError('Speech source changed')
        result=dict(ident,claim_id=claim['claim_id'],state='COMPLETED',segments=segments,
                    segments_sha256=checksum(encoded(segments)))
        validate_speech(result)
    except Exception:
        cache.write(key+'.json',dict(ident,claim_id=claim['claim_id'],state='FAILED',last_error='SPEECH_ANALYSIS_FAILED'))
        raise ValueError('Speech analysis failed; no retry') from None
    cache.write(key+'.json',result)
    return segments


def entity_projection(record,source_digest,analysis):
    """Validate a saved native-frame OCR result through the existing #374 evidence adapter."""
    if record is None:return {'status':'no_saved_native_ocr_receipt','source_sha256':source_digest}
    if record.get('source_sha256')!=source_digest or record.get('receipt_sha256')!=checksum(encoded(record.get('receipt'))):
        raise ValueError('Native OCR receipt binding changed')
    receipt=record['receipt']; source=record['source']
    duration_ms=round(analysis['seconds']*1000)
    evidence=entity_ocr.enrich_telemetry(dict(duration_ms=duration_ms,description_interval_bounds_ms=[[0,duration_ms]]),receipt,source,source_digest)
    accepted={(h['canonical'],h['at_ms']) for h in evidence['verified_ocr_hints']}
    geometry=[]
    for v in receipt.get('verified',[]):
        if v.get('n')!=source:continue
        for o in v['observations']:
            if (v['canonical'],o['ms']) not in accepted:continue
            poly=o.get('polygon')
            if (not isinstance(poly,list) or len(poly)<4 or any(not isinstance(pt,list) or len(pt)!=2 or not all(finite(x) and x>=0 for x in pt) for pt in poly)):
                raise ValueError('Native OCR geometry invalid')
            dims={k:o[k] for k in ('frame_width','frame_height') if k in o}
            if dims and (set(dims)!={'frame_width','frame_height'} or any(type(x) is not int or x<=0 for x in dims.values())
                         or any(x>=dims['frame_width'] or y>=dims['frame_height'] for x,y in poly)):
                raise ValueError('Native OCR observation outside decoded frame')
            geometry.append(dict(canonical=v['canonical'],at_ms=o['ms'],polygon=poly,coordinate_space='native decoded frame pixels',**dims))
    return dict(status='saved_native_ocr',source_sha256=source_digest,receipt='entity-ocr-'+source_digest+'.json',
                receipt_sha256=record['receipt_sha256'],verified_ocr_hints=evidence['verified_ocr_hints'],verified_geometry=geometry)


def import_entity_ocr(cache,receipt):
    """Explicit import of already-discovered data only; no OCR, media access, or model call.
    Validate every source before writing any immutable scoped receipts. Idempotent on exact bytes.
    """
    staged=[]
    for key,h in receipt['source_sha256'].items():
        if not SHA.fullmatch(h):raise ValueError('Invalid native OCR digest')
        original=cache.read(h+'.json')
        if not original or original.get('state')!='COMPLETED' or original.get('sha256')!=h:
            raise ValueError('Native OCR requires existing completed original receipt')
        analysis=original['analysis']
        if checksum(encoded(analysis))!=original['analysis_sha256'] or 'seconds' not in analysis:
            raise ValueError('Native OCR requires valid video receipt')
        matching={k:v for k,v in receipt.items() if k not in ('verified','candidates','model_packets','source_sha256')}
        matching.update(source_sha256={key:h},verified=[v for v in receipt.get('verified',[]) if str(v['n'])==key],
                        candidates=[v for v in receipt.get('candidates',[]) if str(v['n'])==key],
                        model_packets={key:receipt.get('model_packets',{}).get(key,{})})
        source=next((v['n'] for v in matching['verified']),int(key) if key.isdigit() else key)
        record=dict(source_sha256=h,source=source,receipt=matching,receipt_sha256=checksum(encoded(matching)))
        entity_projection(record,h,analysis)
        name='entity-ocr-'+h+'.json'
        old=cache.read(name)
        if old is not None and old!=record:raise ValueError('Conflicting immutable native OCR receipt')
        if old is None:staged.append((name,record))
    for name,record in staged:cache.write(name,record)
    return len(staged)


def collect_entity_ocr(cache,source,meta,analysis,*,screen=False,python=None):
    """A separately claimed missing field, never a second original analysis.
    Existing imported discoveries always win. No OCR on unapproved screen material.
    The isolated benchmark runtime is invoked once for eligible missing scope only.
    """
    h=meta['sha256'];key='entity-ocr-'+h+'.json';claim=key.removesuffix('.json')+'.claim.json'
    if screen:return dict(source_sha256=h,status='restricted_screen')
    if 'seconds' not in analysis:return dict(source_sha256=h,status='not_applicable_still')
    saved=cache.read(key)
    if saved is not None:
        if saved.get('state')=='FAILED':raise ValueError('Native OCR previously failed; no retry')
        return entity_projection(saved,h,analysis)
    if cache.read(claim) is not None:raise ValueError('Native OCR claim interrupted; no retry')
    if not python:return entity_projection(None,h,analysis)
    duration_ms=round(analysis['seconds']*1000)
    if not 0<duration_ms<=180000:return dict(source_sha256=h,status='outside_qualified_native_ocr_duration')
    if working_digest(meta)!=h:raise ValueError('Native OCR requires exact original video bytes')
    verified_source_digest(source,meta)
    cache.write(claim,dict(source_sha256=h,terminal_if_no_result='FAILED'))
    try:
        with tempfile.TemporaryDirectory() as temp:
            manifest=Path(temp)/'input.json';out=Path(temp)/'receipt.json'
            manifest.write_text(json.dumps([dict(n=0,path=str(source.resolve()),sha256=h,bounds=[[0,duration_ms]])]))
            subprocess.run([python,str(ROOT/'scripts/video_tools/entity_ocr.py'),'--manifest',str(manifest),'--out',str(out)],
                           check=True,capture_output=True,timeout=900)
            receipt=json.loads(out.read_bytes())
        verified_source_digest(source,meta)
        record=dict(source_sha256=h,source=0,receipt=receipt,receipt_sha256=checksum(encoded(receipt)))
        projection=entity_projection(record,h,analysis)
    except Exception:
        cache.write(key,dict(source_sha256=h,state='FAILED'))
        raise ValueError('Native OCR failed; no retry') from None
    cache.write(key,record)
    return projection


def calculate(path,kind):
    with tempfile.TemporaryDirectory() as tmp:
        if kind=='still':
            return analyze.still_analysis(path,tmp,detect_subjects=True)
        data=analyze.video_analysis(path,tmp,no_transcript=True,no_subjects=False,studio=True,perception_hook=perception.measure)
    if data.get('errors'):
        raise ValueError('Required source analysis tool failed')
    # The 15-fps analysis proxy may have a final padded frame. Clamp all
    # measured activity to the original, never grant extra editable time.
    seconds=data['seconds']
    for field in ('scenes','talk','dead'):
        data[field]=[[max(0,a),min(seconds,b)] for a,b in data[field] if max(0,a)<min(seconds,b)]
    data['text']=[r for r in data['text'] if 0<=r['at']<=seconds]
    return data


def method_of(record):
    """Which measuring method wrote this receipt."""
    if type(record.get('method')) is int:return record['method']
    data=record.get('analysis') or {}
    return 2 if record.get('kind')=='still' or 'camera_speed' in data and 'light' in data.get('sharp',{}) else 1


def attempts(digest):
    """The original name first, so every receipt already saved keeps working."""
    return [digest]+[f'{digest}.r{n}' for n in range(2,TRIES+2)]


def get_or_analyze(cache,path,meta,name):
    if Path(name).name!=name or path.is_symlink() or not path.is_file():
        raise ValueError('Invalid working source path')
    ident=identity(meta,name)
    verified_source_digest(path,meta)
    key=ident['sha256']
    failures=0
    for attempt in attempts(key):
        claim=cache.read(attempt+'.claim.json')
        previous=cache.read(attempt+'.json')
        if previous is None and claim is None:break
        if previous is not None and previous.get('state')=='COMPLETED':
            if (not claim or any(claim.get(k)!=v for k,v in ident.items())
                    or claim.get('claim_id')!=previous.get('claim_id')
                    or claim.get('terminal_if_no_result')!='FAILED'):
                raise ValueError('Source analysis receipt lacks exact claim')
            validate(previous,ident)
            if method_of(previous)>=METHOD:return previous,False
            continue   # an older method: keep it, and look for or make a current one
        failures+=1
        if failures>=TRIES:raise ValueError(f'Source analysis failed {failures} times; look at this original before trying again')
    else:
        raise ValueError('Source analysis has no attempt left for this original')
    claim=dict(ident,claim_id=uuid.uuid4().hex,terminal_if_no_result='FAILED',method=METHOD)
    cache.write(attempt+'.claim.json',claim)
    try:
        data=calculate(path,ident['kind'])
        verified_source_digest(path,meta)
        record=dict(ident,claim_id=claim['claim_id'],state='COMPLETED',analysis=data,method=METHOD,receipt_name=attempt+'.json',
                    analysis_sha256=checksum(encoded(data)))
        validate(record,ident)
    except Exception as exc:
        cache.write(attempt+'.json',dict(ident,claim_id=claim['claim_id'],state='FAILED',last_error='SOURCE_ANALYSIS_FAILED',why=type(exc).__name__,method=METHOD))
        raise ValueError('Source analysis failed: '+type(exc).__name__) from None
    cache.write(attempt+'.json',record)
    return record,True


def collect(media,mapping,cache):
    if not isinstance(mapping,dict) or not mapping:
        raise ValueError('No verified Studio sources')
    perception.reset_batch()
    records,new,reused={},0,0
    for name,meta in mapping.items():
        record,fresh=get_or_analyze(cache,media/name,meta,name)
        records[name]=record
        new+=int(fresh)
        reused+=int(not fresh)
    return records,new,reused


def load_manifest(path,staged):
    records=json.loads(Path(path).read_bytes())
    if set(records)!=set(staged):
        raise ValueError('Studio analysis source set mismatch')
    return {name:validate(records[name],identity(meta,name)) for name,meta in staged.items()}


def handoff_manifest(media,mapping,manifest='studio-analysis.json',labels='studio-labels.json'):
    """Bind the exact full cache receipts, label manifest and staged speech inputs.
    Only hashes and references are carried alongside the private Director evidence.
    No rereading footage pixels or additional inference.
    """
    manifest=Path(manifest); labels=Path(labels)
    raw=json.loads(manifest.read_bytes())
    if set(raw)!=set(mapping): raise ValueError('Studio analysis source set mismatch')
    refs={}
    for name,meta in mapping.items():
        data=validate(raw[name],identity(meta,name))
        source=Path(media)/name
        verified_source_digest(source,meta)
        row=dict(sha256=meta['sha256'],working_sha256=working_digest(meta),
                 receipt=raw[name].get('receipt_name',meta['sha256']+'.json'),claim_id=raw[name]['claim_id'],
                 analysis_sha256=raw[name]['analysis_sha256'],
                 object_candidates='measured' if 'subjects' in data else 'legacy_not_measured')
        if 'capture_clock' in meta:row['capture_clock_sha256']=checksum(encoded(meta['capture_clock']))
        for role,suffix in (('context_speech','.context-transcript.json'),('verified_speech','.transcript.json')):
            path=source.with_suffix(suffix)
            if path.is_file():
                row[role+'_sha256']=checksum(path.read_bytes())
        refs[name]=row
    result=dict(manifest_sha256=checksum(manifest.read_bytes()),
                labels_sha256=checksum(labels.read_bytes()),sources=refs)
    index_file=Path('studio-index-context.json')
    if index_file.is_file():
        index=json.loads(index_file.read_bytes())
        if set(index)!=set(mapping):raise ValueError('Context index source set mismatch')
        for name,row in index.items():
            if row.get('source_sha256')!=mapping[name]['sha256']:
                raise ValueError('Context index source identity mismatch')
            refs[name]['index_context_sha256']=checksum(encoded(row))
        result['index_context_sha256']=checksum(index_file.read_bytes())
    entity_file=Path('studio-entity-ocr.json')
    if entity_file.is_file():
        entity=json.loads(entity_file.read_bytes())
        if set(entity)!=set(mapping):raise ValueError('Native OCR source set mismatch')
        for name,row in entity.items():
            if row.get('source_sha256')!=mapping[name]['sha256']:raise ValueError('Native OCR context source changed')
            refs[name]['entity_ocr_context_sha256']=checksum(encoded(row))
        result['entity_ocr_context_sha256']=checksum(entity_file.read_bytes())
    speech_file=Path('studio-speech-references.json')
    if speech_file.is_file():
        speech=json.loads(speech_file.read_bytes())
        if set(speech)!=set(mapping): raise ValueError('Speech references source set mismatch')
        for name,entry in speech.items():
            if not isinstance(entry,dict) or set(entry)-{'context','caption'}:
                raise ValueError('Invalid speech reference scope')
            for scope,role,suffix in (('context','context_speech','.context-transcript.json'),('caption','verified_speech','.transcript.json')):
                side=Path(media)/name
                side=side.with_suffix(suffix)
                if (scope in entry)!=side.is_file():
                    raise ValueError('Speech sidecar or receipt reference missing')
                refs[name][role+'_status']='measured' if scope in entry else 'not_captured_for_scope'
                if scope not in entry: continue
                ref=entry[scope]
                if not isinstance(ref,dict) or not re.fullmatch(r'speech-[a-f0-9]{64}\.json',ref.get('receipt','')):
                    raise ValueError('Invalid speech receipt reference')
                payload=json.loads(side.read_bytes())
                if scope=='context':
                    if payload.get('sha256')!=mapping[name]['sha256']: raise ValueError('Speech context source changed')
                    segments=payload['segments']
                else:
                    segments=[{k:v for k,v in x.items() if k not in ('start','end')} for x in payload]
                if checksum(encoded(segments))!=ref.get('segments_sha256'):
                    raise ValueError('Speech sidecar data changed')
                refs[name][role+'_receipt']=ref
        result['speech_references_sha256']=checksum(speech_file.read_bytes())
    owner=os.environ.get('TF_OWNER_CONTEXT') if os.environ.get('TF_OWNER_BUNDLE') else None
    if owner: result['owner_context_sha256']=checksum(Path(owner).read_bytes())
    return result


def validate_handoff(handoff,media,mapping,manifest='studio-analysis.json',labels='studio-labels.json'):
    """Fail if any staged source or its native measurement summary disappears."""
    if not isinstance(handoff,dict) or handoff.get('binding')!=handoff_manifest(media,mapping,manifest,labels):
        raise ValueError('Source context binding missing or changed')
    evidence=handoff.get('evidence')
    if not isinstance(evidence,list) or any(not isinstance(row,dict) for row in evidence):
        raise ValueError('Director evidence missing')
    indexed={r.get('src'):r for r in evidence}
    if len(indexed)!=len(evidence) or set(indexed)!=set(mapping):
        raise ValueError('Director omitted or duplicated a staged source')
    raw=load_manifest(manifest,mapping)
    index_file=Path('studio-index-context.json')
    indexed_context=json.loads(index_file.read_bytes()) if index_file.is_file() else {}
    entity_file=Path('studio-entity-ocr.json')
    entity_context=json.loads(entity_file.read_bytes()) if entity_file.is_file() else {}
    label_doc=json.loads(Path(labels).read_bytes())
    if label_doc.get('version')!=1 or not isinstance(label_doc.get('labels'),dict):
        raise ValueError('Invalid source label manifest')
    label_rows=label_doc['labels']
    owner=os.environ.get('TF_OWNER_CONTEXT') if os.environ.get('TF_OWNER_BUNDLE') else None
    report=json.loads(Path(owner).read_bytes()) if owner else {}
    for name,meta in mapping.items():
        row=indexed[name]; kind=identity(meta,name)['kind']
        if row.get('digest')!=meta['sha256'] or row.get('kind')!=kind or row.get('technical_analysis')!=director_summary(raw[name],kind):
            raise ValueError('Director source measurement changed or omitted')
        if row.get('capture_clock')!=meta.get('capture_clock'):
            raise ValueError('Director capture clock changed or omitted')
        if kind=='video' and row.get('full_audio_activity')!=raw[name]['talk']:
            raise ValueError('Director full audio activity changed or omitted')
        if name in entity_context and row.get('entity_ocr_context')!=entity_context[name]:
            raise ValueError('Director native OCR evidence changed or omitted')
        if name in indexed_context and row.get('indexed_context')!=indexed_context[name]:
            raise ValueError('Director indexed context changed or omitted')
        label=meta.get('owner_review') if owner else None
        if label is None: label=label_rows.get(meta['sha256'],{})
        def visual_windows(windows):
            return [dict(start=w['start'],end=w['end'],use=w['use'],visual_candidate=w['visual_candidate'])
                    for w in windows or [] if 'visual_candidate' in w]
        if visual_windows(row.get('policy',{}).get('windows'))!=visual_windows(label.get('windows')):
            raise ValueError('Director timed visual candidate changed or omitted')
        for field,default in (('description',''),('objects',[]),('moments',[])):
            if row.get(field,default)!=label.get(field,default):
                raise ValueError('Director reviewed source context changed or omitted')
        if owner:
            expected={k:v for k,v in report[meta['sha256']].items() if k not in ('id','md5','source_scope','stage_label','speech_approval','indexed_context')}
            if row.get('analyzed_report')!=expected:
                raise ValueError('Director indexed source report changed or omitted')
        source=Path(media)/name
        context=source.with_suffix('.context-transcript.json')
        if context.is_file() and row.get('unattributed_speech_context')!=json.loads(context.read_bytes())['segments']:
            raise ValueError('Director speech context changed or omitted')
        caption=source.with_suffix('.transcript.json')
        if caption.is_file():
            expected=[{k:s[k] for k in ('start_ms','end_ms','text')} for s in json.loads(caption.read_bytes())]
            if row.get('verified_speech',[])!=expected:
                raise ValueError('Director approved speech changed or omitted')
    return True


def shot_context(plan,manifest,mapping,sources,*,apply=False):
    """One exact window into the complete immutable receipt and the existing index.
    Run after the compiler changes durations. Apply only a measured framing hint
    through the already selected B-motion path; never infer identity or effect seeds.
    """
    full=load_manifest(manifest,mapping)
    rows={s['src']:s for s in sources}
    binding=plan['source_context_handoff']['binding']['sources']
    track_cache={name:spatial_context.tracklets(data) for name,data in full.items() if 'seconds' in data}
    primary=plan['shots']
    secondary=[s['vfx']['secondary'] for s in primary if s.get('vfx',{}).get('secondary')]
    for shot_index,shot in enumerate(primary+secondary):
        name=shot.get('src')
        if not name:
            if any(shot is other for other in secondary):raise ValueError('Secondary shot has no source')
            if apply:shot['source_context_ref']={'status':'generated_graphic_no_source'}
            elif shot.get('source_context_ref')!={'status':'generated_graphic_no_source'}:raise ValueError('Graphic source context status missing')
            continue
        if name not in rows or name not in full:raise ValueError('Shot missing source context')
        src=rows[name]; data=full[name]; start=float(shot.get('at',0)) if src['kind']=='video' else 0
        end=start+float(shot.get('source_dur',shot['dur'])) if src['kind']=='video' else 0
        if src['kind']=='video' and not 0<=start<end<=data['seconds']+.051:
            raise ValueError('Shot context outside original')
        if any(shot is other for other in secondary):
            policy=src.get('policy',{})
            windows=policy.get('windows') or [dict(start=0,end=data['seconds'],use=policy.get('use'))]
            if (src['kind']!='video' or policy.get('subject')=='screen' or not any(w['start']<=start and end<=w['end'] and w['use']==shot.get('source_use') for w in windows)
                or any(start<c+1 and end>c for c in policy.get('sensitive_seconds',[]))):
                raise ValueError('Unreviewed VFX secondary source window')
        if src['kind']=='video':source_access.check_private(src,data,start,end)
        def inside(t):return start<=t<end if src['kind']=='video' else t==0
        def overlap(a,b):return a<end and b>start
        def window_indices(values):return [i for i,r in enumerate(values) if inside(r['at'])]
        refs=dict(source_sha256=src['digest'],working_sha256=binding[name]['working_sha256'],analysis_sha256=binding[name]['analysis_sha256'],
                  source_window_ms=[round(start*1000),round(end*1000)],
                  ocr_sample_indices=window_indices(data['text']),
                  object_sample_indices=window_indices(data.get('subjects',[])),
                  object_status='measured_candidates' if 'subjects' in data else 'legacy_not_measured',
                  index_moment_ids=[m['moment_id'] for m in src.get('indexed_context',{}).get('moments',[])
                                    if (type(m.get('end_ms')) is int and overlap(m['start_ms']/1000,m['end_ms']/1000))],
                  indexed_context_sha256=binding[name].get('index_context_sha256'),
                  capture_clock_sha256=binding[name].get('capture_clock_sha256'),
                  spatial_samples=[dict(data['subjects'][i],sample_index=i) for i in window_indices(data.get('subjects',[]))],
                  stream_metadata=data.get('stream_metadata',{}),
                  named_text_candidates=[dict(c,at_seconds=[t for t in c['at_seconds'] if inside(t)]) for c in entity_ocr.saved_word_candidates(data['text']) if any(inside(t) for t in c['at_seconds'])])
        if src['kind']=='video':
            from context_vfx import overlapping_speech as heard
            refs['evidence_moments']=evidence.near(src,start,end)
            refs['evidence_events']=evidence.happening(src,start,end,leads=True)
            refs['open_questions']=[q for q in src.get('open_questions',[]) if overlap(q['window_ms'][0]/1000,q['window_ms'][1]/1000)]
            refs['suitability']=suitability.profile(data,start,end,speech=heard(src,start,end))
            refs['visual_context']=spatial_context.context(data,round(start*1000),round(end*1000),src=src,all_tracks=track_cache[name])
            from context_vfx import portrait_stream
            static=(shot.get('camera')=='static' and portrait_stream(refs) and
                    not shot.get('owner_screen') and not shot.get('screen_crop') and not shot.get('captions') and
                    src.get('policy',{}).get('subject')!='screen' and shot.get('speed_ramp') in (None,'none') and
                    abs(shot.get('source_dur',shot['dur'])-shot['dur'])<.001)
            refs['native_plane_geometry']='full_frame_static_portrait_candidate' if static else 'unqualified_shot_geometry'
            refs['scene_indices']=[i for i,(a,b) in enumerate(data['scenes']) if overlap(a,b)]
            refs['audio_activity_indices']=[i for i,(a,b) in enumerate(data['talk']) if overlap(a,b)]
            refs['inactive_indices']=[i for i,(a,b) in enumerate(data['dead']) if overlap(a,b)]
            refs['sharpness_indices']=[i for i in range(len(data['sharp']['series'])) if inside(i/2)]
        refs['native_ocr_hints']=[h for h in src.get('entity_ocr_context',{}).get('verified_ocr_hints',[]) if inside(h['at_ms']/1000)]
        refs['native_ocr_geometry']=[g for g in src.get('entity_ocr_context',{}).get('verified_geometry',[]) if inside(g['at_ms']/1000)]
        refs['entity_ocr_context_sha256']=binding[name].get('entity_ocr_context_sha256')
        refs['speech_receipts']={k:v for k,v in binding[name].items() if k.endswith('_speech_receipt')}
        # Candidate geometry can guide an existing photographic crop. It cannot
        # decide what the object is. Require one stable, high-confidence candidate
        # per sample, no label changes, no large jumps; preserve owner choices.
        pts=[]
        for i in refs['object_sample_indices']:
            held=evidence.held_label(src,data['subjects'][refs['object_sample_indices'][0]]['at'],data['subjects'][refs['object_sample_indices'][-1]]['at']) if src['kind']=='video' else None
            boxes=[b for b in data['subjects'][i]['detections'] if b['confidence']>=.75 and (held is None or b['label']==held)]
            if len(boxes)!=1:pts=[];break
            pts.append(boxes[0])
        if (len(pts)>=2 and len({b['label'] for b in pts})==1
                and max(b['x'] for b in pts)-min(b['x'] for b in pts)<=.18
                and max(b['y'] for b in pts)-min(b['y'] for b in pts)<=.18):
            refs['framing_candidate']=[round(sum(b[k] for b in pts)/len(pts),4) for k in ('x','y')]
        if apply:
            shot['source_context_ref']=refs
            # Candidate geometry can aid a specific emphasis, not decide what the
            # viewer should look at in a calm, place, speech or evidentiary beat.
            from context_vfx import intent,timed_object_match,words_over
            meaning=intent(plan,shot,shot_index if shot_index<len(primary) else -1,src)
            if (meaning['effect']=='emphasis' and meaning['context_role']=='inspection' and shot.get('camera')!='static' and refs.get('framing_candidate') and pts and not words_over(src,start,end) and timed_object_match(src,pts[0]['label'],data['subjects'][refs['object_sample_indices'][0]]['at'],data['subjects'][refs['object_sample_indices'][-1]]['at']) and not shot.get('focal') and not shot.get('vfx')
                and not src.get('policy',{}).get('owner_review') and src.get('policy',{}).get('subject')!='screen'
                and (plan.get('motion')=='b' or 'output_frames' in shot or 'profile_grade' in shot)
                and shot.get('piece') in ('footage','tag','callout','reveal')):
                shot['focal']=refs['framing_candidate']
                shot['context_framing']='stable_candidate_geometry_only'
            if src['kind']=='video' and shot.get('piece') in evidence.TEXT_BANDS and not shot.get('pos') and not shot.get('captions'):
                from context_vfx import portrait_stream
                held=evidence.held_label(src,data['subjects'][refs['object_sample_indices'][0]]['at'],data['subjects'][refs['object_sample_indices'][-1]]['at']) if refs['object_sample_indices'] else None
                side=evidence.clear_side(data,held,start,end,shot['piece']) if portrait_stream(refs) else None
                if side:shot['pos']=shot['context_text_side']=side
        else:
            if shot.get('context_text_side') and shot.get('pos')!=shot['context_text_side']:raise ValueError('Context-derived text position changed')
            if shot.get('source_context_ref')!=refs:raise ValueError('Shot context reference changed or omitted')
            if shot.get('context_framing') and shot.get('focal')!=refs.get('framing_candidate'):
                raise ValueError('Context-derived framing changed')
    return True


def director_summary(data,kind):
    """Only measurements and OCR locations go to the Director, not OCR text
    or contact-sheet bytes in the prompt. A measurement never grants clearance."""
    rows=data.get('subjects')
    if rows is None:
        context=dict(status='legacy_not_measured',samples=[])
    else:
        # Sample across the whole source, not only its first 24 seconds. Keep
        # full receipt data for scoped effect preparation; limit the model packet.
        indices=sorted({round(i*(len(rows)-1)/47) for i in range(48)}) if len(rows)>48 else range(len(rows))
        context=dict(status='candidates_only',total_samples=len(rows),included_samples=len(indices),samples=[dict(at=rows[i]['at'],detections=rows[i]['detections'][:3]) for i in indices])
    named_text=entity_ocr.saved_word_candidates(data['text'])
    context['interpretation']='Detector guesses, not verified object identity or absence. Reconcile with reviewed description, moments and actual contact sheet. Never use a prediction alone for brand, action, privacy, price or narrative fact. Only the deterministic adapter can select a stable geometry candidate subject to independent tracking/mask/visibility checks.'
    if kind=='video':
        return dict(stream_metadata=data.get('stream_metadata',{'status':'legacy_not_measured'}),scene_ranges=data['scenes'][:48],audio_activity=data['talk'][:48],
                    visual_context=spatial_context.context(data,compact=True),
                    evidence_moments=evidence.moments(data),object_views=evidence.object_views(data),
                    light=(data['sharp'].get('light') or [])[:240],camera_motion=evidence.camera_states(data),readable_prices=(data.get('price_text') or [])[:48],
                    inactive_ranges=data['dead'][:48],ocr_candidate_seconds=[r['at'] for r in data['text'][:48]],named_text_candidates=named_text,object_candidates=context)
    return dict(width=data['width'],height=data['height'],sharp_score=data['sharp_score'],
                ocr_candidate=bool(data['text']),named_text_candidates=named_text,object_candidates=context)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--media',type=Path,default=Path('media'))
    parser.add_argument('--manifest',type=Path,default=Path('studio-inputs.json'))
    parser.add_argument('--output',type=Path,default=Path('studio-analysis.json'))
    parser.add_argument('--cache',default=CACHE,help='Private production receipt store or isolated local test backend')
    parser.add_argument('--import-entity-ocr',type=Path,help='Import an already completed #374 native OCR receipt; no analysis')
    parser.add_argument('--check-tools',action='store_true',help='Read-only readiness check; never open media or claim receipts')
    parser.add_argument('--with-vfx',action='store_true',help='Also verify the registered private Blender/Canvas/model library')
    args=parser.parse_args()
    if args.import_entity_ocr:
        new=import_entity_ocr(Cache(args.cache),json.loads(args.import_entity_ocr.read_bytes()))
        print(f'COMPLETED native OCR receipt import: {new} new')
        return
    if args.check_tools:
        check_tools(args.with_vfx)
        print('COMPLETED Studio dependency and asset preflight')
        return
    if args.with_vfx: parser.error('--with-vfx requires --check-tools')
    if args.output.exists():
        raise SystemExit('FAILED source analysis: output already exists')
    try:
        check_tools()
        mapping=json.loads(args.manifest.read_bytes())
        cache=Cache(args.cache)
        records,new,reused=collect(args.media,mapping,cache)
        labels=json.loads(Path('studio-labels.json').read_bytes())['labels']
        entities={name:collect_entity_ocr(cache,args.media/name,meta,records[name]['analysis'],
                     screen=(labels.get(meta['sha256'],{}).get('subject')=='screen' or
                             meta.get('owner_review',{}).get('use') in ('private','research','buyer_message','account_check','automation')),
                     python=os.environ.get('TF_ENTITY_OCR_PYTHON'))
                  for name,meta in mapping.items()}
        with Path('studio-entity-ocr.json').open('xb') as out:out.write(encoded(entities))
        with args.output.open('xb') as out:
            out.write(encoded(records))
        print(f'COMPLETED source analysis: {new} new, {reused} reused')
    except Exception:
        raise SystemExit('FAILED source analysis: missing, changed or terminal source receipt') from None


if __name__=='__main__':
    main()
