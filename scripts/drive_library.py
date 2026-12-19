"""One library, no copies (Jay 2026-12-13: "footage needs to be classified and separated in a way that makes
sense; there shouldn't be duplicity of clips").

Every run (drive-library.yml):
  1. Same name + same content twice in one folder  -> extras to Drive trash (rclone dedupe, skip mode).
  2. Same content in two places                    -> keep one: video vault > Library > raw intake > B-roll > Inbox.
  3. Sort 01 Inbox and 06 B-roll (files settled 10+ min), MOVED never copied:
       videos       -> 01_RAW_INTAKE   (the video job files them into 02_INDEXED_VAULT/<series>, again by moving)
       photos       -> Library/Photos/<YYYY-MM>
       screenshots  -> Library/Screenshots/<YYYY-MM>
       audio, docs, everything else -> Library/Audio | Library/Documents | Library/Other
Never touches 03_GOLDEN_SNAPSHOTS, 04_READY_TO_POST or the video job's _pipeline records.
Trash keeps files 30 days. A file Drive won't move or trash (owned by the other account) is left and counted.
"""
import datetime as dt
import json
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from video_intake import ARCHIVES, GOLD, RAW, READY, VAULT, WORK, Drive  # noqa: E402
from video_api import Hold  # noqa: E402

LIB = 'Library'
VIDEO = ('.mov', '.mp4', '.m4v', '.3gp')
PHOTO = ('.heic', '.heif', '.jpg', '.jpeg', '.webp', '.dng', '.tif', '.tiff')
AUDIO = ('.m4a', '.mp3', '.wav', '.aac', '.caf')
DOCS = ('.pdf', '.doc', '.docx', '.txt', '.csv', '.xls', '.xlsx', '.rtf', '.pages', '.numbers')
PROTECTED = (GOLD+'/', READY+'/', WORK+'/')
SORT_FROM = ARCHIVES  # '06 B-roll ...', '01 Inbox ...'
SETTLE_SECONDS = 600


def rank(path):
    for i, prefix in enumerate((VAULT+'/', LIB+'/', RAW+'/', ARCHIVES[0]+'/', ARCHIVES[1]+'/')):
        if path.startswith(prefix):
            return i
    return 9


def destination(path, mod):
    name = path.rsplit('/', 1)[-1]
    ext = '.'+name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    month = mod[:7]
    if ext in VIDEO:
        return RAW+'/'+name
    if ext in PHOTO:
        return f'{LIB}/Photos/{month}/{name}'
    if ext == '.png':  # iPhone screenshots save as PNG
        return f'{LIB}/Screenshots/{month}/{name}'
    if ext in AUDIO:
        return f'{LIB}/Audio/{month}/{name}'
    if ext in DOCS:
        return f'{LIB}/Documents/{name}'
    return f'{LIB}/Other/{name}'


def run(d, now):
    report = Counter()
    try:
        d.rc('dedupe', '--dedupe-mode', 'skip', d.root)
        report['same_folder_duplicates_checked'] += 1
    except Exception as exc:  # local test storage has no same-name duplicates to remove
        report['dedupe_skipped: '+type(exc).__name__] += 1
    items = json.loads(d.rc('lsjson', d.root, '-R', '--files-only', '--hash-type', 'md5'))
    files = {x['Path']: x for x in items}
    by_hash = defaultdict(list)
    for path, x in files.items():
        md5 = x.get('Hashes', {}).get('md5')
        if md5 and x.get('Size', 0) > 0 and not path.startswith(PROTECTED):
            by_hash[md5].append(path)
    gone = set()
    for md5, paths in by_hash.items():
        if len(paths) < 2:
            continue
        keep, *extra = sorted(paths, key=lambda p: (rank(p), p))
        for p in extra:
            try:
                d.rc('deletefile', d.remote(p))  # Drive backend: goes to trash
                gone.add(p)
                report['duplicates_trashed'] += 1
            except Hold:
                report['duplicates_left (no permission)'] += 1
    for path, x in sorted(files.items()):
        if path in gone or not path.startswith(tuple(a+'/' for a in SORT_FROM)) or path.count('/') != 1:
            continue
        mod = x.get('ModTime', '')
        try:
            age = now - dt.datetime.fromisoformat(mod.replace('Z', '+00:00')).timestamp()
        except ValueError:
            age = SETTLE_SECONDS
        if age < SETTLE_SECONDS:
            report['still_uploading'] += 1
            continue
        dest = destination(path, mod or dt.date.today().isoformat())
        if dest in files:
            report['name_taken_left'] += 1
            continue
        try:
            d.rc('moveto', d.remote(path), d.remote(dest))
            files[dest] = x
            report['moved_'+dest.split('/')[0 if dest.startswith(RAW) else 1].lower()] += 1
        except Hold:
            report['move_left (no permission)'] += 1
    return dict(report)


if __name__ == '__main__':
    import time
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(run(Drive(Path(folder)), time.time())))
