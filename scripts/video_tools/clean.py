#!/usr/bin/env python3
"""Clean raw hunt footage before anything else touches it: stabilize, denoise, color grade.

  python3 scripts/video_tools/clean.py --src raw/ --out clean/ [--no-stabilize] [--no-denoise] [--no-grade]

Videos (ffmpeg only, all filters ship with Ubuntu's ffmpeg):
  stabilize  vidstabdetect -> vidstabtransform (2 passes; smoothing 20 frames, small zoom so the
             moving edges never show), plus a light unsharp to win back what the shift softens
  denoise    hqdn3d at a light setting (store lighting grain), no smearing of text on tags
  grade      lut3d with tf-warm.cube (make_lut.py): one warm film look for every store
Photos get the grade only. Audio is copied untouched. Output keeps the file names, so a plan's
"src" names work against clean/ exactly as against raw/.
"""
import argparse, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LUT = os.path.join(HERE, "tf-warm.cube")
VIDEO_EXT = (".mov", ".mp4", ".m4v", ".avi", ".mkv", ".webm")
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"ffmpeg failed: {' '.join(cmd[:6])}...\n{r.stderr[-800:]}")


def esc(path):
    # ffmpeg filter arguments: escape the characters the filter parser treats specially
    return path.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'").replace(",", "\\,")


def clean_video(src, dst, stabilize=True, denoise=True, grade=True):
    chain = []
    with tempfile.TemporaryDirectory() as tmp:
        if stabilize:
            trf = os.path.join(tmp, "motion.trf")
            run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vf",
                 f"vidstabdetect=shakiness=6:accuracy=12:result={esc(trf)}", "-f", "null", "-"])
            chain += [f"vidstabtransform=input={esc(trf)}:smoothing=20:zoom=3:optzoom=0:interpol=bicubic",
                      "unsharp=5:5:0.5:3:3:0"]
        if denoise:
            chain.append("hqdn3d=2.5:2:4:3")
        if grade:
            chain.append(f"lut3d=file={esc(LUT)}")
        if not chain:
            shutil.copy2(src, dst)
            return
        run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vf", ",".join(chain) + ",format=yuv420p",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "copy", "-movflags", "+faststart", dst])


def clean_photo(src, dst, grade=True):
    if not grade:
        shutil.copy2(src, dst)
        return
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vf", f"lut3d=file={esc(LUT)}", "-q:v", "2", dst])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-stabilize", action="store_true")
    ap.add_argument("--no-denoise", action="store_true")
    ap.add_argument("--no-grade", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for root, _, names in os.walk(a.src):
        for n in sorted(names):
            src, dst = os.path.join(root, n), os.path.join(a.out, n)
            low = n.lower()
            if low.endswith(VIDEO_EXT):
                # .mov in, .mov out: x264 in a QuickTime container plays everywhere ffmpeg reads
                clean_video(src, dst, not a.no_stabilize, not a.no_denoise, not a.no_grade)
                print("cleaned", n)
            elif low.endswith(IMAGE_EXT):
                clean_photo(src, dst, not a.no_grade)
                print("graded", n)
            else:
                shutil.copy2(src, dst)  # HEIC and anything else: untouched (render.py reads HEIC itself)


if __name__ == "__main__":
    main()
