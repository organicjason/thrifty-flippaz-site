/** Queue the nightly Instagram publisher reads: one grid post per available item, in shop order. */
import { availableProducts } from '../../lib/shop';
import { SITE, caption, altText } from '../../lib/social';
import { readFileSync } from 'node:fs';

// All listing photos from the nightly eBay API pull (fetched into the build by cloudflare-pages.yml).
let EBAY: Record<string, { images?: string[] }> = {};
try { EBAY = JSON.parse(readFileSync('src/data/ebay-items.json', 'utf8')); } catch { EBAY = {}; }
export async function GET() {
  const items = await availableProducts();
  const out = items.filter((p) => p.data.image).map((p) => {
    const ebay_id = (p.data.ebayUrl || '').match(/itm\/(\d+)/)?.[1] ?? null;
    const imgs = ((ebay_id && EBAY[ebay_id]?.images) || []).filter(Boolean).slice(0, 10);
    return {
    id: p.data.slug,
    image_url: SITE + p.data.image,
    card_url: `${SITE}/card/${p.data.slug}/`,
    caption: caption(p),
    alt_text: altText(p),
    price: p.data.price,
    category: p.data.category,
    ebay_id,
    images: imgs.length >= 2 ? imgs : [SITE + p.data.image],
  };
  });
  return new Response(JSON.stringify(out, null, 1), { headers: { 'Content-Type': 'application/json' } });
}
