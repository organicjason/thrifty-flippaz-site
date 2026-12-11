# Guide completion evidence

One JSON record per guide. A changed guide cannot pass Site check until its record is `review_ready` or `live_verified`.

`review_ready` means the exact query and Search Console baseline are recorded; the current top three organic results were opened and translated into measurable requirements; every requirement is met with evidence; every identification section has an example image; copy review passed; and 390px/1280px screenshots are linked.

`live_verified` additionally means the merged guide reached its production URL and a later real scheduled check passed. A successful build or preview is not live verification.

Draft records preserve real evidence without pretending unfinished work is ready. Missing numbers stay missing in a draft; never invent them.

## Improvement flow

1. Record the exact page-query Search Console baseline: date range, search type, clicks, impressions, CTR, and average position.
2. Open the current organic results at ranks 1–3. Record the direct answer, sections, decision method, evidence, visual instruction, failure modes, freshness, usability, commercial pressure, strengths, requirements, and weaknesses.
3. Translate those observations into measurable `competitorRequirements` and one `sectionRequirements` entry for every guide check. Each section declares one or two required photos, whether a side-by-side comparison is required, and what must remain readable at 390 px.
4. Run `npm run guide:improve -- --slug <slug> --out task.md --require-revision-ready`. Exit code 2 means research is incomplete and no model job should run.
5. When the packet reports `Phase: revision`, the manual **Improve one guide** workflow may run. It allows DeepSeek to edit only that guide's data JSON, rejects scope drift, validates the guide, and opens a draft PR.
6. Independent review records the met requirements, copy review, 390 px and 1280 px screenshots, and later real production repeat check. The worker never marks its own output ready.

Required planning fields are `searcherQuestion`, `readerCan`, `searchConsoleBaseline.searchType`, rich `topOrganicResults` ranks 1–3, `competitorRequirements`, and `sectionRequirements`. Missing evidence remains explicit and blocks paid work.
