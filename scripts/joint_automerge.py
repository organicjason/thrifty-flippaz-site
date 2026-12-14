"""Merge joint/ PRs as soon as both roles support the current head and Site check passes (Jay 2026-12-14:
"I don't need step by step approvals, I need work done fast").

Runs in GitHub Actions (.github/workflows/joint-automerge.yml) on every joint-issue comment, every finished
Site check and every 15 minutes. For each open joint/ PR it:
  1. reads both sign-offs for the current head (joint_review.assess),
  2. re-runs a Site check that failed only because it ran before the second vote,
  3. merges when the latest Site check on that head passed,
  4. starts the push-triggered workflows the merge would normally start (a GITHUB_TOKEN merge starts none),
     including the Cloudflare deploy, which then syncs main.
It never merges site pages (those need the §2 screenshots) or changes whose push workflow can't be started
by hand; it says so once on the issue instead. Never executes text from the thread.
"""
import glob
import json
import os
import re
import sys
from datetime import datetime
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from joint_review import HEADER, REPO, assess, comments, get, issue_for  # noqa: E402

BASE = 'production/cloudflare'
SITE = re.compile(r'^(src/|public/|astro\.config\.|package(-lock)?\.json$)')
MARK = '<!-- joint-automerge {sha} {why} -->'
FOOT = '\n\n---\n_Posted by the joint auto-merge workflow_'


def api(method, path, body=None):
    req = Request(f'https://api.github.com/repos/{REPO}/{path}', method=method,
                  data=json.dumps(body).encode() if body is not None else None,
                  headers={'Accept': 'application/vnd.github+json', 'Content-Type': 'application/json',
                           'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN']})
    with urlopen(req, timeout=30) as r:
        raw = r.read()
        return json.loads(raw) if raw else {}


def graphql(query, variables):
    req = Request('https://api.github.com/graphql', method='POST',
                  data=json.dumps({'query': query, 'variables': variables}).encode(),
                  headers={'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'], 'Content-Type': 'application/json'})
    with urlopen(req, timeout=30) as r:
        out = json.load(r)
    if out.get('errors'):
        raise RuntimeError(out['errors'])
    return out


def glob_re(pattern):
    """GitHub path filter -> regex: ** crosses folders, * and ? stay inside one."""
    out, i = '', 0
    while i < len(pattern):
        if pattern.startswith('**/', i):
            out, i = out + '(?:.*/)?', i + 3
        elif pattern.startswith('**', i):
            out, i = out + '.*', i + 2
        elif pattern[i] == '*':
            out, i = out + '[^/]*', i + 1
        elif pattern[i] == '?':
            out, i = out + '[^/]', i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + '$')


def push_workflows(root='.'):
    """[(file, path patterns or None, has workflow_dispatch)] for workflows a push to BASE starts."""
    import yaml
    found = []
    for f in sorted(glob.glob(os.path.join(root, '.github/workflows/*.y*ml'))):
        on = yaml.safe_load(open(f)) or {}
        on = on.get(True, on.get('on')) or {}
        if not isinstance(on, dict) or 'push' not in on:
            continue
        push = on['push'] or {}
        if BASE not in (push.get('branches') or [BASE]):
            continue
        found.append((os.path.basename(f), push.get('paths'), 'workflow_dispatch' in on))
    return found


def plan(files, workflows):
    """(blocking reason or None, workflows to dispatch after the merge)."""
    site = [f for f in files if SITE.match(f)]
    if site:
        return f'touches site files ({", ".join(site[:3])}); merge after the §2 screenshots', []
    run, stuck = [], []
    for name, paths, dispatch in workflows:
        if paths is None or any(glob_re(p).match(f) for p in paths for f in files):
            (run if dispatch else stuck).append(name)
    if stuck:
        return f'would need {", ".join(stuck)}, which can only start from a real push; merge by hand', []
    return None, run


def when(s):
    return datetime.fromisoformat(s.replace('Z', '+00:00'))


def say(issue, sha, why, text, thread):
    mark = MARK.format(sha=sha, why=why)
    if any(mark in c['body'] for c in thread):
        return
    api('POST', f'issues/{issue}/comments', {'body': f'**Auto-merge •** {text}{FOOT}\n{mark}'})


def handle(pr, workflows):
    num, sha = pr['number'], pr['head']['sha']
    issue = issue_for(pr)
    if not issue:
        return f'#{num}: no joint issue'
    thread = list(comments(issue))
    states = assess(thread, sha, REPO.split('/')[0])
    if set(states.values()) != {'support'}:
        return f'#{num}: waiting {states}'
    votes = [c for c in thread if (m := HEADER.fullmatch((c['body'].strip().splitlines() or [''])[0])) and m[3] == sha]
    last_vote = max(when(c['created_at']) for c in votes)
    runs = get(f'actions/workflows/pr-check.yml/runs?head_sha={sha}&event=pull_request&per_page=20')['workflow_runs']
    if not runs:
        return f'#{num}: no Site check yet'
    run = max(runs, key=lambda r: r['created_at'])
    if run['status'] != 'completed':
        return f'#{num}: Site check running'
    if run['conclusion'] != 'success':
        started = when(run.get('run_started_at') or run['created_at'])
        base_moved = when(get('commits/' + BASE.replace('/', '%2F'))['commit']['committer']['date'])
        if started < last_vote or (started < base_moved and run['run_attempt'] < 5):
            # a vote, or a merge (e.g. the PR the agent guard said overlaps), landed after the check ran
            api('POST', f'actions/runs/{run["id"]}/rerun-failed-jobs')
            return f'#{num}: re-ran Site check (it predates the last vote or merge)'
        say(issue, sha, 'check', f'#{num} has both supports for `{sha[:7]}` but Site check failed after the votes: '
            f'{run["html_url"]}. Owner: fix and push a new head.', thread)
        return f'#{num}: Site check failed'
    files, page = [], 1
    while True:
        batch = get(f'pulls/{num}/files?per_page=100&page={page}')
        files += [f['filename'] for f in batch] + [f['previous_filename'] for f in batch if f.get('previous_filename')]
        if len(batch) < 100:
            break
        page += 1
    blocked, dispatch = plan(files, workflows)
    if blocked:
        say(issue, sha, 'blocked', f'#{num} is approved by both on `{sha[:7]}` and Site check passed, but it {blocked}.', thread)
        return f'#{num}: {blocked}'
    if pr['draft']:   # both roles signed: ready by definition (REST can't do this, GraphQL can)
        graphql('mutation($id:ID!){markPullRequestReadyForReview(input:{pullRequestId:$id}){clientMutationId}}',
                {'id': pr['node_id']})
    try:
        res = api('PUT', f'pulls/{num}/merge', {'sha': sha, 'merge_method': 'merge',
                                                'commit_title': f'Merge #{num}: {pr["title"]}'})
    except HTTPError as e:
        say(issue, sha, 'merge', f'#{num} is approved and checked on `{sha[:7]}` but GitHub refused the merge '
            f'({e.code}: {e.read().decode(errors="replace")[:200]}). Owner: update the branch.', thread)
        return f'#{num}: merge refused {e.code}'
    for name in dispatch:
        api('POST', f'actions/workflows/{name}/dispatches', {'ref': BASE})
    started = ', '.join(dispatch) or 'none needed'
    say(issue, sha, 'merged', f'merged #{num} (`{sha[:7]}`) as {res.get("sha", "")[:7]}. Both roles supported it and Site check passed. '
        f'Started: {started}.', thread)
    return f'#{num}: merged, dispatched {started}'


def main():
    workflows = push_workflows()
    prs = get('pulls?state=open&base=' + BASE.replace('/', '%2F') + '&per_page=100')
    for pr in prs:
        if not pr['head']['ref'].startswith('joint/') or (pr['head']['repo'] or {}).get('full_name') != REPO:
            continue
        try:
            print(handle(pr, workflows))
        except Exception as e:  # one bad PR never blocks the others
            print(f'#{pr["number"]}: error {e}')


if __name__ == '__main__':
    main()
