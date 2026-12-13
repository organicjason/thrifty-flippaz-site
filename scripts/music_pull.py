"""Free music for the video pipeline (Jay 2026-12-13: real royalty-free music, no generic MIDI).

  pull     ccMixter (free, no key): the top listener-ranked CC BY instrumentals per style
           per editing style; save up to 15 candidates each to 03_GOLDEN_SNAPSHOTS/music_candidates/
           as <Style>__NN_<title>.m4a plus candidates.json (title, artist, license, credit line, source).
  approve  copy the numbers Jay picked (config/music_approved.json) into the rotation:
           03_GOLDEN_SNAPSHOTS/<Style>__NN_<title>.m4a (+ .txt credit line when the license asks for one).
           The video job rotates through those in a fixed order.

Source: ccMixter, ranked by its listeners. CC BY only: never SA, never non-commercial.
Run: python3 scripts/music_pull.py pull|approve|auto   (GitHub Actions: music.yml)
"""
import json
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from video_intake import GOLD, Drive  # noqa: E402
from video_api import ROOT, need  # noqa: E402

CANDIDATES = GOLD+'/music_candidates'
APPROVED = ROOT/'config/music_approved.json'
SEARCHES = {
    # Jay 2026-12-13: funk, soul, hip-hop, lo-fi; only what listeners rank highest. Story_Cut warm, Proof_Cut punchy.
    'Story_Cut': ['soul', 'funk', 'lofi', 'jazz'],
    'Proof_Cut': ['hip_hop', 'funk', 'boom_bap', 'breakbeat'],
}
SOURCE = 'ccmixter-rank'
LICENSES = {'cc0': None, 'by': 'CC BY'}
PER_STYLE = 15
API = 'https://ccmixter.org/api/query'


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'thriftyflippaz-video-pipeline (thriftyflippaz.com)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def safe(name):
    return re.sub(r'[^A-Za-z0-9 ._()-]+', '', name).strip()[:40].strip(' .') or 'track'


def search(style):
    """ccMixter's own community ranking (sort=rank, its All Time Hot List order), instrumentals only,
    CC BY licence only (lic=by: business use allowed, credit required)."""
    seen, out = set(), []
    per_tag = max(1, PER_STYLE//len(SEARCHES[style]))
    for tag in SEARCHES[style]:
        params = dict(f='json', tags=tag, reqtags='instrumental', lic='by', sort='rank', limit=per_tag*3)
        data = json.loads(get(API+'?'+urllib.parse.urlencode(params)))
        taken = 0
        for u in data if isinstance(data, list) else data.get('results', []):
            files = [f for f in u.get('files', []) if str(f.get('download_url', '')).lower().endswith('.mp3')]
            key = (str(u.get('upload_name', '')).lower(), str(u.get('user_name', '')).lower())
            if not files or key in seen or 'nc' in str(u.get('license_url', '')).lower():
                continue
            seen.add(key)
            out.append(dict(title=u.get('upload_name'), creator=u.get('user_name'), license='by',
                            license_version='', license_url=u.get('license_url'), url=files[0]['download_url'],
                            foreign_landing_url=u.get('file_page_url'), source='ccmixter', id=u.get('upload_id'),
                            tag=tag))
            taken += 1
            if taken >= per_tag:
                break
    return out[:PER_STYLE]


def credit(r):
    if LICENSES[r['license'].lower()] is None:
        return None
    return f"Music: \"{r.get('title')}\" by {r.get('creator')} ({LICENSES[r['license'].lower()]} {r.get('license_version','')}) {r.get('foreign_landing_url','')}".replace('  ', ' ')


def pull(d, work):
    manifest = []
    for style in SEARCHES:
        for n, r in enumerate(search(style), 1):
            name = f'{style}__{n:02d}_{safe(r.get("title",""))}'
            raw, m4a = work/'raw', work/(name+'.m4a')
            try:
                raw.write_bytes(get(r['url']))
                # First 60 s, 48 kHz stereo AAC, levelled. The renderer sets the final mix.
                subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(raw), '-t', '60', '-vn', '-ac', '2',
                                '-ar', '48000', '-af', 'loudnorm=I=-16:TP=-1.5', '-c:a', 'aac', '-b:a', '192k', str(m4a)],
                               check=True, timeout=300)
            except Exception as exc:  # dead link or unreadable file: skip it, keep going
                print('skip', name, type(exc).__name__)
                continue
            d.put(CANDIDATES+'/'+m4a.name, m4a)
            manifest.append(dict(number=f'{n:02d}', style=style, file=m4a.name, title=r.get('title'), artist=r.get('creator'),
                                 license=r['license'], license_url=r.get('license_url'), source=r.get('source'),
                                 page=r.get('foreign_landing_url'), credit=credit(r), source_id=r.get("id")))
    path = work/'candidates.json'
    path.write_text(json.dumps(dict(source=SOURCE, tracks=manifest), indent=1, ensure_ascii=False))
    d.rc('copyto', str(path), d.remote(CANDIDATES+'/candidates.json'))
    print(json.dumps({s: sum(m['style'] == s for m in manifest) for s in SEARCHES}))


def approve(d, work):
    picks = json.loads(APPROVED.read_text())
    listing = json.loads(d.rc('lsjson', d.remote(CANDIDATES), '--files-only'))
    names = {x['Path'] for x in listing}
    raw = json.loads(d.rc('cat', d.remote(CANDIDATES+'/candidates.json')))
    manifest = {m['file']: m for m in (raw['tracks'] if isinstance(raw, dict) else raw)}
    done = 0
    for style, numbers in picks.items():
        need(style in SEARCHES, 'unknown style')
        for num in numbers:
            match = [n for n in names if n.startswith(f'{style}__{int(num):02d}_') and n.endswith('.m4a')]
            need(len(match) == 1, f'no candidate {style} {num}')
            name = match[0]
            if GOLD+'/'+name not in d.known:
                d.rc('copyto', d.remote(CANDIDATES+'/'+name), d.remote(GOLD+'/'+name))
            line = manifest.get(name, {}).get('credit')
            if line:
                txt = work/(name[:-4]+'.txt')
                txt.write_text(line+'\n')
                d.rc('copyto', str(txt), d.remote(GOLD+'/'+name[:-4]+'.txt'))
            done += 1
    print(json.dumps({'in_rotation': done}))


def auto(d, work):
    """On merge: fetch candidates the first time, then apply whatever Jay has picked so far."""
    try:
        have = 'candidates.json' in {x['Path'] for x in json.loads(d.rc('lsjson', d.remote(CANDIDATES), '--files-only'))}
    except Exception:
        have = False
    if have:
        old = json.loads(d.rc('cat', d.remote(CANDIDATES+'/candidates.json')))
        have = isinstance(old, dict) and old.get('source') == SOURCE
    if not have:
        try:
            d.rc('purge', d.remote(CANDIDATES))  # replaced set goes to Drive trash
        except Exception:
            pass
        pull(d, work)
    if json.loads(APPROVED.read_text()):
        approve(d, work)


if __name__ == '__main__':
    mode = sys.argv[1]
    need(mode in ('pull', 'approve', 'auto'), 'bad mode')
    with tempfile.TemporaryDirectory() as folder:
        d = Drive(Path(folder))
        d.inventory()
        dict(pull=pull, approve=approve, auto=auto)[mode](d, Path(folder))
# First live pull started 2026-12-13; retried after Jay freed Drive space (merge of this line runs music.yml).
