/** Tiny post queue for the Cloudflare poster: just ids in shop order (keeps each run under the
 *  free plan's 10 ms CPU per cron run). Full item data: /feeds/ig/<id>.json */
import { GET as full } from './instagram.json';
export async function GET() {
  const items = JSON.parse(await (await full()).text()) as { id: string }[];
  return new Response(JSON.stringify(items.map((x) => x.id)), { headers: { 'Content-Type': 'application/json' } });
}
