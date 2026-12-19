#!/usr/bin/env python3
"""One-pass phone inventory intake. Original photos and notes stay in private Drive."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import zipfile
import stat

from PIL import Image, ImageOps
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ledger_adapter import LEDGER, ROOT, atomic_json, ledger_lock, read_json, result

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp")
MAX_PHOTOS = 24
MAX_BYTES = 150_000_000
MAX_ITEMS = 10
LONG = 1600
PACKET = re.compile(r'^TFI-([a-fA-F0-9]{64})\.zip$')


class IntakeError(Exception):
    pass


def need(ok, code):
    if not ok:
        raise IntakeError(code)


def sku_for(folder_id):
    return "tf-" + hashlib.sha256(folder_id.encode()).hexdigest()[:24]


def digest(path):
    h = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


class Source:
    """Read-only rclone transport; local fixtures exercise the same path."""
    def __init__(self, scratch, local=None):
        self.local = local
        self.deadline = time.monotonic() + 470
        self.config = scratch / "rclone.conf"
        if local:
            self.config.touch(mode=0o600)
            need(local.is_dir(), "SOURCE_MISSING")
            self.root = str(local.resolve())
        else:
            # Reuse the existing read-only OAuth setup and pinned TF Intake contract.
            from prepare_meditative_sounds import drive_config
            from video_source import intake_remote
            from video_intake import ROOT_ID, WORK
            self.config = drive_config(scratch)
            config = json.loads(self.run("cat", "g,root_folder_id=" + ROOT_ID + ":" +
                                         WORK + "/capture-source.json"))
            self.root = intake_remote(config).replace("tf,", "g,", 1)

    def run(self, *args):
        remaining = self.deadline - time.monotonic()
        need(remaining > 0, "TIME_LIMIT")
        try:
            return subprocess.check_output(
                ["rclone", "--config", str(self.config), "--retries", "1",
                 "--low-level-retries", "1", "--contimeout", "15s", "--timeout", "35s",
                 "--drive-skip-shortcuts", "--log-level", "ERROR", *args],
                stderr=subprocess.DEVNULL, timeout=min(90, remaining))
        except (OSError, subprocess.SubprocessError):
            raise IntakeError("SOURCE_IO") from None

    def folders(self):
        rows = json.loads(self.run("lsjson", self.root, "--dirs-only", "--max-depth", "1"))
        found = []
        for row in rows:
            name = row["Path"]
            if self.local:
                path = self.local / name
                if path.is_symlink():
                    continue
                identity = "local:" + name
                remote = str(path)
            else:
                identity = row.get("ID", "")
                need(re.fullmatch(r"[A-Za-z0-9_-]{10,}", identity), "FOLDER_ID_MISSING")
                # Root directly at the immutable folder ID, not its mutable display name.
                remote = "g,root_folder_id=" + identity + ":"
            found.append((sku_for(identity), remote))
        need(len({sku for sku, _ in found}) == len(found), "DUPLICATE_FOLDER_ID")
        return sorted(found)

    def files(self, remote):
        return json.loads(self.run("lsjson", remote, "--hash-type", "md5", "--max-depth", "1"))

    def packets(self):
        """Only explicitly named, content-addressed phone archives; ignore loose media."""
        groups = {}
        for row in json.loads(self.run("lsjson", self.root, "--files-only", "--include", "TFI-*.zip",
                                           "--hash-type", "md5", "--max-depth", "1")):
            match = PACKET.fullmatch(row["Path"])
            if not row["IsDir"] and match:
                groups.setdefault(match.group(1).lower(), []).append(row)
        return sorted(groups.items())

    def fetch(self, remote, files, temp, max_file=30_000_000):
        names = [f["Path"] for f in files]
        need(len(set(names)) == len(names), "DUPLICATE_FILENAME")
        need(all(n not in ("", ".", "..") and not any(c in n for c in "/\\\r\n\x00")
                 and not n.startswith("#") for n in names), "UNSAFE_FILENAME")
        need(all(isinstance(f.get("Size"), int) and 0 < f["Size"] <= max_file
                 and re.fullmatch(r"[a-f0-9]{32}", f.get("Hashes", {}).get("md5", ""))
                 for f in files), "INVALID_SOURCE_METADATA")
        need(sum(f["Size"] for f in files) <= MAX_BYTES, "SIZE_LIMIT")
        manifest = temp / "files.txt"
        manifest.write_text("\n".join(names) + "\n")
        dest = temp / "input"
        dest.mkdir()
        self.run("copy", remote, str(dest), "--files-from-raw", str(manifest),
                 "--max-depth", "1", "--transfers", "4")
        for f in files:
            p = dest / f["Path"]
            need(p.is_file() and p.stat().st_size == f["Size"] and
                 digest(p) == f["Hashes"]["md5"], "SOURCE_CHANGED")
        return dest


def clean(src, dst):
    # Retain the existing intake rotation/HEIC/1600px preparation, but require
    # every photo to decode and its actual JPEG output to be readable.
    try:
        with Image.open(src) as raw:
            raw.verify()
        with Image.open(src) as raw:
            im = ImageOps.exif_transpose(raw).convert("RGB")
            im.thumbnail((LONG, LONG))
            im.save(dst, quality=88)
        with Image.open(dst) as output:
            output.load()
            need(output.width > 0 and output.height > 0, "PHOTO_INVALID")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise IntakeError("PHOTO_INVALID") from None


def parse_listing_facts(note):
    """Only explicit owner-entered facts; the private source note is authoritative.

    Return exact integer cents, never a floating-point estimate or invented floor.
    The listing adapter can re-read the same content-addressed ZIP/folder by SKU.
    No owner notes, costs, or prices are printed or copied to the public ledger.
    """
    def fields(*names):
        keys = {name.casefold() for name in names}
        return [value.strip() for line in note.splitlines()
                for key, sep, value in [line.partition(":")]
                if sep and key.strip().casefold() in keys]

    def money(values, code, *, zero=False, optional=False):
        if optional and (not values or values == [""]):
            return None
        need(len(values) == 1 and re.fullmatch(r"\$?[0-9]{1,8}(?:\.[0-9]{1,2})?", values[0]), code)
        whole, _, fraction = values[0].lstrip("$").partition(".")
        cents = int(whole) * 100 + int(fraction.ljust(2, "0") or "0")
        need(zero or cents > 0, code)
        return cents

    def required(names, code, limit):
        values = fields(*names)
        need(len(values) == 1 and 0 < len(values[0]) <= limit and
             values[0].casefold() not in {"unknown", "n/a", "na", "not sure", "none", "?", "-"}, code)
        return values[0]

    cost = money(fields("cost"), "MISSING_OR_INVALID_COST", zero=True)
    bin_name = required(("bin",), "MISSING_OR_INVALID_BIN", 80)
    price = money(fields("price", "asking price", "asking_price"), "MISSING_OR_INVALID_PRICE")
    floor = money(fields("floor", "minimum price", "minimum_price"), "INVALID_FLOOR", optional=True)
    need(floor is None or floor <= price, "FLOOR_ABOVE_PRICE")
    facts = {
        "cost_cents": cost, "bin": bin_name, "asking_price_cents": price,
        "floor_price_cents": floor,
        "item": required(("item", "title"), "MISSING_OR_INVALID_ITEM", 200),
        "category": required(("category",), "MISSING_OR_INVALID_CATEGORY", 100),
        "condition": required(("condition",), "MISSING_OR_INVALID_CONDITION", 2000),
    }
    for key, names in (("maker", ("maker/mark", "maker", "brand")), ("model", ("model",)),
                       ("measurements", ("measurements",)), ("material", ("material",)),
                       ("included", ("included",)), ("source", ("source/date",)), ("notes", ("notes",))):
        values = fields(*names)
        need(len(values) <= 1 and (not values or len(values[0]) <= 2000), "INVALID_OPTIONAL_FACT")
        if values and values[0]:
            facts[key] = values[0]
    return facts


def validate_payload(note_path, photos, temp):
    try:
        note = note_path.read_text(encoding="utf-8-sig")
    except (UnicodeError, OSError):
        raise IntakeError("INVALID_NOTE") from None
    facts = parse_listing_facts(note)
    for i, photo in enumerate(photos):
        clean(photo, temp / (str(i) + ".jpg"))
    return facts

def validate(source, remote, temp):
    rows = source.files(remote)
    files = [r for r in rows if not r["IsDir"]]
    photos = sorted((r for r in files if r["Path"].lower().endswith(IMAGE_EXT)),
                    key=lambda r: r["Path"])
    notes = [r for r in files if r["Path"].lower() == "note.txt"]
    # Upload note.txt last: it is the existing private intake note and the
    # explicit ready marker. Never infer merchandise from loose media or a
    # partially uploaded group. A submitted note with missing cost fails.
    if not notes:
        return False
    need(len(notes) == 1, "DUPLICATE_NOTE")
    need(not any(r["IsDir"] for r in rows), "NESTED_ITEM_FOLDER")
    need(0 < len(photos) <= MAX_PHOTOS, "PHOTO_COUNT")
    need(notes[0]["Size"] <= 16384, "NOTE_TOO_LARGE")
    dest = source.fetch(remote, photos + notes, temp)
    facts = validate_payload(dest / notes[0]["Path"], [dest / r["Path"] for r in photos], temp)
    # Re-list after download: no receipt for a group changed during validation.
    check = source.files(remote)
    signature = lambda rr: sorted((r["Path"], r["IsDir"], r["Size"],
                                   r.get("Hashes", {}).get("md5", "")) for r in rr)
    need(signature(rows) == signature(check), "SOURCE_CHANGED")
    return facts


def validate_packet(source, archive_hash, group, temp):
    # A repeated upload of precisely the same archive is a single submission.
    # Conflicting files claiming the same content address fail closed.
    signature = lambda rows: {(r["Size"], r.get("Hashes", {}).get("md5", "")) for r in rows}
    need(len(signature(group)) == 1,
         "DUPLICATE_PACKET")
    row = sorted(group, key=lambda r: (r["Path"], r.get("ID", "")))[0]
    dest = source.fetch(source.root, [row], temp, max_file=MAX_BYTES)
    archive = dest / row["Path"]
    with archive.open("rb") as f:
        need(hashlib.file_digest(f, "sha256").hexdigest() == archive_hash, "PACKET_HASH_MISMATCH")
    unpack = temp / "unpacked"
    unpack.mkdir()
    try:
        with zipfile.ZipFile(archive) as bundle:
            members = bundle.infolist()
            need(2 <= len(members) <= MAX_PHOTOS + 1, "PHOTO_COUNT")
            names = [r.filename for r in members]
            need(len(set(n.casefold() for n in names)) == len(names), "DUPLICATE_FILENAME")
            need(all(n not in ("", ".", "..") and not any(c in n for c in "/\\\r\n\x00")
                     and not n.startswith(("#", ".")) for n in names), "UNSAFE_FILENAME")
            need(all(not m.is_dir() and not (m.flag_bits & 1) and
                     stat.S_IFMT(m.external_attr >> 16) in (0, stat.S_IFREG)
                     for m in members), "UNSAFE_ARCHIVE_MEMBER")
            notes = [m for m in members if m.filename.lower() == "note.txt"]
            photos = [m for m in members if m.filename.lower().endswith(IMAGE_EXT)]
            need(len(notes) == 1 and len(photos) == len(members) - 1, "PACKET_CONTENTS")
            need(0 < len(photos) <= MAX_PHOTOS, "PHOTO_COUNT")
            need(0 < notes[0].file_size <= 16384, "NOTE_TOO_LARGE")
            need(all(0 < m.file_size <= 30_000_000 for m in photos) and
                 sum(m.file_size for m in members) <= MAX_BYTES, "SIZE_LIMIT")
            # Never extract arbitrary paths or trust archive metadata for disk usage.
            for member in members:
                target = unpack / member.filename
                with bundle.open(member) as src, target.open("xb") as out:
                    remaining = member.file_size
                    while remaining:
                        data = src.read(min(1024 * 1024, remaining))
                        need(bool(data), "PACKET_INVALID")
                        out.write(data)
                        remaining -= len(data)
                    need(not src.read(1), "SIZE_LIMIT")
            facts = validate_payload(unpack / notes[0].filename,
                             [unpack / m.filename for m in sorted(photos, key=lambda m: m.filename)], temp)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, ValueError):
        raise IntakeError("PACKET_INVALID") from None
    current = dict(source.packets()).get(archive_hash, [])
    need(signature(group) == signature(current), "SOURCE_CHANGED")
    return facts


def intake(root, local=None, dry=False):
    completed, failures, skipped, ignored = 0, Counter(), 0, 0
    with ledger_lock(root), tempfile.TemporaryDirectory(prefix="tf-intake-") as scratch:
        scratch = Path(scratch)
        source = Source(scratch, local)
        ledger = read_json(root / LEDGER)
        need(ledger.get("version") == 1 and isinstance(ledger.get("items"), dict),
             "LEDGER_SCHEMA")
        items = ledger["items"]
        existing_products = {p.stem for p in (root / "src/content/products").glob("*.md")}
        candidates = [(sku, 'folder', remote) for sku, remote in source.folders()]
        candidates += [(sku_for('zip:'+h), 'zip', (h, rows)) for h, rows in source.packets()]
        for sku, kind, target in candidates:
            if sku in items or sku in existing_products:
                skipped += 1
                continue  # RAW, FAILED or later: no replay, no duplicate, no overwrite
            if completed + sum(failures.values()) >= MAX_ITEMS:
                break  # fixed-clock collector only; no queued follow-up is created
            try:
                with tempfile.TemporaryDirectory(dir=scratch) as t:
                    accepted = (validate(source, target, Path(t)) if kind == 'folder' else
                                validate_packet(source, *target, Path(t)))
                    if not accepted:
                        ignored += 1
                        continue
                row = {}
                # Both transitions happen in this single atomic commit. No research
                # request, interim RAW receipt, queue, listing, or product is created.
                result(row, state="RAW")
                result(row, state="READY_TO_LIST", owner_priced=True)
                completed += 1
            except IntakeError as err:
                # A transport/read timeout is a run-level outage, not a false
                # item failure. Discard the entire staged change in that case.
                if str(err) in ("SOURCE_IO", "TIME_LIMIT"):
                    raise
                row = {}
                result(row, error="intake:" + str(err))
                failures[str(err)] += 1
            items[sku] = row
        if (completed or failures) and not dry:
            ledger["items"] = dict(sorted(items.items()))
            atomic_json(root / LEDGER, ledger)
    status = "FAILED" if failures else "COMPLETED"
    codes = ",".join(f"{code}={n}" for code, n in sorted(failures.items())) or "none"
    print(f"{status} intake: ready={completed} failed={sum(failures.values())} skipped={skipped} ignored={ignored} errors={codes}" +
          (" dry-run" if dry else ""), flush=True)
    return int(bool(failures))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--local", type=Path, help="disposable fixture directory; not a second inventory")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--dry", action="store_true")
    args = p.parse_args()
    try:
        return intake(args.root, args.local, args.dry)
    except IntakeError as e:
        print("FAILED intake: " + str(e))
    except Exception:
        # Exceptions may contain private paths or OAuth data; never log them.
        print("FAILED intake: CONFIG_OR_LEDGER")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
