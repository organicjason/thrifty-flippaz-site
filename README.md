# Thrifty Flippaz — Astro site

> **Agents and people: read [AGENTS.md](AGENTS.md) first.** `production/cloudflare` is the live site; every merge publishes to thriftyflippaz.com through Cloudflare Pages. `main` is only a mirror.

Static site for thriftyflippaz.com. Astro + sitemap, no framework JS.

## Run

```bash
npm install
npm run build   # outputs to dist/, includes sitemap.xml
npm run dev     # local dev server
```

## Content collections (src/content/)

| Collection | Shape |
| --- | --- |
| `guides` | title, slug, category (Selling \| Identification \| Situation \| Product Story \| Quick Check), snippet, order, image? |
| `products` | title, slug, price, status (available \| sold), maker, era, keyMarks, condition, soldCompRange, included, listingUrl?, image?, guideSlug? |
| `vault` | title, slug, brand, era, price, dateListed, category, soldRange, storyUrlMain?, storyUrlDetail?, photoStatus, image?, guideSlug? |
| `pages` | title, slug + optional headline/subhead/proof*/payout* fields (passthrough) |

Schemas live in `src/content.config.ts`. Real content is migrated in by a
separate worker into `src/content/`; the sample placeholder files currently in
place are clearly marked and must be replaced, not edited into real content.

## Routes

- `/` — hero + eBay proof strip + hub (Shop / Sell / Archive / Guides)
- `/sell` — consignment engine: payout card ($1,000 → ~$136 fees → $350 (35%) → ~$514 owner) + closed-by-default accordions
- `/shop` — grid of available products; `/shop/[slug]` — product story page
- `/guides` — searchable one-line index; `/guides/[slug]` — guide page with AI-snippet box, jump-to pills, labeled sold-comp tables, OfferBox mid-page + bottom, FAQ as `<details>` accordions
- `/archive` — The Vault: searchable gallery of past finds. Lifecycle rule: Shop while listed, Vault the day it sells.

## Rules baked in

- No Depop link (no handle on file). No cash-buyout offer. No Vice Vintage ATX
  branding, no vans/cars mentions. No invented prices, comps, or testimonials.
- Vault entries with no image render a clean empty photo slot linking to
  `storyUrlMain` ("View original story") — never stock or invented images.
- Contact (canonical): Messenger https://m.me/thewaytogetaholdofme,
  email thriftyflippaz@gmail.com, call/text +1 707-560-3071.
- Design: see the design rules in AGENTS.md; everything lives in `src/styles/tf.css`.
