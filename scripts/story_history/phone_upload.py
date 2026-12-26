"""Verify uploaded bytes, save originals to TF Intake and bind the note by SHA."""
import hashlib
import json
from pathlib import Path
import re
import tempfile


def unpack(record, ident, read_part, directory):
    raw = json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode()
    if hashlib.sha256(raw).hexdigest() != ident or record.get("version") != 1:
        raise ValueError("Changed phone manifest")
    if not isinstance(record.get("note"), str) or not record["note"].strip():
        raise ValueError("Missing batch note")
    files = record["files"]
    if not isinstance(files, list) or not 1 <= len(files) <= 100:
        raise ValueError("Empty or oversized phone batch")
    assets = []
    for index, item in enumerate(files):
        ext = Path(item["name"]).suffix.lower()
        if ext not in {".mp4",".m4v",".mov",".png",".jpg",".jpeg",".heif",".heic",".webp"}:
            raise ValueError("Unexpected media format")
        size = item["size"]
        if type(size) is not int or not 0 < size <= 4*1024**3 or len(item["parts"]) != (size+8388607)//8388608:
            raise ValueError("Unexpected file size")
        dest = directory / (str(index) + ext)
        sha = hashlib.sha256()
        with dest.open("xb") as out:
            for part_index, h in enumerate(item["parts"]):
                if not re.fullmatch("[0-9a-f]{64}", h):
                    raise ValueError("Invalid chunk ID")
                chunk = read_part("studio:upload-part:" + h)
                expected = min(8388608, size - part_index*8388608)
                if not chunk or len(chunk) != expected or hashlib.sha256(chunk).hexdigest() != h:
                    raise ValueError("Missing or changed upload chunk")
                sha.update(chunk)
                out.write(chunk)
        assets.append(dict(name=item["name"],size=size,sha256=sha.hexdigest(),path=dest))
    return assets


def creative_library(memory=None):
    if __package__:
        from .creative_library import CreativeLibrary
    else:
        from creative_library import CreativeLibrary
    return CreativeLibrary(memory)


def import_uploads(d, keys, read_json, read_part, memory=None):
    library = None
    for key in keys:
        ident = key.removeprefix("studio:phone-upload:")
        if not re.fullmatch("[0-9a-f]{64}", ident):
            raise ValueError("Invalid phone receipt")
        dest = "phone-uploads/" + ident + ".json"
        if library is None:
            library = creative_library(memory)
        prior = d.read_json(dest)
        packet_path = "phone-handoffs/" + ident + ".json"
        if prior:
            packet = library.packet(prior)
            if d.read_json(packet_path) != packet:
                d.put_json(packet_path, packet)
            continue
        record = read_json(key)
        with tempfile.TemporaryDirectory(dir=d.temp) as temp:
            files = unpack(record, ident, read_part, Path(temp))
            saved = []
            for f in files:
                path = f.pop("path")
                name = "TF_" + f["sha256"] + path.suffix
                remote = d.source + name
                d.rc("copyto",str(path),remote,"--immutable","--drive-skip-shortcuts")
                stat = json.loads(d.rc("lsjson",remote,"--stat","--hash-type","md5","--drive-skip-shortcuts"))
                with path.open("rb") as source:
                    md5 = hashlib.file_digest(source,"md5").hexdigest()
                if not stat.get("ID") or stat["Size"] != f["size"] or stat["Hashes"]["md5"] != md5:
                    raise ValueError("Drive readback mismatch")
                saved.append(dict(**f,drive_id=stat["ID"],intake_name=name))
            receipt = dict(version=1,id=ident,note=record["note"],files=saved)
            d.put_json(dest,receipt)
            if d.read_json(dest) != receipt:
                raise ValueError("Batch note readback mismatch")
            d.put_json(packet_path, library.packet(receipt))


def zed_handoff(receipt, directory, references, memory=None):
    """Join only the originals whose complete bytes agree with the saved batch."""
    if not receipt.get("note", "").strip() or not receipt.get("files"):
        raise ValueError("Incomplete Studio receipt")
    media = []
    for asset in receipt["files"]:
        sha = asset["sha256"]
        suffix = Path(asset["name"]).suffix.lower()
        if not re.fullmatch("[0-9a-f]{64}", sha) or asset["intake_name"] != "TF_"+sha+suffix:
            raise ValueError("Invalid original reference")
        path = directory / asset["intake_name"]
        with path.open("rb") as original:
            if path.stat().st_size != asset["size"] or hashlib.file_digest(original,"sha256").hexdigest() != sha:
                raise ValueError("Selected original changed")
        media.append(dict(name=asset["name"],sha256=sha,path=str(path.resolve())))
    return dict(creative_library(memory).packet(receipt), media=media, approved_references=references)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Verify a Studio phone batch for Zed")
    parser.add_argument("receipt", type=Path)
    parser.add_argument("media", type=Path)
    parser.add_argument("--references", type=Path)
    parser.add_argument("--day-memory", type=Path, help="Existing private Studio story index")
    args = parser.parse_args()
    receipt = json.loads(args.receipt.read_text(encoding="utf-8-sig"))
    references = json.loads(args.references.read_text(encoding="utf-8-sig")) if args.references else creative_library().refs
    memory = json.loads(args.day_memory.read_text(encoding="utf-8-sig")) if args.day_memory else None
    print(json.dumps(zed_handoff(receipt, args.media, references, memory), indent=2))
