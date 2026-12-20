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
import ops_monitor
import ops_analytics
import ops_finance

UTC = dt.timezone.utc
PT = ZoneInfo("America/Los_Angeles")
MONITORED = set(ops_monitor.CADENCE_HOURS) | {"studio.yml", "hunt-reels.yml", "ops-snapshot.yml"}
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
def snapshot():
    errors=[]
    def sample(label,fn):
        try: return fn()
        except Exception as exc:
            errors.append(label+" unavailable ("+type(exc).__name__+")")
            return None
    def state(path,ref): return sample(path,lambda:file(path,ref))
    readiness=sample("Guide readiness",lambda:last_receipt("guide-improve.yml","guide-readiness-","guide-readiness.json")) or {}
    recovery={}  # No scanning retry queues; workflow health is read directly below.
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
    analytics={"state":"DISABLED","outbound":None,"guideRead":False,"probe":None}
    if os.getenv("OPS_ANALYTICS_ENABLED","").lower()!="false":
        guide_rows=sample("Guide attribution",lambda:ops_analytics.query(ops_analytics.GUIDES))
        outbound=sample("Marketplace attribution",ops_analytics.outbound)
        analytics.update(state="COMPLETED" if guide_rows is not None and outbound is not None else "FAILED",
                         outbound=outbound,guideRead=guide_rows is not None)
        for item in guide_rows or []:
            slug=item["slug"]; views=int(item["views"])
            guides.setdefault(slug,{"slug":slug}).update(views=views,shopMatchRate=(str(round(100*int(item["matches"])/views,1))+"%") if views else None,
                productClicks=int(item["products"]),sellerClicks=int(item["seller"]))
        marker=os.getenv("ANALYTICS_TEST_MARKER","")
        if marker:
            analytics["probe"]=sample("Analytics click receipt",lambda:ops_analytics.probe(marker)) or "FAILED"
            if analytics["probe"]!="VERIFIED": analytics["state"]="FAILED"
    finance=sample("Financial ledger",ops_finance.read)
    if finance is None:
        finance={"state":"FAILED","netProfitCents":None,"netUnavailableReason":"LEDGER_UNAVAILABLE_OR_INVALID"}
    elif finance["state"]=="FAILED":
        errors.append("Finance reconciliation incomplete ("+finance["netUnavailableReason"]+")")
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
    sw=state("data/ig/worker.json","ig-data")
    publisher=None
    if sw and sw.get("url"):
        address=urllib.parse.urlsplit(sw["url"])
        if address.scheme=="https" and re.fullmatch(r"tf-ig-poster\.[a-z0-9-]+\.workers\.dev",address.hostname or ""):
            def publisher_switch():
                with urllib.request.urlopen(sw["url"].rstrip("/")+"/ops-publisher-switch",timeout=6) as response:
                    return json.load(response)["enabled"]
            publisher=sample("Publisher switch",publisher_switch)
    result=dict(socialEnabled=publisher,salesFetch=sales_fetch, 
        resumed=None, asOf=stamp(),budgetDay=DATE.date().isoformat(),pacificDay=today,budgets=budgets(ledger),readiness=readiness,
        recovery=recovery,liveStatus=live.get("status"),active=active,guides=list(guides.values()),clocks=due,
        coverage={k:coverage.get(k) for k in ("activeSales","detailsComplete","zeroResultCoreZones","generatedAt")},
        channels=counts,attention=pending,sourceErrors=errors,analytics=analytics,finance=finance)
    # The deployed worker records its pause switch and a timestamp at its own timer cadence.
    for provider in ("openai","deepseek"):
        value=os.getenv(provider.upper()+"_AVAILABLE_BALANCE_USD")
        if value and provider in result["budgets"]: result["budgets"][provider]["balance"]=float(value)
    return result
def verify_snapshot(data):
    # Read the exact private KV destination; never print the snapshot or tokens.
    url = namespace_url() + "/values/tfops%3Asnapshot"
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + os.environ["OPS_CF_TOKEN"].strip()})
    with urllib.request.urlopen(req, timeout=12) as response:
        delivered = json.load(response)
    if delivered != json.loads(json.dumps(data)):
        raise RuntimeError("SNAPSHOT_READBACK_MISMATCH")

def run_snapshot():
    data = snapshot()
    try:
        rows = ops_monitor.collect(get, DATE)
    except Exception:
        rows = [{"workflow": "registry", "status": "FAILED", "alerts": ["WORKFLOW_REGISTRY_UNAVAILABLE"]}]
    monitor = ops_monitor.report(rows, data["budgets"], data["sourceErrors"], cap=1.50)
    monitor.update(runId=os.getenv("GITHUB_RUN_ID", "local"), clockSlot=os.getenv("CLOCK_SLOT", ""))
    data["monitor"] = monitor
    data["attention"] = monitor["alerts"] + data["attention"]
    Path("ops-snapshot.json").write_text(json.dumps(data))
    kv("tfops:snapshot", data)
    verify_snapshot(data)
    # The repository is public. Only counts and already-public Actions status
    # go to its logs/summary; exact private budget and operational data stay in KV.
    # One terminal failure produces GitHub's native failure notification (if enabled).
    message = f"{monitor['state']} monitor: checked={monitor['checked']} alerts={len(monitor['alerts'])}; private KV readback verified"
    print(message)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
            summary.write(message + "\n")
            if data.get("analytics"):
                a=data["analytics"]
                summary.write("Analytics: "+a["state"]+"; outbound and guide rollups "+("read and stored" if a["state"]=="COMPLETED" else "unavailable")+"\n")
                if a.get("probe"): summary.write("Labeled browser click receipt: "+a["probe"]+"\n")
            if data.get("finance"):
                f=data["finance"]
                summary.write("Finance: "+f["state"]+"; "+f["netUnavailableReason"]+"\n")
            for row in rows:
                if row["alerts"]:
                    summary.write(f"- {row['workflow']}: {', '.join(row['alerts'])}\n")
    return int(monitor['state'] == 'FAILED')

if __name__=="__main__":
    if sys.argv[1]=="pulse": pulse(*sys.argv[2:4])
    elif sys.argv[1]=="snapshot":
        try:
            sys.exit(run_snapshot())
        except Exception as exc:
            print("FAILED monitor: " + type(exc).__name__)
            sys.exit(1)
    else:
        sys.exit("FAILED monitor: unsupported command")

