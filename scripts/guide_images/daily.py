"""Sweep the entire guide inventory. Discovery only, independent of article generation."""

import argparse
import concurrent.futures
import datetime
import json
import os
from pathlib import Path
import re
import threading
import time
import find

SUBJECTS = json.loads(Path(__file__).with_name("subjects.json").read_text())
LICENSE = re.compile(r"(?:Public domain|CC0|CC BY(?:-SA)? [1-4]\.0|CC BY(?:-SA)? 2\.5)")
BASE = "https://www.thriftyflippaz.com/guides/"


def terms(t):
    return (
        set(re.findall(r"[a-z0-9]{3,}", t.casefold()))
        - find.STOP
        - {"label", "detail", "example"}
    )


def usable(c):
    if (
        not LICENSE.fullmatch(c.get("license") or "")
        or not (c.get("creator") or "").strip()
        or "@" in c["creator"]
    ):
        return False
    if not isinstance(c.get("title"), str) or not c.get("title"):
        return False
    if c.get("source") != "Wikimedia Commons" or not (c.get("page") or "").startswith(
        "https://commons.wikimedia.org/wiki/File:"
    ):
        return False
    if c["license"].startswith("CC BY"):
        code, v = c["license"][3:].lower().split()
        if not re.fullmatch(
            r"https?://creativecommons\.org/licenses/"
            + code
            + "/"
            + re.escape(v)
            + r"(/(deed\.en)?)?",
            c.get("license_url") or "",
        ):
            return False
    return (c.get("image") or "").startswith(
        ("https://upload.wikimedia.org/", "https://thumb.wikimedia.org/")
    )


def shortlist(results, query, known):
    selected = []
    for c in results:
        title = c.get("title") or ""
        if not usable(c) or c["page"] in known or find.JUNK_TITLE.search(title):
            continue
        if re.search(
            r"matchbox label|template|\b(?:coin|postage) stamp of |^stamp of |\.djvu|book scan|cigarette card template",
            title,
            re.I,
        ):
            continue
        matches = terms(title) & terms(query)
        weak = {
            "mark",
            "marks",
            "model",
            "number",
            "tag",
            "back",
            "front",
            "collection",
            "stamp",
            "logo",
            "501",
            "shirt",
            "name",
            "union",
            "vintage",
            "old",
        }
        if not matches - weak or (len(terms(query)) >= 3 and len(matches) < 2):
            continue
        selected.append((len(matches), c))
    out = []
    for _, c in sorted(selected, key=lambda x: -x[0]):
        if c["page"] not in {v["page"] for v in out}:
            out.append(c)
    return out[:5]


def plan(slug, title, previous):
    queries = SUBJECTS.get(slug) or [
        re.sub(r"^(how to |where to |is my |are my )", "", title.lower()).strip("?")[
            :80
        ]
    ]
    n = previous.get("next", 0)
    # Cycle across details first, then deeper result pages. Revisit new arrivals.
    # Revisit the first page between deeper passes, including low-volume subjects.
    return queries[n % len(queries)], (0, 10, 0, 20)[(n // len(queries)) % 4]


def search(rows, root, day, lookup, pace=1.15, workers=3):
    history = root / "history.json"
    past = json.loads(history.read_text()) if history.exists() else {}
    active = set(os.getenv("GUIDE_PHOTO_EXCLUDE", "").split(","))
    result = {}
    queries = {}
    for _, _, slug, path, meta, body in rows:
        q, offset = plan(slug, meta["title"], past.get(slug, {}))
        queries.setdefault((q, offset), []).append(slug)
        result[slug] = dict(
            # Ordinary editorial photos are not captioned identification figures.
            photos=body.count('class="tf-idfig"'),
            query=q,
            offset=offset,
            held=slug in active,
            candidates=[],
            title=meta["title"],
        )
    lock = threading.Lock()
    next_call = [0.0]

    def request(key):
        with lock:
            time.sleep(max(0, next_call[0] - time.monotonic()))
            next_call[0] = time.monotonic() + pace
        try:
            return lookup(key[0], offset=key[1], attempts=1, timeout=18)
        except (ValueError, TypeError, KeyError, OSError):
            return None

    existing = {s: Path(p).read_text() for _, _, s, p, _, _ in rows}
    root.mkdir(exist_ok=True, parents=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {pool.submit(request, k): (k, slugs) for k, slugs in queries.items()}
        # Round robin. A weak term or a provider failure must not strand a guide.
        for attempt in range(3):
            retry = {}
            for job in concurrent.futures.as_completed(jobs):
                key = jobs[job][0]
                found = job.result()
                for slug in jobs[job][1]:
                    entry = result[slug]
                    state = past.setdefault(slug, dict(next=0, seen=[]))
                    seen = set(state["seen"])
                    options = shortlist(found or [], key[0], seen)
                    options = [c for c in options if c["page"] not in existing[slug]]
                    entry.setdefault("attempts", []).append(
                        {
                            "query": key[0],
                            "offset": key[1],
                            "response": "error" if found is None else "ok",
                            "matches": len(options),
                        }
                    )
                    if not options and (
                        attempt == 0
                        or (
                            attempt == 1
                            and all(t["response"] == "error" for t in entry["attempts"])
                        )
                    ):
                        alt = plan(
                            slug, entry["title"], dict(next=state["next"] + attempt + 1)
                        )
                        retry.setdefault(alt, []).append(slug)
                        continue
                    entry.update(query=key[0], offset=key[1], candidates=options)
                    ok = any(t["response"] == "ok" for t in entry["attempts"])
                    entry["status"] = (
                        "review"
                        if options
                        else "no new match" if ok else "provider error"
                    )
                    if ok:
                        state["next"] += len(entry["attempts"])
                    state["seen"] = sorted(seen | {c["page"] for c in options})

            if not retry:
                break
            jobs = {pool.submit(request, k): (k, slugs) for k, slugs in retry.items()}
    return result, past


def store(root, day, report, history):
    entries = list(report.values())
    counts = dict(
        guides=len(report),
        searched=sum(e["status"] != "provider error" for e in entries),
        with_candidates=sum(bool(e["candidates"]) for e in entries),
        unique_sources=len({c["page"] for e in entries for c in e["candidates"]}),
        without_figures=sum(not e["photos"] for e in entries),
    )
    summary = (
        f"## Guide photos · {day}\n\n{counts['searched']} of {counts['guides']} searches returned. "
        f"{counts['with_candidates']} guides have candidates from {counts['unique_sources']} distinct files. "
        f"{counts['without_figures']} guides had no ID figure at search time. These are review candidates only.\n"
    )
    lines = [
        summary,
        "| Guide | Existing figures | Search | New options |",
        "|---|---:|---|---|",
    ]
    for slug, e in report.items():
        links = " ".join(
            f"[{i}]({c['page'].replace('(', '%28').replace(')', '%29')})"
            for i, c in enumerate(e["candidates"], 1)
        )
        label = e["title"].replace("|", "/")
        hold = " (active edit)" if e["held"] else ""
        lines.append(
            f"| [{label}]({BASE}{slug}/){hold} | {e['photos']} | {e['query']} | {links or e['status']} |"
        )
    (root / (day + ".json")).write_text(
        json.dumps(
            dict(day=day, run=os.getenv("GITHUB_RUN_ID"), counts=counts, guides=report),
            ensure_ascii=False,
            indent=1,
        )
        + "\n"
    )
    (root / "latest.md").write_text("\n".join(lines) + "\n")
    (root / "history.json").write_text(
        json.dumps(history, sort_keys=True, indent=1) + "\n"
    )
    print(summary)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
            print("\n".join(lines), file=out)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument(
        "--day", default=datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    )
    a = parser.parse_args()
    day = datetime.date.fromisoformat(a.day).isoformat()
    root = a.data / ".daily"
    if (root / (day + ".json")).is_file():
        receipt = json.loads((root / (day + ".json")).read_text())
        if receipt["day"] != day or not receipt["counts"]["searched"]:
            raise SystemExit("Invalid or failed prior sweep")
        print("Sweep already recorded", day, receipt["counts"])
        return
    rows = find.pick_guides(10**6)
    if not rows or len({r[2] for r in rows}) != len(rows):
        raise SystemExit("missing or duplicate guide inventory")
    report, history = search(rows, root, day, find.commons)
    store(root, day, report, history)
    if not any(entry["status"] != "provider error" for entry in report.values()):
        raise SystemExit(
            "Photo provider unavailable. Do not count the sweep as completed."
        )


if __name__ == "__main__":
    main()
