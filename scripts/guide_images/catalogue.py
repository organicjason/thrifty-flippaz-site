"""Measure real target coverage and score current briefs without creating unmergeable photo PRs."""
import argparse
import json
import os
from pathlib import Path
import tempfile

import find
from auto_pick import ClipScorer, select_round
from reuse import seed


def catalogue(archive, slug=None, score=True):
    excluded = set(os.getenv("GUIDE_PHOTO_EXCLUDE", "").split(","))
    report = dict(repaired=0, unresolved=0, briefs=[])
    scorer = None
    for _, _, name, _, meta, body in find.pick_guides(10**6,slug):
        if name in excluded:
            continue
        base = archive/name
        for path in base.glob("r*/candidates.json"):
            if (path.parent/"picks.json").exists() or (path.parent/"applied.json").exists():
                continue
            raw = json.loads(path.read_text())
            def missing():
                return sum(not all(p.get(k) for k in ("section","anchor","description")) for p in raw["points"])
            before = missing()
            find.complete_targets(raw["points"],body)
            report["unresolved"] += missing()
            if before > missing():
                report["repaired"] += before - missing()
                path.write_text(json.dumps(raw,indent=1)+"\n")
        targets = find.points_from_benchmark(name)
        if not targets or not base.is_dir():
            continue
        with tempfile.TemporaryDirectory() as tmp:
            count = seed(archive,Path(tmp),name,targets)
            brief = dict(slug=name,targets=len(targets),candidates=count,selected=0)
            if count and score:
                if scorer is None:
                    scorer = ClipScorer("openai/clip-vit-base-patch32")
                folder = Path(tmp)/name/"r0"
                selection = select_round(str(folder),scorer,0.24,0.02)
                brief["selected"] = selection["selected"]
                brief["blocked"] = selection["blocked"]
                if (folder/"picks.json").exists():
                    by_code = {c["code"]: c["page"] for p in json.loads((folder/"candidates.json").read_text())["points"] for c in p["candidates"]}
                    brief["proposed"] = [dict(section=f["section"],tag=f.get("tag"),source=by_code[f["code"]])
                                         for f in json.loads((folder/"picks.json").read_text())["figures"]]
            report["briefs"].append(brief)
            (base/"coverage.json").write_text(json.dumps(brief,indent=2)+"\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("--slug")
    args = parser.parse_args()
    report = catalogue(args.archive,args.slug)
    print(json.dumps(report))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as out:
            print(f"Repaired {report['repaired']} old photo targets. {report['unresolved']} still lack a unique section.",file=out)
            for b in report["briefs"]:
                print(f"\n{b['slug']}: {b['candidates']} candidates, {b['selected']}/{b['targets']} proposed. Publication requires the full guide checks.",file=out)
