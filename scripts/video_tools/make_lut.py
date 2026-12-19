#!/usr/bin/env python3
"""Write tf-warm.cube: the Thrifty Flippaz warm film grade as a 33-point 3D LUT.

  python3 scripts/video_tools/make_lut.py   (run once; the .cube is committed)

What it does to every pixel: a gentle S-curve for contrast, blacks lifted a little toward the site's
brown (#8A5A12) so shadows never go dead black, highlights warmed toward cream (#FFF6E0), blues and
cyans pulled back slightly (phone footage under store lights goes blue), and overall saturation
eased 8% for the film look. Mild on purpose: phone footage of mixed stores should come out as one
look, not a filter.
"""
import os

N = 33
BROWN = (0x8A / 255, 0x5A / 255, 0x12 / 255)
CREAM = (1.0, 0xF6 / 255, 0xE0 / 255)


def s_curve(x):
    return x + 0.10 * (x - 0.5) * (1 - abs(2 * x - 1)) * 2 * (0.5 - abs(x - 0.5)) * 2 + 0.06 * (3 * x * x - 2 * x * x * x - x)


def grade(r, g, b):
    r, g, b = s_curve(r), s_curve(g), s_curve(b)
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    # saturation -8%
    r, g, b = (lum + (c - lum) * 0.92 for c in (r, g, b))
    # cool tones back a little: reduce blue where blue leads
    excess = max(0.0, b - max(r, g))
    b -= 0.35 * excess
    # shadows lift toward brown, highlights toward cream
    sh = max(0.0, 1 - lum / 0.35) ** 2 * 0.10
    hi = max(0.0, (lum - 0.65) / 0.35) ** 2 * 0.10
    r, g, b = (c * (1 - sh - hi) + br * sh + cr * hi for c, br, cr in zip((r, g, b), BROWN, CREAM))
    return tuple(min(1.0, max(0.0, c)) for c in (r, g, b))


def main():
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tf-warm.cube")
    with open(out, "w") as f:
        f.write('TITLE "Thrifty Flippaz warm film"\nLUT_3D_SIZE %d\n' % N)
        for bi in range(N):          # .cube order: red changes fastest
            for gi in range(N):
                for ri in range(N):
                    f.write("%.6f %.6f %.6f\n" % grade(ri / (N - 1), gi / (N - 1), bi / (N - 1)))
    print("wrote", out)


if __name__ == "__main__":
    main()
