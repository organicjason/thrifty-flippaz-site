// After npm run build with the eBay audit. Requires Playwright and Chromium.
import assert from 'node:assert/strict';
import { mkdirSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';
import { ebayRecord, listingRecord, marketplaceRecord, platforms, readMarketplaceRegistry, trackedPlatformRecords } from '../src/lib/platform-listings.ts';
// New lifecycle/error keys must never enter the public platform map.
assert.deepEqual(trackedPlatformRecords({
  pipeline_state: 'LISTED', last_error: 'listing:INVALID_RECEIPT',
  facebook_marketplace: listingRecord('posted', ['fixture']), unknown_channel: {status:'posted'}
}), {facebook_marketplace: listingRecord('posted', ['fixture'])});

const active = { estimatedAvailabilities: [{ estimatedAvailabilityStatus: 'IN_STOCK' }] };
const audited = ebayRecord('1', active, '2026-12-06T17:53:21Z');
assert.equal(audited.status, 'posted');
assert.equal(ebayRecord('1', { ...active, itemEndDate: '2000-01-01T00:00:00Z' }, null).status, 'ended');
assert.equal(ebayRecord('1', undefined, null).status, 'unknown');
assert.equal(ebayRecord('1', { estimatedAvailabilities: [{ estimatedAvailabilityStatus: 'OUT_OF_STOCK' }] }, null).status, 'unknown');
const listed = readMarketplaceRegistry('# comment\nlisted-sku\n');
assert.equal(marketplaceRecord('listed-sku', undefined, listed).status, 'posted');
assert.equal(marketplaceRecord('different-sku', 'https://facebook.com/marketplace/create/item', listed), undefined);
assert.equal(marketplaceRecord('different-sku', 'https://facebook.com/marketplace/item/123/', listed).listingId, '123');

const actual = JSON.parse(readFileSync('dist/ops/local-feed.json', 'utf8'));
assert.equal(actual.version, 2);
assert.ok(actual.items.every((item) => item.platforms.ebay.status === 'posted' &&
  item.platforms.ebay.listingId && item.platforms.ebay.evidence.length));
if (process.env.CROSSLISTER_SCREENSHOTS) assert.ok(actual.items.length, 'Build using the eBay audit first');
const actualSkus = new Set(actual.items.map((item) => item.sku));
for (const excluded of ['california-coin-club-medals-lot-5', 'polo-ralph-lauren-rugby-shirt-90s',
  'walthour-art-deco-bust', 'vintage-cannabis-leaf-caduceus-sticker']) {
  assert.equal(actualSkus.has(excluded), false, `Excluded: ${excluded}`);
}

// ---- Userscript 3.x (Marketplace only), run against a Marketplace-like form ----
const fixtureItem = (sku, title, marketplace = 'unknown', extra = {}) => ({
  sku, slug: sku, title, price: 45, category: 'antiques', condition: 'Good', description: 'Local pickup in Santa Cruz.',
  images: ['https://thriftyflippaz.com/assets/test.jpg', 'https://i.ebayimg.com/images/g/x/s-l1600.jpg'],
  platforms: { ebay: audited, facebook_marketplace: listingRecord(marketplace, ['Fixture']) }, ...extra,
});
const demo = {
  version: 2, platforms, items: [
    fixtureItem('a', 'A · jacket not listed yet'),
    fixtureItem('b', 'B · boots on record as posted', 'posted'),
    fixtureItem('c', 'C · sweater unknown'),
    fixtureItem('bad-photo', 'Bad photo host', 'unknown', { images: ['https://evil.example/x.jpg'] }),
  ],
};
const createUrl = 'https://www.facebook.com/marketplace/create/item';
const listingUrl = 'https://www.facebook.com/marketplace/item/987654/';
// Marketplace renders the form after load; the fixture adds it 600 ms late, with an aria-label condition picker.
const form = `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{font:16px system-ui;max-width:600px;margin:24px auto;padding:0 18px}label{display:grid;gap:4px;margin-bottom:12px}</style>
<div id="root"></div><script>setTimeout(() => { document.getElementById('root').innerHTML = \`<div role="main"><form>
<label>Title<input aria-label="Title"></label><label>Price<input aria-label="Price"></label>
<button type="button" aria-label="Condition" role="combobox" onclick="document.getElementById('opts').hidden=false">Condition</button>
<div id="opts" role="listbox" hidden><div role="option" onclick="window.cond=this.textContent">New</div><div role="option" onclick="window.cond=this.textContent">Used – Good</div></div>
<div role="button" tabindex="0" aria-label="Category" onclick="document.getElementById('cats').hidden=false">Category</div>
<div id="cats" role="dialog" hidden><div role="button" tabindex="0">Tools</div><div role="button" tabindex="0" onclick="window.catParent=this.textContent;this.parentElement.hidden=true;document.getElementById('subcats').hidden=false">Antiques &amp; Collectibles</div></div>
<div id="subcats" role="dialog" hidden><div role="button" tabindex="0">Collectibles</div><div role="button" tabindex="0" onclick="window.cat=this.textContent;this.parentElement.hidden=true">Antiques</div></div>
<label>Description<textarea aria-label="Description"></textarea></label>
<input type="file" accept="image/*,image/heic" multiple>
<button type="submit">Publish</button></form></div>\`;
document.querySelector('form').addEventListener('submit', (e) => { e.preventDefault(); window.didSubmit = true; }); }, 600);</script>`;
const feed = 'https://thriftyflippaz.com/ops/local-feed.json';
const shared = new Map();
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
const screenshots = process.env.CROSSLISTER_SCREENSHOTS;
if (screenshots) mkdirSync(screenshots, { recursive: true });
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64');

try {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await page.exposeFunction('gmGet', (key, fallback) => (shared.has(key) ? shared.get(key) : fallback));
  await page.exposeFunction('gmSet', (key, value) => { shared.set(key, value); });
  await page.exposeFunction('gmDelete', (key) => { shared.delete(key); });
  await page.exposeFunction('gmKeys', () => [...shared.keys()]);
  await page.addInitScript(() => {
    window.GM = { getValue: gmGet, setValue: gmSet, deleteValue: gmDelete, listValues: gmKeys };
  });
  let source = demo;
  await page.route('**/*', (route) => {
    const url = route.request().url();
    if (url === feed) return route.fulfill({ json: source, headers: { 'Access-Control-Allow-Origin': '*' } });
    if (url === createUrl || url === listingUrl) return route.fulfill({ contentType: 'text/html', body: form });
    if (/\/assets\/test\.jpg$|i\.ebayimg\.com/.test(url)) {
      return route.fulfill({ contentType: 'image/png', body: png, headers: { 'Access-Control-Allow-Origin': '*' } });
    }
    return route.abort();
  });
  const bar = page.locator('#tf-crosslister');
  const list = bar.locator('#items');
  const status = bar.getByRole('status');
  const open = async (url = createUrl) => {
    await page.goto(url);
    await page.addScriptTag({ path: 'public/ops/tf-crosslister.user.js' });
    await bar.getByText(/To list \d+ · Posted \d+/).waitFor();
  };
  const queue = () => list.locator('option').evaluateAll((options) => options.map((o) => o.value).filter(Boolean));
  const photo = async (name) => screenshots && page.screenshot({ path: join(screenshots, name) });

  // 1. Filter: items on record as posted, and items with photos from other hosts, never show.
  await open();
  assert.deepEqual(await queue(), ['a', 'c']);
  await bar.getByText('To list 2 · Posted 1 · Today 0/8').waitFor();

  // 2. Fill: waits for the late form, fills every field, adds both photos, never submits.
  await list.selectOption('a');
  await bar.getByRole('button', { name: 'Fill Listing' }).click();
  await status.getByText(/Text filled\. Photos added/).waitFor({ timeout: 10000 });
  assert.equal(await page.getByLabel('Title').inputValue(), 'A · jacket not listed yet');
  assert.equal(await page.getByLabel('Price').inputValue(), '45');
  assert.equal(await page.getByLabel('Description').inputValue(), 'Local pickup in Santa Cruz.');
  assert.equal(await page.evaluate(() => window.cond), 'Used – Good');
  assert.equal(await page.evaluate(() => window.catParent), 'Antiques & Collectibles');
  assert.equal(await page.evaluate(() => window.cat), 'Antiques');
  assert.equal(await page.evaluate(() => document.querySelector('input[type=file]').files.length), 2);
  assert.equal(await page.evaluate(() => Boolean(window.didSubmit)), false);
  await photo('marketplace-filled-390.png');

  // 3. Mark posted after publishing: saves the link, counts toward 8/day, leaves the list, survives reload.
  await page.evaluate(() => history.pushState({}, '', '/marketplace/item/987654/'));
  await bar.getByRole('button', { name: 'On Marketplace ✓' }).click();
  await status.getByText(/Marked posted: A/).waitFor();
  const record = shared.get('tf-ledger:v2:listing:facebook_marketplace:a');
  assert.equal(record.status, 'posted');
  assert.equal(record.listingId, '987654');
  assert.equal(record.url, listingUrl);
  await bar.getByText('To list 1 · Posted 2 · Today 1/8').waitFor();
  assert.deepEqual(await queue(), ['c']);
  await open();
  assert.deepEqual(await queue(), ['c']);

  // 4. Pacing: a second fill within 3 minutes is refused before touching the form.
  await list.selectOption('c');
  await bar.getByRole('button', { name: 'Fill Listing' }).click();
  await status.getByText(/Wait about \d+ min/).waitFor();
  assert.equal(await page.getByLabel('Title').inputValue(), '');

  // 5. Triage: marking an item already on Marketplace removes it without counting toward today's limit.
  await bar.getByRole('button', { name: 'On Marketplace ✓' }).click();
  await status.getByText(/Marked posted: C/).waitFor();
  await bar.getByText('To list 0 · Posted 3 · Today 1/8').waitFor();
  assert.deepEqual(await queue(), []);
  assert.match(shared.get('tf-ledger:v2:listing:facebook_marketplace:c').evidence[0], /already on Marketplace/);

  // 6. Undo from the posted view; repo-recorded items can't be undone here.
  await bar.getByRole('button', { name: 'Show posted' }).click();
  assert.deepEqual(await queue(), ['a', 'b', 'c']);
  await list.selectOption('b');
  assert.equal(await bar.getByRole('button', { name: 'Undo posted' }).isDisabled(), true);
  await list.selectOption('c');
  await bar.getByRole('button', { name: 'Undo posted' }).click();
  await status.getByText(/Moved back to the list: C/).waitFor();
  await bar.getByText('To list 1 · Posted 2 · Today 1/8').waitFor();
  await bar.getByRole('button', { name: 'Show to list' }).click();
  assert.deepEqual(await queue(), ['c']);
  await photo('marketplace-queue-390.png');
  await page.setViewportSize({ width: 1280, height: 844 });
  await photo('marketplace-queue-1280.png');

  // 7. Marks made by 2.x (same keys) still count; empty and failed feeds don't crash.
  shared.set('tf-ledger:v2:listing:facebook_marketplace:c', { status: 'posted', url: null });
  await open();
  assert.deepEqual(await queue(), []);
  source = { version: 2, platforms, items: [] };
  await open();
  await status.getByText('No available inventory in the feed.').waitFor();
  await page.route(feed, (route) => route.fulfill({ status: 500, body: 'down' }));
  await page.goto(createUrl);
  await page.addScriptTag({ path: 'public/ops/tf-crosslister.user.js' });
  await status.getByText(/Could not load the shop list/).waitFor();

  // 8. The bar stays off other pages, and the script no longer runs on other sites.
  await page.unroute(feed);
  await page.route(feed, (route) => route.fulfill({ json: demo }));
  await page.goto(createUrl);
  await page.evaluate(() => history.pushState({}, '', '/marketplace/you/selling'));
  await page.addScriptTag({ path: 'public/ops/tf-crosslister.user.js' });
  await page.waitForTimeout(900);
  assert.equal(await bar.count(), 0);
  const header = readFileSync('public/ops/tf-crosslister.user.js', 'utf8').split('==/UserScript==')[0];
  assert.match(header, /@version\s+3\.1\.1/);
  assert.doesNotMatch(header, /craigslist|offerup|nextdoor|@require/i);

  console.log('Passed: feed eligibility, Marketplace filter, late-form fill (text, condition, category, 2 photos, no submit), mark posted with link, 8/day + 3-min pacing, triage without counting, undo, 2.x marks, empty/failed feed, page scope.');
} finally {
  await browser.close();
}
