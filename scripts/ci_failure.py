"""Print only what matters from a failed GitHub Actions job: the failing step, error lines with a little
context, and the joint-review verdict line. Reads the log so agents don't have to (saves tokens).
    GITHUB_TOKEN=$(gh auth token) python3 scripts/ci_failure.py <job_id | run_id> [--context 3]
"""
import argparse
import json
import os
import re
from urllib.request import Request, urlopen

REPO = 'organicjason/thrifty-flippaz-site'
PATTERN = re.compile(r'##\[error\]|Traceback|Error:|FAILED|AssertionError|Joint review unresolved|'
                     r"\{'Codex': |Agent guard failed|not ok ", re.I)
STAMP = re.compile(r'^\d{4}-\d\d-\d\dT[\d:.]+Z ')


def api(path, raw=False):
    req = Request(f'https://api.github.com/repos/{REPO}/{path}',
                  headers={'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'], 'Accept': 'application/vnd.github+json'})
    with urlopen(req, timeout=60) as r:
        data = r.read()
    return data.decode(errors='replace') if raw else json.loads(data)


def excerpt(log, context=3, limit=40):
    lines = [STAMP.sub('', l) for l in log.splitlines()]
    keep = set()
    for i, l in enumerate(lines):
        if PATTERN.search(l):
            keep.update(range(max(0, i - context), min(len(lines), i + context + 1)))
    out, last = [], -2
    for i in sorted(keep):
        if i != last + 1:
            out.append('…')
        out.append(lines[i][:240])
        last = i
    return out[:limit] or ['(no error lines found)']


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('id', type=int)
    p.add_argument('--context', type=int, default=3)
    a = p.parse_args()
    try:
        jobs = api(f'actions/runs/{a.id}/jobs')['jobs']
    except Exception:
        jobs = [api(f'actions/jobs/{a.id}')]
    for job in jobs:
        if job.get('conclusion') not in ('failure', 'cancelled', 'timed_out'):
            continue
        step = next((s['name'] for s in job.get('steps', []) if s.get('conclusion') in ('failure', 'cancelled')), '?')
        print(f"== job {job['id']} {job['name']}: {job['conclusion']} at step '{step}'")
        print('\n'.join(excerpt(api(f"actions/jobs/{job['id']}/logs", raw=True), a.context)))


if __name__ == '__main__':
    main()
