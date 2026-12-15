"""One approved clip folder for the production phone editor and Studio."""
import hashlib

# Bind the private configuration to the single approved read-only source.
PHONE_ROOT_SHA256 = '3696a12ea805cd26206c9397ab8cdb29631b480b3ecb0dd7c250e92264083db9'


def intake_remote(config):
    folder = config['folder']
    if hashlib.sha256(folder.encode()).hexdigest() != PHONE_ROOT_SHA256:
        raise ValueError('unapproved intake')
    return 'tf,root_folder_id=' + folder + ':'


def business_drive():
    """Bind the existing intake engine to business inputs and a separate receipt store."""
    import json
    import re
    from video_api import file_hash, need
    from video_intake import Drive, ROOT_ID, VAULT, WORK, READY, BROLL

    class IntakeDrive(Drive):
        def inventory(self):
            # The rclone credential has access to several folders. Only the
            # pinned business folder below is a media source. List receipt
            # metadata separately, with no legacy input or archive scans.
            self.root = 'tf,root_folder_id='+ROOT_ID+':'
            self.known = {}
            for directory in (WORK, READY):
                args = ['lsjson',self.remote(directory),'--files-only','--hash-type','md5',
                        '--drive-skip-shortcuts']
                if directory == WORK:
                    args.append('-R')
                for item in json.loads(self.rc(*args)):
                    key = directory+'/'+item['Path']
                    need(key not in self.known,'duplicate receipt path')
                    self.known[key] = item
            # A pending move belongs to the old source. Never recover one here.
            for key in list(self.known):
                if key.startswith(WORK+'/pending/'):
                    digest = key.split('/')[-1]
                    if WORK+'/indexed/'+digest not in self.known:
                        del self.known[key]
            config = self.read_json('capture-source.json')
            need(config,'missing TF Intake configuration')
            self.source = intake_remote(config)
            self.entries = json.loads(self.rc('lsjson',self.source,'--files-only',
                                              '--hash-type','md5','--drive-skip-shortcuts'))

        def bind_sources(self, timeline):
            # Preserve matching edit decisions without admitting vault footage.
            # A decision only applies when its original is present in TF Intake.
            self.inputs = {}
            items = {r['ID']:r for r in self.entries if r.get('ID')}
            eligible = {h for h,r in timeline.items() if r['kind']=='video' and
                        r['basis']=='com.apple.quicktime.creationdate' and
                        not self.phone_labels.get(h,{}).get('private')}
            for h in sorted(eligible):
                meta = items[self.phone_ids[h]]
                md5 = meta['Hashes']['md5']
                if WORK+'/indexed/'+md5+'.json' not in self.known:
                    continue
                decision = self.read_json('pending/'+md5+'.json')
                if not decision or decision.get('sha256')!=h or decision.get('md5')!=md5:
                    continue
                series = decision['routing']['series']
                if series==BROLL or decision['routing']['private'] or not re.fullmatch('[A-Za-z_]+',series):
                    continue
                folder = VAULT+'/'+series+'/'+h+'/'
                need(decision['media']==folder+'source.MOV','unexpected decision path')
                self.inputs[decision['media']] = h
                self.known[decision['media']] = meta
                for suffix in ('_index.json','_contact_sheet.jpg'):
                    self.known[folder+suffix] = self.stat(folder+suffix)
            print('[intake] TF Intake only:',sum(r['kind']=='video' for r in timeline.values()),
                  'unique videos',flush=True)

        def fetch(self,key,dest):
            if key.lower().endswith(('.mov','.mp4','.m4v')):
                need(key in self.inputs,'clip outside TF Intake')
                h = self.inputs[key]
                if not dest.exists():
                    self.rc('copyto',self.phone_files[h],str(dest),'--drive-skip-shortcuts')
                need(file_hash(dest)==h,'TF Intake source changed')
                return dest
            return super().fetch(key,dest)

    return IntakeDrive


if __name__=='__main__':
    import json
    import os
    from pathlib import Path
    import sys
    import tempfile
    import time
    from video_intake import sweep
    from video_rules import ScriptProviders
    os.umask(0o077)
    mode = sys.argv[1]
    if mode not in ('check','timeline','prepare','process'):
        raise SystemExit('unknown mode')
    with tempfile.TemporaryDirectory() as scratch:
        drive = business_drive()(Path(scratch))
        report = sweep(drive, 'timeline' if mode in ('check','prepare') else mode,
                       ScriptProviders(drive), time.time(),
                       budget=float(os.getenv('INTAKE_BUDGET_MIN','15'))*60)
        print(json.dumps(report))
        if os.getenv('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as out:
                print(json.dumps(report),file=out)
        sys.exit(int(any(k.startswith('held:') for k in report)))
