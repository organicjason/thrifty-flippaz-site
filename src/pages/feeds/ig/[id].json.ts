/** One post-queue item (same fields as /feeds/instagram.json) for the Cloudflare poster. */
import { GET as full } from '../instagram.json';
export async function getStaticPaths() {
  const items = JSON.parse(await (await full()).text()) as Record<string, unknown>[];
  return items.map((it) => ({ params: { id: it.id as string }, props: { it } }));
}
export async function GET({ props }: { props: { it: unknown } }) {
  return new Response(JSON.stringify(props.it), { headers: { 'Content-Type': 'application/json' } });
}
