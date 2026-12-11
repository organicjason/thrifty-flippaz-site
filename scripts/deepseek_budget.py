"""Cross-workflow DeepSeek holds. Amounts use integer tenths of a microdollar."""
import hashlib
import json
import urllib.request
import datetime
import os
from decimal import Decimal

from guide_worker_ledger import transaction


def reserve(request_id, maximum):
    if not request_id or type(maximum) is not int or maximum <= 0:
        raise ValueError('A unique request ID and positive maximum are required')
    limit = min(Decimal('1.50'), Decimal(os.getenv('DEEPSEEK_DAILY_BUDGET_USD', '1.50')))
    cap = int(limit * 10_000_000)

    def change(state):
        day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        records = state.setdefault('deepseek', {})
        if request_id in records:
            raise ValueError('Request already reserved or reconciled')
        used = sum(r.get('actual', r['maximum']) for r in records.values() if r['day'] == day)
        if used + maximum > cap:
            raise ValueError('DeepSeek daily budget exhausted')
        records[request_id] = dict(day=day, maximum=maximum)
        return None, True
    transaction(change)


def reconcile(request_id, actual):
    def change(state):
        record = state['deepseek'][request_id]
        if type(actual) is not int or not 0 <= actual <= record['maximum']:
            raise ValueError('Invalid charge; reservation retained')
        if 'actual' in record:
            if record['actual'] != actual:
                raise ValueError('Conflicting charge receipt')
            return None, False
        record['actual'] = actual
        return None, True
    transaction(change)

def guarded_response(key, payload):
    """Bound a text-only JSON request before sending. Unknown outcomes retain the hold."""
    peak_rates = {'deepseek-flash': (30, 120), 'deepseek-v4-pro': (132, 396)}
    if payload.get('model') not in peak_rates or payload.get('stream'):
        raise ValueError('Unsupported model or streaming request')
    if set(payload) - {'model', 'messages', 'temperature', 'max_tokens', 'stream', 'response_format', 'thinking', 'top_p', 'stop'}:
        raise ValueError('Unsupported request options')
    output_limit = min(payload.get('max_tokens') or 8192, 8192)
    if type(output_limit) is not int or output_limit < 1:
        raise ValueError('Invalid output bound')
    payload = dict(payload, max_tokens=output_limit)
    body = json.dumps(payload, sort_keys=True).encode()
    run = os.environ['GITHUB_RUN_ID']
    job = os.environ['GITHUB_JOB']
    request_id = f"{run}/{job}/{hashlib.sha256(body).hexdigest()}"
    # Peak cache-miss rates, tenths of a microdollar per token. See
    # https://api-docs.deepseek.com/quick_start/pricing/ (2026-12-11).
    input_limit = 1_048_576
    input_rate, output_rate = peak_rates[payload['model']]
    def upper_charge(inputs, outputs):
        return (inputs * input_rate + outputs * output_rate + 9) // 10
    reserve(request_id, upper_charge(input_limit, output_limit))
    request = urllib.request.Request('https://api.deepseek.com/chat/completions', data=body,
                                     headers={'Authorization': 'Bearer ' + key,
                                              'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=120) as response:
        reply = json.load(response)
    usage = reply.get('usage') or {}
    inputs, outputs = usage.get('prompt_tokens'), usage.get('completion_tokens')
    if (type(inputs) is not int or not 0 < inputs <= input_limit or
            type(outputs) is not int or not 0 <= outputs <= output_limit):
        raise ValueError('Missing or inconsistent usage; reservation retained')
    # Peak-price upper bound; cache discounts and off-peak discounts stay reserved.
    reconcile(request_id, upper_charge(inputs, outputs))
    return reply


def complete(key, messages):
    reply = guarded_response(key, dict(model='deepseek-flash', messages=messages,
                             temperature=0.2, max_tokens=4096, thinking={'type': 'disabled'},
                             response_format={'type': 'json_object'}))
    return reply['choices'][0]['message']['content']
