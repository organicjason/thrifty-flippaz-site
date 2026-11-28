// Shared shop helpers: one place decides what is for sale and in what order,
// so the home page, shop page and item pages can never disagree.
import { getCollection, type CollectionEntry } from 'astro:content';
import { withEffectiveStatus } from './inventory';
import shopOrder from '../data/shop-order.json';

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
