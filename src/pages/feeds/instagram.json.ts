/** Shop items for Reels/Marketplace tools (restricted imagery left out). The live post queue is /feeds/ig-ids.json (src/lib/postQueue.ts). */
import { availableProducts } from '../../lib/shop';
import { isRestricted } from '../../lib/postQueue';
import { SITE, caption, altText } from '../../lib/social';
import { readFileSync } from 'node:fs';

// All listing photos from the nightly eBay API pull (fetched into the build by cloudflare-pages.yml).
let EBAY: Record<string, { images?: string[] }> = {};
try { EBAY = JSON.parse(readFileSync('src/data/ebay-items.json', 'utf8')); } catch { EBAY = {}; }
export async function GET() {
  const items = await availableProducts();
  const out = items.filter((p) => p.data.image && !isRestricted(p)).map((p) => {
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
    // Reel text: real listing fields only (never made up)
    reel: {
      title: p.data.title.split(' — ')[0],
      detail: p.data.title.split(' — ').slice(1).join(' — ') || null,
      maker: p.data.maker && !/unknown|unbranded|unmarked|not stated|assorted/i.test(p.data.maker) ? p.data.maker.split(/[,;(]/)[0].trim() : null,
      era: p.data.era && !/unknown|not stated/i.test(p.data.era) ? p.data.era : null,
      condition: p.data.condition ? p.data.condition.split(/\s[—-]\s/)[0].trim() : null,
    },
  };
  });
  return new Response(JSON.stringify(out, null, 1), { headers: { 'Content-Type': 'application/json' } });
}
