import json
from pathlib import Path
import tempfile
import subprocess
import unittest
from contextlib import chdir
from unittest.mock import Mock, patch
import guide_openai as worker

ENV = dict(GUIDE_AUTOMATION_ENABLED='true', GUIDE_OPENAI_PAID_AUTHORIZED='true',
           OPENAI_API_KEY='fake-test-key', GUIDE_OPENAI_MODEL='gpt-4.1-mini', DAILY_BUDGET_USD='1.50', SLUG='denim', GITHUB_RUN_ID='124')


def response(chunk, stop=False):
    return dict(id='fixture-response', model='fixture', status='incomplete' if stop else 'completed',
                incomplete_details={'reason':'max_output_tokens'} if stop else None,
                output=[dict(type='message',content=[dict(type='output_text',text=chunk)])])


class GuideWorker(unittest.TestCase):
    def test_rate_limit_and_daily_budget(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            subprocess.run(['git','init','-q'],check=True)
            subprocess.run(['git','init','--bare','-q','remote.git'],check=True)
            subprocess.run(['git','remote','add','origin','remote.git'],check=True)
            payload = dict(model='gpt-4.1-mini',max_output_tokens=8192)
            success = dict(usage=dict(input_tokens=500,output_tokens=100))
            send = Mock(side_effect=worker.RateLimited())
            with self.assertRaises(worker.RateLimited):
                worker.budgeted_send(send,ENV,'fixture',payload)
            send.assert_called_once()
            success_send = Mock(return_value=success)
            worker.budgeted_send(success_send,ENV,'fixture',payload)
            success_send.assert_called_once()
            with self.assertRaises(worker.BudgetPaused):
                worker.budgeted_send(send,dict(ENV,DAILY_BUDGET_USD='0.40'),'fixture',payload)
            self.assertEqual(send.call_count,1)
            from guide_worker_ledger import reserve
            self.assertIsNone(reserve('stage','context','input',1))
            with self.assertRaises(ValueError):
                reserve('stage','context','input',1)
            spend = json.loads(subprocess.check_output(['git','--git-dir=remote.git','show',
                              'guide-worker-state:metrics.json']))['openai_daily']
            self.assertEqual(sum(spend.values()),3600)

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

    def test_cutoff_is_terminal(self):
        send = Mock(side_effect=[response('{"answer":"part', True),response(' two"}')])
        with self.assertRaises(ValueError):
            worker.generate('revision', [], ENV, send)
        send.assert_called_once()
        self.assertFalse(send.call_args.args[1]['store'])

    def test_self_assigned_tasks_are_rejected(self):
        send=Mock(return_value=response('{"result":{"next_steps":["new work"]}}'))
        with self.assertRaises(ValueError):
            worker.generate('revision', [], ENV, send)
        send.assert_called_once()

    def test_empty_stalled_and_exhausted(self):
        for chunks in [[''],['foo','foo'],['a','b','c']]:
            send = Mock(side_effect=[response(c,True) for c in chunks])
            with self.assertRaises(ValueError):
                worker.generate('research', [], ENV, send)
            self.assertEqual(send.call_count,1)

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

    def test_two_runners_share_one_slot(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        import sys
        scripts = str(Path(__file__).resolve().parent)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(['git','init','--bare','-q',str(root/'origin')],check=True)
            start = Barrier(2)
            def runner(name):
                path = root/name
                subprocess.run(['git','clone','-q',str(root/'origin'),str(path)],check=True)
                start.wait()
                code = ("import sys; sys.path.insert(0,sys.argv[1]); "
                        "from guide_worker_ledger import reserve; reserve(sys.argv[2],'ctx','original',1)")
                return subprocess.run([sys.executable,'-c',code,scripts,name],
                                      cwd=path,capture_output=True,text=True)
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(runner, ['one','two']))
            self.assertEqual(sorted(r.returncode for r in results),[0,1])
            self.assertIn('Daily OpenAI stage limit reached',''.join(r.stderr for r in results))

    def test_cli_path_preserves_draft_until_valid(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            subprocess.run(['git','init','-q'],check=True)
            subprocess.run(['git','init','--bare','-q','remote.git'],check=True)
            subprocess.run(['git','remote','add','origin','remote.git'],check=True)
            ENV['MAX_DAILY_RUNS']='2'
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
            ENV['GITHUB_RUN_ID']='125'
            send.return_value=response(json.dumps({**guide,'intro':'new'}))
            worker.main('revision',ENV,Path('.'),send)
            self.assertEqual(json.loads(page.read_text())['intro'],'new')
            send.reset_mock()
            worker.main('revision',ENV,Path('.'),send)
            send.assert_not_called()
            self.assertNotIn(ENV['OPENAI_API_KEY'],Path('guide-openai-revision.json').read_text())
            self.assertEqual(json.loads(record.read_text())['status'],'draft')


if __name__ == '__main__':
    unittest.main()

