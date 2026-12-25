"""Jay's readable video report, kept in private Drive (Jay, 2026-12-25).

Every intake run rewrites one file for the day, `_pipeline/reports/Video report <date>.txt`: how many
videos there are, how many are identified and from what, whose words were saved, and what the run did.
It reads what intake already decided. It calls no model, and a failure here never stops intake.
"""
import datetime as dt
import re
from collections import Counter
from zoneinfo import ZoneInfo

PT = ZoneInfo('America/Los_Angeles')
SOURCES = dict(reviewed='A saved review of the clip', vision='The AI looking at pictures from the clip')
HEARD = dict(speech='Words saved', no_speech='Has sound, no words heard', no_audio='No sound',
             unreadable='Sound could not be read')


def plain(value):
    return str(value or '').replace('_',' ').strip()


def identified(label):
    return bool(label) and label.get('subject') not in (None,'','unknown')


def build(rows, words, events, now):
    """Plain text from intake's own records. rows: {sha: dict(label, captured, seconds)}."""
    when = dt.datetime.fromtimestamp(now,PT)
    named = {h:r for h,r in rows.items() if identified(r['label'])}
    by_source = Counter(SOURCES.get(r['label'].get('origin'),'Source not recorded') for r in named.values())
    by_subject = Counter(plain(r['label']['subject']) for r in named.values())
    heard = Counter(words[h]['status'] if h in words else 'none' for h in rows)
    spoken = {h for h in rows if words.get(h,{}).get('status')=='speech'}
    out = ['VIDEO REPORT', when.strftime('%A, %B %-d, %Y, %-I:%M %p Pacific'), '',
           f'Videos in the library: {len(rows)}', f'Identified: {len(named)}',
           f'Not identified yet: {len(rows)-len(named)}',
           f'Not identified, but we have the words: {len(spoken-set(named))}', '',
           'IDENTIFIED FROM WHAT']
    out += [f'  {n}  {name}' for name,n in by_source.most_common()] or ['  None yet']
    out += ['','IDENTIFIED AS WHAT'] + ([f'  {n}  {name}' for name,n in by_subject.most_common()] or ['  None yet'])
    out += ['','WHAT WAS SAID'] + [f'  {heard[k]}  {name}' for k,name in HEARD.items() if heard[k]]
    if heard['none']:
        out.append(f"  {heard['none']}  No transcript (screen recording, test clip or still waiting)")
    out += ['','THIS RUN'] + [f'  {n}  {k}' for k,n in sorted(events.items()) if isinstance(n,int)]
    out += ['','EVERY VIDEO, NEWEST FIRST']
    for h,r in sorted(rows.items(), key=lambda kv:(-(kv[1].get('captured') or 0),kv[0])):
        label = r['label'] or {}
        stamp = r.get('captured')
        date = dt.datetime.fromtimestamp(stamp,PT).strftime('%b %-d, %-I:%M %p') if stamp else 'No date'
        what = plain(label.get('subject')) if h in named else 'not identified'
        source = {'reviewed':' (saved review)','vision':' (AI)'}.get(label.get('origin'),'') if h in named else ''
        line = f"  {date} | {r['seconds']:.0f} sec | {what}{source}"
        said = ' '.join(s['text'] for s in words.get(h,{}).get('segments',[]))
        if said and label.get('subject')!='screen':
            line += ' | "'+(said if len(said)<=140 else said[:140].rsplit(' ',1)[0]+'...')+'"'
        out.append(line)
    return '\n'.join(out)+'\n'


def gather(d, vault, timeline_captured=None):
    from video_intake import current_decision
    files = {**getattr(d,'library',{}), **d.known}
    rows = {}
    for path in files:
        if not re.fullmatch(re.escape(vault)+r'/[A-Za-z_]+/[a-f0-9]{64}/_index\.json',path):
            continue
        h = path.split('/')[2]
        borrowed = path not in d.known
        if borrowed:
            d.known[path] = files[path]
        try:
            x = d.record(path)
        finally:
            if borrowed:
                d.known.pop(path,None)
        label = getattr(d,'revisions',{}).get(h) or current_decision(d,h,x)
        rows[h] = dict(label=label, seconds=x['seconds'],
                       captured=(timeline_captured or {}).get(h) or x.get('captured'))
    return rows


def save(d, work, vault, events, now):
    """One file a day, rewritten each run. Unlike receipts it is meant to change."""
    rows = gather(d,vault,{h:r.get('captured') for h,r in getattr(d,'capture_times',{}).items()})
    text = build(rows,getattr(d,'transcripts',{}),events,now)
    path = d.temp/'video-report.txt'
    path.write_text(text)
    day = dt.datetime.fromtimestamp(now,PT).date().isoformat()
    d.rc('copyto',str(path),d.remote(f'{work}/reports/Video report {day}.txt'))
    return len(rows)


def finish(d, events, now):
    """Called by video_source.py, the script the live workflow runs. Says plainly whether the report was saved."""
    import sys
    from video_intake import WORK, VAULT
    try:
        print('[intake] report saved to Drive for',save(d,WORK,VAULT,events,now),'videos',file=sys.stderr,flush=True)
    except Exception as exc:
        print('[intake] report not saved:',type(exc).__name__,file=sys.stderr,flush=True)  # never stops intake
