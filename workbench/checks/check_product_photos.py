"""Check a built PR storefront. Requires Playwright and Chrome.

Usage: python check_product_photos.py path/to/dist [--chrome /path/to/chrome]
"""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def verify(page, origin, dist):
    page.goto(origin)
    page.get_by_role("navigation", name="Main", exact=True).get_by_role(
        "link", name="Shop", exact=True
    ).tap()
    cards = page.locator("#shop-grid .product-card")
    page.locator("#show-more").tap()
    later = cards.nth(24)
    item_path = urlsplit(later.get_attribute("href")).path.rstrip("/")
    thumb = later.locator(".thumb img")
    thumb.scroll_into_view_if_needed()
    thumb.evaluate("img => img.decode()")
    image_path = thumb.get_attribute("src")
    later.tap()
    page.wait_for_url(lambda url: urlsplit(url).path.rstrip("/") == item_path)
    assert urlsplit(page.url).path.rstrip("/") == item_path
    assert image_path in page.locator("main img").evaluate_all(
        "imgs => imgs.map(img => img.getAttribute('src'))"
    ), item_path
    page.get_by_role("link", name="Back to Shop", exact=False).tap()
    page.locator("#shop-grid").wait_for()

    routes = sorted("/shop/" + p.parent.name + "/" for p in (dist / "shop").glob("*/index.html"))
    result = page.evaluate("""async routes => {
      const photos = new Set();
      const missing = [];
      const broken = [];
      const cards = [...document.querySelectorAll('#shop-grid .product-card')];
      function collect(root, selector, label) {
        const images = [...root.querySelectorAll(selector)];
        if (images.length === 0) missing.push(label);
        for (const image of images) {
          const src = image.getAttribute('src');
          if (!src || !src.startsWith('/') || src.startsWith('//')) broken.push(label);
          else photos.add(src);
        }
      }
      for (const card of cards) collect(card, '.thumb img', card.pathname);
      for (const path of routes) {
        const response = await fetch(path);
        if (!response.ok) throw Error(path + ' ' + response.status);
        const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
        collect(doc, 'main img', path);
      }
      for (const path of photos) {
        const img = new Image();
        img.src = path;
        try {
          await img.decode();
          if (!img.naturalWidth || !img.naturalHeight) broken.push(path);
        } catch { broken.push(path); }
      }
      return {shopCards: cards.length, detailPages: routes.length,
              distinctPhotos: photos.size, photoLess: missing, broken};
    }""", routes)
    assert result["shopCards"] and result["detailPages"] and result["distinctPhotos"], result
    assert not result["broken"], result
    print("Touch journey:", item_path)
    print(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    parser.add_argument("--chrome")
    args = parser.parse_args()
    dist = args.dist.resolve()
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=dist)) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as pw:
                options = {"executable_path": args.chrome} if args.chrome else {"channel": "chrome"}
                browser = pw.chromium.launch(**options)
                page = browser.new_page(viewport={"width": 390, "height": 844},
                                        is_mobile=True, has_touch=True)
                page.route("**/*", lambda route: route.continue_()
                           if route.request.url.startswith(origin + "/") else route.abort())
                verify(page, origin, dist)
                browser.close()
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
