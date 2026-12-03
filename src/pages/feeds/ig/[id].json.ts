/** One post (shop item, weekend sales, sold prices or guide) for the Cloudflare poster. One flow: src/lib/postQueue.ts */
import { postQueue } from '../../../lib/postQueue';
export async function getStaticPaths() {
  return (await postQueue()).map((it) => ({ params: { id: it.id }, props: { it } }));
}
export async function GET({ props }: { props: { it: unknown } }) {
  const { card, ...post } = props.it as Record<string, unknown>;
  return new Response(JSON.stringify(post), { headers: { 'Content-Type': 'application/json' } });
}
