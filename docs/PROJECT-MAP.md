# Thrifty Flippaz — project map (2026-11-29)

## The end result

Jay finds, photographs, measures and ships. Everything else runs by itself:
every item is on the site, eBay, Instagram, the Facebook Page and Marketplace,
priced from real sold comps, found on Google, and marked sold everywhere the
moment it sells. Slow, human-paced posting only (no bot flags).

## Pipeline, stage by stage

| # | Stage | State | Problem | Kind | What closes it |
|---|---|---|---|---|---|
| 1 | **Intake** (new item → site) | Manual, in chat | No automatic path from Jay's photos to a product page. | Build | Drop photos in one Google Drive folder → nightly agent drafts the item page (maker, era, condition from photos) → Jay approves. |
| 2 | **Measurements** | 35 of 38 clothing items missing | Can't be scripted; needs a tape measure. | Jay, physical | Shoot-and-measure list; type numbers into a form/sheet; script writes them in. |
| 3 | **Pricing / comps** | Done for a few items (#33) | eBay's sold-price API is restricted; comps are researched by hand. | Platform limit + build | DeepSeek nightly research queue per item from eBay listing data + saved sold searches; human-checked numbers only. |
| 4 | **Site** | Live, auto-deploy | — | — | Done. |
| 5 | **Google / Bing / Yahoo** | Submitted 11-29 | Indexing takes days–weeks. Google Business Profile and free Shopping listings not set up. | Jay yes | GBP as a Santa Cruz service-area business (#25); Merchant Center pointed at `/feeds/catalog.xml` (#40). |
| 6 | **Instagram + Facebook Page** | LIVE, 1/hr random minute | Meta token data-access needs re-approval ~every 90 days (next ≈ late Feb 2027). Stories/reels not automated; highlights have no API. | Jay, 1 click/quarter | Run warns 21 days ahead. Reels/stories = later phase. |
| 7 | **eBay listings** | Read-only nightly audit | No write access: can't fix titles/prices, end sold items, or create listings. | Jay, one sign-in | eBay user token (sign in at developer.ebay.com, Agree, paste token into GitHub as `EBAYREFRESHTOKEN`), then edit script with dry-run. |
| 8 | **Facebook Marketplace** | 15 listed, 50 drafts loaded, 1 ready | No API for personal listings; photos and category must go in per draft through a browser; Pages can't use Marketplace. | Platform limit | Daily job via Jay's laptop Chrome, max 8/day (AGENTS §10). Needs Jay to ask for the scheduled job directly and the laptop left on with Chrome open. Alternative: his crosslister (Secnd). |
| 9 | **Sold sync** | Partial | Sale on eBay is caught nightly and the site updates; Marketplace listings and Page posts are not marked sold automatically; a Marketplace/in-person sale isn't detected at all. | Build | One "sold" source: `src/data/sold-overrides.json`. Nightly: eBay sold → override; Marketplace sold → same daily browser job marks it; IG queue already skips sold items. Jay marks in-person sales with one text/command. |
| 10 | **Buyer messages** | Jay answers | Messenger/IG DMs not handled. | Decision | Keep human (safest), or saved quick replies for common questions. |
| 11 | **Video / reels** | Promo made once | B-roll series not automated. | Later | After listings are flowing. |

## Accounts / ops loose ends

- Duplicate Facebook Page "Thriftyflippaz " (1406530982550778): parked per Jay.
- Unused Meta app "Thriftyflippaz publisher 1": harmless.
- Gmail connector in cloud Claude is on the thriftyflippaz Gmail, not organicjason (optional).
- Laptop can't open the site (local DNS / Wi-Fi). Site works publicly; ignore unless needed.
- Desktop Claude vs cloud Claude: use one thread; this repo's CLAUDE.md + HANDOFF.md carry context.
- Credits: scripts and GitHub Actions are free; browser work by an agent costs credits, so it's capped (Marketplace 8/day).

## What only Jay can do (everything else is ours)

1. eBay: one sign-in + paste one token (unblocks #7).
2. Say "set up the daily Marketplace job" and leave the laptop on with Chrome (unblocks #8).
3. Yes/no on Google Business Profile + Merchant Center (unblocks #5).
4. Measure clothing (closes #2).
5. One click every ~90 days for Meta (keeps #6 alive).

## Order of work

1. Marketplace daily job (#8) — biggest visible gap (180 items).
2. eBay write access (#7) — fixes listings at the source.
3. Sold sync (#9) — stops selling things twice.
4. Google Business Profile + Merchant Center (#5) — local buyers.
5. Intake (#1) and comps (#3) — so new items flow in without chat.
