"""Read-only selected iCloud Photos album -> the existing TF Intake, no editor work.

The single writer's private Drive state is updated and read back *before*
trying a reserved Drive file ID. A lost reply or runner crash must not create
a second ID for the same original. Never log media names, credentials or URLs.
"""
import argparse
import configparser
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

ALBUM = 'icloudphotos:PrimarySync/TF Studio Queue/'
LEDGER_NAME = 'icloud-intake-state.json'
LEDGER_ID_SHA = '5415829fd56966aac0ca6351d17734e6db91596111b96b6432a96c290626384c'
MEDIA = {'.mov': 'video/quicktime', '.mp4': 'video/mp4', '.m4v': 'video/x-m4v',
         '.heic': 'image/heic', '.heif': 'image/heif', '.jpg': 'image/jpeg',
         '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp',
         '.dng': 'image/x-adobe-dng'}
FIELDS = 'id,name,parents,size,md5Checksum,sha256Checksum,trashed,mimeType'
DRIVE = 'https://www.googleapis.com/drive/v3/'
UPLOAD = 'https://www.googleapis.com/upload/drive/v3/'
CHUNK = 8 * 1024 * 1024
RETRY = {429, 500, 502, 503, 504}


class Pending(RuntimeError):
    pass


def ensure(value, message):
    if not value:
        raise Pending(message)


def fingerprint(path):
    sha, md5, count = hashlib.sha256(), hashlib.md5(), 0
    with path.open('rb') as f:
        while chunk := f.read(CHUNK):
            count += len(chunk)
            sha.update(chunk)
            md5.update(chunk)
    ensure(count > 0, 'empty source')
    return {'sha256': sha.hexdigest(), 'md5': md5.hexdigest(), 'size': count}


def valid_remote(row, entry, folder):
    if not row or row.get('trashed') or folder not in row.get('parents', []):
        return False
    return (int(row.get('size', -1)) == entry['size'] and
            row.get('md5Checksum') == entry['md5'] and
            row.get('sha256Checksum') == entry['sha256'])


def photo_key(row):
    # Never infer asset identity from a filename alone; if the remote does
    # not expose a stable ID, download again and deduplicate by original bytes.
    if not row.get('ID') or not row.get('ModTime'):
        return None
    return hashlib.sha256(json.dumps([row['ID'], row['Path'], row['ModTime'],
                                      row['Size']], separators=(',', ':')).encode()).hexdigest()


def safe_name(row, sha):
    p = Path(row['Path'])
    stem = re.sub(r'[^A-Za-z0-9_ .-]', '_', p.stem)[:80].rstrip('. ')
    # Preserve the camera/screen name prefix, so existing screen routing
    # remains correct. Originals are not transcoded; capture metadata survives.
    return (stem or 'capture') + '__' + sha[:24] + p.suffix.lower()


def sync(source, dest, work, limit=0, check=False):
    state = dest.load()
    ensure(state.get('version') == 1 and isinstance(state.get('records'), dict)
           and isinstance(state.get('sources'), dict), 'invalid persistent ledger')
    rows = [r for r in source.list() if Path(r['Path']).suffix.lower() in MEDIA]
    paths = [r['Path'] for r in rows]
    ensure(len(paths) == len(set(paths)), 'ambiguous source filenames')
    ensure(all(Path(p).name == p and p not in ('.', '..') and '\\' not in p for p in paths),
           'invalid album path')
    report = dict(selected=len(rows), uploaded=0, already_verified=0, pending=0, deferred=0)
    if check:
        return dict(report, read_only=True)
    existing = dest.list()
    for row in rows:
        if limit and report['uploaded'] + report['already_verified'] + report['pending'] >= limit:
            report['deferred'] += 1
            continue
        local = work / ('original' + Path(row['Path']).suffix.lower())
        local.unlink(missing_ok=True)
        try:
            key = photo_key(row)
            old = state['records'].get(state['sources'].get(key, '')) if key else None
            if old and old.get('status') == 'verified' and valid_remote(dest.get(old['id']), old, dest.folder):
                report['already_verified'] += 1
                continue
            source.fetch(row, local)
            data = fingerprint(local)
            ensure(data['size'] == int(row.get('Size', -1)), 'source length changed')
            sha = data['sha256']
            prior = state['records'].get(sha)
            if prior:
                ensure(all(prior.get(k) == v for k, v in data.items()), 'ledger digest conflict')
                # One reserved ID for this digest forever, even after an uncertain
                # final commit. A different existing alias is used only when no
                # ID was reserved, so an upload in flight cannot get a second ID.
                current = dest.get(prior['id'])
                if current:
                    ensure(valid_remote(current, data, dest.folder), 'reserved file differs')
                    duplicate = True
                else:
                    ensure(prior.get('status') == 'reserved', 'verified original missing')
                    duplicate = False
            else:
                ensure(not any(e.get('md5Checksum') == data['md5'] and
                               int(e.get('size', -1)) == data['size'] and not e.get('sha256Checksum')
                               for e in existing), 'possible duplicate lacks SHA-256')
                aliases = [e for e in existing if valid_remote(e, data, dest.folder)]
                if aliases:
                    prior = dict(data, id=aliases[0]['id'], status='verified', name=aliases[0]['name'])
                    duplicate = True
                else:
                    prior = dict(data, id=dest.reserve_id(), name=safe_name(row, sha), status='reserved')
                    duplicate = False
                state['records'][sha] = prior
                dest.save(state)  # durable reservation before any upload
            if not duplicate:
                dest.upload(prior, local, MEDIA[local.suffix])
            confirmed = dest.get(prior['id'])
            ensure(valid_remote(confirmed, data, dest.folder), 'delivery checksum or parent mismatch')
            prior['status'] = 'verified'
            if key:
                state['sources'][key] = sha
            dest.save(state)
            if duplicate:
                report['already_verified'] += 1
            else:
                report['uploaded'] += 1
                existing.append(confirmed)
        except (Pending, OSError, subprocess.SubprocessError, ValueError):
            # A subsequent run checks the persisted ID and resumes logical
            # delivery; do not invent completion or allocate a second ID.
            report['pending'] += 1
            break  # never continue with uncertain state/credentials
        finally:
            local.unlink(missing_ok=True)
    report['deferred'] = len(rows) - report['uploaded'] - report['already_verified'] - report['pending']
    return report


class Photos:
    def __init__(self, config):
        self.config = str(config)
        self.env = os.environ.copy()
        # Keep any source config password away from the existing Drive config.
        if 'TF_ICLOUD_CONFIG_PASS' in self.env:
            self.env['RCLONE_CONFIG_PASS'] = self.env.pop('TF_ICLOUD_CONFIG_PASS')
        self.env.pop('VIDEO_DRIVE_JSON', None)

    def rc(self, *args):
        try:
            return subprocess.run(['rclone', '--config', self.config, '--log-level', 'ERROR',
                                   '--retries', '2', '--timeout', '90s', *args],
                                  env=self.env, check=True, capture_output=True, timeout=900).stdout
        except (subprocess.SubprocessError, OSError):
            raise Pending('iCloud listing or transfer unavailable; check source authentication') from None

    def list(self):
        return json.loads(self.rc('lsjson', ALBUM, '--files-only', '--metadata',
                                  '--iclouddrive-service', 'photos'))

    def fetch(self, row, path):
        self.rc('copyto', ALBUM + row['Path'], str(path),
                '--iclouddrive-service', 'photos')


class Google:
    def __init__(self, drive, folder, ledger_id):
        self.drive, self.folder, self.ledger_id = drive, folder, ledger_id

    def token(self):
        c = configparser.ConfigParser(interpolation=None)
        c.read(self.drive.config)
        tok = json.loads(c['tf']['token'])
        return tok['access_token']

    def request(self, method, url, data=None, headers=None, refresh=True):
        parsed = urlparse(url)
        ensure(parsed.scheme == 'https' and parsed.hostname in
               ('www.googleapis.com', 'content.googleapis.com'), 'unsafe Google URL')
        h = {'Authorization': 'Bearer ' + self.token()}
        h.update(headers or {})
        try:
            with urlopen(Request(url, data=data, headers=h, method=method), timeout=120) as r:
                return r.status, r.headers, r.read()
        except HTTPError as e:
            if e.code == 401 and refresh:
                self.refresh()
                return self.request(method, url, data, headers, False)
            return e.code, e.headers, b''
        except (URLError, TimeoutError, OSError):
            return 503, {}, b''

    def refresh(self):
        # The existing Drive transport owns OAuth refresh; it updates its
        # private temporary config without logging credentials.
        self.drive.rc('lsjson', self.drive.root, '--dirs-only', '--max-depth', '1')

    @staticmethod
    def ok(answer):
        code, _, body = answer
        ensure(code in (200, 201), 'Google API request failed')
        return json.loads(body) if body else {}

    def get(self, file_id):
        result = self.request('GET', DRIVE + 'files/' + file_id + '?' +
                              urlencode({'fields': FIELDS, 'supportsAllDrives': 'true'}))
        return None if result[0] == 404 else self.ok(result)

    def list(self):
        out, token = [], None
        while True:
            query = {'q': "'" + self.folder + "' in parents and trashed = false",
                     'fields': 'nextPageToken,incompleteSearch,files(' + FIELDS + ')',
                     'pageSize': 1000, 'supportsAllDrives': 'true',
                     'includeItemsFromAllDrives': 'true'}
            if token:
                query['pageToken'] = token
            result = self.ok(self.request('GET', DRIVE + 'files?' + urlencode(query)))
            ensure(not result.get('incompleteSearch'), 'incomplete destination inventory')
            out.extend(result.get('files', []))
            token = result.get('nextPageToken')
            if not token:
                return out

    def load(self):
        result = self.request('GET', DRIVE + 'files/' + self.ledger_id +
                              '?alt=media&supportsAllDrives=true')
        return self.ok(result)

    def save(self, state):
        payload = json.dumps(state, sort_keys=True, separators=(',', ':')).encode()
        ensure(len(payload) < 32_000_000, 'ledger size limit')
        result = self.request('PATCH', UPLOAD + 'files/' + self.ledger_id +
                              '?uploadType=media&supportsAllDrives=true', payload,
                              {'Content-Type': 'application/json'})
        self.ok(result)
        ensure(self.load() == state, 'ledger write not verified')

    def reserve_id(self):
        r = self.ok(self.request('GET', DRIVE + 'files/generateIds?count=1&space=drive'))
        ensure(len(r.get('ids', [])) == 1, 'Drive did not reserve one ID')
        return r['ids'][0]

    def upload(self, record, path, mime):
        # Existing verified ID is authoritative after a lost reply.
        cur = self.get(record['id'])
        if cur:
            ensure(valid_remote(cur, record, self.folder), 'reserved ID already differs')
            return
        metadata = json.dumps({'id': record['id'], 'name': record['name'],
                               'parents': [self.folder], 'mimeType': mime}).encode()
        code, hdr, _ = self.request('POST', UPLOAD + 'files?' +
                                    urlencode({'uploadType': 'resumable', 'supportsAllDrives': 'true'}),
                                    metadata, {'Content-Type': 'application/json',
                                               'X-Upload-Content-Type': mime,
                                               'X-Upload-Content-Length': str(record['size'])})
        if code == 409:
            ensure(valid_remote(self.get(record['id']), record, self.folder), 'reserved conflict unverified')
            return
        ensure(code in (200, 201) and hdr.get('Location'), 'upload session unavailable')
        session = hdr['Location']
        pos, errors = 0, 0
        with path.open('rb') as f:
            while pos < record['size']:
                f.seek(pos)
                chunk = f.read(CHUNK)
                end = pos + len(chunk) - 1
                code, headers, _ = self.request('PUT', session, chunk,
                    {'Content-Type': mime, 'Content-Range': f"bytes {pos}-{end}/{record['size']}"})
                while code in RETRY:
                    errors += 1
                    ensure(errors <= 8, 'upload retry limit')
                    time.sleep(min(20, 2 ** errors))
                    code, headers, _ = self.request('PUT', session, b'',
                        {'Content-Range': f"bytes */{record['size']}"})
                if code in (200, 201):
                    return
                if code == 404 or code == 410:
                    # Session lost/expired: next run reuses the reserved file ID.
                    raise Pending('resumable session expired')
                ensure(code == 308, 'unexpected upload status')
                match = re.fullmatch(r'bytes=0-(\d+)', headers.get('Range', ''))
                next_pos = int(match[1]) + 1 if match else 0
                ensure(0 <= next_pos < record['size'] and next_pos <= end + 1,
                       'invalid server byte offset')
                if next_pos <= pos:
                    errors += 1
                    ensure(errors <= 8, 'upload made no progress')
                else:
                    errors = 0
                pos = next_pos
        raise Pending('upload completion not confirmed')


def main():
    from video_intake import Drive, WORK
    from video_source import intake_remote
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true', help='only read the approved album and private state')
    ap.add_argument('--limit', type=int, default=0)
    args = ap.parse_args()
    ensure(0 <= args.limit <= 10000, 'invalid limit')
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        # Initialize existing trusted Google credential and pin the same
        # destination as video_source rather than using a new Drive inbox.
        d = Drive(work)
        cfg = json.loads(d.rc('cat', d.remote(WORK + '/capture-source.json')))
        intake_remote(cfg)
        ledger = [x for x in json.loads(d.rc('lsjson', d.remote(WORK), '--files-only',
                                              '--drive-skip-shortcuts'))
                  if x['Path'] == LEDGER_NAME]
        ensure(len(ledger) == 1 and hashlib.sha256(ledger[0]['ID'].encode()).hexdigest()
               == LEDGER_ID_SHA, 'missing or ambiguous private bridge state')
        source = Photos(os.environ['TF_ICLOUD_CONFIG_PATH'])
        dest = Google(d, cfg['folder'], ledger[0]['ID'])
        report = sync(source, dest, work, args.limit, args.check)
        print(json.dumps(report), flush=True)
        if os.getenv('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as f:
                print('iCloud selected album â†’ TF Intake:', json.dumps(report), file=f)
        return int(bool(report['pending'] or report['deferred']) and not args.check)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception:
        # Never emit rclone stderr, provider responses, file paths or tracebacks
        # into the public repository's Actions logs.
        print('iCloud intake blocked: source authentication, destination configuration, or verification failed.')
        raise SystemExit(1)
