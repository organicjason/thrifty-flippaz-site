import json
import os
from pathlib import Path
import tempfile
import unittest
from effects_library import CATALOG, install, validate_shot, verify, root_from_env, native

def shot(**vfx):
    return {'piece':'footage','src':'source.mp4','dur':1,'output_frames':24,
            'vfx':{'nodes':[{'id':'reticle.target','progress_frames':[[0,0],[12,1]]}],**vfx}}

class EffectsLibraryTest(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual(len(CATALOG['node_ids']),31)
        self.assertEqual(len(set(CATALOG['node_ids'])),31)
        self.assertEqual(len(CATALOG['blender']),4)
    def test_native_studies_are_not_production_assets(self):
        self.assertEqual(CATALOG['blender']['product-reveal']['reference_role'],'rejected')
        for key in CATALOG['blender']:
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, 'Rejected|explicit --fixture'):
                    native(key,'missing-root','never-created.png',1)
        with self.assertRaisesRegex(ValueError,'Rejected'):
            native('product-reveal','missing-root','never-created.png',1,fixture=True)
        with self.assertRaisesRegex(ValueError,'manifest'):
            native('spatial-title','missing-root','never-created.png',1,fixture=True)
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
    @unittest.skipUnless(os.environ.get('TF_VFX_LIBRARY'),'private effects library not installed')
    def test_saved_plans(self):
        r=root_from_env()
        plans=list(r.glob('blender/*/plan.json'))+list(r.glob('studies/*/plans/*.json'))
        self.assertEqual(len(plans),10)
        for p in plans:
            for s in json.loads(p.read_text())['shots']:validate_shot(s)

if __name__=='__main__':unittest.main()
