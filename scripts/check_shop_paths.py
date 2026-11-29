"""Verify mobile Shop search and seller links using Python Playwright with Chromium.

From the repository root, run:
    python scripts/check_shop_paths.py --item montreal-expos-47-hat Expos
Repeat --item for more products. Use --site for a preview or local Astro server.
"""
import argparse
import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--item", nargs=2, metavar=("SLUG", "SEARCH"), action="append", required=True)
    parser.add_argument("--site", default="https://www.thriftyflippaz.com")
    parser.add_argument("--chromium", help="Optional path to an installed Chromium executable")
    parser.add_argument("--proxy", help="Optional browser proxy URL")
    parser.add_argument("--ignore-https-errors", action="store_true")
    args = parser.parse_args()
    products = Path(__file__).resolve().parents[1] / "src/content/products"

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium,
                                     proxy={"server": args.proxy} if args.proxy else None)
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True,
                                has_touch=True, ignore_https_errors=args.ignore_https_errors)
        for slug, term in args.item:
            if not re.fullmatch(r"[a-z0-9-]+", slug):
                parser.error(f"Invalid product slug: {slug}")
            frontmatter = (products / f"{slug}.md").read_text(encoding="utf-8").split("---", 2)[1]
            match = re.search(r'^listingUrl:\s*["\']?(https?://[^\s"\']+)', frontmatter, re.M)
            if not match:
                raise ValueError(f"{slug}: expected listingUrl in product record")
            target = match.group(1)
            page.goto(args.site.rstrip("/") + "/shop/", wait_until="domcontentloaded")
            page.get_by_role("searchbox").fill(term)
            path = "/shop/" + slug
            card = page.locator(f'a.tf-card[href="{path}"], a.tf-card[href="{path}/"]')
            expect(card).to_be_visible()
            card.tap()
            page.wait_for_url(lambda url: urlsplit(url).path.rstrip("/") == path)
            heading = page.locator("main h1")
            expect(heading).to_be_visible()
            seller_link = page.locator(f'main a[href="{target}"]:visible').first
            expect(seller_link).to_be_visible()
            print(f"PASS {slug}: {heading.inner_text()} -> {target}", flush=True)
        browser.close()


if __name__ == "__main__":
    main()
