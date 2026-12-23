/**
 * Every guide, whichever way it's written: Markdown (src/content/guides/*.md) or data
 * (src/content/guide-data/*.json, laid out by src/lib/guideTemplate.ts). Pages and feeds
 * read guides only through here, so a guide moved to JSON keeps its URL, feeds and links.
 */
import { getCollection } from 'astro:content';
import { renderGuideMarkdown } from './guideTemplate';

import shopDefaults from '../data/guide-shop.json';

// Merchandising defaults follow the guide slug across formats. Explicit choices,
// including an empty list, always win. The template filters for live stock.
const shopBySlug = new Map(Object.entries(shopDefaults));

export interface Guide {
  data: {
    title: string; slug: string; category: string; snippet: string; order: number;
    image?: string; jumpPills?: boolean; seoTitle?: string; seoDescription?: string; shop?: string[];
  };
  body: string;
  source: 'markdown' | 'json';
}

let cache: Promise<Guide[]> | null = null;

export function allGuides(): Promise<Guide[]> {
  cache ??= (async () => {
    const md = await getCollection('guides');
    const js = await getCollection('guideData');
    const titles = new Map<string, string>([
      ...md.map((g) => [g.data.slug, g.data.title] as [string, string]),
      ...js.map((g) => [g.data.slug, g.data.title] as [string, string]),
    ]);
    const titleOf = (slug: string) => {
      const t = titles.get(slug);
      if (!t) throw new Error(`guide-data: related guide "${slug}" doesn't exist`);
      return t;
    };
    const fromJson: Guide[] = js.map((e) => {
      const g = e.data;
      if (e.id !== g.slug) throw new Error(`guide-data/${e.id}.json: file name must equal its slug "${g.slug}"`);
      return {
        data: { title: g.title, slug: g.slug, category: g.category, snippet: g.answer, order: g.order,
          seoTitle: g.seoTitle, seoDescription: g.seoDescription, shop: g.shop, image: g.image },
        body: renderGuideMarkdown(g, titleOf),
        source: 'json',
      };
    });
    const dup = fromJson.find((j) => md.some((m) => m.data.slug === j.data.slug));
    if (dup) throw new Error(`guide "${dup.data.slug}" exists as both Markdown and JSON: delete the .md`);
    const guides: Guide[] = [...md.map((g) => ({ data: g.data, body: g.body ?? '', source: 'markdown' as const })), ...fromJson];
    for (const guide of guides) {
      const words = shopBySlug.get(guide.data.slug);
      if (words && guide.data.shop === undefined) guide.data = { ...guide.data, shop: words };
    }
    return guides;
  })();
  return cache;
}
