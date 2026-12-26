"""Saved-observation and synthetic-array contracts; no footage/model/render calls."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np

import context_vfx as C
import external_vfx as E
from vfx_bridge import Bridge

def source():
    return dict(src='sample.mp4',kind='video',policy=dict(subject='object',use='inspection'),indexed_context=dict(moments=[dict(scope='review',use='inspection',start_ms=0,end_ms=2000,tags=dict(object=['chair']))]))

def shot():
    return dict(src='sample.mp4',piece='footage',at=0,dur=3,camera='static',beat='detail',
                source_context_ref=dict(source_sha256='a'*64,working_sha256='b'*64))

def text_observation(s):
    ref=s['source_context_ref']
    ref['native_ocr_hints']=[dict(canonical='Adidas',kind='brand',match='verified_text',at_ms=t) for t in (500,1000)]
    ref['native_ocr_geometry']=[dict(canonical='Adidas',at_ms=t,polygon=[[200,800],[420,800],[420,850],[200,850]],
          frame_width=1080,frame_height=1920,coordinate_space='native decoded frame pixels') for t in (500,1000)]
    return s

def detector(s):
    s['source_context_ref']['spatial_samples']=[dict(at=t,sample_index=i,frame_width=540,frame_height=960,
          detections=[dict(label='chair',confidence=.92,x=.32,y=.45,w=.2,h=.3)]) for i,t in enumerate((.5,1))]
    return s

def plan(shots,effect='evidence'):
    return dict(shots=shots,story=dict(beats=[dict(beat='detail',effect=effect,purpose='Show the relevant detail')]))


class ContextVFX(unittest.TestCase):
    def test_optical_selected_and_exact_replay(self):
        s=text_observation(shot());p=plan([s])
        C.resolve(p,[source()],apply=True)
        self.assertEqual(s['context_vfx_decision']['recipe'],'existing_hunt_optical_inspection')
        self.assertEqual(s['vfx']['analysis']['frame_window'],[15,75])
        self.assertEqual([n['id'] for n in s['vfx']['nodes']],['reticle.target','optical.loupe'])
        self.assertEqual(s['vfx']['nodes'][0]['opacity_frames'][0],[15,0])
        self.assertAlmostEqual(s['vfx']['analysis']['track_points'][0][0],310/1080,places=5)
        C.resolve(p,[source()])
        s['vfx']['nodes'][0]['w']+=1
        with self.assertRaisesRegex(ValueError,'changed'):C.resolve(p,[source()])
    def test_detector_depth_existing_tools(self):
        s=detector(shot());p=plan([s],'emphasis');C.resolve(p,[source()],apply=True)
        a=s['vfx']['analysis']
        self.assertEqual(a['depth_provider'],'video-depth-anything-small')
        self.assertEqual(a['track_points'],[[.32,.45]])
        self.assertEqual(a['mask_point'],[.32,.45]);self.assertTrue(a['protect_subject'])
        C.resolve(p,[source()])
    def test_ambiguous_or_unsafe_geometry_not_used(self):
        for change in ('person','ambiguous','landscape','ramp','screen','speech','unknown_dims','captions'):
            s=detector(shot());src=source()
            rows=s['source_context_ref']['spatial_samples']
            if change=='person':
                for r in rows:r['detections'][0]['label']='person'
            elif change=='ambiguous':rows[0]['detections'].append(copy.deepcopy(rows[0]['detections'][0]))
            elif change=='landscape':rows[0].update(frame_width=960,frame_height=540)
            elif change=='ramp':s['speed_ramp']='slow'
            elif change=='screen':src['policy']['subject']='screen'
            elif change=='speech':src['unattributed_speech_context']=[dict(start_ms=800,end_ms=950)]
            elif change=='unknown_dims':
                for r in rows:r.pop('frame_width');r.pop('frame_height')
            elif change=='captions':s['captions']=[dict(start=20,end=24,text='fixture')]
            p=plan([s],'emphasis');C.resolve(p,[src],apply=True);C.resolve(p,[src])
            self.assertNotIn('vfx',s,change)
    def test_manual_and_budget(self):
        p=plan([text_observation(shot()) for _ in range(4)])
        C.resolve(p,[source()],apply=True)
        self.assertEqual(sum('vfx' in s for s in p['shots']),3)
        self.assertEqual(p['shots'][3]['context_vfx_decision']['status'],'deferred_effect_budget')
        C.resolve(p,[source()])
        manual=shot();manual['vfx']={'nodes':[{'id':'reticle.target'}]}
        p=plan([manual],'calm_ritual');C.resolve(p,[source()],apply=True);C.resolve(p,[source()])
        self.assertEqual(manual['context_vfx_decision']['status'],'manual')
    def test_same_geometry_different_intent(self):
        for effect,expected in [('evidence','selected'),('emphasis','selected'),
                                ('calm_ritual','intent_not_supported_by_recipe'),
                                ('deadpan_comedy','intent_not_supported_by_recipe'),
                                ('momentum','intent_not_supported_by_recipe')]:
            s=text_observation(shot());p=plan([s],effect)
            C.resolve(p,[source()],apply=True);C.resolve(p,[source()])
            self.assertEqual(s['context_vfx_decision']['status'],expected)
            self.assertEqual(s['context_vfx_decision']['meaning']['effect'],effect)
        s=detector(shot());p=plan([s],'evidence')
        C.resolve(p,[source()],apply=True)
        self.assertNotIn('vfx',s)  # a detector box does not prove identity
        s=text_observation(shot());p={'shots':[s]}
        C.resolve(p,[source()],apply=True)
        self.assertEqual(s['context_vfx_decision']['status'],'intent_unavailable')
        s=text_observation(shot());p=plan([s])
        C.resolve(p,[source()],apply=True)
        p['story']['beats'][0]['effect']='calm_ritual'
        with self.assertRaisesRegex(ValueError,'changed'):C.resolve(p,[source()])

    def test_timed_interior_and_search_remain_distinct(self):
        for use,kind,effect,expected in [
                ('interior','store','place','selected'),
                ('interior','brand','place','no_qualified_spatial_anchor'),
                ('search','brand','emphasis','not_applicable_shot')]:
            s=text_observation(shot());s['source_use']=use
            for hint in s['source_context_ref']['native_ocr_hints']:hint['kind']=kind
            src=source();src['policy']=dict(subject='entry' if use=='interior' else 'inspection',
                                           use='arrival' if use=='interior' else 'inspection')
            p=plan([s],effect);C.resolve(p,[src],apply=True);C.resolve(p,[src])
            decision=s['context_vfx_decision']
            self.assertEqual(decision['meaning']['source_use'],use)
            self.assertEqual(decision['meaning']['context_role'],'place_context' if use=='interior' else None)
            self.assertEqual(decision['status'],expected)

    def test_unknown_audio_is_not_silence(self):
        src=source();src['full_audio_activity']=[[.2,.7]]
        s=text_observation(shot());p=plan([s])
        C.resolve(p,[src],apply=True)
        self.assertEqual(s['context_vfx_decision']['status'],'speech_priority')

    def test_active_window_and_visibility(self):
        b=Bridge.__new__(Bridge)
        b.analysis_start,b.analysis_end=12,36
        b.plan={'nodes':[],'analysis':{'depth_provider':'video-depth-anything-small','focus_point':[.5,.5],
            'focus_track_point':0,'protect_subject':True,'focus_strength':.32,'focus_fade_frames':6}}
        b.analysis={'depth':np.ones((24,12,12)), 'mask':np.zeros((24,12,12),np.uint8),
                    'tracks':np.ones((1,24,2))*.5,'visible':np.ones((1,24),bool)}
        b.analysis['mask'][:,3:9,3:9]=255
        b.analysis['visible'][0,8]=False
        b.second=None;b.logs=[];b.applied_frames=set()
        frame=np.zeros((24,24,3),np.uint8)
        with patch.object(E,'focus',return_value=np.full_like(frame,12)) as focus:
            for i in (11,12,18,20,35,36):b.apply(frame,i)
            focus.assert_called_once()
        self.assertEqual(b.execution(),dict(status='applied',applied_frames=[18],analysis_window=[12,36]))
        self.assertIsNone(b.tracked_point(0,11))
        self.assertIsNone(b.tracked_point(0,20))
        self.assertEqual(E.frame_window({'frame_window':[12,72]},90),(12,72))
        with self.assertRaises(ValueError):E.frame_window({'frame_window':[12,73]},90)
    def test_private_exact_cache_roundtrip_and_conflict(self):
        import source_analysis
        fake={}
        def run(cmd,*a):
            import json
            if cmd=='mkdir':return b''
            if cmd=='lsjson':return json.dumps([dict(Name=k.rsplit('/',1)[-1]) for k in fake]).encode()
            if cmd=='copyto':
                left,right=a[:2]
                if left.startswith('tf:'):Path(right).write_bytes(fake[left])
                else:fake[right]=Path(left).read_bytes()
                return b''
            raise AssertionError(a)
        with tempfile.TemporaryDirectory() as t,patch.object(source_analysis.Cache,'command',side_effect=run):
            p=Path(t)/('a'*64+'.npz');p.write_bytes(b'fixture')
            store=E.PrivateMeasurements('tf:private','a'*64);store.publish(p)
            p.unlink()
            E.PrivateMeasurements('tf:private','a'*64).restore(p)
            self.assertEqual(p.read_bytes(),b'fixture')
            p.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'conflict'):store.publish(p)

class ExecutionQuality(unittest.TestCase):
    def test_keys_are_hit_without_overshoot_or_velocity_jump(self):
        from vfx_bridge import interp_keys
        keys=[[0,0],[0,0],[7,1],[41,1],[48,0]]
        for f,v in keys:self.assertAlmostEqual(interp_keys(keys,f),v)
        path=np.array([interp_keys(keys,f) for f in np.arange(0,48.01,.05)])
        self.assertTrue(((path>=0)&(path<=1)).all())
        speed=np.diff(path)/.05
        self.assertLess(np.abs(np.diff(speed)).max(),.01)       # linear keys jump by 1/7 per frame
        self.assertTrue(np.allclose(path[160:800],1))             # holds stay held

    def test_track_smoothing_removes_jitter_and_withholds_a_jump(self):
        rng=np.random.default_rng(1);n=48;t=np.arange(n)
        true=np.stack([.3+.004*t,.5+.05*np.sin(t/15)],axis=1).astype(np.float32)
        raw=true+rng.normal(0,1,(n,2))*np.array([2/1080,2/1920])
        raw[20]+=[60/1080,0]
        visible=np.ones((1,n),bool);visible[0,33:36]=False
        out,seen,report=E.stabilize(raw[None].astype(np.float32),visible,8.)
        self.assertFalse(seen[0,20]);self.assertFalse(seen[0,33:36].any())
        self.assertEqual(int(seen.sum()),n-4);self.assertEqual(report['withheld_frames'],1)
        px=np.array([1080,1920]);ok=seen[0]
        self.assertLess(np.linalg.norm((out[0]-true)*px,axis=1)[ok].mean(),np.linalg.norm((raw-true)*px,axis=1)[ok].mean())

    def test_defocus_mixes_light_not_encoded_values(self):
        frame=np.zeros((160,160,3),np.uint8);frame[:,80:]=255
        d=np.zeros((160,160),np.float32);d[:80]=1.;d[80:]=0.
        out=E.focus(frame,d,[.5,.95],1.)
        # A half-covered blur is half the light: about 188 in sRGB, not 128.
        self.assertGreater(int(out[10,80,0]),170);self.assertLess(int(out[10,80,0]),205)
        self.assertTrue((out[150]==frame[150]).all())

    def test_warped_graphics_have_no_dark_fringe(self):
        import cv2
        from vfx_bridge import warp_layer
        layer=np.zeros((200,200,4),np.uint8);layer[50:150,50:150]=[255,199,44,255]
        out=warp_layer(layer,np.float32([[1,0,.5],[0,1,.5],[0,0,1]]),(200,200))
        edge=(out[:,:,3]>10)&(out[:,:,3]<245)
        self.assertTrue(edge.any())
        self.assertLess(np.abs(out[edge][:,:3].astype(int)-[255,199,44]).max(),3)

    @unittest.skipUnless(__import__('os').environ.get('TF_VFX_LIBRARY'),'private model library not installed')
    def test_registered_models_track_a_known_synthetic_motion(self):
        import cv2
        from effects_library import quality_profile
        q=quality_profile()['analysis'];rng=np.random.default_rng(5);n=8
        noise=lambda s:cv2.GaussianBlur(rng.integers(0,255,(1920,1080,3),np.uint8),(0,0),s)
        back,face=noise(9)//2+60,noise(4)
        frames=[];truth=[];masks=[]
        for i in range(n):
            c=(400+14*i,900+6*i);m=np.zeros((1920,1080),np.uint8);cv2.ellipse(m,c,(190,240),0,0,360,255,-1,cv2.LINE_AA)
            obj=np.clip(np.roll(face,(6*i,14*i),(0,1)).astype(float)*[.4,.5,1.]+[0,20,60],0,255);a=m[...,None]/255
            frames.append((back*(1-a)+obj*a).astype(np.uint8));truth.append([c[0]/1080,c[1]/1920]);masks.append(m)
        frames=np.stack(frames);root=E.cache_root()
        xy,visible=E.track(root,frames,[truth[0]],q['tapir'])
        err=np.linalg.norm((xy[0]-truth)*[1080,1920],axis=1)
        print('TAPIR synthetic error, delivery px: mean %.2f max %.2f visible %d/%d'%(err.mean(),err.max(),visible.sum(),n))
        self.assertLess(err[visible[0]].max(),24)
        mask=E.segment(root,frames[:3],truth[0],tuple(q['plate']),soft=True)
        self.assertEqual(mask.shape,(3,1920,1080))
        iou=[((m>127)&(t>127)).sum()/((m>127)|(t>127)).sum() for m,t in zip(mask,masks)]
        print('SAM2 synthetic IoU:',[round(float(v),3) for v in iou])
        self.assertGreater(min(iou),.5)

if __name__=='__main__':unittest.main()
