import { existsSync, readFileSync } from 'node:fs';
import { isLocalStockAvailable, marketplaceRegistry, marketplaceStatus, parseMarketplaceRegistry } from '../../lib/marketplace-status';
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
  const listed = parseMarketplaceRegistry(readFileSync(marketplaceRegistry, 'utf8'));
  const feed = (await availableProducts()).flatMap((product) => {
    const d = product.data;
    if (isRestricted(product) || RESTRICTED.test([d.slug, d.keyMarks, d.image, product.body].join(' '))) return [];
    if (!Number.isFinite(d.price) || d.price < 0 ||
      !isLocalStockAvailable(d.stockNote)) return [];

    // The shop's primary photo is the canonical local asset.
    if (!d.image?.startsWith('/assets/') || !existsSync(`public${d.image}`)) return [];
    const image = new URL(d.image, SITE);
    if (image.origin !== SITE || !image.pathname.startsWith('/assets/')) return [];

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
    return [{
      slug: d.slug,
      sku: d.slug, // Same SKU as the shop's Product structured data.
      title,
      price: d.price,
      category: d.category,
      condition: plain(d.condition),
      facebook: marketplaceStatus(d, listed),
      description: [...new Set(description), pickup].join('\n\n'),
      images: [image.href],
    }];
  }).sort((a, b) => b.price - a.price || a.slug.localeCompare(b.slug));

  return new Response(JSON.stringify(feed, null, 2), {
    headers: { 'Content-Type': 'application/json; charset=utf-8' },
  });
}
