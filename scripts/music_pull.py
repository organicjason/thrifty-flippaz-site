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
from video_api import ROOT, file_hash, need  # noqa: E402

CANDIDATES = GOLD+'/music_candidates'
APPROVED = ROOT/'config/music_approved.json'
UPLOADS = ROOT/'config/music_uploads.json'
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


def upload_name(style, track):
    return f"{style}__{int(track['number']):02d}_{safe(track['title'])}.m4a"


def candidate_inventory(d):
    """The business inventory intentionally lists only the GOLD root."""
    try:
        rows=json.loads(d.rc('lsjson',d.remote(CANDIDATES),'--files-only','--hash-type','md5'))
    except Exception:
        return
    for row in rows:
        d.known[CANDIDATES+'/'+row['Path']]=row


def uploads(d, work):
    """Jay's own picks (config/music_uploads.json): find each dropped MP3 in 03_GOLDEN_SNAPSHOTS by its
    pinned MD5 (Drive) and SHA-256 (local), convert to AAC once and add it to the rotation. Any other file is ignored."""
    tracks = json.loads(UPLOADS.read_text())['tracks']
    candidate_inventory(d)
    by_md5 = {}
    for key, item in d.known.items():
        if (key.startswith(GOLD+'/') and key.count('/') == 1 or
                key.startswith(CANDIDATES+'/') and key.count('/') == 2) and key.lower().endswith('.mp3'):
            by_md5.setdefault(item.get('Hashes', {}).get('md5'), key)
    done, missing = 0, []
    for t in tracks:
        names = [upload_name(style, t) for style in t['styles']]
        need(all(style in SEARCHES for style in t['styles']) and len(set(names)) == len(names), 'bad upload entry')
        if all(GOLD+'/'+n in d.known for n in names):
            done += 1
            continue
        key = by_md5.get(t['md5'])
        if not key:
            missing.append(t['title'])
            continue
        mp3 = d.fetch(key, work/(t['md5']+'.mp3'))
        need(file_hash(mp3) == t['sha256'], 'uploaded track changed')
        m4a = work/(t['md5']+'.m4a')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(mp3), '-vn', '-c:a', 'aac', '-b:a', '192k',
                        '-ar', '48000', str(m4a)], check=True, timeout=300)
        for n in names:
            d.put(GOLD+'/'+n, m4a)
        done += 1
    print(json.dumps({'uploads_in_rotation': done, 'waiting_for_drive_drop': missing}))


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
        # Replace only generated candidate audio; Jay also drops his approved
        # original MP3s here. Never purge the folder and those originals.
        candidate_inventory(d)
        for key in list(d.known):
            if key.startswith(CANDIDATES+'/') and key.count('/') == 2 and re.fullmatch(
                    r'(Story_Cut|Proof_Cut)__\d{2}_.+\.m4a', key.rsplit('/',1)[-1]):
                d.rc('deletefile', d.remote(key))
                d.known.pop(key,None)
        pull(d, work)
    if json.loads(APPROVED.read_text()):
        approve(d, work)
    uploads(d, work)


if __name__ == '__main__':
    mode = sys.argv[1]
    need(mode in ('pull', 'approve', 'auto', 'uploads'), 'bad mode')
    with tempfile.TemporaryDirectory() as folder:
        d = Drive(Path(folder))
        d.inventory()
        dict(pull=pull, approve=approve, auto=auto, uploads=uploads)[mode](d, Path(folder))
# First live pull started 2026-12-13; retried after Jay freed Drive space (merge of this line runs music.yml).
