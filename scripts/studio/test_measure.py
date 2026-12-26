"""Offline: the measure-only path stays private, skips held clips and requests no model."""
import contextlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import yaml

import measure
import test_evidence_behavior as T
import video_labels as L

A, B, C = 'a'*24, 'b'*24, 'c'*24


class Measure(unittest.TestCase):
    def test_report_scores_eligible_clips_and_prints_counts_only(self):
        data = dict(T.clip(**T.HELD), price_text=[])
        staged = {'one.mov': dict(id=A, sha256='1'*64), 'held.mov': dict(id=B, sha256='2'*64)}
        labels = {'1'*64: L.open_to_measurement({})}
        def check(mapping, *_):
            if 'held.mov' in mapping: raise ValueError('held')
        with tempfile.TemporaryDirectory() as tmp, patch.object(measure.workspace, 'intake_ids', return_value=({A: 1, B: 1}, labels, {'2'*64})), \
             patch.object(measure.workspace, 'stage', return_value=staged), patch.object(measure.workspace, 'check_staged', side_effect=check), \
             patch.object(measure.workspace, 'prepare_working_media', side_effect=lambda m, _: m), \
             patch.object(measure, 'owner_context_transcript', return_value=[dict(start_ms=1000, end_ms=2000, text='Cool vintage.')]), \
             patch.object(measure.source_analysis, 'collect', return_value=({'one.mov': dict(analysis=data)}, 1, 0)):
            request, output = Path(tmp)/'r.json', Path(tmp)/'o.json'
            request.write_text(json.dumps(dict(clips={A: dict(events=[dict(start=1, end=3, object='jacket')]), B: {}, C: {}})))
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                measure.run(request, output, cache=object())
            report = json.loads(output.read_text())
        self.assertEqual(said.getvalue(), 'COMPLETED source analysis: 1 new, 0 reused\nCOMPLETED measure only: 1 measured, 1 held, 1 not in the library, 0 failed\n')
        self.assertEqual((report['held'], report['not_in_library']), ([B], [C]))
        row = report['clips'][0]
        self.assertEqual((row['truth']['events_found'], row['truth']['object_right']), (1, 1))
        self.assertTrue(row['detail']['offered'])
        self.assertEqual(row['detail']['transcript'][0]['text'], 'Cool vintage.')
        self.assertNotIn('vintage', said.getvalue())

    def test_one_bad_clip_or_no_speech_tool_keeps_the_rest(self):
        data = dict(T.clip(**T.HELD), price_text=[])
        staged = {n+'.mov': dict(id=i, sha256=n*64) for n, i in (('1', A), ('2', B))}
        labels = {n*64: L.open_to_measurement({}) for n in '12'}
        def collect(media, mapping, _):
            name = next(iter(mapping))
            if name == '1.mov': raise ValueError('Source analysis failed; no retry')
            return {name: dict(analysis=data)}, 1, 0
        with tempfile.TemporaryDirectory() as tmp, patch.object(measure.workspace, 'intake_ids', return_value=({A: 1, B: 1}, labels, set())), \
             patch.object(measure.workspace, 'stage', return_value=staged), patch.object(measure.workspace, 'check_staged'), \
             patch.object(measure.workspace, 'prepare_working_media', side_effect=lambda m, _: m), \
             patch.object(measure, 'owner_context_transcript', side_effect=OSError('offline')), \
             patch.object(measure.source_analysis, 'collect', side_effect=collect), contextlib.redirect_stdout(io.StringIO()):
            request, output = Path(tmp)/'r.json', Path(tmp)/'o.json'
            request.write_text(json.dumps(dict(clips={A: {}, B: {}})))
            measure.run(request, output, cache=object())
            report = json.loads(output.read_text())
        self.assertEqual([c['detail']['id'] for c in report['clips']], [B])
        self.assertEqual([f['id'] for f in report['failed']], [A])
        self.assertIsNone(report['clips'][0]['detail']['transcript'])

    def test_measuring_fills_the_store_production_reads(self):
        import source_analysis as S, hashlib
        self.assertIn('source-analysis-v1', S.CACHE)
        clip = T.clip(**T.HELD)
        with tempfile.TemporaryDirectory() as tmp:
            media, store = Path(tmp)/'m', Path(tmp)/'store'; media.mkdir()
            (media/'one.mov').write_bytes(b'one original')
            meta = dict(id=A, sha256=hashlib.sha256(b'one original').hexdigest())
            request = Path(tmp)/'r.json'; request.write_text(json.dumps(dict(clips={A: {}})))
            with patch.object(S, 'CACHE', str(store)), patch.object(S, 'validate', side_effect=lambda r, _: r['analysis']), \
                 patch.object(S, 'calculate', return_value=dict(clip, price_text=[])) as calc, \
                 patch.object(measure.workspace, 'intake_ids', return_value=({A: 1}, {meta['sha256']: L.open_to_measurement({})}, set())), \
                 patch.object(measure.workspace, 'stage', side_effect=lambda ids, m: (__import__('shutil').copytree(media, m), {'one.mov': meta})[1]), \
                 patch.object(measure.workspace, 'check_staged'), patch.object(measure.workspace, 'prepare_working_media', side_effect=lambda m, _: m), \
                 patch.object(measure, 'saved_transcripts', return_value={}), \
                 patch.object(measure, 'owner_context_transcript', return_value=[]) as heard, contextlib.redirect_stdout(io.StringIO()):
                measure.run(request, Path(tmp)/'o.json')
                # What production does next, and then a second test.
                production = S.collect(media, {'one.mov': meta}, S.Cache(str(store)))
                measure.run(request, Path(tmp)/'o2.json')
        self.assertEqual(production[1:], (0, 1))
        self.assertEqual((calc.call_count, heard.call_count), (1, 1))

    def test_workflow_job_has_no_model_key_and_never_directs_or_renders(self):
        raw = (Path(__file__).resolve().parents[2]/'.github/workflows/studio-measure.yml').read_text()
        job = yaml.load(raw, Loader=yaml.BaseLoader)['jobs']['measure']
        text = json.dumps(job)
        self.assertEqual(yaml.load(raw, Loader=yaml.BaseLoader)['on']['push']['paths'], ['config/studio-measure-run.txt'])
        self.assertNotIn('push', yaml.load((Path(__file__).resolve().parents[2]/'.github/workflows/studio.yml').read_text(), Loader=yaml.BaseLoader)['on'])
        self.assertNotRegex(text, r'OPENAI|CHATGBTAPI|direct\.py|workspace\.py|render')
        for need in ('github.actor == github.repository_owner', 'github.run_attempt == 1'):
            self.assertIn(need, job['if'])
        names = [s.get('name') for s in job['steps']]
        self.assertLess(names.index('Load the speech model while online'), names.index('Measure the requested clips and save the private report'))
        for line in job['steps'][-1]['run'].splitlines():
            self.assertFalse(re.search(r'\b(cat|tee|echo)\b.*measure-(report|request)', line), line)


if __name__ == '__main__':
    unittest.main()
