"""AI director + reviewer for the Thrifty Flippaz studio (Jay 2026-12-13).

The AI only writes and revises a plan made of pieces from render.PIECES. render.py makes
every pixel. Rules: docs/VIDEO_BENCHMARKS.md.

    python3 scripts/studio/direct.py media_dir out_dir "notes from Jay"

Writes out_dir/plan.json, out_dir/reel.mp4, out_dir/review.json.
Needs OPENAI_API_KEY. STUDIO_MODEL overrides the model (default gpt-4o).
"""
import base64, json, os, re, subprocess, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BENCH = open(os.path.join(ROOT, 'docs', 'VIDEO_BENCHMARKS.md')).read()
MODEL = os.environ.get('STUDIO_MODEL', 'gpt-4o')


def ai(messages, json_out=True):
    body = dict(model=MODEL, temperature=0.4, messages=messages)
    if json_out:
        body['response_format'] = {'type': 'json_object'}
    req = urllib.request.Request('https://api.openai.com/v1/chat/completions', json.dumps(body).encode(),
                                 {'Authorization': 'Bearer ' + os.environ['OPENAI_API_KEY'],
                                  'Content-Type': 'application/json'})
    r = json.load(urllib.request.urlopen(req, timeout=180))
    txt = r['choices'][0]['message']['content']
    print('AI usage:', r.get('usage'))
    return json.loads(txt) if json_out else txt


def img_part(path):
    return dict(type='image_url', image_url=dict(url='data:image/jpeg;base64,' +
                base64.b64encode(open(path, 'rb').read()).decode(), detail='high'))


def duration(p):
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p],
                                capture_output=True, text=True).stdout.strip() or 0)


def survey(media, work):
    """Contact sheet per clip (1 frame/s, stamped), stills list, transcripts."""
    os.makedirs(work, exist_ok=True)
    sources, sheets, words = [], [], []
    for name in sorted(os.listdir(media)):
        p = os.path.join(media, name)
        if render.is_video(p):
            d = duration(p)
            sources.append(dict(src=name, kind='video', seconds=round(d, 2)))
            step = max(1.0, d / 48)
            sheet = os.path.join(work, name + '.sheet.jpg')
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', p, '-vf',
                            f"fps=1/{step},scale=200:-1,drawtext=text='{name} %{{pts\\:hms}}':x=4:y=4:fontsize=13:fontcolor=yellow:box=1:boxcolor=black,tile=8x6",
                            '-frames:v', '1', sheet], check=True)
            sheets.append(sheet)
            tp = os.path.splitext(p)[0] + '.transcript.json'
            if os.path.exists(tp):
                for s in json.load(open(tp)):
                    words.append(f"{name} {s['start']:.1f}-{s['end']:.1f}s: {s['text']}")
        elif name.lower().endswith(('.jpg', '.jpeg', '.png')):
            sources.append(dict(src=name, kind='still'))
            sheets.append(p)
    return sources, sheets, words


SYSTEM = """You are the director of the Thrifty Flippaz video studio. You turn one day's raw footage into
one finished vertical Reel that matches the house benchmarks below in look and quality, with its own story.
You never draw anything: you write a plan of shots, each using ONE piece from the piece library, and a
script renders it. Rules:
- Pick ONE treatment that fits the material (hunt, product doc, sale reveal, comedy, BTS, ...).
- Every fact on screen (prices, brands, dates, places, counts) must come from Jay's notes, the transcript
  or something clearly readable in the footage. Never invent a price, brand, sale or date.
- Each shot's dur is a multiple of 1.25 s. Total 15-30 s. Hook in the first 2.5 s, a payoff, a punchline ending.
- 'at' is the start second inside a video source; pick moments where the subject is clear (use the stamped sheets).
  Stills take no 'at'. Use each moment once; prefer variety.
- Headline lines are short (2-5 words each), dry, self-aware; line 1 white, line 2 gold. End lines with a period.
- Kickers are 'PLACE / DATE' or 'SOURCE / PRICE'.
- Only use ladder/stat/chat when real numbers or a real conversation exist.
- Don't show a screenshot that has buyer names, usernames or order numbers.
Return JSON: {"treatment": "...", "why": "...", "shots": [ {"piece": "...", "src": "...", "at": 0, "dur": 2.5, ...piece fields} ]}

PIECE LIBRARY (piece: what it is. fields):
""" + '\n'.join(f'- {k}: {v}' for k, v in render.PIECES.items()) + "\n\nHOUSE BENCHMARKS:\n" + BENCH


def numbers(text):
    return set(re.findall(r'\d+(?:\.\d+)?', text.replace(',', '')))


def strings(shot):
    out = []
    for k, v in shot.items():
        if k in ('piece', 'src', 'at', 'dur', 'frac', 'gold', 'struck', 'me', 'pos'):
            continue
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, list):
            for x in v:
                out += [x] if isinstance(x, str) else [str(y) for kk, y in x.items() if kk not in ('frac', 'gold', 'struck', 'me')]
    return out


def validate(plan, sources, facts):
    """Fix what can be fixed (grid, clamps); return a list of problems the director must fix."""
    probs, known = [], {s['src']: s for s in sources}
    allowed = numbers(facts)
    total = 0
    for i, s in enumerate(plan.get('shots', [])):
        if s.get('piece') not in render.PIECES:
            probs.append(f"shot {i}: unknown piece {s.get('piece')}"); continue
        if s.get('src') and s['src'] not in known:
            probs.append(f"shot {i}: unknown src {s['src']}"); continue
        s['dur'] = render.snap(s.get('dur', 2.5))
        src = known.get(s.get('src'))
        if src and src['kind'] == 'video':
            s['at'] = max(0.0, min(float(s.get('at', 0)), max(src['seconds'] - s['dur'], 0)))
            if src['seconds'] < s['dur']:
                probs.append(f"shot {i}: {s['src']} is only {src['seconds']} s, shorter than dur {s['dur']}")
        total += s['dur']
        for t in strings(s):
            bad = [n for n in numbers(t) if n not in allowed]
            if bad:
                probs.append(f"shot {i}: number(s) {bad} in '{t}' are not in Jay's notes or the transcript; remove them")
    if not 15 <= total <= 30:
        probs.append(f'total length {total}s; must be 15-30 s')
    return probs


def shot_ends(video, plan, work):
    t, paths = 0.0, []
    for i, s in enumerate(plan['shots']):
        t += s['dur']
        p = os.path.join(work, f'end{i:02d}.jpg')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(t - 0.1), '-i', video, '-frames:v', '1',
                        '-vf', 'scale=270:-1', p], check=True)
        paths.append(p)
    sheet = os.path.join(work, 'review_sheet.jpg')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-pattern_type', 'glob', '-i', os.path.join(work, 'end*.jpg'),
                    '-vf', 'tile=6x3', '-frames:v', '1', sheet], check=True)
    for p in paths:
        os.remove(p)
    return sheet


def main(media, out, notes):
    work = os.path.join(out, 'work')
    sources, sheets, words = survey(media, work)
    facts = notes + '\n' + '\n'.join(words)
    user = [dict(type='text', text=f"Jay's notes: {notes or '(none)'}\nSources: {json.dumps(sources)}\n"
                 f"Transcript:\n" + ('\n'.join(words) or '(no speech)') +
                 "\nThe images are the sources: stamped contact sheets for videos (1 frame per step), then stills.")]
    sheets.sort(key=lambda p: not p.endswith('.sheet.jpg'))  # video sheets first
    user += [img_part(p) for p in sheets[:10]]
    msgs = [dict(role='system', content=SYSTEM), dict(role='user', content=user)]
    plan = None
    for attempt in range(3):
        plan = ai(msgs)
        probs = validate(plan, sources, facts)
        print('plan attempt', attempt, 'problems:', probs)
        if not probs:
            break
        msgs += [dict(role='assistant', content=json.dumps(plan)),
                 dict(role='user', content='Fix these problems and return the whole plan again: ' + '; '.join(probs))]
    if validate(plan, sources, facts):
        raise SystemExit('director could not produce a valid plan: ' + '; '.join(validate(plan, sources, facts)))
    reel = os.path.join(out, 'reel.mp4')
    render.render(plan, media, reel)
    # one review round against the benchmarks
    sheet = shot_ends(reel, plan, work)
    review = ai([dict(role='system', content='You review Thrifty Flippaz Reels against the house benchmarks. '
                      'Image: the last frame of each shot of the render, in order. Check: hook in the first 2.5 s, '
                      'readable text, story clear without sound, a payoff, a punchline ending, subject visible in '
                      'each shot, no repeated shots, captions dry and short. Return JSON {"score": 0-10, '
                      '"revisions": ["specific change to the plan", ...]} (empty list if it is good).\n\n' + BENCH),
                 dict(role='user', content=[dict(type='text', text='Plan: ' + json.dumps(plan)), img_part(sheet)])])
    print('review:', review)
    if review.get('revisions') and review.get('score', 10) < 8:
        msgs += [dict(role='assistant', content=json.dumps(plan)),
                 dict(role='user', content='Reviewer requests: ' + '; '.join(review['revisions']) +
                      '. Return the whole revised plan, same rules.')]
        revised = ai(msgs)
        if not validate(revised, sources, facts):
            plan = revised
            render.render(plan, media, reel)
            review['revised'] = True
    json.dump(plan, open(os.path.join(out, 'plan.json'), 'w'), indent=1)
    json.dump(review, open(os.path.join(out, 'review.json'), 'w'), indent=1)
    print('done', reel)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else '')
