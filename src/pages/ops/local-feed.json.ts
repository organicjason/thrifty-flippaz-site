import { existsSync, readFileSync } from 'node:fs';
import { getEbayItemId } from '../../lib/inventory';
import { ebayRecord, listingRecord, marketplaceRecord, platforms, readMarketplaceRegistry, trackedPlatformRecords, type EbayAuditItem, type ListingRecord } from '../../lib/platform-listings';
import ledger from '../../data/platform-listings.json';
import { availableProducts } from '../../lib/shop';
import { isRestricted, RESTRICTED } from '../../lib/postQueue';
import { SITE, conditionLine, lede, measurements } from '../../lib/social';

const pickup = "Cash only. Free local pickup at People's Coffee, 17th & Brommer, Santa Cruz. Text 707-560-3071 to grab it.";
const stockPhrasing = /\b(?:one[- ]off|one of each|one only)\b/gi;
const link = /(?:\b[a-z][a-z\d+.-]*:\/\/|\/\/|\bwww\.)[^\s<>()]+|\b(?:[a-z\d-]+\.)+[a-z]{2,}(?=[:/?#\s.,;!?)]|$)(?:[/:?#][^\s<>()]*)?/gi;

function plain(text: string) {
  return text.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/<[^>]+>/g, '')
    .replace(link, '')
    .replace(stockPhrasing, '')
    .replace(/What you see in the photos? is what ships\.?/gi, '')
    .replace(/[*_`]/g, '')
    .replace(/[ \t]+/g, ' ')
    .trim();
}

export async function GET() {
  const listed = readMarketplaceRegistry(readFileSync('data/marketplace/already-listed.txt', 'utf8'));
  const auditPath = 'src/data/ebay-items.json';
  const timePath = 'src/data/ebay-audit-time.txt';
  const audit: Record<string, EbayAuditItem> = existsSync(auditPath) ? JSON.parse(readFileSync(auditPath, 'utf8')) : {};
  const verifiedAt = existsSync(timePath) ? readFileSync(timePath, 'utf8').trim() || null : null;
  const tracked = ledger.items as Record<string, Record<string, unknown>>;
  const items = (await availableProducts()).flatMap((product) => {
    const d = product.data;
    const id = getEbayItemId(d);
    const ebay = ebayRecord(id, id ? audit[id] : undefined, verifiedAt);
    if (ebay.status !== 'posted') return [];
    if (isRestricted(product) || RESTRICTED.test([d.slug, d.keyMarks, d.image, product.body].join(' '))) return [];
    if (!Number.isFinite(d.price) || d.price < 0 ||
      /\b(?:out of stock|sold out|0\s+(?:available|in stock))\b/i.test(d.stockNote ?? '')) return [];

    // Prefer the exact eBay listing's audited photo set. Keep the local shop image as a safe fallback.
    if (!d.image?.startsWith('/assets/') || !existsSync(`public${d.image}`)) return [];
    const localImage = new URL(d.image, SITE);
    if (localImage.origin !== SITE || !localImage.pathname.startsWith('/assets/')) return [];
    const auditedImages = [...new Set(id ? audit[id]?.images ?? [] : [])].filter((url) => {
      try {
        const image = new URL(url);
        return image.protocol === 'https:' && image.hostname === 'i.ebayimg.com' && image.pathname.startsWith('/images/g/');
      } catch {
        return false;
      }
    }).slice(0, 10);
    const images = auditedImages.length ? auditedImages : [localImage.href];

    const title = plain(d.title).replace(/^[\s—–:,-]+|[\s—–:,-]+$/g, '');
    if (!title) return [];
    const conditionDetails = product.body?.match(/^## Condition\s*\n([\s\S]*?)(?=^#{1,6}\s|$(?![\s\S]))/im)?.[1] ?? '';
    const condition = conditionLine(d.condition);
    const description = [
      lede(product),
      measurements(product),
      conditionDetails.trim().toLowerCase().startsWith(condition.toLowerCase()) ? '' : condition,
      conditionDetails.trim(),
    ].map(plain).filter(Boolean);
    const records: Record<string, ListingRecord> = Object.fromEntries(Object.keys(platforms).map((platform) =>
      [platform, listingRecord('unknown', ['No confirmed repository record'])]));
    Object.assign(records, trackedPlatformRecords(tracked[d.slug]), { ebay });
    const marketplace = marketplaceRecord(d.slug, d.marketplaceUrl, listed);
    if (marketplace && (!tracked[d.slug]?.facebook_marketplace || records.facebook_marketplace.status === 'unknown')) {
      records.facebook_marketplace = marketplace;
    }
    return [{
      slug: d.slug,
      sku: d.slug, // Same SKU as the shop's Product structured data.
      title,
      price: d.price,
      category: d.category,
      condition: plain(d.condition),
      description: [...new Set(description), pickup].join('\n\n'),
      images,
      platforms: records,
    }];
  }).sort((a, b) => b.price - a.price || a.slug.localeCompare(b.slug));

  return new Response(JSON.stringify({ version: 2, platforms, items }, null, 2), {
    headers: { 'Content-Type': 'application/json; charset=utf-8' },
  });
}
