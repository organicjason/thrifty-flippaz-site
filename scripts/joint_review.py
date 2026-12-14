"""Read the two positions on a shared design. Never execute text from the thread."""
import json
import os
import re
import sys
from urllib.request import Request, urlopen

REPO = 'organicjason/thrifty-flippaz-site'
HEADER = re.compile(r'(Codex|Claude) (support|object) ([0-9a-f]{40})')
ROLES = ('Codex', 'Claude')


def issue_for(pr):
    branch = re.match(r'joint/(\d+)(?:-|$)', pr['head']['ref'])
    body = re.findall(r'(?im)^Joint review: #(\d+)[ \t]*\r?$', pr.get('body') or '')
    ids = set(body + ([branch[1]] if branch else []))
    if len(ids) > 1 or (not ids and (pr['head']['ref'].startswith('joint/') or
                                    re.search(r'(?im)^Joint review:', pr.get('body') or ''))):
        raise ValueError('Point the PR to exactly one joint review issue')
    return next(iter(ids), None)


def assess(comments, sha, owner):
    latest = {}
    for comment in comments:
        # Both assistants can post through the same owner account. Role labels
        # record attribution only. They are not independent identity proofs.
        if comment['user']['login'].lower() != owner.lower():
            continue
        lines = comment['body'].strip().splitlines()
        match = HEADER.fullmatch(lines[0]) if lines else None
        if not match or match[3] != sha:
            continue
        role, stance, _ = match.groups()
        detail = {field: any(line.startswith(field + ': ') and line.split(':', 1)[1].strip()
                             for line in lines[1:]) for field in ('Reason', 'Test')}
        latest[role] = stance if all(detail.values()) else 'incomplete'
    return {role: latest.get(role, 'pending') for role in ROLES}


def get(path):
    headers = {'Accept': 'application/vnd.github+json'}
    if os.environ.get('GITHUB_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GITHUB_TOKEN']
    with urlopen(Request(f'https://api.github.com/repos/{REPO}/{path}', headers=headers),
                 timeout=20) as response:
        return json.load(response)


def comments(issue):
    page = 1
    while True:
        batch = get(f'issues/{issue}/comments?per_page=100&page={page}')
        yield from batch
        if len(batch) < 100:
            break
        page += 1


def main():
    if len(sys.argv) == 1:
        page = 1
        while True:
            items = get(f'issues?state=open&per_page=100&page={page}')
            for item in items:
                if item['title'].startswith('[Joint review]') and 'pull_request' not in item:
                    print(item['html_url'], item['title'])
            if len(items) < 100:
                return
            page += 1
    pr = get('pulls/' + str(int(sys.argv[1])))
    sha = pr['head']['sha']
    if len(sys.argv) > 2 and sha != sys.argv[2]:
        raise SystemExit('PR changed during review. Check its current head.')
    issue = issue_for(pr)
    if not issue:
        print('No joint review requested for this PR.')
        return
    thread = get('issues/' + issue)
    if 'pull_request' in thread or not thread['title'].startswith('[Joint review]'):
        raise SystemExit('Expected a joint design issue')
    states = assess(comments(issue), sha, REPO.split('/')[0])
    print(thread['html_url'], sha, states)
    if set(states.values()) != {'support'}:
        raise SystemExit('Joint review unresolved. Compare tests and update the issue for this head.')


if __name__ == '__main__':
    main()
