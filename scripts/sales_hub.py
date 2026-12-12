#!/usr/bin/env python3
"""Build the Thrifty Flippaz regional sale intelligence dataset.

The collector is deliberately permission-aware. It reads checked-in/manual JSON,
authorized email alerts, and RSS/JSON feeds explicitly marked as automation-safe.
It never drives a browser, bypasses a login, or publishes the result.
"""

from __future__ import annotations

import argparse
import email
import hashlib
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from email import policy
from pathlib import Path
from typing import Any, Iterable


CORE_ZONES = {
    "santa-cruz-westside": ["westside", "west side"],
    "santa-cruz-eastside": ["eastside", "east side", "seabright", "beach flats"],
    "live-oak": ["live oak"],
    "capitola": ["capitola"],
    "soquel": ["soquel"],
    "aptos": ["aptos", "seacliff", "rio del mar"],
    "la-selva-beach": ["la selva"],
    "watsonville": ["watsonville", "freedom", "corralitos"],
    "scotts-valley": ["scotts valley"],
    "san-lorenzo-valley": ["felton", "ben lomond", "boulder creek", "san lorenzo valley", "slv"],
    "north-coast": ["davenport", "bonny doon", "highway 1", "north coast"],
    "santa-cruz-other": ["santa cruz", "downtown santa cruz"],
}

SOUTH_BAY_ZONES = {
    "san-jose": ["san jose"],
    "campbell": ["campbell"],
    "los-gatos": ["los gatos"],
    "saratoga": ["saratoga"],
    "santa-clara": ["santa clara"],
    "morgan-hill": ["morgan hill"],
    "gilroy": ["gilroy"],
}

OVERFLOW_ZONES = {
    "hollister": ["hollister"],
    "salinas": ["salinas"],
    "monterey": ["monterey", "seaside", "marina", "pacific grove", "carmel"],
}

HIGH_VALUE_TAGS = {
    "antiques", "architectural", "art", "books", "cameras", "coins", "collectibles",
    "designer", "estate", "furniture", "jewelry", "mid-century", "mcm", "records",
    "sterling", "tools", "toys", "trading cards", "vintage clothing", "watches", "vinyl",
}

SALE_TYPES = {
    "yard", "garage", "moving", "rummage", "church", "multi-family", "neighborhood",
    "estate", "flea", "antique-market", "auction", "community",
}

TYPE_WORDS = {
    "estate": "estate", "auction": "auction", "rummage": "rummage", "church": "church",
    "moving": "moving", "multi family": "multi-family", "multi-family": "multi-family",
    "neighborhood": "neighborhood", "flea": "flea", "antique faire": "antique-market",
    "antique fair": "antique-market", "garage": "garage", "yard": "yard",
}


def clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def slug(value: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return value[:90] or "sale"


def normalized_words(value: str) -> str:
    value = value.lower().replace("street", "st").replace("avenue", "ave").replace("road", "rd")
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def parse_iso_day(value: str) -> str | None:
    value = clean(value)
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        return None


def parse_days(value: str, year: int | None = None) -> list[str]:
    """Extract ISO and common US newsletter dates without guessing weekdays."""
    result = set(re.findall(r"\b20\d{2}-\d{2}-\d{2}\b", value))
    fallback_year = year or date.today().year
    month_pattern = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    patterns = [
        rf"\b({month_pattern}\s+\d{{1,2}}(?:,\s*\d{{4}})?)\b",
        r"\b(\d{1,2}/\d{1,2}/\d{4})\b",
    ]
    for pattern in patterns:
        for match in re.findall(pattern, value, flags=re.I):
            candidate = match if isinstance(match, str) else match[0]
            for fmt in ("%B %d, %Y", "%b %d, %Y", "%m/%d/%Y", "%B %d", "%b %d"):
                try:
                    parsed = datetime.strptime(candidate, fmt)
                    if "%Y" not in fmt:
                        parsed = parsed.replace(year=fallback_year)
                    result.add(parsed.date().isoformat())
                    break
                except ValueError:
                    continue
    return sorted(result)


def source_hash(record: dict[str, Any]) -> str:
    fields = [record.get(k) for k in ("title", "days", "when", "where", "blurb", "canceled")]
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()[:16]


def zone_for(text: str) -> tuple[str, str]:
    haystack = normalized_words(text)
    for layer, zones in (("core", CORE_ZONES), ("south-bay", SOUTH_BAY_ZONES), ("overflow", OVERFLOW_ZONES)):
        for zone, needles in zones.items():
            if any(normalized_words(n) in haystack for n in needles):
                return zone, layer
    return "unknown", "unknown"


def sale_type(record: dict[str, Any]) -> str:
    explicit = clean(record.get("type")).lower()
    if explicit in SALE_TYPES:
        return explicit
    text = f"{record.get('title', '')} {record.get('blurb', '')}".lower()
    for needle, kind in TYPE_WORDS.items():
        if needle in text:
            return kind
    return "yard"


def tags_for(record: dict[str, Any]) -> list[str]:
    tags = {clean(v).lower() for v in record.get("tags", []) if clean(v)}
    text = f"{record.get('title', '')} {record.get('blurb', '')}".lower()
    for tag in HIGH_VALUE_TAGS:
        if tag in text:
            tags.add(tag)
    return sorted(tags)


def south_bay_score(record: dict[str, Any], vetted: set[str]) -> int:
    score = 0
    organizer = clean(record.get("organizer")).lower()
    if organizer and organizer in vetted:
        score += 5
    kind = sale_type(record)
    if kind in {"estate", "auction", "neighborhood", "community", "flea", "antique-market", "multi-family"}:
        score += 3
    score += min(3, len(set(tags_for(record)) & HIGH_VALUE_TAGS))
    photos = int(record.get("photoCount") or record.get("photo_count") or 0)
    if photos >= 30:
        score += 2
    if len(clean(record.get("blurb"))) >= 100:
        score += 1
    if any(word in f"{record.get('title', '')} {record.get('blurb', '')}".lower() for word in ("single item", "one item only")):
        score -= 4
    return score


def eligible(record: dict[str, Any], vetted: set[str]) -> tuple[bool, str]:
    if record.get("canceled"):
        return False, "canceled"
    days = [parse_iso_day(d) for d in record.get("days", [])]
    days = [d for d in days if d]
    if not days:
        return False, "missing-date"
    if not clean(record.get("title")) or not clean(record.get("source", {}).get("url")):
        return False, "missing-source"
    zone, layer = zone_for(" ".join([clean(record.get("town")), clean(record.get("where")), clean(record.get("title"))]))
    record["zone"], record["layer"] = zone, layer
    if record.get("curated") and layer in {"core", "south-bay", "overflow"}:
        return True, "curated"
    if layer == "core":
        return True, "core"
    score = south_bay_score(record, vetted)
    record["qualityScore"] = score
    if layer == "south-bay":
        return score >= 3, "south-bay-score"
    if layer == "overflow":
        return score >= 5, "overflow-score"
    return False, "outside-coverage"


def adapt_legacy(record: dict[str, Any]) -> dict[str, Any]:
    item = dict(record)
    original = item.get("source") or {}
    item["sources"] = item.get("sources") or ([original] if original.get("url") else [])
    item["sourceListed"] = bool(item.get("sourceListed", True))
    item["detailsComplete"] = bool(item.get("detailsComplete", item.get("when") and item.get("where") and not re.search(r"pending|in the listing|released", clean(item.get("where")), re.I)))
    item["rechecked"] = bool(item.get("rechecked", item.get("status") == "confirmed"))
    item["changed"] = bool(item.get("changed", False))
    item["canceled"] = bool(item.get("canceled", False))
    item["stale"] = bool(item.get("stale", False))
    item["tags"] = tags_for(item)
    item["type"] = sale_type(item)
    item["sourceHash"] = source_hash(item)
    return item


def normalize(record: dict[str, Any], source: dict[str, Any] | None = None) -> dict[str, Any]:
    item = adapt_legacy(record)
    item["title"] = clean(item.get("title"))
    item["days"] = sorted({d for d in (parse_iso_day(str(x)) for x in item.get("days", [])) if d})
    item["when"] = clean(item.get("when"))
    item["where"] = clean(item.get("where"))
    item["town"] = clean(item.get("town"))
    item["organizer"] = clean(item.get("organizer"))
    item["blurb"] = clean(item.get("blurb"))
    if source:
        src = {"id": source["id"], "label": source["name"], "url": clean(record.get("url") or source.get("url"))}
        item["source"] = src
        item["sources"] = [src]
        also = clean(record.get("alsoUrl"))
        if also and also != src["url"]:
            item["sources"].append({"id": source["id"], "label": source["name"], "url": also})
    first = item["days"][0] if item["days"] else "undated"
    item["id"] = clean(item.get("id")) or slug(f"{item['title']}-{item['town'] or item['where']}-{first}")
    item["sourceHash"] = source_hash(item)
    item["mapQuery"] = clean(item.get("mapQuery") or item.get("address") or item.get("where"))
    return item


def title_similarity(left: dict[str, Any], right: dict[str, Any]) -> float:
    return SequenceMatcher(None, normalized_words(left.get("title", "")), normalized_words(right.get("title", ""))).ratio()


def street_part(value: str) -> str:
    """The street address after "Town ·", only when it has a house number."""
    part = clean(value).split("·")[-1]
    return normalized_words(part) if re.search(r"\b\d{2,6}\s+\w", part) else ""


def source_urls(record: dict[str, Any]) -> set[str]:
    urls = {clean(src.get("url")).rstrip("/").lower() for src in record.get("sources", []) if clean(src.get("url"))}
    return {url for url in urls if url}


def same_sale(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if not set(left.get("days", [])) & set(right.get("days", [])):
        return False
    if source_urls(left) & source_urls(right):
        return True
    ls, rs = street_part(left.get("where", "")), street_part(right.get("where", ""))
    if ls and ls == rs:
        return True
    la = normalized_words(clean(left.get("address") or left.get("mapQuery") or left.get("where")))
    ra = normalized_words(clean(right.get("address") or right.get("mapQuery") or right.get("where")))
    if la and ra and la == ra:
        return True
    lo, ro = normalized_words(left.get("organizer", "")), normalized_words(right.get("organizer", ""))
    ltown, rtown = normalized_words(left.get("town", "")), normalized_words(right.get("town", ""))
    lplace = ltown or normalized_words(left.get("zone", ""))
    rplace = rtown or normalized_words(right.get("zone", ""))
    if lo and lo == ro and lplace and (lplace == rplace or normalized_words(left.get("zone", "")) == normalized_words(right.get("zone", "")) != "") and set(left.get("days", [])) == set(right.get("days", [])):
        return True
    return bool(lo and lo == ro and ltown == rtown and title_similarity(left, right) >= 0.62)


def merge_sale(primary: dict[str, Any], other: dict[str, Any]) -> dict[str, Any]:
    merged = dict(primary)
    sources: list[dict[str, Any]] = []
    seen = set()
    for src in primary.get("sources", []) + other.get("sources", []):
        key = src.get("url") or src.get("id")
        if key and key not in seen:
            seen.add(key)
            sources.append(src)
    merged["sources"] = sources
    if sources:
        merged["source"] = sources[0]
    for key in ("organizer", "blurb", "when", "where", "town", "address", "mapQuery"):
        if not clean(merged.get(key)) and clean(other.get(key)):
            merged[key] = other[key]
    merged["tags"] = sorted(set(primary.get("tags", [])) | set(other.get("tags", [])))
    merged["detailsComplete"] = bool(primary.get("detailsComplete") or other.get("detailsComplete"))
    merged["rechecked"] = bool(primary.get("rechecked") or other.get("rechecked"))
    merged["stale"] = bool(primary.get("stale") and other.get("stale"))
    merged["duplicateCount"] = len(sources)
    merged["sourceHash"] = source_hash(merged)
    return merged


def dedupe(records: Iterable[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    canonical: list[dict[str, Any]] = []
    collapsed = 0
    for record in records:
        for index, existing in enumerate(canonical):
            if same_sale(existing, record):
                canonical[index] = merge_sale(existing, record)
                collapsed += 1
                break
        else:
            canonical.append(record)
    return canonical, collapsed


def extract_email_body(message: email.message.EmailMessage) -> str:
    if message.is_multipart():
        parts = []
        for part in message.walk():
            if part.get_content_type() == "text/plain" and part.get_content_disposition() != "attachment":
                try:
                    parts.append(part.get_content())
                except Exception:
                    pass
        return "\n".join(parts)
    try:
        return message.get_content()
    except Exception:
        return ""


def parse_alert_email(path: Path, source: dict[str, Any]) -> list[dict[str, Any]]:
    message = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    body = extract_email_body(message)
    subject = clean(message.get("subject") or "Sale alert")
    urls = re.findall(r"https?://[^\s<>\]\)\"']+", body)
    days = parse_days(body)
    if not days:
        return []
    fields = {}
    for line in body.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        fields[clean(key).lower()] = clean(value)
    location_text = f"{subject} {body[:3000]}"
    zone, _ = zone_for(location_text)
    town = fields.get("town / neighborhood") or (zone.replace("-", " ").title() if zone != "unknown" else "")
    location = fields.get("location / address release") or town or "Location in source email"
    start = fields.get("start date")
    end = fields.get("end date")
    submitted_days = [day for day in (parse_iso_day(start or ""), parse_iso_day(end or "")) if day]
    record = {
        "title": fields.get("event title") or subject,
        "days": sorted(set(submitted_days or days)),
        "when": fields.get("hours by day") or "Dates from authorized email alert",
        "where": location,
        "town": town,
        "organizer": fields.get("organizer", ""),
        "type": fields.get("event type", ""),
        "blurb": fields.get("inventory highlights") or clean(body)[:500],
        "url": fields.get("original source url") or (urls[0] if urls else source.get("url", "")),
        "status": "source-listed",
    }
    return [record]


def parse_rss(content: bytes, source: dict[str, Any]) -> list[dict[str, Any]]:
    root = ET.fromstring(content)
    records = []
    for entry in root.findall(".//item") + root.findall(".//{*}entry"):
        def value(name: str) -> str:
            node = entry.find(name) or entry.find(f"{{*}}{name}")
            return clean(node.text if node is not None else "")
        title, link = value("title"), value("link")
        if not link:
            node = entry.find("{*}link")
            link = clean(node.attrib.get("href") if node is not None else "")
        description = value("description") or value("summary")
        days = re.findall(r"\b20\d{2}-\d{2}-\d{2}\b", f"{title} {description}")
        if title and link and days:
            records.append({"title": title, "url": link, "days": days, "blurb": description[:500], "where": title})
    return records


def load_inputs(inbox: Path, sources: list[dict[str, Any]], fetch: bool = False) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    records: list[dict[str, Any]] = []
    attempts: list[dict[str, Any]] = []
    for source in sources:
        source_id = source["id"]
        before = len(records)
        error = None
        try:
            for path in sorted(inbox.glob(f"{source_id}*.json")):
                payload = json.loads(path.read_text())
                for raw in payload.get("sales", payload if isinstance(payload, list) else []):
                    records.append(normalize(raw, source))
            for path in sorted(inbox.glob(f"{source_id}*.eml")):
                for raw in parse_alert_email(path, source):
                    records.append(normalize(raw, source))
            if fetch and source.get("automationPermitted") and source.get("adapter") in {"rss", "json"}:
                request = urllib.request.Request(source["url"], headers={"User-Agent": "ThriftyFlippazSalesHub/1.0 (+https://thriftyflippaz.com)"})
                with urllib.request.urlopen(request, timeout=20) as response:
                    content = response.read()
                payloads = parse_rss(content, source) if source["adapter"] == "rss" else json.loads(content).get("sales", [])
                records.extend(normalize(raw, source) for raw in payloads)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        count = len(records) - before
        attempts.append({
            "id": source_id,
            "name": source["name"],
            "adapter": source.get("adapter", "manual"),
            "automationPermitted": bool(source.get("automationPermitted")),
            "status": "failed" if error else ("succeeded" if count else "no-input"),
            "records": count,
            "error": error,
        })
    return records, attempts


def display_status(item: dict[str, Any]) -> str:
    if item.get("stale"):
        return "stale"
    if item.get("rechecked") and item.get("detailsComplete"):
        return "rechecked"
    if not item.get("detailsComplete"):
        return "details-pending"
    return "source-listed"


def build(args: argparse.Namespace) -> int:
    config = json.loads(Path(args.sources).read_text())
    sources = config["sources"]
    vetted = {clean(name).lower() for name in config.get("vettedOrganizers", [])}
    calendar = json.loads(Path(args.calendar).read_text())
    base_records = [normalize({**record, "curated": True}) for record in calendar.get("sales", [])]
    inbox_records, attempts = load_inputs(Path(args.inbox), sources, fetch=args.fetch)
    eligible_records: list[dict[str, Any]] = []
    rejected = Counter()
    for record in base_records + inbox_records:
        keep, reason = eligible(record, vetted)
        if keep:
            record["status"] = display_status(record)
            eligible_records.append(record)
        else:
            rejected[reason] += 1
    active, duplicate_count = dedupe(eligible_records)
    active.sort(key=lambda item: (item["days"][0], item.get("zone", ""), item["title"].lower()))
    today = date.fromisoformat(args.today) if args.today else date.today()
    end = today + timedelta(days=14)
    active = [item for item in active if item["days"][-1] >= today.isoformat() and item["days"][0] <= end.isoformat()]
    output = {
        "_how": "Generated by scripts/sales_hub.py. Source-backed leads remain visible when details are pending.",
        "from": today.isoformat(),
        "to": end.isoformat(),
        "updated": today.isoformat(),
        "note": "",
        "sales": active,
    }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
    zone_counts = Counter(item.get("zone", "unknown") for item in active)
    source_counts = Counter(src.get("id") or src.get("label") for item in active for src in item.get("sources", []))
    type_counts = Counter(item.get("type", "unknown") for item in active)
    zero_zones = sorted(zone for zone in CORE_ZONES if not zone_counts[zone])
    report = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "window": {"from": today.isoformat(), "to": end.isoformat()},
        "activeSales": len(active),
        "detailsComplete": sum(bool(item.get("detailsComplete")) for item in active),
        "duplicatesCollapsed": duplicate_count,
        "rejected": dict(sorted(rejected.items())),
        "countsByZone": dict(sorted(zone_counts.items())),
        "countsByType": dict(sorted(type_counts.items())),
        "countsBySource": dict(sorted((str(k), v) for k, v in source_counts.items() if k)),
        "zeroResultCoreZones": zero_zones,
        "sources": attempts,
        "coverageAlarm": bool(zero_zones or sum(a["status"] == "failed" for a in attempts)),
    }
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(f"sales={len(active)} duplicates={duplicate_count} zero_zones={len(zero_zones)} report={args.report}")
    return 0


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    build_parser = sub.add_parser("build")
    build_parser.add_argument("--calendar", default="src/data/sales-calendar.json")
    build_parser.add_argument("--sources", default="data/sales/sources.json")
    build_parser.add_argument("--inbox", default="data/sales/inbox")
    build_parser.add_argument("--output", default="build/sales-calendar.preview.json")
    build_parser.add_argument("--report", default="build/sales-coverage.json")
    build_parser.add_argument("--today")
    build_parser.add_argument("--fetch", action="store_true", help="Fetch only manifest sources explicitly marked automationPermitted")
    build_parser.set_defaults(func=build)
    return parser


if __name__ == "__main__":
    parser = make_parser()
    arguments = parser.parse_args()
    sys.exit(arguments.func(arguments))
