#!/usr/bin/env python3
"""Read the footage before anyone plans an edit: scenes, talk, dead air, sharpest frames, words, beats, subjects.

  python3 scripts/video_tools/analyze.py --src clean/ --out analysis.json [--no-transcript] [--no-subjects]

Per video (all free, all on the GitHub runner's CPU):
  scenes      PySceneDetect ContentDetector: every cut or big change, as [start, end] seconds
  talk        auto-editor, audio activity (not recognized speech; kept ranges)
  dead        auto-editor, audio OR motion: ranges with neither -> cut candidates
  sharp       OpenCV Laplacian variance every 0.25 s: the sharpest moment of each scene (for covers,
              freeze-frame hooks and reveals), plus the 5 sharpest overall
  transcript  faster-whisper (base.en, int8): segments + every word with start/end (captions)
  text        tesseract OCR every 1 s: frames where a tag, label, maker's mark or measurement is
              readable, with the words (the "mark" and "measure" shots of a plan). Words are what the
              OCR read, nothing else; a planner still checks the sheet before naming a maker.
  subjects    YOLO11n (Ultralytics) every 0.5 s: the main object/person box, smoothed, so a vertical
              crop can follow the item (render.py "reframe")
Per hunt:
  beats       librosa beat tracking on any music file in the folder (mp3/m4a/wav/aac): tempo + beat
              times, so cuts can land on the beat (render.py "bpm"/"beats")
Each tool fails soft: an error is written into the file's entry and the rest still runs.
"""
import argparse, base64, hashlib, json, math, os, re, subprocess, sys, tempfile

VIDEO_EXT = (".mov", ".mp4", ".m4v", ".avi", ".mkv", ".webm")
AUDIO_EXT = (".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg")


def r2(x):
    return round(float(x), 2)


def scenes(path, whole=None):
    """Hard cuts. With `whole` (Studio): compared with the neighboring motion, because a fast pan in one phone take
    is not a cut, and an uncut take is one scene of that length rather than none."""
    from scenedetect import detect, AdaptiveDetector, ContentDetector
    out = detect(path, ContentDetector(threshold=27.0, min_scene_len=12) if whole is None else AdaptiveDetector(min_scene_len=12))
    if whole is not None and not out:
        return [[0., whole]]
    # PySceneDetect 0.6 exposes get_seconds(); newer releases expose seconds.
    def seconds(t):
        return t.get_seconds() if callable(getattr(t, "get_seconds", None)) else t.seconds
    return [[r2(seconds(a)), r2(seconds(b))] for a, b in out]


def auto_ranges(path, edit, legacy_retry=True):
    """auto-editor's kept ranges (seconds) for an --edit expression."""
    with tempfile.TemporaryDirectory() as tmp:
        dst = os.path.join(tmp, "t.v1")
        r = subprocess.run(["auto-editor", path, "--edit", edit, "--margin", "0.3s", "--export", "v1", "-o", dst,
                            "--no-open", "--progress", "none"], capture_output=True, text=True, timeout=120)
        # An entirely inactive interval is a valid negative measurement, not a provider failure.
        # Recognize only auto-editor's documented empty-timeline diagnostic observed in the
        # real Hunt test; all other errors still fail closed.
        if r.returncode and (r.stderr or r.stdout).strip() == "Error! Timeline is empty, nothing to do.":
            return []
        if legacy_retry and (r.returncode or not os.path.exists(dst)):
            # older/newer flags: retry with the minimum
            r = subprocess.run(["auto-editor", path, "--edit", edit, "--export", "v1", "-o", dst], capture_output=True, text=True, timeout=120)
        if r.returncode and (r.stderr or r.stdout).strip() == "Error! Timeline is empty, nothing to do.":
            return []
        if r.returncode or not os.path.exists(dst):
            raise RuntimeError((r.stderr or r.stdout)[-300:])
        j = json.load(open(dst))
    num, den = (int(x) for x in str(j.get("timebase", "30/1")).split("/"))
    fps = num / den
    return [[r2(a / fps), r2(b / fps)] for a, b, speed in j["chunks"] if speed and speed < 1000]


def has_audio(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip()
    return bool(out)


def complement(kept, total):
    out, t = [], 0.0
    for a, b in kept:
        if a - t >= 0.5:
            out.append([r2(t), r2(a)])
        t = max(t, b)
    if total - t >= 0.5:
        out.append([r2(t), r2(total)])
    return out


def sharpness(path, scene_list, step=0.25, studio_seconds=None):
    import cv2
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    every = max(1, round(fps * step))
    scores = []
    light = []
    # Studio consumes a half-second grid. Use nominal times, not a rounded
    # frame stride (15 fps would otherwise drift by 0.033 s each sample).
    positions = ((min(n-1, round(t*fps)), t) for t in
                 (i/2 for i in range(math.ceil(studio_seconds*2)))) if studio_seconds is not None else (
                 (i, i/fps) for i in range(0,n,every))
    for i,t in positions:
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ok, f = cap.read()
        if not ok:
            break
        g = cv2.cvtColor(cv2.resize(f, (360, int(360 * f.shape[0] / f.shape[1]))), cv2.COLOR_BGR2GRAY)
        scores.append((r2(t), float(cv2.Laplacian(g, cv2.CV_64F).var())))
        light.append([round(float(g.mean()), 1), round(float((g >= 250).mean()), 3)])
    cap.release()
    per_scene = []
    for a, b in scene_list or [[0, scores[-1][0] if scores else 0]]:
        inside = [s for s in scores if a <= s[0] < b] or scores
        if inside:
            t, v = max(inside, key=lambda s: s[1])
            per_scene.append({"scene": [a, b], "at": t, "score": round(v, 1)})
    top = sorted(scores, key=lambda s: -s[1])[:5]
    result = {"per_scene": per_scene, "top": [{"at": t, "score": round(v, 1)} for t, v in top]}
    if studio_seconds is not None:
        if len(scores) != math.ceil(studio_seconds*2):
            raise ValueError("Incomplete Studio sharpness grid")
        result["series"] = [round(v, 4) for _,v in scores]
        result["light"] = light  # average brightness 0-255, share of the picture burned out
    return result


_whisper = None


def transcript(path):
    global _whisper
    from faster_whisper import WhisperModel
    if _whisper is None:
        _whisper = WhisperModel(os.environ.get("WHISPER_MODEL", "base.en"), device="cpu", compute_type="int8")
    # decode with ffmpeg ourselves (16 kHz mono float): faster-whisper's own PyAV decoder breaks on new PyAV
    import numpy as np
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    audio = np.frombuffer(pcm, dtype=np.float32)
    if audio.size < 16000 * 0.5:
        return []
    segs, info = _whisper.transcribe(audio, word_timestamps=True, vad_filter=True)
    out = []
    for s in segs:
        out.append({"start": r2(s.start), "end": r2(s.end), "text": s.text.strip(),
                    "words": [{"w": w.word.strip(), "start": r2(w.start), "end": r2(w.end)} for w in (s.words or [])]})
    return out


PRICE = re.compile(r"\$\d{1,4}(?:[.,]\d{2})?$")


def ocr_words(path, lines=None, prices=None):
    """Existing OCR confidence rule, shared by a still and each video frame.
    `lines` collects every readable line, before the word list is shortened, for the private number check.
    `prices` collects where a printed price is legible, never its amount."""
    result = subprocess.run(["tesseract", str(path), "-", "--psm", "11", "tsv"],
                            capture_output=True, text=True, check=True, timeout=20)
    words, grouped, page = [], {}, None
    for line in result.stdout.splitlines()[1:]:
        c = line.split("\t")
        if prices is not None and len(c) == 12:
            if c[0] == "1":
                page = float(c[8]), float(c[9])
            elif page and float(c[10]) >= 70 and PRICE.match(c[11].strip()):
                x, y, w, h = (float(v) for v in c[6:10])
                prices.append(dict(x=round((x+w/2)/page[0], 4), y=round((y+h/2)/page[1], 4), w=round(w/page[0], 4), h=round(h/page[1], 4)))
        if lines is not None and len(c) == 12 and c[11].strip() and float(c[10]) >= 30:
            grouped.setdefault(tuple(c[1:5]), []).append(c[11].strip())
        if len(c) == 12 and c[11].strip() and float(c[10]) >= 70:
            w = c[11].strip()
            if sum(ch.isalnum() for ch in w) >= 3:
                words.append(w)
    if lines is not None:
        lines += [" ".join(g) for g in grouped.values()]
    return words[:20]


def text_frames(path, step=1.0, min_words=2, sensitive=None, prices=None):
    """OCR every `step` s on the proxy (upscaled 2x for small print). Keeps frames with >= min_words
    confident words of 3+ letters/digits."""
    import cv2
    if sensitive is not None:
        from video_tools.sensitive_text import kinds
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 15
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    every = max(1, round(fps * step))
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        img = os.path.join(tmp, "f.png")
        for i in range(0, n, every):
            cap.set(cv2.CAP_PROP_POS_FRAMES, i)
            ok, f = cap.read()
            if not ok:
                break
            g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
            g = cv2.resize(g, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            cv2.imwrite(img, g)
            lines = [] if sensitive is not None else None
            found = [] if prices is not None else None
            words = ocr_words(img, lines, found)
            if found:
                prices += [dict(p, at=r2(i / fps)) for p in found]
            if lines:
                # Neighboring lines too: a number is often printed under its street or label.
                certain, possible = kinds(lines + [" ".join(p) for p in zip(lines, lines[1:])])
                if certain or possible:
                    sensitive["seconds" if certain else "possible"].append(i / fps)
            if len(words) >= min_words:
                out.append({"at": r2(i / fps), "words": words[:20]})
    cap.release()
    return out


_yolo = None


def detection_candidates(frame):
    """One existing YOLO call per frame; preserve multiple visible candidates, never facts."""
    global _yolo
    from ultralytics import YOLO, settings
    if _yolo is None:
        settings.update({"sync": False})
        _yolo = YOLO(os.environ.get("YOLO_MODEL", "yolo11n.pt"))
    h, w = frame.shape[:2]
    res = _yolo.predict(frame, imgsz=640, conf=0.35, verbose=False, device="cpu")[0]
    candidates = []
    for b in res.boxes:
        x0,y0,x1,y1=(float(v) for v in b.xyxy[0])
        x0,x1=max(0.,x0/w),min(1.,x1/w)
        y0,y1=max(0.,y0/h),min(1.,y1/h)
        conf=float(b.conf[0])
        if not (x1>x0 and y1>y0 and math.isfinite(conf)):
            continue
        candidates.append(dict(label=str(res.names[int(b.cls[0])]),confidence=round(conf,4),
                               x=round((x0+x1)/2,4),y=round((y0+y1)/2,4),
                               w=round(x1-x0,4),h=round(y1-y0,4)))
    # Preserve the original centered-largest selection for legacy reframe, and
    # retain up to eight candidates including that selection for context.
    best=max(candidates,key=lambda c:c["w"]*c["h"]*(1.2-abs(c["x"]-.5)),default=None)
    ranked=sorted(candidates,key=lambda c:c["confidence"],reverse=True)[:8]
    if best is not None and best not in ranked:
        ranked[-1]=best
    return best,ranked


def camera_speed(path, seconds):
    """How fast the camera itself moves, every half second, in frame widths per second.
    Existing OpenCV flow between two adjacent proxy frames; RANSAC keeps the background's
    shared motion and drops a moving hand. None means it could not be measured, not still."""
    import cv2
    import numpy as np
    cap=cv2.VideoCapture(path)
    fps=cap.get(cv2.CAP_PROP_FPS) or 15
    n=int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    out=[]
    try:
        for i in range(math.ceil(seconds*2)):
            cap.set(cv2.CAP_PROP_POS_FRAMES,max(0,min(n-2,round(i/2*fps))))
            pair=[]
            for _ in range(2):
                ok,f=cap.read()
                if ok: pair.append(cv2.cvtColor(cv2.resize(f,(360,max(1,round(360*f.shape[0]/f.shape[1])))),cv2.COLOR_BGR2GRAY))
            speed=None
            if len(pair)==2:
                points=cv2.goodFeaturesToTrack(pair[0],150,.01,8)
                if points is not None and len(points)>=16:
                    flow=lambda a,b,p:cv2.calcOpticalFlowPyrLK(a,b,p,None,winSize=(31,31),maxLevel=3)
                    moved,st,_=flow(pair[0],pair[1],points)
                    back,sb,_=flow(pair[1],pair[0],moved) if moved is not None else (None,None,None)
                    # A point that does not come back to where it started was lost in the blur.
                    keep=((st.ravel()==1)&(sb.ravel()==1)&(np.linalg.norm((back-points).reshape(-1,2),axis=1)<1.5)
                          if back is not None else np.zeros(len(points),bool))
                    if keep.sum()>=16:
                        a,b=points[keep].reshape(-1,2),moved[keep].reshape(-1,2)
                        h,w=pair[0].shape
                        middle=np.median(b-a,axis=0)
                        # Near and far things move by different amounts while walking; allow for it as speed rises.
                        mat,inliers=cv2.estimateAffinePartial2D(a,b,method=cv2.RANSAC,ransacReprojThreshold=max(1.5,.15*float(np.linalg.norm(middle))))
                        if mat is not None and inliers.mean()>=.5:
                            center=np.array([w/2,h/2,1.])
                            speed=round(float(np.linalg.norm(mat@center-center[:2]))/w*fps,4)
                        elif keep.mean()>=.6:
                            # No single motion fits, but most points survived: the typical one.
                            speed=round(float(np.linalg.norm(middle))/w*fps,4)
            out.append(speed)
    finally:
        cap.release()
    return out


def planar_patch(first, second, first_ms, last_ms):
    """Existing OpenCV flow/RANSAC; candidate patch, never ground or material ID."""
    import cv2
    import numpy as np
    if first.shape != second.shape or first.ndim != 2:return None
    h,w=first.shape
    quad=np.float32([[.23*w,.58*h],[.77*w,.58*h],[.77*w,.88*h],[.23*w,.88*h]])
    mask=np.zeros_like(first)
    cv2.fillConvexPoly(mask,quad.astype('int32'),255)
    points=cv2.goodFeaturesToTrack(first,120,.015,7,mask=mask)
    if points is None or len(points)<16:return None
    nxt,st,_=cv2.calcOpticalFlowPyrLK(first,second,points,None,winSize=(31,31),maxLevel=3)
    if nxt is None or st is None:return None
    back,sb,_=cv2.calcOpticalFlowPyrLK(second,first,nxt,None,winSize=(31,31),maxLevel=3)
    if back is None or sb is None:return None
    keep=(st.ravel()==1)&(sb.ravel()==1)&(np.linalg.norm((back-points).reshape(-1,2),axis=1)<1.5)
    if keep.sum()<16:return None
    a,b=points[keep],nxt[keep]
    mat,inliers=cv2.findHomography(a,b,cv2.RANSAC,2.)
    if mat is None or inliers is None or not np.isfinite(mat).all() or inliers.sum()<12 or inliers.mean()<.75:return None
    inl=inliers.ravel().astype(bool)
    # Exclude a tiny cluster of salient pixels masquerading as whole patch support.
    if np.ptp(a[inl,0,0])<.22*w or np.ptp(a[inl,0,1])<.12*h:return None
    reproj=cv2.perspectiveTransform(a[inl],mat)
    rms=float(np.sqrt(np.mean(np.sum((reproj-b[inl])**2,axis=2))))
    target=cv2.perspectiveTransform(quad[None],mat)[0]
    if not np.isfinite(target).all() or not cv2.isContourConvex(target) or rms>2:return None
    area=cv2.contourArea(target)/cv2.contourArea(quad)
    if not .65<=area<=1.5 or (target<0).any() or (target>np.array([w-1,h-1])).any():return None
    def normalized(q):return (q/np.array([w,h])).round(6).tolist()
    return dict(first_ms=first_ms,last_ms=last_ms,first_quad=normalized(quad),
                last_quad=normalized(target),inliers=int(inliers.sum()),rms_px=round(rms,4),
                coordinate_space='normalized_decoded_proxy',frame_width=w,frame_height=h)


def subjects(path, step=0.5, studio_seconds=None, plane_sink=None):
    """Detected object/person candidates per sample; original dominant-box contract retained."""
    import cv2
    cap=cv2.VideoCapture(path)
    fps=cap.get(cv2.CAP_PROP_FPS) or 30
    n=int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    every=max(1,round(fps*step))
    raw=[]
    previous_gray=None
    plane_stride=max(8,math.ceil(math.ceil(studio_seconds/step)/48)) if plane_sink is not None else 8
    positions=((min(n-1,round(t*fps)),t) for t in (i*step for i in range(math.ceil(studio_seconds/step)))) if studio_seconds is not None else ((i,i/fps) for i in range(0,n,every))
    try:
        for i,t in positions:
            cap.set(cv2.CAP_PROP_POS_FRAMES,i)
            ok,f=cap.read()
            if not ok: break
            best,candidates=detection_candidates(f)
            if plane_sink is not None and plane_sink['status']!='unavailable':
                # Use the same decoded frames as the detector, bounded to 48 pairs.
                gray=cv2.cvtColor(f,cv2.COLOR_BGR2GRAY)
                if previous_gray is not None and len(raw)%plane_stride==1 and len(plane_sink['patches'])<48:
                    try:
                        p=planar_patch(previous_gray,gray,round((t-step)*1000),round(t*1000))
                        if p:plane_sink['patches'].append(p)
                    except (cv2.error,ValueError,ArithmeticError):
                        plane_sink.update(status='unavailable',patches=[])
                previous_gray=gray
            raw.append(dict(at=r2(t),**{k:r2(best[k]) if best else None for k in ("x","y","w","h")},
                            label=best["label"] if best else None,detections=candidates,frame_width=int(f.shape[1]),frame_height=int(f.shape[0])))
    finally:
        cap.release()
    if studio_seconds is not None and len(raw)!=math.ceil(studio_seconds/step):
        raise ValueError("Incomplete Studio subject sample grid")
    xs=[]
    last=.5
    for r in raw:
        last=r["x"] if r["x"] is not None else last
        xs.append(last)
    for i,r in enumerate(raw):
        win=xs[max(0,i-2):i+3]
        r["x_smooth"]=r2(sum(win)/len(win))
    return raw


def beats(path):
    import librosa
    y, sr = librosa.load(path, sr=22050, mono=True)
    tempo, frames = librosa.beat.beat_track(y=y, sr=sr)
    tempo = float(tempo[0] if hasattr(tempo, "__len__") else tempo)
    return {"file": os.path.basename(path), "bpm": round(tempo, 1),
            "beats": [r2(t) for t in librosa.frames_to_time(frames, sr=sr)]}


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


def proxy(path, tmp):
    """540-wide, 15 fps copy with the audio: every visual tool reads this, ~10x faster than 1080p.
    Times are unchanged, so every second in the analysis points at the same moment in the original."""
    dst = os.path.join(tmp, os.path.splitext(os.path.basename(path))[0] + ".mp4")
    audio = ["-c:a", "aac", "-b:a", "96k"] if has_audio(path) else ["-an"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-vf", "scale=540:-2,fps=15", "-c:v", "libx264",
                    "-preset", "ultrafast", "-crf", "26"] + audio + [dst], check=True, timeout=180)
    return dst


def soft(fn, *a):
    try:
        return fn(*a), None
    except Exception as e:  # one tool failing never stops the others
        return None, f"{type(e).__name__}: {str(e)[:300]}"


def technical_metadata(path):
    """Existing FFprobe: retain original stream geometry/clock/codec without private tags."""
    raw=subprocess.check_output(['ffprobe','-v','error','-show_entries',
        'format=duration,size,bit_rate:stream=index,codec_type,codec_name,width,height,sample_aspect_ratio,pix_fmt,avg_frame_rate,r_frame_rate,time_base,start_time,duration,bit_rate,color_range,color_space,color_transfer,color_primaries,sample_rate,channels:stream_side_data=rotation',
        '-of','json',str(path)],timeout=45)
    result=json.loads(raw)
    return dict(format=result.get('format',{}),streams=result.get('streams',[]))


def video_analysis(original, tmp, *, no_transcript=False, no_subjects=False, studio=False, perception_hook=None):
    """One proxy and one pass through the existing tools. Studio uses candidate
    detection while keeping speech in its separate verified owner speech path.
    Dense shot-specific tracking/masks remain with the existing VFX bridge."""
    original = str(original)
    total = duration(original)
    if not math.isfinite(total) or total <= 0:
        raise ValueError("Missing video duration")
    path = proxy(original, tmp)
    e = {"seconds": total if studio else r2(total), "errors": {}}
    def measure(key, fn, *args):
        e[key], err = soft(fn, *args)
        if err: e["errors"][key] = err
    measure("scenes", scenes, path, total if studio else None)
    sound = has_audio(original)
    if studio:
        e["has_audio"] = sound
        measure("stream_metadata",technical_metadata,original)
    if sound:
        measure("talk",auto_ranges,path,"audio:0.04",not studio)
    else:
        e["talk"] = []
    active, err = soft(auto_ranges, path, "(or audio:0.04 motion:0.02)" if sound else "motion:0.02", not studio)
    if err: e["errors"]["dead"] = err
    e["dead"] = complement(active,total) if active is not None else None
    measure("sharp",sharpness,path,e["scenes"],0.5 if studio else 0.25,total if studio else None)
    numbers = {"seconds":[],"possible":[]} if studio else None
    prices = [] if studio else None
    measure("text",text_frames,path,1.0,1 if studio else 2,numbers,prices)
    if studio:
        e["price_text"] = prices
        from video_tools.sensitive_text import covered
        cut = covered(numbers["seconds"],total)
        e["sensitive_text"] = dict(status="measured",seconds=cut,
            possible=[c for c in covered(numbers["possible"],total) if c not in cut])
        measure("camera_speed",camera_speed,path,total)
    if not no_transcript: measure("transcript",transcript,original)
    if not no_subjects:
        if studio:
            planes=dict(status='measured_candidates',patches=[])
            measure("subjects",subjects,path,0.5,total,planes)
            e['planar_observations']=planes
        else:measure("subjects",subjects,path,0.5,None)
    if not e["errors"]: del e["errors"]
    if studio:
        # Pixel evidence from the same proxy; no source name or private ID is
        # burned into the cached sheet. Director binds it by manifest order.
        sheet = os.path.join(tmp,"source-sheet.jpg")
        step = max(0.5,total/48)
        # A reader shrinks the whole sheet to fit. Give a short clip fewer, larger frames instead of an empty grid.
        shown = math.ceil(total/step)
        wide, grid, print_size = (384,f"4x{math.ceil(shown/4)}",22) if shown<=24 else (240,"8x6",14)
        subprocess.run(["ffmpeg","-v","error","-nostdin","-y","-i",path,
            "-vf",f"fps=1/{step},scale={wide}:-1,drawtext=text='%{{pts\\:hms}}':x=4:y=4:fontsize={print_size}:fontcolor=yellow:box=1:boxcolor=black,tile={grid}",
            "-frames:v","1","-q:v","5",sheet],check=True,capture_output=True,timeout=90)
        from pathlib import Path
        raw=Path(sheet).read_bytes()
        if not 0 < len(raw) <= 2_000_000:
            raise ValueError("Studio contact sheet exceeds bounds")
        e["sheet"]={"sha256":hashlib.sha256(raw).hexdigest(),"jpeg":base64.b64encode(raw).decode("ascii")}
        if perception_hook is not None and not e.get('errors'):
            e['scenes']=[[max(0,a),min(total,b)] for a,b in e['scenes'] if max(0,a)<min(total,b)]
            e['perception']=perception_hook(path,e)
    return e


def still_analysis(path,tmp,*,detect_subjects=False):
    """Actual working still, using the same OpenCV sharpness and Tesseract OCR."""
    import cv2
    from PIL import Image
    from pathlib import Path
    with Image.open(path) as im:
        width,height=im.size
        im.verify()
    frame=cv2.imread(str(path),cv2.IMREAD_GRAYSCALE)
    if frame is None or width<=0 or height<=0:
        raise ValueError("Unusable still")
    gray=cv2.resize(frame,(360,max(1,round(360*frame.shape[0]/frame.shape[1]))))
    # OCR retains only high-confidence words; never a verified item fact.
    # Downsize very large phone images for a bounded local OCR pass.
    h,w=frame.shape
    if max(h,w)>1800:
        scale=1800/max(h,w)
        frame=cv2.resize(frame,(max(1,round(w*scale)),max(1,round(h*scale))))
    ocr_path=Path(tmp)/"still-ocr.png"
    if not cv2.imwrite(str(ocr_path),frame):
        raise ValueError("Still OCR input unavailable")
    words=ocr_words(ocr_path)
    result={"width":width,"height":height,"sharp_score":round(float(cv2.Laplacian(gray,cv2.CV_64F).var()),4),
            "text":[{"at":0,"words":words}] if words else []}
    if detect_subjects:
        color=cv2.imread(str(path),cv2.IMREAD_COLOR)
        if color is None: raise ValueError("Still detection input unavailable")
        _,candidates=detection_candidates(color)
        result["subjects"]=[{"at":0,"detections":candidates}]
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-transcript", action="store_true")
    ap.add_argument("--no-subjects", action="store_true")
    a = ap.parse_args()
    result = {"files": {}, "music": None}
    tmp = tempfile.mkdtemp()
    for root, _, names in os.walk(a.src):
        for n in sorted(names):
            path = os.path.join(root, n)
            low = n.lower()
            if low.endswith(AUDIO_EXT) and result["music"] is None:
                result["music"], err = soft(beats, path)
                if err:
                    result["music_error"] = err
                continue
            if not low.endswith(VIDEO_EXT):
                continue
            e = video_analysis(path,tmp,no_transcript=a.no_transcript,no_subjects=a.no_subjects)
            result["files"][n] = e
            print(f"{n}: {len(e.get('scenes') or [])} scenes, {len(e.get('transcript') or [])} spoken lines"
                  + (f", errors: {', '.join(e['errors'])}" if e.get("errors") else ""))
    json.dump(result, open(a.out, "w"), indent=1)
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
