"""Exact handoff fixtures; no video files, paid models, or renders."""
import copy
import importlib.util
import json
import hashlib
from contextlib import nullcontext
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import spatial_context as S
import source_analysis as A
import context_vfx as V
import video_rules as R
import video_moments as M
from mobile_bundles import project_index
from direct import source_policy

HASH='a'*64

def box(label,x,y=.45):
    return dict(label=label,x=x,y=y,w=.18,h=.20,confidence=.91)

def data():
    return dict(seconds=3.,scenes=[[0,3]],talk=[],dead=[],sharp={'series':[10]*6},text=[],
                subjects=[dict(at=i/2,frame_width=540,frame_height=960,
                    detections=[box('chair',.30+i*.025),box('person',.40+i*.025)]) for i in range(6)],
                stream_metadata={'streams':[dict(codec_type='video',width=540,height=960,sample_aspect_ratio='1:1')]})

def candidate():
    q=[[.23,.58],[.77,.58],[.77,.88],[.23,.88]]
    return dict(first_ms=0,last_ms=500,first_quad=q,last_quad=q,inliers=32,rms_px=.2,
                coordinate_space='normalized_decoded_proxy',frame_width=540,frame_height=960)

def source(d=None):
    return dict(src='fixture.mp4',kind='video',digest=HASH,policy=dict(subject='inspection',use='inspection',
                windows=[dict(start=0,end=3.,use='inspection',evergreen=False)]),
                indexed_context=dict(moments=[dict(moment_id='review',scope='review',use='inspection',
                    start_ms=0,end_ms=3000,tags=dict(object=['chair']))]),
                technical_analysis=A.director_summary(d or data(),'video'))

def make_plan():
    return dict(story=dict(beats=[dict(beat='detail',effect='emphasis')]),shots=[
        dict(src='fixture.mp4',piece='footage',beat='detail',at=0,dur=2.5,camera='static',source_use='inspection')],
        source_context_handoff=dict(binding=dict(sources={'fixture.mp4':dict(
            working_sha256=HASH,analysis_sha256='b'*64)})))

class SpatialContext(unittest.TestCase):
    def test_continuous_tracks_relationships_and_scene_boundaries(self):
        d=data(); tracks=S.tracklets(d)
        self.assertEqual([len(t['observations']) for t in tracks],[6,6])
        visual=S.context(d,compact=True)
        self.assertIn('image_co_motion_candidate',visual['relationships'][0]['signals'])
        self.assertEqual(visual['physical_interaction'],'unresolved')
        self.assertEqual(visual['motion_observations'][0]['status'],'not_physical_action')
        d['scenes']=[[0,1.5],[1.5,3]]
        self.assertEqual([len(t['observations']) for t in S.tracklets(d)],[3]*4)
        d['subjects'][1]['detections']=[]
        self.assertEqual([len(t['observations']) for t in S.tracklets(d)],[3,3])

    def test_ambiguous_same_class_does_not_reassociate(self):
        d=data()
        for row in d['subjects']:row['detections']=[box('chair',.3),box('chair',.32)]
        self.assertEqual(S.tracklets(d),[])
        d['subjects']=[dict(at=0,detections=[box('chair',.3)]),
                       dict(at=.5,detections=[box('chair',.5)])]
        self.assertEqual(S.tracklets(d),[])

    def test_existing_label_to_index_to_director_and_exact_shot(self):
        response=dict(subject='inspection',confidence='high',description='Inspecting a chair',
            sensitive=[1],objects=['chair'],windows=[dict(start=0,end=3,use='inspection',
            visual_candidate=dict(action='holding',relation='held_candidate',participants=['person','chair'],material='concrete'))])
        label=R.checked_label(response,3.)
        self.assertEqual([(w['start'],w['end']) for w in label['windows']],[(0,1),(2,3)])
        self.assertEqual(label['windows'][0]['visual_candidate']['action'],'holding')
        self.assertIn('visual_candidate',R.label_format()['json_schema']['schema']['properties']['windows']['items']['properties'])
        label.update(kind='video')
        idx=M.matrix({HASH:label},[],{})
        src=source();src['policy']=source_policy(label,'video')
        memory=dict(labels={HASH:label},moment_index=idx)
        key='day-memory/'+hashlib.sha256(json.dumps(memory,sort_keys=True,allow_nan=False).encode()).hexdigest()+'.json'
        indexed=project_index(memory,{},[HASH],key)[HASH]
        src['indexed_context']=indexed
        moments=indexed['moments']
        self.assertEqual(len(moments),2)
        self.assertNotIn('object',moments[0]['tags'])
        self.assertEqual(moments[0]['tags']['visual_candidate_material'],['concrete'])
        self.assertFalse(V.timed_object_match(src,'chair',0,.5))
        ctx=S.context(data(),0,1000,src=src)
        self.assertEqual(ctx['label_visual_candidates'][0]['action'],'holding')
        self.assertEqual(ctx['material_hints'][0]['material'],'concrete')
        self.assertEqual(ctx['material_hints'][0]['status'],'vision_appearance_candidate_not_plane_identity')
        self.assertEqual(S.context(data(),1000,2000,src=src)['label_visual_candidates'],[])
        response['windows'][0]['visual_candidate']['action']='purchase'
        self.assertEqual(R.checked_label(response,3.)['subject'],'unknown')

    def test_technical_projection_shot_and_vfx_replay(self):
        d=data()
        for row in d['subjects']:row['detections']=row['detections'][:1]
        d['planar_observations']=dict(status='measured_candidates',patches=[candidate()])
        S.validate_planes(d)
        src=source(d);p=make_plan()
        self.assertEqual(src['technical_analysis']['visual_context']['track_count'],1)
        with patch.object(A,'load_manifest',return_value={src['src']:d}):
            A.shot_context(p,'none',{},[src],apply=True)
            ref=p['shots'][0]['source_context_ref']
            self.assertEqual(ref['visual_context']['tracks'][0]['track_id'],'t0:0')
            self.assertEqual(ref['visual_context']['planar_patches'],[candidate()])
            A.shot_context(p,'none',{},[src])
            # In the dependency-free workspace test the actual selector and
            # replay, but not the downstream CV import. Hosted preflight uses
            # the real validator, and the CV-specific test is separately gated.
            validation=nullcontext() if importlib.util.find_spec('cv2') else patch('effects_library.validate_shot')
            with validation:V.resolve(p,[src],apply=True)
            detail=p['shots'][0]['context_vfx_decision']
            self.assertEqual(detail['seed']['track_id'],'t0:0')
            self.assertEqual(detail['recipe'],'existing_tracked_subject_depth_focus')
            self.assertEqual(detail['surface_handoff']['status'],'material_unresolved')
            V.resolve(p,[src])
            ref['visual_context']['tracks'][0]['track_id']='wrong'
            with self.assertRaisesRegex(ValueError,'reference changed'):
                A.shot_context(p,'none',{},[src])

    def test_bad_plane_and_legacy_loss(self):
        d=data()
        self.assertEqual(S.context(d)['plane_status'],'legacy_not_measured')
        d['planar_observations']=dict(status='measured_candidates',patches=[candidate()])
        S.validate_planes(d)
        d['planar_observations']['patches'][0]['first_quad'][2]=[2.,.5]
        with self.assertRaises(ValueError):S.validate_planes(d)
        d['planar_observations']['patches']=[candidate()]
        d['scenes']=[[0,.4],[.4,3]]
        self.assertEqual(S.context(d)['planar_patches'],[])

    def test_reviewed_native_translation_and_refusal(self):
        d=data();d['planar_observations']=dict(status='measured_candidates',patches=[candidate()])
        ref=dict(source_sha256=HASH,working_sha256=HASH,source_window_ms=[0,1125],native_plane_geometry='full_frame_static_portrait_candidate',
                 stream_metadata=d['stream_metadata'],visual_context=S.context(d,0,1125))
        moment=dict(at=0,frames=27,source_context_ref=ref)
        with self.assertRaisesRegex(ValueError,'review'):S.reviewed_native_plane(moment,HASH)
        moment['context_plane_review']=dict(confirmed=True,source_context_sha256=V.sha(ref),patch_index=0,
                                           surface='concrete',aspect=1.2,focal_px=460)
        res=S.reviewed_native_plane(moment,HASH)
        self.assertEqual(res['surface'],'concrete');self.assertEqual(res['corners'][0],[124.2,556.8])
        with self.assertRaisesRegex(ValueError,'bytes'):S.reviewed_native_plane(moment,'b'*64)
        moment['context_plane_review']['surface']='wood'
        self.assertEqual(S.reviewed_native_plane(moment,HASH)['surface'],'wood')
        moment['context_plane_review']['surface']='glass'
        with self.assertRaisesRegex(ValueError,'profile'):S.reviewed_native_plane(moment,HASH)
        moment['context_plane_review']['surface']='concrete';ref['visual_context']['planar_patches']=[]
        with self.assertRaisesRegex(ValueError,'context'):S.reviewed_native_plane(moment,HASH)

    @unittest.skipUnless(importlib.util.find_spec('cv2'),'existing OpenCV not installed in local environment')
    def test_real_opencv_patch_and_native_provider_handoff(self):
        import cv2
        import numpy as np
        from video_tools.analyze import planar_patch
        from hunt_treatments import native_binding
        rng=np.random.default_rng(17)
        first=rng.integers(0,255,(480,270),dtype=np.uint8)
        second=cv2.warpAffine(first,np.float32([[1,0,3],[0,1,2]]),(270,480))
        measured=planar_patch(first,second,0,500)
        self.assertIsNotNone(measured)
        self.assertGreaterEqual(measured['inliers'],12)
        self.assertIsNone(planar_patch(np.zeros_like(first),np.zeros_like(second),0,500))
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);sourcefile=root/'source';plate=root/'plate';rig=root/'rig';rig.mkdir()
            sourcefile.write_bytes(b'fixture source bytes');plate.write_bytes(b'fixture plate bytes')
            (rig/'Tracked-Title.blend').write_bytes(b'fixture rig')
            from effects_library import sha
            d=data()
            for row in d['subjects']:row.update(frame_width=270,frame_height=480)
            d['planar_observations']=dict(status='measured_candidates',patches=[measured])
            S.validate_planes(d)
            ref=dict(source_sha256=HASH,working_sha256=sha(sourcefile),source_window_ms=[0,1125],native_plane_geometry='full_frame_static_portrait_candidate',
                stream_metadata=d['stream_metadata'],visual_context=S.context(d,0,1125))
            moment=dict(at=0,frames=27,source_context_ref=ref,
               context_plane_review=dict(confirmed=True,source_context_sha256=V.sha(ref),patch_index=0,
                                          surface='asphalt',aspect=1.2,focal_px=460))
            def sample(plate,corners,aspect,material,out):
                out.mkdir(parents=True);color=out/'color';height=out/'height'
                color.write_bytes(b'color');height.write_bytes(b'height')
                return dict(color=str(color),height=str(height),kind=material)
            with patch('hunt_treatments.track_plane',return_value={'poses':[]}) as track, \
                 patch('hunt_treatments.sample_surface',side_effect=sample) as sampler:
                out,receipt=native_binding(root,plate,sourcefile,moment,rig)
                self.assertEqual(out['surface']['kind'],'asphalt')
                self.assertEqual(receipt['identity']['source_context_sha256'],V.sha(ref))
                native_binding(root,plate,sourcefile,moment,rig)
                track.assert_called_once();sampler.assert_called_once()

if __name__=='__main__':unittest.main()
