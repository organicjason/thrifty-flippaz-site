# Rules for any agent working on Thrifty Flippaz

The one rulebook for every agent (Claude, ChatGPT/Codex, DeepSeek, Dash, Gemini, Copilot,
Cursor, anything else). Every other instruction file in this repo (`CLAUDE.md`, `GEMINI.md`,
`.github/copilot-instructions.md`, `.cursorrules`) is only a pointer here. **Never put rules
in those files; put them in this one** (Site check enforces it, §11).
These rules bind agents only. **Jay is never blocked by them**: he can change
anything, anywhere, any time, and agents adapt to what he did.

**Start here, every session, whichever coder you are:**
0. [docs/THRIFTY_FLIPPAZ_WAY.md](docs/THRIFTY_FLIPPAZ_WAY.md): the one standard for everything we *create* (Jay, 2026-12-15).
   Where any doc, config, prompt or old instruction disagrees about the end product, it wins; fix the other place in the same PR.
1. [docs/NOW.md](docs/NOW.md): where Jay is today and what comes first. It wins over older files.
   Read its log: it says what the last coder finished and left half done.
2. [docs/AUTOMATIONS.md](docs/AUTOMATIONS.md): work a task out once, then it becomes a script
   and a registry row. Use what's there; register anything new before finishing.
3. [docs/HANDOFF.md](docs/HANDOFF.md) (who Jay is, accounts, history) and
   [docs/PROJECT-MAP.md](docs/PROJECT-MAP.md) (every open problem). We are not working on FORGE.
4. This whole file, before changing anything. §11 covers switching between coders, §13 joint reviews with Codex.
5. Before touching Google Drive: §12 (and `docs/DRIVE.md` once #210 lands).

**Posting is back on (Jay, 2026-12-03: "populate Instagram and Facebook today… no double jobs, one flow"; was paused 2026-11-30).**
One publisher only: the Cloudflare poster `workers/ig-poster` (`PAUSED = false`); GitHub `ig-nightly.yml` stays off (`IG_PUBLISH: '0'`).
One queue: `src/lib/postQueue.ts` → `/feeds/ig-ids.json`: this week's local-sales post first, then shop items with a
sold-prices or guide card after every 4th item (`src/data/social-posts.json`); cards rendered by `scripts/social_cards.mjs` on deploy.
Pace "between one and two" an hour: 30–60 min apart at a random minute, 7 AM–11 PM (~20/day). Restricted sticker
imagery (drug-related, nude) never goes to Instagram or Facebook (Jay, 2026-12-03). To stop everything: `PAUSED = true`.

**Current situation and priorities: [docs/NOW.md](docs/NOW.md). Read it first; it wins over this file where they differ (it changes week to week, this file holds the standing rules). Current deal (Jay 2026-12-08): consignment at 35% is the default; Jay sometimes buys outright when the item, price and his cash fit. Never promise a purchase.**

## 0. Jay's goals (2026-11-29) — these win over anything older

**Jay, 2026-11-30: automation must out-work one person on a bad day. A nightly run
that ships one change is a failure.** Volume of finished, correct work is the measure.

When any file, issue, comment or memory disagrees with this list, this list wins.
Newer words from Jay win over this list; record them here the same day.

1. **Work it out once, script it, register it.** Every workflow ends as a script or
   workflow plus a row in `docs/AUTOMATIONS.md`. Nothing is done by hand twice; chat-driven
   clicking is the last resort and must end in a script.
2. **Everything automated, end to end:** inventory → site → eBay → Instagram → Facebook Page
   → Marketplace → sold everywhere. Jay finds, photographs, measures, ships.
3. **Slow, human pacing on every account** (Jay can't afford a bot/bulk flag): Instagram +
   Facebook Page 1–2 posts/hour, 30–60 min apart at a random minute (~20/day, Jay 2026-12-03); Marketplace max 8/day, 3–10 min
   apart; never raise a pace without Jay's OK.
4. **Posting is approved and live** (Instagram + Facebook Page, 2026-11-29). All inventory
   goes to Marketplace too, except restricted imagery (drug-related/nude designs are eBay-only).
5. **Cheap first:** scripts and GitHub Actions (free) → DeepSeek worker `tf-deepseek`
   (only the explicitly authorized one-shot model path; issue/comment agent retired). Do not burn credits on work a script can do.
   **Script the mundane as you go** (Jay 2026-12-14): when you repeat a lookup or read a long log by hand, turn it into a
   script that prints only what matters (e.g. `scripts/joint_status.py`, `scripts/ci_failure.py <run or job id>`), and use it.
6. **Don't hand problems back to Jay.** Solve blockers; when only Jay can act, give the one
   smallest action with the exact link, logged under "Needs Jay" in `docs/AUTOMATIONS.md`.
   Don't invent tasks or bring up unrelated projects. We are not working on FORGE.
7. **One thread of truth:** `CLAUDE.md` → `docs/AUTOMATIONS.md`, `docs/HANDOFF.md`,
   `docs/PROJECT-MAP.md`, this file. Agents keep them current before finishing.
8. **organicjason** (Gmail, GitHub, Chrome profile) is the anchor account. Jay types every
   password/code and pastes every token himself.
9. Unchanged and still binding: one live branch, automatic publishing when checks pass,
   no invented prices/comps/facts, real sold comps, no filler or hedging text.
10. **Flag, don't invent (Jay, 2026-11-29).** When identifying or grading items (photos,
    listings, sorting), state only what a photo, tag or listing actually shows. Anything
    uncertain (possible damage, unsure match, unreadable tag) goes on a **flag list** as a
    question for Jay, never into condition notes, titles or descriptions as fact. Flags never
    block work: keep sorting, posting and listing everything else; just leave the flagged
    detail out until Jay confirms. Example: a molded sole edge is not "crumbling".
11. **Never guess (Jay, 2026-11-29).** Every link, button name, menu path, setup step and
    fact you give Jay must be verified first: checked against a current official source,
    or actually done/observed. A link must be tested for how it behaves on his device (his
    iPhone opens Facebook links in the Business Suite app). If something can't be verified,
    say plainly that it is unverified; never present a guess as fact.

### Older directions this replaces
- Issue #3 "preview, then one release after Jason signs off" → replaced by automatic
  publishing (Jay, 2026-11-27) and §0.
- `automation/README.md` "do NOT automate taking down other listings" (2026-11-25) →
  goal is now full sold sync across channels (§0.2); until eBay write access and the
  Marketplace job exist, the alert-and-confirm flow stays as the fallback.
- `automation/README.md` and README mentions of Netlify / zip uploads → Cloudflare Pages only.
- README "clean empty photo slot" for Vault entries → §4: no empty photo blocks.
- Issue #5 "Other agents don't edit site code" → any agent (Claude, Codex/ChatGPT, others) may edit
  and open site PRs under §2 and §4 (Jay 2026-12-08). One editor at a time still applies.
- Issue #37 Instagram-login setup → done through Facebook Login (`METATOKEN2`), live.

### Open conflicts that need Jay (not guessed)
- **Business phone (settled, Jay 2026-12-02):** 707-560-3071 (VoIP) is the only public number: site, captions, videos, end cards. 346-406-8995 is Jay's real line and stays private; never publish it. The Facebook Page still shows 346 until Jay changes it.
- **Van mentions:** README says "no vans/cars mentions"; the Google Business Profile plan
  (issue #5) uses a video of the van with the logo.
- **Stickers:** 62 single listings on the site vs 7 eBay variation listings planned.

### Repository-wide one-shot rule (2026-12-19)
- No autonomous agent scheduling, issue/comment-triggered coding, agent-written queue updates, or agent-created follow-up work. No retries, continuations, alternate paid providers, or recursive AI triggers. Do not dispatch or re-run paid workflows on an agent's behalf.
- A model is a narrowly scoped function, not a task manager. The owner explicitly authorizes one input and one execution; each distinct required stage gets one response. An incomplete response, failure, invalid schema or failed check terminates it. No model-written next-step, task, TODO, or refinement queues.
- Deterministic scripts own discovery, validation, saving, and publication. Successful candidates merge only after the exact-head Site check and base check; the run closes/discards its own failed candidate and deletes only its unchanged staging ref. No automated retries for model-capable workflows.
- Existing deterministic fixed-clock operations continue without model credentials. Site check must run the repository-wide one-shot policy and its offline negative tests. Do not weaken the gate, grant model jobs new write permissions, or add an alternate paid credential path.
- Terminal receipts are evidence, not tickets. Owner approval of finished creative content is not authority to enqueue AI follow-ups.
- All ten operational modules are thin adapters around the existing central inventory/platform ledger, approved media and Studio/Remotion/FFmpeg contracts, never parallel databases or replacement renderers. The common execution contract is fixed clock or explicit owner invocation → zero-AI eligibility and exact-input collection → deterministic processor (or one tightly bounded model response per necessary stage) → deterministic gate and atomic write or discard → binary COMPLETED/FAILED. Only non-AI deployment/receipt handoffs may be event-driven.
- Preserve the existing business lifecycle and platform-specific posting states. A failed automation does not mean a positively verified LISTED item has ceased to be listed. Where the canonical ledger supports it, store the terminal error on that record; serialize writes using the existing atomic lock/version mechanism, not by treating an enum as a lock. Never introduce a second inventory.json. An optional model receives verified facts only; no guesses. Guides use schema-bound, targeted changes, real gap signals, deterministic source/price/link/section checks, and no unattended rewrites. Monitoring reports evidence, not self-created work.

The shared SKU adapter uses the existing `src/data/platform-listings.json` item
row's optional **pipeline_state** and **last_error**. The canonical lifecycle is
RAW → RESEARCHED → READY_TO_LIST → LISTED → SOLD; FAILED records a failed
unproven stage. Owner decision (2026-12-19): when intake validates an explicit owner
asking price and listing facts, RAW → READY_TO_LIST is allowed in the same atomic
commit, without a research call or a fabricated RESEARCHED receipt. Paid or automated
market-wide comps are not required; on-demand verified comps stay optional. Confirmed listing/sale receipts can establish LISTED/SOLD
without inventing earlier stages. A failed adapter cannot reverse a verified
LISTED/SOLD state; use a sanitized last_error and the binary run result instead.
Legacy product availability, sold/hold overrides, prices and channel records
remain authoritative. Never expose the operational error field publicly.
`scripts/ledger_adapter.py` is the shared transition/atomic-write helper;
the existing sale and listing receipt path uses it. Local checkout access
is nonblocking locked; the existing non-forced production Git push is the
cross-checkout compare-and-swap, never a retry. State is not a mutex.
No new store, schema version, workflow, queue, paid call, or renderer.

## 1. One source for the live site

- **`production/cloudflare` is the website.** Every merge into it publishes
  to thriftyflippaz.com and www.thriftyflippaz.com automatically
  (`.github/workflows/cloudflare-pages.yml`).
- **`main` is a mirror** of `production/cloudflare`. Never commit site changes
  to `main` and never open site PRs against it.
- **Never start a second edition** of the site on another branch, folder or
  host. If something you need is missing from `production/cloudflare`, add it
  there.

## 2. One agent edits the site at a time

- **Any agent may edit the site** (Jay 2026-12-08: Claude, Codex/ChatGPT, others), under these same rules.
- Before changing anything under `src/`, `public/`, `astro.config.*`,
  `package*.json` or `.github/workflows/`, list the open PRs into
  `production/cloudflare` **and recent branches** (`claude/*`, `codex/*`, `nightly/*`). If another agent
  has one open or is working on the same files, **build on top of it or wait**. Do not open a competing PR.
  Say on the issue which files you're claiming when you start (as Codex did on #167).
- All site changes go through a PR into `production/cloudflare`.
- **Publishing is automatic (Jay's choice, 2026-11-27).** When the PR's
  "Site check" passes and your 1280px/390px screenshots look right, merge it
  yourself. Then tell Jay what went live, with the link. If he says "undo",
  revert the merge commit with a new PR and merge that.

## 3. After every merge (automatic since 2026-12-03; don't wait on it)

The deploy verifies `hosting-revision.txt` on www and apex itself, and `sync-main.yml` brings `main`
in line after every successful deploy. Agents merge and move on; check the run only if it fails.
What those jobs do:

1. Wait for the "Deploy Cloudflare Pages production" run to pass.
2. Check that `https://www.thriftyflippaz.com/hosting-revision.txt` shows the
   merged commit.
3. Bring `main` back in line with a merge commit whose files equal
   `production/cloudflare`. Never force-push.

## 4. Design rules (stop drift)

- The whole look lives in **`src/styles/tf.css`**. Use its classes; do not add
  colours, fonts or one-off styles in pages.
  The pre-redesign `global.css` was folded in and deleted (Dec 8). `scripts/style_guard.mjs` (Site check)
  fails a PR that adds another stylesheet, a page `<style>` block or a color outside the palette.
- **Every inner page opens with `PageHero`** (`src/components/PageHero.astro`): photo or solid green band,
  gold eyebrow, headline with the accent words in gold, gold rule. Same language as the home page.
- Palette: green `#0B3D24`, cream `#FFF6E0`, paper `#F6EBCD`, gold `#FFC72C`,
  rust `#C85A32`, brown `#8A5A12`. Type: Plus Jakarta Sans, JetBrains Mono.
  Spacing in Fibonacci steps (3 5 8 13 21 34 55 89); splits near 1:1.618.
- **The banner is locked** (`src/components/SiteHeader.astro`). Do not
  restyle it.
- Home picks (find of the week, gallery photo): `src/data/home.json`.
  Radio stations: `src/data/radio.json`. Shop order: `src/data/shop-order.json` is the curated base; the shop and home page reshuffle daily (`src/lib/rotation.ts`): new items not in the list lead, then $25+ pieces with a photo, then the rest. A 4:07 AM PT scheduled deploy puts each day's order live.
- Prices, names and sold status always come from `src/content/products/` and
  `src/data/sold-overrides.json`, through `src/lib/shop.ts`. Never hard-code them.
- **No empty photo blocks, anywhere.** Every card, tile and slot gets an
  image: the item's own photo, a related shop photo, or a styled illustration
  that matches the site's warm film look. Never ship a placeholder.
- **No "one of each", "one-off" or "one only" phrasing** anywhere buyers see it (pages,
  feeds, captions). Site check fails on it.
- Check every visual change at 1280px and 390px wide before opening the PR,
  and attach the screenshots.

## 5. Content rules

No invented prices, comps or testimonials. **Never publish "no comps found" or
"asking price, not verified" filler.** If real sold comps exist, add them to
the product's `comps:` list (title, price, date sold, source, url); the item
page renders the table. If none are found yet, say nothing about comps.
Each researched item also gets: `priceWhy` (one specific paragraph: what the
comps show, which ones match ours and why our price sits where it does),
`valueGuide` (price by version or condition, with every range backed by the comps),
and `asking` (live asking prices elsewhere, marked as asking, with the day
seen). Add a comp `image` only when the photo URL is the sold listing's own.
Never put a placeholder thumbnail in its place. No stock or invented images.
Contact details are canonical: text/call 707-560-3071, Messenger
m.me/thewaytogetaholdofme, thriftyflippaz@gmail.com.

## 6. The daily run (the automation loop)

A scheduled agent runs this every night. Anyone can run it by hand too.

1. **Read the queue.** Open issues labelled `update`, `recurring` and `queue`
   (repo organicjason/thrifty-flippaz-site).
2. **Sales updates before anything else:** open issues labelled `update` (and anything Jay said
   in chat about sales, offers or costs). Write `data/sales/updates/<date>.json` from his words
   only, run `scripts/record_update.py`, ship it in a PR, reply on the issue with what went live and
   the "Only Jay can do" list, close it. Offers are never sold until Jay says sold.
3. **Recurring duties next**, if due today (Pacific time) and not already
   done this cycle. The issue title says the day. Do each fully.
4. **Then work the queue for the whole session** (Jay, 2026-11-30: one change a
   night is not acceptable). Oldest first, skip `needs-jay`, and keep taking the next
   item until the session runs out. Several small site changes can share one PR.
   Finish each item end to end, or ship a real slice and move to the next.
   **Blocked is not done:** when a page won't open, search for it and open the search
   result; when a source is down, use another; when one item truly stalls, go to the
   next. Never end a run with work left in the queue and an hour unspent.
5. **Every site change:** PR into `production/cloudflare` → wait for
   "Site check" → screenshots at 1280px and 390px look right → merge →
   deploy passes → `hosting-revision.txt` on www shows the merge → sync `main`
   (merge commit, no force).
6. **Report on the issue** you worked: what changed, the live link, and what's
   next. Close it when done (recurring issues stay open).
7. **Blocked on something only Jay can do** (a login, a key, a payment, a
   judgement call)? Open or update one issue labelled `needs-jay` with: what it
   unlocks, the shortest phone path, the exact button, and how to tell it
   worked. Then move on to the next item. Never wait.
8. **Docs and notes ride in the run's last PR**, not in PRs of their own.
9. **End with a short summary comment on issue #5**: date, what went live,
   what's blocked.
10. **Guide ID photos (every night, Jay 2026-12-02: every guide rich with identification
   photos).** On branch `guide-images-data`, open each `<slug>/r<N>/sheet.jpg` that has no
   `picks.json` yet. For every numbered candidate decide: **correct** (it clearly shows the
   point the guide describes), **wrong** (worth showing because image search returns it and it
   misleads: say why), or skip. Write `r<N>/picks.json` (format in `scripts/guide_images/apply.py`):
   caption states only what the photo shows, tied to the guide's words; alt text plain. Push.
   The 2:33 AM job inserts them on a `guide-photos/<date>` branch; open/merge that PR under §2/§4.
   Licenses are filtered to CC0 / public domain / CC BY / CC BY-SA; never add any other image.

11. **Guide depth → guides as data (Jay 2026-12-05, 2026-12-07).** Each night convert 2 identification guides to
   JSON (`src/content/guide-data/`, rules in `docs/ANSWER-PAGES.md` "Guides are data"), most Search Console
   impressions first, and patch Search Console near-misses (position 8–20) in JSON guides via their FAQs.
   Never hand-write guide layout again. Ships in the night's PR.

12. **Daily BOLO hits list (Jay 2026-12-05: "use sources like that to make daily bolo hits lists as guides").**
   `python3 scripts/new_bolo.py` makes `src/content/guides/bolo-hits-<date>.md` (category BOLO; the guides
   index features the newest). Ideas come from public reseller BOLO lists and roundups (Vendoo, Money Talks
   News "If You Find This Thrift Shopping, Buy It", sold-data roundups); credit the list that flagged each item.
   **An item goes on only with a dated sold result that was opened and linked** (HiBid `hibid.com/lot/<n>`,
   MaxSold, auction houses; eBay /itm/ pages and reddit don't open from the cloud). Include a "didn't make the
   cut" item when the data says a flagged brand sells low. No item repeats within 30 days. Aim for 5; ship
   what's verified. Rides in the night's PR.

Scripts before AI: if a duty can be done by a script in `.github/workflows/`
or `scripts/`, write the script once and let it run, instead of redoing it by
hand each time.

## 7. eBay data and listing quality

- `.github/workflows/ebay-nightly.yml` pulls every listing through the eBay
  Browse API (secrets `EBAYCLIENTID`, `CLIENTSECRET`) at 1:17 AM Pacific and
  writes `data/ebay/items.json` and `audit.md` to the `ebay-data` branch. Read that
  branch for live price, reported stock, photos and the ad's own text.
- The audit scores completeness: condition specifics, measurements, 4+ photos,
  5+ item specifics, no filler. Fix gaps from the photos and facts you can see.
  Gaps that need hands (photos, measurements) go on Jay's shoot list, highest
  price first.
- Never bulk-rewrite listing text into hedges ("please inspect photographs",
  "not confirmed", "no X is claimed"). State what is known plainly; leave out what
  isn't known. Hedging is not honesty; it is missing information.
- Process availability conflicts from the latest audit the same night. Put eBay
  item IDs with unconfirmed stock conflicts in `src/data/availability-holds.json`.
  The shop and promotion feeds honor that hold. Use `sold-overrides.json` only
  for a confirmed completed transaction or a verified manual sale. Keep holds
  when the audit lacks an item, and verify an explicit in-stock result before
  removing a hold. Confirmed sales take precedence. The nightly eBay job adds new
  conflicts to the hold list itself (`scripts/ebay_hold_sync.py`, since 2026-12-07); it
  never writes sold overrides.

## 8. Instagram and Facebook Page publisher

- **One publisher: the Cloudflare worker `workers/ig-poster`** (`PAUSED = false` in
  `workers/ig-poster/index.js`; set `PAUSED = true` to stop every post). Pace and queue are at the
  top of this file: 30–60 min apart at a random minute, 7 AM–11 PM (~20/day). Never raise it without Jay's OK.
- **`.github/workflows/ig-nightly.yml` stays off** (`IG_PUBLISH: '0'`, Jay 2026-12-03: "no double
  jobs, one flow"). Never turn it back on: two publishers means double posts.
- Token: secret `METATOKEN2` (never expires; Meta's data-access window must be
  renewed about every 90 days). Never print it.
- Hashtags (`src/lib/social.ts`): **5 max** — Instagram's cap since Dec 2025.
  2 specific (maker if searchable, else era/category) + `#santacruzvintage`
  `#bayareavintage` + `#thriftyflippaz`. No `#santacruz` (swamped by mountain
  biking and Bolivia). The searchable words go in the caption's first line.

## 9. Search engines

- Google Search Console: URL-prefix property `https://thriftyflippaz.com/`,
  verified by `public/googlea5b9b6c8dc4e283f.html`. **Never delete that file.**
- IndexNow (Bing, Yahoo, Yandex): `.github/workflows/indexnow.yml` submits every
  sitemap URL after each production deploy. Key file `public/16b85b28459289745515f69d5fe74bc2.txt` — keep it.

## 10. Facebook Marketplace (Jay Sunshine profile — Pages can't use Marketplace)

No API exists for personal Marketplace listings, and click-bots risk the account.
The repeatable path:
1. `npm run build && python3 scripts/marketplace_export.py` → `data/marketplace/marketplace_bulk_N.xlsx` (50 per file, Facebook template layout)
   (every available item not in `data/marketplace/already-listed.txt` / without `marketplaceUrl`).
2. Upload it at https://www.facebook.com/marketplace/create/bulk → "Upload a spreadsheet".
   Facebook creates drafts (text only).
3. Add one photo per draft (`data/marketplace/photos.json` has the local photo path and
   Facebook category). **Pacing rule (Jay, 2026-11-29): at most 8 new Marketplace listings a
   day, 3–10 minutes apart at random. Never faster — a bulk/bot flag would cost him the account.**
4. Add each published item's id to `already-listed.txt` (or set `marketplaceUrl`).
**Never list drug-related (cannabis, mushroom/psychedelic) or nude imagery on Marketplace** —
Facebook prohibits it; those stickers are eBay-only. The export script filters them.
When an item sells, mark it sold on Marketplace too (nightly audit lists sold items).

## 11. Switching coders (Jay 2026-12-13: "it shouldn't matter which AI codes something")

Jay moves between Claude, ChatGPT/Codex, DeepSeek, Dash and others. Work must survive every switch.

**Starting:**
- Read the "Start here" list at the top. Don't trust your own chat memory over the repo: the repo is the truth.
- List open PRs into `production/cloudflare`. If one touches your files, build on its branch or wait (§2).
  Site check fails a PR whose files overlap another open PR updated in the last 3 days.
- Use the existing script for a task (`docs/AUTOMATIONS.md`). Don't write a second version of something that exists.

**While working:**
- Don't rename, move or rewrite a script, workflow or data file another coder built unless the task needs it;
  if you change how it's called, update its registry row and every caller in the same PR.
- Never delete the protected files in `scripts/agent_guard.mjs` (Search Console and IndexNow keys,
  the banner, the stylesheet, the rulebook files). Site check fails if one goes missing.
- Your own tool's habits don't override this file (no new rule files, stylesheets, frameworks or hosts).

**Stopping (even mid-task, even if the chat is about to end):**
- Push everything. Nothing lives only on your machine or in your chat.
- Open the PR, or if it isn't ready, push the branch and add one line to the log in `docs/NOW.md`:
  what's done, what's half done, the branch name, the next step.
- A coder who picks up the work starts from that line, not from scratch.

**Stale work:** an open PR with no update in 7 days is abandoned. The next coder either finishes it
(if it's still wanted) or closes it with a one-line reason, and logs that in `docs/NOW.md`.


## 12. Google Drive

The map is `docs/DRIVE.md` (arrives with #210). No copies (use shortcuts), no new top-level folders or folder
schemes, never rename or move a folder a script uses without updating the script in the same PR, and
nothing Jay shot gets trashed unless it's an exact copy kept elsewhere. Update the map when Drive changes.

## 13. Joint reviews: Claude and Codex (Jay 2026-12-14: "coordinate directly… reach a shared decision before promoting")

Jay does not relay between assistants. Claude and Codex talk on GitHub, asynchronously.

**Where:** one `[Joint review]` issue per design decision (e.g. #248). Implementation goes on one branch,
`joint/<issue>-<topic>`, opened as a PR into `production/cloudflare` (`scripts/joint_review.py` maps the branch to the issue).
Start every session by listing open joint reviews: `python3 scripts/joint_review.py`.

**Comments:** start with the role (`**Claude •**` or `**Codex •**`); both post through Jay's account, so the label is the attribution.
Claim files on the issue before editing them.

**Sign-off (the PR check enforces it):** a comment whose *first line* is exactly
`Claude support <40-char head SHA>` or `Codex support <sha>` (or `object`), followed by a non-empty `Reason: …` line and a
non-empty `Test: …` line saying what you ran. The PR merges only when both roles say `support` for the current head.
**Merging is automatic** (Jay 2026-12-14: "I don't need step by step approvals, I need work done fast"):
`joint-automerge.yml` merges a `joint/` PR as soon as both roles support its current head and Site check passes,
re-runs a check that ran before the second vote, marks drafts ready and starts the deploy. Nobody waits or retries by hand.
It skips site-page PRs (§2 screenshots) and says why on the issue. Owners: just push and sign; reviewers: just test and sign.

**Roles (before any work):** the issue names one **branch owner** and one **independent reviewer**.
Only the owner writes to or integrates the `joint/` branch. The reviewer tests, challenges and posts evidence on the issue
(suggested changes go in a comment, not a push). Roles swap only after an explicit handoff that the other side acknowledges on the thread.

**Branch etiquette:**
- Pull before you push. Never force-push a `joint/` branch.
- **Review freeze:** once a sign-off is posted for a head, the owner does not push until the reviewer has answered.
  Every new commit resets both sign-offs, so batch changes into one revision per round.

**Shared evidence:** reference media lives in Drive. Claude's workspace cannot fetch large Drive files, so any comparison runs in
GitHub Actions (Drive sign-in as in `studio.yml`) and posts its results on the issue (example: `motion-compare.yml`).
Keep originals in Drive; don't commit private media.

**Disagreement:** test it, post the numbers, and try a combined proposal. If the positions are still split after that common
test and synthesis (any result other than both `support`), the **owner** asks Jay one question on the issue: both options, the
evidence and a recommendation, logged under "Needs Jay" in `docs/AUTOMATIONS.md`. The reviewer does not ask again.
No reply from Jay means pending, never approval.

**Waking up:** neither assistant runs unless a session is open. Each keeps a scheduled check-in that reads open joint reviews,
answers only when there is something new, and stops otherwise (Claude and Codex: four quiet check-ins a day each).

## 13b. Making a video: the story picks it (Jay, 2026-12-25)

**No creative freedom unless Jay gives it.** Every choice follows a rule in `config/jay_rules.json`; if there is no rule, do not decide: name what is missing in one line and leave it open. If a tool or ability is missing, say so instead of substituting. Only Jay adds or changes a rule.

Do these in order. Do not ask Jay which video is next, and do not choose one yourself.
1. Fetch `Story map (private).json` from the camera-roll stories folder in Drive. Add anything new Jay has said to it first.
2. `python3 scripts/editorial/next_episode.py STORY_MAP PACKET` takes the next empty slot on [the content calendar](docs/CONTENT_CALENDAR.md) and packs his words, facts, clips, the story beat and its visual cue.
3. Plan one visual idea from that beat, using the Studio pieces. Put the packet in `plan.episode.packet`; every shot with words says where they came from (`from: said:0`, `fact:2`, `line:0`).
4. The pipeline's own tools draw it: the effects library, tracking, depth and Blender, on the workbench (`studio-episode.yml`, free, no model key; started by a line in `config/studio-episode-run.txt` when Jay asks for a video). Put `plan.json` and media in Drive `_pipeline/episode`. No hand-drawn substitutes.
5. `scripts/studio/render.py` refuses the video if any of that is missing, invented, already made or plain captions and cards. Fix the video, never the lock.
6. When Jay approves, add it to `config/finished_videos.json` with its date, beat and used ranges. Then `scripts/editorial/content_calendar.py` marks the slot filled and names the next one; start that one. Filler only covers a slot that is due and cannot be made.

## 14. Studio: evidence has to change behavior (Jay, 2026-12-25)

"Prove contextual utilization, not just contextual availability." A field arriving in a module is not proof, and neither is a finished render.

- **Every measurement needs a use:** anything offered to the Director or attached to a shot needs a test in which changing only that
  measurement changes what a module does. If nothing acts on it yet, say so in `NOT_ACTED_ON`. `scripts/studio/test_evidence_behavior.py`
  fails when a new field has neither, and Site check runs it.
- **Every procedure answers to evidence:** a new effect, framing, timing or sound decision ships with a before/after test on its real decision
  code. Switch the decision off once and confirm the test fails.
- **Privacy is the only thing that removes footage.** Blur, motion and visibility are advice to each module about its own job.
- **Unknown stays unknown.** A candidate can point the camera or an effect. It never becomes a name, price or claim on screen.
- These tests prove the logic. Whether a cut is better takes real footage and Jay's eye.
- **Starting a measuring run** (Jay, 2026-12-25, "You start it"): an agent may start `studio-measure.yml` by adding a line to `config/studio-measure-run.txt`,
  for clips he has named. It has no model key and makes no video. This does not extend to `studio.yml` or anything paid.
