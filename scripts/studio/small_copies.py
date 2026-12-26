"""Save small private working copies of named moments, so an episode can be cut where large originals cannot be downloaded.

Same private request file as measure.py: {"copies": {"<Drive ID>": [[start seconds, seconds], ...]}}.
Originals are only read. The copies folder holds one episode's copies: each run replaces the last run's, so it never piles up.
No model, no story, no edit. Prints counts only.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import workspace

FOLDER = 'tf:02_INDEXED_VAULT/_pipeline/small-copies'
MOMENTS, SECONDS, BYTES = 24, 9.0, 9_500_000


def read_request(path):
    copies = json.loads(Path(path).read_text()).get('copies') or {}
    if not isinstance(copies, dict) or sum(len(v) for v in copies.values()) > MOMENTS:
        raise ValueError('Unusable copies request')
    for key, moments in copies.items():
        if not re.fullmatch(r'[A-Za-z0-9_-]{20,}', key) or not moments or any(
                len(m) != 2 or not m[0] >= 0 or not 0 < m[1] <= SECONDS for m in moments):
            raise ValueError('Unusable copies request')
    return copies


def library():
    """IDs of the owner's camera clips in his one approved intake folder. One listing; no label is read or changed."""
    from video_source import intake_remote
    from video_timeline import screen_name
    def read(*args):
        return json.loads(subprocess.run(['rclone', *args, '--drive-skip-shortcuts'], check=True, capture_output=True, timeout=150).stdout)
    remote = intake_remote(read('cat', 'tf:02_INDEXED_VAULT/_pipeline/capture-source.json'))
    return {r['ID'] for r in read('lsjson', remote, '--files-only') if Path(r['Path']).suffix.lower() in ('.mov', '.mp4', '.m4v')
            and not screen_name(r['Path']) and not r['Path'].lower().startswith(('studio-', 'copy_'))}


def shrink(src, at, seconds, out):
    from render import TONEMAP, hdr
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(at), '-i', str(src), '-t', str(seconds), '-map', '0:v:0', '-map', '0:a:0?',
                    '-vf', (TONEMAP if hdr(str(src)) else '') + "scale='if(gt(iw,ih),1920,1080)':-2,format=yuv420p",
                    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22', '-maxrate', '4500k', '-bufsize', '4500k', '-r', '30',
                    '-c:a', 'aac', '-b:a', '128k', '-ac', '2', '-ar', '48000', '-map_metadata', '-1', str(out)], check=True, timeout=600)
    if not 0 < out.stat().st_size <= BYTES:
        raise ValueError('Copy is too large')


def library_parts():
    """The owner's own pinned effects library, in pieces small enough to fetch in a chat. Private folder to private folder."""
    import hashlib
    from effects_library import CATALOG
    pinned = CATALOG['expanded_archive']
    with tempfile.TemporaryDirectory() as tmp:
        whole, out = Path(tmp)/pinned['name'], Path(tmp)/'out'; out.mkdir()
        subprocess.run(['rclone', 'copyto', 'tf:02_INDEXED_VAULT/_pipeline/'+pinned['name'], str(whole), '--drive-skip-shortcuts'], check=True, timeout=600)
        data = whole.read_bytes()
        if hashlib.sha256(data).hexdigest() != pinned['sha256']:
            raise ValueError('Effects library changed')
        parts = [data[i:i+9_000_000] for i in range(0, len(data), 9_000_000)]
        for i, part in enumerate(parts):
            (out/f'effects-library-{i:02d}.part').write_bytes(part)
        subprocess.run(['rclone', 'sync', str(out), FOLDER, '--checksum', '--drive-skip-shortcuts', '--drive-use-trash=false', '--max-delete', str(MOMENTS)], check=True, timeout=900)
    print(f'COMPLETED small copies: {len(parts)} saved, 0 not in the library')


def run(request):
    if json.loads(Path(request).read_text()).get('effects_library') is True:
        return library_parts()
    copies = read_request(request)
    if not copies:
        print('COMPLETED small copies: 0 saved, 0 not in the library')
        return
    live = library()
    saved = 0
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)/'out'; out.mkdir()
        for key, moments in copies.items():
            if key not in live:
                continue
            with tempfile.TemporaryDirectory(dir=tmp) as one:
                src = workspace.fetch(key, Path(one))
                for at, seconds in moments:
                    shrink(src, at, seconds, out/f'{key[:12]}-{round(at*1000):06d}.mp4'); saved += 1
        if saved:
            subprocess.run(['rclone', 'sync', str(out), FOLDER, '--checksum', '--drive-skip-shortcuts', '--drive-use-trash=false', '--max-delete', str(MOMENTS)], check=True, timeout=900)
    print(f'COMPLETED small copies: {saved} saved, {sum(k not in live for k in copies)} not in the library')
    if not saved:
        raise SystemExit('No requested clip is in the library')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--request', type=Path, required=True)
    run(p.parse_args().request)
