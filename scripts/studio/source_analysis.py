"""Verified Studio source adapter for the existing local video tools.

One immutable result per original in the private pipeline receipt store.
An interrupted claim is terminal FAILED; no rerun, no model, no publishing.
"""
import argparse
import base64
import hashlib
import io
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


def calculate(path,kind):
    with tempfile.TemporaryDirectory() as tmp:
        if kind=='still':
            return analyze.still_analysis(path,tmp)
        data=analyze.video_analysis(path,tmp,no_transcript=True,no_subjects=True,studio=True)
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


def director_summary(data,kind):
    """Only measurements and OCR locations go to the Director, not OCR text
    or contact-sheet bytes in the prompt. A measurement never grants clearance."""
    if kind=='video':
        return dict(scene_ranges=data['scenes'][:48],audio_activity=data['talk'][:48],
                    inactive_ranges=data['dead'][:48],ocr_candidate_seconds=[r['at'] for r in data['text'][:48]])
    return dict(width=data['width'],height=data['height'],sharp_score=data['sharp_score'],
                ocr_candidate=bool(data['text']))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--media',type=Path,default=Path('media'))
    parser.add_argument('--manifest',type=Path,default=Path('studio-inputs.json'))
    parser.add_argument('--output',type=Path,default=Path('studio-analysis.json'))
    parser.add_argument('--cache',default=CACHE,help='Private production receipt store or isolated local test backend')
    args=parser.parse_args()
    if args.output.exists():
        raise SystemExit('FAILED source analysis: output already exists')
    try:
        mapping=json.loads(args.manifest.read_bytes())
        records,new,reused=collect(args.media,mapping,Cache(args.cache))
        with args.output.open('xb') as out:
            out.write(encoded(records))
        print(f'COMPLETED source analysis: {new} new, {reused} reused')
    except Exception:
        raise SystemExit('FAILED source analysis: missing, changed or terminal source receipt') from None


if __name__=='__main__':
    main()
