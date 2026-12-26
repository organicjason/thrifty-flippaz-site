"""Offline unit checks, no video/paid credentials needed."""
from entity_ocr import match, candidate, hints, enrich_telemetry, merge_context_objects
import copy
def row(n,ms,text,x=0,y=0,w=100,h=20,confidence=.98,tile='full',method=None):
    out=dict(n=n,ms=ms,raw=text,tile=tile,confidence=confidence,polygon=[[x,y],[x+w,y],[x+w,y+h],[x,y+h]])
    if method:out['method']=method
    return out

def main():
    rows=[]
    for ms in (0,500):
        rows += [row(1,ms,'Goodwill',10,20),row(1,ms,'Central Coast',0,40,120),row(1,ms,'Goodwill',10,20,tile='tile00'),row(1,ms,'Central Coast',0,40,120,tile='tile00')]
    # Two unrelated pieces in the same frame must not form a place.
    for ms in (0,500):
        rows += [row(2,ms,'Goodwill',0,0),row(2,ms,'Central Coast',500,500)]
    recovery=[row(3,500,'idas',confidence=.9472,method='expanded_text_region'),row(3,5000,'idas',confidence=.9394,method='expanded_text_region')]
    verified,leads=match(rows,recovery)
    p={(x['n'],x['canonical']) for x in verified};c={(x['n'],x['canonical']) for x in leads}
    assert (1,'Goodwill Central Coast') in p and (2,'Goodwill Central Coast') not in p
    assert (3,'Adidas') in c and (3,'Adidas') not in p
    assert not match([x for x in rows if x['n']==1 and x['ms']==0])[0]
    assert candidate(row(4,0,'central coast')) is None
    assert candidate(row(4,0,'COACH ME TO WIN')) is None
    assert candidate(row(4,0,'K')) is None
    assert not hints(verified,3,[[0,6000]])
    assert all(x['at_ms']<800 and x['observation_interval_ms']==[0,800] for x in hints(verified,1,[[0,800],[800,1000]]))
    assert not hints([dict(n=1,canonical='discard rules',match='verified_text',observations=[dict(ms=0)])],1,[[0,800]])
    sha='a'*64
    receipt=dict(verified=verified,source_sha256={'1':sha})
    technical=dict(description_interval_bounds_ms=[[0,800]],duration_ms=1000)
    assert len(enrich_telemetry(technical,receipt,1,sha)['verified_ocr_hints'])==4
    wrong_source=copy.deepcopy(receipt)
    wrong_source['verified'][0]['observations'][0]['n']=2
    for bad_sha, bad in [('b'*64,receipt),(sha,wrong_source)]:
        try:enrich_telemetry(technical,bad,1,bad_sha)
        except ValueError:pass
        else:raise AssertionError('invalid source accepted')
    assert candidate(row(1,0,'Adidas',confidence=float('nan'))) is None

    technical=enrich_telemetry(technical,receipt,1,sha)
    current=dict(subject='approach',private=True,description='Store entrance',objects=['storefront'],
                 moments=[dict(start_ms=0,end_ms=800,subject='approach',description='Approach',objects=['steps'])])
    old=copy.deepcopy(current)
    old['objects']=['storefront','metal handrails','Adidas']
    old['moments'][0]['objects']=['metal handrails','Adidas']
    old['private']=False
    result=merge_context_objects(current,technical,sha,{'source_sha256':sha,'row':old})
    assert set(result['objects'])=={'Goodwill','Goodwill Central Coast','storefront','metal handrails'}
    assert set(result['moments'][0]['objects'])=={'Goodwill','Goodwill Central Coast','steps','metal handrails'}
    assert result['private'] is True and result['subject']==current['subject']
    assert result['moments'][0]['start_ms']==0 and result['moments'][0]['end_ms']==800
    assert current['objects']==['storefront']
    wrong=copy.deepcopy(old)
    wrong['moments'][0]['end_ms']=799
    for previous in ({'source_sha256':'b'*64,'row':old},{'source_sha256':sha,'row':wrong}):
        try:merge_context_objects(current,technical,sha,previous)
        except ValueError:pass
        else:raise AssertionError('old context accepted wrong original or interval')

    print('PASS: independent samples, geometric line grouping, partial brand hold, distractors, allowlisted timestamped hint handoff')
if __name__=='__main__':main()

