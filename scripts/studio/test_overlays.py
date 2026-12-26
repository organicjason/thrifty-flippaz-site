"""Motion graphics follow the plan's real words, times and boxes; bad values are refused before any frame is drawn."""
import unittest

import numpy as np

import overlays as O
import render


def frame(items, f, n=60):
    im = np.full((1920, 1080, 3), 120, np.uint8); O.draw(im, items, f, n); return im


class Overlays(unittest.TestCase):
    def test_house_colors_match_the_renderer(self):
        self.assertEqual((tuple(O.GOLD), tuple(O.WHITE)), (tuple(render.GOLD), tuple(render.WHITE)))

    def test_each_word_appears_when_he_says_it(self):
        items = [dict(kind='words', words=[[5, 'Make'], [20, 'money']], shade=0)]
        ink = [int((np.abs(frame(items, f).astype(int)-120).sum(2) > 60).sum()) for f in (2, 12, 40)]
        self.assertEqual(ink[0], 0); self.assertGreater(ink[1], 1000); self.assertGreater(ink[2], ink[1]*1.5)

    def test_only_the_spoken_word_is_gold(self):
        gold = lambda im: np.argwhere((np.abs(im.astype(int)-np.array(render.GOLD)).sum(2) < 12))[:, 1]
        items = [dict(kind='words', words=[[0, 'Make'], [20, 'money']], shade=0)]
        self.assertLess(gold(frame(items, 15)).mean(), gold(frame(items, 40)).mean())

    def test_wrong_values_are_refused(self):
        for bad in (dict(kind='words', words=[[70, 'late']]), dict(kind='words', words=[[9, 'b'], [3, 'a']]), dict(kind='clock', start=-1, end=5),
                    dict(kind='brackets', box=[.9, .1, .2, .8]), dict(kind='stamp', text=' '), dict(kind='sparkle')):
            self.assertTrue(O.problems([bad], 60), bad)
        self.assertEqual(O.problems([dict(kind='clock', start=387, end=434), dict(kind='stamp', text='SOLD')], 60), [])

    def test_the_stamp_waits_for_its_moment(self):
        items = [dict(kind='stamp', text='SOLD', at=30)]
        self.assertTrue((frame(items, 29) == 120).all()); self.assertFalse((frame(items, 45) == 120).all())


if __name__ == '__main__':
    unittest.main()
