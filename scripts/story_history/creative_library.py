"""Build the private editorial context used by both Studio sync and Zed export."""
import csv
from decimal import Decimal
import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def words(value):
    return " ".join(re.findall(r"[a-z0-9]+", value.lower()))


def sale_evidence(ledger, offers, slugs):
    rows = [(i, r) for i, r in enumerate(ledger, 1) if r["slug"] in slugs]
    evidence = {}
    for i, row in rows:
        evidence[f"ledger:{i}"] = dict(
            status="completed_sale", owner_confirmation_required=False,
            **{k: row[k] for k in ("slug", "date", "where", "price", "payment", "paid_note")}
        )
    for i, offer in enumerate(offers, 1):
        if slugs.intersection(offer["slugs"]):
            evidence[f"offer:{i}"] = offer
    pairs = []
    for offer in offers:
        group = set(offer["slugs"])
        if len(group) != 2 or not group <= slugs:
            continue
        candidates = [(i, r) for i, r in rows if r["slug"] in group]
        if len(candidates) != 2 or {r["slug"] for _, r in candidates} != group:
            continue
        first, second = (r for _, r in candidates)
        if any(first[k] != second[k] for k in ("date", "where", "payment", "paid_note")):
            continue
        terms = re.fullmatch(r"pair total \$([\d.]+) incl\. shipping, split evenly", first["paid_note"], re.I)
        if terms and Decimal(first["price"]) == Decimal(second["price"]) == Decimal(terms[1]) / 2:
            resolved = dict(status="sold", seller="Jay", slugs=sorted(group), total=terms[1],
                            shipping="included", allocation_each=first["price"], date=first["date"],
                            source_ids=[f"ledger:{i}" for i, _ in candidates])
            if resolved not in pairs:
                pairs.append(resolved)
    return dict(item_evidence=evidence, completed_pair_sales=pairs,
                rule="A matched completed-sale ledger row is sufficient evidence of the recorded sale and its recorded terms. Do not ask Jay for payment proof, a buyer confirmation, a handoff image, or a listing update to establish those facts. A listing or older offer can lag the ledger. Only raise a conflict if independent transaction records disagree on a fact the proposed story actually needs.")


class CreativeLibrary:
    def __init__(self, memory=None):
        sys.path.insert(0, str(ROOT / "scripts/studio"))
        from creative_brief import menu
        self.studio_menu = menu()
        self.voice_moments = read(ROOT / "config/jays_voice.json")
        self.memory = memory or {}
        self.refs = read(Path(__file__).with_name("approved_creative.json"))
        self.catalog = {}
        self.hashes = {}
        self.names = {}
        photos = read(ROOT / "data/marketplace/photos.json")
        for item in photos:
            name = Path(unquote(urlsplit(item["photo"]).path)).name
            self.names.setdefault(name.lower(), set()).add(item["id"])
        for path in (ROOT / "src/content/products").glob("*.md"):
            raw = path.read_text(encoding="utf-8")
            self.catalog[path.stem] = raw
            match = re.search(r'^image: *["\x27]?/assets/([^"\x27\r\n]+)', raw, re.M)
            if match:
                self.names.setdefault(match[1].lower(), set()).add(path.stem)
        for path in (ROOT / "public/assets").iterdir():
            name = path.name.lower()
            if name not in self.names:
                owners = {slug for slug in self.catalog if path.stem == slug or path.stem.startswith(slug + "-")}
                if owners:
                    self.names[name] = owners
            owners = self.names.get(name)
            if owners and path.is_file():
                with path.open("rb") as media:
                    digest = hashlib.file_digest(media, "sha256").hexdigest()
                self.hashes.setdefault(digest, set()).update(owners)
        sales = ROOT / "data/sales"
        with (sales / "ledger.csv").open(encoding="utf-8-sig", newline="") as stream:
            self.ledger = list(csv.DictReader(stream))
        self.offers = read(sales / "offers.json")["offers"]
        self.costs = read(sales / "costs.json")["costs"]

    def packet(self, receipt):
        items = set()
        matches = []
        for f in receipt["files"]:
            digest = f["sha256"]
            candidates = self.hashes.get(digest) or self.names.get(Path(f["name"]).name.lower(), set())
            matches.append(dict(file=f["name"], sha256=digest, candidates=sorted(candidates),
                                basis="catalog bytes" if digest in self.hashes else "catalog filename" if candidates else "unidentified"))
            if len(candidates) == 1:
                items.update(candidates)
        note = " " + words(receipt["note"]) + " "
        mentioned = {slug for slug in self.catalog if " " + words(slug) + " " in note}
        digests = {f["sha256"] for f in receipt["files"]}
        drive_ids = {f.get("drive_id") for f in receipt["files"]} - {None}
        for digest in digests:
            drive_ids.update(self.memory.get("labels", {}).get(digest, {}).get("ids", []))
        history = []
        for eid, event in self.memory.get("events", {}).items():
            units = event.get("units", {})
            matched = {ref.get("unit") for ref in event.get("media", [])
                       if ref.get("id") in drive_ids or ref.get("sha256") in digests}
            items.update(units[u]["slug"] for u in matched if units.get(u, {}).get("slug"))
        for eid, event in self.memory.get("events", {}).items():
            if (any(ref.get("id") in drive_ids or ref.get("sha256") in digests for ref in event.get("media", []))
                    or any(u.get("slug") in items | mentioned for u in event.get("units", {}).values())):
                history.append(event)
        days = {day for day, rows in self.memory.get("days", {}).items()
                if any(r["source"] in digests for r in rows)}
        related = []
        for ref in self.refs:
            info = ref["notes"]
            named = [s for s in info["item_phrases"] if " " + words(s) + " " in note]
            linked = (items | mentioned).intersection(info["item_slugs"])
            if linked or named:
                related.append(dict(id=ref["id"], name=ref["name"], matched_slugs=sorted(linked),
                                    covered=info.get("covered_beats", [info["moment"] + ": " + info["creative_choice"]]),
                                    owner_note_mentions=named, url="https://drive.google.com/open?id="+ref["id"]))
                if named and len(info["item_slugs"]) == 1 and len(info["item_phrases"]) == 1:
                    mentioned.update(info["item_slugs"])
                if ref["name"].endswith("Lowered-Expectations-Episode-1-Bin-Context.mp4") and named:
                    mentioned.update(info["item_slugs"])
        records = {}
        for slug in sorted(items | mentioned):
            records[slug] = dict(catalog_source="src/content/products/"+slug+".md", catalog=self.catalog.get(slug),
                                 ledger=[r for r in self.ledger if r["slug"] == slug],
                                 offers=[r for r in self.offers if slug in r["slugs"]],
                                 costs=[r for r in self.costs if slug in r["slugs"]])
        return dict(batch=receipt["id"], owner_context=receipt["note"],
                    editorial_sequence=[
                        "Begin the decision with what the owner note adds beyond the photo and records. Anchor it in the owner's words. If it only groups files, say so.",
                        "Choose the story and frame order from that observation, the available media, the item records and prior coverage. Keep what the photo shows distinct from what the owner witnessed.",
                        "When the note supplies the reason this batch matters, carry that same supported meaning through the last beat. Use transaction facts as setup or context unless they are themselves the point of the note. Leave out comparisons and details that pull the ending away from it. A grouping-only note supplies no personal payoff.",
                        "Only then consult Jay’s Voice. Select one moment only if it improves this story. Identify the specific edit decision it changes, or leave the reference unused."
                    ], files=receipt["files"],
                    studio_story_menu=self.studio_menu, prior_story_events=history,
                    jays_voice=dict(name="Jay’s Voice", guidance=self.studio_menu["identity"],
                                    guidance_sources=["config/story_bible.json", "config/running_jokes.json", "src/data/social-posts.json"],
                                    provenance="Approved on-screen excerpts. Times are sampled playback seconds, not caption onset. Line breaks are normalized. Screen descriptions are editorial observations, not quotations or verified speech.",
                                    library=self.voice_moments,
                                    direction="Optional after establishing the story from this batch. If used, cite one moment ID, its visible beat and how it changes the edit. Never transfer an event or reaction from the reference."),
                    saved_day_plans=[p for p in self.memory.get("intent", []) if p.get("date") in days],
                    saved_source_intent={h: {k: v for k, v in self.memory["labels"][h].items()
                                             if k in ("use", "thread", "edit_history", "issue")}
                                         for h in sorted(digests.intersection(self.memory.get("labels", {})))},
                    story_index_available=bool(self.memory.get("events") or self.memory.get("labels")),
                    file_matches=matches, note_item_mentions=sorted(mentioned), records=records,
                    transactions=sale_evidence(self.ledger, self.offers, set(records)),
                    prior_coverage=dict(status="matched" if related else "unknown", approved_cuts=related),
                    angle_evidence_rule="For every proposed new angle, cite an exact item evidence ID, batch filename, owner note, or matched item event and spell out what it proves. Reference techniques are style only. Verify each claimed behavior against this item. Separate new facts from an angle worth another piece. If unsupported, drop it. Ask Jay only for a missing fact that changes the chosen decision.",
                    same_item_references=related, approved_creative_breakdown=[dict(id=r["id"],name=r["name"],moment=r["notes"]["moment"],creative_choice=r["notes"]["creative_choice"]) for r in self.refs],
                    editorial_direction="Follow editorial_sequence in order. Treat note mentions as context, not proof of which file depicts an item. Preserve Jay's wording. Check exact-item history and distinguish offer, counter, sale, shipping and per-item or lot basis. Select a use supported by this batch. Ask only for a missing detail that changes the decision. Do not invent reactions or generate a draft unless asked.")
