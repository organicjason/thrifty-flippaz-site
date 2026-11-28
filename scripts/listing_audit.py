"""Score every eBay listing for information completeness -> data/ebay/audit.csv + audit.md.
Checks what a buyer needs to decide without asking: what it is, its condition,
its size, enough photos, and no filler hedging."""
import csv, html, json, re
items = json.load(open("data/ebay/items.json"))
T = lambda h: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h or ""))).strip()
HEDGE = re.compile(r"please (inspect|review|examine|compare)|inspect photo|review photo|not (been )?(independently )?(confirmed|verified|established)|unconfirmed|unverified|is not (identified|confirmed)|no \w+ (is )?claimed|are not confirmed|has not been", re.I)
DEFECT = re.compile(r"scuff|scratch|stain|spot|tear|crease|fold|chip|crack|hole|snag|fray|oxid|rust|discolor|foxing|toning|pill|peel|missing|smudg|nick|adhesive|soil|fad|curl|wear|no (visible |obvious )?(holes|stains|tears|chips|flaws)|unworn|never (worn|used|installed)|sealed|mint", re.I)
SIZE = re.compile(r"\d+(\.\d+)?\s*(in\b|inch|inches|\"|cm|mm|oz|lb|quart|qt|fl oz|ml)|pit to pit|\bx\s*\d|\d+x\d+", re.I)
APPAREL = re.compile(r"shirt|jacket|sweat|hoodie|jeans|coverall|jersey|sweater|poncho|windbreaker|puffer|tee\b", re.I)
SHOES = re.compile(r"shoe|boot|sneaker|heelys", re.I)
rows = []
for iid, v in items.items():
    av = (v.get("estimatedAvailabilities") or [{}])[0]
    if av.get("estimatedAvailabilityStatus") == "OUT_OF_STOCK":
        continue
    title = v.get("title") or ""
    d = T(v.get("description"))
    aspects = v.get("localizedAspects") or []
    imgs = [u for u in v.get("images") or [] if u]
    gaps = []
    hedges = len(HEDGE.findall(d))
    if not DEFECT.search(d): gaps.append("condition: no specifics")
    if APPAREL.search(title) and not re.search(r"pit|chest|length|waist|inseam|shoulder", d, re.I): gaps.append("size: no measurements")
    elif not SHOES.search(title) and not APPAREL.search(title) and not SIZE.search(d + " " + json.dumps(aspects)): gaps.append("size: no dimensions")
    if len(imgs) < 4: gaps.append(f"photos: only {len(imgs)}")
    if len(aspects) < 5: gaps.append(f"item specifics: only {len(aspects)}")
    if hedges >= 2: gaps.append(f"hedging: {hedges} filler phrases")
    if len(d) < 250: gaps.append("description: under 250 chars")
    score = max(0, 100 - 20 * len(gaps))
    rows.append({"item_id": iid, "title": title, "score": score, "gaps": "; ".join(gaps),
                 "photos": len(imgs), "specifics": len(aspects), "hedges": hedges,
                 "url": f"https://www.ebay.com/itm/{iid}"})
rows.sort(key=lambda r: (r["score"], r["title"]))
with open("data/ebay/audit.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
from collections import Counter
c = Counter(g.split(":")[0] for r in rows for g in r["gaps"].split("; ") if g)
avg = sum(r["score"] for r in rows) / len(rows)
md = [f"# Listing completeness audit", "", f"{len(rows)} active listings · average score {avg:.0f}/100 · "
      f"{sum(r['score']==100 for r in rows)} complete", "", "| Gap | Listings |", "|---|---|"]
md += [f"| {k} | {n} |" for k, n in c.most_common()]
md += ["", "## Worst 25", "", "| Score | Item | Gaps |", "|---|---|---|"]
md += [f"| {r['score']} | [{r['title'][:60]}]({r['url']}) | {r['gaps']} |" for r in rows[:25]]
import glob
sold_live = []
try:
    overrides = open("src/data/sold-overrides.json").read()
except OSError:
    overrides = ""
for f in glob.glob("src/content/products/*.md"):
    t = open(f).read(); m = re.search(r"ebay\.com/itm/(\d+)", t)
    if not m or 'status: "available"' not in t: continue
    v = items.get(m.group(1), {}); a = (v.get("estimatedAvailabilities") or [{}])[0]
    if a.get("estimatedAvailabilityStatus") == "OUT_OF_STOCK" and m.group(1) not in overrides:
        sold_live.append(f"- {f.split('/')[-1][:-3]} (eBay {m.group(1)}) sold on eBay but still available on the site")
if sold_live:
    md[3:3] = ["## Sold on eBay, still for sale on the site", ""] + sold_live + [""]
open("data/ebay/audit.md", "w").write("\n".join(md) + "\n")
print("\n".join(md[:12]))
