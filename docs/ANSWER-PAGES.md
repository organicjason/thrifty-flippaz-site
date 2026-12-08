# Answer pages: the recipe (what Google asks for, checked 2026-11-30)

Google's own rules, from Search Central (sources at the bottom):
- One distinct question per page; title = the searched words; unique title and description per page (the template uses the snippet as the description).
- Answer completely in the first sentence of the snippet; original, first-hand, complete; a clear byline (template adds it).
- No writing to a word count; no near-duplicate pages for the same answer: merge them. Google calls mass near-duplicates "scaled content abuse" and "doorway abuse", however they are made.
- AI drafts are fact-checked by a person before publishing.
- Structured data: Article + BreadcrumbList are added by the template. FAQ rich results stopped showing in Google in 2026 and HowTo in 2023, so no FAQ markup.
- Featured snippets can't be targeted; a clear direct answer is the only lever.

Sources: developers.google.com/search/docs/fundamentals/creating-helpful-content · /essentials/spam-policies · /appearance/title-link · /appearance/snippet · /appearance/featured-snippets · /fundamentals/using-gen-ai-content · /appearance/structured-data/search-gallery · /search/updates

## Writer brief (give this to any writer, human, Claude or DeepSeek)


Repo is checked out at /home/claude/thrifty-flippaz-site (branch site/questions-batch-3). Write ONLY new files in src/content/guides/. Do NOT run git, do NOT edit any other file, do NOT build. Another agent publishes.

## One page per question, as a Markdown file: src/content/guides/<slug>.md
```
---
title: "<the search, written as a natural question/title — keep the searched words, e.g. Are my old Legos worth anything?>"
slug: "<slug made from the title, lowercase, hyphens, no apostrophes>"
category: "Selling"   # or "Identification"
snippet: "<40–70 words. Answers the question completely in the FIRST sentence, then the 1–2 facts that matter most. Stands alone. No hype.>"
jumpPills: false
order: <your assigned numbers, one per page>
---
<body>
```
Escape any double quote inside title/snippet as “ ” or use single curly quotes. Body must NOT repeat the snippet and must NOT include a contact/offer block (the template adds both).

## Body structure (Google-friendly, people-first)
- 3–5 `## ` sections, each heading phrased as a real follow-up question a searcher would type (e.g. "## How do I tell if my Barbie is vintage?").
- Under each: short paragraphs or tight bullet lists, concrete and specific (marks, model numbers, what to look for, what lowers value, what to photograph).
- One practical checklist or numbered steps somewhere.
- Where it genuinely fits, a short local angle: Santa Cruz County, local pickup, meetups at 17th & Brommer (People's Coffee, Live Oak). Don't force it.
- End with `Related: ` and 2–3 links to existing guides as `[Title](/guides/<slug>/)` — ONLY slugs from the list below or slugs in your own batch.
- If you state any fact you looked up (a law, a tax rule, a store's address/hours/what it buys, a maker's dates), end with `## Sources` and list the URLs you actually opened.
- 450–750 words. No filler, no hedging boilerplate, no "in conclusion", no "one of each"/"one-off"/"one only".

## Hard rules (the owner's rules — breaking them means the page is thrown out)
- NEVER invent prices, sold comps, statistics, percentages, store names, addresses, hours or testimonials. No dollar figures at all unless copied from a sold listing/auction result you actually opened, with its date and link. Prefer describing what drives value over numbers.
- Local businesses: name one ONLY if you opened its own website or an official listing that states it buys/consigns that item, and give only what that page says. If you can't verify, describe the type of buyer instead ("coin dealers", "estate sale companies").
- Facts must be ones you're sure of or verified. Uncertain → leave it out.
- Tax/legal pages: cite IRS/official pages you opened, keep it general, add one line "This isn't tax advice; check with a tax professional."
- Thrifty Flippaz facts you MAY use (all true): buys antiques, collectibles, vintage clothes and designer fashion (text a photo to 707-560-3071 to find out if they'll buy it); consignment, said exactly this plainly (Jay, Dec 8): "Thrifty Flippaz sells it for you and keeps 35% when it sells. If it doesn't sell, you owe nothing." Leave the fine print (eBay fee, monthly statement, 90 days) to the Sell page (/sell#consignment); never write gross, proceeds, itemised, commission %, split, comps, sell-through, lotted, or payout math. Sometimes Jay buys outright; never promise a purchase. Free local pickup across Santa Cruz County by arrangement; sells online to buyers all over the country.
- Web research: you can only open a URL after it appears in a WebSearch result. So: WebSearch first, then fetch a result URL. If a fetch is refused, use another result.
- Near-duplicate questions (same answer, different words): write ONE page covering both and say so in your report. Google penalizes mass-produced near-duplicate pages ("scaled content abuse"), so every page must answer something the others don't.

## Your report back (short)
List: file written | question number(s) covered | any facts you couldn't verify and left out | merged duplicates.


## Guides are data, the template is the layout (Jay 2026-12-07) — this replaces writing guide Markdown

**Why:** every writer (AI or person) free-writing Markdown drifted: different headings, sections skipped, endings that wander. Now:

1. **The writer fills one JSON file:** `src/content/guide-data/<slug>.json`, fields only (answer, intro, checks with "what you see / what it means" rows, optional photo pair, callout, results with "shows / do", photos to take, 2–4 FAQs, sources, related slugs). Never a heading, table, list, box or HTML. Model: `how-to-identify-vintage-denim-beyond-levis-lee-wrangler-and-other-brands.json`.
2. **The template renders it:** `src/lib/guideTemplate.ts` owns every heading, table, the verdict ("What your <item> is, and what to do" → Result 1…N), photos list, FAQ, Sources, Related. `src/lib/guides.ts` merges JSON and Markdown guides so URLs, feeds and links don't change.
3. **The build refuses a bad guide:** the schema is strict (unknown or missing fields, 3–7 checks, 3–6 results, 2–4 FAQs, answer 150–320 chars, seoTitle ≤60, seoDescription ≤155). Site check fails, so it can't merge.
4. **The linter refuses bad wording:** `scripts/guide_lint.mjs` (in Site check) fails on layout inside fields, filler/vague phrases ("it is believed", "might be", "perhaps", "reportedly", "not confirmed"…), missing related guides, missing photos, non-https sources, and a guide existing as both .md and .json. Soft words ("usually", "probably") only warn: keep them where the source itself hedges; never overstate certainty to dodge the warning.
5. **Converting a guide:** write the JSON from the existing guide's facts and sources (no new facts unless opened that night), delete the .md in the same PR.
6. **Search Console near-misses:** for a JSON guide at average position 8–20, take the real queries Google shows it for and answer the ones the page doesn't (as FAQs, within the 4-FAQ limit, replacing the weakest). Change nothing else in the file.

Selling and situation guides (no "checks") get their own schema next; until then they stay Markdown under the rules below.

## Guide depth standard (Jay 2026-12-05: "my guides should be this helpful")

Model: https://luxedetect.com/blog/authenticate-oakley-sunglasses-guide. Ours: `/guides/how-to-identify-vintage-levis-the-tag-guide/` (rebuilt 2026-12-05). An identification guide has:

1. **Checks ranked by how much each tells you**, in one table: rank · check · older/real · later/fake · what it proves alone.
2. **One section per main check** with its own "older vs later" (or "real vs fake") table, and photos from the guide-photo pipeline (`picks.json`; "wrong" picks show what misleads).
3. **Callouts**: a blockquote starting `**Worth knowing:**` (gold box) or `**Red flag:**` (rust box). Use for the one trap per check.
4. **What doesn't prove it on its own** (packaging, tags, "Made in USA", wear).
5. **A numbered checklist with a decision rule** ("three or more older answers that agree, and no modern tag…").
6. **When to get a second opinion**, with the exact photos to take.
7. **FAQ** under `## Questions … next` (renders as accordions), **Sources** with the URLs actually opened, Related links.
8. No filler: no in-body contact blocks (the template adds the offer), no "awaiting filing", no empty Vault blocks, no unverified facts.

**Page layout copied from the model guide (Jay 2026-12-07: "emulate the best guides… copy them then design the same way").** The template now renders, automatically: a byline block, "In this guide" contents, a "Checked every point and still not sure?" box right before the verdict/checklist section, the FAQ as accordions, then Sources, then Related cards (built from the `Related:` line), then the offer. What the writer adds:
- **Photo pairs** in every check that has them, side by side like the model's genuine/counterfeit pairs: `<div class="tf-pair">` with two `tf-idfig` figures (no blank line between), each caption starting `<span class="tf-pair__tag">Older</span><br>` / `<span class="tf-pair__tag tf-pair__tag--later">Later</span><br>` (or Real / Fake). Example: the red-tab pair in the Levi's tag guide.
- **Short prose before each table** (what to look at and why), then the table.

**Clarity rules (Jay 2026-12-07: "in the end they still are confusing… it jumps to some situation and it's unclear what we are suggesting"). These override anything above when they conflict:**

- **One path, reader holding the item.** Numbered checks in the order you'd do them ("Check 1: …"), each a "What you see → What it means" table. No source-name chatter in the body ("Heddels notes…"): facts in the tables, sources in the list.
- **Settle contradictions in the row.** An exception goes in the same row ("not on a Wrangler: skip this row"), never as a later callout that undoes the table.
- **The guide ends with a verdict:** "What you have, and what to do", written as stacked results (`### Result 1: <what you have>`, then **Your item shows:** and **What to do:**), not a 3-column table, which is unreadable on a phone. Every reader lands on one row with one clear action (sell as vintage and how to price it / don't touch it, photograph, get it checked / sell as reproduction / get a second opinion). The intro links to it.
- **Then only:** the photos to take, 2–3 FAQs that are direct follow-ups to this exact item, Sources, Related. No tangent FAQs (boxes of mixed items, other item types), no separate "what not to do" section (fold it into the verdict's actions or one FAQ).
- **Short beats complete:** cut any fact that doesn't change a reader's verdict. Model: the vintage denim guide (rebuilt 2026-12-07).

The template adds the "In this guide" contents (4+ sections), the read time, the section labels and phone-scrolling tables.
**Nightly:** rebuild 2 guides a night to this standard, the ones with the most Search Console impressions first (Windsor.ai `searchconsole`, page field), facts only from the guide's existing sources or ones opened that night.
