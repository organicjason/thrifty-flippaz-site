"""One SAM 2.1 video mask implementation shared by Hunt and Studio."""
import os
from pathlib import Path
import tempfile
import urllib.request

import numpy as np
from PIL import Image

SAM_CKPT_URL = "https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_tiny.pt"

def sam_masks(frames, point, *, checkpoint=None, size=(540, 960), output_size=None, strict=False, soft=False):
    """SAM 2 resizes every input to its own 1024x1024 encoder, so delivery-size frames cost the
    same and keep edge detail. soft=True returns the model's edge probability, not a hard cut-out."""
    import torch
    from sam2.build_sam import build_sam2_video_predictor
    ckpt = Path(checkpoint or Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir())) / "sam2.1_hiera_tiny.pt")
    if not ckpt.is_file():
        if checkpoint is not None:
            raise FileNotFoundError(ckpt)
        urllib.request.urlretrieve(SAM_CKPT_URL, ckpt)
    pred = build_sam2_video_predictor("configs/sam2.1/sam2.1_hiera_t.yaml", str(ckpt), device="cpu")
    width, height = size
    output_size = output_size or frames[0].size
    with tempfile.TemporaryDirectory() as d:
        for i, fr in enumerate(frames):
            fr.resize(size).save(os.path.join(d, f"{i:05d}.jpg"), quality=100 if soft else 92, subsampling=0 if soft else -1)
        with torch.inference_mode():
            state = pred.init_state(video_path=d)
            pred.add_new_points_or_box(state, frame_idx=0, obj_id=1,
                                       points=np.array([[point[0] * width, point[1] * height]], dtype=np.float32),
                                       labels=np.array([1], dtype=np.int32))
            masks = {fidx: (logits[0, 0].sigmoid() if soft else logits[0, 0] > 0).cpu().numpy()
                     for fidx, _, logits in pred.propagate_in_video(state)}
    out = []
    for i in range(len(frames)):
        m = masks.get(i)
        if m is None:
            if strict:
                raise RuntimeError(f"SAM2 did not return frame {i}")
            prior = [k for k in masks if k <= i]
            m = masks[max(prior)] if prior else None
        solid = m > .5 if soft and m is not None else m
        if strict and (not np.any(solid) or np.all(solid)):
            raise RuntimeError(f"SAM2 returned degenerate mask at frame {i}")
        img = Image.fromarray((m * 255 + (.5 if soft else 0)).astype("uint8")) if m is not None else Image.new("L", size, 0)
        out.append(img.resize(output_size, Image.Resampling.BILINEAR))
    return out
