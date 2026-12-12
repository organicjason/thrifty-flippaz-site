"""Offline integration checks with a real shared Git ledger and simulated billing."""
import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import chdir
from unittest.mock import patch

from deepseek_budget import complete


class SharedBudgetTest(unittest.TestCase):
    def test_resume_and_cross_job_cap(self):
        reply = {'usage': {'prompt_tokens': 120, 'completion_tokens': 35},
                 'choices': [{'message': {'content': 'ok'}}]}
        messages = [{'role': 'user', 'content': 'fixture'}]
        with tempfile.TemporaryDirectory() as directory, chdir(directory), patch.dict(
                os.environ, GITHUB_RUN_ID='12', GITHUB_JOB='photos', DEEPSEEK_DAILY_BUDGET_USD='0.32'):
            for args in (['init', '-q'], ['init', '--bare', '-q', 'remote.git'],
                         ['remote', 'add', 'origin', 'remote.git']):
                subprocess.run(['git', *args], check=True)
            with patch('urllib.request.urlopen', return_value=io.BytesIO(json.dumps(reply).encode())) as send:
                self.assertEqual(complete('fixture', messages), 'ok')
                with self.assertRaises(ValueError):
                    complete('fixture', messages)
                self.assertEqual(send.call_count, 1)
            os.environ['GITHUB_JOB'] = 'inventory'
            with patch('urllib.request.urlopen', side_effect=TimeoutError) as send:
                with self.assertRaises(TimeoutError):
                    complete('fixture', messages)
                os.environ['GITHUB_JOB'] = 'guide'
                with self.assertRaises(ValueError):
                    complete('fixture', messages)
                self.assertEqual(send.call_count, 1)
            raw = subprocess.check_output(['git', '--git-dir=remote.git', 'show',
                                          'guide-worker-state:metrics.json'])
            rows = json.loads(raw)['deepseek'].values()
            self.assertEqual(sorted(row.get('actual', 0) for row in rows), [0, 780])


if __name__ == '__main__':
    unittest.main()
