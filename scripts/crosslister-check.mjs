// Run after npm run build. Requires Playwright and Chromium, like social_cards.mjs.
import assert from 'node:assert/strict';
import { mkdirSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';
import { isLocalStockAvailable, marketplaceStatus, parseMarketplaceRegistry } from '../src/lib/marketplace-status.ts';

const listed = parseMarketplaceRegistry('  # comment\r\nlisted-item\n');
const reviewed = { slug: 'verified-item', marketplaceNotPostedOn: '2026-12-07' };
const unknown = { slug: 'unknown-item' };
const posted = { slug: 'listed-item', marketplaceNotPostedOn: '2026-12-07' };
assert.equal(marketplaceStatus(reviewed, listed).status, 'not_posted');
assert.equal(marketplaceStatus(unknown, listed).status, 'unknown');
assert.equal(marketplaceStatus(posted, listed).status, 'posted');
assert.equal(marketplaceStatus({
  ...unknown, marketplaceUrl: 'https://www.facebook.com/marketplace/item/123/',
}, listed).status, 'posted');
assert.equal(marketplaceStatus({
  ...reviewed, marketplaceUrl: 'https://facebook.com/marketplace/create/item',
}, listed).status, 'unknown');
for (const note of ['Sold out', 'Out of stock', '0 available.', '0 in stock']) {
  assert.equal(isLocalStockAvailable(note), false);
}
assert.equal(isLocalStockAvailable('10 available.'), true);

const actual = JSON.parse(readFileSync('dist/ops/local-feed.json', 'utf8'));
const feedSlugs = new Set(actual.map((item) => item.slug));
for (const slug of [
  'california-coin-club-medals-lot-5', // sold in product frontmatter
  'polo-ralph-lauren-rugby-shirt-90s', // sold by override
  'walthour-art-deco-bust', // eBay availability hold
  'vintage-cannabis-leaf-caduceus-sticker', // restricted
]) {
  assert.equal(feedSlugs.has(slug), false, `Excluded inventory: ${slug}`);
}
assert.ok(actual.length);
assert.ok(actual.every((item) => ['posted', 'not_posted', 'unknown'].includes(item.facebook.status)
  && item.facebook.evidence.length > 0));
console.log('Built feed:', actual.reduce((counts, item) => {
  counts[item.facebook.status]++;
  return counts;
}, { posted: 0, not_posted: 0, unknown: 0 }));

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || undefined,
});
const screenshots = process.env.CROSSLISTER_SCREENSHOTS;
if (screenshots) mkdirSync(screenshots, { recursive: true });
const fixtureURL = 'https://www.facebook.com/marketplace/create/item';
const sellingURL = 'https://www.facebook.com/marketplace/you/selling';
const feedURL = 'https://thriftyflippaz.com/ops/local-feed.json';
const postedKey = 'tf-crosslister-posted';
const fixture = `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{font:16px system-ui;color:#20252b;background:#f4f6f8;max-width:600px;margin:24px auto;padding:0 18px}
h1{font-size:24px}label{display:grid;gap:4px;margin-bottom:12px}input,textarea,select{font:inherit;padding:7px}</style>
<h1>Marketplace listing fixture</h1>
<form><label>Title<input name="title"></label><label>Price<input name="price"></label>
<label>Condition<select name="condition"><option>Choose</option><option>Used - Good</option></select></label>
<label>Description<textarea name="description"></textarea></label><button type="submit">Publish</button></form>`;
const demo = [
  { ...reviewed, title: 'Verified jacket' },
  { ...unknown, title: 'Unreviewed boots' },
  { ...posted, title: 'Listed sweater' },
].map((product) => ({
  ...product,
  price: 45,
  condition: 'Good',
  description: 'Local pickup in Santa Cruz.',
  facebook: marketplaceStatus(product, listed),
  images: ['https://thriftyflippaz.com/assets/test.jpg'],
}));

try {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  await page.route('**/*', (route) => {
    const url = route.request().url();
    if (url === fixtureURL || url === sellingURL) return route.fulfill({ contentType: 'text/html', body: fixture });
    if (url === feedURL) return route.fulfill({ json: demo, headers: { 'Access-Control-Allow-Origin': '*' } });
    return route.abort();
  });
  const open = async (url = fixtureURL) => {
    await page.goto(url);
    await page.evaluate(() => document.querySelector('form').addEventListener('submit', (event) => {
      event.preventDefault();
      window.didSubmit = true;
    }));
    await page.addScriptTag({ path: 'public/ops/tf-crosslister.user.js' });
  };
  const photo = (name) => screenshots && page.screenshot({ path: join(screenshots, name) });
  const items = page.getByRole('combobox', { name: 'Inventory item' });
  const filter = page.getByLabel('Facebook queue');
  const fill = page.getByRole('button', { name: 'Fill Listing' });
  const mark = page.getByRole('button', { name: 'Mark as posted' });
  const undo = page.getByRole('button', { name: 'Undo local mark' });
  const itemValues = () => items.locator('option').evaluateAll((nodes) => nodes.map((node) => node.value).filter(Boolean));
  const marks = () => page.evaluate((key) => JSON.parse(localStorage.getItem(key) || '{}'), postedKey);
  const respond = (accept, expected) => page.once('dialog', async (dialog) => {
    assert.match(dialog.message(), expected);
    await (accept ? dialog.accept() : dialog.dismiss());
  });

  await open();
  await items.locator('option[value="verified-item"]').waitFor({ state: 'attached' });
  assert.equal(await filter.inputValue(), 'not_posted');
  assert.deepEqual(await itemValues(), ['verified-item']);
  await photo('safe-queue-390.png');
  await items.selectOption('verified-item');
  await fill.click();
  await page.getByRole('status').getByText(/use Save Photos/).waitFor();
  assert.equal(await page.getByLabel('Title', { exact: true }).inputValue(), 'Verified jacket');
  assert.deepEqual(await marks(), {});
  assert.equal(await page.evaluate(() => Boolean(window.didSubmit)), false);
  assert.deepEqual(await itemValues(), ['verified-item']);

  // A manual publication can navigate to the selling page. The selection stays available.
  await open(sellingURL);
  await mark.waitFor();
  assert.equal(await items.inputValue(), 'verified-item');
  respond(false, /already published.*Verified jacket/);
  await mark.click();
  assert.deepEqual(await marks(), {});
  respond(true, /already published.*Verified jacket/);
  await mark.click();
  assert.ok(Number.isFinite(Date.parse((await marks())['verified-item'])));
  assert.deepEqual(await itemValues(), []);
  await open();
  await page.getByRole('status').getByText(/No confirmed items/).waitFor();
  assert.deepEqual(await itemValues(), []);
  await filter.selectOption('posted');
  await items.selectOption('verified-item');
  assert.equal(await fill.isDisabled(), true);
  await page.getByText('Already posted · marked on this device', { exact: true }).waitFor();
  await photo('local-mark-390.png');
  respond(true, /Remove the local posted mark/);
  await undo.click();
  assert.deepEqual(await marks(), {});
  await filter.selectOption('not_posted');
  assert.deepEqual(await itemValues(), ['verified-item']);

  await filter.selectOption('unknown');
  assert.deepEqual(await itemValues(), ['unknown-item']);
  await items.selectOption('unknown-item');
  await photo('needs-review-390.png');
  respond(false, /Have you checked Facebook Marketplace/);
  await fill.click();
  assert.equal(await page.getByLabel('Title', { exact: true }).inputValue(), '');

  await filter.selectOption('posted');
  assert.deepEqual(await itemValues(), ['listed-item']);
  await items.selectOption('listed-item');
  assert.equal(await fill.isDisabled(), true);
  await filter.selectOption('all');
  assert.deepEqual(await itemValues(), ['verified-item', 'unknown-item', 'listed-item']);
  assert.match(await items.locator('option[value="unknown-item"]').textContent(), /^Needs review/);
  assert.match(await items.locator('option[value="listed-item"]').textContent(), /^Already posted/);
  await photo('all-inventory-390.png');

  await page.unroute(feedURL);
  await page.route(feedURL, (route) => route.fulfill({ json: actual, headers: { 'Access-Control-Allow-Origin': '*' } }));
  await open();
  if (!actual.some((item) => item.facebook.status === 'not_posted')) {
    await page.getByRole('status').getByText(/No confirmed items/).waitFor();
    await photo('current-safe-queue-390.png');
    await page.setViewportSize({ width: 1280, height: 844 });
    await photo('current-safe-queue-1280.png');
  }
  console.log('Marketplace classification, stock exclusions, queue filters, fill, local confirmation and undo passed.');
} finally {
  await browser.close();
}
