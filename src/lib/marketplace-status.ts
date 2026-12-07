export const marketplaceRegistry = 'data/marketplace/already-listed.txt';

export function parseMarketplaceRegistry(text: string) {
  return new Set(text.split(/\r?\n/).map((line) => line.trim())
    .filter((line) => line && !line.startsWith('#')));
}

export function marketplaceStatus(product: {
  slug: string;
  marketplaceUrl?: string;
  marketplaceNotPostedOn?: string;
}, listed: ReadonlySet<string>) {
  const source = `src/content/products/${product.slug}.md`;
  const evidence: { source: string; record: string }[] = [];
  if (listed.has(product.slug)) evidence.push({ source: marketplaceRegistry, record: product.slug });
  if (/^https?:\/\/(?:[a-z0-9-]+\.)?facebook\.com\/marketplace\/item\/\d+(?:[/?#]|$)/i.test(product.marketplaceUrl ?? '')) {
    evidence.push({ source, record: 'marketplaceUrl' });
  }
  if (evidence.length) return { status: 'posted' as const, evidence };
  if (product.marketplaceNotPostedOn && !product.marketplaceUrl) {
    return {
      status: 'not_posted' as const,
      evidence: [{ source, record: `marketplaceNotPostedOn: ${product.marketplaceNotPostedOn}` }],
    };
  }
  return {
    status: 'unknown' as const,
    evidence: [
      { source: marketplaceRegistry, record: 'No matching slug' },
      { source, record: 'No conclusive Marketplace status' },
    ],
  };
}

export function isLocalStockAvailable(stockNote = '') {
  return !/\b(?:out of stock|sold out|0\s+(?:available|in stock))\b/i.test(stockNote);
}
