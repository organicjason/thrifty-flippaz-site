"""Refresh the owner-only camera roll cache and import confirmed bundle events.

Runs in the existing private cache lane, using the same Drive and KV credentials.
The source is the pinned TF Intake plus indexed library originals. No publishing,
no new model calls, no moving files. A cache miss only generates a small JPEG.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts"))
from mobile_bundles import make_sheet,event_batch,next_request,project_report,checked_review,PT,SHA
WORK='02_INDEXED_VAULT/_pipeline'


def kv(key,value=None):
    from publisher_films import kv as cache
    return cache(key,value)

MEDIA=(".mov",".mp4",".m4v",".jpg",".jpeg",".png",".heic",".heif",".webp")
MD5=re.compile(r"^[a-f0-9]{32}$")


def read_kv(key):
    value=kv(key)
    return json.loads(value) if value else None


def write_kv(key,value):
    kv(key,json.dumps(value,ensure_ascii=False,separators=(",",":")).encode())


def pending_keys():
    """Only the bundle prefix, using the existing private Cloudflare credential."""
    base=f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CF_ACCOUNT_ID']}/storage/kv/namespaces/{os.environ['KV_ID']}/keys"
    cursor=None
    while True:
        query=dict(prefix="studio:bundle:",limit=1000)
        if cursor: query["cursor"]=cursor
        req=Request(base+"?"+urlencode(query),headers={"Authorization":"Bearer "+os.environ["CF_TOKEN"].strip()})
        with urlopen(req,timeout=60) as response:
            page=json.load(response)
        if not page.get("success"): raise ValueError("Private bundle listing unavailable")
        for entry in page["result"]:
            key=entry["name"]
            if key.startswith("studio:bundle:") and SHA.fullmatch(key[len("studio:bundle:"):]):
                yield key
        cursor=page.get("result_info",{}).get("cursor")
        if not cursor: break


def source_map(d):
    """Approved read-only phone drop and vault originals; no Ready to Post."""
    sources={}
    for row in d.entries:
        name=row.get("Path","")
        if (Path(name).name==name and name.lower().endswith(MEDIA)
                and not name.lower().startswith("studio-") and row.get("ID")
                and MD5.fullmatch(row.get("Hashes",{}).get("md5",""))):
            sources[row["ID"]]=dict(row,remote=d.source+name)
    for path,row in d.library.items():
        if path.endswith("/source.MOV") and row.get("ID") and MD5.fullmatch(row.get("Hashes",{}).get("md5","")):
            sources.setdefault(row["ID"],dict(row,remote=d.remote(path)))
    return sources


def checksum(path,algorithm):
    with path.open("rb") as f:
        return hashlib.file_digest(f,algorithm).hexdigest()


def thumb(d,row,source,read=read_kv,write=write_kv,raw_get=kv):
    """A source digest and current MD5 are required before any thumbnail is visible."""
    md5=source["Hashes"]["md5"]
    idx="studio:thumb:index:"+row["sha"]
    saved=read(idx)
    if saved and saved.get("md5")==md5 and SHA.fullmatch(saved.get("thumb_sha","")):
        cached=raw_get("studio:thumb:"+saved["thumb_sha"])
        if cached and hashlib.sha256(cached).hexdigest()==saved["thumb_sha"]:
            # Refresh only verified cached bytes so the manifest cannot outlive the JPEG.
            raw_get("studio:thumb:"+saved["thumb_sha"],cached)
            write(idx,saved)
            return saved["thumb_sha"]
    ext=Path(source["Path"]).suffix.lower()
    with tempfile.TemporaryDirectory(dir=d.temp) as tmp:
        original=Path(tmp)/("original"+ext)
        jpeg=Path(tmp)/"thumb.jpg"
        d.rc("copyto",source["remote"],str(original),"--drive-skip-shortcuts")
        if checksum(original,"md5")!=md5 or checksum(original,"sha256")!=row["sha"]:
            raise ValueError("Capture changed since index")
        args=["ffmpeg","-v","error","-y","-i",str(original),"-vf","scale=320:-2","-frames:v","1","-an","-q:v","5",str(jpeg)]
        # A clear representative frame. Try shortly into the video; short clips fall back to first frame.
        if row["kind"]=="video":
            try: subprocess.run(args[:4]+["-ss","0.5"]+args[4:],check=True,capture_output=True,timeout=60)
            except subprocess.SubprocessError: pass
        if not jpeg.is_file() or not jpeg.stat().st_size:
            subprocess.run(args,check=True,capture_output=True,timeout=60)
        payload=jpeg.read_bytes()
        if not payload or len(payload)>256_000: raise ValueError("Unexpected thumbnail size")
        sha=hashlib.sha256(payload).hexdigest()
        raw_get("studio:thumb:"+sha,payload)
        write(idx,dict(md5=md5,thumb_sha=sha))
        return sha


def publish_sheet(d,sheet,sources,read=read_kv,write=write_kv,thumbnail=thumb):
    """Write image assets and immutable manifest first, then current day pointer."""
    verified=[]
    for row in sheet["rows"]:
        src=sources[row["id"]]
        try:
            row["thumb_sha"]=thumbnail(d,row,src)
            row["md5"]=src["Hashes"]["md5"]
            verified.append(row)
        except (ValueError,subprocess.SubprocessError,KeyError):
            # Don't silently relabel a changed file; show a tile without a preview.
            row["thumb_sha"]=None
    # Bind current MD5 and thumbnails to the revision; a changed alias cannot
    # reuse a previous owner confirmation.
    from mobile_bundles import digest
    sheet["revision"]=digest({k:v for k,v in sheet.items() if k!="revision"})
    key="studio:sheet:"+sheet["revision"]
    d.put_json("bundle-sheets/"+sheet["revision"]+".json",sheet)
    if d.read_json("bundle-sheets/"+sheet["revision"]+".json")!=sheet:
        raise ValueError("Private camera-roll manifest readback mismatch")
    write(key,sheet)
    if read(key)!=sheet:
        raise ValueError("Private camera-roll cache readback mismatch")
    write("studio:sheet:latest:"+sheet["date"],dict(revision=sheet["revision"]))
    return len(verified)


def import_bundles(d,sources,keys,read=read_kv):
    """Append only verified owner events to the existing private story history.
    A changed/missing source holds the entire bundle, not a partial story.
    """
    imported=held=0
    for key in keys:
        receipt=read(key)
        if not receipt or not SHA.fullmatch(receipt.get("id","")) or key!="studio:bundle:"+receipt["id"]:
            held+=1; continue
        dest="story-events-bundle-"+receipt["id"]+".json"
        if WORK+"/"+dest in d.known:
            prior=d.read_json(dest)
            if prior and prior.get("bundle")==receipt: continue
            held+=1; continue
        sheet=read("studio:sheet:"+receipt.get("revision","")) if SHA.fullmatch(receipt.get("revision","")) else None
        if not sheet and SHA.fullmatch(receipt.get("revision","")):
            sheet=d.read_json("bundle-sheets/"+receipt["revision"]+".json")
        if not sheet:
            held+=1; continue
        live={r["id"] for r in sheet["rows"] if r["id"] in sources and r.get("md5")
              and sources[r["id"]]["Hashes"]["md5"]==r["md5"]}
        try:
            batch=event_batch(sheet,receipt,live)
            d.put_json(dest,batch)
            if d.read_json(dest)!=batch: raise ValueError("Story event readback failed")
            imported+=1
        except (ValueError,KeyError):
            held+=1
    return imported,held


def sync(d,days):
    d.inventory()
    timeline=d.read_json("capture-timeline.json")
    if not timeline: raise ValueError("No capture timeline yet")
    prefix=WORK+"/day-memory/"
    keys=[k for k in d.known if k.startswith(prefix) and re.fullmatch(re.escape(prefix)+r"[a-f0-9]{64}\.json",k)]
    memory=d.record(max(keys,key=lambda k:d.known[k]["ModTime"])) if keys else {"labels":{}}
    sources=source_map(d)
    imported,held=import_bundles(d,sources,pending_keys())
    for day in days:
        sheet=make_sheet(timeline,memory,day,set(sources),{i:r["Path"] for i,r in sources.items()})
        images=publish_sheet(d,sheet,sources)
        print(f"Private camera roll {day}: {len(sheet['rows'])} indexed captures, {images} verified thumbnails.")
    print(f"Confirmed owner bundles imported: {imported}; held: {held}. No publishing or model calls.")


def prepare_next(d,out):
    """Normal Studio entry: consume the same durable owner events imported by sync."""
    from history import drive_scan,catalog
    # The existing scanner expects the vault entries in known. The pinned business
    # scanner exposes those separately, so join only these verified originals/indexes.
    class HistoryView:
        def __getattr__(self,key): return getattr(d,key)
        def inventory(self):
            d.inventory()
            self.known={**d.known,**d.library}
    view=HistoryView()
    scan=drive_scan(view)
    assets,_=catalog(scan)
    events={e["id"]:e for e in scan["events"]}
    history=dict(assets=assets,events=events,units={})
    paths={p[len(WORK)+1:] for p in view.known if p.startswith(WORK+"/")}
    # Keep held inputs and private screen footage out of every ordinary request.
    # Only an owner-confirmed bundle, with exact source bytes and a scoped
    # reviewed display window, may supply them to this private preview.
    timeline=d.read_json("capture-timeline.json") or {}
    live=source_map(d)
    excluded=set()
    for path in view.known:
        if re.fullmatch(re.escape(WORK)+r'/editorial-notes-[0-9]{8}-[0-9]{2}\.json',path):
            record=d.read_json(path[len(WORK)+1:]) or {}
            excluded.update(h for h,n in record.get('notes',{}).items() if n.get('purpose')=='exclude_test')
            excluded.update(record.get('boundaries',{}).get('exclude',[]))
    held=0
    for event in sorted(events.values(),key=lambda e:(e["date"],e["id"])):
        if event.get("arc")!="owner-bundle": continue
        refs=event.get("media",[])
        reviewed=event.get("source_reviews",{})
        candidate=dict(assets={**assets},events={event["id"]:event},units={})
        valid=True
        for ref in refs:
            ident=ref["id"]
            sha=ref.get("sha256")
            row=timeline.get("files",{}).get(ident,{})
            source=live.get(ident,{})
            if not sha or sha in excluded or row.get("sha256")!=sha or row.get("md5")!=source.get("Hashes",{}).get("md5"):
                valid=False; break
            if sha in reviewed:
                try: checked_review(reviewed[sha])
                except ValueError: valid=False; break
                # Local to this one request, never persisted as catalog clearance.
                candidate["assets"][ident]=dict(name=source["Path"],sha256=sha,cleared=True,private=False)
        if not valid:
            held+=1; continue
        request,n=next_request(candidate,paths)
        held+=n
        if not request: continue
        prefix=WORK+"/day-memory/"
        keys=[k for k in view.known if re.fullmatch(re.escape(prefix)+r"[a-f0-9]{64}\.json",k)]
        if not keys:
            held+=1; continue
        memory=d.record(max(keys,key=lambda k:view.known[k]["ModTime"]))
        ids=[line for line in request.splitlines() if line in candidate["assets"]]
        try:
            report=project_report(memory,[candidate["assets"][i]["sha256"] for i in ids],reviewed)
        except ValueError:
            held+=1; continue
        for i in ids:
            sha=candidate["assets"][i]["sha256"]
            report[sha]["id"]=i
            report[sha]["md5"]=live[i]["Hashes"]["md5"]
        if out.resolve().is_relative_to(ROOT):
            raise ValueError("Keep owner requests outside the repository")
        with out.with_suffix(".context.json").open("x",encoding="utf8") as f: json.dump(report,f)
        with out.open("x",encoding="utf8") as f: f.write(request)
        print(f"Owner Studio request ready: 1; held: {held}")
        return
    print(f"Owner Studio request ready: 0; held: {held}")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--date",action="append",help="Capture day in Pacific time; default today")
    p.add_argument("--next-request",type=Path,help="Prepare the next confirmed bundle for the existing Studio workflow")
    a=p.parse_args()
    if not os.environ.get("VIDEO_DRIVE_JSON"):
        os.environ["VIDEO_DRIVE_JSON"]=json.dumps(dict(client_id=os.environ["G_ID"].strip(),
            client_secret=os.environ["G_SECRET"].strip(),refresh_token=os.environ["G_TOKEN"].strip()))
    os.umask(0o077)
    from video_source import business_drive
    with tempfile.TemporaryDirectory() as tmp:
        d=business_drive()(Path(tmp))
        if a.next_request: prepare_next(d,a.next_request)
        else: sync(d,a.date or [datetime.now(PT).date().isoformat()])
