"""Read private story events, phone indexes, Studio plans and sales. Never publish."""
import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sys
import tempfile
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
PT = ZoneInfo("America/Los_Angeles")
PREFIX = "story-events-"
sys.path.insert(0, str(ROOT / "scripts"))
from video_labels import audit_row  # noqa: E402  (the same review rules Studio applies)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def drive_scan(d):
    """Read metadata only. Reuse the phone job's authentication and inventory."""
    d.inventory()
    out = dict(media={}, indexes=[], plans={}, graphs={}, events=[], unresolved=[], labels={})
    work = "02_INDEXED_VAULT/_pipeline/"
    capture_path = work + "capture-timeline.json"
    if capture_path in d.known:
        out["capture_timeline"] = json.loads(d.rc("cat", d.remote(capture_path)))
    phone = {}
    denied = set()
    decisions = {}
    cfg = work+"capture-source.json"
    if cfg in d.known:
        from video_source import intake_remote
        from video_labels import normalize_rows
        remote=intake_remote(json.loads(d.rc("cat",d.remote(cfg))))
        for item in json.loads(d.rc("lsjson",remote,"--files-only","--hash-type","md5","--drive-skip-shortcuts")):
            name=item["Path"]
            if name.startswith("TF-Intake-Labels-") and name.endswith(".json"):
                if "/" in name or item["Size"]>4_000_000:
                    raise ValueError("Invalid phone labels")
                batch=json.loads(d.rc("cat",remote+name,"--drive-skip-shortcuts"))
                if batch.get("version")!=1:
                    raise ValueError("Unknown phone label version")
                for h,r in normalize_rows(batch["labels"]).items():
                    if r.get("private",True) or r.get("decision","Candidate")!="Candidate" or r.get("candidate_unit"):
                        denied.add(h)
                continue
            md5=item.get("Hashes",{}).get("md5")
            if not md5 or not item.get("ID"):
                continue
            out["media"][item["ID"]]=name
            phone.setdefault(md5,[]).append(item)
    for path, meta in sorted(d.known.items()):
        if not path.endswith(".json"):
            if meta.get("ID"):
                out["media"][meta["ID"]] = Path(path).name
            continue
        if path.endswith("/_index.json"):
            kind = "indexes"
        elif path.startswith(work+"previews/") and path.endswith(".plan.json"):
            if path[:-len(".plan.json")]+".mp4" not in d.known:
                out["unresolved"].append([meta.get("ID"),"missing preview"])
                continue
            kind = "plans"
        elif path.startswith(work+"editorial-notes-"):
            kind = "notes"
        elif path.startswith((work+"labels/v2/",work+"labels/v3/",work+"labels/v4/",work+"labels/attempt-v4/")):
            kind = "decisions"
        elif path.startswith("04_READY_TO_POST/") and path.endswith(".plan.json"):
            kind = "plans"
        elif path.startswith(work+"graphs/"):
            key=Path(path).stem
            if work+"review/"+key+".json" not in d.known and "04_READY_TO_POST/"+key+".mp4" not in d.known:
                continue
            if work+"previews/"+key+".plan.json" in d.known:
                continue
            kind = "graphs"
        elif path.startswith("02_INDEXED_VAULT/_pipeline/media-labels-"):
            kind = "labels"
        elif path.startswith("02_INDEXED_VAULT/_pipeline/" + PREFIX):
            kind = "events"
        else:
            continue
        if meta["Size"] > 4_000_000:
            raise ValueError("Oversize metadata")
        row = json.loads(d.rc("cat", d.remote(path)))
        if kind=="plans" and path.startswith(work+"previews/"):
            prefix=path[:-len(".plan.json")]
            receipt_key=work+"review/"+Path(prefix).name+".json"
            if receipt_key in d.known:
                receipt=json.loads(d.rc("cat",d.remote(receipt_key)))
                if (receipt.get("sha256")!=row.get("studio",{}).get("reel") or
                    (receipt.get("md5") and receipt["md5"]!=d.known[prefix+".mp4"]["Hashes"]["md5"])):
                    out["unresolved"].append([meta.get("ID"),"preview receipt mismatch"])
                    continue
        if kind=="notes":
            denied.update(h for h,n in row.get("notes",{}).items() if n["purpose"]=="exclude_test")
            denied.update(row.get("boundaries",{}).get("exclude",[]))
            continue
        if kind=="decisions":
            decisions.setdefault(Path(path).stem,{})[Path(path).parent.name]=row
            continue
        if kind == "indexes":
            original = d.known.get(row["media"], {})
            aliases=phone.get(row["md5"],[])
            if aliases and original and original.get("Hashes",{}).get("md5")!=row["md5"]:
                denied.add(row["sha256"])
            if aliases:
                from video_timeline import screen_name
                if any(screen_name(r["Path"]) for r in aliases):
                    denied.add(row["sha256"])
                if not original:
                    original=min(aliases,key=lambda r:r["ID"])
                for alias in aliases:
                    if alias["ID"]!=original.get("ID"):
                        out["indexes"].append(dict(row,id=alias["ID"]))
            if not original.get("ID") or original.get("Hashes", {}).get("md5") != row["md5"]:
                out["unresolved"].append([meta.get("ID"),"vault source missing or changed"])
                if original.get("ID"):
                    out.setdefault("quarantine",[]).append(original["ID"])
                continue
            out[kind].append(dict(row, id=original["ID"]))
        elif kind == "labels":
            if row.get("version") != 1:
                raise ValueError("Unknown label version")
            for sha, label in row["labels"].items():
                if out["labels"].setdefault(sha,label) != label:
                    raise ValueError("Conflicting media labels")
        elif kind == "events":
            out[kind].extend(row["events"])
        else:
            out[kind][meta["ID"]] = row
    # Jay 2026-12-15: a valid v4 re-check supersedes only the people/names hold it names
    # (same validation as intake and Studio). Other exclusions above stay in force.
    from video_labels import recheck_state
    index={row["sha256"]:row for row in out["indexes"]}
    cleared=set()
    for h,rows in decisions.items():
        if "v4" in rows or "attempt-v4" in rows:
            earlier=(rows.get("v3") or rows.get("v2") or {}).get("label")
            if earlier is None:
                earlier=index.get(h,{}).get("label")
            if recheck_state(h,rows.get("v4"),earlier,index.get(h,{}).get("sheet_sha256"))=="clear":
                cleared.add(h)
            else:
                denied.add(h)
            continue
        for row in (rows.get("v2"),rows.get("v3")):
            if row is not None and (row.get("source")!=h or row.get("label",{}).get("private",True)):
                denied.add(h)
    for i,row in enumerate(out["indexes"]):
        if row["sha256"] in cleared and row["sha256"] not in denied:
            out["indexes"][i]=dict(row,routing=dict(row["routing"],private=False),
                                   label=decisions[row["sha256"]]["v4"]["label"])
    out["denied"]=sorted(denied)
    # Stills can move from raw intake to the library without changing Drive ID.
    folders = {"Library", "02 Products", "03 Past Finds", "04 Vault & Sold"}
    for root in json.loads(d.rc("lsjson", d.root, "--dirs-only", "--max-depth", "1")):
        folder = root["Path"]
        if folder not in folders:
            continue
        for entry in json.loads(d.rc("lsjson", d.root + folder, "-R", "--files-only")):
            if entry.get("ID"):
                out["media"][entry["ID"]] = entry["Name"]
    return out


def catalog(scan):
    assets = {key: dict(name=name, edits=[]) for key, name in scan["media"].items()}
    by_hash = defaultdict(list)
    unresolved = list(scan.get("unresolved", []))
    for row in scan["indexes"]:
        key = row["id"]
        stamp = row.get("captured")
        when = datetime.fromtimestamp(stamp, PT).isoformat() if stamp else None
        prior = assets[key]
        conflict = "sha256" in prior and prior["sha256"] != row["sha256"]
        private = row["routing"].get("private", False) is not False or bool(prior.get("private")) or conflict
        assets[key].update(captured=when, sha256=row["sha256"], series=row["routing"]["series"],
                           # A private or conflicting index is sticky whatever the scan order (#270).
                           private=private,
                           # Explicit decisions only: a missing privacy field never clears a source.
                           cleared=(row["routing"].get("private") is False and prior.get("cleared", True)
                                    and not private),
                           segments=row.get("segments", []) if row.get("owner_audio") else [])
        by_hash[row["sha256"]].append(key)
    for key in scan.get("quarantine", []):
        if key in assets:
            assets[key]["private"] = True
    for digest, label in scan.get("labels", {}).items():
        for key in label.get("ids", []):
            if key not in assets:
                continue
            asset = assets[key]
            if asset.get("sha256",digest) != digest:
                unresolved.append([key,"source identity conflict"])
                asset["private"] = True
                continue
            asset["sha256"] = digest
            if label.get("private") is not False or label.get("subject") in ("screen","unknown"):
                asset["private"] = True
            elif audit_row(label) is None:
                asset["cleared"] = True              # explicit, digest-matched, fully reviewed public label
            if (label.get("kind")=="photo" and label.get("private") is False and
                    label.get("subject") not in (None,"unknown","screen") and not label.get("candidate_unit")
                    and label.get("evidence_scope")!="illustration_only"):
                asset["original_photo"] = True
            if label.get("windows"):
                asset["ranges"] = label["windows"]
    denied=set(scan.get("denied",()))
    denied.update(a["sha256"] for a in assets.values() if a.get("private") and a.get("sha256"))
    for asset in assets.values():
        if asset.get("sha256") in denied:
            asset["private"]=True
        if asset.get("private"):
            asset["cleared"] = False                 # private, screen, quarantine or conflict always wins
    for plan_id, plan in scan["plans"].items():
        sources = plan.get("studio", {}).get("sources") or plan.get("source_files", {})
        for i, shot in enumerate(plan["shots"]):
            if not shot.get("src"):
                continue
            src = sources.get(shot["src"], {})
            key = src.get("id")
            digest = src.get("original_sha256") or src.get("sha256")
            if key not in assets or not digest or assets[key].get("sha256", digest) != digest:
                unresolved.append([plan_id, i])
                continue
            assets[key]["edits"].append(dict(plan=plan_id, shot=i, start=shot.get("at"),
                                              duration=shot.get("dur"), source_sha256=digest))
    for graph_id, graph in scan["graphs"].items():
        for i, scene in enumerate(graph["scenes"]):
            matches = list(dict.fromkeys(by_hash[scene["sha256"]]))
            source_ids=graph.get("source_ids") or []
            if i<len(source_ids) and source_ids[i] in matches:
                matches=[source_ids[i]]
            if len(matches) != 1:
                unresolved.append([graph_id, i])
                continue
            assets[matches[0]]["edits"].append(dict(graph=graph_id, scene=i,
                start_frame=scene["source_frame"], frames=scene["frames"]))
    return assets, unresolved


def inventory(unit, sales, overrides, holds, active, posted, today):
    slug, ebay = unit.get("slug"), unit.get("ebay")
    if not slug:
        return dict(status="unlinked", receipts={})
    matches = [s for s in sales if s.get("slug") == slug]
    override = next((overrides[k] for k in (slug, ebay) if k and k in overrides), None)
    receipts = {k: {field: posted[k][field] for field in ("media_id", "fb_id")
                    if posted[k].get(field)}
                for k in (slug, "sold-" + slug, "sold-prices-" + slug, "treasure-" + slug) if k in posted}
    result = dict(receipts={k: v for k, v in receipts.items() if v}, status="unknown")
    if override is not None or matches:
        result["status"] = "sold"
        if len(matches) == 1 and matches[0].get("date") and date.fromisoformat(matches[0]["date"]) <= today:
            result["sale"] = {k: matches[0][k] for k in ("date", "price", "shipping", "where")
                              if matches[0].get(k) is not None}
        elif override and not matches and override.get("soldAt"):
            result["sale"] = {"date": override["soldAt"]}
    elif ebay in holds:
        result["status"] = "hold"
    elif slug in active:
        result["status"] = "available"
    return result


def first_look(uid, unit, assets, evidence, posted, active, sales, holds, overrides, platforms, today):
    """Private classification only. No listing creation, publication or inventory writes."""
    slug = unit.get("slug") or uid
    ebay = unit.get("ebay")
    keys = {uid, slug}
    receipt = "first-look-" + uid
    result = dict(id=receipt, subject=uid, content_type="the_shop", purpose="first_look",
                  stage="hold", sources=[])
    photos = [k for k in unit["product"] if assets[k].get("original_photo")
              and not assets[k].get("private") and not assets[k].get("ranges")]
    price = evidence.get("asking_cents")
    records = [row for key in keys for row in platforms.get(key, {}).values()]
    if (unit["status"] in ("hold","sold") or ebay in holds or keys.intersection(overrides)
            or (ebay and ebay in overrides) or any(s.get("slug") in keys for s in sales)):
        return dict(result,reason="sold or held")
    if (keys.intersection(active) or ebay or any(
            r.get("status") not in ("not_posted","draft") or r.get("postedAt") or r.get("listingId")
            for r in records)):
        return dict(result,reason="listing history or unresolved status")
    if posted is None or any(k in posted for k in [receipt,*keys]) or unit["receipts"]:
        return dict(result,reason="prior exposure or missing social history")
    if not photos:
        return dict(result,reason="missing item-specific original photo")
    if type(price) is not int or price <= 0:
        return dict(result,reason="missing asking price")
    if (evidence.get("checked_on") != today.isoformat() or not evidence.get("source")
            or not all(evidence.get(flag) is True for flag in
                       ("available","never_listed","first_social_look","eligible","open_to_inquiries"))):
        return dict(result,reason="missing current availability or first-look evidence")
    return dict(result,stage="review",sources=photos,asking_cents=price,
                call_to_action="Message me before I list it.")


def build(scan, events, today, bible, *, sales=(), overrides=None, holds=(), active=(), posted=None,
          platforms=None):
    from capture_context import records
    assets, unresolved = catalog(scan)
    captures = [r for r in records(scan.get("capture_timeline", {})) if r["day"] <= today.isoformat()]
    by_id = {r["id"]: r for r in captures}
    for ident, asset in assets.items():
        row = by_id.get(ident)
        if not row:
            continue
        if asset.get("sha256") and asset["sha256"] != row["sha"]:
            unresolved.append([ident, "capture identity conflict"])
            asset.update(private=True, cleared=False)
        elif asset.get("sha256") == row["sha"]:
            asset["captured"] = datetime.fromtimestamp(row["captured"], PT).isoformat()
    start = today - timedelta(days=6)
    timeline, units, ownership, links = {}, {}, {}, {}
    days, arcs, suggestions = defaultdict(list), defaultdict(list), []
    for e in events:
        key = e["id"]
        if key in timeline and timeline[key] != e:
            raise ValueError("Conflicting event ID")
        if not e.get("evidence") or not e.get("story"):
            raise ValueError("Missing event evidence or story")
        if date.fromisoformat(e["date"]) <= today:
            timeline[key] = e
    for key, e in sorted(timeline.items(), key=lambda pair: (pair[1]["date"], pair[0])):
        days[e["date"]].append(key)
        arcs[e["story"]].append(key)
        if e.get("arc"):
            arcs[e["arc"]].append(key)
        for ref in e.get("media", []):
            asset = assets.get(ref["id"])
            capture = by_id.get(ref["id"])
            if capture and ref.get("sha256", capture["sha"]) != capture["sha"]:
                raise ValueError("Event capture identity conflict")
            if asset is None or asset.get("private"):
                unresolved.append([key, ref["id"]])
                continue
            asset.setdefault("events", []).append(key)
            if ref.get("captured"):
                if asset.get("captured") and asset["captured"] != ref["captured"]:
                    raise ValueError("Conflicting capture time")
                asset["captured"] = ref["captured"]
            if ref["role"] == "candidate":
                suggestions.append(dict(event=key, source=ref["id"], unit=ref.get("unit")))
            if ref["role"] not in ("product", "context", "research", "archive", "candidate", "edit"):
                raise ValueError("Unsupported source role")
            if ref["role"] in ("product", "research", "candidate") and ref.get("unit") not in e.get("units", {}):
                raise ValueError("Unbound item reference")
            if ref["role"] == "product":
                uid = ref["unit"]
                if ownership.setdefault(asset.get("sha256",ref["id"]), uid) != uid:
                    raise ValueError("Product detail cannot identify two units")
        for uid, fields in e.get("units", {}).items():
            unit = units.setdefault(uid, dict(events=[], context=[], product=[], research=[]))
            for field in ("name", "slug", "ebay", "paid_cents"):
                if field in fields and unit.setdefault(field, fields[field]) != fields[field]:
                    raise ValueError("Conflicting unit identity or cost")
                if field in ("slug", "ebay") and unit.get(field):
                    if links.setdefault((field, unit[field]), uid) != uid:
                        raise ValueError("Shared listing requires unit reconciliation")
            if fields.get("paid_cents") is not None:
                unit.setdefault("acquired",e["date"])
            if "first_look" in fields:
                unit["first_look"] = fields["first_look"]
            unit["events"].append(key)
            for ref in e.get("media", []):
                role, source = ref["role"], ref["id"]
                if source not in assets or assets[source].get("private"):
                    continue
                if role == "context" or (role in ("product", "research") and ref.get("unit") == uid):
                    if source not in unit[role]:
                        unit[role].append(source)
    week = [key for day in days if start <= date.fromisoformat(day) <= today for key in days[day]]
    outputs = []

    def route(key, content, fmt, payoff, sources, series=None, plot=None, reason=None):
        if series:
            rule = bible["series"][series]
            content, plot = rule["content_type"], rule["plot_id"]
        if (content not in bible["content_types"] or plot not in bible["plots"]
                or fmt not in bible["formats"] or payoff not in bible["payoffs"]):
            raise ValueError("Unknown Story Bible route")
        outputs.append(dict(subject=key, content_type=content, series=series, plot_id=plot,
                            format=fmt, viewer_payoff=payoff, sources=sources,
                            stage="hold" if reason else "review", reason=reason))

    for key in week:
        e = timeline[key]
        if e.get("route"):
            refs = [r["id"] for r in e.get("media", []) if r["role"] in ("context", "archive", "product")
                    and r["id"] in assets and not assets[r["id"]].get("private")]
            route(key, sources=refs, reason=None if refs else "missing visuals", **e["route"])
    if len({timeline[k]["date"] for k in week}) > 1:
        # A recap can draw on multiple events. Keep archive and comparison shots separate.
        recap = list(dict.fromkeys(r["id"] for k in week for r in timeline[k].get("media", [])
                                   if r["role"] == "context" and r["id"] in assets
                                   and not assets[r["id"]].get("private")))
        route("week/" + today.isoformat(), "behind_the_scenes", "Reel", "come_back",
              recap, plot="shop_vs_hunt", reason=None if recap else "missing week footage")
    previews = []
    for uid, u in units.items():
        u.update(inventory(u, sales, overrides or {}, holds, active, posted or {}, today))
        slug = u.get("slug", "")
        detail = u["product"]
        if u.get("first_look") and u["status"] != "available":
            previews.append(first_look(uid,u,assets,u["first_look"],posted,active,sales,holds,
                                       overrides or {},platforms or {},today))
        # Data from a rendered edit never supplies identity or transaction evidence.
        if u.get("paid_cents") is not None and detail:
            reason = ("outside window" if not start <= date.fromisoformat(u["acquired"]) <= today else
                      "already sold" if u["status"] == "sold" else
                      "already posted" if u["receipts"] else
                      "missing posting history" if posted is None else
                      "check current status" if u["status"] != "available" else None)
            route(uid, None, "Reel", "watch", detail + u["context"], "Treasure_Acquired", reason=reason)
        if u["status"] == "sold":
            sale = u.get("sale", {})
            in_week = sale.get("date") and start <= date.fromisoformat(sale["date"]) <= today
            if in_week:
                week.append("sale/" + uid)
            reason = ("outside window" if sale.get("date") and not in_week else
                      "already posted" if "sold-" + slug in u["receipts"] else
                      "missing posting history" if posted is None else
                      "verify transaction" if not sale or sale.get("price") is None else
                      "missing product detail" if not detail else None)
            route(uid, None, "Reel", "come_back", detail + u["context"], "What_Sold", reason=reason)
        else:
            reason = (u["status"] if u["status"] != "available" else
                      "already posted" if slug in u["receipts"] or "sold-prices-" + slug in u["receipts"] else
                      "missing product detail" if not detail else None)
            route(uid, "the_shop", "Carousel", "save", detail, plot="shop_vs_hunt", reason=reason or ("missing posting history" if posted is None else None))
        if u["research"]:
            route(uid, "id_and_value", "Guide", "save", detail, plot="what_jason_saw",
                  reason="review identification and sold evidence")
    # Show new footage that needs a story decision without treating a whole day as one item.
    pending = defaultdict(list)
    for source, a in assets.items():
        if a.get("events") or a.get("private") or "series" not in a:
            continue
        day = (a.get("captured") or "undated")[:10]
        if day == "undated" or start.isoformat() <= day <= today.isoformat():
            pending[day].append(source)
    return dict(capture_records=captures, previews=previews, as_of=today.isoformat(), since=start.isoformat(), days=days, stories=arcs, pending=pending,
                events=timeline, units=units, week=week, outputs=outputs, assets=assets,
                candidate_links=suggestions, unresolved=unresolved, publication_log_supplied=posted is not None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    origin = parser.add_mutually_exclusive_group(required=True)
    origin.add_argument("--scan", type=Path)
    origin.add_argument("--drive", action="store_true")
    parser.add_argument("--timeline", type=Path, help="Capture timeline for a saved scan")
    parser.add_argument("--events", type=Path, action="append", default=[])
    parser.add_argument("--as-of", type=date.fromisoformat, default=datetime.now(PT).date())
    parser.add_argument("--feed", type=Path, help="Freshly built local-feed.json")
    parser.add_argument("--posted", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.drive:
        sys.path.insert(0, str(ROOT / "scripts"))
        from video_intake import Drive
        with tempfile.TemporaryDirectory() as tmp:
            scan = drive_scan(Drive(Path(tmp)))
    else:
        scan = read(args.scan)
        if args.timeline:
            scan["capture_timeline"] = read(args.timeline)
    if not scan.get("capture_timeline", {}).get("files"):
        parser.error("History requires capture-timeline.json in the Drive inventory or scan.capture_timeline")
    data = ROOT / "src/data"
    events = scan.get("events", []) + [e for path in args.events for e in read(path)["events"]]
    feed = read(args.feed)["items"] if args.feed else []
    posted = args.posted or data / "posted.json"
    result = build(scan, events, args.as_of, read(ROOT / "config/story_bible.json"),
                   sales=read(data / "recent-sales.json")["sales"],
                   overrides=read(data / "sold-overrides.json")["items"],
                   holds=read(data / "availability-holds.json")["itemIds"],
                   active={item["slug"] for item in feed},
                   platforms=read(data / "platform-listings.json")["items"],
                   posted=read(posted) if posted.exists() else None)
    if args.out.resolve().is_relative_to(ROOT) and (ROOT / ".git").exists():
        parser.error("Choose a private output outside the checkout")
    with args.out.open("x", encoding="utf8") as output:
        json.dump(result, output, ensure_ascii=False, sort_keys=True, indent=2)


if __name__ == "__main__":
    main()
