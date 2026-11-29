> **Updated 2026-11-29 — read AGENTS.md §0 first.** Hosting is Cloudflare Pages (not Netlify;
> ignore the Netlify/zip steps below). The 2026-11-25 "do not automate takedowns" scope is
> superseded by the goal of full sold sync across channels; this alert flow is the fallback
> until eBay write access and the Marketplace job exist. eBay sale emails go to the
> organicjason Gmail — the Apps Script must read that inbox (or forward to it).

# Thrifty Flippaz — sold-status automation

Free, website-only. When an item sells on eBay, the site updates itself.
When it sells locally for cash, one tap on your phone does the same.
Nothing here touches eBay or Marketplace listings.

## Scope decision (Jay, 2026-11-25)

**Automate:** website updates + a cleanup alert.
**Do NOT automate:** taking down other listings. When a one-off item sells,
you get ONE alert with the item name, where it sold, and links to any other
listings still live. You close those from your phone and tap confirm in the
Mark Sold app. Only then is the cleanup task complete.

## How it works

```
eBay sale email ──► Gmail label TF-eBay-Sold ──► Google Apps Script (every 15 min)
                                                        │ parse + match by eBay item ID
                                                        ▼
                                              GitHub: src/data/sold-overrides.json
                                              (one commit per run, skipped if nothing changed)
                                                        │ push
                                                        ▼
                                              Netlify rebuilds + deploys (~1 min)
                                                        │
                                              Script checks the LIVE item page:
                                              shows Sold + no buy buttons?
                                              yes → done · no after 30 min → alert + review
```

Local cash sale: open the private Mark Sold web app on your phone, tap the
item, confirm. It commits the same override file, so the same deploy and
the same live-page check run.

## The inventory mechanism (built, tested locally 2026-11-25)

- Products live in `src/content/products/*.md`. Each has `status:
  "available" | "sold"` and an eBay item number in `listingUrl` / `ebayUrl`.
- `src/data/sold-overrides.json` is keyed by eBay item ID (or by slug for
  the 3 Marketplace-only items). The automation only ever writes this file.
- `src/lib/inventory.ts` merges the override at build time. Homepage,
  `/shop`, and the product page all read the *effective* status.
- A sold item: leaves the homepage shop grid and `/shop`; its detail page
  keeps its URL and photos, shows **Sold**, and hides every purchase button
  (buy box + OfferBox). Verified locally with a test override on the Brasil
  tee and reverted.
- A stale import can never reopen a sold item: imports write product files,
  the override file is separate and always wins.

## Starting inventory — reconciled 2026-11-25

Site catalog (198 pages) vs the eBay active pull from 2026-11-25 morning
(194 active listings) vs local sales records:

- **Already sold: 1 — the Ute Mountain pottery vase.** Sold on Marketplace
  Sat Nov 21 for $85 to Nathan Podshadley, but the site still shows it
  Available AND its eBay listing (257817899117) is still active. This is
  the live double-sale risk. Close the eBay listing and mark the site sold
  — the Mark Sold app does the site half in one tap.
- **Unmatched: 0.** Every active eBay listing has a site page; every site
  page with an eBay ID matches an active listing (194 active + the 1 sold
  coin-club medals page = 195).
- **Needs review: 0** from this reconciliation. (The pull is a day old;
  anything sold since is caught by the live email flow, not by this file.)
- **Shared stock today: none.** No eBay ID appears on more than one page.

**Bundle rule:** if you list a piece on its own and also in a bundle, the
first sale marks ALL offers sold. Until shared stock is tracked properly,
build bundles from pieces reserved for the bundle only.

## One-time setup

### 1. GitHub repo + Netlify link (needed — there is no repo yet)

The site currently deploys by hand-uploading a zip to Netlify Drop. There
is no Git repo and no push-to-deploy. This automation needs one:

1. Create a free private GitHub repo (e.g. `thrifty-flippaz-site`) and push
   this folder to it.
2. In Netlify, open site `jovial-jalebi-3998cb` → Site configuration →
   Build & deploy → Link repository → pick the repo. Build command:
   `npm run build`, publish directory: `dist`. (Same site, same domain,
   same URLs — only the deploy trigger changes.)
3. Verify one push deploys before going live with the script.

### 2. Google Apps Script

1. Go to script.google.com → New project → paste
   `automation/apps-script/Code.gs`.
2. Project Settings → Script Properties, add:
   - `GITHUB_OWNER` — your GitHub username
   - `GITHUB_REPO` — `thrifty-flippaz-site`
   - `GITHUB_TOKEN` — a fine-grained personal access token: **only this
     repo, only Contents read + write**. Nothing else. (GitHub → Settings →
     Developer settings → Personal access tokens → Fine-grained tokens.)
   - `GMAIL_LABEL` — `TF-eBay-Sold`
   - `ALERT_EMAIL` — where cleanup + deploy alerts go (defaults to your
     Google account email)
   - `DRY_RUN` — `true` until the dry run passes, then `false`
   - `CUTOVER_ISO` — set at go-live, e.g. `2026-11-26T00:00:00-08:00`.
     Sale emails dated before this are ignored, so an old order can never
     close an item you relisted after the sale.
3. Triggers (clock icon) → Add trigger → `checkSales`, time-driven,
   every 15 minutes.
4. Deploy → New deployment → Web app → Execute as: Me, Who has access:
   Only myself. Save that URL on your phone — that's the Mark Sold app.

### 3. Gmail label + filter (2 minutes, in Gmail settings)

1. Create label `TF-eBay-Sold`.
2. Create a filter: From `ebay.com`, subject contains `sold` — apply label
   `TF-eBay-Sold`. (Tune after the dry run shows what your real sale
   emails look like; the script also skips offers, watchers, shipping
   labels, questions and returns on its own.)

### 4. Permissions you grant, once

- **Google Apps Script:** Gmail read (to find labelled sale mail) + send
  (alerts to yourself only). Granted when you authorize the script.
- **GitHub fine-grained token:** contents read/write on this one repo.
  The token lives in Apps Script Properties, never in the repo or the code.
- **Netlify:** link the repo (your Netlify login, no new service).
- **Muse Gmail connection:** only so Dash can verify the email parser
  against your real order emails during the dry run. The automation itself
  does not use Muse's Gmail connection — it runs under your Google account.

## Verification (before turning it on)

1. **Dry run:** in the script editor, run `dryRunPastSales()` with
   `DRY_RUN=true`. It parses your past labelled sale emails, matches them
   against the site, and logs what it *would* commit — nothing is written.
   Check the log for: matched sales, unmatched orders, multi-quantity
   sales, cancellations, and emails with no exact listing ID (those go to
   review, never a guess from a similar title).
2. **End-to-end test, one item:** flip `DRY_RUN=false`, label one real past
   sale email, let the trigger run (or run `checkSales()` once). Confirm:
   the commit lands in GitHub, Netlify deploys, the public item page shows
   Sold with no buy buttons, and the item is gone from `/shop`.
3. **Duplicate test:** run `checkSales()` again — the same email must not
   commit twice (it is recorded by message ID + order number).
4. **Unmatched test:** label an order email for an item with no site page
   — it must land in the review queue and leave the site alone.

## Latency (real world)

Email arrives → next 15-min tick (0–15 min, ~7 min average) → GitHub
commit → Netlify build ~1 min → live. Typical **5–12 minutes** from sale
to the site showing Sold; worst case ~17 minutes. The live-page check runs
on the following tick and confirms the public page, or alerts you if it
still looks available after 30 minutes.

## Free limits

- Apps Script: time trigger every 15 min = 96 runs/day; UrlFetch 20,000
  calls/day (a run uses ~2–5, plus ~200 only on a run that actually has
  sales, to build the item map). Gmail reads are well inside quota at this
  volume.
- GitHub: 5,000 API requests/hour authenticated. Fine-grained token, one repo.
- Netlify free: 300 build minutes/month. A deploy is ~1 minute; even 5
  sales a day is ~150 minutes/month.
- No paid services, no subscriptions anywhere in this design.

## Where to see errors

- **Apps Script → Executions:** every run, what it scanned, what it
  committed, and any failure. Failed GitHub commits are retried 3×, then
  the messages stay unprocessed so the next run tries again.
- **Mark Sold web app → "Needs your eyes":** unmatched orders, emails
  with no exact listing ID, multi-quantity sales, cancellations, and
  deploy-check failures. Tap "Match & mark sold" to resolve one by hand.
- **Mark Sold web app → "Close other listings":** open cleanup tasks.
  Confirm there once the other listings are closed.
- **Netlify → Deploys:** the build log if a deploy fails.

## Pause / undo

- **Pause:** Apps Script → Triggers → delete the `checkSales` trigger.
  The site stays exactly as it is; nothing else changes. Or set
  `DRY_RUN=true` — the script keeps scanning and logging, but commits nothing.
- **Undo a wrong Sold:** delete that item's line from
  `src/data/sold-overrides.json` (in GitHub, or via the repo) — the next
  deploy puts it back in the shop with its buy buttons. The override file
  is the only place the automation writes, so this is the whole undo.
- **Un-sold after a cancellation:** cancellations are flagged, never
  auto-applied. Confirm the piece is back in stock, then remove its line
  from the override file as above.
- **Turn it off entirely:** delete the trigger + the GitHub token. The
  site keeps working as a normal static site.
