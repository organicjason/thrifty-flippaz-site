import { marked } from 'marked';

function slugify(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9\s-]/g, '')
    .trim()
    .replace(/\s+/g, '-');
}

// Headings get stable ids so jump-to pills can link to them.
marked.use({
  renderer: {
    heading({ tokens, depth }: { tokens: any[]; depth: number }) {
      const text = this.parser.parseInline(tokens);
      const id = slugify(text.replace(/<[^>]+>/g, ''));
      return `<h${depth} id="${id}">${text}</h${depth}>\n`;
    },
  },
});

export function renderMarkdown(md: string): string {
  return marked.parse(md, { async: false }) as string;
}

/**
 * Render a guide body:
 * - Tables whose header mentions "sold" are wrapped in a <figure> labeled
 *   "Sold Prices — Not Asking Prices". Other tables render plain.
 * - The FAQ section (heading "## Questions ... ask next" — every guide's
 *   questions section uses that form) is rendered as <details>
 *   accordions, one per "###" question.
 * - Also returns the page's H2 sections (id + text) so the jump-to pills
 *   can link to headings that actually exist on the page.
 */
export function renderGuideBody(md: string, topic = ''): {
  main: string;
  faq: string;
  tail: string;
  related: { href: string; text: string }[];
  sections: { id: string; text: string }[];
} {
  // Commons sometimes appends a photographer's email request to the display
  // name. Keep the attribution and both links, without publishing that request.
  md = md.replace(
    /(<span class="tf-idfig__credit">Photo: <a [^>]+>)([^<]*)(<\/a>)/g,
    (_credit, opening: string, creator: string, closing: string) => {
      if (!creator.includes('@')) return _credit;
      const author = creator.split(/\s+(?:I(?:'|&#x27;|’)d appreciate|please (?:e?mail|contact)|contact me)\b/i)[0].trim();
      if (!author || author.includes('@')) return _credit;
      return opening + author.replace(/^(.+) \(\1\)$/, '$1') + closing;
    }
  );
  // The trailing "Related: [a](/guides/x/) · [b](/guides/y/)" line becomes cards in the template.
  const related: { href: string; text: string }[] = [];
  md = md.replace(/^Related:\s*(.+)$/m, (_m, line: string) => {
    for (const r of line.matchAll(/\[([^\]]+)\]\((\/guides\/[^)\s]+)\)/g)) related.push({ text: r[1], href: r[2] });
    return '';
  });
  const faqMatch = md.match(/^##\s+Questions\b.*$/im);
  let mainMd = md;
  let faqMd = '';
  let tailMd = '';
  if (faqMatch && faqMatch.index !== undefined) {
    mainMd = md.slice(0, faqMatch.index).trim();
    faqMd = md.slice(faqMatch.index).trim();
    // The FAQ ends at the next "## " heading (Sources etc.), which renders after it, not inside the last answer.
    const next = faqMd.slice(3).search(/^##\s/m);
    if (next !== -1) {
      tailMd = faqMd.slice(next + 3).trim();
      faqMd = faqMd.slice(0, next + 3).trim();
    }
  }

  let main = renderMarkdown(mainMd);
  // Label sold-price tables (a header cell that says "sold") as sold
  // prices, not asking prices. Identification, routing and time tables
  // carry no prices, so they get no price caption.
  main = main.replace(/<table>([\s\S]*?)<\/table>/g, (m, inner) => {
    const head = (inner.match(/<thead>([\s\S]*?)<\/thead>/) || [, ''])[1];
    if (!/sold/i.test(head.replace(/<[^>]+>/g, ' '))) return m;
    return `<figure class="sold-comp-table"><figcaption>Sold Prices — Not Asking Prices</figcaption><table>${inner}</table></figure>`;
  });

  // Wide tables scroll sideways inside their own box on phones instead of widening the page.
  main = main.replace(/<table>/g, '<div class="guide-table"><table>').replace(/<\/table>/g, '</table></div>');

  // Short label lines written above a heading ("The local angle", "Real numbers") render as a small
  // section label, not a stray paragraph; one left dangling at the very end is dropped.
  main = main
    .replace(/<p>([^<.?!:]{1,40})<\/p>\s*(<h2 )/g, '<p class="tf-eyebrow guide-kicker">$1</p>\n$2')
    .replace(/<p>([^<.?!:]{1,40})<\/p>\s*$/, '');
  // "Still not sure?" box (copied from the best ID guides' mid-article check box): right before the
  // section that turns the checks into a verdict or checklist, or before the last section if none matches.
  const sms = `sms:+17075603071?&body=${encodeURIComponent(topic ? `Hi! I checked your guide "${topic}" and I'm still not sure. Here are photos of mine:` : '')}`;
  const midcta = `<aside class="tf-midcta" aria-label="Still not sure?"><p class="tf-midcta__h">Checked every point and still not sure?</p><p>Text clear photos of the labels and marks to 707-560-3071. We'll tell you what you have, free.</p><a class="btn" href="${sms}">Text your photos →</a></aside>\n`;
  const h2s = [...main.matchAll(/<h2 id="[^"]+">([\s\S]*?)<\/h2>/g)];
  const target = h2s.find((h) => /what (your|you have|it is)|result|doesn.t prove|checklist|decide/i.test(h[1])) ?? (h2s.length > 3 ? h2s[h2s.length - 1] : undefined);
  if (target && target.index !== undefined) main = main.slice(0, target.index) + midcta + main.slice(target.index);

  // Callout boxes: a blockquote that opens with **Worth knowing:** / **Tip:** or **Red flag:**.
  main = main
    .replace(/<blockquote>(\s*<p><strong>(?:Worth knowing|Tip)\b)/g, '<blockquote class="tf-callout">$1')
    .replace(/<blockquote>(\s*<p><strong>Red flag\b)/g, '<blockquote class="tf-callout tf-callout--flag">$1');

  let faq = '';
  if (faqMd) {
    // Split the FAQ section on ### question headings.
    const parts = faqMd.split(/^###\s+/m);
    const items: string[] = [];
    for (const part of parts.slice(1)) {
      const nl = part.indexOf('\n');
      const question = nl === -1 ? part.trim() : part.slice(0, nl).trim();
      const answerMd = nl === -1 ? '' : part.slice(nl + 1).trim();
      if (!question) continue;
      const answer = renderMarkdown(answerMd);
      items.push(
        `<details class="accordion faq-item"><summary>${question}</summary><div class="accordion-body">${answer}</div></details>`,
      );
    }
    // Any intro text before the first ### question.
    const intro = parts[0].replace(/^##\s+.*$/m, '').trim();
    const introHtml = intro ? renderMarkdown(intro) : '';
    faq = introHtml + items.join('\n');
  }

  // H2 sections of the rendered body, for jump-to pills.
  const sections = [...main.matchAll(/<h2 id="([^"]+)">([\s\S]*?)<\/h2>/g)].map(
    (m) => ({ id: m[1], text: m[2].replace(/<[^>]+>/g, '').replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/&amp;/g, '&').trim() }),
  );

  const tail = tailMd ? renderMarkdown(tailMd) : '';
  return { main, faq, tail, related, sections };
}
