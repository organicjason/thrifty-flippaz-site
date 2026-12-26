"""Synthetic contracts for the private assembly adapter; no media or provider calls."""
import copy
import hashlib
import random
import unittest

from assembly_preview import assemble, choose_slot, item_groups, policy_for
from video_labels import USES
from video_moments import matrix


def fixture():
    rows=[]; measurements={}; meta=[]
    def add(key, role, t, session, windows=None, moments=(), private=False):
        h=hashlib.sha256(key.encode()).hexdigest()
        md5=hashlib.md5(key.encode()).hexdigest()
        name=key+'.mov'; ident='source-'+key
        label=dict(kind='video',subject=role,use='private' if role=='screen' else USES[role],
                   duration=8.,captured=t,session=session,description='Fixture action',
                   private=private,moments=list(moments),ids=[ident])
        label['display_rule']='context_only' if private else 'listed_ranges_only' if windows else 'review_for_specific_story'
        if windows:label['windows']=[dict(start=a,end=b,use=u,evergreen=False) for a,b,u in windows]
        capture=dict(captured=t,sha256=h,md5=md5,basis='fixture',kind='video')
        rows.append(dict(digest=h,id=ident,local_name=name,capture=capture,label=label))
        meta.append(dict(id=ident,md5=md5))
        measurements[name]=dict(sha256=h,seconds=8.,sharp=[10.]*16)
    # All dates are actual fixture chronology; no arbitrary input ordering.
    t=1797098400
    add('walk','approach',t,'trip_a',[(0,1.5,'approach')])
    add('sign','storefront',t+10,'trip_a',[(0,2.5,'location_only')])
    add('detail','inspection',t+20,'trip_a',[(0,1.5,'search'),(3,5,'denim_patch')])
    add('rack','rack',t+30,'trip_a',[(0,1.5,'search')])
    add('other','rack',t+40,'trip_b',[(0,1.5,'search')])
    def m(lo,hi,use,units,stories=('trip_item',)):
        return dict(start_ms=lo,end_ms=hi,use=use,units=list(units),stories=list(stories))
    add('carry','carry',t+100,'carry_a',None,[m(2500,5000,'carry',['item_a'])])
    add('haul','haul',t+86400,'trunk_b',[(0,6,'processing')],
        [m(1000,4500,'paired_reveal',['item_a'])])
    add('samebrand','haul',t+86410,'trunk_b',[(0,6,'processing')],
        [m(1000,4500,'paired_reveal',['unrelated'])])
    add('screen','screen',t+20,'research_a',None,[m(1000,4000,'research_photo',['item_a'])],True)
    return rows,measurements,meta

def signature(d):
    return [(r['kind'],r['status'],[(p['source'],p['at'],p['dur'],p['source_use']) for p in r['picks']]) for r in d['results']]

class TestAssemblyPreview(unittest.TestCase):
    def test_legacy_slot_handoff_and_end_on_detail(self):
        a,b,c=fixture()
        old=assemble(a,b,c,before=True)
        self.assertTrue(all(r['status']=='HOLD_INSUFFICIENT_SELECTION' for r in old['results']))
        actual=assemble(a,b,c)
        hunt=next(r for r in actual['results'] if r['kind']=='hunt')
        self.assertEqual([p['source_use'] for p in hunt['picks']],['approach','location_only','search','denim_patch'])
        self.assertNotIn('other.mov',[p['source'] for p in hunt['picks']])
        self.assertEqual(hunt['picks'][-2]['source'],hunt['picks'][-1]['source'])
        self.assertLessEqual(hunt['picks'][-2]['at']+hunt['picks'][-2]['dur'],hunt['picks'][-1]['at'])
    def test_cross_day_and_exact_unit(self):
        a,b,c=fixture(); d=assemble(a,b,c)
        r=next(r for r in d['results'] if r['kind']=='item_continuity')
        self.assertEqual([p['source'] for p in r['picks']],['carry.mov','haul.mov'])
        self.assertTrue(r['picks'][0]['private_preview_only'])
        self.assertFalse(r['picks'][1]['private_preview_only'])
        self.assertEqual(r['picks'][0]['dur'],1.25)
        self.assertTrue(all(p['units']==['item_a'] for p in r['picks']))
    def test_unrelated_or_unverified_stays_out(self):
        a,b,c=fixture()
        carry=next(x for x in a if x['local_name']=='carry.mov')
        carry['label']['moments'][0]['units']=['different']
        self.assertFalse(any(r['kind']=='item_continuity' for r in assemble(a,b,c)['results']))
        carry['label']['moments'][0]['units']=['item_a']
        b['carry.mov']['sha256']='0'*64
        self.assertFalse(any(r['kind']=='item_continuity' for r in assemble(a,b,c)['results']))
    def test_missing_optional_and_shuffled_order(self):
        a,b,c=fixture()
        expected=signature(assemble(a,b,c))
        random.Random(1).shuffle(a);random.Random(2).shuffle(c)
        self.assertEqual(signature(assemble(a,b,c)),expected)
        a=[x for x in a if x['local_name']!='sign.mov']
        hunt=next(r for r in assemble(a,b,c)['results'] if r['kind']=='hunt')
        self.assertEqual(hunt['status'],'READY_PRIVATE_PREVIEW')
        self.assertNotIn('location_only',[p['source_use'] for p in hunt['picks']])
    def test_unnamed_native_hunt_window_groups_only_same_area(self):
        a,b,c=fixture()
        a=[r for r in a if r['local_name'] in ('walk.mov','sign.mov','detail.mov','rack.mov')]
        for r in a:
            r['label'].pop('session')
            r['capture']['cells']=['shared-area']
        hunt=next(r for r in assemble(a,b,c)['results'] if r['kind']=='hunt')
        self.assertEqual(hunt['status'],'READY_PRIVATE_PREVIEW')
        self.assertEqual(len(hunt['plan']['sources_seen']),4)
        for i,r in enumerate(a):r['capture']['cells']=[str(i)]
        self.assertFalse(any(r['kind']=='hunt' for r in assemble(a,b,c)['results']))
        for r in a:r['capture'].pop('cells')
        self.assertFalse(any(r['kind']=='hunt' for r in assemble(a,b,c)['results']))
    def test_review_policy_not_broadened(self):
        a,b,c=fixture()
        row=next(x['label'] for x in a if x['local_name']=='carry.mov')
        self.assertEqual(policy_for(row),(None,False))
        row=copy.deepcopy(row);row['private']=True
        self.assertEqual(policy_for(row,[dict(start_ms=1,end_ms=2,use='carry')]),(None,False))

if __name__=='__main__':unittest.main()
