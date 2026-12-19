export const platforms = {
  ebay: 'eBay',
  facebook_marketplace: 'Marketplace',
  craigslist: 'Craigslist',
  offerup: 'OfferUp',
  nextdoor: 'Nextdoor',
};

export type ListingStatus = 'unknown' | 'not_posted' | 'draft' | 'posted' | 'ended' | 'error';
export type ListingRecord = {
  status: ListingStatus;
  url: string | null;
  listingId: string | null;
  postedAt: string | null;
  verifiedAt: string | null;
  evidence: string[];
  note?: string;
  error?: string;
};

export function listingRecord(status: ListingStatus, evidence: string[], details: Partial<ListingRecord> = {}): ListingRecord {
  return { status, url: null, listingId: null, postedAt: null, verifiedAt: null, evidence, ...details };
}

export function readMarketplaceRegistry(text: string) {
  return new Set(text.split(/\r?\n/).map((line) => line.trim()).filter((line) => line && !line.startsWith('#')));
}

export function marketplaceRecord(slug: string, url: string | undefined, listed: ReadonlySet<string>) {
  const id = url?.match(/^https?:\/\/(?:[a-z0-9-]+\.)?facebook\.com\/marketplace\/item\/(\d+)(?:[/?#]|$)/i)?.[1];
  const evidence = [];
  if (id) evidence.push(`src/content/products/${slug}.md#marketplaceUrl`);
  if (listed.has(slug)) evidence.push(`data/marketplace/already-listed.txt#${slug}`);
  return evidence.length ? listingRecord('posted', evidence, {
    url: id ? `https://www.facebook.com/marketplace/item/${id}/` : null,
    listingId: id ?? null,
  }) : undefined;
}

export type EbayAuditItem = {
  images?: string[] | null;
  itemEndDate?: string | null;
  estimatedAvailabilities?: { estimatedAvailabilityStatus?: string }[] | null;
};

export function ebayRecord(id: string | null, audit: EbayAuditItem | undefined, verifiedAt: string | null, now = Date.now()) {
  if (!id) return listingRecord('unknown', ['No canonical eBay item ID']);
  const evidence = [`ebay-data:data/ebay/items.json#${id}`];
  const details = { url: `https://www.ebay.com/itm/${id}`, listingId: id, verifiedAt };
  if (!audit) return listingRecord('unknown', evidence, { ...details, verifiedAt: null, note: 'Missing from audit' });
  if (audit.itemEndDate && Date.parse(audit.itemEndDate) <= now) return listingRecord('ended', evidence, details);
  const availability = audit.estimatedAvailabilities?.[0]?.estimatedAvailabilityStatus;
  if (availability === 'IN_STOCK' || availability === 'LIMITED_STOCK') return listingRecord('posted', evidence, details);
  return listingRecord('unknown', evidence, { ...details, note: availability || 'Stock unverified' });
}


// Operational SKU metadata is not a channel record. Never expose last_error
// or pipeline_state through the public crosslisting feed's platforms map.
export function trackedPlatformRecords(row: Record<string, unknown> | undefined): Record<string, ListingRecord> {
  return Object.fromEntries(Object.keys(platforms).flatMap(platform => {
    const record = row?.[platform];
    return record && typeof record === 'object' && 'status' in record
      ? [[platform, record as ListingRecord]] : [];
  }));
}
