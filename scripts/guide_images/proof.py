"""Check every new photo in the built site at phone and desktop widths."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
from playwright.sync_api import sync_playwright
from PIL import Image, ImageDraw


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def check(dist, stamp, out, binary=None):
    inputs = sorted((dist / "assets/guide-photos").glob("*/r" + stamp + "-*.webp"))
    if not inputs:
        raise ValueError("no images found")
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(dist)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:" + str(server.server_port)
    out.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=binary)
            for w in [390, 1280]:
                page = browser.new_page(viewport=dict(width=w, height=1000))
                page.route(
                    "**/*",
                    lambda r: (
                        r.continue_()
                        if r.request.url.startswith(url + "/")
                        else r.abort()
                    ),
                )
                previous = None
                for i, file in enumerate(inputs):
                    slug = file.parent.name
                    if slug != previous:
                        page.goto(url + "/guides/" + slug + "/", wait_until="load")
                        page.evaluate("document.fonts.ready")
                        previous = slug
                    fig = page.locator(".guide-body figure.tf-idfig").filter(
                        has=page.locator(
                            'img[src="/' + file.relative_to(dist).as_posix() + '"]'
                        )
                    )
                    if fig.count() != 1:
                        raise ValueError("missing or repeated " + str(file))
                    img = fig.locator("img")
                    fig.evaluate(
                        'e=>e.scrollIntoView({block:"center",behavior:"instant"})'
                    )
                    img.evaluate("e=>e.decode()")
                    assert img.evaluate(
                        '(i)=>i.alt.trim().length>0 && i.naturalWidth==+i.getAttribute("width") && i.naturalHeight==+i.getAttribute("height")'
                    ), file
                    assert fig.locator("figcaption .tf-idfig__credit a").count(), file
                    assert fig.evaluate(
                        "e=>e.scrollWidth<=e.clientWidth+1 && e.getBoundingClientRect().right<=window.innerWidth+1 && e.getBoundingClientRect().left>=-1"
                    ), file
                    if i % 20 == 0:
                        sheet = Image.new("RGB", (4 * 318, 5 * 440), "#fff6e0")
                    import io

                    shot = Image.open(io.BytesIO(fig.screenshot(animations="disabled")))
                    shot.thumbnail((304, 408))
                    x = (i % 4) * 318
                    y = ((i % 20) // 4) * 440
                    sheet.paste(shot, (x + (318 - shot.width) // 2, y + 22))
                    ImageDraw.Draw(sheet).text(
                        (x + 9, y + 3), f"{i+1}. {slug[:42]}", fill="#0b3d24"
                    )
                    if i % 20 == 19 or i == len(inputs) - 1:
                        sheet.crop((0, 0, 1272, y + 440)).save(
                            out / f"{stamp}-{w}-{i//20+1}.jpg", quality=89
                        )
                        print(w, i + 1, slug, flush=True)
                page.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stamp")
    p.add_argument("--browser")
    p.add_argument("--out", type=Path, default=Path("data/guide-quality/screenshots"))
    args = p.parse_args()
    check(Path("dist"), args.stamp, args.out, args.browser)
