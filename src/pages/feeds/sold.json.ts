/** Verified recent sales for the "Just sold" Stories (scripts/make_media.py draws the cards).
 *  Only what recent-sales.json / sold-overrides.json record: title, date, where, photo. */
import { recentlySold } from '../../lib/shop';
import { SITE } from '../../lib/social';
export async function GET() {
  const sales = (await recentlySold(20)).filter((s) => s.image && s.slug).map((s) => ({
    slug: s.slug,
    title: s.title,
    date: s.date,
    where: s.where ?? null,
    image: s.image!.startsWith('http') ? s.image : SITE + s.image,
  }));
  return new Response(JSON.stringify(sales, null, 1), { headers: { 'Content-Type': 'application/json' } });
}
