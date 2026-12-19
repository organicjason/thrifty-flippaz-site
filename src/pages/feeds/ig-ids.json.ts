/** Tiny post queue for the Cloudflare poster: just ids in posting order (keeps each run under the
 *  free plan's 10 ms CPU per cron run). Full post data: /feeds/ig/<id>.json. One flow: src/lib/postQueue.ts */
import { routinePostQueue } from '../../lib/postQueue';
export async function GET() {
  const q = await routinePostQueue();
  return new Response(JSON.stringify(q.map((x) => x.id)), { headers: { 'Content-Type': 'application/json' } });
}
