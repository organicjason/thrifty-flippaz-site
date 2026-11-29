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
export function renderGuideBody(md: string): {
  main: string;
  faq: string;
  sections: { id: string; text: string }[];
} {
  const faqMatch = md.match(/^##\s+Questions\b.*$/im);
  let mainMd = md;
  let faqMd = '';
  if (faqMatch && faqMatch.index !== undefined) {
    mainMd = md.slice(0, faqMatch.index).trim();
    faqMd = md.slice(faqMatch.index).trim();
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
    (m) => ({ id: m[1], text: m[2].replace(/<[^>]+>/g, '').trim() }),
  );

  return { main, faq, sections };
}
