"""Resolve unmerged candidate branches against production before either writer starts."""
import os
import re
import subprocess
import sys


def git(*args):
    return subprocess.check_output(['git', *args], text=True).splitlines()


def slug_from_path(path):
    match = re.fullmatch(
        r'(?:src/content/(?:guide-data|guides)|data/guide-quality)/([a-z0-9-]+)\.(?:json|md|mdx)',
        path,
    )
    return match[1] if match and match[1] != 'system' else None


def open_pr_claims():
    """Open PRs are active claims regardless of branch naming; closed PRs are not."""
    repo = os.environ.get('GITHUB_REPOSITORY')
    if not repo or not os.environ.get('GH_TOKEN'):
        if os.environ.get('GITHUB_ACTIONS') == 'true':
            raise RuntimeError('Guide claims require GITHUB_REPOSITORY and GH_TOKEN in Actions')
        return set()
    def api(endpoint, query):
        return subprocess.check_output(
            ['gh', 'api', '--paginate', endpoint, '--jq', query], text=True
        ).splitlines()
    numbers = api(f'repos/{repo}/pulls?state=open&base=production%2Fcloudflare&per_page=100', '.[].number')
    claims = set()
    for number in numbers:
        if not number.isdecimal():
            raise RuntimeError('Invalid open PR number returned')
        paths = api(f'repos/{repo}/pulls/{number}/files?per_page=100',
                    '.[] | .filename, (.previous_filename // empty)')
        claims.update(slug for path in paths if (slug := slug_from_path(path)))
    return claims


def claimed_slugs():
    namespace = 'refs/workbench/guide-locks/'
    # A depth-limited setup fetch can hide the merge base even after a full checkout.
    history = ['--unshallow'] if git('rev-parse', '--is-shallow-repository') == ['true'] else []
    git('fetch', '--quiet', '--prune', '--no-tags', *history, 'origin',
        '+refs/heads/production/cloudflare:' + namespace + 'production',
        '+refs/heads/deepseek/guide-*:' + namespace + 'writer/*',
        '+refs/heads/guide-photos/*:' + namespace + 'photos/*')
    production = namespace + 'production'
    claims = open_pr_claims()
    for ref in git('for-each-ref', '--format=%(refname)', '--no-merged=' + production,
                   namespace + 'writer/', namespace + 'photos/'):
        if ref.startswith(namespace + 'writer/'):
            match = re.fullmatch(r'([a-z0-9][a-z0-9-]*)-[0-9]+', ref.split('/')[-1])
            if match:
                claims.add(match[1])
        else:
            for path in git('diff', '--name-only', production + '...' + ref, '--',
                            'src/content/guide-data', 'src/content/guides'):
                match = re.fullmatch(r'src/content/(?:guide-data|guides)/([a-z0-9-]+)\.(?:json|md|mdx)', path)
                if match:
                    claims.add(match[1])
    return sorted(claims)


if __name__ == '__main__':
    print(','.join(claimed_slugs()))
