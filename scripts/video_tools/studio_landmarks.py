"""Isolated CPU MediaPipe landmarks for existing Studio proxy frames.

Official versioned task bundles, verified before loading. No face identity,
network requests, private output paths, or model API. Independent IMAGE mode
avoids treating sparse sample gaps as continuous tracking.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ASSETS = {
    'hand_landmarker.task': ('https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task',
                             7819105, 'fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1'),
    'pose_landmarker_lite.task': ('https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task',
                                  5777746, '59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a'),
}
RUNTIME='0.10.21'
MAX_FRAMES=96


def verified(root):
    paths={}
    for name,(_,size,digest) in ASSETS.items():
        p=Path(root)/name
        if not p.is_file() or p.stat().st_size!=size or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:
            raise ValueError('Landmark bundle missing or changed: '+name)
        paths[name]=p
    return paths


def install(root):
    import urllib.request
    from tempfile import NamedTemporaryFile
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    for name,(url,size,digest) in ASSETS.items():
        target=root/name
        if target.exists():continue
        with NamedTemporaryFile(dir=root,delete=False) as f:temp=Path(f.name)
        try:
            with urllib.request.urlopen(url,timeout=90) as r, temp.open('wb') as out:
                raw=r.read(size+1)
                if len(raw)!=size or hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('Landmark asset integrity failure: '+name)
                out.write(raw)
            temp.replace(target)
        finally:temp.unlink(missing_ok=True)
    verified(root)


def points(rows, *, visibility=False):
    return [[round(float(v),5) for v in (p.x,p.y)] + ([round(float(p.visibility or 0),5)] if visibility else [])
            for p in rows]


class Landmarks:
    def __init__(self,root):
        import mediapipe as mp
        from mediapipe.tasks import python
        from mediapipe.tasks.python import vision
        if mp.__version__!=RUNTIME:raise ValueError('MediaPipe runtime version changed')
        a=verified(root)
        self.mp=mp
        self.hand=vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
            base_options=python.BaseOptions(model_asset_path=str(a['hand_landmarker.task'])),
            running_mode=vision.RunningMode.IMAGE,num_hands=2,min_hand_detection_confidence=.65,
            min_hand_presence_confidence=.65))
        self.pose=vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
            base_options=python.BaseOptions(model_asset_path=str(a['pose_landmarker_lite.task'])),
            running_mode=vision.RunningMode.IMAGE,num_poses=1,min_pose_detection_confidence=.65,
            min_pose_presence_confidence=.65))
    def detect(self,rgb):
        import numpy as np
        im=self.mp.Image(image_format=self.mp.ImageFormat.SRGB,data=np.ascontiguousarray(rgb))
        hand=self.hand.detect(im);pose=self.pose.detect(im)
        hands=[]
        for pts,cats in zip(hand.hand_landmarks,hand.handedness):
            if len(pts)!=21 or not cats:continue
            hands.append(dict(side=cats[0].category_name.lower(),confidence=round(float(cats[0].score),5),points=points(pts)))
        return dict(hands=hands,pose=points(pose.pose_landmarks[0],visibility=True) if pose.pose_landmarks else [])
    def close(self):
        self.hand.close();self.pose.close()


def measure(path,indices,root):
    import cv2
    if (not indices or sorted(set(indices))!=indices or len(indices)>MAX_FRAMES or
            any(type(i) is not int or i<0 for i in indices)):raise ValueError('Invalid landmark frame scope')
    cap=cv2.VideoCapture(str(path))
    if not cap.isOpened():raise ValueError('Cannot read exact analysis proxy')
    try:
        if abs(cap.get(cv2.CAP_PROP_FPS)-15)>.01:raise ValueError('Landmark proxy clock differs')
        engine=Landmarks(root)
        try:
            samples=[]
            for i in indices:
                if not cap.set(cv2.CAP_PROP_POS_FRAMES,i):raise ValueError('Proxy frame seek failed')
                ok,bgr=cap.read()
                if not ok:raise ValueError('Missing exact landmark frame')
                samples.append(dict(frame=i,at_ms=round(i*1000/15),**engine.detect(cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB))))
            return samples
        finally:engine.close()
    finally:cap.release()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,required=True);p.add_argument('--install',action='store_true')
    p.add_argument('--check-runtime',action='store_true');p.add_argument('--proxy',type=Path);p.add_argument('--indices')
    a=p.parse_args()
    if a.install:install(a.root);print('Verified official landmark assets');return
    if a.check_runtime:
        import numpy as np
        engine=Landmarks(a.root)
        try:
            # No footage: a deterministic blank pixel array tests real SDK initialization/inference.
            result=engine.detect(np.zeros((128,128,3),dtype=np.uint8))
            if result!={'hands':[],'pose':[]}:raise ValueError('Blank landmark control unexpectedly detected a person')
        finally:engine.close()
        print('MediaPipe real CPU hand/pose blank control passed');return
    if a.proxy is None or not a.indices:raise ValueError('Exact proxy and indices required')
    print(json.dumps(measure(a.proxy,json.loads(a.indices),a.root),separators=(',',':'),allow_nan=False))

if __name__=='__main__':main()
