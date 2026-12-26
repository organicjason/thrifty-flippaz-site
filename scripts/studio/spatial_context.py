"""Deterministic, source-scoped recognition evidence from existing Studio tools.

No extra model or cache. Image-plane motion is not a physical action, identity,
depth, or material classification. The existing reviewed index is authoritative.
"""
import math
from itertools import combinations

from motion import F, FPS

MATERIALS = {'concrete','asphalt','wood','metal','glass','plastic','fabric','leather','tile','paper','stone','cardboard'}
NATIVE_MATERIALS = {'concrete','asphalt','wood','metal','tile','stone'}
MAX_TRACKS = 16
MAX_RELATIONS = 24


def scene_at(scenes, t):
    if not scenes:return 0  # earlier receipts record an uncut take as no scenes at all
    return next((i for i,(a,b) in enumerate(scenes) if a <= t < b), None)


def box_near(a,b):
    return (a['label']==b['label'] and
            max(abs(a[k]-b[k]) for k in ('x','y')) <= .09 and
            all(.67 <= a[k]/b[k] <= 1.5 for k in ('w','h')))


def tracklets(data):
    """Mutual unique association, never bridge a missing sample or scene cut."""
    tracks=[]; active={}; previous=None
    for i,row in enumerate(data.get('subjects',[])):
        t=row['at']; scene=scene_at(data.get('scenes',[]),t)
        candidates={j:b for j,b in enumerate(row['detections']) if b['confidence']>=.70}
        if previous is None or scene is None or previous[1]!=scene or not .49<=t-previous[0]<=.51:
            active={}
        edges={j:[k for k,tr in active.items() if box_near(tr['last'],b)] for j,b in candidates.items()}
        new={}
        for j,b in candidates.items():
            matches=edges[j]
            if len(matches)==1 and sum(matches[0] in e for e in edges.values())==1:
                tr=active[matches[0]]
            else:
                tr=dict(track_id=f't{i}:{j}',label=b['label'],observations=[],scene_index=scene)
                tracks.append(tr)
            tr['observations'].append(dict(sample_index=i,detection_index=j,at_ms=round(t*1000),
                                           box=[b[k] for k in ('x','y','w','h')]))
            tr['last']=b;new[j]=tr
        active=new;previous=(t,scene)
    return [{k:v for k,v in tr.items() if k!='last'} for tr in tracks if len(tr['observations'])>=2]


def relationships(tracks):
    pairs=[]
    for a,b in combinations(tracks,2):
        aa={o['sample_index']:o for o in a['observations']}
        bb={o['sample_index']:o for o in b['observations']}
        shared=sorted(aa.keys()&bb.keys())
        if len(shared)<2:continue
        def relative(i):
            p,q=aa[i]['box'],bb[i]['box']
            return (q[0]-p[0],q[1]-p[1],(p[2]+q[2])/2,(p[3]+q[3])/2)
        rel=[relative(i) for i in shared]
        near=all(abs(x)<=w+.04 and abs(y)<=h+.04 for x,y,w,h in rel)
        overlap=all(abs(x)<w and abs(y)<h for x,y,w,h in rel)
        da=[aa[shared[-1]]['box'][j]-aa[shared[0]]['box'][j] for j in (0,1)]
        db=[bb[shared[-1]]['box'][j]-bb[shared[0]]['box'][j] for j in (0,1)]
        types=[]
        if overlap:types.append('image_box_overlap')
        elif near:types.append('image_box_near')
        if near and len(shared)>=3 and min(math.hypot(*da),math.hypot(*db))>=.04 and math.dist(da,db)<=.025:
            types.append('image_co_motion_candidate')
        if not types:continue
        pairs.append(dict(track_ids=[a['track_id'],b['track_id']],labels=[a['label'],b['label']],
                          signals=types,sample_indices=shared,first_ms=aa[shared[0]]['at_ms'],
                          last_ms=aa[shared[-1]]['at_ms'],status='image_geometry_only'))
    return pairs[:MAX_RELATIONS]


def material_hints(src,start_ms,end_ms):
    """Only exact timed index terms; a material word is NOT associated with a quad."""
    out=[]
    for m in src.get('indexed_context',{}).get('moments',[]):
        a,b=m.get('start_ms'),m.get('end_ms')
        if m.get('scope')!='review' or type(a) is not int or type(b) is not int or not a<=start_ms<end_ms<=b:continue
        terms={str(v).casefold().strip() for v in m.get('tags',{}).get('object',[])}
        guesses=set(m.get('tags',{}).get('visual_candidate_material',[]))&MATERIALS
        for material in sorted(guesses):
            out.append(dict(material=material,moment_id=m.get('moment_id'),window_ms=[a,b],
                            status='vision_appearance_candidate_not_plane_identity',
                            material_region='lower_center_patch' if m.get('tags',{}).get('visual_candidate_material_region')==['lower_center_patch'] else 'unknown'))
        for material in sorted(terms&MATERIALS):
            out.append(dict(material=material,moment_id=m.get('moment_id'),window_ms=[a,b],
                            status='timed_material_word_not_plane_identity'))
    return out[:8]


def context(data,start_ms=0,end_ms=None,*,src=None,compact=False,all_tracks=None):
    end_ms=round(data.get('seconds',0)*1000) if end_ms is None else end_ms
    tracks=[]
    for tr in tracklets(data) if all_tracks is None else all_tracks:
        obs=[o for o in tr['observations'] if start_ms<=o['at_ms']<end_ms]
        if len(obs)>=2:
            tracks.append({**tr,'observations':obs})
    count=len(tracks)
    # Deterministic chronological, bounded packet; full detector grid remains in receipt.
    if compact and count>MAX_TRACKS:
        tracks=[tracks[round(i*(count-1)/(MAX_TRACKS-1))] for i in range(MAX_TRACKS)]
    else:tracks=tracks[:MAX_TRACKS]
    rel=relationships(tracks)
    if compact:
        for r in rel:
            indices=r.pop('sample_indices')
            r.update(sample_count=len(indices),first_sample_index=indices[0],last_sample_index=indices[-1])
    actions=[]
    for tr in tracks:
        obs=tr['observations']; first,last=obs[0],obs[-1]
        displacements=[math.dist(o['box'][:2],first['box'][:2]) for o in obs]
        actions.append(dict(track_id=tr['track_id'],label=tr['label'],first_ms=first['at_ms'],last_ms=last['at_ms'],
                         signal='image_position_changes' if max(displacements)>=.04 else 'image_position_stable',
                         status='not_physical_action'))
    if compact:
        tracks=[dict(track_id=t['track_id'],label=t['label'],scene_index=t['scene_index'],
                     observation_count=len(t['observations']),first=t['observations'][0],last=t['observations'][-1]) for t in tracks]
    else:
        # Only references in shot data; raw boxes already carried as spatial_samples.
        tracks=[{**t,'observations':[{k:v for k,v in o.items() if k!='box'} for o in t['observations']]} for t in tracks]
    plane_data=data.get('planar_observations')
    planes=[p for p in (plane_data or {}).get('patches',[])
            if start_ms<=p['first_ms']<p['last_ms']<end_ms and
            scene_at(data.get('scenes',[]),p['first_ms']/1000) is not None and
            scene_at(data.get('scenes',[]),p['first_ms']/1000)==scene_at(data.get('scenes',[]),p['last_ms']/1000)]
    plane_status=(plane_data or {}).get('status','legacy_not_measured')
    if plane_status=='measured_candidates' and not planes:plane_status='no_qualified_patch_in_window'
    result=dict(track_status='associated_image_candidates' if 'subjects' in data else 'not_measured',
                track_count=count,tracks_truncated=count>len(tracks),tracks=tracks,relationships=rel,
                motion_observations=actions,plane_status=plane_status,
                planar_patches=planes[:8],physical_interaction='unresolved',pose='unmeasured',material_identity='unresolved')
    if src is not None:
        moments=[]
        for m in src.get('indexed_context',{}).get('moments',[]):
            a,b=m.get('start_ms'),m.get('end_ms')
            if m.get('scope')=='review' and type(a) is int and type(b) is int and a<end_ms and b>start_ms:
                moments.append(dict(moment_id=m.get('moment_id'),use=m['use'],window_ms=[max(a,start_ms),min(b,end_ms)],
                                    status='timed_index_context_not_detector_inference',
                                    visual_hypotheses={k:v for k,v in m.get('tags',{}).items()
                                                       if k.startswith('visual_candidate_')}))
        result['timed_action_context']=sorted(moments,key=lambda m:m['window_ms'])[:24]
        result['material_hints']=material_hints(src,start_ms,end_ms)
        # Existing label policy is also a direct handoff; owner scopes can instead
        # retain their projected index moments. Never use this to widen a window.
        from video_labels import checked_visual
        result['label_visual_candidates']=[]
        for w in src.get('policy',{}).get('windows') or []:
            v=checked_visual(w.get('visual_candidate'))
            a,b=round(w['start']*1000),round(w['end']*1000)
            if v is None or a>=end_ms or b<=start_ms:continue
            result['label_visual_candidates'].append(dict(window_ms=[max(a,start_ms),min(b,end_ms)],
                                                          use=w['use'],status='vision_hypothesis',**v))
            if a<=start_ms and end_ms<=b and v['material'] in MATERIALS:
                hint=dict(material=v['material'],window_ms=[a,b],status='vision_appearance_candidate_not_plane_identity',material_region=v.get('material_region','unknown'))
                if hint not in result['material_hints']:result['material_hints'].append(hint)
    from perception import context as perception_context
    result['perception']=perception_context(data,start_ms,end_ms,compact=compact)
    pc=result['perception']
    if pc.get('landmark_status')=='measured_candidates':
        result['pose']='landmark_geometry_candidates' if any(r['pose_visible'] for r in pc['landmark_samples']) else 'not_observed_in_projected_samples'
    elif pc.get('landmark_status'):result['pose']=pc['landmark_status']
    if src is not None:
        # A localized appearance candidate must independently identify the
        # exact lower-center region and overlap the measured planar patch.
        regions=result['perception'].get('region_evidence',[])
        evidence=[]
        for h in result['material_hints']:
            if h.get('material_region')!='lower_center_patch':continue
            for r in regions:
                p=(data.get('planar_observations') or {}).get('patches',[])[r['patch_index']]
                if p in result['planar_patches'] and h['window_ms'][0]<=p['first_ms']<=r['at_ms']<=p['last_ms']<h['window_ms'][1] and start_ms<=p['first_ms']<p['last_ms']<end_ms:
                    evidence.append(dict(material=h['material'],source_patch_index=r['patch_index'],patch_index=result['planar_patches'].index(p),
                        window_ms=[p['first_ms'],p['last_ms']],patch_sha256=r['patch_sha256'],
                        status='localized_appearance_candidate_requires_review'))
        result['localized_surface_candidates']=evidence[:8]
    return result


def validate_planes(data):
    """Check optional fresh source measurements before saving/reusing a receipt."""
    d=data.get('planar_observations')
    if d is None:return
    if not isinstance(d,dict) or d.get('status') not in ('measured_candidates','unavailable') or not isinstance(d.get('patches'),list) or len(d['patches'])>48:
        raise ValueError('Invalid planar observation receipt')
    if d['status']=='unavailable' and d['patches']:raise ValueError('Unavailable plane has observations')
    for p in d['patches']:
        if not isinstance(p,dict) or not all(type(p.get(k)) is int for k in ('first_ms','last_ms','inliers')):
            raise ValueError('Invalid planar observation timing')
        if not 0<=p['first_ms']<p['last_ms']<data['seconds']*1000 or p['last_ms']-p['first_ms']!=500 or not 12<=p['inliers']<=120:
            raise ValueError('Invalid planar observation evidence')
        if (p.get('coordinate_space')!='normalized_decoded_proxy' or type(p.get('rms_px')) not in (int,float) or not 0<=p['rms_px']<=2 or
            any(type(p.get(k)) is not int or p[k]<=0 for k in ('frame_width','frame_height'))):
            raise ValueError('Invalid planar observation geometry')
        for t in (p['first_ms'],p['last_ms']):
            rows=data.get('subjects',[])
            if t%500 or t//500>=len(rows) or round(rows[t//500]['at']*1000)!=t or any(rows[t//500].get(k)!=p[k] for k in ('frame_width','frame_height')):
                raise ValueError('Planar observation lacks exact detector frame geometry')
        for key in ('first_quad','last_quad'):
            pts=p.get(key)
            if not isinstance(pts,list) or len(pts)!=4 or any(not isinstance(q,list) or len(q)!=2 or any(type(v) not in (int,float) or not 0<=v<=1 for v in q) for q in pts):
                raise ValueError('Invalid planar observation quad')
            turns=[(pts[(i+1)%4][0]-pts[i][0])*(pts[(i+2)%4][1]-pts[(i+1)%4][1])-
                   (pts[(i+1)%4][1]-pts[i][1])*(pts[(i+2)%4][0]-pts[(i+1)%4][0]) for i in range(4)]
            if min(turns)<.0001:raise ValueError('Non-convex planar observation quad')


def surface_handoff(ref):
    c=ref.get('visual_context')
    if not c:return {'status':'legacy_not_measured'}
    hints=c.get('material_hints',[])
    native_hints=[h for h in hints if h['material'] in NATIVE_MATERIALS]
    patches=c.get('planar_patches',[])
    return dict(status=('review_geometry_and_material_association' if native_hints and patches else
                        'material_and_plane_unresolved' if not hints and not patches else
                        'material_unsupported_by_native_recipe' if patches and hints else
                        'material_unresolved' if patches else 'plane_unresolved'),
                source_sha256=ref.get('source_sha256'),source_window_ms=ref.get('source_window_ms'),
                material_hints=hints,planar_patches=patches,localized_surface_candidates=c.get('localized_surface_candidates',[]),
                native_recipe='existing_hunt_native_spatial_title',
                required_review=['plane corners in rendered plate','surface identity on selected plane','aspect','focal estimate'])


def reviewed_native_plane(moment, working_sha256):
    """Translate an explicitly reviewed Studio shot candidate to the native
    Hunt's existing 540x960 plate controls. Review must choose the patch,
    confirm its material and supply focal/aspect; the model cannot do this.
    The existing native tracker independently measures every rendered frame.
    """
    from context_vfx import portrait_stream, sha
    ref=moment['source_context_ref']
    review=moment.get('context_plane_review')
    if not isinstance(review,dict) or review.get('confirmed') is not True:
        raise ValueError('Source-context plane requires explicit review')
    if ref.get('working_sha256')!=working_sha256 or not portrait_stream(ref) or ref.get('native_plane_geometry')!='full_frame_static_portrait_candidate':
        raise ValueError('Native plane source bytes or portrait coordinate space changed')
    if review.get('source_context_sha256')!=sha(ref):
        raise ValueError('Native plane review no longer matches exact context')
    start=round(moment['at']*1000)
    end=round((moment['at']+moment['frames']/FPS)*1000)
    if ref.get('source_window_ms')!=[start,end] or moment['frames']!=F(27):
        raise ValueError('Native plane review requires the exact native animation length')
    surface=review.get('surface')
    if surface not in NATIVE_MATERIALS:
        raise ValueError('Native plane material has no existing profile')
    patch_index=review.get('patch_index')
    patches=ref.get('visual_context',{}).get('planar_patches',[])
    if type(patch_index) is not int or not 0<=patch_index<len(patches):
        raise ValueError('Native plane review has no selected measured patch')
    patch=patches[patch_index]
    if (patch.get('first_ms')!=start or patch.get('coordinate_space')!='normalized_decoded_proxy' or
        type(patch.get('frame_width')) is not int or type(patch.get('frame_height')) is not int or
        patch['frame_width']*16!=patch['frame_height']*9):
        raise ValueError('Native plane must start at exact measured shot source frame')
    quad=patch['first_quad']
    corners=[[round(x*540,3),round(y*960,3)] for x,y in quad]
    # Native plate is full-frame static portrait, so no crop/zoom transform.
    # The selected quad may be refined by an explicit review, within its support.
    if 'corners' in review:
        actual=review['corners']
        if (not isinstance(actual,list) or len(actual)!=4 or
            any(not isinstance(q,list) or len(q)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in q) for q in actual) or
            any(math.dist(a,b)>35 for a,b in zip(actual,corners))):
            raise ValueError('Reviewed plane outside measured patch; use separate manual review')
        corners=actual
    aspect,focal=review.get('aspect'),review.get('focal_px')
    if type(aspect) not in (int,float) or not .3<=aspect<=5 or type(focal) not in (int,float) or not 250<=focal<=900:
        raise ValueError('Native plane requires reviewed aspect and focal estimate')
    return dict(corners=corners,aspect=aspect,focal_px=focal,surface=surface)
