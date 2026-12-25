"""Render the validated selection. Unselected audio is never mixed into the result."""
import json
import math
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageStat, ImageChops

from compile_scene_graph import profile_for, ZONES
from video_api import ROOT, need, file_hash, fingerprint

W,H = 1080,1920
RATE = 48000


def run(*args):
    return subprocess.run(args,check=True,capture_output=True,timeout=480)


def ff(*args):
    return run('ffmpeg','-hide_banner','-v','error','-nostdin','-y','-filter_complex_threads','2',*args)


def font(path,size,work):
    try:
        return ImageFont.truetype(str(ROOT/path),size)
    except OSError:
        from fontTools.ttLib import TTFont
        ttf = work/(Path(path).stem+'.ttf')
        if not ttf.exists():
            ft = TTFont(ROOT/path)
            ft.flavor = None
            ft.save(ttf)
        return ImageFont.truetype(str(ttf),size)


def badge(scene,style,work):
    corner = scene['graphic_safe_zone']
    focus = scene['focal_point_quadrant']
    need(corner in ZONES and (focus=='center' or ZONES[focus]==corner),'focus collision')
    money = scene['effect_preset']=='comp_receipt_stack'
    colors = style['colors']
    size = style['facts_px' if money else 'type_px']
    words = scene['overlay_text'].split()
    need(bool(words),'empty overlay')
    for px in range(size,31,-1):
        f = font(style['fonts'][int(money)],px,work)
        lines = []
        for word in words:
            if lines and f.getlength(lines[-1]+' '+word)<360:
                lines[-1] += ' '+word
            else:
                lines.append(word)
        if max(f.getlength(l) for l in lines)<=360 and len(lines)<=5:
            break
    else:
        need(False,'text does not fit')
    width = math.ceil(max(f.getlength(l) for l in lines))+52
    height = (px+14)*len(lines)+40
    x = 88 if corner.endswith('left') else 992-width
    y = 285 if corner.startswith('top') else 1470-height
    need(80<=x and x+width<=1000 and 220<=y and y+height+20<=1500,'unsafe text')
    need((x+width<=540 or x>=540) and (y+height+20<=960 or y>=960),'crossed quadrant')
    img = Image.new('RGBA',(width,height))
    draw = ImageDraw.Draw(img)
    bg = style['receipt_background'] if money else 'green'
    draw.rounded_rectangle((0,0,width-1,height-1),radius=13,fill=colors[bg]+format(style['card_opacity'],'02x'))
    draw.rectangle((0,18,5,height-18),fill=colors['rust' if money else style['accent']])
    for i,line in enumerate(lines):
        draw.text((25,19+i*(px+14)),line,font=f,anchor='lt',fill=colors['green' if money else 'cream'])
    return img,x,y


def motion(style, onset, receipt):
    # Evaluate a damped spring in frame time, keeping overshoot inside the safe area.
    if not receipt:
        return f"16*pow(max(0,1-(n-1-{onset})/5),2)"
    k = style['spring_physics']
    decay = k['damping']/(2*k['mass'])
    omega = math.sqrt(k['stiffness']/k['mass']-decay**2)
    t = f"((n-1-{onset})/30)"
    return f"20*exp(-{decay}*{t})*cos({omega}*{t})"


def picture_filters(style):
    g = style['grade']
    filters = f",eq=contrast={g['contrast']}"
    if g['red'] or g['blue']:
        filters += f",colorbalance=rm={g['red']}:bm={g['blue']}"
    if g['grain']:
        filters += f",noise=alls={g['grain']}:allf=t+u:all_seed=17"
    return filters


def detail_pin(pin,work,number,color):
    x,y = round(pin[0]*W),round(pin[1]*H)
    dx,dy = (1 if x<W/2 else -1),(1 if y<H/2 else -1)
    path = work/f'pin-{number}-%d.png'
    for f in range(1,7):
        layer = Image.new('RGBA',(W,H))
        draw = ImageDraw.Draw(layer)
        draw.line((x+dx*6,y+dy*6,x+dx*f*10,y+dy*f*10),fill=color,width=3)
        draw.ellipse((x-5,y-5,x+5,y+5),outline='white',width=2)
        layer.save(str(path)%f)
    return str(path)


def render(graph,sources,bed,out):
    need(graph.get('timeline_fps',graph.get('fps',30))==30,'legacy renderer requires its explicit 30fps graph; do not send Studio frames')
    work = out.parent
    style = profile_for(graph['style_profile'])
    need(graph['style_digest']==fingerprint(style),'template changed since compilation')
    need(graph['scenes'][0]['frames']>=45 and graph['scenes'][0]['effect_preset']=='raw_clean'
         and not graph['scenes'][0]['overlay_text'],'unclean first shot')
    clips = {v['scene_number']:v for v in graph['audio_track']['voice_clips']}
    parts,expected,intervals = [],[],[]
    total = 0
    previous = None
    for scene in graph['scenes']:
        i,n = scene['scene_number'],scene['frames']
        voice = clips.get(i)
        src = sources[scene['sha256']]
        start = scene['source_frame']/30
        inputs = ['-ss',str(start),'-t',str(n/30+.15),'-i',str(src)]
        # Fit the entire portrait or landscape frame so a mark cannot be cropped away.
        color = style['colors']['green'].replace('#','0x')
        vf = (f'[0:v:0]fps=30,trim=end_frame={n},setpts=PTS-STARTPTS,'
              f'scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2,'
              f'pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color={color},setsar=1')
        # Hold the outgoing frame for a short dissolve into the incoming shot.
        # No timeline overlap or masking of captions, and never touch the hook.
        if scene['effect_preset']!='raw_clean':
            vf += picture_filters(style)
        count = style['dissolve_frames']
        layer = 1
        if count and previous and not previous['overlay_text'] and not scene['overlay_text']:
            inputs += ['-ss',str((previous['frames']-1)/30),'-i',str(part)]
            vf += (f"[current];[1:v]trim=end_frame=1,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop={count},"
                   f"format=yuva420p,fade=out:s=0:n={count}:alpha=1[tail];"
                   f"[current][tail]overlay=eof_action=pass:repeatlast=0")
            layer += 1
        if scene['callout_pin']:
            need(i>1 and style['detail_pins'],'unexpected pin')
            inputs += ['-framerate','30','-start_number','1','-i',detail_pin(scene['callout_pin'],work,i,style['colors'][style['accent']])]
            vf += f'[detail];[detail][{layer}:v]overlay=0:0:repeatlast=1'
            layer += 1
        check_frame = n//2
        if scene['overlay_text']:
            need(i>1 and scene['effect_preset']!='raw_clean','unclean opening')
            img,x,y = badge(scene,style,work)
            png = work/f'{i}.png'
            img.save(png)
            inputs += ['-i',str(png)]
            onset,stop = 0,scene['badge_frames'] or n
            if voice:
                need(voice['verbatim_transcript']==scene['overlay_text'] and voice['clip_id']==scene['sha256'],'altered speech')
                a,b = voice['start_ms'],voice['end_ms']
                first_ms = a-start*1000
                onset = math.floor(first_ms*.03+1e-7)
                stop = math.ceil((b-start*1000)*.03-1e-7)
                need(0<=onset<stop<=n,'missing caption interval')
                intervals.append(((total+onset)/30,(total+stop)/30,src,a,b,(total/30+first_ms/1000)))
            check_frame = (onset+stop)//2
            rise = motion(style,onset,bool(scene['badge_frames']))
            vf += (f"[base];[base][{layer}:v]overlay=x={x}:y='{y}+{rise}':"
                   f"enable='between(t,{onset}/30,({stop}-0.1)/30)':format=auto")
            expected.append((total+check_frame,i,scene,img,x,y))
        part = work/f'scene-{i}.mp4'
        ff(*inputs,'-filter_complex',vf+',format=yuv420p[v]','-map','[v]','-an','-r','30','-fps_mode','cfr','-frames:v',str(n),
           '-c:v','libx264','-threads','3','-crf','17','-preset','veryfast',str(part))
        parts.append('file '+part.name+'\nduration '+str(n/30))
        total += n
        previous = scene
    need(total==round(graph['total_duration_sec']*30),'wrong length')
    concat = work/'shots.txt'
    concat.write_text('\n'.join(parts)+'\n')
    video = work/'picture.mp4'
    ff('-f','concat','-safe','1','-i',str(concat),'-c','copy',str(video))
    # Only a supplied, cleared file. Preserve silence and never synthesize music.
    length = total/30
    args = ['-i',str(bed)]
    af = [f'[0:a:0]aresample={RATE},atrim=end_sample={total*1600},asetpts=PTS-STARTPTS,asetnsamples=n=160:p=0,volume={style["quiet_bed_db"]}dB']
    for j,(on,off,src,a,b,at) in enumerate(intervals,1):
        args.extend(['-i',str(src)])
        af[0] += f",volume=-18dB:enable='between(t,{on},{off})'"
        af.append(f'[{j}:a:0]aresample={RATE},atrim=start_sample={a*48}:end_sample={b*48},'
                  f'asetpts=PTS-STARTPTS,adelay={round(at*RATE)}S:all=1')
    filt = ';'.join(line+f'[a{j}]' for j,line in enumerate(af))
    filt += ';'+''.join(f'[a{j}]' for j in range(len(af)))+f'amix=inputs={len(af)}:duration=first:normalize=0[m]'
    mix = work/'mix.wav'
    ff(*args,'-filter_complex',filt,'-map','[m]','-c:a','pcm_f32le','-ar','48000','-ac','2',str(mix))
    silent_ok = graph['audio_track']['music_bed']=='none' and not graph['audio_track']['voice_clips']
    levels = measure(mix,silent_ok)
    if silent_ok and float(levels['input_i']) < -60:
        # No music and no speech (Jay 2026-12-13: music is added in Instagram). Keep the track silent.
        ff('-i',str(video),'-i',str(mix),'-map','0:v','-map','1:a','-c:v','copy',
           '-c:a','aac','-b:a','192k','-ar','48000','-t',str(length),'-movflags','+faststart',str(out))
        return expected
    gain = -14.0-float(levels['input_i'])
    for attempt in range(3):
        # A common gain after ducking preserves the relative level. Check the AAC,
        # since short speech bursts and limiting can move integrated loudness.
        norm = f'volume={gain}dB,aresample=96000,alimiter=limit=0.82:level=0:latency=1'
        ff('-i',str(video),'-i',str(mix),'-map','0:v','-map','1:a','-c:v','copy','-af',norm,
           '-c:a','aac','-b:a','192k','-ar','48000','-t',str(length),'-movflags','+faststart',str(out))
        error = -14.0-float(measure(out)['input_i'])
        if abs(error)<.25:
            break
        gain += error
    return expected


def measure(file,silent_ok=False):
    proc = run('ffmpeg','-nostdin','-hide_banner','-i',str(file),'-vn','-af',
               'loudnorm=I=-14:TP=-1.5:LRA=9:print_format=json','-f','null','-')
    log = proc.stderr.decode()
    data, _ = json.JSONDecoder().raw_decode(log[log.rindex('{'):])
    if not math.isfinite(float(data['input_i'])):
        need(silent_ok,'silent mix')
        data['input_i'] = data['input_tp'] = '-70'
    return data


def frame(file,n):
    raw = ff('-ss',f'{n/30:.8f}','-i',str(file),'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','pipe:1').stdout
    return Image.frombytes('RGB',(W,H),raw)


def audit(file,graph,expected,ai):
    streams = json.loads(run('ffprobe','-v','error','-show_streams','-of','json',str(file)).stdout)['streams']
    v,a = streams
    count = sum(s['frames'] for s in graph['scenes'])
    need((v['width'],v['height'],v['avg_frame_rate'],int(v['nb_frames']))==(W,H,'30/1',count)
         and abs(float(a['duration'])-count/30)<.08,'export timing mismatch')
    levels = measure(file,graph['audio_track']['music_bed']=='none' and not graph['audio_track']['voice_clips'])
    silent = graph['audio_track']['music_bed']=='none' and not graph['audio_track']['voice_clips']
    need(silent or (abs(float(levels['input_i'])+14)<=.6 and float(levels['input_tp'])<0),'export loudness mismatch')
    need(len(expected)==sum(bool(s['overlay_text']) for s in graph['scenes']),'missing overlay')
    for tick,i,scene,img,x,y in expected:
        actual = frame(file,tick)
        crop = actual.crop((x,y,x+img.width,y+img.height))
        delta = ImageStat.Stat(ImageChops.difference(crop,img.convert('RGB'))).mean
        need(max(delta)<28,'burned text mismatch')
    # Include the precise opening, then sample the middle of every beat and caption.
    samples = {0:graph['scenes'][0]}
    offset = 0
    for s in graph['scenes']:
        if not s['overlay_text']:
            samples[offset+s['frames']//2] = s
        offset += s['frames']
    for tick,_,scene,_,_,_ in expected:
        samples[tick] = scene
    reviews = []
    times = sorted(samples)
    for start in range(0,len(times),9):
        selected = sorted(set([0]+times[start:start+9]))
        pics,notes = [],[]
        for t in selected:
            pic = frame(file,t)
            pic.thumbnail((540,960))
            path = file.parent/f'frame-{t}.jpg'
            pic.save(path,quality=87)
            pics.append(path)
            s = samples[t]
            notes.append({'role':s['beat_role'],'text':next((e[2]['overlay_text'] for e in expected if e[0]==t),None),
                          'focus':s['focal_point_quadrant']})
        reviews.append(ai.review(pics,notes))
    return dict(frames=count,lufs=float(levels['input_i']),peak=float(levels['input_tp']),checks=reviews)


def scene_sources(d, scenes):
    """Resolve the source the collector actually bound to each scene."""
    origins, ids = [], []
    for scene in scenes:
        h = scene['sha256']
        if h in d.phone_ids:
            need(h in d.phone_files, 'missing phone file')
            origin, file_id = 'TF Intake', d.phone_ids[h]
        else:
            path = scene.get('media_file')
            if not path:
                paths = [k for k,v in d.inputs.items() if v==h]
                need(len(paths)==1, 'ambiguous library source')
                path = paths[0]
            need(d.inputs.get(path)==h and path in getattr(d,'library',{})
                 and path.endswith('/'+h+'/source.MOV'), 'clip outside business library')
            file_id = d.library[path].get('ID')
            need(file_id and d.known[path].get('ID')==file_id, 'library membership changed')
            origin = 'Thrifty Flippaz library'
        origins.append(origin)
        ids.append(file_id)
    return dict(source_scope=origins[0] if len(set(origins))==1 else 'Mixed business sources',
                source_origins=origins,source_ids=ids)


def deliver(d,graph,ai,key,*,review_sources=None):
    if graph.get('story'):
        from video_story import render_story
        return render_story(d,graph,key)
    need(not getattr(ai,'story_mode',False),'automatic output requires Studio')
    if hasattr(d,'bind_sources'):
        graph = dict(graph,**scene_sources(d,graph['scenes']))
        if graph.get('review_only') and all(not v[2]['subject'] for v in graph['capture_order']):
            graph['series']='Capture_Review'
    ready = '04_READY_TO_POST/'+key+'.mp4'
    review_only = review_sources is not None
    need(review_only == bool(graph.get('review_only')), 'review output scope')
    if review_only:
        ready = '02_INDEXED_VAULT/_pipeline/previews/'+key+'.mp4'
        need(graph['audio_track']==dict(voice_clips=[],music_bed='none'), 'review audio')
    receipt = d.read_json('review/'+key+'.json')
    if receipt and ready in d.known:
        need(d.stat(ready)['Hashes']['md5']==receipt['md5'],'ready output conflict')
        return
    work = d.temp/key
    work.mkdir(exist_ok=True)
    if graph['audio_track']['music_bed']=='none':
        # Silent bed: Jay adds music in Instagram when posting.
        bed = work/'bed.m4a'
        ff('-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','120','-c:a','aac',str(bed))
    else:
        bed_key = '03_GOLDEN_SNAPSHOTS/'+graph['audio_track']['music_bed']+'.m4a'
        need(bed_key in d.known, 'cleared audio missing')
        bed = d.fetch(bed_key,work/'bed.m4a')
    sources = {}
    for scene in graph['scenes']:
        h = scene['sha256']
        if h not in sources:
            src = review_sources[h] if review_only else d.fetch(scene['media_file'],work/(h+'.MOV'))
            need(file_hash(src)==h,'selected media changed')
            sources[h] = src
    output = work/'result.mp4'
    expected = render(graph,sources,bed,output)
    result = audit(output,graph,expected,ai)
    final = {**graph,'qa_verification':{k:True for k in graph['qa_verification']}}
    record = dict(md5=file_hash(output,'md5'),sha256=file_hash(output),graph=final,qa=result,bed=file_hash(bed))
    if getattr(ai,'scripted',False) and (review_only or graph['series']=='The_Hunt'):
        # Private proof from the encoded MP4. Keep unverified semantic checks unset.
        proof = work/'preview.jpg'
        ff('-i',str(output),'-vf','fps=2,scale=144:256,tile=6x5','-frames:v','1','-q:v','3',str(proof))
        d.put('02_INDEXED_VAULT/_pipeline/previews/'+key+'.jpg',proof)
        record['preview_sha256'] = file_hash(proof)
        record['graph']['qa_verification']['focal_points_unobstructed'] = None
    if review_only:
        record['graph']['qa_verification'] = dict(technical_checks=True, editorial_approval=None)
    d.put_json('review/'+key+'.json',record)
    d.put(ready,output)
