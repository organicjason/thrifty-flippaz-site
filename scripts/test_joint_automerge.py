import unittest
from joint_automerge import glob_re, plan, push_workflows

WF = [('cloudflare-pages.yml', None, True), ('studio.yml', ['config/studio-request.txt'], True),
      ('ig-worker-deploy.yml', ['workers/ig-poster/**'], False), ('guide-images.yml', ['scripts/guide_images/**'], True)]


class AutoMerge(unittest.TestCase):
    def test_globs(self):
        self.assertTrue(glob_re('scripts/ebay_seller*.py').match('scripts/ebay_seller_test.py'))
        self.assertFalse(glob_re('scripts/*.py').match('scripts/studio/render.py'))
        self.assertTrue(glob_re('reels/src/**').match('reels/src/a/b.jsx'))

    def test_scripts_merge_and_deploy(self):
        self.assertEqual(plan(['scripts/studio/render.py', 'docs/X.md'], WF), (None, ['cloudflare-pages.yml']))
        self.assertEqual(plan(['scripts/guide_images/a.py'], WF)[1], ['cloudflare-pages.yml', 'guide-images.yml'])

    def test_blocks_site_pages_and_undispatchable(self):
        self.assertIn('site files', plan(['src/pages/index.astro'], WF)[0])
        self.assertIn('ig-worker-deploy', plan(['workers/ig-poster/index.js'], WF)[0])

    def test_reads_real_workflows(self):
        import os
        names = {n for n, _, _ in push_workflows(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))}
        self.assertIn('cloudflare-pages.yml', names)
        self.assertNotIn('sync-from-main.yml', names)   # pushes to main, not production

    def test_new_workflow_waits_for_main(self):
        import io
        from unittest import mock
        from urllib.error import HTTPError
        import joint_automerge as J
        err = HTTPError('u', 404, 'Not Found', {}, io.BytesIO(b'{}'))
        with mock.patch.object(J, 'api', side_effect=err):
            self.assertFalse(J.dispatch('studio-compare.yml'))
        with mock.patch.object(J, 'api', return_value={}):
            self.assertTrue(J.dispatch('cloudflare-pages.yml'))

    def test_head_workflows_are_planned(self):
        import os, subprocess
        import joint_automerge as J
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sha = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True).stdout.strip()
        cwd = os.getcwd()
        os.chdir(root)
        try:
            names = {n for n, _, _ in J.workflows_at(sha, [('only-on-base.yml', None, True)])}
        finally:
            os.chdir(cwd)
        self.assertIn('cloudflare-pages.yml', names)
        self.assertIn('only-on-base.yml', names)


if __name__ == '__main__':
    unittest.main()
