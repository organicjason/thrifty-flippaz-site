"""Offline tests. Run with python3 -m unittest discover -s scripts/studio."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import workspace as w


class TestWorkspace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ids = ['a' * 24, 'b' * 24]

    @staticmethod
    def download(key, directory):
        path = directory / 'source.MOV'
        path.write_text(key)
        return path

    def build(self):
        with patch.object(w, 'fetch', self.download):
            mapping = w.stage(self.ids, self.root / 'media')
        plan = {'shots': [{'src': name} for name in mapping]}
        w.attach(plan, mapping, Path(__file__))
        return plan

    def test_same_names_resume_after_rename(self):
        plan = self.build()
        media = self.root / 'next'
        media.mkdir()
        self.assertEqual(w.names(plan), ['002_source.MOV', 'source.MOV'])
        with patch.object(w, 'fetch', self.download):
            w.restore(plan, media)
        self.assertEqual([p.read_text() for p in sorted(media.iterdir())], self.ids[::-1])
        with patch.object(w, 'fetch', side_effect=AssertionError('unnecessary download')):
            w.restore(plan, media)

    def test_changed_file(self):
        plan = self.build()
        (self.root / 'media/source.MOV').write_text('changed')
        with self.assertRaisesRegex(ValueError, 'Local source changed'):
            w.restore(plan, self.root / 'media')

    def test_wrong_revision_and_old_plan(self):
        plan = self.build()
        plan['studio']['renderer'] = {}
        with self.assertRaisesRegex(ValueError, 'Renderer'):
            w.restore(plan, self.root)
        with self.assertRaisesRegex(ValueError, 'Legacy'):
            w.restore({'shots': []}, self.root)

    def test_unknown_file(self):
        with self.assertRaisesRegex(ValueError, 'unstaged'):
            w.attach({'shots': [{'src': 'missing.mov'}]}, {}, self.root)
        with self.assertRaisesRegex(ValueError, 'filename'):
            w.names({'shots': [{'src': '../file'}]})


class TestAutomaticStory(unittest.TestCase):
    def setUp(self):
        keys=['a'*64,'b'*64,'c'*64]
        self.keys=keys
        self.labels={h:dict(kind='video',private=False,ids=[h[:24]],use='inspection',
            duration=10,captured=1000+i) for i,h in enumerate(keys)}
        self.live={h[:24]:('library','md5',h) for h in keys}
        moments={}
        bystory={}
        for h,unit in zip(keys,['same','same','other']):
            mid='m'+h[:1]
            moments[mid]=dict(source=h,start_ms=0,end_ms=10000,scope='review',retain='protect',
                              tags={'unit':[unit]})
            bystory.setdefault('story',[]).append(mid)
        self.memory=dict(labels=self.labels,moment_index=dict(by={'story':bystory},moments=moments))

    def test_exact_shared_unit_excludes_different_item_same_story(self):
        result=w.story_choices(self.memory,self.labels,self.live,set())
        self.assertEqual(set(result['selection']),set(self.keys[:2]))

    def test_hold_prevents_group(self):
        with self.assertRaisesRegex(ValueError,'No story'):
            w.story_choices(self.memory,self.labels,self.live,{self.keys[0]})

    def test_sensitive_seconds_removed(self):
        self.labels[self.keys[0]]['sensitive_seconds']=[2]
        result=w.story_choices(self.memory,self.labels,self.live,set())
        for span in result['selection'][self.keys[0]]['windows']:
            self.assertFalse(span['start']<3 and span['end']>2)

    def test_unresolved_candidate_not_used(self):
        self.labels[self.keys[1]]['candidate_unit']='guess'
        with self.assertRaisesRegex(ValueError,'No story'):
            w.story_choices(self.memory,self.labels,self.live,set())
