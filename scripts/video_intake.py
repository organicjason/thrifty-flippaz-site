"""Drive entry point. Use a local rclone backend for the same offline integration path."""
from collections import Counter, defaultdict
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from compile_scene_graph import BROLL, LIMIT, classify, compile_graph, select_profile, profile_for
from render_video import deliver
from video_timeline import blocks, memberships, refresh, video_time, screen_name
from video_labels import VERSION, reviewed_labels, classify_shot, unknown, apply_label, privacy_hold, recheck_state
from video_api import BIBLE, Hold, file_hash, fingerprint, need

RAW, VAULT, GOLD, READY = '01_RAW_INTAKE','02_INDEXED_VAULT','03_GOLDEN_SNAPSHOTS','04_READY_TO_POST'
WORK = VAULT+'/_pipeline'
ARCHIVES = ('06 B-roll (thrift clips for reels)', '01 Inbox (drop new item photos here)')
NESTED = re.compile(re.escape(VAULT+'/'+BROLL+'/') +
                    r'[^/]+/[^/]+/[^/]+\.(?:mov|mp4)$', re.I)

ROOT_ID = '1swhlbQDTxVyrIR1T5yRi1SF0ACphTkTp'
CLIP_LIMIT_SECONDS = 180
LONG_CLIP = 'deferred: long clip retained'


class LongClip(Hold):
    def __init__(self, seconds):
        super().__init__('clip outside 180 second limit')
        self.seconds = seconds



def cmd(*args):
    return subprocess.run(args, capture_output=True, check=True, timeout=360).stdout


class Drive:
    def __init__(self, temp, local=None):
        self.temp = temp
        self.config = temp/'rclone.conf'
        self.config.touch(mode=0o600, exist_ok=False)
        if local:
            self.root = str(local.resolve())+'/'
        else:
            cred = json.loads(os.environ.pop('VIDEO_DRIVE_JSON'))
            # Rclone's built-in OAuth client is supported only for a token
            # obtained with that same client. Keep existing custom clients.
            if set(cred)=={'refresh_token','provider'} and cred['provider']=='rclone':
                cred.update(client_id='',client_secret='')
                fields=('refresh_token',)
            else:
                fields=('client_id','client_secret','refresh_token')
            need(all(isinstance(cred[k],str) and re.fullmatch(r'[\w./~-]+',cred[k])
                     for k in fields), 'invalid Drive OAuth configuration')
            # rclone ignores a refresh token unless an (expired) access token sits beside it.
            token = json.dumps(dict(access_token='expired',refresh_token=cred['refresh_token'],token_type='Bearer',expiry='2000-01-01T00:00:00Z'))
            self.config.write_text('[tf]\ntype = drive\nscope = drive\nroot_folder_id = '+ROOT_ID+
                                  '\nclient_id = '+cred['client_id']+'\nclient_secret = '+cred['client_secret']+
                                  '\ntoken = '+token+'\n')
            self.root = 'tf:'
        self.known = {}

    def remote(self, path):
        need(all(p and p not in ('.','..') and re.fullmatch(r'[a-zA-Z0-9_ .()-]+',p)
                 for p in path.split('/')), 'unsafe Drive path')
        return self.root+path

    def rc(self, *args):
        try:
            return cmd('rclone','--config',str(self.config),'--retries','3','--retries-sleep','3s',
                       '--low-level-retries','2','--timeout','90s','--log-level','ERROR',*args)
        except subprocess.CalledProcessError as exc:
            # Name the cause without echoing rclone's text (it can hold file names or tokens).
            err = (exc.stderr or b'').decode('utf8','replace')
            for code in ('invalid_client','invalid_grant','unauthorized_client','access_denied','insufficient',
                         'accessNotConfigured','SERVICE_DISABLED','notFound','rateLimitExceeded','userRateLimitExceeded',
                         'directory not found','object not found','couldn\'t fetch token','401','403','404'):
                if code.lower() in err.lower():
                    print('Drive error code:', code, flush=True)
                    raise Hold('drive '+code) from None
            # Unrecognised: show the shape of the message with quoted text, paths and long values blanked.
            line = re.sub(r'"[^"]*"|\'[^\']*\'|\S*/\S*|[A-Za-z0-9_\-]{20,}', '…', err.strip().splitlines()[-1] if err.strip() else '')
            print('Drive error code: unrecognised (exit '+str(exc.returncode)+'): '+line[:300], flush=True)
            raise

    def inventory(self):
        self.known = {}
        roots = json.loads(self.rc('lsjson',self.root,'--dirs-only','--max-depth','1'))
        names = Counter(item['Path'] for item in roots)
        for directory in [RAW, VAULT, GOLD, READY, *ARCHIVES]:
            if directory in ARCHIVES and not names[directory]:
                continue
            need(names[directory]==1,'missing or ambiguous Drive folder')
            args = ['lsjson',self.remote(directory),'--files-only','--hash-type','md5']
            if directory==VAULT or directory in ARCHIVES:
                args.append('-R')
            for item in json.loads(self.rc(*args)):
                key = directory+'/'+item['Path']
                if directory in ARCHIVES:
                    if not key.lower().endswith(('.mov','.mp4')):
                        continue
                    if key in self.known:
                        # Drive allows two files with exactly the same visible path.
                        digest = item.get('Hashes',{}).get('md5')
                        need(digest and digest==self.known[key].get('Hashes',{}).get('md5')
                             and item['Size']==self.known[key]['Size'],'ambiguous archive video')
                        continue
                if directory==RAW and key in self.known:
                    md5 = item.get('Hashes',{}).get('md5')
                    need(md5 and md5==self.known[key].get('Hashes',{}).get('md5')
                         and item['Size']==self.known[key]['Size'],'ambiguous raw video')
                    continue
                need(key not in self.known, 'duplicate Drive path')
                self.known[key] = item

    def warm(self):
        """Fetch small immutable records in one listing, checking each against inventory on use."""
        if self.root not in ('tf:', 'tf,root_folder_id='+ROOT_ID+':'):
            return
        cache = self.temp/'records'
        paths = []
        for key, item in self.known.items():
            if (key.startswith(VAULT+'/') and item['Size'] < 4_000_000 and
                    (self.root=='tf:' or not key.startswith(WORK+'/visual/stills-v2/')) and
                    (key.endswith('/_index.json') or re.fullmatch(re.escape(WORK)+
                     r'/(?:(?:pending|indexed|archive-delivered|visual/stills-v2)/[a-f0-9]{32}|transcripts/[a-f0-9]{64})\.json',key))):
                self.remote(key)
                paths.append(key[len(VAULT)+1:])
        if paths:
            manifest = self.temp/'records.txt'
            manifest.write_text(''.join(k+'\n' for k in sorted(paths)))
            self.rc('copy',self.remote(VAULT),str(cache),'--files-from-raw',str(manifest),
                    '--drive-skip-shortcuts','--fast-list','--transfers','8','--retries','1')

    def record(self, path):
        self.remote(path)
        need(path.startswith(VAULT+'/') and self.known[path]['Size']<4_000_000,'bad receipt')
        cached = self.temp/'records'/path[len(VAULT)+1:]
        if cached.is_file():
            need(file_hash(cached,'md5')==self.known[path]['Hashes']['md5'],'changed receipt')
            return json.loads(cached.read_bytes())
        return json.loads(self.rc('cat',self.remote(path)))

    def stat(self, key):
        return json.loads(self.rc('lsjson',self.remote(key),'--stat','--hash-type','md5'))

    def fetch(self, key, dest):
        item = self.known[key]
        if not dest.exists():
            self.rc('copyto',self.remote(key),str(dest))
        need(file_hash(dest,'md5')==item['Hashes']['md5'],'download changed')
        return dest

    def put(self, key, path):
        if key not in self.known:
            self.rc('copyto',str(path),self.remote(key),'--immutable','--checksum')
        current = self.stat(key)
        need(current['Hashes']['md5']==file_hash(path,'md5'),'Drive checksum mismatch')
        self.known[key] = current

    def put_json(self, key, data):
        path = self.temp/'receipt.json'
        path.write_text(json.dumps(data,sort_keys=True,allow_nan=False,ensure_ascii=False))
        self.put(WORK+'/'+key,path)

    def read_json(self, key):
        path = WORK+'/'+key
        if path not in self.known:
            return None
        return self.record(path)

    def move(self, src, dest, md5):
        if dest not in self.known:
            original = self.stat(src)
            need(original.get('ID')==self.known[src].get('ID') and original['Hashes']['md5']==md5,'source changed')
            self.rc('moveto',self.remote(src),self.remote(dest),'--immutable')
            self.known.pop(src,None)
        result = self.stat(dest)
        need(result['Hashes']['md5']==md5,'move checksum mismatch')
        self.known[dest] = result


def extract(path, out, *, picture_only=False):
    info = json.loads(cmd('ffprobe','-v','error','-show_entries',
                          'format=duration:format_tags=creation_time,com.apple.quicktime.creationdate:stream=codec_type','-of','json',str(path)))
    n = float(info['format']['duration'])
    need(0<n and math.isfinite(n),'invalid clip duration')
    need(any(x['codec_type']=='video' for x in info['streams']),'missing picture')
    if n>CLIP_LIMIT_SECONDS:
        raise LongClip(n)
    capture, _ = video_time(info['format'].get('tags', {}))
    def ff(*args):
        cmd('ffmpeg','-nostdin','-v','error','-xerror','-y','-i',str(path),*args)
    sheet = out/'_contact_sheet.jpg'
    rows = math.ceil(math.ceil(n)/4)
    for w,q in [(216,6),(144,13),(96,21),(64,27)]:
        h = w*16//9
        vf = (f'setpts=PTS-STARTPTS,fps=1:round=up,scale={w}:{h}:force_original_aspect_ratio=decrease,'
              f'pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,tile=4x{rows}')
        ff('-map','0:v:0','-vf',vf,'-frames:v','1','-q:v',str(q),'-map_metadata','-1',str(sheet))
        if sheet.exists() and 0<sheet.stat().st_size<=300000:
            break
    need(sheet.exists() and 0<sheet.stat().st_size<=300000,'contact sheet limit')
    parts = []
    if not picture_only and any(x['codec_type']=='audio' for x in info['streams']):
        for i in range(math.ceil(n/30)):
            audio = out/f'audio-{i:02d}.m4a'
            ff('-ss',str(i*30),'-t','30','-map','0:a:0','-vn','-map_metadata','-1',
               '-ac','1','-ar','16000','-c:a','aac','-b:a','40k',str(audio))
            need(0<audio.stat().st_size<=250000,'audio limit')
            parts.append(audio.name)
    return dict(sha256=file_hash(path),seconds=n,frames=math.floor(n*30),parts=parts,
                sheet_sha256=file_hash(sheet),captured=capture)


def restricted(d, digest, name, correction=None):
    """Check all aliases before choosing a cache key, opening a sheet or calling a model."""
    if (screen_name(Path(name).name) or digest in getattr(d,'screen_digests',()) or
            digest in getattr(d,'denied',())):
        return True
    for label in (getattr(d,'phone_labels',{}).get(digest), correction):
        if label is not None and (label.get('private',True) or label.get('issue') or
                label.get('subject') in ('screen','conflict') or label.get('candidate_unit') or
                label.get('decision','Candidate')!='Candidate' or label.get('kind') in ('screenshot','photo')):
            return True
    row=getattr(d,'live_timeline',{}).get(digest)
    return bool(row and (row.get('kind')!='video' or row.get('basis')!='com.apple.quicktime.creationdate'))


def editorial_notes(d):
    """Source-bound intent is not consent, verified speech, a transaction or a cut list."""
    notes={}
    d.boundaries=[]
    for path in sorted(d.known):
        if not re.fullmatch(re.escape(WORK)+r'/editorial-notes-[0-9]{8}-[0-9]{2}\.json',path):
            continue
        record=d.read_json(path[len(WORK)+1:])
        need(record['version']==1 and record['editor']=='Jay','invalid editorial notes')
        if 'boundaries' in record:
            change=record['boundaries']
            need(isinstance(change,dict) and set(change)<= {'stop_after','exclude','group','activity'} and
                 all(isinstance(change.get(k,[]),list) for k in ('stop_after','exclude')) and
                 all(isinstance(change.get(k,{}),dict) for k in ('group','activity')),
                 'invalid boundary note')
            d.boundaries.append(change)
            for h in change.get('exclude',[]):
                need(re.fullmatch('[a-f0-9]{64}',h),'invalid exclusion')
                notes[h]='exclude_test'
        for h,row in record.get('notes',{}).items():
            purpose=row['purpose']
            need(re.fullmatch('[a-f0-9]{64}',h) and purpose in
                 ('hunt_broll','exclude_test','morning_open'),'invalid editorial intent')
            if notes.setdefault(h,purpose)!=purpose:
                notes[h]='exclude_test'
    return notes


# One aggregate commitment to the complete unclassified camera cohort in
# #306's production inventory. No source names, IDs or individual hashes here.
FIRST_CAMERA_SET='617c59769231d5dd710e8f041a68caf8d369c6b27ab448b099e25cc65e99170b'
FIRST_BATCH='labels/first-296.json'


def first_camera_batch(d,ai):
    """A single serialized production push may consume Jay's 12-source, $0.24 authorization."""
    from openai_budget import upper_charge
    from video_rules import LABEL_MAX_INPUT, LABEL_MAX_OUTPUT
    if (os.getenv('TF_FIRST_CAMERA_296')!='1' or not getattr(ai,'story_mode',False)
            or os.getenv('GITHUB_REF')!='refs/heads/production/cloudflare'
            or os.getenv('GITHUB_EVENT_NAME')!='push' or os.getenv('GITHUB_RUN_ATTEMPT')!='1'
            or not os.getenv('OPENAI_API_KEY','').strip() or WORK+'/'+FIRST_BATCH in d.known):
        return set()
    pending=[]
    for h,(meta,x) in d.unclassified.items():
        if (x.get('label')!=unknown() or x.get('sale_slug') or x.get('owner_audio') or
                d.intents.get(h)=='exclude_test' or restricted(d,h,meta['Path'],ai.labels.get(h))
                or any(k.startswith(WORK+'/labels/') and k.endswith('/'+h+'.json') for k in d.known)
                or any(WORK+'/'+folder+'/'+h+'.json' in d.known for folder in ('delivered','story-drafts'))):
            continue
        pending.append(h)
    if len(pending)!=12 or fingerprint(sorted(pending))!=FIRST_CAMERA_SET:
        raise Hold('first camera inventory changed')
    limit=upper_charge('gpt-4o-mini',LABEL_MAX_INPUT,LABEL_MAX_OUTPUT)*len(pending)
    need(limit<=240000,'first camera authorization exceeded')
    # Fail closed after an interruption. Even a second push cannot reopen the batch.
    d.put_json(FIRST_BATCH,dict(cohort=FIRST_CAMERA_SET,count=len(pending),
               max_microdollars=limit,run_id=os.environ['GITHUB_RUN_ID']))
    return set(pending)


def first_camera_label(d,ai,h,x,sheet_key,prior):
    from video_rules import ai_label,label_hold,LABEL_MAX_INPUT,LABEL_MAX_OUTPUT
    from openai_budget import upper_charge
    attempt='labels/attempt-first/'+h+'.json'
    target='labels/v2/'+h+'.json'
    need(h in d.first_camera and x['label']==unknown() and
         all(WORK+'/'+k not in d.known for k in (attempt,target,'labels/v3/'+h+'.json')),
         'first camera decision exists')
    d.first_camera.remove(h)
    sheet=d.fetch(sheet_key,d.temp/(h+'.jpg'))
    need(file_hash(sheet)==x['sheet_sha256'],'first camera image changed')
    record=dict(version=2,source=h,parent=fingerprint(x),sheet=x['sheet_sha256'],
                run_id=os.environ['GITHUB_RUN_ID'],cohort=FIRST_CAMERA_SET)
    def reserve(model,inputs,outputs,purpose):
        need((model,inputs,outputs,purpose)==('gpt-4o-mini',LABEL_MAX_INPUT,LABEL_MAX_OUTPUT,'label')
             and upper_charge(model,inputs,outputs)<=20000 and WORK+'/'+attempt not in d.known,
             'invalid first camera reservation')
        reservation = ai.spend(model,inputs,outputs,purpose)
        d.put_json(attempt,record)
        return reservation
    try:
        label=ai_label(dict(duration=x['seconds'],candidate=(prior or {}).get('subject'),said=words(d,h)),sheet,budget=reserve)
    except Hold as exc:
        if not str(exc).startswith('label service unavailable:'):
            raise
        label=label_hold('service unavailable')
    # A conflict remains a hold in every downstream reader.
    if prior and not label.get('private',True) and prior.get('subject')!=label.get('subject'):
        label=label_hold('conflicting labels')
    d.put_json(target,dict(record,label=label))
    return label


PRIVACY_BATCH='labels/privacy-recheck-296.json'
PRIVACY_MAX_SOURCES=21   # Jay approved about 21 clips, about $0.42


def current_decision(d,h,x):
    """The latest recorded decision for an original: v3 correction, else v2, else its index."""
    for key in ('labels/v3/'+h+'.json','labels/v2/'+h+'.json'):
        row=d.read_json(key)
        if row is not None:
            return row.get('label')
    return x.get('label')


def privacy_recheck_batch(d,ai):
    """Jay 2026-12-15 approved one re-check of camera clips held only for privacy (about $0.42).
    One serialized production push, first attempt only. The marker closes the batch for good."""
    from openai_budget import upper_charge
    from video_rules import LABEL_MAX_INPUT, LABEL_MAX_OUTPUT
    # The auto-merge starts this job by workflow_dispatch (its merge push cannot trigger runs), so the
    # workflow sets the flag only when the commit being run is the tagged #309 merge, push or dispatch.
    if (os.getenv('TF_PRIVACY_RECHECK_296')!='1' or not getattr(ai,'story_mode',False)
            or os.getenv('GITHUB_REF')!='refs/heads/production/cloudflare'
            or os.getenv('GITHUB_EVENT_NAME') not in ('push','workflow_dispatch')
            or os.getenv('GITHUB_RUN_ATTEMPT')!='1'
            or not os.getenv('OPENAI_API_KEY','').strip() or WORK+'/'+PRIVACY_BATCH in d.known):
        return set()
    pending=[]
    for h,(meta,x) in sorted(d.unclassified.items()):
        if (x.get('sale_slug') or x.get('owner_audio') or d.intents.get(h)=='exclude_test'
                or restricted(d,h,meta['Path'],ai.labels.get(h))
                or any(WORK+'/labels/'+sub+'/'+h+'.json' in d.known for sub in ('v4','attempt-v4'))
                or any(WORK+'/'+folder+'/'+h+'.json' in d.known for folder in ('delivered','story-drafts'))):
            continue
        if privacy_hold(current_decision(d,h,x)):
            pending.append(h)
    if not pending:
        return set()
    if len(pending)>PRIVACY_MAX_SOURCES:
        raise Hold('privacy re-check larger than approved')
    limit=upper_charge('gpt-4o-mini',LABEL_MAX_INPUT,LABEL_MAX_OUTPUT)*len(pending)
    need(limit<=420000,'privacy re-check authorization exceeded')
    d.put_json(PRIVACY_BATCH,dict(cohort=fingerprint(pending),count=len(pending),max_microdollars=limit,
               run_id=os.environ['GITHUB_RUN_ID'],commit=os.environ.get('GITHUB_SHA')))
    return set(pending)


def privacy_recheck(d,ai,h,x,sheet_key,held):
    """Return the re-checked label, the original hold, or a waiting status string."""
    from video_rules import ai_label,label_hold,LABEL_MAX_INPUT,LABEL_MAX_OUTPUT
    from openai_budget import upper_charge
    token='labels/v4/'+h+'.json'
    attempt='labels/attempt-v4/'+h+'.json'
    done=d.read_json(token)
    if done is not None:
        need(recheck_state(h,done,held,x['sheet_sha256'])!='invalid','privacy re-check receipt changed')
        return done['label']
    if WORK+'/'+attempt in d.known or d.read_json(attempt) is not None:
        return 'waiting: interrupted privacy re-check'
    if h not in getattr(d,'privacy_recheck',set()):
        return held
    d.privacy_recheck.remove(h)
    sheet=d.fetch(sheet_key,d.temp/(h+'.jpg'))
    need(file_hash(sheet)==x['sheet_sha256'],'privacy re-check image changed')
    record=dict(version=4,source=h,parent=fingerprint(held),sheet=x['sheet_sha256'],
                run_id=os.environ['GITHUB_RUN_ID'],cohort='privacy-recheck-296')
    def reserve(model,inputs,outputs,purpose):
        need((model,inputs,outputs,purpose)==('gpt-4o-mini',LABEL_MAX_INPUT,LABEL_MAX_OUTPUT,'label')
             and upper_charge(model,inputs,outputs)<=20000 and WORK+'/'+attempt not in d.known,
             'invalid privacy re-check reservation')
        reservation = ai.spend(model,inputs,outputs,purpose)
        d.put_json(attempt,record)
        d.known[WORK+'/'+attempt]={}
        return reservation
    try:
        label=ai_label(dict(duration=x['seconds'],said=words(d,h)),sheet,budget=reserve)
    except Hold as exc:
        if not str(exc).startswith('label service unavailable:'):
            raise
        label=label_hold('service unavailable')
    d.put_json(token,dict(record,label=label))
    return label


def relabel(d, ai, h, meta, x):
    """Bind a versioned label to an existing index. Never replace an earlier decision."""
    purpose=getattr(d,'intents',{}).get(h)
    if purpose=='exclude_test':
        d.denied.add(h)
        return 'excluded: test footage'
    phone=getattr(d,'phone_labels',{}).get(h)
    correction=ai.labels.get(h)
    if phone and correction and (phone['subject']!=correction['subject'] or
            (phone.get('windows') and correction.get('windows') and phone['windows']!=correction['windows'])):
        d.denied.add(h)
        return 'conflicting labels'
    correction=correction or phone
    if restricted(d,h,meta['Path'],correction) or (x.get('label',{}).get('hold_reason')
                                                   and not privacy_hold(x['label'])):
        d.denied.add(h)
        return 'private source'
    live_id=d.phone_ids.get(h) or d.library.get(x['media'],{}).get('ID')
    need(x['sha256']==h and x['md5']==meta['Hashes']['md5'] and live_id and live_id==meta['ID'],
         'relabel identity changed')
    base=VAULT+'/'+BROLL+'/'+h+'/'
    need(x['media']==base+'source.MOV' and x['sheet']==base+'_contact_sheet.jpg',
         'unexpected original index path')
    first=h in getattr(d,'first_camera',set())
    if (not first and not correction and x['label']==unknown() and
            not any(WORK+'/labels/'+sub+'/'+h+'.json' in d.known for sub in ('v2','v3','attempt-v3'))):
        return 'waiting: unclassified original'
    marker=d.read_json('indexed/'+x['md5']+'.json')
    need(marker and marker.get('sha256')==h, 'original receipt changed')
    sheet_key=base+'_contact_sheet.jpg'
    index_key=base+'_index.json'
    need(index_key in d.library and sheet_key in d.library,'missing original index')
    d.known[index_key]=d.library[index_key]
    d.known[sheet_key]=d.library[sheet_key]
    try:
        need(d.record(index_key)==x, 'changed original index')
    finally:
        d.known.pop(index_key,None)
    token='labels/v2/'+h+'.json'
    rev=d.read_json(token)
    if rev is not None:
        need(rev.get('version')==2 and rev['source']==h and rev['parent']==fingerprint(x) and
             rev['sheet']==x['sheet_sha256'],'relabel receipt changed')
    # #303's correction is complete. Consume the receipt without calling a model.
    latest=d.read_json('labels/v3/'+h+'.json')
    if latest:
        need(rev and latest.get('version')==3 and latest['source']==h and
             latest['sheet']==x['sheet_sha256'] and latest['parent']==fingerprint(rev)
             and rev['label']==unknown() and x['label']==unknown(),'invalid correction chain')
        label=latest['label']
    elif d.read_json('labels/attempt-v3/'+h+'.json') is not None:
        d.denied.add(h)
        return 'waiting: interrupted correction'
    elif rev:
        label=rev['label']
    elif WORK+'/labels/attempt-first/'+h+'.json' in d.known:
        d.denied.add(h)
        return 'waiting: interrupted first decision'
    elif first:
        label=first_camera_label(d,ai,h,x,sheet_key,correction)
    elif privacy_hold(x['label']):
        label=x['label']
    elif x['label']!=unknown():
        d.denied.add(h)
        return 'private source'
    elif correction:
        label=classify_shot(correction,True)
        if not label.get('private',True) and not label.get('windows'):
            # A candidate is a request for review. Local quality estimates do
            # not establish content, consent, speaker identity or a purchase.
            from video_rules import seconds_scores
            sheet=d.fetch(sheet_key,d.temp/(h+'.jpg'))
            need(file_hash(sheet)==x['sheet_sha256'],'candidate sheet changed')
            intervals=[]
            for i,score in enumerate(seconds_scores(sheet,x['seconds'])):
                if score['good']:
                    if not intervals or intervals[-1][1]!=i:
                        intervals.append([i,i])
                    intervals[-1][1]=min(i+1,x['seconds'])
            d.review_timings[h]=dict(scope='review_only',sheet=x['sheet_sha256'],
                                     intervals=[r for r in intervals if r[1]-r[0]>=1.25])
            return 'waiting: activity timing review'
    else:
        return 'waiting: unclassified original'
    if privacy_hold(label):
        label=privacy_recheck(d,ai,h,x,sheet_key,label)
        if isinstance(label,str):
            d.denied.add(h)
            return label
    if correction and not label.get('private',True) and label.get('subject')!=correction.get('subject'):
        d.denied.add(h)
        return 'conflicting labels'
    if label.get('private',True) or label.get('subject')=='unknown':
        d.denied.add(h)
        d.known.pop(index_key,None)
        reason=label.get('hold_reason')
        if reason=='privacy' and label.get('privacy_status') in ('screen','private','uncertain'):
            return 'excluded: '+label['privacy_status']
        if reason in ('conflicting labels','service unavailable'):
            return 'excluded: '+reason
        if reason in {'privacy','low confidence','invalid response','unrecognized subject','invalid description',
                      'no evidence windows','invalid timing','unsupported or overlapping windows',
                      'unexpected windows','refusal or incomplete'}:
            return 'excluded: '+reason
        return 'private or uncertain'
    d.known[index_key]=d.library[index_key]
    d.inputs[x['media']]=h
    d.known[x['media']]=meta
    if purpose=='hunt_broll':
        from video_story import trimmed_broll
        label=trimmed_broll(d,x,label)
        if label.get('private',True):
            d.denied.add(h)
            d.known.pop(index_key,None)
            return 'waiting: no usable B-roll'
    d.revisions[h]=dict(label,editorial_purpose=purpose)
    if purpose=='hunt_broll':
        return 'trimmed B-roll'
    return 'first camera label' if first else 'reused label'


def ingest(d, key, ai, active, preserve=False):
    item = d.known[key]
    md5 = item['Hashes']['md5']
    need(re.fullmatch('[a-f0-9]{32}',md5),'no source digest')
    cache = 'clips/'+md5+'/'
    dest = d.temp/md5
    dest.mkdir(exist_ok=True)
    # A known duration limit is a per-source deferral, not an operational error.
    # Pin it to the verified original bytes and current policy. Never index it,
    # clear it for editing, move it, delete it, or buy another model decision.
    hold_key = cache+f'duration-hold-{CLIP_LIMIT_SECONDS}-v1.json'
    prior = d.read_json(hold_key)
    if prior is not None:
        need(isinstance(prior,dict) and prior.get('version')==1 and
             prior.get('md5')==md5 and prior.get('limit_seconds')==CLIP_LIMIT_SECONDS and
             re.fullmatch('[a-f0-9]{64}',str(prior.get('sha256',''))) and
             type(prior.get('seconds')) in (int,float) and math.isfinite(prior['seconds']) and
             prior['seconds']>CLIP_LIMIT_SECONDS,'invalid duration deferral receipt')
        return LONG_CLIP
    meta = d.read_json(cache+'media.json')
    if not meta:
        raw = d.fetch(key,dest/'source.mov')
        try:
            meta = extract(raw,dest)
        except LongClip as exc:
            d.put_json(hold_key,dict(version=1,md5=md5,sha256=file_hash(raw),
                                     limit_seconds=CLIP_LIMIT_SECONDS,seconds=exc.seconds))
            raw.unlink()
            return LONG_CLIP
        for name in ['_contact_sheet.jpg']+meta['parts']:
            d.put(WORK+'/'+cache+name,dest/name)
        d.put_json(cache+'media.json',meta)
        raw.unlink()
    if not active:
        return 'prepared'
    owner = not preserve and Path(key).name.startswith('JASON_')
    # A model-generated description is never a sales identifier.
    ref = re.match(r'^(?:JASON_)?SALE_([a-z0-9-]+)__',Path(key).name)
    sale_slug = ref[1] if ref and not preserve else None
    scripted = getattr(ai, 'scripted', False)
    correction = getattr(ai,'labels',{}).get(meta['sha256'])
    screen = restricted(d,meta['sha256'],key,correction)
    if screen:
        correction = None
        d.denied = set(getattr(d,'denied',())) | {meta['sha256']}
    if getattr(d,'in_place',False) and getattr(d, 'live_timeline', None):
        need(d.phone_ids.get(meta['sha256']) in d.live_timeline[meta['sha256']]['ids'],
             'phone input identity changed')
    route_key = cache+fingerprint([owner,sale_slug,VERSION,correction,screen] if scripted else [owner,sale_slug])+'.json'
    index = d.read_json(route_key)
    sheet = d.fetch(WORK+'/'+cache+'_contact_sheet.jpg',dest/'_contact_sheet.jpg')
    need(file_hash(sheet)==meta['sheet_sha256'],'contact sheet changed')
    if not index:
        segments = []
        for i,name in enumerate(meta['parts'] if owner else []):
            audio = d.fetch(WORK+'/'+cache+name,dest/name)
            for segment in ai.transcribe(audio,min(30,meta['seconds']-30*i)):
                a,b = [round((i*30+segment[k])*1000) for k in ('start','end')]
                need(0<=a<b<=meta['seconds']*1000+100 and isinstance(segment['text'],str),'invalid timing')
                if segment['text'].strip():
                    segments.append(dict(start_ms=a,end_ms=b,text=segment['text']))
        source = {'duration':meta['seconds'],'transcript':segments if owner else []}
        if sale_slug and getattr(ai,'scripted',False):
            source['sale_slug'] = sale_slug  # the script editor routes a verified sale by its file name
        if scripted and getattr(ai,'story_mode',False) and not screen and not owner:
            # New footage is heard before it is named, so the words can help name it.
            try:
                if d.read_json('transcripts/'+meta['sha256']+'.json') is None:
                    d.put_json('transcripts/'+meta['sha256']+'.json',heard(ai,meta['sha256'],meta['seconds'],meta['parts'],
                               lambda name: d.fetch(WORK+'/'+cache+name,dest/name)))
                source['said'] = words(d,meta['sha256'])
            except Exception:
                pass  # the transcript pass tries again; intake goes on
        if scripted and (correction or screen):
            source['reviewed_label'] = (classify_shot(correction, True) if correction else
                classify_shot(dict(subject='screen',use='private',description='Screen capture for review',private=True), True))
        route = classify(ai, source, sheet)
        base = VAULT+'/'+route['series']+'/'+meta['sha256']
        index = dict(**meta,sale_slug=sale_slug,routing=route,owner_audio=owner,segments=segments if owner else [],
                     media=base+'/source.MOV',sheet=base+'/_contact_sheet.jpg',md5=md5)
        if scripted:
            index.update(label=ai.last_label, label_version=VERSION)
        d.put_json(route_key,index)
    base = index['media'].rsplit('/',1)[0]
    need(base==VAULT+'/'+index['routing']['series']+'/'+meta['sha256'],'invalid destination')
    if base+'/_index.json' in d.known:
        need(d.stat(index['media'])['Hashes']['md5']==md5,'existing media conflict')
        return 'duplicate_kept'
    for name in ['_contact_sheet.jpg']+meta['parts']:
        d.put(base+'/'+name,d.fetch(WORK+'/'+cache+name,dest/name))
    # Commit the resumable intent before moving a source. No deletion API.
    if (preserve and getattr(ai,'story_mode',False) and not screen and not correction and
            os.getenv('OPENAI_API_KEY') and index['label']['subject']=='unknown'):
        # An uncertain model result is a privacy hold, not a pre-restoration backlog entry.
        d.put_json('labels/v2/'+meta['sha256']+'.json',dict(version=2,source=meta['sha256'],
                   parent=fingerprint(index),sheet=index['sheet_sha256'],label=index['label']))
    d.put_json('pending/'+md5+'.json',index)
    if preserve and getattr(d,'in_place',False):
        # #289: index the phone original where it is. The vault folder keeps only the index,
        # contact sheet and audio parts; the business vault has no room for a second copy.
        path = d.temp/'_index.json'
        path.write_text(json.dumps(index,sort_keys=True,allow_nan=False))
        d.put(base+'/_index.json',path)
        # Selection binds it on the next run through bind_sources, which checks live membership.
        d.known.pop(base+'/_index.json',None)
        return 'indexed'
    if preserve:
        # The inbox and legacy vault are read-only inputs. Keep the user's files.
        original = d.fetch(key,dest/'source.mov')
        need(file_hash(original)==index['sha256'],'source digest mismatch')
        d.put(index['media'],original)
        return finish_move(d,index)
    return finish_move(d,index,key)


def finish_move(d,index,src=None):
    need(re.fullmatch('[a-f0-9]{64}',index['sha256']) and index['routing']['series'] in [*BIBLE['series'],BROLL]
         and index['media']==VAULT+'/'+index['routing']['series']+'/'+index['sha256']+'/source.MOV','bad intent')
    if index['media'] not in d.known and src is None:
        return 'pending'
    d.move(src,index['media'],index['md5'])
    key = index['media'].rsplit('/',1)[0]+'/_index.json'
    path = d.temp/'_index.json'
    path.write_text(json.dumps(index,sort_keys=True,allow_nan=False))
    d.put(key,path)
    return 'indexed'


def music_bed(d, style, batch):
    """Jay-approved tracks rotate in a fixed order per style (03_GOLDEN_SNAPSHOTS/<style>__NN_name.m4a).
    Without any, the style's original cleared bed is used. Same footage always gets the same track."""
    tracks = sorted(k[len(GOLD)+1:-4] for k in d.known
                    if k.startswith(GOLD+'/'+style['name']+'__') and k.endswith('.m4a') and k.count('/')==1)
    if tracks:
        return tracks[int(fingerprint(sorted(x['sha256'] for x in batch)),16) % len(tracks)]
    if GOLD+'/'+style['default_music_bed']+'.m4a' in d.known:
        return style['default_music_bed']
    return 'none'  # no approved music: silent video, Jay adds music in Instagram (2026-12-13)


LONG_AUDIO_SECONDS = 1800
TRANSCRIPTS_PER_RUN = 25  # the first runs work through the older library without starving the rest of intake


def heard(ai, h, seconds, parts, part):
    """One transcript from the saved 30 second pieces. A drive error is raised, never saved as silence."""
    from video_story import context_segment
    said = []
    for i,name in enumerate(parts):
        need(name==f'audio-{i:02d}.m4a','bad audio part')
        audio = part(name)
        try:
            cues = ai.transcribe(audio,min(30,seconds-30*i))
        except (Hold,subprocess.CalledProcessError):
            return dict(version=1,sha256=h,status='unreadable',segments=[])
        for seg in cues:
            a = max(0,round((30*i+seg['start'])*1000))
            b = min(round(seconds*1000),round((30*i+seg['end'])*1000))
            if a<b and seg['text'].strip():
                said.append(context_segment(seg['text'],a,b))
    return dict(version=1,sha256=h,status='speech' if said else 'no_speech' if parts else 'no_audio',segments=said)


def words(d, h):
    """Saved words for one original, as plain text for the picture label."""
    return ' '.join(s['text'] for s in (d.read_json('transcripts/'+h+'.json') or {}).get('segments',[]))


def long_transcript(d, ai, found, skip):
    """A clip over the length limit is never indexed or cut, but what is said in it is still worth having. One a run."""
    originals = {r.get('Hashes',{}).get('md5'):k for k,r in d.known.items() if k in getattr(d,'phone_queue',{})}
    for key in sorted(k for k in d.known if re.fullmatch(WORK+r'/clips/[a-f0-9]{32}/duration-hold-\d+-v1\.json',k)):
        try:
            hold = d.read_json(key[len(WORK)+1:])
            h, md5 = hold['sha256'], hold['md5']
            if h in skip or screen_name(Path(originals.get(md5,'')).name):
                continue
            row = d.read_json('transcripts/'+h+'.json')
            if row is None and md5 in originals and hold['seconds']<=LONG_AUDIO_SECONDS:
                raw = d.fetch(originals[md5],d.temp/(md5+'-long.mov'))
                need(file_hash(raw)==h,'source digest mismatch')
                streams = json.loads(cmd('ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=index','-of','json',str(raw)))['streams']
                def part(name):
                    i = int(name[6:-4])
                    out = d.temp/(h+name)
                    cmd('ffmpeg','-nostdin','-v','error','-y','-ss',str(i*30),'-t','30','-i',str(raw),'-map','0:a:0','-vn',
                        '-map_metadata','-1','-ac','1','-ar','16000','-c:a','aac','-b:a','40k',str(out))
                    return out
                row = heard(ai,h,hold['seconds'],[f'audio-{i:02d}.m4a' for i in range(math.ceil(hold['seconds']/30))] if streams else [],part)
                raw.unlink(missing_ok=True)
                d.put_json('transcripts/'+h+'.json',row)
                found[h] = dict(status=row['status'],segments=row['segments'])
                return
            if row: found[h] = dict(status=row['status'],segments=row['segments'])
        except Exception:
            continue


def transcripts(d, ai, timeline, stop, limit=TRANSCRIPTS_PER_RUN):
    """What is said in every indexed clip, once per original, on the runner for free (Jay, 2026-12-25).
    The words travel with the clip whatever its label says. The speaker is not assumed, and captions
    still need their own approval. Screen recordings and excluded tests are left out."""
    files = {**getattr(d,'library',{}), **getattr(d,'library_audio',{}), **d.known}
    skip = set(getattr(d,'screen_digests',())) | {h for h,k in getattr(d,'intents',{}).items() if k=='exclude_test'}
    paths = {p.split('/')[2]:p for p in files if re.fullmatch(VAULT+r'/[A-Za-z_]+/[a-f0-9]{64}/_index.json',p)}
    found = d.transcripts = {}
    waiting = fresh = 0
    borrowed = []
    def use(path):
        # Reading an older original must not make it eligible for a cut.
        if path not in d.known:
            d.known[path] = files[path]
            borrowed.append(path)
        return path
    def listen(h):
        x = d.record(use(paths[h]))
        need(x.get('sha256')==h,'index mismatch')
        if (x.get('label') or {}).get('subject')=='screen':
            return None
        def part(name):
            cached = WORK+'/clips/'+x['md5']+'/'+name
            return d.fetch(cached if cached in d.known else use(paths[h].rsplit('/',1)[0]+'/'+name),d.temp/(h+name))
        return heard(ai,h,x['seconds'],x['parts'],part)
    for h in sorted(paths, key=lambda h:(-((timeline or {}).get(h,{}).get('captured') or 0), h)):
        if h in skip:
            continue
        key = 'transcripts/'+h+'.json'
        try:
            row = d.read_json(key)
            if row is None:
                if fresh>=limit or stop():
                    waiting += 1
                    continue
                fresh += 1
                row = listen(h)
                if row is None:
                    continue
                d.put_json(key,row)
            need(row.get('version')==1 and row.get('sha256')==h,'invalid transcript')
            found[h] = dict(status=row['status'],segments=row['segments'])
        except Exception:
            waiting += 1  # a lost connection or missing tool is not silence, and never stops intake
        finally:
            while borrowed:
                d.known.pop(borrowed.pop(),None)
    if not waiting and not stop():
        long_transcript(d,ai,found,skip)
    print('[intake] transcripts',sum(r['status']=='speech' for r in found.values()),'with speech,',
          len(found),'done,',waiting,'waiting',file=sys.stderr,flush=True)
    return 'transcripts'


def speech_cues(d, x, ai):
    """VAD timestamps only. Do not treat every nearby speaker as the owner."""
    if (getattr(ai,'story_mode',False) or x.get('owner_audio') or not x['parts'] or (d.root!='tf:' and not getattr(ai,'local_cues',False)) or
            x['label'].get('subject') not in {'rack','fresh_rack','inspection','haul','carry','storage','packing'}):
        return []
    cache='moments/voice-v1/'+x['sha256']+'.json'
    cues=d.read_json(cache)
    if cues is None:
        cues=[]
        for i,name in enumerate(x['parts']):
            need(name==f'audio-{i:02d}.m4a','bad audio part')
            audio=d.fetch(x['media'].rsplit('/',1)[0]+'/'+name,d.temp/(x['sha256']+name))
            for seg in ai.transcribe(audio,min(30,x['seconds']-30*i)):
                a=max(0,round((30*i+seg['start'])*1000))
                b=min(int(x['seconds']*1000),round((30*i+seg['end'])*1000))
                if a<b and seg['text'].strip():
                    cues.append(dict(start_ms=a,end_ms=b))
        d.put_json(cache,cues)
    return cues


def groups(rows, activity=None):
    # Private evidence participates in temporal ordering, never in this eligible list.
    activity = activity or {}
    fallback = memberships(blocks({x['sha256']:x for x in rows}))
    current = {}
    ordered = []
    for row in rows:
        h = row['sha256']
        group, stamp = activity.get(h, (fallback.get(h), row.get('captured')))
        ordered.append((stamp or 0, h, group, row))
    for stamp, h, group, row in sorted(ordered, key=lambda x:x[:2]):
        series = row['routing']['series']
        session = row.get('label', {}).get('session')
        subject = session if series == 'The_Hunt' else row['routing']['item_slug']
        # Unknown times cannot attach to a nearby story. Keep explicit editorial sessions.
        boundary = group if group is not None else ('undated', session or h)
        k = boundary, series, subject, row.get('sale_slug'), session
        batch = current.setdefault(k, [])
        if len(batch) >= LIMIT:
            yield batch
            current[k] = batch = []
        batch.append(row)
    yield from current.values()


def review_cut(d, ai, batch, indexed, checkpoint):
    """A silent review inside the vault. Never issues a delivered or publishable receipt."""
    need(not getattr(ai,'story_mode',False),'legacy preview disabled in production')
    route = BIBLE['series']['The_Hunt']
    name = select_profile(route)
    style = profile_for(name)
    key = fingerprint(['camera-review-v2',batch,route,style])
    output = WORK+'/previews/'+key+'.mp4'
    receipt = d.read_json('review/'+key+'.json')
    if receipt and output in d.known:
        need(receipt['graph'].get('review_only') and
             d.known[output]['Hashes']['md5']==receipt['md5'], 'review changed')
        return 'review verified'
    sources, sheets, media = {}, [], []
    for h, stamp, subject in batch:
        checkpoint()
        folder = d.temp/('review-'+h)
        folder.mkdir(exist_ok=True)
        src = folder/'source.MOV'
        if h in indexed:
            x = indexed[h]
            d.fetch(x['media'],src)
            sheet = d.fetch(x['sheet'],folder/'_contact_sheet.jpg')
        else:
            d.rc('copyto',d.phone_files[h],str(src),'--drive-skip-shortcuts')
            x = extract(src,folder,picture_only=True)
            sheet = folder/'_contact_sheet.jpg'
        need(file_hash(src)==h and x['captured']==stamp and
             file_hash(sheet)==x['sheet_sha256'],'review input changed')
        sources[h]=src
        sheets.append(sheet)
        media.append(dict(id=h,frames=x['frames'],speech=[],ranges=[(0,x['frames'])],
                          routing=dict(roles=['hunt_opening','hunt_moment'],clean=True,clear=[])))
    checkpoint()
    try:
        slots, plan = ai.review_plan(media,sheets,route['seconds'][1]*30,
                                   round(style['cut_rhythm_sec']['max']*30))
    except Hold as exc:
        if str(exc) in ('hunt needs footage','hunt needs clean opening'):
            return 'waiting: review footage'
        raise
    scenes = [dict(scene_number=i,beat_role=s['role'],frames=s['frames'],
                   source_frame=c['start_frame'],sha256=c['source'],focal_point_quadrant='center',
                   effect_preset='raw_clean' if i==1 else 'detail_hold',
                   overlay_text=None,callout_pin=None)
              for i,(s,c) in enumerate(zip(slots,plan['cuts']),1)]
    graph = dict(series='The_Hunt',timeline_fps=30,review_only=True,capture_order=batch,style_profile=name,
                 style_digest=fingerprint(style),total_duration_sec=sum(s['frames'] for s in scenes)/30,
                 scenes=scenes,audio_track=dict(music_bed='none',voice_clips=[]),qa_verification={})
    checkpoint()
    deliver(d,graph,ai,key,review_sources=sources)
    return 'private draft'


def sweep(d, mode, ai, now, budget=None):
    """Stop starting work at the budget and resume from immutable receipts (#272)."""
    started = time.monotonic()
    deadline = started + budget if budget is not None else None
    d.inventory()
    events = Counter()
    def beat(stage):
        # Public log: stage, elapsed time and counts only. Never names, IDs or provider text.
        counts = Counter()
        for k, v in events.items():
            counts['held' if k.startswith('held:') else k] += v
        print(f'[intake] {stage} t={int(time.monotonic()-started)}s {json.dumps(counts, sort_keys=True)}',
              file=sys.stderr, flush=True)
    def out_of_time():
        return deadline is not None and time.monotonic() >= deadline
    def checkpoint():
        if out_of_time():
            raise Deferred()
    class Deferred(Exception):
        pass
    def attempt(fn):
        try:
            events[fn()] += 1
        except Deferred:
            events['deferred: time budget'] += 1
        except Hold as exc:
            if str(exc).startswith('deferred:'):
                events[str(exc)] += 1    # e.g. the daily paid-AI cap: waits, never a failure
            else:
                events['held: '+str(exc)] += 1
        except Exception as exc:
            # Provider errors and filenames can contain private text.
            events['held: '+(str(exc) if isinstance(exc,Hold) else type(exc).__name__)] += 1
    if mode=='check':
        return {'folders_readable':4}
    active = mode=='process'
    scripted = getattr(ai,'scripted',False)
    timeline = {}
    activity = {}
    if scripted and (active or mode == 'timeline'):
        d.intents=editorial_notes(d) if active else {}
        d.story_context=active and getattr(ai,'story_mode',False)
        timeline = refresh(d, WORK)
        if timeline:
            summary = blocks(timeline)
            print('[intake] capture timeline', len(timeline), 'unique,',
                  sum(map(len, summary['days'].values())), 'groups,',
                  len(summary['undated']), 'undated', file=sys.stderr, flush=True)
        if mode == 'timeline':
            need(timeline, 'missing intake timeline')
            return dict(timeline=len(timeline))
    hints = {}
    if scripted and active and timeline and hasattr(d, 'chapter_notes'):
        # #289: Jay's one-tap chapter notes are private hints, recomputed every run.
        from video_chapters import assign, counts
        def chapters():
            nonlocal hints
            hints = assign(timeline, d.chapter_notes(), now)
            if hints:
                key = 'chapters/'+fingerprint(hints)+'.json'
                if WORK+'/'+key not in d.known:
                    d.put_json(key, hints)
            print('[intake] chapters', json.dumps(counts(hints)), file=sys.stderr, flush=True)
            return 'chapters'
        attempt(chapters)
    if active and scripted:
        d.hints=hints
        ai.labels = reviewed_labels(d, WORK)
        for h,note in hints.items():
            if note.get('chapter')=='MORNING':
                d.intents.setdefault(h,'morning_open')
        d.denied=set(getattr(d,'denied',())) | {h for h,k in d.intents.items() if k=='exclude_test'}
        if not out_of_time():
            beat('prefetch')
            d.warm()
    if active:
        for path in sorted(d.known):
            if path.startswith(WORK+'/pending/') and path.endswith('.json'):
                h = Path(path).stem
                if WORK+'/indexed/'+h+'.json' in d.known:
                    continue
                def recover():
                    x = d.read_json('pending/'+h+'.json')
                    outcome = finish_move(d,x)
                    if outcome=='indexed':
                        d.put_json('indexed/'+h+'.json',{'sha256':x['sha256']})
                    return outcome
                attempt(recover)
    seen = set()
    # Explicit raw uploads take priority over unlabelled archive duplicates.
    for key in sorted(d.known, key=lambda k:(not k.startswith(RAW+'/'), not bool(NESTED.fullmatch(k)), k)):
        archive = bool(NESTED.fullmatch(key)) or key.startswith(tuple(a+'/' for a in ARCHIVES))
        if (archive or key.startswith(RAW+'/')) and key.lower().endswith(('.mov','.mp4')):
            def process():
                item = d.known[key]
                digest = item['Hashes']['md5']
                need(re.fullmatch('[0-9a-f]{32}',digest),'no source digest')
                if digest in seen:
                    return 'duplicate_kept'
                seen.add(digest)
                if not archive and WORK+'/indexed/'+digest+'.json' in d.known:
                    return 'duplicate_kept'
                if archive:
                    if WORK+'/indexed/'+digest+'.json' in d.known:
                        return 'archive_indexed'
                    if WORK+'/archive-delivered/'+digest+'.json' in d.known:
                        record = d.read_json('archive-delivered/'+digest+'.json')
                        need(record['md5']==digest and record['output'].startswith(READY+'/')
                             and d.known.get(record['output'],{}).get('Hashes',{}).get('md5')==record['output_md5'],
                             'archive delivery changed')
                        return 'archive_delivered'
                age = now-dt.datetime.fromisoformat(item['ModTime'].replace('Z','+00:00')).timestamp()
                if age<120:
                    return 'settling'
                outcome = ingest(d,key,ai,active,preserve=archive)
                if outcome=='indexed':
                    h = item['Hashes']['md5']
                    d.put_json('indexed/'+h+'.json',{'sha256':d.read_json('pending/'+h+'.json')['sha256']})
                return outcome
            if out_of_time():
                events['deferred: time budget'] += 1
                continue
            attempt(process)
            beat('ingest')
    # #289: TF Intake originals without an index are labelled and indexed in place.
    # Until one is indexed (settling, deferred, failed), its digest stays out of both review
    # selectors for this sweep (Codex on #297). Drive IDs map to digests through the timeline.
    id_digest = {i: h for h, row in timeline.items() for i in row.get('ids', [])}
    held_back = d.held_back = set()
    for key in sorted(getattr(d,'phone_queue',{})):
        if not active:
            break
        h_queued = id_digest.get(d.known[key].get('ID'))
        if h_queued:
            held_back.add(h_queued)
        def index_phone():
            item = d.known[key]
            digest = item['Hashes']['md5']
            if WORK+'/indexed/'+digest+'.json' in d.known:
                held_back.discard(h_queued)  # a verified index receipt releases every alias
                return 'duplicate_kept'
            if digest in seen:
                return 'duplicate_kept'      # same bytes as an alias that is not indexed yet: stays held
            seen.add(digest)
            age = now-dt.datetime.fromisoformat(item['ModTime'].replace('Z','+00:00')).timestamp()
            if age<120:
                return 'settling'
            if (os.getenv('TF_RECEIPTS_ONLY')=='1' or os.getenv('TF_FIRST_CAMERA_296')=='1'
                    or os.getenv('TF_PRIVACY_RECHECK_296')=='1'):
                return 'deferred: fresh footage awaits scheduled intake'
            outcome = ingest(d,key,ai,active,preserve=True)
            if outcome==LONG_CLIP:
                return outcome  # leave its SHA in held_back, not eligible or indexed
            decision = d.read_json('pending/'+digest+'.json')
            if decision and decision['routing'].get('private') and \
                    decision.get('label',{}).get('subject') != 'unknown':
                # An explicit restriction found in this sweep applies before either review
                # selector runs, not only from the next scan (Codex on #297).
                d.denied = set(getattr(d,'denied',())) | {decision['sha256']}
            if outcome=='indexed':
                d.put_json('indexed/'+digest+'.json',{'sha256':decision['sha256']})
            if outcome=='indexed':
                if getattr(ai,'story_mode',False):
                    # Never put fresh camera footage into an unlabelled fallback while awaiting binding.
                    held_back.add(decision['sha256'])
                else:
                    held_back.discard(h_queued)
            return outcome
        if out_of_time():
            events['deferred: time budget'] += 1
            continue
        attempt(index_phone)
        beat('index')
    if not active:
        return dict(events)
    if events['deferred: time budget'] or out_of_time():
        # Never cut a shoot from part of its clips; the next run continues from the receipts.
        if not events['deferred: time budget']:
            events['deferred: time budget'] += 1
        beat('stopped at time budget')
        return dict(events)
    if scripted:
        d.review_timings={}
        if getattr(d,'unclassified',{}):
            events['backlog'] = len(d.unclassified)
            d.first_camera=first_camera_batch(d,ai)
            d.privacy_recheck=privacy_recheck_batch(d,ai)
        for h,(meta,prior) in sorted(getattr(d,'unclassified',{}).items()):
            if out_of_time():
                events['deferred: time budget'] += 1
                return dict(events)
            attempt(lambda: relabel(d,ai,h,meta,prior))
            beat('label review')
        # A deferred decision must not fall back to the old unclassified camera path.
        held_back.update(set(getattr(d,'unclassified',{}))-set(getattr(d,'revisions',{})))
        if any(k.startswith('held:') for k in events):
            return dict(events)
        beat('labels')
    if scripted and getattr(ai,'story_mode',False):
        attempt(lambda: transcripts(d,ai,timeline,out_of_time))
        beat('transcripts')
    beat('collect')
    rows, observations, indexed = [], {}, {}
    for path in sorted(d.known):
        if not re.fullmatch(VAULT+r'/[A-Za-z_]+/[a-f0-9]{64}/_index.json',path):
            continue
        def collect():
            x = d.record(path)
            route = x['routing']['series']
            need(path==VAULT+'/'+route+'/'+x['sha256']+'/_index.json' and
                 x['media']==path.replace('_index.json','source.MOV') and x['sheet']==path.replace('_index.json','_contact_sheet.jpg'),
                 'index mismatch')
            need(d.read_json('pending/'+x['md5']+'.json')==x,'changed index')
            if scripted:
                from compile_scene_graph import verified_sale
                label = (x.get('label') or unknown()) if x.get('label_version')==VERSION else unknown()
                label = getattr(d,'revisions',{}).get(x['sha256'],label)
                if x['sha256'] in ai.labels and x['sha256'] not in getattr(d,'revisions',{}):
                    label = classify_shot(ai.labels[x['sha256']],True)
                if restricted(d,x['sha256'],x['media'],ai.labels.get(x['sha256'])):
                    return 'private source'
                # Read the phone clock rather than upload time or the server clock.
                stamp=timeline.get(x['sha256'],{}).get('captured')
                intent=d.intents.get(x['sha256'])
                if stamp and getattr(ai,'story_mode',False):
                    x=dict(x,captured=stamp)
                    if not intent and label.get('subject') in ('road','coffee'):
                        from video_timeline import PT
                        if dt.datetime.fromtimestamp(stamp,PT).hour<12:
                            intent='morning_open'
                if intent=='morning_open' and not label.get('private',True):
                    label=dict(label,editorial_purpose='morning_open')
                sale = x.get('sale_slug')
                x = apply_label(x,label,sale if sale and verified_sale(sale) else None)
                label = x['label']
                if getattr(ai,'story_mode',False) and not label.get('private',True):
                    from video_story import story_ranges
                    purpose=intent
                    if purpose=='hunt_broll':
                        x['routing']=dict(x['routing'],series='The_Hunt' if story_ranges(x) else BROLL)
                    elif purpose=='morning_open':
                        x['routing']=dict(x['routing'],series='Morning_Grind' if story_ranges(x) else BROLL,
                                          item_slug='morning_open')
                    elif story_ranges(x):
                        # A bounded close-up can support the Studio evidence beat only.
                        x['routing']=dict(x['routing'],series='The_Hunt',private=False)
                indexed[x['sha256']] = x
                duration=label.get('duration',x['seconds'])
                observations[x['sha256']] = dict(label, kind='video', duration=duration, captured=x.get('captured'),
                    speech_cues=[],
                    ids=[d.known[x['media']].get('ID')], segments=x['segments'] if x['owner_audio'] else [])
                route = x['routing']['series']
            if route==BROLL:
                return 'b_roll'
            if WORK+'/delivered/'+x['sha256']+'.json' in d.known:
                return 'completed'
            if WORK+'/story-drafts/'+x['sha256']+'.json' in d.known:
                proof=d.read_json('story-drafts/'+x['sha256']+'.json')
                prior=d.read_json('review/'+proof['graph']+'.json')
                output=WORK+'/previews/'+proof['graph']+'.mp4'
                need(prior and prior['graph'].get('story') and
                     any(s['sha256']==x['sha256'] for s in prior['graph']['scenes']) and
                     d.known.get(output,{}).get('Hashes',{}).get('md5')==prior['md5'],'story changed')
                return 'story verified'
            if scripted:
                observations[x['sha256']]['speech_cues'] = speech_cues(d,x,ai)
            rows.append(x)
            return 'candidate'
        if out_of_time():
            events['deferred: time budget'] += 1
            beat('deferred collection')
            return dict(events)
        attempt(collect)
    beat('collected')
    if scripted and timeline and not getattr(ai,'story_mode',False) and not any(k.startswith('held:') for k in events):
        from video_timeline import review_groups, preceding_context
        from video_chapters import review_batches
        from compile_scene_graph import LIMIT as REVIEW_LIMIT
        fetchable = set(indexed) | set(getattr(d, 'phone_files', {}))
        # Restrictions by digest across all aliases: explicit private decisions (including ones
        # made earlier in this sweep) and any TF Intake alias named as a screen recording.
        denied = (frozenset(getattr(d, 'denied', ())) | frozenset(getattr(d, 'screen_digests', ()))
                  | frozenset(held_back))
        own = list(review_batches(timeline, hints, indexed, ai.labels, d.phone_labels, d.known, WORK,
                                  fetchable, REVIEW_LIMIT, denied))
        skip = denied | frozenset(h for batch in own for h, _, _ in batch)
        reviews = list(review_groups(
            timeline, indexed, ai.labels, d.phone_labels, d.known, WORK, skip))
        for batch in own + reviews:
            if out_of_time():
                events['deferred: time budget'] += 1
                return dict(events)
            context = preceding_context(timeline, d.phone_labels, ai.labels, batch[0][0])
            if context:
                def remember():
                    record = dict(context=context,shoot=batch,transaction_verified=False)
                    key = 'moments/context/'+fingerprint(record)+'.json'
                    if WORK+'/'+key not in d.known:
                        d.put_json(key,record)
                    return 'private context'
                attempt(remember)
            attempt(lambda: review_cut(d, ai, batch, indexed, checkpoint))
            beat('private review')
    if scripted:
        from video_memory import record_memory
        anchors={}
        beat('memory')
        attempt(lambda: record_memory(d, WORK, ai.labels, observations,anchors,timeline,activity,
                                      {x['sha256'] for x in rows if not getattr(ai,'story_mode',False)
                                       or BIBLE['series'].get(x['routing']['series'],{}).get('studio_recipe')}, checkpoint))
        beat('grouped')
        if getattr(ai,'story_mode',False):
            rows=[row for row in rows if row['sha256'] in getattr(d,'selection',{})]
            for row in rows:
                row['day_window']=d.selection[row['sha256']]
                row['day_basis']=d.selection_basis[row['sha256']]
            events['private daily reviews']=len(getattr(d,'review_days',[]))
        for row in rows:
            row['target']=anchors.get(row['sha256'])
        if not events['memory'] or any(k.startswith('held:') for k in events):
            return dict(events)
    beat('produce')
    for batch in groups(rows, activity):
        if out_of_time():
            events['deferred: time budget'] += 1
            beat('stopped at time budget')
            break
        def produce():
            if getattr(ai,'story_mode',False):
                if not BIBLE['series'].get(batch[0]['routing']['series'],{}).get('studio_recipe'):
                    return 'waiting: approved story profile'
                if not any(x['sha256'] in d.phone_ids for x in batch):
                    return 'waiting: phone footage'
                if not all(d.inputs.get(x['media'])==x['sha256'] for x in batch):
                    return 'waiting: unresolved original'
            bed='none'
            if not getattr(ai,'story_mode',False):
                route = BIBLE['series'][batch[0]['routing']['series']]
                style = profile_for(select_profile(route,batch[0].get('sale_slug')))
                bed = music_bed(d,style,batch)
            sheets = [d.fetch(x['sheet'],d.temp/(x['sha256']+'.jpg')) for x in batch]
            try:
                graph = compile_graph(batch,sheets,ai)
            except Hold as exc:
                # Incomplete hunts stay indexed for a compatible upload on the next scan.
                if str(exc) in ('hunt needs footage','hunt needs clean opening','sequence needs variety','missing beat evidence','short shoot') and scripted:
                    return 'waiting: '+str(exc)
                raise
            if graph.get('story'):
                from video_story import finish_voice
                # Save related evidence in private review only. It never adds a source to the edit.
                finish_voice(d,graph,ai)
                key=fingerprint(graph)
                d.put_json('graphs/'+key+'.json',graph)
                result=deliver(d,graph,ai,key)
                for h in sorted({s['sha256'] for s in graph['scenes']}):
                    d.put_json('story-drafts/'+h+'.json',dict(graph=key))
                return result
            if getattr(ai,'story_mode',False):
                return 'waiting: approved story profile'
            graph['audio_track']['music_bed'] = bed
            key = fingerprint([graph,d.known[GOLD+'/'+bed+'.m4a']['Hashes']['md5'] if bed!='none' else 'none'])
            d.put_json('graphs/'+key+'.json',graph)
            deliver(d,graph,ai,key)
            credit = GOLD+'/'+bed+'.txt' if bed!='none' else ''
            if credit in d.known and READY+'/'+key+'.credit.txt' not in d.known:
                # CC BY music: the credit line Jay pastes into the caption, next to the video.
                d.rc('copyto',d.remote(credit),d.remote(READY+'/'+key+'.credit.txt'))
            for x in batch:
                if any(s['sha256']==x['sha256'] for s in graph['scenes']):
                    d.put_json('delivered/'+x['sha256']+'.json',{'graph':key})
            return 'ready'
        attempt(produce)
    return dict(events)


if __name__=='__main__':
    import time
    os.umask(0o077)
    mode = sys.argv[1]
    need(mode in ('check','prepare','process','timeline'),'bad mode')
    from video_rules import ScriptProviders
    with tempfile.TemporaryDirectory() as folder:
        drive = Drive(Path(folder))
        ai = ScriptProviders(drive)
        budget = float(os.getenv('INTAKE_BUDGET_MIN') or 15)*60
        report = sweep(drive,mode,ai,time.time(),budget=budget)
        print(json.dumps(report))
        if os.getenv('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as summary:
                print(json.dumps(report),file=summary)
        sys.exit(int(any(k.startswith('held:') for k in report)))


