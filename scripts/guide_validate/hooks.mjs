// Resolve `astro:content` to the zod that Astro itself bundles, so the real guide schema runs in plain Node.
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
const require = createRequire(import.meta.url);
const astroZod = require.resolve('zod', { paths: [require.resolve('astro/package.json')] });
export async function resolve(spec, ctx, next) {
  if (spec === 'astro:content') return { url: new URL('./astro-content-shim.mjs', import.meta.url).href, shortCircuit: true };
  if (spec === 'astro-zod') return { url: pathToFileURL(astroZod).href, shortCircuit: true };
  return next(spec, ctx);
}
