"""Free music for the video pipeline (Jay 2026-12-13: real royalty-free music, no generic MIDI).

  pull     search Openverse (free, no key) for real recordings licensed for business use (CC0 or CC BY),
           per editing style; save up to 15 candidates each to 03_GOLDEN_SNAPSHOTS/music_candidates/
           as <Style>__NN_<title>.m4a plus candidates.json (title, artist, license, credit line, source).
  approve  copy the numbers Jay picked (config/music_approved.json) into the rotation:
           03_GOLDEN_SNAPSHOTS/<Style>__NN_<title>.m4a (+ .txt credit line when the license asks for one).
           The video job rotates through those in a fixed order.

Never CC BY-SA (it would bind the video's own license), never non-commercial, never MIDI.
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
    # Story_Cut: warm documentary, Vintage Soul. Proof_Cut: percussive, quick reveals (templates/*.json).
    'Story_Cut': ['soul instrumental', 'vintage soul', 'jazz instrumental', 'lofi', 'funk instrumental', 'acoustic guitar'],
    'Proof_Cut': ['hip hop instrumental', 'drum beat', 'breakbeat', 'funk drums', 'upbeat percussion', 'boom bap'],
}
LICENSES = {'cc0': None, 'by': 'CC BY'}
PER_STYLE = 15
API = 'https://api.openverse.org/v1/audio/'


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'thriftyflippaz-video-pipeline (thriftyflippaz.com)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def safe(name):
    return re.sub(r'[^A-Za-z0-9 ._()-]+', '', name).strip()[:40].strip(' .') or 'track'


def search(style):
    seen, out = set(), []
    for q in SEARCHES[style]:
        params = dict(q=q, license='cc0,by', category='music', page_size=20)
        try:
            data = json.loads(get(API+'?'+urllib.parse.urlencode(params)))
        except Exception:
            # Unverified filter syntax: fall back to a plain search and filter the licences here.
            data = json.loads(get(API+'?'+urllib.parse.urlencode(dict(q=q, page_size=20))))
        for r in data.get('results', []):
            lic = (r.get('license') or '').lower()
            ext = (r.get('filetype') or r.get('url', '').rsplit('.', 1)[-1]).lower()
            ms = r.get('duration')
            key = (r.get('title', '').lower(), (r.get('creator') or '').lower())
            if (lic not in LICENSES or ext in ('mid', 'midi') or not r.get('url') or key in seen
                    or (r.get('category') not in (None, 'music')) or (ms is not None and not 40000 <= ms <= 600000)):
                continue
            seen.add(key)
            out.append(r)
            if len(out) >= PER_STYLE:
                return out
    return out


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
                                 page=r.get('foreign_landing_url'), credit=credit(r), openverse_id=r.get('id')))
    path = work/'candidates.json'
    path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    d.rc('copyto', str(path), d.remote(CANDIDATES+'/candidates.json'))
    print(json.dumps({s: sum(m['style'] == s for m in manifest) for s in SEARCHES}))


def approve(d, work):
    picks = json.loads(APPROVED.read_text())
    listing = json.loads(d.rc('lsjson', d.remote(CANDIDATES), '--files-only'))
    names = {x['Path'] for x in listing}
    manifest = {m['file']: m for m in json.loads(d.rc('cat', d.remote(CANDIDATES+'/candidates.json')))}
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
    if not have:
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
