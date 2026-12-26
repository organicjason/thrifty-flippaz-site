"""The lock refuses each kind of drift, and lets a planned episode through."""
import copy,subprocess,sys,json,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import episode_gate as G
LEDGER=dict(videos=[dict(title='The Bear Deal',used={G.clip_key('IMG_1'):[[0,10]]}),dict(title='The Heelys Wheel',subjects=[r'\bheely'])])
GOOD=dict(owner_original_audio=True,boundaries=[dict(picture='cut')],episode=dict(title='The Warehouse',beat='warehouse/unit_progress',follows='The Bear Deal',
  idea='the rule builds the unit',payoff='looks like the brochure',clips={'a.mp4':['IMG_2',0]}),
  shots=[dict(piece='hook',src='a.mp4',at=0,dur=3,kicker='K',lines=['A','B'],graphic_attack_frame=40),dict(piece='ladder',src='a.mp4',at=3,dur=7),dict(piece='hook',src='a.mp4',at=10,dur=4,lines=['Done.'])])
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'editorial'))
from next_episode import seal,choose
PACKET=dict(title='The Warehouse',beat='warehouse/unit_progress',follows='The Bear Deal',said=['Got the totes','Got a rod','Shelf goes here'],facts=['Nearly empty before'],line=['Looks like the brochure.','Bridge.'],clips={'IMG_2':'x','IMG_3':'y'})
PACKET['id']=seal(PACKET);GOOD['episode'].update(packet=PACKET,clips={'a.mp4':['IMG_2',0],'b.mp4':['IMG_3',0]})
GOOD['shots']=[dict(piece='hook',src='a.mp4',at=0,dur=3,kicker='K',lines=['Nearly','empty.'],graphic_attack_frame=40,**{'from':'fact:0'}),dict(piece='ladder',src='a.mp4',at=3,dur=7,lines=['The totes.'],**{'from':'said:0'}),
 dict(piece='footage',src='b.mp4',at=0,dur=2),dict(piece='hook',src='b.mp4',at=2,dur=2,lines=['A rod.'],**{'from':'said:1'}),dict(piece='hook',src='a.mp4',at=10,dur=4,lines=['Shelf.'],**{'from':'said:2'})]
fx=dict(nodes=[dict(id='rule.gold')])
GOOD['shots'][0:0]=[];GOOD['shots']+=[]
for n in (1,2,4):GOOD['shots'][n]['vfx']=dict(fx)
GOOD['shots'][2]['vfx']=dict(fx,analysis=dict(track_points=[[.5,.5]]))
class Lock(unittest.TestCase):
    def bad(self,text,change):
        p=copy.deepcopy(GOOD);change(p);self.assertTrue(any(text in x for x in G.problems(p,LEDGER)),G.problems(p,LEDGER))
    def test_a_planned_episode_passes(self):self.assertEqual(G.problems(GOOD,LEDGER),[])
    def test_remakes(self):
        self.bad('already made: The Bear Deal',lambda p:p['episode'].update(title='Bear Deal Two'))
        self.bad('covers this subject',lambda p:p['shots'][0].update(lines=['Lost a Heelys wheel.']))
    def test_story(self):
        self.bad('not a documented story',lambda p:p['episode'].update(beat='warehouse/made_up'))
        self.bad('not a finished video',lambda p:p['episode'].update(follows='Nothing'))
        self.bad('idea is missing',lambda p:p['episode'].pop('idea'))
    def test_footage(self):
        self.bad('already in The Bear Deal',lambda p:p['episode'].update(clips={'a.mp4':['IMG_1',0]}))
        self.bad('not matched',lambda p:p['episode'].update(clips={'x':['IMG_2',0]}))
    def test_his_story_is_what_it_is_made_of(self):
        self.bad('no story packet',lambda p:p['episode'].pop('packet'))
        self.bad('changed after',lambda p:p['episode']['packet']['said'].append('I made this up'))
        self.bad('do not say which part',lambda p:p['shots'][0].pop('from'))
        self.bad('do not match',lambda p:p['shots'][1].update(lines=['Something invented.']))
        self.bad("fewer than three",lambda p:p['shots'][3].update({'lines':['The totes.'],'from':'said:0'}))
        self.bad('not part of this story',lambda p:p['episode']['clips'].update({'a.mp4':['IMG_9',0]}))
        self.bad('bare minimum',lambda p:p['episode'].update(clips={'a.mp4':['IMG_2',0]}))
    def test_every_finished_video_is_an_example(self):
        from next_episode import examples,references
        refs,calls=examples(dict(title='Bins',facts=['He bought bins and a desk']),references())
        self.assertGreaterEqual(len(refs),14);self.assertTrue({'Corporate Overview V9','Questionable Shopping Habits Corporate Headquarters'}<={c['video'] for c in calls},calls)
        def rich(p,**k):
            q=p['episode']['packet'];q.update(examples=[dict(video=v) for v in 'ABC'],callbacks=[dict(video='A',words='Bins',screen='x')],techniques=[dict(id=i) for i in 'xyz']);q['id']=seal(q)
            p['episode'].update(dict(learned=dict(A='1',B='2',C='3'),techniques=list('xyz')),**k)
        self.bad('calls back',rich)
        self.bad('at least three finished videos',lambda p:rich(p,learned=dict(A='1')))
        self.bad('three moves',lambda p:rich(p,techniques=['made_up']))
    def test_the_calendar_decides(self):
        import content_calendar as C
        def off(p):q=p['episode']['packet'];q.update(slot=dict(slot=99));q['id']=seal(q)
        self.bad('no slot',off)
        book=json.loads((G.ROOT/'config'/'running_jokes.json').read_text());ev=lambda t,d:dict(title=t,date=d,evidence=dict(tsunami_hoard_footage='x'),clips={'IMG_2':'x'})
        story=dict(events=[ev('Early','2026-12-01'),ev('Later','2026-12-09'),ev('Loose','2026-11-01')]);cal=dict(story=[dict(slot=2,title='Early',bucket='B'),dict(slot=1,title='Later',bucket='A')])
        p,_=choose(story,dict(videos=[]),book,cal);self.assertEqual((p['title'],p['slot']['bucket'],[q['title'] for q in p['queue']]),('Later','A',['Early']))
        real=json.loads(C.BOOK.read_text());self.assertEqual(C.unruled(real),[]);self.assertEqual(C.unruled(dict(story=[dict(title='X',slot=1)])),['X'])
        self.assertTrue(set(s['bucket'] for s in real['story'])<=set(json.loads((G.ROOT/'config'/'story_bible.json').read_text())['series']))
        with self.assertRaises(SystemExit):C.place(real,3,'The Bear Deal')
    def test_a_choice_without_his_rule_is_refused(self):
        def ruled(p,**k):
            q=p['episode']['packet'];q['jay_rules']=[dict(id=d+'_rule',covers=d) for d in G.DECISIONS];q['id']=seal(q)
            p['episode']['because']={**{d:[d+'_rule'] for d in G.DECISIONS},**k}
        ok=copy.deepcopy(GOOD);ruled(ok);self.assertEqual(G.problems(ok,LEDGER),[])
        self.bad('because.music',lambda p:ruled(p,music=[]));self.bad('because.pace',lambda p:ruled(p,pace=['i_felt_like_it']));self.bad('because.words',lambda p:ruled(p,words=['music_rule']))
    def test_the_picker_follows_the_story(self):
        book=json.loads((G.ROOT/'config'/'running_jokes.json').read_text());ev=lambda t,d,**k:dict(title=t,date=d,evidence=dict(tsunami_hoard_footage='x'),clips={'IMG_2':'x'},**k)
        led=dict(videos=[dict(title='One',date='2026-12-01',order=1)]);story=dict(events=[ev('Three','2026-12-05'),ev('Two','2026-12-03'),ev('One','2026-12-01')])
        a,_=choose(story,led,book);self.assertEqual((a['title'],a['follows'],a['queue'][0]['title']),('Two','One','Three'))
        led['videos'].append(dict(title='Two',date='2026-12-03',order=2));self.assertEqual(choose(story,led,book)[0]['title'],'Three')
        led['videos'][-1]['beat']='treasure_tsunami/hoard';b,w=choose(story,led,book);self.assertIsNone(b);self.assertEqual(w[0]['needs'],['a story beat'])
    def test_look(self):
        self.bad('only captions, cards',lambda p:[(x.pop('vfx',None),x.update(piece='footage')) for x in p['shots'][1:]])
        self.bad('come from it',lambda p:p['shots'][1].pop('vfx'))
        self.bad('nothing is tracked',lambda p:p['shots'][2]['vfx'].pop('analysis'))
        self.bad('in a row',lambda p:p.update(shots=[p['shots'][0]]*4+p['shots'][1:]))
        self.bad('not a pile',lambda p:p.update(boundaries=[dict(picture=k) for k in('whip_pan','flash_cut','zoom_punch')]))
        self.bad('no hook',lambda p:p['shots'][0].pop('kicker'))
    def test_prices_need_a_record(self):self.bad('$40 has no record',lambda p:p['shots'][0].update(lines=['Paid $40.']))
    def test_the_real_command_stops(self):
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/'p.json';p=copy.deepcopy(GOOD);p.pop('episode');f.write_text(json.dumps(p))
            r=subprocess.run([sys.executable,str(Path(__file__).with_name('render.py')),str(f),t,t+'/o.mp4'],capture_output=True,text=True)
            self.assertNotEqual(r.returncode,0);self.assertIn('EPISODE LOCK',r.stderr);self.assertFalse(Path(t+'/o.mp4').exists())
if __name__=='__main__':unittest.main()
