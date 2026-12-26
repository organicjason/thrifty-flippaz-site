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

    @staticmethod
    def sample(url, brief):
        return dict(pulse=.25, low=.16, bright=.13, bpm=86, cuts_near_attack=2, cuts_checked=4)

    def test_read_only(self):
        result = audio.choose(self.brief, self.get, self.sample)
        self.assertEqual(result['candidates'], 1)
        self.assertEqual(result['audio_id'], '12')
        self.assertFalse(result['published'])
        self.assertNotIn('never-print', json.dumps(result))
        self.assertEqual(self.calls, ['me/accounts'] + ['ig_audio']*12 + ['12'])

    def test_preview_required(self):
        with self.assertRaises(audio.Hold):
            audio.choose(self.brief, self.get, lambda *_: 'unavailable')
        for key in ['1035303666061396', '570046535593338']:
            self.assertFalse(audio.allowed(dict(self.row, audio_id=key)))
        self.assertIsNone(audio.fit(dict(self.sample(None, None), bpm=132), [72,102]))
        import ig_audio_features as features
        self.assertFalse(features.safe_url('https://example.org/not.fbcdn.net'))
        self.assertFalse(features.safe_url('http://a.fbcdn.net/test'))
        self.assertTrue(features.safe_url('https://a.fbcdn.net/test'))

    def test_wrong_account(self):
        self.ig['username'] = 'wrong'
        with self.assertRaises(audio.Hold):
            audio.choose(self.brief, self.get, self.sample)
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
            audio.choose(self.brief, self.get, self.sample)

    def test_wrong_metadata(self):
        self.rows = [dict(self.row, title='Changed')]
        with self.assertRaises(audio.Hold):
            audio.choose(self.brief, self.get, self.sample)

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

    def test_owner_series_controls_audio_not_treatment_keywords(self):
        import ig_audio_plan as source
        plan = dict(studio=dict(version=1,run='62',attempt='1',reel='c'*64),
                    story=dict(series='Still_On_The_Hunt'),
                    treatment='Goodwill hunt',
                    creative_brief=dict(series=dict(name='Still_On_The_Hunt',content_type='photography_vintage_soul')),
                    shots=[dict(dur=1.25)])
        self.assertEqual(source.plan_brief(plan,'62','1')['content_type'],'photography_vintage_soul')
        plan['content_type']='the_hunt'
        with self.assertRaises(audio.Hold):source.plan_brief(plan,'62','1')
        plan.pop('content_type')
        plan['creative_brief']['series']['content_type']='the_hunt'
        with self.assertRaises(audio.Hold):source.plan_brief(plan,'62','1')

    def test_soul_and_funk_have_separate_places(self):
        rows = {}
        def fetch(path, **args):
            if path == 'me/accounts':
                return dict(data=[dict(instagram_business_account=self.ig)])
            if path != 'ig_audio':
                return rows[path]
            term = args['search_query']
            group = next(g for g, spec in audio.STYLE['groups'].items() if term in spec['queries'])
            group_id = ['soul','funk','lofi'].index(group)
            for i in range(10):
                key = str(group_id*100+i+10)
                rows[key] = dict(self.row, title=group+key, audio_id=key, display_artist='Artist'+key,
                                 download_url=group)
            return dict(audio=[v for v in rows.values() if v['download_url']==group])

        def analyze(group, brief):
            return dict(self.sample(None, brief), bpm={'funk':115,'soul':69,'lofi':87}[group])
        result = audio.choose(self.brief, fetch, analyze)
        picks = [result]+result['alternatives']
        self.assertEqual(audio.Counter(r['group'] for r in picks), {'soul':6, 'funk':6, 'lofi':2})
        self.assertEqual(len(set(r['audio_id'] for r in picks)), 14)
        self.assertEqual(len(set(r['artist'] for r in picks)), 14)
        self.assertFalse(result['published'])

    def test_reference_does_not_blacklist_the_artist(self):
        for artist in ('Brotheration_Records', 'Brotheration Records', 'Brotheration'):
            row = dict(self.row, display_artist=artist)
            self.assertFalse(audio.allowed(dict(row, title='Old School Soul Groovin (Instrumental)')))
            self.assertTrue(audio.allowed(dict(row, title='Bassed On Funk')))
        self.assertEqual(audio.STYLE['Story_Cut'][0], 'funk')
        for ref in audio.STYLE['references']:
            self.assertTrue(audio.allowed(dict(self.row, title=ref['title'], display_artist=ref['artist'])))
            self.assertIn(ref['query'], audio.STYLE['groups'][ref['group']]['queries'])
