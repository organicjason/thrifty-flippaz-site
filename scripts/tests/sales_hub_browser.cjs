#!/usr/bin/env node
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { chromium } = require('playwright-core');

async function run() {
  const base = process.argv[2] || 'http://127.0.0.1:4321';
  const preview = JSON.parse(fs.readFileSync(process.argv[3] || 'src/data/sales-calendar.json', 'utf8'));
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM || '/usr/bin/chromium' });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 });
  await page.goto(`${base}/sales-calendar/`, { waitUntil: 'networkidle' });
  assert.equal(await page.locator('h1').textContent(), 'Regional Sales Map');
  const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'America/Los_Angeles' }).format(new Date());
  const sales = preview.sales.filter(s => s.days.some(d => d >= today));
  const rendered = await page.locator('.cal-card').evaluateAll(cards => cards.map(card => card.id).sort());
  assert.deepEqual(rendered, sales.map(s => s.id).sort(), 'page cards must match currently active calendar records');
  assert.equal(await page.locator('.cal-list').evaluate(el => getComputedStyle(el).gridTemplateColumns.split(' ').length), 1);
  const visibleIds = async () => (await page.locator('.cal-card:visible').evaluateAll(cards => cards.map(c => c.id))).sort();
  const expected = predicate => sales.filter(predicate).map(s => s.id).sort();
  // CSS hidden must actually hide cards, not just toggle an HTML attribute.
  await page.locator('[data-filter="yard"]').click();
  assert.deepEqual(await visibleIds(), expected(s => ['yard','garage','moving','rummage','church','multi-family','neighborhood','community'].includes(s.type)));
  await page.locator('[data-filter="pending"]').click();
  assert.deepEqual(await visibleIds(), expected(s => ['details-pending','unconfirmed','stale'].includes(s.status)));
  await page.locator('[data-filter="all"]').click();
  const interest = sales.flatMap(s => s.tags || [])[0];
  if (interest) {
    await page.locator('#cal-interest').selectOption(interest);
    assert.deepEqual(await visibleIds(), expected(s => (s.tags || []).includes(interest)));
    await page.locator('#cal-interest').selectOption('all');
  }
  const currentSale = sales[0];
  if (currentSale) {
    const day = currentSale.days.find(d => d >= today);
    await page.locator(`.cal-day[data-date="${day}"]`).click();
    assert.deepEqual(await visibleIds(), expected(s => s.days.includes(day)));
    await page.locator('#cal-show-all').click();
    await page.locator('#cal-zone').selectOption(currentSale.zone);
    assert.deepEqual(await visibleIds(), expected(s => s.zone === currentSale.zone));
    await page.locator('#cal-zone').selectOption('all');
  }
  assert.deepEqual(await visibleIds(), expected(() => true));
  assert.equal(await page.locator('.cal-card').evaluateAll(cards => cards.filter(c => [...c.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()==='0')).length), 0);
  const routePicks = page.locator('.route-pick:not([disabled])');
  assert.equal(await routePicks.count(), sales.filter(s => s.routeReady && !s.onlineOnly).length);
  const n = Math.min(await routePicks.count(), 2);
  if (n) {
    for (let i=0; i<n; i++) await routePicks.nth(i).check();
    assert.equal(await page.locator('#route-count').textContent(), String(n));
    await page.evaluate(() => { window.open = url => { window.__routeUrl = String(url); return null; }; });
    await page.locator('#route-open').click();
    const opened = await page.evaluate(() => window.__routeUrl);
    assert.match(opened, /^https:\/\/www\.google\.com\/maps\/dir\//);
    assert.match(opened, /destination=/);
    if (n === 2) assert.match(opened, /waypoints=/);
    assert.equal(await page.locator('#route-sendoff').isVisible(), true);
    assert.equal(await page.locator('#route-link').getAttribute('href'), opened);
    await page.locator('#route-clear').click();
    assert.equal(await page.locator('#route-count').textContent(), '0');
  }
  await page.evaluate(() => scrollTo(0,0));
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.screenshot({ path: 'build/sales-hub-mobile.png', fullPage: true });
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.screenshot({ path: 'build/sales-hub-desktop.png', fullPage: true });
  assert.equal(await page.locator('.cal-list').evaluate(el => getComputedStyle(el).gridTemplateColumns.split(' ').length), 2);
  const ids = await (await page.request.get(base+'/feeds/ig-ids.json')).json();
  const saleId = ids.find(id => id.startsWith('sales-'));
  if (saleId) {
    const feed = await (await page.request.get(base+'/feeds/ig/'+saleId+'.json')).json();
    assert.ok(feed.caption.length <= 2200, 'social caption must fit publisher limit');
    assert.ok(feed.caption.includes('thriftyflippaz.com/sales-calendar'));
    assert.equal(feed.kind, 'sales');
    await page.setViewportSize({width:1080,height:1350});
    await page.goto(base+'/post-card/'+saleId+'/', {waitUntil:'networkidle'});
    const card = page.locator('#card');
    assert.equal(await card.count(),1);
    await card.screenshot({path:'build/sales-hub-social.png'});
  }
  await browser.close();
  console.log('PASS: live data IDs, mobile/desktop layout, actual filters, address gate, route/fallback, social feed and card');
}
run().catch(e => { console.error(e); process.exit(1); });
