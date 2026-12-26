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
from mobile_bundles import make_sheet,event_batch,next_request,project_report,checked_review,attempt_path,PT,SHA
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


def pending_keys(prefix="studio:bundle:"):
    """Only the bundle prefix, using the existing private Cloudflare credential."""
    base=f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CF_ACCOUNT_ID']}/storage/kv/namespaces/{os.environ['KV_ID']}/keys"
    cursor=None
    while True:
        query=dict(prefix=prefix,limit=1000)
        if cursor: query["cursor"]=cursor
        req=Request(base+"?"+urlencode(query),headers={"Authorization":"Bearer "+os.environ["CF_TOKEN"].strip()})
        with urlopen(req,timeout=60) as response:
            page=json.load(response)
        if not page.get("success"): raise ValueError("Private bundle listing unavailable")
        for entry in page["result"]:
            key=entry["name"]
            if key.startswith(prefix) and SHA.fullmatch(key[len(prefix):]):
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
    from phone_upload import import_uploads
    d.inventory()
    timeline=d.read_json("capture-timeline.json")
    if not timeline: raise ValueError("No capture timeline yet")
    prefix=WORK+"/day-memory/"
    keys=[k for k in d.known if k.startswith(prefix) and re.fullmatch(re.escape(prefix)+r"[a-f0-9]{64}\.json",k)]
    memory=d.record(max(keys,key=lambda k:d.known[k]["ModTime"])) if keys else {"labels":{}}
    import_uploads(d,pending_keys('studio:phone-upload:'),read_kv,kv,memory)
    sources=source_map(d)
    imported,held=import_bundles(d,sources,pending_keys())
    for day in days:
        sheet=make_sheet(timeline,memory,day,set(sources),{i:r["Path"] for i,r in sources.items()})
        images=publish_sheet(d,sheet,sources)
        print(f"Private camera roll {day}: {len(sheet['rows'])} indexed captures, {images} verified thumbnails.")
    print(f"Confirmed owner bundles imported: {imported}; held: {held}. No publishing or model calls.")


def review_path_set(paths, event_id, review_bundle=None):
    """Explicit review of a complete existing bundle, not automatic retry/deletion."""
    name="studio-"+event_id
    artifacts={f"previews/{name}.mp4",f"previews/{name}.plan.json",f"review/{name}.json"}
    if review_bundle:
        if not SHA.fullmatch(review_bundle) or event_id!="bundle-"+review_bundle or not artifacts<=paths:
            return None
        return paths-artifacts-{attempt_path(event_id)}
    return None if artifacts&paths or attempt_path(event_id) in paths else paths


def consume_attempt(d, event_id):
    """Claim one exact owner input before validation, staging or model access.

    The existing serialized Studio workflow is the only writer. An immutable
    marker with no complete output trio is terminal FAILED (even after a crash).
    Only the existing sealed three-file delivery is COMPLETED.
    """
    key=attempt_path(event_id)
    run=os.environ.get("GITHUB_RUN_ID","")
    if not re.fullmatch(r"[0-9]+",run) or os.environ.get("GITHUB_RUN_ATTEMPT")!="1":
        raise ValueError("Studio attempt requires an exact first workflow run")
    if WORK+"/"+key in d.known or d.read_json(key) is not None:
        raise ValueError("Studio input already consumed")
    receipt=dict(version=1,run_id=run,review_only=True,terminal_if_no_delivery="FAILED")
    d.put_json(key,receipt)
    if d.read_json(key)!=receipt:
        raise ValueError("Studio attempt receipt readback failed")


def prepare_next(d,out,review_bundle=None,system_test=False):
    """Consume the imported owner receipt and already analyzed sources; never scan the whole story history.
    A system test is the same receipt under a name story history never reads, so a trial is not remembered as a story."""
    if review_bundle and not SHA.fullmatch(review_bundle):
        raise ValueError('Expected exact confirmed bundle ID for review')
    if out.resolve().is_relative_to(ROOT) or out.exists() or out.with_suffix('.context.json').exists():
        raise ValueError('Keep fresh owner requests outside the repository')
    from mobile_bundles import digest
    sys.path.insert(0,str(ROOT/'scripts/studio'))
    from workspace import intake_ids, check_format
    import time
    started=time.monotonic()
    d.inventory()
    paths={p[len(WORK)+1:] for p in d.known if p.startswith(WORK+"/")}
    events={}
    held=0
    kind='system-test-bundle-' if system_test else 'story-events-bundle-'
    for key in sorted(paths):
        if not re.fullmatch(kind+r'[a-f0-9]{64}\.json',key):
            continue
        batch=d.read_json(key) or {}
        receipt=batch.get('bundle',{})
        ident=key.removeprefix(kind).removesuffix('.json')
        if receipt.get('id')!=ident or receipt.get('version')!=1 or digest([receipt.get('date'),receipt.get('revision'),receipt.get('selected'),receipt.get('note')])!=ident:
            held+=1; continue
        ev=batch.get('events',[])
        if len(ev)!=1 or ev[0].get('id')!='bundle-'+ident or ev[0].get('arc')!='owner-bundle' or ev[0].get('date')!=receipt.get('date') or ev[0].get('summary')!=receipt.get('note') or [m.get('sha256') for m in ev[0].get('media',[])]!=receipt.get('selected'):
            held+=1; continue
        events[ev[0]['id']]=ev[0]
    timeline=d.read_json("capture-timeline.json") or {}
    live=source_map(d)
    excluded=set()
    for key in paths:
        if re.fullmatch(r'editorial-notes-[0-9]{8}-[0-9]{2}\.json',key):
            record=d.read_json(key) or {}
            excluded.update(h for h,n in record.get('notes',{}).items() if n.get('purpose')=='exclude_test')
            excluded.update(record.get('boundaries',{}).get('exclude',[]))
    keys=[k for k in d.known if re.fullmatch(re.escape(WORK+"/day-memory/")+r"[a-f0-9]{64}\.json",k)]
    memory_key=max(keys,key=lambda k:d.known[k]["ModTime"]) if keys else None
    memory=d.record(memory_key) if memory_key else {}
    print(f'Pinned inventory and saved reports read in {time.monotonic()-started:.1f}s',flush=True)
    for event in sorted(events.values(),key=lambda e:(e["date"],e["id"])):
        name="studio-"+event["id"]
        artifacts={f"previews/{name}.mp4",f"previews/{name}.plan.json",f"review/{name}.json"}
        selected_paths=review_path_set(paths,event["id"],review_bundle)
        if selected_paths is None:
            held+=int(bool(artifacts & paths or attempt_path(event["id"]) in paths) and not artifacts<=paths)
            continue
        refs=event.get("media",[])
        # Validate the actual pinned format before spending the single attempt.
        # Missing originals retain the existing terminal selected-source failure.
        by_id={r.get("ID"):r for r in d.entries}
        try:
            for ref in refs:
                if ref.get('kind')=='screenshot': continue
                source=live.get(ref.get('id')) or by_id.get(ref.get('id'))
                if source: check_format(source["Path"])
        except ValueError:
            # Terminal failure receipt, not a requeue or provider request.
            if not review_bundle: consume_attempt(d,event["id"])
            raise SystemExit("FAILED studio: unsupported source format or converter unavailable") from None
        if not review_bundle:
            consume_attempt(d,event["id"])
        reviewed=event.get("source_reviews",{})
        candidate=dict(assets={},events={event["id"]:event},units={})
        selection={}
        report={}
        try:
            for ref in refs:
                ident=ref["id"]
                sha=ref["sha256"]
                row=timeline.get("files",{}).get(ident,{})
                source=live.get(ident,{})
                md5=source.get("Hashes",{}).get("md5")
                if not SHA.fullmatch(sha) or sha in excluded or sha in selection or not md5 or row.get("sha256")!=sha or row.get("md5")!=md5:
                    raise ValueError('Selected original changed or excluded')
                selection[sha]=md5
                if sha in reviewed:
                    checked_review(reviewed[sha])
                if ref.get('kind')!='screenshot':
                    candidate["assets"][ident]=dict(name=source["Path"],sha256=sha,cleared=True,private=False)
            report=project_report(memory,[r["sha256"] for r in refs if r.get("kind")!='screenshot'],reviewed,timeline,memory_key)
            # Same eligibility implementation the standalone stager used, but limited to
            # this receipt and this inventory. No catalog rebuilding or unrelated per-source fetches.
            started_check=time.monotonic()
            allowed,labels,blocked=intake_ids(selected=selection,inventory=d,reader=d.rc)
            for ref in refs:
                sha,ident=ref["sha256"],ref["id"]
                if sha not in report: continue
                src=live[ident]
                if sha in reviewed:
                    if ident not in {r["ID"] for r in d.entries if r.get("ID")} or src["Path"].lower().startswith('studio-'):
                        raise ValueError('Reviewed source outside pinned intake')
                    report[sha]["source_scope"]='owner preview'
                else:
                    label=labels.get(sha,{})
                    if ident not in allowed or sha in blocked or label.get('private') is not False or label.get('kind')!=ref['kind'] or allowed[ident][1]!=selection[sha]:
                        raise ValueError('Selected original lacks current eligible label')
                    report[sha]["source_scope"]=allowed[ident][0]
                    report[sha]["stage_label"]=label
                report[sha]["id"]=ident
                report[sha]["md5"]=selection[sha]
                approval="owner-speech-v1/"+sha+".json"
                if approval in paths:
                    report[sha]["speech_approval"]=d.read_json(approval)
            print(f'Targeted decision check: {len(selection)} selected sources in {time.monotonic()-started_check:.1f}s',flush=True)
        except (ValueError,KeyError,TypeError):
            raise SystemExit("FAILED studio: selected source validation failed") from None
        request,n=next_request(candidate,selected_paths)
        held+=n
        if not request: raise SystemExit("FAILED studio: exact request unavailable")
        ids=[line for line in request.splitlines() if line in candidate["assets"]]
        if ids!=[x["id"] for x in report.values()]:
            raise SystemExit("FAILED studio: exact source request mismatch")
        with out.with_suffix(".context.json").open("x",encoding="utf8") as f: json.dump(report,f)
        with out.open("x",encoding="utf8") as f: f.write(request)
        print(f"Owner Studio request ready: 1; held: {held}; elapsed {time.monotonic()-started:.1f}s",flush=True)
        return
    print(f"Owner Studio request ready: 0; held: {held}",flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--date",action="append",help="Capture day in Pacific time; default today")
    p.add_argument("--next-request",type=Path,help="Prepare the next confirmed bundle for the existing Studio workflow")
    p.add_argument("--review-bundle",help="Explicitly review one previously completed owner bundle, never overwrite its artifacts")
    p.add_argument("--system-test",action="store_true",help="Read the next private system-test bundle instead of a story bundle")
    a=p.parse_args()
    if a.review_bundle and not a.next_request:
        p.error("--review-bundle requires --next-request")
    if not os.environ.get("VIDEO_DRIVE_JSON"):
        os.environ["VIDEO_DRIVE_JSON"]=json.dumps(dict(client_id=os.environ["G_ID"].strip(),
            client_secret=os.environ["G_SECRET"].strip(),refresh_token=os.environ["G_TOKEN"].strip()))
    os.umask(0o077)
    from video_source import business_drive
    with tempfile.TemporaryDirectory() as tmp:
        d=business_drive()(Path(tmp))
        if a.next_request: prepare_next(d,a.next_request,a.review_bundle,a.system_test)
        else: sync(d,a.date or [datetime.now(PT).date().isoformat()])

