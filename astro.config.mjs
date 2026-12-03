import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';

export default defineConfig({
  site: 'https://thriftyflippaz.com',
  integrations: [sitemap({ filter: (page) => !page.includes('/card/') && !page.includes('/post-card/') && !page.includes('/post-pack') })],
});
