"""One-time local setup. Run on the owner's computer with a browser, gh and rclone."""
import configparser
import json
import os
from pathlib import Path
import subprocess
import tempfile

REPO = 'organicjason/thrifty-flippaz-site'
ROOT = '1swhlbQDTxVyrIR1T5yRi1SF0ACphTkTp'
SECRET = 'VIDEO_DRIVE_JSON'
FOLDERS = ('01_RAW_INTAKE','02_INDEXED_VAULT','03_GOLDEN_SNAPSHOTS','04_READY_TO_POST')


def run(*args, data=None):
    # Never echo child output, which can include a token or a private file name.
    return subprocess.run(args,input=data,check=True,capture_output=True,text=True,timeout=360).stdout


def connect():
    if os.getenv('CI') or os.getenv('GITHUB_ACTIONS'):
        raise SystemExit('Run locally with a browser, outside CI.')
    existing=run('gh','secret','list','--repo',REPO)
    if any(line.split()[:1]==[SECRET] for line in existing.splitlines()):
        raise SystemExit('Drive secret already exists. Run the video workflow in check mode.')
    print('Use a Google account limited to the Thrifty Flippaz folders. The Google grant covers its entire Drive.')
    with tempfile.TemporaryDirectory() as tmp:
        config=Path(tmp)/'rclone.conf'
        config.touch(mode=0o600)
        rc=['rclone','--config',str(config)]
        run(*rc,'config','create','tf','drive','scope=drive','root_folder_id='+ROOT,'config_is_local=true')
        for directory in FOLDERS:
            run(*rc,'lsjson','tf:'+directory,'--max-depth','1')
        parser=configparser.ConfigParser(interpolation=None)
        parser.read(config)
        token=json.loads(parser['tf']['token'])['refresh_token']
        if not token:
            raise SystemExit('No offline grant. No secret saved.')
        print('All four folders opened. Saving directly to '+REPO+' Actions.')
        run('gh','secret','set',SECRET,'--repo',REPO,
            data=json.dumps(dict(provider='rclone',refresh_token=token)))
    print('Secret saved. Starting a read-only folder check on GitHub.')
    run('gh','workflow','run','video-pipeline.yml','--repo',REPO,'--ref','production/cloudflare','-f','mode=check')
    print('Verify folders_readable=4 in the intake job at https://github.com/'+REPO+'/actions/workflows/video-pipeline.yml')


if __name__=='__main__':
    try:
        connect()
    except (OSError,ValueError,KeyError,subprocess.SubprocessError,configparser.Error):
        raise SystemExit('Setup stopped. Check gh authentication, rclone, Google consent and Actions access. No credentials printed.') from None
