"""Photo memory regression checks. All Drive reads are mapped to local files."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from video_api import Hold
from video_intake import Drive, ROOT_ID, WORK
from video_memory import record_memory
from video_identification_test import Identification


class FindContext(unittest.TestCase):
    def test_context_does_not_prove_a_purchase(self):
        from video_memory import find_context
        labels={h:dict(captured=1000+i,ids=[h],kind=k,private=k=='screenshot')
                for i,(h,k) in enumerate(zip('abcde',['video','screenshot','video','photo','video']))}
        labels['a'].update(setting='in_store')
        labels['d'].update(setting='car')
        def run(events):
            return find_context(labels,dict(a=dict(cells=['x']),d=dict(cells=['y'])),{'c'},{'e'},
                                events,{'a/d':['geometry',40]}, {})
        r=run([])
        self.assertEqual(r['a']['acquisition'],'unconfirmed')
        self.assertEqual([v['kind'] for v in r['a']['neighbors']],['screenshot','screen recording','photo'])
        self.assertEqual(r['a']['neighbors'][-1]['place'],'different area')
        self.assertNotIn('e',r)
        event=dict(evidence='owner note',units={'item':{}},
                   media=[dict(id=h,unit='item',role='product') for h in 'ad'])
        self.assertEqual(run([event])['a']['acquisition'],'likely bought')
        event['units']['item'].update(acquisition='bought',acquisition_source='owner')
        r=run([event])
        self.assertEqual(r['d']['acquisition'],'confirmed bought')
        self.assertEqual(r['b']['acquisition'],'unconfirmed')


class DaySequence(unittest.TestCase):
    def test_private_context_across_eight_hours_and_late_arrival(self):
        from datetime import datetime
        from video_memory import PT, day_windows
        start=datetime(2026,1,10,6,tzinfo=PT).timestamp()
        rows={h:dict(captured=start+secs,kind=kind,private=kind!='video',ids=[h])
              for h,secs,kind in [('a',0,'video'),('b',100,'screenshot'),('c',28800,'video'),
                                  ('d',90000,'video')]}
        event=dict(id='episode',media=[dict(id=h) for h in 'acd'])
        def read(corrections):
            return day_windows(rows,{'a':{'cells':['n']},'c':{'cells':['n']},'d':{}},
                               rows,[event],{},{},{},set(rows),corrections)
        result=read([])
        a,b,c=result['2026-01-10']['rows']
        self.assertEqual(a['sequence'],c['sequence'])
        self.assertEqual((b['status'],b['basis'],c['place_change']),('context','between','nearby'))
        self.assertNotEqual(c['sequence'],result['2026-01-11']['rows'][0]['sequence'])
        rows['later']=dict(captured=start+30,kind='photo',private=False)
        a,photo,b,c=read([{'stop_after':['b']}])['2026-01-10']['rows']
        self.assertNotEqual(a['part'],c['part'])
        self.assertEqual(b['part'],photo['part'])
        self.assertNotEqual(a['sequence'],c['sequence'])

    def test_visible_morning_order_without_notes(self):
        from datetime import datetime
        from video_memory import PT, day_windows
        start=datetime(2026,1,10,6,tzinfo=PT).timestamp()
        rows={s:dict(captured=start+i*800,kind='video',private=False,subject=s)
              for i,s in enumerate(['road','screen','coffee'])}
        rows['screen']['private']=True
        context={s:dict(kind='video' if s!='screen' else 'screen recording') for s in rows}
        result=day_windows(rows,{h:{} for h in rows},context,[],{},{},{},set(rows),[])
        a,b,c=result['2026-01-10']['rows']
        self.assertEqual(a['sequence'],c['sequence'])
        self.assertEqual([a['status'],b['status'],c['status']],['candidate','context','candidate'])


class PhotoMemory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = self.root/'drive'
        for folder in ('Library/Photos', 'Library/Screenshots', WORK):
            (self.store/folder).mkdir(parents=True)
        self.sources = {}
        self.pinned = 'tf,root_folder_id='+ROOT_ID+':'

    def add(self, name, data, source):
        path = self.store/'Library'/name
        path.write_bytes(data)
        self.sources[path] = source
        return hashlib.sha256(data).hexdigest()

    def run_index(self, timeline=None, reviewed=None, root=None, hints=None):
        with tempfile.TemporaryDirectory() as tmp:
            d = Drive(Path(tmp),self.store)
            d.root = root or self.pinned
            d.phone_labels = hints or {}
            local = d.rc
            def rc(command,*args):
                mapped = [str(self.store/a[len(d.root):]) if a.startswith(d.root) else a for a in args]
                if command=='lsjson' and '-R' in args:
                    self.assertIn('--drive-skip-shortcuts',args)
                    self.assertIn(d.root, ('tf:',self.pinned))
                    rows=json.loads(local(command,*mapped))
                    for row in rows:
                        row['ID']=self.sources[Path(mapped[0])/row['Path']]
                    return json.dumps(rows)
                if command=='copy':
                    self.assertIn('/visual/stills-v2',mapped[0])
                    self.assertTrue(Path(mapped[1]).is_relative_to(d.temp))
                return local(command,*mapped)
            d.rc = rc
            for path in (self.store/WORK).rglob('*.json'):
                key=str(path.relative_to(self.store))
                d.known[key]=dict(Size=path.stat().st_size,
                                  Hashes=dict(md5=hashlib.md5(path.read_bytes()).hexdigest()))
            record_memory(d,WORK,reviewed or {},{},timeline=timeline or {},candidates=[])
            outputs = list((self.store/WORK/'day-memory').glob('*.json'))
            self.assertEqual(len(outputs),1)
            return json.loads(outputs[0].read_bytes())

    def test_pinned_library_merges_phone_alias_and_reuses_receipts(self):
        h = self.add('Photos/a.heic', b'same', 'archive')
        other = self.add('Photos/b.jpg', b'other', 'second')
        screen = self.add('Screenshots/ui.jpg', b'private', 'screen')
        timeline = {h:dict(kind='photo',captured=1700000000,basis='exif',ids=['phone'])}
        result = self.run_index(timeline)
        self.assertEqual(set(result['labels']),{h,other,screen})
        self.assertEqual(result['copies'][h],['archive','phone'])
        self.assertTrue(result['labels'][screen]['private'])
        self.assertTrue(result['labels'][h]['private'])
        self.assertEqual(set(result['review']),{h,other,screen})
        self.assertEqual(self.run_index(timeline),result)

    def test_private_alias_overrides_review_and_phone_hint_can_only_restrict(self):
        h=self.add('Photos/p.jpg',b'one','photo')
        self.add('Screenshots/copy.jpg',b'one','screen')
        k=self.add('Photos/q.jpg',b'two','another')
        reviewed={x:dict(ids=[],use='inspection',private=False,kind='photo',captured=None) for x in (h,k)}
        timeline={k:dict(kind='photo',captured=None,basis='undated',ids=['phone'])}
        result=self.run_index(timeline,reviewed,hints={k:dict(private=True)})
        self.assertEqual(result['copies'][h],['photo','screen'])
        self.assertTrue(all(row['private'] for row in result['labels'].values()))

    def test_other_drive_cannot_supply_photos(self):
        self.add('Photos/no.jpg',b'not in scope','outside')
        self.assertEqual(self.run_index(root='tf,root_folder_id=other:')['labels'],{})

    def test_legacy_drive_and_conflicting_review(self):
        h=self.add('Photos/photo.jpg',b'current','original')
        wrong = 'f'*64
        with self.assertRaisesRegex(Hold,'source changed'):
            self.run_index(root='tf:',reviewed={wrong:dict(ids=['original'],kind='photo',
                           use='review',private=True,captured=None)})


if __name__=='__main__':
    unittest.main()
