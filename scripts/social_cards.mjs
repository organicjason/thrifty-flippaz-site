// Render content-post cards (weekend sales, sold prices, guides) to JPEG for the one post queue.
// Run after `npm run build`: node scripts/social_cards.mjs [distDir]
// Serves dist/ locally and renders each card twice: a 1080x1350 feed card and a
// separately composed 1080x1920 Story card. A failed render stops the deployment
// (dist/feeds/ig-ids.json), so the poster never posts a missing image. Needs playwright + chromium.
import { createServer } from 'node:http';
import { readFileSync, existsSync, mkdirSync, statSync } from 'node:fs';
import { join, extname, resolve } from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const dist = resolve(process.argv[2] || 'dist');
const TYPES = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json',
  '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp', '.svg': 'image/svg+xml', '.woff2': 'font/woff2' };

const server = createServer((req, res) => {
  let p = join(dist, decodeURIComponent(req.url.split('?')[0]));
  if (existsSync(p) && statSync(p).isDirectory()) p = join(p, 'index.html');
  if (!existsSync(p)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': TYPES[extname(p)] || 'application/octet-stream' });
  res.end(readFileSync(p));
}).listen(0);
const base = `http://127.0.0.1:${server.address().port}`;

const ids = JSON.parse(readFileSync(join(dist, 'feeds/ig-ids.json'), 'utf8'));
const content = ids.filter((id) => existsSync(join(dist, 'post-card', id, 'index.html')));
mkdirSync(join(dist, 'assets/tf/posts'), { recursive: true });
mkdirSync(join(dist, 'assets/tf/stories'), { recursive: true });
const browser = await chromium.launch(process.env.CHROMIUM_PATH
  ? { executablePath: process.env.CHROMIUM_PATH }
  : {});
const page = await browser.newPage({ viewport: { width: 1080, height: 1350 }, deviceScaleFactor: 1 });
// Catch the exact kind of layout failure that shows up only when Meta crops a
// portrait into a square, or when a long product title collides with its photo.
async function assertItemLayout(card, story = false) {
  const ok = await card.evaluate((node, story) => {
    if (!node.classList.contains('item')) return true;
    const rect = selector => node.querySelector(selector).getBoundingClientRect();
    const top = story ? 250 : 135, bottom = story ? 1670 : 1215;
    const header = rect('.item-header'), title = rect('.item-title');
    const photo = rect('.item-photo'), price = rect('.item-price'), foot = rect('.foot');
    return header.top >= top && header.bottom <= title.top &&
      title.bottom <= photo.top && photo.bottom <= price.top &&
      price.bottom <= foot.top && foot.bottom <= bottom &&
      getComputedStyle(node.querySelector('.item-photo img')).imageOrientation === 'from-image';
  }, story);
  if (!ok) throw new Error('item title/photo/price/footer outside safe composition');
}
const failed = [];
for (const id of content) {
  try {
    await page.goto(`${base}/post-card/${id}/`, { waitUntil: 'networkidle', timeout: 30000 });
    await page.evaluate(() => document.fonts.ready);
    const ok = await page.evaluate(() => [...document.images].every((i) => i.complete && i.naturalWidth > 0));
    if (!ok) throw new Error('image did not load');
    const card = page.locator('#card');
    await assertItemLayout(card);
    await card.screenshot({ path: join(dist, 'assets/tf/posts', `${id}.jpg`), type: 'jpeg', quality: 90 });
    await card.evaluate((node) => node.classList.add('story'));
    const size = await card.evaluate((node) => ({ width: node.offsetWidth, height: node.offsetHeight }));
    if (size.width !== 1080 || size.height !== 1920) throw new Error(`bad story canvas ${size.width}x${size.height}`);
    await assertItemLayout(card, true);
    await card.screenshot({ path: join(dist, 'assets/tf/stories', `${id}.jpg`), type: 'jpeg', quality: 90 });
  } catch (e) { failed.push(id); console.log(`card failed: ${id}: ${e.message}`); }
}
await browser.close();
server.close();
if (failed.length) {
  throw new Error(`Post-card rendering failed for ${failed.length}/${content.length}: ${failed.slice(0, 12).join(', ')}`);
}
console.log(`cards: ${content.length} feed + story pairs rendered, 0 failed`);
