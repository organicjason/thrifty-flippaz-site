// Shared shop helpers: one place decides what is for sale and in what order,
// so the home page, shop page and item pages can never disagree.
import { getCollection, type CollectionEntry } from 'astro:content';
import { withEffectiveStatus } from './inventory';
import shopOrder from '../data/shop-order.json';
import recentSales from '../data/recent-sales.json';
import overrides from '../data/sold-overrides.json';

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

/** Available products only, newest first. */
export async function availableProducts(): Promise<Product[]> {
  return (await allProducts()).filter((p) => p.data.status === 'available');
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

/** Market read from real sold comps: range, median, and where our price sits. */
export function compStats(d: { price: number; comps?: { price: number }[] }) {
  const ps = (d.comps ?? []).map((c) => c.price).sort((a, b) => a - b);
  if (!ps.length) return null;
  const n = ps.length;
  const median = n % 2 ? ps[(n - 1) / 2] : (ps[n / 2 - 1] + ps[n / 2]) / 2;
  const low = ps[0];
  const high = ps[n - 1];
  let position: string;
  if (d.price < low) position = 'under every recent sale';
  else if (d.price > high) position = 'above recent sales';
  else if (d.price < median * 0.9) position = 'below the market middle';
  else if (d.price <= median * 1.1) position = 'right at the market middle';
  else position = 'at the upper end of the market';
  return { low, high, median, n, position };
}
