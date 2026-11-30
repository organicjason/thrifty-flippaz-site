/** Queue the nightly Instagram publisher reads: one grid post per available item, in shop order. */
import { availableProducts } from '../../lib/shop';
import { SITE, caption, altText } from '../../lib/social';
export async function GET() {
  const items = await availableProducts();
  const out = items.filter((p) => p.data.image).map((p) => ({
    id: p.data.slug,
    image_url: SITE + p.data.image,
    card_url: `${SITE}/card/${p.data.slug}/`,
    caption: caption(p),
    alt_text: altText(p),
    price: p.data.price,
    category: p.data.category,
    ebay_id: (p.data.ebayUrl || '').match(/itm\/(\d+)/)?.[1] ?? null,
  }));
  return new Response(JSON.stringify(out, null, 1), { headers: { 'Content-Type': 'application/json' } });
}
