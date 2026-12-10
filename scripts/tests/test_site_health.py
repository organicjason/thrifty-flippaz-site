import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("site_health", Path(__file__).resolve().parents[1] / "site_health.py")
site_health = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site_health)

DATA = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP/yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"


def test_srcset_keeps_commas_inside_data_urls():
    assert site_health.parse_srcset(f"{DATA} 1x, /ok.webp 2x") == [DATA, "/ok.webp"]


def test_srcset_widths_and_no_space_after_comma():
    assert site_health.parse_srcset("/a.webp 800w,/b.webp 1600w") == ["/a.webp", "/b.webp"]


def test_srcset_single_url_and_trailing_comma():
    assert site_health.parse_srcset("/only.webp") == ["/only.webp"]
    assert site_health.parse_srcset("/a.webp, /b.webp") == ["/a.webp", "/b.webp"]


def test_page_reports_only_real_candidates():
    page = site_health.Page()
    page.feed(f'<img srcset="{DATA} 1x, /ok.webp 2x"><picture><source srcset="/missing-source.webp"></picture>')
    assert page.images == [DATA, "/ok.webp", "/missing-source.webp"]
