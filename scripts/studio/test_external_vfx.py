import tempfile
import unittest
from pathlib import Path
import numpy as np
from external_vfx import validate, focus, lock, verified, install, cutout
from effects_library import validate_shot

class ExternalVFX(unittest.TestCase):
    def test_bounds(self):
        validate({'mask_point':[0.4,.5],'holdout':True},24)
        validate({'track_points':[[.1,.2]]},48)
        validate({'depth_provider':'depth-anything-v2-small','focus_point':[.5,.5]},12)
        for bad in ({'mask_point':[-.1,.5]}, {'holdout':True},
                    {'track_points':[]}, {'depth_provider':'large','focus_point':[.5,.5]}):
            with self.assertRaises(ValueError): validate(bad,24)
        with self.assertRaises(ValueError): validate({'mask_point':[.5,.5]},49)
    def test_node_binding(self):
        shot={'piece':'footage','src':'clip.mp4','output_frames':12,'dur':.5,
              'vfx':{'nodes':[{'id':'reticle.target','track_point':0}],
                     'analysis':{'track_points':[[.5,.4]]}}}
        validate_shot(shot)
        shot['vfx']['nodes'][0]['track_point']=1
        with self.assertRaises(ValueError): validate_shot(shot)
    def test_focus(self):
        frame=np.zeros((60,60,3),dtype=np.uint8)
        frame[:,::2]=255
        d=np.zeros((30,30),dtype=np.float32);d[:,15:]=1
        out=focus(frame,d,[.25,.5],1)
        self.assertEqual(out.shape,frame.shape)
        self.assertTrue(np.array_equal(out[:,4:20],frame[:,4:20]))
        self.assertGreater(np.mean(np.abs(out[:,40:].astype(float)-frame[:,40:])),20)
    def test_birefnet_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError, "network-isolated"):
            cutout(None, None)
    def test_registry(self):
        self.assertEqual(len(lock()['files']),15)
        self.assertTrue(all(len(a['sha256'])==64 and a['bytes']>0 for a in lock()['files'].values()))
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError): verified(d,'models/sam2.1_hiera_tiny.pt')

if __name__=='__main__':unittest.main()
