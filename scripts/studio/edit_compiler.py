"""Frame-exact optional owner Studio directives. No model calls or changes to source selection."""
import math
from copy import deepcopy

FPS=24
PICTURE=('cut','match_cut','whip_pan','flash_cut','zoom_punch','cross_dissolve')
RAMPS=('none','snap_in','hero_slowmo','ramp_out')
ANCHORS=('grid','attack')
CURVES=('linear','exponential')
GUIDANCE="""OPTIONAL DETERMINISTIC EDIT CONTROLS (use only when the story needs them):
sync_anchor attack on a picture boundary snaps to a measured music attack within 11 frames;
on a graphic shot it shifts an existing emphasis entrance, never truncating readable text.
grid/null keeps original timing. No inferred downbeats. Only use boundary snap on
non-screen, non-speaking footage/stills. speed_ramp snap_in / hero_slowmo / ramp_out
remaps a selected video interval with a smooth curve; it mutes that shot's original sound,
so never use it on speech or reviewed screen evidence. null/none keeps original speed.
Boundary picture can be cut, match_cut, whip_pan, flash_cut, zoom_punch, cross_dissolve;
six-frame visual bridges, no source-window expansion, avoid screen/evidence transitions.
For an accelerating montage, set montage_curve to exponential or linear on 3–40 consecutive
plain footage shots of the SAME beat (each uses a selected legal 1.25s slot, photo or video);
or represent the same sequence as a single plain footage shot with montage_slots listing 3–40 ordered legal slot IDs (first equals slot). Other shots null. Compiler makes a 1.2s to 0.18s acceleration, preserving the meaningful
selected instant, with attack snapping only if it retains the acceleration. Never montage a
transaction, speech or screen crop. Photo focal motion remains available. History callback:
choose a confirmed offered story_id and reason in story.callback; place callback_flashback
on exactly one non-screen footage shot >= 2.5s. A 1.5s muted inset uses the confirmed video;
do not assert prices or facts beyond current verified evidence. Omit effects when unsuitable."""
def frames(s):
    return round(float(s['dur'])*FPS)

def source_frames(s):
    return round(float(s.get('source_dur',s['dur']))*FPS)

def ramp_positions(n,m,preset):
    """Monotonic source positions inside exactly m decoded frames; endpoint-preserving."""
    if n<=0 or m<=0 or preset not in RAMPS:
        raise ValueError('Invalid source time map')
    def curve(u):
        if preset=='snap_in': return 1-(1-u)**2
        if preset=='ramp_out': return u*u
        if preset=='hero_slowmo': return u+0.85*math.sin(2*math.pi*u)/(2*math.pi)
        return u
    return [(m-1)*curve(i/max(1,n-1)) for i in range(n)]

def montage_lengths(count,curve):
    if not 3<=count<=40 or curve not in CURVES: raise ValueError('Invalid montage')
    return [round(FPS*(1.2*(.18/1.2)**(i/(count-1)) if curve=='exponential' else
                       1.2+(.18-1.2)*i/(count-1))) for i in range(count)]

def nearest(target, music, lo, hi, radius=11):
    if not music: return None
    timing=music.get('timing',{})
    offset=round(music.get('at',0)*FPS)
    strengths={p['frame']:p['strength'] for p in timing.get('attacks',[])}
    candidates=[a-offset for a in timing.get('attack_frames',[]) if lo<=a-offset<=hi and abs(a-offset-target)<=radius]
    return min(candidates,key=lambda a:(abs(a-target),-strengths.get(a+offset,0),a)) if candidates else None

def eligible(s,src):
    return bool(src and src.get('policy',{}).get('subject')!='screen'
        and not src.get('unattributed_speech_context') and not src.get('speech_cues') and not src.get('verified_speech')
        and not s.get('captions'))

def graphic_anchor(s):
    piece=s['piece']
    if piece=='tag':return 5
    if piece=='callout':return 11
    if piece=='reveal' and len(s.get('lines',[]))>=2:return 5
    if piece=='sticker' and s.get('tag'):return 45
    if piece in ('ladder','stat') and len(s.get('rows',[]))>=2:return 30
    return None

def compile_plan(plan,sources,music=None):
    """Called after normal #335 validation. No raw model clocks or new source reads.
    Keep approved source duration separate; old plans are unchanged when no directives."""
    p=deepcopy(plan); shots=p['shots']; joins=p['boundaries']
    lookup={s['src']:s for s in sources}; changes=[]
    problems=[]
    def ok(i):
        s=shots[i];return eligible(s,lookup.get(s.get('src')))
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
        if (c not in CURVES or not 3<=len(group)<=40 or len({s.get('beat') for s in group})!=1
            or not all(s['piece']=='footage' and frames(s)==30 and ok(k) and no_bridge(k)
                       and s.get('speed_ramp') in (None,'none') for k,s in enumerate(group,i))):
            problems.append('Montage needs 3–40 contiguous legal 1.25s footage/still slots, same nonspeech beat, cut sound')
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
                    next_n=lengths[k-i+1]; prev=frames(shots[k-1]) if k>i else 30
                    hit=nearest(start+n,music,start+next_n,start+min(prev,30),radius=3)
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
        elif ramp!='none':
            if not ok(i) or lookup[s['src']]['kind']!='video' or not no_bridge(i) or s.get('montage_curve'):
                problems.append('Speed ramp needs nonspeech physical video and sound cuts')
            else:
                resize(i,frames(s),'speed_ramp')
        anchor=s.get('sync_anchor') or 'grid'
        if anchor not in ANCHORS:problems.append('Unknown graphic anchor')
        cue=graphic_anchor(s)
        if anchor=='attack' and cue is not None:
            start=sum(frames(x) for x in shots[:i])
            # Store an attack near a normal emphasis entrance. Renderer limits to safe readable slack.
            target=start+cue
            # Never shorten the original time left to read a graphic.
            hit=nearest(target,music,start+max(1,cue-8),target,radius=8)
            if hit is not None:s['graphic_attack_frame']=hit-start;changes.append(dict(shot=i,kind='graphic_attack',frame=hit-start))
    for i,b in enumerate(joins):
        picture=b.get('picture')
        if picture not in PICTURE:problems.append('Unknown picture boundary');continue
        if picture not in ('cut','match_cut'):
            if not ok(i) or not ok(i+1) or min(frames(shots[i]),frames(shots[i+1]))<12:
                problems.append('Advanced transition needs two nonscreen nonspeech shots of at least 12 frames')
            else:b['picture_frames']=6
        anchor=b.get('sync_anchor') or 'grid'
        if anchor not in ANCHORS:problems.append('Unknown cut anchor')
        if anchor!='attack':continue
        a,c=shots[i:i+2]
        if not (ok(i) and ok(i+1) and no_bridge(i) and no_bridge(i+1)
                and a['piece']==c['piece']=='footage' and not a.get('montage_curve') and not c.get('montage_curve')):
            continue # no sound/evidence damage for unavailable sync
        left,right=frames(a),frames(c);edge=sum(frames(s) for s in shots[:i+1])
        hit=nearest(edge,music,edge-max(0,left-24),edge+max(0,right-24))
        if hit is not None and hit!=edge:
            resize(i,left+hit-edge,'cut_attack');resize(i+1,right-hit+edge,'cut_attack')
            b['resolved_attack_frame']=hit
    if changes:p['compiled_edits']=changes
    if not 0<sum(frames(s) for s in shots)<=30*FPS:problems.append('Compiled timeline outside 30-second limit')
    return p,problems
