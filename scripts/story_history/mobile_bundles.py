"""Private camera-roll bundles: capture order, owner context, existing Studio bridge.

No publication, file movement, identity promotion, model call, or source clearance.
The owner UI reads an immutable sheet; the next importer rebuilds current history
before creating a Studio request. Original screenshots can inform a brief but
never become cleared video by membership in a bundle.
"""
import argparse
import hashlib
import json
import math
import re
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PT = ZoneInfo("America/Los_Angeles")
SHA = re.compile(r"^[a-f0-9]{64}$")
ID = re.compile(r"^[A-Za-z0-9_-]{20,}$")
KINDS = {"video", "photo", "screenshot"}


def digest(value):
    # The browser and importer use this exact array encoding for receipts.
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def capture_order(row):
    """Chronological camera capture time; known camera sequence breaks a tie.
    Never use Drive creation/import/modified times. Unknown sequence stays visible.
    """
    name = row.get("source_name") or ""
    match = re.fullmatch(r"(?:IMG|DSC)[_-]?(\d+)(?:\.[A-Za-z0-9]+)?", name, re.I)
    sequence = row.get("camera_order")
    if type(sequence) is not int:
        sequence = int(match.group(1)) if match else None
    return (row["captured"], sequence is None, sequence if sequence is not None else 0, row["sha"])


def make_sheet(timeline, memory, day, live_ids=None, filenames=None):
    """Use the existing capture-timeline, not an upload-based folder listing.

    The day-memory can add library captures unavailable in the last intake
    timeline. Only a known live alias is eligible for a tile. Unlabeled media
    remains on the owner's grid; clearance is an independent later decision.
    """
    date.fromisoformat(day)
    labels = memory.get("labels", {})
    rows, undated = {}, set()

    def add(key, sha, capture, kind, basis, camera_order=None):
        if not isinstance(key, str) or not ID.fullmatch(key) or not isinstance(sha,str) or not SHA.fullmatch(sha):
            return
        if live_ids is not None and key not in live_ids:
            return
        if kind not in KINDS:
            return
        if (type(capture) not in (int,float) or not math.isfinite(capture)
                or capture <= 0 or basis in ("undated", "upload_time", "modified_time")):
            undated.add(sha)
            return
        if datetime.fromtimestamp(capture,PT).date().isoformat() != day:
            return
        label = labels.get(sha, {})
        source_name = label.get("source_name") or (filenames or {}).get(key)
        record = dict(sha=sha, id=key, captured=capture, kind=kind,
                      basis=basis or "capture", source_name=source_name if isinstance(source_name,str) else "",
                      camera_order=camera_order if type(camera_order) is int else None)
        prior=rows.get(sha)
        if prior is None:
            rows[sha]=record
        elif prior["captured"] != capture:
            # A conflicting alias cannot reorder the camera roll. Primary timeline wins;
            # surface ambiguity instead of pretending both timestamps are reliable.
            prior["capture_conflict"]=True

    for key,r in timeline.get("files",{}).items():
        add(key,r.get("sha256"),r.get("captured"),r.get("kind"),r.get("basis"),r.get("camera_order"))
    for sha,row in labels.items():
        if sha in rows:
            continue
        for key in row.get("ids",[]):
            add(key,sha,row.get("captured"),row.get("kind"),row.get("time_basis"),row.get("camera_order"))
    ordered=sorted(rows.values(),key=capture_order)
    for i,row in enumerate(ordered):
        row["number"]=i+1
        row["time"]=datetime.fromtimestamp(row["captured"],PT).strftime("%-I:%M:%S %p")
        same=[x for x in ordered if x["captured"]==row["captured"]]
        # Distinguish exact sequence from a timestamp tie lacking device order.
        row["order_uncertain"]=(bool(row.get("capture_conflict")) or row["basis"]=="export" or
            (len(same)>1 and (any(capture_order(x)[1] for x in same) or
             len({capture_order(x)[2] for x in same})!=len(same))))
    revision=digest([day,[[r["sha"],r["id"],r["captured"],r["kind"],r["number"]] for r in ordered]])
    return dict(version=1,date=day,revision=revision,rows=ordered,undated=len(undated-set(rows)))


def confirm(sheet, selected, note):
    """Canonical owner receipt; selected order in the sheet, not tap order."""
    if not isinstance(selected,list) or not selected or not all(isinstance(s,str) and SHA.fullmatch(s) for s in selected):
        raise ValueError("Select original media")
    if len(set(selected))!=len(selected):
        raise ValueError("Duplicate original")
    if not isinstance(note,str) or not 0<len(note.strip())<=2000:
        raise ValueError("Add a short story note")
    note=note.strip()
    rows=[r for r in sheet["rows"] if r["sha"] in set(selected)]
    if len(rows)!=len(selected):
        raise ValueError("Refresh the camera roll")
    ordered=[r["sha"] for r in rows]
    data=[sheet["date"],sheet["revision"],ordered,note]
    return dict(version=1,id=digest(data),date=sheet["date"],revision=sheet["revision"],selected=ordered,note=note)


def event_batch(sheet, receipt, live_ids):
    """Revalidate exact selection and live originals before a private event write.

    No units, prices, purchases, sales, route, approval or inferred facts are
    created. Selected screenshots remain recorded in the context but normal
    history clearance decides whether any asset may be staged.
    """
    expected=confirm(sheet,receipt.get("selected"),receipt.get("note"))
    if expected!=receipt:
        raise ValueError("Bundle receipt changed")
    rows=[r for r in sheet["rows"] if r["sha"] in set(receipt["selected"])]
    if any(r["id"] not in live_ids for r in rows):
        raise ValueError("Source no longer in current library")
    key="bundle-"+receipt["id"]
    event=dict(id=key,story=key,arc="owner-bundle",date=receipt["date"],summary=receipt["note"],
               evidence="Owner confirmed media grouping and story note",
               media=[dict(id=r["id"],role="context",kind=r["kind"],sha256=r["sha"]) for r in rows])
    # Positive examples are chronological, source-bound, and support future
    # suggestions. They are memory, not automatic identity or permission.
    example=dict(id=receipt["id"],sequence=[r["kind"] for r in rows],
                 gaps=[round(b["captured"]-a["captured"],3) for a,b in zip(rows,rows[1:])],
                 sources=[r["sha"] for r in rows],note=receipt["note"])
    return dict(events=[event],bundle=receipt,pattern=example)


def prepare_request(history, event):
    """Use the existing Story History → Studio bridge. Never dispatch it."""
    from studio_request import request
    key=event["id"]
    if history.get("events",{}).get(key)!=event:
        raise ValueError("Rebuild history with the confirmed event first")
    output=dict(subject=key,format="Reel",stage="review",
                sources=[m["id"] for m in event["media"]], owner_bundle=True)
    return request(history,output)


def checked_review(row):
    """Private preview display constraints, not a shot list or global clearance."""
    if not isinstance(row,dict) or row.get('reviewed') is not True or row.get('scope')!='owner-private-preview' or row.get('use') not in ('buyer_message','account_check','inspection'):
        raise ValueError('Missing owner-preview source safety review')
    if not isinstance(row.get('description'),str) or not row['description'].strip():
        raise ValueError('Missing observed source description')
    windows=row.get('windows')
    if not isinstance(windows,list) or not windows: raise ValueError('Missing safe source windows')
    last=0
    for w in windows:
        if type(w.get('start')) not in (int,float) or type(w.get('end')) not in (int,float) or not last<=w['start']<w['end'] or w.get('use')!=row['use'] or w.get('evergreen') is not False:
            raise ValueError('Invalid safe source window')
        last=w['end']
    return row


def project_index(memory, timeline, digests, memory_key=None):
    """A source-bound projection of the existing private indexes, not a second index.
    No unrelated source pixels, private text, Drive IDs or GPS cell tokens go to Studio.
    The immutable memory key and timeline checksum retain the complete upstream record.
    """
    def sha(value):
        return hashlib.sha256(json.dumps(value,sort_keys=True,allow_nan=False).encode()).hexdigest()
    memory_hash=sha(memory) if memory else None
    timeline_hash=sha(timeline) if timeline else None
    if memory_key and memory_hash!=Path(memory_key).stem:
        raise ValueError('Day-memory snapshot hash mismatch')
    captures={}
    for row in timeline.get('files',{}).values():
        h=row.get('sha256')
        if h not in digests: continue
        safe={k:row[k] for k in ('captured','basis','kind','camera_order','capture_day','metadata') if k in row}
        # Metadata from the existing timeline may contain location or device IDs;
        # retain only explicit media geometry/codec/orientation fields.
        if 'metadata' in safe:
            safe['metadata']={k:v for k,v in safe['metadata'].items() if k in ('width','height','fps','duration','codec','rotation','color_space','color_transfer','color_primaries','orientation')}
        safe['location_token_available']=bool(row.get('cells'))
        if h in captures and captures[h]!=safe:
            # Alias disagreement never becomes a guessed time or place.
            captures[h]={'status':'alias_conflict'}
        else: captures[h]=safe
    groups={h:{'day':day,'outing_start':g['start'],'outing_end':g['end']}
            for day,items in timeline.get('days',{}).items() for g in items for h in g['sources'] if h in digests}
    said=memory.get('transcripts',{})
    outing={h:g['sources'] for items in timeline.get('days',{}).values() for g in items for h in g['sources'] if h in digests}
    clock={r['sha256']:r['captured'] for r in timeline.get('files',{}).values() if r.get('sha256') and r.get('captured')}
    def nearby(h):
        """What was said in the other clips from the same outing, closest first: context, not footage."""
        others=sorted((o for o in set(outing.get(h,[]))-{h} if said.get(o,{}).get('segments') and o in clock and h in clock),
                      key=lambda o:(abs(clock[o]-clock[h]),o))
        return [dict(minutes_away=round((clock[o]-clock[h])/60),text=s['text']) for o in others for s in said[o]['segments']][:12]
    idx=memory.get('moment_index',{})
    nodes=idx.get('moments',{})
    by_source=idx.get('by',{}).get('source',{})
    labels=memory.get('labels',{})
    out={}
    for h in digests:
        row=labels.get(h,{})
        entry=dict(source_sha256=h,memory_reference=('day-memory/'+Path(memory_key).name) if memory_key else None,
                   memory_sha256=memory_hash,timeline_sha256=timeline_hash,
                   capture=captures.get(h,{'status':'not_indexed'}),chronology=groups.get(h),
                   status='indexed' if row else 'not_indexed',moments=[],context_leads=[],
                   coverage=idx.get('retention',{}).get(h,{'status':'not_indexed'}),
                   # Said on camera. An unsure picture label never hides it.
                   transcript=said.get(h,{'status':'not_transcribed','segments':[]}),said_nearby=nearby(h))
        hint=memory.get('chapter_hints',{}).get(h,{})
        ref=hint.get('note_ref',{})
        if row.get('private') is False and ref.get('scope')=='private_grouping_hint' and re.fullmatch('[a-f0-9]{64}',ref.get('sha256','')):
            # Keep meaning (chapter and grouping relation), not the private Drive ID
            # or raw note in the model-facing projection. Owner batch notes remain distinct.
            entry['chapter_context']={k:hint[k] for k in ('chapter','since','item','suggest','hunt','lead') if k in hint}
            entry['chapter_context']['note_ref']={'sha256':ref['sha256'],'scope':ref['scope']}
        # Match relationships are leads, not clearance. Private source nodes stay in
        # the referenced memory, not in the editorial packet.
        if row.get('private') is False:
            entry['source_tags']={k:row[k] for k in ('subject','use','objects','place','session','thread','confirmed_unit','candidate_unit','sale_slug','sequence','edit_history','captured','duration') if k in row}
            for key in by_source.get(h,[]):
                n=nodes.get(key,{})
                if n.get('source')!=h: raise ValueError('Moment index source reference mismatch')
                target='context_leads' if n.get('scope')=='context_only' else 'moments'
                # No raw text from context-only nodes; link IDs are safe opaque references.
                item={k:n[k] for k in ('start_ms','end_ms','use','scope','retain','tags') if k in n}
                item['moment_id']=key
                if target=='moments' and n.get('evidence') is not None:item['evidence']=n['evidence']
                entry[target].append(item)
            # Related visual source IDs only when that source is independently non-private.
            entry['visual_candidates']=[c for c in memory.get('candidates',[]) if h in c.get('sources',[]) and all(labels.get(x,{}).get('private') is False for x in c['sources'])]
            entry['cut_target']=memory.get('cut_targets',{}).get(h)
            units={u for m in entry['moments'] for u in m.get('tags',{}).get('unit',[])}
            entry['confirmed_sales']={u:memory.get('sales',{})[u] for u in units if u in memory.get('sales',{})}
        else: entry['status']='restricted' if row else 'not_indexed'
        out[h]=entry
    return out


def project_report(memory, digests, reviews=None, timeline=None, memory_key=None):
    """Project the actual existing moment-index report onto the exact selected originals.

    Untied reference leads, unverified speech and private source pixels are not facts.
    This is editorial context only; Studio still validates every chosen window.
    """
    idx=memory.get("moment_index",{})
    nodes=idx.get("moments",{})
    index=idx.get("by",{}).get("source",{})
    labels=memory.get("labels",{})
    report={}
    for sha in digests:
        review=(reviews or {}).get(sha)
        row=labels.get(sha,{})
        moments=[]
        for key in index.get(sha,[]):
            node=nodes.get(key,{})
            if node.get("source")!=sha or node.get("scope")=="context_only":
                continue
            moments.append({k:node[k] for k in ("start_ms","end_ms","use","scope","evidence") if k in node})
        if review is not None:
            review=checked_review(review)
            # Keep existing semantic moments inside the exact approved display windows.
            # A display review does not erase the footage's analyzed content.
            safe=[]
            for m in moments:
                if type(m.get("start_ms")) not in (int,float) or type(m.get("end_ms")) not in (int,float):
                    continue
                for w in review["windows"]:
                    a=max(m["start_ms"],round(w["start"]*1000))
                    b=min(m["end_ms"],round(w["end"]*1000))
                    if a<b:
                        safe.append(dict(m,start_ms=a,end_ms=b,use=w["use"],indexed_use=m["use"]))
            report[sha]=dict(description=review["description"],
                objects=row.get("objects",[]) if row.get("private") is False else [],
                moments=sorted(safe,key=lambda m:m["start_ms"]),owner_review=review,
                analysis_state="Approved source windows; existing indexed moments retained when available")
            continue
        if row and row.get("kind")=="video" and not row.get("description") and not row.get("subject"):
            # The picture model never named it. That is not a privacy decision: the current eligibility check
            # downstream still refuses a real hold. Use what Jay said, or say plainly that it has no name.
            said=" ".join(s["text"] for s in memory.get("transcripts",{}).get(sha,{}).get("segments",[]))
            report[sha]=dict(description=("Said while filming: "+said)[:600] if said else "Not named yet. Use the frames and measurements.",
                             objects=[],moments=[],analysis_state="Not named from the picture; words and measurements only")
            continue
        if not row or row.get("private") is not False or not isinstance(row.get("description"),str):
            raise ValueError("Selected original awaits its analyzed report")
        if not moments:
            raise ValueError("Selected original awaits its moment index")
        report[sha]=dict(description=row["description"],objects=row.get("objects",[]),
                         moments=sorted(moments,key=lambda n:(n["start_ms"],n.get("end_ms") or 0,n["use"])))
    if timeline is not None:
        indexed=project_index(memory,timeline,digests,memory_key)
        for h in report:report[h]['indexed_context']=indexed[h]
    return report


def attempt_path(event_id):
    """Private immutable consumption receipt; not a publishable review receipt."""
    if not isinstance(event_id, str) or not re.fullmatch(r"bundle-[a-f0-9]{64}", event_id):
        raise ValueError("Invalid owner bundle identity")
    return f"review/studio-{event_id}.attempt.json"


def next_request(history, paths):
    """Consume confirmed events, oldest first. A complete or interrupted delivery is never re-rendered automatically."""
    held=0
    for event in sorted(history["events"].values(), key=lambda e:(e["date"],e["id"])):
        ident=event["id"]
        if event.get("arc")!="owner-bundle" or not ident.startswith("bundle-") or not SHA.fullmatch(ident[7:]):
            continue
        name="studio-"+ident
        artifacts={f"previews/{name}.mp4",f"previews/{name}.plan.json",f"review/{name}.json"}
        present=artifacts & paths
        if present or attempt_path(ident) in paths:
            held+=int(present!=artifacts)
            continue
        body,reason=prepare_request(history,event)
        if not reason:
            return body,held
        held+=1
    return None,held


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--timeline",type=Path,required=True)
    p.add_argument("--memory",type=Path,required=True)
    p.add_argument("--date",required=True)
    p.add_argument("--live-ids",type=Path,required=True,help="Current private library ID list")
    p.add_argument("--out",type=Path,required=True,help="Private sheet destination outside the repository")
    a=p.parse_args()
    root=Path(__file__).resolve().parents[2]
    if a.out.resolve().is_relative_to(root):
        p.error("Keep source IDs and media outside the repository")
    sheet=make_sheet(json.loads(a.timeline.read_text()),json.loads(a.memory.read_text()),
                     a.date,set(json.loads(a.live_ids.read_text())))
    import os
    with os.fdopen(os.open(a.out,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w") as f:
        json.dump(sheet,f,separators=(",",":"))
    print(json.dumps(dict(date=sheet["date"],captures=len(sheet["rows"]),
                          uncertain_order=sum(r["order_uncertain"] for r in sheet["rows"]))))
if __name__=="__main__":
    main()

