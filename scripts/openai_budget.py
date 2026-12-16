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
from contextlib import contextmanager
import tempfile
from pathlib import Path
from threading import Lock
import os
import re

from video_api import Hold

CAP_USD = Decimal('2.00')
PREFIX = 'spend/openai/'
SETTLED = 'spend/openai-settled/'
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


def ledger(known, work, day):
    """Legacy receipts remain reservations. Only a confirmed settlement releases capacity."""
    reserved, settled = {}, {}
    for key in known:
        for prefix, table, pattern in (
            (PREFIX, reserved, r'(\d+)-([0-9a-f]{16})\.json'),
            (SETTLED, settled, r'(\d+)-([0-9a-f]{16})\.json'),
        ):
            folder = f'{work}/{prefix}{day}/'
            if not key.startswith(folder):
                continue
            m = re.fullmatch(pattern, key[len(folder):])
            if not m or m[2] in table or int(m[1]) <= 0:
                raise Hold('invalid or duplicate spend receipt')
            table[m[2]] = int(m[1])
    if any(i not in reserved or charge > reserved[i] for i, charge in settled.items()):
        raise Hold('invalid spend settlement')
    return reserved, settled


def spent_today(known, work, day):
    reserved, settled = ledger(known, work, day)
    return sum(settled.get(i, charge) for i, charge in reserved.items())


def refresh_spend(drive, work, day):
    """Both Actions jobs hold the same repository concurrency group."""
    if not hasattr(drive,'rc'):
        raise Hold('shared spending ledger unavailable')
    if os.getenv('GITHUB_ACTIONS') != 'true' or os.getenv('TF_SERIAL_VIDEO_BUDGET') != '1':
        raise Hold('unserialized OpenAI caller')
    for prefix in (PREFIX, SETTLED):
        directory = f'{work}/{prefix}{day}'
        try:
            rows = json.loads(drive.rc('lsjson', drive.remote(directory),
                                       '--files-only', '--drive-skip-shortcuts'))
        except Hold as exc:
            if str(exc) not in ('drive directory not found', 'drive object not found'):
                raise
            drive.rc('mkdir',drive.remote(directory))
            rows = json.loads(drive.rc('lsjson', drive.remote(directory),
                                       '--files-only', '--drive-skip-shortcuts'))
        paths = set()
        for row in rows:
            path = row['Path']
            if not re.fullmatch(r'[0-9]+-[0-9a-f]{16}\.json',path) or path in paths:
                raise Hold('invalid or duplicate spend receipt')
            paths.add(path)
            drive.known[directory+'/'+path] = row


class Reservation(int):
    """Int-compatible charge plus the one immutable settlement for this exact call."""
    def __new__(cls, charge, drive, work, day, ident, model):
        obj = int.__new__(cls, charge)
        obj.drive, obj.work, obj.day, obj.ident, obj.model = drive, work, day, ident, model
        return obj

    def settle(self, usage):
        if not isinstance(usage, dict):
            return False
        inputs, outputs = usage.get('prompt_tokens'), usage.get('completion_tokens')
        if any(type(n) is not int or n < 0 for n in (inputs, outputs)):
            return False
        if usage.get('total_tokens', inputs+outputs) != inputs+outputs:
            return False
        charge = upper_charge(self.model, inputs, outputs)
        if charge > int(self):
            print('OpenAI settlement exceeds reservation; retaining reservation', flush=True)
            return False
        try:
            with _LOCK:
                refresh_spend(self.drive, self.work, self.day)
                reserved, settled = ledger(self.drive.known, self.work, self.day)
                if reserved.get(self.ident) != int(self):
                    raise Hold('missing spend reservation')
                if self.ident in settled:
                    return settled[self.ident] == charge
                self.drive.put_json(f'{SETTLED}{self.day}/{charge}-{self.ident}.json',
                    dict(model=self.model, reservation=int(self), charge=charge,
                         prompt_tokens=inputs, completion_tokens=outputs))
            print(f'OpenAI settlement: reserved {int(self)} actual {charge} microdollars', flush=True)
            return True
        except Exception as exc:
            # Never issue a second paid request because its ledger reconciliation failed.
            print('OpenAI settlement unconfirmed: '+type(exc).__name__, flush=True)
            return False


# Scoped, unmerged owner-authorized test branch. The normal production cap is unchanged.
def owner_preview_override(purpose):
    return (purpose == 'studio'
            and os.getenv('GITHUB_ACTIONS') == 'true'
            and os.getenv('GITHUB_EVENT_NAME') == 'workflow_dispatch'
            and os.getenv('GITHUB_REF_NAME') == 'joint/315-owner-preview-budget'
            and os.getenv('GITHUB_RUN_ATTEMPT') == '1'
            and bool(re.fullmatch(r'\d+', os.getenv('GITHUB_RUN_ID', '')))
            and os.getenv('TF_OWNER_BUNDLE') == 'a27a910c6997e716203fb8edac876e8e697c08a8933214d5b258e2f487294adc')


def reserve(drive, work, model, max_input_tokens, max_output_tokens, purpose):
    """Count the full authorization, even when the remote response times out."""
    if min(max_input_tokens,max_output_tokens) <= 0:
        raise ValueError('invalid token bound')
    with _LOCK:
        day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        charge = upper_charge(model, max_input_tokens, max_output_tokens)
        refresh_spend(drive, work, day)
        override = owner_preview_override(purpose)
        if spent_today(drive.known, work, day) + charge > cap_microdollars() and not override:
            raise Hold('deferred: openai budget')
        ident = uuid.uuid4().hex[:16]
        drive.put_json(f'{PREFIX}{day}/{charge}-{ident}.json',
                       dict(model=model,purpose=purpose,charge=charge,
                            **({'owner_override_run': os.environ['GITHUB_RUN_ID']} if override else {})))
        if datetime.datetime.now(datetime.timezone.utc).date().isoformat() != day:
            raise Hold('deferred: budget day changed')
        return Reservation(charge, drive, work, day, ident, model)


@contextmanager
def reserve_studio(model):
    """Bound text and all images together by the model context. No unpriced fallback."""
    from video_intake import Drive, WORK
    if os.getenv('GITHUB_REF_NAME') == 'joint/315-owner-preview-budget' and not owner_preview_override('studio'):
        raise Hold('wrong bundle or unauthorized test attempt')
    if not os.getenv('RCLONE_CONFIG') or not os.getenv('TF_SERIAL_VIDEO_BUDGET'):
        raise Hold('Studio requires the shared spending ledger')
    with tempfile.TemporaryDirectory() as tmp:
        d = Drive(Path(tmp),Path(tmp))
        d.root, d.config = 'tf:', Path(os.environ['RCLONE_CONFIG'])
        yield reserve(d, WORK, model, 128000, 4096, 'studio')

