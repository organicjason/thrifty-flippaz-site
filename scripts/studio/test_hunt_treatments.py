import unittest
from pathlib import Path
from hunt_treatments import base, inspection, track_plane
from effects_library import validate_shot

class HuntTreatmentTest(unittest.TestCase):
    def test_clean(self):
        shot=inspection('real.mp4',0,48,None,Path('trace.json'))
        self.assertEqual(shot,base('real.mp4',0,48))
    def test_reviewed_point(self):
        shot=inspection('real.mp4',0,48,[.5,.6],Path('trace.json'))
        validate_shot(shot)
        self.assertEqual([n['id'] for n in shot['vfx']['nodes']],['reticle.target','optical.loupe'])
    def test_invalid_point(self):
        with self.assertRaises(ValueError):
            inspection('real.mp4',0,48,[1.5,.6],Path('trace.json'))
    def test_bad_plane(self):
        with self.assertRaises(ValueError):
            track_plane('missing.mp4',[[0,0],[0,0],[0,0],[0,0]],1.)
if __name__=='__main__':unittest.main()
