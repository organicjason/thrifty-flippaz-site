"""The green photo card used by the approved videos."""
import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import numpy as np
from PIL import Image
import render as R

class PhotoCard(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.media=Path(self.tmp.name)
        for name,color in (('a.jpg',(200,30,30)),('b.jpg',(30,30,200))):Image.new('RGB',(900,1200),color).save(self.media/name)
    def tearDown(self):self.tmp.cleanup()
    def last(self,**k):
        shot=dict(piece='photo_card',dur=2.5,**k);out=list(R.shot_frames_b(shot,str(self.media)))
        self.assertEqual(len(out),75);return out
    def test_photo_and_gold_payoff_arrive_in_order(self):
        f=self.last(src='a.jpg',kicker='K',lines=['Setup.','Payoff.'],graphic_attack_frame=40)
        self.assertGreater(f[-1][600,540,0],150)
        gold=lambda x:int(((x[1300:1700]==R.GOLD).all(-1)).sum())
        self.assertEqual(gold(f[30]),0);self.assertGreater(gold(f[-1]),200)
    def test_row_uses_every_photo_and_the_closing_card_needs_none(self):
        f=self.last(photos=['a.jpg','b.jpg'],lines=['A','B'])[-1]
        self.assertGreater(f[600,200,0],150);self.assertGreater(f[600,900,2],150)
        end=self.last(lines=['Hold.','Clamps.'],after=['One.'])[-1]
        self.assertGreater(int((end[900:1400].astype(int).sum(-1)>600).sum()),200)
    def test_four_photos_are_refused(self):
        with self.assertRaises(ValueError):self.last(photos=['a.jpg']*4,lines=['A'])

if __name__=='__main__':unittest.main()
