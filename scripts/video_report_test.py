import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import video_report as R

A,B,C,D = ('a'*64,'b'*64,'c'*64,'d'*64)
NOW = 1798236000

def label(subject,origin='vision'):
    return dict(subject=subject,origin=origin)

class Report(unittest.TestCase):
    rows = {A:dict(label=label('fresh_rack'),captured=NOW-60,seconds=8.2),
            B:dict(label=label('storage','reviewed'),captured=NOW-50,seconds=5),
            C:dict(label=label('unknown'),captured=NOW-40,seconds=6),
            D:dict(label=label('screen','reviewed'),captured=None,seconds=9)}
    words = {C:dict(status='speech',segments=[dict(text='Got this cool vintage.')]),
             A:dict(status='no_speech',segments=[]),
             D:dict(status='speech',segments=[dict(text='private screen words')])}

    def test_counts_and_sources(self):
        text = R.build(self.rows,self.words,dict(completed=7,editorial_status='no new story'),NOW)
        for line in ('Videos in the library: 4','Identified: 3','Not identified yet: 1',
                     'Not identified, but we have the words: 1','  2  A saved review of the clip',
                     '  1  The AI looking at pictures from the clip','  1  fresh rack','  7  completed'):
            self.assertIn(line,text)
        self.assertIn('not identified | "Got this cool vintage."',text)
        self.assertNotIn('private screen words',text)
        self.assertLess(text.index('Got this cool'),text.index('No date'))

    def test_save_rewrites_one_daily_file_and_leaves_inventory_alone(self):
        calls=[]; index='V/B_Roll/'+A+'/_index.json'
        class Drive:
            known={}; library={index:{}}; transcripts={}; revisions={}; capture_times={A:{'captured':NOW}}
            def record(self,p):
                assert p in self.known
                return dict(sha256=A,seconds=4,label=label('unknown'))
            def read_json(self,k): return dict(label=label('coffee')) if k=='labels/v3/'+A+'.json' else None
            def remote(self,p): return 'tf:'+p
            def rc(self,*a): calls.append((a,Path(a[1]).read_text()))
        with tempfile.TemporaryDirectory() as t:
            d=Drive(); d.temp=Path(t)
            self.assertEqual(R.save(d,'V/_pipeline','V',{},NOW),1)
        self.assertEqual(d.known,{})
        (args,text),=calls
        self.assertEqual(args[2],'tf:V/_pipeline/reports/Video report 2026-12-25.txt')
        self.assertNotIn('--immutable',args)
        self.assertIn('coffee (AI)',text)

    def test_the_script_the_live_workflow_runs_saves_the_report(self):
        # The first version was attached to a script production never starts.
        root=Path(__file__).resolve().parents[1]
        workflow=(root/'.github/workflows/video-pipeline.yml').read_text()
        self.assertIn('scripts/video_source.py ${{ steps.config.outputs.mode }}',workflow)
        import runpy, video_intake, video_rules, video_source
        from unittest.mock import patch
        saved=[]
        class Drive:
            def __init__(self,temp): self.temp=temp
        with patch.object(sys,'argv',['video_source.py','process']), patch.object(video_intake,'sweep',return_value={'completed':7}), \
             patch.object(video_rules,'ScriptProviders',lambda d:None), patch.object(R,'save',side_effect=lambda d,w,v,e,n:saved.append((w,v,e['completed'])) or 3), \
             patch.object(video_intake,'Drive',Drive), patch.dict('os.environ',{'GITHUB_STEP_SUMMARY':''}):
            with self.assertRaises(SystemExit) as out: runpy.run_path(str(root/'scripts/video_source.py'),run_name='__main__')
        self.assertEqual((out.exception.code,saved),(0,[(video_intake.WORK,video_intake.VAULT,7)]))
        with patch.object(R,'save',side_effect=OSError('offline')): R.finish(None,{},NOW)   # never stops intake

if __name__=='__main__': unittest.main()
