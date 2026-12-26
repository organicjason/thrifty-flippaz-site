"""Offline regressions for the existing moment index and label handoff."""
import unittest

from video_api import Hold
from video_labels import classify_shot, unknown
from video_moments import matrix, identification_leads


class Identification(unittest.TestCase):
    def test_exact_names_survive_validation(self):
        result=classify_shot(dict(subject='object',use='inspection',private=False,
            description='An item on a shelf',confidence='high',
            objects=['ACME Model 200','  BrandX  ','1980s clock','acme model 200','<invalid>','clock']))
        self.assertEqual(result['objects'],['acme model 200','brandx','1980s clock','clock'])

    def test_vision_validation_keeps_specific_terms(self):
        from video_rules import checked_label
        packet=dict(subject='object',sensitive=[],confidence='high',description='Device on shelf.',
                    objects=['ACME Model 200','USB turntable'],windows=[])
        result=checked_label(packet,5.2)
        self.assertEqual(result['objects'],['acme model 200','usb turntable'])
        self.assertEqual(result['use'],'inspection')
        self.assertNotIn('windows',result)

    def test_old_description_is_a_lead_not_a_cut(self):
        rows={'a':dict(subject='object',use='inspection',kind='video',duration=5,
                      private=False,description='ACME Model 200 on shelf. Purchase unconfirmed.')}
        result=matrix(rows,[],{})
        [hit]=identification_leads(result,'Acme MODEL-200')
        self.assertEqual((hit['source'],hit['match'],hit['start_ms'],hit['end_ms'],hit['scope']),
                         ('a','description',None,None,'context_only'))
        self.assertEqual(result['retention']['a']['unclassified_ms'],[[0,5000]])
        self.assertEqual(identification_leads(result,'Model 20'),[])
        self.assertEqual(identification_leads(result,' '),[])

    def test_source_wide_objects_do_not_leak_into_intervals(self):
        rows={'a':dict(subject='haul',use='processing',kind='video',duration=8,
                      private=False,description='Several different items',objects=['Blue Bag','box'],
                      moments=[dict(use='sorting',start_ms=0,end_ms=2000,basis='Bag only.'),
                               dict(use='box_detail',start_ms=2500,end_ms=4500,objects=['box'])])}
        idx=matrix(rows,[],{})
        nodes=idx['moments']
        [bag]=[nodes[k] for k in idx['by']['object']['blue bag']]
        self.assertEqual((bag['use'],bag['end_ms'],bag['scope']),('source_context',None,'context_only'))
        self.assertEqual({nodes[k]['use'] for k in idx['by']['object']['box']},
                         {'source_context','box_detail'})
        self.assertEqual(len(idx['by']['use']['sorting']),1)
        self.assertEqual(idx['retention']['a']['unclassified_ms'],[[2000,2500],[4500,8000]])

    def test_moment_evidence_can_find_mention_but_not_assert_identity(self):
        row=dict(subject='carry',use='transition',kind='video',duration=5,private=True,
                 description='Folded clothes.',moments=[dict(use='spoken_purchase',start_ms=1000,end_ms=2000,
                     basis='Speaker mentions BrandX. Logos obscured.')])
        idx=matrix({'a':row},[],{})
        [hit]=identification_leads(idx,'brandx')
        self.assertEqual((hit['match'],hit['start_ms'],hit['end_ms'],hit['scope']),
                         ('moment_evidence',1000,2000,'context_only'))
        self.assertNotIn('brandx',idx['by'].get('object',{}))

    def test_ambiguous_walk_and_unclassified_never_gain_a_location(self):
        rows={'a':dict(subject='approach',use='arrival',kind='video',duration=3,private=False,
                      description='Walking toward a building.',
                      windows=[dict(use='approach',start=0,end=2,evergreen=True)]),
              'b':dict(subject='storefront',use='arrival',kind='video',duration=3,private=False,
                       description='Store sign.',place='store',windows=[dict(use='location_only',start=0,end=2)]),
              'c':dict(unknown(),kind='video',duration=2)}
        idx=matrix(rows,[],{})
        self.assertEqual({idx['moments'][k]['source'] for k in idx['by']['place']['store']},{'b'})
        self.assertEqual(idx['retention']['c']['unclassified_ms'],[[0,2000]])
        self.assertEqual(identification_leads(idx,'needs review'),[])
        self.assertTrue(all(r['retain_original'] for r in idx['retention'].values()))

    def test_range_validator_still_rejects_outside_source(self):
        row=dict(subject='haul',use='processing',kind='video',duration=2,private=False,
                 objects=['box'],moments=[dict(use='box_detail',start_ms=0,end_ms=3000)])
        with self.assertRaises(Hold):
            matrix({'a':row},[],{})


if __name__=='__main__':
    unittest.main()
