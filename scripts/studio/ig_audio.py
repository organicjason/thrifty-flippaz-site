"""Read-only Sound Collection shortlist. Temporary preview analysis only. No playback, saved audio or publishing."""
import argparse
import json
import os
import re
import statistics
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from workspace import ROOT, digest
from ig_audio_features import fit, measure

BRIEF = ROOT / 'config/ig-audio-review.json'
PROFILES = json.loads((ROOT / 'config/story_bible.json').read_text())['content_defaults']
ACCOUNT = 'thriftyflippaz'
GRAPH = 'https://graph.facebook.com/v27.0/'
STYLE = json.loads((ROOT / 'config/ig-audio-style.json').read_text())


def normalized(text):
    return re.sub(r'[^a-z0-9]+', ' ', text.casefold()).strip().replace('lo fi', 'lofi')


def allowed(row):
    title = normalized(row['title'])
    artist = normalized(row['display_artist'])
    return (str(row['audio_id']) not in STYLE['exclude_ids'] + STYLE['reserve_only']
            and not (artist == 'lightbox music' and title == 'boom bap')
            and not any(artist == normalized(a) and normalized(t) in title
                        for a, t in STYLE['exclude_recordings'])
            and not any(' '+word+' ' in ' '+title+' ' for word in STYLE['avoid']))


def rank_track(row, term, rank, short):
    # Metadata, not a claim about audio features or licensing.
    title = normalized(row['title'])
    tokens = set(title.split())
    match = tokens.intersection({'lofi', 'soul', 'soulful', 'funk', 'funky', 'vintage',
                                 'groove', 'dusty', 'vinyl', 'crate', 'boom', 'bap', 'jazz'})
    return (6 * min(2, len(match)) + 4 * (term in title) + 2 * ('instrumental' in tokens)
            + 4 * (term in ('lofi hip hop', 'boom bap', 'vintage funk'))
            + 2 * (term in (('funk', 'boom bap') if short else ('lofi', 'soul')))
            - min(rank, 18) / 3)


class Hold(Exception):
    pass


def brief_for(video, category, plan=None):
    """Only timing and a digest leave the local edit. Never send the video to Meta."""
    fingerprint = digest(video)
    if plan and plan['studio']['reel'] != fingerprint:
        raise Hold('Studio plan belongs to a different export')
    duration = int(round(1000 * float(subprocess.check_output([
        'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
        'stream=duration', '-of', 'csv=p=0', str(video)], text=True))))
    result = subprocess.run([
        'ffmpeg', '-nostdin', '-hide_banner', '-nostats', '-i', str(video),
        '-vf', r'scale=180:320,select=gt(scene\,0.22),showinfo',
        '-an', '-f', 'null', '-'], check=True, capture_output=True, text=True)
    cuts = [round(float(t)*1000) for t in re.findall(r'pts_time:\s*([\d.]+)', result.stderr)]
    return dict(reel=fingerprint, content_type=category, duration_ms=duration, cuts_ms=cuts)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise Hold('Unexpected Graph redirect')


def graph(path, **params):
    if path not in ('me/accounts', 'ig_audio') and not re.fullmatch(r'[0-9]+', path):
        raise Hold('Unexpected Graph resource')
    token = os.environ.get('IG_TOKEN', '').strip()
    if not token:
        raise Hold('Missing Instagram connection')
    req = urllib.request.Request(GRAPH + path + '?' + urllib.parse.urlencode(params),
                                 headers={'Authorization': 'Bearer ' + token}, method='GET')
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=20) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            err = json.load(exc).get('error', {})
            code = int(err.get('code', 0))
            sub = int(err.get('error_subcode', 0))
        except (ValueError, TypeError, AttributeError):
            code = sub = 0
        raise Hold(f'{path if not path.isdigit() else "metadata"} HTTP {exc.code}, '
                   f'Meta code {code}, subcode {sub}') from None
    except (OSError, ValueError):
        raise Hold('Graph service unavailable or invalid response') from None
    if not isinstance(payload, dict) or 'error' in payload:
        raise Hold('Graph rejected request')
    return payload


def account(get):
    pages = get('me/accounts', fields='instagram_business_account{id,username}', limit=100)
    for page in pages.get('data', []):
        ig = page.get('instagram_business_account') or {}
        uid = str(ig.get('id', ''))
        if re.fullmatch(r'[0-9]+', uid) and str(ig.get('username')).casefold() == ACCOUNT:
            return uid
    raise Hold('No matching linked business account')


def preview(row):
    link = row.get('on_platform_audio_preview_link') or ''
    u = urllib.parse.urlsplit(link)
    if (u.scheme == 'https' and u.netloc in ('instagram.com', 'www.instagram.com')
            and re.fullmatch(r'/(?:reels?|audio)/[a-zA-Z0-9_/-]+', u.path)):
        return 'https://' + u.netloc + u.path
    return None


def usable(row, ms):
    return (row.get('audio_type') == 'music' and str(row.get('audio_id', '')).isdigit()
            and int(row.get('duration_in_ms') or 0) >= ms
            and bool(row.get('title')) and bool(row.get('display_artist'))
            and row.get('is_ads_eligible') is not False)


def choose(brief, get=graph, analyze=measure):
    ms, cuts = brief['duration_ms'], brief['cuts_ms']
    if not (isinstance(ms, int) and 0 < ms <= 1200000 and cuts == sorted(set(cuts))
            and all(isinstance(t, int) and 0 < t < ms for t in cuts)
            and re.fullmatch('[a-f0-9]{64}', brief['reel'])):
        raise Hold('Invalid video analysis')
    category = brief['content_type']
    profile = PROFILES[category]
    spans = [b-a for a, b in zip([0]+cuts, cuts+[ms])]
    short = statistics.median(spans) <= 2500
    terms = STYLE[profile]
    uid = account(get)
    print('Verified Instagram account @' + ACCOUNT, flush=True)
    choices = {}
    excluded = set(map(str, brief.get('exclude_ids', [])))
    for index, term in enumerate(terms):
        response = get('ig_audio', user_id=uid, audio_type='music', search_query=term)
        rows = response.get('audio', response.get('data'))
        if not isinstance(rows, list):
            raise Hold('Unexpected audio search schema')
        print('Music search', term, 'returned', len(rows), flush=True)
        for rank, row in enumerate(rows):
            key = str(row.get('audio_id'))
            if key in excluded or not usable(row, ms) or not allowed(row):
                continue
            score = rank_track(row, term, rank, short) - index / 4
            if key not in choices or score > choices[key][0]:
                choices[key] = (score, term, row)
    # Sample across all searches, with no more than two recordings per artist.
    from collections import Counter
    pool, sampled, errors = [], Counter(), Counter()
    excluded_artists = {normalized(a) for a, _ in STYLE['exclude_recordings']}
    ordered = sorted(choices, key=lambda k: (-choices[k][0], k))
    for pos in range(6):
        for term in terms:
            items = [k for k in ordered if choices[k][1] == term]
            if len(items) <= pos:
                continue
            key = items[pos]
            _, _, row = choices[key]
            artist = normalized(row['display_artist'])
            if sampled[artist] >= 2 or artist in excluded_artists or sum(sampled.values()) >= 24:
                continue
            sampled[artist] += 1
            metrics = analyze(row.get('download_url'), brief)
            if isinstance(metrics, str):
                errors[metrics] += 1
                continue
            score = fit(metrics, STYLE['tempo_window'])
            if score is not None:
                pool.append((score, key, metrics))
    print('Preview analysis', dict(attempts=sum(sampled.values()), failures=dict(errors), matched=len(pool)), flush=True)
    results, artists, checks = [], set(), 0
    for score, key, metrics in sorted(pool, reverse=True):
        _, term, row = choices[key]
        if normalized(row['display_artist']) in artists:
            continue
        if len(results) == 3 or checks >= 4:
            break
        checks += 1
        check = get(key, user_id=uid)
        if (not usable(check, ms) or str(check['audio_id']) != key
                or any(check[k] != row[k] for k in ('title', 'display_artist'))):
            continue
        url = preview(check) or preview(row)
        artists.add(normalized(row['display_artist']))
        results.append(dict(status='review_only', reel=brief['reel'], duration_ms=ms,
                    profile=profile, median_shot_ms=statistics.median(spans),
                    candidates=len(choices), search=term, audio_id=key,
                    title=check['title'][:150], artist=check['display_artist'][:150],
                    measurements=metrics, track_ms=int(check['duration_in_ms']), instagram_preview=url or f'https://www.instagram.com/reels/audio/{key}/',
                    temporary_preview_available=bool(check.get('download_url') or row.get('download_url')),
                    published=False))
    if not results:
        raise Hold('No eligible music verified for this edit')
    return dict(**results[0], alternatives=results[1:])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--inspect', type=Path)
    parser.add_argument('--plan', type=Path)
    parser.add_argument('--category', choices=PROFILES)
    parser.add_argument('--brief', type=Path, default=BRIEF)
    args = parser.parse_args()
    if args.inspect:
        if not args.category:
            parser.error('Specify a content category')
        plan = json.loads(args.plan.read_text()) if args.plan else None
        print(json.dumps(brief_for(args.inspect, args.category, plan), indent=2))
        return
    try:
        result = choose(json.loads(args.brief.read_text()))
    except Hold as err:
        raise SystemExit('Review blocked: ' + str(err)) from None
    print('REVIEW ' + json.dumps(result, ensure_ascii=True))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as out:
            print('## Instagram music review', file=out)
            print('Measured preview matches for listening review. Nothing posted. No audio mixed.', file=out)
            for pick in [result, *result['alternatives']]:
                label = re.sub(r'[^\w .,()&-]', '', pick['title']+' by '+pick['artist'])
                print(f"- [{label}](https://www.instagram.com/reels/audio/{pick['audio_id']}/) ({pick['search']}, ~{pick['measurements']['bpm']} BPM)", file=out)


if __name__ == '__main__':
    main()
