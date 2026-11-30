#!/usr/bin/env python3
"""Collect real search questions people type, from Google and Bing autocomplete.

Free, no keys. Runs in GitHub Actions (questions.yml). Seeds live in
data/questions/seeds.txt (one per line). Each seed is expanded with question
words and a-z, so we see what people actually type after it.

Output: data/questions/questions.csv (query, seed, source) and questions.md,
deduplicated, question-shaped queries first. Polite pace: 0.7 s between calls.
"""
import csv, json, string, sys, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEEDS = ROOT / "data/questions/seeds.txt"
OUT = ROOT / "data/questions"
QWORDS = ["how", "where", "what", "is", "can", "who", "best", "why", "should"]
UA = {"User-Agent": "Mozilla/5.0 (thriftyflippaz.com question research)"}


def google(q):
    u = "https://suggestqueries.google.com/complete/search?client=firefox&hl=en&gl=us&q=" + urllib.parse.quote(q)
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=15) as r:
        return json.loads(r.read().decode("utf-8", "replace"))[1]


def bing(q):
    u = "https://api.bing.com/osjson.aspx?query=" + urllib.parse.quote(q)
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=15) as r:
        return json.loads(r.read().decode("utf-8", "replace"))[1]


def main():
    seeds = [s.strip() for s in SEEDS.read_text().splitlines() if s.strip() and not s.startswith("#")]
    found = {}
    for seed in seeds:
        variants = [seed] + [f"{w} {seed}" for w in QWORDS] + [f"{seed} {c}" for c in string.ascii_lowercase]
        for i, v in enumerate(variants):
            for name, fn in (("google", google), ("bing", bing)):
                if name == "bing" and i > len(QWORDS):
                    continue  # Bing only for the seed and question-word variants (keeps the run ~15 min)
                try:
                    for s in fn(v):
                        s = s.strip().lower()
                        if s and s not in found:
                            found[s] = (seed, name)
                except Exception as e:  # keep going; one failed call never stops the run
                    print(f"skip {name} {v!r}: {e}", file=sys.stderr)
                time.sleep(0.7)
    qstart = tuple(w + " " for w in QWORDS + ["do", "does", "are", "which", "when"])
    rows = sorted(found.items(), key=lambda kv: (not kv[0].startswith(qstart), kv[1][0], kv[0]))
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "questions.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["query", "seed", "source", "is_question"])
        for q, (seed, src) in rows:
            w.writerow([q, seed, src, q.startswith(qstart)])
    qs = [q for q, _ in rows if q.startswith(qstart)]
    md = [f"# Real search questions ({time.strftime('%Y-%m-%d')})", "",
          f"{len(found)} distinct autocomplete queries from {len(seeds)} seeds; {len(qs)} are phrased as questions.", ""]
    md += [f"- {q}" for q in qs]
    (OUT / "questions.md").write_text("\n".join(md) + "\n")
    print(f"{len(found)} queries, {len(qs)} questions")


if __name__ == "__main__":
    main()
