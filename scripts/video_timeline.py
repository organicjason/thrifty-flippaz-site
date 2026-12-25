"""Capture-time index. Private Drive only. A neighboring clip never grants edit rights."""
from collections import defaultdict
from datetime import date, datetime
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
from video_source import PHONE_ROOT_SHA256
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


def place_tokens(path,secret):
    """Match overlapping coarse cells within this private library. Never persist coordinates."""
    import hmac
    try:
        if path.suffix.lower() in VIDEOS:
            tags=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
                'format_tags=com.apple.quicktime.location.ISO6709,location,location-eng',
                '-of','json',str(path)],timeout=40,stderr=subprocess.DEVNULL))['format']['tags']
            value=next(tags[k] for k in ('com.apple.quicktime.location.ISO6709','location','location-eng') if tags.get(k))
            match=re.match(r'^([+-][0-9]{2}(?:[.][0-9]+)?)([+-][0-9]{3}(?:[.][0-9]+)?)(?=[+/-]|$)',value)
            if not match:
                return []
            lat,lon=map(float,match.groups())
        else:
            if path.suffix.lower() in ('.heic','.heif'):
                with path.open('rb') as f:
                    data=f.read(1024*1024)
                head=re.search(b'MM\x00[*]|II[*]\x00',data)
                if not head:
                    return []
                exif=Image.Exif()
                exif.load(data[head.start():])
                gps=exif.get_ifd(34853)
            else:
                with Image.open(path) as im:
                    gps=im.getexif().get_ifd(34853)
            def decimal(i,positive,negative):
                ref=gps[i]
                if isinstance(ref,bytes):
                    ref=ref.decode('ascii')
                if ref not in (positive,negative):
                    raise ValueError()
                d,m,s=map(float,gps[i+1])
                return (d+m/60+s/3600)*(1 if ref==positive else -1)
            lat,lon=decimal(1,'N','S'),decimal(3,'E','W')
        if not (-90<=lat<=90 and -180<=lon<=180) or (lat==lon==0):
            return []
        # Half-cell overlaps reduce boundary errors. A shared cell is context, not a place name.
        return [hmac.new(secret.encode(),f'{a}:{b}:{math.floor(500*lat+a/2)}:{math.floor(500*lon+b/2)}'.encode(),
                         'sha256').hexdigest()[:24] for a in range(2) for b in range(2)]
    except Exception:
        return []  # Missing location is never evidence of a different store.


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


def filename_date(name):
    """Date prefix on an archive video is a date hint, NOT a capture clock."""
    path = Path(name)
    match = re.match(r'^(20[0-9]{2}-[0-9]{2}-[0-9]{2})_', path.name)
    if path.suffix.lower() not in VIDEOS or not match:
        return None
    try:
        return date.fromisoformat(match[1]).isoformat()
    except ValueError:
        return None


def with_filename_date(row, name):
    """Reevaluate the current name even on a byte-identical cache hit."""
    result = dict(row)
    result.pop('filename_date', None)
    day = filename_date(name) if result.get('captured') is None else None
    if day:
        result['filename_date'] = day
    return result


def capture_clock(path, expected_sha256):
    """Studio's private staged-source clock, measured before conversion."""
    row = with_filename_date(metadata(path), path.name)
    need(row['sha256'] == expected_sha256, 'source changed during metadata handoff')
    if path.name.lower().startswith(('studio-', 'copy_')) and row['captured']:
        row['basis'] = 'export'
    return {k: row[k] for k in ('captured', 'basis', 'filename_date') if k in row}


def blocks(labels):
    """Partition exact clocks before eligibility; date hints never bridge a gap."""
    dated, undated, date_only = [], [], defaultdict(list)
    for digest, row in labels.items():
        t = row.get('captured')
        if type(t) not in (int, float) or not math.isfinite(t) or t <= 0:
            day = row.get('filename_date')
            if day:
                date_only[day].append(digest)
            else:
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
    return dict(days=dict(days), undated=sorted(undated),
                date_only={day: sorted(hashes) for day, hashes in sorted(date_only.items())})


def memberships(timeline):
    return {h: (day, group['start']) for day, groups in timeline['days'].items()
            for group in groups for h in group['sources']}


def by_digest(files):
    rows, hints = {}, defaultdict(set)
    for key, item in sorted(files.items()):
        h = item['sha256']
        row = rows.setdefault(h, dict(captured=item['captured'], basis=item['basis'],
                                      kind=item['kind'], ids=[]))
        row['ids'].append(key)
        if item.get('filename_date'):
            hints[h].add(item['filename_date'])
    for h, days in hints.items():
        # Conflicting alias names do not establish a date.
        if rows[h]['captured'] is None and len(days) == 1:
            rows[h]['filename_date'] = next(iter(days))
    return rows


def scan_sources(entries, cache, fetch, secret=None):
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
            files[key] = with_filename_date(old, path.name)
            continue
        source = fetch(item)
        try:
            need(file_hash(source, 'md5') == md5, 'source changed during scan')
            row = metadata(source)
            if secret and row['kind'] in ('video','photo') and not screen_name(path.name):
                row['cells']=place_tokens(source,secret)
            if path.name.lower().startswith(('studio-', 'copy_')) and row['captured']:
                row['basis'] = 'export'
            files[key] = with_filename_date(dict(row, md5=md5), path.name)
        finally:
            source.unlink(missing_ok=True)
    return files


SCREEN_NAMES = ('screenrecording', 'screen recording', 'screen_recording', 'screen-recording', 'rpreplay')


def screen_name(key):
    return key.lower().startswith(SCREEN_NAMES)


def camera_name(key):
    """A camera original under any name (TF_ shortcut uploads, IMG_*.MOV). Screen recordings,
    exports and editing copies never qualify; capture dates are checked separately."""
    return bool(re.fullmatch(r'TF_\d{14}_[0-9a-f]{16}\.mov', key, re.I) or
                (Path(key).suffix.lower() in VIDEOS and not screen_name(key) and
                 not key.lower().startswith(('studio-', 'copy_'))))


def refresh(d, work):
    """Use only the owner-approved business intake. The workspace stores receipts."""
    config = d.read_json('capture-source.json')
    if config is None:
        return {}
    folder = config['folder']
    need(hashlib.sha256(folder.encode()).hexdigest() == PHONE_ROOT_SHA256, 'unapproved intake')
    # Only list and download on the phone remote. Writes stay in the original private workspace.
    remote = 'tf,root_folder_id=' + folder + ':'
    options = ('--drive-skip-shortcuts',)
    entries = d.entries if hasattr(d,'entries') else json.loads(
        d.rc('lsjson',remote,'--files-only','--hash-type','md5',*options))
    # Drive permits same-name aliases. Keep every ID when the bytes match.
    # A by-name download is unsafe only if those aliases disagree.
    paths = {}
    for item in entries:
        name = item['Path']
        need('/' not in name and name not in ('.', '..'), 'invalid phone path')
        if Path(name).suffix.lower() in VIDEOS | STILLS | {'.json'}:
            md5 = item.get('Hashes',{}).get('md5')
            need(md5 and paths.setdefault(name,md5)==md5,'conflicting TF Intake names')
    name = 'capture-timeline.json'
    old = d.read_json(name) or {}

    def fetch(item):
        k = item['Path']
        tmp = d.temp / ('capture' + Path(k).suffix.lower())
        d.rc('copyto', (d.remote(k) if item.get('library') else remote + k), str(tmp), *options)
        return tmp

    # Library base (#289): indexed vault originals join by SHA-256. TF Intake copies win.
    library = d.library_entries() if hasattr(d, 'library_entries') else []
    files = scan_sources(entries + library, old.get('files', {}), fetch, folder)
    labels = by_digest(files)
    # Phone batches give private review context, never a publication grant.
    from video_labels import normalize_rows
    d.phone_labels = {}
    d.phone_files = {}
    d.phone_ids = {}
    d.camera_uploads = set()
    d.screen_digests = set()  # any alias named as a screen recording restricts the digest
    for item in entries:
        key = item['Path']
        if re.fullmatch(r'TF-Intake-Labels-\d{8}\.json',key):
            need(0 < item['Size'] < 4_000_000, 'bad intake labels')
            path = fetch(item)
            need(file_hash(path,'md5') == item['Hashes']['md5'], 'intake labels changed')
            batch = json.loads(path.read_bytes())
            path.unlink()
            need(batch['version'] == 1,'unsupported intake labels')
            for h, row in normalize_rows(batch['labels']).items():
                if h not in labels:
                    continue
                # A conflict blocks the source, regardless of listing order.
                if d.phone_labels.setdefault(h,row) != row:
                    d.phone_labels[h] = dict(private=True, subject='conflict')
        elif item.get('ID') in files:
            h = files[item['ID']]['sha256']
            if h not in d.phone_ids or item['ID'] < d.phone_ids[h]:
                d.phone_files[h] = remote+key
                d.phone_ids[h] = item['ID']
            if camera_name(key):
                d.camera_uploads.add(h)
            if screen_name(key):
                d.screen_digests.add(h)

    d.live_timeline = labels
    if hasattr(d,'bind_sources'):
        d.bind_sources(labels)
        for h in d.camera_uploads:
            labels[h]['camera_upload'] = True
    if getattr(d,'story_context',False):
        # Upgrade existing receipts gradually, starting with fresh notes and neighboring stills.
        # Keep missing or stale results from entering the cache or granting eligibility.
        excluded=set(d.screen_digests)|set(d.denied)|{h for h,k in d.intents.items() if k=='exclude_test'}
        starts=[labels[h]['captured'] for h in d.intents if h not in excluded and h in labels and labels[h]['captured']]
        cells={v['sha256']:v['cells'] for v in files.values() if 'cells' in v}
        todo={}
        for item in entries+library:
            f=files.get(item.get('ID'))
            if not f or not f['captured'] or f['kind'] not in ('photo','video') or f['basis']=='export':
                continue
            h=f['sha256']
            if h in cells or h in excluded or item.get('Size',0)>250000000 or d.phone_labels.get(h,{}).get('private'):
                continue
            if f['kind']=='video' and f['basis']!='com.apple.quicktime.creationdate':
                continue
            near=any(abs(t-f['captured'])<=300 for t in starts)
            priority=(0 if h in d.intents else 1 if near else 2,-f['captured'],h)
            todo.setdefault(h,(priority,item))
        remaining=600_000_000
        for h,(_,item) in sorted(todo.items(),key=lambda z:z[1][0])[:20]:
            if item.get('Size',0)>remaining:
                continue
            remaining-=item.get('Size',0)
            path=fetch(item)
            try:
                need(file_hash(path)==h,'context bytes changed')
                cells[h]=place_tokens(path,folder)
            finally:
                path.unlink(missing_ok=True)
        for key,v in list(files.items()):
            h=v['sha256']
            if h in cells:
                files[key]=dict(v,cells=cells[h])
                labels[h]['cells']=cells[h]
    result = dict(version=2, source='TF Intake + library', timezone=PT.key, gap_seconds=GAP, files=files, **blocks(labels))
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


def review_groups(timeline, indexed, reviewed, phone, known, work, skip=frozenset()):
    """Bound a private camera review by two compatible, independent subject labels."""
    from video_labels import HUNT_SHOTS
    from compile_scene_graph import BROLL, LIMIT
    def entry(h,subject):
        row = timeline[h]
        evidence = dict(source='TF Intake',subject=subject) if row.get('ids') else subject
        return (h,row['captured'],evidence)
    # Ignore arrival order and filenames. No interpolation across outings, exports,
    # explicitly restricted clips, sale claims, or separately routed footage.
    for groups in reversed(list(blocks(timeline)['days'].values())):
        for group in reversed(groups):
            # New camera-only batches have no editorial claim. Never admit a
            # known private source, export, recording or a previously routed clip.
            videos = [h for h in group['sources'] if timeline[h]['kind']=='video' and h not in skip]
            if len(videos)>=2 and all(
                    timeline[h].get('camera_upload') and h not in reviewed and h not in phone and h not in indexed
                    and timeline[h]['basis']=='com.apple.quicktime.creationdate'
                    and f'{work}/delivered/{h}.json' not in known for h in videos):
                for start in range(0,len(videos)-1,LIMIT):
                    yield [entry(h,None) for h in videos[start:start+LIMIT]]
                continue
            pending, end = [], 0
            for h in group['sources'] + [None]:
                row = timeline.get(h, {})
                if h and row['kind'] != 'video':
                    continue
                x = indexed.get(h, {})
                prior = x.get('label', {})
                evidence = [r for r in (reviewed.get(h), phone.get(h), prior if
                            prior.get('subject') not in (None,'unknown') else None) if r is not None]
                anchor = bool(evidence)
                blocked = (h in skip or row.get('basis') != 'com.apple.quicktime.creationdate' or
                           x.get('sale_slug') or x.get('routing',{}).get('series',BROLL) != BROLL or
                           f'{work}/delivered/{h}.json' in known or
                           any(r.get('private', True) or r.get('subject') not in HUNT_SHOTS or
                               r.get('kind','video') != 'video' or r.get('session') or
                               r.get('sequence') or r.get('sale_slug') or r.get('windows') or
                               r.get('candidate_unit') or r.get('decision','Candidate') != 'Candidate'
                               for r in evidence))
                if blocked or len(pending) >= LIMIT:
                    if end >= 2:
                        yield pending[:end]
                    pending, end = [], 0
                if not blocked and (pending or anchor):
                    pending.append(entry(h,evidence[0]['subject'] if anchor else None))
                    if anchor:
                        end = len(pending)


def preceding_context(timeline, phone, reviewed, first):
    """Record nearby private activity without inferring a transaction or including screen pixels."""
    for groups in blocks(timeline)['days'].values():
        for group in groups:
            if first not in group['sources']:
                continue
            context = []
            for h in group['sources']:
                if h == first:
                    return context
                label = reviewed.get(h,phone.get(h,{}))
                if (label.get('subject')=='screen' and label.get('private') is True and
                        label.get('use') in ('buyer_message','account_check')):
                    context.append(dict(source=h,captured=timeline[h]['captured'],
                                        use=label['use'],scope='context_only'))
    return []
