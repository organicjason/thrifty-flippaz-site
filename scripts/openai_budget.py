"""Daily OpenAI spend cap for labelling and Studio (Jay 2026-12-15: $2/day).

Every paid call reserves a conservative upper-bound charge first. The reservation is a private
receipt in the shared workspace (`_pipeline/spend/openai/<UTC day>/<microdollars>-<id>.json`),
so the phone pipeline and Studio draw on the same daily total without a separate store.
Over the cap, the caller gets Hold('deferred: openai budget'): the work waits for the next
UTC day instead of failing or retrying in a loop.
"""
import datetime
from decimal import Decimal
import uuid
import json
import subprocess
import tempfile
from pathlib import Path
from threading import Lock
import os
import re

from video_api import Hold

CAP_USD = Decimal('2.00')
PREFIX = 'spend/openai/'
# USD per million tokens (input, output). Upper bounds; unknown models are refused.
RATES = {'gpt-4o-mini': (Decimal('0.15'), Decimal('0.60')),
         'gpt-4o': (Decimal('2.50'), Decimal('10.00'))}
_LOCK = Lock()


def cap_microdollars():
    asked = Decimal(os.getenv('OPENAI_DAILY_BUDGET_USD', str(CAP_USD)))
    return int(min(asked, CAP_USD) * 1_000_000)


def upper_charge(model, max_input_tokens, max_output_tokens):
    if model not in RATES:
        raise ValueError('unpriced model')
    rate_in, rate_out = RATES[model]
    usd = (rate_in * max_input_tokens + rate_out * max_output_tokens) / 1_000_000
    return int(usd * 1_000_000) + 1


def spent_today(known, work, day):
    folder = f'{work}/{PREFIX}{day}/'
    total = 0
    for key in known:
        if key.startswith(folder):
            m = re.fullmatch(r'(\d+)-[0-9a-f]{16}\.json', key[len(folder):])
            if m:
                total += int(m[1])
    return total


def refresh_spend(drive, work, day):
    """Both Actions jobs hold the same repository concurrency group, including this read/write."""
    if not hasattr(drive,'rc'):
        raise Hold('shared spending ledger unavailable')
    if os.getenv('GITHUB_ACTIONS') != 'true' or os.getenv('TF_SERIAL_VIDEO_BUDGET') != '1':
        raise Hold('unserialized OpenAI caller')
    prefix = PREFIX + day + '/'
    rows = json.loads(drive.rc('lsjson',drive.remote(work),'-R','--files-only',
                               '--include','/'+prefix+'*.json','--drive-skip-shortcuts'))
    paths = set()
    for row in rows:
        path = row['Path']
        if not (path.startswith(prefix) and re.fullmatch(r'[0-9]+-[0-9a-f]{16}\.json',path[len(prefix):])):
            raise Hold('invalid spend receipt')
        if path in paths:
            raise Hold('duplicate spend receipt')
        paths.add(path)
        drive.known[work+'/'+path] = row


def reserve(drive, work, model, max_input_tokens, max_output_tokens, purpose):
    """Count the full authorization, even when the remote response times out."""
    if min(max_input_tokens,max_output_tokens) <= 0:
        raise ValueError('invalid token bound')
    with _LOCK:
        day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        charge = upper_charge(model, max_input_tokens, max_output_tokens)
        refresh_spend(drive, work, day)
        if spent_today(drive.known, work, day) + charge > cap_microdollars():
            raise Hold('deferred: openai budget')
        ident = uuid.uuid4().hex[:16]
        drive.put_json(f'{PREFIX}{day}/{charge}-{ident}.json',
                       dict(model=model,purpose=purpose,charge=charge))
        if datetime.datetime.now(datetime.timezone.utc).date().isoformat() != day:
            raise Hold('deferred: budget day changed')
        return charge


def reserve_studio(model):
    """Bound text and all images together by the model context. No unpriced fallback."""
    from video_intake import Drive, WORK
    if not os.getenv('RCLONE_CONFIG') or not os.getenv('TF_SERIAL_VIDEO_BUDGET'):
        raise Hold('Studio requires the shared spending ledger')
    with tempfile.TemporaryDirectory() as tmp:
        d = Drive(Path(tmp),Path(tmp))
        d.root, d.config = 'tf:', Path(os.environ['RCLONE_CONFIG'])
        return reserve(d, WORK, model, 128000, 4096, 'studio')
