"""Cross-workflow DeepSeek holds. Amounts use integer tenths of a microdollar."""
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
