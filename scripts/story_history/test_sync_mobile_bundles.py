import copy
import unittest
import os
import tempfile
import sys
from pathlib import Path
from unittest.mock import patch
import sync_mobile_bundles as sync
from sync_mobile_bundles import publish_sheet,import_bundles,WORK
from mobile_bundles import confirm, attempt_path, event_batch

class Drive:
    def __init__(self):
        self.data={}
        self.known={}
        self.entries=[]
    def put_json(self,key,value):
        self.data[key]=copy.deepcopy(value)
        self.known[WORK+"/"+key]={}
    def read_json(self,key): return copy.deepcopy(self.data.get(key))
    def inventory(self): pass

class Sync(unittest.TestCase):
    def test_verified_sheet_and_idempotent_owner_events(self):
        d=Drive()
        cache={}
        read=lambda k:copy.deepcopy(cache.get(k))
        def write(k,v):cache[k]=copy.deepcopy(v)
        ids=["A"*25,"B"*25]
        shas=["a"*64,"b"*64]
        sources={i:{"Hashes":{"md5":"c"*32}} for i in ids}
        sheet={"version":1,"date":"2026-12-15","rows":[
            dict(id=i,sha=h,captured=100+n,kind="video",number=n+1) for n,(i,h) in enumerate(zip(ids,shas))
        ],"undated":0}
        self.assertEqual(publish_sheet(d,sheet,sources,read,write,lambda *_:"d"*64),2)
        self.assertEqual(read("studio:sheet:latest:"+sheet["date"])["revision"],sheet["revision"])
        receipt=confirm(sheet,shas[::-1],"A story")
        key="studio:bundle:"+receipt["id"]
        write(key,receipt)
        # Expired KV manifest: private Drive copy still supports the exact receipt.
        cache.pop("studio:sheet:"+sheet["revision"])
        self.assertEqual(import_bundles(d,sources,[key],read),(1,0))
        self.assertEqual(import_bundles(d,sources,[key],read),(0,0))
        batch=d.read_json("story-events-bundle-"+receipt["id"]+".json")
        self.assertEqual([m["id"] for m in batch["events"][0]["media"]],ids)
        changed=confirm(sheet,shas,"Another story")
        key2="studio:bundle:"+changed["id"];write(key2,changed)
        sources[ids[1]]["Hashes"]["md5"]="e"*32
        self.assertEqual(import_bundles(d,sources,[key2],read),(0,1))

    def test_attempt_receipt_immutable_and_fail_closed(self):
        d=Drive()
        event="bundle-"+"a"*64
        key=attempt_path(event)
        with patch.dict(os.environ,{"GITHUB_RUN_ID":"123","GITHUB_RUN_ATTEMPT":"1"}):
            sync.consume_attempt(d,event)
            self.assertEqual(d.read_json(key)["terminal_if_no_delivery"],"FAILED")
            with self.assertRaisesRegex(ValueError,"already consumed"):
                sync.consume_attempt(d,event)
        self.assertIsNone(sync.review_path_set({key},event))
        artifacts={f"previews/studio-{event}.mp4",f"previews/studio-{event}.plan.json",f"review/studio-{event}.json"}
        self.assertIsNone(sync.review_path_set(artifacts|{key},event))
        self.assertEqual(sync.review_path_set(artifacts|{key},event,event[7:]),set())
        with patch.dict(os.environ,{"GITHUB_RUN_ID":"124","GITHUB_RUN_ATTEMPT":"2"}):
            with self.assertRaisesRegex(ValueError,"first workflow"):
                sync.consume_attempt(d,"bundle-"+"b"*64)
        self.assertEqual(len(d.data),1)

    def test_normal_entry_source_failure_does_not_reselect(self):
        d=Drive()
        ident="A"*25
        sha="a"*64
        sheet={"version":1,"date":"2026-12-19","rows":[dict(id=ident,sha=sha,captured=100,kind="video",number=1)],"undated":0}
        # Confirm via the same sheet publisher so its revision is canonical.
        cache={}
        sync.publish_sheet(d,sheet,{ident:{"Hashes":{"md5":"c"*32}}},cache.get,lambda k,v:cache.update({k:v}),lambda *_:"d"*64)
        owner=confirm(sheet,[sha],"Owner-confirmed test")
        event=event_batch(sheet,owner,{ident})
        d.put_json("story-events-bundle-"+owner["id"]+".json",event)
        key=attempt_path(event["events"][0]["id"])
        with tempfile.TemporaryDirectory() as td, patch.object(sync,"source_map",return_value={}), patch.dict(os.environ,{"GITHUB_RUN_ID":"123","GITHUB_RUN_ATTEMPT":"1"}):
            dest=Path(td)/"request.txt"
            with self.assertRaisesRegex(SystemExit,"FAILED studio"):
                sync.prepare_next(d,dest)
            self.assertFalse(dest.exists())
            self.assertEqual(d.read_json(key)["run_id"],"123")
            with patch.dict(os.environ,{"GITHUB_RUN_ID":"124"}):
                sync.prepare_next(d,dest)
            self.assertFalse(dest.exists())
            self.assertFalse(dest.with_suffix(".context.json").exists())
            self.assertEqual(d.read_json(key)["run_id"],"123")

    def test_normal_entry_valid_bundle_claims_before_request(self):
        d=Drive()
        ids=["A"*25,"B"*25]
        shas=["a"*64,"b"*64]
        md5="c"*32
        sheet={"version":1,"date":"2026-12-19","rows":[dict(id=ident,sha=sha,captured=100+n,kind="video",number=n+1) for n,(ident,sha) in enumerate(zip(ids,shas))],"undated":0}
        cache={}
        sources={ident:{"Hashes":{"md5":md5},"Path":f"clip{n}.MOV"} for n,ident in enumerate(ids)}
        sync.publish_sheet(d,sheet,sources,cache.get,lambda k,v:cache.update({k:v}),lambda *_:"d"*64)
        owner=confirm(sheet,shas,"Owner-confirmed test")
        event=event_batch(sheet,owner,set(ids))
        d.put_json("story-events-bundle-"+owner["id"]+".json",event)
        d.put_json("capture-timeline.json",{"files":{ident:{"sha256":sha,"md5":md5} for ident,sha in zip(ids,shas)}})
        d.rc=lambda *args: self.fail("unexpected Drive call")
        key=attempt_path(event["events"][0]["id"])
        sys.path.insert(0,str(sync.ROOT/"scripts/studio"))
        import workspace
        def evidence(**kwargs):
            self.assertEqual(d.read_json(key)["run_id"],"123")
            return {ident:("vault",md5,sha) for ident,sha in zip(ids,shas)},{sha:{"private":False,"kind":"video"} for sha in shas},set()
        with tempfile.TemporaryDirectory() as td, patch.object(sync,"source_map",return_value=sources), patch.object(sync,"project_report",return_value={sha:{} for sha in shas}), patch.object(workspace,"intake_ids",side_effect=evidence), patch.dict(os.environ,{"GITHUB_RUN_ID":"123","GITHUB_RUN_ATTEMPT":"1"}):
            dest=Path(td)/"request.txt"
            sync.prepare_next(d,dest)
            self.assertIn("bundle: "+owner["id"],dest.read_text())
            self.assertTrue(dest.with_suffix(".context.json").is_file())
            # Simulate a later failure BEFORE any MP4, plan or review receipt exists.
            with patch.dict(os.environ,{"GITHUB_RUN_ID":"124"}):
                second=Path(td)/"second.txt"
                sync.prepare_next(d,second)
            self.assertFalse(second.exists())
            self.assertEqual(d.read_json(key)["run_id"],"123")

if __name__=="__main__":unittest.main()
