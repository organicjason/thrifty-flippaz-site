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
import evidence
import source_access
import suitability
import diagnostics
from diagnostics import Problem
import motion as MO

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
    max_tokens = 8192 if schema and 'shots' in schema.get('properties',{}) and 'story' not in schema.get('properties',{}) else 4096
    body = dict(model=model, messages=messages, max_tokens=max_tokens)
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
    with reserve_studio(model, output_tokens=max_tokens) as reservation:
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
        def no_tasks(value):
            if isinstance(value, dict):
                for key, child in value.items():
                    if re.sub(r'[^a-z]', '', key.lower()) in {'nextsteps','followup','followups','tasks','todo','todos','remainingwork','queue'}:
                        raise ValueError('Forbidden self-assigned task field')
                    no_tasks(child)
            elif isinstance(value, list):
                for child in value: no_tasks(child)
        no_tasks(result)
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
    verified=os.environ.get('TF_VERIFIED_STAGE')=='1'
    staged=json.loads(mapping.read_text()) if verified else None
    if verified:
        from source_analysis import load_manifest, director_summary, sheet_bytes
        analyzed=load_manifest('studio-analysis.json',staged)
        indexed=json.loads(Path('studio-index-context.json').read_bytes())
        entities=json.loads(Path('studio-entity-ocr.json').read_bytes())
        if set(entities)!=set(staged):raise ValueError('Missing native OCR scope context')
        if set(indexed)!=set(staged):raise ValueError('Missing staged source index context')
    else:
        analyzed={}
    for name in (staged if staged is not None else sorted(os.listdir(media))):
        p = os.path.join(media, name)
        is_video = render.is_video(p)
        if not is_video and not name.lower().endswith(('.jpg','.jpeg','.png')):
            if staged is not None:
                raise ValueError('Unsupported verified Studio working format')
            continue
        if staged is not None:
            from workspace import verified_source_digest
            digest = verified_source_digest(Path(p), staged[name])
        else:
            with open(p,'rb') as original:
                digest = hashlib.file_digest(original,'sha256').hexdigest()
        review=(staged or {}).get(name,{}).get('owner_review') if os.environ.get('TF_OWNER_BUNDLE') else None
        if review:
            sys.path.insert(0,os.path.join(ROOT,'scripts/story_history'))
            from mobile_bundles import checked_review
            review=checked_review(review)
            policy=dict(subject='screen' if review['use'] in ('buyer_message','account_check') else 'object',observed_subject=labels.get(digest,{}).get('subject'),use=review['use'],windows=review['windows'],item_specific=False,sensitive_seconds=[],owner_review=True)
        else:
            policy = source_policy(labels.get(digest), 'video' if is_video else 'photo')
            if policy and is_video:
                policy = source_access.open_policy(policy, labels[digest], analyzed.get(name))
        if not policy or any(src['digest']==digest for src in sources):
            continue
        label=review or labels[digest]
        context=dict(description=label.get('description',''),objects=label.get('objects',[]),
                     moments=label.get('moments',[]),capture_order=len(sources)+1)
        if verified: context.update(indexed_context=indexed[name],entity_ocr_context=entities[name])
        if staged is not None and 'capture_clock' in staged[name]:
            context['capture_clock']=staged[name]['capture_clock']
        if is_video:
            if name.lower().startswith(('screenrecording','screen recording')) and not review:
                raise ValueError('Use a reviewed source crop before editing screen footage')
            data=analyzed.get(name)
            spoken_path=Path(p).with_suffix('.context-transcript.json')
            if data is not None and spoken_path.is_file():
                policy=source_access.hear_private(policy,data,json.loads(spoken_path.read_text())['segments'])
                if policy is None: continue
            d = data['seconds'] if data is not None else duration(p)
            if review and any(w['end']>d for w in policy['windows']):
                raise ValueError('Reviewed windows exceed original duration')
            if not review and labels[digest].get('windows') and abs(labels[digest]['duration']-d) > .05:
                continue
            v = data['sharp']['series'] if data is not None else sharpness(p, work)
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
            has_audio=data['has_audio'] if data is not None else bool(subprocess.check_output(['ffprobe','-v','error','-select_streams','a:0',
                    '-show_entries','stream=index','-of','csv=p=0',p]).strip())
            if data is not None:
                context['technical_analysis']=director_summary(data,'video')
                if policy.get('access')=='measured':
                    asked=evidence.questions(data,labels[digest],policy['possible_number_seconds'])
                    if asked: context['open_questions']=asked
                context['full_audio_activity']=data['talk']
            sources.append(dict(src=name, kind='video', digest=digest, policy=policy, seconds=round(d, 2), has_audio=has_audio, sharpest_moments=sorted(moments),
                                blurry_seconds=blurry[:60], **context))
            sheet = os.path.join(work, name + '.sheet.jpg')
            if data is not None:
                Path(sheet).write_bytes(sheet_bytes(data['sheet']))
            else:
                step = max(0.5, d / 48)
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', p, '-vf',
                                f"fps=1/{step},scale=240:-1,drawtext=text='{name} %{{pts\\:hms}}':x=4:y=4:fontsize=14:fontcolor=yellow:box=1:boxcolor=black,tile=8x6",
                                '-frames:v', '1', sheet], check=True)
            sheets.append(sheet)
            context_path=Path(p).with_suffix('.context-transcript.json')
            if context_path.is_file():
                raw=json.loads(context_path.read_text())
                if raw.get('sha256')!=digest: raise ValueError('Speech context changed')
                sources[-1]['unattributed_speech_context']=raw['segments']
            tp = os.path.splitext(p)[0] + '.transcript.json'
            if os.path.exists(tp):
                for s in json.load(open(tp)):
                    if s.get('sha256')==digest and type(s.get('start_ms')) is int and type(s.get('end_ms')) is int and 0<=s['start_ms']<s['end_ms']<=d*1000+50:
                        words.append(f"{name} {s['start_ms']/1000:.1f}-{s['end_ms']/1000:.1f}s: {s['text']}")
                        sources[-1].setdefault('verified_speech',[]).append(dict(start_ms=s['start_ms'],end_ms=s['end_ms'],text=s['text']))
        elif name.lower().endswith(('.jpg', '.jpeg', '.png')):
            from PIL import Image
            data=analyzed.get(name)
            if data is not None:
                w,h=data['width'],data['height']
                context['technical_analysis']=director_summary(data,'still')
            else:
                with Image.open(p) as im:
                    w,h=im.size
            screenshot = name.lower().endswith('.png') and h > w * 1.9
            if screenshot:
                continue
            sources.append(dict(src=name, kind='still', digest=digest,policy=policy, **context))
            sheets.append(p)
    return sources, sheets, words, sharp


SYSTEM = """You are the director of the Thrifty Flippaz video studio. You turn one day's raw footage into ONE
finished vertical Reel that meets the house craft standards, with its own footage, story and treatment.
You never draw anything: you write a plan of shots, each using ONE piece from the piece library; a script renders it.

How to work:
1. In "sources_seen", carry forward the existing source-bound description, objects and timed moments.
   These are reusable discoveries, not a request to classify the same source again. Use the stamped
   contact sheets to choose framing and resolve only context not already established. Mark unresolved
   context unknown; do not overwrite established identities with detector guesses.
2. Pick ONE treatment that fits what is actually there (hunt, product doc, sale reveal, comedy, BTS...).
3. Write the plan.

Hard rules:
- Output only the specified plan schema, no next steps, tasks, TODOs, follow-ups or revision recommendations.
- Every fact on screen (prices, brands, dates, places, counts) must come from Jay's notes or the transcript,
  or be clearly readable on a tag in the footage (then name the tag in "sources_seen"). Never invent.
- Never describe condition, quality, value or authenticity. No hype words. No exclamation marks.
- Video first: at least 70% of the reel's seconds must be from video sources. Use distinct sources, at most 60% of video time from one original;
  pick 'at' from sharpest_moments and avoid blurry_seconds. Each moment used once.
- Sources of kind "screenshot" (phone screen captures) may not be used as src. Read them for context only.
- Set shot source_use to the exact visible use. If windows are supplied use one matching window, entirely within its times. Never use illustrative shots to prove an item or transaction. A product tag or reveal needs item_specific=true.
- title_card must use a video src (its top strip shows footage).
- Each shot's dur is a multiple of 1.25 s (1.25 / 2.5 / 3.75). Total 15-30 s (10-30 s if under 20 s of footage exists; shorter beats padded). 5-12 shots. Never reuse a moment.
  Hook in the first 2.5 s and one earned payoff, as a punchline, actual result, meaningful detail or human connection. No forced joke or generic signoff.
- Headline lines 2-6 words, end with a period. Line 1 white, line 2 gold. Kickers: 'PLACE / DATE' or 'SOURCE / PRICE'.
- All owner-selected footage is intentional content material. People, names and real messages are not grounds for excluding a video. Never draw or rewrite messages. For reviewed screen video, use actual pixels as focused POV: a tight shot on the moving message bubbles, typing, or relevant sales figures, not the entire screen. Put it after the branded hook. Choose screen_crop={"x":int,"y":int,"w":int,"h":int} on a 0–1000 normalized grid relative to the whole source frame (x/y top-left, w/h extent). Crop away irrelevant UI and any phone numbers, account/card numbers, passwords, addresses or credentials. Do not include a crop whose region cannot be safely used. Only use ladder / stat with real numbers.


Return JSON: {"sources_seen": {...}, "treatment": "...", "why": "...", "shots": [ {"piece": "...", "src": "...",
"at": 0, "dur": 2.5, ...piece fields} ]}

PIECE LIBRARY (piece: what it is. fields):
""" + '\n'.join(f'- {k}: {v}' for k, v in render.PIECES.items() if k != 'chat') + "\n\nHOUSE BENCHMARKS:\n" + BENCH


SYSTEM += "\nAvailable Studio B techniques by recipe:\n" + json.dumps(RECIPES)
SYSTEM += "\n" + "\n".join(k+": "+x["rule"] for k,x in TECHNIQUES.items())


SYSTEM += "\nDo not reuse a historical edit by default. Select a relevant reference only after identifying the story; actual source evidence governs every cut."


def numbers(text):
    return {n.rstrip('0').rstrip('.') if '.' in n else n for n in re.findall(r'\d+(?:\.\d+)?', text.replace(',', ''))}


def monetary_mentions(text):
    """Conservative claim-type matching for explicitly currency-marked amounts.
    This is a guard, not a parser for a transaction ledger or a fact proof."""
    from decimal import Decimal
    roles={'sold':'sale','sale':'sale','paid':'paid','cost':'paid','bought':'paid',
           'asking':'asking','listed':'asking','list':'asking','worth':'valuation',
           'value':'valuation','budget':'budget','bankroll':'budget','shipping':'shipping'}
    out=set()
    for chunk in re.split(r'[;!?\n]|(?<!\d)\.(?!\d)|(?<=\d)\.(?!\d)',text.casefold()):
        for m in re.finditer(r'\$\s*(\d[\d,]*(?:\.\d{1,2})?)|\b(\d[\d,]*(?:\.\d{1,2})?)\s*(?:dollars?|bucks?)\b',chunk):
            prior=chunk[max(0,m.start()-75):m.start()]
            if re.search(r"\b(?:not|never|didn['’]t|haven['’]t|unsold|if|might|could|maybe|hypothetically)\b",prior):continue
            markers=re.findall(r'\b('+'|'.join(roles)+r')\b',prior)
            role=roles[markers[-1]] if markers else 'unspecified'
            out.add((role,Decimal((m.group(1) or m.group(2)).replace(',',''))))
    return out


def scoped_sale_facts(src,shot):
    """Only ledger facts tied to one exact unit in the selected original interval."""
    index=src.get('indexed_context',{})
    at=shot.get('at',0);end=at+shot.get('source_dur',shot['dur'])
    units={u for m in index.get('moments',[]) if m.get('scope')=='review' and
           type(m.get('end_ms')) is int and m['start_ms']/1000<end and m['end_ms']/1000>at
           for u in m.get('tags',{}).get('unit',[])}
    if len(units)!=1:return ''
    sale=index.get('confirmed_sales',{}).get(next(iter(units)),{})
    return '\n'.join('Verified '+role+': '+word+'$'+format(sale[key],'.2f')
                     for key,role,word in [('price','sale','sold '),('shipping','shipping','')]
                     if type(sale.get(key)) in (int,float))


def monetary_problems(text,facts):
    available=monetary_mentions(facts)
    return [f'Unverified {role} amount in creative copy' for role,amount in monetary_mentions(text)
            if (role,amount) not in available and not (role=='unspecified' and any(a==amount for _,a in available))]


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


def validate(plan, sources, facts, sharp, *, activity_only=False, owner_bundle=False, owner_soft_slots=(), owner_notes=None):
    probs, known = [], {s['src']: s for s in sources}
    allowed = numbers(facts)
    # Do not manufacture facts by combining unrelated observed numbers.
    total = video = 0
    used = []  # (src, start, end) windows already on screen
    bench = {part.strip().lower().rstrip('.') for l in re.findall(r'"([^"]{8,})"', VOICE) for part in l.split(' / ')}
    footage = sum(x.get('seconds', 0) for x in sources if x['kind'] == 'video')
    archive_montage=owner_bundle and plan.get('story',{}).get('series')=='Still_On_The_Hunt' and any(x.get('montage_curve') for x in plan.get('shots',[]))
    floor = 15 if footage >= 20 else 10  # thin footage: a shorter reel beats a padded one
    shots = plan.get('shots', [])
    free=owner_bundle and plan.get('frame_authored') is True
    if owner_bundle:
        seen=plan.get('sources_seen')
        if not isinstance(seen,dict) or set(seen)!=set(known) or not all(isinstance(v,str) and v.strip() for v in seen.values()):
            probs.append('Describe every ordered source, even if not used on screen')
        if not free and shots and shots[0].get('piece') not in ('hook','title_card'):
            probs.append('Begin with the branded house hook, not raw footage or messages')
        order=[known[s['src']]['capture_order'] for s in shots[1:] if s.get('src') in known]
        if not free and order!=sorted(order):
            probs.append('Keep the owner chosen story in capture order after the hook')
        for src in sources:
            if not free and src['policy'].get('subject')=='screen' and not any(s.get('src')==src['src'] for s in shots[1:]):
                probs.append('Retain the intentional reviewed screen evidence beat after the opener')
    if not free and not 4 <= len(shots) <= (48 if archive_montage else 14):
        probs.append(f'{len(shots)} shots; use 5-12')
    for i, s in enumerate(shots):
        if not activity_only and 'captions' in s:
            probs.append('Speech overlays require verified source cues')
        if s.get('piece') == 'chat' or 'bubbles' in s:
            probs.append('Use the original message crop only')
            continue
        if s.get('piece')=='photo_card' and any(x['src']==s.get('src') and x['kind']=='video' for x in sources):
            probs.append(f"shot {i}: piece cannot hold a video: photo_card frames a still photo")
        if s.get('piece') not in render.PIECES and not ((activity_only or owner_bundle) and s.get('piece')=='footage'):
            probs.append(f"shot {i}: unknown piece {s.get('piece')}"); continue
        src = known.get(s.get('src'))
        if s.get('src') and not src:
            probs.append(f"shot {i}: unknown src {s['src']}"); continue
        if src and src['kind'] == 'screenshot':
            probs.append(f"shot {i}: {s['src']} is a screenshot; use video instead")
        if s['piece'] == 'title_card' and not (src and src['kind'] == 'video'):
            probs.append(f'shot {i}: title_card needs a video src')
        if not free:s['dur'] = render.snap(s.get('dur', 2.5))
        elif type(s.get('output_frames')) is not int or s['output_frames']<MO.MIN_FOOTAGE_F or abs(s['dur']*render.FPS-s['output_frames'])>1e-6:
            probs.append(f'Shot {i}: invalid authored frame duration')
        if s['piece'] in ('sticker','ladder','stat','reveal') or free and s['piece']!='footage':
            need=render.piece_min_frames(s['piece'],rows=len(s.get('rows') or []),
                                         tag=bool(s.get('tag')))
            if MO.to_frames(s['dur'])<need and s['piece']=='ladder':
                probs.append(f"shot {i}: ladder with {len(s.get('rows') or [])} rows needs dur >= {math.ceil(need/render.FPS/render.GRID)*render.GRID} s")
            elif MO.to_frames(s['dur'])<need:
                probs.append(f"shot {i}: {s['piece']} needs at least {need} readable frames")
        policy = src.get('policy') if src else None
        if 'camera' in s and s['camera'] not in ('push','pull','static'):
            probs.append(f'shot {i}: choose camera push, pull or static')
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
            if (s['piece']=='tag' or s['piece']=='reveal' and (not free or s.get('technique')=='sold_reveal_hold')) and not (owner_item_picture(policy,s.get('source_use'))
                    if owner_bundle else policy['item_specific']):
                probs.append(f"shot {i}: missing item evidence")
            if not policy['windows'] and s.get('source_use')!=policy['use']:
                probs.append(f"shot {i}: wrong source use")
        if src and src['kind'] == 'video':
            if not free:s['at'] = max(0.0, min(float(s.get('at', 0)), max(src['seconds'] - s['dur'], 0)))
            elif s['at']<0 or s['at']+s['dur']>src['seconds']+1e-7:probs.append(f'Shot {i}: source frames outside original')
            if s['dur'] > src['seconds']:
                probs.append(f"shot {i}: source too short")
            if policy and policy['windows'] and not any(
                    w['use']==s.get('source_use') and w['start']<=s['at']+1e-7
                    and s['at']+s['dur']<=w['end']+1e-7
                    and (owner_bundle or w['evergreen'] or policy['item_specific'] or
                         (w.get('access')=='measured' and s['piece'] in source_access.OPEN_PIECES) or
                         (activity_only and s['piece'] in ('hook','footage','callout','gag_card','sticker','signoff')))
                    for w in policy['windows']):
                probs.append(f"shot {i}: outside labeled range")
            if policy and any(s['at']<c+1 and s['at']+s['dur']>c for c in policy.get('sensitive_seconds') or []):
                probs.append(f"shot {i}: covers a cut second")
            v = sharp.get(s['src']) or []
            if v:
                med = sorted(v)[len(v) // 2]
                win = v[int(s['at'] * 2):int((s['at'] + s['dur']) * 2)] or [med]
                state=suitability.clarity(v,s['at'],s['at']+s['dur'])
                measured=bool(policy) and policy.get('access')=='measured'
                light=suitability.exposure((src.get('technical_analysis') or {}).get('light'),s['at'],s['at']+s['dur'])
                if measured and s['piece'] not in suitability.pieces(state,[s['piece']],light):
                    probs.append(f"shot {i}: {s['piece']} needs a readable view; this moment is {state if state!='clear' else light}")
                elif not free and sum(win) / len(win) < 0.5 * med and not (measured and s['piece'] in ('gag_card','sticker','signoff')) and not (owner_bundle and
                        (s['src'],s['at'],s['dur'],s.get('source_use')) in owner_soft_slots):
                    probs.append(f"shot {i}: {s['src']} at {s['at']}s is blurry; pick a sharpest_moment")
            for (u, a, b) in used:
                if not free and u == s['src'] and s['at'] < b - 0.25 and s['at'] + s['dur'] > a + 0.25:
                    probs.append(f"shot {i}: reuses {s['src']} {a}-{b}s already on screen; every moment once")
                    break
            used.append((s['src'], s['at'], s['at'] + s['dur']))
            video += s['dur']
        total += s['dur']
        # Speech cues are a separate, source-bound overlay, never a director-proposed fact.
        creative_strings=strings({k:v for k,v in s.items() if not (activity_only and k=='captions')})
        if not activity_only:
            # Owner notes remain primary. Generated global ledger summaries cannot
            # authorize another item's amount on this shot.
            nonledger='\n'.join(line for line in facts.splitlines() if not line.startswith(('Verified sale:','Verified shipping:'))) if owner_notes is None else owner_notes
            src=known.get(s.get('src'),{})
            at=s.get('at',0);end=at+s['dur']
            speech='\n'.join(c['text'] for c in src.get('verified_speech',[]) if type(c.get('start_ms')) is int and type(c.get('end_ms')) is int and at<=c['start_ms']/1000 and c['end_ms']/1000<=end)
            probs+=monetary_problems(' '.join(creative_strings),nonledger+'\n'+speech+'\n'+scoped_sale_facts(src,s))
        for t in creative_strings:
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
    if not free and video and (len(lengths)<2 or max(lengths.values()) > video*.6 + .001):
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
            if j-k>=3 and (free or j-k<=40) and curve in EC.CURVES:
                total+=sum(EC.montage_lengths(j-k,curve))/render.FPS-sum(x['dur'] for x in shots[k:j])
            k=j
        floor=6
    if free and total<=0:probs.append('Empty authored timeline')
    if not free and not floor <= total <= 30:
        probs.append(f'total length {total}s; must be {floor}-30 s')
    elif not free and video < 0.7 * total and not archive_montage:
        probs.append(f'only {video}s of {total}s is video; at least 70% must be video')
    if shots and not free:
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
    from video_story import beats
    units=[beats(s['frames']) for s in spans]
    need(4<=len(spans)<=14 and all(units) and 12<=sum(units)<=24,'invalid Studio timing')
    need(render.FPS==MO.FPS and render.GRID==1.25 and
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
                    s['frames']>=MO.to_frames(EXAMPLES['major_score_v4']['steps'][-1]['frames']/MO.REF_FPS)):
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
                          at=s['source_frame']/render.FPS,dur=units[i]*render.GRID))
    # Same selected episode's actual opening and ending, not a detached hook.
    caption=' '.join(' '.join(x['lines']) for x in (shots[0],shots[-1]))
    plan=apply_motion(dict(shots=shots,recipe=recipe,benchmark=BENCHMARK,payoff=payoff,
                          story=dict(series='Morning_Grind' if morning else 'The_Hunt',caption=caption,caption_scope='activity_only')),'b')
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
                    round(s['at']*render.FPS),MO.to_frames(s['dur']))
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
    return [p for p in pieces if render.piece_min_frames(p,tag=p=='sticker')<=MO.to_frames(dur)]


def add_slot_capabilities(slot,src):
    """Precisely what this source window can execute, shared with the edit schema."""
    slot['techniques']=EC.slot_techniques(slot,src)
    slot['graphic_rows']={p:render.graphic_capacity(p,MO.to_frames(slot['dur']))
                          for p in slot['allowed_pieces'] if p in ('ladder','stat')}
    return slot


def source_moments(src):
    """Use both the existing label and the indexed, source-bound moment report."""
    out=[]
    measured=[dict(start_ms=m['start_ms'],end_ms=m['end_ms'],use=m['kind'],scope='measured',
                   description=f"{m['hand_side']} hand with {m['object_candidate']} (candidate)",signals=m['signals'])
              for m in (src.get('technical_analysis') or {}).get('evidence_moments') or []]
    measured+=[dict(start_ms=e['start_ms'],end_ms=e['end_ms'],use=e['kind'],scope='measured',description='correlated '+e['kind'].replace('_',' '),signals=e['signals'])
               for e in src.get('evidence_events') or [] if e['status']=='event' and e['kind']!='handling']
    for m in list(src.get('moments') or [])+list(src.get('analyzed_report',{}).get('moments') or [])+list(src.get('indexed_context',{}).get('moments') or [])+measured:
        if not isinstance(m,dict): continue
        a,b=m.get('start'),m.get('end')
        if type(m.get('start_ms')) in (int,float) and type(m.get('end_ms')) in (int,float):
            a,b=m['start_ms']/1000,m['end_ms']/1000
        if type(a) in (int,float) and type(b) in (int,float) and 0<=a<b:
            row=dict(m,start=a,end=b,start_ms=round(a*1000),end_ms=round(b*1000))
            if row not in out: out.append(row)
    for w in src.get('policy',{}).get('windows') or []:
        if w['start']<w['end']:
            row=dict(start=w['start'],end=w['end'],start_ms=round(w['start']*1000),
                     end_ms=round(w['end']*1000),use=w['use'],scope='illustration' if w.get('evergreen') else 'review')
            if row not in out:out.append(row)
    return out


def owner_slot_catalog(sources, sharp, *, preserve_onsets=()):
    """Enumerate mechanically legal choices; the Director still owns every editorial choice."""
    from context_vfx import overlapping_speech
    slots, aliases, view = {}, {}, []
    for index, src in enumerate(sources, 1):
        alias = f's{index:02d}'
        aliases[alias] = src['src']
        policy = src['policy']
        screen = policy.get('subject') == 'screen'
        moments=source_moments(src)
        row = {k:v for k,v in src.items() if k not in ('src','digest','sharpest_moments','blurry_seconds','full_audio_activity')}
        row.update(src=alias, image_stamp=src['src'], image_index=index, indexed_moments=src.get('moments',[]), moments=moments, allowed_pieces=[], slots=[])
        if src['kind']=='video':
            windows=policy.get('windows') or [dict(start=0,end=src['seconds'],use=policy['use'])]
            row['editable_frame_ranges']=[dict(start_frame=math.ceil(w['start']*render.FPS-1e-7),
                end_frame_exclusive=math.floor(min(w['end'],src['seconds'])*render.FPS+1e-7),use=w['use']) for w in windows]
            row['moment_frame_ranges']=[dict(start_frame=math.ceil(m['start']*render.FPS-1e-7),
                end_frame_exclusive=math.floor(m['end']*render.FPS+1e-7),description=m.get('description',m.get('use','')),
                use=m.get('use'),indexed_use=m.get('indexed_use'),subject=m.get('subject'),scope=m.get('scope')) for m in moments]
        else:row['editable_frame_ranges']=[dict(start_frame=0,use=policy['use'])]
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
        if policy.get('access')=='measured':
            row['soft_ranges'],row['flat_ranges']=(suitability.spans(v,seconds,x) for x in ('soft','flat'))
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
                    # Where something measured is on screen beats a sharper view of nothing.
                    ranked.append((complete,evidence.interest(src,at,at+dur),clarity,at))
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
                    # An explicit setup beat can need the start of an action, not
                    # its sharpest later frame. Keep only requested legal onsets.
                    if m.get('subject') in preserve_onsets:
                        onset=next((z for z in semantic if abs(z[2]-m['start'])<1e-7),None)
                        if onset and onset[2]+dur<=m['end']+1e-7:
                            key=(onset[2],dur,w['use'])
                            options.append(key)
                            if onset[3]: soft_keys.add(key)
                picks=[]
                # A few separated candidates per duration per legal source interval.
                for _,_,_,at in sorted(ranked,key=lambda x:(-x[0],-x[1],-x[2],x[3])):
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
        if policy.get('access')=='measured':
            # Blur is no longer hidden behind a sharper moment: offer it for what it suits.
            for dur in (1.25,2.5):
                best=max((x for x in soft_options if x[2]==dur),key=lambda x:(x[0],-x[1]),default=None)
                if best and best[1:] not in options:
                    options.append(best[1:]);soft_keys.add(best[1:])
        # Stable IDs and ordering; numeric source coordinates are never generated by the model.
        for n,(at,dur,use) in enumerate(sorted(set(options)),1):
            ident=f'{alias}w{n:02d}'
            pieces=owner_pieces(policy,use,dur)
            if policy.get('access')=='measured':
                pieces=suitability.pieces(suitability.clarity(v,at,at+dur),pieces,suitability.exposure(src.get('technical_analysis',{}).get('light'),at,at+dur))
            slots[ident]=dict(src=src['src'],at=at,dur=dur,source_use=use)
            # Only actual non-screen source audio with an examined speech context and
            # no detected speech in this chosen interval is a room-tone candidate.
            ambient=(not screen and src.get('has_audio') is True and dur>=1.25
                     and (policy.get('subject') in ('road','coffee','carry','storefront','approach','entry','rack','fresh_rack','storage','work')
                          or policy.get('access')=='measured' and policy.get('subject')=='unknown')
                     and isinstance(src.get('unattributed_speech_context'),list)
                     and not overlapping_speech(src,at,at+dur))
            slots[ident]['ambience']=ambient
            cut_seconds=policy.get('sensitive_seconds') or []
            def handle_frames(side):
                if screen or not src.get('has_audio'):
                    return 0
                for n in range(MO.HANDLE_F[1],MO.HANDLE_F[0]-1,-1):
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
                if (not isinstance(ids,list) or len(ids)<3 or (not raw.get('frame_authored') and len(ids)>40) or ids[0]!=shot.get('slot')
                    or (not raw.get('frame_authored') and len(set(ids))!=len(ids)) or shot.get('piece')!='footage' or shot.get('montage_curve') not in EC.CURVES
                    or any(k not in slots or slots[k]['dur']!=1.25 for k in ids)):
                    return plan,['Montage block requires at least three selected archive slots, first matches slot']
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
            if not raw.get('frame_authored') and overlap(slot):
                # Shortening within the same chosen start preserves the selected action.
                alternatives=[(k,v) for k,v in slots.items() if v['src']==slot['src']
                    and v['source_use']==slot['source_use'] and abs(v['at']-slot['at'])<.01
                    and v['dur']<slot['dur'] and not overlap(v) and s.get('piece') in v.get('allowed_pieces',[s.get('piece')])]
                if alternatives:
                    new,slot=max(alternatives,key=lambda x:x[1]['dur'])
                    adjustments.append(dict(shot=i,from_slot=ident,to_slot=new,reason='shorten overlapping selected moment'))
                    ident=new
            if s.get('piece') not in slot.get('allowed_pieces',[s.get('piece')]):
                if raw.get('frame_authored'):
                    problems.append(f'Shot {i}: selected piece unavailable for that suggested slot; use an authored range')
                elif s.get('piece')=='sticker' and s.get('beat')=='ending' and 'signoff' in slot.get('allowed_pieces',[]):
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
            limit=min(available,MO.to_frames(result[i if mode=='lead' else i+1]['dur']))
            if mode in ('lead','tail') and type(j.get('frames')) is int:
                n=min(j['frames'],limit,MO.HANDLE_F[1])
                if n<MO.HANDLE_F[0]: n=0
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


def boundary_problems(boundaries,shots,known):
    """Every cut names its connection and keeps borrowed sound inside open footage."""
    problems=[]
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
        if sound not in ('lead','tail') or type(frames) is not int or not MO.HANDLE_F[0]<=frames<=MO.HANDLE_F[1]:
            problems.append(f'Boundary {i+1}: sound lead/tail requires {MO.HANDLE_F[0]}–{MO.HANDLE_F[1]} frames')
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


def story_problems(plan, sources, facts="", aliases=None, verified_callbacks=(), owner_notes=None):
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
    if isinstance(caption,str):
        problems+=monetary_problems(caption,facts)
        indexed_units={unit for src in sources for unit in src.get('indexed_context',{}).get('confirmed_sales',{})}
        if owner_notes is not None and len(indexed_units)>1:
            problems+=monetary_problems(caption,owner_notes)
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
        if not plan.get('frame_authored'):problems+=cb.story_problems(plan,aliases.keys())
        else:
            known_beats={b['beat'] for b in story['beats']}|{'hook','ending','screen_evidence'}
            if any(x.get('beat') not in known_beats for x in shots):problems.append('Name the story beat each shot serves')
            if any(b['beat'] not in {x.get('beat') for x in shots} for b in story['beats']):problems.append('Every locked story beat must survive the cut')
        # A named source in the beat plan must appear in an actual shot carrying it.
        for beat in story.get('beats',[]):
            if isinstance(beat,dict) and beat.get('source') in aliases and (not plan.get('frame_authored') or beat.get('effect') in ('evidence','place')):
                if not any(x.get('beat')==beat.get('beat') and x.get('src')==aliases[beat['source']] for x in shots):
                    problems.append('Story beat '+str(beat.get('beat'))+' does not use its named evidence source')
        if story.get('callback') and story['callback'].get('story_id') not in verified_callbacks:
            problems.append('No verified callback evidence references supplied; use the series premise and voice without claiming a specific callback')
    problems+=EC.evidence_window_problems(plan,sources)
    return problems+boundary_problems(boundaries,shots,known)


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
pictures connect",sound:"cut"|"lead"|"tail",frames:0 or 4-38}].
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
              'camera':nullable(enum(['push','pull','static'])), 'focal':nullable(arr(number)),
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


def free_edit_choices(schema,slots,aliases):
    """Existing shot list, not a precompiled scene layout. Suggested slots are
    shortcuts; the same Director can choose any frame range in a real source."""
    constrain_edit_choices(schema,slots)
    selection=schema['properties']['shots']['items']['properties']['selection']
    selection['anyOf'].append(dict(type='object',additionalProperties=False,
        properties=dict(source=dict(type='string',enum=list(aliases)),
                        start_frame=dict(type='integer'),duration_frames=dict(type='integer'),
                        piece=dict(type='string',enum=[k for k in render.PIECES if k!='chat']+['footage'])),
        required=['source','start_frame','duration_frames','piece']))
    return schema


def bind_shot(i,shot,slots,aliases,known):
    """Resolve one authored shot in place. Returns the problem, or None when it can be built."""
    sel=shot.get('selection') if isinstance(shot,dict) else None
    if not isinstance(sel,dict):return Problem(f'Shot {i}: choose a source range or suggested slot',chose=sel)
    if 'source' not in sel:
        if sel.get('slot') not in slots:return Problem(f'Shot {i}: unknown source slot',chose=sel)
        slot=slots[sel['slot']]
        if shot.get('technique') and sel.get('piece') not in slot.get('techniques',{}).get(shot['technique'],[]):
            return Problem(f'Shot {i}: technique cannot execute on suggested slot','technique_not_executable',chose=dict(technique=shot['technique'],piece=sel.get('piece'),slot=sel['slot']),
                    possible=sorted(t for t,p in slot.get('techniques',{}).items() if sel.get('piece') in p))
        return None
    src=known.get(aliases.get(sel['source']));start=sel.get('start_frame');n=sel.get('duration_frames')
    if not src or type(start) is not int or type(n) is not int or start<0 or n<MO.MIN_FOOTAGE_F:
        return Problem(f'Shot {i}: invalid source/frame selection (minimum {MO.MIN_FOOTAGE_F} output frames)',chose=sel)
    policy=src['policy'];at=start/render.FPS;dur=n/render.FPS;end=(start+n)/render.FPS
    windows=policy.get('windows') or [dict(start=0,end=src.get('seconds',0),use=policy['use'])]
    if src['kind']=='video':
        window=next((w for w in windows if w['start']<=at+1e-7 and end<=w['end']+1e-7),None)
        if not window or end>src['seconds']+1e-7 or any(at<c+1 and end>c for c in policy.get('sensitive_seconds') or []):
            return Problem(f'Shot {i}: selected frames outside actual cleared source interval',chose=sel)
        use=window['use']
    else:
        if start!=0 or src['kind']=='screenshot' or policy.get('subject')=='screen':
            return Problem(f'Shot {i}: still must be a supported photograph at frame zero',chose=sel)
        use=policy['use'];window=dict(start=0,end=0)
    piece=sel.get('piece')
    if policy.get('subject')=='screen':
        pieces=['footage']
    else:
        pieces=[k for k in render.PIECES if k!='chat' and (k!='title_card' or src['kind']=='video') and (k!='photo_card' or src['kind']!='video')]+['footage']
    if piece=='tag' or piece=='reveal' and shot.get('technique')=='sold_reveal_hold':
        if not owner_item_picture(policy,use):return Problem(f'Shot {i}: missing item evidence for chosen technique',chose=sel)
    min_frames=MO.MIN_FOOTAGE_F if piece=='footage' else render.piece_min_frames(piece,rows=len(shot.get('rows') or []),tag=bool(shot.get('tag')))
    if piece not in pieces or n<min_frames:
        return Problem(f'Shot {i}: piece cannot execute on selected media or needs {min_frames} readable frames',chose=sel)
    slot=dict(src=src['src'],at=at,dur=dur,source_use=use,allowed_pieces=pieces,
              audio_before_frames=0,audio_after_frames=0)
    if src['kind']=='video' and src.get('has_audio') and policy.get('subject')!='screen':
        for side in ('before','after'):
            for k in range(MO.HANDLE_F[1],MO.HANDLE_F[0]-1,-1):
                lo,hi=(at-k/render.FPS,at) if side=='before' else (end,end+k/render.FPS)
                if window['start']-1e-7<=lo and hi<=min(window['end'],src['seconds'])+1e-7 and not any(lo<c+1 and hi>c for c in policy.get('sensitive_seconds') or []):
                    slot['audio_'+side+'_frames']=k;break
    add_slot_capabilities(slot,src)
    if shot.get('technique') and piece not in slot['techniques'].get(shot['technique'],[]):
        return Problem(f'Shot {i}: selected technique cannot execute on that source range','technique_not_executable',chose=dict(technique=shot['technique'],piece=piece),
                possible=sorted(t for t,p in slot['techniques'].items() if piece in p))
    key=f'authored-{i}';slots[key]=slot;shot['selection']=dict(slot=key,piece=piece)
    return None


def bind_frame_edit(raw,slots,aliases,sources):
    """Resolve authored source frames into the *same* slot binder and renderer.
    No duration grid, chronological layout, or automatic editorial substitute."""
    from copy import deepcopy
    raw=deepcopy(raw); slots=dict(slots);known={s['src']:s for s in sources}
    shots=raw.get('shots')
    if not isinstance(shots,list) or not shots:return {},['Choose a nonempty shot sequence']
    errors=[p for p in (bind_shot(i,shot,slots,aliases,known) for i,shot in enumerate(shots)) if p]
    if errors:return {},errors
    raw['frame_authored']=True
    plan,errors=bind_owner_slots(raw,slots,aliases)
    if not errors:
        for shot in plan['shots']:
            # Suggested slots sit on the 1.25 s beat; keep whole frames inside their window.
            shot['output_frames']=MO.to_frames(shot['dur']);shot['dur']=shot['output_frames']/render.FPS
            shot['source_dur']=shot['dur']
    return plan,errors


NEEDS=dict(hook=('lines',),tag=('lines',),callout=('label',),reveal=('lines',),gag_card=('lines',),ladder=('rows',),stat=('rows',),sticker=('lines',),signoff=('lines',))


def content_problems(shots):
    """A graphic exists to say something. An empty one is a design with nothing in it."""
    out=[]
    for i,s in enumerate(shots):
        piece=s.get('piece') or (s.get('selection') or {}).get('piece')
        for field in NEEDS.get(piece,()):
            v=s.get(field)
            if not v or isinstance(v,list) and not any(str(x).strip() if isinstance(x,str) else any(x.values()) for x in v):
                out.append(Problem(f'Shot {i}: {piece} needs its own {"rows" if field=="rows" else "words"}','graphic_without_content',chose=dict(piece=piece)))
    return out


def observation_problems(seen,sources,aliases):
    """The saved description is given to the Director. Handing it back is not looking at the frames."""
    if not isinstance(seen,dict):return [Problem('Describe every ordered source','source_not_observed')]
    by={s['src']:s for s in sources}
    out=[]
    for alias,name in aliases.items():
        said=' '.join(str(seen.get(alias,seen.get(name,''))).split()).casefold()
        if not said or said.startswith('not named yet'):
            out.append(Problem(f'Source {alias}: copied the placeholder instead of describing the frames','source_not_observed',chose=dict(source=alias)))
    return out


def loosen(raw,problems):
    """An optional technique that cannot run is dropped by itself. The shot, its words and its place in the cut stay."""
    bad={int(re.match(r'Shot (\d+)',p)[1]) for p in problems if getattr(p,'code',None)=='technique_not_executable'}
    if not bad:return raw
    return dict(raw,shots=[dict(s,technique=None) if i in bad else s for i,s in enumerate(raw['shots'])])


def editorial_gate(plan,sources):
    """Hard, deterministic story/visual connection check; no subjective pass claim."""
    import creative_brief as cb
    return cb.editorial_problems(plan,sources)


def direct_owner_episode(msgs, sources, facts, sharp, owner_choices, media=None, owner_notes="",requested_series=None,outcome=None):
    """Exactly two model decisions: story/evidence first, then the actual cut. Reuse the
    present Bible, recipe and validated slot catalog; no new queue or template.
    Returns a complete valid plan or None. Either way outcome keeps what can be used and why the rest cannot;
    assemble.py builds the video."""
    import creative_brief as cb
    slots,aliases=owner_choices
    outcome={} if outcome is None else outcome
    outcome.setdefault('rejected',[])
    def reject(attempts,problems,stage):
        outcome['rejected']+=diagnostics.record(problems,stage,'evidence assembly')
        outcome['attempts']=attempts[:-1]+[dict(attempts[-1],errors=[str(p) for p in problems],decisions=outcome['rejected'])]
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
    from context_vfx import capability_summary
    native_capabilities={alias:capability_summary(next(s for s in sources if s['src']==name)) for alias,name in aliases.items()}
    capability_part=dict(type='text',text=EC.GUIDANCE+'\nEXECUTABLE VIEWER EFFECTS BY SOURCE: '+json.dumps(source_effects)+
        '\nNATIVE VFX CAPABILITIES (conditional; registered manual nodes are not automatic choices): '+json.dumps(native_capabilities)+
        '. Effects and suggested source slots are options, not required choices. '
        'For editing choose an actual source frame range or suggested slot, piece and technique together. '
        'Choose camera static to explicitly prevent a push/pull; null leaves camera direction automatic. '
        'Auto sync/picture allows the compiler to apply the actual music and selected profile rather than require an effect.')
    full_schema=owner_plan_schema(slots,aliases,offered)
    story=full_schema['properties']['story']
    story['properties'].pop('shot_roles')
    story['required'].remove('shot_roles')
    story['properties']['series']={'type':'string','enum':list(cb.BIBLE['series'])}
    story['properties']['recipe']={'type':'string','enum':list(cb.LIBRARY['episode_recipes'])}
    # The series supplies the allowed profiles. Null means its established default.
    story['properties']['profile']={'anyOf':[{'type':'string','enum':list(cb.BIBLE['profiles'])},{'type':'null'}]}
    story['properties']['beats']['items']['properties']['evidence_slot']={'anyOf':[{'type':'string','enum':list(slots)},{'type':'null'}]}
    story['properties']['beats']['items']['required'].append('evidence_slot')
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
             'Plan every prescribed series beat in order with the exact evidence alias, purpose and primary viewer effect from the shared effect map. Choose a compatible profile or null for the series default. For evidence and place effects, choose the exact supporting catalog evidence_slot from that source; keep its full interval visible in the edit. Other beats may use null. Never invent transactions or past posts. '
             'Use the source catalog, including the original screen evidence, to tell one continuous story. '
             'For thread_evidence, identify only required running-thread evidence keys supported by exact verbatim owner notes or the indexed source descriptions; otherwise return an empty array. Never use your own sources_seen summary as proof. '
             'Write original dry copy; no recycled benchmark phrasing.'),
        dict(role='user',content=msgs[1]['content']+[dict(type='text',text=cb.as_prompt(cb.full())),history_part,capability_part])]
    # The first call sees the real source catalog/frames and the whole creative brief.
    raw=ai(story_prompt,schema=first_schema)
    locked=raw['story']
    if requested_series and locked['series']!=requested_series:
        raise ValueError('Story does not match requested canonical series')
    try:selected=cb.brief_for(locked['series'],locked.get('profile'))
    except ValueError:
        reject([dict(attempt=1,raw=raw)],['Profile not offered for series'],'story');return None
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
        if b.get('effect') in ('evidence','place') or 'evidence_slot' in b:
            slot=slots.get(b.pop('evidence_slot',None))
            if slot and slot['src']==aliases.get(b.get('source')):
                b['evidence_window']=dict(src=slot['src'],start=slot['at'],end=slot['at']+slot['dur'],use=slot['source_use'])
            elif b.get('effect') in ('evidence','place') or slot:
                errors.append('Evidence/place beat needs a valid supporting interval from its named source')
        if b.get('effect') not in LIBRARY['effects']:
            errors.append('Every locked story beat must name one existing viewer effect')
    if locked['series']=='Forty_Dollars_Entered_Chat' and '40' not in numbers(facts):
        errors.append('The forty-dollar series requires evidence of forty dollars')
    errors+=observation_problems(raw.get('sources_seen'),sources,aliases)
    if errors:
        reject([dict(attempt=1,raw=raw)],errors,'story')
        print('Director story rejected before editing: '+str(len(errors))+' problems',flush=True)
        return None
    if locked['series']=='Empty_Handed' and not cb.owner_named_no_find_story(locked,owner_notes):
        reject([dict(attempt=1,raw=raw)],['Series Empty_Handed: ordinary no-find trip, owner-identified notable story required'],'story')
        return None
    locked['thread_direction']=cb.resolve_thread(locked,owner_notes,sources,aliases,os.environ.get('TF_OWNER_BUNDLE'),history or callbacks)
    outcome.update(story=locked,sources_seen=raw['sources_seen'])
    edit_schema=owner_plan_schema(slots,aliases,offered)
    for key in ('story','sources_seen'):
        edit_schema['properties'].pop(key);edit_schema['required'].remove(key)
    free_edit_choices(edit_schema,slots,aliases)
    edit_schema['properties']['caption']={'type':'string'}
    edit_schema['required'].append('caption')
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
            outcome['music']=music
            edit_schema['properties']['music_start_frame']={'type':'integer','enum':cues['start_frames']}
            edit_schema['required'].append('music_start_frame')
            music_parts=[dict(type='text',text='ACTUAL APPROVED MUSIC FOR THIS EDIT: '+
                json.dumps(dict(title=music['title'],artist=music['artist'],**cues))+
                '. Attack frames are absolute in the recording at 30 fps. Choose music_start_frame from start_frames. '
                'Offset attack frames by your chosen music_start_frame; place emphasis near real attacks where the actual music and readable picture timing allow. Do not assume 96 BPM or claim exact beat sync.')]
    # The second call gets actual source frames and only applicable visual
    # references. Never fall back to an unrelated benchmark.
    visual_references=[]
    for sheet in cb.benchmark_sheets_for(selected):
        path=Path(ROOT)/'docs'/'video-benchmarks'/sheet
        visual_references.extend([
            dict(type='text',text='HOUSE VISUAL BENCHMARK (reference only, not source footage): '+Path(path).stem),
            img_part(path, 'high')])
    second=[dict(role='system',content=
        'You are the Thrifty Flippaz editor. Direct the entire episode using the shared creative brief, actual source frames, '
        'owner note, indexed moments and applicable reference examples. Benchmarks are examples of craft, not templates or quotas. '
        'Return an ordered shots array and one boundary per adjacent pair. YOU decide shot count, order, repeats, timing, '
        'and effects; no fixed layout, no fixed grid or duration. Suggested slots are convenience only: choose an exact '
        'source alias, start_frame and duration_frames at 30 fps for any usable interval, or choose a slot ID. '
        'Photos start at zero. Ordinary footage can be as short as five frames; graphic pieces need readable holds. '
        'Aim for a concise reel when the story warrants it; use as many cuts as communicate the story naturally. '
        'Use the existing techniques, source audio handles, real music attacks and verified callbacks when they help. '
        'Use the evidence and jokes for stake, action, contrast and payoff, not generic labels. Compose from the real frames. '
        'The story arc is narrative intent, not shot positions. Evidence/place beats must retain their named evidence source; other beat sources are suggestions. '
        'Use actual message pixels and a tight crop after establishing context, no fabricated dialogue, prices, purchases or sales. '
        'Write the companion caption in the same voice. Explain the visual or sound connection at each cut.'),
        dict(role='user',content=msgs[1]['content']+visual_references+music_parts+[history_part,capability_part]+
            [dict(type='text',text='LOCKED STORY (intent, not timeline): '+json.dumps(locked,ensure_ascii=False)+'\n'+cb.as_prompt(selected))])]
    raw_cut=ai(second,schema=edit_schema)
    cut=dict(raw_cut);outcome['cut']=raw_cut
    if music:
        offset=cut.get('music_start_frame')
        if type(offset) is not int or offset not in music['timing']['start_frames']:
            # One wrong number about the music is not a reason to lose the video.
            outcome['rejected']+=diagnostics.record(['Choose an offered music start frame'],'cut','the first offered start')
            offset=music['timing']['start_frames'][0]
        music['at']=offset/render.FPS
        music['profile_gain_db']=selected['profile']['parameters']['quiet_bed_db']
    # Final caption comes from the same resolved creative direction as the edit.
    final_caption=cut.pop('caption',None)
    if final_caption is not None:locked['caption']=final_caption
    combined=dict(cut,story=locked,sources_seen=raw['sources_seen'])
    plan,problems=bind_frame_edit(combined,slots,aliases,sources)
    loose=loosen(combined,problems)
    if loose is not combined:
        outcome['rejected']+=diagnostics.record([p for p in problems if p.code=='technique_not_executable'],'cut','the shot without that technique')
        outcome['cut']=loose
        plan,problems=bind_frame_edit(loose,slots,aliases,sources)
    problems=problems+content_problems(loose['shots'] if isinstance(loose.get('shots'),list) else [])
    soft={tuple(s[k] for k in ('src','at','dur','source_use')) for s in slots.values() if s.get('soft')}
    if not problems:
        plan=EC.editorial_intent(plan,sources,selected,music)
        problems=validate(plan,sources,facts,sharp,owner_bundle=True,owner_soft_slots=soft,owner_notes=owner_notes)
        problems+=story_problems(plan,sources,facts,aliases,offered,owner_notes=owner_notes)
        if not problems:
            # A material missing stake/cut connection is a terminal editorial failure.
            # Never pay for a retry or deliver a warning-only plan as complete.
            problems+=editorial_gate(plan,sources)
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
        if callback and selected_flashbacks:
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
        elif callback:plan['callback_status']='offered history not selected in final cut'
    print(f'Director locked story and cut: {len(problems)} validation problems',flush=True)
    if problems:
        reject([dict(attempt=1,raw=raw),dict(attempt=2,raw=raw_cut,bound=combined,validated=plan)],problems,'cut')
        return None
    plan['edit_contract']=dict(mode='director_authored_frames',suggested_slots=len(slots),actual_shots=len(plan['shots']))
    plan['quality_review']=soft_original
    if music:
        plan['music']=music
        plan['music_status']='approved source verified; timing supplied before edit'
        plan.pop('audio_bed',None)
    elif media is not None:
        plan['music_status']='approved music unavailable; original sound only'
    return plan


def plan_until_valid(msgs, sources, facts, sharp, tries=1, owner_choices=None, brief=None):
    soft={tuple(s[k] for k in ('src','at','dur','source_use')) for s in owner_choices[0].values()
          if s.get('soft')} if owner_choices else set()
    diagnostics=[]
    schema=owner_plan_schema(*owner_choices) if owner_choices else None
    for attempt in range(1):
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
    retain_owner_diagnostics(diagnostics)
    return None


REVIEW = """You review a Thrifty Flippaz Reel against the house benchmarks. Images: (1) the last frame of each shot of
the new render, in order; (2) Major Score frames; (3) Patina frames. The render must look and read like the benchmarks.
Check hard: reason to keep watching in the first 2.5 s; the subject clearly visible and sharp in every shot; footage not washed out or
gray; text placement and hierarchy like the benchmarks; captions dry, specific, in the house voice (no hype, no
condition claims); a real payoff; an earned ending appropriate to the story (no forced punchline); no repeated or filler shots.
Judge the SELECTED thread and locked arc against actual visible copy and shot sequence, not piece names.
Does the hook establish a specific stake, does each cut connect evidence to the next action, do graphics
communicate a fact or joke, does the ending pay off the setup rather than merely repeat it?
Mark a generic signoff or a missing causal connection as a revision even if its format is valid.
Score only visual/story craft visible in the sheet and plan; do not claim to have heard the audio. Score 0-10 where 9 = could post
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


def request_context(path,notes):
    """Preserve exact private note line breaks and an optional canonical series."""
    from creative_brief import BIBLE
    raw=Path(path).read_text()
    values=re.findall(r'^notes_json: *(.*)$',raw,re.M)
    series=re.findall(r'^series: *([^\r\n]+)$',raw,re.M)
    if len(values)>1 or len(series)>1 or series and series[0] not in BIBLE['series']:
        raise ValueError('Invalid Studio request context')
    if values:
        exact=json.loads(values[0])
        if not isinstance(exact,str) or not exact.strip() or len(exact)>16000:
            raise ValueError('Invalid Studio request note')
        if " ".join(exact.split())!=" ".join(notes.split()):
            raise ValueError('Studio request note representations disagree')
        notes=exact
    return notes,series[0] if series else None


def capture_sequence(sources, sheets, capture_context):
    """Keep the picture, its metadata and the editorial order together."""
    if {s['src'] for s in sources} != set(capture_context):
        raise ValueError('Incomplete capture survey')
    paired = sorted(zip(sources, sheets, strict=True), key=lambda pair: capture_context[pair[0]['src']]['position'])
    sources, sheets = map(list, zip(*paired))
    for rank, source in enumerate(sources, 1):
        source['capture_order'] = rank
    return sources, sheets


def main(media, out, notes, motion=None):
    """motion: 'b' renders with the #248 frame-drawn motion (V4 timings); anything else keeps A."""
    motion = (motion if motion is not None else os.environ.get('STUDIO_MOTION', '')).strip().lower()
    from workspace import validate_captures
    if os.environ.get('TF_VERIFIED_STAGE') != '1':
        raise ValueError('Run workspace stage before directing')
    capture_context = validate_captures()
    # The staged request carries the exact note and any owner-chosen series; a direct call has only its argument.
    request = Path('config/studio-request.txt')
    notes, requested_series = request_context(request, notes) if request.is_file() else (notes, None)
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
            src['analyzed_report']={k:v for k,v in report[src['digest']].items() if k not in ('id','md5','source_scope','stage_label','speech_approval','indexed_context')}
    evidence_binding=None
    if os.environ.get('TF_VERIFIED_STAGE')=='1':
        from source_analysis import handoff_manifest,validate_handoff
        staged_mapping=json.loads(Path('studio-inputs.json').read_text())
        if not Path('studio-index-context.json').is_file():raise ValueError('Index context handoff missing')
        if not Path('studio-speech-references.json').is_file():
            raise ValueError('Speech reference handoff missing')
        evidence_binding=handoff_manifest(media,staged_mapping)
        validate_handoff(dict(binding=evidence_binding,evidence=sources),media,staged_mapping)
    facts = notes + '\n' + '\n'.join(cue['text'] for src in sources for cue in src.get('verified_speech',[]))
    for src in sources:
        for sale in src.get('indexed_context',{}).get('confirmed_sales',{}).values():
            if type(sale.get('price')) in (int,float):
                facts+='\nVerified sale: sold $'+format(sale['price'],'.2f')
            if type(sale.get('shipping')) in (int,float):
                facts+='\nVerified shipping: $'+format(sale['shipping'],'.2f')
    # Every module reads the same correlated events, with or without a Director.
    sources, sheets = capture_sequence(sources, sheets, capture_context)
    evidence.correlate(sources,notes)
    owner_choices = None
    source_view=[{k:v for k,v in row.items() if k!='full_audio_activity'} for row in sources]
    if owner_bundle:
        slots,aliases,source_view=owner_slot_catalog(sources,sharp)
        owner_choices=(slots,aliases)
    user = [dict(type='text', text=f"Jay's notes: {notes or '(none)'}\nSources: {json.dumps(source_view)}\n"
                 "Transcript:\n" + ('\n'.join(words) or '(no approved voice captions)') +
                 ("\nImages: in listed source order, time-stamped video sheets and stills. "
                  if owner_bundle else "\nImages: video contact sheets, then stills. ") +
                 "Capture positions and daily counts include unselected copies. Use them for chronology only. They establish no events, sales, or display permissions. "
                 "Technical measurements and named_text_candidates are observations, not identity or clearance. Existing indexed context is reusable; visual candidates and context leads are not proof. Audio activity is not speech. OCR locations and flat word reads do not establish identity. "
                 "Visual-context track IDs are local image associations, not item identity. Image proximity and co-motion do not establish holding or ownership. "
                 "Timed action and material candidates describe appearance only, never proof or new clearance. "
                 "Keep sequence timing and observed action distinct from editorial use. A planar patch does not identify a physical surface. "
                 "Windows with access=measured are open footage: choose any moment in them on its merits and set source_use to 'review'. "
                 "Named label windows are suggestions from a small model that saw one frame per second, not limits. "
                 "evidence_moments are where several instruments agree that a hand is with an object: look there first, but describe only what the frames show. "
                 "evidence_events are stretches where different kinds of evidence agree: his words, his note, the camera, the light, readable text, a saved label, the clock. A lead has only one kind. same_moment_as names a clip filmed minutes apart. "
                 "open_questions are unresolved; do not answer them on screen. "
                 "soft_ranges and flat_ranges are advice, not exclusions: soft footage can carry motion or a transition but never a tag, callout or reveal. "
                 "Framing, tracking, effects and sound read the same evidence themselves; give them narrative intent, not coordinates you are unsure of.")]
    import creative_brief as cb
    spoken=cb.spoken_context(sources)
    if spoken:user.append(dict(type='text',text=spoken))
    if owner_bundle:
        user.append(dict(type='text',text='OWNER-CONFIRMED STORY: The note and source group establish the story. Capture order is context, not edit order. Select any useful moments, vary pacing and compose an intentional visual/sound sequence. Use the actual source-derived screen crops and verified speech; preserve meaning and real facts. All uploaded footage is material for editorial use; reviewed windows limit display of sensitive details, not creative direction.'))
    else:
        sheets.sort(key=lambda p: not p.endswith('.sheet.jpg'))
    user += [img_part(p) for p in (sheets if owner_bundle else sheets[:10])]
    original=os.environ.get('TF_DRAFT_PLAN')
    if original:
        base=json.loads(Path(original).read_text())
        user.append(dict(type='text',text='Alternate of this rules cut. Keep its story and evidence. '+
                         json.dumps(base,ensure_ascii=False)))
    system=SYSTEM
    if requested_series:user.append(dict(type='text',text='Requested canonical series: '+requested_series+'; keep this exact series or hold if evidence cannot support it.'))
    if owner_choices:
        system=owner_system()

        system+="\nThe shared brief governs current identity and treatment; the benchmark voice lines above are reference examples only, never reusable copy."
        
    else:
        # Do not give the single generic request a second competing schema.
        # It receives exactly the same voice authority and historical examples.
        system+='\n\nCURRENT SHARED VOICE (wins over older sample copy):\n'+cb.identity_prompt(cb.menu())
        if evidence_binding is not None:
            system+='\nUse the canonical story series and viewer effects below. Return story.series, story.beats (beat, purpose, source: exact source filename, effect), and the beat for every shot. Do not invent proof or force a series.\n'+cb.as_prompt(cb.full())
    msgs = [dict(role='system', content=system), dict(role='user', content=user)]
    if owner_choices:
        # The assembler builds the video from evidence. The Director adds story, order and words where they hold up.
        import assemble
        outcome={}
        try:
            proposal=direct_owner_episode(msgs,sources,facts,sharp,owner_choices,media=media,owner_notes=notes,requested_series=requested_series,outcome=outcome)
        except Exception as exc:
            proposal=None
            outcome.setdefault('rejected',[]).extend(diagnostics.record(
                [Problem('Director request: '+str(exc) if type(exc).__name__=='Hold' else 'Director answer could not be read: '+type(exc).__name__,
                         'director_unavailable' if type(exc).__name__=='Hold' else 'malformed_answer')],'director','evidence assembly'))
        plan=assemble.build(sources,facts,sharp,owner_choices,notes,proposal=proposal,outcome=outcome,media=media,requested_series=requested_series)
        rows=diagnostics.report((plan or {}).get('rejected_decisions') or outcome.get('rejected') or [])
        if rows:retain_owner_diagnostics((outcome.get('attempts') or [])+[dict(stage='final',decisions=rows)])
    else:
        plan = plan_until_valid(msgs,sources,facts,sharp)
    if not plan:
        raise SystemExit('director could not produce a valid plan')
    if evidence_binding is not None and not owner_choices:
        story=plan.get('story',{})
        if story.get('series') not in cb.BIBLE['series'] or not story.get('beats'):
            raise ValueError('Verified Studio plan missing canonical story intent')
        beats={b['beat']:b for b in story['beats']}
        if (any(b.get('effect') not in LIBRARY['effects'] or not b.get('purpose') or b.get('source') not in {s['src'] for s in sources} for b in beats.values())
            or any(s.get('beat') not in beats for s in plan['shots'])):
            raise ValueError('Verified Studio plan missing bound viewer effect')
    if requested_series and plan.get('story',{}).get('series')!=requested_series:
        raise ValueError('Director did not preserve requested series')
    plan = apply_motion(plan, motion)
    plan['timeline_fps']=render.FPS
    if requested_series:plan['requested_series']=requested_series
    # Private sealed plan records voice direction in both production model paths.
    brief=cb.brief_for(plan['story']['series'],plan['story'].get('profile')) if owner_choices else cb.menu()
    plan['creative_brief']=brief
    plan['creative_brief_sha256']=hashlib.sha256(json.dumps(brief,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    if evidence_binding is not None:
        validate_handoff(dict(binding=evidence_binding,evidence=sources),media,staged_mapping)
        # Private plan retains the semantic evidence supplied to the Director
        # and exact content-addressed references to the complete native measurements.
        plan['source_context_handoff']=dict(binding=evidence_binding,evidence=sources)
        from source_analysis import shot_context
        shot_context(plan,'studio-analysis.json',staged_mapping,sources,apply=True)
        shot_context(plan,'studio-analysis.json',staged_mapping,sources)
        if os.environ.get('TF_CONTEXT_VFX')=='1':
            from context_vfx import resolve
            resolve(plan,sources,apply=True)
            resolve(plan,sources)
            if any(s.get('vfx') for s in plan['shots']):
                from source_analysis import check_tools
                check_tools(with_vfx=True)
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
    with open(reel,'rb') as result:
        rendered_sha256=hashlib.file_digest(result,'sha256').hexdigest()
    assessment=dict(status='awaiting_independent_voice_review',score=None,revisions=[],
                    voice_brief_sha256=plan['creative_brief_sha256'],
                    rendered_sha256=rendered_sha256,
                    scope='private rendered MP4 needs actual copy, timing, image and audio judgement; no automatic creative pass')
    plan['benchmark_review']=assessment
    json.dump(plan,open(os.path.join(out,'plan.json'),'w'),indent=1)
    json.dump(dict(model=MODEL, reviews=[], status='awaiting_owner_review',benchmark=assessment),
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
