"""Atomic reservations on a dedicated git branch shared by Actions runners."""
import datetime
import hashlib
import json
import os
import subprocess
import tempfile
import time
import uuid

REF = 'refs/heads/guide-worker-state'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def git(*args, data=None, index=None, check=True):
    env = dict(os.environ)
    if index:
        env['GIT_INDEX_FILE'] = index
    return subprocess.run(['git','-c','user.name=Guide worker','-c',
                           'user.email=guide-worker@users.noreply.github.com',*args],
                          input=data, capture_output=True, text=True, check=check, env=env)


def transaction(change):
    for attempt in range(4):
        refs = git('ls-remote','origin',REF).stdout.split()
        parent = None
        state = {'days':{},'stages':{}}
        if refs:
            git('fetch','-q','origin',REF)
            parent = git('rev-parse','FETCH_HEAD').stdout.strip()
            state = json.loads(git('show',parent+':metrics.json').stdout)
        result, write = change(state)
        if not write:
            return result
        blob = git('hash-object','-w','--stdin',data=json.dumps(state)).stdout.strip()
        tree = git('mktree',data=f'100644 blob {blob}\tmetrics.json\n').stdout.strip()
        parents = ['-p',parent] if parent else []
        commit = git('commit-tree',tree,*parents,'-m','Record guide worker state '+uuid.uuid4().hex).stdout.strip()
        if git('push','-q','origin',commit+':'+REF,check=False).returncode == 0:
            return result
        time.sleep(0.1 * 2**attempt)
    raise RuntimeError('Shared ledger write failed')


def reserve(key, context, current, limit):
    def change(state):
        old = state['stages'].get(key)
        if old:
            if old.get('retryable') and old['context'] == context and old['original'] == current:
                del old['retryable']
                return None, True
            if old.get('output') is None or old['context'] != context:
                raise ValueError('Existing reservation requires reconciliation')
            if current not in (old['original'],digest(old['output'])):
                raise ValueError('Saved output conflicts with current input')
            return old, False
        day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        count = state['days'].get(day,0)
        if count >= limit:
            raise ValueError('Daily OpenAI stage limit reached')
        state['days'][day] = count + 1
        state['stages'][key] = {'context':context,'original':current}
        return None, True
    return transaction(change)


def finish(key, output, evidence):
    def change(state):
        state['stages'][key].update(output=output,evidence=evidence)
        return None, True
    transaction(change)


def adjust_spend(day, delta, ceiling, settled=0):
    """Integer tenths of a microdollar. Outstanding holds count against the cap."""
    def change(state):
        totals = state.setdefault('openai_daily', {})
        total = totals.get(day, 0) + delta
        if total < 0 or (delta > 0 and total > ceiling):
            raise ValueError('Daily OpenAI dollar budget exhausted')
        totals[day] = total
        run = os.getenv('GITHUB_RUN_ID')
        if run:
            holds = state.setdefault('openai_run_holds', {})
            holds[run] = max(0, holds.get(run, 0) + delta - settled)
            if not holds[run]:
                del holds[run]
        reconciled = state.setdefault('openai_settled', {})
        if day in reconciled or total == delta:
            reconciled[day] = reconciled.get(day, 0) + settled
        return None, True
    transaction(change)


def retryable_stage(key):
    def change(state):
        state['stages'][key]['retryable'] = True
        return None, True
    transaction(change)
