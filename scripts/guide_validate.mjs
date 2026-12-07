#!/usr/bin/env node
/**
 * Check guide JSON files against the real schema (src/lib/guideTemplate.ts) without a site build.
 *   node --experimental-strip-types --import ./scripts/guide_validate/register.mjs scripts/guide_validate.mjs [file.json ...]
 * No files = every file in src/content/guide-data/. Exit 1 on any invalid file.
 */
import fs from 'node:fs';
import path from 'node:path';
const { guideJson } = await import('../src/lib/guideTemplate.ts');
const dir = path.join(path.dirname(new URL(import.meta.url).pathname), '..', 'src/content/guide-data');
const files = process.argv.slice(2).length ? process.argv.slice(2) : fs.readdirSync(dir).filter((f) => f.endsWith('.json')).map((f) => path.join(dir, f));
let bad = 0;
for (const f of files) {
  let data;
  try { data = JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { console.log(`✗ ${path.basename(f)}: not valid JSON (${e.message})`); bad++; continue; }
  const r = guideJson.safeParse(data);
  if (r.success) console.log(`✓ ${path.basename(f)}`);
  else { bad++; console.log(`✗ ${path.basename(f)}`); for (const i of r.error.issues) console.log(`    ${i.path.join('.') || '(root)'}: ${i.message}`); }
}
process.exit(bad ? 1 : 0);
