"""One creative brief for the Director, assembled from the guidance that already exists (Jay 2026-12-16, #315).

Read-only. It adds no rules, templates or claims of its own. It joins the following sources:
  config/story_bible.json           the story, the series and their beats, plots, profiles
  config/running_jokes.json         personality, catch-up line, rhythm, rules, threads and beats
  templates/edit_library.json       cut principles, techniques (what/why/rule/avoid) and episode recipes
  templates/edit_examples/*.json    the measured hand-made examples (Major Score, Patina, Goodwill haul)
  src/data/social-posts.json        Jay's editorialStandards (voice, format, delivery)

    menu()                      every series the story step may choose from, one line each
    brief_for(series=...)       the full brief for the chosen series
    as_prompt(brief_or_menu)    the same, as text for a model prompt
    check_story(story, brief)   problems with a story-step plan; [] means it follows the brief

A story plan names its series, recipe, ordered beats with a purpose and the source each uses,
optionally one thread beat (callback) with the evidence present for it, and the ending.
"""
import hashlib
import re
import sys
import json
from pathlib import Path

from motion import F, FPS

ROOT = Path(__file__).resolve().parents[2]


def _load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8-sig"))


BIBLE = _load('config/story_bible.json')
JOKES = _load('config/running_jokes.json')
LIBRARY = _load('templates/edit_library.json')
STANDARDS = _load('src/data/social-posts.json').get('editorialStandards') or {}
TECHNIQUES = {t['id']: t for t in LIBRARY['techniques']}
RENDERABLE = {'studio_b'}  # what the Studio renderer can draw today; others are described, not promised


def _examples():
    from edit_examples import catalog
    return {key: example for group in catalog().values() for key, example in group.items()}


def identity():
    return dict(title=JOKES['title'], premise=JOKES['premise'], voice=JOKES['voice'],
                catch_up=JOKES['catch_up'], rhythm=JOKES['rhythm'], rules=JOKES['rules'],
                story=BIBLE['story'], standards=STANDARDS)


# The existing Golden Snapshots annotations and manifest carry real on-screen
# wording, visual placement and editorial choices. Never send their Drive IDs,
# item associations or historical prices as facts about a current source.
VOICE_CONTEXT = {
    "the_hunt": ("04","06","10","11"),
    "the_find": ("04","06","12"),
    "id_and_value": ("04","06","12"),
    "the_shop": ("01","02","03","07"),
    "selling_consignment": ("01","02","03"),
    "behind_the_scenes": ("05","08","11","14"),
    "results_followups": ("01","09","10","12"),
    "santa_cruz_resources": ("13","11"),
    "photography_vintage_soul": ("12","14"),
    "community": ("13","07","12"),
}


def voice_references(series=None):
    records=_load("config/jays_voice.json")
    manifest={r["id"]:r for r in _load("scripts/story_history/approved_creative.json")}
    content=BIBLE["series"][series]["content_type"] if series else None
    chosen=VOICE_CONTEXT.get(content,())
    if series=="Lowered_Expectations": chosen=("09","10","06")
    if series=="Twenty_Dollar_Come_Up": chosen=("06","10","04")
    result=[]
    for record in records:
        ref=manifest.get(record["video_id"])
        if not ref or ref.get("reference_role") != "reference" or ref["name"]!=record["video"]:
            continue
        moments=[m for m in record["moments"]
                 if not series or m["id"].split("-")[1] in chosen]
        if not moments:
            continue
        # Before choosing a story, use one representative moment per reference.
        # The selected treatment gets the linked sequence, not a cut template.
        result.append(dict(choice=ref["notes"]["creative_choice"],
                           moments=[{k:m[k] for k in ("id","second","words","screen")}
                                    for m in (moments if series else moments[:1])]))
    return result


def spoken_context(sources):
    """Jay's own words as one more source for the Thrifty Flippaz voice (Jay, 2026-12-25): context to draw on
    freely, never a script, a quota or a word-for-word requirement."""
    here,near=[],[]
    for s in sources:
        name=s.get('src','clip')
        for c in s.get('unattributed_speech_context') or []:
            here.append(f"- {name} at {c['start_ms']/1000:.1f}s: {c['text']}")
        for c in (s.get('indexed_context') or {}).get('said_nearby') or []:
            line=f"- {abs(c['minutes_away'])} min {'later' if c['minutes_away']>0 else 'earlier'}: {c['text']}"
            if line not in near:near.append(line)
    if not here and not near:return ''
    out=["JAY'S OWN WORDS WHILE FILMING: another layer of context for the Thrifty Flippaz voice.",
         "Let them inform what the story is, what he cares about, the attitude, the rhythm and the joke. Quote a line, paraphrase it, "
         "answer it, build on it, play against it or leave it out, whichever serves this piece. They are not a script and nothing here has to appear. "
         "The finished copy is still Thrifty Flippaz.",
         "The recognizer can mishear, and another person may be talking. A price, sale, brand or date said here still needs the usual evidence before it is shown as fact."]
    if here:out+=["In these clips:"]+here[:60]
    if near:out+=["Elsewhere on the same outing:"]+near[:24]
    return "\n".join(out)


def identity_prompt(brief):
    i=brief["identity"]
    out=["WHO THIS IS",i["title"],i["premise"],"Voice: "+i["voice"],
         "Catch-up line: "+i["catch_up"],"Story: "+i["story"]]
    if i["standards"]:
        out += ["Jay's editorial standards:"]+[f"- {k}: {v}" for k,v in i["standards"].items()]
    out += ["Rhythm:"]+["- "+r for r in i["rhythm"]]+["Rules:"]+["- "+r for r in i["rules"]]
    out += ["", "HISTORICAL GOLDEN SNAPSHOTS — ACTUAL WORDS AND DELIVERY; references only, not facts about today's footage. Adapt the editorial mechanism and visual delivery to the actual footage; never recreate a reference scene, card or layout, or borrow the lines, evidence or historical numbers."]
    for r in brief.get("voice_references",[]):
        out.append("- Decision: "+r["choice"])
        for m in r["moments"]:
            out.append("  "+m["id"]+" at "+str(m["second"])+"s: "+m["words"]+" | "+m["screen"])
    return "\n".join(out)


def owner_named_no_find_story(story,facts):
    # An actual owner note is required, not the model's own source summary.
    # Lexical verification cannot itself prove that the incident is notable;
    # the actual candidate remains review-only.
    actual=" ".join(facts.casefold().split())
    for row in story.get("thread_evidence") or []:
        if (isinstance(row,dict) and row.get("key")=="owner_requested_empty_handed_story"
                and row.get("source")=="owner_notes"):
            quote=" ".join(str(row.get("quote") or "").casefold().split()).rstrip(".!?")
            if len(quote)>=12 and re.search(r"(?<![\w])"+re.escape(quote)+r"(?=$|[\s,.!?;:])",actual):
                return True
    return False


def menu():
    """The choices for the story step: pick the series that the footage actually supports."""
    return dict(identity=identity(), voice_references=voice_references(), series={
        name: dict(content_type=s['content_type'], goal=JOKES['surfaces'][s['content_type']]['goal'],
                   plot=BIBLE['plots'].get(s.get('plot_id'), ''), beats=[b[2] for b in s['beats']],
                   seconds=s.get('seconds'), note=s.get('note', ''),profiles=s['profiles'])
        for name, s in BIBLE['series'].items()},
        recipes=sorted(LIBRARY['episode_recipes']))


def _technique(tid):
    t = TECHNIQUES[tid]
    return dict(id=tid, name=t['name'], kind=t['kind'], effects=t['effects'], what=t['what'], why=t['why'], rule=t['rule'], avoid=t['avoid'],
                renderable=t['status'] in RENDERABLE and t.get('eligible', True),
                how=t.get('how', ''), benchmark=t.get('benchmark', ''))


def profile_parameters(profile):
    """Only active, benchmark-compatible controls from the existing profile.
    30fps and house type stay measured Studio constants, not legacy Remotion values."""
    raw=_load(BIBLE['profiles'][profile])
    return dict(fps=FPS, cut_rhythm_sec=raw['cut_rhythm_sec'], transition=raw['transition'],
                grade={k:raw['grade'][k] for k in ('contrast','red','blue')},
                quiet_bed_db=raw['quiet_bed_db'])


def brief_for(series, profile=None):
    if series not in BIBLE['series']:
        raise ValueError('Unknown series: ' + str(series))
    s = BIBLE['series'][series]
    content = s['content_type']
    surface = JOKES['surfaces'][content]
    profile = profile or s['profiles'][0]
    if profile not in s['profiles']:raise ValueError('Profile is not offered for this series')
    threads = [dict(id=t['id'], title=t['title'], premise=t['premise'], visual=t.get('visual', ''),
                    bridge=t.get('bridge', ''), beats=[dict(id=b['id'], stage=b['stage'], trigger=b['trigger'],
                                                            requires=b['requires'], example=b['example'])
                                                       for b in t['beats']])
               for t in JOKES['threads'] if t['id'] in s.get('editorial_threads',surface['threads'])]
    examples = _examples()
    return dict(
        identity=identity(), voice_references=voice_references(series),
        series=dict(name=series, content_type=content, goal=surface['goal'], treatment=surface['treatment'],
                    plot=BIBLE['plots'].get(s.get('plot_id'), ''), seconds=s.get('seconds'),
                    beats=[dict(id=b[2], start=b[0], end=b[1]) for b in s['beats']], note=s.get('note', ''),
                    recipe=s.get('studio_recipe')),
        profile=dict(name=profile, look=JOKES['visual_language'][profile],
                     preferred_cut_seconds=_load(BIBLE['profiles'][profile])['cut_rhythm_sec'],
                     parameters=profile_parameters(profile)),
        effects=LIBRARY['effects'], techniques=[_technique(tid) for tid in TECHNIQUES],
        recipes={name: [_technique(t) for t in ids] for name, ids in LIBRARY['episode_recipes'].items()},
        principles=[p['rule'] for p in LIBRARY['principles']],
        threads=threads,
        examples=[dict(id=key, treatment=e['treatment'], category=e['category'], matches=e['category'] == content,
                       use_when=e['use_when'], avoid_when=e['avoid_when'], fps=FPS, reference_fps=e['fps'], source=e['source'],
                       steps=[dict(id=st['id'], technique=st['technique'], frames=F(st['frames']),
                                   seconds=round(st['frames'] / e['fps'], 2),
                                   direction=st.get('direction', ''), cues={k: F(v) for k, v in st.get('cues', {}).items()},
                                   requires=st['requires'], optional=st.get('optional'),
                                   repeat=st.get('repeat', 1), retime=st.get('retime', False)) for st in e['steps']])
                  for key, e in sorted(examples.items()) if e['category'] == content])


def resolve_thread(story, facts, sources, aliases, bundle, callbacks):
    """Join the existing thread chooser to source-bound evidence and confirmed
    receipt history. Model-suggested quotes must exist verbatim in the actual
    owner notes/transcript or indexed source. Missing evidence stays missing."""
    sys.path.insert(0,str(ROOT/'scripts'))
    from editorial.continuity import brief as continuity_brief
    here=brief_for(story['series'])
    permitted={key for thread in here['threads'] for beat in thread['beats'] for key in beat['requires']}
    source_by_name={s['src']:s for s in sources}
    def norm(v):return ' '.join(str(v).casefold().split())
    evidence={}
    for row in story.get('thread_evidence') or []:
        if not isinstance(row,dict) or row.get('key') not in permitted:continue
        quote=norm(row.get('quote',''))
        alias=row.get('source')
        if row.get('key')=='owner_requested_empty_handed_story' and alias!='owner_notes':continue
        if alias=='owner_notes':
            actual=norm(facts)
        elif alias in aliases:
            src=source_by_name[aliases[alias]]
            actual=norm(json.dumps({k:src.get(k) for k in ('description','objects','moments','analyzed_report')},ensure_ascii=False))
        else:continue
        # Accept sentence-end punctuation differences, not changed words or
        # partial numbers ($20 must not match $200 or $20.50).
        phrase=quote.rstrip('.!?')
        match=re.search(r'(?<![\w$])'+re.escape(phrase)+r'(?=$|\s|[,;:!?](?!\d)|\.(?!\d)|["}\]])',actual) if len(phrase)>=6 else None
        if match:
            clause=re.split(r'[;!?\n]|\.(?!\d)',actual[:match.start()])[-1]+phrase+re.split(r'[;!?\n]|\.(?!\d)',actual[match.end():])[0]
            # A quotation embedded in a negated clause is not positive evidence.
            # No truth inference from a substring. Keep negative/ambiguous cases out.
            if re.search(r"\b(?:not|never|no|didn['’]t|wasn['’]t|haven['’]t|cannot|can['’]t|if|might|may|could|maybe|hypothetical|supposedly|allegedly)\b",clause):
                continue
            evidence[row['key']]=str(alias)+':'+hashlib.sha256(match.group().encode()).hexdigest()[:16]
    receipts=[]
    for c in callbacks:
        record=c.get('receipt',{}).get('creative',{})
        thread=record.get('thread') or {}
        if c.get('published_at') and c.get('destination_id') and thread.get('beat'):
            receipts.append(dict(destination_id=c['destination_id'],creative_id=c['story_id'],
                                 story=record.get('bundle'),beat=thread['beat']))
    return continuity_brief(dict(story=bundle or story['series'],series=story['series'],stage='review',
                                 sources=list(aliases),evidence=evidence),receipts).get('callback')


def full():
    """Everything a story step needs before it has chosen a series: the series menu plus the
    series-independent craft (recipes, principles, every thread). Exact edit timing waits until a series is chosen."""
    any_series = next(iter(BIBLE['series']))
    craft = brief_for(any_series)
    threads = [dict(id=t['id'], title=t['title'], premise=t['premise'], visual=t.get('visual', ''),
                    bridge=t.get('bridge', ''), beats=[dict(id=b['id'], stage=b['stage'], trigger=b['trigger'],
                                                            requires=b['requires'], example=b['example'])
                                                       for b in t['beats']]) for t in JOKES['threads']]
    return dict(menu(), recipes=craft['recipes'], principles=craft['principles'], threads=threads,
                effects=craft['effects'], techniques=craft['techniques'],
                examples=[], looks=JOKES['visual_language'])


def benchmark_sheets_for(brief):
    """Only show visual timing sheets linked to the selected measured examples."""
    sheets={'major_score_v4': 'major-score-frames-2s.jpg',
            'patina_v6': 'patina-frames-1s.jpg'}
    return [sheets[e['id']] for e in brief['examples'] if e['matches'] and e['id'] in sheets]


def as_prompt(brief):
    """Plain text for a model. Same content as the dict, nothing added."""
    out = identity_prompt(brief).splitlines()
    if 'series' in brief and isinstance(brief['series'], dict) and 'name' not in brief['series']:
        out += ['', 'CHOOSE ONE SERIES THE FOOTAGE ACTUALLY SUPPORTS']
        for name, s in brief['series'].items():
            out.append(f"- {name} ({s['content_type']}): {s['goal']} Beats: {' > '.join(s['beats'])}. {s['plot']} {s['note']} Compatible profiles: {', '.join(s['profiles'])}.".strip())
        if not isinstance(brief['recipes'], dict):
            out.append('Recipes: ' + ', '.join(brief['recipes']))
            return '\n'.join(out)
        out += ['Looks:'] + [f'- {k}: {v}' for k, v in brief['looks'].items()] + ['', 'HOW A CUT IS JUDGED']
    else:
        s = brief['series']
        out += ['', f"SERIES {s['name']}: {s['goal']} {s['treatment']}", 'Plot: ' + s['plot'],
                'Beats in order: ' + ' > '.join(b['id'] for b in s['beats']), 'Note: ' + s['note'],
                'Reference beat ranges (not a fixed script): '+json.dumps(s['beats']),
                f"Look ({brief['profile']['name']}): {brief['profile']['look']}",
                'Preferred rhythm in seconds (adapt to the current legal 30fps slots): '+json.dumps(brief['profile']['preferred_cut_seconds']), '', 'HOW A CUT IS JUDGED']
    out += ['- ' + p for p in brief['principles']]
    out += ['', 'VIEWER EFFECT -> EXISTING TECHNIQUES (choose the effect for each story beat first)']
    for effect,meaning in brief['effects'].items():
        usable=[t['id'] for t in brief['techniques'] if effect in t['effects'] and t['renderable']]
        out.append(f"- {effect}: {meaning}. Available Studio techniques: {', '.join(usable) or '(none)'}.")
    out += ['', 'RECIPES (suggested techniques, not fixed templates)']
    for name, techniques in brief['recipes'].items():
        out.append(name + ': '+', '.join(t['id'] for t in techniques))
    out += ['', 'FULL TECHNIQUE LIBRARY (what / why / rule / avoid; do not request unavailable effects)']
    for t in brief['techniques']:
        out.append(f"  - {t['id']}{'' if t['renderable'] else ' [not renderable yet]'} "
                   f"({t['kind']}; effects: {', '.join(t['effects'])}): {t['what']} Why: {t['why']} "
                   f"Rule: {t['rule']} Avoid: {t['avoid']}"+
                   (f" Render using: {t['how']}" if t['renderable'] and t['how'] else ''))
    out += ['', 'RUNNING THREADS (use at most one callback, only when its evidence is present)']
    for t in brief['threads']:
        out.append(f"- {t['id']} ({t['title']}): {t['premise']} {t['visual']}".strip())
        out += [f"    {b['id']} [{b['stage']}] when: {b['trigger']}; needs: {', '.join(b['requires'])}; e.g. \"{b['example']}\""
                for b in t['beats']]
    out += ['', 'Frame counts inside technique notes are 24 fps reference measurements; multiply by 1.25 for this 30 fps timeline.']
    out += ['', 'MEASURED EXAMPLES (optional craft references, never templates or required timings)']
    if not brief['examples']:
        out.append('No measured edit selected for this decision. Use the actual footage, historical creative references and applicable techniques; do not fall back to an unrelated example.')
    for e in brief['examples']:
        out.append(f"- {e['id']} ({e['treatment']}{', same kind of story' if e['matches'] else ''}): use when {e['use_when']} "
                   f"Avoid when {e['avoid_when']}")
        out.append(f"  Source: {e['source']}; measured at {e['reference_fps']} fps, shown at Studio's {e['fps']} fps. Cues are offsets from each shot start.")
        for st in e['steps']:
            out.append(f"    {st['id']} {st['frames']} frames ({st['seconds']}s) {st['technique']}: {st['direction']}"
                       f" Evidence required: {', '.join(st['requires'])}."
                       f" Cue frames: {json.dumps(st['cues'], sort_keys=True)}."
                       + (f" Optional group: {st['optional']}." if st['optional'] else '')
                       + (f" Reference repeat: {st['repeat']}." if st['repeat'] != 1 else '')
                       + (" Retime cues to the new source action." if st['retime'] else ''))
    return '\n'.join(out)


def check_story(story, brief):
    """Problems with a story-step plan against the brief. The Director revises until this is empty."""
    problems = []
    if not isinstance(story, dict):
        return ['story plan must be an object']
    s = brief['series']
    if story.get('series') != s['name']:
        problems.append(f"series must be {s['name']}")
    if story.get('profile') and story['profile'] != brief['profile']['name']:
        problems.append('Profile must match the selected series brief')
    recipe = story.get('recipe')
    if recipe not in brief['recipes']:
        problems.append('recipe must be one of ' + ', '.join(brief['recipes']))
    elif s['recipe'] and recipe != s['recipe']:
        problems.append(f"{s['name']} uses the {s['recipe']} recipe")
    order = [b['id'] for b in s['beats']]
    beats = story.get('beats')
    if not isinstance(beats, list) or not beats:
        problems.append('beats must list the story in order')
        beats = []
    seen = [b.get('beat') for b in beats if isinstance(b, dict)]
    unknown = [b for b in seen if b not in order]
    if unknown:
        problems.append('unknown beats: ' + ', '.join(map(str, unknown)))
    known = [b for b in seen if b in order]
    if known != sorted(known, key=order.index):
        problems.append('beats are out of series order')
    for missing in [b for b in order if b not in seen]:
        problems.append('missing beat: ' + missing)
    for b in beats:
        if not isinstance(b, dict) or not str(b.get('purpose', '')).strip() or not str(b.get('source', '')).strip():
            problems.append('every beat needs a purpose and a source')
            break
    callback = story.get('callback')
    if callback and callback.get('story_id') and not any(callback.get(k) for k in ('beat','evidence')):
        if callback.get('thread') and callback['thread'] not in {t['id'] for t in brief['threads']}:
            problems.append('Historical callback thread must be offered for this series')
    elif callback:
        thread = next((t for t in brief['threads'] if t['id'] == callback.get('thread')), None)
        beat = thread and next((b for b in thread['beats'] if b['id'] == callback.get('beat')), None)
        if not beat:
            problems.append('callback must name a thread beat offered for this series')
        else:
            present = set(callback.get('evidence') or [])
            lacking = [r for r in beat['requires'] if r not in present]
            if lacking:
                problems.append(f"callback {thread['id']}/{beat['id']} lacks evidence: " + ', '.join(lacking))
    if not str(story.get('ending', '')).strip():
        problems.append('name the ending: the dry last beat or payoff')
    return problems


def check_shots(story, shots, sources=()):
    """Shots must carry the story: each names its beat ("hook" first, "ending" last allowed),
    beats appear in story order, and every story beat gets at least one shot.
    sources: the valid source aliases a story beat may name."""
    beats = [b.get('beat') for b in story.get('beats') or [] if isinstance(b, dict)]
    problems = []
    if sources:
        bad = [b.get('source') for b in story.get('beats') or []
               if isinstance(b, dict) and b.get('source') not in sources]
        if bad:
            problems.append('story beat sources must be source aliases: ' + ', '.join(map(str, bad)))
    named = []
    for i, shot in enumerate(shots):
        beat = shot.get('beat')
        if beat == 'hook' and i == 0 or beat == 'ending' and i == len(shots) - 1:
            continue
        if beat not in beats:
            problems.append(f'shot {i}: name the story beat it serves ({", ".join(beats)})')
            continue
        named.append(beat)
    if named != sorted(named, key=beats.index):
        problems.append('shots must follow the story beat order')
    for beat in beats:
        if beat not in named:
            problems.append(f'story beat {beat} has no shot')
    return problems


# These are evidence/connection checks, not an automated humor score. The
# actual visual benchmark reviewer still decides whether the story lands.
def editorial_problems(plan, sources):
    story=plan.get('story',{});shots=plan.get('shots',[])
    if not shots:return ['Editorial: no visual sequence']
    common=set('a an the and or of to for from in on by as is are was were be been it its with at this that these those my i me you your he she we our they them his her their then now next here there some something stuff thing things great nice good ready more another into over just really very today tomorrow yesterday again actual real really look looking see show shot frame clip footage action cut transition continue story beat view viewer picture source evidence moment details detail found find going went get got take taking'.split())
    def terms(text):
        return {w.rstrip('s') for w in re.findall(r'\$?\d+(?:\.\d+)?|[a-z]{3,}',str(text).casefold())
                if w not in common}
    def copy(s):
        # Count only text that the selected renderer piece actually draws.
        keys={'hook':('lines',),'tag':('lines',),'callout':('label',),'reveal':('lines',),
              'gag_card':('caption','lines'),'signoff':('lines','foot'),'sticker':('lines','tag'),
              'ladder':('lines','rows'),'stat':('lines','rows')}.get(s.get('piece'),())
        return ' '.join(str(s.get(k) or '') for k in keys)
    arc=terms(' '.join(str(story.get(k,'')) for k in ('setup','turn','payoff','journey')))
    setup=terms(story.get('setup',''))
    beats={b['beat']:b for b in story.get('beats',[])}
    visible=[copy(s) for s in shots]
    on_screen=terms(' '.join(visible)); problems=[]
    known={s['src']:s for s in sources}
    def actual(shot):
        src=known.get(shot.get('src'),{})
        # Only include observed moments overlapping the actual selected range.
        # Source-wide labels may supply context, never invented dialogue.
        at=shot.get('at',0); end=at+shot.get('dur',0)
        moments=[str(m.get('description') or '') for m in (src.get('moments') or []) if
                 isinstance(m,dict) and isinstance(m.get('start'),(int,float))
                 and isinstance(m.get('end'),(int,float)) and m['start']<end and m['end']>at]
        indexed=src.get('indexed_context',{}).get('moments',[])
        moments += [str(m.get('evidence') or '')+' '+str(m.get('tags',{}).get('object',[])) for m in indexed
                    if m.get('scope')=='review' and type(m.get('start_ms')) is int and type(m.get('end_ms')) is int
                       and m['start_ms']/1000<end and m['end_ms']/1000>at]
        if src.get('moments') or indexed:return terms(' '.join(moments))
        return terms(str(src.get('description',''))+' '+str(src.get('objects',[])))
    visual=set().union(*(actual(s) for s in shots))
    alias={s['src']:f's{n:02d}' for n,s in enumerate(sources,1)}
    def observed(shot):
        """Also what the Director saw in the frames and what is said in the shot. An unnamed clip has no saved
        description, which is not a missing connection. This supports the story, never a fact or a thread."""
        src=known.get(shot.get('src'),{});at=shot.get('at',0);end=at+shot.get('dur',0)
        said=[c['text'] for c in src.get('unattributed_speech_context') or [] if c['start_ms']/1000<end and c['end_ms']/1000>at]
        return actual(shot)|terms(str((plan.get('sources_seen') or {}).get(alias.get(shot.get('src')),''))+' '+' '.join(said))
    observed_all=set().union(*(observed(s) for s in shots))
    # A real specific opening image can establish the stake better than a caption.
    # Never count a generic brand kicker or a poster caption as visual evidence.
    if setup and not (terms(visible[0])|observed(shots[0])) & setup:
        problems.append('Editorial: hook must establish a specific stake from the locked setup in copy or observed picture')
    if arc and not (on_screen|observed_all) & arc:
        problems.append('Editorial: visible copy and actual source observations never communicate the locked story')
    thread=story.get('thread_direction')
    if thread:
        cue=terms(str(thread.get('bridge',''))+' '+str(thread.get('sample_only') or ''))
        picture_cue=terms(thread.get('visual',''))
        if cue and not (on_screen&cue or visual&picture_cue):
            problems.append('Editorial: resolved '+str(thread['beat'])+' never reaches visible copy or supporting observed picture')
    def context(shot):
        return observed(shot)|terms(str(beats.get(shot.get('beat'),{}).get('purpose',''))+' '+copy(shot))
    for i,j in enumerate(plan.get('boundaries',[])):
        why=str(j.get('why',''))
        if len(why.split())<4 or not terms(why)&(context(shots[i])|context(shots[i+1])|arc):
            # Montage internals are mechanically compiled from the real sequence.
            if not (shots[i].get('montage_curve') and shots[i+1].get('montage_curve')):
                problems.append(f'Editorial: boundary {i+1} lacks a specific connection to its adjacent action or story')
    return problems


def story_problems(plan, sources=()):
    """Full story check for a Director plan: the story plan itself, then its shots."""
    story = plan.get('story')
    if not isinstance(story, dict) or story.get('series') not in BIBLE['series']:
        return ['Start with "story": choose a series from the menu, then its recipe, beats, ending']
    try:brief=brief_for(story['series'],story.get('profile'))
    except ValueError:return ['Profile is not offered for this series']
    return check_story(story, brief) + check_shots(story, plan.get('shots') or [], sources)


if __name__ == '__main__':
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    print(as_prompt(brief_for(sys.argv[1]) if len(sys.argv) > 1 else menu()))
