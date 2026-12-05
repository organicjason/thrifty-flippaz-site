# Thrifty Flippaz — full project map (2026-11-29)

Built from: Jay's memory notes, every open GitHub issue, past chats (Stockroom, Marketplace
tracker, Instagram planning, eBay listing sessions, estate lot, stickers, vinyl, tokens),
AGENTS.md, and what is actually running. Status: ✅ done · 🟡 partial · 🔴 not built · ⛔ platform limit.

## The end result Jay described

One unified system that runs from the cloud, free (scripts first, AI only for judgment),
by rules and triggers — not by Jay steering chats. Jay finds, photographs, measures, ships.
Everything else is automatic: inventory is tracked once; every item is identified and priced
from real sold comps; listed on the site, eBay, Facebook Marketplace, the FB Page and
Instagram (and later TikTok); found on Google and in local search; marketed with human-feeling
reels and story cards; marked sold everywhere the moment it sells; split money tracked;
stock turned over within 30 days. Slow, human pacing on every account. Rules bind agents,
never Jay.

---

## A. Inventory — one source of truth
| | Problem | Status | Fix |
|---|---|---|---|
| A1 | **Four separate inventories**: site product files (195), Stockroom app (SKUs A-/S-/G-, bins, split owner), Marketplace price-tracker page, crossposting CSV. They don't sync. | 🔴 | Make the site repo the single inventory (it already drives every feed). Import Stockroom fields (SKU, bin/location, cost, owner/split) into product files; retire or auto-generate the others from it. |
| A2 | Items logged but **not on the site**: 34 vinyl records (G-001–034, unpriced), 100+ tokens batch, rest of the estate autograph lot (~500 pieces), stickers still uncounted. | 🔴 | Intake pipeline (B1) works through them. |
| A3 | **30-day turnover**: no automatic price drops or "stale" action. (Agreed rule: drop ~10% after 2 weeks unsold.) | 🔴 | Nightly script: age per item → price-drop schedule → updates site + eBay (needs C1) + Marketplace. |
| A4 | **Friend's sticker split** (50/50 after fees, shipping, supplies, tax): tracked only in Stockroom, not tied to sales. | 🟡 | Owner field on items + sales log from eBay/Marketplace sold data → running "owed to friend" total. |
| A5 | Physical locations/bins not on product pages. | 🔴 | Part of A1. |

## B. Intake — new item → listed
| | Problem | Status | Fix |
|---|---|---|---|
| B1 | New items only get in by chatting with Claude. | 🔴 | Drop photos into one Google Drive folder (or text them) → nightly AI identifies maker/model/marks/era from photos (no filler) → drafts product file + listing text → Jay approves. |
| B2 | **Measurements** missing (35 of 38 clothing items). | 🔴 physical | Shoot-and-measure list → Jay types numbers into one sheet/form → script writes them in. |
| B3 | Photos: no-empty-photo-blocks rule; cutouts for Find of the week. | 🟡 | Recurring #16 does cutouts; intake adds photo checks. |
| B4 | Identification accuracy (wrong brand reads, facsimile vs real signatures, reprints vs originals). | 🟡 | Intake prompt checklist + "verify" flag; never publish unverified autograph/brand claims. |

## C. Selling channels
| | Channel | Status | Problem | Fix |
|---|---|---|---|---|
| C1 | **eBay** (store since 2012) | 🟡 read-only | Can't fix titles/prices, end sold items, create listings, set Best Offer auto-accept/decline. ~? site items not on eBay. | One eBay sign-in → user token (Jay) → edit/create scripts with dry run. |
| C2 | **Facebook Marketplace** (Jay Sunshine) | ⛔ no API · 🟡 | 15 listed, 50 drafts loaded, 1 ready. Photos/category per draft; 50-draft cap; must use a browser; mark-sold not synced; group cross-posting manual. | Daily browser job via laptop Chrome, max 8/day (AGENTS §10). Jay must request the scheduled job and keep laptop + Chrome on. Or use his crosslister (Secnd). |
| C3 | **Facebook Page** | ✅ live | — | Posts 1/hr with Instagram. |
| C4 | **Instagram grid** | ✅ live | — | 1 post/hr, random minute, 5 tags. |
| C5 | **Site shop** | ✅ | Comps on only a few items (see D). | — |
| C6 | **Crosslister (Secnd)** | 🔴 | Too time-consuming to learn; format unknown. | Export file from the site in its import format once we know it. |
| C7 | **TikTok** | 🔴 | Only B-roll source today; no posting. | Later, after reels exist. |

## D. Pricing and comps
| | Problem | Status | Fix |
|---|---|---|---|
| D1 | Real **sold** comps on every item (with thumbnails, where the market sells, why our price, value by condition, "others are asking"). | 🟡 few items (#33) | ⛔ eBay sold-data API is restricted → nightly DeepSeek research queue from search results, human-verifiable numbers only, 5 items/night. |
| D2 | Sold vs reprint vs asking confusion in research. | 🟡 | Comps must be dated sold listings; rules in AGENTS §5. |
| D3 | Buy/no-buy math (fees, shipping; >2 lb needs 4× cost). | 🔴 | Small calculator page or script for when Jay is buying again. |

## E. Sold sync / no double-selling
| | Problem | Status | Fix |
|---|---|---|---|
| E1 | Sale on eBay → site updates nightly. | ✅ | — |
| E2 | Sale on Marketplace / in person / Instagram DM → nothing updates. | 🔴 | One sold list (`src/data/sold-overrides.json`); Marketplace job reads "sold" there; Jay marks in-person sales with one text/command. |
| E3 | Sold item still listed elsewhere (eBay, Marketplace, IG queue). | 🟡 | IG queue skips sold ✅; eBay end needs C1; Marketplace mark-sold via C2 job. |
| E4 | Sold archive / "Past Finds" + SOLD-stamped cards for archive highlights. | 🟡 | Site has Past Finds; SOLD cards not built. |

## F. Instagram & video (Jay's full vision)
| | Piece | Status | Problem / Fix |
|---|---|---|---|
| F1 | Grid looks like the sales page | ✅ | Item posts live. |
| F2 | **Stories = rolling reel-style item cards** (mobile item view) | 🟡 | Card pages `/card/<slug>/` exist; story publishing not built → add to publisher (stories API works). |
| F3 | **Highlights = site sections + archive split by category** | ⛔ no API | Daily "tap these into highlight X" list, auto-made highlight covers. Archive category list must be chosen (7 archive pages vs vault categories). |
| F4 | **Reel series** (What's it worth? · Is it rare? · Spot these tags), varied, human not polished, curiosity before reveal | 🔴 | Remotion templates exist (promo built once); needs a series generator fed by items + B-roll. |
| F5 | **B-roll intros** chopped from TikTok, varied but recognizable opener | 🟡 | 41 clips cut once; not organized in Drive; no automatic use. |
| F6 | Material in a Thrifty Flippaz **Google Drive** | 🔴 | Folder structure + sync. |
| F7 | Music on reels ("Funky Stuff") | ⛔ | API-posted reels can't use Instagram's music library; licensed tracks only. |
| F8 | Instagram **Shop** / Commerce catalog from `/feeds/catalog.xml` (#40) | 🔴 | Jay yes; ~10 min setup. |
| F9 | Hashtag/caption method for Google local search | ✅ | 5 tags, keyword first line. |

## G. Discovery & marketing
| | Piece | Status | Fix |
|---|---|---|---|
| G1 | Google / Bing / Yahoo indexing | 🟡 indexed, low reach | Search Console (2026-12-05): impressions began Dec 2, ~250 in 30 days, 5 clicks; sitemap 334 URLs, 0 errors. No searches for the business name yet; only 5 of 200 shop pages seen. Fixed: home title leads with name + Santa Cruz, retitled 11 page-1 guides, guides link to matching shop items. Biggest remaining levers need Jay: Google Business Profile (G2), Merchant Center free listings (G3), Facebook Page followers. |
| G2 | **Google Business Profile** (#25) | 🔴 | Only if Jay genuinely serves customers in person in Santa Cruz County (service-area, hidden address). Phone mismatch to resolve first (see J5). |
| G3 | **Merchant Center** free Shopping listings (#40) | 🔴 | Jay yes; feed already built. |
| G4 | Windsor.ai reporting (#25) | 🔴 | Decide if still wanted. |
| G5 | Guides, 2 a week (#18) | 🟡 recurring | Nightly run. |
| G6 | Local sales calendar Mon/Thu (#15), Find of the week Fri (#16), health check Wed (#17) | 🟡 recurring | Nightly run; verify they actually fire. |

## H. Buying side (sourcing)
| | Piece | Status | Fix |
|---|---|---|---|
| H1 | "Sell to us / text a photo" inbound offers | 🟡 site pages + SMS link | Lead log + reply template; who answers? |
| H2 | BOLO feed pilot (#6) | 🔴 | Research slice. |
| H3 | Estate/yard sale calendar | 🟡 | #15. |
| H4 | Storage lots (e.g. Lodi punk/metal flyers) | parked | Jay is in selling mode. |

## I. The automation system itself (the "workbench")
| | Problem | Status | Fix |
|---|---|---|---|
| I1 | Nightly Claude run (1:17 AM) uses the most expensive model every night. | 🟡 | Move routine work to scripts/DeepSeek; keep Claude for judgment; cheaper model for the run. |
| I2 | Too many agents: cloud Claude, desktop Claude, scheduled run, ChatGPT agent on the site, DeepSeek. Different context, can collide. | 🟡 | One editor at a time (AGENTS §2); CLAUDE.md + HANDOFF.md + this map; tell ChatGPT agent to follow the same files. |
| I3 | Blockers surface one at a time and land on Jay. | 🔴 | This map; every blocker logged as an issue with the exact one action; agents solve, don't hand back. |
| I4 | Browser-only work (Marketplace, Meta/eBay consoles) can't run from the cloud. | ⛔ | Laptop + Chrome as the "browser worker" on a schedule; keep it to the minimum. |
| I5 | Credit burn from chat-driven clicking. | 🟡 | Rule: discover once → script it (Jay's standing rule). |

## J. Accounts, security, ops
| | Problem | Status | Fix |
|---|---|---|---|
| J1 | Recovery/2FA audit on every account → organicjason (#42). | 🔴 | Night-shift checklist. |
| J2 | Facebook ↔ "Continue with Google" login tangle. | 🟡 | #42. |
| J3 | Duplicate FB Page, unused 2nd Meta app. | parked | — |
| J4 | Meta token data-access renew ~every 90 days (≈ late Feb 2027). | 🟡 | Publisher warns 21 days ahead. |
| J5 | **Phone numbers don't match**: GBP plan says 707-560-3071, Facebook Page shows +1 346-406-8995. | 🔴 | Jay picks one; update everywhere. |
| J6 | Laptop: can't open the site (DNS/Wi-Fi), Chrome search hijacked to Yahoo, desktop Claude not linked to this chat, gh not logged in. | 🟡 | Only matters for the laptop browser worker (I4). |
| J7 | Gmail connector on thriftyflippaz Gmail, not organicjason. | optional | — |
| J8 | Shipping labels/payouts/fees not tracked in one place. | 🔴 | Comes with A4 sales log. |

## K. Added after reviewing the rest of Jay's chats
| | Problem | Status | Fix |
|---|---|---|---|
| K1 | **Restricted imagery**: cannabis/mushroom/psychedelic/nude sticker designs are eBay-only (Facebook prohibits them). 13 such items. | 🟡 | Marketplace script filters them ✅. 2 such drafts were uploaded before the filter (Jerry Jaspar Mushroom Peace Fairy, RJ266 Butterfly Mushroom Dolphin) — Facebook's delete didn't take; never publish them, delete from the phone. Also review whether they belong in Instagram/Page posting. |
| K2 | **Stickers sell on eBay as 7 themed multi-variation listings** (with RJ catalog numbers, maker attributions: Jerry Jaspar, Dan Morris/Ripple Junction, ksk, Blue Hair, Buzz, VI, GGL, M. DuBois), but the site lists 62 single stickers. 129 stickers from 15 designs were pending recount/condition. | 🔴 | Decide one structure; site and eBay should match. Volume pricing 2=5%/3=10%/4+=15%, discount cap 25%. |
| K3 | **eBay bulk CSV** needs hosted images — the site now hosts every photo. | 🔴 | Generate eBay File Exchange/Seller Hub CSV from the site (photo URLs from thriftyflippaz.com/assets) once C1 or Seller Hub upload is used. |
| K4 | **Photo pipeline**: eBay 24-photo cap → collages (token sorter `sort_token_photos.ps1`, Barbie 24-photo set), per-listing folders, cover image first, 1600px. | 🟡 one-off scripts | Fold into intake (B1) as one reusable script in the repo. |
| K5 | **Authentication decisions**: estate autographs sold raw (decided); possible Hattie McDaniel and 49ers shirt (Montana/Young) worth JSA LOA ($75–150); Topps pin-ups are facsimile. | 🟡 | Keep an "authenticate before listing" flag on items; never title unverified names. |
| K6 | **Tokens**: 114 tokens → 33 eBay listings (`ebay_listings_final.csv`, item specifics, Group IDs); several need diameters/legibility checks. | 🟡 on site partly | Reconcile with site items; finish open checks. |
| K7 | **Terapeak** (free in eBay Seller Hub) is the real sold-price source. | 🔴 | Use it for comps via Jay's logged-in Chrome (browser step) or eBay Marketplace Insights if ever granted. |
| K8 | **Taxes and money**: 20% tax set-aside example, fees/shipping/supplies before splits, bankroll goal. | 🔴 | Sales log (A4/J8) with set-aside column. |
| K9 | **Best Offer rules / auctions**: auto-accept/decline thresholds, BIN vs 7-day auction choices, 10% drop after 2 weeks. | 🔴 | Part of eBay write scripts (C1) + price-drop job (A3). |
| K10 | **Old trackers** (Marketplace price tracker artifact, Stockroom) hold data not in the repo. | 🔴 | Export both into the repo inventory (A1). |

---

## What only Jay can do
1. eBay sign-in + paste one token (C1).
2. Ask for the daily Marketplace job; keep laptop + Chrome on (C2).
3. Measure clothing (B2).
4. Pick the business phone number (J5).
5. Yes/no: Google Business Profile, Merchant Center, Instagram Shop (G2, G3, F8).
6. Choose the archive category list for highlights (F3).
8. Decide sticker structure: 7 eBay variation listings vs 62 singles (K2).
9. Delete 2 mushroom-sticker drafts on Marketplace from the phone (K1).
7. One Meta click per quarter (J4).

## Order of work
1. **One inventory (A1)** — everything else hangs on it.
2. **Marketplace job (C2)** and **eBay write (C1)** — get all stock in front of buyers.
3. **Sold sync (E2/E3)** — no double-selling.
4. **Price drops / 30-day turnover (A3)** and **comps (D1)**.
5. **Intake (B1)** — new items flow in without chat.
6. **Stories + highlights list (F2/F3)**, then **reel series + B-roll (F4/F5)**.
7. **GBP / Merchant / IG Shop (G2/G3/F8)**.
8. **Cut nightly Claude cost (I1)**.
