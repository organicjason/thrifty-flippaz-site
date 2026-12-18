// Regression: Astro ClientRouter must rebind search/filter controls after returning from an item.
import assert from 'node:assert/strict';
import { stat, mkdir } from 'node:fs/promises';
import { resolve, sep } from 'node:path';
import { chromium } from 'playwright';

const dist = resolve('dist');
const origin = 'https://shop.test';
const browser = await chromium.launch({ headless: true });
await mkdir('shop-filter-previews', { recursive: true });
try {
  for (const width of [390, 1280]) {
    const page = await browser.newPage({ viewport: { width, height: 880 } });
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      let file = resolve(dist, '.' + decodeURIComponent(url.pathname));
      if (file !== dist && !file.startsWith(dist + sep)) return route.abort();
      try {
        if ((await stat(file)).isDirectory()) {
          if (!url.pathname.endsWith('/')) {
            url.pathname += '/';
            return route.fulfill({ status: 302, headers: { location: url.href } });
          }
          file = resolve(file, 'index.html');
        }
        await route.fulfill({ path: file });
      } catch {
        await route.fulfill({ status: 404, body: 'Not found' });
      }
    });
    const category = 'clothes';
    const categoryButton = page.locator('.tf-pill[data-filter="clothes"]');
    const waitCategory = async key => {
      await page.waitForFunction(k => document.querySelector('.tf-pill[data-filter="' + k + '"]')?.getAttribute('aria-pressed') === 'true', key);
      const cards = await page.locator('.tf-card:not([hidden])').evaluateAll(nodes => nodes.map(n => n.dataset.category));
      assert.ok(cards.length > 0 && cards.length <= 24 && cards.every(c => c === key));
    };
    await page.goto(origin + '/shop/');
    await categoryButton.click();
    await waitCategory(category);
    await page.locator('.tf-card[data-category="clothes"]:visible').first().click();
    const crumb = page.locator('.tf-crumb a[href*="category=clothes"]');
    await crumb.waitFor();
    await crumb.click();
    await page.waitForURL(/\/shop\/?\?category=clothes/);
    // Before the fix, the browser reveals every card and never activates Clothes.
    await waitCategory(category);
    await page.screenshot({ path: 'shop-filter-previews/' + width + '.png' });
    await page.locator('.tf-pill[data-filter="antiques"]').click();
    await waitCategory('antiques');
    await page.locator('#tf-q').fill('zzzz-no-matching-item-20261217');
    await page.locator('#tf-empty').waitFor({ state: 'visible' });
    assert.equal(await page.locator('.tf-card:visible').count(), 0);
    assert.equal(await page.locator('#tf-more').isVisible(), false);
    await page.locator('#tf-q').fill('');
    await waitCategory('antiques');
    await page.close();
    console.log('Shop filters passed after item navigation at ' + width + 'px');
  }
} finally {
  await browser.close();
}
