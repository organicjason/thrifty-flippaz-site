"""Follow QR codes for the package insert (/insert/), in the site's green.

  python3 scripts/make_follow_qr.py   ->  public/assets/tf/qr-instagram.svg, qr-facebook.svg

Re-run only if a profile link changes. Needs: pip install segno
"""
import os
import segno

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINKS = {
    "instagram": "https://www.instagram.com/thriftyflippaz/",
    "facebook": "https://www.facebook.com/1445882415278612",
}
for name, url in LINKS.items():
    out = os.path.join(ROOT, "public", "assets", "tf", f"qr-{name}.svg")
    segno.make(url, error="m").save(out, kind="svg", scale=10, border=2, dark="#0B3D24", light="#FFF6E0")
    print(out)
