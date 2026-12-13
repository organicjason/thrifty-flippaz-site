"""Re-score nightly candidates against today's exact brief. Don't import picks or completion flags."""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from find import points_from_benchmark, relevant, BAD_LICENSE, OK_LICENSE


def candidate_ok(candidate):
    license_name = candidate.get("license") or ""
    if BAD_LICENSE.search(license_name) or not OK_LICENSE.fullmatch(license_name):
        return False
    for field in ("image", "page"):
        url = urlsplit(candidate.get(field) or "")
        if url.scheme != "https" or not url.hostname or url.username:
            return False
    return bool(candidate.get("creator") or candidate.get("title"))


def seed(source, dest, slug, targets):
    if not re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*",slug):
        raise ValueError("bad slug")
    # Match by section and side even when a later writer has refined the query.
    # With legacy metadata, only reuse the exact query. Never infer a comparison
    # from an image file name alone.
    points = [dict(t,candidates=[]) for t in targets]
    for path in sorted((source/slug).glob("r*/candidates.json"), reverse=True):
        if path.is_symlink() or path.parent.is_symlink() or path.stat().st_size > 2000000:
            continue
        payload = json.loads(path.read_text())
        if payload.get("slug") != slug:
            continue
        for old in payload["points"]:
            for idx, point in enumerate(points,1):
                if old.get("tag") != point.get("tag"):
                    continue
                if old.get("section") != point["section"] and old.get("query") != point["query"]:
                    continue
                pool = point["candidates"]
                for c in old.get("candidates",[]):
                    if len(pool) >= 4:
                        break
                    if not candidate_ok(c) or not relevant(c.get("title"),point['query']):
                        continue
                    if any(c[k] == prior[k] for prior in pool for k in ("image","page")):
                        continue
                    pool.append(dict(c,code=f"{idx}{'ABCD'[len(pool)]}"))
    count = sum(len(p["candidates"]) for p in points)
    if count:
        folder = dest/slug/"r0"
        folder.mkdir(parents=True,exist_ok=False)
        (folder/"candidates.json").write_text(json.dumps(dict(
            slug=slug, guide=f"src/content/guide-data/{slug}.json",round=0,points=points)))
        (dest/slug/"state.json").write_text(json.dumps(dict(
            slug=slug,guide=f"src/content/guide-data/{slug}.json",round=0,complete=False,
            points=[dict(t,seen=[c['image'] for c in p["candidates"]]) for t,p in zip(targets,points)])))
    return count


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--slug',required=True)
    args = parser.parse_args()
    total = seed(args.source,args.out,args.slug,points_from_benchmark(args.slug) or [])
    print(f"{args.slug}: {total} licensed candidates carried forward for fresh scoring")
