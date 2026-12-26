import json
import os
import subprocess
import unittest
import tempfile
import cv2
import numpy as np
from unittest.mock import patch
from pathlib import Path
from hunt_treatments import base, inspection, track_plane,native_binding
from effects_library import validate_shot

def synthetic_plate(path,aspect=2.,focal=620.,frames=34,wobble=0.):
    """A textured plane under a known moving camera: ground truth without any footage."""
    from effects_library import lossless_args
    rng=np.random.default_rng(3)
    tex=cv2.GaussianBlur(rng.integers(0,255,(1024,1024),np.uint8),(0,0),3)
    tex=cv2.cvtColor(cv2.normalize(tex,None,40,215,cv2.NORM_MINMAX),cv2.COLOR_GRAY2BGR)
    K=np.array([[focal,0,270],[0,focal,480],[0,0,1.]])
    def quad(size,i):
        a,h=size;obj=np.array([[-a/2,h/2,0],[a/2,h/2,0],[a/2,-h/2,0],[-a/2,-h/2,0]])
        r=np.array([2.2+.004*i,.02*np.sin(i/6),.06-.003*i]);t=np.array([.05-.006*i,.25,3.6-.012*i])
        return cv2.projectPoints(obj,r,t,K,None)[0].reshape(4,2).astype(np.float32)
    enc=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','1080x1920','-r','30','-i','-',
        '-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv444p',*lossless_args(),str(path)],stdin=subprocess.PIPE)
    truth=[]
    for i in range(frames):
        big=quad((aspect*2.2,2.2),i)*2
        if wobble:big+=rng.normal(0,wobble,(4,2)).astype(np.float32)
        M=cv2.getPerspectiveTransform(np.float32([[0,0],[1024,0],[1024,1024],[0,1024]]),big)
        frame=np.full((1920,1080,3),70,np.uint8)
        cv2.warpPerspective(tex,M,(1080,1920),dst=frame,flags=cv2.INTER_AREA,borderMode=cv2.BORDER_TRANSPARENT)
        enc.stdin.write(frame.tobytes());truth.append(quad((aspect,1.),i))
    enc.stdin.close()
    if enc.wait():raise RuntimeError('fixture encode failed')
    return truth


class HuntTreatmentTest(unittest.TestCase):
    def test_clean(self):
        shot=inspection('real.mp4',0,60,None,Path('trace.json'))
        self.assertEqual(shot,base('real.mp4',0,60))
    def test_reviewed_point(self):
        shot=inspection('real.mp4',0,60,[.5,.6],Path('trace.json'))
        validate_shot(shot)
        self.assertEqual([n['id'] for n in shot['vfx']['nodes']],['reticle.target','optical.loupe'])
    def test_invalid_point(self):
        with self.assertRaises(ValueError):
            inspection('real.mp4',0,60,[1.5,.6],Path('trace.json'))
    def test_native_binding_reuses_exact_scoped_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source';plate=root/'plate';rig=root/'rig';rig.mkdir()
            source.write_bytes(b'fixture source');plate.write_bytes(b'fixture plate');(rig/'Tracked-Title.blend').write_bytes(b'fixture rig')
            moment=dict(at=0,frames=34,plane=dict(corners=[[0,0],[1,0],[1,1],[0,1]],aspect=1))
            with patch('hunt_treatments.track_plane',return_value={'poses':[]}) as track:
                a,ref=native_binding(root,plate,source,moment,rig)
                b,again=native_binding(root,plate,source,moment,rig)
                self.assertEqual((a,ref),(b,again));track.assert_called_once()
    def test_bad_plane(self):
        with self.assertRaises(ValueError):
            track_plane('missing.mp4',[[0,0],[0,0],[0,0],[0,0]],1.)
    def test_plane_track_meets_delivery_pixel_tolerance(self):
        with tempfile.TemporaryDirectory() as tmp:
            plate=Path(tmp)/'plate.mp4';truth=synthetic_plate(plate)
            # The review states only an approximate aspect and no focal.
            data=track_plane(plate,truth[0].tolist(),1.85)
            self.assertEqual(data['focal_source'],'solved')
            self.assertLess(abs(data['aspect']-2.),.1)
            for pose,q in zip(data['poses'],truth):
                self.assertLess(pose['pose_rms_delivery_px'],4.)
                self.assertLess(pose['flow_rms_delivery_px'],1.5)
                self.assertLess(np.linalg.norm((np.array(pose['center'])-q.mean(axis=0))*2),4.)
    def test_wrong_plane_model_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            plate=Path(tmp)/'plate.mp4';truth=synthetic_plate(plate)
            with self.assertRaisesRegex(ValueError,'pose inaccurate'):track_plane(plate,truth[0].tolist(),1.2)
    @unittest.skipUnless(os.environ.get('TF_VFX_LIBRARY'),'private effects library not installed')
    def test_registered_native_title_end_to_end_without_footage(self):
        from hunt_treatments import render as treat
        from effects_library import quality_profile
        with tempfile.TemporaryDirectory() as tmp:
            tmp=Path(tmp);media=tmp/'media';media.mkdir();truth=synthetic_plate(media/'synthetic.mp4')
            spec=dict(quality_profile='preview',moments=[dict(role='arrival',src='synthetic.mp4',at=0,frames=34,
                plane=dict(corners=np.clip(truth[0],0,[539,959]).tolist(),aspect=2.,surface='concrete'))])
            out=treat(spec,media,tmp/'work',tmp/'out.mp4')
            size=[r for r in subprocess.check_output(['ffprobe','-v','error','-count_frames','-select_streams','v','-show_entries',
                'stream=width,height,nb_read_frames','-of','csv=p=0',str(out)],text=True).strip().split(',')]
            self.assertEqual(size,['1080','1920','34'])
            comp=tmp/'work/arrival/media/composited.mp4'
            stream=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v','-show_entries',
                'stream=width,height,pix_fmt,color_space,bit_rate','-of','json',str(comp)]))['streams'][0]
            self.assertEqual((stream['width'],stream['height']),(1080,1920))
            print('Native compositor output:',stream)
            def first(p):
                c=cv2.VideoCapture(str(p));ok,f=c.read();c.release();self.assertTrue(ok);return f.astype(np.float32)
            corner=lambda f:f[60:260,60:1020]             # away from the title
            err=np.abs(corner(first(comp))-corner(first(tmp/'work/arrival/media/stable.mp4'))).mean()
            print('Mean change outside the title, 8-bit levels:',round(float(err),2))

if __name__=='__main__':unittest.main()
