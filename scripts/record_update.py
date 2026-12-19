#!/usr/bin/env python3
"""Jay's sales update -> every place it belongs, in one run.

  python3 scripts/record_update.py data/sales/updates/2026-12-04.json [--dry]

The update file (written by any agent from Jay's message, or by Jay):
{
  "date": "2026-12-04",                       # Pacific date of the update
  "said": "Jay's words, verbatim",            # kept in the private log
  "sold": [{
     "slug": "polo-ralph-lauren-rugby-shirt-90s",   # must be a product in src/content/products/
     "title": "...",          # optional short public title (default: product title up to the first dash/comma)
     "price": 60, "where": "Marketplace", "payment": "cash",
     "paid": 7.99,            # what Jay paid (number), or omit
     "paidNote": "...",       # how he got it, in his words ("mixed lot, for pennies")
     "story": "...",          # public text for the Just-sold feed post; omit for no post
     "showPaid": true         # Jay 2026-12-04: flip numbers may be public
  }],
  "offers": [{"slugs": ["..."], "offer": 100, "counter": 125, "plusShipping": true, "status": "pending", "note": "..."}],
  "costs": [{"slugs": ["..."], "paid": 200, "note": "whole estate bin of autographs"}]
}

What it writes (all deterministic; nothing is guessed):
  src/data/sold-overrides.json  item marked sold (keyed by eBay id, else slug) -> shop, feeds, Merchant feed, IG queue
  src/data/recent-sales.json    Recently sold on the home page; /feeds/sold.json -> SOLD Story cards (media.yml, auto-approved)
                                and, when "story" is set, a Just-sold feed post (src/lib/postQueue.ts soldPosts)
  data/sales/ledger.csv         private: date, item, channel, price, payment, cost, notes (repo is private, not on the site)
  data/sales/offers.json        private: open offers, so the next run knows what's pending
  data/sales/costs.json         private: what Jay paid for lots
Prints the follow-ups only Jay can do (end the eBay listing, mark Marketplace sold).
"""
import csv, json, os, re, sys
from ledger_adapter import LEDGER, atomic_json, ledger_lock, read_json, result

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)


def load(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except FileNotFoundError:
        return default


def save(path, data, dry):
    if dry:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomic_json(path, data)


def product(slug):
    path = P("src/content/products", f"{slug}.md")
    if not os.path.exists(path):
        sys.exit(f"no product file for slug '{slug}' (src/content/products/{slug}.md): fix the update, nothing written")
    raw = open(path, encoding="utf-8").read()
    fm = raw[4:raw.index("\n---\n", 4)]  # frontmatter only (URLs can contain "---")
    g = lambda k: (re.search(rf'^{k}:\s*"?(.*?)"?\s*$', fm, re.M) or [None, None])[1]
    ebay = re.search(r"itm/(\d+)", fm)
    return {"slug": slug, "title": g("title"), "image": g("image"), "ebay": ebay.group(1) if ebay else None,
            "marketplace": g("marketplaceUrl"), "price": g("price")}


def short(title):
    t = re.split(r"\s[—–-]\s|,\s", title)[0]
    return t if len(t) <= 60 else t[:60].rsplit(" ", 1)[0]


def main():
    with ledger_lock(ROOT):
        apply_update()


def apply_update():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    dry = "--dry" in sys.argv
    up = json.load(open(sys.argv[1], encoding="utf-8"))
    date = up["date"]
    todo, done = [], []

    ov = load(P("src/data/sold-overrides.json"), {"version": 1, "items": {}})
    rs = load(P("src/data/recent-sales.json"), {"sales": []})
    ledger_path = P("data/sales/ledger.csv")
    sku_ledger = read_json(P(str(LEDGER))) if up.get("sold") else None
    if sku_ledger is not None and (sku_ledger.get("version") != 1 or not isinstance(sku_ledger.get("items"), dict)):
        raise ValueError("Unsupported existing platform ledger")
    rows = []
    for s in up.get("sold", []):
        pr = product(s["slug"])
        key = pr["ebay"] or pr["slug"]
        sku_row = sku_ledger["items"].setdefault(pr["slug"], {})
        if sku_row.get("pipeline_state") != "SOLD":
            result(sku_row, state="SOLD", observed=True)
        ov["items"][key] = {"soldAt": date, "source": "local" if s.get("where") != "eBay" else "manual", "qty": 1,
                            "order": f"LOCAL-{date}-{pr['slug']}",
                            "note": f"Sold {s.get('where', '')} {date} for ${s['price']} {s.get('payment', '')}; reported by Jay".replace("  ", " ")}
        rs["sales"] = [x for x in rs["sales"] if x.get("slug") != pr["slug"]]
        entry = {"title": s.get("title") or short(pr["title"]), "price": s["price"], "date": date, "where": s.get("where"),
                 "image": pr["image"], "slug": pr["slug"]}
        if s.get("story"):
            entry["story"] = s["story"]
        if s.get("showPaid") and s.get("paid") is not None:
            entry["paid"] = s["paid"]
        if s.get("showPaid") and s.get("paidNote"):
            entry["paidNote"] = s["paidNote"]
        rs["sales"].insert(0, entry)
        rows.append([date, pr["slug"], pr["title"], s.get("where", ""), s["price"], s.get("payment", ""),
                     s.get("paid", ""), s.get("paidNote", ""), up.get("said", "")[:500]])
        done.append(f"sold: {pr['slug']} ${s['price']} ({s.get('where', '')})")
        if pr["ebay"] and s.get("where") != "eBay":
            todo.append(f"End the eBay listing (sold elsewhere): https://www.ebay.com/itm/{pr['ebay']}")
        if s.get("where") != "Marketplace":
            todo.append(f"If {short(pr['title'])} is on Marketplace, mark it sold there")
    rs["sales"].sort(key=lambda x: x["date"], reverse=True)

    offers = load(P("data/sales/offers.json"), {"offers": []})
    for o in up.get("offers", []):
        for sl in o["slugs"]:
            product(sl)
        offers["offers"] = [x for x in offers["offers"] if set(x["slugs"]) != set(o["slugs"])]
        offers["offers"].append({**o, "date": date})
        done.append(f"offer: {', '.join(o['slugs'])} {o.get('offer')} / counter {o.get('counter')} ({o.get('status')})")

    costs = load(P("data/sales/costs.json"), {"costs": []})
    for c in up.get("costs", []):
        costs["costs"].append({**c, "date": date})
        done.append(f"cost: {', '.join(c.get('slugs', []))} {'$' + str(c['paid']) if c.get('paid') is not None else '(no figure)'} ({c.get('note', '')})")

    save(P("src/data/sold-overrides.json"), ov, dry)
    save(P("src/data/recent-sales.json"), rs, dry)
    save(P("data/sales/offers.json"), offers, dry)
    save(P("data/sales/costs.json"), costs, dry)
    if rows and not dry:
        def sale_key(row):
            return tuple(str(row[i]) if row[i] is not None else "" for i in (0, 1, 3, 4))
        new = not os.path.exists(ledger_path)
        existing = set()
        if not new:
            with open(ledger_path, newline="", encoding="utf-8") as f:
                for rec in csv.DictReader(f):
                    existing.add(tuple(rec.get(k, "") for k in ("date", "slug", "where", "price")))
        unique = []
        for row in rows:
            key = sale_key(row)
            if key not in existing:
                unique.append(row)
                existing.add(key)
        os.makedirs(os.path.dirname(ledger_path), exist_ok=True)
        with open(ledger_path, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["date", "slug", "title", "where", "price", "payment", "paid", "paid_note", "jay_said"])
            w.writerows(unique)
    if rows and not dry:
        sku_ledger["items"] = dict(sorted(sku_ledger["items"].items()))
        if sku_ledger != read_json(P(str(LEDGER))):
            atomic_json(P(str(LEDGER)), sku_ledger)
        print("COMPLETED ledger: verified sale state")
    print(("DRY RUN\n" if dry else "") + "\n".join(done))
    if todo:
        print("\nOnly Jay can do:\n- " + "\n- ".join(todo))


if __name__ == "__main__":
    main()
