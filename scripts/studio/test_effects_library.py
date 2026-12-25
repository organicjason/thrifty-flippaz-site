import json
import os
from pathlib import Path
import tempfile
import unittest
from effects_library import CATALOG, quality_profile, retime_plan, native_env, install, validate_shot, verify, root_from_env, native

def shot(**vfx):
    return {'piece':'footage','src':'source.mp4','dur':1,'output_frames':30,
            'vfx':{'nodes':[{'id':'reticle.target','progress_frames':[[0,0],[12,1]]}],**vfx}}

class EffectsLibraryTest(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual(len(CATALOG['node_ids']),31)
        self.assertEqual(len(set(CATALOG['node_ids'])),31)
        self.assertEqual(len(CATALOG['blender']),5)
    def test_native_studies_are_not_production_assets(self):
        self.assertEqual(CATALOG['blender']['product-reveal']['reference_role'],'rejected')
        for key in CATALOG['blender']:
            if key=='optical-acquisition':continue
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, 'Rejected|explicit --fixture'):
                    native(key,'missing-root','never-created.png',1)
        with self.assertRaisesRegex(ValueError,'Rejected'):
            native('product-reveal','missing-root','never-created.png',1,fixture=True)
        with self.assertRaisesRegex(ValueError,'manifest'):
            native('spatial-title','missing-root','never-created.png',1,fixture=True)
    def test_acquisition_is_explicit_owner_recipe(self):
        from effects_library import acquisition_recipe
        self.assertEqual(CATALOG['blender']['optical-acquisition']['reference_role'],'owner-recipe')
        with self.assertRaisesRegex(ValueError,'owner-authored'):
            acquisition_recipe(None,None)
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(ValueError,'manifest'):
                acquisition_recipe(t,'0'*64)
    def test_native_plate_is_static(self):
        from motion import camera_params,zoom_at
        shot={'piece':'footage','camera':'static','focal':[.5,.5]}
        self.assertEqual(camera_params(shot),(1.,1.,.5,.5))
        self.assertEqual([zoom_at(shot,i,120) for i in (0,60,119)],[1.,1.,1.])
    def test_valid(self):
        validate_shot(shot())
    def test_unknown(self):
        with self.assertRaises(ValueError):
            validate_shot(shot(nodes=[{'id':'not.a.node'}]))
    def test_hold_and_redundant(self):
        validate_shot(shot(nodes=[{'id':'rule.gold','progress_frames':[[0,0],[0,0],[12,1],[48,1]]}]))
    def test_conflicting_key(self):
        with self.assertRaises(ValueError):
            validate_shot(shot(nodes=[{'id':'rule.gold','progress_frames':[[0,0],[0,1]]}]))
    def test_secondary(self):
        with self.assertRaises(ValueError):
            validate_shot(shot(secondary={'piece':'footage','src':'../outside.mp4','dur':1}))
    def test_screen(self):
        with self.assertRaises(ValueError):validate_shot({**shot(),'owner_screen':True})
    def test_no_model_selection(self):
        with self.assertRaises(ValueError):validate_shot(shot(),allow_manual=False)
    def test_wrong_archive(self):
        with tempfile.TemporaryDirectory() as t:
            a=Path(t)/'bad.zip';a.write_bytes(b'bad')
            with self.assertRaises(ValueError):install(a,Path(t)/'target')
            self.assertFalse((Path(t)/'target').exists())
    def test_wrong_manifest(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t)/'manifest.json').write_text('{}')
            with self.assertRaises(ValueError):verify(t)
    def test_quality_profiles_are_explicit(self):
        final,preview=quality_profile(),quality_profile('preview')
        self.assertEqual(final['name'],'final')
        self.assertTrue(final['gate']);self.assertFalse(preview['gate'])
        with self.assertRaisesRegex(ValueError,'Unknown Studio quality'):quality_profile('draft')
        with self.assertRaisesRegex(ValueError,'Unknown Studio quality'):quality_profile('')
        self.assertGreater(final['cycles']['samples'],preview['cycles']['samples'])
        self.assertLess(final['cycles']['noise_threshold'],preview['cycles']['noise_threshold'])
        self.assertLess(final['encode']['crf'],preview['encode']['crf'])
        self.assertEqual(final['cycles']['resolution_scale'],100)
        self.assertEqual(json.loads(native_env(final)['TF_NATIVE_QUALITY']),final)
    def test_saved_24fps_effects_keep_their_time(self):
        from effects_library import retime_choreography
        old=dict(shots=[dict(piece='footage',src='a.mp4',dur=1,output_frames=24,vfx=dict(nodes=[dict(id='rule.gold',progress_frames=[[0,0],[12,1]])],
            analysis=dict(track_points=[[.5,.5]],frame_window=[0,24])))])
        plan=retime_plan(old);s=plan['shots'][0]
        self.assertEqual((s['output_frames'],s['dur'],s['vfx']['nodes'][0]['progress_frames'],s['vfx']['analysis']['frame_window']),(30,1,[[0,0],[15,1]],[0,30]))
        self.assertIs(retime_plan(plan),plan);self.assertEqual(s['output_frames'],30)
        m=retime_choreography(dict(frames=120,approach_frames=48,type_start=49,active_end=97,**{k:[[1,0],[25,1]] for k in ('camera','growth','depth','type_position','type_opacity')}))
        self.assertEqual((m['frames'],m['approach_frames'],m['type_start'],m['active_end'],m['camera']),(150,60,61,121,[[1,0],[31,1]]))
    def test_native_scripts_use_the_registered_quality_only(self):
        here=Path(__file__).parent
        for name in ('native_acquisition.py','native_spatial_bind.py'):
            text=(here/name).read_text()
            self.assertIn('apply_quality(s',text)
            self.assertNotIn('cycles.samples',text);self.assertNotIn('use_denoising',text)
    @unittest.skipUnless(os.environ.get('TF_VFX_LIBRARY'),'private effects library not installed')
    def test_saved_plans(self):
        r=root_from_env()
        plans=list(r.glob('blender/*/plan.json'))+list(r.glob('studies/*/plans/*.json'))
        self.assertEqual(len(plans),10)
        for p in plans:
            for s in retime_plan(json.loads(p.read_text()))['shots']:validate_shot(s)

if __name__=='__main__':unittest.main()
