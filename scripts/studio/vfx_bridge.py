"""Local Studio integration adapter: route explicitly chosen existing VFX nodes into _over.
No graphic drawing outside the existing kit; timing/keyframes are plan data.
"""
import json, os, struct, subprocess, math
from effects_library import root_from_env
import cv2
import numpy as np
from motion import to_frames

def ease(x):
    x=max(0,min(1,x))
    return x*x*(3-2*x)
def interp_keys(keys,i):
    if i<=keys[0][0]:return keys[0][1]
    if i>=keys[-1][0]:return keys[-1][1]
    # Monotone cubic (Fritsch-Carlson): passes through every authored key, never overshoots,
    # and has no velocity jump at a key. Same idea as Blender's auto-clamped handles.
    pts=[keys[0]]
    for k in keys[1:]:
        if k[0]>pts[-1][0]:pts.append(k)
    d=[(w-v)/(b-a) for (a,v),(b,w) in zip(pts,pts[1:])]
    m=[0.]+[0. if p*q<=0 else 2*p*q/(p+q) for p,q in zip(d,d[1:])]+[0.]
    for j,((a,v),(b,w)) in enumerate(zip(pts,pts[1:])):
        if a<=i<=b:
            h=b-a;t=(i-a)/h
            return min(max(v,w),max(min(v,w),(2*t**3-3*t*t+1)*v+(t**3-2*t*t+t)*h*m[j]+(3*t*t-2*t**3)*w+(t**3-t*t)*h*m[j+1]))

def warp_layer(layer,M,size):
    # Interpolate straight-alpha graphics premultiplied, or hidden colour bleeds into edges.
    a=layer[:,:,3:4].astype(np.float32)/255
    warped=cv2.warpPerspective(np.concatenate((layer[:,:,:3]*a,a*255),axis=2),M,size,flags=cv2.INTER_LINEAR)
    alpha=warped[:,:,3:4]/255
    rgb=np.divide(warped[:,:,:3],alpha,out=np.zeros_like(warped[:,:,:3]),where=alpha>1e-4)
    return np.round(np.clip(np.concatenate((rgb,alpha*255),axis=2),0,255)).astype(np.uint8)

class Bridge:
    def __init__(self,s,media,second=None,renderer=None,profile=None):
        from effects_library import quality_profile
        self.profile=profile or quality_profile()
        self.s=s
        self.second=second
        self.plan=s['vfx']
        root=root_from_env()
        self.analysis={}
        self.analysis_receipt={}
        self.applied_frames=set()
        self.analysis_start=0;self.analysis_end=to_frames(s['dur'])
        if 'analysis' in self.plan:
            from external_vfx import prepare,frame_window
            if renderer is None:raise RuntimeError('External VFX needs the actual Studio renderer')
            self.analysis_start,self.analysis_end=frame_window(self.plan['analysis'],to_frames(renderer.shot_duration(s)))
            self.analysis=prepare(s,media,renderer,receipt=self.analysis_receipt,profile=self.profile)
        self.p=subprocess.Popen(['node','--expose-gc',os.path.join(os.path.dirname(__file__),'vfx_bridge.cjs')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,env={**os.environ,'TF_VFX_LIBRARY':str(root)})
        self.prior=None
        self.logs=[]
        if 'tracks' in self.analysis:
            # Raw measurements stay in the receipt; only their use on screen is stabilised.
            from external_vfx import stabilize
            tracks,visible,report=stabilize(self.analysis['tracks'],self.analysis['visible'],self.profile['analysis']['track_jitter_px'])
            self.analysis=dict(self.analysis,tracks=tracks,visible=visible)
            self.logs.append({'tracking_quality':report})
    def analysis_index(self,i):
        return i-self.analysis_start if self.analysis_start<=i<self.analysis_end else None
    def tracked_point(self,point,i):
        k=self.analysis_index(i)
        if k is None or not self.analysis['visible'][point,k]:return None
        xy=self.analysis['tracks'][point,k]
        if not all(np.isfinite(xy)) or not all(0<=v<=1 for v in xy):return None
        return [float(x) for x in xy]
    def sign_bounds(self,frame,i):
        # OpenCV HSV contour geometry only. Greenness cannot identify a sign,
        # a store, or any named entity. Context-driven effects use timed OCR/TAPIR instead.
        im=cv2.resize(frame,(540,960),interpolation=cv2.INTER_AREA)
        hsv=cv2.cvtColor(im,cv2.COLOR_RGB2HSV)
        m=cv2.inRange(hsv[:180],np.array([65,32,18]),np.array([110,255,160]))
        m=cv2.morphologyEx(m,cv2.MORPH_CLOSE,np.ones((7,11),np.uint8))
        cnts,_=cv2.findContours(m,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        candidates=[]
        for c in cnts:
            x,y,w,h=cv2.boundingRect(c)
            if 120<w<490 and 22<h<110 and w/h>2.0 and y<125:
                candidates.append((cv2.contourArea(c),(x,y,w,h)))
        if not candidates:
            self.logs.append({'frame':i,'tracked':False})
            return None
        _,b=max(candidates)
        b=np.array(b,dtype=float)
        if self.prior is not None:b=.68*b+.32*self.prior
        self.prior=b
        self.logs.append({'frame':i,'tracked':True,'bounds':b.tolist(),'semantic_status':'manual_hsv_geometry_only'})
        return b.tolist()
    def nodes(self,frame,i):
        # Direct explicit nodes, not automatic creative selection.
        spec=self.plan
        nodes=[]
        for raw in spec['nodes']:
            n=dict(raw); keys=n.pop('progress_frames',None)
            if keys:n['progress']=interp_keys(keys,i)
            keys=n.pop('opacity_frames',None)
            if keys:n['opacity']=interp_keys(keys,i)
            if n.get('opacity',1)<=0:continue
            if 'track_point' in n:
                point=n.pop('track_point')
                xy=self.tracked_point(point,i)
                if xy is None:
                    self.logs.append({'frame':i,'query':point,'tracked':False})
                    continue
                x,y=np.asarray(xy)*np.array([540,960])
                self.logs.append({'frame':i,'query':point,'tracked':True,'xy':[float(x),float(y)]})
                if n['id']=='reticle.target':n.update(x=float(x),y=float(y))
                elif n['id']=='optical.loupe':n['target']=[float(x),float(y)]
            if n.pop('track_sign',False):
                if not hasattr(self,'_track_index') or self._track_index!=i:
                    self._track_index=i;self._track_value=self.sign_bounds(frame,i)
                b=self._track_value
                if b is None:continue
                x,y,w,h=b
                if n['id']=='reticle.target':
                    top=max(16.,y-10); bottom=min(944.,y+h+10); n.update(x=x+w/2,y=(top+bottom)/2,w=w+20,h=bottom-top)
                elif n['id']=='optical.loupe':
                    n['target']=[x+w*.17,max(y+h*.55,n.get('radius',80)/n.get('zoom',2))]
            nodes.append(n)
        return nodes
    def plane(self,frame,i):
        spec=self.plan.get('projection')
        if not spec:return None
        gray=cv2.cvtColor(cv2.resize(frame,(540,960),interpolation=cv2.INTER_AREA),cv2.COLOR_RGB2GRAY)
        quad=np.float32(spec['quad'])
        if i==0:
            mask=np.zeros(gray.shape,np.uint8);cv2.fillConvexPoly(mask,quad.astype(np.int32),255)
            self.ref=cv2.goodFeaturesToTrack(gray,100,.008,5,mask=mask)
            if self.ref is None or len(self.ref)<8:raise RuntimeError('Insufficient physical plane features')
            self.prev=self.ref.copy();self.q=quad;self.prevgray=gray
            self.logs.append({'frame':i,'tracked':True,'points':len(self.ref),'quad':quad.tolist()})
        else:
            cur,status,err=cv2.calcOpticalFlowPyrLK(self.prevgray,gray,self.prev,None,winSize=(25,25),maxLevel=3)
            valid=(status.ravel()==1)&(err.ravel()<25)
            self.ref=np.ascontiguousarray(self.ref[valid],dtype=np.float32);self.prev=np.ascontiguousarray(cur[valid],dtype=np.float32);self.prevgray=gray
            if len(self.ref)<6:raise RuntimeError('Physical plane tracking lost at frame '+str(i))
            H,inliers=cv2.findHomography(self.ref,self.prev,cv2.RANSAC,2.0)
            if H is None or np.sum(inliers)<6:raise RuntimeError('Physical plane homography lost at frame '+str(i))
            new=cv2.perspectiveTransform(quad[None],H)[0]
            self.q=.85*new+.15*self.q
            self.logs.append({'frame':i,'tracked':True,'points':int(np.sum(inliers)),'quad':self.q.tolist()})
        dest=self.q.copy()
        if 'expand' in spec:
            a,b=spec['expand']; t=ease((i-a)/(b-a))
            dest=dest*(1-t)+np.float32([[-10,-10],[550,-10],[550,970],[-10,970]])*t
        return dest
    def matte(self,frame,i,layer):
        k=self.analysis_index(i)
        if k is not None and 'mask' in self.analysis and self.plan['analysis'].get('holdout'):
            mask=cv2.resize(self.analysis['mask'][k],(1080,1920),interpolation=cv2.INTER_LINEAR)
            layer=layer.copy()
            layer[:,:,3]=np.round(layer[:,:,3]*(1-mask.astype(np.float32)/255)).astype(np.uint8)
            return layer
        spec=self.plan.get('foreground')
        if not spec or i>=spec['end_frame']:return layer
        keys=spec['keys']; q=np.float32(keys[0][1])
        for (a,v),(b,w) in zip(keys,keys[1:]):
            if a<=i<=b:q=np.float32(v)+(np.float32(w)-np.float32(v))*((i-a)/(b-a));break
        if i>keys[-1][0]:q=np.float32(keys[-1][1])
        mask=np.zeros((960,540),np.uint8);cv2.fillPoly(mask,[np.round(q).astype(np.int32)],255)
        # Refine only the uncertain edge, leaving known foreground and background intact.
        kernel=np.ones((9,9),np.uint8); er=cv2.erode(mask,kernel); di=cv2.dilate(mask,kernel)
        seeds=np.where(er==255,1,np.where(di==0,0,np.where(mask==255,3,2))).astype(np.uint8)
        crop=seeds[:400].copy(); src=cv2.cvtColor(cv2.resize(frame,(540,960))[:400],cv2.COLOR_RGB2BGR)
        try:
            cv2.grabCut(src,crop,None,np.zeros((1,65),np.float64),np.zeros((1,65),np.float64),1,cv2.GC_INIT_WITH_MASK)
            mask[:400]=np.where((crop==1)|(crop==3),255,0).astype(np.uint8)
        except cv2.error:pass
        mask=cv2.resize(mask,(1080,1920),interpolation=cv2.INTER_LINEAR)
        mask=cv2.GaussianBlur(mask,(3,3),.65)
        layer=layer.copy();layer[:,:,3]=np.round(layer[:,:,3]*(1-mask.astype(np.float32)/255)).astype(np.uint8)
        return layer
    def apply(self,frame,i):
        k=self.analysis_index(i)
        if 'depth' in self.analysis and k is not None:
            from external_vfx import focus
            spec=self.plan['analysis']
            target=self.tracked_point(spec['focus_track_point'],i) if 'focus_track_point' in spec else spec['focus_point']
            protected=None
            if target is not None and spec.get('protect_subject'):
                mask=self.analysis['mask'][k]
                x=min(mask.shape[1]-1,round(target[0]*(mask.shape[1]-1)))
                y=min(mask.shape[0]-1,round(target[1]*(mask.shape[0]-1)))
                area=float(np.mean(mask>127))
                if not .01<=area<=.80 or mask[y,x]<=127:target=None
                else:protected=mask
            if target is not None:
                fade=spec.get('focus_fade_frames',0)
                strength=spec.get('focus_strength',.6)
                if fade:strength*=ease(min(k,self.analysis_end-i-1)/fade)
                if strength>0:
                    focused=focus(frame,self.analysis['depth'][k],target,strength,protected)
                    if not np.array_equal(frame,focused):self.applied_frames.add(i)
                    frame[:]=focused
                    self.logs.append({'frame':i,'depth_focus':True,'protected_subject':protected is not None})
            else:self.logs.append({'frame':i,'depth_focus':False,'reason':'uncertain_track_or_mask'})
        nodes=self.nodes(frame,i)
        secondary=next(self.second) if self.second is not None else None
        if secondary is not None and i>=self.plan.get('finish_secondary_at',10**9):
            return cv2.cvtColor(secondary,cv2.COLOR_RGB2RGBA)
        quad=self.plane(frame,i)
        portal=interp_keys(self.plan['portal'],i) if self.plan.get('portal') else 0
        if not nodes and not portal:return None
        req=json.dumps({'nodes':nodes,'dual':self.second is not None,'portal':portal}).encode()
        try:
            if self.plan.get('foreground') and not self.plan.get('projection') and getattr(self,'cached_req',None)==req:
                return self.visible_layer(frame,i,self.matte(frame,i,self.cached_layer))
            self.p.stdin.write(struct.pack('<I',len(req))+req)
            self.p.stdin.write(cv2.cvtColor(frame,cv2.COLOR_RGB2RGBA).tobytes())
            if self.second is not None:self.p.stdin.write(cv2.cvtColor(secondary,cv2.COLOR_RGB2RGBA).tobytes())
            self.p.stdin.flush()
            size=1080*1920*4
            data=self.p.stdout.read(size)
            if len(data)!=size:raise RuntimeError('VFX node returned incomplete layer')
            layer=np.frombuffer(data,np.uint8).reshape(1920,1080,4)
            if quad is not None:
                x,y,w,h=self.plan['projection']['source_rect']
                source=np.float32([[x,y],[x+w,y],[x+w,y+h],[x,y+h]])*2
                M=cv2.getPerspectiveTransform(source,np.float32(quad)*2)
                layer=warp_layer(layer,M,(1080,1920))
            if self.plan.get('foreground'):
                self.cached_req=req;self.cached_layer=layer
            return self.visible_layer(frame,i,self.matte(frame,i,layer))
        except Exception:
            self.close()
            raise
    def visible_layer(self,frame,i,layer):
        # A node being requested is not proof that it changed a visible pixel.
        # Alpha zero, exact matching pixels, and fully occluded effects don't count.
        if layer.shape[:2]==frame.shape[:2] and np.any((layer[:,:,3]>0)&np.any(layer[:,:,:3]!=frame[:,:,:3],axis=2)):
            self.applied_frames.add(i)
        return layer
    def execution(self):
        frames=sorted(self.applied_frames)
        return dict(status='applied' if frames else 'withheld_no_visible_measurement',applied_frames=frames,
                    analysis_window=[self.analysis_start,self.analysis_end])
    def close(self):
        if getattr(self,'closed',False):return
        self.closed=True
        if not self.p.stdin.closed:self.p.stdin.close()
        self.p.stdout.close()
        rc=self.p.wait()
        if rc:raise RuntimeError('VFX bridge exited: '+str(rc))
        if self.plan.get('trace'):
            with open(self.plan['trace'],'w') as f:json.dump(self.logs,f,indent=2)
