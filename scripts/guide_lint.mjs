#!/usr/bin/env node
/**
 * Guide linter (runs in Site check on every PR). Structure and lengths are enforced by the
 * strict schema in src/lib/guideTemplate.ts at build time; this checks what a schema can't:
 *   - writers fill fields, they don't write layout: no headings, tables, lists, HTML blocks or
 *     raw newlines inside any text field (inline **bold** and [links](…) are fine);
 *   - no vague or filler wording (FAIL list), soft hedges are listed as warnings;
 *   - related guides exist; figure images exist; sources are https; slug = file name;
 *     no guide exists as both Markdown and JSON.
 *   node scripts/guide_lint.mjs        exit 1 on any failure
 */
import fs from 'node:fs';
import path from 'node:path';

const root = path.dirname(path.dirname(new URL(import.meta.url).pathname));
const dataDir = path.join(root, 'src/content/guide-data');
const mdDir = path.join(root, 'src/content/guides');

const FAIL_WORDS = /\b(it is believed|it's believed|might be|may have been|perhaps|reportedly|it is said|some say|allegedly|please inspect|not confirmed|unverified|no comps found|one of each|one-off|one only)\b/i;
const WARN_WORDS = /\b(usually|often|probably|generally|likely|typically|possibly)\b/i;
const LAYOUT = [
  [/\n/, 'a line break (one field = one paragraph)'],
  [/^\s*#{1,6}\s/m, 'a heading'],
  [/^\s*\|.*\|/m, 'a table'],
  [/^\s*([-*+]|\d+\.)\s/m, 'a list'],
  [/<\/?(h\d|table|tr|td|ul|ol|li|div|section|figure|img|blockquote)\b/i, 'an HTML block'],
  [/^\s*>/m, 'a blockquote'],
];

const mdSlugs = new Set(fs.readdirSync(mdDir).filter((f) => f.endsWith('.md')).map((f) => f.slice(0, -3)));
const files = fs.existsSync(dataDir) ? fs.readdirSync(dataDir).filter((f) => f.endsWith('.json')) : [];
const jsonSlugs = new Set(files.map((f) => f.slice(0, -5)));
const errors = [];
const warnings = [];

function walk(v, at, file) {
  if (typeof v === 'string') {
    if (at.endsWith('.url') || at.endsWith('.licenseUrl') || at.endsWith('.src')) return;
    for (const [re, what] of LAYOUT) if (re.test(v)) errors.push(`${file} ${at}: contains ${what}; the template does layout, fields hold text only`);
    const bad = v.match(FAIL_WORDS);
    if (bad) errors.push(`${file} ${at}: vague or banned wording "${bad[0]}"`);
    const soft = v.match(WARN_WORDS);
    if (soft) warnings.push(`${file} ${at}: "${soft[0]}" — keep only if the source says it that way`);
  } else if (Array.isArray(v)) v.forEach((x, i) => walk(x, `${at}[${i}]`, file));
  else if (v && typeof v === 'object') for (const [k, x] of Object.entries(v)) walk(x, at ? `${at}.${k}` : k, file);
}

for (const f of files) {
  let g;
  try { g = JSON.parse(fs.readFileSync(path.join(dataDir, f), 'utf8')); } catch (e) { errors.push(`${f}: not valid JSON (${e.message})`); continue; }
  const slug = f.slice(0, -5);
  if (g.slug !== slug) errors.push(`${f}: slug "${g.slug}" must equal the file name`);
  if (mdSlugs.has(slug)) errors.push(`${f}: src/content/guides/${slug}.md still exists; delete it (one source per guide)`);
  for (const r of g.related ?? []) if (!mdSlugs.has(r) && !jsonSlugs.has(r)) errors.push(`${f}: related guide "${r}" doesn't exist`);
  for (const s of g.sources ?? []) if (!/^https:\/\//.test(s.url ?? '')) errors.push(`${f}: source "${s.title}" needs an https URL`);
  for (const c of g.checks ?? []) for (const fig of c.figures ?? []) {
    if (!fs.existsSync(path.join(root, 'public', fig.src))) errors.push(`${f}: figure ${fig.src} not found in public/`);
    if ((c.figures.length === 2) !== Boolean(fig.tag)) errors.push(`${f}: check "${c.title}": a pair needs a tag on both figures, a single figure none`);
  }
  walk(g, '', f);
}

for (const w of warnings) console.log(`warning: ${w}`);
for (const e of errors) console.log(`::error::${e}`);
console.log(`guide lint: ${files.length} JSON guide(s), ${errors.length} error(s), ${warnings.length} warning(s)`);
process.exit(errors.length ? 1 : 0);
