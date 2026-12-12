"""Resolve unmerged candidate branches against production before either writer starts."""
import re
import subprocess
import sys


def git(*args):
    return subprocess.check_output(['git', *args], text=True).splitlines()


def claimed_slugs():
    namespace = 'refs/workbench/guide-locks/'
    # A depth-limited setup fetch can hide the merge base even after a full checkout.
    history = ['--unshallow'] if git('rev-parse', '--is-shallow-repository') == ['true'] else []
    git('fetch', '--quiet', '--prune', '--no-tags', *history, 'origin',
        '+refs/heads/production/cloudflare:' + namespace + 'production',
        '+refs/heads/deepseek/guide-*:' + namespace + 'writer/*',
        '+refs/heads/guide-photos/*:' + namespace + 'photos/*')
    production = namespace + 'production'
    claims = set()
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
