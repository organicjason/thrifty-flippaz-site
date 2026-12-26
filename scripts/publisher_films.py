"""Mirror finished, verified Studio story renders into the poster's private, expiring preview cache.

The approval interface reads the catalog. This script has no publishing or approval code.
"""
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from video_intake import Drive, WORK

CHUNK = 8_000_000
TTL = 7 * 86400


def kv(key, value=None):
    account = os.environ["CF_ACCOUNT_ID"]
    namespace = os.environ["KV_ID"]
    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/storage/kv/namespaces/{namespace}/values/"
    url += urllib.parse.quote(key, safe="")
    if value is not None:
        url += f"?expiration_ttl={TTL}"
    request = urllib.request.Request(url, data=value, method="GET" if value is None else "PUT",
        headers={"Authorization": "Bearer " + os.environ["CF_TOKEN"].strip(), "Content-Type": "application/octet-stream"})
    try:
        with urllib.request.urlopen(request, timeout=60) as result:
            data = result.read()
            if value is not None and not json.loads(data).get("success"):
                raise RuntimeError("Private preview cache write failed")
            return data
    except urllib.error.HTTPError as exc:
        if exc.code == 404 and value is None:
            return None
        raise


def owner_caption(receipt,plan_path):
    """Only a newly sealed, hash-bound creative owner draft may enter private review."""
    creative=receipt.get('creative')
    if not isinstance(creative,dict) or plan_path is None or receipt.get('review_only') is not True:
        return None
    qa=receipt.get('qa',{})
    if qa.get('technical_checks') is not True or qa.get('editorial_approval') is not None:
        return None
    raw=plan_path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=receipt.get('plan_sha256'):
        return None
    plan=json.loads(raw)
    story=plan.get('story',{})
    brief=plan.get('creative_brief')
    if not isinstance(brief,dict):
        return None
    brief_hash=hashlib.sha256(json.dumps(brief,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    caption=story.get('caption')
    if (not isinstance(caption,str) or not caption.strip() or len(caption)>2200
            or caption!=creative.get('caption') or story.get('series')!=creative.get('series')
            or brief_hash!=creative.get('brief_sha256') or brief_hash!=plan.get('creative_brief_sha256')
            or plan.get('studio',{}).get('reel')!=receipt.get('sha256')
            or plan.get('studio',{}).get('sources')!=receipt.get('sources')
            or not plan.get('shots') or len(plan.get('boundaries',[]))!=len(plan['shots'])-1):
        return None
    return caption


def stage(receipt, video, now, write, plan_path=None):
    graph = receipt.get("graph", {})
    qa = receipt.get("qa", {})
    owner=bool(receipt.get('creative'))
    if owner:
        caption=owner_caption(receipt,plan_path)
        if caption is None:
            return None
    else:
        if not (graph.get("story") is True and qa.get("technical_checks") is True and
                graph.get("review_only") is True and graph.get("studio_plan", {}).get("shots")):
            return None
        # Existing activity episodes do not offer a product or claim a sale.
        if graph.get("series") not in ("The_Hunt", "Morning_Grind") or graph.get("sale_slug"):
            return None
        story=graph["studio_plan"].get("story",{})
        caption=story.get("caption")
        if (story.get("caption_scope")!="activity_only" or story.get("series")!=graph["series"]
                or not isinstance(caption,str) or not caption.strip() or len(caption)>2200):
            return None
    size = video.stat().st_size
    if not 0 < size <= CHUNK * 8:
        return None
    with video.open("rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    if sha != receipt.get("sha256"):
        raise ValueError("MP4 changed")
    streams=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(video)],
                                               stderr=subprocess.PIPE,timeout=60))["streams"]
    pictures=[s for s in streams if s.get('codec_type')=='video']
    sounds=[s for s in streams if s.get('codec_type')=='audio']
    if (len(pictures)!=1 or pictures[0].get("codec_name")!="h264"
            or (pictures[0].get("width"),pictures[0].get("height"))!=(1080,1920)
            or (not owner and len(streams)!=1)
            or (owner and (len(sounds)>1 or len(streams)!=1+len(sounds)
                           or any(s.get('codec_name')!='aac' for s in sounds)))):
        return None
    parts=[]
    with video.open("rb") as f:
        while chunk := f.read(CHUNK):
            write(f"film:{sha}:{len(parts)}",chunk)
            parts.append(hashlib.sha256(chunk).hexdigest())
    return dict(id="film-"+sha,sha=sha,parts=parts,size=size,expires=now+TTL*1000,
                kind="film",caption=caption)


def sync(d):
    now = int(time.time()*1000)
    saved = json.loads(kv("day:films") or b"[]")
    cached = {v["sha"]:v for v in saved if v["expires"]>now+48*3600000}
    dirs = {}
    for folder in ("previews","review"):
        prefix = WORK+"/"+folder+"/"
        for item in json.loads(d.rc("lsjson",d.remote(prefix[:-1]),"--files-only","--hash-type","md5",
                                     "--drive-skip-shortcuts")):
            k = prefix+item["Path"]
            if k in dirs:
                raise ValueError("Duplicate preview filename")
            dirs[k]=item
    d.known=dirs
    films=[]
    rejected=0
    for path in sorted(dirs,key=lambda k:dirs[k]["ModTime"],reverse=True):
        m=re.fullmatch(WORK+r"/review/([a-f0-9]{64}|studio-bundle-[a-f0-9]{64}(?:-review-[0-9]+)?)\.json",path)
        if not m:
            continue
        target=WORK+"/previews/"+m[1]+".mp4"
        if target not in dirs or dirs[target]["Size"]>CHUNK*8:
            continue
        created=datetime.datetime.fromisoformat(dirs[target]["ModTime"].replace("Z","+00:00"))
        if created.timestamp()*1000<now-7*86400000:
            continue
        rec=d.record(path)
        owner=m[1].startswith("studio-bundle-")
        plan_key=WORK+"/previews/"+m[1]+".plan.json"
        if rec.get("md5")!=dirs[target]["Hashes"]["md5"]:
            continue
        if owner:
            if not (rec.get('creative',{}).get('bundle')==m[1].removeprefix("studio-bundle-").split("-review-")[0]
                    and rec.get('review_only') is True and plan_key in dirs):
                continue
        elif not rec.get("graph",{}).get("story"):
            continue
        cached_film=cached.get(rec.get("sha256"))
        if (cached_film and cached_film.get("review")==dirs[path]["Hashes"]["md5"]
                and (not owner or cached_film.get('plan')==dirs[plan_key]["Hashes"]["md5"])):
            film=cached_film
        else:
            try:
                plan_path=d.fetch(plan_key,d.temp/(m[1]+".plan.json")) if owner else None
                film=stage(rec,d.fetch(target,d.temp/(m[1]+".mp4")),now,kv,plan_path)
            except (ValueError,subprocess.SubprocessError,KeyError):
                film=None
        if film:
            film["review"]=dirs[path]["Hashes"]["md5"]
            if owner: film['plan']=dirs[plan_key]["Hashes"]["md5"]
            films.append(film)
        else:
            rejected+=1
        if len(films)>=8:
            break
    if films!=saved:
        kv("day:films", json.dumps(films).encode())
    print(f"Private review cache: {len(films)} eligible review edits, {rejected} unsupported. No approvals written.")


if __name__=="__main__":
    if not os.environ.get("VIDEO_DRIVE_JSON"):
        os.environ["VIDEO_DRIVE_JSON"]=json.dumps(dict(client_id=os.environ["G_ID"].strip(),
            client_secret=os.environ["G_SECRET"].strip(),refresh_token=os.environ["G_TOKEN"].strip()))
    with tempfile.TemporaryDirectory() as tmp:
        sync(Drive(Path(tmp)))
