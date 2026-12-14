"""One-screen status of every open joint/ PR: who signed the current head, Site check, auto-merge state.
Replaces a pile of API calls per check-in (Jay 2026-12-14: script the mundane work to save agent tokens).
    GITHUB_TOKEN=$(gh auth token) python3 scripts/joint_status.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from joint_review import REPO, assess, comments, get, issue_for  # noqa: E402

BASE = 'production/cloudflare'


def check_state(sha):
    runs = get(f'actions/workflows/pr-check.yml/runs?head_sha={sha}&event=pull_request&per_page=5')['workflow_runs']
    if not runs:
        return 'no check'
    run = max(runs, key=lambda r: r['created_at'])
    return run['status'] if run['status'] != 'completed' else run['conclusion']


def row(pr):
    sha = pr['head']['sha']
    issue = issue_for(pr)
    states = assess(list(comments(issue)), sha, REPO.split('/')[0]) if issue else {}
    check = check_state(sha)
    both = set(states.values()) == {'support'}
    nxt = ('auto-merge when check passes' if both and check != 'success' else
           'auto-merge next run' if both else
           'waiting: ' + ', '.join(f'{k} {v}' for k, v in states.items() if v != 'support'))
    return f"#{pr['number']:<4} {sha[:7]}  issue #{issue or '-':<4} check={check:<11} {nxt}  ({pr['head']['ref']})"


def main():
    prs = [p for p in get('pulls?state=open&base=' + BASE.replace('/', '%2F') + '&per_page=100')
           if p['head']['ref'].startswith('joint/')]
    print('\n'.join(row(p) for p in prs) or 'No open joint PRs.')


if __name__ == '__main__':
    main()
