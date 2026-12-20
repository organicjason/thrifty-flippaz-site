import unittest
from datetime import datetime
from zoneinfo import ZoneInfo
import mobile_bundles as m

PT=ZoneInfo("America/Los_Angeles")
DAY="2026-12-15"
T=datetime(2026,12,15,8,tzinfo=PT).timestamp()
A,B,C,D,E=(x*64 for x in "abcde")
I,J,K,L,M,N=(x*24 for x in "ijklmn")

def record(h,t,kind,order=None,basis="exif"):
    return dict(sha256=h,captured=t,kind=kind,basis=basis,camera_order=order)

class TestBundles(unittest.TestCase):
    def setUp(self):
        self.timeline=dict(files={K:record(C,T+10,"video"),I:record(A,T,"photo"),
            J:record(B,T+5,"screenshot"),L:record(A,T,"photo"),
            M:record(D,None,"video"),N:record(E,T+1,"photo",basis="upload_time")})
        self.memory=dict(labels={})
        self.ids={I,J,K,L,M,N}
        self.sheet=m.make_sheet(self.timeline,self.memory,DAY,self.ids)

    def test_camera_capture_order_including_screens(self):
        self.assertEqual([r["sha"] for r in self.sheet["rows"]],[A,B,C])
        self.assertEqual([r["kind"] for r in self.sheet["rows"]],["photo","screenshot","video"])
        self.assertEqual(self.sheet["undated"],2)

    def test_tie_break_camera_sequence_and_uncertainty(self):
        self.timeline["files"][J].update(captured=T,camera_order=1)
        self.timeline["files"][I]["camera_order"]=2
        sheet=m.make_sheet(self.timeline,self.memory,DAY,self.ids)
        self.assertEqual([r["sha"] for r in sheet["rows"]],[B,A,C])
        self.assertFalse(sheet["rows"][0]["order_uncertain"])
        self.timeline["files"][I]["camera_order"]=None
        sheet=m.make_sheet(self.timeline,self.memory,DAY,self.ids)
        self.assertTrue(sheet["rows"][0]["order_uncertain"])

    def test_no_arbitrary_group_count_and_tap_order_does_not_rearrange(self):
        r=m.confirm(self.sheet,[C,A,B],"Owner context")
        self.assertEqual(r,m.confirm(self.sheet,[B,C,A],"Owner context"))
        self.assertEqual(r["selected"],[A,B,C])
        self.assertEqual(m.confirm(self.sheet,[A],"Another story")["selected"],[A])
        self.assertEqual(m.event_batch(self.sheet,r,self.ids)["pattern"]["sequence"],
                         ["photo","screenshot","video"])

    def test_live_source_validation_and_selection_change(self):
        r=m.confirm(self.sheet,[A,C],"Owner context")
        with self.assertRaisesRegex(ValueError,"no longer"):
            m.event_batch(self.sheet,r,self.ids-{K})
        with self.assertRaisesRegex(ValueError,"changed"):
            m.event_batch(self.sheet,dict(r,note="Changed"),self.ids)
        for selection in ([A,A],[E],[]):
            with self.assertRaises(ValueError):
                m.confirm(self.sheet,selection,"Note")

    def test_event_is_context_not_clearance_or_purchase(self):
        r=m.confirm(self.sheet,[C,A,B],"Owner context")
        event=m.event_batch(self.sheet,r,self.ids)["events"][0]
        self.assertEqual([a["id"] for a in event["media"]],[I,J,K])
        self.assertTrue(all(a["role"]=="context" for a in event["media"]))
        self.assertNotIn("route",event)
        self.assertNotIn("units",event)
        history={"events":{event["id"]:event},"assets":{i:dict(name="clip.MOV",sha256=h,
                    cleared=True,private=(i==J)) for i,h in ((I,A),(J,B),(K,C))}}
        request,why=m.prepare_request(history,event)
        self.assertIsNone(why)
        self.assertIn("Owner context",request)
        self.assertNotIn(J,request)
        with self.assertRaises(ValueError):
            m.prepare_request({"events":{}},event)

    def test_normal_request_consumption_is_ordered_and_idempotent(self):
        r=m.confirm(self.sheet,[C,A,B],"Sale to hunt")
        event=m.event_batch(self.sheet,r,self.ids)["events"][0]
        h={"events":{event["id"]:event},"assets":{i:dict(name="clip.MOV",sha256=d,cleared=True,private=(i==J),edits=[dict(plan="old-generic")]) for i,d in ((I,A),(J,B),(K,C))}}
        body,held=m.next_request(h,set())
        self.assertEqual(held,0)
        self.assertIn("bundle: "+r["id"],body)
        self.assertIn("Sale to hunt",body)
        self.assertEqual([line for line in body.splitlines() if line in {I,J,K}],[I,K])
        name="studio-"+event["id"]
        receipt={f"previews/{name}.mp4",f"previews/{name}.plan.json",f"review/{name}.json"}
        self.assertEqual(m.next_request(h,receipt),(None,0))
        attempt=m.attempt_path(event["id"])
        self.assertEqual(m.next_request(h,{attempt}),(None,1))
        self.assertEqual(m.next_request(h,receipt|{attempt}),(None,0))
        self.assertEqual(m.next_request(h,{f"previews/{name}.mp4"}),(None,1))
        h["assets"][K]["cleared"]=False
        self.assertEqual(m.next_request(h,set()),(None,1))
        h["assets"][K]["cleared"]=True
        h["assets"][K]["sha256"]=D
        self.assertEqual(m.next_request(h,set()),(None,1))

    def test_project_real_report_uses_only_selected_bound_moments(self):
        mem=dict(labels={A:dict(private=False,description="walking with an item",objects=["knife"]), B:dict(private=True,description="screen")},moment_index=dict(by={"source":{A:["one","two","bad"]}},moments={"one":dict(source=A,start_ms=0,end_ms=1200,use="travel",scope="review",evidence="vision"),"two":dict(source=A,start_ms=1200,end_ms=2000,use="speech_cue",scope="context_only"),"bad":dict(source=B,start_ms=0,end_ms=100,use="search",scope="review")}))
        report=m.project_report(mem,[A])
        self.assertEqual(set(report),{A})
        self.assertEqual(report[A]["moments"],[dict(start_ms=0,end_ms=1200,use="travel",scope="review",evidence="vision")])
        with self.assertRaises(ValueError): m.project_report(mem,[B])
        with self.assertRaises(ValueError): m.project_report(mem,[C])

    def test_owner_review_is_source_bound_preview_only(self):
        review=dict(reviewed=True,scope='owner-private-preview',description='actual conversation',use='buyer_message',windows=[dict(start=6,end=10,use='buyer_message',evergreen=False)])
        mem=dict(labels={A:dict(private=True)})
        report=m.project_report(mem,[A],{A:review})
        self.assertEqual(report[A]['owner_review'],review)
        self.assertTrue(mem['labels'][A]['private'])
        with self.assertRaises(ValueError): m.project_report(mem,[B],{A:review})
        with self.assertRaises(ValueError): m.checked_review(dict(review,scope='public'))
        with self.assertRaises(ValueError): m.checked_review(dict(review,windows=[dict(start=5,end=1,use='buyer_message',evergreen=False)]))

    def test_library_capture_and_unavailable_original(self):
        self.memory["labels"][D]=dict(ids=[M],kind="video",captured=T-10,time_basis="exif")
        sheet=m.make_sheet(self.timeline,self.memory,DAY,self.ids-{K})
        self.assertEqual([r["sha"] for r in sheet["rows"]],[D,A,B])

    def test_targeted_decisions_and_global_exclusions(self):
        import sys
        from pathlib import Path
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'studio'))
        from workspace import selected_decision_paths
        md5='a'*32
        expected={'pending/'+md5+'.json','labels/v3/'+A+'.json','labels/v4/'+A+'.json',
                  'labels/attempt-v4/'+A+'.json','editorial-notes-20261215-01.json'}
        unrelated={'pending/'+f'{i:032x}'+'.json' for i in range(1000)} | {'labels/v3/'+B+'.json'}
        self.assertEqual(selected_decision_paths(expected|unrelated,{A:md5}),expected)
        self.assertEqual(selected_decision_paths(expected|unrelated,None),expected|unrelated)

    def test_parallel_staging_keeps_order_and_distinct_names(self):
        import sys, tempfile, hashlib
        from pathlib import Path
        from unittest.mock import patch
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'studio'))
        import workspace
        def fetch(ident,folder):
            path=folder/'source.MOV'
            path.write_bytes(ident.encode())
            return path
        with tempfile.TemporaryDirectory() as tmp, patch.object(workspace,'fetch',fetch):
            media=Path(tmp)/'media'
            result=workspace.stage([I,J,K],media,transfers=3)
            self.assertEqual([r['id'] for r in result.values()],[I,J,K])
            self.assertEqual(len(set(result)),3)
            self.assertEqual([r['sha256'] for r in result.values()],[hashlib.sha256(i.encode()).hexdigest() for i in (I,J,K)])
