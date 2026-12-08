#!/usr/bin/env python3
"""Masks for the heavy hunt-video effects, made BEFORE render.py runs (they need torch; render doesn't).

  python3 scripts/video_tools/masks.py --plan plan.json --src clean/ --out masks/ [--analysis analysis.json]

A plan segment asks for one of (clip/tagline segments with video):
  "cutout": "item"      rembg (isnet-general-use, the model behind the Find-of-the-week cutouts), per frame
  "cutout": "person"    RobustVideoMatting (mobilenetv3): Jay on camera, hair-accurate, temporally stable
  "spotlight": true | {"point": [x, y]}
                        SAM 2.1 tiny: click the item once (x, y as 0..1 of the vertical frame at the
                        segment's first frame; default = the YOLO subject centre from the analysis) and it is
                        tracked through the clip
Masks are made on exactly the frames render.py will show (same reframe/crop), saved as
masks/<video>/<segment index>/00000.png ... (white = the item/person). render.py composites them:
spotlight = background dimmed + gold glow round the item; cutout = background blurred, item lifted.
CPU only; seconds per frame, so keep these segments short (1-3 s).
"""
import argparse, json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "hunt_reels"))
import numpy as np
from PIL import Image

import tf_style as S
import fx
import render as R

SAM_CKPT_URL = "https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_tiny.pt"


def seg_frames(seg, src_dir, analysis):
    """The exact frames render.py shows for this segment (reframed when it would be)."""
    path = R.find(src_dir, seg["src"])
    dur = float(seg.get("dur", 1.5))
    start = seg.get("start", 0)
    info = (analysis or {}).get("files", {}).get(os.path.basename(path)) or {}
    subj = info.get("subjects")
    if seg.get("reframe", True) and subj and any(s.get("x") is not None for s in subj):
        frames = fx.reframed_frames(path, start, dur, subj, S.FPS, float(seg.get("push", 1.15)))
    else:
        frames = R.video_frames(path, start, dur)
    return [f.copy() for f in frames], info


def rembg_masks(frames):
    from rembg import remove, new_session
    session = new_session("isnet-general-use")
    out = []
    for fr in frames:
        small = fr.resize((540, 960))
        m = remove(small, session=session, only_mask=True, post_process_mask=True)
        out.append(m.resize((S.W, S.H), Image.BILINEAR))
    return out


def rvm_masks(frames):
    import torch
    model = torch.hub.load("PeterL1n/RobustVideoMatting", "mobilenetv3", trust_repo=True).eval()
    rec, out = [None] * 4, []
    with torch.no_grad():
        for fr in frames:
            t = torch.from_numpy(np.asarray(fr, dtype=np.float32) / 255).permute(2, 0, 1)[None]
            fgr, pha, *rec = model(t, *rec, downsample_ratio=0.25)
            out.append(Image.fromarray((pha[0, 0].numpy() * 255).astype("uint8")))
    return out


def sam_masks(frames, point):
    import torch, urllib.request
    from sam2.build_sam import build_sam2_video_predictor
    ckpt = os.path.join(os.environ.get("RUNNER_TEMP", tempfile.gettempdir()), "sam2.1_hiera_tiny.pt")
    if not os.path.exists(ckpt):
        urllib.request.urlretrieve(SAM_CKPT_URL, ckpt)
    pred = build_sam2_video_predictor("configs/sam2.1/sam2.1_hiera_t.yaml", ckpt, device="cpu")
    with tempfile.TemporaryDirectory() as d:
        for i, fr in enumerate(frames):
            fr.resize((540, 960)).save(os.path.join(d, f"{i:05d}.jpg"), quality=92)
        with torch.inference_mode():
            state = pred.init_state(video_path=d)
            pred.add_new_points_or_box(state, frame_idx=0, obj_id=1,
                                       points=np.array([[point[0] * 540, point[1] * 960]], dtype=np.float32),
                                       labels=np.array([1], dtype=np.int32))
            masks = {}
            for fidx, _, logits in pred.propagate_in_video(state):
                masks[fidx] = (logits[0, 0] > 0).cpu().numpy()
    out = []
    for i in range(len(frames)):
        m = masks.get(i, masks.get(max(k for k in masks if k <= i)) if masks else None)
        img = Image.fromarray((m * 255).astype("uint8")) if m is not None else Image.new("L", (540, 960), 0)
        out.append(img.resize((S.W, S.H), Image.BILINEAR))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--analysis")
    a = ap.parse_args()
    plan = json.load(open(a.plan))
    analysis = json.load(open(a.analysis)) if a.analysis and os.path.exists(a.analysis) else None
    made = 0
    for v in plan["videos"]:
        for i, seg in enumerate(v["segments"]):
            want_cut, want_spot = seg.get("cutout"), seg.get("spotlight")
            if not (want_cut or want_spot) or seg["type"] not in ("clip", "tagline"):
                continue
            frames, info = seg_frames(seg, a.src, analysis)
            if want_spot:
                pt = want_spot.get("point") if isinstance(want_spot, dict) else None
                if not pt:
                    t0 = seg.get("start", 0)
                    near = min(info.get("subjects") or [{"at": t0, "x": 0.5, "y": 0.5}], key=lambda s: abs(s["at"] - t0))
                    pt = [near.get("x") or 0.5, near.get("y") or 0.5]
                masks = sam_masks(frames, pt)
            elif want_cut == "person":
                masks = rvm_masks(frames)
            else:
                masks = rembg_masks(frames)
            d = os.path.join(a.out, v["name"], str(i))
            os.makedirs(d, exist_ok=True)
            for k, m in enumerate(masks):
                m.save(os.path.join(d, f"{k:05d}.png"))
            made += 1
            print(f"{v['name']} segment {i}: {len(masks)} masks ({'spotlight' if want_spot else 'cutout ' + str(want_cut)})")
    print(f"{made} segment(s) masked")


if __name__ == "__main__":
    main()
