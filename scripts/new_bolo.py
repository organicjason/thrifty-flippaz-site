"""Start today's BOLO hits guide (daily, AGENTS §6.12).

  python3 scripts/new_bolo.py [YYYY-MM-DD]   ->  src/content/guides/bolo-hits-<date>.md

Writes the skeleton with the next free `order`. Fill one "## <item>" block per item. An item goes on
the list only with at least one dated sold result that was opened and linked (auction lot page,
completed sale); asking prices and "sold recently" claims without a date don't count. Ideas come
from public reseller BOLO lists (credit the list that flagged it). Aim for 5 items; 3 verified beat
5 guessed. Never repeat an item that was on a list in the last 30 days.
"""
import datetime, glob, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
day = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().isoformat()
d = datetime.date.fromisoformat(day)
path = os.path.join(ROOT, "src", "content", "guides", f"bolo-hits-{day}.md")
if os.path.exists(path):
    sys.exit(f"exists: {path}")
orders = [int(m) for f in glob.glob(os.path.join(ROOT, "src/content/guides/*.md"))
          for m in re.findall(r"^order:\s*(\d+)", open(f).read(), re.M)]
title = f"BOLO hits for {d:%A, %B} {d.day}: thrift finds with real sold prices"
open(path, "w").write(f'''---
title: "{title}"
slug: "bolo-hits-{day}"
category: "BOLO"
snippet: "ONE SENTENCE: the items on today's list and the best verified sale. Then how the list is made: every item has a dated sold result you can open."
order: {max(orders) + 1}
---
What to grab at thrift stores, yard sales and estate sales around Santa Cruz this week. Every item below has at least one **dated, linked sale**, so you can check the number yourself. Asking prices don't count.

> **How to use this list:** check the marks first, then compare yours with the linked sale: same piece, same size, same condition.

## ITEM NAME

**Who says so:** [SOURCE](URL)

**How to spot it:** marks, labels, model numbers.

**What sold:**

| What sold | When and where | Sold for |
| --- | --- | ---: |
| DESCRIPTION | [DATE · AUCTIONEER](URL) | $0 |

> **Red flag:** the lookalike or the version that doesn't sell.

## Sources

* LIST EVERY PAGE OPENED

Related: [How to find out what a vintage item is worth](/guides/how-to-find-out-what-a-vintage-item-is-worth/)
''')
# Put the new list first in the social queue (src/data/social-posts.json); only the newest BOLO list stays queued.
import json as _json
_sp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "data", "social-posts.json")
_cfg = _json.load(open(_sp, encoding="utf-8"))
_slug = os.path.basename(path)[:-3]
_cfg["guides"] = [_slug] + [g for g in _cfg["guides"] if not g.startswith("bolo-hits-")]
with open(_sp, "w", encoding="utf-8") as _f:
    _json.dump(_cfg, _f, indent=2, ensure_ascii=False)
    _f.write("\n")
print(path)
