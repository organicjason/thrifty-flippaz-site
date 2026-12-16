"""Offline ledger regression tests; no model or Drive calls."""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import openai_budget as b
from video_api import Hold

WORK = 'vault/_pipeline'

class Drive:
    def __init__(self):
        self.known = {}
        self.remote_rows = {}
    def remote(self, path):
        return path
    def rc(self, action, path, *args):
        if action == 'mkdir':
            return ''
        assert action == 'lsjson'
        return json.dumps([{'Path': key[len(path)+1:]} for key in self.remote_rows
                           if key.startswith(path+'/')])
    def put_json(self, path, data):
        key = WORK+'/'+path
        if key in self.remote_rows:
            raise AssertionError('duplicate receipt')
        self.remote_rows[key] = dict(data)
        self.known[key] = {}

class TestOpenAIBudget(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, GITHUB_ACTIONS='true',
                              TF_SERIAL_VIDEO_BUDGET='1', OPENAI_DAILY_BUDGET_USD='2')
        self.env.start()
        self.addCleanup(self.env.stop)
        self.d = Drive()

    def reserve(self):
        return b.reserve(self.d, WORK, 'gpt-4o', 128000, 4096, 'studio')

    def test_usage_releases_only_confirmed_unused_capacity(self):
        r = self.reserve()
        self.assertEqual(b.spent_today(self.d.known, WORK, r.day), 360961)
        self.assertTrue(r.settle(dict(prompt_tokens=10000, completion_tokens=1000, total_tokens=11000)))
        self.assertEqual(b.spent_today(self.d.known, WORK, r.day), 35001)
        self.assertTrue(r.settle(dict(prompt_tokens=10000, completion_tokens=1000)))
        self.assertFalse(r.settle(dict(prompt_tokens=11000, completion_tokens=1000)))
        self.assertEqual(len(self.d.remote_rows), 2)
        self.d.known.clear()
        b.refresh_spend(self.d, WORK, r.day)
        self.assertEqual(b.spent_today(self.d.known, WORK, r.day), 35001)

    def test_invalid_or_missing_usage_keeps_reservation(self):
        r = self.reserve()
        for usage in (None, {}, dict(prompt_tokens=True, completion_tokens=0),
                      dict(prompt_tokens=1, completion_tokens=2, total_tokens=5),
                      dict(prompt_tokens=200000, completion_tokens=5000)):
            self.assertFalse(r.settle(usage))
        self.assertEqual(b.spent_today(self.d.known, WORK, r.day), int(r))
        self.assertEqual(len(self.d.remote_rows), 1)

    def test_timeout_and_old_receipts_count_full_and_cap_still_holds(self):
        r = self.reserve()
        for _ in range(4):
            self.reserve()
        with self.assertRaisesRegex(Hold, 'deferred: openai budget'):
            self.reserve()
        self.assertEqual(b.spent_today(self.d.known, WORK, r.day), 1804805)

    def test_owner_bundle_render_is_not_deferred_but_still_counted(self):
        for _ in range(5):
            self.reserve()
        with self.assertRaisesRegex(Hold, 'deferred: openai budget'):
            self.reserve()
        with patch.dict(os.environ, TF_OWNER_BUNDLE='a'*64):
            r = self.reserve()
            self.assertTrue(r.settle(dict(prompt_tokens=20000, completion_tokens=2000, total_tokens=22000)))
            # Only the owner's Studio render is exempt; another purpose in the same run keeps the cap.
            with self.assertRaisesRegex(Hold, 'deferred: openai budget'):
                b.reserve(self.d, WORK, 'gpt-4o', 128000, 4096, 'labels')
        with patch.dict(os.environ, TF_OWNER_BUNDLE='not-a-bundle'):
            with self.assertRaisesRegex(Hold, 'deferred: openai budget'):
                self.reserve()
        self.assertEqual(b.spent_today(self.d.known, WORK, r.day), 5*360961 + 70001)

    def test_orphan_or_conflicting_settlement_holds(self):
        r = self.reserve()
        self.d.known[f'{WORK}/{b.SETTLED}{r.day}/1-{"a"*16}.json'] = {}
        with self.assertRaisesRegex(Hold, 'invalid spend settlement'):
            b.spent_today(self.d.known, WORK, r.day)
        del self.d.known[f'{WORK}/{b.SETTLED}{r.day}/1-{"a"*16}.json']
        self.d.known[f'{WORK}/{b.SETTLED}{r.day}/1-{r.ident}.json'] = {}
        self.d.known[f'{WORK}/{b.SETTLED}{r.day}/2-{r.ident}.json'] = {}
        with self.assertRaisesRegex(Hold, 'duplicate spend receipt'):
            b.spent_today(self.d.known, WORK, r.day)

if __name__ == '__main__':
    unittest.main()
