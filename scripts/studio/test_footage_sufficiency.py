"""Small private diagnostic gate contracts, no external media or calls."""
import unittest
from footage_sufficiency import best, episode, frames, merged, shot, FPS, distinct_hunt_sources

def source(name):
    return dict(src=name,digest=name,kind='video',seconds=30,capture_order=0,has_audio=False,
                description='Reviewed visual',policy=dict(subject='inspection',use='search',windows=[dict(start=0,end=30,use='search',evergreen=True)],sensitive_seconds=[]))
class TestSufficiency(unittest.TestCase):
    def test_exact_frames_and_duration(self):
        self.assertEqual(frames(.35,1.6),(9,38))
        self.assertEqual(merged([(0,3),(1,4),(5,6)]),[(0,4),(5,6)])
        self.assertIsNone(best('a',[('search',0,29)],{'a':[20]*60}))
        s=best('a',[('search',0,240)],{'a':[20]*60})
        self.assertEqual(s['output_frames'],102)
    def test_short_held(self):
        r=episode('hunt',[12,15],[shot('a','search',0,90)],{'a':source('a')},{'a':[20]*60})
        self.assertFalse(r['raw_ready']);self.assertEqual(r['shortfall'],8.25)
    def test_single_source_duration_is_not_episode_readiness(self):
        r=episode('haul',[15,30],[shot('a','search',0,96),shot('a','search',96,192),shot('a','search',192,288),shot('a','search',288,360)],{'a':source('a')},{'a':[20]*60})
        self.assertTrue(r['raw_ready']);self.assertFalse(r['episode_footage_ready'])
    def test_two_sources_and_required_beats(self):
        sources={k:source(k) for k in ('a','b')}
        shots=[shot('a','search',0,96),shot('a','search',96,192),shot('b','search',0,96),shot('b','search',96,168)]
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
        self.assertEqual(sum(x['output_frames'] for x in out),360)
    def test_repeated_time_rejected(self):
        with self.assertRaisesRegex(ValueError,'overlap'):
            episode('haul',[15,30],[shot('a','search',0,96),shot('a','search',60,144)],{'a':source('a')},{'a':[20]*60})
if __name__=='__main__':unittest.main()
