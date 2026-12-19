import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { createReadStream } from 'node:fs';
import { stat, mkdir, readFile } from 'node:fs/promises';
import { resolve, sep, extname } from 'node:path';
import { chromium } from 'playwright';

const dist = resolve('dist');
const sessions = JSON.parse(await readFile('src/data/meditative-sounds.json', 'utf8'));
const mime = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.jpg': 'image/jpeg', '.webp': 'image/webp', '.png': 'image/png', '.mp4': 'video/mp4', '.json': 'application/json' };
const server = createServer(async (request, response) => {
  try {
    const url = new URL(request.url, 'http://localhost');
    let file = resolve(dist, '.' + decodeURIComponent(url.pathname));
    if (file !== dist && !file.startsWith(dist + sep)) throw Error('outside build');
    if ((await stat(file)).isDirectory()) file = resolve(file, 'index.html');
    const { size } = await stat(file);
    const range = /^bytes=(\d+)-(\d*)$/.exec(request.headers.range || '');
    const headers = { 'Content-Type': mime[extname(file)] || 'application/octet-stream', 'Accept-Ranges': 'bytes' };
    if (range) {
      const start = Number(range[1]), end = Math.min(size - 1, range[2] ? Number(range[2]) : size - 1);
      if (start > end) { response.writeHead(416); response.end(); return; }
      response.writeHead(206, { ...headers, 'Content-Range': `bytes ${start}-${end}/${size}`, 'Content-Length': end - start + 1 });
      createReadStream(file, { start, end }).pipe(response);
    } else {
      response.writeHead(200, { ...headers, 'Content-Length': size });
      createReadStream(file).pipe(response);
    }
  } catch { response.writeHead(404); response.end(); }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const origin = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({ headless: true });
await mkdir('meditative-sounds-previews', { recursive: true });
try {
  for (const width of [390, 1280]) {
    const page = await browser.newPage({ viewport: { width, height: 880 } });
    await page.goto(origin + '/');
    const entry = page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Meditative Moments' });
    // The existing phone navigation is horizontally scrollable.
    await entry.scrollIntoViewIfNeeded();
    await entry.click();
    await page.waitForURL('**/meditative-moments/');
    assert.equal(await page.locator('.portal-poster').count(), sessions.length);
    assert.equal((await page.locator('h1').textContent()).trim(), 'Meditative Moments.');
    assert.equal(await page.locator('.tf-banner__nav [aria-current="page"]').textContent(), 'Meditative Moments');
    assert.equal(await page.locator('video').getAttribute('src'), null);
    // Capture the settled destination, not the two pages composited by Astro's view transition.
    await page.goto(origin + '/meditative-moments/', { waitUntil: 'load' });
    await page.evaluate(async () => {
      const images = [...document.querySelectorAll('.portal-poster img')];
      images.forEach(img => img.loading = 'eager');
      await Promise.all(images.map(img => img.decode()));
      await document.fonts.ready;
    });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'horizontal page overflow');
    await page.screenshot({ path: `meditative-sounds-previews/${width}.png`, fullPage: true, animations: 'disabled' });
    for (const session of sessions) {
      const href = '/assets/tf/meditative-sounds/' + session.slug + '.mp4';
      const link = page.locator('.portal-poster[href="' + href + '"]');
      await link.click();
      const dialog = page.locator('.portal-player');
      await dialog.waitFor({ state: 'visible' });
      await page.waitForFunction(() => {
        const v = document.querySelector('.portal-player video');
        return v && v.readyState >= 2 && v.currentTime > 0 && !v.error;
      }, undefined, { timeout: 15000 });
      assert.equal(await dialog.locator('h2').textContent(), session.title);
      await dialog.getByRole('button', { name: 'Close' }).click();
      assert.equal(await dialog.locator('video').getAttribute('src'), null);
    }
    await page.close();
    console.log('All six sessions played via the header portal at ' + width + 'px');
  }
} finally {
  await browser.close();
  server.close();
}
