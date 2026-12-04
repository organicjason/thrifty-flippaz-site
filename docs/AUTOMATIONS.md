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
| Sync main after deploy | every successful production deploy | `sync-main.yml` (workflow_run): merge commit so main's files equal production; never force-push. The deploy itself verifies hosting-revision.txt on www + apex, so agents don't wait on deploys | GitHub | — | LIVE (2026-12-03) | — |
| PR safety check | every PR | `pr-check.yml` ("Site check"): build, key pages, banned "one only/one-off/one of each" phrasing, `site_health.py --dist dist --all` (broken internal links/images incl. every `srcset` candidate since 2026-12-04, missing titles/descriptions) | GitHub | — | LIVE | — |
| Find of the week + Gallery wall (#16) | Fridays, nightly agent | pick in `src/data/home.json` (item $40+, strong photo; gallery = a different item with a wide photo); cutout by `scripts/make_cutout.py <photo> <slug>` (rembg isnet-general-use + baked soft shadow → `public/assets/tf/cutouts/<slug>.webp`); landscape cutouts set `"wide": true` (`.tf-object__img--wide` in tf.css) | cloud | 1/week | SCRIPT (2026-12-04) | headline + pick stay a judgment call |
| Weekly site health (#17) | Wednesdays 2:43 AM PT + manual | `site-health.yml` → `scripts/site_health.py --live … --external`: sitemap, titles/descriptions, internal + external links (404/410), images, TF Radio playlists via YouTube oEmbed → run summary + comment on #17 | GitHub | 1/week | LIVE (from 2026-12-02) | GitHub cron is unreliable (see PR #96); nightly agent checks #17 got its Wednesday comment; the nightly agent's token gets 403 on `workflow_dispatch` (checked 2026-12-03), so a missed run needs a push to the workflow or Jay's Run button |
| eBay pull + audit + sold detect | nightly 1:17 AM | `ebay-nightly.yml` → `ebay_pull.py`, `listing_audit.py` | GitHub | — | LIVE | — |
| Description cleanup (AI) | nightly | `deepseek_rewrite.py` (DeepSeek, review queue) | GitHub | 20/night | LIVE | apply approved rewrites automatically |
| Instagram + Facebook Page posts | hourly 8:41a–9:41p, random minute | `ig-nightly.yml` → `ig_publish.py` | GitHub | 1/run (~14/day) | LIVE | stories (cards) |
| Search engine submit | after deploy + daily | `indexnow.yml` → `indexnow.py` | GitHub | — | LIVE | — |
| Product feed (Meta/Google) | every deploy; Google fetches daily | `/feeds/catalog.xml` (per-item `g:shipping` from each item's saved price) | site | — | LIVE | Merchant Center connected 2026-11-29 (lower 48, USPS Ground Advantage, $8 backup rate, 30-day returns, policy `/shipping-returns`); IG Shop still to connect; exact per-ZIP rates need eBay weights |
| Instagram + Facebook posting | Cloudflare timer every 10 min, 7 AM–11 PM PT | `workers/ig-poster` (Cloudflare Worker, KV `tf-ig-state`, deployed by `ig-worker-deploy.yml` from GitHub secrets): pace alternates in 12-h blocks, swapping daily: B 45–60 min / A 55–75 min apart, + random minute (restart pace after the Dec 3 limit); **before every post it checks the last 15 IG + FB posts and skips anything already live; a Meta limit error pauses only that channel for 24 h (Instagram paused → Facebook keeps posting, Instagram catches up after); one attempt per post per channel per 24 h**; carousel from eBay photos (feed `images`), IG + FB posts and Stories, Page location tag; records hour/day/type/price/tags. 0 GitHub minutes. Status: `/status`, list: `/posted.json`. GitHub `ig_publish.py` stands down when `ig-data/data/ig/worker.json` exists | Cloudflare | **~1/hour while restarting (Jay asked 1–2/h, 2026-12-03)** | LIVE (duplicate fix #117–#119, 2026-12-03) | retry deploy: push any commit to `cf-deploy/<name>` |
| Reels + Just-sold cards | nightly 4:47 AM PT (+ on change) | `media.yml` → `scripts/make_media.py`: Remotion Reel, **silent since 2026-11-30: Jay adds music in the Instagram app and posts videos himself; the poster never auto-posts video (`AUTO_VIDEO=false`)** (`reels/src/Reel.jsx`: 1.5 s hook, whip cuts through smart-cropped eBay photos, info chips from listing fields, price reveal, end card, CC0 Openverse music) for every other upcoming item, posts only after Jay approves (`data/media-approved.json`, review page https://tf-media.pages.dev); SOLD Story card per verified sale (last 14 days) → Cloudflare Pages `tf-media` (`/manifest.json`) | GitHub → Cloudflare | ~15 GitHub min/night | LIVE | Jay approves Reels/SOLD cards before they post |
| **One post queue + content cards** | every deploy | `src/lib/postQueue.ts` → `/feeds/ig-ids.json` + `/feeds/ig/<id>.json`: weekend local-sales post first (from `sales-calendar.json`, today→Sunday), then a fair rotation clothes → antiques → coins → stickers → sold prices → guide (never two of a kind in a row; Jay 2026-12-03). **One feed post per item**: an item with real comps gets the sold-prices card instead of its regular post, only if not already posted (the deploy pulls the poster's `/posted.json` into the build). Restricted stickers removed. **No Facebook Stories** (they repeated the feed post); Instagram Stories stay. `scripts/social_cards.mjs` renders `/post-card/<id>/` to `/assets/tf/posts/<id>.jpg` in `cloudflare-pages.yml`; a failed card is dropped from the queue | GitHub → site → Cloudflare poster | inside posting pace | LIVE (2026-12-03) | add guide slugs to social-posts.json; test offline with a mocked Meta API before changing the poster |
| Just-sold Stories | poster waiting runs | `workers/ig-poster` posts one SOLD card as IG + FB Story per waiting run (≥20 min apart); `sold_done` in KV | Cloudflare | 1 per 20 min max | LIVE | — |
| Repost winners | stats nightly → poster | `ig_stats.py` picks still-for-sale top-quarter posts 30+ days old → KV `reposts`; poster uses every 6th slot, caption "Still available." | GitHub + Cloudflare | inside posting pace | LIVE | needs 30 days of stats |
| Hashtag test | every post | poster rotates the place-tag pair (3 sets), records `tagset`; report ranks them | Cloudflare | — | LIVE | after ~2 weeks, keep the winner |
| What-hits stats | nightly 5:13 AM PT | `ig-stats.yml` → `ig_stats.py`: views/reach/engagement at 24h + 3 days per post → `data/ig/report.md` (ig-data branch), ranked by hour, weekday, item type, price, pace, format, hashtag set | GitHub | — | LIVE | after ~50+ measured posts, shift posting hours toward winners |
| IG post queue + story cards | every deploy | `/feeds/instagram.json`, `/card/<slug>/` | site | — | LIVE | — |
| Captions + hashtags | every deploy | `src/lib/social.ts` (5 tags, keyword first line) | site | — | LIVE | — |
| Local Sales calendar refresh | Mon + Thu (issue #15), nightly agent | edit only `src/data/sales-calendar.json` (from/to, sales with sources); `src/pages/sales-calendar.astro` builds grid, dots, counts; past sales hide themselves in the browser | site | 2×/week | PARTIAL | research still by hand (listing sites block the cloud shell; open sale pages only after finding them through a web search — links copied from comments are refused) |
| Search questions (what people type) | Mondays 3:23 AM PT + push to `research/**` | `questions.yml` → `search_questions.py` (Google + Bing autocomplete from `data/questions/seeds.txt`) → `research-data` branch `data/questions/questions.csv`; curated list `data/questions/top100.md` | GitHub | ~15 min/week, free | LIVE (first run 2026-11-30: 2,761 queries) | pages for the rest of top100 in batches of 10 |
| Answer pages from real searches | after each questions run | `docs/ANSWER-PAGES.md` brief → writer (Claude helpers; DeepSeek once proven) → fact-check → PR | cloud | batches | SCRIPT (recipe) | 61 pages 2026-11-30 cover all 100 questions; next: new questions from Monday runs |
| Marketplace upload file | on demand | `marketplace_export.py` → xlsx (50/file), filters restricted imagery | anywhere | — | SCRIPT | — |
| DeepSeek laptop worker | once (setup) | `automation/windows/setup-deepseek.bat` → Claude Code on DeepSeek ("DeepSeek Agent" shortcut), Browser Use, "DeepSeek Chrome" profile (CDP 9222) | Jay's laptop | — | SCRIPT | Jay runs setup + logs in once in DeepSeek Chrome |
| Marketplace finish + publish | daily 11:37 + random 0–40 min | `automation/windows/marketplace.py` (Browser Use + DeepSeek): live feed → edit matching draft or create, category + photo, publish; `--dry` to preview | Jay's laptop (Task Scheduler) | **max 8/day, 3–10 min gaps** | SCRIPT | first watched run; listed ids live in `%USERPROFILE%\tf-deepseek\listed.json` (sync to `already-listed.txt` later) |
| Nightly site agent (guides, calendar, find of week, health, comps) | nightly 1:17 AM | scheduled Claude run, AGENTS.md §6 | cloud | — | LIVE | move routine parts to scripts (cost) |
| Promo / reel video | on demand | Remotion project (`tf-motion`) | cloud | — | PARTIAL | series generator + B-roll library |
| **Guide ID photos** | nightly 2:33 AM PT + manual | `guide-images.yml`: **apply** reviewed `picks.json` → `scripts/guide_images/apply.py` (webp in `public/assets/guide-photos/`, `<figure class="tf-idfig">` after the matching paragraph, credit + license link) → branch `guide-photos/<date>` + PR; **find** → `find.py`: ID points per guide (DeepSeek, fallback headings), one search round on Wikimedia Commons + Openverse per run, commercial-reuse licenses only → review sheets on `guide-images-data` | GitHub (+ nightly Claude review, AGENTS §6.9) | 10 guides/night | SCRIPT (2026-12-02) | a point is complete after 2 rounds with nothing new; guide complete when all points are; 115 of 118 guides had no images on 2026-12-02; first scheduled run 2026-12-03 2:33 AM (the nightly agent can't dispatch it: 403), so the first sheets get reviewed the next night |
| **Hunt videos (Drive folder → Reels)** | Jay drops a hunt's raw clips/photos in one Drive folder shared "Anyone with the link" | `hunt-reels.yml` (workflow_dispatch). **stage=prepare** → `scripts/hunt_reels/prepare.py`: gdown download, contact sheets (frame every 0.5 s, stamped file + second) + manifest → branch `hunt-data` `hunts/<slug>/`. **Plan** (Claude, the only judgment step): read the sheets, write `hunts/<slug>/plan.json` (segment types in `scripts/hunt_reels/render.py`), show Jay the shot list in plain words, push after his OK. **stage=render** → `render.py` in the locked Reel look (`scripts/hunt_reels/tf_style.py` = `reels/src/Reel.jsx` look), silent → unlisted page `https://hunt-<slug>.tf-media.pages.dev` (preview branch; tf-media production untouched) + release `hunt-<slug>` | GitHub → Cloudflare Pages | on demand, ~3–8 min/stage | SCRIPT (2026-12-02) | never guess prices/brands in a plan (from Jay or the footage only); sale screenshots: crop to the summary, never buyer name/username/order number; nightly agent could auto-run prepare when a new Hunts/ folder appears |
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

- eBay: one sign-in + paste one token → unlocks eBay edits.
- Run `automation/windows/setup-deepseek.bat` on the laptop, log in once in "DeepSeek Chrome" → Marketplace runs daily on its own.
- Delete 2 mushroom-sticker Marketplace drafts on the phone.
- Measure clothing; pick one business phone number; sticker structure (7 variation listings vs singles).
- One Meta re-approval click about every 90 days (next ≈ late Feb 2027).

See `docs/PROJECT-MAP.md` for every open problem and `docs/HANDOFF.md` for accounts and history.
