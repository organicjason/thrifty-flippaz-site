"""Studio bridge (#270): turn Reel outputs in review into Studio requests. Dry run by default; never posts.

    python3 scripts/story_history/studio_request.py --history /private/history.json            # print requests
    python3 scripts/story_history/studio_request.py --history /private/history.json --write /private/studio-request.txt

Notes come only from the events themselves (date, summary, unit names, recorded paid_cents), so the director
gets no facts Jay didn't record. Held outputs, outputs with fewer than two distinct videos, and outputs whose
videos an existing private preview or historical plan already covers produce no request.
"""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIDEO = (".mov", ".mp4", ".m4v")
ID = re.compile(r"^[A-Za-z0-9_-]{20,}$")


def money(cents):
    return f"${cents // 100}" if cents % 100 == 0 else f"${cents / 100:.2f}"


def events_for(history, output):
    subject = output["subject"]
    if subject.startswith("week/"):
        return [history["events"][k] for k in history["week"] if k in history["events"]]
    if subject in history["events"]:
        return [history["events"][subject]]
    unit = history["units"].get(subject)
    return [history["events"][k] for k in (unit or {}).get("events", []) if k in history["events"]]


def notes(history, output, ids, *, preserve_lines=False):
    """Facts only from events that contribute eligible footage to this request."""
    parts = []
    chosen = set(ids)
    events = [e for e in events_for(history, output) if any(m.get("id") in chosen for m in e.get("media", []))]
    for e in sorted(events, key=lambda e: (e["date"], e["id"])):
        line = f"{e['date']}. {e.get('summary', '').strip()}".strip()
        for uid, fields in sorted(e.get("units", {}).items()):
            name = fields.get("name") or history["units"].get(uid, {}).get("name")
            paid = fields.get("paid_cents")
            if name and paid is not None:
                line += f" {name}: paid {money(paid)}."
            elif name:
                line += f" {name}."
        parts.append(line if preserve_lines else " ".join(line.split()))
    return ("\n" if preserve_lines else " ").join(parts)


def request(history, output):
    """(request text, None) or (None, reason)."""
    if output.get("format") != "Reel":
        return None, "not a Reel"
    if output["stage"] != "review":
        return None, output.get("reason") or output["stage"]
    assets = history["assets"]
    for field in ("subject", "series", "plot_id", "content_type"):
        if any(c in str(output.get(field) or "") for c in "\r\n"):
            return None, "unsafe field"
    owner = output.get("owner_bundle") is True
    refs = {m["id"]:m for e in events_for(history,output) for m in e.get("media",[])} if owner else {}
    ids, digests = [], set()
    for k in dict.fromkeys(output["sources"]):
        a = assets.get(k, {})
        ref = refs.get(k,{})
        if owner and ref.get("kind")=="screenshot":
            continue  # context only, never stage a raw screen
        if owner and ref.get("sha256") and ref["sha256"]!=a.get("sha256"):
            return None, "selected source changed or is not indexed"
        # positive clearance only: an explicit index decision or a digest-matched public label (history.catalog)
        if not (ID.fullmatch(k) and a.get("cleared") is True and not a.get("private") and a.get("sha256")):
            if owner:
                return None, "selected source awaits review; do not drop story beats"
            continue
        if a["sha256"] in digests:
            continue                                  # an alias of footage already listed
        digests.add(a["sha256"])
        ids.append(k)
    videos = [k for k in ids if assets[k].get("name", "").lower().endswith(VIDEO)]
    if len(videos) < 2:
        return None, "needs two distinct videos"
    by_digest = {}
    for a in assets.values():
        for e in a.get("edits", []):
            if a.get("sha256") and (e.get("plan") or e.get("graph")):
                by_digest.setdefault(a["sha256"], set()).add(e.get("plan") or e["graph"])
    covered = None
    for k in videos:
        plans = by_digest.get(assets[k]["sha256"], set())
        covered = plans if covered is None else covered & plans
    if covered and not owner:
        return None, "already rendered in " + sorted(covered)[0]
    text = notes(history, output, ids)
    if not text:
        return None, "no recorded facts"
    head = (f"# Studio request from story history (#270): {output['subject']} "
            f"({output.get('series') or output.get('content_type')}, {output.get('plot_id')}). Edit by hand or regenerate.\n"
            "# Lines: \"motion: b\", \"notes: ...\" (recorded facts only) and Drive file IDs (videos and stills).\n")
    bundle = "bundle: "+output["subject"][7:]+"\n" if owner else ""
    intent = ''
    if output.get('series'):
        bible=json.loads((ROOT/'config/story_bible.json').read_text())
        series=output['series']
        spec=bible['series'].get(series)
        if spec is None or (output.get('content_type') and output['content_type']!=spec['content_type']):
            return None, "unknown or inconsistent series intent"
        intent="series: "+series+"\n"
    body = head + bundle + intent + "motion: b\nnotes: " + text + "\nnotes_json: " + json.dumps(notes(history,output,ids,preserve_lines=True),ensure_ascii=False) + "\n" + "".join(k + "\n" for k in ids)
    if list(dict.fromkeys(re.findall(r"^[A-Za-z0-9_-]{20,}$", body, re.M))) != ids:
        return None, "request parse mismatch"        # what workspace.request_ids() would stage
    return body, None


def plan(history):
    ready, held = [], []
    for o in sorted(history["outputs"], key=lambda o: (o["subject"], o.get("series") or "", o["format"])):
        if o.get("format") != "Reel":
            continue
        text, reason = request(history, o)
        (held if reason else ready).append(dict(subject=o["subject"], series=o.get("series"), request=text)
                                           if not reason else dict(subject=o["subject"], series=o.get("series"), reason=reason))
    return dict(ready=ready, held=held)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--history", required=True, type=Path)
    p.add_argument("--write", type=Path, help="create a private request outside the checkout")
    a = p.parse_args()
    out = plan(json.loads(a.history.read_text(encoding="utf8")))
    if a.write and out["ready"]:
        import os
        if a.write.resolve().is_relative_to(ROOT):
            p.error("Keep private requests outside the repository")
        with os.fdopen(os.open(a.write,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w",encoding="utf8") as f:
            f.write(out["ready"][0]["request"])
        print(json.dumps(dict(ready=len(out["ready"]),held=len(out["held"]))))
        return
    print(json.dumps(out, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
