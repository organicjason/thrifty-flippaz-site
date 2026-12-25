"""Bounded source perception adapter. One existing Studio proxy/receipt.

Local landmark measurements, an optional frozen open vocabulary detector and
one qualified source window through existing SAM2/TAPIR/relative depth.
No new cache, API, renderer, fact promotion or retry.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys

import spatial_context as S

HERE=Path(__file__).resolve().parent
FPS=15
MAX_SPARSE=64
MAX_DENSE=15
VOCABULARY=('jacket','coat','shirt','pants','shoe','handbag','hanger','clothing rack',
            'price tag','zipper','button','cardboard box','storage bin','shopping cart')
# Same grid as the hands: eight frames across a clip could never corroborate a touch.
MAX_WORLD_FRAMES=MAX_SPARSE
MAX_SOURCE_DENSE_PER_BATCH=2
_dense_remaining=MAX_SOURCE_DENSE_PER_BATCH

def reset_batch():
    global _dense_remaining
    _dense_remaining=MAX_SOURCE_DENSE_PER_BATCH
WORKER=HERE.parent/'video_tools/studio_landmarks.py'


def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def frame_ms(i):return round(i*1000/FPS)


def sparse_indices(seconds):
    n=math.ceil(seconds*FPS)
    if n<=0:return []
    # Baseline 2 Hz, uniformly spread over long originals. Exact 15 fps indices.
    grid=sorted({min(n-1,round(i*FPS/2)) for i in range(math.ceil(seconds*2))})
    return [grid[round(i*(len(grid)-1)/(MAX_SPARSE-1))] for i in range(MAX_SPARSE)] if len(grid)>MAX_SPARSE else grid


def select_target(data):
    """One strong non-person tracklet and an exact scene-bounded window."""
    n=math.ceil(data['seconds']*FPS)
    for t in sorted(S.tracklets(data),key=lambda t:(-len(t['observations']),t['observations'][0]['at_ms'],t['track_id'])):
        if t['label']=='person' or t['scene_index'] is None:continue
        first=t['observations'][0];x,y,w,h=first['box']
        row=data['subjects'][first['sample_index']]
        if data['subjects'][first['sample_index']]['detections'][first['detection_index']]['confidence']<.8:continue
        # Don't force dense portrait models onto distorted landscape frames.
        fw,fh=row.get('frame_width',0),row.get('frame_height',0)
        if fw<=0 or fw*16!=fh*9 or not (.1<x<.9 and .1<y<.9 and .06<=w<=.7 and .06<=h<=.7):continue
        start=round(first['at_ms']*FPS/1000)
        scene_end=(data['scenes'] or [[0,data['seconds']]])[t['scene_index']][1]
        end=min(n,start+MAX_DENSE,math.ceil(scene_end*FPS))
        if end-start<8:continue
        if not all(S.scene_at(data['scenes'],i/FPS)==t['scene_index'] for i in range(start,end)):continue
        return dict(track_id=t['track_id'],label=t['label'],seed=[x,y],frames=list(range(start,end)),
                    sample_index=first['sample_index'],detection_index=first['detection_index'])
    return None


def landmark_config():
    python=os.environ.get('TF_LANDMARK_PYTHON');root=os.environ.get('TF_LANDMARK_ROOT')
    if bool(python)!=bool(root):raise ValueError('Incomplete landmark configuration')
    return (python,root) if python else None


def measure_landmarks(path,indices):
    config=landmark_config()
    if not config:return dict(status='not_configured',samples=[])
    python,root=config
    from video_tools.studio_landmarks import ASSETS,RUNTIME
    r=subprocess.run([python,str(WORKER),'--root',root,'--proxy',str(path),'--indices',json.dumps(indices)],
                     capture_output=True,check=True,timeout=180)
    return dict(status='measured_candidates',runtime=RUNTIME,assets={k:a[2] for k,a in ASSETS.items()},
                samples=json.loads(r.stdout))


def read_rgb(path,indices):
    import cv2
    cap=cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened() or abs(cap.get(cv2.CAP_PROP_FPS)-FPS)>.01:raise ValueError('Source proxy clock changed')
        for i in indices:
            if not cap.set(cv2.CAP_PROP_POS_FRAMES,i):raise ValueError('Source proxy seek failed')
            ok,bgr=cap.read()
            if not ok:raise ValueError('Missing exact source proxy frame')
            yield cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB)
    finally:cap.release()


def summarize_dense(target,masks,points,visible,depths,landmarks):
    """Use mask pixels at actual fingertip locations, not box overlap alone."""
    import numpy as np
    n=len(target['frames'])
    if (masks.shape!=depths.shape or masks.ndim!=3 or masks.shape[0]!=n or
        points.shape!=(1,n,2) or visible.shape!=(1,n) or not np.isfinite(points).all() or not np.isfinite(depths).all()):
        raise ValueError('Unexpected dense provider results')
    rows=[];lost=False;h,w=masks.shape[1:]
    hands_by={s['frame']:s['hands'] for s in landmarks}
    for j,i in enumerate(target['frames']):
        mask=masks[j]>0
        x,y=map(float,points[0,j]);valid=bool(visible[0,j]) and 0<=x<1 and 0<=y<1
        ys,xs=np.nonzero(mask)
        area=float(mask.mean())
        mask_support=valid and .003<=area<=.75 and bool(mask[min(h-1,int(y*h)),min(w-1,int(x*w))])
        if not mask_support:lost=True
        status='visible_after_gap_not_reidentified' if lost and mask_support else 'visible_mask_supported' if mask_support else 'occluded_or_unsupported'
        box=[round(float(v),5) for v in (xs.min()/w,ys.min()/h,(xs.max()+1)/w,(ys.max()+1)/h)] if len(xs) else None
        # Report within-frame relative depth only; not metric and not proof of contact.
        depth=depths[j];scale=float(np.percentile(depth,95)-np.percentile(depth,5))
        depth_ok=scale>1e-6 and .003<=area<=.75 and mask_support
        median=float(np.median(depth[mask])) if depth_ok else None
        contacts=[]
        for hand in hands_by.get(i,[]):
            if hand['confidence']<.65 or not mask_support:continue
            tips=[hand['points'][k] for k in (4,8,12,16,20)]
            inside=[];gaps=[]
            for tx,ty in tips:
                if 0<=tx<1 and 0<=ty<1 and mask[int(ty*h),int(tx*w)]:
                    inside.append([tx,ty])
                    if depth_ok:gaps.append(abs(float(depth[int(ty*h),int(tx*w)])-median)/scale)
            if len(inside)>=2:
                contacts.append(dict(side=hand['side'],fingertip_mask_overlaps=len(inside),
                    relative_depth_gap=round(float(np.median(gaps)),5) if gaps else None,
                    wrist=hand['points'][0],status='image_overlap_candidate_not_physical_contact'))
        rows.append(dict(frame=i,at_ms=frame_ms(i),point=[round(x,6),round(y,6)] if valid else None,
                         mask_box=box,mask_fraction=round(area,6),status=status,hand_candidates=contacts))
    return rows


def dense_measure(path,target,landmarks):
    import cv2
    import numpy as np
    import external_vfx as V
    root=V.cache_root()
    frames=np.stack([cv2.resize(f,V.SIZE,interpolation=cv2.INTER_AREA) for f in read_rgb(path,target['frames'])])
    masks=V.segment(root,frames,target['seed'])
    points,visible=V.track(root,frames,[target['seed']])
    # Source proxy is 15fps; use the existing per-frame relative-depth provider
    # instead of the video depth provider's hard-coded rendered 24fps clock.
    depths=V.depth(root,frames,'depth-anything-v2-small')
    return dict(status='measured_candidates',target=target,provider_sha256=V.hash_file(V.__file__),
                registry_sha256=V.hash_file(V.LOCK),samples=summarize_dense(target,masks,points,visible,depths,landmarks))


def surface_measure(path,data):
    """Actual measured lower-center patch texture; not a material classifier."""
    import cv2
    import numpy as np
    patches=(data.get('planar_observations') or {}).get('patches',[])[:4]
    result=[]
    for index,p in enumerate(patches):
        i=round(p['first_ms']*FPS/1000)
        if p['first_ms']>=data['seconds']*1000 or S.scene_at(data['scenes'],p['first_ms']/1000)!=S.scene_at(data['scenes'],p['last_ms']/1000):continue
        f=list(read_rgb(path,[i]))[0]
        h,w=f.shape[:2]
        q=np.array(p['first_quad'],np.float32)*np.array([w,h],np.float32)
        target=np.float32([[0,0],[95,0],[95,95],[0,95]])
        patch=cv2.warpPerspective(f,cv2.getPerspectiveTransform(q,target),(96,96))
        gray=cv2.cvtColor(patch,cv2.COLOR_RGB2GRAY).astype(np.float32)/255
        region=patch[4:-4,4:-4]
        result.append(dict(patch_index=index,at_ms=frame_ms(i),rgb_median=np.median(region.reshape(-1,3),axis=0).round(2).tolist(),
            high_frequency_rms=round(float(np.sqrt(np.mean((gray-cv2.GaussianBlur(gray,(0,0),2))**2))),5),
            bright_fraction=round(float((gray>.95).mean()),5),patch_sha256=hashlib.sha256(patch.tobytes()).hexdigest(),
            status='measured_appearance_not_material_identity'))
    return result


def world_config():
    path=os.environ.get('TF_YOLO_WORLD_MODEL');digest=os.environ.get('TF_YOLO_WORLD_SHA256')
    if bool(path)!=bool(digest):raise ValueError('Incomplete frozen YOLO-World config')
    if not path:return None
    if not Path(path).is_file() or sha(path)!=digest:raise ValueError('Frozen detector weights missing or changed')
    return path,digest


def world_measure(path,indices):
    """Evaluation only, with owner-provisioned, frozen text embeddings.
    Never downloads weights/CLIP or changes the certified primary detector.
    """
    config=world_config()
    if not config:return dict(status='not_configured',samples=[])
    os.environ.setdefault("YOLO_AUTOINSTALL","false")
    os.environ.setdefault("HF_HUB_OFFLINE","1")
    from ultralytics import YOLOWorld, settings
    settings.update({"sync":False})
    model=YOLOWorld(config[0])
    if tuple(model.names[k] for k in sorted(model.names))!=VOCABULARY:
        raise ValueError('Frozen detector vocabulary differs; no online set_classes')
    selected=[indices[round(i*(len(indices)-1)/(MAX_WORLD_FRAMES-1))] for i in range(MAX_WORLD_FRAMES)] if len(indices)>MAX_WORLD_FRAMES else indices
    rows=[]
    for i,rgb in zip(selected,read_rgb(path,selected)):
        result=model.predict(rgb[:,:,::-1].copy(),imgsz=640,device='cpu',conf=.55,verbose=False)[0]
        h,w=rgb.shape[:2];boxes=[]
        for b in result.boxes:
            x0,y0,x1,y1=[float(v) for v in b.xyxy[0]]
            box=[max(0.,min(1.,v)) for v in (x0/w,y0/h,x1/w,y1/h)]
            if box[0]>=box[2] or box[1]>=box[3]:continue
            boxes.append(dict(label=result.names[int(b.cls[0])],confidence=round(float(b.conf[0]),5),box=[round(v,5) for v in box]))
        rows.append(dict(frame=i,at_ms=frame_ms(i),candidates=sorted(boxes,key=lambda b:-b['confidence'])[:8]))
    return dict(status='evaluation_candidates',weights_sha256=config[1],vocabulary=list(VOCABULARY),samples=rows)


def measure(proxy,data):
    """Called once before the existing immutable source receipt is committed."""
    global _dense_remaining
    sparse=sparse_indices(data['seconds']);target=select_target(data)
    dense_enabled=os.environ.get('TF_SOURCE_DENSE')=='1'
    dense_selected=target is not None and dense_enabled and _dense_remaining>0
    indices=sorted(set(sparse+(target['frames'] if dense_selected else [])))
    result=dict(coordinate_space='normalized_decoded_proxy_15fps')
    try:result['landmarks']=measure_landmarks(proxy,indices)
    except Exception:result['landmarks']=dict(status='unavailable',samples=[])
    # One dense target per fresh source, optionally enabled for an explicitly
    # scoped benchmark; no hidden expensive second analysis on old receipts.
    result['dense']=dict(status='not_enabled' if not dense_enabled else 'no_qualified_target' if target is None else 'budget_deferred',samples=[])
    if dense_selected:
        _dense_remaining-=1
        try:result['dense']=dense_measure(proxy,target,result['landmarks']['samples'])
        except Exception:result['dense']=dict(status='unavailable',samples=[])
    try:
        result['surface_regions']=surface_measure(proxy,data)
        result['surface_status']='measured_appearance' if result['surface_regions'] else 'no_qualified_patch'
    except Exception:result.update(surface_status='unavailable',surface_regions=[])
    try:result['world']=world_measure(proxy,sparse)
    except Exception:result['world']=dict(status='unavailable',samples=[])
    validate(data,result)
    return result


def finite(v):return type(v) in (float,int) and math.isfinite(v)
def valid_xy(v):return isinstance(v,list) and len(v)==2 and all(finite(x) and -1<=x<=2 for x in v)
def normalized(v):return valid_xy(v) and all(0<=x<=1 for x in v)
def valid_box(b):return isinstance(b,list) and len(b)==4 and all(finite(v) and 0<=v<=1 for v in b) and b[0]<b[2] and b[1]<b[3]


def validate(data,result):
    if not isinstance(result,dict) or result.get('coordinate_space')!='normalized_decoded_proxy_15fps':raise ValueError('Invalid perception coordinate space')
    def samples(key,statuses,measured,limit):
        d=result.get(key)
        if not isinstance(d,dict) or d.get('status') not in statuses or not isinstance(d.get('samples'),list) or len(d['samples'])>limit:
            raise ValueError('Invalid perception '+key)
        rows=d['samples']
        if d['status']!=measured and rows:raise ValueError('Unavailable provider has observations')
        frames=[r.get('frame') for r in rows]
        if any(type(i) is not int or not 0<=i<math.ceil(data['seconds']*FPS) for i in frames) or frames!=sorted(set(frames)):
            raise ValueError('Invalid perception frame scope')
        if any(r.get('at_ms')!=frame_ms(r['frame']) for r in rows):raise ValueError('Perception clock changed')
        return d,rows
    land,rows=samples('landmarks',('measured_candidates','not_configured','unavailable'),'measured_candidates',96)
    if land['status']=='measured_candidates':
        from video_tools.studio_landmarks import ASSETS,RUNTIME
        if land.get('runtime')!=RUNTIME or land.get('assets')!={k:a[2] for k,a in ASSETS.items()}:raise ValueError('Landmark runtime identity changed')
    for s in rows:
        if not isinstance(s.get('hands'),list) or len(s['hands'])>2 or not isinstance(s.get('pose'),list) or len(s['pose']) not in (0,33):raise ValueError('Invalid landmark shape')
        for hand in s['hands']:
            if hand.get('side') not in ('left','right') or not finite(hand.get('confidence')) or not 0<=hand['confidence']<=1 or len(hand.get('points',[]))!=21 or not all(valid_xy(p) for p in hand['points']):raise ValueError('Invalid hand landmarks')
        if any(not isinstance(p,list) or len(p)!=3 or not valid_xy(p[:2]) or not finite(p[2]) or not 0<=p[2]<=1 for p in s['pose']):raise ValueError('Invalid pose landmarks')
    dense,rs=samples('dense',('measured_candidates','not_enabled','no_qualified_target','budget_deferred','unavailable'),'measured_candidates',MAX_DENSE)
    if land['status']=='measured_candidates':
        expected=sparse_indices(data['seconds'])
        if dense['status'] in ('measured_candidates','unavailable') and (selected:=select_target(data)):
            expected=sorted(set(expected+selected['frames']))
        if [r['frame'] for r in land['samples']]!=expected:raise ValueError('Incomplete landmark sample grid')
    if dense['status']=='measured_candidates':
        target=select_target(data)
        if not target or dense.get('target')!=target or [r['frame'] for r in rs]!=target['frames']:raise ValueError('Dense target no longer matches source evidence')
        for k in ('provider_sha256','registry_sha256'):
            v=dense.get(k,'')
            if not isinstance(v,str) or len(v)!=64 or any(c not in '0123456789abcdef' for c in v):raise ValueError('Invalid dense provider digest')
        lost=False
        for r in rs:
            if r.get('status') not in ('visible_mask_supported','occluded_or_unsupported','visible_after_gap_not_reidentified'):raise ValueError('Invalid visibility label')
            if r['status']=='occluded_or_unsupported':lost=True
            elif (r['status']=='visible_after_gap_not_reidentified')!=lost:raise ValueError('False reidentification across occlusion')
            if r['status']!='occluded_or_unsupported' and (not normalized(r.get('point')) or not valid_box(r.get('mask_box'))):raise ValueError('Invalid dense mask/point')
            if not finite(r.get('mask_fraction')) or not 0<=r['mask_fraction']<=1:raise ValueError('Invalid mask area')
            for h in r.get('hand_candidates',[]):
                if h.get('side') not in ('left','right') or type(h.get('fingertip_mask_overlaps')) is not int or not 2<=h['fingertip_mask_overlaps']<=5 or not valid_xy(h.get('wrist')) or h.get('status')!='image_overlap_candidate_not_physical_contact':raise ValueError('Invalid interaction candidate')
                if h.get('relative_depth_gap') is not None and (not finite(h['relative_depth_gap']) or h['relative_depth_gap']<0):raise ValueError('Invalid relative depth candidate')
    world,rs=samples('world',('evaluation_candidates','not_configured','unavailable'),'evaluation_candidates',MAX_WORLD_FRAMES)
    if world['status']=='evaluation_candidates':
        if world.get('vocabulary')!=list(VOCABULARY) or len(world.get('weights_sha256',''))!=64:raise ValueError('World evaluation identity changed')
        for r in rs:
            if len(r.get('candidates',[]))>8:raise ValueError('World candidate bound exceeded')
            for b in r['candidates']:
                if b.get('label') not in VOCABULARY or not valid_box(b.get('box')) or not finite(b.get('confidence')) or not .55<=b['confidence']<=1:raise ValueError('Invalid open vocabulary candidate')
    regions=result.get('surface_regions')
    if (result.get('surface_status') not in ('measured_appearance','no_qualified_patch','unavailable') or
        not isinstance(regions,list) or len(regions)>4 or bool(regions)!=(result['surface_status']=='measured_appearance')):
        raise ValueError('Invalid localized region evidence')
    patches=(data.get('planar_observations') or {}).get('patches',[])
    seen=set()
    for r in regions:
        i=r.get('patch_index')
        if type(i) is not int or not 0<=i<min(4,len(patches)) or i in seen or r.get('at_ms')!=frame_ms(round(patches[i]['first_ms']*FPS/1000)):raise ValueError('Unbound material region')
        seen.add(i)
        if r.get('status')!='measured_appearance_not_material_identity' or len(r.get('patch_sha256',''))!=64 or len(r.get('rgb_median',[]))!=3 or not all(finite(v) and 0<=v<=255 for v in r['rgb_median']) or not all(finite(r.get(k)) and 0<=r[k]<=1 for k in ('high_frequency_rms','bright_fraction')):raise ValueError('Invalid material appearance measurements')


def events(rows,target):
    """Consecutive same-side fingertip mask overlap + image co-motion. No grasp fact."""
    out=[];run=[];side=None
    def flush():
        if len(run)<3:return
        first,last=run[0],run[-1]
        p,q=first[0]['point'],last[0]['point'];a,b=first[1]['wrist'],last[1]['wrist']
        d=[q[k]-p[k] for k in (0,1)];e=[b[k]-a[k] for k in (0,1)]
        co_motion=math.hypot(*d)>=.015 and math.dist(d,e)<=.035
        out.append(dict(track_id=target['track_id'],object_candidate=target['label'],hand_side=first[1]['side'],
                        start_ms=first[0]['at_ms'],end_ms=last[0]['at_ms'],sample_count=len(run),
                        signals=['fingertip_mask_overlap','relative_depth_consistency']+(['image_co_motion'] if co_motion else []),
                        status='interaction_hypothesis_not_verified_action'))
    for r in rows:
        c=[h for h in r.get('hand_candidates',[]) if h.get('relative_depth_gap') is not None and h['relative_depth_gap']<=.15]
        hand=c[0] if r['status']=='visible_mask_supported' and len(c)==1 else None
        if hand is None or (run and (r['frame']!=run[-1][0]['frame']+1 or hand['side']!=side)):
            flush();run=[]
        if hand is not None:run.append((r,hand));side=hand['side']
    flush()
    return out


def visible_arm(row,side):
    if len(row['pose'])!=33:return None
    joints=[row['pose'][k] for k in ((11,13,15) if side=='left' else (12,14,16))]
    if any(p[2]<.65 or not normalized(p[:2]) for p in joints):return None
    return dict(zip(('shoulder','elbow','wrist'),joints))


def body_motion(rows,scenes):
    """Visible wrist displacement relative to shoulder, not a named physical act."""
    out=[]
    for a,b in zip(rows,rows[1:]):
        if not 0<b['at_ms']-a['at_ms']<=550:continue
        scene=S.scene_at(scenes,a['at_ms']/1000)
        if scene is None or scene!=S.scene_at(scenes,b['at_ms']/1000):continue
        for side in ('left','right'):
            aa=visible_arm(a,side);bb=visible_arm(b,side)
            if not aa or not bb:continue
            d=[(bb['wrist'][i]-bb['shoulder'][i])-(aa['wrist'][i]-aa['shoulder'][i]) for i in (0,1)]
            if math.hypot(*d)<.04:continue
            out.append(dict(start_ms=a['at_ms'],end_ms=b['at_ms'],side=side,
                displacement=[round(x,5) for x in d],
                signal='wrist_relative_to_shoulder_image_motion',status='pose_geometry_not_physical_action'))
    return out[:24]


def context(data,start_ms,end_ms,*,compact=False):
    p=data.get('perception')
    if p is None:return dict(status='legacy_not_measured')
    def inside(r):return start_ms<=r['at_ms']<end_ms
    land=[r for r in p['landmarks']['samples'] if inside(r)]
    dense=p['dense'];rows=[r for r in dense['samples'] if inside(r)]
    target=dense.get('target')
    result=dict(status='source_perception_candidates',landmark_status=p['landmarks']['status'],
                landmark_samples=[dict(at_ms=r['at_ms'],hands=[dict(side=h['side'],wrist=h['points'][0],thumb=h['points'][4],index=h['points'][8]) for h in r['hands']],
                 pose_visible=bool(r['pose']),arms={side:arm for side in ('left','right') if (arm:=visible_arm(r,side))}) for r in land][:16],
                body_motion_candidates=body_motion(land,data['scenes']),
                dense_status=dense['status'],dense_target=target if rows else None,
                dense_samples=rows if not compact else rows[:15],interaction_candidates=events(rows,target) if target and rows else [],
                surface_status=p['surface_status'],region_evidence=[r for r in p['surface_regions'] if inside(r)],
                open_vocabulary_status=p['world']['status'],open_vocabulary_candidates=[r for r in p['world']['samples'] if inside(r)])
    return result
