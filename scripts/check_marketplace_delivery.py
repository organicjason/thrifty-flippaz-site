#!/usr/bin/env python3
"""Marketplace delivery-chain QC (issue #164, deliverable 2). Deterministic, read-only, no network.

  python3 scripts/check_marketplace_delivery.py [--dist dist] [--receipt out.json] [--alerts out.md]

Runs after scripts/apply_marketplace_posted.py (sync-from-main.yml) and checks that every row Dash
reported in data/marketplace/marketplace-posted.json reached the repository exactly once:

  ledger_status    src/data/platform-listings.json has items[slug].facebook_marketplace with the
                   same listingId and the row's status (posted / ended)
  map_match        data/sales/marketplace-map.json maps that listing id to the same slug (posted rows)
  map_conflict     no listing id in the map points at a different slug than the ledger says
  duplicate_id     one listing id is not claimed by two slugs
  duplicate_slug   one slug is not posted under two different listing ids in the same file
  retry_clean      re-running apply_marketplace_posted.apply() on the current files changes nothing
  unknown_row      rows the apply step skips (unknown slug, no listing id) are reported, not hidden
  feed_status      with --dist: /ops/local-feed.json shows the slug as posted/ended with that link
                   (an item no longer in the feed because it sold or left the shop is a warning)

Severity: critical = wrong or duplicate data, or a change the apply step still wants to make;
warning = a skipped row or public feed proof unavailable. Exit 1 on any critical.
--receipt writes one machine-readable receipt (version 1) with every check.
--alerts writes one Markdown block per failing fingerprint MARKETPLACE-QC:<id-or-slug>:<code>,
for the workflow to post once on issue #5 (it skips fingerprints already posted there).
--post-issue also posts one "recovered" comment when an alerted fingerprint stops failing;
if it fails again later, it alerts again.
"""
import argparse, copy, json, os, re, subprocess, sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import apply_marketplace_posted as amp  # noqa: E402  (same folder; reuses its parsing exactly)

LINK = "https://www.facebook.com/marketplace/item/{}/"


def check(src, ledger, mapping, products, feed=None, now="1970-01-01T00:00:00Z"):
    checks = []

    def add(code, status, key, slug=None, expected=None, observed=None, note=None):
        checks.append({k: v for k, v in {
            "code": code, "status": status, "key": key, "slug": slug,
            "expected": expected, "observed": observed, "note": note}.items() if v is not None})

    items = ledger.get("items", {})
    mp = mapping.get("map", {})
    claimed = {}  # listing id -> slugs claiming it in this file
    by_slug = {}  # slug -> posted listing ids in this file
    final = {}  # slug -> the ledger state the apply step should leave
    rows = [("posted", r) for r in src.get("posted", [])] + [("ended", r) for r in src.get("ended", [])]

    for status, row in rows:
        slug, lid = str(row.get("slug") or "").strip(), amp.listing_id(row)
        if slug not in products:
            add("unknown_row", "warning", lid or slug or "?", slug or None, note=f"{status}: unknown slug, skipped by apply")
            continue
        if not lid:
            add("unknown_row", "warning", slug, slug, note=f"{status}: no Marketplace listing id or /marketplace/item/ link")
            continue
        claimed.setdefault(lid, set()).add(slug)
        if status == "posted":
            by_slug.setdefault(slug, set()).add(lid)
        final[slug] = {"status": status, "listingId": lid}  # apply order: the last row for a slug wins
        if status == "posted":
            add("map_match", "pass" if mp.get(lid) == slug else "critical", lid, slug, slug, mp.get(lid))

    for slug, want in final.items():
        lid = want["listingId"]
        rec = items.get(slug, {}).get("facebook_marketplace") or {}
        obs = {"status": rec.get("status"), "listingId": rec.get("listingId")}
        ok = obs == want and rec.get("url") == LINK.format(lid)
        add("ledger_status", "pass" if ok else "critical", lid, slug, want, obs)
        if feed is not None:
            entry = feed.get(slug)
            if entry is None:
                add("feed_status", "warning", lid, slug, want["status"], None,
                    "slug not in /ops/local-feed.json (sold, held or removed from the shop)")
            else:
                fm = (entry.get("platforms") or {}).get("facebook_marketplace") or {}
                fok = fm.get("status") == want["status"] and fm.get("url") == LINK.format(lid)
                add("feed_status", "pass" if fok else "critical", lid, slug,
                    {"status": want["status"], "url": LINK.format(lid)},
                    {"status": fm.get("status"), "url": fm.get("url")})

    for lid, slugs in sorted(claimed.items()):
        if len(slugs) > 1:
            add("duplicate_id", "critical", lid, None, "one slug", sorted(slugs))
    for slug, lids in sorted(by_slug.items()):
        if len(lids) > 1:
            add("duplicate_slug", "critical", slug, slug, "one listing id", sorted(lids))

    ledger_ids = {}
    for slug, plat in items.items():
        lid = (plat.get("facebook_marketplace") or {}).get("listingId")
        if lid:
            ledger_ids.setdefault(lid, set()).add(slug)
    for lid, slugs in sorted(ledger_ids.items()):
        if len(slugs) > 1:
            add("duplicate_id", "critical", lid, None, "one slug in the ledger", sorted(slugs))
        elif lid in mp and mp[lid] not in slugs:
            add("map_conflict", "critical", lid, next(iter(slugs)), next(iter(slugs)), mp[lid])

    # Unchanged retry: the apply step must have nothing left to do.
    changed, _ = amp.apply(src, copy.deepcopy(ledger), copy.deepcopy(mapping), now)
    add("retry_clean", "pass" if not changed else "critical", "retry", None, [], changed or None)

    worst = "critical" if any(c["status"] == "critical" for c in checks) else (
        "warning" if any(c["status"] == "warning" for c in checks) else "ok")
    return checks, worst


def fingerprints(checks):
    seen, out = set(), []
    for c in checks:
        if c["status"] in ("warning", "critical"):
            fp = f"MARKETPLACE-QC:{c['key']}:{c['code']}"
            if fp not in seen:
                seen.add(fp)
                out.append((fp, c))
    return out


def alert_text(fp, c, context):
    lid = c["key"] if str(c["key"]).isdigit() else None
    lines = [
        f"**Marketplace QC {c['status']}** `{fp}`",
        f"- Item: {c.get('slug') or 'n/a'}",
        f"- Check: {c['code']}" + (f" ({c['note']})" if c.get("note") else ""),
        f"- Expected: `{json.dumps(c.get('expected'))}` · Observed: `{json.dumps(c.get('observed'))}`",
    ]
    if lid:
        lines.append(f"- Listing: {LINK.format(lid)}")
    if context.get("syncRunId"):
        lines.append(f"- Sync run: {context['syncRunId']} · commit {context.get('sourceCommit') or 'n/a'}")
    lines.append("- Batch: the repository check does not post or delete listings; nothing was changed on Facebook.")
    lines.append("- Reproduce: `python3 scripts/check_marketplace_delivery.py --dist dist` on production/cloudflare after `npm run build`.")
    return "\n".join(lines)


def gh_api(args, stdin=None):
    """`gh api` wrapper (the workflow's GH_TOKEN). Tests replace it."""
    out = subprocess.run(["gh", "api", *args], input=stdin, capture_output=True, text=True, check=True)
    return out.stdout


FP_RE = re.compile(r"MARKETPLACE-QC:[^\s`]+")
RECOVERED = "**Marketplace QC recovered**"


ALERT_RE = re.compile(r"^\*\*Marketplace QC (warning|critical)\*\* `(MARKETPLACE-QC:[^`]+)`")


def alert_states(bodies):
    """From issue comments, oldest first: (latest posted state per fingerprint, every fingerprint mentioned).
    Only this script's own comments set a state ('alert' or 'recovered'); a summary that merely
    names a fingerprint never triggers a recovery, but still counts as already reported."""
    state, mentioned = {}, set()
    for b in bodies:
        b = b or ""
        mentioned.update(FP_RE.findall(b))
        m = ALERT_RE.match(b)
        if m:
            state[m.group(2)] = "alert"
        elif b.startswith(RECOVERED):
            for fp in FP_RE.findall(b.splitlines()[0]):
                state[fp] = "recovered"
    return state, mentioned


def recovery_text(fp, context):
    lines = [f"{RECOVERED} `{fp}`",
             "- This check passes again on the latest sync; the alert above is resolved."]
    if context.get("syncRunId"):
        lines.append(f"- Sync run: {context['syncRunId']} · commit {context.get('sourceCommit') or 'n/a'}")
    return "\n".join(lines)


def sync_alerts(fails, issue, context, repo, api=gh_api):
    """Alert once when a fingerprint starts failing; post one recovery when an alerted one stops.
    A fingerprint that fails again after a recovery alerts again. Returns (alerted, recovered)."""
    bodies, page = [], 1
    while True:
        body = api([f"repos/{repo}/issues/{issue}/comments?per_page=100&page={page}", "--jq", "[.[].body]"])
        batch = json.loads(body or "[]")
        bodies += batch
        if len(batch) < 100:
            break
        page += 1
    state, mentioned = alert_states(bodies)
    post = lambda text: api([f"repos/{repo}/issues/{issue}/comments", "-X", "POST", "--input", "-"],
                            json.dumps({"body": text}))
    failing = {fp for fp, _ in fails}
    alerted, recovered = [], []
    for fp, c in fails:
        if state.get(fp) == "alert" or (fp not in state and fp in mentioned):
            continue
        post(alert_text(fp, c, context) + "\n\n_Posted once per fingerprint by sync-from-main.yml (Marketplace QC, #164)._")
        alerted.append(fp)
    for fp in sorted(fp for fp, s in state.items() if s == "alert" and fp not in failing):
        post(recovery_text(fp, context) + "\n\n_Posted once per recovery by sync-from-main.yml (Marketplace QC, #164)._")
        recovered.append(fp)
    return alerted, recovered


def post_alerts(fails, issue, context, repo, api=gh_api):
    """Alerts only (kept for callers): fingerprints newly posted."""
    return sync_alerts(fails, issue, context, repo, api)[0]


def load_feed(dist):
    path = os.path.join(dist, "ops", "local-feed.json")
    if not os.path.exists(path):
        return None
    data = json.load(open(path, encoding="utf-8"))
    return {i["slug"]: i for i in data.get("items", []) if i.get("slug")}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist")
    ap.add_argument("--receipt")
    ap.add_argument("--alerts")
    ap.add_argument("--post-issue", type=int, help="post new failing fingerprints once on this issue (needs gh + GH_TOKEN)")
    a = ap.parse_args(argv)
    src = amp.load(amp.P("data/marketplace/marketplace-posted.json"), None)
    if not src:
        print("No data/marketplace/marketplace-posted.json: nothing to check.")
        return 0
    ledger = amp.load(amp.P("src/data/platform-listings.json"), {"version": 1, "items": {}})
    mapping = amp.load(amp.P("data/sales/marketplace-map.json"), {"map": {}})
    products = {n[:-3] for n in os.listdir(amp.P("src/content/products")) if n.endswith(".md")}
    feed = load_feed(a.dist) if a.dist else None
    if a.dist and feed is None:
        print(f"! {a.dist}/ops/local-feed.json missing: feed proof unavailable")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    checks, worst = check(src, ledger, mapping, products, feed, now)
    context = {k: os.environ.get(v) or None for k, v in
               (("syncRunId", "GITHUB_RUN_ID"), ("sourceCommit", "GITHUB_SHA"))}
    fails = fingerprints(checks)
    n = sum(c["status"] == "pass" for c in checks)
    print(f"Marketplace delivery QC: {worst} · {n} pass · {len(fails)} failing fingerprint(s)")
    for fp, c in fails:
        print(f"  {c['status']:8} {fp}  {c.get('slug') or ''}  expected={c.get('expected')} observed={c.get('observed')}")
    if a.receipt:
        with open(a.receipt, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "checkedAt": now, "severity": worst, **context,
                       "feedChecked": feed is not None, "checks": checks}, f, indent=2)
            f.write("\n")
    if a.alerts:
        with open(a.alerts, "w", encoding="utf-8") as f:
            for fp, c in fails:
                f.write(fp + "\n" + alert_text(fp, c, context) + "\n\n---\n")
    if a.post_issue:
        repo = os.environ.get("GITHUB_REPOSITORY", "organicjason/thrifty-flippaz-site")
        try:
            new, cleared = sync_alerts(fails, a.post_issue, context, repo)
            print(f"Alerts: {len(new)} new comment(s) on #{a.post_issue}, {len(fails) - len(new)} already posted, "
                  f"{len(cleared)} recovered")
        except (subprocess.CalledProcessError, FileNotFoundError, ValueError) as e:
            print(f"! could not post alerts on #{a.post_issue}: {type(e).__name__}; the QC result above still stands")
    return 1 if worst == "critical" else 0


if __name__ == "__main__":
    sys.exit(main())
