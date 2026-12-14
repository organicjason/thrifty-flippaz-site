"""Studio bridge (#270): turn Reel outputs in review into Studio requests. Dry run by default; never posts.

    python3 scripts/story_history/studio_request.py --history /private/history.json            # print requests
    python3 scripts/story_history/studio_request.py --history /private/history.json --write     # replace config/studio-request.txt

Notes come only from the events themselves (date, summary, unit names, recorded paid_cents), so the director
gets no facts Jay didn't record. Held outputs, outputs with fewer than two distinct videos, and outputs whose
videos an existing 04_READY_TO_POST plan already covers produce no request.
"""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REQUEST = ROOT / "config/studio-request.txt"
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


def notes(history, output):
    parts = []
    for e in sorted(events_for(history, output), key=lambda e: (e["date"], e["id"])):
        line = f"{e['date']}. {e.get('summary', '').strip()}".strip()
        for uid, fields in sorted(e.get("units", {}).items()):
            name = fields.get("name") or history["units"].get(uid, {}).get("name")
            paid = fields.get("paid_cents")
            if name and paid is not None:
                line += f" {name}: paid {money(paid)}."
            elif name:
                line += f" {name}."
        parts.append(" ".join(line.split()))
    return " ".join(parts)


def request(history, output):
    """(request text, None) or (None, reason)."""
    if output.get("format") != "Reel":
        return None, "not a Reel"
    if output["stage"] != "review":
        return None, output.get("reason") or output["stage"]
    assets = history["assets"]
    ids = [k for k in dict.fromkeys(output["sources"])
           if k in assets and not assets[k].get("private") and ID.match(k)]
    videos = [k for k in ids if assets[k].get("name", "").lower().endswith(VIDEO)]
    if len({assets[k].get("sha256", k) for k in videos}) < 2:
        return None, "needs two distinct videos"
    covered = None
    for k in videos:
        plans = {e["plan"] for e in assets[k].get("edits", []) if e.get("plan")}
        covered = plans if covered is None else covered & plans
    if covered:
        return None, "already rendered in " + sorted(covered)[0]
    text = notes(history, output)
    if not text:
        return None, "no recorded facts"
    head = (f"# Studio request from story history (#270): {output['subject']} "
            f"({output.get('series') or output.get('content_type')}, {output.get('plot_id')}). Edit by hand or regenerate.\n"
            "# Lines: \"motion: b\", \"notes: ...\" (recorded facts only) and Drive file IDs (videos and stills).\n")
    return head + "motion: b\nnotes: " + text + "\n" + "".join(k + "\n" for k in ids), None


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
    p.add_argument("--write", action="store_true", help="replace config/studio-request.txt with the first ready request")
    a = p.parse_args()
    out = plan(json.loads(a.history.read_text(encoding="utf8")))
    if a.write and out["ready"]:
        REQUEST.write_text(out["ready"][0]["request"], encoding="utf8")
    print(json.dumps(out, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
