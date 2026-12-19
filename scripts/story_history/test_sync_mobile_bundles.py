import copy
import unittest
from sync_mobile_bundles import publish_sheet,import_bundles,WORK
from mobile_bundles import confirm

class Drive:
    def __init__(self):
        self.data={}
        self.known={}
    def put_json(self,key,value):
        self.data[key]=copy.deepcopy(value)
        self.known[WORK+"/"+key]={}
    def read_json(self,key): return copy.deepcopy(self.data.get(key))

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

if __name__=="__main__":unittest.main()
