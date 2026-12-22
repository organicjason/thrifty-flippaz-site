// Keep Meta's existing /feeds/catalog.xml and its retailer IDs unchanged.
// Derive Google's view directly from the same effective inventory and XML.
import { GET as catalog } from './catalog.xml.ts';
import { createHash } from 'node:crypto';

export async function GET() {
  const source = await catalog();
  if (!source.ok) throw new Error('Catalog generation failed');
  const xml = await source.text();
  const ids = new Set<string>();
  const google = xml.replace(/<g:id>([^<]*)<\/g:id>/g, (_, slug: string) => {
    if (!/^[a-zA-Z0-9_-]+$/.test(slug)) throw new Error('Unexpected catalog ID');
    const id = slug.length <= 50 ? slug : 'tf-' + createHash('sha256').update(slug).digest('hex').slice(0, 40);
    if (ids.has(id.toLowerCase())) throw new Error('Duplicate Google offer ID');
    ids.add(id.toLowerCase());
    return `<g:id>${id}</g:id>`;
  });
  if (!ids.size || ids.size !== xml.split('<item>').length - 1) {
    throw new Error('Missing Google offer IDs');
  }
  return new Response(google, { headers: { 'Content-Type': 'application/xml; charset=utf-8' } });
}
