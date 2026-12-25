"""Bind qualified Hunt moments to the existing native scene and Studio nodes.
Coordinates are reviewed shot evidence, in the 540x960 Studio canvas.
No learned editorial decisions, fixture media, or replacement visual assets.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys
import cv2
import numpy as np
from effects_library import root_from_env, command, sha
from surface_material import sample_surface

HERE=Path(__file__).resolve().parent
W,H,FRAMES=540,960,27

def track_plane(plate, corners, aspect, focal=460.):
    if not 250<=focal<=900:raise ValueError("Invalid focal estimate")
    K=np.array([[focal,0,270],[0,focal,480],[0,0,1.]])
    corners=np.asarray(corners,np.float32)
    if corners.shape!=(4,2) or not cv2.isContourConvex(corners) or not np.isfinite(corners).all() or not 0.3<=aspect<=5:
        raise ValueError('Need a reviewed convex ground plane and approximate aspect')
    if (corners<0).any() or (corners>np.array([W-1,H-1])).any():
        raise ValueError('Plane must start within the plate')
    cap=cv2.VideoCapture(str(plate))
    ok,frame=cap.read()
    if not ok:raise ValueError('Missing actual plate')
    ref=cv2.cvtColor(cv2.resize(frame,(W,H)),cv2.COLOR_BGR2GRAY)
    mask=np.zeros_like(ref);cv2.fillConvexPoly(mask,corners.astype(np.int32),255)
    first=cv2.goodFeaturesToTrack(ref,250,0.008,5,mask=mask)
    if first is None or len(first)<15:raise ValueError('Insufficient plane features')
    pts=first.copy();prev=ref;orig=first.copy()
    obj=np.array([[-aspect/2,.5,0],[aspect/2,.5,0],[aspect/2,-.5,0],[-aspect/2,-.5,0]],np.float64)
    result=[]
    try:
        for i in range(FRAMES):
            if i:
                ok,frame=cap.read()
                if not ok:raise ValueError('Plate shorter than native animation')
                gray=cv2.cvtColor(cv2.resize(frame,(W,H)),cv2.COLOR_BGR2GRAY)
                nxt,st,_=cv2.calcOpticalFlowPyrLK(prev,gray,pts,None,winSize=(31,31),maxLevel=3)
                if nxt is None:raise ValueError('Lost planar flow')
                back,sb,_=cv2.calcOpticalFlowPyrLK(gray,prev,nxt,None,winSize=(31,31),maxLevel=3)
                if back is None:raise ValueError('Lost backward flow')
                keep=(st.ravel()==1)&(sb.ravel()==1)&(np.linalg.norm((back-pts).reshape(-1,2),axis=1)<1.5)
                orig=orig[keep];pts=nxt[keep];prev=gray
            if len(pts)<12:raise ValueError(f'Insufficient tracked features at frame {i}')
            m,inl=cv2.findHomography(orig,pts,cv2.RANSAC,2.5)
            if m is None or inl.sum()<12 or inl.mean()<.55:raise ValueError(f'Unreliable planar tracking at frame {i}')
            keep=inl.ravel().astype(bool);orig=orig[keep];pts=pts[keep]
            target=cv2.perspectiveTransform(corners[None],m)[0]
            ok,r,t=cv2.solvePnP(obj,target.astype(np.float64),K,None,flags=cv2.SOLVEPNP_ITERATIVE)
            if not ok or t[2,0]<=0:raise ValueError('Invalid planar camera pose')
            projected=cv2.projectPoints(obj,r,t,K,None)[0].reshape(4,2)
            error=float(np.sqrt(np.mean(np.sum((projected-target)**2,axis=1))))
            if error>12:raise ValueError(f'Plane pose inaccurate at {i}: {error:.2f}px')
            center=projected.mean(axis=0)
            if not (0<=center[0]<W and 0<=center[1]<H):raise ValueError('Title leaves frame')
            R=cv2.Rodrigues(r)[0]
            result.append({'camera_location':(-R.T@t).ravel().tolist(),
                           'camera_rotation':(R.T@np.diag([1,-1,-1])).tolist(),
                           'inliers':int(inl.sum()),'pose_rms_px':error,
                           'center':center.tolist()})
    finally:cap.release()
    return {'aspect':aspect,'focal_px':focal,'poses':result}

def base(src,at,frames):
    return {'piece':'footage','src':src,'at':at,'dur':frames/24,'output_frames':frames,'camera':'static','focal':[.5,.5]}

def inspection(src,at,frames,point,trace):
    shot=base(src,at,frames)
    if not point:return shot
    if frames<24 or len(point)!=2 or any(not 0<=p<=1 for p in point):
        raise ValueError('Need reviewed visible inspection point and >=24 frames')
    end=frames-1
    k=[[0,0],[7,1],[end-7,1],[end,0]]
    shot['vfx']={'nodes':[{'id':'reticle.target','track_point':0,'w':122,'h':85,'stroke':2.5,
                          'progress_frames':k,'opacity_frames':k},
                         {'id':'optical.loupe','track_point':0,'center':[390,300],'radius':92,'zoom':1.8,
                          'progress_frames':k,'opacity_frames':k}],
                 'analysis':{'track_points':[point]},'trace':str(trace)}
    return shot

def render(spec,media,work,output):
    root=root_from_env()
    if output.exists():raise ValueError("Choose a fresh review output")
    if sum(m["role"]=="arrival" and bool(m.get("plane")) for m in spec["moments"])>1 or sum(m["role"]=="inspection" and bool(m.get("point")) for m in spec["moments"])>1:
        raise ValueError("This review entry point supports one bound arrival and one bound inspection")
    work.mkdir(parents=True,exist_ok=False)
    work=work.resolve();media=media.resolve();output=output.resolve()
    rig=root/'blender/spatial-title'
    shots=[];receipt=[]
    for moment in spec['moments']:
        src=moment['src'];at=moment['at'];frames=moment['frames']
        if Path(src).name!=src or not (media/src).is_file():raise ValueError('Stage a real media basename')
        role=moment['role']
        if role=='arrival' and moment.get('plane'):
            if frames<FRAMES:raise ValueError('Arrival shorter than native animation')
            stage=work/'arrival';stage.mkdir();(stage/'media').mkdir();(stage/'renders').mkdir()
            plate=stage/'media/stable.mp4'
            command(['ffmpeg','-v','error','-ss',str(at),'-i',media/src,'-t',str(frames/24),
                     '-vf','fps=24,scale=1080:1920','-c:v','libx264','-preset','fast','-crf','15','-c:a','aac',plate],stage)
            data=track_plane(plate,moment['plane']['corners'],moment['plane']['aspect'],moment['plane'].get('focal_px',460.))
            data['source_sha256']=sha(media/src)
            data['rig_sha256']=sha(rig/'Tracked-Title.blend')
            if moment['plane'].get('surface'):
                data['surface']=sample_surface(plate,moment['plane']['corners'],moment['plane']['aspect'],moment['plane']['surface'],stage/'surface')
                data['surface']['color_sha256']=sha(data['surface']['color'])
                data['surface']['height_sha256']=sha(data['surface']['height'])
            (stage/'binding.json').write_text(json.dumps(data,indent=2))
            command(['blender','--disable-autoexec','-b',rig/'Tracked-Title.blend','-t','8','--python-exit-code','1',
                     '--python',HERE/'native_spatial_bind.py','--',stage/'binding.json',stage/'renders/frame-'],stage)
            shutil.copyfile(rig/'compose.sh',stage/'compose.sh')
            command(['bash','compose.sh'],stage)
            target=work/'arrival-treated.mp4'
            command(['ffmpeg','-v','error','-i',stage/'media/composited.mp4','-i',plate,'-map','0:v','-map','1:a?','-c','copy','-movflags','+faststart',target],stage)
            shots.append(base(target.name,0,frames))
            receipt.append({'role':role,'source':src,'binding':'arrival/binding.json'})
        else:
            if role not in ('arrival','browse','inspection','exit'):raise ValueError('Unknown Hunt moment')
            target=work/src
            if not target.exists():target.symlink_to(media/src)
            shots.append(inspection(src,at,frames,moment.get('point'),work/'inspection-trace.json') if role=='inspection' else base(src,at,frames))
            receipt.append({'role':role,'source':src,'binding':'tracked inspection' if role=='inspection' and moment.get('point') else 'clean'})
    plan={'motion':'b','owner_original_audio':True,'shots':shots}
    (work/'plan.json').write_text(json.dumps(plan,indent=2))
    (work/'receipt.json').write_text(json.dumps(receipt,indent=2))
    command([sys.executable,HERE/'render.py',work/'plan.json',work,output],work)
    return output

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('spec',type=Path);p.add_argument('media',type=Path);p.add_argument('work',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();print(render(json.loads(a.spec.read_text()),a.media,a.work,a.output))
