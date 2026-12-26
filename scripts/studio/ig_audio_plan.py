"""Resolve only the matching successful Studio run's plan. Never fetch footage."""
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from ig_audio import PROFILES, ROOT, Hold


def plan_brief(plan, run, attempt):
    meta = plan['studio']
    if (meta['version'] != 1 or str(meta['run']) != run or str(meta['attempt']) != attempt
            or not re.fullmatch('[a-f0-9]{64}', meta['reel'])):
        raise Hold('Studio plan identity mismatch')
    category = plan.get('content_type')
    series = plan.get('story', {}).get('series')
    brief = plan.get('creative_brief', {}).get('series', {})
    if series:
        # Ordinary Director receives the shared menu; owner Director receives a selected brief.
        if brief and 'name' not in brief:
            brief=dict(brief.get(series,{}),name=series)
        series_map = json.loads((ROOT/'config/story_bible.json').read_text())['series']
        expected = series_map.get(series, {}).get('content_type')
        if expected not in PROFILES:
            raise Hold('Unknown Studio story series; no audio category guess')
        if (category is not None and category != expected
                or brief and (brief.get('name') != series or brief.get('content_type') != expected)):
            raise Hold('Studio story and audio category disagree')
        category = expected
    elif brief:
        raise Hold('Studio creative brief missing story series')
    if category not in PROFILES:
        text = str(plan.get('treatment', '')).lower()
        for regex, key in [(r'hunt|thrift|goodwill|rack', 'the_hunt'),
                           (r'sale|sold|result', 'results_followups'),
                           (r'haul|find|score|reveal', 'the_find'),
                           (r'product|comp|value', 'id_and_value')]:
            if re.search(regex, text):
                category = key
                break
        else:
            category = 'behind_the_scenes'
    ends, elapsed = [], 0
    for shot in plan['shots']:
        duration = round(1000 * float(shot['dur']))
        if duration <= 0:
            raise Hold('Invalid shot duration')
        elapsed += duration
        ends.append(elapsed)
    if not ends or elapsed > 1200000:
        raise Hold('Invalid Studio duration')
    return dict(reel=meta['reel'], content_type=category, duration_ms=elapsed, cuts_ms=ends[:-1])


def from_drive(drive, run, attempt):
    if not run.isdigit() or not attempt.isdigit():
        raise Hold('Invalid Studio run')
    names = json.loads(drive.rc('lsjson', drive.remote('02_INDEXED_VAULT/_pipeline/previews'), '--files-only',
                                '--include', 'studio-*-'+run+'.plan.json'))
    matches = [x['Name'] for x in names if re.fullmatch(r'studio-[0-9]{8}-'+run+r'\.plan\.json', x['Name'])]
    if len(matches) != 1:
        raise Hold('Missing or ambiguous Studio plan')
    plan = json.loads(drive.rc('cat', drive.remote('02_INDEXED_VAULT/_pipeline/previews/'+matches[0]), '--count', '2000000'))
    return plan_brief(plan, run, attempt)


def main():
    sys.path.insert(0, str(ROOT/'scripts'))
    from video_intake import Drive
    if not os.getenv('VIDEO_DRIVE_JSON', '').strip():
        def clean(key):
            return os.environ[key].strip().strip('"').strip()
        os.environ['VIDEO_DRIVE_JSON'] = json.dumps(dict(client_id=clean('G_ID'),
            client_secret=clean('G_SECRET'), refresh_token=clean('G_TOKEN')))
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(from_drive(Drive(Path(tmp)), os.environ['STUDIO_RUN'], os.environ['STUDIO_ATTEMPT'])))


if __name__ == '__main__':
    try:
        main()
    except Hold as err:
        raise SystemExit(str(err)) from None
    except Exception:
        raise SystemExit('Studio plan unavailable. No fallback to an unrelated cut.') from None
