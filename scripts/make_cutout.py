#!/usr/bin/env python3
"""Find-of-the-week cutout: product photo -> background removed -> soft shadow baked -> webp.

Usage:
  python3 scripts/make_cutout.py public/assets/<photo>.jpg <slug> [--model isnet-general-use]

Writes public/assets/tf/cutouts/<slug>.webp (RGBA, max 880 px tall, the size the
home page's Find of the week stage uses). Needs: pip install "rembg[cpu]" pillow.
The model downloads from GitHub on first run.
"""
import argparse
import os

from PIL import Image, ImageFilter
from rembg import new_session, remove

MAX_H = 880
MAX_W = 900
PAD = 24


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("photo")
    ap.add_argument("slug")
    ap.add_argument("--model", default="isnet-general-use")
    ap.add_argument("--out-dir", default="public/assets/tf/cutouts")
    a = ap.parse_args()

    src = Image.open(a.photo).convert("RGB")
    cut = remove(src, session=new_session(a.model), post_process_mask=True)
    cut = cut.crop(cut.split()[-1].getbbox())
    scale = min(MAX_H / cut.height, MAX_W / cut.width, 1.0)
    cut = cut.resize((round(cut.width * scale), round(cut.height * scale)), Image.LANCZOS)

    # Soft contact shadow: blurred alpha, offset down-right, ~35% opacity.
    w, h = cut.width + PAD * 2, cut.height + PAD * 2
    alpha = cut.split()[-1]
    shadow_a = Image.new("L", (w, h), 0)
    shadow_a.paste(alpha, (PAD + 6, PAD + 10))
    shadow_a = shadow_a.filter(ImageFilter.GaussianBlur(10)).point(lambda v: int(v * 0.35))
    out = Image.new("RGBA", (w, h), (20, 14, 6, 0))
    out.putalpha(shadow_a)
    out.alpha_composite(cut, (PAD, PAD))
    out = out.crop(out.split()[-1].getbbox())

    os.makedirs(a.out_dir, exist_ok=True)
    dest = os.path.join(a.out_dir, f"{a.slug}.webp")
    out.save(dest, "WEBP", quality=88, method=6)
    print(dest, out.size)


if __name__ == "__main__":
    main()
