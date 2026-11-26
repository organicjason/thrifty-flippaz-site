# Thrifty Flippaz workbench

Baseline • 2026-11-26 • documentation review branch

**Current priority:** capture one purchase once, fill every supported listing field across eligible channels, then reuse the same factual record for sales, research, discovery and media. Historical acquisitions can enter directly at archive research.

**Progress today:** GitHub private repository read and branch documentation writes verified. Listing standard documented. The sold workflow has a documented local test. An unattended end-to-end production run, credentials for each channel, and a fresh live-site audit still need evidence. Netlify's last supplied banner reported production deploys paused. 

## Sector register

| Sector | Strategy and current evidence | Next acceptance check |
|---|---|---|
| Intake and original photos | One SKU per physical item, condition, ownership, measurements, marks, costs and original photos. Historical Instagram screenshots include duplicates and adjacent post captions. Intake workflow proposed. | Deduplicate two whistle photos into one item, retain both provenance records, distinguish photographed marks from caption claims. |
| Listing completeness and cross-posting | [Channel and category specification](listing-spec.md) covers direct, assisted and conditional platforms. New purchase → photo gaps → eBay listing → dependent channel jobs. | Score one garment and one hard good against native fields. Capture real listing IDs and one consolidated missing-photo request. |
| Inventory, shop and archive | [Inventory workflow](../automation/README.md) describes overrides, local cash sales, Gmail reconciliation and website verification. Production unverified. | Reconcile one item and order without a duplicate; check live buttons, retained URL and outstanding external cleanup. |
| Research and reusable memory | Store question, normalized item, exact AI request/response, source URL/page, claim, confidence, date and contradictions. Private raw records; reviewed facts on site. Proposed. | Repeat a paraphrased ID question with zero model calls; a new photo reopens only the affected claim. |
| Prices, BOLO and Wanted | Separate sold comps from asks, account for fees/shipping and distinguish a ceiling from a buyer commitment. Match supply and recent buyer requests in both directions. | Produce a dated two-sided deal card, conservative buy ceiling and independent availability checks. |
| Where to Hunt and venue directory | Santa Cruz area yard/estate sales, auctions and storage sales; permanent venue profiles, reviews attributed to sources, expiring event records. Proposed. | Confirm one organizer, time and location; expire a canceled event even when the updater misses a run. |
| Hot Deals | Outside listings across accessible local sources; record geographic coverage, freshness, last successful source check and stale fallback. Proposed. | Expire one unavailable listing; distinguish zero results from failed access. |
| Guides, search and visual discovery | [Guide tracker](../tracker-internal.md) reports 31 guides; current live count unverified. Use genuine questions, Search Console, Lens comparisons, original detail photography, citations and stable section links. | Audit one guide for verified sales, citations, image-to-question fit and working deep links. |
| Buying, consignment and pickup | One photo intake with purchase, consign and selective free clearance paths; usable remainders for donation. Current [README](../README.md) excludes buyouts; business direction has changed. | Draft distinct service terms and route one test submission. Owner reviews offers, commitments and pickup arrangements. |
| Website, brand and media | Retain vintage treasure-hunting voice, clear page boundaries, one natural scroll, purposeful buttons, uncluttered reels/video and optional floating world vintage soul radio. Site exists; revisions proposed. | Audit mobile routes and place one reel without scroll traps, redundant offers or obscured navigation. |
| Social conversations and distribution | New accounts may have no inbound messages. Queue starts from inventory and research; external forums provide questions and wanted leads. Link permitted replies to exact brand account/thread; track IG/TikTok media. | Test one channel capability independently; stage reply or reel without inventing audience activity. |
| Connections and measurement | Separate account login from read, write, search, message, webhook and delist capabilities. GitHub and Gmail reads verified in chat; eBay developer account owner-reported. GA4, Search Console, social and production workers unverified. | For each connection log account, scope, runner, last success, output and failure fallback. Store only secret references. |
| Runtime, costs and approvals | Scripts first, free quotas, approved free AI for suitable public tasks, existing owner-reported $85 DeepSeek credit for bounded interpretation. Zero new out-of-pocket spend; no paid cross-listers. | Dry run cache hit, quota exhaustion and expired credentials. Unrelated work continues. |
| Release and handoffs | ChatGPT, Muse and Claude share Git history, bounded orders and one combined website release. Fast feed updates need independent freshness/expiry. | Preview combined release, verify live after deployment, record rollback reference. Archive handoff ZIP to include edited originals/derivatives as appropriate, catalog, evidence, page placements, exceptions and summary. |

## Working queue

| ID | Order | State | Evidence needed to close |
|---|---|---|---|
| W01 | Capture cross-platform listing spec | Documented | [Spec](listing-spec.md); native pilot tracked separately |
| W02 | Map existing page routes, data and business-rule conflicts | Ready | Page-level audit with evidence, proposed consolidation and mobile findings |
| W03 | Score one garment and hard good across eligible channels | Ready | Filled/unknown/inapplicable fields, publication and upfront-fee gates |
| W04 | Test one historical item through research memory | Ready | Cited claims, unchanged repeat retrieval, photo gap, staged revision |
| W05 | Test one sale through inventory and cleanup | Waiting for verified seller/runtime access | Matched IDs, effective stock and public read-back |
| W06 | Test external feeds + overnight controls | Backlog | Expiry, failure isolation and morning report from real unattended run |

## Handoff protocol

1. Read this board, then relevant sources. Claim an ID with worker, date, intended output and acceptance check. Keep at most three active jobs as an initial operating default.
2. Record dependencies and evidence on the same order. Save source pointers, results, unresolved claims, costs and exact next action before pausing. Create a separate decision only when Jason’s input unlocks a specific action.
3. Use states Backlog, Ready, Claimed, Check, Waiting, Ready for release and Verified. Design work may close with a reviewed artifact. A visitor-facing job closes after live verification. Record the reviewer and date.
4. Each handoff updates the sector row, job and dated log in the same change. Record changes to standing decisions with reason and date; surface conflicts before altering business terms. Group checked site changes into one release manifest.
5. Morning view should count jobs by state, stale sources, decisions needed, verified outputs, cache reuse, credit used and out-of-pocket spend. Report unknown until measured. This baseline is manually maintained; automation is future work.

## Dated log

2026-11-26 — Established initial workbench baseline from owner directions, existing guide tracker and inventory documentation. Catalog scope and listing protocol captured. No production pilot or scheduled worker claimed.
