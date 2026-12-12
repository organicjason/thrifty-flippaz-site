// ==UserScript==
// @name         Thrifty Flippaz Local Crosslister
// @namespace    https://thriftyflippaz.com/
// @version      3.1.1
// @description  Marketplace only: fills the Item for sale form from the shop and keeps a list of what is already on Marketplace.
// @match        https://facebook.com/*
// @match        https://*.facebook.com/*
// @downloadURL  https://thriftyflippaz.com/ops/tf-crosslister.user.js
// @updateURL    https://thriftyflippaz.com/ops/tf-crosslister.user.js
// @run-at       document-end
// @inject-into  content
// @grant        GM.xmlHttpRequest
// @grant        GM.getValue
// @grant        GM.setValue
// @grant        GM.deleteValue
// @grant        GM.listValues
// @connect      i.ebayimg.com
// @connect      thriftyflippaz.com
// @connect      www.thriftyflippaz.com
// @noframes
// ==/UserScript==

// 3.1.1 (Dec 7): follows Marketplace parent → subcategory pickers and verifies each level.
// 3.1.0 (Dec 7): also picks the Marketplace category when the shop category makes it clear.
// Unclear ones (stickers, clothes with no men's/women's in the title) are left for Jay.
// 3.0.0 (Dec 7): back to the 1.0.0 Marketplace fill that worked on Jay's iPhone, plus one thing:
// a "posted on Marketplace" list so the picker only shows what still needs listing.
// Craigslist, OfferUp and Nextdoor are switched off until Marketplace is solid.
// Posted marks use the same storage keys as 2.x, so marks made in 2.x carry over.

(() => {
  'use strict';

  const site = 'https://thriftyflippaz.com';
  const platform = 'facebook_marketplace';
  const markPrefix = `tf-ledger:v2:listing:${platform}:`;
  const limit = 8;
  const minimumGap = 3 * 60 * 1000;
  const paceKey = 'tf-crosslister-v3-pace';
  const dateFormat = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Los_Angeles' });
  const normalize = (value) => value.trim().toLowerCase().replace(/\s+/g, ' ');
  const visible = (node) => node.getClientRects().length > 0;
  const fields = 'input:not([type=hidden],[type=file]), textarea, select, [contenteditable=true]';
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const store = {
    get: (key, fallback) => (typeof GM !== 'undefined' && GM.getValue ? GM.getValue(key, fallback) : fallback),
    set: (key, value) => GM.setValue(key, value),
    remove: (key) => GM.deleteValue(key),
    keys: async () => (typeof GM !== 'undefined' && GM.listValues ? GM.listValues() : []),
  };

  // ---- Form filling: unchanged from 1.0.0 ----

  function field(names, selectors = '', scope = document) {
    const direct = selectors && [...scope.querySelectorAll(selectors)].find(visible);
    return direct || [...scope.querySelectorAll(fields)].find((node) => {
      const labels = [
        node.getAttribute('aria-label'),
        node.placeholder,
        ...[...node.labels || []].map((label) => label.textContent),
        ...((node.getAttribute('aria-labelledby') || '').split(/\s+/)
          .map((id) => document.getElementById(id)?.textContent)),
      ];
      return visible(node) && labels.some((label) => label && names.includes(normalize(label)));
    });
  }

  function setValue(node, value) {
    if (!node || node.disabled || node.readOnly) return false;
    if (node.isContentEditable) {
      node.textContent = value;
    } else {
      const prototype = node instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype
        : node instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(prototype, 'value').set.call(node, value);
    }
    node.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
    node.dispatchEvent(new Event('change', { bubbles: true }));
    return node.isContentEditable ? node.textContent === value : node.value === value;
  }

  function conditionChoice(condition) {
    const value = normalize(condition || '');
    if (/\b(?:fair|poor|salvage|parts only)\b/.test(value)) return 'Used - Fair';
    if (/\b(?:like new)\b/.test(value)) return 'Used - Like New';
    if (/\b(?:excellent|very good|good|pre-owned|used)\b/.test(value) && !/not specified|unknown/.test(value)) return 'Used - Good';
    if (/\b(?:new|nos|unused|unopened|sealed)\b/.test(value)) return 'New';
    return '';
  }

  function conditionText(value) {
    return normalize(value).replace(/[–—]/g, '-').replace(/\s*-\s*/g, ' - ');
  }

  async function setCondition(item, scope) {
    const choice = conditionChoice(item.condition);
    if (!choice) return false;
    const control = field(['condition'], 'select[name="condition"], input[name="condition"]', scope);
    if (control instanceof HTMLSelectElement) {
      const option = [...control.options].find((node) => conditionText(node.text) === conditionText(choice));
      return Boolean(option && setValue(control, option.value));
    }
    const trigger = [...scope.querySelectorAll('[role=combobox], [aria-haspopup=listbox], button')]
      .find((node) => visible(node) && [node.getAttribute('aria-label'), node.textContent]
        .some((label) => label && /^condition(?:\s|$)/i.test(label.trim())));
    if (!trigger) return setValue(control, choice);
    trigger.click();
    for (let attempt = 0; attempt < 12; attempt++) {
      const option = [...document.querySelectorAll('[role=option], [role=menuitemradio], [role=listbox] button')]
        .find((node) => visible(node) && conditionText(node.textContent) === conditionText(choice));
      if (option) {
        option.click();
        return true;
      }
      await wait(50);
    }
    return false;
  }

  // Shop category -> ordered Marketplace path. Each level may have UI-label aliases.
  function categoryPath(item) {
    if (item.category === 'antiques') return [
      ['Antiques & Collectibles'],
      ['Antiques'],
    ];
    if (item.category === 'coins') return [
      ['Antiques & Collectibles'],
      ['Coins & Paper Money', 'Coins'],
    ];
    if (item.category === 'clothes') {
      const title = normalize(item.title || '');
      const women = /\bwom[ae]n'?s?\b|\bladies\b/.test(title);
      const men = /\bmen'?s?\b/.test(title.replace(/\bwom[ae]n'?s?\b/g, ''));
      if (women && !men) return [
        ['Clothing, Shoes & Accessories', 'Apparel'],
        ["Women's Clothing & Shoes", "Women's Clothing"],
      ];
      if (men && !women) return [
        ['Clothing, Shoes & Accessories', 'Apparel'],
        ["Men's Clothing & Shoes", "Men's Clothing"],
      ];
    }
    return [];
  }

  const categoryText = (value) => normalize(value || '').replace(/\s*&\s*|\s+and\s+/g, ' and ').replace(/[’]/g, "'");

  const categoryOptions = () => [...document.querySelectorAll(
    '[role=option], [role=menuitem], [role=menuitemradio], [role=radio], [role=listbox] [role=button], [role=dialog] [role=button], [role=dialog] [tabindex]'
  )].filter(visible);

  const matchingCategory = (aliases) => {
    const wanted = aliases.map(categoryText);
    return categoryOptions().find((node) => wanted.includes(categoryText(node.textContent)));
  };

  async function waitForCategory(aliases, attempts = 40) {
    for (let attempt = 0; attempt < attempts; attempt++) {
      const option = matchingCategory(aliases);
      if (option) return option;
      await wait(75);
    }
    return null;
  }

  async function setCategory(item, scope) {
    const path = categoryPath(item);
    if (!path.length) return false;
    const control = field(['category'], 'select[name="category"], input[name="category"]', scope);
    if (control instanceof HTMLSelectElement) {
      const aliases = path.flat().map(categoryText);
      const option = [...control.options].find((node) => aliases.includes(categoryText(node.text)));
      return Boolean(option && setValue(control, option.value));
    }
    const trigger = control || [...scope.querySelectorAll('[role=combobox], [aria-haspopup], [role=button], button, label')]
      .find((node) => visible(node) && [node.getAttribute('aria-label'), node.textContent]
        .some((label) => label && /^category(?:\s|$)/i.test(label.trim())));
    if (!trigger) return false;
    trigger.click();
    trigger.focus?.();

    // Some Facebook versions expose the final label immediately. Prefer that safe shortcut.
    const direct = await waitForCategory(path.at(-1), 6);
    if (direct) {
      direct.click();
      await wait(300);
      return true;
    }

    for (let level = 0; level < path.length; level++) {
      let option = await waitForCategory(path[level], level === 0 ? 18 : 40);
      if (!option && level === 0) {
        const search = document.activeElement?.matches?.('input:not([type=hidden],[type=file])') ? document.activeElement
          : [...document.querySelectorAll('[role=dialog] input[type=search], [role=dialog] input[type=text], input[role=combobox]')].find(visible);
        if (search) {
          setValue(search, path[level][0]);
          option = await waitForCategory(path[level], 20);
        }
      }
      if (!option) {
        document.activeElement?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        return false;
      }
      option.click();
      await wait(300);
      if (level < path.length - 1 && !await waitForCategory(path[level + 1], 40)) {
        document.activeElement?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        return false;
      }
    }
    return true;
  }

  const allowedHost = (url) => {
    const target = new URL(url);
    return target.protocol === 'https:' && (target.origin === site ||
      (target.hostname === 'i.ebayimg.com' && target.pathname.startsWith('/images/g/')));
  };

  async function request(url, responseType) {
    if (!allowedHost(url)) throw new Error('Unexpected feed or photo host');
    if (typeof GM !== 'undefined' && GM.xmlHttpRequest) {
      const response = await GM.xmlHttpRequest({
        method: 'GET', url, responseType, timeout: 15000, anonymous: true,
        headers: { 'Cache-Control': 'no-cache' },
      });
      if (response.status < 200 || response.status >= 300) throw new Error(`HTTP ${response.status}`);
      return response.response;
    }
    const response = await fetch(url, { cache: 'no-store', credentials: 'omit' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return responseType === 'blob' ? response.blob() : response.text();
  }

  function photoInput(scope = document) {
    return [...scope.querySelectorAll('input[type=file]')].find((node) =>
      !node.disabled && /image|\.(?:jpe?g|png|webp)/i.test(node.accept));
  }

  async function filesFor(item) {
    return Promise.all(item.images.map(async (url, index) => {
      const blob = await request(url, 'blob');
      if (!blob?.size || !blob.type.startsWith('image/')) throw new Error('Photo unavailable');
      const ext = blob.type.split('/')[1] || 'jpg';
      return new File([blob], `${item.slug}-${index + 1}.${ext}`, { type: blob.type });
    }));
  }

  async function attach(input, files) {
    if (!input?.isConnected || !files.length || input.files?.length) return false;
    if (!input.multiple && files.length > 1) return false;
    try {
      const transfer = new DataTransfer();
      files.forEach((file) => transfer.items.add(file));
      input.files = transfer.files;
      if (input.files.length !== files.length) return false;
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.dispatchEvent(new Event('change', { bubbles: true }));
      return true;
    } catch {
      return false;
    }
  }

  // ---- Posted-on-Marketplace list ----

  const marks = new Map(); // slug -> record saved on this device
  const markKey = (slug) => markPrefix + slug;
  const onRecord = (item) => item.platforms?.[platform]?.status === 'posted';
  const isPosted = (item) => onRecord(item) || marks.get(item.slug)?.status === 'posted';

  async function loadMarks() {
    marks.clear();
    for (const key of await store.keys()) {
      if (!key.startsWith(markPrefix)) continue;
      const value = await store.get(key, null);
      if (value?.status === 'posted') marks.set(key.slice(markPrefix.length), value);
    }
  }

  async function readPace() {
    const date = dateFormat.format(new Date());
    const saved = await store.get(paceKey, null);
    return saved?.date === date ? saved : { date, count: 0, last: 0 };
  }

  // ---- Bar ----

  const host = document.createElement('div');
  host.id = 'tf-crosslister';
  const shadow = host.attachShadow({ mode: 'open' });
  shadow.innerHTML = `
    <style>
      :host { position: fixed; z-index: 2147483647; bottom: max(8px, env(safe-area-inset-bottom));
        left: 50%; transform: translateX(-50%); width: min(480px, calc(100% - 16px)); color-scheme: light; }
      [hidden] { display: none !important; }
      section { background: #0B3D24; color: #FFF6E0; border: 1px solid #FFC72C; border-radius: 13px;
        box-shadow: 0 4px 18px #0005; padding: 8px 13px; font: 14px/1.4 system-ui, sans-serif; }
      header, .row { display: flex; align-items: center; gap: 8px; }
      header { justify-content: space-between; margin-bottom: 5px; }
      header strong { color: #FFC72C; }
      #count { font-size: 13px; white-space: nowrap; }
      .row + .row { margin-top: 5px; }
      select, button { min-height: 44px; border: 0; border-radius: 8px; padding: 5px 8px;
        font: 600 16px system-ui, sans-serif; color: #0B3D24; }
      select { flex: 1; width: 0; background: #FFF6E0; }
      button { flex: none; background: #FFC72C; cursor: pointer; }
      button.quiet { background: #FFF6E0; }
      button:disabled { opacity: .65; cursor: default; }
      p { margin: 5px 0 0; }
      .photos { display: flex; gap: 8px; overflow: auto; margin-top: 8px; }
      img { display: block; width: 76px; height: 76px; object-fit: contain; background: #FFF6E0; }
    </style>
    <section aria-label="Thrifty Flippaz crosslister">
      <header><strong>Marketplace</strong><span id="count"></span></header>
      <div class="row">
        <select id="items" aria-label="Inventory item"><option value="">Loading inventory…</option></select>
        <button id="fill" type="button" disabled>Fill Listing</button>
      </div>
      <div class="row">
        <button id="mark" type="button" class="quiet" disabled>On Marketplace ✓</button>
        <button id="view" type="button" class="quiet">Show posted</button>
        <button id="save" type="button" class="quiet" hidden>Save Photos</button>
      </div>
      <p role="status" aria-live="polite"></p>
      <div class="photos" hidden></div>
    </section>`;
  const $ = (selector) => shadow.querySelector(selector);
  const select = $('#items');
  const fill = $('#fill');
  const mark = $('#mark');
  const view = $('#view');
  const save = $('#save');
  const status = $('p');
  const count = $('#count');
  const gallery = $('.photos');
  const inventory = new Map();
  let showPosted = false;
  let savedFiles = [];
  let loading = false;
  let busy = false;
  const filledThisPage = new Set();

  function resetPhotos() {
    savedFiles = [];
    save.hidden = true;
    gallery.hidden = true;
    gallery.replaceChildren();
  }

  async function render(keep = select.value) {
    const items = [...inventory.values()];
    const posted = items.filter(isPosted);
    const shown = items.filter((item) => isPosted(item) === showPosted);
    select.replaceChildren(new Option(showPosted
      ? (shown.length ? 'Posted on Marketplace' : 'Nothing marked posted yet')
      : (shown.length ? 'Choose an item to list' : 'Everything is on Marketplace'), ''));
    for (const item of shown) select.add(new Option(`$${item.price} · ${item.title}`, item.slug));
    select.value = shown.some((item) => item.slug === keep) ? keep : '';
    view.textContent = showPosted ? 'Show to list' : 'Show posted';
    try {
      const pace = await readPace();
      count.textContent = `To list ${items.length - posted.length} · Posted ${posted.length} · Today ${pace.count}/${limit}`;
    } catch {
      count.textContent = `To list ${items.length - posted.length} · Posted ${posted.length}`;
    }
    controls();
  }

  function controls() {
    const item = inventory.get(select.value);
    const local = item && marks.has(item.slug);
    fill.disabled = busy || !item || showPosted;
    mark.disabled = busy || !item || (showPosted && !local);
    mark.textContent = showPosted ? 'Undo posted' : 'On Marketplace ✓';
    if (showPosted && item && !local) status.textContent = 'This one is on record as posted (repo list); it can only be changed there.';
  }

  save.addEventListener('click', async () => {
    if (savedFiles.length && navigator.canShare?.({ files: savedFiles })) {
      try {
        await navigator.share({ files: savedFiles });
        return;
      } catch (error) {
        if (error.name === 'AbortError') return;
      }
    }
    const item = inventory.get(select.value);
    if (!item) return;
    gallery.replaceChildren(...item.images.map((url, index) => {
      const link = document.createElement('a');
      link.href = url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      const image = document.createElement('img');
      image.src = url;
      image.alt = `Photo ${index + 1} of ${item.title}`;
      link.append(image);
      return link;
    }));
    gallery.hidden = false;
    status.textContent = 'Touch and hold a photo to save it. Then add it in the listing photo picker.';
  });

  async function findForm() {
    // Marketplace builds the form after the page loads; give it up to 4 seconds.
    for (let attempt = 0; attempt < 20; attempt++) {
      const title = field(['title'], 'input[name="title"]');
      if (title) {
        const scope = title.closest('form, [role=dialog], main, [role=main]') || document;
        return { title, scope };
      }
      await wait(200);
    }
    return null;
  }

  async function fillListing() {
    const item = inventory.get(select.value);
    if (!item || busy) return;
    busy = true;
    controls();
    resetPhotos();
    try {
      const pace = await readPace();
      if (pace.count >= limit) {
        status.textContent = `Daily limit reached (${limit} new Marketplace listings). Try again tomorrow.`;
        return;
      }
      if (Date.now() - pace.last < minimumGap) {
        const minutes = Math.ceil((minimumGap - Date.now() + pace.last) / 60000);
        status.textContent = `Wait about ${minutes} min before the next listing (keeps the account safe).`;
        return;
      }
      const form = await findForm();
      if (!form) {
        status.textContent = 'Form not found: open Marketplace → Create new listing → Item for sale, then tap Fill Listing.';
        return;
      }
      const { title, scope } = form;
      const price = field(['price'], '#price, input[name="price"]', scope);
      const description = field(['description'], 'textarea[name="description"]', scope);
      const missing = [];
      if (!setValue(title, item.title)) missing.push('title');
      if (!setValue(price, String(item.price))) missing.push('price');
      if (!setValue(description, item.description)) missing.push('description');
      if (!await setCondition(item, scope)) missing.push('condition');
      if (!await setCategory(item, scope)) missing.push('category');
      filledThisPage.add(item.slug);
      const review = missing.length ? `Fill by hand: ${missing.join(', ')}. ` : 'Text filled. ';

      status.textContent = review + 'Getting photos…';
      try { savedFiles = await filesFor(item); } catch { /* Save Photos can still open the originals. */ }
      const attached = await attach(photoInput(scope) || photoInput(), savedFiles);
      save.hidden = attached;
      status.textContent = review + (attached
        ? 'Photos added. Check category and photos, then publish. Tap On Marketplace ✓ after.'
        : 'Add photos: tap Save Photos, then pick them in the form. Publish, then tap On Marketplace ✓.');
    } catch (error) {
      status.textContent = `Fill stopped: ${error?.message || 'unknown error'}. Check the form before retrying.`;
    } finally {
      busy = false;
      controls();
    }
  }

  async function toggleMark() {
    const item = inventory.get(select.value);
    if (!item || busy) return;
    busy = true;
    controls();
    try {
      if (showPosted) {
        await store.remove(markKey(item.slug));
        status.textContent = `Moved back to the list: ${item.title}`;
      } else {
        const now = new Date().toISOString();
        const listing = location.pathname.match(/^\/marketplace\/item\/(\d+)/);
        const justListed = filledThisPage.has(item.slug);
        await store.set(markKey(item.slug), {
          status: 'posted', url: listing ? `https://www.facebook.com${listing[0]}/` : null,
          listingId: listing?.[1] || null, postedAt: now, verifiedAt: now,
          evidence: [justListed ? 'Filled and published by Jay in Safari' : 'Jay marked it as already on Marketplace'],
        });
        if (justListed) {
          const pace = await readPace();
          await store.set(paceKey, { date: pace.date, count: pace.count + 1, last: Date.now() });
        }
        status.textContent = `Marked posted: ${item.title}. Show posted → Undo posted if that was a mistake.`;
      }
      await loadMarks();
    } catch {
      status.textContent = 'Could not save that on this phone. Check Userscripts is allowed on facebook.com.';
    } finally {
      busy = false;
      resetPhotos();
      await render('');
    }
  }

  fill.addEventListener('click', () => fillListing());
  mark.addEventListener('click', () => toggleMark());
  view.addEventListener('click', () => {
    showPosted = !showPosted;
    status.textContent = '';
    resetPhotos();
    render('');
  });
  select.addEventListener('change', () => {
    resetPhotos();
    status.textContent = '';
    controls();
  });

  async function loadInventory() {
    if (loading || inventory.size) return;
    loading = true;
    try {
      const feed = JSON.parse(await request(`${site}/ops/local-feed.json`, 'text'));
      const items = Array.isArray(feed) ? feed : feed.items || [];
      for (const item of items) {
        if (!item.slug || !item.title || !Number.isFinite(item.price) || !item.images?.length) continue;
        item.images = item.images.filter((url) => { try { return allowedHost(url); } catch { return false; } });
        if (!item.images.length) continue;
        item.platforms ||= {};
        inventory.set(item.slug, item);
      }
      await loadMarks();
      await render('');
      if (!inventory.size) status.textContent = 'No available inventory in the feed.';
    } catch {
      select.replaceChildren(new Option('Inventory unavailable', ''));
      status.textContent = 'Could not load the shop list. Reload this page to retry.';
    } finally {
      loading = false;
    }
  }

  // Marketplace changes pages without reloading. Show the bar on create pages and on a listing page
  // (so "On Marketplace ✓" can save the new listing's link).
  function updateRoute() {
    const active = /^\/marketplace\/(?:create(?:\/|$)|item\/\d+)/.test(location.pathname);
    if (!active) {
      host.remove();
      return;
    }
    if (host.isConnected) return;
    document.body.append(host);
    if (inventory.size) render(); else loadInventory();
  }

  updateRoute();
  setInterval(updateRoute, 750);
})();
