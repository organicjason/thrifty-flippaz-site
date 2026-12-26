"""Frame-exact optional owner Studio directives and bounded context lookup. No model calls."""
import math
from copy import deepcopy

import evidence
from motion import F, FPS, BRIDGE_F, GRID_S, HANDLE_F, MIN_FOOTAGE_F, to_frames

GRID_F=to_frames(GRID_S)
PICTURE=('cut','match_cut','whip_pan','flash_cut','zoom_punch','cross_dissolve')
RAMPS=('none','snap_in','hero_slowmo','ramp_out','land','launch')
ANCHORS=('grid','attack')
CURVES=('linear','exponential')
GUIDANCE="""OPTIONAL DETERMINISTIC EDIT CONTROLS (use only when the story needs them):
sync_anchor attack on a picture boundary snaps to a measured music attack within 14 frames;
on a graphic shot it shifts an existing emphasis entrance, never truncating readable text.
grid/null keeps original timing. No inferred downbeats. Only use boundary snap on
non-screen, non-speaking footage/stills. speed_ramp snap_in / hero_slowmo / ramp_out
remaps a selected video interval with a smooth curve; it mutes that shot's original sound,
so never use it on speech or reviewed screen evidence. land eases from fast to exactly real speed so a spoken or sung line can start clean on the next shot; launch speeds away after it. null/none keeps original speed.
Boundary picture can be cut, match_cut, whip_pan, flash_cut, zoom_punch, cross_dissolve;
eight-frame visual bridges, no source-window expansion, avoid screen/evidence transitions.
For an accelerating montage, set montage_curve to exponential or linear on at least three consecutive
plain footage shots of the SAME beat (each uses a selected legal 1.25s slot, photo or video);
or represent the same sequence as a single plain footage shot with montage_slots listing at least three ordered legal slot IDs (first equals slot). Other shots null. Compiler makes a 1.2s to 0.18s acceleration, preserving the meaningful
selected instant, with attack snapping only if it retains the acceleration. Never montage a
transaction, speech or screen crop. Photo focal motion remains available. History callback:
choose a confirmed offered story_id and reason in story.callback; place callback_flashback
on exactly one non-screen footage shot >= 2.5s. A 1.5s muted inset uses the confirmed video;
do not assert prices or facts beyond current verified evidence. Omit effects when unsuitable.
CONDENSE THE JOURNEY: lay a stage out in full first, then squeeze it. From a clip that travels (a walk, a drive, a carry),
choose at least two moments in the order they happened, such as where it starts and where it arrives or what he says on the way.
The compiler plays the movement between them, sped up and muted, instead of cutting it out. Do not settle for the one piece
that supports a line, and do not repeat one view of the same thing while footage of it moving goes unused."""
def frames(s):
    return to_frames(s['dur'])

def source_frames(s):
    return to_frames(s.get('source_dur',s.get('dur',0)))

def ramp_positions(n,m,preset):
    """Monotonic source positions inside exactly m decoded frames; endpoint-preserving."""
    if n<=0 or m<=0 or preset not in RAMPS:
        raise ValueError('Invalid source time map')
    if preset in ('land','launch') and m>n:
        # land: fast, easing to exactly real speed as the next moment starts. launch: the reverse, leaving one.
        u=[i/max(1,n-1) for i in range(n)];extra=(m-1)/max(1,n-1)-1
        ease=lambda v:v+extra*(1-(1-v)**3)
        return [(n-1)*(ease(v) if preset=='land' else (m-1)/max(1,n-1)-ease(1-v)) for v in u]
    def curve(u):
        if preset=='snap_in': return 1-(1-u)**2
        if preset=='ramp_out': return u*u
        if preset=='hero_slowmo': return u+0.85*math.sin(2*math.pi*u)/(2*math.pi)
        return u
    return [(m-1)*curve(i/max(1,n-1)) for i in range(n)]

def montage_lengths(count,curve):
    if count<3 or curve not in CURVES: raise ValueError('Invalid montage')
    return [round(FPS*(1.2*(.18/1.2)**(i/(count-1)) if curve=='exponential' else
                       1.2+(.18-1.2)*i/(count-1))) for i in range(count)]

def nearest(target, music, lo, hi, radius=F(11)):
    if not music: return None
    timing=music.get('timing',{})
    offset=round(music.get('at',0)*FPS)
    strengths={p['frame']:p['strength'] for p in timing.get('attacks',[])}
    candidates=[a-offset for a in timing.get('attack_frames',[]) if lo<=a-offset<=hi and abs(a-offset-target)<=radius]
    return min(candidates,key=lambda a:(abs(a-target),-strengths.get(a+offset,0),a)) if candidates else None

def eligible(s,src):
    """Techniques are eligible for the chosen interval, not an entire talky clip."""
    if not src or src.get('policy',{}).get('subject')=='screen' or s.get('captions'):
        return False
    start=float(s.get('at',0))
    end=start+float(s.get('source_dur',s['dur']))
    from context_vfx import overlapping_speech
    return not overlapping_speech(src,start,end)


def picture_eligible(s,src):
    """A picture-only transition: no words under it. Unlike eligible(), other sound does not block it."""
    if not src or src.get('policy',{}).get('subject')=='screen' or s.get('captions'):
        return False
    from context_vfx import words_over
    start=float(s.get('at',0))
    return not words_over(src,start,start+float(s.get('source_dur',s['dur'])))


def travels(src,start,end):
    """The original camera is moving through this piece of the shot."""
    return src.get('kind')=='video' and evidence.camera(src,max(0,start),end)=='moving'


def event_sound(left,right,by_name,before,after):
    """Which side's original sound crosses a cut, from what happens on each side. (mode, frames)"""
    a,b=by_name[left['src']],by_name[right['src']]
    from context_vfx import words_over
    left_words=words_over(a,left['at'],left['at']+left['dur']);right_words=words_over(b,right['at'],right['at']+right['dur'])
    n=lambda available,shot:min(available,F(10),frames(shot))
    if right_words and not left_words and n(before,left)>=HANDLE_F[0]:return 'lead',n(before,left)
    if left_words and not right_words and n(after,right)>=HANDLE_F[0]:return 'tail',n(after,right)
    return 'cut',0


def select_context_slot(slots, view, sharp, *, subject=None, source_use=None, duration, verified_text=None,
                        allow_generic=False, used_sources=(), anchor="quality"):
    """Rank existing legal footage slots. A named entity must occur inside the cut,
    in an observation of the requested action, backed by timed verified OCR.
    A source-wide tag or candidate text is not evidence. No approval or edit is created.
    """
    def norm(value):
        return ' '.join(str(value).casefold().split())
    from video_labels import moment_use,VFX_USE_GROUP
    if not subject and not source_use:raise ValueError('Specify observed subject or exact timed use')
    def action(m):
        return (subject is None or m.get('subject')==subject) and (source_use is None or moment_use(m)==source_use)
    if anchor not in ('quality','onset'):
        raise ValueError('Unknown context anchor')
    target = norm(verified_text) if verified_text else None
    candidates = []
    for row in view:
        moments = [m for m in row.get('moments', []) if action(m) and m.get('scope')!='context_only']
        if not moments:
            continue
        # Independent unverified reclassifications cannot broaden the action.
        # If a prior observation set is supplied, require agreement on generic
        # roles; named evidence is still bound to current verified OCR.
        if not target and 'prior_context_moments' in row:
            prior = {(m.get('start_ms'),m.get('end_ms')) for m in row['prior_context_moments']
                     if action(m)}
            moments = [m for m in moments if (m.get('start_ms'),m.get('end_ms')) in prior]
        if not moments:
            continue
        for ref in row.get('slots', []):
            ident = ref['id']
            slot = slots[ident]
            name, at, dur = slot['src'], slot['at'], slot['dur']
            if (source_use is not None and slot.get('source_use')!=source_use) or name in used_sources or abs(dur-duration)>1e-7 or 'footage' not in slot['allowed_pieces']:
                continue
            # Compute union of matching action intervals (duplicate reports cannot
            # inflate coverage), clipped to the existing legal slot.
            spans = sorted((max(at,m['start']), min(at+dur,m['end'])) for m in moments
                           if m['start'] < at+dur and m['end'] > at)
            coverage, last = 0., at
            for lo, hi in spans:
                coverage += max(0., hi-max(lo,last))
                last = max(last,hi)
            if coverage <= 0:
                continue
            hits = set()
            if target:
                for hint in (row.get('technical_analysis') or {}).get('verified_ocr_hints', []):
                    ms = hint.get('at_ms')
                    bounds = hint.get('observation_interval_ms')
                    if (hint.get('match') != 'verified_text' or norm(hint.get('canonical')) != target
                            or type(ms) is not int or not isinstance(bounds, list) or len(bounds)!=2
                            or not all(type(v) is int for v in bounds)
                            or not bounds[0]<=ms<bounds[1] or not at*1000<=ms<(at+dur)*1000):
                        continue
                    if any(m.get('start_ms')==bounds[0] and m.get('end_ms')==bounds[1]
                           and norm(hint['canonical']) in {norm(o) for o in m.get('objects',[])}
                           for m in moments):
                        hits.add(ms)
                # Native source-bound OCR has a timestamp and source-wide receipt bounds.
                # Associate with the exact timed action only by overlap, never invent a
                # named action or extend verified text to the entire source.
                group=VFX_USE_GROUP.get(source_use or slot.get('source_use'))
                for hint in row.get('entity_ocr_context',{}).get('verified_ocr_hints',[]):
                    ms=hint.get('at_ms')
                    if (hint.get('match')!='verified_text' or norm(hint.get('canonical'))!=target
                        or type(ms) is not int or not at*1000<=ms<(at+dur)*1000
                        or (group=='inspection' and hint.get('kind')!='brand')
                        or (group=='place_context' and hint.get('kind')!='store')
                        or group is None):continue
                    if any(m['start']*1000<=ms<m['end']*1000 and m.get('scope')!='illustration' for m in moments):
                        hits.add(ms)
                if not hits and not allow_generic:
                    continue
            values = sharp.get(name, [])
            win = values[int(at*2):int((at+dur)*2)]
            clarity = sum(win)/len(win) if win else 0.
            onset = min(abs(at-m['start']) for m in moments
                        if m['start']<at+dur and m['end']>at)
            rank = (bool(hits), len(hits), round(coverage/dur,6), -onset if anchor=='onset' else 0,
                    not slot.get('soft'), clarity, -at, ident)
            candidates.append((rank, dict(slot=ident, source=name, at=at, dur=dur,
                subject=subject, source_use=slot.get('source_use'),verified_text=verified_text if hits else None,
                evidence_ms=sorted(hits), action_coverage=round(coverage/dur,6),
                clarity=round(clarity,3), owner_review=bool(slot.get('soft')),
                fallback=bool(target and not hits))))
    if not candidates:
        return None
    result = max(candidates,key=lambda x:x[0])[1]
    return dict(result, candidate_count=len(candidates))


# Executable bindings for the existing library, not a second library of creative rules.
# A technique that isn't implemented by Studio is never advertised as a slot choice.
SHOT_PIECES={
    'cold_open_on_item':('hook',), 'staggered_two_line_hook':('hook',),
    'slow_push_in':('footage','hook','tag','callout','reveal'),
    'pull_back_reveal':('footage','reveal','gag_card'),
    'cutaway_insert':('tag','callout'), 'detail_callout_underline':('callout',),
    'price_ladder_strike':('ladder',), 'sold_reveal_hold':('reveal',),
    'stat_bars_grow':('stat',), 'message_crop':('footage',),
    'glam_label_vs_reality':('gag_card',), 'sticker_pop_ending':('sticker',),
    'cliffhanger_question':('sticker','signoff'), 'hold_on_punchline':('sticker','signoff'),
    'speed_ramp':('footage',), 'montage':('footage',),
    'published_story_callback':('footage',),
}
BOUNDARY_TECHNIQUES={
    'hard_cut_on_beat','smash_cut','match_cut','whip_pan_transition','j_cut','l_cut',
}

def slot_techniques(slot,src):
    pieces=set(slot.get('allowed_pieces',[]))
    result={name:sorted(pieces.intersection(options)) for name,options in SHOT_PIECES.items()
            if pieces.intersection(options)}
    screen=src.get('policy',{}).get('subject')=='screen'
    if screen:
        return {'message_crop':['footage']} if 'footage' in pieces else {}
    result.pop('message_crop',None)
    if not eligible(slot,src):
        for key in ('speed_ramp','montage','published_story_callback'):
            result.pop(key,None)
    if src['kind']!='video':
        result.pop('speed_ramp',None)
    if frames(slot)!=GRID_F:
        result.pop('montage',None)
    if frames(slot)<F(60):
        result.pop('published_story_callback',None)
    return result


def shot_uses(s,src):
    """Resolved visual decisions, including defaults already drawn by render.py."""
    p=s['piece']; used=[]
    if p=='footage' and src.get('policy',{}).get('subject')=='screen':
        return ['message_crop']
    if p=='hook':
        used.append('staggered_two_line_hook' if len(s.get('lines') or [])>=2 else 'cold_open_on_item')
    if p in ('tag','callout'): used.append('cutaway_insert')
    if p=='callout':used.append('detail_callout_underline')
    if p=='ladder':used.append('price_ladder_strike')
    if p=='reveal' and s.get('technique')=='sold_reveal_hold':used.append('sold_reveal_hold')
    if p=='stat':used.append('stat_bars_grow')
    if p=='gag_card':used.append('glam_label_vs_reality')
    if p=='sticker' and s.get('tag'):used.append('sticker_pop_ending')
    if p in ('signoff','sticker'):
        # These are creative claims, not synonyms for shape or punctuation.
        # Retain an explicit requested binding; a recipe match is not proof
        # that a joke works, a sale occurred or an open question is genuine.
        if s.get('technique')=='hold_on_punchline' and s['dur']>=1.5:
            used.append('hold_on_punchline')
        if s.get('technique')=='cliffhanger_question' and '?' in ' '.join((s.get('lines') or [])+[s.get('tag') or s.get('foot') or '']):
            used.append('cliffhanger_question')
    if s.get('profile_grade'):used.append('house_grade')
    if s.get('camera')=='push':used.append('slow_push_in')
    if s.get('camera')=='pull':used.append('pull_back_reveal')
    if s.get('speed_ramp') not in (None,'none'):used.append('speed_ramp')
    if s.get('montage_curve'):used.append('montage')
    if s.get('callback_flashback'):used.append('published_story_callback')
    return used


def editorial_intent(plan,sources,brief,music=None):
    """Apply the existing viewer-effect/technique relationship to the actual cut.
    Keep director's copy, evidence and chronology. No AI, synthetic facts or new cuts."""
    p=deepcopy(plan)
    by_name={s['src']:s for s in sources}
    story=p['story']; beats={b['beat']:b for b in story['beats']}
    library={t['id']:t for t in brief['techniques'] if t['renderable']}
    settings=brief['profile'].get('parameters',{})
    trace=[]
    for i,s in enumerate(p['shots']):
        src=by_name[s['src']]
        beat=beats.get(s.get('beat'),{})
        effect=beat.get('effect') or ('stop_scroll' if i==0 else 'ending' if i==len(p['shots'])-1 else 'continuity')
        requested=s.get('technique')
        offered=slot_techniques(dict(s,allowed_pieces=[s['piece']]),src)
        if requested in offered:
            if requested=='slow_push_in' and s.get('camera')!='static':s['camera']='push'
            if requested=='pull_back_reveal' and s.get('camera')!='static':s['camera']='pull'
            if requested=='speed_ramp' and s.get('speed_ramp') in (None,'none') and all(p['boundaries'][k].get('sound')=='cut' for k in (i-1,i) if 0<=k<len(p['boundaries'])):
                # Explicit choice of the already implemented technique, not a
                # generic speed effect imposed on unrelated footage.
                s['speed_ramp']='hero_slowmo' if effect in ('payoff','emphasis') else 'snap_in'
        # An added push on top of a moving camera looks seasick; one that has just settled
        # on a find earns it. Only when nobody chose a direction.
        source_camera=evidence.camera(src,s['at'],s['at']+s.get('source_dur',s['dur'])) if src['kind']=='video' and src.get('policy',{}).get('subject')!='screen' else None
        if 'camera' not in s and s['piece']=='footage':
            if source_camera=='moving':s['camera']='static'
            elif source_camera=='settles' and effect in ('emphasis','open_loop','evidence','payoff'):s['camera']='push'
            # He is making a point while the shot holds: lean in with him.
            elif source_camera in ('steady','drifting') and evidence.happening(src,s['at'],s['at']+s.get('source_dur',s['dur']),('turn','item','handling','price')):s['camera']='push'
        # Never invent a crop for the user, but use subject motion when the chosen
        # beat/preset expresses a real inspected object and a focal point is supplied.
        if 'camera' not in s and s.get('focal') and effect in ('emphasis','open_loop','evidence','payoff'):
            s['camera']='push' if effect!='payoff' else 'pull'
        if music and graphic_anchor(s) is not None and effect in ('emphasis','payoff','momentum','ending','open_loop'):
            # The old default grid is not a creative veto. An expressly chosen grid
            # stays respected for new plans; null/auto asks the compiler for a real hit.
            if s.get('sync_anchor') in (None,'auto'):
                s['sync_anchor']='attack'
        if s.get('sync_anchor')=='auto':
            s['sync_anchor']='grid'
        if settings.get('grade') and src.get('policy',{}).get('subject')!='screen':
            s['profile_grade']={k:settings['grade'][k] for k in ('contrast','red','blue') if k in settings['grade']}
        used=shot_uses(s,src)
        trace.append(dict(shot=i,beat=s.get('beat'),effect=effect,
            purpose=beat.get('purpose'),piece=s['piece'],camera=s.get('camera'),source_camera=source_camera,
            semantic_status='viewer_effect_not_verified',
            requested=requested,selected=used,
            requested_resolved=requested in used if requested else None,
            matched=[t for t in used if effect in library.get(t,{}).get('effects',[])],
            source=s['src'],at=s['at'],duration=s['dur']))
    for i,j in enumerate(p['boundaries']):
        left,right=p['shots'][i:i+2]
        effect=trace[i+1]['effect']
        ok=eligible(left,by_name[left['src']]) and eligible(right,by_name[right['src']])
        see=picture_eligible(left,by_name[left['src']]) and picture_eligible(right,by_name[right['src']])
        plain=see and left['piece']==right['piece']=='footage' and not left.get('montage_curve') and not right.get('montage_curve') and min(frames(left),frames(right))>=F(12)
        # Two shots already in motion join through the motion the camera really has.
        through=plain and travels(by_name[left['src']],left['at']+left['dur']-.5,left['at']+left['dur']) and travels(by_name[right['src']],right['at'],right['at']+.5)
        # Apply the active profile's continuity default only when the Director requests
        # automatic continuity, and never animate a message or speech boundary.
        if j.get('picture')=='auto':
            j['picture']='whip_pan' if through else 'cross_dissolve' if see and settings.get('transition')=='dissolve' and not left.get('montage_curve') and not right.get('montage_curve') and effect in ('continuity','calm_ritual') else 'cut'
        if j.get('sync_anchor') in (None,'auto'):
            j['sync_anchor']='attack' if music and ok and effect in ('momentum','emphasis','continuity') else 'grid'
        if j.get('picture') not in PICTURE: raise ValueError('Unknown selected picture technique')
    p['editorial_decisions']=dict(profile=brief['profile']['name'],shots=trace,editorial_status='technical_binding_only_review_required',
        profile_parameters=settings,beat_effects={b['beat']:b.get('effect') for b in story['beats']})
    return p

def graphic_anchor(s):
    piece=s['piece']
    if piece=='tag':return F(5)
    if piece=='callout':return F(11)
    if piece=='reveal' and len(s.get('lines',[]))>=2:return F(5)
    if piece=='sticker' and s.get('tag'):return F(45)
    if piece in ('ladder','stat') and len(s.get('rows',[]))>=2:return F(30)
    return None

def evidence_window_problems(plan,sources):
    """Technical preservation of the chosen evidence interval, not a claim of visual truth."""
    known={s['src']:s for s in sources}
    out=[]
    for beat in plan.get('story',{}).get('beats',[]):
        w=beat.get('evidence_window')
        if w is None:continue # historical plans have no explicitly locked interval
        matched=[]
        for shot in plan['shots']:
            if shot.get('beat')!=beat.get('beat') or shot.get('src')!=w.get('src') or shot.get('source_use')!=w.get('use'):continue
            start=shot.get('at',0);end=start+shot.get('source_dur',shot['dur'])
            if (start<=w['start']+1e-6 and end>=w['end']-1e-6 and not shot.get('callback_media')
                    and shot.get('speed_ramp') in (None,'none') and not shot.get('montage_curve')
                    and abs(shot.get('source_dur',shot['dur'])-shot['dur'])<1e-6):
                # Stills have a single source frame; output duration is irrelevant.
                matched.append(shot)
            elif known.get(shot.get('src'),{}).get('kind')!='video' and start==w['start']==0:matched.append(shot)
        if not matched:out.append('Locked evidence interval missing from beat '+str(beat.get('beat')))
    return out


# Jay, 2026-12-25: "if you play them all back to back and make a really long sequence instead of condensing that and
# using the best parts you just get there the quickest." What the camera walked through between two chosen moments is
# the journey. It is squeezed, not thrown away.
TRAVEL_GAP=2.0          # seconds of original footage worth keeping between two moments
TRAVEL_SECONDS=(.8,2.2) # how long a squeezed stretch may play
TRAVEL_SPEED=(3.0,12.0)
TRAVEL_SHARE=.4         # travel supports the moments; it never outweighs them
TRAVEL_MOST=3           # Jay, 2026-12-25: the speed-shake is good "when used moderately"


def travel_shots(plan,sources):
    """Stretches the camera moved through that the chosen shots skip: [(position, shot)], biggest first within the share.
    Measured movement only, inside one open window, clear of anything held back. Picture only; his words are never sped up."""
    lookup={s['src']:s for s in sources};shots=plan['shots'];joins=plan['boundaries'];found=[]
    plain=lambda s:s.get('src') and s.get('piece')!='photo_card' and not s.get('montage_curve') and not s.get('callback_flashback') and not s.get('owner_screen')
    stop=lambda s:s['at']+s.get('source_dur',s['dur'])
    def add(position,near,a,b):
        src=lookup.get(near['src'])
        if not src or src['kind']!='video' or src['policy'].get('subject')=='screen' or b-a<TRAVEL_GAP:return
        a,b=math.ceil(a*FPS)/FPS,math.floor(min(b,src['seconds'])*FPS)/FPS
        if b-a<TRAVEL_GAP or not travels(src,a,b):return
        windows=src['policy'].get('windows') or [dict(start=0,end=src['seconds'],use=near.get('source_use'))]
        if not any(w['start']-1e-6<=a and b<=w['end']+1e-6 for w in windows):return
        if any(a<c+1 and b>c for c in src['policy'].get('sensitive_seconds') or []):return
        if any(s.get('src')==near['src'] and s['at']<b-1e-6 and stop(s)>a+1e-6 for s in shots):return
        seconds=min(max((b-a)/5,TRAVEL_SECONDS[0]),TRAVEL_SECONDS[1])
        b=min(b,a+seconds*TRAVEL_SPEED[1])
        if (b-a)/seconds<TRAVEL_SPEED[0]:seconds=max(MIN_FOOTAGE_F/FPS,(b-a)/TRAVEL_SPEED[0])
        n=F(24*seconds)
        found.append((position,b-a,dict(piece='footage',src=near['src'],at=a,dur=n/FPS,output_frames=n,source_dur=round((b-a)*FPS)/FPS,
            source_use=near.get('source_use'),beat=near.get('beat'),camera='static',sync_anchor='grid',owner_audio_mute=True,travel=True,speed_ramp='land')))
    for i in range(len(shots)-1):
        a,b=shots[i:i+2]
        if plain(a) and plain(b) and a['src']==b['src'] and joins[i].get('sound')=='cut' and joins[i].get('picture') in ('cut','match_cut'):
            add(i+1,a,stop(a),b['at'])
    budget=TRAVEL_SHARE*sum(frames(s) for s in shots);kept=[]
    for position,_,shot in sorted(found,key=lambda x:-x[1]):
        if shot['output_frames']<=budget and len(kept)<TRAVEL_MOST:kept.append((position,shot));budget-=shot['output_frames']
    return sorted(kept,key=lambda x:x[0])


def condense_travel(plan,sources):
    """Put the squeezed journey back between the moments it connects. Audit rows and cuts stay aligned."""
    added=travel_shots(plan,sources)
    rows=(plan.get('editorial_decisions') or {}).get('shots')
    for position,shot in reversed(added):
        plan['shots'].insert(position,shot)
        cut=plan['boundaries'][position-1]
        plan['boundaries'].insert(position,dict(picture='cut',sound='cut',frames=0,sync_anchor='attack',why='arrives at the next moment'))
        plan['boundaries'][position-1]=dict(cut,picture='cut',frames=0,sync_anchor='attack')
        if rows is not None:rows.insert(position,dict(shot=position,matched=True,requested_resolved=True,selected=['condensed_travel'],travel=True))
    if rows is not None:
        for i,r in enumerate(rows):r['shot']=i
    return len(added)


def compile_plan(plan,sources,music=None):
    """Called after normal #335 validation. No raw model clocks or new source reads.
    Keep approved source duration separate; old plans are unchanged when no directives."""
    p=deepcopy(plan)
    if p.get('frame_authored') and p.get('owner_original_audio'):condense_travel(p,sources)
    shots=p['shots']; joins=p['boundaries']
    lookup={s['src']:s for s in sources}; changes=[]
    problems=[]
    def ok(i):
        s=shots[i];return eligible(s,lookup.get(s.get('src')))
    def see(i):
        s=shots[i];return picture_eligible(s,lookup.get(s.get('src')))
    def resize(i,n,kind):
        s=shots[i];s.setdefault('source_dur',s['dur'])
        s['dur']=n/FPS;s['output_frames']=n
        s['owner_audio_mute']=True
        changes.append(dict(shot=i,kind=kind,frames=n))
    def no_bridge(i):
        return all(joins[k].get('sound')=='cut' for k in (i-1,i) if 0<=k<len(joins))
    # Every montage is a contiguous group of existing ordered slot selections.
    i=0
    while i<len(shots):
        c=shots[i].get('montage_curve')
        if not c: i+=1;continue
        j=i+1
        while j<len(shots) and shots[j].get('montage_curve')==c and shots[j].get('beat')==shots[i].get('beat'):j+=1
        group=shots[i:j]
        if (c not in CURVES or len(group)<3 or (not p.get('frame_authored') and len(group)>40) or len({s.get('beat') for s in group})!=1
            or not all(s['piece']=='footage' and frames(s)==GRID_F and ok(k) and no_bridge(k)
                       and s.get('speed_ramp') in (None,'none') for k,s in enumerate(group,i))):
            problems.append('Montage needs at least three contiguous compatible 1.25s footage/still selections, same nonspeech beat, cut sound')
        else:
            start=sum(frames(s) for s in shots[:i]); lengths=montage_lengths(len(group),c)
            for k,n in enumerate(lengths,i):
                # Short windows cluster around the meaningful selected interval midpoint.
                # Source window never grows; its exact verified original handle stays recorded.
                s=shots[k]; original=s['dur']; src=lookup[s['src']]
                if src['kind']=='video':
                    center=s.get('moment_center',s['at']+original/2)
                    trim=min(max(center-n/(2*FPS),s['at']),s['at']+original-n/FPS)
                    s['approved_interval']=[s['at'],s['at']+original]
                    s['at']=trim;s['source_dur']=n/FPS
                resize(k,n,'montage')
                s['owner_audio_mute']=True
                if k<j-1 and music:
                    # Snap only without reversing the acceleration or exceeding the reserved slot.
                    next_n=lengths[k-i+1]; prev=frames(shots[k-1]) if k>i else GRID_F
                    hit=nearest(start+n,music,start+next_n,start+min(prev,GRID_F),radius=F(3))
                    if hit is not None and hit-start<=n:
                        nn=hit-start
                        if src['kind']=='video':s['source_dur']=nn/FPS
                        resize(k,nn,'montage_attack')
                        n=nn
                start+=n
        i=j
    for i,s in enumerate(shots):
        ramp=s.get('speed_ramp') or 'none'
        if ramp not in RAMPS:problems.append('Unknown speed ramp')
        elif ramp!='none' and not s.get('travel'):
            if not ok(i) or lookup[s['src']]['kind']!='video' or not no_bridge(i) or s.get('montage_curve'):
                problems.append('Speed ramp needs nonspeech physical video and sound cuts')
            else:
                resize(i,frames(s),'speed_ramp')
        anchor=s.get('sync_anchor') or 'grid'
        if anchor not in ANCHORS:problems.append('Unknown graphic anchor')
    for i,b in enumerate(joins):
        picture=b.get('picture')
        if picture not in PICTURE:problems.append('Unknown picture boundary');continue
        if picture not in ('cut','match_cut'):
            if not see(i) or not see(i+1) or min(frames(shots[i]),frames(shots[i+1]))<F(12):
                problems.append('Advanced transition needs two nonscreen nonspeech shots of at least half a second')
            else:b['picture_frames']=BRIDGE_F
        anchor=b.get('sync_anchor') or 'grid'
        if anchor not in ANCHORS:problems.append('Unknown cut anchor')
        if anchor!='attack' or not music:continue
        a,c=shots[i:i+2]
        protected={beat['beat'] for beat in p.get('story',{}).get('beats',[]) if beat.get('evidence_window')}
        if a.get('beat') in protected or c.get('beat') in protected:
            b['attack_status']='unavailable: locked evidence hold';continue
        from render import piece_min_frames
        if not (ok(i) and ok(i+1) and no_bridge(i) and no_bridge(i+1)
                and not a.get('montage_curve') and not c.get('montage_curve')
                and not a.get('callback_flashback') and not c.get('callback_flashback')):
            b['attack_status']='unavailable: speech, screen, bridge, montage or callback'
            continue
        left,right=frames(a),frames(c);edge=sum(frames(s) for s in shots[:i+1])
        def min_read(s):
            return (MIN_FOOTAGE_F if p.get('frame_authored') else FPS) if s['piece']=='footage' else piece_min_frames(
                s['piece'],rows=len(s.get('rows') or []),tag=bool(s.get('tag')))
        hit=nearest(edge,music,edge-max(0,left-min_read(a)),edge+max(0,right-min_read(c)))
        if hit is not None:
            if hit!=edge:
                resize(i,left+hit-edge,'cut_attack');resize(i+1,right-hit+edge,'cut_attack')
            b['resolved_attack_frame']=hit
            b['attack_status']='resolved'
        else:
            b['attack_status']='unavailable: no attack in readable timing window'
    # Graphic anchors use FINAL picture boundaries, not the pre-snap grid.
    # A delayed simple reveal/callout may still leave over a full beat to read.
    # Staged stat/ladder/sticker entrances retain their measured minimum hold.
    for i,s in enumerate(shots):
        if s.get('sync_anchor')!='attack' or not music:continue
        cue=graphic_anchor(s)
        if cue is None:
            s['attack_status']='unavailable: no emphasis layer'
            continue
        from render import piece_min_frames
        start=sum(frames(x) for x in shots[:i]);target=start+cue
        if s['piece'] in ('reveal','callout','tag'):
            latest=max(cue,min(cue+F(8),frames(s)-GRID_F))
        else:
            latest=cue+max(0,frames(s)-piece_min_frames(s['piece'],rows=len(s.get('rows') or []),tag=bool(s.get('tag'))))
        hit=nearest(target,music,start+max(1,cue-F(8)),start+latest,radius=F(8))
        if hit is not None:
            s['graphic_attack_frame']=hit-start;s['attack_status']='resolved'
            changes.append(dict(shot=i,kind='graphic_attack',frame=hit-start))
        else:s['attack_status']='unavailable: no attack in readable timing window'
    if 'editorial_decisions' in p:
        audit=p['editorial_decisions']
        for i,row in enumerate(audit['shots']):
            s=shots[i]
            row.update(resolved_at=s['at'],resolved_frames=frames(s),
                       graphic_attack_frame=s.get('graphic_attack_frame'),
                       sync_anchor=s.get('sync_anchor','grid'),attack_status=s.get('attack_status'))
        audit['boundaries']=[dict(boundary=i,picture=b['picture'],sound=b['sound'],
            sync_anchor=b.get('sync_anchor','grid'),resolved_attack_frame=b.get('resolved_attack_frame'),
            why=b.get('why'),attack_status=b.get('attack_status'),
            techniques=(['match_cut'] if b['picture']=='match_cut' else ['whip_pan_transition'] if b['picture']=='whip_pan' else [])+
                       (['hard_cut_on_beat'] if b.get('resolved_attack_frame') is not None else [])+
                       (['j_cut'] if b['sound']=='lead' else ['l_cut'] if b['sound']=='tail' else []))
            for i,b in enumerate(joins)]
        if music:audit['music']=dict(applied=True,source=music.get('src'),offset=music.get('at'),profile_gain_db=music.get('profile_gain_db'))
        audit['unmatched_shots']=[r['shot'] for r in audit['shots'] if not r['matched'] and r.get('requested_resolved') is not True]
    problems+=evidence_window_problems(p,sources)
    if changes:p['compiled_edits']=changes
    if sum(frames(s) for s in shots)<=0 or (not p.get('frame_authored') and sum(frames(s) for s in shots)>30*FPS):problems.append('Compiled timeline duration invalid')
    return p,problems
