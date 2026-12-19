"""Exercise real cleanup shell against disposable fake remote state, not GitHub."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
HEAD='a'*40
BRANCH='deepseek/guide-denim-7'
FAKE=r"""#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
p=Path(os.environ['STATE']); state=json.loads(p.read_text()); args=sys.argv[1:]
if Path(sys.argv[0]).name=='git':
    if args[0]=='ls-remote':
        if state['head']: print(state['head']+'\trefs/heads/deepseek/guide-denim-7')
    elif args[0]=='push':
        assert args[1]=='--force-with-lease=refs/heads/deepseek/guide-denim-7:'+state['head']
        state['head']=''; state['deletes']+=1
    else: raise Exception(args)
elif args[:2]==['pr','list']:
    print(json.dumps([dict(number=8,state=state['pr'],headRefOid=state['pr_head'],headRefName='deepseek/guide-denim-7',isCrossRepository=False)] if state['pr'] else []))
elif args[:2]==['pr','close']:
    assert args[2]=='8'; state['pr']='CLOSED';state['closes']+=1
elif args[:2]==['pr','view']:
    print(state['pr'])
else: raise Exception(args)
p.write_text(json.dumps(state))
"""
class FinalizerTests(unittest.TestCase):
    def run_case(self, head=HEAD, pr='OPEN', promoted='failure', pr_head=HEAD):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); state=root/'state.json'
            state.write_text(json.dumps(dict(head=head,pr=pr,pr_head=pr_head,deletes=0,closes=0)))
            for file in ('git','gh'):
                f=root/file; f.write_text(FAKE); f.chmod(0o755)
            env=dict(os.environ,PATH=str(root)+':'+os.environ['PATH'],STATE=str(state),
                     SLUG='denim',SAVED_HEAD=HEAD,GITHUB_RUN_ID='7',GH_REPO='o/r',PROMOTED=promoted)
            run=subprocess.run(['bash',str(ROOT/'scripts/one_shot_finalize.sh')],env=env,capture_output=True,text=True)
            return run,json.loads(state.read_text())
    def test_rejected_closes_and_deletes(self):
        run,s=self.run_case()
        self.assertEqual(run.returncode,1)
        self.assertEqual((s['closes'],s['deletes'],s['pr'],s['head']),(1,1,'CLOSED',''))
    def test_merged_deletes(self):
        run,s=self.run_case(pr='MERGED',promoted='success')
        self.assertEqual(run.returncode,0)
        self.assertEqual((s['closes'],s['deletes']),(0,1))
    def test_foreign_head_preserved(self):
        run,s=self.run_case(head='b'*40)
        self.assertNotEqual(run.returncode,0)
        self.assertEqual((s['closes'],s['deletes']),(0,0))
    def test_foreign_pr_preserved(self):
        run,s=self.run_case(pr_head='b'*40)
        self.assertNotEqual(run.returncode,0)
        self.assertEqual((s['closes'],s['deletes']),(0,0))
    def test_save_failed_before_pr(self):
        run,s=self.run_case(pr=None)
        self.assertNotEqual(run.returncode,0)
        self.assertEqual((s['closes'],s['deletes']),(0,1))
if __name__=='__main__': unittest.main()
