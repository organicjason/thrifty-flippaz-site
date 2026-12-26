"""Private timeline join. A capture is evidence of timing, never clearance or a sale."""
from collections import Counter
from datetime import datetime
from math import isfinite

from mobile_bundles import ID, SHA, KINDS, PT, capture_order, digest


def records(timeline):
    rows = []
    for ident, source in timeline.get("files", {}).items():
        stamp = source.get("captured")
        sha = source.get("sha256")
        if (not ID.fullmatch(ident) or not SHA.fullmatch(sha or "")
                or source.get("kind") not in KINDS
                or type(stamp) not in (int, float) or not isfinite(stamp) or stamp <= 0
                or source.get("basis") in (None, "", "undated", "upload_time", "modified_time")):
            continue
        rows.append(dict(id=ident, sha=sha, captured=stamp, kind=source["kind"],
                         camera_order=source.get("camera_order"), basis=source["basis"],
                         day=datetime.fromtimestamp(stamp, PT).date().isoformat()))
    return sorted(rows, key=lambda r: (capture_order(r), r["id"]))


def connect(rows, mapping):
    """Scope to whole Pacific days between selected originals, including intervening days."""
    by_id = {r["id"]: r for r in rows}
    selected = {}
    for name, meta in mapping.items():
        row = by_id.get(meta["id"])
        if not row or row["sha"] != meta["sha256"]:
            raise ValueError("Missing or changed capture identity")
        selected[name] = row
    days = [r["day"] for r in selected.values()]
    first, last = min(days), max(days)
    window = [r for r in rows if first <= r["day"] <= last]
    positions = {r["id"]: i for i, r in enumerate(window)}
    counts = {}
    for row in window:
        counts.setdefault(row["day"], Counter())[row["kind"]] += 1
    # Keep raw IDs private. The director gets selected positions and one daily summary.
    binding = digest(window)
    context = {name: dict(position=positions[r["id"]], day=r["day"], captured=r["captured"],
                          kind=r["kind"], window_sha256=binding) for name, r in selected.items()}
    context[min(context, key=lambda n: context[n]["position"])]["daily_records"] = counts
    return window, context
