import unittest
import tempfile
from unittest.mock import patch
from pathlib import Path
from hunt_treatments import base, inspection, track_plane,native_binding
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
    def test_native_binding_reuses_exact_scoped_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source';plate=root/'plate';rig=root/'rig';rig.mkdir()
            source.write_bytes(b'fixture source');plate.write_bytes(b'fixture plate');(rig/'Tracked-Title.blend').write_bytes(b'fixture rig')
            moment=dict(at=0,frames=27,plane=dict(corners=[[0,0],[1,0],[1,1],[0,1]],aspect=1))
            with patch('hunt_treatments.track_plane',return_value={'poses':[]}) as track:
                a,ref=native_binding(root,plate,source,moment,rig)
                b,again=native_binding(root,plate,source,moment,rig)
                self.assertEqual((a,ref),(b,again));track.assert_called_once()
    def test_bad_plane(self):
        with self.assertRaises(ValueError):
            track_plane('missing.mp4',[[0,0],[0,0],[0,0],[0,0]],1.)
if __name__=='__main__':unittest.main()
