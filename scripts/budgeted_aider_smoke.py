"""Drive the installed Aider CLI through the local adapter with a synthetic reply."""
import os
import tempfile
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from budgeted_aider import main

reply = {'id': 'fixture', 'object': 'chat.completion', 'created': 1, 'model': 'deepseek-flash',
         'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': 'fixture_ok'},
                      'finish_reason': 'stop'}],
         'usage': {'prompt_tokens': 10, 'completion_tokens': 2, 'total_tokens': 12}}
with tempfile.TemporaryDirectory() as work, chdir(work), patch.dict(os.environ, DEEPSEEK_API_KEY='test'):
    Path('fixture.txt').write_text('fixture_ok\n')
    with patch('budgeted_aider.guarded_response', return_value=reply) as send:
        status = main(['--no-stream', '--no-git', '--yes-always', '--no-check-update',
                       '--no-show-model-warnings', '--no-analytics', '--edit-format', 'whole',
                       '--message', 'Read the fixture and say fixture_ok.', 'fixture.txt'])
        assert status == 0 and send.called, 'The installed client must reach the guarded endpoint'
        payload = send.call_args.args[1]
        assert payload['model'] == 'deepseek-flash' and payload['messages']
        # Exercise the real admission logic on the exact options produced by this client.
        from deepseek_budget import guarded_response
        with patch.dict(os.environ, GITHUB_RUN_ID='smoke', GITHUB_JOB='client'), patch(
                'deepseek_budget.reserve', side_effect=RuntimeError('fixture stop')) as admission:
            try:
                guarded_response('test', payload)
            except RuntimeError:
                pass
            admission.assert_called_once()
