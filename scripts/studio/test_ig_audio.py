import json
import contextlib
import io
import os
import unittest
from unittest.mock import patch, MagicMock

import ig_audio as audio


class Review(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.brief = dict(reel='a'*64, content_type='the_hunt', duration_ms=35000,
                          cuts_ms=[1750,3500,5250,7000])
        self.row = dict(audio_id='12', title='Test Instrumental', display_artist='Fixture',
                        duration_in_ms=36000, audio_type='music',
                        download_url='https://example.org/never-print')
        self.ig = dict(id='123', username='ThriftyFlippaz')
        self.calls = []
        self.rows = [dict(self.row, audio_id='13', duration_in_ms=34999),
                     dict(self.row, audio_id='14', audio_type='original_sound'),
                     dict(self.row, audio_id='15', is_ads_eligible=False), self.row]

    def get(self, path, **params):
        self.calls.append(path)
        if path == 'me/accounts':
            return dict(data=[{}, dict(instagram_business_account=self.ig)])
        self.assertEqual(params['user_id'], '123')
        if path == 'ig_audio':
            self.assertEqual(params['audio_type'], 'music')
            return dict(audio=self.rows)
        self.assertEqual(path, '12')
        return dict(self.row)

    def test_read_only(self):
        result = audio.choose(self.brief, self.get)
        self.assertEqual(result['candidates'], 1)
        self.assertEqual(result['audio_id'], '12')
        self.assertFalse(result['published'])
        self.assertNotIn('never-print', json.dumps(result))
        self.assertEqual(self.calls, ['me/accounts'] + ['ig_audio']*6 + ['12'])

    def test_wrong_account(self):
        self.ig['username'] = 'wrong'
        with self.assertRaises(audio.Hold):
            audio.choose(self.brief, self.get)
        self.assertEqual(self.calls, ['me/accounts'])

    def test_taste(self):
        for row in (dict(self.row, audio_id='302055452405923'),
                    dict(self.row, title='Me Gusta (Instrumental)', display_artist='Giulio Cercato'),
                    dict(self.row, title='Soulful Birthday'), dict(self.row, title='Happy Pop (Instrumental)')):
            self.assertFalse(audio.allowed(row))
        self.assertGreater(audio.rank_track(dict(self.row, title='Dusty Soul'), 'soul', 2, False),
                           audio.rank_track(self.row, 'soul', 1, False))

    def test_excluded(self):
        self.brief['exclude_ids'] = ['12']
        with self.assertRaises(audio.Hold):
            audio.choose(self.brief, self.get)

    def test_wrong_metadata(self):
        self.rows = [dict(self.row, title='Changed')]
        with self.assertRaises(audio.Hold):
            audio.choose(self.brief, self.get)

    def test_transport(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"audio":[]}'
        with patch.dict(os.environ, IG_TOKEN='FAKE'), patch('urllib.request.build_opener') as factory:
            send = factory.return_value.open
            send.return_value = response
            audio.graph('ig_audio', audio_type='music')
            req = send.call_args.args[0]
            self.assertEqual(req.get_method(), 'GET')
            self.assertNotIn('FAKE', req.full_url)
            with self.assertRaises(audio.Hold):
                audio.graph('123/media_publish')
            self.assertEqual(send.call_count, 1)

    def test_no_signed_link(self):
        self.assertIsNone(audio.preview(dict(on_platform_audio_preview_link='https://untrusted.test/reel/123')))
        self.assertEqual(audio.preview(dict(on_platform_audio_preview_link='https://www.instagram.com/reels/audio/12/?t=1')),
                         'https://www.instagram.com/reels/audio/12/')

    def test_sealed_studio_plan(self):
        import ig_audio_plan as source
        plan = dict(studio=dict(version=1, run='62', attempt='1', reel='c'*64),
                    treatment='Goodwill hunt', shots=[dict(dur=1.25, src='private'), dict(dur=2.5)])
        drive = MagicMock()
        drive.rc.side_effect = [b'[{"Name":"studio-20261214-62.plan.json"}]', json.dumps(plan)]
        brief = source.from_drive(drive, '62', '1')
        self.assertEqual(brief, dict(reel='c'*64, content_type='the_hunt', duration_ms=3750, cuts_ms=[1250]))
        self.assertEqual([c.args[0] for c in drive.rc.call_args_list], ['lsjson', 'cat'])
        for run, attempt in [('63','1'), ('62','2')]:
            with self.assertRaises(audio.Hold):
                source.plan_brief(plan, run, attempt)
