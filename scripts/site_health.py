#!/usr/bin/env python3
"""Weekly site health check (issue #17). Standard library only.

Checks every page in the sitemap for:
  - a <title> and a <meta name="description">
  - internal links and images that don't resolve (404 / missing file)
  - <img> tags with an empty src (AGENTS.md §4: no empty photo blocks)
  - sitemap entries that don't resolve
and checks that each TF Radio playlist in src/data/radio.json still resolves
through YouTube oEmbed (live mode only; needs internet).

Usage:
  python3 scripts/site_health.py --dist dist            # offline, on a fresh build
  python3 scripts/site_health.py --live https://www.thriftyflippaz.com [--external]
Writes a Markdown report (--out, default site-health.md). Exit 1 when anything is broken.
"""
import argparse, json, os, re, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36 tf-site-health"
SITE_HOSTS = {"thriftyflippaz.com", "www.thriftyflippaz.com"}


def parse_srcset(value):
    """Candidate URLs in a srcset, split the way browsers do (HTML spec): a URL runs to the
    next whitespace, so commas inside a data: URL stay part of it; descriptors run to a comma."""
    urls, i, n = [], 0, len(value)
    while i < n:
        while i < n and (value[i].isspace() or value[i] == ","):
            i += 1
        start = i
        while i < n and not value[i].isspace():
            i += 1
        url = value[start:i]
        if url.endswith(","):
            url = url.rstrip(",")
        else:
            while i < n and value[i] != ",":
                i += 1
        if url:
            urls.append(url)
    return urls


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._in_title = False
        self.description = None
        self.noindex = False
        self.links, self.images, self.empty_imgs = [], [], 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "meta" and (a.get("name") or "").lower() == "description":
            self.description = (a.get("content") or "").strip()
        elif tag == "meta" and (a.get("name") or "").lower() == "robots" and "noindex" in (a.get("content") or ""):
            self.noindex = True
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag in ("img", "source"):
            src = (a.get("src") or "").strip()
            if src:
                self.images.append(src)
            # Responsive images: every srcset candidate ("url 2x, url 800w") is a reference too.
            srcset = parse_srcset(a.get("srcset") or "")
            self.images += srcset
            if tag == "img" and not src and not srcset:
                self.empty_imgs += 1
        elif tag == "link" and (a.get("rel") or "") in ("icon", "stylesheet", "apple-touch-icon") and a.get("href"):
            self.images.append(a["href"])

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def fetch(url, method="GET", timeout=25):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, (r.read() if method == "GET" else b"")
    except urllib.error.HTTPError as e:
        return e.code, b""
    except Exception as e:  # network error
        return f"ERR {type(e).__name__}", b""


def sitemap_urls_live(base):
    urls, todo = [], [base.rstrip("/") + "/sitemap-index.xml"]
    while todo:
        st, body = fetch(todo.pop())
        if st != 200:
            return None
        locs = re.findall(r"<loc>(.*?)</loc>", body.decode("utf-8", "replace"))
        for l in locs:
            (todo if l.endswith(".xml") else urls).append(l)
    return urls


def sitemap_urls_dist(dist):
    urls = []
    for f in os.listdir(dist):
        if f.startswith("sitemap-") and f.endswith(".xml") and f != "sitemap-index.xml":
            urls += re.findall(r"<loc>(.*?)</loc>", open(os.path.join(dist, f), encoding="utf-8").read())
    return urls


def dist_file(dist, path):
    path = urllib.parse.unquote(path.split("#")[0].split("?")[0])
    p = os.path.join(dist, path.lstrip("/"))
    cands = [p, os.path.join(p, "index.html"), p + ".html"]
    return next((c for c in cands if os.path.isfile(c)), None)


def internal_path(ref, page_url):
    """Return the site path for an internal reference, else None."""
    if ref.startswith(("mailto:", "tel:", "sms:", "javascript:", "data:", "#")):
        return None
    u = urllib.parse.urlparse(urllib.parse.urljoin(page_url, ref))
    if u.scheme not in ("http", "https") or u.netloc not in SITE_HOSTS:
        return None
    if u.path.startswith("/cdn-cgi/"):  # Cloudflare's own (email obfuscation etc.), not our pages
        return None
    return u.path or "/"


def check_radio(root):
    out = []
    try:
        radio = json.load(open(os.path.join(root, "src/data/radio.json"), encoding="utf-8"))
    except Exception as e:
        return [f"radio.json unreadable: {e}"], 0
    ids = [(s["name"], pid) for s in radio.get("stations", []) for pid in s.get("playlists", [])]

    def one(item):
        name, pid = item
        q = urllib.parse.quote(f"https://www.youtube.com/playlist?list={pid}", safe="")
        st, _ = fetch(f"https://www.youtube.com/oembed?url={q}&format=json")
        return None if st == 200 else f"{name}: playlist `{pid}` → {st}"

    with ThreadPoolExecutor(8) as ex:
        out = [r for r in ex.map(one, ids) if r]
    return out, len(ids)


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dist")
    g.add_argument("--live")
    ap.add_argument("--external", action="store_true", help="also check external links (live only)")
    ap.add_argument("--all", action="store_true", help="dist only: also check built pages not in the sitemap")
    ap.add_argument("--out", default="site-health.md")
    a = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    base = (a.live or "https://www.thriftyflippaz.com").rstrip("/")

    problems = {"sitemap": [], "missing title": [], "missing description": [], "empty img": [],
                "broken internal": [], "radio": [], "external: check by hand": [],
                "note: guide shop box empty": []}

    urls = sitemap_urls_live(base) if a.live else sitemap_urls_dist(a.dist)
    if not urls:
        problems["sitemap"].append("sitemap-index.xml missing or empty")
        urls = []

    if a.dist and a.all:
        seen = {urllib.parse.urlparse(u).path for u in urls}
        for d, _, files in os.walk(a.dist):
            if "index.html" in files:
                path = "/" + os.path.relpath(d, a.dist).replace(os.sep, "/").strip("./") + "/"
                path = "/" if path == "//" else path
                if path not in seen:
                    urls.append("https://thriftyflippaz.com" + path)

    pages = {}

    def load(url):
        path = urllib.parse.urlparse(url).path or "/"
        if a.live:
            st, body = fetch(base + path)
            return url, st, body
        f = dist_file(a.dist, path)
        return url, (200 if f else 404), (open(f, "rb").read() if f else b"")

    with ThreadPoolExecutor(12) as ex:
        for url, st, body in ex.map(load, urls):
            if st != 200:
                problems["sitemap"].append(f"{url} → {st}")
                continue
            p = Page()
            p.feed(body.decode("utf-8", "replace"))
            pages[url] = p
            if not p.title.strip():
                problems["missing title"].append(url)
            if not p.description and not p.noindex:  # noindex frames (/card/) don't need one
                problems["missing description"].append(url)
            if p.empty_imgs:
                problems["empty img"].append(f"{url} ({p.empty_imgs})")

    # gather references
    internal, external = {}, {}
    for url, p in pages.items():
        for ref in p.links + p.images:
            path = internal_path(ref, url)
            if path is not None:
                internal.setdefault(path, set()).add(url)
            elif a.external and ref.startswith(("http://", "https://")):
                external.setdefault(ref.split("#")[0], set()).add(url)

    def check_int(path):
        if a.live:
            st, _ = fetch(base + path, method="HEAD")
            if st in (405, 403):
                st, _ = fetch(base + path)
            return path, st
        return path, (200 if dist_file(a.dist, path) else 404)

    with ThreadPoolExecutor(12) as ex:
        for path, st in ex.map(check_int, sorted(internal)):
            if st != 200:
                on = sorted(internal[path])
                problems["broken internal"].append(f"`{path}` → {st} (on {len(on)} page(s), e.g. {on[0]})")

    if external:
        def check_ext(u):
            st, _ = fetch(u, method="HEAD")
            if st not in (200,) and not isinstance(st, str):
                st, _ = fetch(u)
            return u, st
        with ThreadPoolExecutor(8) as ex:
            for u, st in ex.map(check_ext, sorted(external)):
                # 401/403/429/999 are bot walls (eBay, Facebook, LinkedIn), not dead links
                if st in (404, 410) or (isinstance(st, str) and "ERR" in st and "Timeout" not in st):
                    on = sorted(external[u])
                    problems["external: check by hand"].append(f"{u} → {st} (e.g. {on[0]})")

    # Guides with `shop:` words whose built page shows no "From the shop" box: every word matches
    # nothing for sale right now. Listed so the words get refreshed; never fails the run (a sale can cause it).
    if a.dist:
        gdir = os.path.join(root, "src", "content", "guides")
        for fn in sorted(os.listdir(gdir)):
            if not fn.endswith(".md"):
                continue
            fm = open(os.path.join(gdir, fn), encoding="utf-8").read().split("\n---", 1)[0]
            m = re.search(r"^shop:\s*(.+)$", fm, re.M)
            if not m:
                continue
            page = os.path.join(a.dist, "guides", fn[:-3], "index.html")
            if os.path.exists(page) and 'aria-label="From the shop"' not in open(page, encoding="utf-8").read():
                problems["note: guide shop box empty"].append(f"/guides/{fn[:-3]}/ shop words {m.group(1).strip()} match nothing for sale")
        jdir = os.path.join(root, "src", "content", "guide-data")
        for fn in sorted(os.listdir(jdir)) if os.path.isdir(jdir) else []:
            if not fn.endswith(".json"):
                continue
            words = json.load(open(os.path.join(jdir, fn), encoding="utf-8")).get("shop")
            page = os.path.join(a.dist, "guides", fn[:-5], "index.html")
            if words and os.path.exists(page) and 'aria-label="From the shop"' not in open(page, encoding="utf-8").read():
                problems["note: guide shop box empty"].append(f"/guides/{fn[:-5]}/ shop words {json.dumps(words)} match nothing for sale")

    radio_n = 0
    if a.live:
        problems["radio"], radio_n = check_radio(root)

    # External sites often answer bots with 403/404/resets while working in a browser,
    # so they are listed for a manual look but never fail the run.
    total = sum(len(v) for k, v in problems.items() if not k.startswith(("external", "note")))
    lines = [f"## Site health — {'live ' + base if a.live else 'build ' + a.dist}",
             "",
             f"Pages checked: {len(urls)} · internal refs checked: {len(internal)}"
             + (f" · external links: {len(external)}" if external else "")
             + (f" · radio playlists: {radio_n}" if a.live else ""),
             "",
             "**All clear.**" if total == 0 else f"**{total} problem(s).**", ""]
    if problems["external: check by hand"]:
        lines += ["External links below answered the crawler with 404/410 or no connection. Open each in a browser; fix only the ones that are dead there too.", ""]
    for k, v in problems.items():
        if v:
            lines.append(f"### {k} ({len(v)})")
            lines += [f"- {x}" for x in v[:60]]
            if len(v) > 60:
                lines.append(f"- … and {len(v) - 60} more")
            lines.append("")
    report = "\n".join(lines)
    open(a.out, "w", encoding="utf-8").write(report)
    print(report)
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()
