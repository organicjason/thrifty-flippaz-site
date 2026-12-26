"""Pinned third-party analysis/asset providers for the existing Studio VFX bridge.

No model network access at render time; optional private receipt transport only. Explicit install populates the verified private library;
real, camera-transformed Studio frames are analyzed once per exact shot;
configured private cache transport preserves exact measurement bytes between runs.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

import cv2
import numpy as np
from PIL import Image

from motion import F, FPS, to_frames

HERE = Path(__file__).resolve().parent
LOCK = HERE / 'external_vfx_assets.json'
SIZE = (270, 480)
MAX_FRAMES = F(48)   # two seconds


def hash_file(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def lock():
    return json.loads(LOCK.read_text())


def cache_root():
    from effects_library import root_from_env
    return root_from_env() / 'external'


def verified(root, asset):
    item = lock()['files'][asset]
    p = Path(root) / asset
    if not p.is_file() or hash_file(p) != item['sha256']:
        raise ValueError(f'External VFX asset absent or changed: {asset}; run external_vfx.py install')
    return p


def install(root, *, source=None, groups=None):
    """Explicit, idempotent import; no paid service or unpinned redirect substitution."""
    root = Path(root).resolve()
    for name, item in lock()['files'].items():
        if groups and item['group'] not in groups:
            continue
        dst = root / name
        if dst.exists():
            verified(root, name)
            continue
        print(f'Provisioning pinned external VFX asset: {name}', flush=True)
        dst.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=dst.parent, delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            if source:
                shutil.copyfile(Path(source) / name, temp)
            else:
                req = urllib.request.Request(item['url'], headers={'User-Agent':'ThriftyFlippaz-Studio/1.0 (private asset cache)'})
                with urllib.request.urlopen(req, timeout=120) as stream, temp.open('wb') as f:
                    shutil.copyfileobj(stream, f)
            if temp.stat().st_size != item['bytes'] or hash_file(temp) != item['sha256']:
                raise ValueError(f'Asset integrity failure: {name}')
            temp.replace(dst)
            print(f'Verified pinned external VFX asset: {name}', flush=True)
        finally:
            temp.unlink(missing_ok=True)
    return root


def unpack(root, name):
    """Extract only verified official immutable archive into one private cache."""
    source = verified(root, name)
    dest = Path(root) / 'unpacked' / lock()['files'][name]['sha256']
    marker = dest / '.complete'
    if marker.is_file():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / 'tree'; stage.mkdir()
        if name.endswith('.tar.gz'):
            with tarfile.open(source) as tar:
                tar.extractall(stage, filter='data')
        else:
            with zipfile.ZipFile(source) as z:
                for member in z.infolist():
                    p = Path(member.filename)
                    if p.is_absolute() or '..' in p.parts:
                        raise ValueError('Unsafe asset archive path')
                z.extractall(stage)
        (stage / '.complete').touch()
        stage.rename(dest)
    return dest


def source_path(root, name):
    p = unpack(root, name)
    children = [d for d in p.iterdir() if d.is_dir()]
    if len(children) != 1:
        raise ValueError(f'Expected one upstream directory: {name}')
    return children[0]


def add_import_path(path):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


def cpu():
    os.environ['HF_HUB_OFFLINE']='1'
    os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
    os.environ['TRANSFORMERS_OFFLINE']='1'
    os.environ['DO_NOT_TRACK']='1'
    import torch
    torch.set_num_threads(min(4, os.cpu_count() or 1))
    return torch


def segment(root, frames, point, size=SIZE, soft=False):
    cpu()
    add_import_path(source_path(root,'upstream/sam2.tar.gz'))
    add_import_path(HERE.parent / 'video_tools')
    from sam_provider import sam_masks
    return np.stack([np.asarray(m) for m in sam_masks(
        [Image.fromarray(f) for f in frames], point,
        checkpoint=verified(root,'models/sam2.1_hiera_tiny.pt'),
        size=size, output_size=size, strict=True, soft=soft)])


def track(root, frames, points, size=256):
    """TAPIR initialises at 256 and, given a larger input, refines at that resolution."""
    torch=cpu()
    add_import_path(source_path(root,'upstream/tapnet.tar.gz'))
    from tapnet.torch.tapir_model import TAPIR
    model=TAPIR(pyramid_level=0,extra_convs=False).eval()
    model.load_state_dict(torch.load(verified(root,'models/tapir_checkpoint_panning.pt'),map_location='cpu',weights_only=True))
    video=torch.from_numpy(np.stack([cv2.resize(f,(size,size),interpolation=cv2.INTER_AREA) for f in frames])).float()[None]/127.5-1
    queries=torch.tensor([[[0,y*size,x*size] for x,y in points]],dtype=torch.float32)
    with torch.inference_mode():
        out=model(video,queries)
        xy=out['tracks'][0].cpu().numpy()/size
        visible=((1-out['occlusion'][0].sigmoid())*(1-out['expected_dist'][0].sigmoid())>.5).cpu().numpy()
    return xy.astype(np.float32), visible


def stabilize(xy, visible, limit_px):
    """Zero-lag smoothing inside each unbroken visible run, measured in delivery pixels.
    A frame that jumps further than the limit from its own path is withheld, not smoothed over."""
    delivery=np.array([1080,1920],np.float32)
    out=xy.copy();seen=visible.copy();residuals=[]
    kernel=np.array([-3,12,17,12,-3],np.float32)/35       # quadratic Savitzky-Golay, 5 frames
    for p in range(len(xy)):
        # Median first: one bad frame must not bend the path it is judged against.
        i=0;n=len(xy[p])
        while i<n:
            if not visible[p,i]:i+=1;continue
            j=i
            while j<n and visible[p,j]:j+=1
            if j-i>=5:
                run=xy[p,i:j]
                pad=np.pad(run,((2,2),(0,0)),mode='reflect',reflect_type='odd')
                median=np.median(np.stack([pad[k:k+len(run)] for k in range(5)]),axis=0)
                jump=np.linalg.norm((run-median)*delivery,axis=1)
                bad=jump>limit_px
                clean=np.where(bad[:,None],median,run)
                pad=np.pad(clean,((2,2),(0,0)),mode='reflect',reflect_type='odd')
                smooth=sum(kernel[k]*pad[k:k+len(run)] for k in range(5))
                residuals.extend(np.linalg.norm((clean-smooth)*delivery,axis=1)[~bad])
                out[p,i:j]=smooth;seen[p,i:j]=~bad
            i=j
    return out.astype(np.float32),seen,dict(rms_jitter_px=round(float(np.sqrt(np.mean(np.square(residuals)))),3) if residuals else None,
                                             withheld_frames=int((visible&~seen).sum()),pixel_space='1080x1920 delivery')


def depth(root, frames, provider, input_size=224):
    torch=cpu()
    if provider=='depth-anything-v2-small':
        from transformers import AutoImageProcessor, AutoModelForDepthEstimation
        model_dir=verified(root,'models/depth-anything-v2-small-hf/config.json').parent
        for name in ('preprocessor_config.json','model.safetensors'):
            verified(root,'models/depth-anything-v2-small-hf/'+name)
        processor=AutoImageProcessor.from_pretrained(model_dir,local_files_only=True,use_fast=False)
        model=AutoModelForDepthEstimation.from_pretrained(model_dir,local_files_only=True).eval()
        depths=[]
        with torch.inference_mode():
            for f in frames:
                p=model(**processor(images=Image.fromarray(f),return_tensors='pt')).predicted_depth
                depths.append(torch.nn.functional.interpolate(p[:,None],size=SIZE[::-1],mode='bilinear',align_corners=False)[0,0].numpy())
        return np.asarray(depths,dtype=np.float32)
    if provider=='video-depth-anything-small':
        add_import_path(source_path(root,'upstream/video-depth.tar.gz'))
        from video_depth_anything.video_depth import VideoDepthAnything
        model=VideoDepthAnything(encoder='vits',features=64,out_channels=[48,96,192,384]).eval()
        model.load_state_dict(torch.load(verified(root,'models/video_depth_anything_vits.pth'),map_location='cpu',weights_only=True),strict=True)
        depths,_=model.infer_video_depth(np.asarray(frames),FPS,input_size=input_size,device='cpu',fp32=True)
        depths=[cv2.resize(d,SIZE,interpolation=cv2.INTER_AREA) if d.shape!=SIZE[::-1] else d for d in np.asarray(depths,dtype=np.float32)]
        return np.asarray(depths,dtype=np.float32)
    raise ValueError('Unknown depth provider')


def cutout(root, frame):
    """Fail closed: downloaded BiRefNet weight is catalogued but not qualified."""
    raise RuntimeError('BiRefNet preview is disabled: ONNX runtime attempted unexpected network egress even with telemetry disabled; qualify in a network-isolated runtime first')


def point(value):
    return (isinstance(value,list) and len(value)==2 and
            all(type(v) in (int,float) and np.isfinite(v) and 0<=v<=1 for v in value))


def frame_window(spec,frames):
    """A bounded measurement inside an exact compiled shot. Same output frame clock."""
    window=spec.get('frame_window',[0,frames])
    if (not isinstance(window,list) or len(window)!=2 or any(type(x) is not int for x in window)
            or not 0<=window[0]<window[1]<=frames or window[1]-window[0]>MAX_FRAMES):
        raise ValueError(f'External VFX analysis requires up to {MAX_FRAMES} exact frames')
    return tuple(window)


def validate(spec, frames):
    if not isinstance(spec,dict) or not spec or set(spec)-{'mask_point','track_points','depth_provider','focus_point','focus_strength','holdout','frame_window','focus_track_point','protect_subject','focus_fade_frames'}:
        raise ValueError('Invalid explicit external VFX controls')
    start,end=frame_window(spec,frames)
    if 'focus_fade_frames' in spec and (type(spec['focus_fade_frames']) is not int or not 0<=spec['focus_fade_frames']<=min(F(12),(end-start)//2)):
        raise ValueError('Invalid focus fade')
    if 'mask_point' in spec and not point(spec['mask_point']):
        raise ValueError('SAM2 needs a normalized point on the first rendered frame')
    if spec.get('holdout') and 'mask_point' not in spec:
        raise ValueError('Foreground holdout requires a SAM2 point')
    if 'track_points' in spec and (not isinstance(spec['track_points'],list) or not 1<=len(spec['track_points'])<=8 or not all(point(p) for p in spec['track_points'])):
        raise ValueError('TAPIR requires 1–8 reviewed normalized points')
    if 'depth_provider' in spec:
        if spec['depth_provider'] not in ('depth-anything-v2-small','video-depth-anything-small') or not point(spec.get('focus_point')):
            raise ValueError('Depth focus requires one supported small model and a normalized focus point')
        s=spec.get('focus_strength',.6)
        if type(s) not in (float,int) or not 0<=s<=1:
            raise ValueError('Invalid focus strength')
        if 'focus_track_point' in spec and (type(spec['focus_track_point']) is not int or not 0<=spec['focus_track_point']<len(spec.get('track_points',[]))):
            raise ValueError('Focus needs a registered TAPIR query')
        if spec.get('protect_subject') and ('mask_point' not in spec or 'focus_track_point' not in spec):
            raise ValueError('Subject protection requires SAM2 and TAPIR')
    elif any(k in spec for k in ('focus_point','focus_strength','focus_track_point','protect_subject','focus_fade_frames')):
        raise ValueError('Focus parameters require a depth provider')


class PrivateMeasurements:
    """Exact-key persistence through Studio's existing private Drive credential.

    Never read unrelated spatial observations or overwrite a prior claim. The
    existing serialized production workflow remains the sole remote writer.
    """
    def __init__(self, remote, key):
        from source_analysis import Cache
        self.command=Cache.command
        self.root=remote.rstrip('/')
        self.command('mkdir',self.root)
        listing=json.loads(self.command('lsjson',self.root,'--files-only','--include',key+'.*'))
        self.names={r['Name'] for r in listing}
        if len(self.names)!=len(listing):raise ValueError('Ambiguous private spatial receipts')
    def restore(self,path):
        if path.name not in self.names:return False
        path.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as td:
            local=Path(td)/path.name
            self.command('copyto',self.root+'/'+path.name,str(local),'--checksum')
            if path.exists():
                if hash_file(local)!=hash_file(path):raise ValueError('Private spatial cache conflict')
            else:local.replace(path)
        return True
    def publish(self,path):
        if path.name in self.names:
            self.restore(path)
            return
        self.command('copyto',str(path),self.root+'/'+path.name,'--immutable','--checksum')
        self.names.add(path.name)
        self.restore(path)


def prepare(shot, media, renderer, receipt=None, profile=None):
    """Analyze Studio's own camera-transformed source frames, never a mismatched crop."""
    from effects_library import quality_profile
    quality=(profile or quality_profile())['analysis'];plate=tuple(quality['plate'])
    spec=shot['vfx']['analysis']
    base={k:v for k,v in shot.items() if k not in ('vfx','source_context_ref','context_framing','vfx_analysis_receipt','vfx_geometry_trace','context_vfx_decision','vfx_geometry_receipt','vfx_execution')}
    total=to_frames(renderer.shot_duration(base))
    validate(spec,total)
    lo,hi=frame_window(spec,total);n=hi-lo
    root=cache_root()
    path=Path(media)/base['src']
    working_hash=hash_file(path)
    if shot.get('source_context_ref') and shot['source_context_ref'].get('working_sha256')!=working_hash:
        raise ValueError('VFX working source context changed')
    identity={'quality':quality,'source':working_hash,'shot':base,'analysis':{k:spec[k] for k in ('mask_point','track_points','depth_provider','frame_window') if k in spec},
        'registry':hash_file(LOCK),'provider':hash_file(__file__),'tonemap':getattr(renderer,'TONEMAP',None),
        'renderer':hash_file(renderer.__file__),'motion':hash_file(HERE/'motion.py')}
    def cache_key(value):return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()
    key=cache_key(identity)
    dest=root/'analysis'/f'{key}.npz'
    # Receipt-only renderer revisions leave every legacy full-window measurement
    # unchanged. Reuse only the exact known identities, never search by filename.
    remote=os.environ.get('TF_VFX_CACHE_REMOTE')
    private=PrivateMeasurements(remote,key) if remote else None
    if 'frame_window' not in spec and identity['renderer'] in (
            'f38a3c986cf6eda1ea283ae0f8d43b9095a6841fe7e1504c2d400070ccbc5509',
            'd714bb11bf4a4eeaf1ecdb7b3ae068e40ffec534e678b3401ae982b411c8a9dc',
            '25e8a4366be537b375aca8408c2e1abd485659b52d770c5752f7765a125cb877'):
        for provider,renderer_sha in (
            ('289937f560cd4124718197499f3759775179fcae6217e47a0ad724826be1083e','d714bb11bf4a4eeaf1ecdb7b3ae068e40ffec534e678b3401ae982b411c8a9dc'),
            ('2d442fad7539ec2d041b66f6e0e595baaa159a6d856d88c142fd660cecaf52c5','f38a3c986cf6eda1ea283ae0f8d43b9095a6841fe7e1504c2d400070ccbc5509')):
            if dest.exists() or (private and private.names):break
            legacy_key=cache_key(dict(identity,provider=provider,renderer=renderer_sha))
            legacy_dest=root/'analysis'/f'{legacy_key}.npz'
            legacy_remote=PrivateMeasurements(remote,legacy_key) if remote else None
            if legacy_dest.exists() or legacy_dest.with_suffix('.claim.json').exists() or (legacy_remote and legacy_remote.names):
                dest=legacy_dest;key=legacy_key;private=legacy_remote;break
    def validate_results(out):
        expected={}
        if 'mask_point' in spec: expected['mask']=(n,*plate[::-1])
        if 'track_points' in spec:
            expected['tracks']=(len(spec['track_points']),n,2)
            expected['visible']=(len(spec['track_points']),n)
        if 'depth_provider' in spec: expected['depth']=(n,*SIZE[::-1])
        if set(out)!=set(expected):raise ValueError('Incomplete cached external VFX analysis')
        for name,shape in expected.items():
            if out[name].shape!=shape or not np.isfinite(out[name]).all():
                raise ValueError(f'Invalid shape or values for {name}')
        return out
    index=dest.with_suffix('.json')
    claim=dest.with_suffix('.claim.json')
    if private:
        # Incomplete remote claims are terminal, including missing receipt bytes.
        found=[private.restore(p) for p in (claim,dest,index)]
        if any(found) and not all(found):
            raise ValueError('Incomplete private spatial analysis; no repeat')
    def recorded(out):
        record=dict(key=key,sha256=hash_file(dest),source_sha256=working_hash,frames=n,
                    coordinate_space=f'exact Studio rendered plate / {plate[0]}x{plate[1]} / {FPS}fps',quality=quality,
                    fields=sorted(out),state='COMPLETED')
        if 'frame_window' in spec:record['frame_window']=[lo,hi]
        if index.exists():
            if json.loads(index.read_bytes())!=record:raise ValueError('VFX receipt changed')
        else:
            with index.open('x') as f:json.dump(record,f,sort_keys=True)
        if private:
            if not claim.exists():
                # Existing validated local measurements can be adopted once.
                with claim.open('x') as f:json.dump(dict(key=key,source_sha256=working_hash,state='CLAIMED'),f)
            for p in (claim,dest,index):private.publish(p)
        if receipt is not None:receipt.update(record)
        return out
    if dest.is_file():
        with np.load(dest,allow_pickle=False) as f:out=validate_results({k:f[k] for k in f.files})
        return recorded(out)
    dest.parent.mkdir(parents=True,exist_ok=True)
    if index.exists():raise ValueError('VFX receipt missing cached measurements')
    # A lost or interrupted dense analysis is terminal, not another silent pass.
    with claim.open('x') as f:json.dump(dict(key=key,source_sha256=working_hash,state='CLAIMED'),f)
    if private:private.publish(claim)
    from itertools import islice
    iterator=renderer.shot_frames_b(base,media)
    try:frames=np.stack([f if f.shape[:2]==plate[::-1] else cv2.resize(f,plate,interpolation=cv2.INTER_AREA) for f in islice(iterator,lo,hi)])
    finally:
        if hasattr(iterator,'close'):iterator.close()
    if len(frames)!=n:
        raise ValueError('Unexpected Studio source frame count')
    out={}
    if 'mask_point' in spec: out['mask']=segment(root,frames,spec['mask_point'],plate,soft=True)
    if 'track_points' in spec: out['tracks'],out['visible']=track(root,frames,spec['track_points'],quality['tapir'])
    if 'depth_provider' in spec:
        # Depth only drives a soft defocus; SAM2 supplies the subject edge at delivery size.
        half=np.stack([cv2.resize(f,(540,960),interpolation=cv2.INTER_AREA) for f in frames]) if plate[0]>540 else frames
        out['depth']=depth(root,half,spec['depth_provider'],quality['video_depth'])
    validate_results(out)
    with tempfile.NamedTemporaryFile(dir=dest.parent,suffix='.npz',delete=False) as f: tmp=Path(f.name)
    try:
        np.savez_compressed(tmp,**out)
        tmp.replace(dest)
    finally: tmp.unlink(missing_ok=True)
    return recorded(out)


def validate_receipt(record):
    """Verify the saved private measurement bytes, without decoding footage."""
    import re
    if not isinstance(record,dict) or not re.fullmatch('[a-f0-9]{64}',record.get('key','')) or record.get('state')!='COMPLETED':
        raise ValueError('Missing completed VFX analysis receipt')
    dest=cache_root()/'analysis'/(record['key']+'.npz')
    if not dest.is_file() or hash_file(dest)!=record.get('sha256') or json.loads(dest.with_suffix('.json').read_bytes())!=record:
        raise ValueError('VFX analysis receipt missing or changed')
    return True


_s=np.arange(256,dtype=np.float32)/255
LINEAR=np.where(_s<=.04045,_s/12.92,((_s+.055)/1.055)**2.4).astype(np.float32)


def focus(frame, depth_map, p, strength, protected=None):
    """Relative depth controls a photographic background defocus, not an estimate of meters."""
    y=min(depth_map.shape[0]-1,round(p[1]*(depth_map.shape[0]-1)))
    x=min(depth_map.shape[1]-1,round(p[0]*(depth_map.shape[1]-1)))
    target=float(np.median(depth_map[max(0,y-2):y+3,max(0,x-2):x+3]))
    scale=max(float(np.percentile(depth_map,95)-np.percentile(depth_map,5)),1e-6)
    blend=cv2.resize(np.clip((np.abs(depth_map-target)/scale-.06)*2.5,0,1),(frame.shape[1],frame.shape[0]))
    blend=cv2.GaussianBlur(blend,(0,0),3)[...,None]*strength
    if protected is not None:
        # Existing SAM2 holdout geometry also protects the measured subject from
        # depth defocus; no invented mask or depth ordering.
        keep=cv2.resize(protected.astype(np.float32)/255,(frame.shape[1],frame.shape[0]),interpolation=cv2.INTER_LINEAR)
        blend*=1-np.clip(keep[...,None],0,1)
    # Defocus is light spreading on a sensor: blur and mix in linear light, then re-encode once.
    linear=LINEAR[frame];blur=cv2.GaussianBlur(linear,(0,0),10)
    mixed=np.clip(linear*(1-blend)+blur*blend,0,1).astype(np.float32)
    out=np.where(mixed<=.0031308,mixed*12.92,1.055*np.power(np.maximum(mixed,.0031308),1/2.4)-.055)
    return np.round(out*255).astype(np.uint8)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['install','verify','list'])
    p.add_argument('--source',help='Optional already downloaded private cache')
    p.add_argument('--group',action='append')
    a=p.parse_args()
    if a.command=='list':
        print(json.dumps(lock(),indent=2));return
    root=cache_root()
    if a.command=='install':
        print('COMPLETED external import',install(root,source=a.source,groups=a.group))
    else:
        for name,item in lock()['files'].items():
            if not a.group or item['group'] in a.group: verified(root,name)
        print('COMPLETED verified external VFX bytes')

if __name__=='__main__': main()
