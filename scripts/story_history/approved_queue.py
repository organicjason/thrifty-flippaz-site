"""Approved post queue for the posters (#264, option C). Dry run only: this never posts.

Jay approves a story output (from history.py) by adding an approval receipt to a private queue file. The receipt is bound
to the exact subject, channel, purpose, caption and ordered media digests, so an edited caption, a swapped photo or a
reordered carousel invalidates it. At dispatch time the poster rebuilds story history from current sales, holds and
the feed, then runs plan(): every receipt is checked again against that fresh history and the posting log, and only
entries that still pass come out as "ready". The poster's own eligibility check stays the last gate.

    No queue file      -> mode "control": the existing feed-based posting runs unchanged.
    Malformed queue    -> mode "hold": nothing from the queue posts, and nothing silently falls back.

Usage (dry run):
    python3 scripts/story_history/approved_queue.py --history /private/history.json --queue /private/approved.json \
        --posted data/ig/posted.json --as-of 2026-12-14
"""
import argparse
import hashlib
import json
import re
from collections import Counter
from urllib.parse import urlsplit
from datetime import date, timedelta
from pathlib import Path

VERSION = 1
WINDOW_DAYS = 7
CHANNELS = ("instagram", "facebook")
# purpose -> how history.py routes it, and which posting-log keys already count as posted for it
PURPOSES = {
    "shop": dict(match=lambda o: o["content_type"] == "the_shop" and not o.get("series"),
                 receipts=lambda slug: [slug, "sold-" + slug, "sold-prices-" + slug]),
    "what_sold": dict(match=lambda o: o.get("series") == "What_Sold",
                      receipts=lambda slug: ["sold-" + slug, "sold-prices-" + slug]),
    "treasure": dict(match=lambda o: o.get("series") == "Treasure_Acquired",
                     receipts=lambda slug: ["treasure-" + slug]),
}
FIELDS = ("id", "subject", "channel", "purpose", "caption", "media", "approved_by", "approved_on", "digest")


def key(purpose, subject, channel):
    """The one receipt ID for an approval; also its posting-log key."""
    return f"{purpose}:{subject}:{channel}"


def digest(subject, channel, purpose, caption, media, approved_by, approved_on):
    """sha256 over the approved content, approver and date; media order matters."""
    body = json.dumps(dict(subject=subject, channel=channel, purpose=purpose, caption=caption,
                           media=[[m["id"], m["sha256"]] for m in media],
                           approved_by=approved_by, approved_on=approved_on),
                      sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf8")).hexdigest()


def approve(history, subject, channel, purpose, caption, media_ids, approved_by, approved_on, *, destination=None):
    """Make an approval receipt for one history output. Raises if it isn't currently in review."""
    out = _output(history, subject, purpose)
    if out is None or out["stage"] != "review":
        raise ValueError("Only an output in review can be approved")
    media = [dict(id=k, sha256=history["assets"][k]["sha256"]) for k in media_ids]
    receipt = dict(id=key(purpose, subject, channel), subject=subject, channel=channel, purpose=purpose, caption=caption, media=media,
                approved_by=approved_by, approved_on=approved_on,
                digest=digest(subject, channel, purpose, caption, media, approved_by, approved_on))


    if destination is not None:
        if approved_by!="Jay" or channel not in CHANNELS or not caption.strip():
            raise ValueError("Missing owner approval")
        receipt["poster"] = _destination(receipt, history, destination)
        receipt["binding"] = _binding(receipt)
    return receipt


def _binding(receipt):
    return hashlib.sha256(json.dumps([receipt["digest"],receipt["poster"]],
        ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def _destination(receipt, history, destination):
    """Bind an explicit approval to the exact feed revision. Never guess a URL from a Drive ID."""
    purpose=receipt["purpose"]
    slug=history["units"][receipt["subject"]]["slug"]
    expected={"shop":slug,"what_sold":"sold-"+slug}.get(purpose)
    if not expected or destination.get("id")!=expected or destination.get("caption")!=receipt["caption"]:
        raise ValueError("Destination subject or caption mismatch")
    urls=destination.get("images",[])
    urls=urls[:8] if len(urls)>1 else [destination.get("image_url")]
    if not urls or len(urls)!=len(receipt["media"]) or len(set(urls))!=len(urls):
        raise ValueError("Destination order or count mismatch")
    media=[]
    for url,source in zip(urls,receipt["media"]):
        if not isinstance(url,str) or urlsplit(url).scheme!="https" or not urlsplit(url).netloc:
            raise ValueError("Expected an exact HTTPS media URL")
        if not re.fullmatch(r"[0-9a-f]{64}",source["sha256"]):
            raise ValueError("Expected SHA-256")
        media.append(dict(id=url,sha256=source["sha256"]))
    values=dict(subject=expected,channel=receipt["channel"],purpose=purpose,caption=receipt["caption"],
                media=media,approved_by=receipt["approved_by"],approved_on=receipt["approved_on"])
    return dict(values,id=key(purpose,expected,receipt["channel"]),digest=digest(**values))


def poster_queue(queue, history, posted, today, feed):
    """Build a private KV payload. No publication or credential access. Never promote an old receipt."""
    held=dict(version=VERSION,approvals=[])
    if not _wellformed(queue) or not isinstance(feed,dict) or posted is None:
        return held
    counts=Counter(e["id"] for e in queue["approvals"])
    for e in queue["approvals"]:
        if counts[e["id"]]!=1 or not e.get("poster") or check(e,history,posted,today,set()):
            continue
        try:
            target=feed[e["poster"]["subject"]]
            if e.get("binding")!=_binding(e) or _destination(e,history,target)!=e["poster"]:
                continue
            if target["kind"]!={"shop":"item","what_sold":"sold"}[e["purpose"]]:
                continue
        except (ValueError,TypeError,KeyError,AttributeError):
            continue
        held["approvals"].append(e["poster"])
    return held


def _output(history, subject, purpose):
    rule = PURPOSES.get(purpose)
    found = [o for o in history["outputs"] if o["subject"] == subject and rule and rule["match"](o)]
    return found[0] if len(found) == 1 else None


def _wellformed(queue):
    if (not isinstance(queue, dict) or type(queue.get("version")) is not int or queue["version"] != VERSION
            or not isinstance(queue.get("approvals"), list)):
        return False
    for e in queue["approvals"]:
        if not isinstance(e, dict) or any(f not in e for f in FIELDS) or not isinstance(e["media"], list):
            return False
        if not all(isinstance(e[f], str) for f in FIELDS if f != "media"):
            return False
        if not all(isinstance(m, dict) and isinstance(m.get("id"), str) and isinstance(m.get("sha256"), str)
                   for m in e["media"]):
            return False
        try:
            date.fromisoformat(e["approved_on"])
        except (TypeError, ValueError):
            return False
    return True


def check(e, history, posted, today, seen):
    """Reason this receipt can't post now, or None."""
    if e["channel"] not in CHANNELS or e["purpose"] not in PURPOSES:
        return "unsupported channel or purpose"
    if e["id"] != key(e["purpose"], e["subject"], e["channel"]):
        return "receipt id mismatch"
    if digest(e["subject"], e["channel"], e["purpose"], e["caption"], e["media"],
              e["approved_by"], e["approved_on"]) != e["digest"]:
        return "content changed after approval"          # edited caption, media order, approver or date
    if not e["caption"].strip() or not e["approved_by"].strip():
        return "no approved caption"
    if e.get("revoked") or e["approved_by"]!="Jay":
        return "approval missing or revoked"
    if not today - timedelta(days=WINDOW_DAYS - 1) <= date.fromisoformat(e["approved_on"]) <= today:
        return "outside window"
    slot = (e["subject"], e["channel"], e["purpose"])
    if slot in seen:
        return "duplicate approval"
    seen.add(slot)
    unit = history["units"].get(e["subject"], {})
    status = unit.get("status")
    if e["purpose"] == "shop" and status != "available":
        return status or "unknown status"             # a sale or hold since approval: never a Shop post
    out = _output(history, e["subject"], e["purpose"])
    if out is None:
        return "not in current story history"
    if out["stage"] != "review":
        return "history: " + (out.get("reason") or out["stage"])
    if not e["media"]:
        return "no media"
    if len({m["id"] for m in e["media"]}) != len(e["media"]) or len({m["sha256"] for m in e["media"]}) != len(e["media"]):
        return "duplicate media"
    assets = history["assets"]
    for m in e["media"]:
        a = assets.get(m["id"])
        if a is None or a.get("private") or not a.get("cleared"):
            return "private or unknown source"
        if a.get("sha256") != m["sha256"]:
            return "source changed after approval"
        if m["id"] not in out["sources"]:
            return "source not routed for this output"
        if e["purpose"] == "shop" and m["id"] not in unit.get("product", []):
            return "only product photos can show the item"
    if e["purpose"] == "what_sold":
        sale = unit.get("sale") or {}
        if status != "sold" or not sale.get("date") or sale.get("price") is None:
            return "verify transaction"
    slug = unit.get("slug") or e["subject"]
    if posted is None:
        return "missing posting history"
    if key(e["purpose"], e["subject"], e["channel"]) in posted or any(k in posted for k in PURPOSES[e["purpose"]]["receipts"](slug)):
        return "already posted"
    return None


def plan(queue, history, posted, today):
    """Deterministic dry-run plan. queue=None means no queue file (control)."""
    if queue is None:
        return dict(mode="control", ready=[], held=[])
    if not _wellformed(queue):
        return dict(mode="hold", reason="malformed queue", ready=[], held=[])
    ready, held, seen = [], [], set()
    for e in sorted(queue["approvals"], key=lambda x: (x["approved_on"], x["id"], x["digest"])):
        reason = check(e, history, posted, today, seen)
        row = dict(id=e["id"], subject=e["subject"], channel=e["channel"], purpose=e["purpose"], digest=e["digest"])
        (held if reason else ready).append(dict(row, reason=reason) if reason else row)
    return dict(mode="approved_queue", ready=ready, held=held)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--history", required=True, type=Path, help="history.py output built at dispatch time")
    p.add_argument("--queue", type=Path)
    p.add_argument("--posted", type=Path)
    p.add_argument("--as-of", type=date.fromisoformat, required=True)
    p.add_argument("--poster-feed",type=Path,help="Private export for matching, explicitly approved feed revisions only")
    a = p.parse_args()
    queue = None                                   # control only when no queue file exists
    if a.queue and a.queue.exists():
        try:
            queue = json.loads(a.queue.read_text(encoding="utf8"))
        except ValueError:
            queue = "malformed"
        if queue is None:
            queue = "malformed"                    # a present file holding JSON null is a hold, never control
    posted = json.loads(a.posted.read_text(encoding="utf8")) if a.posted and a.posted.exists() else None
    history = json.loads(a.history.read_text(encoding="utf8"))
    if a.poster_feed:
        feed=json.loads(a.poster_feed.read_text(encoding="utf8"))
        result=poster_queue(queue,history,posted,a.as_of,feed)
    else:
        result=plan(queue,history,posted,a.as_of)
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__ == "__main__":
    main()
