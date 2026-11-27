# Thrifty Flippaz strategy and implementation register

Owner review • November 27, 2026

The business has three entrances. A seller can offer a collection, a shopper can buy an item, and a treasure hunter can find a sale, a deal or an answer. The operating strategy is to reuse one verified item record across all three wherever it helps. The workbench coordinates that work; scripts handle repeatable checks. Each row below is scoped narrowly enough to test on one real item, event or decision.

## What the evidence supports today

| Capability | What happened | Decision |
|---|---|---|
| Website and release | Real Astro branch built. Home, Shop, Sell and one item returned content. Netlify project showed its repository was unlinked. Existing storefront still had the older buying message. | Use the private build as the review source. Keep revised phone preview and release open. [Build](https://github.com/organicjason/thrifty-flippaz-site/actions/runs/46072073670) · [Checkpoint](https://github.com/organicjason/thrifty-flippaz-site/issues/5#issuecomment-7228738304) |
| Workbench continuation | Two independent GitHub runs handed off history. A separate worker selected the real roadmap priority. An hourly task is enabled and one on-demand session executed. Scheduled workbench run history returned empty at this review. | Reuse the handoff and queue. An unattended hourly cycle closing a real task remains to be evidenced. [Handoff](https://github.com/organicjason/thrifty-flippaz-site/actions/runs/46070676432) · [Queue selection](https://github.com/organicjason/thrifty-flippaz-site/actions/runs/46071034500) |
| BOLO research | BOLO and clothing study have recorded runs. A separate pilot rejected an expired $439 Singer listing after a live HTTP 410. Its initial sold observation was supplied to the worker. | Stale-offer rejection works for the tested case. Automatic comp discovery, coverage of 25 sources and profitable-deal yield remain open. [Pilot](https://github.com/organicjason/thrifty-flippaz-site/issues/6#issuecomment-7228511945) |
| Inventory and sales | Product pages and archive exist. Apps Script contains email ingestion, manual local sale handling, review and GitHub write paths. The default Gmail label check found no match. | Prove one real sale read-only, match its ID, then replay it. Credentials, installation, trigger and full sync require separate evidence. [Roadmap](https://github.com/organicjason/thrifty-flippaz-site/issues/5) |
| Brand and discovery | Website design, broad buying voice and local discovery sections are approved. Existing guides and a calendar are recorded. | Check the revised buyer journey on a phone before release. Conversion, rankings and traffic gains are unmeasured. [Design](https://github.com/organicjason/thrifty-flippaz-site/issues/3) |

## Reading the register

**Discussed** means the goal or method is recorded. **Specified** means a method or acceptance test is documented. **Investigated** means a relevant source, dependency or existing surface was checked. **Built** means code or an artifact exists. **Tested** applies only to the named path. These are evidence labels, not percentages. Each row also retains the operating map’s Connected / Usable / Done marks: Y = demonstrated, P = partial, ? = unverified, N = milestone open. A working storefront or marketplace account proves only that component. A feasible experiment earns no integration credit until its finish test passes.

## 2. Intake, inventory, and photos

**Desired effect.** One physical item gets one reusable record, from the first photo to its shelf location.

| ID and subcategory | Evidence stage | C / U / D | One repeatable slice | Mark done when |
|---|---|---|---|---|
| IN-01 Photo or dictated intake | Specified | P / ? / N | Take one real item from the Operations Inbox, capture its photos and dictated details, and link the record. | Each entry method creates or updates the right record with a clear next action. |
| IN-02 SKU and duplicate check | Specified | ? / ? / N | Match one incoming item against SKU, lot, platform ID, and available photos. Save a match or create one SKU. | A duplicate submission leaves one canonical item and retains its original history. |
| IN-03 Lot and cost allocation | Specified | ? / ? / N | Take one estate or supplier lot and allocate its cost to individually tracked items. Keep unknown pieces visible. | Item allocations reconcile to recorded lot cost and can be corrected with an audit trail. |
| IN-04 Item facts and missing inputs | Specified | P / ? / N | Capture measurements, label, condition, defects, included items, location, and shipping facts for one SKU. Group gaps once. | A real SKU moves to ready or blocked with each missing fact explicitly identified. |
| IN-05 Original photos and derivatives | Built in part | P / ? / N | Attach originals and produce one accurate crop set with hero, label, condition, and measurement views. | The original and derivative files resolve from the SKU and show the actual item. |
| IN-06 Physical location and packing readiness | Specified | ? / ? / N | Bag or tag one item and link its shelf or hanging location and pack dimensions. | Another operator can find the item from the SKU and verify its recorded location and pack details. |
| IN-07 Listing readiness gate | Specified | ? / ? / N | Run one real item through identity, photos, condition, cost, comps, price floor, and channel checks. | The gate releases a complete item and holds a real incomplete one with a useful reason. |

## 3. Listing, cross-posting, and post-sale operations

**Desired effect.** List once, track every channel, protect margin and prevent selling the same unit twice.

| ID and subcategory | Evidence stage | C / U / D | One repeatable slice | Mark done when |
|---|---|---|---|---|
| LS-01 Verified sold comps | Investigated | P / ? / N | Match one SKU to recent sold examples. Store variant, date, item price, shipping, and direct evidence. Flag hidden offers or missing evidence. | One real price decision can be reproduced from the stored evidence and cost assumptions. |
| LS-02 Master listing and channel variants | Specified | P / ? / N | Draft one reusable listing and one platform-specific variant with correct attributes, photo order, and fulfillment terms. | Reusable draft, channel-specific output, and review status all link to the same SKU. |
| LS-03 eBay developer connection | Investigated | P / ? / N | Verify scoped account access and read back one known listing into the inventory record. | The intended eBay account and source SKU match, with permission and sync evidence. |
| LS-04 Facebook Marketplace | Investigated | ? / ? / N | Test one authorized local listing workflow. Record supported fields, status tracking, and any manual step. | One real listing can be traced from the master record to its verified platform state. |
| LS-05 Craigslist | Discussed | ? / ? / N | Prepare one location-appropriate listing, then verify the supported posting and removal path. | One listing and its retirement are verified through allowed steps. |
| LS-06 OfferUp | Discussed | ? / ? / N | Prepare one photo and field set. Test the authorized listing path and read back its ID or link. | Account workflow and listing state are verified against one SKU. |
| LS-07 Nextdoor | Discussed | ? / ? / N | Check one local selling workflow and the available posting fields and review requirements. | The supported path and manual work are documented against one actual listing. |
| LS-08 Depop | Specified | ? / ? / N | Build one apparel listing variant and photo order, then verify whether posting and order sync are supported. | A real listing state is recorded, with unsupported automation steps marked. |
| LS-09 Poshmark, Vinted, and Grailed | Discussed | ? / ? / N | Test just one platform per slice. Check category fit, required attributes, fees, and permitted publishing and stock updates. | Each platform earns a separate connection and real listing verification before it is enabled. |
| LS-10 Cross-post coordination | Specified | ? / ? / N | Route one SKU to two approved channels. Capture both listing IDs, errors, and availability. | Retrying the workflow leaves one intended listing per channel and records partial failures. |
| LS-11 Pricing floors, offers, and markdowns | Specified | ? / ? / N | Model one item's floor from selling costs and shipping. Test one offer or markdown calculation against it. | A real rule preserves minimum net across the eligible price changes. Apply live changes only within approved settings. |
| LS-12 Sold event and delisting | Built in part | ? / ? / N | Reconcile one sale with every live listing for that SKU. Record timestamps and any manual removal. | Inventory and open purchase paths agree, including after a retry or delayed event. |
| LS-13 Packing, shipping, and pickup | Specified | P / ? / N | Track one authorized order from pack dimensions and label through carrier acceptance or completed pickup. | Actual fulfillment evidence is recorded and the exception queue stays accurate. |
| LS-14 Returns, fees, and payout | Specified | ? / ? / N | Reconcile one order across collected proceeds, payout, packing, shipping, fees, and any return. | Actual cash and net reconcile without counting a label as shipment or reopening a resolved order. |
| LS-15 The Vault and realized results | Built in part | P / ? / N | Take one documented sold item, preserve its page and photos, remove buying actions, and capture realized net. | SKU, sale record, public archive, and accounting evidence agree. |
| LS-16 Bundles, dealer lots, and stock exits | Specified | P / ? / N | Review one aging group and choose single listing, bundle, dealer lot, local clearance, or hold using actual costs. | One approved exit path produces a recorded outcome and updates inventory. |

## 4. Label identification and answer pages

**Desired effect.** Turn real identification questions into searchable, evidenced answers that lead visitors back to the site.

**Destination:** an identification hub where a visitor can submit a tag, browse by brand or label family, and see evidence and uncertainty. Coverage grows with the records. Start with vintage clothing, then apply the method to maker marks, discontinued packaging, model plates, and book editions.

| ID and subcategory | Evidence stage | C / U / D | One repeatable slice | Mark done when |
|---|---|---|---|---|
| QA-01 Question inventory | Investigated | P / ? / N | Collect five actual questions from shop interactions or a research source. Tag intent, locality, and unanswered detail. | Each question maps to an existing answer, a missing answer, or a deliberate exclusion. |
| QA-02 Source intake for labels | Specified | P / ? / N | Use an owned photo set, accessible reference archive, or permitted feed for one maker or label family. Record URL, attribution, date, and reuse rights. | One source batch can be reviewed and reproduced through its recorded access method. |
| QA-03 Extract and normalize label facts | Specified | ? / ? / N | Review up to five distinct labels. Capture brand spelling, transcription, country, fiber, RN or maker ID when present, identifiers, and image provenance. | Each usable record has a stable ID and traceable evidence. Conflicting records stay flagged. |
| QA-04 Date and identify variants | Specified | P / ? / N | For one label, verify era clues and compare a common lookalike. Assign known, probable, or unknown per claim. | One distinction is supported and another operator can explain what establishes it. |
| QA-05 Visual examples and study | Investigated | P / P / N | Use genuine photos to compare two examples and add one quick recognition clue. Stage phone-readable images where authorized. | Images display in the review surface and item identity plus comp evidence are traceable. |
| QA-06 Answer and product-story pages | Built in part | P / Y / N | Add or improve one narrow answer with sourced facts, detail photo if available, and useful related links. | The page is checked in preview for accuracy, mobile readability, and working links. Existing live guides prove the format. |
| QA-07 Identification hub and unknowns | Discussed | ? / ? / N | Connect one completed label family to browse or search. Provide a photo-submission route for uncertain results. | A visitor can find one verified match and understands what to do when there is no supported match. |
| QA-08 Freshness and search feedback | Specified | ? / ? / N | Review one page's evidence or relevant search queries. Fix a weak claim, broken link, or missing useful answer. | Update and reason are logged, with a baseline and later checks for qualified visits or inquiries. |

**Example of compounding:** five sourced label records can yield an era comparison. An era comparison can improve one public guide and supply a study card. The same verified labels become image-based search cues for BOLO. Five observations are five records of coverage, even when they support just one publishable claim. Record source facts in your own words. Preserve attribution, use images with permission, and use authorized APIs, exports, or human review when automated collection is restricted.

## 5. Local discovery website

**Desired effect.** Give local visitors a reliable place to decide where to go this weekend, what to buy and how to sell to you.

| ID and subcategory | Evidence stage | C / U / D | One repeatable slice | Mark done when |
|---|---|---|---|---|
| LC-01 Yard and garage sales | Investigated | P / ? / N | Verify up to three events against direct sources. Normalize date, hours, town, URL, and last check. | Upcoming events have working sources and expired events disappear from upcoming views. |
| LC-02 Estate sales and organizer intake | Investigated | P / P / N | Verify one organizer listing or submitted event. Add one supported reason to go and record event changes. | A real event displays correctly and an organizer correction can be reflected without duplication. |
| LC-03 Auctions and flea-market directory | Discussed | ? / ? / N | Verify one venue, its official schedule, location, terms link, and practical reason to visit. | Venue record resolves and a visitor can reach the current official source. |
| LC-04 Storage auction watch | Discussed | ? / ? / N | Check one live unit or auction catalog. Record visible contents, close, bid, fees, pickup window, and meaningful uncertainty. | A sourced card lets readers evaluate the unit. Mark it promising only when observable evidence and terms support it. |
| LC-05 Hot local marketplace deals | Tested in part | ? / ? / N | Verify up to two public offers. Capture direct link, ask, real item image where authorized, checked time, and matched comps where available. | Public deal cards distinguish third-party availability from shop stock and suppress expired or unverified claims. |
| LC-06 Weekend picks and routing | Investigated | P / ? / N | Assemble one lead sale and two verified quick picks linking to the full calendar. | On a phone, people can see date, place, and source and reach the relevant listings. |
| LC-07 Filters, duplicates, and expiry | Specified | ? / ? / N | Check one event against a cross-post and one expired event against the upcoming view. | Duplicates converge on one event and stale results are removed or archived. |
| LC-08 Organizer and estate sourcing pipeline | Specified | P / ? / N | Identify one organizer or public business contact. Record how they submit sales and how collection or leftover inquiries would route. | Test one authorized submission and preserve source and response history. |
| LC-09 Seller funnel and buying copy | Investigated | P / P / N | Add or check one surface with the approved buying line and Text a Photo action. | The homeowner can complete the phone action and sees current buying terms. |
| LC-10 Home collage and one-release preview | Built in part | P / ? / N | Identify one deploy artifact or source revision, then verify the relevant branch-preview path. | The exact review build opens and affected routes work on a phone before production approval. |
| LC-11 Shop, sold state, and rare-item request | Investigated | Y / P / N | Check one product, one sold archive item, or one rare-item request journey. | Purchase and sold states agree with inventory, and a request reaches a private record. |
| LC-12 Editorial and player | Discussed | ? / ? / N | Make one real haul feature or verify one optional rights-cleared player interaction. | The feature loads, links to relevant items, and stays usable without nested scrolling or disruptive playback. |

## 6. BOLO, deal research, and supply

**Desired effect.** Find overlooked inventory and show which opportunities survive a conservative cost and evidence check.

A **BOLO** is a reusable target record, a **live deal** is an available offer with evidence, and a **public insight** is a publishable identification or sourcing fact. Link them by ID. Private buy ceilings, deal timing, seller contact information, and unverified leads stay in the workbench.

| ID and subcategory | Evidence stage | C / U / D | One repeatable slice | Mark done when |
|---|---|---|---|---|
| BO-01 Source registry | Investigated | Y / P / N | Take one of the 25 research sources, check access and dates, and log a small batch of actual records with the next cursor. | Per-source coverage distinguishes reviewed records, dated-window counts, archive counts, and access shortfalls. |
| BO-02 BOLO target extraction | Specified | P / P / N | Extract up to three exact variants from one batch. Record model or label, aliases, cheap lookalikes, and evidence. | Targets are deduplicated under stable IDs and marked candidate, watch, verified, or retired. |
| BO-03 Sold comps and buy ceilings | Specified | P / ? / N | Validate one variant and calculate one ceiling including shipping, premium, fees, travel, and required margin. | The math is reproducible and unsupported facts remain blank. |
| BO-04 Live sweep and search experiments | Investigated | P / P / N | Open a small batch of actual offers with either generic wording, misspellings, vague mixed lots, wrong category, or closing-soon filters. Compare one variable at a time. | Save unique listings, real photo checks, venue, query, time, and qualified yield. Resume from the next venue or category. |
| BO-05 Five-lane rotation and report | Investigated | Y / P / N | Review one undercovered lane and prepare a phone-readable card only if the offer qualifies. | The run shows distinct checked listings, full and capped profit credit, verified images, sold evidence, and coverage gaps. |
| BO-06 Public BOLO knowledge | Specified | ? / ? / N | Turn one validated, durable identification fact into a sourced public card or guide update. | The published record has useful context and attribution, without exposing the private buying feed. |
| BO-07 Deadstock public records | Specified | P / ? / N | Screen one short batch of business transfers, property or permit changes, or contents-disposition records. Join exact name and address with historical ads or catalogs. | Candidate has a dated evidence trail, next independent check, and deduped stock ID. |
| BO-08 Deadstock buy readiness | Specified | P / ? / N | Verify one lot's era, original stock, sample condition, availability, landed cost, and storage plan. | The lot meets all five checks and can be presented for an authorized buy decision. |
| BO-09 International vintage supply | Investigated | P / ? / N | Compare one supplier or sample against landed cost, grading, quantity, photos, and likely sellable yield. | A sample or traceable offer supports a decision with freight and terms included. |
| BO-10 Books and Amazon FBA | Discussed | P / ? / N | Scan one title or small batch, verify exact edition and demand, and calculate net after prep, inbound, storage, and fees. | A buy/no-buy decision and any actual FBA arrival or sale are recorded separately. |

BOLO rules from the handoff: run live buying before catalog work in a normal run. Cover the five categories, cap qualifying deals at two per category, and document the path toward 25 × 100 research records. Start live coverage around 100 distinct listings across 10 accessible venues when inventory allows and expand if needed. The qualifying floors are $40 conservative estimated net for singles and $200 for lots. The diversified report goal is eight verified opportunities and $2,000 credited net with at most $400 credited per opportunity. Small batches accumulate toward the full run. Missing coverage and profit evidence remain visible.

## 7. Attention, buyers, and distribution

**Desired effect.** Let one set of photographs and facts reach buyers through search, social and private requests.

| ID and subcategory | Evidence stage | C / U / D | One repeatable slice | Mark done when |
|---|---|---|---|---|
| GR-01 Content asset intake | Investigated | P / ? / N | Tag one inventory or research asset with SKU, rights, topic, crop, and source. | An editor can retrieve the original and show where each version is used. |
| GR-02 Daily content mill | Discussed | ? / ? / N | Turn one photograph set or clip into one short with accurate captions and one relevant call to action. | Export passes viewing checks and reuse metadata is saved. |
| GR-03 Instagram, TikTok, and YouTube Shorts | Discussed | P / ? / N | Check a single channel's allowed publishing path and post or prepare one authorized short. | Platform links and actual publication status are recorded per channel. Keep manual steps visible. |
| GR-04 Local editorial loop | Specified | P / ? / N | Turn one verified weekend pick or deal into one post linking to the useful site page. | Current dates, attribution, and links are verified. Record clicks or submissions when available. |
| GR-05 Local SEO and question coverage | Specified | P / ? / N | Group five related search questions and improve one page tied to a real local customer action. | Page answers the query, has working internal links, and has an impression or conversion baseline where available. |
| GR-06 Visual search experiment | Discussed | ? / ? / N | Improve one item page with stable image URLs, detail crops, alt text, and a durable item ID. | Images and item page can be found and measured. Track actual search exposure before making claims. |
| GR-07 Private buyers and rare requests | Discussed | ? / ? / N | Record one buyer's categories, price range, contact permission, or requested item. | A verified match can be routed privately and an owner can trace its status. |
| GR-08 Dealer access and bundles | Discussed | P / ? / N | Draft one dealer lot with quantities, condition, minimum, and recipient criteria. | An authorized buyer can view the lot and the sale or pass is recorded against the same inventory. |

## 8. Workbench, credentials, quality, and capacity

**Desired effect.** Keep people and AI working from the same priorities, evidence and permissions at low cost.

| ID and subcategory | Evidence stage | C / U / D | One repeatable slice | Mark done when |
|---|---|---|---|---|
| WB-01 GitHub issues and decisions | Tested in part | Y / Y / Y | Read the latest issue, claim one slice, and post the result and next cursor. | Issue #3, queue #5, and draft rules PR demonstrate records that can be written and read back. |
| WB-02 Share work across AIs | Specified | P / ? / N | Have one authorized tool pick up one recorded slice, produce evidence, and hand it back without duplicate edits. | Different tools can resume the same record and reproduce the latest decision. |
| WB-03 Permissions and secrets | Specified | P / ? / N | Verify one official connection or narrowly scoped account permission. Record access result and secret reference if needed. | The workflow uses only the access it needs, with no credentials stored in task records. |
| WB-04 Creative continuation script | Built in part | P / P / N | Run one explicitly armed browser session on the existing chat and verify one idle-triggered continuation and manual pause. | Live UI behavior matches the simulated checks. Current safeguards are visible-tab, 45 seconds, and three follow-ups per arming. |
| WB-05 Scheduled jobs and resume state | Tested in part | Y / P / N | Inspect one BOLO, study, or seller-brief run for real outputs, correct resume state, and failure handling. | The particular job saves verified output and resumes safely from a checkpoint. Timed general queue remains paused. |
| WB-06 Reconciliation and status scoreboard | Specified | ? / ? / N | Reconcile one day of listings, conversations, shipping, closed items, and flags against source records. | The displayed tally matches the records and highlights only actionable exceptions. |
| WB-07 Capacity and workspace | Discussed | P / ? / N | Time one real intake-to-shelving batch and note physical bottleneck or avoidable movement. | Processing rate, space, and costs can inform the Sash Mill and staffing decisions. |
| WB-08 Release and rollback | Built in part | P / ? / N | Verify one candidate source revision, preview, or rollback reference without publishing. | Exact preview revision and rollback point are recorded, and production changes follow owner approval. |


## Additional strategies and decisions worth tracking separately

| Strategy | Desired effect and mechanism | Evidence today | Smallest decisive test |
|---|---|---|---|
| Market value card | Show up to ten recent matched sales with dates, item price and shipping, historical average and local vs shipped context. Distinguish asking price from sold price. | Specified. One-off comps exist. The chart and refresh pipeline are open. | Build one card from real matched records. Show sample size, missing shipping and condition differences. |
| Market sentiment and saturation | Track sold price and volume against comparable active supply over time so yesterday’s hot price does not become today’s valuation. | Discussed. Reliable historical supply coverage is unverified. | Compare two dated windows for one variant. Suppress the trend if the samples cannot support it. |
| Search-driven publishing | Use Search Console queries to find questions and GA4 actions to see who continues to a guide, listing or photo submission. | Investigated at roadmap level. Property access and event collection remain unverified. | Trace one query to one landing page and verify one conversion event. |
| Layout experiments | Test whether a market card, infographic or answer format helps a visitor decide faster. | Discussed. No measured lift recorded. | Compare two presentations on one clear action and record traffic and uncertainty. |
| Public deals versus private intelligence | Publish selected deals anyone can pick up with ask, location, transport and conservative costs. Keep supplier leads, private ceilings and contact details internal. | Specified in #6. The negative pilot worked. No qualifying public feed verified. | Verify one currently available listing and a positive net after fees and pickup. Recheck before displaying it. |
| Coverage and yield | Target 25 sources, up to 100 records per source in a 30-day window; rotate five categories and two picks per category. Track uncapped and capped profit so one item cannot carry the report. | Targets and research jobs exist. Full coverage and daily dollar goals are unverified. | Log eligible, inspected, duplicate, expired and qualified counts per source and category for one sweep. |
| Storage auction education | Explain first bid through cleanout, including premium, deposits, deadlines, transport, labor and disposal. Compare with buying individual yard-sale items. | Discussed. Costs depend on venue and unit. | Work one actual auction’s terms into a complete cost example with unknown contents explicitly identified. |
| Estate organizer and probate referrals | Offer free event promotion and a separate route for collection or leftover inquiries. | Proposed. Permission, referral conversion and a repeatable submission route remain open. | Follow one authorized organizer submission from intake to corrected or expired calendar entry. |
| Buying appointments and pause alerts | Give sellers a quick cash-buying route and let them request notice when buying resumes. Keep buying, consignment and dealer terms clear. | Buying copy approved. Availability controls and notifications are ideas. | Test a seller’s request in open and paused buying states. |
| Markdown and offers | Use timed reductions, offer floors and shipping-inclusive margin; daily $10 cuts were one proposed policy. | Discussed. No portfolio-wide price change authorized by this register. | Simulate a full markdown cycle on one SKU and verify it stops at the floor. |
| Browser idle trigger | Tampermonkey watches for the end of a response and a quiet composer. The separate hourly worker can operate independently of the open chat. | Userscript artifact exists. Idle detection and safe operation in the actual browser remain unverified. | Test typing, idle, paused and already-claimed conditions. Confirm exactly one new claim. |
| Curiosity budget | Start with one research slice per four execution slices. Compare reuse, build and hybrid approaches. Change one search variable and preserve negative results. | Method recorded in #6. Rotation across all categories is open. | Run a baseline and an alternative on the same decision; record yield, time, adoption or reopening condition. |
| Shared operator roles and cost | Use GitHub for common memory across ChatGPT, Claude, DeepSeek, Muse and human operators. Prefer scripts for routine tasks; consider paid options after cash flow supports them. | Shared records usable; per-agent access, operating cost and reliable handoff across providers unverified. | A second operator resumes one claimed SKU without repeating its checks or accessing unnecessary secrets. |
| Platform change monitoring | Track verified fee, shipping, listing and policy changes across eBay, Facebook and Depop and translate them into margin or workflow changes. | Weekly brief enabled. No last-run timestamp returned at review. | Trace one official change to an affected pricing assumption or operating rule. |
| Physical capacity and expansion | Intake → photo → measure → bag/SKU → shelf → ship. Track throughput, aging stock, space, processor training and buyer handoff. | Workspace and hiring thresholds discussed. Larger retail store and fixed bale lifecycle are earlier alternatives. | Time one real batch, locate each SKU, and measure profit and labor before expanding. |

## Implementation order

1. **Review the actual storefront.** Use the existing private PR build, verify a separate phone URL, then walk Home → Shop → item and Home → Sell → Text a Photo. Production approval belongs to Jason.
2. **Close one inventory loop.** Use one real sale to verify the platform ID, SKU, stock change and duplicate replay. This provides the basis for cross-posting and markdowns.
3. **Prove one positive discovery result.** Start with the #6 pilot. Verify one fresh deal, comparable completed sales, availability and all-in cost. Grow to three across two categories before expanding volume.
4. **Measure before scaling.** Connect a search query and a visitor action to a real landing page. Use that evidence to choose the next guide, sale card or visual-search experiment.

Keep the GitHub queue as the live priority list. This register describes capabilities and the evidence needed to change their status. Each recurring job should save a dated result, baseline, blockers and resume point. A run count measures activity; matched SKUs, usable leads, seller inquiries and realized margin measure business outcomes.
