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


if __name__ == '__main__':
    unittest.main()
