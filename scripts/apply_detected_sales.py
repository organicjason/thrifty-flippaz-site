#!/usr/bin/env python3
"""Dash's detected Marketplace sales -> the sales chain, with nothing guessed.

  python3 scripts/apply_detected_sales.py [--dry]

Reads data/sales/marketplace-detected.json (written daily by Dash: live-listing diff + Messenger).
- confirmed + a shop product (data/sales/marketplace-map.json, or the product's marketplaceUrl):
  written as data/sales/updates/<date>-marketplace.json and run through scripts/record_update.py
  (sold overrides, Recently sold, SOLD Story cards, ledger).
- confirmed, no shop product: one private ledger row (data/sales/ledger.csv), nothing public.
- likely / unconfirmed: listed in data/sales/needs-confirming.md for Jay; nothing recorded.
Already-recorded sales (slug or Marketplace listing id already in the ledger) are skipped,
so running it every day is safe.
Pair sales with one total (price_note mentions "pair") are split evenly across the pair.
"""
import csv, json, os, re, subprocess, sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
dry = "--dry" in sys.argv


def load(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except FileNotFoundError:
        return default


def by_url():
    out = {}
    folder = P("src/content/products")
    for name in os.listdir(folder):
        raw = open(os.path.join(folder, name), encoding="utf-8").read()
        m = re.search(r"^marketplaceUrl:\s*\"?\S*?/item/(\d+)", raw, re.M)
        if m:
            out[m.group(1)] = name[:-3]
    return out


def main():
    detected = load(P("data/sales/marketplace-detected.json"), {"sales": []})
    mapping = {**by_url(), **load(P("data/sales/marketplace-map.json"), {"map": {}})["map"]}
    ledger_path = P("data/sales/ledger.csv")
    ledger = open(ledger_path, encoding="utf-8").read() if os.path.exists(ledger_path) else ""
    recorded_slugs = {row["slug"] for row in csv.DictReader(ledger.splitlines())} if ledger else set()

    # Pair totals: one price shared by rows with the same buyer, date and "pair" note.
    groups = defaultdict(list)
    for s in detected["sales"]:
        if "pair" in (s.get("price_note") or "").lower():
            groups[(s.get("buyer"), s.get("date"), s.get("price"))].append(s)

    sold, private, ask, done = [], [], [], []
    for s in detected["sales"]:
        lid = str(s.get("listing_id") or "")
        if s.get("confidence") != "confirmed":
            if mapping.get(lid) not in recorded_slugs and not (lid and f"listing {lid}" in ledger):  # already recorded
                ask.append(s)
            continue
        if lid and f"listing {lid}" in ledger:
            continue
        price = s.get("price")
        group = groups.get((s.get("buyer"), s.get("date"), price))
        if group and len(group) > 1:
            price = round(price / len(group), 2)
        slug = mapping.get(lid)
        if slug and slug in recorded_slugs:
            continue
        note = f"Detected by Dash (listing {lid}; {s.get('source', '')})"
        if slug:
            sold.append({"slug": slug, "price": price, "where": s.get("where", "Marketplace"),
                         "payment": s.get("payment", ""), "date": s.get("date"), "note": note})
        else:
            private.append([s.get("date") or detected.get("updated"), "", s.get("title", ""), s.get("where", "Marketplace"),
                            price, s.get("payment", ""), "", "", note + (f". {s['note']}" if s.get("note") else "")])

    date = detected.get("updated")
    said = "Marketplace sales confirmed in buyer messages (Dash daily check); not Jay's words."
    by_date = defaultdict(list)
    for x in sold:
        by_date[x["date"] or date].append(x)
    for day, items in sorted(by_date.items()):
        update = {"date": day, "said": said, "sold": [{k: v for k, v in x.items() if k not in ("date", "note")} for x in items]}
        path = P("data/sales/updates", f"{day}-marketplace.json")
        if not dry:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            json.dump(update, open(path, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
            subprocess.run([sys.executable, P("scripts/record_update.py"), path], check=True)
            # Tag the new ledger rows with their listing ids so later runs skip them.
            text = open(ledger_path, encoding="utf-8").read()
            for x in items:
                text = text.replace(said, x["note"], 1)
            open(ledger_path, "w", encoding="utf-8").write(text)
        done += [f"sold on site: {x['slug']} ${x['price']} ({day})" for x in items]
    if private:
        if not dry:
            new = not os.path.exists(ledger_path)
            with open(ledger_path, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["date", "slug", "title", "where", "price", "payment", "paid", "paid_note", "jay_said"])
                w.writerows(private)
        done += [f"ledger only (no shop item): {r[2]} ${r[4]}" for r in private]

    lines = ["# Marketplace sales to confirm", "",
             f"From Dash's check on {date}. A Marketplace ad that vanished often means it sold on eBay. For each: sold where, for how much, cash or Venmo, or just taken down.", ""]
    for s in ask:
        who = s.get("buyer") or "no buyer found"
        lines.append(f"- **{s.get('title')}** (${s.get('price')} asking): {s.get('confidence')}, {who}. {s.get('note', '')}")
    if not ask:
        lines.append("Nothing waiting.")
    if not dry:
        open(P("data/sales/needs-confirming.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(("DRY RUN\n" if dry else "") + ("\n".join(done) or "No new confirmed sales.") + f"\nTo confirm: {len(ask)}")


if __name__ == "__main__":
    main()
