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
import base64, json, math, os, re, subprocess, sys, urllib.request, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render
import edit_compiler as EC

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0,os.path.join(ROOT,'scripts'))
from video_labels import normalize_rows, audit_row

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


def call(model, messages, json_out=True, schema=None):
    from openai_budget import reserve_studio
    body = dict(model=model, messages=messages, max_tokens=4096)
    if not model.startswith(('gpt-5', 'o')):
        body['temperature'] = 0.5
    if schema is not None:
        body['response_format'] = {'type':'json_schema','json_schema':{'name':'owner_episode','strict':True,'schema':schema}}
    elif json_out:
        body['response_format'] = {'type': 'json_object'}
    req = urllib.request.Request(API + 'chat/completions', json.dumps(body).encode(),
                                 {'Authorization': 'Bearer ' + os.environ['OPENAI_API_KEY'],
                                  'Content-Type': 'application/json'})
    clock = time.monotonic()
    with reserve_studio(model) as reservation:
        print('Director model request started', flush=True)
        r = json.load(urllib.request.urlopen(req, timeout=150))
        reservation.settle(r.get('usage'))
    print(f'Director model request completed in {time.monotonic()-clock:.1f}s', flush=True)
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


def ai(messages, json_out=True, schema=None):
    global MODEL
    # A transport timeout may still have been billed. Never fan out or retry it.
    from openai_budget import RATES
    from video_api import Hold
    model = MODEL or next((m for m in pick_model() if m in RATES), None)
    if model not in RATES:
        raise Hold('unpriced Studio model')
    try:
        result = call(model, messages, json_out, schema)
    except Hold:
        raise
    except Exception as exc:
        print('Director model failure: '+type(exc).__name__, flush=True)
        raise Hold('Studio model request failed') from None
    MODEL = model
    return result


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
    return dict(subject=row['subject'],use=row['use'],windows=row.get('windows'),
                item_specific=bool(row.get('confirmed_unit')) and not row.get('windows'),
                sensitive_seconds=sorted(set(cut)))


def survey(media, work, labels):
    os.makedirs(work, exist_ok=True)
    sources, sheets, words, sharp = [], [], [], {}
    mapping=Path('studio-inputs.json')
    staged=json.loads(mapping.read_text()) if mapping.is_file() and os.environ.get('TF_VERIFIED_STAGE')=='1' else None
    for name in (staged if staged is not None else sorted(os.listdir(media))):
        p = os.path.join(media, name)
        is_video = render.is_video(p)
        if not is_video and not name.lower().endswith(('.jpg','.jpeg','.png')):
            continue
        with open(p,'rb') as original:
            digest = hashlib.file_digest(original,'sha256').hexdigest()
        review=(staged or {}).get(name,{}).get('owner_review') if os.environ.get('TF_OWNER_BUNDLE') else None
        if review:
            sys.path.insert(0,os.path.join(ROOT,'scripts/story_history'))
            from mobile_bundles import checked_review
            review=checked_review(review)
            policy=dict(subject='screen' if review['use'] in ('buyer_message','account_check') else 'object',use=review['use'],windows=review['windows'],item_specific=False,sensitive_seconds=[],owner_review=True)
        else:
            policy = source_policy(labels.get(digest), 'video' if is_video else 'photo')
        if not policy or any(src['digest']==digest for src in sources):
            continue
        label=review or labels[digest]
        context=dict(description=label.get('description',''),objects=label.get('objects',[]),
                     moments=label.get('moments',[]),capture_order=len(sources)+1)
        if staged is not None and staged[name]['sha256']!=digest:
            raise ValueError('Staged original changed')
        if is_video:
            if name.lower().startswith(('screenrecording','screen recording')) and not review:
                raise ValueError('Use a reviewed source crop before editing screen footage')
            d = duration(p)
            if review and any(w['end']>d for w in policy['windows']):
                raise ValueError('Reviewed windows exceed original duration')
            if not review and policy['windows'] and abs(labels[digest]['duration']-d) > .05:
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
            has_audio=bool(subprocess.check_output(['ffprobe','-v','error','-select_streams','a:0',
                    '-show_entries','stream=index','-of','csv=p=0',p]).strip())
            sources.append(dict(src=name, kind='video', digest=digest, policy=policy, seconds=round(d, 2), has_audio=has_audio, sharpest_moments=sorted(moments),
                                blurry_seconds=blurry[:60], **context))
            step = max(0.5, d / 48)
            sheet = os.path.join(work, name + '.sheet.jpg')
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', p, '-vf',
                            f"fps=1/{step},scale=240:-1,drawtext=text='{name} %{{pts\\:hms}}':x=4:y=4:fontsize=14:fontcolor=yellow:box=1:boxcolor=black,tile=8x6",
                            '-frames:v', '1', sheet], check=True)
            sheets.append(sheet)
            context_path=Path(p).with_suffix('.context-transcript.json')
            if context_path.is_file() and os.environ.get('TF_OWNER_BUNDLE'):
                raw=json.loads(context_path.read_text())
                if raw.get('sha256')!=digest: raise ValueError('Owner speech context changed')
                sources[-1]['unattributed_speech_context']=raw['segments']
            tp = os.path.splitext(p)[0] + '.transcript.json'
            if os.path.exists(tp):
                for s in json.load(open(tp)):
                    if s.get('sha256')==digest and type(s.get('start_ms')) is int and type(s.get('end_ms')) is int and 0<=s['start_ms']<s['end_ms']<=d*1000+50:
                        words.append(f"{name} {s['start_ms']/1000:.1f}-{s['end_ms']/1000:.1f}s: {s['text']}")
                        sources[-1].setdefault('verified_speech',[]).append(dict(start_ms=s['start_ms'],end_ms=s['end_ms']))
        elif name.lower().endswith(('.jpg', '.jpeg', '.png')):
            from PIL import Image
            w, h = Image.open(p).size
            screenshot = name.lower().endswith('.png') and h > w * 1.9
            if screenshot:
                continue
            sources.append(dict(src=name, kind='still', digest=digest,policy=policy, **context))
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
- All owner-selected footage is intentional content material. People, names and real messages are not grounds for excluding a video. Never draw or rewrite messages. For reviewed screen video, use actual pixels as focused POV: a tight shot on the moving message bubbles, typing, or relevant sales figures, not the entire screen. Put it after the branded hook. Choose screen_crop={"x":int,"y":int,"w":int,"h":int} on a 0–1000 normalized grid relative to the whole source frame (x/y top-left, w/h extent). Crop away irrelevant UI and any phone numbers, account/card numbers, passwords, addresses or credentials. Do not include a crop whose region cannot be safely used. Only use ladder / stat with real numbers.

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


SKIP = ('source_use','piece', 'src', 'at', 'dur', 'frac', 'gold', 'struck', 'me', 'pos', 'beat', 'camera', 'focal','speed_ramp','sync_anchor','montage_curve','montage_slots','callback_flashback','moment_center')


def strings(shot):
    out = []
    for k, v in shot.items():
        if k in SKIP or k=='technique':
            continue
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, list):
            for x in v:
                out += [x] if isinstance(x, str) else [str(y) for kk, y in x.items() if kk not in SKIP]
    return out


def validate(plan, sources, facts, sharp, *, activity_only=False, owner_bundle=False, owner_soft_slots=()):
    probs, known = [], {s['src']: s for s in sources}
    allowed = numbers(facts)
    nums = [float(n) for n in allowed if len(n) < 6]
    # simple sums/products of stated numbers are fine (two at $7 -> $14)
    allowed |= {'%g' % (a + b) for a in nums for b in nums} | {'%g' % (a * b) for a in nums for b in nums if min(a, b) <= 10}
    total = video = 0
    used = []  # (src, start, end) windows already on screen
    bench = {part.strip().lower().rstrip('.') for l in re.findall(r'"([^"]{8,})"', VOICE) for part in l.split(' / ')}
    footage = sum(x.get('seconds', 0) for x in sources if x['kind'] == 'video')
    archive_montage=owner_bundle and plan.get('story',{}).get('series')=='Still_On_The_Hunt' and any(x.get('montage_curve') for x in plan.get('shots',[]))
    floor = 15 if footage >= 20 else 10  # thin footage: a shorter reel beats a padded one
    shots = plan.get('shots', [])
    if owner_bundle:
        seen=plan.get('sources_seen')
        if not isinstance(seen,dict) or set(seen)!=set(known) or not all(isinstance(v,str) and v.strip() for v in seen.values()):
            probs.append('Describe every ordered source, even if not used on screen')
        if shots and shots[0].get('piece') not in ('hook','title_card'):
            probs.append('Begin with the branded house hook, not raw footage or messages')
        order=[known[s['src']]['capture_order'] for s in shots[1:] if s.get('src') in known]
        if order!=sorted(order):
            probs.append('Keep the owner chosen story in capture order after the hook')
        for src in sources:
            if src['policy'].get('subject')=='screen' and not any(s.get('src')==src['src'] for s in shots[1:]):
                probs.append('Retain the intentional reviewed screen evidence beat after the opener')
    if not 4 <= len(shots) <= (48 if archive_montage else 14):
        probs.append(f'{len(shots)} shots; use 5-12')
    for i, s in enumerate(shots):
        if not activity_only and 'captions' in s:
            probs.append('Speech overlays require verified source cues')
        if s.get('piece') == 'chat' or 'bubbles' in s:
            probs.append('Use the original message crop only')
            continue
        if s.get('piece') not in render.PIECES and not ((activity_only or owner_bundle) and s.get('piece')=='footage'):
            probs.append(f"shot {i}: unknown piece {s.get('piece')}"); continue
        src = known.get(s.get('src'))
        if s.get('src') and not src:
            probs.append(f"shot {i}: unknown src {s['src']}"); continue
        if src and src['kind'] == 'screenshot':
            probs.append(f"shot {i}: {s['src']} is a screenshot; use video instead")
        if s['piece'] == 'title_card' and not (src and src['kind'] == 'video'):
            probs.append(f'shot {i}: title_card needs a video src')
        s['dur'] = render.snap(s.get('dur', 2.5))
        if s['piece'] in ('sticker','ladder','stat','reveal'):
            need=render.piece_min_frames(s['piece'],rows=len(s.get('rows') or []),
                                         tag=bool(s.get('tag')))
            if round(s['dur']*render.FPS)<need and s['piece']=='ladder':
                probs.append(f"shot {i}: ladder with {len(s.get('rows') or [])} rows needs dur >= {math.ceil(need/30)*1.25} s")
            elif round(s['dur']*render.FPS)<need:
                probs.append(f"shot {i}: {s['piece']} needs at least {need} readable frames")
        policy = src.get('policy') if src else None
        if 'camera' in s and s['camera'] not in ('push','pull'):
            probs.append(f'shot {i}: choose camera push or pull')
        if 'focal' in s and (not isinstance(s['focal'],list) or len(s['focal'])!=2 or
                any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in s['focal'])):
            probs.append(f'shot {i}: focal is two normalized coordinates between 0 and 1')
        if policy:
            if policy.get('subject')=='screen':
                if i==0 or s['piece']!='footage':
                    probs.append('Reviewed original screen evidence must follow the branded opener as POV footage')
                if 'camera' in s or 'focal' in s:
                    probs.append(f'shot {i}: use a fixed reviewed screen crop, not additional camera motion')
                if not render.valid_screen_crop(s.get('screen_crop')):
                    probs.append(f'shot {i}: choose a tight valid screen_crop focused on the relevant bubbles, typing or figures')
            elif 'screen_crop' in s:
                probs.append(f'shot {i}: screen_crop is only for reviewed screen evidence')
            if s['piece'] in ('reveal','tag') and not (owner_item_picture(policy,s.get('source_use'))
                    if owner_bundle else policy['item_specific']):
                probs.append(f"shot {i}: missing item evidence")
            if not policy['windows'] and s.get('source_use')!=policy['use']:
                probs.append(f"shot {i}: wrong source use")
        if src and src['kind'] == 'video':
            s['at'] = max(0.0, min(float(s.get('at', 0)), max(src['seconds'] - s['dur'], 0)))
            if s['dur'] > src['seconds']:
                probs.append(f"shot {i}: source too short")
            if policy and policy['windows'] and not any(
                    w['use']==s.get('source_use') and w['start']<=s['at']
                    and s['at']+s['dur']<=w['end']
                    and (owner_bundle or w['evergreen'] or policy['item_specific'] or
                         (activity_only and s['piece'] in ('hook','footage','callout','gag_card','sticker','signoff')))
                    for w in policy['windows']):
                probs.append(f"shot {i}: outside labeled range")
            if policy and any(s['at']<c+1 and s['at']+s['dur']>c for c in policy.get('sensitive_seconds') or []):
                probs.append(f"shot {i}: covers a cut second")
            v = sharp.get(s['src']) or []
            if v:
                med = sorted(v)[len(v) // 2]
                win = v[int(s['at'] * 2):int((s['at'] + s['dur']) * 2)] or [med]
                if sum(win) / len(win) < 0.5 * med and not (owner_bundle and
                        (s['src'],s['at'],s['dur'],s.get('source_use')) in owner_soft_slots):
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
    if archive_montage:
        # Validate source windows on their full original slots, but judge length on the
        # actual compiled archive rhythm, not on forty uncompressed one-and-a-quarter-second slots.
        k=0
        while k<len(shots):
            curve=shots[k].get('montage_curve')
            if not curve:k+=1;continue
            j=k+1
            while j<len(shots) and shots[j].get('montage_curve')==curve and shots[j].get('beat')==shots[k].get('beat'):j+=1
            if 3<=j-k<=40 and curve in EC.CURVES:
                total+=sum(EC.montage_lengths(j-k,curve))/render.FPS-sum(x['dur'] for x in shots[k:j])
            k=j
        floor=6
    if not floor <= total <= 30:
        probs.append(f'total length {total}s; must be {floor}-30 s')
    elif video < 0.7 * total and not archive_montage:
        probs.append(f'only {video}s of {total}s is video; at least 70% must be video')
    if shots:
        if shots[0].get('piece') not in ('hook','title_card'):
            probs.append('Open with a house hook or title')
        if shots[-1].get('piece') not in ('signoff','sticker'):
            probs.append('Finish on a punchline')
        # In an owner story, an actual reviewed message/account crop is a visible
        # evidence beat, not a reason to force an unrelated decorative graphic.
        if not any(x.get('piece') in ('callout','tag','reveal','gag_card','stat','ladder')
                   or owner_bundle and x.get('piece')=='footage'
                   and known.get(x.get('src'),{}).get('policy',{}).get('subject')=='screen'
                   and render.valid_screen_crop(x.get('screen_crop'))
                   for x in shots[1:-1]) and not archive_montage:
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
            if s.get('owner_audio_mute') or not s.get('src') or not render.is_video(s['src']):
                continue
            source=Path(media)/s['src']
            sidecar=source.with_suffix('.transcript.json')
            if sidecar.is_file():
                with source.open('rb') as f:
                    h=hashlib.file_digest(f,'sha256').hexdigest()
                s['captions']=shot_caption(json.loads(sidecar.read_text()),h,
                    round(s['at']*render.FPS),round(s['dur']*render.FPS))
    if os.environ.get('TF_OWNER_BUNDLE'):
        plan['owner_original_audio']=True
        mapping=json.loads(Path('studio-inputs.json').read_text())
        for shot in plan['shots']:
            shot['owner_screen']=mapping.get(shot.get('src'),{}).get('owner_review',{}).get('use') in ('buyer_message','account_check')
            shot['owner_audio_mute']=bool(shot.get('owner_audio_mute') or shot['owner_screen'])
            # No private dialogue is invented or attributed; actual audio stays in this review draft.
    else:
        plan.pop('owner_original_audio',None)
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


def owner_item_picture(policy, use):
    """A labeled inspection or identification is visual evidence, not proof of a purchase/sale."""
    return policy.get('subject') != 'screen' and (
        policy.get('item_specific') or use in ('inspection','identification','denim_patch'))


def owner_pieces(policy, use, dur, kind='video'):
    if policy.get('subject')=='screen':
        return ['footage'] if dur <= 3.75 else []
    if dur > 3.75:
        pieces=['ladder','stat']
    else:
        pieces=['footage','hook','callout','gag_card','stat','ladder','sticker','signoff']
        if kind=='video':
            pieces.append('title_card')
        if owner_item_picture(policy,use):
            pieces.extend(['tag','reveal'])
    # A sticker choice implies a tag; only offer the fully readable technique.
    return [p for p in pieces if render.piece_min_frames(p,tag=p=='sticker')<=round(dur*render.FPS)]


def add_slot_capabilities(slot,src):
    """Precisely what this source window can execute, shared with the edit schema."""
    slot['techniques']=EC.slot_techniques(slot,src)
    slot['graphic_rows']={p:render.graphic_capacity(p,round(slot['dur']*render.FPS))
                          for p in slot['allowed_pieces'] if p in ('ladder','stat')}
    return slot


def source_moments(src):
    """Use both the existing label and the indexed, source-bound moment report."""
    out=[]
    for m in list(src.get('moments') or [])+list(src.get('analyzed_report',{}).get('moments') or []):
        if not isinstance(m,dict): continue
        a,b=m.get('start'),m.get('end')
        if type(m.get('start_ms')) in (int,float) and type(m.get('end_ms')) in (int,float):
            a,b=m['start_ms']/1000,m['end_ms']/1000
        if type(a) in (int,float) and type(b) in (int,float) and 0<=a<b:
            row=dict(m,start=a,end=b)
            if row not in out: out.append(row)
    return out


def owner_slot_catalog(sources, sharp):
    """Enumerate mechanically legal choices; the Director still owns every editorial choice."""
    slots, aliases, view = {}, {}, []
    for index, src in enumerate(sources, 1):
        alias = f's{index:02d}'
        aliases[alias] = src['src']
        policy = src['policy']
        screen = policy.get('subject') == 'screen'
        moments=source_moments(src)
        row = {k:v for k,v in src.items() if k not in ('src','digest','sharpest_moments','blurry_seconds')}
        row.update(src=alias, image_stamp=src['src'], moments=moments, allowed_pieces=[], slots=[])
        if src['kind'] != 'video':
            for n,dur in enumerate((1.25,2.5,3.75,5.0,6.25),1):
                pieces=owner_pieces(policy,policy['use'],dur,src['kind'])
                if not pieces: continue
                ident=f'{alias}w{n:02d}'
                slots[ident]=dict(src=src['src'],at=0,dur=dur,source_use=policy['use'],allowed_pieces=pieces,audio_before_frames=0,audio_after_frames=0)
                add_slot_capabilities(slots[ident],src)
                row['slots'].append(dict(id=ident,at=0,dur=dur,use=policy['use'],allowed_pieces=pieces,
                                         audio_before_frames=0,audio_after_frames=0,
                                         techniques=slots[ident]['techniques'],graphic_rows=slots[ident]['graphic_rows']))
            row['allowed_pieces']=sorted({p for w in row['slots'] for p in w['allowed_pieces']})
            view.append(row)
            continue
        seconds = src['seconds']
        v = sharp.get(src['src']) or []
        median = sorted(v)[len(v)//2] if v else 0
        windows = policy['windows'] or [dict(start=0,end=seconds,use=policy['use'])]
        speech = src.get('unattributed_speech_context', [])
        options, soft_options = [], []
        soft_keys=set()
        for w in windows:
            lo, hi = max(0.0,w['start']), min(seconds,w['end'])
            for dur in (1.25,2.5,3.75,5.0,6.25):
                if hi-lo < dur or not owner_pieces(policy,w['use'],dur):
                    continue
                # Include exact window edges, a half-second grid, and speech starts.
                candidates = {lo,hi-dur}
                candidates.update(i/2 for i in range(int(lo*2),int((hi-dur)*2)+1))
                for moment in moments:
                    if isinstance(moment,dict):
                        for key in ('start','end'):
                            point=moment.get(key)
                            if isinstance(point,(int,float)) and not isinstance(point,bool):
                                candidates.add(point if key=='start' else point-dur)
                candidates.update(z['start_ms']/1000 for z in speech
                                  if type(z.get('start_ms')) is int)
                ranked, semantic = [], []
                legal_moments=[m for m in moments if m['start']<hi and m['end']>lo]
                for at in candidates:
                    if not (lo<=at and at+dur<=hi and at+dur<=seconds):
                        continue
                    if any(at<c+1 and at+dur>c for c in policy.get('sensitive_seconds') or []):
                        continue
                    win=v[int(at*2):int((at+dur)*2)] or [median]
                    clarity=sum(win)/len(win)
                    complete=sum(1 for z in speech if type(z.get('start_ms')) is int
                                 and type(z.get('end_ms')) is int and at<=z['start_ms']/1000
                                 and z['end_ms']/1000<=at+dur)
                    soft=bool(v and clarity<.5*median)
                    if not soft or not screen:
                        semantic.append((complete,clarity,at,soft))
                    if soft:
                        if not screen:
                            soft_options.append((clarity,at,dur,w['use']))
                        continue
                    ranked.append((complete,clarity,at))
                # One best contained/overlapping slot per labeled action and duration.
                # Sharpness and speech are tie-breakers, never a gate on semantic availability.
                for m in legal_moments:
                    overlaps=[(min(at+dur,m['end'])-max(at,m['start']),complete,clarity,at,soft)
                              for complete,clarity,at,soft in semantic
                              if at<m['end'] and at+dur>m['start']]
                    if overlaps:
                        _,_,_,at,soft=max(overlaps,key=lambda z:(z[0],not z[4],z[1],z[2],-z[3]))
                        key=(at,dur,w['use'])
                        options.append(key)
                        if soft: soft_keys.add(key)
                picks=[]
                # A few separated candidates per duration per legal source interval.
                for _,_,at in sorted(ranked,key=lambda x:(-x[0],-x[1],x[2])):
                    if all(abs(at-previous)>=max(.5,dur/2) for previous in picks):
                        picks.append(at)
                    if len(picks)>=3:
                        break
                for at in picks:
                    options.append((at,dur,w['use']))
        if not options and soft_options:
            # No sharp legal alternative exists: retain the best approved shot for owner review.
            _,at,dur,use=max(soft_options,key=lambda x:(x[0],x[2],-x[1]))
            options=[(at,dur,use)]
            soft_keys.add((at,dur,use))
        # Stable IDs and ordering; numeric source coordinates are never generated by the model.
        for n,(at,dur,use) in enumerate(sorted(set(options)),1):
            ident=f'{alias}w{n:02d}'
            pieces=owner_pieces(policy,use,dur)
            slots[ident]=dict(src=src['src'],at=at,dur=dur,source_use=use)
            # Only actual non-screen source audio with an examined speech context and
            # no detected speech in this chosen interval is a room-tone candidate.
            ambient=(not screen and src.get('has_audio') is True and dur>=1.25
                     and policy.get('subject') in ('road','coffee','carry','storefront','approach','entry','rack','fresh_rack','storage','work')
                     and isinstance(src.get('unattributed_speech_context'),list)
                     and not any(isinstance(z,dict) and type(z.get('start_ms')) is int
                                 and type(z.get('end_ms')) is int and z['start_ms']/1000<at+dur
                                 and z['end_ms']/1000>at for z in speech))
            slots[ident]['ambience']=ambient
            cut_seconds=policy.get('sensitive_seconds') or []
            def handle_frames(side):
                if screen or not src.get('has_audio'):
                    return 0
                for n in range(30,2,-1):
                    lo,hi=(at-n/render.FPS,at) if side=='before' else (at+dur,at+dur+n/render.FPS)
                    if lo>=0 and hi<=seconds+1e-6 and any(
                            w['use']==use and w['start']<=lo+1e-6 and hi<=w['end']+1e-6 for w in windows
                    ) and not any(lo<c+1 and hi>c for c in cut_seconds):
                        return n
                return 0
            slots[ident].update(audio_before_frames=handle_frames('before'),audio_after_frames=handle_frames('after'),allowed_pieces=pieces)
            add_slot_capabilities(slots[ident],src)
            row['slots'].append(dict(id=ident,at=at,dur=dur,use=use,allowed_pieces=pieces,
                                     techniques=slots[ident]['techniques'],graphic_rows=slots[ident]['graphic_rows'],
                                     audio_before_frames=handle_frames('before'),
                                     audio_after_frames=handle_frames('after'),ambience_candidate=ambient,
                                     moments=[i for i,m in enumerate(moments)
                                              if isinstance(m,dict) and isinstance(m.get('start'),(int,float))
                                              and isinstance(m.get('end'),(int,float))
                                              and m['start']<at+dur and m['end']>at]))
            if (at,dur,use) in soft_keys:
                slots[ident]['soft']=True
                row['slots'][-1]['quality']='soft; owner review'
        row['allowed_pieces']=sorted({p for w in row['slots'] for p in w['allowed_pieces']})
        view.append(row)
    return slots,aliases,view


def normalize_owner_caption(story, adjustments):
    """House punctuation is deterministic; never discard an episode for this formatting alone."""
    caption=story.get('caption')
    if isinstance(caption,str) and '!' in caption:
        story['caption']=re.sub(r'!+','.',caption)
        adjustments.append(dict(reason='normalize caption punctuation'))


def bind_owner_slots(raw, slots, aliases):
    """Resolve the Director's choices only; do not select, reorder, or rewrite shots."""
    if not isinstance(raw,dict):
        return {},['Return a JSON plan object']
    plan=dict(raw)
    evidence=plan.get('sources_seen')
    if isinstance(evidence,dict):
        plan['sources_seen']={aliases.get(k,k):v for k,v in evidence.items()}
    shots=raw.get('shots')
    if not isinstance(shots,list) or not all(isinstance(s,dict) for s in shots):
        plan['shots']=[]
        return plan,['Return a shots array of objects']
    # The live edit schema binds each piece to a legal slot rather than two
    # independent enums. Accept legacy saved responses for deterministic replay.
    shots=[dict({k:v for k,v in shot.items() if k!='selection'},**shot['selection'])
           if isinstance(shot.get('selection'),dict) else shot for shot in shots]
    plan['shots']=shots
    # A compact block can select many archive photos without many duplicated
    # model JSON fields. Expand only the Director's explicit ordered IDs.
    if any(s.get('montage_slots') for s in shots):
        raw=dict(raw);expanded=[];expanded_joins=[];original_joins=raw.get('boundaries')
        if not isinstance(original_joins,list) or len(original_joins)!=len(shots)-1:
            return plan,['Montage needs one boundary for each adjacent node']
        for i,shot in enumerate(shots):
            ids=shot.get('montage_slots')
            if i:expanded_joins.append(original_joins[i-1])
            if ids:
                if (not isinstance(ids,list) or not 3<=len(ids)<=40 or ids[0]!=shot.get('slot')
                    or len(set(ids))!=len(ids) or shot.get('piece')!='footage' or shot.get('montage_curve') not in EC.CURVES
                    or any(k not in slots or slots[k]['dur']!=1.25 for k in ids)):
                    return plan,['Montage block requires 3–40 distinct selected 1.25-second slots, first matches slot']
                for j,ident in enumerate(ids):
                    if j:expanded_joins.append(dict(picture='cut',why='One continuous accelerating montage',sound='cut',frames=0))
                    child=dict(shot,slot=ident);child.pop('montage_slots',None)
                    if j:
                        for k in ('camera','focal','callback_flashback','speed_ramp','sync_anchor'):child.pop(k,None)
                    expanded.append(child)
            else:expanded.append(shot)
        raw.update(shots=expanded,boundaries=expanded_joins);shots=expanded;plan.update(shots=expanded,boundaries=expanded_joins)
    result, problems=[],[]
    chosen=[]
    adjustments=[]
    for i,shot in enumerate(shots):
        # Structured output uses null for unused piece fields; omit them for the existing renderer.
        s={k:v for k,v in shot.items() if v is not None}
        if isinstance(s.get('rows'),list):
            s['rows']=[{k:v for k,v in row.items() if v is not None} for row in s['rows']]
        if s.get('piece')=='footage':
            for key in ('kicker','pos','label','caption','header','foot','tag','lines','rows'):
                s.pop(key,None)
        ident=s.pop('slot',None)
        if not isinstance(ident,str) or ident not in slots:
            problems.append(f'shot {i}: pick an existing slot ID from the catalog')
        else:
            slot=slots[ident]
            # Preserve the chosen source, duration, use and evidence. A conflicting window
            # remains an editorial error; never substitute a different source.
            overlap=lambda option: any(u['src']==option['src'] and
                option['at']<u['at']+u['dur']-.25 and option['at']+option['dur']>u['at']+.25 for u in chosen)
            if overlap(slot):
                # Shortening within the same chosen start preserves the selected action.
                alternatives=[(k,v) for k,v in slots.items() if v['src']==slot['src']
                    and v['source_use']==slot['source_use'] and abs(v['at']-slot['at'])<.01
                    and v['dur']<slot['dur'] and not overlap(v) and s.get('piece') in v.get('allowed_pieces',[s.get('piece')])]
                if alternatives:
                    new,slot=max(alternatives,key=lambda x:x[1]['dur'])
                    adjustments.append(dict(shot=i,from_slot=ident,to_slot=new,reason='shorten overlapping selected moment'))
                    ident=new
            if s.get('piece') not in slot.get('allowed_pieces',[s.get('piece')]):
                if s.get('piece')=='sticker' and s.get('beat')=='ending' and 'signoff' in slot.get('allowed_pieces',[]):
                    # Preserve the joke and the approved short window, not an
                    # impossible 45-frame tag entrance with no reading time.
                    adjustments.append(dict(shot=i,reason='short approved ending uses readable signoff instead of sticker'))
                    s['piece']='signoff'
                    if s.get('technique')=='sticker_pop_ending':s.pop('technique')
                    if s.get('tag'):
                        s['foot']=' / '.join(x for x in (s.get('foot'),s.pop('tag')) if x)
                elif s.get('piece') in ('tag','reveal') and 'callout' in slot.get('allowed_pieces',[]):
                    # Same picture and copy, generic callout rather than unsupported item-specific graphic.
                    adjustments.append(dict(shot=i,reason='use callout for non-item-specific evidence'))
                    s['piece']='callout'
                    s['label']=s.get('label') or ' '.join(s.get('lines') or [])
                    if not s['label'] or len(s['label'])>42:
                        problems.append(f'shot {i}: generic callout needs concise existing copy')
                else:
                    problems.append(f'shot {i}: piece is not available for this slot')
            chosen.append(slot)
            # Strip only optional literal benchmark tags rather than lose the episode.
            banned={part.strip().lower().rstrip('.') for l in re.findall(r'"([^"]{8,})"',VOICE) for part in l.split(' / ')}
            if s.get('tag','').strip().lower().rstrip('.') in banned:
                s.pop('tag')
                adjustments.append(dict(shot=i,reason='remove copied optional benchmark tag'))
            s.update({k:v for k,v in slots[ident].items() if k in ('src','at','dur','source_use')})
        result.append(s)
    plan['shots']=result
    # The story roles follow selected beats, not a second independent model-generated array.
    if isinstance(plan.get('story'),dict):
        story=plan['story']
        normalize_owner_caption(story,adjustments)
        purposes={b['beat']:b['purpose'] for b in story.get('beats',[]) if isinstance(b,dict)}
        story['shot_roles']=[purposes.get(x.get('beat'),'Reviewed original screen evidence' if x.get('beat')=='screen_evidence' else story.get('setup') if x.get('beat')=='hook' else story.get('ending')) for x in result]
    joins=plan.get('boundaries')
    if isinstance(joins,list) and len(chosen)==len(result) and len(joins)==len(result)-1:
        for i,j in enumerate(joins):
            if not isinstance(j,dict): continue
            mode=j.get('sound')
            available=chosen[i+1].get('audio_before_frames',0) if mode=='lead' else chosen[i].get('audio_after_frames',0) if mode=='tail' else 0
            limit=min(available,round(result[i if mode=='lead' else i+1]['dur']*render.FPS))
            if mode in ('lead','tail') and type(j.get('frames')) is int:
                n=min(j['frames'],limit,30)
                if n<3: n=0
                if n!=j['frames']:
                    adjustments.append(dict(boundary=i,reason='limit to legal original audio handle'))
                j.update(sound=mode if n else 'cut',frames=n)
            elif mode=='cut':
                j['frames']=0
    if adjustments: plan['mechanical_adjustments']=adjustments
    plan.pop('audio_bed',None)
    bed=raw.get('ambience_slot')
    if bed is not None:
        if not isinstance(bed,str) or not slots.get(bed,{}).get('ambience'):
            problems.append('ambience_slot must be a catalog slot explicitly marked ambience_candidate, or null')
        else:
            plan['audio_bed']={k:v for k,v in slots[bed].items() if k in ('src','at','dur','source_use')}
    return plan,problems


def retain_owner_diagnostics(attempts):
    """Rejected plans contain user media context: retain only in the existing Drive review folder."""
    run=os.getenv('GITHUB_RUN_ID','')
    if not (attempts and os.getenv('TF_OWNER_BUNDLE') and os.getenv('GITHUB_ACTIONS')=='true'
            and re.fullmatch(r'\d+',run) and os.getenv('RCLONE_CONFIG')):
        return
    path=Path(os.environ['RUNNER_TEMP'])/f'studio-diagnostics-{run}.json'
    path.write_text(json.dumps(dict(version=1,run_id=run,attempts=attempts),ensure_ascii=False))
    try:
        subprocess.run(['rclone','copyto',str(path),
                        'tf:02_INDEXED_VAULT/_pipeline/review/'+path.name,
                        '--immutable','--checksum','--log-level','ERROR'],
                       check=True,capture_output=True,timeout=60)
        print('Director failure diagnostics saved to Drive',flush=True)
    except Exception as exc:
        print('Director failure diagnostic retention failed: '+type(exc).__name__,flush=True)



def _nonempty(value):
    return isinstance(value,str) and bool(value.strip())


def story_problems(plan, sources, facts="", aliases=None, verified_callbacks=()):
    """Validate the episode contract and the adjacent-cut contract against exact source intervals."""
    problems=[]
    story=plan.get('story')
    shots=plan.get('shots',[])
    if not isinstance(story,dict):
        return ['Return story with series, recipe, profile, setup, turn, payoff, journey and caption']
    for field in ('series','recipe','profile','setup','turn','payoff','journey','caption'):
        if not _nonempty(story.get(field)):
            problems.append('story.'+field+' is required')
    caption=story.get('caption','')
    if not isinstance(caption,str) or len(caption)>2200 or '!' in caption:
        problems.append('Caption must be dry house voice, no exclamation marks, max 2200 characters')
    elif numbers(caption)-numbers(facts):
        problems.append('Caption includes a number not in verified notes/transcript')
    if not isinstance(shots,list):
        return problems+['Return shot list']
    roles=story.get('shot_roles')
    if not isinstance(roles,list) or len(roles)!=len(shots) or not all(_nonempty(v) for v in roles):
        problems.append('Give each shot one narrative role in story.shot_roles, in order')
    boundaries=plan.get('boundaries')
    if not isinstance(boundaries,list) or len(boundaries)!=max(0,len(shots)-1):
        return problems+['One ordered boundary is required for every adjacent shot pair']
    known={s['src']:s for s in sources}
    if aliases is not None:
        import creative_brief as cb
        problems+=cb.story_problems(plan,aliases.keys())
        # A named source in the beat plan must appear in an actual shot carrying it.
        for beat in story.get('beats',[]):
            if isinstance(beat,dict) and beat.get('source') in aliases:
                if not any(x.get('beat')==beat.get('beat') and x.get('src')==aliases[beat['source']] for x in shots):
                    problems.append('Story beat '+str(beat.get('beat'))+' does not use its named evidence source')
        if story.get('callback') and story['callback'].get('story_id') not in verified_callbacks:
            problems.append('No verified callback evidence references supplied; use the series premise and voice without claiming a specific callback')
    for i,join in enumerate(boundaries):
        if not isinstance(join,dict) or not _nonempty(join.get('why')) or join.get('picture') not in EC.PICTURE:
            problems.append(f'Boundary {i+1}: give a cut or match_cut and why the actual pictures connect')
            continue
        sound=join.get('sound')
        frames=join.get('frames')
        if sound=='cut':
            if frames!=0:
                problems.append(f'Boundary {i+1}: cut requires frames 0')
            continue
        if sound not in ('lead','tail') or type(frames) is not int or not 3<=frames<=30:
            problems.append(f'Boundary {i+1}: sound lead/tail requires 3–30 frames')
            continue
        # Incoming source audio before its picture (J), or outgoing audio after its picture (L).
        audio_shot=shots[i+1] if sound=='lead' else shots[i]
        over=shots[i] if sound=='lead' else shots[i+1]
        src=known.get(audio_shot.get('src'),{})
        policy=src.get('policy',{})
        if src.get('kind')!='video' or not src.get('has_audio') or policy.get('subject')=='screen' or not policy:
            problems.append(f'Boundary {i+1}: cannot bridge from screen/still/unverified source audio')
            continue
        span=frames/render.FPS
        at=audio_shot.get('at')
        dur=audio_shot.get('dur')
        if not isinstance(at,(int,float)) or not isinstance(dur,(int,float)) or span>over.get('dur',0):
            problems.append(f'Boundary {i+1}: sound bridge exceeds picture duration')
            continue
        lo,hi=(at-span,at) if sound=='lead' else (at+dur,at+dur+span)
        windows=policy.get('windows') or [dict(start=0,end=src.get('seconds',0),use=policy.get('use'))]
        if lo<0 or hi>src.get('seconds',0)+1e-6 or not any(
                w['use']==audio_shot.get('source_use') and w['start']<=lo+1e-6 and hi<=w['end']+1e-6 for w in windows
        ) or any(lo<c+1 and hi>c for c in policy.get('sensitive_seconds') or []):
            problems.append(f'Boundary {i+1}: sound handle outside exact approved source window; use cut or shorter handle')
    return problems


STORY_CONTRACT = """
Direct the WHOLE episode before deciding shot slots. Return a story object first, then shot list, then boundaries.
story: {series, recipe, profile, setup, turn, payoff, journey, ending, caption,
        beats:[{beat:"exact series beat ID",purpose:"why it matters",source:"source alias",effect:"intended viewer effect"}],
        shot_roles:[one reason per shot], callback:verified historical reference or null}.
Every shot names its story beat using beat:"exact beat ID" (hook first / ending last also allowed).
Use the actual ordered beats for the chosen series; choose a series whose full set fits the source material.
Each named beat must use its actual evidence source. No specific callback without confirmed published reference;
the premise and ongoing journey can still guide the story and humor.
Use the real series and recipe for this material, not a forced joke. The journey is the larger business-story
connection; each shot must make the setup, turn or payoff clearer. Keep the actual user's meaning.
The caption is the companion social copy from this same story, grounded only in owner notes and evidence.
For each shot choose an exact legal slot ID. Use labeled moments and images to select the meaningful action,
not simply the sharpest frame; trim dead ends, keep complete gestures and speech when possible. Never pad
with unrelated clips. Use an intentional hard cut or match cut, not arbitrary effects.
Return boundaries (one per cut in order): [{picture:"cut"|"match_cut",why:"why outgoing and incoming
pictures connect",sound:"cut"|"lead"|"tail",frames:0 or 3-30}].
The slot catalog lists audio_before_frames and audio_after_frames. Never exceed them.
Set top-level ambience_slot to one marked ambience_candidate for quiet natural background sound under the
episode if appropriate, especially during screen evidence; otherwise null. No generated dialogue or commercial
music. The renderer will keep source speech in sync and duck the bed beneath active original sound.
Lead means using the incoming source's approved audio immediately BEFORE its picture; tail means continuing
the outgoing source's approved audio AFTER its picture. Handles must be inside the same labeled source-use
window and outside sensitive seconds (never bridge from a screen). Their length cannot exceed the neighboring
shot. If no legal useful handle, use cut with frames:0; intentional silence is fine. Keep on-camera spoken
phrases natural; favor audio continuity over padding. No requirement to force an effect or a particular thread.
"""



def owner_system():
    """One owner contract: remove the conflicting legacy coordinates and example."""
    system=SYSTEM.replace(VOICE,'').replace(
        '2. Pick ONE treatment that fits what is actually there (hunt, product doc, sale reveal, comedy, BTS...).\n3. Write the plan.',
        '2. Choose the series and its full story arc first; name the source for each beat.\n3. Direct the shots in chronological order after the hook.')
    system=system.replace("pick 'at' from sharpest_moments and avoid blurry_seconds.",'pick a catalog slot based on the action and quality.')
    system=system.replace('A product tag or reveal needs item_specific=true.',
                          'A tag or reveal needs an actual inspection/identification slot or confirmed item evidence; this is not proof of purchase or sale.')
    system=system.replace('Sources of kind "screenshot" (phone screen captures) may not be used as src. Read them for context only.',
                          'Reviewed screen recordings and screenshots are evidence; use a focused crop of actual pixels after the hook.')
    system=system.replace("Video first: at least 70% of the reel's seconds must be from video sources.",
                          "For video-led episodes use at least 70% video time; Still On The Hunt may use mixed archive photos and footage.")
    system=system.replace('every cut lands on a 1.25 s grid (30 frames at 24 fps).',
                          'base slots are on a 1.25 s grid; approved compiled attack and montage edits may move boundaries.')
    system=system.replace('Cuts snap to the 1.25 s grid.','Base slots use a 1.25 s grid; compiler resolves legal musical and montage exceptions.')
    system=system.replace("Each shot's dur is a multiple of 1.25 s (1.25 / 2.5 / 3.75).",
                          'Pick the offered slot length: 1.25s increments, including 5–6.25s for readable multi-row graphics.')
    system=system.replace('Set shot source_use to the exact visible use. If windows are supplied use one matching window, entirely within its times.',
                          'Each shot selects exactly one legal slot; its source use, start and duration are already bound.')
    legacy='Return JSON: {"sources_seen": {...}, "treatment": "...", "why": "...", "shots": [ {"piece": "...", "src": "...",\n"at": 0, "dur": 2.5, ...piece fields} ]}'
    if legacy not in system:
        raise ValueError('Legacy Director output example changed')
    return STORY_CONTRACT+'\n'+system.replace(legacy,'Return only the owner episode schema: story, sources_seen, shots, boundaries, ambience_slot. No legacy treatment/why or raw src/at/dur fields.')


def owner_plan_schema(slots, aliases, callback_ids=()):
    """Constrain required structural fields at the model boundary, not editorial judgment."""
    def obj(fields):
        return dict(type='object',properties=fields,required=list(fields),additionalProperties=False)
    def arr(items):
        return dict(type='array',items=items)
    def enum(values):
        return dict(type='string',enum=list(values))
    def nullable(kind):
        return dict(anyOf=[kind,dict(type='null')])
    string=dict(type='string')
    integer=dict(type='integer')
    number=dict(type='number')
    boolean=dict(type='boolean')
    story=obj({**{k:string for k in ('series','recipe','profile','setup','turn','payoff','journey','ending','caption')},
               'beats':arr(obj({'beat':string,'purpose':string,'source':enum(aliases),
                                'effect':enum(LIBRARY['effects'])})),
               'shot_roles':arr(string),'callback':nullable(obj({
                   'story_id':enum(callback_ids),'reason':string,'thread':nullable(string),
                   'beat':nullable(string),'evidence':arr(string)})) if callback_ids else dict(type='null')})
    row=obj({k:nullable(v) for k,v in dict(label=string,price=string,note=string,
                  struck=boolean,gold=boolean,value=string,frac=number).items()})
    crop=obj({k:integer for k in ('x','y','w','h')})
    shot=obj({'slot':enum(slots),'beat':string,
              'piece':enum([k for k in render.PIECES if k!='chat']+['footage']),
              **{k:nullable(string) for k in ('kicker','pos','label','caption','header','foot','tag')},
              'lines':nullable(arr(string)), 'rows':nullable(arr(row)), 'screen_crop':nullable(crop),
              'camera':nullable(enum(['push','pull'])), 'focal':nullable(arr(number)),
              'speed_ramp':nullable(enum(EC.RAMPS)), 'sync_anchor':nullable(enum(EC.ANCHORS)),
              'montage_curve':nullable(enum(EC.CURVES)), 'montage_slots':nullable(arr(string)), 'callback_flashback':nullable(boolean)})
    boundary=obj({'picture':enum(EC.PICTURE),'why':string,'sync_anchor':nullable(enum(EC.ANCHORS)),
                  'sound':enum(['cut','lead','tail']),'frames':integer})
    return obj({'story':story,'sources_seen':obj({k:string for k in aliases}),
                'shots':arr(shot),'boundaries':arr(boundary),'ambience_slot':nullable(string)})


def constrain_edit_choices(schema,slots):
    # Group by identical legal piece sets: one compact nested union, not one
    # enormous schema per source window. Both the catalog and renderer share
    # the same frame requirements.
    groups={}
    for ident,slot in slots.items():
        pieces=tuple(sorted(slot.get('allowed_pieces',[])))
        if pieces: groups.setdefault(pieces,[]).append(ident)
    shot=schema['properties']['shots']['items']
    def enum(values):return dict(type='string',enum=list(values))
    for key in ('slot','piece'):
        shot['properties'].pop(key);shot['required'].remove(key)
    shot['properties']['selection']={'anyOf':[dict(type='object',
        properties=dict(slot=enum(ids),piece=enum(pieces)),
        required=['slot','piece'],additionalProperties=False) for pieces,ids in groups.items()]}
    shot['properties']['technique']={'anyOf':[enum(EC.SHOT_PIECES),dict(type='null')]}
    shot['required']+=['selection','technique']
    for holder in (shot,schema['properties']['boundaries']['items']):
        holder['properties']['sync_anchor']={'anyOf':[enum(('auto',)+EC.ANCHORS),dict(type='null')]}
    schema['properties']['boundaries']['items']['properties']['picture']=enum(('auto',)+EC.PICTURE)
    return schema


def complete_edit_contract(schema, slots, aliases, sources, story):
    """Compile the locked arc into required edit positions using existing legal slots.

    The witness is only a feasibility check. It is not a cut or model answer:
    each position offers its legal selections and the Director chooses the moment,
    technique, copy and incoming visual/audio boundary. No new AI call.
    """
    from copy import deepcopy
    known={s['src']:s for s in sources}
    order={s['src']:s['capture_order'] for s in sources}
    screen={s['src'] for s in sources if s['policy'].get('subject')=='screen'}
    graphics={'callout','tag','reveal','gag_card','stat','ladder'}
    archive=story['series']=='Still_On_The_Hunt'
    def choices(names, pieces):
        return {k:tuple(p for p in s['allowed_pieces'] if p in pieces)
                for k,s in slots.items() if s['src'] in names and
                pieces.intersection(s['allowed_pieces'])}
    def role(beat,names,pieces,label):
        return dict(beat=beat,choices=choices(names,pieces),label=label)
    physical=set(known)-screen
    body=[]
    for b in story['beats']:
        name=aliases.get(b['source'])
        if name not in known: raise ValueError('Locked beat has no catalogued source')
        pieces={'footage'} if name in screen else graphics|{'footage'}
        node=role(b['beat'],{name},pieces,b['purpose'])
        if archive and b['beat']=='accelerating_distinct_photo_or_find_montage':
            node['choices']={k:('footage',) for k,ps in node['choices'].items()
                             if 'footage' in ps and 'montage' in slots[k].get('techniques',{})}
            node['montage']=True
        body.append((order[name],node))
    if [o for o,_ in body]!=sorted(o for o,_ in body):
        raise ValueError('Locked story sources are not in capture order')
    for name in screen:
        if not any(slots[k]['src']==name for _,r in body for k in r['choices']):
            body.append((order[name],role('screen_evidence',{name},{'footage'},'Reviewed original screen evidence')))
    body.sort(key=lambda x:x[0])
    # The body must convey evidence as well as motion. A real screen is evidence,
    # but when material permits, give the editor a distinct explanatory graphic.
    # Connectors use only the actual chronological gap surrounding a locked beat.
    last=body[-1][0]
    ending=role('ending',{n for n in physical if order[n]>=last},{'signoff','sticker'},story['ending'])
    opening=role('hook',physical,{'hook','title_card'},story['setup'])
    if archive:
        montage_index=next((i for i,(_,r) in enumerate(body) if r.get('montage')),None)
        if montage_index is not None and montage_index+1<len(body):
            start,stop=body[montage_index][0],body[montage_index+1][0]
            reserved={n for n in physical if start<=order[n]<stop}
            opening['choices']={k:ps for k,ps in opening['choices'].items() if slots[k]['src'] not in reserved}
    # Reserve an evidence graphic on a physical named beat if there is no screen.
    if not archive and not screen:
        for _,r in reversed(body):
            filtered={k:tuple(p for p in ps if p in graphics) for k,ps in r['choices'].items() if graphics.intersection(ps)}
            if filtered:
                r['choices']=filtered
                break
        else: raise ValueError('No actual source can present a visible evidence graphic')
    gaps=[]
    for i,(o,r) in enumerate(body):
        hi=body[i+1][0] if i+1<len(body) else max(order.values())
        names={n for n in physical if o<=order[n]<=hi}
        candidates=role(r['beat'],names,graphics if screen and not archive else graphics|{'footage'},
                        'Connect this beat to the next action using actual evidence')
        if candidates['choices'] and not archive: gaps.append((i,candidates))
    # Try adding a meaningful connective/evidence role, then more only if
    # duration/short reviewed windows require it. Do not invent unused footage.
    minimum=6 if archive else 15 if sum(s.get('seconds',0) for s in sources if s['kind']=='video')>=20 else 10
    from itertools import combinations
    import creative_brief as cb
    preferred=cb.brief_for(story['series'])['profile']['preferred_cut_seconds']
    def pacing(k):
        dur=slots[k]['dur']
        return (not preferred['min']<=dur<=preferred['max'],-min(dur,3.75))
    def witness(roles,allow_long=False):
        # The opening may preview a later find, the rest must follow capture order.
        # Search only distinct legal intervals; short-window ending remains valid.
        pools=[sorted(r['choices'],key=lambda k:(pacing(k),order[slots[k]['src']],slots[k]['at']))
               for r in roles]
        if not allow_long:pools=[[k for k in pool if slots[k]['dur']<=3.75] for pool in pools]
        if any(not pool for pool in pools):return None
        max_tail=[0]*(len(pools)+1)
        for i in range(len(pools)-1,-1,-1):max_tail[i]=max_tail[i+1]+max(slots[k]['dur'] for k in pools[i])
        attempts=0
        def visit(i,path,total):
            nonlocal attempts
            attempts+=1
            if attempts>40000 or total+max_tail[i]<minimum or total>30:return None
            if i==len(pools):
                if total<minimum:return None
                video=sum(slots[k]['dur'] for k in path if known[slots[k]['src']]['kind']=='video')
                lengths={}
                for k in path:
                    s=slots[k]
                    if known[s['src']]['kind']=='video':lengths[s['src']]=lengths.get(s['src'],0)+s['dur']
                if not archive and (video<.7*total or len(lengths)<2 or max(lengths.values())>video*.6+.001):return None
                return path
            for k in pools[i]:
                s=slots[k];o=order[s['src']]
                if i>1 and o<order[slots[path[-1]]['src']]:continue
                if any(s['src']==slots[j]['src'] and s['at']<slots[j]['at']+slots[j]['dur']-.25
                       and s['at']+s['dur']>slots[j]['at']+.25 for j in path):continue
                if i>1 and s['src']==slots[path[-1]]['src'] and s['at']<slots[path[-1]]['at']:continue
                result=visit(i+1,path+[k],total+s['dur'])
                if result:return result
            return None
        return visit(0,[],0)
    chosen=None
    # Prefer one connective role (also supplies graphic evidence on screen-led
    # stories). Increase count only when the real windows cannot make a full cut.
    for count in range(0 if archive else 1,min(len(gaps),max(0,10-len(body)))+1):
        for combination in combinations(gaps,count):
            extra=dict(combination)
            roles=[opening]+[r for i,(_,node) in enumerate(body) for r in ([node,extra[i]] if i in extra else [node])]+[ending]
            if len(roles)<5 and not archive:continue
            path=witness(roles) or witness(roles,allow_long=True)
            if path:chosen=(roles,path);break
        if chosen:break
    if not chosen:
        roles=[opening]+[r for _,r in body]+[ending]
        path=(witness(roles) or witness(roles,allow_long=True)) if len(roles)>=4 else None
        if not path:raise ValueError('No complete non-overlapping edit fits the approved source windows and story beats')
        chosen=(roles,path)
    roles,path=chosen
    # Length budgets derive from real feasible source windows. Restrict each
    # role to its own chronological, non-overlapping envelope; keep alternate
    # source moments and pieces, never replace the Director's selection.
    def position(s):return (order[s['src']],s['at'])
    def end(s):return (order[s['src']],s['at']+s['dur'])
    base_shot=deepcopy(schema['properties']['shots']['items'])
    boundary=deepcopy(schema['properties']['boundaries']['items'])
    base_shot['properties'].pop('beat');base_shot['required'].remove('beat')
    base_shot['properties'].pop('selection');base_shot['required'].remove('selection')
    # Share the common controls instead of multiplying structured schema fields.
    schema['$defs']={'shot_details':base_shot,'incoming_boundary':boundary}
    schema['properties'].pop('shots');schema['required'].remove('shots')
    schema['properties'].pop('boundaries');schema['required'].remove('boundaries')
    fields={};layout=[];pools=[]
    # Duration is a budget, not a prescribed cut length. Distribute available
    # slack toward the existing profile's preferred pacing; leave actual timing
    # to the Director within proven aggregate bounds.
    slack=sum(slots[k]['dur'] for k in path)-minimum
    lower=[slots[k]['dur'] for k in path]
    while slack>=1.25:
        changed=False
        for i,r in enumerate(roles):
            if slack<1.25:break
            shorter=lower[i]-1.25
            if shorter>=max(1.25,preferred['min']-.25) and any(slots[k]['dur']==shorter for k in r['choices']):
                lower[i]=shorter;slack-=1.25;changed=True
        if not changed:break
    upper=[slots[k]['dur'] for k in path]
    headroom=30-sum(upper)
    # Preserve the existing renderer's longer readable ladder/stat windows.
    for i,r in enumerate(roles):
        options=sorted({slots[k]['dur'] for k,ps in r['choices'].items()
                        if {'ladder','stat'}.intersection(ps) and slots[k]['dur']>upper[i]},reverse=True)
        for length in options:
            if length-upper[i]<=headroom:
                headroom-=length-upper[i];upper[i]=length;break
    for i,(r,k) in enumerate(zip(roles,path)):
        anchor=slots[k]
        def within(s):
            if not lower[i]<=s['dur']<=upper[i]:return False
            # An opener can preview any legal source, but may not consume an
            # interval reserved by the later story. Body envelopes use the
            # midpoints between feasible neighboring windows on the same source.
            for j,key in enumerate(path):
                if j==i:continue
                other=slots[key]
                if j==0 or i==0:
                    if s['src']==other['src'] and s['at']<other['at']+other['dur']-.25 and s['at']+s['dur']>other['at']+.25:return False
                elif j==i-1:
                    if position(s)<end(other):return False
                elif j==i+1:
                    if end(s)>position(other):return False
            return True
        offered={sid:ps for sid,ps in r['choices'].items() if within(slots[sid])}
        offered[k]=r['choices'][k]
        pools.append(offered)
    # The alternative choices must be jointly feasible, not merely individually
    # feasible against one witness. Remove conflicting alternatives, never an
    # anchor. This also prevents overlap-driven duration loss in the binder.
    def conflict(i,a,j,b):
        left,right=slots[a],slots[b]
        if i and order[left['src']]>order[right['src']]:return True
        return left['src']==right['src'] and left['at']<right['at']+right['dur']-.25 and left['at']+left['dur']>right['at']+.25
    for i in range(len(roles)):
        for j in range(i+1,len(roles)):
            for a in list(pools[i]):
                if a not in pools[i]:continue
                for b in list(pools[j]):
                    if not conflict(i,a,j,b):continue
                    if a==path[i] or (b!=path[j] and len(pools[j])>=len(pools[i])):
                        if b!=path[j]:pools[j].pop(b,None)
                    elif a!=path[i]:
                        pools[i].pop(a,None);break
    # Bind the technique to the selected source AND renderer piece. Intrinsic
    # graphics may choose null; screen crops always choose the actual crop technique.
    base_shot['properties'].pop('technique');base_shot['required'].remove('technique')
    for i,(r,k,offered) in enumerate(zip(roles,path,pools)):
        anchor=slots[k];groups={}
        for sid,ps in offered.items():
            for piece in ps:
                tech=tuple(sorted(t for t,parts in slots[sid].get('techniques',{}).items() if piece in parts))
                groups.setdefault((piece,tech,slots[sid]['src'] in screen),[]).append(sid)
        variants=[]
        for (piece,tech,is_screen),ids in groups.items():
            tech_schema={'type':'string','enum':list(tech)} if is_screen else (
                {'anyOf':[{'type':'string','enum':list(tech)},{'type':'null'}]} if tech else {'type':'null'})
            variants.append(dict(type='object',properties={
                'slot':{'type':'string','enum':ids},'piece':{'type':'string','enum':[piece]},'technique':tech_schema},
                required=['slot','piece','technique'],additionalProperties=False))
        props={'selection':{'anyOf':variants},'details':{'$ref':'#/$defs/shot_details'}}
        if i:props['incoming']={'$ref':'#/$defs/incoming_boundary'}
        montage_ids=[]
        if r.get('montage'):
            # The first selected slot belongs to the locked beat. The remaining
            # montage choices come only from its chronological archive interval,
            # never from clips reserved for another required story position.
            for sid,slot in slots.items():
                if slot['dur']!=1.25 or 'montage' not in slot.get('techniques',{}):continue
                if not order[anchor['src']]<=order[slot['src']]<=order[slots[path[i+1]]['src']]:continue
                if any(conflict(j,k2,i,sid) if j<i else conflict(i,sid,j,k2)
                       for j,pool in enumerate(pools) if j!=i for k2 in pool):continue
                montage_ids.append(sid)
            if len({slots[sid]['src'] for sid in montage_ids})<3:
                raise ValueError('Archive acceleration lacks three distinct available original sources')
            md=deepcopy(base_shot)
            md['properties']['montage_slots']={'type':'array','items':{'type':'string','enum':montage_ids}}
            md['properties']['montage_curve']={'type':'string','enum':list(EC.CURVES)}
            schema['$defs']['montage_details']=md
            props['details']={'$ref':'#/$defs/montage_details'}
        if i and (r.get('montage') or roles[i-1].get('montage')):
            cut_boundary=deepcopy(boundary)
            cut_boundary['properties']['sound']={'type':'string','enum':['cut']}
            cut_boundary['properties']['frames']={'type':'integer','enum':[0]}
            schema['$defs']['montage_boundary']=cut_boundary
            props['incoming']={'$ref':'#/$defs/montage_boundary'}
        field='opening' if i==0 else 'ending' if i==len(roles)-1 else f'body_{i:02d}'
        fields[field]=dict(type='object',properties=props,required=list(props),additionalProperties=False)
        layout.append(dict(field=field,beat=r['beat'],purpose=r['label'],duration=lower[i],max_duration=upper[i],choices=offered,montage=r.get('montage',False),montage_ids=montage_ids))
    schema['properties']['timeline']=dict(type='object',properties=fields,required=list(fields),additionalProperties=False)
    schema['required'].append('timeline')
    return layout


def unpack_complete_edit(cut, layout, slots):
    """Bind each required narrative position to its actual selection and incoming join."""
    if not isinstance(cut,dict) or not isinstance(cut.get('timeline'),dict):
        raise ValueError('Edit must include the complete locked timeline')
    timeline=cut['timeline']
    if set(timeline)!={r['field'] for r in layout}:
        raise ValueError('Edit omitted a required narrative position or added an unplanned position')
    shots=[];joins=[]
    for i,r in enumerate(layout):
        node=timeline[r['field']];sel=node.get('selection',{})
        if sel.get('piece') not in r['choices'].get(sel.get('slot'),()):
            raise ValueError('Edit selected evidence/piece outside its locked narrative position')
        details=dict(node.get('details',{}))
        tech=sel.get('technique')
        if tech is not None and sel['piece'] not in slots[sel['slot']].get('techniques',{}).get(tech,[]):
            raise ValueError('Selected technique cannot execute on this source/piece')
        if r.get('montage'):
            ids=details.get('montage_slots')
            if not isinstance(ids,list) or not 3<=len(ids)<=40 or ids[0]!=sel['slot'] or any(k not in r['montage_ids'] for k in ids) or len({slots[k]['src'] for k in ids})!=len(ids):
                raise ValueError('Archive acceleration beat needs distinct ordered original montage selections')
        if i:joins.append(node['incoming'])
        shots.append(dict(details,selection=sel,beat=r['beat']))
    return dict({k:v for k,v in cut.items() if k!='timeline'},shots=shots,boundaries=joins)


def direct_owner_episode(msgs, sources, facts, sharp, owner_choices, media=None):
    """Exactly two model decisions: story/evidence first, then the actual cut. Reuse the
    present Bible, recipe and validated slot catalog; no new queue or template. """
    import creative_brief as cb
    slots,aliases=owner_choices
    callbacks=[];history=[]
    if media is not None and os.environ.get('TF_OWNER_BUNDLE'):
        from workspace import available_callbacks
        query=facts+' '+ ' '.join(str(x.get('description',''))+' '+str(x.get('objects',[])) for x in sources)
        callbacks=available_callbacks(query,history_out=history)
    offered={c['story_id']:c for c in callbacks}
    history_part=dict(type='text',text='CONFIRMED PUBLISHED CALLBACKS (no drafts): '+json.dumps([
        {k:c.get(k) for k in ('story_id','series','summary','published_at','beats')} for c in callbacks])+
        '. Optional historical callback: use only offered story_id, explain genuine connection; thread may name an offered running thread; beat/evidence must be null/empty unless actual current evidence establishes them. Never assert past prices from memory.')
    techniques={t['id']:t['effects'] for t in cb.full()['techniques'] if t['renderable']}
    source_effects={}
    for alias,name in aliases.items():
        matches=[t for slot in slots.values() if slot['src']==name for t in slot.get('techniques',{})]
        if any(t!='message_crop' for t in matches):
            matches+=list(EC.BOUNDARY_TECHNIQUES)+['music_bed_96bpm','house_grade']
        source_effects[alias]=sorted({e for t in matches for e in techniques.get(t,[])})
    thread_history=[dict(beat=c.get('receipt',{}).get('creative',{}).get('thread',{}).get('beat'),
                         published_at=c.get('published_at')) for c in history]
    history_part['text']+=' Published running-thread beats from the same verified receipt scan: '+json.dumps(thread_history)
    capability_part=dict(type='text',text=EC.GUIDANCE+'\nEXECUTABLE VIEWER EFFECTS BY SOURCE: '+json.dumps(source_effects)+
        '. The selected beat effect must be achievable by the named source; use continuity for connected plain footage. '
        'For editing, choose selection.slot, selection.piece and selection.technique together; use null only for plain connective footage. '
        'Auto sync/picture allows the compiler to apply the actual music and selected profile rather than require an effect.')
    full_schema=owner_plan_schema(slots,aliases,offered)
    story=full_schema['properties']['story']
    story['properties'].pop('shot_roles')
    story['required'].remove('shot_roles')
    # Restrict the first call to effects attainable with actual source windows.
    # Group aliases with identical capabilities to keep the response schema compact.
    groups={}
    for alias,effects in source_effects.items():
        choices=tuple(sorted(set(effects)|{'continuity','place'}))
        groups.setdefault(choices,[]).append(alias)
    original_beat=story['properties']['beats']['items']
    story['properties']['beats']['items']={'anyOf':[
        dict(original_beat,properties=dict(original_beat['properties'],
             source={'type':'string','enum':names},effect={'type':'string','enum':list(effects)}))
        for effects,names in groups.items()]}
    story['properties']['series']={'type':'string','enum':list(cb.BIBLE['series'])}
    story['properties']['recipe']={'type':'string','enum':list(cb.LIBRARY['episode_recipes'])}
    # The series establishes its profile. Do not ask the model to guess this metadata.
    story['properties'].pop('profile');story['required'].remove('profile')
    # The conversation-derived thread requirements already exist in the Bible.
    # Obtain exact supporting excerpts in the same first story call; the shared
    # continuity chooser validates them against actual owner/indexed evidence.
    evidence_keys=sorted({k for t in cb.full()['threads'] for b in t['beats'] for k in b['requires']})
    story['properties']['thread_evidence']={'type':'array','items':{'type':'object',
        'properties':{'key':{'type':'string','enum':evidence_keys},
                      'source':{'type':'string','enum':['owner_notes']+list(aliases)},
                      'quote':{'type':'string'}},'required':['key','source','quote'],'additionalProperties':False}}
    story['required'].append('thread_evidence')
    first_schema=dict(type='object',additionalProperties=False,required=['story','sources_seen'],
                      properties={'story':story,'sources_seen':full_schema['properties']['sources_seen']})
    story_prompt=[
        dict(role='system',content='You are the story Director. Decide ONE episode, not a shot list. '
             'Use the owner note and observed footage as truth. Choose the most specific series whose complete beats are evidenced. '
             'Never switch a verified dollar amount to fit a different series; if the note describes an exact $20 sale reinvested in a hunt, '
             'Twenty_Dollar_Come_Up fits, not Forty_Dollars_Entered_Chat. An unfinished flip is an honest cliffhanger. '
             'Plan every prescribed series beat in order with the exact evidence alias, purpose and primary viewer effect from the shared effect map. Never invent transactions or past posts. '
             'Use the source catalog, including the original screen evidence, to tell one continuous story. '
             'For thread_evidence, identify only required running-thread evidence keys supported by exact verbatim owner notes or the indexed source descriptions; otherwise return an empty array. Never use your own sources_seen summary as proof. '
             'Write original dry copy; no recycled benchmark phrasing.'),
        dict(role='user',content=msgs[1]['content']+[dict(type='text',text=cb.as_prompt(cb.full())),history_part,capability_part])]
    # The first call sees the real source catalog/frames and the whole creative brief.
    raw=ai(story_prompt,schema=first_schema)
    locked=raw['story']
    selected=cb.brief_for(locked['series'])
    locked['profile']=selected['profile']['name']
    if selected['series']['recipe']:
        locked['recipe']=selected['series']['recipe']
    errors=cb.check_story(locked,selected)
    callback=locked.get('callback')
    if callback and (not isinstance(callback,dict) or callback.get('story_id') not in offered
                     or not str(callback.get('reason','')).strip()):
        errors.append('Use only a confirmed published callback with a real narrative reason')
    if callback and any(callback.get(k) for k in ('beat','evidence')):
        # Prior receipt verifies prior publication, not newly asserted current joke evidence.
        errors.append('Historical callback cannot supply unverified beat evidence; use null/empty')
    for b in locked['beats']:
        if b.get('effect') not in LIBRARY['effects']:
            errors.append('Every locked story beat must name one existing viewer effect')
    if locked['series']=='Forty_Dollars_Entered_Chat' and '40' not in numbers(facts):
        errors.append('The forty-dollar series requires evidence of forty dollars')
    if sum(x['kind']=='video' for x in sources)<2 and locked['series']!='Still_On_The_Hunt':
        errors.append('Photo-led story requires archive montage series')
    if errors:
        retain_owner_diagnostics([dict(attempt=1,raw=raw,errors=errors)])
        print('Director story rejected before editing: '+str(len(errors))+' problems',flush=True)
        return None
    locked['thread_direction']=cb.resolve_thread(locked,facts,sources,aliases,os.environ.get('TF_OWNER_BUNDLE'),history or callbacks)
    edit_schema=owner_plan_schema(slots,aliases,offered)
    for key in ('story','sources_seen'):
        edit_schema['properties'].pop(key);edit_schema['required'].remove(key)
    constrain_edit_choices(edit_schema,slots)
    edit_schema['properties']['caption']={'type':'string'}
    edit_schema['required'].append('caption')
    try:
        layout=complete_edit_contract(edit_schema,slots,aliases,sources,locked)
    except ValueError as exc:
        retain_owner_diagnostics([dict(attempt=1,raw=raw,errors=[str(exc)])])
        print('Director edit preflight held: '+str(exc),flush=True)
        return None
    # Stage the exact approved music BEFORE the editing decision. Both the editor
    # and renderer use the same source and permitted start offset.
    music=None
    music_parts=[]
    if media is not None and os.environ.get('TF_OWNER_BUNDLE'):
        from workspace import stage_owner_music, music_edit_cues
        music=stage_owner_music(media,locked['profile'],os.environ['TF_OWNER_BUNDLE'])
        if music:
            cues=music_edit_cues(Path(media)/music['src'])
            music['timing']=cues
            edit_schema['properties']['music_start_frame']={'type':'integer','enum':cues['start_frames']}
            edit_schema['required'].append('music_start_frame')
            music_parts=[dict(type='text',text='ACTUAL APPROVED MUSIC FOR THIS EDIT: '+
                json.dumps(dict(title=music['title'],artist=music['artist'],**cues))+
                '. Attack frames are absolute in the recording at 24 fps. Choose music_start_frame from start_frames. '
                'Offset attack frames by your chosen music_start_frame; place emphasis near real attacks where the legal picture grid allows. Do not assume 96 BPM or claim exact beat sync.')]
    # The second call gets both the actual source frames and the two existing visual
    # gold standards, explicitly marked as references (not selectable source assets).
    visual_references=[]
    for path in BENCH_SHEETS:
        visual_references.extend([
            dict(type='text',text='HOUSE VISUAL BENCHMARK (reference only, not source footage): '+Path(path).stem),
            img_part(path, 'high')])
    second=[dict(role='system',content=owner_system().replace(STORY_CONTRACT,'').replace(
        'Return only the owner episode schema: story, sources_seen, shots, boundaries, ambience_slot. No legacy treatment/why or raw src/at/dur fields.','Return the supplied edit schema; no raw src/at/dur fields.')+
        '\nEDIT STEP: The story is locked. Return the supplied edit schema (including music_start_frame if offered). '
        'Use at least 15 seconds and preferably 7–12 connected shots. Make the causal progression legible: '
        'real messages, action and payoff connect to each other. Each locked beat must use its named source. '
        'Every intentional screen source must appear after the house hook. Use each selected interval once. '
        'Use allowed_pieces for the exact slot, not just the source. Choose camera push/pull and focal [x,y] in 0–1 source coordinates where they improve framing; use null for screen crops. '
        'Choose the effect-linked technique and actual renderer piece that expresses each locked story beat; favor meaningful action and natural sound over repeated angles. '
        'Apply the selected brief and actual benchmark sheets as editing direction: use the existing renderer pieces '
        'and measured cue frames for the story-specific visual setup, evidence, explanatory graphics, turn and payoff. '
        'Choose meaningful moments from the source frames; do not pad with pavement or incidental transit. '
        'Reference images demonstrate composition, type hierarchy and visual sequencing; they are never source footage. '
        'Write the companion caption from the locked factual arc and any resolved thread_direction; if none is evidenced, use the series premise without claiming an event. '
        'Do not copy benchmark text. For the ending use fresh language. One incoming boundary per required position after the opening, based on the actual visual or sound connection.'),
        dict(role='user',content=msgs[1]['content']+visual_references+music_parts+[history_part,capability_part]+[dict(type='text',text='LOCKED STORY (do not rewrite): '+json.dumps(locked,ensure_ascii=False)+'\n'+cb.as_prompt(selected))])]
    # The second request carries the actual binding between viewer effect, selected
    # story evidence and eligible executable techniques, not just a library dump.
    beat_options={}
    for b in locked['beats']:
        options={}
        for ident,slot in slots.items():
            if slot['src']!=aliases.get(b['source']):continue
            usable=[t for t in slot.get('techniques',{}) if b['effect'] in techniques.get(t,[])]
            if usable:
                rhythm=selected['profile']['preferred_cut_seconds']
                options[ident]=dict(techniques=usable,preferred_length=rhythm['min']<=slot['dur']<=rhythm['max'])
        beat_options[b['beat']]=options
    second[1]['content'].append(dict(type='text',text='LOCKED BEAT -> EXACT SOURCE SLOT -> EXECUTABLE EFFECT TECHNIQUE: '+json.dumps(beat_options)+
        '. These are the matching choices for each named evidence beat, not extra story requirements. '
        'Choose one when it serves the action; other cuts can connect the beats. Do not put a graphic on evidence that does not support it.'))
    second[1]['content'].append(dict(type='text',text='REQUIRED EDIT POSITIONS IN PLAYBACK ORDER: '+json.dumps([
        {k:v for k,v in r.items() if k not in ('choices','montage_ids')} for r in layout])+
        '. Each position has legal slot/piece choices in the response schema and one incoming boundary except opening. '
        'Use its purpose to choose the actual moment, meaningful graphic copy, action, camera and sound. Do not omit positions.'))
    raw_cut=ai(second,schema=edit_schema)
    try:
        cut=unpack_complete_edit(raw_cut,layout,slots)
    except (KeyError,TypeError,ValueError) as exc:
        retain_owner_diagnostics([dict(attempt=1,raw=raw),dict(attempt=2,raw=raw_cut,errors=[str(exc)])])
        return None
    if music:
        offset=cut.get('music_start_frame')
        if type(offset) is not int or offset not in music['timing']['start_frames']:
            retain_owner_diagnostics([dict(attempt=1,raw=raw),dict(attempt=2,raw=cut,errors=['Choose an offered music start frame'])])
            return None
        music['at']=offset/render.FPS
        music['profile_gain_db']=selected['profile']['parameters']['quiet_bed_db']
    # Final caption comes from the same resolved creative direction as the edit.
    final_caption=cut.pop('caption',None)
    if final_caption is not None:locked['caption']=final_caption
    combined=dict(cut,story=locked,sources_seen=raw['sources_seen'])
    plan,problems=bind_owner_slots(combined,slots,aliases)
    soft={tuple(s[k] for k in ('src','at','dur','source_use')) for s in slots.values() if s.get('soft')}
    if not problems:
        plan=EC.editorial_intent(plan,sources,selected,music)
        problems=validate(plan,sources,facts,sharp,owner_bundle=True,owner_soft_slots=soft)
        problems+=story_problems(plan,sources,facts,aliases,offered)
    if not problems:
        soft_original=[x['src'] for x in plan['shots'] if tuple(x[k] for k in ('src','at','dur','source_use')) in soft]
        by_name={x['src']:x for x in sources}
        for shot in plan['shots']:
            if shot.get('montage_curve'):
                moments=[m for m in source_moments(by_name[shot['src']]) if m['start']<shot['at']+shot['dur'] and m['end']>shot['at']]
                if moments:
                    m=max(moments,key=lambda m:min(m['end'],shot['at']+shot['dur'])-max(m['start'],shot['at']))
                    shot['moment_center']=(max(m['start'],shot['at'])+min(m['end'],shot['at']+shot['dur']))/2
        plan,problems=EC.compile_plan(plan,sources,music)
        selected_flashbacks=[s for s in plan['shots'] if s.get('callback_flashback')]
        if callback:
            if len(selected_flashbacks)!=1 or selected_flashbacks[0]['piece']!='footage' or selected_flashbacks[0]['dur']<2.5 or not EC.eligible(selected_flashbacks[0],by_name.get(selected_flashbacks[0]['src'])):
                problems.append('Historical callback needs one eligible footage shot of at least 2.5 seconds')
            elif not problems:
                try:
                    from workspace import stage_callback
                    selected_flashbacks[0]['callback_media']=stage_callback(offered[callback['story_id']],media)
                except (OSError,ValueError,KeyError,subprocess.SubprocessError):
                    # Missing original after selection: no fabricated historical assertion.
                    selected_flashbacks[0].pop('callback_flashback',None)
                    plan['callback_status']='confirmed publication; original unavailable, standard cut'
        elif selected_flashbacks:problems.append('No selected confirmed historical callback')
    print(f'Director locked story and cut: {len(problems)} validation problems',flush=True)
    if problems:
        retain_owner_diagnostics([dict(attempt=1,raw=raw),dict(attempt=2,raw=raw_cut,bound=combined,validated=plan,errors=problems)])
        return None
    plan['edit_contract']=[dict(field=r['field'],beat=r['beat'],min_seconds=r['duration'],
                                max_seconds=r['max_duration'],offered_slots=len(r['choices'])) for r in layout]
    plan['quality_review']=soft_original
    if music:
        plan['music']=music
        plan['music_status']='approved source verified; timing supplied before edit'
        plan.pop('audio_bed',None)
    elif media is not None:
        plan['music_status']='approved music unavailable; original sound only'
    return plan


def plan_until_valid(msgs, sources, facts, sharp, tries=2, owner_choices=None, brief=None):
    soft={tuple(s[k] for k in ('src','at','dur','source_use')) for s in owner_choices[0].values()
          if s.get('soft')} if owner_choices else set()
    diagnostics=[]
    schema=owner_plan_schema(*owner_choices) if owner_choices else None
    for attempt in range(tries):
        try:
            raw = ai(msgs,schema=schema) if schema else ai(msgs)
        except Exception:
            retain_owner_diagnostics(diagnostics)
            raise
        alternate=bool(os.environ.get('TF_DRAFT_PLAN'))
        plan,probs=bind_owner_slots(raw,*owner_choices) if owner_choices else (raw,[])
        if not probs:
            try:
                probs=validate(plan,sources,facts,sharp,activity_only=alternate,
                               owner_bundle=bool(os.environ.get('TF_OWNER_BUNDLE')),owner_soft_slots=soft)
                if owner_choices:
                    probs+=story_problems(plan,sources,facts,aliases=owner_choices[1])
            except (TypeError,ValueError,KeyError,AttributeError) as exc:
                if not owner_choices:
                    raise
                probs=['Plan field type or missing field: '+type(exc).__name__]
        if alternate:
            shots=plan.get('shots',[])
            if any('captions' in x or x.get('piece') not in
                   ('hook','footage','callout','gag_card','sticker','signoff') or not x.get('src')
                   for x in shots):
                probs.append('Keep activity-only pieces on original video and leave speech to verified cues.')
            if not 15<=sum(x.get('dur',0) for x in shots)<=30:
                probs.append('Keep the alternate within the house runtime.')
        print(f'Director plan attempt {attempt+1}: {len(probs)} validation problems', flush=True)
        msgs.append(dict(role='assistant', content=json.dumps(raw)))
        if not probs:
            if owner_choices:
                plan['quality_review']=[x['src'] for x in plan['shots'] if
                    tuple(x[k] for k in ('src','at','dur','source_use')) in soft]
            return plan
        if owner_choices:
            diagnostics.append(dict(attempt=attempt+1,raw=raw,validated=plan,errors=probs))
        msgs.append(dict(role='user', content='Fix these problems and return the whole plan again: ' + '; '.join(probs)))
    retain_owner_diagnostics(diagnostics)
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
    clock = time.monotonic()
    sources, sheets, words, sharp = survey(media, work, studio_labels())
    print(f'Director survey completed in {time.monotonic()-clock:.1f}s', flush=True)
    owner_bundle=bool(os.environ.get('TF_OWNER_BUNDLE'))
    if sum(src['kind']=='video' for src in sources)<2 and not (owner_bundle and len(sources)>=4):
        raise SystemExit('Waiting for distinct labeled footage')
    if owner_bundle:
        expected=list(json.loads(Path('studio-inputs.json').read_text()))
        if [s['src'] for s in sources]!=expected:
            raise SystemExit('Selected source could not be surveyed; hold the entire story')
        report=json.loads(Path(os.environ['TF_OWNER_CONTEXT']).read_text())
        if set(report)!={src['digest'] for src in sources}:
            raise SystemExit('Selected source report does not match staged originals')
        for src in sources:
            # No Drive identifiers are needed by the model.
            src['analyzed_report']={k:v for k,v in report[src['digest']].items() if k not in ('id','md5','source_scope','stage_label','speech_approval')}
    facts = notes + '\n' + '\n'.join(words)
    owner_choices = None
    source_view=sources
    if owner_bundle:
        slots,aliases,source_view=owner_slot_catalog(sources,sharp)
        owner_choices=(slots,aliases)
    user = [dict(type='text', text=f"Jay's notes: {notes or '(none)'}\nSources: {json.dumps(source_view)}\n"
                 "Transcript:\n" + ('\n'.join(words) or '(no speech)') +
                 "\nImages: stamped contact sheets for each video, then stills/screenshots.")]
    if owner_bundle:
        user.append(dict(type='text',text='OWNER-CONFIRMED STORY: The note and the ordered selection define one intentional narrative. The sources above are in camera capture order and the images below correspond exactly to that order. Give every source a literal account in sources_seen keyed by its short source alias. Start with one distinctive Thrifty Flippaz branded hook establishing the situation; from shot 2 through the ending, source aliases must be nondecreasing in capture order. The signoff cannot jump back to an earlier clip. Use a later source for the ending even if the hook previews the payoff. Follow setup, dialogue/action, turn and payoff. Use the actual original visual evidence and verified source speech. Unattributed speech context helps identify where talking happens but is not a verified claim or caption; preserve natural complete spoken phrases where they fit; never replace the story with generic shopping footage. Apply the benchmark motion graphics as editorial beats (not decorative fillers). Choose the recipe that fits the whole narrative. Use the footage piece for focused POV: cut to real message bubbles and typing or relevant sales figures using screen_crop inside the permitted window after the opening. Crop away unrelated UI and sensitive identifiers. Every uploaded source is eligible editorial material; source review is only a display boundary, not a privacy classification or requested cut. Do not open on a chat screen or invent dialogue or transactions.'))
    else:
        sheets.sort(key=lambda p: not p.endswith('.sheet.jpg'))
    user += [img_part(p) for p in (sheets if owner_bundle else sheets[:10])]
    original=os.environ.get('TF_DRAFT_PLAN')
    if original:
        base=json.loads(Path(original).read_text())
        user.append(dict(type='text',text='Alternate of this rules cut. Keep its story and evidence. '+
                         json.dumps(base,ensure_ascii=False)))
    system=SYSTEM
    if owner_choices:
        system=owner_system()

        system+="\nThe shared brief governs current identity and treatment; the benchmark voice lines above are reference examples only, never reusable copy."
        
    msgs = [dict(role='system', content=system), dict(role='user', content=user)]
    plan = direct_owner_episode(msgs,sources,facts,sharp,owner_choices,media=media) if owner_choices else plan_until_valid(msgs,sources,facts,sharp)
    if not plan:
        raise SystemExit('director could not produce a valid plan')
    plan = apply_motion(plan, motion)
    if owner_choices:
        from creative_brief import brief_for
        brief=brief_for(plan['story']['series'])
        # Private sealed plan records precisely which shared direction was supplied.
        plan['creative_brief']=brief
        plan['creative_brief_sha256']=hashlib.sha256(json.dumps(brief,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    reel = os.path.join(out, 'reel.mp4')
    # Preserve the first valid plan. Owner review is the actual delivered MP4,
    # not another paid review/rewrite loop which can discard a successful render.
    json.dump(plan, open(os.path.join(out, 'plan.json'), 'w'), indent=1)
    clock = time.monotonic()
    render_plan(plan, media, reel)
    # Render preparation adds actual source captions, screen crops and audio decisions.
    # Seal the same plan that was sent to the renderer, never the pre-render draft.
    json.dump(plan, open(os.path.join(out, 'plan.json'), 'w'), indent=1)
    print(f'Director render completed in {time.monotonic()-clock:.1f}s', flush=True)
    reviews = []
    # Legacy non-bundle requests may receive one advisory benchmark review, never a paid rewrite.
    if not owner_bundle:
        try:
            sheet = shot_ends(reel, plan, work)
            reviews.append(ai([dict(role='system', content=REVIEW),
                dict(role='user', content=[dict(type='text', text='Plan: '+json.dumps(plan['shots'])),
                    img_part(sheet)] + [img_part(b,'low') for b in BENCH_SHEETS])]))
        except Exception as exc:
            print('Director advisory review deferred: '+type(exc).__name__, flush=True)
    json.dump(dict(model=MODEL, reviews=reviews, status='awaiting_owner_review'),
              open(os.path.join(out, 'review.json'), 'w'), indent=1)
    print('done', reel, 'model', MODEL)


if __name__ == '__main__':
    from video_api import Hold
    try:
        main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else '')
    except Hold as exc:
        category = str(exc) if str(exc) in ('deferred: openai budget', 'Studio model request failed', 'unpriced Studio model') else 'pipeline hold'
        print('Director hold: '+category, flush=True)
        sys.exit(1)


