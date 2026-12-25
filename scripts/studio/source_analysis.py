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
from video_tools import analyze

VERSION=1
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
    if with_vfx:
        from effects_library import root_from_env
        from external_vfx import lock,verified
        library=root_from_env()
        for name in lock()['files']:
            verified(library/'external',name)
        for name in ('node','blender'):
            if not shutil.which(name):
                raise ValueError('Required Studio VFX executable unavailable: '+name)
        subprocess.run(['blender','--version'],check=True,capture_output=True,timeout=15)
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


def calculate(path,kind):
    with tempfile.TemporaryDirectory() as tmp:
        if kind=='still':
            return analyze.still_analysis(path,tmp,detect_subjects=True)
        data=analyze.video_analysis(path,tmp,no_transcript=True,no_subjects=False,studio=True)
    if data.get('errors'):
        raise ValueError('Required source analysis tool failed')
    # The 15-fps analysis proxy may have a final padded frame. Clamp all
    # measured activity to the original, never grant extra editable time.
    seconds=data['seconds']
    for field in ('scenes','talk','dead'):
        data[field]=[[max(0,a),min(seconds,b)] for a,b in data[field] if max(0,a)<min(seconds,b)]
    data['text']=[r for r in data['text'] if 0<=r['at']<=seconds]
    return data


def get_or_analyze(cache,path,meta,name):
    if Path(name).name!=name or path.is_symlink() or not path.is_file():
        raise ValueError('Invalid working source path')
    ident=identity(meta,name)
    verified_source_digest(path,meta)
    key=ident['sha256']
    claim_name=key+'.claim.json'
    result_name=key+'.json'
    claim=cache.read(claim_name)
    previous=cache.read(result_name)
    if previous is not None:
        if (not claim or any(claim.get(k)!=v for k,v in ident.items())
                or claim.get('claim_id')!=previous.get('claim_id')
                or claim.get('terminal_if_no_result')!='FAILED'):
            raise ValueError('Source analysis receipt lacks exact claim')
        validate(previous,ident)
        return previous,False
    if claim is not None:
        raise ValueError('Source analysis previously failed or was interrupted')
    claim=dict(ident,claim_id=uuid.uuid4().hex,terminal_if_no_result='FAILED')
    cache.write(claim_name,claim)
    try:
        data=calculate(path,ident['kind'])
        verified_source_digest(path,meta)
        record=dict(ident,claim_id=claim['claim_id'],state='COMPLETED',analysis=data,
                    analysis_sha256=checksum(encoded(data)))
        validate(record,ident)
    except Exception:
        cache.write(result_name,dict(ident,claim_id=claim['claim_id'],state='FAILED',last_error='SOURCE_ANALYSIS_FAILED'))
        raise ValueError('Source analysis failed; no retry') from None
    cache.write(result_name,record)
    return record,True


def collect(media,mapping,cache):
    if not isinstance(mapping,dict) or not mapping:
        raise ValueError('No verified Studio sources')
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
                 receipt=meta['sha256']+'.json',claim_id=raw[name]['claim_id'],
                 analysis_sha256=raw[name]['analysis_sha256'],
                 object_candidates='measured' if 'subjects' in data else 'legacy_not_measured')
        for role,suffix in (('context_speech','.context-transcript.json'),('verified_speech','.transcript.json')):
            path=source.with_suffix(suffix)
            if path.is_file():
                row[role+'_sha256']=checksum(path.read_bytes())
        refs[name]=row
    result=dict(manifest_sha256=checksum(manifest.read_bytes()),
                labels_sha256=checksum(labels.read_bytes()),sources=refs)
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
        label=meta.get('owner_review') if owner else None
        if label is None: label=label_rows.get(meta['sha256'],{})
        for field,default in (('description',''),('objects',[]),('moments',[])):
            if row.get(field,default)!=label.get(field,default):
                raise ValueError('Director reviewed source context changed or omitted')
        if owner:
            expected={k:v for k,v in report[meta['sha256']].items() if k not in ('id','md5','source_scope','stage_label','speech_approval')}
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
        context=dict(status='candidates_only',samples=[dict(at=rows[i]['at'],detections=rows[i]['detections'][:3]) for i in indices])
    context['interpretation']='Detector guesses, not verified object identity or absence. Reconcile with reviewed description, moments and actual contact sheet. Never use a prediction alone for brand, action, privacy, price, narrative fact or automatic VFX seed.'
    if kind=='video':
        return dict(scene_ranges=data['scenes'][:48],audio_activity=data['talk'][:48],
                    inactive_ranges=data['dead'][:48],ocr_candidate_seconds=[r['at'] for r in data['text'][:48]],object_candidates=context)
    return dict(width=data['width'],height=data['height'],sharp_score=data['sharp_score'],
                ocr_candidate=bool(data['text']),object_candidates=context)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--media',type=Path,default=Path('media'))
    parser.add_argument('--manifest',type=Path,default=Path('studio-inputs.json'))
    parser.add_argument('--output',type=Path,default=Path('studio-analysis.json'))
    parser.add_argument('--cache',default=CACHE,help='Private production receipt store or isolated local test backend')
    parser.add_argument('--check-tools',action='store_true',help='Read-only readiness check; never open media or claim receipts')
    parser.add_argument('--with-vfx',action='store_true',help='Also verify the registered private Blender/Canvas/model library')
    args=parser.parse_args()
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
        records,new,reused=collect(args.media,mapping,Cache(args.cache))
        with args.output.open('xb') as out:
            out.write(encoded(records))
        print(f'COMPLETED source analysis: {new} new, {reused} reused')
    except Exception:
        raise SystemExit('FAILED source analysis: missing, changed or terminal source receipt') from None


if __name__=='__main__':
    main()
