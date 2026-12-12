/**
 * Product feed for Meta Commerce Manager (Instagram/Facebook Shop) and Google
 * Merchant Center free listings. RSS 2.0 + g: namespace; both read it on a schedule.
 */
import { allProducts } from '../../lib/shop';
import { SITE, lede, googleCondition } from '../../lib/social';
const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const GCAT: Record<string, string> = {
  clothes: 'Apparel & Accessories',
  antiques: 'Arts & Entertainment > Hobbies & Creative Arts > Collectibles',
  coins: 'Arts & Entertainment > Hobbies & Creative Arts > Collectibles > Coins & Currency',
  stickers: 'Arts & Entertainment > Hobbies & Creative Arts > Collectibles',
};
export async function GET() {
  const items = (await allProducts()).filter((p) => p.data.image);
  const xml = `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:g="http://base.google.com/ns/1.0"><channel>
<title>Thrifty Flippaz</title><link>${SITE}</link><description>Vintage and collectible finds from Santa Cruz</description>
${items.map((p) => {
  const d = p.data;
  const available = d.status === 'available';
  return `<item>
<g:id>${esc(d.slug)}</g:id>
<g:title>${esc(d.title.slice(0, 150))}</g:title>
<g:description>${esc((lede(p, 4800) || d.title) + (d.condition ? ' Condition: ' + d.condition + '.' : ''))}</g:description>
<g:link>${SITE}/shop/${esc(d.slug)}/</g:link>
<g:image_link>${SITE}${esc(d.image!)}</g:image_link>
<g:availability>${available ? 'in stock' : 'out of stock'}</g:availability>
<g:condition>${googleCondition(p)}</g:condition>
<g:price>${d.price.toFixed(2)} USD</g:price>
${typeof d.shipping === 'number' ? `<g:shipping><g:country>US</g:country><g:service>USPS</g:service><g:price>${d.shipping.toFixed(2)} USD</g:price></g:shipping>` : ''}
${d.maker && !/unknown|unbranded|unmarked|not stated/i.test(d.maker) ? `<g:brand>${esc(d.maker.slice(0, 100))}</g:brand>` : '<g:identifier_exists>no</g:identifier_exists>'}
<g:google_product_category>${esc(GCAT[d.category] ?? 'Arts & Entertainment')}</g:google_product_category>
<g:product_type>${esc(d.category)}</g:product_type>
</item>`;
}).join('\n')}
</channel></rss>`;
  return new Response(xml, { headers: { 'Content-Type': 'application/xml; charset=utf-8' } });
}
