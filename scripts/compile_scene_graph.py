"""Constrain DeepSeek to source references. Model output can select, never write copy."""
import json
import math
import re
from datetime import date

from video_labels import allowed_frames
from video_api import ROOT, BIBLE, need, file_hash, fingerprint

ZONES = BIBLE['guardrails']['zones']
BROLL = BIBLE['fallback']
FPS = BIBLE['fps']
LIMIT = 12


def classify(ai, info, sheet):
    prompt = """Return a JSON object with exactly series, item_slug, focus, clear, clean, private, roles.
Use one supplied series or Unsorted_B_Roll if unclear. item_slug is 2-3 lowercase underscore-separated
object words, no names. focus is top_left, top_right, bottom_left, bottom_right or center in the
portrait frame. clear is the list of completely clear corners. clean is true only for a clean physical
object opening. private is true for bystanders, identifying information or doubt. roles is an array
of actual supported beat IDs from that series. Use only what is present. Silent generic street,
store entry and rack footage is B-roll. A sale requires evidence beyond the sight of an item.
Never infer a price, buyer, identity, joke, or purchase from appearance alone."""
    data = ai.decide('classify', prompt, {'series':BIBLE['series'], 'source':info}, [sheet])
    need(set(data)=={'series','item_slug','focus','clear','clean','private','roles'}, 'invalid route keys')
    series = data['series']
    need(series in BIBLE['series'] or series==BROLL, 'unknown series')
    need(re.fullmatch(r'[a-z0-9]{1,28}(?:_[a-z0-9]{1,28}){1,2}',data['item_slug']), 'invalid item')
    need(data['focus'] in ZONES or data['focus']=='center', 'invalid focus')
    need(type(data['clean']) is bool and type(data['private']) is bool, 'missing visual checks')
    need(isinstance(data['clear'],list) and set(data['clear']) <= set(ZONES), 'bad corners')
    roles = {b[2] for b in BIBLE['series'].get(series,{}).get('beats',[])}
    need(isinstance(data['roles'],list) and set(data['roles']) <= roles, 'unsupported role')
    if data['private'] or not data['roles']:
        data.update(series=BROLL, roles=[])
    return data


def context_text(text):
    """Privacy/length gate for private unverified recognition, not factual approval."""
    need(isinstance(text,str) and 0 < len(text.strip()) <= 100 and text.isprintable(), 'unsuitable caption')
    need(not re.search(r'@|https?://|www\.|\d{4,}|\d[\d .()+-]{6,}\d|\b(street|avenue|road|lane|drive|boulevard|address|order|email)\b',text,re.I),
         'private caption')
    return text


def safe_text(text):
    context_text(text)
    # A spoken claim cannot replace a verified sale record.
    need(not re.search(r'[$€£]|\b(dollars?|bucks?|worth|comps?|sold for)\b',text,re.I), 'unverified monetary dialogue')
    return text


def verified_sale(slug):
    path = ROOT/'src/data/recent-sales.json'
    sales = json.loads(path.read_text())['sales']
    matched = [s for s in sales if s.get('slug')==slug]
    if len(matched)!=1:
        return None
    s = matched[0]
    price = s.get('price')
    if type(price) not in (float,int) or not 0 < price < 10000000:
        return None
    sold = date.fromisoformat(s['date'])
    shipping = s.get('shipping')
    ship = f'Shipping \u0024{shipping:.2f}' if type(shipping) in (float,int) and 0 <= shipping < 100000 else 'Shipping unknown'
    return f'Sold \u0024{price:.2f} · {sold.isoformat()} · {ship}'


def profile_for(name):
    need(name in BIBLE['profiles'], 'unknown archetype')
    style = json.loads((ROOT/BIBLE['profiles'][name]).read_text())
    need(style['name']==name and type(style['version']) is int and style['version']>0
         and style['output_fps']==FPS, 'archetype identity')
    need(0 < style['cut_rhythm_sec']['min'] <= style['cut_rhythm_sec']['max'] <= 6
         and type(style['badge_duration_frames']) is int and 30<=style['badge_duration_frames']<=180
         and style['transition'] in ('dissolve','hard_cut') and 0<=style['dissolve_frames']<=10
         and (style['transition']=='dissolve') == bool(style['dissolve_frames'])
         and -18<=style['quiet_bed_db']<=0, 'invalid style timing')
    return style


def select_profile(route, sale_slug=None):
    allowed = route['profiles']
    default = BIBLE['content_defaults'][route['content_type']]
    if len(allowed)>1 and sale_slug:
        return 'Proof_Cut'
    return default if default in allowed else allowed[0]


def slots(route, style):
    """Split each beat evenly. Never truncate a final beat or stretch a short source."""
    low, high = [round(style['cut_rhythm_sec'][s]*FPS) for s in ('min','max')]
    result = []
    for start,end,role in route['beats']:
        # Quantize the shared beat boundaries first; fractional-second beats
        # must not independently discard half a frame at either side of a join.
        first, last = round(start*FPS), round(end*FPS)
        length = last-first
        need(length>0,'empty beat after frame quantization')
        count = math.ceil(length/high)
        for i in range(count):
            n = (i+1)*length//count - i*length//count
            need(low<=n<=high, 'incompatible timing')
            result.append(dict(role=role, frames=n, at=first+i*length//count))
    return result


def compile_graph(indexes, sheets, ai):
    need(0 < len(indexes)==len(sheets)<=LIMIT, 'invalid selection size')
    for x,p in zip(indexes,sheets):
        need(file_hash(p)==x['sheet_sha256'] and not x['routing']['private'], 'index and sheet mismatch')
    if getattr(ai,'story_mode',False) and BIBLE['series'].get(indexes[0]['routing']['series'],{}).get('studio_recipe'):
        need(len({x['routing']['series'] for x in indexes})==1,'mixed series')
        from video_story import compile_story
        return compile_story(indexes,sheets)
    first = indexes[0]['routing']
    series, item = first['series'], first['item_slug']
    need(series in BIBLE['series'], 'unrouted footage')
    scripted = getattr(ai, 'scripted', False)
    need(all(a['routing']['series']==series and (a['routing']['item_slug']==item or
             (scripted and series=='The_Hunt')) for a in indexes),'different items')
    if scripted:
        need(len({x['sha256'] for x in indexes}) >= 2, 'hunt needs footage' if series=='The_Hunt' else 'sequence needs variety')
        need(len({x.get('label',{}).get('session') for x in indexes}) == 1, 'mixed outings')
    route = BIBLE['series'][series]
    sale_key = indexes[0].get('sale_slug')
    need(all(x.get('sale_slug')==sale_key for x in indexes),'mixed sale references')
    sale = verified_sale(sale_key) if sale_key else None
    need(not sale_key or sale,'unmatched sale reference')
    name = select_profile(route,sale_key)
    style = profile_for(name)
    timeline = slots(route,style)
    need(all(any(s['role'] in x['routing']['roles'] for x in indexes) for s in timeline),'missing beat evidence')
    adaptive = series == 'The_Hunt' and getattr(ai,'scripted',False)
    if not adaptive:
        need(sum(x['frames'] for x in indexes)>=sum(s['frames'] for s in timeline),'short shoot')
    if series in ('What_Sold','Forty_Dollars_Entered_Chat'):
        need(sale, 'missing unique verified sale')
    media = [dict(id=i, frames=x['frames'], routing=x['routing'], speech=x['segments'] if x['owner_audio'] else [])
             for i,x in enumerate(indexes)]
    if scripted:
        for row,clip in zip(media,indexes):
            label = clip.get('label',{})
            row['ranges'] = allowed_frames(label,clip['frames'],FPS,series)
            if series=='The_Hunt':
                row['target']=clip.get('target')
                row['rollout']=next(((math.ceil(w['start']*FPS),math.floor(w['end']*FPS))
                                      for w in label.get('windows',[]) if w['use']=='rollout'),None)
            if series=='What_Sold':
                need(label.get('origin')=='reviewed' and label.get('sale_slug')==sale_key,
                     'unconfirmed sale footage')
    prompt = """Compile the supplied JSON timeline. Return {"payoff":"watch","cuts":[{"source":0,"start_frame":0,"speech":null}]}.
One cut per slot in order, source is a zero-based input number, start_frame a zero-based integer at 30fps,
speech a zero-based supplied owner segment number or null. Never split or invent speech. Never reuse footage.
For each detail_1_and_2 selection include pin as [x,y] in the fitted portrait image (normalized
0 to 1), on the specific mark only when unambiguous. Otherwise omit pin. Leave speech null for
verified_sale_and_shipping and small_sale_payout and the first choice shot. The first three seconds of Treasure_Acquired are clean.
Select clear physical object footage for the first slot without speech. Match each role precisely.
Use exactly one supplied payoff. Use supporting speech when necessary for an observation, research,
a current status, tally, item detail or outcome. Do not infer events, prices or connections. If impossible return {}."""
    plan = None
    if not adaptive:
        plan = ai.decide('compile',prompt,dict(slots=timeline,media=media,payoffs=BIBLE['payoffs'],sale=sale),sheets)
    if adaptive and not plan:
        timeline, plan = ai.hunt_plan(media,sheets,route['seconds'][1]*FPS,
                                      round(style['cut_rhythm_sec']['max']*FPS))
    need(set(plan)=={'payoff','cuts'} and plan['payoff'] in BIBLE['payoffs'] and
         isinstance(plan['cuts'],list) and len(plan['cuts'])==len(timeline),'incomplete graph')
    scenes, voices, used, proof = [], [], {}, {}
    for i,(slot,cut) in enumerate(zip(timeline,plan['cuts'])):
        need(set(cut)-{'pin'}=={'source','start_frame','speech'},'freehand content')
        src, start, voice = cut['source'],cut['start_frame'],cut['speech']
        need(type(src) is int and 0<=src<len(media) and type(start) is int and start>=0,'invalid source')
        x = indexes[src]
        r = x['routing']
        role,n = slot['role'],slot['frames']
        need(role in r['roles'] and start+n<=x['frames'],'unsupported selection')
        if scripted:
            need(any(a<=start and start+n<=b for a,b in media[src]['ranges']),'outside shot evidence')
        spans = used.setdefault(x['sha256'],[])
        need(all(b<=start or a>=start+n for a,b in spans),'reused footage')
        spans.append((start,start+n))
        focus = r['focus']
        corner = ZONES.get(focus) if focus!='center' else next((z for z in ZONES if z in r['clear']),None)
        clean = i==0 or (series=='Treasure_Acquired' and slot['at']<90)
        if clean:
            need(r['clean'] and voice is None and (i!=0 or n>=45),'unclean opening')
        text = None
        effect = 'raw_clean' if clean else 'detail_hold'
        pin = cut.get('pin')
        if pin is not None:
            need(style['detail_pins'] and role=='detail_1_and_2' and not clean and
                 isinstance(pin,list) and len(pin)==2 and all(type(q) in (float,int) and .03<=q<=.97 for q in pin),
                 'unsafe pin')
            quadrant = ('top_' if pin[1]<.5 else 'bottom_')+('left' if pin[0]<.5 else 'right')
            need(focus==quadrant or (focus=='center' and all(.42<=q<=.58 for q in pin)), 'pin misses focus')
            effect = 'provenance_pin_drop'
        if voice is not None:
            need(role not in ('verified_sale_and_shipping','small_sale_payout'), 'receipt collision')
            need(x['owner_audio'] and type(voice) is int and 0<=voice<len(x['segments']),'unverified speaker')
            v = x['segments'][voice]
            a,b = v['start_ms'],v['end_ms']
            need(start*1000<=a*FPS<b*FPS<=(start+n)*1000,'cut speech')
            text = safe_text(v['text'])
            need(len(text)*1000 <= (b-a)*22,'caption too fast')
            voices.append(dict(clip_id=x['sha256'],start_ms=a,end_ms=b,verbatim_transcript=text,
                               scene_number=i+1,offset_ms=round(a-start*1000/FPS)))
            if pin is None:
                effect = 'kinetic_caption'
            proof.setdefault(role,set()).add(text)
        # In the payout series the first four seconds are a clean shot.
        # Put the receipt on the first decision shot so it never covers that hook.
        receipt = 'small_sale_payout' if series=='Forty_Dollars_Entered_Chat' and i==1 else role
        if not clean and (receipt in ('verified_sale_and_shipping','small_sale_payout') or
                          (role=='research_or_sold_comp' and sale and not text)) and receipt not in proof:
            need(text is None and sale,'receipt collision')
            text, effect = sale, 'comp_receipt_stack'
            proof[receipt] = {sale}
        badge_frames = min(style['badge_duration_frames'],n) if effect=='comp_receipt_stack' else None
        if badge_frames:
            need(len(text)*FPS <= badge_frames*25,'receipt too fast')
        if text:
            need(corner in r['clear'],'obstructed safe zone')
        scenes.append(dict(scene_number=i+1,beat_role=role,
                           frames=n,duration_sec=n/FPS,source_frame=start,media_file=x['media'],
                           sha256=x['sha256'],focal_point_quadrant=focus,graphic_safe_zone=corner,
                           effect_preset=effect,overlay_text=text,callout_pin=pin,badge_frames=badge_frames,sfx_cue=None))
    if scripted:
        if adaptive:
            for row in media:
                target=row.get('target')
                if target:
                    need(any(c['source']==row['id'] and c['start_frame']<=target['start'] and
                             c['start_frame']+s['frames']>=target['end']
                             for c,s in zip(plan['cuts'],timeline)),'find missing from cut')
        lengths = {}
        for scene in scenes:
            digest = scene['sha256']
            lengths[digest] = lengths.get(digest, 0) + scene['frames']
        need(len(lengths) >= 2 and max(lengths.values()) * 5 <= sum(lengths.values()) * 3,
             'sequence needs variety')
    required = {'verified_sale_and_shipping','small_sale_payout','jason_observation','actual_decision',
                'honest_recap','research_or_sold_comp','current_status','sold_and_remaining','days_listed_ticker'}
    for _,_,role in route['beats']:
        if role in required:
            need(proof.get(role),'missing outcome evidence')
    if series=='Treasure_Acquired':
        need(len(proof.get('detail_1_and_2',()))>=2,'need two distinct supported details')
    return dict(project=BIBLE['project'],timeline_fps=FPS,series=series,content_type=route['content_type'],plot_id=route['plot_id'],
                style_profile=name,style_version=style['version'],style_digest=fingerprint(style),format='Reel',viewer_payoff=plan['payoff'],total_duration_sec=sum(s['frames'] for s in scenes)/FPS,
                audio_track=dict(voice_clips=voices,music_bed=style['default_music_bed'],ducking_db=-18),
                scenes=scenes,qa_verification=dict(object_shown_first_clean=True,zero_invented_dialogue=True,
                focal_points_unobstructed=None,sound_off_captions_complete=None),rules_digest=fingerprint([BIBLE,style]))

