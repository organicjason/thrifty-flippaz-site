/**
 * Guides as data (Jay 2026-12-07): the writer — AI or person — fills a JSON file in
 * src/content/guide-data/<slug>.json and never writes a heading, table, list or box.
 * This file owns the layout: every identification guide renders with the same sections,
 * in the same order, with the same wording around the data.
 *
 * Validation: `guideJson` is strict (unknown keys fail the build), so a PR with a
 * malformed guide can't pass Site check. Wording and cross-file checks: scripts/guide_lint.mjs.
 */
import { z } from 'astro:content';

const text = (min: number, max: number) => z.string().trim().min(min).max(max);

const figure = z.object({
  src: z.string().startsWith('/assets/guide-photos/'),
  alt: text(5, 200),
  caption: text(10, 300),
  width: z.number().int().positive(),
  height: z.number().int().positive(),
  credit: z.object({
    name: text(1, 120),
    url: z.string().url(),
    license: text(2, 40),
    licenseUrl: z.string().url(),
    via: text(2, 60),
  }).strict(),
  // Side-by-side pairs (two figures in a check) carry a tag: Older/Later or Real/Fake.
  tag: z.enum(['Older', 'Later', 'Real', 'Fake']).optional(),
}).strict();

const check = z.object({
  title: text(5, 70), // "Read every label inside" → rendered as "Check 1: Read every label inside"
  lead: text(20, 400), // what to look at and why, before the table
  rows: z.array(z.object({ see: text(3, 160), means: text(3, 400) }).strict()).min(2).max(10),
  callout: z.object({ kind: z.enum(['worth', 'flag']), text: text(20, 400) }).strict().optional(),
  note: text(20, 600).optional(), // one short paragraph after the table, if needed
  figures: z.array(figure).max(2).optional(),
}).strict();

export const guideJson = z.object({
  type: z.literal('identification'),
  slug: z.string().regex(/^[a-z0-9-]+$/),
  title: text(10, 120),
  category: z.literal('Identification'),
  order: z.number(),
  seoTitle: text(10, 60),
  seoDescription: text(50, 155),
  shop: z.array(z.string()).optional(),
  image: z.string().startsWith('/assets/').optional(), // cover image under the title
  // The "In short" box and the search snippet: the whole answer, 150–320 characters.
  answer: text(150, 320),
  intro: text(50, 500),
  itemWord: text(3, 20), // "pair", "piece", "bag": used in "What your pair is, and what to do"
  checks: z.array(check).min(3).max(7),
  results: z.array(z.object({ title: text(5, 80), shows: text(20, 400), do: text(20, 400) }).strict()).min(3).max(6),
  photosToTake: z.array(text(5, 160)).min(3).max(10),
  faqs: z.array(z.object({ q: text(10, 120), a: text(20, 450) }).strict()).min(2).max(4),
  sources: z.array(z.object({ title: text(3, 160), url: z.string().url() }).strict()).min(2),
  related: z.array(z.string().regex(/^[a-z0-9-]+$/)).min(1).max(4),
}).strict();

export type GuideJson = z.infer<typeof guideJson>;

const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const cell = (s: string) => s.replace(/\|/g, '\\|').replace(/\n+/g, ' ');

function figureHtml(slug: string, f: z.infer<typeof figure>): string {
  const tag = f.tag ? `<span class="tf-pair__tag${f.tag === 'Later' || f.tag === 'Fake' ? ' tf-pair__tag--later' : ''}">${f.tag}</span><br>` : '';
  const c = f.credit;
  return `<figure class="tf-idfig"><img src="${esc(f.src)}" alt="${esc(f.alt)}" width="${f.width}" height="${f.height}" loading="lazy" />`
    + `<figcaption>${tag}${esc(f.caption)}<span class="tf-idfig__credit">Photo: <a href="${esc(c.url)}" rel="noopener" target="_blank">${esc(c.name)}</a>, `
    + `<a href="${esc(c.licenseUrl)}" rel="license noopener" target="_blank">${esc(c.license)}</a>, via ${esc(c.via)}</span></figcaption></figure>`;
}

/** The fixed layout. Same headings, same order, every guide. */
export function renderGuideMarkdown(g: GuideJson, titleOf: (slug: string) => string): string {
  const w = g.itemWord;
  const verdict = `What your ${w} is, and what to do`;
  const anchor = verdict.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  const out: string[] = [];

  out.push(`${g.intro} Go through the ${g.checks.length} checks below with the ${w} in your hands, note what you see, then go to **[${verdict}](#${anchor})** at the end: it gives you one result and one next step.`);

  g.checks.forEach((c, i) => {
    out.push(`## Check ${i + 1}: ${c.title}`);
    out.push(c.lead);
    if (c.figures?.length === 2) out.push(`<div class="tf-pair">\n${c.figures.map((f) => figureHtml(g.slug, f)).join('\n')}\n</div>`);
    else if (c.figures?.length === 1) out.push(figureHtml(g.slug, c.figures[0]));
    out.push(['| What you see | What it means |', '| --- | --- |', ...c.rows.map((r) => `| **${cell(r.see)}** | ${cell(r.means)} |`)].join('\n'));
    if (c.note) out.push(c.note);
    if (c.callout) out.push(`> **${c.callout.kind === 'flag' ? 'Red flag' : 'Worth knowing'}:** ${c.callout.text}`);
  });

  out.push(`## ${verdict}`);
  out.push('Pick the result that matches what you noted.');
  g.results.forEach((r, i) => {
    out.push(`### Result ${i + 1}: ${r.title}`);
    out.push(`**Your ${w} shows:** ${r.shows}`);
    out.push(`**What to do:** ${r.do}`);
  });
  out.push(`**Photos to take** (for a second opinion or a listing):\n\n${g.photosToTake.map((p, i) => `${i + 1}. ${p}`).join('\n')}`);
  out.push('Send them through [the free photo check](/guides/is-my-item-worth-anything-send-a-photo-and-find-out/).');

  out.push('## Questions people ask next');
  g.faqs.forEach((f) => out.push(`### ${f.q}\n\n${f.a}`));

  out.push('## Sources');
  out.push(g.sources.map((s) => `* [${s.title}](${s.url})`).join('\n'));
  out.push(`Related: ${g.related.map((s) => `[${titleOf(s)}](/guides/${s}/)`).join(' · ')}`);
  return out.join('\n\n') + '\n';
}
