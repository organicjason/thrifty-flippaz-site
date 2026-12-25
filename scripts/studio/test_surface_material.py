import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
import cv2
import numpy as np
from surface_material import sample_surface

class SurfaceMaterialTest(unittest.TestCase):
    def test_unknown_surface(self):
        with self.assertRaises(ValueError):
            sample_surface('missing.mp4',[[0,0],[10,0],[10,10],[0,10]],1,'unknown','unused')
    def test_missing_plane(self):
        with self.assertRaises(ValueError):
            sample_surface('missing.mp4',[[0,0]]*4,1,'concrete','unused')
    def test_sampled_maps(self):
        rng=np.random.default_rng(8)
        plate=np.clip(180+rng.normal(0,9,(960,540,3)),0,255).astype(np.uint8)
        cap=MagicMock();cap.read.return_value=(True,plate)
        with tempfile.TemporaryDirectory() as temp, patch('surface_material.cv2.VideoCapture',return_value=cap):
            out=sample_surface('shot.mp4',[[80,200],[400,200],[400,600],[80,600]],.8,'concrete',temp)
            self.assertEqual(out['kind'],'concrete')
            self.assertLess(out['relief'],1)
            self.assertGreater(out['roughness'],.8)
            for key in ('height','color'):
                image=cv2.imread(out[key])
                self.assertEqual(image.shape[:2],(512,410))
                self.assertGreater(image.std(),0)
            cap.release.assert_called_once()
if __name__=='__main__':unittest.main()
