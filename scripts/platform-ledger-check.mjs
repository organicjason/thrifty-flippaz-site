// After npm run build with the eBay audit. Requires Playwright and Chromium.
import assert from 'node:assert/strict';
import { mkdirSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';
import { ebayRecord, listingRecord, marketplaceRecord, platforms, readMarketplaceRegistry } from '../src/lib/platform-listings.ts';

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

const targets = {
  facebook_marketplace: 'https://www.facebook.com/marketplace/create/item',
  craigslist: 'https://post.craigslist.org/k/fixture',
  offerup: 'https://offerup.com/',
  nextdoor: 'https://nextdoor.com/',
};
const statuses = (posted = []) => Object.fromEntries(Object.keys(targets).map((name) =>
  [name, listingRecord(posted.includes(name) ? 'posted' : 'unknown', ['Fixture record'])]));
const fixtureItem = (sku, title, posted, ebay = audited) => ({
  sku, slug: sku, title, price: 45, condition: 'Good', description: 'Local pickup in Santa Cruz.',
  images: ['https://thriftyflippaz.com/assets/test.jpg'], platforms: { ebay, ...statuses(posted) },
});
const demo = {
  version: 2, platforms, items: [
    fixtureItem('a', 'A · unreviewed jacket', []),
    fixtureItem('b', 'B · Marketplace boots', ['facebook_marketplace']),
    fixtureItem('c', 'C · Marketplace and Craigslist sweater', ['facebook_marketplace', 'craigslist']),
    fixtureItem('ended', 'Ended', [], listingRecord('ended', ['Fixture ended'])),
  ],
};
const fixture = `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{font:16px system-ui;color:#20252b;background:#f4f6f8;max-width:600px;margin:24px auto;padding:0 18px}
h1{font-size:24px}label{display:grid;gap:4px;margin-bottom:12px}input,textarea,select{font:inherit;padding:7px}</style>
<h1>Listing form fixture</h1>
<form><label>Title<input name="title" id="PostingTitle"></label><label>Price<input name="price"></label>
<label>Location<input id="GeographicArea"></label>
<label>Condition<select name="condition"><option>Choose</option><option>Used - Good</option></select></label>
<label>Description<textarea name="description"></textarea></label><button type="submit">Publish</button></form>`;
const feed = 'https://thriftyflippaz.com/ops/local-feed.json';
const craigslistHome = 'https://www.craigslist.org/area/sfbay';
const craigslistChooser = 'https://post.craigslist.org/c/sfo';
const shared = new Map();
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
const screenshots = process.env.CROSSLISTER_SCREENSHOTS;
if (screenshots) mkdirSync(screenshots, { recursive: true });

try {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await page.exposeFunction('ledgerGet', (key) => shared.get(key));
  await page.exposeFunction('ledgerSet', (key, value) => shared.set(key, value).get(key));
  await page.exposeFunction('ledgerDelete', (key) => shared.delete(key));
  await page.exposeFunction('ledgerKeys', () => [...shared.keys()]);
  await page.addInitScript(() => {
    window.GM = { getValue: ledgerGet, setValue: ledgerSet, deleteValue: ledgerDelete, listValues: ledgerKeys };
  });
  let source = demo;
  await page.route('**/*', (route) => {
    const url = route.request().url();
    if (url === feed) return route.fulfill({ json: source, headers: { 'Access-Control-Allow-Origin': '*' } });
    if (url === craigslistHome) return route.fulfill({ contentType: 'text/html', body: `<a href="${craigslistChooser}">post an ad</a>` });
    if (url === craigslistChooser) return route.fulfill({ contentType: 'text/html', body: '<h1>Choose nearest area</h1>' });
    if (Object.values(targets).includes(url) || url === 'https://sfbay.craigslist.org/scz/for/d/test/123.html') {
      return route.fulfill({ contentType: 'text/html', body: fixture });
    }
    return route.abort();
  });
  const open = async (target) => {
    await page.goto(targets[target] || target);
    await page.evaluate(() => document.querySelector('form')?.addEventListener('submit', (event) => {
      event.preventDefault();
      window.didSubmit = true;
    }));
    await page.addScriptTag({ path: 'public/ops/tf-platform-ledger-v2.js' });
    await page.addScriptTag({ path: 'public/ops/tf-crosslister.user.js' });
    await page.locator('#tf-crosslister >> #items').locator('option[value=""]').waitFor({ state: 'attached' });
  };
  const list = page.locator('#tf-crosslister >> #items');
  const view = page.getByRole('combobox', { name: 'View', exact: true });
  const queue = () => list.locator('option').evaluateAll((options) => options.map((option) => option.value).filter(Boolean));
  const choose = async (sku) => {
    await page.locator('#tf-crosslister >> #pick').click();
    await page.locator(`#tf-crosslister >> #picker [data-sku="${sku}"]`).click();
    assert.equal(await list.inputValue(), sku);
  };
  const photo = (name) => screenshots && page.screenshot({ path: join(screenshots, name) });
  const accept = (expected) => page.once('dialog', async (dialog) => {
    assert.match(dialog.message(), expected);
    await dialog.accept();
  });

  await open(craigslistHome);
  const start = page.getByRole('link', { name: 'Start a Craigslist post' });
  await start.waitFor();
  assert.equal(await start.getAttribute('href'), craigslistChooser);
  assert.equal(await page.getByRole('button', { name: 'Fill Listing' }).isDisabled(), true);
  await start.click();
  await page.waitForURL(craigslistChooser);
  await open(craigslistChooser);
  await page.getByText(/Choose the area and category in Craigslist/).waitFor();
  assert.equal(await page.getByRole('button', { name: 'Fill Listing' }).isDisabled(), true);

  for (const [key, expected] of Object.entries({
    facebook_marketplace: ['a'], craigslist: ['a', 'b'], offerup: ['a', 'b', 'c'], nextdoor: ['a', 'b', 'c'],
  })) {
    await open(key);
    assert.deepEqual(await queue(), expected, key);
  }

  await open('facebook_marketplace');
  await choose('a');
  await photo('marketplace-390.png');
  accept(/checked.*no existing Marketplace/);
  await page.getByRole('button', { name: 'Fill Listing' }).click();
  await page.getByRole('status').getByText(/Use Save Photos/).waitFor();
  assert.equal(await page.getByLabel('Title', { exact: true }).inputValue(), 'A · unreviewed jacket');
  assert.deepEqual(await queue(), ['a']);
  assert.equal(shared.size, 0);
  assert.equal(await page.evaluate(() => Boolean(window.didSubmit)), false);

  await open('craigslist');
  await choose('b');
  await page.getByText('eBay: Posted · Marketplace: Posted · Craigslist: Unknown', { exact: true }).waitFor();
  await photo('craigslist-390.png');
  accept(/checked.*no existing Craigslist/);
  await page.getByRole('button', { name: 'Fill Listing' }).click();
  await page.getByRole('status').getByText(/Continue to the Craigslist photo step/).waitFor();
  assert.equal(await page.getByLabel('Location', { exact: true }).inputValue(), 'Santa Cruz');
  assert.deepEqual(await queue(), ['a', 'b']);
  assert.equal(shared.size, 0);

  await open('https://sfbay.craigslist.org/scz/for/d/test/123.html');
  await choose('a');
  accept(/current page.*123\.html/);
  await page.getByRole('button', { name: 'Mark as posted' }).click();
  await page.getByRole('status').getByText(/Recorded for Craigslist/).waitFor();
  const record = shared.get('tf-ledger:v2:listing:craigslist:a');
  assert.equal(record.status, 'posted');
  assert.equal(record.listingId, '123');
  assert.ok(record.postedAt && record.verifiedAt);
  assert.deepEqual(await queue(), ['b']);
  await open('facebook_marketplace');
  assert.deepEqual(await queue(), ['a']);
  await choose('a');
  await page.getByText('Inventory status', { exact: true }).click();
  await page.getByRole('row').filter({ hasText: /aPostedUnknownPostedUnknownUnknown/ }).waitFor();
  await photo('inventory-matrix-390.png');
  await open('offerup');
  assert.deepEqual(await queue(), ['a', 'b', 'c']);
  await open('nextdoor');
  assert.deepEqual(await queue(), ['a', 'b', 'c']);
  await open('craigslist');
  await view.selectOption('posted');
  await choose('a');
  accept(/Remove the local Craigslist/);
  await page.getByRole('button', { name: 'Undo local post' }).click();
  await page.getByRole('status').getByText('Local ledger updated.').waitFor();
  assert.deepEqual(await queue(), ['c']);

  source = { ...demo, items: demo.items.map((item) => ({
    ...item, platforms: { ...item.platforms, craigslist: listingRecord('unknown', ['No tracked match']) },
  })) };
  await open('craigslist');
  await page.getByText('Inventory status', { exact: true }).click();
  accept(/never posted inventory on Craigslist/);
  await page.getByRole('button', { name: 'Confirm empty baseline' }).click();
  await page.getByRole('button', { name: 'Undo empty baseline' }).waitFor();
  assert.deepEqual(await queue(), ['a', 'b', 'c']);
  await choose('a');
  await page.getByText('eBay: Posted · Marketplace: Unknown · Craigslist: Not posted', { exact: true }).waitFor();
  assert.ok(shared.has('tf-ledger:v2:baseline:craigslist'));
  assert.ok(!shared.has('tf-ledger:v2:baseline:facebook_marketplace'));
  await photo('craigslist-baseline-390.png');
  await page.setViewportSize({ width: 1280, height: 844 });
  await photo('craigslist-baseline-1280.png');
  await open('facebook_marketplace');
  await photo('marketplace-1280.png');

  console.log('Passed eBay eligibility, independent queues, manual recording, shared ledger, undo, and empty baseline checks.');
} finally {
  await browser.close();
}
