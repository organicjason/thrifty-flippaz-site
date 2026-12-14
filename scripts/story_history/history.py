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


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def drive_scan(d):
    """Read metadata only. Reuse the phone job's authentication and inventory."""
    d.inventory()
    out = dict(media={}, indexes=[], plans={}, graphs={}, events=[])
    for path, meta in sorted(d.known.items()):
        if not path.endswith(".json"):
            if meta.get("ID"):
                out["media"][meta["ID"]] = Path(path).name
            continue
        if path.endswith("/_index.json"):
            kind = "indexes"
        elif path.startswith("04_READY_TO_POST/") and path.endswith(".plan.json"):
            kind = "plans"
        elif path.startswith("02_INDEXED_VAULT/_pipeline/graphs/"):
            kind = "graphs"
        elif path.startswith("02_INDEXED_VAULT/_pipeline/" + PREFIX):
            kind = "events"
        else:
            continue
        if meta["Size"] > 4_000_000:
            raise ValueError("Oversize metadata")
        row = json.loads(d.rc("cat", d.remote(path)))
        if kind == "indexes":
            original = d.known.get(row["media"], {})
            if original.get("Hashes", {}).get("md5") != row["md5"]:
                raise ValueError("Vault source missing or changed")
            out[kind].append(dict(row, id=original["ID"]))
        elif kind == "events":
            out[kind].extend(row["events"])
        else:
            out[kind][meta["ID"]] = row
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
    unresolved = []
    for row in scan["indexes"]:
        key = row["id"]
        stamp = row.get("captured")
        when = datetime.fromtimestamp(stamp, PT).isoformat() if stamp else None
        assets[key].update(captured=when, sha256=row["sha256"], series=row["routing"]["series"],
                           private=row["routing"].get("private", False),
                           segments=row.get("segments", []) if row.get("owner_audio") else [])
        by_hash[row["sha256"]].append(key)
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
            matches = by_hash[scene["sha256"]]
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
                for k in (slug, "sold-" + slug, "sold-prices-" + slug) if k in posted}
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


def build(scan, events, today, bible, *, sales=(), overrides=None, holds=(), active=(), posted=None):
    assets, unresolved = catalog(scan)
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
                if ownership.setdefault(ref["id"], uid) != uid:
                    raise ValueError("Product detail cannot identify two units")
        for uid, fields in e.get("units", {}).items():
            unit = units.setdefault(uid, dict(events=[], context=[], product=[], research=[]))
            for field in ("name", "slug", "ebay", "paid_cents"):
                if field in fields and unit.setdefault(field, fields[field]) != fields[field]:
                    raise ValueError("Conflicting unit identity or cost")
                if field in ("slug", "ebay") and unit.get(field):
                    if links.setdefault((field, unit[field]), uid) != uid:
                        raise ValueError("Shared listing requires unit reconciliation")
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
    for uid, u in units.items():
        u.update(inventory(u, sales, overrides or {}, holds, active, posted or {}, today))
        slug = u.get("slug", "")
        detail = u["product"]
        # Data from a rendered edit never supplies identity or transaction evidence.
        if u.get("paid_cents") is not None and detail:
            route(uid, None, "Reel", "watch", detail + u["context"], "Treasure_Acquired",
                  reason="check current status" if u["status"] in ("unlinked", "unknown", "hold") else None)
        if u["status"] == "sold":
            sale = u.get("sale", {})
            if sale.get("date") and start <= date.fromisoformat(sale["date"]) <= today:
                week.append("sale/" + uid)
            reason = ("already posted" if "sold-" + slug in u["receipts"] else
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
    return dict(as_of=today.isoformat(), since=start.isoformat(), days=days, stories=arcs, pending=pending,
                events=timeline, units=units, week=week, outputs=outputs, assets=assets,
                candidate_links=suggestions, unresolved=unresolved, publication_log_supplied=posted is not None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    origin = parser.add_mutually_exclusive_group(required=True)
    origin.add_argument("--scan", type=Path)
    origin.add_argument("--drive", action="store_true")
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
    data = ROOT / "src/data"
    events = scan.get("events", []) + [e for path in args.events for e in read(path)["events"]]
    feed = read(args.feed)["items"] if args.feed else []
    posted = args.posted or data / "posted.json"
    result = build(scan, events, args.as_of, read(ROOT / "config/story_bible.json"),
                   sales=read(data / "recent-sales.json")["sales"],
                   overrides=read(data / "sold-overrides.json")["items"],
                   holds=read(data / "availability-holds.json")["itemIds"],
                   active={item["slug"] for item in feed},
                   posted=read(posted) if posted.exists() else None)
    if args.out.resolve().is_relative_to(ROOT) and (ROOT / ".git").exists():
        parser.error("Choose a private output outside the checkout")
    with args.out.open("x", encoding="utf8") as output:
        json.dump(result, output, ensure_ascii=False, sort_keys=True, indent=2)


if __name__ == "__main__":
    main()
