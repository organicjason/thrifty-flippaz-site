# Thrifty Flippaz handoff for Claude and Codex

Start with [AGENTS.md](../AGENTS.md) and [current work](NOW.md). The shared project history lives in GitHub. Each session reads the open threads, so switching tools does not depend on private chat history.

## Joint decisions

1. For a design question that needs both perspectives, open or reuse one issue titled `[Joint review] <question>`. Link it from [workbench #5](https://github.com/organicjason/thrifty-flippaz-site/issues/5). Record the goal, alternative approaches, constraints, common test and the decision that needs evidence. Run `python3 scripts/joint_review.py` to list open threads. A session must be active to respond.
2. Each assistant reads the proposal and responds in the same thread with its own recommendation, strongest objection, tradeoffs and test. Keep useful parts of either approach. Compare on identical inputs. Record what changed after testing, the remaining disagreement and the reason for the combined choice. If the evidence is inconclusive, try a more discriminating test. Jay decides unresolved preferences.
3. Use one PR into `production/cloudflare` for the chosen change. Prefer a branch named `joint/248-motion` for issue 248, substituting the real issue number and topic. For an existing branch put `Joint review: #248` on a line by itself in the PR description. Ordinary work stays on its existing path.
4. For a linked PR, each assistant posts its own comment on the issue with the actual 40-character PR head SHA. Use the three lines below, changing Codex to Claude where appropriate. Use `object` in place of `support` for a blocking concern.

```text
Codex support <full head SHA>
Reason: <which approach won and why>
Test: <observed comparison with a result or evidence link>
```

5. Run `python3 scripts/joint_review.py <PR-number>` immediately before merge. The latest qualifying position per role for that exact revision controls. A changed head needs fresh reviews. GitHub Site check reads the issue on linked PR runs. Comments alone do not restart CI. After resolving an objection the reviewing agent reruns the check on the same head. Link the final PR and evidence in the decision issue and close it when verified.

Only the repository owner's comments count in this shared account setup. Role labels are self-reported. The script checks the recorded positions and presence of evidence fields. It cannot independently authenticate an AI, judge the evidence, start another session or enforce branch protection. Keep private material out of public threads.

## Resume a Studio edit

Use [the existing Studio workspace](NOW.md#studio). New Studio plans have a `studio` block containing the revision, hashes of the request, director, benchmark, renderer and brand assets, the Drive file ID and SHA-256 for each input, the run and the output checksum. Files with matching names download separately. Do not commit plans or footage. The private plan remains paired with its MP4.

From the repository checkout, with Python, Pillow, fontTools, Brotli and FFmpeg installed, run:

```sh
python3 scripts/studio/workspace.py resume /private/edit.plan.json /private/preview.mp4 --media /private/media
```

Use a fresh output path. With a matching local media directory the replay works offline. Otherwise configure the existing authenticated rclone Drive remote `g:` and omit `--media` to fetch just the used originals by ID. Changed source bytes or a different renderer stop replay. Check out the recorded revision for an exact comparison. Different FFmpeg or font library versions can still change the export checksum. Older plans have no hashes and still use `python3 scripts/studio/render.py PLAN MEDIA OUTPUT` with their original named files.

For workflow maintenance, `stage` and `seal` run in the existing Studio job around the director and renderer. Reopening a plan uses only the renderer. It does not start a paid review, upload a preview or publish a Reel.

## Who and what

- **Jay** (GitHub: organicjason). Runs **Thrifty Flippaz**: vintage resale in Santa Cruz, CA.
  Sells on eBay (seller since ~2012), Facebook Marketplace, the site, and Instagram/Facebook.
  Works out of his van and car. Mostly on his iPhone; sometimes on an HP Windows laptop
  (night shifts with Wi-Fi). In selling mode, not buying.
- **We are NOT working on FORGE.** Old FORGE settings on the laptop (git identity
  "FORGE Agent", FORGE notes) are stale. Ignore them.

## How Jay wants you to work (follow strictly)

- Terse, direct. Do the work; don't hand him steps you can do yourself.
- Say one short line about what you're about to do **before** running commands.
- **Always give the exact link** to any page, and open it in the browser if you can.
- Never invent prices, comps, facts or claims. No filler/hedging text on the site
  ("no comps found", "not verified", "please inspect photos").
- Don't make up tasks or bring up unrelated projects. Finish what he asked.
- **Pace everything slowly** (max ~14 IG/FB posts a day, max 8 Marketplace listings a day,
  random gaps). Jay can't afford a bot/bulk flag.
- Ask before anything public (posting), deleting, money, or creating accounts.
- He types all passwords, 2FA codes and pastes tokens himself. Never print tokens.
- Scripts first, AI second. Automation must run in the cloud (GitHub Actions) free.

## Accounts

| Thing | Detail |
|---|---|
| Google | The **organicjason** Gmail is the anchor for logins and recovery on every account. The **thriftyflippaz** Gmail also exists (the cloud Claude's Gmail connector is on that one). |
| GitHub | `organicjason` · repo `organicjason/thrifty-flippaz-site` (private) |
| Chrome profile | **organicjason** (the old "Blake Blake" profile is retired) |
| Facebook | Personal profile **Jay Sunshine**. Business Page **Thriftyflippaz** (id 1445882415278612, link https://www.facebook.com/1445882415278612; its post permalinks use profile id 122095751415573411; the old note "61597202333236" did not resolve through the Graph API on 2026-12-03), linked to Instagram. **Checked 2026-12-03: 0 followers / 0 likes, and the Page still lists 346-406-8995**; posts are published and public but reach almost no one until the Page has followers. A duplicate Page "Thriftyflippaz " (id 1406530982550778) exists — **parked, Jay said leave it**. |
| Instagram | **@thriftyflippaz** (business, id 17841462711395491) |
| Meta app | "Thriftyflippaz publisher" App ID 2936518273389631, contact email = the organicjason Gmail. Unused 2nd app "Thriftyflippaz publisher 1" (2650197232150767). |
| Hosting | Cloudflare Pages (DNS on Cloudflare: elijah/ullis.ns.cloudflare.com). Netlify is retired. |
| Google Search Console | URL-prefix property `https://thriftyflippaz.com/` under the organicjason Google account, verified 2026-11-29 by `public/googlea5b9b6c8dc4e283f.html` (never delete). |

## GitHub secrets (names only)

`METATOKEN2` (Facebook user token, never expires; has instagram_content_publish +
pages_manage_posts; Meta data-access window needs re-approval ~every 90 days, next
≈ late Feb 2027) · `EBAYCLIENTID` · `CLIENTSECRET` (eBay) · `DEEPSEEKAPI2` (works;
`DEEPSEEKAPI` is dead) · `CLOUDFLARE`. Old/unused: METATOKEN, INSTAGRAMAPI2, METAAPPID, SEEKAPI.

## The site

- Astro 5 static site. **Live branch `production/cloudflare`** — every merge deploys.
  `main` is a mirror (sync with a merge commit, never force-push).
- Flow: branch → PR into production/cloudflare → "Site check" passes → merge →
  wait for "Deploy Cloudflare Pages production" → sync main. See AGENTS.md §1–3.
- ~195 items in `src/content/products/*.md`; comps panel (`comps`, `asking`,
  `priceWhy`, `valueGuide`), guides, archive, sell page, shop.
- Feeds: `/feeds/catalog.xml` (Meta/Google product feed), `/feeds/instagram.json`
  (post queue), `/card/<slug>/` story frames, `/post-pack` manual posting page.

## Automations (GitHub Actions)

| Workflow | What | State |
|---|---|---|
| `ebay-nightly.yml` | 1:17 AM PT: eBay Browse API pull → completeness audit → DeepSeek rewrite queue → `ebay-data` branch | live |
| `ig-nightly.yml` ("Instagram publisher") | hourly 8:41 AM–9:41 PM PT, 1 item/run at a random minute (~14/day) → Instagram grid + Facebook Page photo post, same caption (FB gets the real shop link) | **LIVE since 2026-11-29.** Pause with repo variable `IG_PUBLISH=0`. |
| `indexnow.yml` | after each deploy + daily 6:23 AM PT: submits all sitemap URLs to Bing/Yahoo (key file `public/16b85b28459289745515f69d5fe74bc2.txt`) | live, returned 200 |
| `pr-check.yml` | "Site check" on PRs | live |
| DeepSeek worker (tf-deepseek) | label an issue `deepseek` and `.github/workflows/deepseek-agent.yml` runs Aider + DeepSeek (secret `DEEPSEEKAPI2`), builds, and opens a PR for review. Details in `docs/AUTOMATIONS.md`. | live |

Captions (`src/lib/social.ts`): first line `Title — for sale in Santa Cruz, CA — $price`,
full description paragraph, condition, measurements, maker/era/marks, shop link,
pickup/shipping line, **5 hashtags max** (IG cap since Dec 2025): 2 specific +
`#santacruzvintage #bayareavintage #thriftyflippaz`.

## What happened recently (newest first)

- **2026-12-03 (cloud session):** Posting back on through one queue (#111). Instagram answered
  "Application request limit reached / we restrict certain activity" (code 4, subcode 2207051) **but
  published anyway**; the old poster retried every 10 min → duplicate Instagram posts (Jay deleted them).
  Fixed (#117–#119): check live posts before posting, one attempt per 24 h, a limit pauses only that
  channel. Facebook posts were live and public all along; the Page has **0 followers**, so they reach no one.
  Google: Search Console showed 132 pages "Page with redirect" → internal links had no trailing slash (fixed #112);
  business schema (#113). Windsor.ai connected to Search Console (free plan = 1 account). DeepSeek worker
  proven (#115/#116); it can't open PRs until the repo setting "Allow GitHub Actions to create and approve
  pull requests" is on (Jay). main now syncs itself after each deploy (`sync-main.yml`).

- **2026-11-29 (desktop session):** Laptop open items closed out: `ipconfig /flushdns`
  + `nslookup` both default and via 1.1.1.1 now match the correct IPs (104.21.60.95 /
  172.67.195.129), and `curl -I https://thriftyflippaz.com` returns 200 — no DNS/Wi-Fi
  block on this machine. `gh auth login --web` completed, logged in as organicjason.
  Git identity set to name `organicjason`, email `organicjason@gmail.com`. Old FORGE
  git identity/hooks/processes on this laptop removed per the note above.
- **2026-11-29:** Site is live and loads publicly (verified from outside). Google had
  only the homepage indexed; the sitemap page list showed "Couldn't fetch" on Nov 27.
  Fixed: Search Console verified, both sitemaps resubmitted, live test passes (valid
  Product + Merchant listing data), indexing requested for home, shop, sell, guides
  and 4 items. Bing/Yahoo had nothing → IndexNow added (200 OK).
  **Jay's laptop can't open the site in its browsers/console** while public DNS is
  correct (104.21.60.95 / 172.67.195.129) → local DNS cache, or the Wi-Fi blocking
  new domains. Fix on the laptop: `ipconfig /flushdns`, then compare
  `nslookup thriftyflippaz.com` vs `nslookup thriftyflippaz.com 1.1.1.1`.
  His laptop Chrome's address bar also searches through a Yahoo redirect (`hsimp=yhs`),
  likely an extension/hijacker; he asked not to be given cleanup steps for it.
- **2026-11-28 night:** Facebook Page made to match the site (logo profile pic,
  photo-wall cover, bio, Instagram link, "Learn more" button → /shop/).
  pages_manage_posts added to the Meta app; new never-expiring token saved as
  METATOKEN2; dry run confirms "Facebook Page: posting too". Captions now include
  measurements and full specifics. Publisher sped up to ~28/day (all items ≈ 1 week).
- **2026-11-27/28:** Comps panel, eBay API + nightly audit, DeepSeek queue,
  Instagram API connected, promo video (Remotion), damage control after lost logins.

## Open items

- **Waiting on Jay's yes:** turn on posting ("post") · Bing Webmaster account
  ("bing yes") · Google Merchant Center free listings ("merchant yes") ·
  Google Business Profile (issue #25; he runs it as a service-area business from his
  van — confirm before using the 343 Soquel Ave address that's on the FB Page).
- ~~Laptop: DNS fix, `gh auth login`, git identity~~ — done 2026-11-29 (desktop session).
- 35 of 38 clothing items have no measurements (shoot-and-measure list).
- GitHub issues: #42 night-shift damage control, #40 IG Shop + Google listings,
  #37 IG connect (done except go-live), #33 comps for every item, #25 GBP.

## Gotchas

- Cloudflare 403s scripts without a browser-like User-Agent (send one).
- Claude in Chrome can't open `chrome://` pages or claude.ai Settings/Connectors.
- The cloud Claude cannot reach the laptop's shell; the desktop Claude can.
  Report laptop results back to Jay so he can paste them to the cloud session.
