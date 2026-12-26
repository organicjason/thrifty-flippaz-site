"""No source footage: exact synthetic provider/receipt and handoff controls."""
import copy
import importlib.util
import os
import unittest
from unittest.mock import patch
import numpy as np
import perception as P
import spatial_context as S
import context_vfx as V
from video_tools.studio_landmarks import ASSETS,RUNTIME
from test_spatial_context import data,candidate,source,make_plan
import source_analysis as A

def fixture():
    d=data()
    target=P.select_target(d)
    samples=[]
    for i in sorted(set(target['frames']+P.sparse_indices(d['seconds']))):
        pose=[[.4,.4,.9] for _ in range(33)]
        pose[15]=[.4,.4-i*.008,.9]
        samples.append(dict(frame=i,at_ms=P.frame_ms(i),hands=[dict(side='left',confidence=.9,
            points=[[.3+i*.002,.44]]*21)],pose=pose))
    n=len(target['frames']);masks=np.zeros((n,80,80),np.uint8)
    masks[:,24:48,14:44]=1
    depths=np.tile(np.linspace(0,1,80,dtype=np.float32),(n,80,1))
    points=np.array([[[.3+i*.002,.44] for i in range(n)]])
    seen=np.ones((1,n),bool)
    seen[0,7]=False
    dense=P.summarize_dense(target,masks,points,seen,depths,samples)
    d['planar_observations']=dict(status='measured_candidates',patches=[candidate()])
    d['perception']=dict(coordinate_space='normalized_decoded_proxy_15fps',
        landmarks=dict(status='measured_candidates',runtime=RUNTIME,assets={k:a[2] for k,a in ASSETS.items()},samples=samples),
        dense=dict(status='measured_candidates',target=target,provider_sha256='a'*64,registry_sha256='b'*64,samples=dense),
        surface_status='measured_appearance',surface_regions=[dict(patch_index=0,at_ms=0,rgb_median=[100,100,100],
            high_frequency_rms=.2,bright_fraction=.1,patch_sha256='c'*64,status='measured_appearance_not_material_identity')],
        world=dict(status='not_configured',samples=[]))
    return d

class Perception(unittest.TestCase):
    def test_exact_window_and_caps(self):
        d=data();t=P.select_target(d)
        self.assertEqual(t['track_id'],'t0:0')
        self.assertEqual(t['frames'],list(range(15)))
        self.assertEqual(len(P.sparse_indices(180)),64)
        d['scenes']=[[0,.3],[.3,3]]
        self.assertTrue(all(i>=5 for i in P.select_target(d)['frames']))
        for row in d['subjects']:row['frame_width']=960
        self.assertIsNone(P.select_target(d))

    def test_mask_depth_contact_and_loss(self):
        d=fixture();P.validate(d,d['perception'])
        context=P.context(d,0,1000)
        rows=context['dense_samples']
        self.assertEqual(rows[6]['status'],'visible_mask_supported')
        self.assertEqual(rows[7]['status'],'occluded_or_unsupported')
        self.assertEqual(rows[8]['status'],'visible_after_gap_not_reidentified')
        self.assertTrue(context['interaction_candidates'])
        self.assertLess(context['interaction_candidates'][0]['end_ms'],rows[7]['at_ms'])
        self.assertEqual(context['interaction_candidates'][0]['status'],'interaction_hypothesis_not_verified_action')
        self.assertTrue(P.context(d,0,1000)['landmark_samples'][0]['arms'])
        self.assertEqual(P.context(d,1000,2000)['dense_samples'],[])
        d['perception']['dense']['samples'][8]['status']='visible_mask_supported'
        with self.assertRaisesRegex(ValueError,'reidentification'):P.validate(d,d['perception'])

    def test_body_geometry_and_scene_guard(self):
        d=fixture();a,b=copy.deepcopy(d['perception']['landmarks']['samples'][:2])
        b['pose'][15]=[.4,.25,.9]
        self.assertEqual(P.body_motion([a,b],[[0,3]])[0]['status'],'pose_geometry_not_physical_action')
        self.assertEqual(P.body_motion([a,b],[[0,.04],[.04,3]]),[])
        b['pose'][15][2]=.2
        self.assertEqual(P.body_motion([a,b],[[0,3]]),[])

    def test_localized_patch_and_native_handoff(self):
        d=fixture();s=source(d)
        s['policy']['windows'][0]['visual_candidate']=dict(action='holding',relation='held_candidate',participants=['person','chair'],material='wood',material_region='lower_center_patch')
        c=S.context(d,0,1125,src=s)
        self.assertEqual(c['localized_surface_candidates'][0]['patch_sha256'],'c'*64)
        self.assertEqual(c['localized_surface_candidates'][0]['patch_index'],0)
        self.assertEqual(S.surface_handoff({'visual_context':c})['status'],'review_geometry_and_material_association')
        s['policy']['windows'][0]['visual_candidate']['material_region']='unknown'
        self.assertEqual(S.context(d,0,1125,src=s)['localized_surface_candidates'],[])
        self.assertEqual(P.context({},0,1000)['status'],'legacy_not_measured')

    def test_director_shot_replay_and_seed(self):
        d=fixture();s=source(d);p=make_plan()
        self.assertIn('perception',s['technical_analysis']['visual_context'])
        with patch.object(A,'load_manifest',return_value={s['src']:d}):
            A.shot_context(p,'none',{},[s],apply=True)
            shot=p['shots'][0];ref=shot['source_context_ref']
            self.assertEqual(V.stable_seed(shot,ref,60,s)['kind'],'source_dense_geometry_only')
            A.shot_context(p,'none',{},[s])
            ref['visual_context']['perception']['dense_samples'][0]['at_ms']=99
            with self.assertRaisesRegex(ValueError,'reference changed'):A.shot_context(p,'none',{},[s])

    def test_missing_provider_and_budget_fail_closed(self):
        d=data();P.reset_batch()
        with patch.dict(os.environ,{'TF_SOURCE_DENSE':'1'}), patch.object(P,'measure_landmarks',return_value=dict(status='not_configured',samples=[])), patch.object(P,'dense_measure',side_effect=RuntimeError), patch.object(P,'surface_measure',return_value=[]), patch.object(P,'world_measure',return_value=dict(status='not_configured',samples=[])):
            self.assertEqual(P.measure('fixture',d)['dense']['status'],'unavailable')
            self.assertEqual(P.measure('fixture',d)['dense']['status'],'unavailable')
            self.assertEqual(P.measure('fixture',d)['dense']['status'],'budget_deferred')
        P.reset_batch()

    @unittest.skipUnless(importlib.util.find_spec('cv2'),'OpenCV required for surface fixture')
    def test_real_rectified_appearance_and_profiles(self):
        from surface_material import PROFILES
        self.assertEqual(set(PROFILES),S.NATIVE_MATERIALS)
        d=data();d['planar_observations']=dict(status='measured_candidates',patches=[candidate()])
        image=np.full((960,540,3),[100,120,140],np.uint8)
        with patch.object(P,'read_rgb',return_value=iter([image])):
            r=P.surface_measure('fixture',d)[0]
        self.assertEqual(r['rgb_median'],[100,120,140])
        self.assertEqual(r['high_frequency_rms'],0.)
        self.assertEqual(r['status'],'measured_appearance_not_material_identity')

    def test_frozen_optional_provider_validation(self):
        d=fixture();w=d['perception']['world']
        w.update(status='evaluation_candidates',weights_sha256='e'*64,vocabulary=list(P.VOCABULARY),
           samples=[dict(frame=0,at_ms=0,candidates=[dict(label='jacket',confidence=.88,box=[.1,.1,.3,.3])])])
        P.validate(d,d['perception'])
        self.assertEqual(P.context(d,0,1000)['open_vocabulary_candidates'][0]['candidates'][0]['label'],'jacket')
        w['samples'][0]['candidates'][0]['label']='verified purchase'
        with self.assertRaisesRegex(ValueError,'open vocabulary'):P.validate(d,d['perception'])
        with patch.dict(os.environ,{'TF_YOLO_WORLD_MODEL':'/missing','TF_YOLO_WORLD_SHA256':'e'*64}):
            with self.assertRaisesRegex(ValueError,'weights'):P.world_config()

if __name__=='__main__':unittest.main()
