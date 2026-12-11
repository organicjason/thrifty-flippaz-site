"""Run the existing photo finder only for eligible slugs, in its normal queue order."""
import argparse
import os
import subprocess
import sys
from pathlib import Path

from find import queue


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    parser.add_argument('--count', type=int, default=8)
    parser.add_argument('--slug')
    args = parser.parse_args()
    excluded = set(os.environ.get('GUIDE_PHOTO_EXCLUDE', '').split(','))
    eligible = [row[0] for row in queue(args.out, sys.maxsize, args.slug) if row[0] not in excluded]
    for slug in eligible[:args.count]:
        subprocess.run([sys.executable, str(Path(__file__).with_name('find.py')),
                        '--out', args.out, '--count', '1', '--slug', slug], check=True)


if __name__ == '__main__':
    main()
