// Builds the public live-status file the website reads in the browser.
//
//   node scripts/export-status.mjs [output-path]
//
// Reads the product files and src/data/sold-overrides.json and writes
// { version, updated, sold: [slug], price: { slug: number } }.
// Only slugs, prices and sold flags leave the repo: buyer names, order
// numbers and notes in the override file are never copied.

import { readFileSync, readdirSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';

const root = new URL('..', import.meta.url).pathname;
const out = process.argv[2] || join(root, 'status-out', 'status.json');

function frontmatter(text) {
  const m = text.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  const data = {};
  if (!m) return data;
  for (const line of m[1].split(/\r?\n/)) {
    const kv = line.match(/^([A-Za-z][\w]*):\s*(.*)$/);
    if (!kv) continue;
    let v = kv[2].trim();
    if (/^".*"$/.test(v) || /^'.*'$/.test(v)) v = v.slice(1, -1);
    data[kv[1]] = v;
  }
  return data;
}

function ebayId(d) {
  for (const url of [d.listingUrl, d.ebayUrl]) {
    const m = url && url.match(/ebay\.com\/itm\/(\d+)/);
    if (m) return m[1];
  }
  return null;
}

const overrides = JSON.parse(
  readFileSync(join(root, 'src/data/sold-overrides.json'), 'utf8'),
).items || {};

const dir = join(root, 'src/content/products');
const sold = [];
const price = {};
for (const file of readdirSync(dir).filter((f) => f.endsWith('.md'))) {
  const d = frontmatter(readFileSync(join(dir, file), 'utf8'));
  if (!d.slug) continue;
  const id = ebayId(d);
  const isSold = d.status === 'sold' || (id && overrides[id]) || overrides[d.slug];
  if (isSold) sold.push(d.slug);
  const p = Number(d.price);
  if (Number.isFinite(p)) price[d.slug] = p;
}

sold.sort();
const status = { version: 1, updated: new Date().toISOString(), sold, price };
mkdirSync(dirname(out), { recursive: true });
writeFileSync(out, JSON.stringify(status, null, 2) + '\n');
console.log(`Wrote ${out}: ${sold.length} sold, ${Object.keys(price).length} priced`);
