"""Build the private editorial context used by both Studio sync and Zed export."""
import csv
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


class CreativeLibrary:
    def __init__(self, memory=None):
        sys.path.insert(0, str(ROOT / "scripts/studio"))
        from creative_brief import menu
        self.studio_menu = menu()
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
        return dict(batch=receipt["id"], owner_context=receipt["note"], files=receipt["files"],
                    studio_story_menu=self.studio_menu, prior_story_events=history,
                    saved_day_plans=[p for p in self.memory.get("intent", []) if p.get("date") in days],
                    saved_source_intent={h: {k: v for k, v in self.memory["labels"][h].items()
                                             if k in ("use", "thread", "edit_history", "issue")}
                                         for h in sorted(digests.intersection(self.memory.get("labels", {})))},
                    story_index_available=bool(self.memory.get("events") or self.memory.get("labels")),
                    file_matches=matches, note_item_mentions=sorted(mentioned), records=records,
                    same_item_references=related, approved_creative_breakdown=self.refs,
                    editorial_direction="Read the exact-item history first. Treat note mentions as context, not proof of which file depicts an item. Preserve Jay's wording. Compare the recorded offer, counter, completed sale, shipping and per-item or lot basis. Flag conflicting records or reference claims. Select a use supported by this batch: hunt, BOLO, listing carousel, sold recap, shop update, policy or walkthrough. Identify the angle, the frame that earns it, the relevant approved editing choice and only the missing detail that changes the story. Do not invent reactions or generate a draft unless asked.")
