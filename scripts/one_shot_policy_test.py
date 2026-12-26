import shutil
import tempfile
import unittest
from pathlib import Path
from one_shot_policy import audit, ROOT

class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        shutil.copytree(ROOT/'.github/workflows',self.root/'.github/workflows')

    def mutate(self, name, old, new):
        p=self.root/'.github/workflows'/name
        s=p.read_text()
        self.assertIn(old,s)
        p.write_text(s.replace(old,new,1))
        self.assertTrue(audit(self.root), name)

    def test_repository(self):
        self.assertEqual(audit(self.root),[])

    def test_unguarded_key(self):
        self.mutate('studio.yml',"github.run_attempt == 1 && (github.ref_name == 'production/cloudflare' || github.ref_name == 'codex/studio-optical-acquisition-20261224') && secrets.CHATGBTAPI","secrets.CHATGBTAPI")

    def test_no_other_branch(self):
        self.mutate('studio.yml',"github.ref_name == 'codex/studio-optical-acquisition-20261224') && secrets.CHATGBTAPI","github.ref_name == 'any') && secrets.CHATGBTAPI")

    def test_no_automatic_start(self):
        self.mutate('studio.yml','  workflow_dispatch:','  push:\n  workflow_dispatch:')

    def test_recursive_agent(self):
        self.mutate('deepseek-agent.yml','  workflow_dispatch:', '  issue_comment:')

    def test_missing_cleanup(self):
        self.mutate('guide-improve.yml','bash scripts/one_shot_finalize.sh','echo retained')

    def test_default_paid(self):
        self.mutate('video-pipeline.yml','default: false','default: true')

    def test_new_provider(self):
        (self.root/'.github/workflows/evil.yml').write_text("name: bypass\non: push\njobs: {}\nenv:\n  KEY: ${{ secrets.ANTHROPIC_API_KEY }}\n")
        self.assertTrue(audit(self.root))

    def test_write_access(self):
        self.mutate('studio.yml','contents: read','contents: write')

    def test_paid_recovery(self):
        self.mutate('workbench-recovery.yml','GH_TOKEN:','GUIDE_PAID_RETRIES_AUTHORIZED: true\n          GH_TOKEN:')

    def test_recursive_guide(self):
        self.mutate('guide-improve.yml','  schedule:', '  push:\n  schedule:')

if __name__=='__main__':
    unittest.main()
