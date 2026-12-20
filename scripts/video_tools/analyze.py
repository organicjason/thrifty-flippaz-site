#!/usr/bin/env python3
"""Read the footage before anyone plans an edit: scenes, talk, dead air, sharpest frames, words, beats, subjects.

  python3 scripts/video_tools/analyze.py --src clean/ --out analysis.json [--no-transcript] [--no-subjects]

Per video (all free, all on the GitHub runner's CPU):
  scenes      PySceneDetect ContentDetector: every cut or big change, as [start, end] seconds
  talk        auto-editor, audio: where someone is speaking (kept ranges)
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
import argparse, base64, hashlib, json, math, os, subprocess, sys, tempfile

VIDEO_EXT = (".mov", ".mp4", ".m4v", ".avi", ".mkv", ".webm")
AUDIO_EXT = (".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg")


def r2(x):
    return round(float(x), 2)


def scenes(path):
    from scenedetect import detect, ContentDetector
    out = detect(path, ContentDetector(threshold=27.0, min_scene_len=12))
    return [[r2(a.seconds), r2(b.seconds)] for a, b in out]


def auto_ranges(path, edit, legacy_retry=True):
    """auto-editor's kept ranges (seconds) for an --edit expression."""
    with tempfile.TemporaryDirectory() as tmp:
        dst = os.path.join(tmp, "t.v1")
        r = subprocess.run(["auto-editor", path, "--edit", edit, "--margin", "0.3s", "--export", "v1", "-o", dst,
                            "--no-open", "--progress", "none"], capture_output=True, text=True, timeout=120)
        if legacy_retry and (r.returncode or not os.path.exists(dst)):
            # older/newer flags: retry with the minimum
            r = subprocess.run(["auto-editor", path, "--edit", edit, "--export", "v1", "-o", dst], capture_output=True, text=True, timeout=120)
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


def ocr_words(path):
    """Existing OCR confidence rule, shared by a still and each video frame."""
    result = subprocess.run(["tesseract", str(path), "-", "--psm", "11", "tsv"],
                            capture_output=True, text=True, check=True, timeout=20)
    words = []
    for line in result.stdout.splitlines()[1:]:
        c = line.split("\t")
        if len(c) == 12 and c[11].strip() and float(c[10]) >= 70:
            w = c[11].strip()
            if sum(ch.isalnum() for ch in w) >= 3:
                words.append(w)
    return words[:20]


def text_frames(path, step=1.0, min_words=2):
    """OCR every `step` s on the proxy (upscaled 2x for small print). Keeps frames with >= min_words
    confident words of 3+ letters/digits."""
    import cv2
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
            words = ocr_words(img)
            if len(words) >= min_words:
                out.append({"at": r2(i / fps), "words": words[:20]})
    cap.release()
    return out


_yolo = None


def subjects(path, step=0.5):
    """Main subject per sample: the biggest confident box, as centre x/y and size in 0..1, then smoothed."""
    global _yolo
    import cv2
    from ultralytics import YOLO
    if _yolo is None:
        _yolo = YOLO(os.environ.get("YOLO_MODEL", "yolo11n.pt"))
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    every = max(1, round(fps * step))
    raw = []
    for i in range(0, n, every):
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ok, f = cap.read()
        if not ok:
            break
        h, w = f.shape[:2]
        res = _yolo.predict(f, imgsz=640, conf=0.35, verbose=False)[0]
        best = None
        for b in res.boxes:
            x0, y0, x1, y1 = (float(v) for v in b.xyxy[0])
            area = (x1 - x0) * (y1 - y0)
            # an item close to the centre beats a bigger box at the edge (hands hold the find mid-frame)
            weight = area * (1.2 - abs((x0 + x1) / 2 / w - 0.5))
            if best is None or weight > best[0]:
                best = (weight, (x0 + x1) / 2 / w, (y0 + y1) / 2 / h, (x1 - x0) / w, (y1 - y0) / h, res.names[int(b.cls[0])])
        raw.append({"at": r2(i / fps), "x": r2(best[1]) if best else None, "y": r2(best[2]) if best else None,
                    "w": r2(best[3]) if best else None, "h": r2(best[4]) if best else None, "label": best[5] if best else None})
    cap.release()
    # smooth x/y (moving average over 5 samples, gaps filled from neighbours) so a crop glides, never jumps
    xs = [r["x"] for r in raw]
    last = 0.5
    for i, x in enumerate(xs):
        xs[i] = last if x is None else x
        last = xs[i]
    sm = []
    for i in range(len(xs)):
        win = xs[max(0, i - 2): i + 3]
        sm.append(r2(sum(win) / len(win)))
    for r, s in zip(raw, sm):
        r["x_smooth"] = s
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


def video_analysis(original, tmp, *, no_transcript=False, no_subjects=False, studio=False):
    """One proxy and one pass through the existing tools. Studio opts out of
    speech/YOLO: its existing owner speech path is separate, and object tracking
    is only needed for an explicitly chosen effect."""
    original = str(original)
    total = duration(original)
    if not math.isfinite(total) or total <= 0:
        raise ValueError("Missing video duration")
    path = proxy(original, tmp)
    e = {"seconds": total if studio else r2(total), "errors": {}}
    def measure(key, fn, *args):
        e[key], err = soft(fn, *args)
        if err: e["errors"][key] = err
    measure("scenes", scenes, path)
    sound = has_audio(original)
    if studio: e["has_audio"] = sound
    if sound:
        measure("talk",auto_ranges,path,"audio:0.04",not studio)
    else:
        e["talk"] = []
    active, err = soft(auto_ranges, path, "(or audio:0.04 motion:0.02)" if sound else "motion:0.02", not studio)
    if err: e["errors"]["dead"] = err
    e["dead"] = complement(active,total) if active is not None else None
    measure("sharp",sharpness,path,e["scenes"],0.5 if studio else 0.25,total if studio else None)
    measure("text",text_frames,path)
    if not no_transcript: measure("transcript",transcript,original)
    if not no_subjects: measure("subjects",subjects,path)
    if not e["errors"]: del e["errors"]
    if studio:
        # Pixel evidence from the same proxy; no source name or private ID is
        # burned into the cached sheet. Director binds it by manifest order.
        sheet = os.path.join(tmp,"source-sheet.jpg")
        step = max(0.5,total/48)
        subprocess.run(["ffmpeg","-v","error","-nostdin","-y","-i",path,
            "-vf",f"fps=1/{step},scale=240:-1,drawtext=text='%{{pts\\:hms}}':x=4:y=4:fontsize=14:fontcolor=yellow:box=1:boxcolor=black,tile=8x6",
            "-frames:v","1","-q:v","5",sheet],check=True,capture_output=True,timeout=90)
        from pathlib import Path
        raw=Path(sheet).read_bytes()
        if not 0 < len(raw) <= 2_000_000:
            raise ValueError("Studio contact sheet exceeds bounds")
        e["sheet"]={"sha256":hashlib.sha256(raw).hexdigest(),"jpeg":base64.b64encode(raw).decode("ascii")}
    return e


def still_analysis(path,tmp):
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
    return {"width":width,"height":height,"sharp_score":round(float(cv2.Laplacian(gray,cv2.CV_64F).var()),4),
            "text":[{"at":0,"words":words}] if words else []}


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
