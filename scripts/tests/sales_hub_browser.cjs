#!/usr/bin/env node
const assert = require('node:assert/strict');
const { chromium } = require('playwright-core');

async function run() {
  const base = process.argv[2] || 'http://127.0.0.1:4321';
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM || '/usr/bin/chromium' });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 });
  await page.goto(`${base}/sales-calendar/`, { waitUntil: 'networkidle' });
  assert.equal(await page.locator('h1').textContent(), 'Regional Sales Map');
  assert.ok(await page.locator('.cal-card').count() >= 1, 'expected at least one current source-backed sale (the real count varies week to week; the ID match below checks every one)');
  if (process.argv[3]) {
    const preview = JSON.parse(require('node:fs').readFileSync(process.argv[3], 'utf8'));
    const rendered = await page.locator('.cal-card').evaluateAll(cards => cards.map(card => card.id).sort());
    assert.deepEqual(rendered, preview.sales.map(sale => sale.id).sort(), 'preview card IDs must match the generated calendar');
  }
  const strayZeroCards = await page.locator('.cal-card').evaluateAll((cards) =>
    cards.filter((card) => Array.from(card.childNodes).some((node) =>
      node.nodeType === Node.TEXT_NODE && node.textContent.trim() === '0'
    )).length
  );
  assert.equal(strayZeroCards, 0, 'cards without tags must not render a stray zero');
  assert.equal(await page.locator('.cal-list').evaluate((element) => getComputedStyle(element).gridTemplateColumns.split(' ').length), 1, 'mobile calendar must be one column');

  const routePicks = page.locator('.route-pick:not([disabled])');
  assert.ok(await routePicks.count() >= 2, 'expected at least two route-ready sales');
  await routePicks.nth(0).check();
  await routePicks.nth(1).check();
  assert.equal(await page.locator('#route-count').textContent(), '2');
  assert.equal(await page.locator('#route-open').isEnabled(), true);
  assert.equal(await page.locator('#route-sendoff').isHidden(), true, 'send-off stays hidden until a route opens');
  await page.evaluate(() => {
    const open = window.open.bind(window);
    window.open = (url, ...rest) => { window.__routeUrl = String(url); return open(url, ...rest); };
  });
  const popupPromise = page.waitForEvent('popup');
  await page.locator('#route-open').click();
  const popup = await popupPromise;
  await popup.waitForLoadState('domcontentloaded').catch(() => {});
  assert.match(popup.url(), /^https:\/\/www\.google\.com\/maps\/dir\//);
  assert.match(popup.url(), /destination=/);
  assert.match(popup.url(), /waypoints=/);
  await popup.close();
  const openedUrl = await page.evaluate(() => window.__routeUrl);
  assert.match(openedUrl, /^https:\/\/www\.google\.com\/maps\/dir\//);
  assert.equal(await page.locator('#route-sendoff').isVisible(), true, 'send-off appears after Open route');
  assert.equal(await page.locator('#route-link').getAttribute('href'), openedUrl, 'fallback link is the exact route that opened');
  await page.locator('.route-builder').scrollIntoViewIfNeeded();
  await page.screenshot({ path: 'build/sales-hub-route-open-mobile.png', fullPage: true });
  await page.locator('#route-clear').click();
  assert.equal(await page.locator('#route-sendoff').isHidden(), true, 'Clear route hides the send-off');
  assert.equal(await page.locator('#route-count').textContent(), '0');

  const pending = page.locator('.route-pick[disabled]');
  assert.ok(await pending.count() >= 1, 'pending locations must not enter the route');
  await page.locator('[data-filter="pending"]').click();
  assert.ok(await page.locator('.cal-card:visible').count() >= 1, 'pending filter should reveal pending records');

  await page.screenshot({ path: 'build/sales-hub-mobile.png', fullPage: true });
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.locator('[data-filter="all"]').click();
  await page.screenshot({ path: 'build/sales-hub-desktop.png', fullPage: true });
  await browser.close();
  console.log('sales hub browser check passed: mobile layout, route, send-off + fallback link, clear, pending gate, filters');
}

run().catch((error) => { console.error(error); process.exit(1); });
