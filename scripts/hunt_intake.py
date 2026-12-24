"""Studio intake-only query. Run with Studio's scripts directory on PYTHONPATH."""
import datetime as dt, json, os, shutil, tempfile
from collections import Counter
from pathlib import Path
import sys
from contextlib import redirect_stdout
import video_intake as vi
import video_timeline as timeline
from video_source import business_drive
from video_labels import hunt_ranges, HUNT, VERSION, reviewed_labels, classify_shot, apply_label
from video_api import need

class DiscoveryDrive(business_drive()):
    def rc(self,*args):
        # Permit only metadata reads and copies INTO this ephemeral directory.
        safe=args[0] in ('lsjson','cat')
        if args[0]=='copyto':
            safe=(args[1].startswith('tf') and Path(args[2]).resolve().parent==self.temp.resolve()
                  and Path(args[2]).stem=='capture')
        if args[0]=='copy':
            safe=(args[1]==self.remote(vi.VAULT) and Path(args[2])==self.temp/'records'
                  and args[3]=='--files-from-raw' and Path(args[4])==self.temp/'records.txt')
        need(safe,'remote mutation forbidden')
        return super().rc(*args)

def discover_hunt(d,day=None):
    need(isinstance(d,DiscoveryDrive),'read-only Studio intake required')
    day=day or dt.datetime.now(timeline.PT).date().isoformat()
    dt.date.fromisoformat(day)
    d.inventory()
    if type(d) is DiscoveryDrive:d.warm()
    d.intents=vi.editorial_notes(d)
    d.story_context=type(d) is DiscoveryDrive
    clock=timeline.refresh(d,vi.WORK,persist=False)
    need(hasattr(d,'inputs'),'intake unavailable')
    labels=reviewed_labels(d,vi.WORK)
    d.reviewed=labels
    discovery=None
    if type(d) is DiscoveryDrive:
        from hunt_review import review_day
        discovery,d.audit=review_day(d,clock,day)
    result=group_hunt(d,clock,labels,day)
    if discovery is not None:result['review']=discovery
    return result

def group_hunt(d,clock,labels,day):
    blocks=timeline.blocks(clock)
    need(len(d.inputs)==len(set(d.inputs.values())),'ambiguous source binding')
    counts=Counter()
    by_hash={digest:path for path,digest in d.inputs.items()}
    rows=[];activity={};sections={}
    stop=set();manual={}
    for note in d.boundaries:
        stop.update(note.get('stop_after',[]))
        manual.update(note.get('group',{}))
    def eligible(h):
        if h in d.screen_digests or h in d.denied or d.intents.get(h) in ('exclude_test','morning_open'):
            return 'restricted'
        if any(vi.WORK+'/'+k+'/'+h+'.json' in d.known for k in ('delivered','story-drafts')):
            return 'previously_used'
        if h not in by_hash:return 'awaiting_index_or_other_route'
        media=by_hash[h];index=media.removesuffix('source.MOV')+'_index.json'
        if vi.restricted(d,h,media,labels.get(h)):return 'restricted'
        x=d.record(index)
        need(x['sha256']==h and x['media']==media and media==f"{vi.VAULT}/{x['routing']['series']}/{h}/source.MOV"
             and x['sheet']==media.removesuffix('source.MOV')+'_contact_sheet.jpg'
             and d.known[media]['Hashes']['md5']==x['md5']
             and x==d.read_json('pending/'+x['md5']+'.json'),'index identity mismatch')
        if x['routing']['private'] or x.get('sale_slug'):return 'restricted'
        label=classify_shot(labels[h],True) if h in labels else x.get('label',{}) if x.get('label_version')==VERSION else {}
        if not label or vi.restricted(d,h,media,label):return 'unverified_or_private'
        current=apply_label(x,label,None)
        if current['routing']['series']!=HUNT or not hunt_ranges(current['label']):return 'other_or_unverified'
        current['captured']=clock[h]['captured']
        rows.append(current)
        sections[h]=current['label']['subject']
        return 'eligible'
    for block in blocks['days'].get(day,[]):
        part=0
        for h in block['sources']:
            item=clock[h]
            if item['kind']=='video':
                counts[eligible(h)]+=1
                activity[h]=((day,block['start'],part,manual.get(h)),item['captured'])
            if h in stop:part+=1
    sessions=[]
    for batch in vi.groups(rows,activity):
        groups=[]
        for x in batch:
            h=x['sha256']
            if not groups or groups[-1]['section']!=sections[h]:
                groups.append(dict(section=sections[h],clips=[]))
            groups[-1]['clips'].append(dict(sha256=h,captured=x['captured'],windows=hunt_ranges(x['label'])))
        sessions.append(dict(session=batch[0]['label'].get('session'),sections=groups))
    return dict(day=day,series=HUNT,timezone=timeline.PT.key,counts=dict(counts),batches=sessions,
                status='grouped' if sessions else 'no_verified_hunt_batch',render=False)


def today():
    if not os.environ.get('VIDEO_DRIVE_JSON') or not shutil.which('rclone'):
        return dict(status='drive_unavailable')
    with tempfile.TemporaryDirectory() as tmp:
        return discover_hunt(DiscoveryDrive(Path(tmp)))

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        drive=DiscoveryDrive(Path(tmp))
        output=discover_hunt(drive,sys.argv[1])
        evidence=[]
        for path,h in drive.inputs.items():
            record=drive.record(path.removesuffix('source.MOV')+'_index.json')
            evidence.append([h,record,drive.reviewed.get(h),drive.phone_labels.get(h)])
        skip=set(drive.denied)|set(drive.screen_digests)
        for h in drive.live_timeline:
            if any(vi.WORK+'/'+folder+'/'+h+'.json' in drive.known for folder in ['delivered','story-drafts']):
                skip.add(h)
        snapshot=[drive.live_timeline,evidence,sorted(skip),drive.intents,drive.boundaries,VERSION,vi.LIMIT,drive.audit]
        Path(sys.argv[2]).write_text(json.dumps(snapshot))
        Path(sys.argv[3]).write_text(json.dumps(output))
