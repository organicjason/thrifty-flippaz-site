"""Small private diagnostic gate contracts, no external media or calls."""
import unittest, json, tempfile
from pathlib import Path
from footage_sufficiency import best, episode, frames, merged, shot, FPS, distinct_hunt_sources, history_exclusions, morning_picks, inspect_edit_history

def source(name):
    return dict(src=name,digest=name,kind='video',seconds=30,capture_order=0,has_audio=False,
                description='Reviewed visual',policy=dict(subject='inspection',use='search',windows=[dict(start=0,end=30,use='search',evergreen=True)],sensitive_seconds=[]))
class TestSufficiency(unittest.TestCase):
    def test_exact_frames_and_duration(self):
        self.assertEqual(frames(.35,1.6),(11,48))
        self.assertEqual(merged([(0,3),(1,4),(5,6)]),[(0,4),(5,6)])
        self.assertIsNone(best('a',[('search',0,37)],{'a':[20]*60}))
        s=best('a',[('search',0,300)],{'a':[20]*60})
        self.assertEqual(s['output_frames'],128)
    def test_short_held(self):
        r=episode('hunt',[12,15],[shot('a','search',0,105)],{'a':source('a')},{'a':[20]*60})
        self.assertFalse(r['raw_ready']);self.assertEqual(r['shortfall'],8.5)
    def test_single_source_duration_is_not_episode_readiness(self):
        r=episode('haul',[15,30],[shot('a','search',0,120),shot('a','search',120,240),shot('a','search',240,360),shot('a','search',360,450)],{'a':source('a')},{'a':[20]*60})
        self.assertTrue(r['raw_ready']);self.assertFalse(r['episode_footage_ready'])
    def test_two_sources_and_required_beats(self):
        sources={k:source(k) for k in ('a','b')}
        shots=[shot('a','search',0,120),shot('a','search',120,240),shot('b','search',0,120),shot('b','search',120,210)]
        sharp={k:[20]*60 for k in sources}
        self.assertTrue(episode('haul',[15,30],shots,sources,sharp,required=('detail',),present=('detail',))['episode_footage_ready'])
        self.assertFalse(episode('haul',[15,30],shots,sources,sharp,required=('detail','sale'),present=('detail',))['raw_ready'])
    def test_distinct_hunt_keeps_browse_variety_and_skips_duplicate(self):
        data=[('store','location_only','storefront'),('rack','search','clothing rack'),
              ('detail','inspection','metal tray'),('repeat','search','tray'),
              ('glass','search','glassware')]
        sources={k:source(k) for k,_,_ in data}
        mapping={}
        for i,(k,use,obj) in enumerate(data):
            sources[k]['capture_order']=i
            sources[k]['policy']['windows']=[dict(start=0,end=10,use=use,evergreen=False)]
            mapping[k]={'label':{'objects':[obj]}}
        sharp={k:[20]*60 for k in sources}
        out=distinct_hunt_sources(list(sources),sources,mapping,sharp,[12,15])
        self.assertEqual(set(x['src'] for x in out),{'store','rack','detail','glass'})
        self.assertEqual(sum(x['output_frames'] for x in out),448)       # four equal 112-frame selects inside 15 s
    def test_existing_receipts_distinguish_used_and_exposed(self):
        a,b,c='a'*64,'b'*64,'c'*64
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)
            (path/'plan.json').write_text(json.dumps({'studio':{'sources':{'a.mov':{'sha256':a},'b.mov':{'sha256':b}}},'shots':[{'src':'a.mov'}]}))
            (path/'graph.json').write_text(json.dumps({'graph':{'scenes':[{'sha256':c}]}}))
            audit=inspect_edit_history(path)
            self.assertEqual(audit['prior_used'],[a,c]);self.assertEqual(audit['prior_exposed'],[a,b,c]);self.assertEqual(audit['records'],2)
    def test_history_excludes_used_and_exposed_hashes(self):
        a,b='a'*64,'b'*64
        self.assertEqual(history_exclusions({'records':41,'prior_used':[a],'prior_exposed':[b]}),{a,b})
        for invalid in ({},{'records':0,'prior_used':[],'prior_exposed':[]},{'records':1,'prior_used':['filename.mov'],'prior_exposed':[]}):
            with self.assertRaises(ValueError):history_exclusions(invalid)
    def test_morning_distinct_arrival_and_optional_alternative(self):
        data=[('road','road','travel',0,12,'Street', ['cell']),('shop','storefront','location_only',20,3.75,'Coffee shop',['cell']),
              ('cup','coffee','morning',120,4,'Coffee cup',['cell']),('short','coffee','morning',150,1,'Coffee cup',['cell']),
              ('other','storefront','location_only',10,8,'Thrift store',['cell']),('distant','road','travel',10,15,'Street',['other'])]
        sources={};mapping={};sharp={}
        for n,subject,use,at,end,desc,cells in data:
            s=source(n);s.update(captured=at,capture_order=at);s['policy'].update(subject=subject,use=use,windows=[dict(start=0,end=end,use=use,evergreen=False)])
            sources[n]=s;mapping[n]={'label':{'description':desc},'capture':{'cells':cells}};sharp[n]=[20]*60
        picks,roles,alts=morning_picks(sources,mapping,sharp,[15,15])
        self.assertEqual({x['src'] for x in picks},{'road','shop','cup'})
        self.assertEqual(set(roles),{'travel','cafe_exterior','morning'})
        self.assertEqual([x['shot']['src'] for x in alts],['short'])
        self.assertEqual(sum(x['output_frames'] for x in picks),360)
        del sources['shop']
        picks,roles,_=morning_picks(sources,mapping,sharp,[15,15]);self.assertEqual(set(roles),{'travel','morning'})
        mapping['road']['capture']['cells']=['other']
        sources.pop('distant')
        picks,roles,_=morning_picks(sources,mapping,sharp,[15,15]);self.assertEqual(roles,['morning'])
    def test_repeated_time_rejected(self):
        with self.assertRaisesRegex(ValueError,'overlap'):
            episode('haul',[15,30],[shot('a','search',0,120),shot('a','search',75,180)],{'a':source('a')},{'a':[20]*60})
if __name__=='__main__':unittest.main()
