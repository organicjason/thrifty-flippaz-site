// Shared shop helpers: one place decides what is for sale and in what order,
// so the home page, shop page and item pages can never disagree.
import { getCollection, type CollectionEntry } from 'astro:content';
import { withEffectiveStatus } from './inventory';
import shopOrder from '../data/shop-order.json';
import recentSales from '../data/recent-sales.json';
import overrides from '../data/sold-overrides.json';
import { dailyShuffle } from './rotation';

export type Product = CollectionEntry<'products'>;

export const CATEGORY_LABELS: Record<Product['data']['category'], string> = {
  antiques: 'Antiques',
  clothes: 'Clothes',
  coins: 'Coins & tokens',
  stickers: 'Stickers',
};

const rank = (slug: string) => {
  const i = (shopOrder as string[]).indexOf(slug);
  return i === -1 ? Number.MAX_SAFE_INTEGER : i;
};

/** Every product with its effective (override-aware) status, newest first. */
export async function allProducts(): Promise<Product[]> {
  const items = withEffectiveStatus(await getCollection('products'));
  return items.sort(
    (a, b) => rank(a.data.slug) - rank(b.data.slug) || a.data.title.localeCompare(b.data.title),
  );
}

/** Available products in today's order: anything newer than the shop-order list first (new finds
 *  always lead), then the rest reshuffled once a day, so the shop and home page never sit still. */
const FEATURE_PRICE = 25; // $25+ pieces with a photo lead the shop every day; small stuff follows
export async function availableProducts(): Promise<Product[]> {
  const available = (await allProducts()).filter((p) => p.data.status === 'available');
  const isNew = (p: Product) => rank(p.data.slug) === Number.MAX_SAFE_INTEGER;
  const old = available.filter((p) => !isNew(p));
  const lead = (p: Product) => p.data.price >= FEATURE_PRICE && Boolean(p.data.image);
  return [
    ...available.filter(isNew),
    ...dailyShuffle(old.filter(lead), 'shop-top'),
    ...dailyShuffle(old.filter((p) => !lead(p)), 'shop-rest'),
  ];
}

/** Today's picks for the home page: one per category in turn, so it's never five stickers. */
export function mixCategories(items: Product[], n: number): Product[] {
  const byCat = new Map<string, Product[]>();
  for (const p of items) byCat.set(p.data.category, [...(byCat.get(p.data.category) ?? []), p]);
  const out: Product[] = [];
  while (out.length < n && [...byCat.values()].some((l) => l.length)) {
    for (const list of byCat.values()) if (list.length && out.length < n) out.push(list.shift()!);
  }
  return out;
}

export function categoryCounts(items: Product[]) {
  const counts = { all: items.length } as Record<string, number>;
  for (const key of Object.keys(CATEGORY_LABELS)) {
    counts[key] = items.filter((p) => p.data.category === key).length;
  }
  return counts;
}

/** "$45", "$52.50", "$9.99". */
export function money(n: number): string {
  return Number.isInteger(n) ? `$${n}` : `$${n.toFixed(2)}`;
}

/** Short card name: the product title up to its first dash or comma-heavy tail. */
export function shortTitle(title: string, max = 48): string {
  let t = title.split(/\s[—–-]\s/)[0].trim();
  if (t.length > max) t = t.slice(0, max).replace(/\s+\S*$/, '') + '…';
  return t;
}

export type Sale = { title: string; price?: number; date: string; where?: string; image?: string; slug?: string };

/** Verified recent sales, newest first: recent-sales.json plus any product
 *  marked sold (with its override date) that isn't already listed. */
export async function recentlySold(limit = 6): Promise<Sale[]> {
  const listed: Sale[] = [...(recentSales as { sales: Sale[] }).sales];
  const have = new Set(listed.map((s) => s.slug).filter(Boolean));
  const ov = (overrides as { items: Record<string, { soldAt: string }> }).items ?? {};
  for (const p of await allProducts()) {
    if (p.data.status !== 'sold' || have.has(p.data.slug)) continue;
    const id = (p.data.ebayUrl || p.data.listingUrl || '').match(/itm\/(\d+)/)?.[1];
    const o = (id && ov[id]) || ov[p.data.slug];
    if (!o) continue;
    listed.push({ title: shortTitle(p.data.title, 60), date: o.soldAt, image: p.data.image, slug: p.data.slug });
  }
  return listed.sort((a, b) => b.date.localeCompare(a.date)).slice(0, limit);
}

export function saleDate(iso: string): string {
  return new Date(iso + 'T12:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric' }).toUpperCase();
}

/** Comparison read from dated sold comps: range, median, the period the sales
 *  cover, and where our asking price sits against them. Never claims "recent"
 *  or "fair market value": the comps can be old or a different version. */
export function compStats(d: { price: number; comps?: { price: number; date?: string }[] }) {
  const comps = d.comps ?? [];
  const ps = comps.map((c) => c.price).sort((a, b) => a - b);
  if (!ps.length) return null;
  const n = ps.length;
  const median = n % 2 ? ps[(n - 1) / 2] : (ps[n / 2 - 1] + ps[n / 2]) / 2;
  const low = ps[0];
  const high = ps[n - 1];
  let position: string;
  if (d.price < low) position = 'under every comparison sale';
  else if (d.price > high) position = 'above every comparison sale';
  else if (d.price < median * 0.9) position = 'below the comparison middle';
  else if (d.price <= median * 1.1) position = 'near the comparison middle';
  else position = 'at the upper end of the comparisons';
  const ys = comps.map((c) => (c.date ?? '').slice(0, 4)).filter((y) => /^\d{4}$/.test(y)).sort();
  const years = ys.length ? (ys[0] === ys[ys.length - 1] ? ys[0] : `${ys[0]}–${ys[ys.length - 1]}`) : '';
  const [rl, rh] = [Math.round(low), Math.round(high)];
  const range = rl === rh ? `$${rl}` : `$${rl}–$${rh}`;
  return { low, high, range, median, n, position, period: compPeriod(comps.map((c) => c.date ?? '')), years };
}

/** "2025", "Apr–Aug 2025" or "Nov 2024–Mar 2026" from ISO sale dates. */
export function compPeriod(dates: string[]): string {
  const ds = dates.filter((x) => /^\d{4}-\d{2}/.test(x)).sort();
  if (!ds.length) return '';
  const M = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const [a, b] = [ds[0], ds[ds.length - 1]];
  const [ya, ma, yb, mb] = [a.slice(0, 4), M[+a.slice(5, 7) - 1], b.slice(0, 4), M[+b.slice(5, 7) - 1]];
  if (ya !== yb) return `${ma} ${ya}–${mb} ${yb}`;
  return ma === mb ? `${ma} ${ya}` : `${ma}–${mb} ${ya}`;
}
