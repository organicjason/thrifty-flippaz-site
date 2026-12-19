# Guide completion evidence

One JSON record per guide. A new or rewritten guide cannot pass Site check until its record is `review_ready` or `live_verified`.

`review_ready` means the exact query and Search Console baseline are recorded; the current top three organic results were opened and translated into measurable requirements; every requirement is met with evidence; every identification section has an example image; copy review passed; and 390px/1280px screenshots are linked.

`live_verified` additionally means the merged guide reached its production URL and a later real scheduled check passed. A successful build or preview is not live verification.

Draft records preserve real evidence without pretending unfinished work is ready. Missing numbers stay missing in a draft; never invent them.

## Photo additions to published guides

The daily guide photo search covers the full inventory. See the [review procedure](../../scripts/guide_images/README.md). The ten-guide research queue is additional work. The number of search results does not measure publication.

Site check compares the PR with the production base. Existing Markdown may receive standalone figures. An empty identification check in a published JSON guide may receive one example. Only local WebPs with matching dimensions and Wikimedia Commons public domain, CC0, CC BY or CC BY-SA credit qualify. Preserve attribution and the source license. Visually verify the source, placement, caption and credit at 390 and 1280 px. Existing articles, previous figures, comparison pairs and benchmark records stay protected. A photo addition grants no full-guide completion credit.

## Improvement flow

1. The scheduled workflow selects the next unfinished guide, creating its draft evidence record when needed.
2. It collects the exact page-query Search Console baseline and opens current organic ranks 1–3. A fresh guide automatically adopts its highest-impression Search Console query.
3. A bounded research worker translates that evidence into measurable competitor requirements and explicit one- or two-photo targets for every section.
4. A separate bounded worker revises only the guide JSON. Licensed candidates are then searched, visually scored by an open-source model, tagged for comparisons, and applied automatically.
5. Deterministic schema, wording, link, source, image, license, build, and 390/1280 screenshot checks run before a separate adversarial evidence review.
6. Every stage writes a run receipt. `guide_finalize.mjs` alone promotes a complete record to `review_ready`; missing evidence leaves it draft. Production and the next Search Console cycle remain later receipts.
7. `guide_system_gate.mjs` refuses to certify the creation system until two distinct guides complete the whole automatic path with distinct research runs and zero manual steps.

Required planning fields are `searcherQuestion`, `readerCan`, `searchConsoleBaseline.searchType`, rich `topOrganicResults` ranks 1–3, `competitorRequirements`, and `sectionRequirements.photoTargets`. Missing evidence remains explicit and blocks later stages.
