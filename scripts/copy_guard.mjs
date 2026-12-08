#!/usr/bin/env node
// Copy guard (Jay, Dec 8: "There shouldn't be anything that sounds not human"). Reads the visible
// text of every built public page in dist/ and fails on contract words, internal process talk, and
// leftovers from drafts. Consignment is said one way: "We sell it for you and keep 35% when it sells.
// Doesn't sell? You owe nothing." Fine print lives on the Sell page only, in plain words.
// Run after `npm run build`. Add a phrase here when Jay flags one; remove one only with his OK.
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

const BANNED = [
  [/\bitemi[sz]ed statement/i, 'say "a statement every month"'],
  [/\bgross sale|\bof (the )?gross\b|\bof gross\b/i, 'say "35% when it sells"'],
  [/\b(from|of|out of) (the )?proceeds\b/i, 'say "comes out of the sale"'],
  [/\bcommission (is|of) \$|\bgoes to the owner\b|\brun your own numbers\b/i, 'no payout math'],
  [/inherited-collection guide/i, 'link with plain words, e.g. "how consignment works"'],
  [/\bcalculator in the prototype|figures shown at the default/i, 'leftover draft text'],
  [/consignment percentage|guide for the split|guide split/i, 'say "keep 35% when it sells"'],
  [/\bsold[- ]comps?\b|\bsell-through\b/i, 'say "recent sold prices" / "how fast it sells"'],
  [/\blotted\b|\bget(s)? lotted\b/i, 'say "sold together as a bundle"'],
  [/referral partners?|business model|hybrid estate-sale|national seller platform/i, 'internal process talk'],
  [/\binitial opinion\b|we reserve the right|case-by-case basis/i, 'legal-sounding, say it plainly'],
  [/\boriginal post\b|\bfor a \w+ \d{4} post\b|post marks it/i, 'archive bookkeeping, describe the item instead'],
  [/\bflagged by\b/i, 'say "Who says so"'],
  [/\bsource-backed\b|\broute-ready\b/i, 'say what it means for the shopper'],
];
const SKIP = /\/(card|post-card|post-pack|insert|ops|feeds)\//;
const walk = (d) => readdirSync(d).flatMap((f) => { const p = join(d, f); return statSync(p).isDirectory() ? walk(p) : [p]; });
const text = (html) => html
  .replace(/<(script|style|noscript|svg)[\s\S]*?<\/\1>/gi, ' ')
  .replace(/<[^>]+>/g, ' ')
  .replace(/&[a-z#0-9]+;/gi, ' ')
  .replace(/\s+/g, ' ');

const errors = [];
for (const f of walk('dist').filter((f) => f.endsWith('.html'))) {
  if (SKIP.test(`/${f}`)) continue;
  const t = text(readFileSync(f, 'utf8'));
  for (const [re, fix] of BANNED) {
    const m = t.match(re);
    if (m) errors.push(`${f}: "${t.slice(Math.max(0, m.index - 50), m.index + m[0].length + 30).trim()}" (${fix})`);
  }
}
if (errors.length) {
  console.error(errors.join('\n'));
  console.error(`\ncopy guard: ${errors.length} line(s) that don't sound human. Rewrite them plainly (docs/NOW.md, site voice).`);
  process.exit(1);
}
console.log('copy guard: ok (plain voice on every public page)');
