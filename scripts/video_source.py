"""TF Intake is the phone drop; the Thrifty Flippaz library is the base (Jay 2026-12-15, #289).

New clips arrive in the one approved TF Intake folder. Indexed originals already in the
library vault (02_INDEXED_VAULT/<series>/<sha256>/source.MOV) are eligible too. Editing
copies, exports, previews and anything outside these two places stay out.
"""
import hashlib

# Bind the private configuration to the single approved read-only source.
PHONE_ROOT_SHA256 = '3696a12ea805cd26206c9397ab8cdb29631b480b3ecb0dd7c250e92264083db9'
PHONE = 'TF Intake'  # key prefix for queued phone originals (read from the approved remote only)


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
            # The library base: indexed originals only, one per SHA-256 folder.
            self.library = {}
            self.library_audio = {}  # for transcripts only; never a source for a cut
            for item in json.loads(self.rc('lsjson',self.remote(VAULT),'-R','--files-only','--hash-type','md5',
                                           '--drive-skip-shortcuts')):
                key = VAULT+'/'+item['Path']
                if re.fullmatch(VAULT+r'/[A-Za-z_]+/[a-f0-9]{64}/(source\.MOV|_index\.json|_contact_sheet\.jpg)',key):
                    need(key not in self.library,'duplicate library entry')
                    self.library[key] = item
                elif re.fullmatch(VAULT+r'/[A-Za-z_]+/[a-f0-9]{64}/audio-\d\d\.m4a',key):
                    self.library_audio[key] = item
            config = self.read_json('capture-source.json')
            need(config,'missing TF Intake configuration')
            self.source = intake_remote(config)
            self.entries = json.loads(self.rc('lsjson',self.source,'--files-only',
                                              '--hash-type','md5','--drive-skip-shortcuts'))
            # #289: originals in TF Intake with no index yet (any camera name, e.g. IMG_1234.MOV)
            # are labelled and indexed in place. Exports and editing copies are never indexed.
            self.in_place = True
            self.phone_queue = {}
            for item in self.entries:
                name, md5 = item['Path'], item.get('Hashes',{}).get('md5','')
                if (name.lower().endswith(('.mov','.mp4','.m4v')) and re.fullmatch('[a-f0-9]{32}',md5)
                        and not name.lower().startswith(('studio-','copy_'))
                        and WORK+'/indexed/'+md5+'.json' not in self.known):
                    key = PHONE+'/'+name
                    self.known[key] = item
                    self.phone_queue[key] = item

        def library_entries(self):
            # Timeline scan input for library originals, named by their vault path.
            return [dict(item,Path=key,library=True) for key,item in sorted(self.library.items())
                    if key.endswith('/source.MOV')]

        def chapter_notes(self):
            from video_chapters import read_notes
            return read_notes(self.entries, lambda name: self.rc('cat',self.source+name,'--drive-skip-shortcuts'))

        def bind_sources(self, timeline):
            # Preserve matching edit decisions. A decision applies only when its original is
            # present in TF Intake or in the library vault folder named by its SHA-256.
            self.inputs = {}
            self.unclassified = {}
            self.revisions = {}
            # An explicitly private decision denies that digest everywhere, including
            # its TF Intake alias in camera-only and chapter reviews (Codex on #292).
            self.denied = set()
            items = {r['ID']:r for r in self.entries if r.get('ID')}
            vault = {k.split('/')[-2]:k for k in self.library if k.endswith('/source.MOV')}
            eligible = {h for h,r in timeline.items() if r['kind']=='video' and
                        r['basis']=='com.apple.quicktime.creationdate' and
                        h not in getattr(self, 'screen_digests', set()) and
                        not self.phone_labels.get(h,{}).get('private')}
            library = 0
            for h in sorted(eligible):
                if h in self.phone_ids:
                    meta = items[self.phone_ids[h]]
                elif h in vault:
                    meta = self.library[vault[h]]
                else:
                    continue
                md5 = meta['Hashes']['md5']
                if WORK+'/indexed/'+md5+'.json' not in self.known:
                    continue
                decision = self.read_json('pending/'+md5+'.json')
                if not decision or decision.get('sha256')!=h or decision.get('md5')!=md5:
                    continue
                # A generic old index may use a later reviewed decision. A hold
                # remains binding on every alias. Never fall back to a bare cut.
                if decision['routing'].get('private') and (decision.get('label') or {}).get('subject') != 'unknown':
                    self.denied.add(h)
                series = decision['routing']['series']
                if (series==BROLL and (decision.get('label') or {}).get('subject')=='unknown'
                        and not decision.get('sale_slug')):
                    # One digest, even when a phone upload is already vaulted. The
                    # recovery path may read existing decisions but never buy another.
                    if h in vault:
                        need(vault[h]==decision['media'] and
                             self.library[vault[h]]['Hashes']['md5']==md5,'ambiguous library alias')
                    self.unclassified[h]=(meta,decision)
                morning=(series==BROLL and
                         (decision.get('label') or {}).get('subject') in ('road','coffee') and
                         decision['label'].get('windows') and not decision.get('sale_slug'))
                if (series==BROLL and not morning) or decision['routing']['private'] or not re.fullmatch('[A-Za-z_]+',series):
                    continue
                folder = VAULT+'/'+series+'/'+h+'/'
                need(decision['media']==folder+'source.MOV','unexpected decision path')
                if h not in self.phone_ids:
                    need(vault[h]==decision['media'],'library path mismatch')
                    library += 1
                self.inputs[decision['media']] = h
                self.known[decision['media']] = meta
                for suffix in ('_index.json','_contact_sheet.jpg'):
                    self.known[folder+suffix] = self.library.get(folder+suffix) or self.stat(folder+suffix)
            print('[intake] TF Intake + library:',sum(r['kind']=='video' for r in timeline.values()),
                  'unique videos,',len(self.inputs),'eligible,',library,'from the library only',flush=True)

        def fetch(self,key,dest):
            if key.startswith(PHONE+'/'):
                need(key in self.phone_queue,'unqueued TF Intake file')
                if not dest.exists():
                    self.rc('copyto',self.source+key[len(PHONE)+1:],str(dest),'--drive-skip-shortcuts')
                need(file_hash(dest,'md5')==self.known[key]['Hashes']['md5'],'TF Intake source changed')
                return dest
            if key.lower().endswith(('.mov','.mp4','.m4v')):
                need(key in self.inputs,'clip outside TF Intake and the library')
                h = self.inputs[key]
                if not dest.exists():
                    # Prefer the TF Intake original; a library-only clip reads its vault original.
                    self.rc('copyto',self.phone_files.get(h) or self.remote(key),str(dest),'--drive-skip-shortcuts')
                need(file_hash(dest)==h,'source changed')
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
        if mode=='process':
            if report.get('private story draft'):
                report['editorial_status']='story draft for owner review'
            elif report.get('private draft'):
                report['editorial_status']='capture preview only - fails finished video standard'
            elif report.get('backlog') and not report.get('story verified'):
                report['editorial_status']='no new story - backlog lacks cleared story evidence'
            else:
                report['editorial_status']='no new story'
            from video_report import finish
            finish(drive, report, time.time())
        print(json.dumps(report))
        if os.getenv('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as out:
                print(json.dumps(report),file=out)
        sys.exit(int(any(k.startswith('held:') for k in report) or bool(report.get('private draft') and not report.get('private story draft'))))
