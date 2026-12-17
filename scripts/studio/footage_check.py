
.cursorrules
.github/
.gitignore
AGENTS.md
CLAUDE.md
GEMINI.md
README.md
astro.config.mjs
automation/
build/
config/
data/
docs/
functions/
ops/
package-lock.json
package.json
public/
reels/
scripts/
site-health.md
src/
templates/
tracker-internal.md
tsconfig.json
workers/
"""Private, offline Studio footage selection. No provider, uploads or request writes."""

import argparse
from collections import Counter, defaultdict
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

import direct
from workspace import ROOT, digest
from video_labels import normalize_rows

GRID = direct.render.GRID
ID = re.compile(r"[A-Za-z0-9_-]{20,}")


def unique(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError("duplicate field")
        data[key] = value
    return data


def batches(folder):
    rows, ids = {}, {}
    for path in sorted(folder.glob("media-labels-*.json")):
        if path.is_symlink() or path.stat().st_size > 4_000_000:
            raise ValueError("unsafe batch")
        doc = json.loads(path.read_text(), object_pairs_hook=unique)
        if doc["version"] != 1 or not isinstance(doc["labels"], dict):
            raise ValueError("unsupported batch")
        for key, row in doc["labels"].items():
            if (
                not re.fullmatch("[a-f0-9]{64}", key)
                or rows.setdefault(key, row) != row
            ):
                raise ValueError("bad or conflicting digest")
            if not isinstance(row, dict) or not isinstance(row.get("ids", []), list):
                raise ValueError("malformed label")
            for file_id in row.get("ids", []):
                if not ID.fullmatch(file_id) or ids.setdefault(file_id, key) != key:
                    raise ValueError("ambiguous ID")
    if not rows:
        raise ValueError("missing labels")
    return normalize_rows(rows), ids


def duration(path):
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=duration:format=duration",
            "-of",
            "json",
            str(path.resolve()),
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )
    data = json.loads(result.stdout)
    seconds = float(data["format"]["duration"])
    video = float(data["streams"][0]["duration"])
    if result.stderr or not all(math.isfinite(x) and x > 0 for x in (seconds, video)):
        raise ValueError("bad video")
    return seconds, min(seconds, video)


def ranges(policy, seconds):
    # Mirror the director's source_use and illustration restrictions. No time reuse.
    if not policy["windows"]:
        yield 0, seconds, policy["use"]
    else:
        for w in policy["windows"]:
            if w["evergreen"] or policy["item_specific"]:
                yield w["start"], min(seconds, w["end"]), w["use"]


def slots(source):
    parts = []
    for start, end, use in ranges(source["policy"], source["usable_end"]):
        # Start inside the reviewed range even when it begins between video frames.
        pos = math.ceil(start * direct.render.FPS) / direct.render.FPS
        while pos + GRID <= end and len(parts) < 12:
            parts.append(
                dict(
                    piece="callout",
                    label="Timing check",
                    src=source["src"],
                    at=pos,
                    dur=GRID,
                    source_use=use,
                )
            )
            pos += GRID
    return parts


def choose(sources):
    """Build a video-only timing probe and ask the real director to validate it."""
    pool = [
        (s, slots(s))
        for s in sorted(sources, key=lambda s: (not s.get("requested"), s["digest"]))
    ]
    available = [(s, parts) for s, parts in pool if parts]
    counts = dict(
        matched=len(pool),
        usable=len(available),
        seconds=sum(len(parts) * GRID for _, parts in pool),
    )
    counts["clips"] = [
        dict(
            file=s["src"],
            subject=s["policy"]["subject"],
            usable_grid_seconds=len(parts) * GRID,
            reason=(
                None
                if parts
                else (
                    "no director-approved ranges"
                    if not list(ranges(s["policy"], s["usable_end"]))
                    else "shorter than one whole grid interval"
                )
            ),
        )
        for s, parts in pool
    ]
    if len(available) < 2:
        return dict(**counts, hold="needs two usable videos")
    target = 15 if sum(s["seconds"] for s, _ in available) >= 20 else 10
    # Round robin prevents padding with the longest source.
    shots = []
    for i in range(int(target / GRID)):
        for _, parts in available:
            if i < len(parts) and len(shots) * GRID < target:
                shots.append(parts[i])
    selected = [s for s, _ in available if any(t["src"] == s["src"] for t in shots)]
    if len(shots) * GRID < target:
        return dict(**counts, hold="insufficient reviewed video time", target=target)
    if direct.validate({"shots": shots}, selected, "", {}):
        return dict(**counts, hold="director rejected timing or balance", target=target)
    return dict(**counts, hold=None, target=target, timing=shots)


def check(labels, media, request=None):
    rows, ids = batches(labels)
    asked = set()
    if request:
        tokens = {x for x in request.read_text().splitlines() if ID.fullmatch(x)}
        if not tokens or not tokens <= ids.keys():
            raise ValueError("unmatched request")
        asked = {ids[t] for t in tokens}
    groups = defaultdict(list)
    seen, reasons = set(), Counter()
    for path in sorted(media.iterdir()):
        if (
            path.is_symlink()
            or not path.is_file()
            or not direct.render.is_video(path.name)
        ):
            continue
        key = digest(path)
        if key in seen:
            reasons["duplicate"] += 1
            continue
        seen.add(key)
        row = rows.get(key)
        policy = direct.source_policy(row, "video")
        if (
            not policy
            or not row.get("session")
            or row.get("label_source", "reviewed") != "reviewed"
            or row.get("reviewed", True) is not True
        ):
            reasons["private or unverified"] += 1
            continue
        if path.name.lower().startswith(("screenrecording", "screen recording")):
            reasons["screen"] += 1
            continue
        seconds, limit = duration(path)
        if policy["windows"] and abs(seconds - row["duration"]) > 0.05:
            reasons["duration mismatch"] += 1
            continue
        groups[row["session"]].append(
            dict(
                src=path.name,
                kind="video",
                digest=key,
                requested=key in asked,
                policy=policy,
                seconds=round(seconds, 2),
                usable_end=min(limit, round(seconds, 2)),
            )
        )
    report = dict(publish=False, exclusions=dict(reasons), sessions={})
    if request:
        report["requested"] = dict(
            distinct=len(asked),
            private=sum(rows[k]["private"] for k in asked),
            matched=sum(
                s["digest"] in asked for group in groups.values() for s in group
            ),
        )
    for session, group in sorted(groups.items()):
        anchors = [s for s in group if s["digest"] in asked]
        if request and not anchors:
            continue
        result = choose(group)
        if request:
            result["original"] = choose(anchors)
            if not any(slots(s) for s in anchors):
                result.pop("timing", None)
                result["hold"] = "no usable requested anchor"
        report["sessions"][session] = result
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("labels", "media", "request", "report"):
        p.add_argument("--" + name, type=Path, required=name != "request")
    args = p.parse_args()
    if args.report.resolve().is_relative_to(ROOT) or args.report.suffix != ".json":
        raise ValueError("use new private JSON outside repository")
    report = check(args.labels, args.media, args.request)
    with os.fdopen(
        os.open(args.report, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
    ) as out:
        json.dump(report, out, indent=2, allow_nan=False)
    candidates = list(report["sessions"].values())
    passed = sum(not c["hold"] for c in candidates)
    print(
        "Sessions:",
        len(candidates),
        "| video timing fits:",
        passed,
        "| private review only",
    )
    return 0 if passed else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        OSError,
        KeyError,
        TypeError,
        IndexError,
        ValueError,
        subprocess.SubprocessError,
    ):
        sys.exit(
            "Footage check failed. Check local inputs and use a fresh private report path."
        )
