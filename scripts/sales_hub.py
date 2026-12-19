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
from zoneinfo import ZoneInfo
from difflib import SequenceMatcher
from email import policy
from email.utils import parsedate_to_datetime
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
    "clothing", "electronics", "lighting", "glassware", "pottery", "sewing", "clocks", "holiday decor",
}

SALE_TYPES = {
    "yard", "garage", "moving", "rummage", "church", "multi-family", "neighborhood",
    "estate", "flea", "antique-market", "auction", "community", "liquidation", "thrift-event",
}

TYPE_WORDS = {
    "estate": "estate", "auction": "auction", "rummage": "rummage", "church": "church",
    "liquidation": "liquidation", "fill-a-bag": "thrift-event",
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
    value = value.lower()
    for long, short in {"street":"st","avenue":"ave","road":"rd","drive":"dr","circle":"cir","lane":"ln","court":"ct","boulevard":"blvd","highway":"hwy","place":"pl","parkway":"pkwy","terrace":"ter"}.items():
        value = re.sub(r"\b" + long + r"\b", short, value)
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
            if any(re.search(r"\b" + re.escape(normalized_words(n)) + r"\b", haystack) for n in needles):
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
        if re.search(r"\b" + re.escape(tag) + r"\b", text):
            tags.add(tag)
    return sorted(tags)


def south_bay_score(record: dict[str, Any], vetted: set[str]) -> int:
    score = 0
    organizer = clean(record.get("organizer")).lower()
    if organizer and organizer in vetted:
        score += 5
    kind = sale_type(record)
    if kind in {"estate", "auction", "neighborhood", "community", "flea", "antique-market", "multi-family", "liquidation", "thrift-event"}:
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
    item["detailsComplete"] = bool(item.get("detailsComplete", details_complete(item)))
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
        src = {"id": source["id"], "label": source["name"], "url": clean(record.get("url"))}
        item["source"] = src
        item["sources"] = [src]
        also = clean(record.get("alsoUrl"))
        if also and also != src["url"]:
            item["sources"].append({"id": source["id"], "label": source["name"], "url": also})
    first = item["days"][0] if item["days"] else "undated"
    item["id"] = clean(item.get("id")) or (slug(f"{item['title']}-{item['town'] or item['where']}-{first}") + "-" + hashlib.sha256(clean(item.get("source", {}).get("url")).encode()).hexdigest()[:8])
    item["duplicateCount"] = len(item.get("sources", []))
    item["sourceHash"] = source_hash(item)
    item["mapQuery"] = clean(item.get("mapQuery") or item.get("address") or item.get("where"))
    item["routeReady"] = route_ready(item)
    return item


def title_similarity(left: dict[str, Any], right: dict[str, Any]) -> float:
    return SequenceMatcher(None, normalized_words(left.get("title", "")), normalized_words(right.get("title", ""))).ratio()


def street_part(value: str) -> str:
    """Reject area-only, ZIP-only, cross-street and embargoed locations."""
    value = clean(value)
    if re.search(r"pending|not posted|released|in the listing|cross street|online.only|address withheld", value, re.I):
        return ""
    match = re.search(r"\b(\d{1,6}\s+[A-Za-z][A-Za-z0-9 .'-]*?\s+(?:street|st|avenue|ave|road|rd|drive|dr|circle|cir|lane|ln|court|ct|way|boulevard|blvd|highway|hwy|place|pl|parkway|pkwy|terrace|ter))\b", value, re.I)
    return normalized_words(match.group(1)) if match else ""


def street_key(record: dict[str, Any]) -> str:
    return street_part(clean(record.get("address") or record.get("mapQuery") or record.get("where")))


def route_ready(record: dict[str, Any]) -> bool:
    return bool(street_key(record)) and not bool(record.get("onlineOnly"))


def details_complete(record: dict[str, Any]) -> bool:
    when = clean(record.get("when"))
    return bool(street_key(record) and re.search(r"\b(?:am|pm)\b", when, re.I)
                and not re.search(r"pending|unknown|not listed|check source|see source|close not", when, re.I))


def source_urls(record: dict[str, Any]) -> set[str]:
    # A town-wide index is not a unique sale identity.
    return {clean(src.get("url")).rstrip("/").lower() for src in record.get("sources", [])
            if clean(src.get("url")) and not src.get("index")}


def same_sale(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if not set(left.get("days", [])) & set(right.get("days", [])):
        return False
    ls, rs = street_key(left), street_key(right)
    lzone = zone_for(clean(left.get("town")) + " " + clean(left.get("where")))[0]
    rzone = zone_for(clean(right.get("town")) + " " + clean(right.get("where")))[0]
    if ls and rs:
        if ls != rs:
            return False
        if lzone != "unknown" and rzone != "unknown" and lzone != rzone:
            return False
        return True
    if left.get("id") and left["id"] == right.get("id"):
        return True
    if source_urls(left) & source_urls(right):
        return True
    lo, ro = normalized_words(left.get("organizer", "")), normalized_words(right.get("organizer", ""))
    return bool(lo and lo == ro and lzone != "unknown" and lzone == rzone
                and title_similarity(left, right) >= 0.62)


def merge_sale(primary: dict[str, Any], other: dict[str, Any]) -> dict[str, Any]:
    # An actual later observation wins over an older carried-forward record.
    def observation_key(item):
        return (clean(item.get("lastSeen")), clean(item.get("observedAt")), bool(item.get("rechecked")))
    if observation_key(other) > observation_key(primary):
        primary, other = other, primary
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
    if not route_ready(merged) and route_ready(other) and not merged.get("canceled"):
        for key in ("where", "address", "mapQuery"):
            if clean(other.get(key)):
                merged[key] = other[key]
    merged["routeReady"] = route_ready(merged)
    merged["detailsComplete"] = bool(primary.get("detailsComplete"))
    merged["rechecked"] = bool(primary.get("rechecked"))
    merged["firstSeen"] = min((clean(x.get("firstSeen")) for x in (primary, other) if x.get("firstSeen")), default="")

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
    if len(submitted_days) == 2:
        first, last = map(date.fromisoformat, submitted_days)
        if 0 <= (last - first).days <= 14:
            submitted_days = [(first + timedelta(days=offset)).isoformat() for offset in range((last - first).days + 1)]
    record = {
        "title": fields.get("event title") or subject,
        "days": sorted(set(submitted_days or days)),
        "when": fields.get("hours by day") or "Dates from authorized email alert",
        "where": location,
        "town": town,
        "organizer": fields.get("organizer", ""),
        "type": fields.get("event type", ""),
        "blurb": fields.get("inventory highlights") or "",
        "url": fields.get("original source url") or (urls[0] if urls else ""),
        "status": "source-listed",
    }
    try:
        sent = parsedate_to_datetime(str(message.get("Date") or ""))
        record["firstSeen"] = record["lastSeen"] = sent.astimezone(ZoneInfo("America/Los_Angeles")).date().isoformat()
    except (TypeError, ValueError):
        pass
    return [record] if record["url"] else []


def parse_rss(content: bytes, source: dict[str, Any]) -> list[dict[str, Any]]:
    root = ET.fromstring(content)
    records = []
    for entry in root.findall(".//item") + root.findall(".//{*}entry"):
        def value(name: str) -> str:
            node = entry.find(name)
            if node is None:
                node = entry.find(f"{{*}}{name}")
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


def load_inputs(inbox: Path, sources: list[dict[str, Any]], fetch: bool = False, today: str | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    today = today or datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
    records: list[dict[str, Any]] = []
    attempts: list[dict[str, Any]] = []
    for source in sources:
        source_id = source["id"]
        before = len(records)
        error = None
        attempted = False
        try:
            for path in sorted(inbox.glob(f"{source_id}*.json")):
                attempted = True
                payload = json.loads(path.read_text())
                for raw in (payload if isinstance(payload, list) else payload.get("sales", [])):
                    records.append(normalize(raw, source))
            for path in sorted(inbox.glob(f"{source_id}*.eml")):
                attempted = True
                for raw in parse_alert_email(path, source):
                    records.append(normalize(raw, source))
            if fetch and source.get("automationPermitted") and source.get("adapter") in {"rss", "json"}:
                attempted = True
                request = urllib.request.Request(source["url"], headers={"User-Agent": "ThriftyFlippazSalesHub/1.0 (+https://thriftyflippaz.com)"})
                with urllib.request.urlopen(request, timeout=20) as response:
                    content = response.read()
                payloads = parse_rss(content, source) if source["adapter"] == "rss" else json.loads(content)
                if isinstance(payloads, dict):
                    payloads = payloads.get("sales", [])
                records.extend(normalize({**raw, "lastSeen": today}, source) for raw in payloads)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        count = len(records) - before
        attempts.append({
            "id": source_id,
            "name": source["name"],
            "adapter": source.get("adapter", "manual"),
            "automationPermitted": bool(source.get("automationPermitted")),
            "status": "failed" if error else ("succeeded" if count else "zero-input-results" if attempted else "not-searched"),
            "records": count,
            "freshRecords": sum(row.get("lastSeen") == today for row in records[before:]),
            "error": error,
        })
    return records, attempts


def load_discovery(inbox: Path, today: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Read dated human/source-review receipts, not an automated scrape adapter."""
    records, searches = [], []
    for path in sorted(inbox.glob("discovery-*.json")):
        payload = json.loads(path.read_text())
        day = parse_iso_day(payload.get("searchedOn", ""))
        if not day or day > today:
            continue
        for raw in payload.get("sales", []):
            item = normalize({**raw, "firstSeen": raw.get("firstSeen", day), "lastSeen": day})
            records.append(item)
        if day == today:
            searches.extend(payload.get("searches", []))
    return records, searches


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
    today = date.fromisoformat(args.today) if args.today else datetime.now(ZoneInfo("America/Los_Angeles")).date()
    end = today + timedelta(days=14)
    base_records = [normalize(record) for record in calendar.get("sales", [])]
    inbox_records, attempts = load_inputs(Path(args.inbox), sources, fetch=args.fetch, today=today.isoformat())
    discovered, searches = load_discovery(Path(args.inbox), today.isoformat())
    inbox_records.extend(discovered)
    for attempt in attempts:
        matches = [row for row in searches if attempt["id"] == row.get("sourceId")]
        if matches:
            attempt["manualSearches"] = matches
    # Hold canceled observations until after dedupe so they can suppress older copies.
    candidates, duplicate_count = dedupe(base_records + inbox_records)
    eligible_records: list[dict[str, Any]] = []
    rejected = Counter()
    for record in candidates:
        keep, reason = eligible(record, vetted)
        if keep:
            record["status"] = display_status(record)
            eligible_records.append(record)
        else:
            rejected[reason] += 1
    active = []
    for item in eligible_records:
        item["days"] = [day for day in item["days"] if today.isoformat() <= day <= end.isoformat()]
        if not item["days"]:
            continue
        # A carried lead is not a freshly rechecked sale.
        if (item.get("lastSeen") or calendar.get("updated", "")) < today.isoformat():
            item["stale"] = True
            item["rechecked"] = False
        item["status"] = display_status(item)
        item["sourceHash"] = source_hash(item)
        active.append(item)
    active.sort(key=lambda item: (item["days"][0], item.get("zone", ""), item["title"].lower()))
    all_zones = [*CORE_ZONES, *SOUTH_BAY_ZONES, *OVERFLOW_ZONES]
    zone_counts = Counter(item.get("zone", "unknown") for item in active)
    searched_zones = set(zone for row in searches if row.get("status") in {"results", "zero-results"}
                         for zone in row.get("zones", [])) & set(all_zones)
    automated = [a for a in attempts if a["automationPermitted"] and a["adapter"] in {"email", "rss", "json"}]
    coverage = {"searchedOn": today.isoformat() if searches else None,
                "zonesTotal": len(all_zones), "zonesSearched": len(searched_zones),
                "zonesWithSales": sum(bool(zone_counts[z]) for z in all_zones),
                "zones": [{"zone": z, "count": zone_counts[z], "searched": z in searched_zones} for z in all_zones],
                "manualSearches": len(searches),
                "automatedSourcesWithInput": sum(a["status"] == "succeeded" for a in automated),
                "automatedSourcesWithFreshInput": sum(bool(a["freshRecords"]) for a in automated),
                "automatedSourcesEligible": len(automated),
                "manualSources": len(attempts) - len(automated),
                "registeredSources": len(attempts)}
    output = {
        "_how": "Generated by scripts/sales_hub.py. Source-backed leads remain visible when details are pending.",
        "from": today.isoformat(),
        "to": end.isoformat(),
        "updated": today.isoformat() if searches or any(a["freshRecords"] for a in attempts) else calendar.get("updated", today.isoformat()),
        "coverage": coverage,
        "note": "",
        "sales": active,
    }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
    zone_counts = Counter(item.get("zone", "unknown") for item in active)
    source_counts = Counter(key for item in active for key in {src.get("id") or src.get("label") for src in item.get("sources", [])})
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
        "manualSearches": searches,
        "coverage": coverage,
        "unsearchedZones": [z for z in all_zones if z not in searched_zones],
        "coverageAlarm": bool(zero_zones or len(searched_zones) < len(all_zones)
                              or sum(a["status"] == "failed" for a in attempts)
                              or len(active) < 50),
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
