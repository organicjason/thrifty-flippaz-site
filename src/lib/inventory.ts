// Inventory status for the shop.
//
// The automation (Google Apps Script reading eBay order emails, plus the
// private Mark Sold web app for local cash sales) commits to
// src/data/sold-overrides.json, keyed by eBay item ID (the number in the
// /itm/<id> listing URL), or by product slug for Marketplace-only items.
// Product .md files are NEVER edited by the automation, so a stale import
// that rewrites a product file can never reopen a sold item: the override
// always wins.
//
// Everywhere the site decides inventory availability, use effectiveStatus /
// withEffectiveStatus instead of reading p.data.status directly.

import holds from '../data/availability-holds.json';
import overrides from '../data/sold-overrides.json';

export type InventoryStatus = 'available' | 'hold' | 'sold';

const heldEbayIds = new Set(holds.itemIds);

export type SoldOverride = {
  soldAt: string; // ISO date, e.g. "2026-11-25"
  order?: string; // eBay order number, or "LOCAL-YYYY-MM-DD-<slug>"
  source: 'ebay-email' | 'local' | 'manual';
  qty?: number;
  note?: string;
};

export type SoldOverrides = {
  version: number;
  items: Record<string, SoldOverride>;
};

const overrideItems: Record<string, SoldOverride> = (
  overrides as unknown as SoldOverrides
).items ?? {};

/** The eBay item number from a listing URL, e.g. /itm/257827654187 -> "257827654187". */
export function getEbayItemId(data: {
  listingUrl?: string;
  ebayUrl?: string;
}): string | null {
  for (const url of [data.listingUrl, data.ebayUrl]) {
    if (!url) continue;
    const m = url.match(/ebay\.com\/itm\/(\d+)/);
    if (m) return m[1];
  }
  return null;
}

export function effectiveStatus(entry: {
  data: {
    status: string;
    slug: string;
    listingUrl?: string;
    ebayUrl?: string;
  };
}): InventoryStatus {
  if (entry.data.status === 'sold') return 'sold';
  const id = getEbayItemId(entry.data);
  if (id && overrideItems[id]) return 'sold';
  if (overrideItems[entry.data.slug]) return 'sold';
  if (entry.data.status === 'hold' || (id && heldEbayIds.has(id))) return 'hold';
  return 'available';
}

/** Return the entries with data.status replaced by the effective status. */
export function withEffectiveStatus<
  T extends {
    data: {
      status: string;
      slug: string;
      listingUrl?: string;
      ebayUrl?: string;
    };
  },
>(entries: T[]): T[] {
  return entries.map((e) => ({
    ...e,
    data: { ...e.data, status: effectiveStatus(e) },
  }));
}
