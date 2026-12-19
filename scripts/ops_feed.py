"""Read-only GitHub telemetry, written to isolated tfops keys in the existing KV."""
import base64
import datetime as dt
import io
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from zoneinfo import ZoneInfo

UTC = dt.timezone.utc
PT = ZoneInfo("America/Los_Angeles")
MONITORED = {"guide-improve.yml","guide-verify-live.yml","workbench-recovery.yml","hunt-watch.yml","ebay-nightly.yml","sales-hub.yml","guide-images.yml","cloudflare-pages.yml"}
REPO = os.getenv("GITHUB_REPOSITORY", "organicjason/thrifty-flippaz-site")
ROOT = "https://api.github.com/repos/" + REPO
DATE = dt.datetime.now(UTC)
def stamp():
    return dt.datetime.now(UTC).isoformat()
def get(path):
    req = urllib.request.Request(ROOT + path, headers={"Authorization":"Bearer "+os.environ["GH_TOKEN"], "Accept":"application/vnd.github+json"})
    with urllib.request.urlopen(req,timeout=12) as response:
        return json.load(response)
def file(path, ref):
    try:
        obj = get("/contents/"+path+"?"+urllib.parse.urlencode({"ref":ref}))
        return json.loads(base64.b64decode(obj["content"]))
    except urllib.error.HTTPError as exc:
        if exc.code == 404: return None
        raise
def namespace_url():
    info = file("data/ig/worker.json","ig-data")
    if not info or not re.fullmatch(r"[0-9a-f]{32}",info.get("kv","")): raise ValueError("Social KV unavailable")
    return "https://api.cloudflare.com/client/v4/accounts/"+os.environ["CF_ACCOUNT_ID"]+"/storage/kv/namespaces/"+info["kv"]
def kv(key, data, metadata=None):
    url = namespace_url()
    if metadata is None:
        url += "/values/"+urllib.parse.quote(key,safe="")
        body = data
    else:
        url += "/bulk"
        body = [{"key":key,"value":json.dumps(data),"metadata":metadata,"expiration_ttl":86400*3}]
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="PUT",headers={"Authorization":"Bearer "+os.environ["OPS_CF_TOKEN"].strip(),"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=12) as response:
        if not json.load(response).get("success"): raise RuntimeError("KV update failed")
def safe_url(s):
    u = urllib.parse.urlsplit(s or "")
    if u.scheme in ("https","http") and u.hostname and not u.username and not u.password:
        return urllib.parse.urlunsplit((u.scheme,u.netloc,u.path,"",""))[:350]
def pulse(stage, status):
    run = os.environ["GITHUB_RUN_ID"]; slug = os.getenv("SLUG","")
    job = os.getenv("OPS_JOB", "guide-improve")
    event = dict(job=job,stage=stage,status=status,run=run,slug=slug,time=stamp())
    if slug and re.fullmatch(r"[a-z0-9-]+",slug):
        packet = Path("/tmp",slug+".research.json")
        if packet.exists() and stage in ("research","revision"):
            raw=json.loads(packet.read_text())
            event.update(query=raw.get("exactQuery"),baseline=raw.get("searchConsole"),
                competitors=[{"url":safe_url(r.get("url")),"opened":r.get("fetched") is True} for r in raw.get("organicResults",[])[:3]])
        bench=Path("data/guide-quality",slug+".json")
        if bench.exists() and stage in ("research","revision"):
            event["gaps"]=[str(r.get("requirement") or r.get("id",""))[:160] for r in json.loads(bench.read_text()).get("competitorRequirements",[])[:6]]
    if stage=="build" and status=="failure":
        diagnostic=Path(os.getenv("RUNNER_TEMP", "/tmp"),"guide-fetch-status.json")
        if diagnostic.exists():
            report=json.loads(diagnostic.read_text())
            if report.get("slug")==slug:
                event.update(query=report["query"],competitors=[{"url":safe_url(r["url"]),"opened":r["opened"]} for r in report["competitors"][:3]])
    evidence=Path("/tmp/guide-openai-"+stage+".json")
    if evidence.exists():
        calls=json.loads(evidence.read_text()).get("calls",[])
        usage=[c.get("usage") for c in calls]
        if usage and all(isinstance(u,dict) and all(isinstance(u.get(k),int) for k in ("input_tokens","output_tokens")) for u in usage):
            event["tokens"]=sum(u["input_tokens"]+u["output_tokens"] for u in usage)
            event["cost"]=sum(4*u["input_tokens"]+16*u["output_tokens"] for u in usage)/10_000_000
    # Separate keys avoid read-modify-write races. Reverse-time prefix makes the first list page the newest.
    millis=int(dt.datetime.now(UTC).timestamp()*1000)
    key=f"tfops:event:{9999999999999-millis:013d}:{run}:{stage}:{status}"
    brief={k:event[k] for k in ("job","stage","status","run","slug","time")}
    kv(key,event,brief)
def read_artifact(run_id,prefix,name):
    if not run_id: return None
    entries=get(f"/actions/runs/{run_id}/artifacts?per_page=100")["artifacts"]
    matches=[a for a in entries if not a["expired"] and a["name"].startswith(prefix) and a["size_in_bytes"]<8_000_000]
    if not matches: return None
    a=max(matches,key=lambda e:e["id"])
    # gh follows GitHub's signed redirect without forwarding the bearer token to storage.
    raw=subprocess.check_output(["gh","api",f"repos/{REPO}/actions/artifacts/{a['id']}/zip"],timeout=25)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if name not in archive.namelist() or archive.getinfo(name).file_size>4_000_000: return None
        return json.loads(archive.read(name))
def attempts(workflow, count=5):
    return get("/actions/workflows/"+workflow+"/runs?per_page="+str(count))["workflow_runs"]
def last_receipt(flow,prefix,name):
    for run in attempts(flow):
        if run["status"]=="completed":
            data=read_artifact(run["id"],prefix,name)
            if data is not None: return data
    return None
def budgets(ledger):
    day=DATE.date().isoformat()
    if ledger is None: return {}
    ds=[v for v in ledger.get("deepseek",{}).values() if v["day"]==day]
    scale=10_000_000
    held=sum(v["maximum"] for v in ds if "actual" not in v)/scale
    actual=sum(v["actual"] for v in ds if "actual" in v)/scale
    combined=ledger.get("openai_daily",{}).get(day,0)/scale
    settled=ledger.get("openai_settled",{}).get(day,0 if combined==0 else None)
    actual_openai=settled/scale if settled is not None else None
    return {"openai":{"combined":combined,"held":combined-actual_openai if actual_openai is not None else None,"actual":actual_openai},
            "deepseek":{"combined":held+actual,"held":held,"actual":actual}}
def analytics_query(query):
    addr="https://api.cloudflare.com/client/v4/accounts/"+os.environ["CF_ACCOUNT_ID"]+"/analytics_engine/sql"
    req=urllib.request.Request(addr,data=query.encode(),headers={"Authorization":"Bearer "+os.environ["OPS_CF_TOKEN"].strip()})
    with urllib.request.urlopen(req,timeout=10) as r: return json.load(r)["data"]

def website_analytics(sample):
    """Only v2 observations; no reconstruction of earlier activity or visitor IDs."""
    if os.getenv("OPS_ANALYTICS_ENABLED")!="true":
        return {"status":"disabled"}
    counts="sum(_sample_interval) AS d28, sumIf(_sample_interval,timestamp >= NOW() - INTERVAL '7' DAY) AS d7"
    base=" FROM tf_guide_events WHERE blob8='v2' AND timestamp >= NOW() - INTERVAL '28' DAY "
    specs={
        "actions":("blob5 AS action","", "blob5",50),
        "sources":("blob7 AS source","AND blob5='page_view' ","blob7",20),
        "pages":("blob4 AS page, blob5 AS action","AND blob5 IN ('page_view','engaged') ","blob4, blob5",200),
        "links":("blob4 AS page, blob5 AS action, blob6 AS target","AND blob5 NOT IN ('page_view','engaged') ","blob4, blob5, blob6",100),
    }
    data={}
    for name,(columns,filters,group,limit) in specs.items():
        sql=f"SELECT {columns}, {counts}{base}{filters}GROUP BY {group} ORDER BY d28 DESC LIMIT {limit} FORMAT JSON"
        rows=sample("Website "+name,lambda:analytics_query(sql))
        data[name]=None if rows is None else [{**row,"d7":int(row["d7"]),"d28":int(row["d28"])} for row in rows]
    data["status"]="unavailable" if data["actions"] is None else "collecting" if not data["actions"] else "partial" if any(v is None for v in data.values()) else "available"
    return data

def snapshot():
    errors=[]
    def sample(label,fn):
        try: return fn()
        except Exception as exc:
            errors.append(label+" unavailable ("+type(exc).__name__+")")
            return None
    def state(path,ref): return sample(path,lambda:file(path,ref))
    readiness=sample("Guide readiness",lambda:last_receipt("guide-improve.yml","guide-readiness-","guide-readiness.json")) or {}
    recovery=sample("Recovery",lambda:last_receipt("workbench-recovery.yml","workbench-next-","workbench-next.json")) or {}
    live=sample("Guide verification",lambda:last_receipt("guide-verify-live.yml","guide-live-verification-","guide-live-verification.json")) or {}
    ledger=state("metrics.json","guide-worker-state")
    coverage=state("build/sales-coverage.json","production/cloudflare") or {}
    latest=sample("Sales preview",lambda:last_receipt("sales-hub.yml","sales-hub-preview-","sales-coverage.json"))
    if latest and latest.get("generatedAt","")>coverage.get("generatedAt",""): coverage=latest
    sales=state("src/data/platform-listings.json","production/cloudflare")
    holds=state("src/data/availability-holds.json","production/cloudflare")
    inventory=state("data/ebay/items.json","ebay-data")
    posted=state("data/ig/posted.json","ig-data")
    today=DATE.astimezone(PT).date().isoformat()
    def localday(n):
        if isinstance(n,(int,float)): return dt.datetime.fromtimestamp(n,PT).date().isoformat()
        if isinstance(n,str) and len(n)>10: return dt.datetime.fromisoformat(n.replace("Z","+00:00")).astimezone(PT).date().isoformat()
        return n
    marketplace=None if sales is None else sum(localday(r.get("postedAt"))==today for row in sales["items"].values() for r in [row.get("facebook_marketplace",{})] if r.get("status")=="posted")
    rewrites=state("data/ebay/rewrites.json","ebay-data")
    top=[]
    for slug,row in (posted or {}).items():
        ig=(row.get("h72") or row.get("h24") or {}).get("ig") or {}
        if isinstance(ig.get("total_interactions"),int): top.append((ig["total_interactions"],slug))
    active=[]
    for status in ["in_progress","queued"]:
        runs=sample("Actions "+status,lambda:get("/actions/runs?status="+status+"&per_page=100"))
        for r in (runs or {}).get("workflow_runs",[]):
            job=r["path"].split("/")[-1]
            if job not in MONITORED: continue
            rows=sample("Job steps",lambda:get(f"/actions/runs/{r['id']}/jobs?per_page=100"))
            step=next((s for j in (rows or {}).get("jobs",[]) for s in j.get("steps",[]) if s["status"]=="in_progress"),{})
            active.append(dict(job=job,run=r["id"],stage=step.get("name",status),since=step.get("started_at") or r["created_at"]))
    for entry in active:
        if ledger is None: continue
        outstanding=[r["maximum"] for key,r in ledger.get("deepseek",{}).items()
            if key.startswith(str(entry["run"])+"/") and "actual" not in r]
        openai_held=ledger.get("openai_run_holds",{}).get(str(entry["run"]))
        if outstanding or openai_held is not None:
            entry["reserved"]=(sum(outstanding)+(openai_held or 0))/10_000_000
    guides={}
    def add(slug,metrics):
        if slug and metrics: guides[slug]={"slug":slug,"metrics":metrics}
    add(readiness.get("slug"),readiness.get("baseline"))
    for o in live.get("outcomes",[]): add(o.get("slug"),o.get("metrics"))
    if os.getenv("OPS_ANALYTICS_ENABLED")=="true":
        query="""SELECT blob1 AS slug, sumIf(_sample_interval,blob2='view') AS views,
          sumIf(_sample_interval,blob2='view' AND blob3='yes') AS matches,
          sumIf(_sample_interval,blob2='product') AS products, sumIf(_sample_interval,blob2='seller_cta') AS seller
          FROM tf_guide_events WHERE timestamp >= NOW() - INTERVAL '28' DAY AND blob2 IN ('view','product','seller_cta') GROUP BY blob1 ORDER BY views DESC LIMIT 150 FORMAT JSON"""
        for item in sample("Guide attribution",lambda:analytics_query(query)) or []:
            slug=item["slug"]; views=int(item["views"])
            guides.setdefault(slug,{"slug":slug}).update(views=views,shopMatchRate=(str(round(100*int(item["matches"])/views,1))+"%") if views else None,
                productClicks=int(item["products"]),sellerClicks=int(item["seller"]))
    pending=readiness.get("missingGscSecrets",[])[:3]
    if readiness and not readiness.get("configuredSearchProvider"): pending=pending+["Organic search provider"]
    if isinstance(rewrites,dict):
        suggestions=[r for r in rewrites.values() if isinstance(r,dict) and r.get("status") in ("pending","needs-review","review","ready for review")]
        if suggestions: pending.append(f"{len(suggestions)} eBay copy suggestions await approval")
    counts={"active":None if inventory is None else sum(any(a.get("estimatedAvailabilityStatus")=="IN_STOCK" for a in v.get("estimatedAvailabilities",[])) for v in inventory.values()),"held":None if holds is None else len(holds["itemIds"]),"marketplace":marketplace,"top":max(top) if top else None}
    due=[]
    for p in sample("Guide PRs",lambda:get("/pulls?base=production%2Fcloudflare&state=closed&sort=updated&direction=desc&per_page=100")) or []:
        match=re.fullmatch(r"deepseek/guide-([a-z0-9-]+)-(\d+)",p["head"]["ref"])
        if p.get("merged_at") and match:
            slug=match.group(1)
            outcome=next((o for o in live.get("outcomes",[]) if o.get("slug")==slug and str(o.get("build",{}).get("runId"))==match.group(2)),{})
            due.append({"slug":slug,"merged":p["merged_at"],"verified":outcome.get("result")=="pass"})
    sales_workflow=sample("Sales Hub definition",lambda:get("/contents/.github/workflows/sales-hub.yml?ref=production%2Fcloudflare"))
    sales_fetch=None if not sales_workflow else "FETCH_REQUESTED: ${{ github.event_name == 'schedule'" in base64.b64decode(sales_workflow["content"]).decode()
    # A dispatch decision is not a recovered delivery. Count only a later attempt of that same run.
    recovered=set()
    quarantine=set()
    daily=sample("Daily recovery receipts",lambda:get("/actions/workflows/workbench-recovery.yml/runs?per_page=100&created="+today+".."+(DATE+dt.timedelta(days=1)).date().isoformat()))
    complete=True
    for run in (daily or {}).get("workflow_runs",[]):
        if localday(run["created_at"])!=today or run["status"]!="completed": continue
        receipt=sample("Controller receipt",lambda:read_artifact(run["id"],"workbench-next-","workbench-next.json"))
        if not receipt:
            complete=False
            continue
        for decision in receipt.get("decisions",[]):
            if decision.get("action")=="repair" and decision.get("runId"):
                rid=decision["runId"]
                job=sample("Retry status",lambda:get("/actions/runs/"+str(rid)))
                if job and job.get("run_attempt",0)>=3 and job.get("conclusion") in ("failure","timed_out"):
                    quarantine.add(f"{decision.get('workflow')} exhausted {job['run_attempt']} attempts (run {rid})")
            if decision.get("action")=="retry" and decision.get("runId"):
                original=sample("Resumed attempt",lambda:get("/actions/runs/"+str(decision["runId"])))
                if original and original.get("run_attempt",0)>1 and original["updated_at"]>=run["created_at"]:
                    recovered.add(original["id"])
    sw=state("data/ig/worker.json","ig-data")
    publisher=None
    if sw and sw.get("url"):
        address=urllib.parse.urlsplit(sw["url"])
        if address.scheme=="https" and re.fullmatch(r"tf-ig-poster\.[a-z0-9-]+\.workers\.dev",address.hostname or ""):
            def publisher_switch():
                with urllib.request.urlopen(sw["url"].rstrip("/")+"/ops-publisher-switch",timeout=6) as response:
                    return json.load(response)["enabled"]
            publisher=sample("Publisher switch",publisher_switch)
    pending.extend(sorted(quarantine))
    result=dict(socialEnabled=publisher,salesFetch=sales_fetch, 
        resumed=len(recovered) if daily is not None and complete and daily.get("total_count",101)<=100 else None, asOf=stamp(),budgetDay=DATE.date().isoformat(),pacificDay=today,budgets=budgets(ledger),readiness=readiness,
        recovery=recovery,liveStatus=live.get("status"),active=active,guides=list(guides.values()),clocks=due,
        coverage={k:coverage.get(k) for k in ("activeSales","detailsComplete","zeroResultCoreZones","generatedAt")},
        channels=counts,attention=pending,websiteAnalytics=website_analytics(sample),sourceErrors=errors)
    # The deployed worker records its pause switch and a timestamp at its own timer cadence.
    for provider in ("openai","deepseek"):
        value=os.getenv(provider.upper()+"_AVAILABLE_BALANCE_USD")
        if value and provider in result["budgets"]: result["budgets"][provider]["balance"]=float(value)
    return result
if __name__=="__main__":
    if sys.argv[1]=="pulse": pulse(*sys.argv[2:4])
    elif sys.argv[1]=="event":
        # Summarize the trusted run without exporting arbitrary event payloads.
        job=os.environ["OPS_JOB"]
        if job in MONITORED:
            run=os.environ["OPS_RUN"]
            status=os.environ["OPS_PHASE"]
            event=dict(job=job,stage=job.split(".")[0],status=status,run=run,time=stamp())
            millis=int(dt.datetime.now(UTC).timestamp()*1000)
            kv(f"tfops:event:{9999999999999-millis:013d}:{run}:{job}",event,event)
    else:
        data=snapshot()
        Path("ops-snapshot.json").write_text(json.dumps(data))
        kv("tfops:snapshot",data)
        # Periodic compaction only touches heartbeat keys, never publisher or accounting keys.
        base=namespace_url()
        headers={"Authorization":"Bearer "+os.environ["OPS_CF_TOKEN"].strip(),"Content-Type":"application/json"}
        req=urllib.request.Request(base+"/keys?prefix=tfops%3Aevent%3A&limit=1000",headers=headers)
        with urllib.request.urlopen(req,timeout=12) as response:
            keys=sorted(k["name"] for k in json.load(response)["result"] if k["name"].startswith("tfops:event:"))
        if len(keys)>25:
            req=urllib.request.Request(base+"/bulk",data=json.dumps(keys[25:]).encode(),headers=headers,method="DELETE")
            with urllib.request.urlopen(req,timeout=12) as response:
                if not json.load(response).get("success"): raise RuntimeError("Event compaction failed")
