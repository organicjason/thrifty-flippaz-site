"""Resolve saved Studio source context to existing registered VFX controls.

No media reads, model calls, newly drawn graphics, factual inference or changed
edit timing here. The existing Bridge receives exact rendered-window seeds.
"""
import hashlib
import json
import math
import evidence
import spatial_context
from motion import F, FPS, to_frames

MAX_EFFECTS=3
VERSION=6
SUPPORTED_EFFECTS={'inspection':('evidence','emphasis'),'place_context':('place','emphasis')}
# Existing labels are not synonyms: preserve the original timed role and
# translate only to a capability grouping. Interior is place, not arrival.



def capability_summary(src):
    """Existing automatic and explicit capabilities; no new inference or renderer."""
    from video_labels import VFX_USE_GROUP
    from effects_library import CATALOG
    policy=src.get('policy',{})
    uses={w['use'] for w in policy.get('windows') or []} or {policy.get('use')}
    groups={VFX_USE_GROUP[u] for u in uses if u in VFX_USE_GROUP}
    if policy.get('subject')!='screen':
        groups|={g for g,_ in evidence.roles(src,dict(native_ocr_hints=src.get('entity_ocr_context',{}).get('verified_ocr_hints',[])),0,src.get('seconds',0))}
    visual=src.get('technical_analysis',{}).get('visual_context',{})
    return dict(automatic_candidates={g:list(SUPPORTED_EFFECTS[g]) for g in sorted(groups)}
                if src.get('kind')=='video' and policy.get('subject')!='screen' else {},
                conditions='final exact shot interval, timed verified text or candidate emphasis geometry, privacy, speech, visibility',
                registered_manual_node_ids=CATALOG['node_ids'],
                native_recipes={k:dict(reference_role=v.get('reference_role'),selection='reviewed_manual_binding_only') for k,v in CATALOG['blender'].items()},
                manual_only='manual reviewed geometry, track/mask/plane/material and exact source required; registration is not automatic selection',
                visual_context_status={k:v for k,v in src.get('technical_analysis',{}).get('visual_context',{}).items()
                                       if k in ('track_status','track_count','plane_status','material_identity','physical_interaction')},
                measured_candidates=dict(handling=len(evidence.saved(src)),pose=visual.get('pose','unmeasured')),
                unmeasured=(['physical hand-object interaction'] if not evidence.saved(src) else [])+(['pose'] if visual.get('pose','unmeasured')!='landmark_geometry_candidates' else [])+['material identity on a plane','metric environment layout'])


def intent(plan,shot,index,src):
    policy=src.get('policy',{})
    use=shot.get('source_use') or policy.get('use')
    from video_labels import VFX_USE_GROUP
    group=VFX_USE_GROUP.get(use)
    beat=next((b for b in plan.get('story',{}).get('beats',[]) if b['beat']==shot.get('beat')), {})
    trace=next((r for r in plan.get('editorial_decisions',{}).get('shots',[]) if r['shot']==index), {})
    effect=beat.get('effect') or trace.get('effect')
    if beat.get('effect') and trace.get('effect') and beat['effect']!=trace['effect']:
        raise ValueError('Story and compiler viewer effect disagree')
    basis='label' if group else None
    if group is None and policy.get('subject')!='screen' and use in (None,'review','search','rollout','browsing'):
        # No label names an inspection or a place here. Ask the measurements, and prefer
        # the reading that the intended effect can actually use.
        start=float(shot.get('at',0))
        found=evidence.roles(src,shot.get('source_context_ref') or {} if use in (None,'review') else {},start,start+float(shot.get('source_dur',shot.get('dur',0))))
        found.sort(key=lambda r:effect not in SUPPORTED_EFFECTS[r[0]])
        if found:group,basis=found[0]
    return dict(source_use=use,subject=policy.get('subject'),observed_subject=policy.get('observed_subject',policy.get('subject')),context_role=group,
                context_basis=basis,beat=shot.get('beat'),effect=effect,purpose=beat.get('purpose'),
                continuity={side:{k:join.get(k) for k in ('picture','sound','why','picture_frames')}
                            for side,j in (('incoming',index-1),('outgoing',index))
                            if index>=0 and 0<=j<len(plan.get('boundaries',[]))
                            for join in [plan['boundaries'][j]]})
def sha(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def portrait(w,h):
    return type(w) is int and type(h) is int and w>0 and h>0 and w*16==h*9

def portrait_stream(ref):
    videos=[s for s in ref.get('stream_metadata',{}).get('streams',[]) if s.get('codec_type')=='video']
    if len(videos)!=1:return None
    v=videos[0]
    if v.get('sample_aspect_ratio','1:1') not in ('1:1','N/A'):return None
    try:
        if abs(float(v.get('start_time',0)))>.021:return None
        rotations=[float(q['rotation']) for q in v.get('side_data_list',[]) if 'rotation' in q]
        if len(rotations)>1 or (rotations and rotations[0]%90):return None
        w,h=v.get('width'),v.get('height')
        if rotations and int(rotations[0])%180:w,h=h,w
        return (w,h) if portrait(w,h) else None
    except (ValueError,TypeError):return None

def project(shot,x,y,frame,n):
    """Exact full-frame 9:16 cover followed by Studio's existing camera transform.
    Never project unknown orientation, landscape cells, screen crops or ramps.
    """
    import motion
    _,_,fx,fy=motion.camera_params(shot)
    z=motion.zoom_at(shot,frame,n)
    return [round(z*x-(z-1)*fx,6),round(z*y-(z-1)*fy,6)]

def output_frame(shot,at,n):
    f=round((at-float(shot.get('at',0)))*FPS)
    return f if 0<=f<=n-FPS else None

def permitted_seed(point):
    # Edge points and a crop with no visible target are intentionally not used.
    return all(.09<=v<=.91 for v in point)

def words_over(src,start,end):
    """Are words heard in this cut? For picture decisions only. Where the whole original was examined for speech,
    street noise and footsteps are sound, not words. Anything that mutes or reuses sound asks overlapping_speech."""
    if not isinstance(src.get('unattributed_speech_context'),list):return overlapping_speech(src,start,end)
    return overlapping_speech(dict(src,full_audio_activity=[]),start,end)


def overlapping_speech(src,start,end):
    for key in ('unattributed_speech_context','verified_speech','speech_cues'):
        for r in src.get(key) or []:
            if not isinstance(r,dict):return True
            if type(r.get('start_ms')) in (int,float) and type(r.get('end_ms')) in (int,float):
                a,b=r['start_ms']/1000,r['end_ms']/1000
            else:a,b=r.get('start'),r.get('end')
            if type(a) not in (int,float) or type(b) not in (int,float) or a<end and b>start:return True
    # A partial legacy recognition receipt cannot certify silence between cues.
    # Audible activity stays uncertain unless the exact interval is silent.
    for a,b in src.get('full_audio_activity',src.get('technical_analysis',{}).get('audio_activity',[])):
        if a<end and b>start:return True
    return False

def text_seed(shot,ref,n,role):
    by={(h['canonical'],h['at_ms']):h for h in ref.get('native_ocr_hints',[])}
    hits=[]
    for g in ref.get('native_ocr_geometry',[]):
        hint=by.get((g.get('canonical'),g.get('at_ms')))
        if not hint or hint.get('match')!='verified_text':continue
        if role=='place_context' and hint.get('kind')!='store':continue
        if role=='inspection' and hint.get('kind')!='brand':continue
        dim=(g.get('frame_width'),g.get('frame_height'))
        if dim==(None,None):dim=portrait_stream(ref)
        elif not portrait(*dim):continue
        if not dim or g.get('coordinate_space')!='native decoded frame pixels':continue
        w,h=dim
        poly=g.get('polygon',[])
        if len(poly)<4 or any(not 0<=x<w or not 0<=y<h for x,y in poly):continue
        x0,x1=min(x for x,y in poly)/w,max(x for x,y in poly)/w
        y0,y1=min(y for x,y in poly)/h,max(y for x,y in poly)/h
        if x1-x0<.015 or y1-y0<.008 or x1-x0>.8 or y1-y0>.5:continue
        f=output_frame(shot,g['at_ms']/1000,n)
        if f is None:continue
        point=project(shot,(x0+x1)/2,(y0+y1)/2,f,n)
        if not permitted_seed(point):continue
        tl,br=project(shot,x0,y0,f,n),project(shot,x1,y1,f,n)
        if min(tl)<0 or max(br)>1:continue
        hits.append((f,g['canonical'],point,[round((br[0]-tl[0])*540),round((br[1]-tl[1])*960)],g))
    # Multiple different names in the window are ambiguous. Never pick a brand
    # or store just because its box is largest.
    if not hits or len({h[1] for h in hits})!=1:return None
    f,canonical,point,size,g=min(hits,key=lambda x:x[0])
    return dict(kind='verified_timed_text',frame=f,point=point,size=size,canonical=canonical,
                observation_ms=g['at_ms'],geometry_sha256=sha(g))

def price_seed(shot,ref,n,src):
    """Draw the eye to a price the footage itself shows legibly. The amount is never read out or claimed."""
    if not portrait_stream(ref):return None
    start=float(shot.get('at',0))
    for r in evidence.price(src,start,start+n/FPS):
        f=output_frame(shot,r['at'],n)
        if f is None:continue
        point=project(shot,r['x'],r['y'],f,n)
        tl=project(shot,r['x']-r['w']/2,r['y']-r['h']/2,f,n);br=project(shot,r['x']+r['w']/2,r['y']+r['h']/2,f,n)
        if permitted_seed(point) and min(tl)>=0 and max(br)<=1:
            return dict(kind='readable_price_position',frame=f,point=point,size=[round((br[0]-tl[0])*540),round((br[1]-tl[1])*960)],
                        observation_ms=round(r['at']*1000),geometry_sha256=sha(r))
    return None


def visible_until(shot,rows,after,label,n):
    """First output frame where the object is no longer seen, or None. An effect never outlives its subject."""
    for r in rows:
        if r['at']>after and not any(v['label']==label for v in r['detections']):
            return min(n,max(0,round((r['at']-float(shot.get('at',0)))*FPS)))
    return None


def timed_object_match(src,label,start,end):
    candidates=[]
    for m in src.get('indexed_context',{}).get('moments',[]):
        if m.get('scope')!='review' or m.get('use') not in ('inspection','identification','denim_patch'):continue
        a,b=m.get('start_ms'),m.get('end_ms')
        if type(a) is int and type(b) is int and a/1000<=start and end<b/1000:
            candidates.extend(m.get('tags',{}).get('object',[]))
    if not candidates:
        # Nothing reviewed names an object. Several instruments agreeing on one in the hand is enough
        # to point the camera at it, never to name it on screen.
        return evidence.held_label(src,start,end)==label
    return {str(v).strip().casefold() for v in candidates}=={str(label).strip().casefold()}


def stable_seed(shot,ref,n,src):
    # Source observations are only seed candidates; the existing rendered-plate
    # TAPIR/SAM2/visibility check must still independently pass. No identity
    # continuity after an occlusion, and no world-detector-only authorization.
    pv=ref.get('visual_context',{}).get('perception',{})
    target=pv.get('dense_target')
    dr=pv.get('dense_samples',[])
    if target and portrait_stream(ref):
        for a,b in zip(dr,dr[1:]):
            if not (a['status']==b['status']=='visible_mask_supported' and b['frame']==a['frame']+1):continue
            if not timed_object_match(src,target['label'],a['at_ms']/1000,b['at_ms']/1000):continue
            f=output_frame(shot,a['at_ms']/1000,n)
            if f is None:continue
            point=project(shot,*a['point'],f,n)
            if permitted_seed(point):
                return dict(kind='source_dense_geometry_only',frame=f,point=point,
                            observation_ms=a['at_ms'],track_id=target['track_id'],geometry_sha256=sha([a,b]))
    rows=ref.get('spatial_samples',[])
    for i in range(len(rows)-1):
        a,b=rows[i:i+2]
        held=evidence.held_label(src,a['at'],b['at'])
        if not .49<=b['at']-a['at']<=.51:continue
        f=output_frame(shot,a['at'],n)
        if f is None:continue
        boxes=[];dims=[]
        for row in (a,b):
            # The person holding it is expected in frame once the held object is known.
            candidates=[v for v in row['detections'] if v['confidence']>=.8 and (held is None or v['label']==held)]
            # Do not let a person/large surrounding object masquerade as the inspected thing.
            if len(candidates)!=1 or candidates[0]['label']=='person':break
            q=candidates[0]
            if not .05<=q['w']<=.78 or not .05<=q['h']<=.78:break
            dims.append((row.get('frame_width'),row.get('frame_height')))
            boxes.append(q)
        if len(boxes)!=2 or boxes[0]['label']!=boxes[1]['label']:continue
        if any(d!=(None,None) and not portrait(*d) for d in dims):continue
        if any(d==(None,None) for d in dims) and not portrait_stream(ref):continue
        q,r=boxes
        if target and target['label']==q['label'] and any(a['at']<=r['at_ms']/1000<=b['at'] and r['status']!='visible_mask_supported' for r in dr):continue
        visual=ref.get('visual_context')
        track=None
        if visual is not None:
            same=[t for t in visual['tracks'] if t['label']==q['label'] and
                  {a['sample_index'],b['sample_index']} <= {o['sample_index'] for o in t['observations']}]
            if len(same)!=1:continue
            track=same[0]['track_id']
        if not timed_object_match(src,q['label'],a['at'],b['at']):continue
        if max(abs(q[k]-r[k]) for k in ('x','y','w','h'))>.10:continue
        point=project(shot,q['x'],q['y'],f,n)
        if permitted_seed(point):
            gone=visible_until(shot,rows,b['at'],q['label'],n)
            return dict(kind='stable_detector_geometry_only',frame=f,point=point,**({} if gone is None else dict(lost_frame=gone)),
                        sample_indices=[a['sample_index'],b['sample_index']],
                        observation_ms=round(a['at']*1000),geometry_sha256=sha([a,b]),
                        **({'track_id':track} if track is not None else {}))
    return None

def proposal(shot,src,meaning):
    ref=shot.get('source_context_ref') or {}
    n=to_frames(shot['dur'])
    role=meaning['context_role'];effect=meaning['effect']
    policy=src.get('policy',{})
    if (src.get('kind')!='video' or shot.get('piece')!='footage' or not ref.get('source_sha256')
        or policy.get('subject')=='screen' or shot.get('owner_screen') or shot.get('screen_crop') or shot.get('captions') or shot.get('callback_media')
        or shot.get('speed_ramp') not in (None,'none') or abs(shot.get('source_dur',shot['dur'])-shot['dur'])>.001
        or n<FPS or role is None):
        return None,dict(status='not_applicable_shot')
    # A verified name identifies a brand/store, not purchase, ownership or value.
    # An unlabelled detector box can direct attention, but isn't proof of identity.
    # Geometry supports the intended effect; it never chooses the story.
    if effect is None:return None,dict(status='intent_unavailable')
    if effect not in SUPPORTED_EFFECTS[role]:
        return None,dict(status='intent_not_supported_by_recipe')
    seed=text_seed(shot,ref,n,role)
    if seed is None and role=='inspection' and effect=='emphasis':
        seed=price_seed(shot,ref,n,src) or stable_seed(shot,ref,n,src)
    if seed is None:return None,dict(status='no_qualified_spatial_anchor')
    start=seed['frame'];end=min(n,start+F(48),seed.get('lost_frame',n))
    # Preserve the existing transition's visible lead/tail. Do not start/stop
    # a tracked treatment inside a cross-shot animation.
    continuity=meaning.get('continuity',{})
    incoming=continuity.get('incoming',{}).get('picture_frames') or 0
    outgoing=continuity.get('outgoing',{}).get('picture_frames') or 0
    if start<incoming or end>n-outgoing:return None,dict(status='continuity_transition_priority')
    a=float(shot.get('at',0))+start/FPS;b=float(shot.get('at',0))+end/FPS
    if words_over(src,float(shot.get('at',0)),float(shot.get('at',0))+n/FPS):return None,dict(status='speech_priority')
    point=seed['point']
    if seed['kind'] in ('verified_timed_text','readable_price_position'):
        # Reuse the Hunt's reviewed optical controls, changing only timing and
        # measured spatial parameters of registered nodes.
        from hunt_treatments import inspection
        spec=inspection(shot['src'],shot.get('at',0),end-start,point,None)['vfx']
        spec.pop('trace',None)
        for node in spec['nodes']:
            for k in ('progress_frames','opacity_frames'):
                node[k]=[[t+start,v] for t,v in node[k]]
            if node['id']=='reticle.target':
                node['w']=max(50,min(440,seed['size'][0]+24))
                node['h']=max(32,min(360,seed['size'][1]+20))
            elif node['id']=='optical.loupe':
                node['center']=[390 if point[0]<.5 else 150,300 if point[1]>.40 else 670]
        spec['analysis']['frame_window']=[start,end]
        recipe='existing_hunt_optical_inspection'
    else:
        # Only nonsemantic attention: measured point -> existing TAPIR,
        # SAM2 and relative video-depth focus. No displayed object name.
        spec=dict(nodes=[],analysis=dict(frame_window=[start,end],track_points=[point],
                  mask_point=point,protect_subject=True,depth_provider='video-depth-anything-small',
                  focus_point=point,focus_track_point=0,focus_strength=.32,focus_fade_frames=F(6)))
        recipe='existing_tracked_subject_depth_focus'
    return spec,dict(status='selected',recipe=recipe,seed=seed,window=[start,end],
                     source_sha256=ref['source_sha256'],source_context_sha256=sha(ref),spec_sha256=sha(spec))

def resolve(plan,sources,*,apply=False):
    """Deterministic selection after compile. Each decision survives in the private plan.
    Keep manual choices and explicitly mark ineligible/budget-deferred shots.
    """
    from effects_library import validate_shot
    rows={s['src']:s for s in sources}
    if apply:plan['context_vfx_policy']={'version':VERSION,'max_effects':MAX_EFFECTS}
    elif plan.get('context_vfx_policy')!={'version':VERSION,'max_effects':MAX_EFFECTS}:
        raise ValueError('Context VFX policy changed')
    offers=[]
    for i,shot in enumerate(plan['shots']):
        decision=shot.get('context_vfx_decision',{})
        src=rows.get(shot.get('src'),{})
        meaning=intent(plan,shot,i,src)
        if shot.get('vfx') and (apply or decision.get('status')=='manual'):
            validate_shot(shot)
            manual_status='manual_hsv_geometry_only' if any(n.get('track_sign') for n in shot['vfx']['nodes']) else 'manual_review_required'
            offers.append((i,None,dict(status='manual',spec_sha256=sha(shot['vfx']),meaning=meaning,semantic_status=manual_status)));continue
        spec,decision=proposal(shot,src,meaning)
        decision['meaning']=meaning
        offers.append((i,spec,decision))
    eligible=sorted((o for o in offers if o[1] is not None),
                    key=lambda o:(o[2]['meaning']['effect'] not in ('evidence','place'),
                                  o[2]['seed']['kind']!='verified_timed_text',o[0]))
    # Give distinct planned viewer beats an opportunity before using the same
    # optical treatment repeatedly. Preserve explicit authored effects.
    first=[]; repeats=[]; seen=set()
    for offer in eligible:
        key=(offer[2]['meaning']['beat'],offer[2]['meaning']['effect'])
        (repeats if key in seen else first).append(offer)
        seen.add(key)
    chosen={i for i,_,_ in (first+repeats)[:MAX_EFFECTS]}
    for i,spec,decision in offers:
        shot=plan['shots'][i]
        if spec is not None and i not in chosen:
            decision=dict(status='deferred_effect_budget',candidate_recipe=decision['recipe'],meaning=decision['meaning']);spec=None
        if 'visual_context' in shot.get('source_context_ref',{}):
            decision['surface_handoff']=spatial_context.surface_handoff(shot['source_context_ref'])
            decision['surface_handoff']['native_eligibility']=(
                'review_required' if shot['source_context_ref'].get('native_plane_geometry')=='full_frame_static_portrait_candidate'
                and decision['meaning']['context_role']=='place_context' and decision['meaning']['effect'] in ('place','emphasis')
                and to_frames(shot['dur'])==F(27) else 'context_only_for_this_shot')
        if apply:
            shot['context_vfx_decision']=decision
            if spec is not None:shot['vfx']=spec;validate_shot(shot)
        elif shot.get('context_vfx_decision')!=decision or (decision['status']!='manual' and shot.get('vfx')!=spec):
            raise ValueError('Context-driven VFX decision or binding changed')
    return plan
