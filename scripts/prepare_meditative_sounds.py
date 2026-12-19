#!/usr/bin/env python3
"""Stage only the explicitly approved Meditative Sounds exports for Pages.
The Drive originals are read-only, pinned by ID, size and MD5. Cloudflare Pages
has a 25 MiB per-file ceiling. Remux small files; compress video only when needed.
The original AAC packets and performance duration must match the source.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'src/data/meditative-sounds.json'
LIMIT = 25 * 1024 * 1024
TARGET = 23_000_000


def run(*args):
    return subprocess.check_output(args, stderr=subprocess.DEVNULL)


def digest(path, algorithm='sha256'):
    h = hashlib.new(algorithm)
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def probe(path):
    return json.loads(run('ffprobe', '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(path)))


def audio_hash(path):
    return run('ffmpeg', '-v', 'error', '-i', str(path), '-map', '0:a:0',
               '-c:a', 'copy', '-f', 'hash', '-hash', 'sha256', '-').strip()


def convert(source, dest):
    original = probe(source)
    duration = float(original['format']['duration'])
    video = next(s for s in original['streams'] if s['codec_type'] == 'video')
    audio = next(s for s in original['streams'] if s['codec_type'] == 'audio')
    assert video['codec_name'] == 'h264' and audio['codec_name'] == 'aac'
    base = ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(source), '-map', '0:v:0']
    if source.stat().st_size <= LIMIT - 100_000:
        subprocess.run(base + ['-map', '0:a:0', '-c', 'copy', '-movflags', '+faststart', str(dest)], check=True)
    else:
        rate = max(100_000, int(TARGET * 8 / duration) - int(audio.get('bit_rate', '128000')) - 12000)
        args = ['-c:v', 'libx264', '-preset', 'fast', '-b:v', str(rate), '-pix_fmt', 'yuv420p', '-threads', '2']
        log = str(dest.with_suffix('.pass'))
        subprocess.run(base + args + ['-pass', '1', '-passlogfile', log, '-an', '-f', 'null', os.devnull], check=True)
        subprocess.run(base + ['-map', '0:a:0'] + args + ['-pass', '2', '-passlogfile', log,
            '-c:a', 'copy', '-movflags', '+faststart', str(dest)], check=True)
        for file in dest.parent.glob(dest.stem + '.pass*'):
            file.unlink()
    assert 0 < dest.stat().st_size <= LIMIT, 'Pages file-size limit'
    final = probe(dest)
    assert abs(float(final['format']['duration']) - duration) < 0.12, 'duration changed'
    assert audio_hash(source) == audio_hash(dest), 'audio packets changed'
    assert next(s for s in final['streams'] if s['codec_type'] == 'video')['width'] == video['width'], 'width changed'
    return dict(duration=duration, sha256=digest(dest), bytes=dest.stat().st_size,
                audio_sha256=audio_hash(dest).decode())


def drive_config(temp):
    raw = os.environ.get('VIDEO_DRIVE_JSON', '').strip()
    c = lambda key: os.environ.get(key, '').strip().strip('"').strip()
    cred = json.loads(raw) if raw else dict(client_id=c('G_ID'), client_secret=c('G_SECRET'), refresh_token=c('G_TOKEN'))
    if cred.get('provider') == 'rclone':
        cred.update(client_id='', client_secret='')
    assert cred.get('refresh_token'), 'Drive connection missing'
    config = temp / 'rclone.conf'
    token = json.dumps(dict(access_token='expired', refresh_token=cred['refresh_token'], token_type='Bearer', expiry='2000-01-01T00:00:00Z'))
    config.touch(mode=0o600)
    config.write_text('[g]\ntype = drive\nscope = drive.readonly\nclient_id = %s\nclient_secret = %s\ntoken = %s\n' %
                      (cred.get('client_id', ''), cred.get('client_secret', ''), token))
    return config


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--local', type=Path, help='directory of locally downloaded slug.mp4 sources')
    parser.add_argument('--cache', type=Path, default=ROOT / '.cache/meditative-sounds')
    parser.add_argument('--out', type=Path, default=ROOT / 'public/assets/tf/meditative-sounds')
    args = parser.parse_args()
    rows = json.loads(MANIFEST.read_text())
    assert len(rows) == len({r['slug'] for r in rows}) == len({r['driveId'] for r in rows})
    args.cache.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as scratch:
        temp = Path(scratch)
        config = None
        for row in rows:
            slug = row['slug']
            assert re.fullmatch('[a-z0-9-]+', slug) and re.fullmatch(r'[\w-]{20,}', row['driveId'])
            cached = args.cache / (slug + '.mp4')
            receipt = args.cache / (slug + '.json')
            existing = json.loads(receipt.read_text()) if receipt.exists() else {}
            if not (cached.exists() and existing.get('source_md5') == row['md5'] and
                    existing.get('sha256') == digest(cached) and cached.stat().st_size <= LIMIT):
                directory = temp / slug
                directory.mkdir()
                if args.local:
                    source = args.local / (slug + '.mp4')
                else:
                    config = config or drive_config(temp)
                    proc = subprocess.run(['rclone', '--config', str(config), 'backend', 'copyid',
                        'g:', row['driveId'], str(directory) + '/', '--retries', '2', '--timeout', '90s'],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    assert proc.returncode == 0, 'Approved export download failed: ' + slug
                    files = list(directory.iterdir())
                    assert len(files) == 1 and files[0].is_file(), 'unexpected download'
                    source = files[0]
                assert source.stat().st_size == row['bytes'] and digest(source, 'md5') == row['md5'], 'approved source changed'
                staged = directory / 'delivery.mp4'
                existing = convert(source, staged)
                existing['source_md5'] = row['md5']
                shutil.copyfile(staged, cached)
                receipt.write_text(json.dumps(existing))
            shutil.copyfile(cached, args.out / (slug + '.mp4'))
            print(f"{slug}: {existing['bytes']} bytes, {existing['duration']:.3f}s, verified audio", flush=True)


if __name__ == '__main__':
    main()
