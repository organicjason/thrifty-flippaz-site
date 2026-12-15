"""Daily OpenAI spend cap for labelling and Studio (Jay 2026-12-15: $2/day).

Every paid call reserves a conservative upper-bound charge first. The reservation is a private
receipt in the shared workspace (`_pipeline/spend/openai/<UTC day>/<microdollars>-<id>.json`),
so the phone pipeline and Studio draw on the same daily total without a separate store.
Over the cap, the caller gets Hold('deferred: openai budget'): the work waits for the next
UTC day instead of failing or retrying in a loop.
"""
import datetime
from decimal import Decimal
import hashlib
import os
import re

from video_api import Hold

CAP_USD = Decimal('2.00')
PREFIX = 'spend/openai/'
# USD per million tokens (input, output). Upper bounds; unknown models are refused.
RATES = {'gpt-4o-mini': (Decimal('0.15'), Decimal('0.60'))}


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


def reserve(drive, work, model, max_input_tokens, max_output_tokens, purpose):
    """Record the upper-bound charge before a call. Raises the deferral when over the cap."""
    day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    charge = upper_charge(model, max_input_tokens, max_output_tokens)
    if spent_today(drive.known, work, day) + charge > cap_microdollars():
        raise Hold('deferred: openai budget')
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    ident = hashlib.sha256(f'{stamp}{purpose}{os.getpid()}'.encode()).hexdigest()[:16]
    drive.put_json(f'{PREFIX}{day}/{charge}-{ident}.json', dict(model=model, purpose=purpose, charge=charge))
    return charge
