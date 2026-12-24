from hunt_intake import *
from unittest.mock import patch
from video_api import Hold
import hashlib
import unittest
def digest(i):return hashlib.sha256(str(i).encode()).hexdigest()
def stamp(hour,minute=0):return dt.datetime(2026,12,23,hour,minute,tzinfo=timeline.PT).timestamp()
day='2026-12-23'
class Fixture(DiscoveryDrive):
    def __init__(self):
        self.docs={};self.known={};self.entries=[];self.files={};self.library={};self.calls=0
    def inventory(self):self.calls+=1
    def rc(self,*args):raise AssertionError('unexpected remote command '+args[0])
    def record(self,k):return self.docs[k]
    def read_json(self,k):
        if k=='capture-source.json':return {'folder':'test'}
        if k=='capture-timeline.json':return dict(files=self.files)
        return self.docs.get(k)
    def add(self,i,t,subject='rack',session='first',indexed=True,used=None):
        h=digest(i);md=h[:32];key=str(i)
        self.files[key]=dict(sha256=h,md5=md,captured=t,basis='com.apple.quicktime.creationdate',kind='video')
        self.entries.append(dict(ID=key,Path='IMG_'+key+'.MOV',Hashes={'md5':md},Size=1))
        if not indexed:return
        folder=vi.VAULT+'/'+HUNT+'/'+h+'/'
        info=dict(sha256=h,md5=md,media=folder+'source.MOV',sheet=folder+'_contact_sheet.jpg',seconds=4,
          routing=dict(series=HUNT,clean=True,clear=True,private=False),label_version=VERSION,
          label=dict(subject=subject,private=False,duration=4,session=session,windows=[dict(start=0,end=4,use='interior' if subject=='entry' else 'search',evergreen=False)]))
        self.docs['pending/'+md+'.json']=info
        self.docs[folder+'_index.json']=info
        self.known[vi.WORK+'/indexed/'+md+'.json']={}
        if used:self.known[vi.WORK+'/'+used+'/'+h+'.json']={}
        self.library[folder+'_index.json' ]={'Size':1}
        self.library[info['sheet']]={'Size':1}
    def run(self):
        with patch.object(timeline,'PHONE_ROOT_SHA256',hashlib.sha256(b'test').hexdigest()):
            return discover_hunt(self,day)
def ids(out):return [[c['sha256'] for s in x['sections'] for c in s['clips']] for x in out['batches']]
class Tests(unittest.TestCase):
    def test_clock(self):
        d=Fixture()
        for i in [3,1,2]:d.add(i,stamp(10,i),'entry' if i==1 else 'rack')
        d.add(4,stamp(11,3));d.add(5,stamp(11,6),session='second')
        d.add(6,stamp(0)-1);d.add(7,stamp(0)+86400);d.add(8,None)
        q=d.run()
        self.assertEqual(ids(q),[[digest(1),digest(2),digest(3)],[digest(4)],[digest(5)]])
        self.assertEqual([s['section'] for s in q['batches'][0]['sections']],['entry','rack'])
        d.entries.reverse();self.assertEqual(q,d.run());self.assertEqual(d.calls,2)
    def test_alias(self):
        d=Fixture();d.add(1,stamp(10))
        d.files['copy']=d.files['1'];d.entries.append(dict(d.entries[0],ID='copy',Path='IMG_99.MOV'))
        self.assertEqual(ids(d.run()),[[digest(1)]])
        d.entries[-1]['Path']='ScreenRecording_12-23-2026.mp4'
        self.assertFalse(ids(d.run()))
    def test_unbound(self):
        from hunt_review import review_day
        from hunt_verify import check_review
        import copy
        d=Fixture()
        for i,t in enumerate([stamp(13),stamp(10),stamp(10,1)]):d.add(i,t,indexed=False)
        d.run();d.reviewed={};d.chapter_notes=lambda:[]
        q,ev=review_day(d,d.live_timeline,day)
        self.assertEqual([len(s[0]['clips']) for s in q['sessions']],[2,1])
        check_review(d.live_timeline,ev,q,day)
        for change in ('reverse','drop','combine'):
            bad=copy.deepcopy(q)
            if change=='reverse':bad['sessions'].reverse()
            if change=='drop':bad['sessions'].pop()
            if change=='combine':bad['sessions'][0].extend(bad['sessions'].pop())
            with self.assertRaises(AssertionError):check_review(d.live_timeline,ev,bad,day)
    def test_pending(self):
        d=Fixture();d.add(1,stamp(10),indexed=False);d.add(2,stamp(11),used='delivered');d.add(3,stamp(11),used='story-drafts')
        d.add(4,stamp(12));d.docs['pending/'+digest(4)[:32]+'.json']['routing']['private']=True
        q=d.run();self.assertFalse(ids(q));self.assertEqual(q['counts']['previously_used'],2)
    def test_window(self):
        d=Fixture();d.add(1,stamp(10));d.docs['pending/'+digest(1)[:32]+'.json']['label']['duration']=6
        self.assertFalse(ids(d.run()))
    def test_boundaries(self):
        d=Fixture()
        for i in range(3):d.add(i,stamp(10,i))
        key='editorial-notes-20261223-01.json';d.known[vi.WORK+'/'+key]={}
        d.docs[key]=dict(editor='Jay',version=1,boundaries=dict(stop_after=[digest(0)],exclude=[digest(2)]))
        self.assertEqual(ids(d.run()),[[digest(0)],[digest(1)]])
    def test_wrong_record(self):
        d=Fixture();d.add(1,stamp(11))
        d.docs[vi.VAULT+'/'+HUNT+'/'+digest(1)+'/_index.json']={}
        with self.assertRaises((KeyError,Hold)):d.run()
    def test_discover(self):
        import video_source,subprocess
        from contextlib import redirect_stdout
        import io
        f=Fixture();f.add(1,stamp(13));f.add(2,stamp(12,59),'entry')
        h=digest(2);meta=f.entries.pop()
        path=f.docs['pending/'+h[:32]+'.json']['media']
        f.library[path]=meta
        f.docs['capture-source.json']=dict(folder='test')
        f.docs['capture-timeline.json']=dict(files=f.files)
        known=set(k[len(vi.WORK)+1:] for k in f.known)|{k for k in f.docs if not k.startswith(vi.VAULT+'/')}
        commands=[]
        def fake(*args):
            op,target=args[args.index('ERROR')+1:args.index('ERROR')+3]
            commands.append(op)
            key=target.split(':',1)[1]
            if op=='copy':return b''
            if op=='cat':v=f.docs[key.removeprefix(vi.WORK+'/')]
            elif op=='lsjson':
                if key==vi.WORK:v=[dict(Path=k,Size=1) for k in sorted(known)]
                elif key==vi.READY:v=[]
                elif key==vi.VAULT:v=[dict(info,Path=k[len(vi.VAULT)+1:]) for k,info in f.library.items()]
                elif key=='':v=f.entries
                else:raise AssertionError('unexpected path')
            else:raise AssertionError(op)
            return json.dumps(v).encode()
        pin=hashlib.sha256(b'test').hexdigest()
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp,patch.object(timeline,'PHONE_ROOT_SHA256',pin),patch.object(video_source,'PHONE_ROOT_SHA256',pin),patch.object(vi,'cmd',fake):
            d=object.__new__(DiscoveryDrive);d.temp=Path(tmp);d.config=d.temp/'unused'
            for x in f.files.values():x['cells']=[]
            q=discover_hunt(d,day)
            self.assertEqual(ids(q),[[digest(2),digest(1)]])
            self.assertEqual(set(commands),{'lsjson','cat','copy'})
            self.assertTrue(all(p.name=='records.txt' for p in d.temp.iterdir()))
    def test_fresh_capture(self):
        import subprocess
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
            d=Fixture();p=Path(tmp)/'capture.mov'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=size=32x32:rate=1','-frames:v','1','-movflags','use_metadata_tags','-metadata','com.apple.quicktime.creationdate=2026-12-23T12:00:00-08:00',str(p)],check=True)
            d.temp=p.parent
            d.entries=[dict(ID='A',Path='IMG_7000.MOV',Hashes={'md5':vi.file_hash(p,'md5')},Size=p.stat().st_size)]
            def fixture_read(*args):
                self.assertEqual(args[0],'copyto')
                self.assertEqual(Path(args[2]),p)
            d.rc=fixture_read
            q=d.run()
            self.assertEqual(q['counts'],{'awaiting_index_or_other_route':1})
            self.assertEqual(d.live_timeline[next(iter(d.live_timeline))]['captured'],stamp(12))
            self.assertEqual(q['batches'],[])
    def test_missing_source_is_not_empty(self):
        with patch.dict(os.environ,{'VIDEO_DRIVE_JSON':''}):
            self.assertEqual(today()['status'],'drive_unavailable')
    def test_batches_keep_order(self):
        d=Fixture()
        for i in reversed(range(vi.LIMIT+2)):d.add(i,stamp(12)+i)
        self.assertEqual([h for g in ids(d.run()) for h in g],[digest(i) for i in range(vi.LIMIT+2)])
    def test_morning_and_legacy(self):
        d=Fixture();d.add(1,stamp(10));d.add(2,stamp(11))
        d.docs['pending/'+digest(2)[:32]+'.json']['label_version']=0
        key='editorial-notes-20261223-01.json';d.known[vi.WORK+'/'+key]={}
        d.docs[key]=dict(version=1,editor='Jay',notes={digest(1):dict(purpose='morning_open')})
        self.assertFalse(ids(d.run()))
    def test_write_block(self):
        d=object.__new__(DiscoveryDrive);d.temp=Path.cwd()
        for cmd in [('copyto','local','tf:publish'),('moveto','a','b'),('delete','x')]:
            with self.assertRaises(Hold):d.rc(*cmd)
    def test_independent(self):
        from hunt_verify import verify
        from copy import deepcopy
        d=Fixture();d.add(1,stamp(10));d.add(2,stamp(10,1))
        result=json.loads(json.dumps(d.run()))
        snap=[d.live_timeline,[[h,d.record(path.replace('source.MOV','_index.json')),None,None] for path,h in d.inputs.items()],[],{},[],VERSION,vi.LIMIT]
        self.assertEqual(verify(snap,result,day)['eligible'],2)
        for change in ('reverse','drop','duplicate','bad_time'):
            bad=deepcopy(result);clips=bad['batches'][0]['sections'][0]['clips']
            if change=='reverse':clips.reverse()
            if change=='drop':clips.pop()
            if change=='duplicate':clips.append(clips[0])
            if change=='bad_time':clips[0]['captured']+=1
            with self.assertRaises(AssertionError):verify(snap,bad,day)
if __name__=='__main__':unittest.main()
