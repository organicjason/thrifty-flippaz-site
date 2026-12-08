#!/usr/bin/env node
const assert = require('node:assert/strict');
const { chromium } = require('playwright-core');

async function run() {
  const base = process.argv[2] || 'http://127.0.0.1:4321';
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM || '/usr/bin/chromium' });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 });
  await page.goto(`${base}/sales-calendar/`, { waitUntil: 'networkidle' });
  assert.equal(await page.locator('h1').textContent(), 'Regional Sales Map');
  assert.ok(await page.locator('.cal-card').count() >= 10, 'expected the current source-backed sales');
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
  const popupPromise = page.waitForEvent('popup');
  await page.locator('#route-open').click();
  const popup = await popupPromise;
  await popup.waitForLoadState('domcontentloaded').catch(() => {});
  assert.match(popup.url(), /^https:\/\/www\.google\.com\/maps\/dir\//);
  assert.match(popup.url(), /destination=/);
  assert.match(popup.url(), /waypoints=/);
  await popup.close();

  const pending = page.locator('.route-pick[disabled]');
  assert.ok(await pending.count() >= 1, 'pending locations must not enter the route');
  await page.locator('[data-filter="pending"]').click();
  assert.ok(await page.locator('.cal-card:visible').count() >= 1, 'pending filter should reveal pending records');

  await page.screenshot({ path: 'build/sales-hub-mobile.png', fullPage: true });
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.locator('[data-filter="all"]').click();
  await page.screenshot({ path: 'build/sales-hub-desktop.png', fullPage: true });
  await browser.close();
  console.log('sales hub browser check passed: mobile layout, route, pending gate, filters');
}

run().catch((error) => { console.error(error); process.exit(1); });
