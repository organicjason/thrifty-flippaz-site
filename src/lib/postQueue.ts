/**
 * The one Instagram + Facebook Page post queue (Jay, 2026-12-03: "no double jobs, one flow").
 * The Cloudflare poster (workers/ig-poster) reads it through /feeds/ig-ids.json and
 * /feeds/ig/<id>.json. Order: this week's local sales post first, then shop items with a
 * content post (sold prices, then a guide, alternating) after every `everyNth` items.
 * Restricted imagery (drug-related, nude) never enters the queue: Jay 2026-12-03, same filter
 * as scripts/marketplace_export.py. Content cards are rendered to JPEG on every deploy by
 * scripts/social_cards.mjs from /post-card/<id>/; a failed card stops the deployment so inventory never disappears silently.
 */
import { getCollection } from 'astro:content';
import { availableProducts, compStats, money, shortTitle, type Product } from './shop';
import { SITE, caption, altText, hashtags } from './social';
import cal from '../data/sales-calendar.json';
import cfg from '../data/social-posts.json';
import { allGuides } from './guides';
import recent from '../data/recent-sales.json';
import { readFileSync } from 'node:fs';
import { routineMix } from './routineMix.mjs';

export const RESTRICTED = /cannabis|marijuana|weed|\b420\b|mushroom|shroom|psychedel|third.eye|nude|naked|topless|bong|pot leaf|hemp/i;
export const isRestricted = (p: Product) => RESTRICTED.test(caption(p).split('\n')[0]) || RESTRICTED.test(p.data.title);

const PLACE = '#santacruzvintage #bayareavintage #thriftyflippaz';
const CONTACT = 'Got something to sell? Text a photo: 707-560-3071';
const M = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const day = (iso: string) => { const d = new Date(iso + 'T12:00:00Z'); return `${DOW[d.getUTCDay()]} ${M[d.getUTCMonth()]} ${d.getUTCDate()}`; };
const card = (id: string) => `${SITE}/assets/tf/posts/${id}.jpg`;

type EditorialCarousel = { slides: string[]; caption: string; altText: string; saleDate?: string; salePrice?: number; story?: string };
type EditorialSale = { title: string; date: string; price: number; paid?: number; image: string; story: string; members?: string[] };
type EditorialEntry = { id: string; series: string; status: string; format: string; source?: string; ownerConfirmed?: boolean; sale?: EditorialSale; content?: { title: string; summary: string } };
const editorialPlan = (cfg as unknown as { editorialPlan?: EditorialEntry[] }).editorialPlan ?? [];
const heldSubjects = (cfg as { heldEditorialSubjects?: Record<string, string> }).heldEditorialSubjects ?? {};
const carousels = (cfg as { carousels?: Record<string, EditorialCarousel> }).carousels ?? {};

export type QueueItem = {
  id: string; kind: 'item' | 'sales' | 'comps' | 'guide' | 'sold';
  image_url: string; story_url?: string; images: string[]; caption: string; alt_text: string;
  price: number | null; category: string; ebay_id?: string | null; card_url?: string;
  reel?: unknown; card?: Record<string, unknown>;
};

/** Pacific calendar date as YYYY-MM-DD. */
function todayPT(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Los_Angeles' }).format(new Date());
}

/** Sales from today through Sunday (the coming weekend), from the Local Sales calendar. */
export function weekendSales() {
  const from = todayPT();
  const d = new Date(from + 'T12:00:00Z');
  const toD = new Date(d.getTime() + ((7 - d.getUTCDay()) % 7) * 86400000);
  const to = toD.toISOString().slice(0, 10);
  const sales = cal.sales.filter((s) => s.days.some((x) => x >= from && x <= to));
  return { from, to, sales };
}

function salesPost(): QueueItem | null {
  const { from, to, sales } = weekendSales();
  if (sales.length < 2) return null;
  const id = `sales-${from}-to-${to}`;
  const statusLabel = (status: string) => status === 'rechecked' || status === 'confirmed'
    ? 'Listing rechecked' : status === 'details-pending' ? 'Details pending' : status === 'stale' ? 'Check current listing' : 'Source listed';
  // A social card is a teaser, not the master list. Keep local leads first and
  // cap the caption without silently claiming the five samples are the full list.
  const ranked = [...sales].sort((a, b) =>
    Number(b.routeReady) - Number(a.routeReady) ||
    Number(b.layer === 'core') - Number(a.layer === 'core') ||
    Number(b.status === 'rechecked') - Number(a.status === 'rechecked'));
  const examples = ranked.slice(0, 5);
  const lines = examples.map(s => `• ${s.title} (${statusLabel(s.status)}): ${s.when}. ${s.town || s.where}.`);
  const footer = ['Hours and addresses change; check the original listing before you go.',
    'Full calendar with links: thriftyflippaz.com/sales-calendar (link in bio)', '', `#estatesale #yardsale ${PLACE}`].join('\n');
  const header = `${sales.length} regional sales found (${day(from)}–${day(to)})\n\n`;
  let body = lines.join('\n');
  while (header.length + body.length + footer.length + 100 > 2200 && lines.length) {
    lines.pop(); body = lines.join('\n');
  }
  const more = sales.length - lines.length;
  return {
    id, kind: 'sales', price: null, category: 'sales',
    image_url: card(id), images: [card(id)],
    alt_text: `${sales.length} regional sourcing events; examples and link to full calendar`,
    caption: [header.trimEnd(), '', body, ...(more ? ['', `Plus ${more} more on the full calendar.`] : []), '', footer].join('\n'),
    card: { from, to, total: sales.length, sales: examples.map(s => ({ title: s.title, when: s.when, where: s.town || s.where, status: s.status, type: s.type, label: statusLabel(s.status) })) },
  };
}

function compsPost(p: Product): QueueItem | null {
  const d = p.data;
  const cs = compStats(d);
  // Comparison posts must strengthen the offer: at least two sales and our ask at or below their median.
  // Otherwise the ordinary product spotlight stays in the queue without advertising an unfavorable gap.
  if (!cs || !d.image || cs.n < 2 || d.price > cs.median) return null;
  const id = `sold-prices-${d.slug}`;
  const comps = [...(d.comps ?? [])].sort((a, b) => (a.date < b.date ? 1 : -1));
  const lines = comps.slice(0, 6).map((c) => {
    const dt = new Date(c.date + 'T12:00:00Z');
    const when = `${M[dt.getUTCMonth()]} ${dt.getUTCDate()}, ${dt.getUTCFullYear()}`;
    return `• ${money(c.price)}${c.shipping != null ? ` + ${money(c.shipping)} shipping` : ''}: ${c.title} (${c.source}, ${when})`;
  });
  return {
    id, kind: 'comps', price: d.price, category: 'comps',
    image_url: card(id), images: [card(id)],
    alt_text: `What a ${shortTitle(d.title, 60)} sells for: similar ones sold for ${cs.range}`,
    caption: [
      `What does a ${shortTitle(d.title, 70)} sell for?`, '',
      `Similar ones sold (${cs.n} ${cs.n === 1 ? 'sale' : 'sales'}, ${cs.period}):`,
      ...lines, '',
      `Ours: ${money(d.price)}.`,
      `Shop it: thriftyflippaz.com/shop/${d.slug} (link in bio)`, '',
      hashtags(p).join(' '),
    ].join('\n').slice(0, 2200),
    card: { title: shortTitle(d.title, 44), image: d.image, range: cs.range, n: cs.n, period: cs.period, ours: money(d.price) },
  };
}

type RecentSale = { title: string; price?: number; date: string; where?: string; image?: string | null; slug?: string; story?: string; paid?: number; paidNote?: string };

/** Just-sold feed posts (Jay 2026-12-04: "turn that into some content"): every sale in recent-sales.json
 *  with a `story` (written by scripts/record_update.py from Jay's update), from the last 14 days. */
function soldPosts(): QueueItem[] {
  const cutoff = new Date(Date.now() - 14 * 86400000).toISOString().slice(0, 10);
  return ((recent as { sales: RecentSale[] }).sales || [])
    .filter((x) => x.story && x.image && x.slug && x.date >= cutoff)
    .map((x) => {
      const id = `sold-${x.slug}`;
      const price = x.price != null ? money(x.price) : null;
      return {
        id, kind: 'sold' as const, price: x.price ?? null, category: 'sold',
        image_url: card(id), images: [card(id)],
        alt_text: `Just sold: ${x.title}`,
        caption: [
          `Just sold: ${x.title}${price ? ` (${price}${x.where ? `, ${x.where}` : ''})` : ''}`, '',
          x.story!, '',
          'Got something like this sitting around? Text a photo for a free offer: 707-560-3071',
          'More finds: thriftyflippaz.com/shop (link in bio)', '',
          `#justsold #thriftflip ${PLACE}`,
        ].join('\n').slice(0, 2200),
        card: { title: x.title, image: x.image, price, date: x.date, where: x.where ?? null, story: x.story,
          paid: x.paid != null ? money(x.paid) : (x.paidNote ?? null) },
      };
    });
}

// Reviewed editorial slides replace only the matching live source's generic feed card.
// Keep the existing subject ID and original first caption line for legacy duplicate checks.
// Stories still use the existing generated 1080x1920 card, not a cropped carousel.
function withCarousel(q: QueueItem): QueueItem {
  const c = carousels[q.id];
  if (!c || (q.kind !== 'guide' && q.kind !== 'sold')) return q;
  if (q.kind === 'sold' && (q.card?.date !== c.saleDate || q.price !== c.salePrice)) return q;
  if (c.slides.length < 2 || c.slides.length > 8 || new Set(c.slides).size !== c.slides.length) {
    throw new Error(`Invalid carousel slides: ${q.id}`);
  }
  for (const path of c.slides) {
    if (!/^\/assets\/tf\/carousels\/[a-z0-9/-]+\.jpg$/.test(path)) throw new Error(`Invalid carousel path: ${path}`);
    readFileSync('public' + path); // fail the build rather than expose a broken carousel
  }
  if (c.story) {
    if (!/^\/assets\/tf\/carousels\/[a-z0-9/-]+\.jpg$/.test(c.story)) throw new Error(`Invalid story path: ${c.story}`);
    readFileSync('public' + c.story);
  }
  const images = c.slides.map(path => SITE + path);
  const text = [q.caption.split('\n')[0], '', c.caption].join('\n');
  if (text.length > 2200) throw new Error(`Carousel caption too long: ${q.id}`);
  return { ...q, images, image_url: images[0], caption: text, alt_text: c.altText, ...(c.story ? { story_url: SITE + c.story } : {}) };
}

async function guidePosts(): Promise<QueueItem[]> {
  const all = await allGuides();
  return cfg.guides.flatMap((slug) => {
    const g = all.find((x) => x.data.slug === slug);
    if (!g) return [];
    const id = `guide-${slug}`;
    return [{
      id, kind: 'guide' as const, price: null, category: 'guide',
      image_url: card(id), images: [card(id)],
      alt_text: g.data.title,
      caption: [
        g.data.title, '', g.data.snippet, '',
        `Read it: thriftyflippaz.com/guides/${slug}/ (link in bio)`,
        CONTACT, '',
        `#thriftingtips #vintagecollector ${PLACE}`,
      ].join('\n').slice(0, 2200),
      card: { title: g.data.title, snippet: g.data.snippet },
    }];
  });
}

let EBAY: Record<string, { images?: string[] }> = {};
try { EBAY = JSON.parse(readFileSync('src/data/ebay-items.json', 'utf8')); } catch { EBAY = {}; }

// Keep a product noun on sticker covers: dimensions and condition remain in the caption.
function itemCardTitle(p: Product): string {
  const d = p.data;
  if (d.category !== 'stickers') return shortTitle(d.title, 54);
  const cleaned = d.title.split(' — ')[0]
    .replace(/\b\d+(?:\.\d+)?\s*(?:[x×]\s*\d+(?:\.\d+)?\s*)?in(?:ches)?\b/gi, '')
    .replace(/\b(?:window|NOS)\b/gi, '').replace(/\s+/g, ' ').trim();
  if (cleaned.length <= 54) return cleaned;
  if (/\bsticker\b/i.test(cleaned)) return shortTitle(cleaned.replace(/\bsticker\b/gi, '').trim(), 46) + ' sticker';
  return shortTitle(cleaned, 54);
}
export function itemPost(p: Product): QueueItem {
  const d = p.data;
  const ebay_id = (d.ebayUrl || '').match(/itm\/(\d+)/)?.[1] ?? null;
  const imgs = ((ebay_id && EBAY[ebay_id]?.images) || []).filter(Boolean).slice(0, 7);
  const cover = card(d.slug);
  const photos = imgs.length ? imgs : [SITE + d.image];
  return {
    id: d.slug, kind: 'item',
    image_url: cover,
    card_url: `${SITE}/card/${d.slug}/`,
    caption: caption(p),
    alt_text: altText(p),
    price: d.price,
    category: d.category,
    ebay_id,
    // A subtle branded cover gives the grid continuity; the real item photos remain the carousel.
    images: [cover, ...photos].slice(0, 8),
    card: {
      image: d.image, // Canonical catalog photo; not a potentially different eBay gallery frame.
      title: itemCardTitle(p),
      detail: [
        d.maker && !/unknown|unbranded|unmarked|not stated|assorted/i.test(d.maker) ? d.maker.split(/[,;(]/)[0].trim() : null,
        d.era && !/unknown|not stated/i.test(d.era) ? d.era : null,
        d.condition && !/not specified|unknown|not stated/i.test(d.condition) ? d.condition.split(/\s[—-]\s/)[0].trim() : null,
      ].filter(Boolean).slice(0, 2).join(' · ') || null,
    },
    reel: {
      title: d.title.split(' — ')[0],
      detail: d.title.split(' — ').slice(1).join(' — ') || null,
      maker: d.maker && !/unknown|unbranded|unmarked|not stated|assorted/i.test(d.maker) ? d.maker.split(/[,;(]/)[0].trim() : null,
      era: d.era && !/unknown|not stated/i.test(d.era) ? d.era : null,
      condition: d.condition ? d.condition.split(/\s[—-]\s/)[0].trim() : null,
    },
  };
}

// What the poster already published (fetched into the build by cloudflare-pages.yml from the
// poster's /posted.json). Empty when unavailable: then nothing is treated as posted.
let POSTED: Record<string, { media_id?: string; fb_id?: string; attempt_at?: string; fb_attempt_at?: string }> = {};
try { POSTED = JSON.parse(readFileSync('src/data/posted.json', 'utf8')); } catch { POSTED = {}; }
const wasPosted = (id: string) => !!(POSTED[id] && (POSTED[id].media_id || POSTED[id].fb_id));
const postedBoth = (id: string) => !!(POSTED[id]?.media_id && POSTED[id]?.fb_id);

// User-approved evergreen stories share the existing sold-card route and receipt IDs.
 // Grouped sales must still match the canonical sales record; don't repeat an individually attempted sale.
function editorialPosts(): QueueItem[] {
  const sales = (recent as { sales: RecentSale[] }).sales || [];
  return editorialPlan.flatMap(entry => {
    const x = entry.sale;
    const c = carousels[entry.id];
    if (entry.status !== 'ready' || entry.format !== 'carousel+story' || !c || !c.story || !entry.source) return [];
    // Educational/editorial photo stories use the existing guide destination and
    // receipt path, not a pretend sale, an inventory listing, or a second queue.
    if (!x) {
      const content = entry.content;
      if (!entry.ownerConfirmed || !content?.title.trim() || !content.summary.trim() ||
          !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(entry.id) || /^(sold|guide|sales)-/.test(entry.id) ||
          c.slides.length < 3 || c.slides.includes(c.story)) return [];
      return [{
        id: entry.id, kind: 'guide' as const, category: 'guide', price: null,
        image_url: card(entry.id), images: [card(entry.id)],
        caption: content.title, alt_text: content.title,
        card: { title: content.title, snippet: content.summary },
      }];
    }
    if (!/^sold-editorial-[a-z0-9-]+$/.test(entry.id)) return [];
    if (!Number.isFinite(x.price) || x.price <= 0 || x.date !== c.saleDate || x.price !== c.salePrice) return [];
    if (x.members?.length) {
      if (new Set(x.members).size !== x.members.length) return [];
      const records = x.members.map(slug => sales.find(s => s.slug === slug && s.date === x.date));
      if (records.some(s => !s || typeof s.price !== 'number') || records.reduce((sum, s) => sum + (s?.price ?? 0), 0) !== x.price) return [];
      if (x.members.some(slug => {
        const receipt = POSTED['sold-' + slug];
        return receipt?.media_id || receipt?.fb_id || receipt?.attempt_at || receipt?.fb_attempt_at;
      })) return [];
    } else if (!entry.ownerConfirmed) return [];
    if (!x.image.startsWith('/assets/')) return [];
    return [{
      id: entry.id, kind: 'sold' as const, category: 'sold', price: x.price,
      image_url: card(entry.id), images: [card(entry.id)],
      caption: x.title, alt_text: x.title,
      card: { title: x.title, image: x.image, price: money(x.price), date: x.date,
        story: x.story, paid: x.paid == null ? null : money(x.paid) },
    }];
  });
}

/**
 * Jay 2026-12-03: one feed post per item, ever. An item with real sold comps gets the sold-prices
 * card INSTEAD of its regular post, and only if its regular post hasn't gone out already.
 */
function compsFor(items: Product[]) {
  return items
    .filter((p) => !wasPosted(p.data.slug))
    .map(compsPost)
    .filter((x): x is QueueItem => !!x);
}

/** Content posts only (sales, just sold, sold prices, guides): what /post-card/ renders. */
export async function contentPosts(): Promise<QueueItem[]> {
  const items = (await availableProducts()).filter((p) => p.data.image && !isRestricted(p));
  const s = salesPost();
  const editorial = editorialPosts();
  const grouped = new Set(editorialPlan.filter(entry => editorial.some(q => q.id === entry.id) || wasPosted(entry.id)).flatMap(entry => entry.sale?.members ?? []));
  return [...(s ? [s] : []), ...editorial, ...soldPosts().filter(q => !grouped.has(q.id.replace(/^sold-/, ''))), ...compsFor(items), ...(await guidePosts())].map(withCarousel);
}

/** Fair rotation through categories (one of each kind in turn, shop order kept within each), so the feed
 *  never shows two of the same kind back to back while every kind still has items. */
function mixCategories<T extends { category: string }>(list: T[]): T[] {
  const groups = new Map<string, T[]>();
  for (const x of list) { if (!groups.has(x.category)) groups.set(x.category, []); groups.get(x.category)!.push(x); }
  const out: T[] = [];
  while (out.length < list.length) {
    for (const g of groups.values()) if (g.length) out.push(g.shift()!);
  }
  return out;
}

/**
 * Quality tiers (Jay 2026-12-05: the feed had filled with $7 tokens, stickers and text cards).
 * A: $25+ with 3+ photos (or its sold-prices card). B: 3+ photos or $15+. C: everything else
 * (1-photo low-price items, guide cards). C posts at most once per LOW_EVERY posts.
 */
const LOW_EVERY = 6;
const tier = (q: QueueItem): 'A' | 'B' | 'C' => {
  if (q.kind === 'guide') return 'C';
  const photos = (q.images || []).length, price = Number(q.price || 0);
  if (q.kind === 'comps' || (price >= 25 && photos >= 3)) return 'A';
  return photos >= 3 || price >= 15 ? 'B' : 'C';
};
function byQuality(list: QueueItem[]): QueueItem[] {
  const good = [...mixCategories(list.filter((q) => tier(q) === 'A')), ...mixCategories(list.filter((q) => tier(q) === 'B'))];
  const low = mixCategories(list.filter((q) => tier(q) === 'C'));
  const out: QueueItem[] = [];
  while (good.length || low.length) {
    out.push(...good.splice(0, LOW_EVERY - 1));
    if (low.length) out.push(low.shift()!);
  }
  return out;
}

/** The full queue in posting order. */
export async function postQueue(): Promise<QueueItem[]> {
  const products = (await availableProducts()).filter((p) => p.data.image && !isRestricted(p));
  const content = await contentPosts();
  const sales = content.filter((c) => c.kind === 'sales');
  // just-sold posts go out next, while the news is fresh (the poster skips any already posted)
  const justSold = content.filter((c) => c.kind === 'sold');
  const comps = content.filter((c) => c.kind === 'comps');
  const editorialGuideIds = new Set(editorialPlan.filter(e => e.content && e.status === 'ready').map(e => e.id));
  const editorialGuides = content.filter(c => c.kind === 'guide' && editorialGuideIds.has(c.id));
  const guides = content.filter(c => c.kind === 'guide' && !editorialGuideIds.has(c.id));
  // the sold-prices card replaces that item's regular post
  const replaced = new Set(comps.map((c) => c.id.replace(/^sold-prices-/, '')));
  const all = products.filter((p) => !replaced.has(p.data.slug)).map(itemPost).concat(comps, guides);
  // the week's sales post first, then already-published posts (the poster skips them), then the rest
  // best first (byQuality): $25+ multi-photo items in a category rotation, then the rest, with
  // low-value posts (1-photo cheap items, guide cards) at most 1 in LOW_EVERY
  // "first" (src/data/social-posts.json): new finds post next, right after the sales post
  const first = ((cfg as { first?: string[] }).first ?? []).map((id) => all.find((q) => q.id === id && !wasPosted(q.id))).filter((q): q is QueueItem => !!q);
  const rest = all.filter((q) => !first.includes(q));
  // Give one completed editorial story first consideration among the general
  // rotation; additional stories are mixed with the ordinary feed rather than
  // creating a second cadence. Keep one-destination receipts for reconciliation.
  const pendingEditorial = editorialGuides.filter(q => !postedBoth(q.id));
  const queue = [...sales, ...justSold.filter((q) => !postedBoth(q.id)), ...first,
    ...pendingEditorial.slice(0, 1),
    ...rest.filter((q) => wasPosted(q.id)),
    ...byQuality([...rest.filter((q) => !wasPosted(q.id)), ...pendingEditorial.slice(1)])];
  return queue.filter(q => !heldSubjects[q.id]).map((q) => ({ ...q, story_url: q.story_url ?? `${SITE}/assets/tf/stories/${q.id}.jpg` }));
}

/** Publish only the admitted routine IDs; retain all full detail/card routes. */
export async function routinePostQueue(): Promise<QueueItem[]> {
  return routineMix(await postQueue(), POSTED);
}
