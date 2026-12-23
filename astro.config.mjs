import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';
import { readdirSync, readFileSync, writeFileSync, existsSync, statSync, copyFileSync } from 'node:fs';
import { basename, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

// Search-only wording for available shop pages. The existing product template still
// controls the visible heading, social previews, structured data and stock status.
const searchCopy = JSON.parse(readFileSync(new URL('./src/data/product-search.json', import.meta.url), 'utf8'));
function productSearch(html, file, root) {
  const slug = basename(dirname(file));
  if (file !== join(root, 'shop', slug, 'index.html') || !Object.hasOwn(searchCopy, slug)) return html;
  const { title, description } = searchCopy[slug];
  const product = [...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)]
    .flatMap((match) => JSON.parse(match[1]))
    .find((entry) => entry?.['@type'] === 'Product' && entry.sku === slug);
  if (product?.offers?.availability !== 'https://schema.org/InStock') return html;
  const escape = (s) => s.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
  return html.replace(/<title>[^<]*<\/title>/, () => '<title>' + escape(title) + ' | Thrifty Flippaz</title>')
    .replace(/<meta name="description" content="[^"]*"/, () => '<meta name="description" content="' + escape(description) + '"');
}

// Internal links must use the final address (with the trailing slash). "/shop" answers with a
// 308 redirect to "/shop/", and Google Search Console reported 132 pages as "Page with redirect"
// (2026-12-03). After the build, add the slash to every internal href that points at a built page.
const trailingSlashLinks = {
  name: 'trailing-slash-links',
  hooks: {
    'astro:build:done': ({ dir, logger }) => {
      const root = fileURLToPath(dir);
      let fixed = 0;
      const walk = (d) => {
        for (const f of readdirSync(d)) {
          const p = join(d, f);
          if (statSync(p).isDirectory()) walk(p);
          else if (f.endsWith('.html')) {
            const html = readFileSync(p, 'utf8');
            const out = productSearch(html, p, root).replace(/href="(\/[^"#?]*?[^/"#?])([#?][^"]*)?"/g, (m, path, rest = '') => {
              if (/\.[a-z0-9]{2,5}$/i.test(path) || !existsSync(join(root, path, 'index.html'))) return m;
              fixed++;
              return `href="${path}/${rest}"`;
            });
            if (out !== html) writeFileSync(p, out);
          }
        }
      };
      walk(root);
      logger.info(`added trailing slash to ${fixed} internal links`);
    },
  },
};

// Astro renders fresh inventory into dist on each build. Mirror it to the requested local path.
const localFeedCopy = {
  name: 'local-feed-copy',
  hooks: {
    'astro:build:done': ({ dir }) => {
      copyFileSync(new URL('ops/local-feed.json', dir), 'public/ops/local-feed.json');
    },
  },
};

// Google Images: one image sitemap listing every item photo (scripts/fetch_item_photos.py) with the page it
// belongs to. Referenced from robots.txt. Only pages that were built and photos that exist are listed.
const imageSitemap = {
  name: 'image-sitemap',
  hooks: {
    'astro:build:done': ({ dir, logger }) => {
      const root = fileURLToPath(dir);
      let photos = {};
      try { photos = JSON.parse(readFileSync('src/data/item-photos.json', 'utf8')); } catch { photos = {}; }
      const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
      let urls = 0, imgs = 0;
      const body = Object.entries(photos).flatMap(([slug, list]) => {
        if (!list.length || !existsSync(join(root, 'shop', slug, 'index.html'))) return [];
        const shown = list.filter((p) => existsSync(join(root, p.src.replace(/^\//, ''))));
        if (!shown.length) return [];
        urls++; imgs += shown.length;
        return [`<url><loc>https://thriftyflippaz.com/shop/${esc(slug)}/</loc>${shown.map((p) => `<image:image><image:loc>https://thriftyflippaz.com${esc(p.src)}</image:loc></image:image>`).join('')}</url>`];
      });
      writeFileSync(join(root, 'sitemap-images.xml'),
        `<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">${body.join('')}</urlset>\n`);
      logger.info(`image sitemap: ${imgs} photos on ${urls} item pages`);
    },
  },
};

export default defineConfig({
  site: 'https://thriftyflippaz.com',
  integrations: [sitemap({ filter: (page) => !new URL(page).pathname.startsWith('/ops/') && !page.includes('/card/') && !page.includes('/post-card/') && !page.includes('/post-pack') && !page.includes('/insert') }), trailingSlashLinks, localFeedCopy, imageSitemap],
});
