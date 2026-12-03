"""B-roll library: Drive clips -> small phone-size MP4s on branch hunt-data, broll/.

Why: the Drive connector in chat only downloads files under 10 MB, and the chat workspace
can't reach drive.google.com. GitHub can, so this stage pulls the shared B-roll folder,
shrinks every video (short side 1080 px, H.264, no audio; reels are silent) and saves it
with a contact sheet, so any chat session can cut intros from git without Drive.

Usage: python3 broll.py --src raw --out data/broll
"""
import argparse, json, os, subprocess

VIDEO = (".mov", ".mp4", ".m4v")


def seconds(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip()
    return round(float(out or 0), 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    idx_path = os.path.join(a.out, "index.json")
    index = json.load(open(idx_path)) if os.path.exists(idx_path) else {}
    seen = set()
    for root, _, files in os.walk(a.src):
        for f in sorted(files):
            if not f.lower().endswith(VIDEO):
                continue
            stem = os.path.splitext(f)[0]
            if stem in seen:  # Drive folder holds duplicate uploads of the same clip
                continue
            seen.add(stem)
            src = os.path.join(root, f)
            dst = os.path.join(a.out, stem + ".mp4")
            if not os.path.exists(dst):
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-an",
                                "-vf", "scale='if(gt(iw,ih),-2,1080)':'if(gt(iw,ih),1080,-2)',fps=30",
                                "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
                                "-movflags", "+faststart", dst], check=True)
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", dst, "-vf",
                                "fps=2,scale=240:-2,drawtext=text='%{pts\\:hms}':x=4:y=4:fontsize=16:fontcolor=yellow:box=1:boxcolor=black,tile=8x6",
                                "-frames:v", "1", os.path.join(a.out, stem + "-sheet.jpg")], check=True)
            index[stem] = {"file": stem + ".mp4", "seconds": seconds(dst), "mb": round(os.path.getsize(dst) / 1e6, 1)}
            print(stem, index[stem])
    json.dump(index, open(idx_path, "w"), indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
