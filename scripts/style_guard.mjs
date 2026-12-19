#!/usr/bin/env node
// Design guard (Jay, Dec 8: "eradicate the old behavior"). Fails the Site check when:
//  1. any stylesheet other than src/styles/tf.css exists or is imported (the whole look lives in tf.css);
//  2. a color outside the palette appears in tf.css or in a page/component.
// Exceptions: the social-image pages (card, post-card, post-pack, insert) draw their own canvases,
// and the locked banner's radio shade #072a18. Add to ALLOW only with Jay's OK.
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

const PALETTE = ['#0b3d24', '#fff6e0', '#f6ebcd', '#ffc72c', '#c85a32', '#8a5a12', '#7a3218', '#3d3a30',
  '#fff', '#ffffff', '#000', '#000000', '#111', '#111111'];
const ALLOW = ['#072a18']; // locked banner (TF Radio display)
const EXEMPT = /src\/pages\/(card|post-card|post-pack|insert|ops)\b/;
const walk = (d) => readdirSync(d).flatMap((f) => { const p = join(d, f); return statSync(p).isDirectory() ? walk(p) : [p]; });
const errors = [];
const styles = walk('src/styles').filter((f) => f.endsWith('.css'));
for (const f of styles) if (!f.endsWith('tf.css')) errors.push(`${f}: extra stylesheet (the whole look lives in src/styles/tf.css)`);
for (const f of walk('src').filter((f) => /\.(astro|ts|tsx|jsx|css)$/.test(f))) {
  if (EXEMPT.test(f)) continue;
  const s = readFileSync(f, 'utf8');
  for (const m of s.matchAll(/import\s+['"]([^'"]+\.css)['"]/g)) if (!m[1].endsWith('tf.css')) errors.push(`${f}: imports ${m[1]}`);
  if (/<style[\s>]/.test(s) && !f.endsWith('.css')) errors.push(`${f}: page-level <style> block (put it in tf.css)`);
  s.split('\n').forEach((line, i) => {
    for (const h of line.match(/#[0-9a-fA-F]{3,8}\b/g) || []) {
      const c = h.toLowerCase();
      if (/^#[0-9]+$/.test(c) && !/color|background|border|fill|stroke|shadow/.test(line)) continue; // "#1", "#5" etc. in text
      if (!PALETTE.includes(c) && !ALLOW.includes(c)) errors.push(`${f}:${i + 1}: color ${h} is not in the palette`);
    }
  });
}
if (errors.length) { console.error(`style guard: ${errors.length} problem(s)\n` + errors.join('\n')); process.exit(1); }
console.log(`style guard: ok (${styles.length} stylesheet, palette only)`);
