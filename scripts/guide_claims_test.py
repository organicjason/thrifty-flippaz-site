"""Exercise resume, queued-slug selection and blocked photo writes without services."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir
from unittest.mock import patch

from guide_claims import claimed_slugs, open_pr_claims

SCRIPTS = Path(__file__).resolve().parent


def git(*args):
    return subprocess.check_output(['git', *args], text=True, stderr=subprocess.PIPE).strip()


class GuideClaimsTest(unittest.TestCase):
    def setUp(self):
        # Temporary repositories must never consult the real Actions repository.
        self.enterContext(patch.dict(os.environ, {
            'GITHUB_ACTIONS': 'false', 'GITHUB_REPOSITORY': '', 'GH_TOKEN': '',
        }))

    def test_open_pr_claims_across_manual_branch_names(self):
        def fake_api(command, **kwargs):
            self.assertEqual(command[:3], ['gh', 'api', '--paginate'])
            endpoint = command[3]
            if 'state=open' in endpoint:
                self.assertIn('base=production%2Fcloudflare', endpoint)
                return '346\n349\n'
            if '/346/files?' in endpoint:
                return 'src/content/guide-data/denim.json\ndata/guide-quality/denim.json\n'
            if '/349/files?' in endpoint:
                return 'data/guide-quality/vases.json\nsrc/content/guides/boots.md\npublic/other.jpg\n'
            self.fail(endpoint)
        with patch.dict(os.environ, {'GITHUB_REPOSITORY': 'owner/site', 'GH_TOKEN': 'fixture'}), patch(
            'guide_claims.subprocess.check_output', side_effect=fake_api
        ):
            self.assertEqual(open_pr_claims(), {'denim', 'vases', 'boots'})

    def test_actions_claims_fail_closed_without_token(self):
        with patch.dict(os.environ, {'GITHUB_ACTIONS': 'true', 'GITHUB_REPOSITORY': 'owner/site', 'GH_TOKEN': ''}):
            with self.assertRaisesRegex(RuntimeError, 'require GITHUB_REPOSITORY and GH_TOKEN'):
                open_pr_claims()


    def test_unmerged_branches_queue_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            git('init', '--bare', 'upstream')
            git('init', '-b', 'production/cloudflare', 'work')
            with chdir('work'):
                git('config', 'user.email', 'test@example.org')
                git('config', 'user.name', 'test')
                git('remote', 'add', 'origin', '../upstream')
                guides = Path('src/content/guide-data')
                guides.mkdir(parents=True)
                records = Path('data/guide-quality')
                records.mkdir(parents=True)
                for slug in ['boots', 'denim', 'vases']:
                    (guides / (slug + '.json')).write_text(json.dumps({'slug': slug}))
                git('add', '.')
                git('commit', '-m', 'base')
                git('push', 'origin', 'HEAD')
                self.assertEqual(claimed_slugs(), [])
                for branch, slug in [('deepseek/guide-denim-12', 'denim'), ('guide-photos/day-13', 'boots')]:
                    git('checkout', '-b', branch, 'production/cloudflare')
                    (guides / (slug + '.json')).write_text(json.dumps({'slug': slug, 'updated': True}))
                    git('commit', '-am', 'candidate')
                    git('push', 'origin', 'HEAD')
                self.assertEqual(claimed_slugs(), ['boots', 'denim'])
                command = ['node', SCRIPTS / 'guide_select.mjs', '--peek', '--skip', ','.join(claimed_slugs())]
                self.assertEqual(json.loads(subprocess.check_output(command))['slug'], 'vases')
                self.assertEqual(list(records.iterdir()), [])
                git('checkout', 'production/cloudflare')
                git('merge', '--ff-only', 'deepseek/guide-denim-12')
                git('push', 'origin', 'HEAD')
                git('push', 'origin', '--delete', 'guide-photos/day-13')
                self.assertEqual(claimed_slugs(), [])

    def test_shallow_production_tip_recovers_photo_claim_history(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            origin = Path('upstream').absolute().as_uri()
            git('init', '--bare', 'upstream')
            git('init', '-b', 'production/cloudflare', 'producer')
            with chdir('producer'):
                git('config', 'user.email', 'test@example.org')
                git('config', 'user.name', 'test')
                git('remote', 'add', 'origin', origin)
                guides = Path('src/content/guide-data')
                guides.mkdir(parents=True)
                for slug in ['boots', 'denim']:
                    (guides / (slug + '.json')).write_text('{}')
                git('add', '.')
                git('commit', '-m', 'base')
                git('checkout', '-b', 'guide-photos/open')
                (guides / 'boots.json').write_text('{"photo": true}')
                git('commit', '-am', 'open boots claim')
                git('push', 'origin', 'HEAD')
                git('checkout', 'production/cloudflare')
                (guides / 'denim.json').write_text('{"photo": true}')
                git('commit', '-am', 'integrated denim claim')
                git('push', 'origin', 'HEAD:refs/heads/guide-photos/merged')
                git('commit', '--allow-empty', '-m', 'advance production')
                git('push', 'origin', 'HEAD')
            git('clone', '--branch', 'production/cloudflare', origin, 'runner')
            with chdir('runner'):
                git('fetch', '--depth=1', 'origin',
                    'production/cloudflare:refs/remotes/origin/production/cloudflare')
                self.assertEqual(git('rev-parse', '--is-shallow-repository'), 'true')
                self.assertEqual(claimed_slugs(), ['boots'])
                self.assertEqual(claimed_slugs(), ['boots'])
                git('push', 'origin', '--delete', 'guide-photos/open')
                self.assertEqual(claimed_slugs(), [])

    def test_photo_entry_points_skip_reserved_slug(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp), patch.dict(os.environ, GUIDE_PHOTO_EXCLUDE='denim'):
            folder = Path('gi/denim/r1')
            folder.mkdir(parents=True)
            for name in ['candidates.json', 'picks.json']:
                (folder / name).write_text('invalid fixture must never be read')
            for script in ['apply.py', 'auto_pick.py']:
                subprocess.run([sys.executable, SCRIPTS / 'guide_images' / script, '--data', 'gi',
                                '--slug', 'denim'], check=True)
            sys.path.insert(0, str(SCRIPTS / 'guide_images'))
            import find_unclaimed
            with patch.object(find_unclaimed, 'queue', return_value=[('denim',), ('boots',)]), patch.object(
                    sys, 'argv', ['finder', '--out', 'gi', '--count', '1']), patch.object(subprocess, 'run') as run:
                find_unclaimed.main()
                self.assertEqual(run.call_args.args[0][-1], 'boots')


if __name__ == '__main__':
    unittest.main()
