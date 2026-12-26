"""Offline contract tests for optional context selection of legal Studio footage slots."""
import unittest
from edit_compiler import select_context_slot
from direct import owner_slot_catalog


def fixture():
    def moment(lo, hi, role, objects):
        return dict(start=lo, end=hi, start_ms=round(lo*1000),
                    end_ms=round(hi*1000), subject=role, objects=objects)
    source='fixture.mov'
    moments=[moment(0,2,'road',[]),moment(2,4,'approach',['Example Store']),
             moment(4,6,'entry',['Example Store'])]
    slots={str(i):dict(src=source,at=at,dur=2,allowed_pieces=['footage'])
           for i,at in enumerate([0,2,4])}
    row=dict(src='s01',moments=moments,objects=['Example Store'],
             slots=[dict(id=k) for k in slots],
             technical_analysis={'verified_ocr_hints':[
                 dict(canonical='Example Store',at_ms=3000,
                      observation_interval_ms=[2000,4000],match='verified_text'),
                 dict(canonical='Example Store',at_ms=5000,
                      observation_interval_ms=[4000,6000],match='candidate')]})
    return slots,[row],{source:[10]*12}


class ContextSelection(unittest.TestCase):
    def test_named_evidence_exact_cut_and_role(self):
        s,v,q=fixture()
        p=select_context_slot(s,v,q,subject='approach',duration=2,verified_text='example store')
        self.assertEqual((p['slot'],p['evidence_ms']),('1',[3000]))
        self.assertIsNone(select_context_slot(s,v,q,subject='entry',duration=2,verified_text='Example Store'))
        self.assertIsNone(select_context_slot(s,v,q,subject='road',duration=2,verified_text='Example Store'))
        self.assertIsNone(select_context_slot(s,v,q,subject='approach',duration=2,verified_text='Other Store'))

    def test_source_wide_is_not_timed_evidence_and_explicit_fallback(self):
        s,v,q=fixture()
        v[0]['technical_analysis']={}
        self.assertIsNone(select_context_slot(s,v,q,subject='approach',duration=2,verified_text='Example Store'))
        p=select_context_slot(s,v,q,subject='approach',duration=2,verified_text='Example Store',allow_generic=True)
        self.assertTrue(p['fallback'])
        self.assertFalse(p['evidence_ms'])

    def test_mismatch_and_exclusive_end_rejected(self):
        s,v,q=fixture()
        h=v[0]['technical_analysis']['verified_ocr_hints'][0]
        for ms,bounds in [(4000,[2000,4000]),(3000,[0,4000])]:
            h.update(at_ms=ms,observation_interval_ms=bounds)
            self.assertIsNone(select_context_slot(s,v,q,subject='approach',duration=2,verified_text='Example Store'))

    def test_prior_generic_disagreement_and_duplicates(self):
        s,v,q=fixture()
        v[0]['prior_context_moments']=[dict(start_ms=2000,end_ms=4000,subject='road')]
        self.assertIsNone(select_context_slot(s,v,q,subject='approach',duration=2))
        del v[0]['prior_context_moments']
        v[0]['moments'].append(v[0]['moments'][1])
        self.assertEqual(select_context_slot(s,v,q,subject='approach',duration=2)['action_coverage'],1)
        self.assertIsNone(select_context_slot(s,v,q,subject='approach',duration=2,used_sources=['fixture.mov']))

    def test_existing_catalog_preserves_requested_onset_and_review(self):
        source=dict(src='fixture.mov',kind='video',seconds=5.,has_audio=False,
             policy=dict(subject='coffee',use='morning',item_specific=False,
                         windows=[dict(start=0,end=5,use='morning',evergreen=False)],
                         sensitive_seconds=[]),
             moments=[dict(start_ms=0,end_ms=2000,subject='coffee'),
                      dict(start_ms=2000,end_ms=5000,subject='road')])
        q={'fixture.mov':[1,1,10,10,100,100,100,100,100,100]}
        s,_,v=owner_slot_catalog([source],q,preserve_onsets=('coffee',))
        p=select_context_slot(s,v,q,subject='coffee',duration=1.25,anchor='onset')
        self.assertEqual(p['at'],0.)
        self.assertTrue(p['owner_review'])
        self.assertIn('footage',s[p['slot']]['allowed_pieces'])


if __name__=='__main__':
    unittest.main()
