"""AI director + reviewer for the Thrifty Flippaz studio (Jay 2026-12-13; v2 same day after
Jay rated v1 "pretty trash": captions, shot picks and look).

The AI only writes and revises a plan made of pieces from render.PIECES. render.py makes
every pixel. Rules: docs/VIDEO_BENCHMARKS.md.

    python3 scripts/studio/direct.py media_dir out_dir "notes from Jay"

Writes out_dir/plan.json, out_dir/reel.mp4, out_dir/review.json.
Needs OPENAI_API_KEY. STUDIO_MODEL forces a model; otherwise the best available from PREFER.
"""
import hashlib
from pathlib import Path
import base64, json, os, re, subprocess, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0,os.path.join(ROOT,'scripts'))
from video_labels import normalize_rows, audit_row
from workspace import story_edit_slots, bind_story_slots

with open(os.path.join(ROOT, 'docs', 'VIDEO_BENCHMARKS.md')) as reference:
    BENCH = reference.read()
LIBRARY = json.loads((Path(ROOT)/'templates/edit_library.json').read_text())
TECHNIQUES = {x['id']:x for x in LIBRARY['techniques']
              if x['status']=='studio_b' and x.get('eligible',True)}
RECIPES = {name:[k for k in keys if k in TECHNIQUES]
           for name,keys in LIBRARY['episode_recipes'].items()}
from edit_examples import catalog
EXAMPLES = {key:example for group in catalog().values() for key,example in group.items()}
BENCHMARK = hashlib.sha256((BENCH + json.dumps([LIBRARY,EXAMPLES],sort_keys=True)).encode()).hexdigest()
BENCH_SHEETS = [os.path.join(ROOT, 'docs', 'video-benchmarks', f) for f in
                ('major-score-frames-2s.jpg', 'patina-frames-1s.jpg')]
PREFER = ['gpt-5.2', 'gpt-5.1', 'gpt-5', 'gpt-4.1', 'gpt-4o']
API = 'https://api.openai.com/v1/'
MODEL = None

BANNED = ['great', 'amazing', 'awesome', 'perfect', 'condition', 'mint', 'flawless', 'steal', 'worth every',
          'scored big', 'deal', "can't resist", 'must-have', 'gem', 'insane', 'crazy', 'epic', 'unbelievable',
          'like new', 'brand new', 'excellent', 'pristine', 'see you next']

VOICE = """House voice, real lines from the benchmarks (match this register: dry, specific, understated, never hype):
- "This $29 coat / is a problem."            (hook: plain fact + deadpan turn)
- "You leaving this / on the rack for $29?"   (hook: talks to the viewer)
- "Somebody already broke it in for me."      (detail, self-aware)
- "Vintage fox. / Finland Method."            (tag: what the label says, nothing more)
- "My pricing strategy." ladder notes: "I know what I've got." / "I'm flexible." / "Firm on the quarter." / "Keep the quarter."
- "My photo studio." -> "Goodwill parking lot."   "My sales office." -> "People's Coffee."  (gag: glamorous label, humble reality)
- "Eight days later. / $375. Sold."           (payoff: time + number, full stop)
- "This did absolutely nothing / to discourage my shopping habits." + tag "ANYWAY, BACK TO GOODWILL."  (ending: joke on himself)
- "...to sell it to a buddy of mine." + "THAT'S SANTA CRUZ."  (ending: small, local, human)
Bad (never write like this): "Great deal!", "Scored big.", "Worth every penny.", "Perfect condition.", "Can't resist a deal.",
"See you next hunt.", any exclamation mark, any claim about condition, quality or authenticity you did not read on a tag."""


def call(model, messages, json_out=True):
    from openai_budget import reserve_studio
    reserve_studio(model)
    body = dict(model=model, messages=messages, max_tokens=4096)
    if not model.startswith(('gpt-5', 'o')):
        body['temperature'] = 0.5
    if json_out:
        body['response_format'] = {'type': 'json_object'}
    req = urllib.request.Request(API + 'chat/completions', json.dumps(body).encode(),
                                 {'Authorization': 'Bearer ' + os.environ['OPENAI_API_KEY'],
                                  'Content-Type': 'application/json'})
    r = json.load(urllib.request.urlopen(req, timeout=300))
    print('AI', model, 'usage:', r.get('usage', {}).get('total_tokens'))
    txt = r['choices'][0]['message']['content']
    return json.loads(txt) if json_out else txt


def pick_model():
    if os.environ.get('STUDIO_MODEL'):
        return [os.environ['STUDIO_MODEL']]
    try:
        req = urllib.request.Request(API + 'models', headers={'Authorization': 'Bearer ' + os.environ['OPENAI_API_KEY']})
        have = {m['id'] for m in json.load(urllib.request.urlopen(req, timeout=60))['data']}
        got = [m for m in PREFER if m in have]
        print('models available from preference list:', got)
        return got or ['gpt-4o']
    except Exception as e:
        print('model list failed:', e)
        return ['gpt-4o']


def ai(messages, json_out=True):
    global MODEL
    for m in ([MODEL] if MODEL else pick_model()):
        try:
            out = call(m, messages, json_out)
            MODEL = m
            return out
        except Exception as e:
            from video_api import Hold
            if isinstance(e, Hold):
                raise
            print('model', m, 'failed:', type(e).__name__)
    raise SystemExit('no model answered')


def img_part(path, detail='high'):
    return dict(type='image_url', image_url=dict(url='data:image/jpeg;base64,' +
                base64.b64encode(open(path, 'rb').read()).decode(), detail=detail))


def duration(p):
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p],
                                capture_output=True, text=True).stdout.strip() or 0)


def sharpness(p, work):
    """Sharpness every half second (variance of a Laplacian on a small gray frame). Higher = sharper, steadier."""
    import numpy as np
    from PIL import Image
    d = os.path.join(work, os.path.basename(p) + '.sec')
    os.makedirs(d, exist_ok=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', p, '-vf', 'fps=2,scale=240:-1,format=gray',
                    os.path.join(d, '%04d.png')], check=True)
    vals = []
    for f in sorted(os.listdir(d)):
        a = np.asarray(Image.open(os.path.join(d, f)), dtype=np.float32)
        lap = a[1:-1, 1:-1] * 4 - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:]
        vals.append(float(lap.var()))
    return vals  # index i = second i/2


def studio_labels():
    """Use the existing private Drive credential or a local reviewed batch for offline checks."""
    local = os.environ.get('TF_MEDIA_LABELS')
    if local:
        paths = [Path(local)]
    else:
        scratch = Path(os.environ['RUNNER_TEMP'])
        folder = scratch/'studio-labels'
        folder.mkdir(exist_ok=True)
        subprocess.run(['rclone','--config',str(scratch/'rclone.conf'),'copy',
                        'tf:02_INDEXED_VAULT/_pipeline',str(folder),'--max-depth','1',
                        '--include','media-labels-*.json','--max-size','4M','--log-level','ERROR'],
                       check=True,timeout=120)
        paths = sorted(folder.glob('media-labels-*.json'))
    rows = {}
    for path in paths:
        doc = json.loads(path.read_text())
        if doc['version']!=1:
            raise ValueError('Unknown label batch')
        for key,row in doc['labels'].items():
            if rows.setdefault(key,row)!=row:
                raise ValueError('Conflicting shot labels')
    return normalize_rows(rows)


def source_policy(row,kind):
    if audit_row(row) or row['private'] or row['kind']!=kind or row.get('candidate_unit'):
        return None
    cut=row.get('sensitive_seconds') or []
    if not isinstance(cut,list) or not all(type(c) is int and c>=0 for c in cut):
        return None
    # Seconds with a readable phone/account number or address (Jay 2026-12-15) never reach
    # a shot, whatever ranges an older label allows.
    return dict(subject=row['subject'],use=row['use'],windows=row.get('selection_windows',row.get('windows')),
                 selected_story=bool(row.get('selection_windows')),
                item_specific=bool(row.get('confirmed_unit')) and not row.get('windows'),
                sensitive_seconds=sorted(set(cut)))


def detail_sheets(path,name,work,windows,duration,sharp):
    """Fixed coverage + endpoints, supplemented by change and stable detail.
    No motion/silence cut; only the already permitted windows can supply frames."""
    from PIL import Image, ImageDraw
    import numpy as np
    import math
    grid=[]
    for w in windows:
        a=math.ceil((w['start']+.04)*1000)/1000
        b=min(w['end']-.05,duration-.05)
        if a>b: continue
        grid.extend([a,b]+[float(t) for t in range(math.ceil(a),math.floor(b)+1)])
    fixed=sorted(set(round(t,3) for t in grid))
    if not fixed: return [],[]
    # Bound payload while keeping from each interval both ends. Short legitimate windows
    # retain 1fps samples. Longer ranges are evenly thinned, not motion-filtered.
    if len(fixed)>12:
        fixed=[fixed[i] for i in sorted(set(round(j*(len(fixed)-1)/11) for j in range(12)))]
    import cv2
    cap=cv2.VideoCapture(str(path))
    if not cap.isOpened(): raise ValueError('Could not survey source')
    def at(t):
        cap.set(cv2.CAP_PROP_POS_MSEC,t*1000)
        ok,frame=cap.read()
        return frame if ok else None
    candidates=[]
    previous=None
    for w in windows:
        a,b=w['start']+.075,min(w['end']-.075,duration-.075)
        if a>b: continue
        for t in np.linspace(a,b,min(24,max(2,int((b-a)*2)+1))):
            frame=at(float(t))
            if frame is None: continue
            gray=cv2.resize(cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY),(96,96))
            if previous is not None:
                change=float(cv2.absdiff(gray,previous).mean())
                stable=float(cv2.Laplacian(gray,cv2.CV_64F).var())
                candidates.append((change,stable,round(float(t),3)))
            previous=gray
    times=list(fixed)
    for key in (0,1):
        for entry in sorted(candidates,key=lambda v:-v[key]):
            t=entry[2]
            if all(abs(t-x)>=.28 for x in times):
                times.append(t)
                break
    records=[]; pictures=[]
    try:
        for t in sorted(times):
            # The requested frame is interior to an already eligible window.
            w=next((w for w in windows if w['start']<=t<w['end']),None)
            if w is None: continue
            frame=at(t)
            if frame is None: continue
            img=Image.fromarray(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB))
            img.thumbnail((720,960))
            ident=f'{name}@{int(round(t*1000))}'
            records.append(dict(id=ident,at_ms=int(round(t*1000)),use=w['use'],
                                illustrative_only=bool(w.get('evergreen'))))
            pictures.append((ident,img))
    finally:
        cap.release()
    sheets=[]
    for j in range(0,len(pictures),4):
        group=pictures[j:j+4]
        sheet=Image.new('RGB',(1440,2000),(12,12,12)); draw=ImageDraw.Draw(sheet)
        for i,(ident,img) in enumerate(group):
            x=(i%2)*720; y=(i//2)*1000
            sheet.paste(img,(x+(720-img.width)//2,y+30))
            draw.text((x+8,y+8),ident,fill='white')
        target=os.path.join(work,name+f'.detail-{j//4}.jpg')
        sheet.save(target,quality=91); sheets.append(target)
    return records,sheets


def survey(media, work, labels):
    os.makedirs(work, exist_ok=True)
    sources, sheets, words, sharp = [], [], [], {}
    for name in sorted(os.listdir(media)):
        p = os.path.join(media, name)
        is_video = render.is_video(p)
        if not is_video and not name.lower().endswith(('.jpg','.jpeg','.png')):
            continue
        with open(p,'rb') as original:
            digest = hashlib.file_digest(original,'sha256').hexdigest()
        policy = source_policy(labels.get(digest), 'video' if is_video else 'photo')
        if not policy or any(src['digest']==digest for src in sources):
            continue
        if is_video:
            if name.lower().startswith(('screenrecording','screen recording')):
                raise ValueError('Use a reviewed source crop before editing screen footage')
            d = duration(p)
            if policy['windows'] and abs(labels[digest]['duration']-d) > .05:
                continue
            v = sharpness(p, work)
            sharp[name] = v
            med = sorted(v)[len(v) // 2] if v else 0
            moments, seen = [], []
            for i in sorted(range(len(v)), key=lambda i: -v[i]):
                t = i / 2
                if all(abs(t - s) >= 2.5 for s in seen):
                    seen.append(t)
                    moments.append(round(t, 1))
                if len(moments) >= 12:
                    break
            blurry = [round(i / 2, 1) for i in range(len(v)) if v[i] < 0.45 * med]
            source=dict(src=name,kind='video',digest=digest,policy=policy,seconds=round(d,2),
                        sharpest_moments=sorted(moments),blurry_seconds=blurry[:60])
            row=labels[digest]
            source['description']=row.get('description','')
            source['objects']=row.get('objects',[])[:6]
            if policy.get('selected_story'):
                frames,details=detail_sheets(p,name,work,policy['windows'],d,v)
                source['detail_frames']=frames
                source['story_role']='context only' if all(w.get('evergreen') for w in policy['windows']) else 'linked item'
                # Existing reviewed label notes are context, not transaction authorization.
                source['moments']=[dict(start_ms=m['start_ms'],end_ms=m['end_ms'],use=m['use'],
                    basis=m.get('basis','')[:350]) for m in row.get('moments',[])
                    if isinstance(m,dict) and type(m.get('start_ms')) is int and type(m.get('end_ms')) is int
                    and isinstance(m.get('use'),str) and isinstance(m.get('basis',''),str)
                    and any(w['start']*1000<=m['start_ms']<m['end_ms']<=w['end']*1000 for w in policy['windows'])]
                if not frames: continue
                sheets.extend(details)
            else:
                step = max(0.5, d / 48)
                sheet = os.path.join(work, name + '.sheet.jpg')
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', p, '-vf',
                                f"fps=1/{step},scale=240:-1,drawtext=text='{name} %{{pts\\:hms}}':x=4:y=4:fontsize=14:fontcolor=yellow:box=1:boxcolor=black,tile=8x6",
                                '-frames:v', '1', sheet], check=True)
                sheets.append(sheet)
            sources.append(source)
            tp = os.path.splitext(p)[0] + '.transcript.json'
            if os.path.exists(tp):
                for s in json.load(open(tp)):
                    words.append(f"{name} {s['start']:.1f}-{s['end']:.1f}s: {s['text']}")
        elif name.lower().endswith(('.jpg', '.jpeg', '.png')):
            from PIL import Image
            w, h = Image.open(p).size
            screenshot = name.lower().endswith('.png') and h > w * 1.9
            if screenshot:
                continue
            sources.append(dict(src=name, kind='still', digest=digest,policy=policy))
            sheets.append(p)
    return sources, sheets, words, sharp


SYSTEM = """You are the director of the Thrifty Flippaz video studio. You turn one day's raw footage into ONE
finished vertical Reel that looks and feels like the two house benchmarks (Patina, Major Score), with its own story.
You never draw anything: you write a plan of shots, each using ONE piece from the piece library; a script renders it.

How to work:
1. First describe every source in "sources_seen": what each video shows over time (use the stamped contact
   sheets), what each still/screenshot shows. Be literal.
2. Pick ONE treatment that fits what is actually there (hunt, product doc, sale reveal, comedy, BTS...).
3. Write the plan.

Hard rules:
- Every fact on screen (prices, brands, dates, places, counts) must come from Jay's notes or the transcript,
  or be clearly readable on a tag in the footage (then name the tag in "sources_seen"). Never invent.
- Never describe condition, quality, value or authenticity. No hype words. No exclamation marks.
- Video first: at least 70% of the reel's seconds must be from video sources. Use distinct sources, at most 60% of video time from one original;
  pick 'at' from sharpest_moments and avoid blurry_seconds. Each moment used once.
- Sources of kind "screenshot" (phone screen captures) may not be used as src. Read them for context only.
- Set shot source_use to the exact visible use. If windows are supplied use one matching window, entirely within its times. Never use illustrative shots to prove an item or transaction. A product tag or reveal needs item_specific=true.
- title_card must use a video src (its top strip shows footage).
- Each shot's dur is a multiple of 1.25 s (1.25 / 2.5 / 3.75). Total 15-30 s (10-30 s if under 20 s of footage exists; shorter beats padded). 5-12 shots. Never reuse a moment.
  Hook in the first 2.5 s, one payoff, a punchline ending (sticker or signoff).
- Headline lines 2-6 words, end with a period. Line 1 white, line 2 gold. Kickers: 'PLACE / DATE' or 'SOURCE / PRICE'.
- Never draw or rewrite messages. Use only actual reviewed message crops. Only use ladder / stat with real numbers.

""" + VOICE + """

Return JSON: {"sources_seen": {...}, "treatment": "...", "why": "...", "shots": [ {"piece": "...", "src": "...",
"at": 0, "dur": 2.5, ...piece fields} ]}

PIECE LIBRARY (piece: what it is. fields):
""" + '\n'.join(f'- {k}: {v}' for k, v in render.PIECES.items() if k != 'chat') + "\n\nHOUSE BENCHMARKS:\n" + BENCH


SYSTEM += "\nAvailable Studio B techniques by recipe:\n" + json.dumps(RECIPES)
SYSTEM += "\n" + "\n".join(k+": "+x["rule"] for k,x in TECHNIQUES.items())


SYSTEM += "\nMeasured examples (techniques, frames at 24 fps). Use the timing, never copy their story.\n" + json.dumps({
    k:[[step['technique'],step['frames']] for step in v['steps']] for k,v in EXAMPLES.items()})


def numbers(text):
    return set(re.findall(r'\d+(?:\.\d+)?', text.replace(',', '')))


SKIP = ('source_use','piece', 'src', 'at', 'dur', 'frac', 'gold', 'struck', 'me', 'pos')


def strings(shot):
    out = []
    for k, v in shot.items():
        if k in SKIP:
            continue
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, list):
            for x in v:
                out += [x] if isinstance(x, str) else [str(y) for kk, y in x.items() if kk not in SKIP]
    return out


def validate(plan, sources, facts, sharp, *, activity_only=False):
    probs, known = [], {s['src']: s for s in sources}
    allowed = numbers(facts)
    nums = [float(n) for n in allowed if len(n) < 6]
    # simple sums/products of stated numbers are fine (two at $7 -> $14)
    allowed |= {'%g' % (a + b) for a in nums for b in nums} | {'%g' % (a * b) for a in nums for b in nums if min(a, b) <= 10}
    total = video = 0
    used = []  # (src, start, end) windows already on screen
    bench = {part.strip().lower().rstrip('.') for l in re.findall(r'"([^"]{8,})"', VOICE) for part in l.split(' / ')}
    footage = sum(x.get('seconds', 0) for x in sources if x['kind'] == 'video')
    selected=any(x.get('policy',{}).get('selected_story') for x in sources)
    if selected:
        footage=sum(w['end']-w['start'] for x in sources for w in x['policy'].get('windows',[]))
    floor = 15 if footage >= 20 else 10  # thin footage: a shorter reel beats a padded one
    shots = plan.get('shots', [])
    if not 4 <= len(shots) <= 14:
        probs.append(f'{len(shots)} shots; use 5-12')
    for i, s in enumerate(shots):
        if not activity_only and 'captions' in s:
            probs.append('Speech overlays require verified source cues')
        if s.get('piece') == 'chat' or 'bubbles' in s:
            probs.append('Use the original message crop only')
            continue
        if s.get('piece') not in render.PIECES and not ((activity_only or selected) and s.get('piece')=='footage'):
            probs.append(f"shot {i}: unknown piece {s.get('piece')}"); continue
        src = known.get(s.get('src'))
        if s.get('src') and not src:
            probs.append(f"shot {i}: unknown src {s['src']}"); continue
        if src and src['kind'] == 'screenshot':
            probs.append(f"shot {i}: {s['src']} is a screenshot; use video instead")
        if s['piece'] == 'title_card' and not (src and src['kind'] == 'video'):
            probs.append(f'shot {i}: title_card needs a video src')
        s['dur'] = render.snap(s.get('dur', 2.5))
        if s['piece'] == 'ladder':
            need = render.MO.ladder_min_frames(len(s.get('rows', [])[:5])) / render.FPS
            if s['dur'] < need:
                probs.append(f"shot {i}: ladder with {len(s.get('rows', [])[:5])} rows needs dur >= {render.snap(need + 0.6)} s")
        policy = src.get('policy') if src else None
        if policy:
            if s['piece'] in ('reveal','tag') and not policy['item_specific']:
                probs.append(f"shot {i}: missing item evidence")
            if not policy['windows'] and s.get('source_use')!=policy['use']:
                probs.append(f"shot {i}: wrong source use")
        if selected and (not src or s['piece'] not in ('hook','footage','callout','gag_card','sticker','signoff')):
            probs.append(f'shot {i}: auto story needs a source-bound activity piece')
        if selected and src and src.get('story_role')=='context only' and s['piece'] not in ('hook','footage','callout'):
            probs.append(f'shot {i}: context cannot establish item payoff')
        if src and src['kind'] == 'video':
            s['at'] = max(0.0, min(float(s.get('at', 0)), max(src['seconds'] - s['dur'], 0)))
            if s['dur'] > src['seconds']:
                probs.append(f"shot {i}: source too short")
            if policy and policy['windows'] and not any(
                    w['use']==s.get('source_use') and w['start']<=s['at']
                    and s['at']+s['dur']<=w['end']
                    and (w['evergreen'] or policy['item_specific'] or
                         ((activity_only or policy.get('selected_story')) and s['piece'] in ('hook','footage','callout','gag_card','sticker','signoff')))
                    for w in policy['windows']):
                probs.append(f"shot {i}: outside labeled range")
            if policy and any(s['at']<c+1 and s['at']+s['dur']>c for c in policy.get('sensitive_seconds') or []):
                probs.append(f"shot {i}: covers a cut second")
            v = sharp.get(s['src']) or []
            if v:
                med = sorted(v)[len(v) // 2]
                win = v[int(s['at'] * 2):int((s['at'] + s['dur']) * 2)] or [med]
                if sum(win) / len(win) < 0.5 * med:
                    probs.append(f"shot {i}: {s['src']} at {s['at']}s is blurry; pick a sharpest_moment")
            for (u, a, b) in used:
                if u == s['src'] and s['at'] < b - 0.25 and s['at'] + s['dur'] > a + 0.25:
                    probs.append(f"shot {i}: reuses {s['src']} {a}-{b}s already on screen; every moment once")
                    break
            used.append((s['src'], s['at'], s['at'] + s['dur']))
            video += s['dur']
        total += s['dur']
        # Speech cues are a separate, source-bound overlay, never a director-proposed fact.
        for t in strings({k:v for k,v in s.items() if not (activity_only and k=='captions')}):
            if t.strip().lower().rstrip('.') in bench:
                probs.append(f"shot {i}: '{t}' copies a benchmark line word for word; write a new one in that voice")
            if '!' in t:
                probs.append(f"shot {i}: no exclamation marks ('{t}')")
            hit = [b for b in BANNED if re.search(r'\b' + re.escape(b) + r'\b', t.lower())]
            if hit:
                probs.append(f"shot {i}: '{t}' uses banned hype/condition words {hit}; rewrite in the house voice")
            bad = [n for n in numbers(t) if n not in allowed]
            if bad:
                probs.append(f"shot {i}: number(s) {bad} in '{t}' are not in Jay's notes or the transcript; remove them")
    lengths = {}
    for name, start, end in used:
        key = known[name].get('digest',name)
        lengths[key] = lengths.get(key,0) + end-start
    if video and (len(lengths)<2 or max(lengths.values()) > video*.6 + .001):
        probs.append('Need more distinct source footage. No original may fill over 60% of video time.')
    if not floor <= total <= 30:
        probs.append(f'total length {total}s; must be {floor}-30 s')
    elif video < 0.7 * total:
        probs.append(f'only {video}s of {total}s is video; at least 70% must be video')
    if shots:
        if shots[0].get('piece') not in ('hook','title_card'):
            probs.append('Open with a house hook or title')
        if shots[-1].get('piece') not in ('signoff','sticker'):
            probs.append('Finish on a punchline')
        if not any(x.get('piece') in ('callout','tag','reveal','gag_card','stat','ladder')
                   and (not selected or known.get(x.get('src'),{}).get('story_role')=='linked item')
                   for x in shots[1:-1]):
            probs.append('Need a visible evidence beat')
    return probs


def activity_plan(spans, morning, date, sources, sharp):
    """Direct only verified activity windows without a second model or new factual claims."""
    from video_api import need
    from video_api import BIBLE
    recipe=BIBLE['series']['Morning_Grind' if morning else 'The_Hunt']['studio_recipe']
    techniques=RECIPES[recipe]
    need(4<=len(spans)<=14 and all(s['frames']>0 and s['frames']%30==0 for s in spans)
         and 360<=sum(s['frames'] for s in spans)<=720,'invalid Studio timing')
    need(render.FPS==24 and render.GRID==1.25 and
         'Patina' in BENCH and 'Major Score' in BENCH, 'missing Studio benchmarks')
    need(('staggered_two_line_hook' if morning else 'cold_open_on_item') in techniques,
         'missing opening technique')
    stamp=date.strftime('%b %d').upper()
    clock=date.strftime('%I:%M %p').lstrip('0')
    if morning:
        uses=[s['evidence'] for s in spans]
        need(uses[0]=='travel' and uses[-1]=='morning' and uses==sorted(uses,reverse=True)
             and uses.count('morning')>=2,'missing beat evidence')
        payoff=uses.index('morning')
        need('glam_label_vs_reality' in techniques,'missing contrast technique')
    else:
        payoff=max((i for i,s in enumerate(spans) if s['evidence'] in
                   ('inspection','denim_patch','rollout','search') and 0<i<len(spans)-1),default=None)
        need(payoff is not None and 'detail_callout_underline' in techniques,'missing beat evidence')
    shots=[]
    used=set()
    for i,s in enumerate(spans):
        if i==0:
            card=dict(piece='hook',kicker=('MORNING GRIND' if morning else 'THE HUNT')+' / '+stamp,
                      lines=['My commute.', 'On foot.' if s.get('confirmed_walk') else 'Coffee first.']
                      if morning else ['Just looking.', 'That’s my story.'])
        elif i==len(spans)-1:
            lines=['I pay rent', 'by the cup.'] if morning else ['My willpower','waited outside.']
            if ('sticker_pop_ending' in techniques and
                    s['frames']>=EXAMPLES['major_score_v4']['steps'][-1]['frames']):
                card=dict(piece='sticker',lines=lines,tag='MORNING GRIND' if morning else 'JUST LOOKING')
            else:
                card=dict(piece='signoff',lines=lines,foot='THRIFTY FLIPPAZ')
        elif i==payoff:
            if morning:
                card=dict(piece='gag_card',caption='Head office.',kicker='THE COFFEE SHOP',
                          lines=['I like my office', 'to go.'])
            else:
                subject=s['object'] or ('The rack' if s['subject'] in ('rack','fresh_rack') else 'Look closer')
                card=dict(piece='callout',pos='top',label=subject.capitalize()+'.')
        elif i==1:
            card=dict(piece='callout',pos='top',label=clock)
        elif not morning and s['object'] and s['object'] not in used and s['object']!=spans[payoff]['object']:
            card=dict(piece='callout',pos='top',label=s['object'].capitalize()+'.')
            used.add(s['object'])
        else:
            card=dict(piece='footage')
        shots.append(dict(card,src=s['sha256']+'.MOV',source_use=s['evidence'],
                          at=s['source_frame']/render.FPS,dur=s['frames']/render.FPS))
    plan=apply_motion(dict(shots=shots,recipe=recipe,benchmark=BENCHMARK,payoff=payoff),'b')
    original=[(s['at'],s['dur']) for s in shots]
    errors=validate(plan,sources,stamp+' '+clock,sharp,activity_only=True)
    need(not errors and original==[(s['at'],s['dur']) for s in shots], 'Studio rejected scene plan')
    return plan


def render_plan(plan,media,reel):
    """One renderer. Only the staged, source-bound owner cues can add speech."""
    if os.environ.get('TF_VERIFIED_STAGE')=='1':
        from video_story import shot_caption
        for s in plan['shots']:
            s.pop('captions',None)
            if not s.get('src') or not render.is_video(s['src']):
                continue
            source=Path(media)/s['src']
            sidecar=source.with_suffix('.transcript.json')
            if sidecar.is_file():
                with source.open('rb') as f:
                    h=hashlib.file_digest(f,'sha256').hexdigest()
                s['captions']=shot_caption(json.loads(sidecar.read_text()),h,
                    round(s['at']*render.FPS),round(s['dur']*render.FPS))
    render.render(plan,media,reel)


def shot_ends(video, plan, work):
    t, paths = 0.0, []
    for i, s in enumerate(plan['shots']):
        t += s['dur']
        p = os.path.join(work, f'end{i:02d}.jpg')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(max(t - 0.1, 0)), '-i', video, '-frames:v', '1',
                        '-vf', 'scale=300:-1', p], check=True)
        paths.append(p)
    sheet = os.path.join(work, 'review_sheet.jpg')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-pattern_type', 'glob', '-i', os.path.join(work, 'end*.jpg'),
                    '-vf', 'tile=6x2', '-frames:v', '1', sheet], check=True)
    for p in paths:
        os.remove(p)
    return sheet


def plan_until_valid(msgs, sources, facts, sharp, tries=4, slots=None, diagnostics=None):
    for attempt in range(tries):
        plan = ai(msgs)
        returned=json.dumps(plan)
        alternate=bool(os.environ.get('TF_DRAFT_PLAN'))
        probs = bind_story_slots(plan,slots) if slots else []
        if not probs:
            probs = validate(plan, sources, facts, sharp, activity_only=alternate)
        if alternate:
            shots=plan.get('shots',[])
            if any('captions' in s or s.get('piece') not in
                   ('hook','footage','callout','gag_card','sticker','signoff') or not s.get('src')
                   for s in shots):
                probs.append('Keep activity-only pieces on original video and leave speech to verified cues.')
            if not 15<=sum(s.get('dur',0) for s in shots)<=30:
                probs.append('Keep the alternate within the house runtime.')
        print('plan attempt', attempt, 'problems:', probs)
        if diagnostics is not None:
            diagnostics.append(dict(attempt=attempt,problems=probs))
        msgs.append(dict(role='assistant', content=returned))
        if not probs:
            return plan
        msgs.append(dict(role='user', content='Fix these problems and return the whole plan again: ' + '; '.join(probs)))
    return None


REVIEW = """You review a Thrifty Flippaz Reel against the house benchmarks. Images: (1) the last frame of each shot of
the new render, in order; (2) Major Score frames; (3) Patina frames. The render must look and read like the benchmarks.
Check hard: hook in the first 2.5 s; the subject clearly visible and sharp in every shot; footage not washed out or
gray; text placement and hierarchy like the benchmarks; captions dry, specific, in the house voice (no hype, no
condition claims); a real payoff; a punchline ending; no repeated or filler shots. Score 0-10 where 9 = could post
next to the benchmarks. Return JSON {"score": n, "revisions": ["specific change to the plan (shot index, field, new value)", ...]}.
""" + VOICE


def apply_motion(plan, motion):
    """The request is the only authority for motion: 'b' sets B, anything else forces A,
    whatever the model proposed. Applies to every render and to the saved plan."""
    plan = {k: v for k, v in plan.items() if k != 'motion'}
    plan['benchmark']=BENCHMARK
    if motion == 'b':
        plan['motion'] = 'b'
    return plan


def main(media, out, notes, motion=None):
    """motion: 'b' renders with the #248 frame-drawn motion (V4 timings); anything else keeps A."""
    motion = (motion if motion is not None else os.environ.get('STUDIO_MOTION', '')).strip().lower()
    work = os.path.join(out, 'work')
    sources, sheets, words, sharp = survey(media, work, studio_labels())
    if sum(src['kind']=='video' for src in sources)<2:
        raise SystemExit('Waiting for distinct labeled footage')
    facts = notes + '\n' + '\n'.join(words)
    selected=any(src['policy'].get('selected_story') for src in sources)
    slots=story_edit_slots(sources,sharp,render.FPS,render.GRID) if selected else None
    sight = (
        'The existing story index selected these exact related sources before you ran. '
        'Do not speculate about ownership or sales. Context-only pictures are illustrative, not item evidence. '
        'Read actual high-resolution details. Return observations as a list of source, frame_ms, visible_mark, description; '
        'use source equal to exact src filename and frame_ms equal to supplied at_ms, copy readable item text verbatim, leave uncertain marks empty. '
        'Use a clearly readable mark in the hook or evidence beat if present, without making claims about price or sale. '
        'Use only hook, footage, callout, gag_card, sticker and signoff pieces. '
        'IMPORTANT: use all supplied edit slots exactly once (shot field slot = S1 etc). Do not specify src, at, dur or source_use: code binds them. '
        'Slots replace the system sharpest_moments instruction; legal timing and original diversity are already resolved. '
        'A context-only slot may be background or hook, never the visible evidence beat or signoff. '
        'Do not use numerals in graphics unless present in the owner notes or verified transcript. '
        'Each shot uses original pictures exactly once, with one clear payoff. '
        'Reviewed moment notes are context, not authority for numbers: only approved transcript or owner notes support amounts.'
    ) if selected else ''
    user = [dict(type='text', text=f"Jay's notes: {notes or '(none)'}\nSources: {json.dumps(sources)}\n"
                 "Transcript:\n" + ('\n'.join(words) or '(no speech)') +
                 "\nImages: stamped contact sheets for each video, then stills/screenshots." + ("\n"+sight+"\nExact edit slots: "+json.dumps(slots) if selected else ""))]
    sheets.sort(key=lambda p: not p.endswith('.sheet.jpg'))
    user += [img_part(p) for p in (sheets[:16] if selected else sheets[:10])]
    original=os.environ.get('TF_DRAFT_PLAN')
    if original:
        base=json.loads(Path(original).read_text())
        user.append(dict(type='text',text='Alternate of this rules cut. Keep its story and evidence. '+
                         json.dumps(base,ensure_ascii=False)))
    msgs = [dict(role='system', content=SYSTEM), dict(role='user', content=user)]
    diagnostics=[] if selected else None
    plan = plan_until_valid(msgs, sources, facts, sharp, tries=1 if selected else 4,slots=slots,diagnostics=diagnostics)
    if not plan:
        if selected:
            Path(out,'validation.json').write_text(json.dumps(dict(slots=slots,attempts=diagnostics),indent=1))
        raise SystemExit('director could not produce a valid plan')
    plan = apply_motion(plan, motion)
    reel = os.path.join(out, 'reel.mp4')
    render_plan(plan, media, reel)
    reviews = []
    for rnd in range(1 if selected else 2):
        sheet = shot_ends(reel, plan, work)
        review = ai([dict(role='system', content=REVIEW),
                     dict(role='user', content=[dict(type='text', text='Plan: ' + json.dumps(plan['shots'])),
                                                img_part(sheet)] + [img_part(b, 'low') for b in BENCH_SHEETS])])
        print('review round', rnd, review)
        reviews.append(review)
        if review.get('score', 0) >= 9 or not review.get('revisions') or selected or rnd==1:
            break
        msgs.append(dict(role='user', content='Reviewer (score %s/10) requests: ' % review.get('score') +
                         '; '.join(map(str, review['revisions'])) + '. Return the whole revised plan, same rules.'))
        revised = plan_until_valid(msgs, sources, facts, sharp, tries=3)
        if not revised:
            break
        plan = apply_motion(revised, motion)
        render_plan(plan, media, reel)
    if selected:
        plan['edit_slots']=slots
        plan['sight_frames']={src['src']:src.get('detail_frames',[]) for src in sources}
        valid={(src['src'],f['at_ms']) for src in sources for f in src.get('detail_frames',[])}
        observations=plan.get('observations',[])
        if not isinstance(observations,list):
            observations=[]
        plan['observations']=[o for o in observations if isinstance(o,dict)
            and isinstance(o.get('source'),str) and type(o.get('frame_ms')) is int
            and (o['source'],o['frame_ms']) in valid and isinstance(o.get('visible_mark'),str)
            and isinstance(o.get('description'),str)][:30]
        plan['sight_test']=dict(source_count=len(sources),selected_by_story=True,
                               readable_mark_count=sum(bool(o['visible_mark'].strip()) for o in plan['observations']))
    json.dump(plan, open(os.path.join(out, 'plan.json'), 'w'), indent=1)
    json.dump(dict(model=MODEL, reviews=reviews), open(os.path.join(out, 'review.json'), 'w'), indent=1)
    print('done', reel, 'model', MODEL)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else '')

