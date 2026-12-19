"""Offline finder regression. Run python3 -I scripts/guide_images/test_find.py."""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import find


class SearchRounds(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        data = self.root / 'src/content/guide-data'
        data.mkdir(parents=True)
        (data / 'denim.json').write_text(json.dumps(dict(
            title='Vintage denim', category='Identification', slug='denim')))
        (self.root / 'denim.json').write_text(json.dumps({'sectionRequirements': [
            {'title': 'Stitching', 'photoTargets': [
                dict(query='denim stitching', description='Close view of seam', tag='Older')]}]}))
        self.out = self.root / 'out'
        self.mode = {}
        for mock in (patch.object(find, 'ROOT', str(self.root)), patch.object(find, 'GUIDES', str(data)),
                     patch.object(find, 'QUALITY', str(self.root)), patch.object(find.time, 'sleep'),
                     patch.object(find.urllib.request, 'urlopen', self.fetch),
                     patch.dict(os.environ, DEEPSEEK_API_KEY='')):
            mock.start()
            self.addCleanup(mock.stop)

    def fetch(self, req, timeout=None):
        if req.full_url == 'https://img.test/a.jpg':
            if self.mode['images'] == 'broken':
                raise TimeoutError()
            buf = io.BytesIO()
            Image.new('RGB', (400, 300), 'red').save(buf, 'JPEG')
            buf.seek(0)
            return buf
        commons = 'wikimedia.org' in req.full_url
        mode = self.mode['commons' if commons else 'images']
        if mode == 'timeout':
            raise TimeoutError()
        result = {'query': {'pages': {}}} if commons else {'results': []}
        if mode == 'error':
            result = {'error': {'code': 'ratelimited'}}
        if mode in ('one', 'broken'):
            result = {'results': [dict(url='https://img.test/a.jpg', license='cc0',
                foreign_landing_url='https://source.test/a', creator='Tester', title='Denim seam')]}
        return io.BytesIO(json.dumps(result).encode())

    def search(self, commons='empty', images='empty'):
        self.mode = dict(commons=commons, images=images)
        with patch.object(sys, 'argv', ['find.py', '--out', str(self.out), '--slug', 'denim']):
            find.main()
        return json.loads((self.out / 'denim/state.json').read_text())

    def test_failures_then_resume(self):
        for modes in [('timeout', 'timeout')] * 3 + [('timeout', 'empty')] * 3 + [
                ('empty', 'timeout'), ('error', 'empty'), ('empty', 'error'), ('empty', 'broken')]:
            state = self.search(*modes)
            self.assertFalse(state['complete'])
            self.assertEqual(state['points'][0]['tried'], [])
            self.assertEqual(state['points'][0].get('dry', 0), 0)
        state = self.search('empty', 'one')
        self.assertFalse(state['complete'])
        self.assertEqual(state['points'][0]['tried'], ['denim stitching'])
        files = list(self.out.glob('denim/r*/candidates.json'))
        self.assertEqual(len(files), 1)
        point = json.loads(files[0].read_text())['points'][0]
        self.assertEqual((point['section'], point['tag']), ('Stitching', 'Older'))
        self.assertEqual(point['candidates'][0]['license'], 'CC0')
        self.assertEqual(point['candidates'][0]['creator'], 'Tester')
        self.assertTrue(files[0].with_name('sheet.jpg').is_file())

    def test_two_valid_empty_rounds(self):
        self.assertFalse(self.search()['complete'])
        self.assertFalse(self.search('timeout')['complete'])
        self.assertTrue(self.search()['complete'])

    def test_dead_thumbnail_is_bounded(self):
        for _ in range(3):
            state = self.search('empty', 'broken')
        self.assertEqual(state['points'][0]['seen'], ['https://img.test/a.jpg'])
        self.assertFalse(state['complete'])

    def test_new_benchmark_reopens_legacy_state_and_keeps_matching_progress(self):
        self.search()
        state = self.search()
        path = self.out / 'denim/state.json'
        old = state['points'][0]
        state['points'].append(dict(point='legacy', query='old', done=True))
        path.write_text(json.dumps(state))
        plan = self.root / 'denim.json'
        record = json.loads(plan.read_text())
        record['sectionRequirements'][0]['photoTargets'].append(
            dict(query='modern denim seam', description='Later stitching', tag='Later'))
        plan.write_text(json.dumps(record))
        resumed = self.search()
        self.assertEqual(resumed['round'], 3)
        self.assertFalse(resumed['complete'])
        self.assertEqual(resumed['points'][0], old)
        self.assertEqual(resumed['points'][1]['tried'], ['modern denim seam'])
        self.assertEqual(resumed['points'][1]['tag'], 'Later')
        self.assertTrue(self.search()['complete'])
        self.assertEqual(self.search()['round'], 4)

    def test_no_plan_keeps_existing_state_and_pending_review(self):
        state = self.search(images='one')
        plan = self.root / 'denim.json'
        plan.unlink()
        self.assertEqual(self.search(), state)
        self.assertEqual(find.queue(str(self.out), 1), [])


if __name__ == '__main__':
    unittest.main()
