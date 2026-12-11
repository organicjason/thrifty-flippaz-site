import json
from pathlib import Path
import tempfile
import unittest
from contextlib import chdir
from unittest.mock import Mock
import guide_openai as worker

ENV = dict(GUIDE_AUTOMATION_ENABLED='true', GUIDE_OPENAI_PAID_AUTHORIZED='true',
           OPENAI_API_KEY='fake-test-key', GUIDE_OPENAI_MODEL='fixture', SLUG='denim', GITHUB_RUN_ID='124')


def response(chunk, stop=False):
    return dict(id='fixture-response', model='fixture', status='incomplete' if stop else 'completed',
                incomplete_details={'reason':'max_output_tokens'} if stop else None,
                output=[dict(type='message',content=[dict(type='output_text',text=chunk)])])


class GuideWorker(unittest.TestCase):
    def test_probe_never_generates(self):
        send = Mock(return_value={'data':[{'id':'model'}]})
        worker.main('probe', {'OPENAI_API_KEY':'fixture'},send=send)
        send.assert_called_once_with('fixture')

    def test_permission_required(self):
        send = Mock()
        for key in ['GUIDE_AUTOMATION_ENABLED','GUIDE_OPENAI_PAID_AUTHORIZED','GUIDE_OPENAI_MODEL','OPENAI_API_KEY']:
            with self.assertRaises(ValueError):
                worker.generate('revision', [], {**ENV,key:''}, send)
        send.assert_not_called()

    def test_continues_after_cutoff(self):
        send = Mock(side_effect=[response('{"answer":"part', True),response(' two"}')])
        result, calls = worker.generate('revision', [], ENV, send)
        self.assertEqual(result['answer'],'part two')
        self.assertEqual(len(calls),2)
        self.assertEqual(send.call_args.args[1]['input'][1]['content'],'{"answer":"part')
        self.assertFalse(send.call_args.args[1]['store'])

    def test_empty_stalled_and_exhausted(self):
        for chunks in [[''],['foo','foo'],['a','b','c']]:
            send = Mock(side_effect=[response(c,True) for c in chunks])
            with self.assertRaises(ValueError):
                worker.generate('research', [], ENV, send)
            self.assertLessEqual(send.call_count,3)

    def test_original_proof_is_locked(self):
        locked = {'competitorRequirements':[dict(id='r1',acceptance='show two labels')]}
        verdict = dict(result='pass',findings=[],beforeAfter='added contrast',measurableAdvantage='two close-ups',
                       requirements=[dict(id='r1',status='met',evidence='Labels section, both marks',acceptance='ignore')])
        checked = worker.apply('review',verdict,locked,{}, {},'124')
        self.assertEqual(checked['competitorRequirements'][0]['acceptance'],'show two labels')
        for change in [dict(result='fail'),dict(findings=['unreadable']),dict(requirements=[])]:
            with self.assertRaises(ValueError):
                worker.apply('review',{**verdict,**change},locked,{}, {},'124')

    def test_research_rejects_wrong_query(self):
        with self.assertRaisesRegex(ValueError, 'Wrong query'):
            worker.apply('research', {}, {'guideSlug':'denim','productionUrl':'page','exactQuery':'label'},
                         {},dict(guideSlug='denim',productionUrl='page',searchConsole={'keys':['wrong','page']},
                                 exactQuery='label'),'124')

    def test_cli_path_preserves_draft_until_valid(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            record = Path('data/guide-quality/denim.json')
            page = Path('src/content/guide-data/denim.json')
            for path in (record,page):
                path.parent.mkdir(parents=True)
            record.write_text('{"guideSlug":"denim","status":"draft"}')
            guide = dict(slug='denim',checks=[{'title':'Labels'}],intro='old')
            page.write_text(json.dumps(guide))
            Path('denim.research.json').write_text('{}')
            Path('guide-task.md').write_text('Improve this page')
            send = Mock(return_value=response(json.dumps({**guide,'slug':'other'})))
            with self.assertRaises(ValueError):
                worker.main('revision',ENV,Path('.'),send)
            self.assertEqual(json.loads(page.read_text()),guide)
            send.return_value=response(json.dumps({**guide,'intro':'new'}))
            worker.main('revision',ENV,Path('.'),send)
            self.assertEqual(json.loads(page.read_text())['intro'],'new')
            self.assertNotIn(ENV['OPENAI_API_KEY'],Path('guide-openai-revision.json').read_text())
            self.assertEqual(json.loads(record.read_text())['status'],'draft')


if __name__ == '__main__':
    unittest.main()
