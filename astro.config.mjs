import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';
import { readdirSync, readFileSync, writeFileSync, existsSync, statSync, copyFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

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
            const out = html.replace(/href="(\/[^"#?]*?[^/"#?])([#?][^"]*)?"/g, (m, path, rest = '') => {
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

export default defineConfig({
  site: 'https://thriftyflippaz.com',
  integrations: [sitemap({ filter: (page) => !new URL(page).pathname.startsWith('/ops/') && !page.includes('/card/') && !page.includes('/post-card/') && !page.includes('/post-pack') && !page.includes('/insert') }), trailingSlashLinks, localFeedCopy],
});
