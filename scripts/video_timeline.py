"""Capture-time index. Private Drive only. A neighboring clip never grants edit rights."""
from collections import defaultdict
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
from zoneinfo import ZoneInfo

from PIL import Image

from video_api import file_hash, need

PT = ZoneInfo('America/Los_Angeles')
GAP = 3600
# Bind the private configuration to the single approved read-only source.
PHONE_ROOT_SHA256 = '3696a12ea805cd26206c9397ab8cdb29631b480b3ecb0dd7c250e92264083db9'
VIDEOS = {'.mov', '.mp4', '.m4v'}
STILLS = {'.heic', '.heif', '.png', '.jpeg', '.jpg', '.webp', '.dng'}


def video_time(tags):
    for key in ('com.apple.quicktime.creationdate', 'creation_time'):
        try:
            value = datetime.fromisoformat(tags[key].replace('Z', '+00:00'))
            if value.tzinfo:
                return value.timestamp(), key
        except (KeyError, ValueError, AttributeError, OverflowError):
            continue
    return None, 'undated'


def still_time(path):
    try:
        if path.suffix.lower() in ('.heic', '.heif'):
            # The embedded TIFF header is commonly preceded by a HEIF offset.
            with path.open('rb') as f:
                data = f.read(1024 * 1024)
            header = re.search(b'MM\x00[*]|II[*]\x00', data)
            if not header:
                return None, 'undated'
            exif = Image.Exif()
            exif.load(data[header.start():])
            tags = exif.get_ifd(34665)
        else:
            with Image.open(path) as im:
                exif = im.getexif()
                tags = exif.get_ifd(34665)
        for key, offset in ((36867, 36881), (36868, 36882)):
            stamp = tags.get(key) or exif.get(key)
            if not stamp:
                continue
            t = datetime.strptime(stamp, '%Y:%m:%d %H:%M:%S')
            zone = tags.get(offset) or exif.get(offset)
            if zone:
                return datetime.strptime(stamp + zone, '%Y:%m:%d %H:%M:%S%z').timestamp(), 'exif'
            local = t.replace(tzinfo=PT)
            if local.utcoffset() != local.replace(fold=1).utcoffset():
                return None, 'ambiguous_local'
            return local.timestamp(), 'exif_pacific'
    except (OSError, AttributeError, ValueError, TypeError, OverflowError, SyntaxError):
        pass
    return None, 'undated'


def metadata(path):
    suffix = path.suffix.lower()
    if suffix in VIDEOS:
        tags = json.loads(subprocess.check_output([
            'ffprobe', '-v', 'error', '-show_entries',
            'format_tags=creation_time,com.apple.quicktime.creationdate',
            '-of', 'json', str(path)], timeout=45, stderr=subprocess.PIPE))
        stamp, basis = video_time(tags.get('format', {}).get('tags', {}))
        kind = 'video'
    else:
        stamp, basis = still_time(path)
        kind = 'screenshot' if suffix == '.png' else 'photo'
    return dict(sha256=file_hash(path), captured=stamp, basis=basis, kind=kind)


def blocks(labels):
    """Partition all kinds before eligibility filtering. Undated files never bridge a gap."""
    dated, undated = [], []
    for digest, row in labels.items():
        t = row.get('captured')
        if type(t) not in (int, float) or not math.isfinite(t) or t <= 0:
            undated.append(digest)
            continue
        dated.append((t, digest))
    days = defaultdict(list)
    for t, digest in sorted(dated):
        date = datetime.fromtimestamp(t, PT).date().isoformat()
        groups = days[date]
        if not groups or t - groups[-1]['end'] >= GAP:
            groups.append(dict(start=t, end=t, sources=[]))
        groups[-1]['sources'].append(digest)
        groups[-1]['end'] = t
    return dict(days=dict(days), undated=sorted(undated))


def memberships(timeline):
    return {h: (day, group['start']) for day, groups in timeline['days'].items()
            for group in groups for h in group['sources']}


def by_digest(files):
    rows = {}
    for key, item in sorted(files.items()):
        h = item['sha256']
        row = rows.setdefault(h, dict(captured=item['captured'], basis=item['basis'],
                                      kind=item['kind'], ids=[]))
        row['ids'].append(key)
    return rows


def scan_sources(entries, cache, fetch):
    """Reuse only unchanged Drive IDs with the same byte digest. Never persist filenames."""
    files = {}
    for item in entries:
        path = Path(item['Path'])
        suffix = path.suffix.lower()
        if suffix not in VIDEOS | STILLS:
            continue
        key, md5 = item.get('ID'), item.get('Hashes', {}).get('md5')
        need(key and re.fullmatch('[a-f0-9]{32}', md5 or ''), 'missing media identity')
        old = cache.get(key)
        if old and old['md5'] == md5:
            files[key] = old
            continue
        source = fetch(item)
        try:
            need(file_hash(source, 'md5') == md5, 'source changed during scan')
            row = metadata(source)
            if path.name.lower().startswith(('studio-', 'copy_')) and row['captured']:
                row['basis'] = 'export'
            files[key] = dict(row, md5=md5)
        finally:
            source.unlink(missing_ok=True)
    return files


def refresh(d, work):
    """Load TF Intake and indexed vault sources without moving or copying originals in Drive."""
    config = d.read_json('capture-source.json')
    if config is None:
        return {}
    folder = config['folder']
    need(hashlib.sha256(folder.encode()).hexdigest() == PHONE_ROOT_SHA256, 'unapproved intake')
    # Only list and download on the phone remote. Writes stay in the original private workspace.
    remote = 'tf,root_folder_id=' + folder + ':'
    options = ('--drive-skip-shortcuts',)
    entries = json.loads(d.rc('lsjson', remote, '--files-only', '--hash-type', 'md5', *options))
    for item in entries:
        need('/' not in item['Path'] and item['Path'] not in ('.', '..'), 'invalid phone path')
    vault = work.split('/')[0]
    archive = {k: v for k, v in d.known.items() if k.startswith(vault + '/') and
               k.endswith('/source.MOV') and v.get('ID')}
    entries.extend(dict(v, Path=k) for k, v in archive.items())
    name = 'capture-timeline.json'
    old = d.read_json(name) or {}

    def fetch(item):
        k = item['Path']
        tmp = d.temp / ('capture' + Path(k).suffix.lower())
        if k in archive:
            return d.fetch(k, tmp)
        d.rc('copyto', remote + k, str(tmp), *options)
        return tmp

    files = scan_sources(entries, old.get('files', {}), fetch)
    labels = by_digest(files)
    result = dict(version=1, timezone=PT.key, gap_seconds=GAP, files=files, **blocks(labels))
    if result != old:
        path = d.temp / name
        path.write_text(json.dumps(result, sort_keys=True, allow_nan=False))
        dest = work + '/' + name
        if old:
            need(d.stat(dest)['Hashes']['md5'] == d.known[dest]['Hashes']['md5'], 'timeline changed')
        d.rc('copyto', str(path), d.remote(dest), '--checksum')
        current = d.stat(dest)
        need(current['Hashes']['md5'] == file_hash(path, 'md5'), 'timeline checksum mismatch')
        d.known[dest] = current
    return labels
