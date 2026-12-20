"""Bounded, read-only health checks for the existing private operations snapshot."""
import datetime as dt
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

UTC = dt.timezone.utc
# Maximum age includes a bounded delivery grace. No new schedules are invented.
# Clock-dispatched inventory is distinguished from manual/dry inventory runs.
CADENCE_HOURS = {
    'intake.yml': 1.5, 'video-pipeline.yml': 1.5, 'joint-automerge.yml': 1.5,
    'drive-library.yml': 3, 'hunt-watch.yml': 3, 'workbench-recovery.yml': 2,
    'cloudflare-pages.yml': 30, 'ebay-nightly.yml': 30, 'ebay-seller.yml': 30,
    'guide-images.yml': 30, 'guide-improve.yml': 30, 'guide-verify-live.yml': 30,
    'ig-nightly.yml': 13, 'ig-stats.yml': 30, 'indexnow.yml': 30, 'media.yml': 30,
    'questions.yml': 24*8, 'sales-hub.yml': 24*4, 'site-health.yml': 24*8,
}
RETIRED = {'deepseek-agent.yml'}
DISPATCH_CLOCK = {'intake.yml', 'video-pipeline.yml', 'joint-automerge.yml'}
BRANCHES = {'main', 'production/cloudflare'}
FAILURES = {'failure', 'timed_out', 'cancelled', 'startup_failure', 'action_required', 'stale'}

def when(value):
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00'))

def clock_run(name, run):
    if name == 'intake.yml':
        return run.get('event') == 'workflow_dispatch' and bool(re.search(
            r' - \d{4}-\d\d-\d\dT\d\d:(03|33):00\.000Z$', run.get('display_title', '')))
    return run.get('event') == 'schedule' or (name in DISPATCH_CLOCK and run.get('event') == 'workflow_dispatch')

def inspect(name, state, runs, now, definition=''):
    row = {'workflow': name, 'registration': state, 'alerts': []}
    if name in RETIRED or state != 'active':
        row['status'] = 'DISABLED' if name in RETIRED or state.startswith('disabled') else 'UNKNOWN'
        if row['status'] == 'UNKNOWN': row['alerts'].append('REGISTRATION_UNKNOWN')
        return row
    if name == 'ops-snapshot.yml':
        row['status'] = 'CURRENT_RUN'
        return row
    age = CADENCE_HOURS.get(name)
    if age is None and re.search(r'^\s{2}schedule\s*:', definition, re.M):
        row['alerts'].append('CADENCE_NOT_CONFIGURED')
    # Operational branch histories, not untrusted pull request checks.
    runs = sorted([r for r in runs if r.get('head_branch') in BRANCHES and r.get('event') != 'pull_request'],
                  key=lambda r: when(r['created_at']), reverse=True)
    terminal = [r for r in runs if r.get('status') == 'completed']
    latest = terminal[0] if terminal else None
    if latest:
        row.update(lastRun=latest['id'], lastConclusion=latest.get('conclusion'), lastAt=latest['updated_at'])
    recent = [r for r in terminal if when(r['updated_at']) >= now - dt.timedelta(hours=24) and r.get('conclusion') in FAILURES]
    if recent:
        row.update(recentFailures=len(recent), lastFailedRun=recent[0]['id'])
        row['alerts'].append('FAILED_IN_24H')
    if latest and latest.get('conclusion') in FAILURES and not recent:
        row['alerts'].append('LATEST_RUN_FAILED')
    if latest and latest.get('conclusion') not in FAILURES | {'success', 'skipped', 'neutral'}:
        row['alerts'].append('UNKNOWN_CONCLUSION')
    if any(r.get('status') != 'completed' and now - when(r['created_at']) > dt.timedelta(hours=1) for r in runs):
        row['alerts'].append('STUCK_RUN')
    if age is not None:
        scheduled = next((r for r in runs if clock_run(name, r)), None)
        if scheduled:
            row['lastClockAt'] = scheduled['created_at']
        if not scheduled or now - when(scheduled['created_at']) > dt.timedelta(hours=age):
            row['alerts'].append('MISSED_CLOCK')
    row['status'] = 'FAILED' if row['alerts'] else ('COMPLETED' if latest else 'NOT_RUN')
    return row

def collect(get, now, definitions=Path('.github/workflows')):
    """At most 100 registrations and 100 run receipts per workflow, no mutations."""
    listing = get('/actions/workflows?per_page=100')
    workflows = listing['workflows']
    if listing['total_count'] > len(workflows) or not workflows:
        raise ValueError('WORKFLOW_REGISTRY_INCOMPLETE')
    def one(w):
        name = w['path'].split('/')[-1]
        try:
            state = w['state']
            if state != 'active' or name in RETIRED or name == 'ops-snapshot.yml':
                return inspect(name, state, [], now)
            runs = get('/actions/workflows/' + str(w['id']) + '/runs?per_page=100')['workflow_runs']
            path = definitions / name
            row = inspect(name, state, runs, now, path.read_text() if path.is_file() else '')
            if len(runs) >= 100 and any(when(r['created_at']) >= now-dt.timedelta(hours=24) for r in runs[-1:]):
                row['alerts'].append('HISTORY_TRUNCATED')
                row['status'] = 'FAILED'
            return row
        except Exception:
            return {'workflow': name, 'status': 'FAILED', 'alerts': ['RUN_HISTORY_UNAVAILABLE']}
    with ThreadPoolExecutor(max_workers=6) as pool:
        return sorted(pool.map(one, workflows), key=lambda r: r['workflow'])

def report(rows, budgets, errors, cap=1.50):
    alerts = [f"{r['workflow']}: {', '.join(r['alerts'])}" for r in rows if r['alerts']]
    # Use the existing conservative reserved+settled ledger amounts, never query a paid model.
    values = [budgets.get(p, {}).get('combined') for p in ('openai','deepseek')]
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 for v in values):
        alerts.append('API_LEDGER_UNAVAILABLE')
    elif sum(values) >= .8 * cap:
        alerts.append('API_BUDGET_AT_80_PERCENT' if sum(values) < cap else 'API_BUDGET_AT_OR_OVER_CAP')
    if errors:
        alerts.append('TELEMETRY_SOURCE_ERRORS: ' + str(len(errors)))
    return {'state': 'FAILED' if alerts else 'COMPLETED', 'checked': len(rows), 'alerts': alerts, 'workflows': rows}
