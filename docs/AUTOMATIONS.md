# Automation registry — the core of Thrifty Flippaz

**The rule (Jay, 2026-11-29): we work out a task once, then it becomes a script and
an entry here. Nothing gets done by hand twice.** Every time a workflow is figured out
in a chat, the agent that figured it out must, before finishing:

1. Save the steps as a script in `scripts/` (or a workflow in `.github/workflows/`).
2. Add or update its row below: trigger, script, where it runs, pacing, state, what's left.
3. If a step can't be scripted (platform limit), write the exact reason and the smallest
   human action, and log it under "Needs Jay".

Agents read this file before doing any task. If a task here is marked live, use the
script — don't redo it by hand. If it's not here yet, the task isn't finished until it is.

States: **LIVE** runs on its own · **SCRIPT** works, run on demand · **PARTIAL** · **TODO**

## Registry

| Workflow | Trigger | How it runs | Where | Pacing | State | Left to do |
|---|---|---|---|---|---|---|
| **DeepSeek worker (tf-deepseek)** | issue labelled `deepseek`, or `/deepseek …` comment | `deepseek-agent.yml` → Aider + DeepSeek (`DEEPSEEKAPI2`) → branch `deepseek/issue-N` → build → PR | GitHub | 1 task per issue | LIVE | Claude writes the ticket and reviews the PR; no browser tasks |
| Publish site changes | merge to `production/cloudflare` | `cloudflare-pages.yml` | GitHub | — | LIVE | — |
| PR safety check | every PR | `pr-check.yml` ("Site check") | GitHub | — | LIVE | — |
| eBay pull + audit + sold detect | nightly 1:17 AM, started by the Cloudflare timer (GitHub schedule = backup) | `ebay-nightly.yml` → `ebay_pull.py`, `listing_audit.py` | GitHub | — | PARTIAL | last good run 2026-11-29; save-step fix proven in a local replay, not yet in a real run; live once `GH_DISPATCH` is set |
| Description cleanup (AI) | nightly, inside the eBay job | `deepseek_rewrite.py` (DeepSeek, review queue) | GitHub | 20/night | LIVE | apply approved rewrites automatically |
| Instagram + Facebook Page posts | hourly 8:41a–9:41p, random minute | `ig-nightly.yml` → `ig_publish.py` | GitHub | 1/run (~14/day) | LIVE | stories (cards) |
| Search engine submit | after deploy + daily 6:23 AM via the Cloudflare timer | `indexnow.yml` → `indexnow.py` | GitHub | — | LIVE | — |
| Product feed (Meta/Google) | every deploy; Google fetches daily | `/feeds/catalog.xml` (per-item `g:shipping` from each item's saved price) | site | — | LIVE | Merchant Center connected 2026-11-29 (lower 48, USPS Ground Advantage, $8 backup rate, 30-day returns, policy `/shipping-returns`); IG Shop still to connect; exact per-ZIP rates need eBay weights |
| **Daily job starter** | Cloudflare timer, every 10 min, 1–7 AM PT | `workers/ig-poster` `kicks()`: starts `ebay-nightly` 1:17, `media` 4:47, `ig-stats` 5:13, `indexnow` 6:23 (Pacific) via GitHub's workflow-dispatch API, once a day each; skips a job that already ran since its time; retries a failed start next tick. Results on https://tf-ig-poster.thriftyflippaz.workers.dev/status (`kicks`, `github_key`) | Cloudflare | — | PARTIAL | needs `GH_DISPATCH` (Needs Jay); proven in a simulated night, not yet live. Why: GitHub's own schedule fired 4 timed runs in 2 days (2026-11-28..30) |
| Instagram + Facebook posting | Cloudflare timer every 10 min, 7 AM–11 PM PT | `workers/ig-poster` (Cloudflare Worker, KV `tf-ig-state`, deployed by `ig-worker-deploy.yml` from GitHub secrets): pace alternates in 12-h blocks, swapping daily: B 20–30 min / A 30–45 min apart, + random minute; carousel from eBay photos (feed `images`), IG + FB posts and Stories, Page location tag; records hour/day/type/price/tags. 0 GitHub minutes. Status: `/status`, list: `/posted.json`. GitHub `ig_publish.py` stands down when `ig-data/data/ig/worker.json` exists | Cloudflare | **~25–38/day, random minute** | LIVE | retry deploy: push any commit to `cf-deploy/<name>` |
| Reels + Just-sold cards | nightly 4:47 AM PT via the Cloudflare timer (+ on change) | `media.yml` → `scripts/make_media.py`: Remotion Reel (`reels/src/Reel.jsx`: 1.5 s hook, whip cuts through smart-cropped eBay photos, info chips from listing fields, price reveal, end card, CC0 Openverse music) for every other upcoming item, posts only after Jay approves (`data/media-approved.json`, review page https://tf-media.pages.dev); SOLD Story card per verified sale (last 14 days) → Cloudflare Pages `tf-media` (`/manifest.json`) | GitHub → Cloudflare | ~15 GitHub min/night | LIVE | Jay approves Reels/SOLD cards before they post |
| Just-sold Stories | poster waiting runs | `workers/ig-poster` posts one SOLD card as IG + FB Story per waiting run (≥20 min apart); `sold_done` in KV | Cloudflare | 1 per 20 min max | LIVE | — |
| Repost winners | stats nightly → poster | `ig_stats.py` picks still-for-sale top-quarter posts 30+ days old → KV `reposts`; poster uses every 6th slot, caption "Still available." | GitHub + Cloudflare | inside posting pace | LIVE | needs 30 days of stats |
| Hashtag test | every post | poster rotates the place-tag pair (3 sets), records `tagset`; report ranks them | Cloudflare | — | LIVE | after ~2 weeks, keep the winner |
| What-hits stats | nightly 5:13 AM PT, started by the Cloudflare timer | `ig-stats.yml` → `ig_stats.py`: views/reach/engagement at 24h + 3 days per post → `data/ig/report.md` (ig-data branch), ranked by hour, weekday, item type, price, pace, format, hashtag set | GitHub | — | PARTIAL | has never run (GitHub schedule skipped it); live once `GH_DISPATCH` is set; after ~50+ measured posts, shift posting hours toward winners |
| IG post queue + story cards | every deploy | `/feeds/instagram.json`, `/card/<slug>/` | site | — | LIVE | — |
| Captions + hashtags | every deploy | `src/lib/social.ts` (5 tags, keyword first line) | site | — | LIVE | — |
| Local Sales calendar refresh | Mon + Thu (issue #15), nightly agent | edit only `src/data/sales-calendar.json` (from/to, sales with sources); `src/pages/sales-calendar.astro` builds grid, dots, counts; past sales hide themselves in the browser | site | 2×/week | PARTIAL | research still by hand (listing sites block the cloud shell; open sale pages only after finding them through a web search — links copied from comments are refused) |
| Marketplace upload file | on demand | `marketplace_export.py` → xlsx (50/file), filters restricted imagery | anywhere | — | SCRIPT | — |
| DeepSeek laptop worker | once (setup) | `automation/windows/setup-deepseek.bat` → Claude Code on DeepSeek ("DeepSeek Agent" shortcut), Browser Use, "DeepSeek Chrome" profile (CDP 9222) | Jay's laptop | — | SCRIPT | Jay runs setup + logs in once in DeepSeek Chrome |
| Marketplace finish + publish | daily 11:37 + random 0–40 min | `automation/windows/marketplace.py` (Browser Use + DeepSeek): live feed → edit matching draft or create, category + photo, publish; `--dry` to preview | Jay's laptop (Task Scheduler) | **max 8/day, 3–10 min gaps** | SCRIPT | first watched run; listed ids live in `%USERPROFILE%\tf-deepseek\listed.json` (sync to `already-listed.txt` later) |
| Nightly site agent (guides, calendar, find of week, health, comps) | nightly 1:17 AM | scheduled Claude run, AGENTS.md §6 | cloud | — | LIVE | move routine parts to scripts (cost) |
| Promo / reel video | on demand | Remotion project (`tf-motion`) | cloud | — | PARTIAL | series generator + B-roll library |
| eBay edits (titles, prices, end sold, create) | nightly | — | GitHub | dry-run first | TODO | needs eBay user token (Jay) |
| Sold → site (eBay email / Mark Sold app) | eBay sale email, or tap in Mark Sold app | Apps Script → `src/data/sold-overrides.json` on `main` → `sync-from-main.yml` | Google Apps Script + GitHub | every 15 min | PARTIAL | eBay emails land in organicjason Gmail; script must read that inbox — verify it fires |
| Sold sync to other channels | on any sale | — | GitHub + laptop browser | — | TODO | end eBay listing (needs token), mark Marketplace sold (daily job) |
| Price drops (30-day turnover) | nightly | — | GitHub | −10% after 14 days | TODO | — |
| Intake: photos → item page | photos dropped in Drive | — | cloud | — | TODO | — |
| Photo prep (collages, 24-cap, folders) | on intake | — (one-off scripts existed) | cloud | — | TODO | fold into intake |
| Comps research | nightly | — | GitHub (DeepSeek) | 5 items/night | TODO | — |
| eBay bulk CSV from site | on demand | — | anywhere | — | TODO | photos hosted on site |

## How to hand work to DeepSeek (cheap)

Open an issue with a precise task (files, exact change, done-when) and label it `deepseek`.
Good fits: content edits, data/CSV/scripts, comps drafting from given sources, guides drafts,
refactors, docs. Not: browser work, account settings, anything needing secrets typed.
Claude reviews the PR diff and merges (Site check doesn't auto-run on bot PRs; the job builds).

## Needs Jay (smallest possible action)

- GitHub key for the daily job starter (unlocks eBay nightly, Reels/SOLD cards, stats, search submit on a real schedule): create a fine-grained token, only repo `thrifty-flippaz-site`, Actions: write, no expiration, then save it as repo secret `GH_DISPATCH`. Steps in issue labelled `needs-jay`.
- eBay: one sign-in + paste one token → unlocks eBay edits.
- Run `automation/windows/setup-deepseek.bat` on the laptop, log in once in "DeepSeek Chrome" → Marketplace runs daily on its own.
- Delete 2 mushroom-sticker Marketplace drafts on the phone.
- Measure clothing; pick one business phone number; sticker structure (7 variation listings vs singles).
- One Meta re-approval click about every 90 days (next ≈ late Feb 2027).

See `docs/PROJECT-MAP.md` for every open problem and `docs/HANDOFF.md` for accounts and history.
