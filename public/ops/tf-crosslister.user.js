// ==UserScript==
// @name         Thrifty Flippaz Local Crosslister
// @namespace    https://thriftyflippaz.com/
// @version      2.1.4
// @match        https://craigslist.org/*
// @match        https://*.craigslist.org/*
// @include      *://craigslist.org/*
// @include      *://*.craigslist.org/*
// @downloadURL  https://thriftyflippaz.com/ops/tf-crosslister.user.js
// @updateURL    https://thriftyflippaz.com/ops/tf-crosslister.user.js
// @match        https://facebook.com/*
// @match        https://*.facebook.com/*
// @match        https://*.offerup.com/*
// @match        https://*.nextdoor.com/*
// @require      https://thriftyflippaz.com/ops/tf-platform-ledger-v2.js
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

(() => {
  'use strict';

  const site = 'https://thriftyflippaz.com';
  const adapters = {
    facebook_marketplace: {
      domain: /(^|\.)facebook\.com$/,
      // Stay off Facebook's listing-type chooser; mount only after a type is selected.
      active: /^\/marketplace(?:\/(?!create\/?$).*)?$/,
      form: /^\/marketplace\/create\/item\/?$/, dailyLimit: 8, gap: 180000,
      title: 'input[name="title"], input[aria-label*="title" i]', labels: ['title', 'listing title'], condition: true,
      listing: /^\/marketplace\/item\/(\d+)\/?$/,
    },
    craigslist: {
      domain: /(^|\.)craigslist\.org$/, active: /./,
      form: /./, stagedPhotos: true,
      title: '#PostingTitle, input[name="PostingTitle"]', labels: ['posting title', 'title'],
      location: '#GeographicArea, input[name="GeographicArea"]',
      listing: /\/(\d+)\.html$/,
    },
    offerup: { domain: /(^|\.)offerup\.com$/, active: /./, listing: /^\/item\/detail\/([\w-]+)\/?$/ },
    nextdoor: { domain: /(^|\.)nextdoor\.com$/, active: /./ },
  };
  const target = Object.keys(adapters).find((key) => adapters[key].domain.test(location.hostname));
  if (!target) return;
  const adapter = adapters[target];
  const countKey = 'tf-crosslister-marketplace-v214'; // Count successful SKUs, not failed test taps.
  const draftKey = 'tf-crosslister-v2-selected';
  const photoKey = 'tf-crosslister-v2-craigslist-photos';
  const dateFormat = new Intl.DateTimeFormat('en-US', { timeZone: 'America/Los_Angeles' });
  const normalize = (value) => value.trim().toLowerCase().replace(/\s+/g, ' ');
  const craigslistWizard = () => target === 'craigslist' &&
    /choose the location that fits best|choose a category|what type of posting/i.test(document.body?.innerText || '');
  const trustedImage = (url) => {
    try {
      const image = new URL(url);
      return (image.origin === site && image.pathname.startsWith('/assets/')) ||
        (image.protocol === 'https:' && image.hostname === 'i.ebayimg.com' && image.pathname.startsWith('/images/g/'));
    } catch {
      return false;
    }
  };
  const visible = (node) => Boolean(node?.isConnected && node.getClientRects().length > 0);
  const fields = 'input:not([type=hidden],[type=file]), textarea, select, [contenteditable=true], [role=textbox]';
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const fieldNameMatches = (label, names) => {
    const actual = normalize(label || '').replace(/[\s:*]+$/g, '');
    return names.some((name) => {
      const wanted = normalize(name);
      return actual === wanted || actual.startsWith(`${wanted} `) || actual.endsWith(` ${wanted}`);
    });
  };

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
      return visible(node) && labels.some((label) => fieldNameMatches(label, names));
    });
  }

  function setValue(node, value) {
    if (!node || node.disabled || node.readOnly) return false;
    node.focus?.();
    if (node.isContentEditable) {
      node.textContent = value;
    } else {
      const prototype = node instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype
        : node instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
      const descriptor = Object.getOwnPropertyDescriptor(prototype, 'value');
      if (!descriptor?.set) return false;
      descriptor.set.call(node, value);
    }
    const InputEventClass = globalThis.InputEvent || Event;
    node.dispatchEvent(new InputEventClass('input', {
      bubbles: true, composed: true, inputType: 'insertText', data: String(value),
    }));
    node.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
    node.dispatchEvent(new Event('blur', { bubbles: true }));
    return node.isContentEditable ? node.textContent === String(value) : node.value === String(value);
  }

  function conditionChoice(condition) {
    const value = normalize(condition);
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

  async function request(url, responseType) {
    const target = new URL(url);
    if (target.origin !== site && !trustedImage(target.href)) throw new Error('Unexpected feed or photo host');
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
      !node.disabled && (/image|\.(?:jpe?g|png|webp)/i.test(node.accept) || (!node.accept && adapter.stagedPhotos)));
  }

  async function filesFor(item) {
    return Promise.all(item.images.map(async (url) => {
      const blob = await request(url, 'blob');
      if (!blob?.size || !blob.type.startsWith('image/')) throw new Error('Photo unavailable');
      return new File([blob], decodeURIComponent(new URL(url).pathname.split('/').pop()), { type: blob.type });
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

  const ledger = globalThis.TFPlatformLedger;
  const labels = { unknown: 'Unknown', not_posted: 'Not posted', draft: 'Draft', posted: 'Posted', ended: 'Ended', error: 'Error' };
  const stored = new Map();
  const inventory = new Map();
  let platformNames = {};
  let ready = false;
  let busy = false;
  let lastPath = '';
  let savedFiles = [];
  const recordKey = (platform, sku) => ledger.recordKey(platform, sku);
  const baselineKey = (platform) => ledger.baselineKey(platform);
  const effectiveRecord = (item, platform) => ledger.effectiveRecord(item, platform, stored);

  async function refreshLedger() {
    // Userscripts grants are shared by this installed script across its matched hosts.
    const keys = (await GM.listValues()).filter((key) => key.startsWith(ledger.prefix));
    const values = await Promise.all(keys.map(async (key) => [key, await GM.getValue(key)]));
    stored.clear();
    values.forEach(([key, value]) => stored.set(key, value));
  }

  function canFill() {
    if (!adapter.form?.test(location.pathname)) return false;
    if (!adapter.stagedPhotos) return true;
    return craigslistWizard() || location.hostname === 'post.craigslist.org' ||
      /\/posting(?:\/|$)/.test(location.pathname);
  }

  function fillRouteMessage() {
    if (target === 'facebook_marketplace') {
      return 'Open Marketplace → Sell → Item for sale, then tap Fill Listing again.';
    }
    if (target === 'craigslist') {
      return 'Open the Craigslist posting flow, then tap Fill Listing again.';
    }
    return 'Open this platform’s item listing form, then tap Fill Listing again.';
  }

  const host = document.createElement('div');
  host.id = 'tf-crosslister';
  const shadow = host.attachShadow({ mode: 'open' });
  shadow.innerHTML = `
    <style>
      :host { position:fixed; z-index:2147483647; bottom:max(8px,env(safe-area-inset-bottom)); left:50%;
        transform:translateX(-50%); width:min(500px,calc(100% - 16px)); color-scheme:light }
      [hidden] { display:none !important }
      section { background:#0B3D24; color:#FFF6E0; border:1px solid #FFC72C; border-radius:13px;
        box-shadow:0 4px 18px #0005; padding:8px 13px; font:14px/1.4 system-ui,sans-serif;
        max-height:65vh; overflow:auto }
      header,.row,footer { display:flex; gap:8px; align-items:center; margin-bottom:5px }
      header { justify-content:space-between }
      strong,summary { color:#FFC72C }
      select,button { min-height:44px; border:0; border-radius:8px; padding:5px 8px;
        font:600 16px system-ui,sans-serif; color:#0B3D24 }
      select { flex:1; min-width:0; background:#FFF6E0 }
      #items { display:none }
      #pick { flex:1; min-width:0; text-align:left; overflow:hidden; text-overflow:ellipsis; white-space:nowrap }
      #picker { display:grid; gap:6px; max-height:42vh; overflow:auto; margin:6px 0; padding:6px;
        border:1px solid #FFC72C; border-radius:8px; background:#FFF6E0 }
      #picker button { width:100%; min-height:48px; text-align:left; background:#FFF6E0;
        border:1px solid #0B3D24; white-space:normal }
      button { background:#FFC72C; cursor:pointer; touch-action:manipulation }
      button:disabled { opacity:.65; cursor:default }
      footer { flex-wrap:wrap; margin:5px 0 }
      p { margin:0 0 5px; overflow-wrap:anywhere }
      details { margin-top:5px }
      summary { cursor:pointer; min-height:32px; padding-top:8px }
      table { border-collapse:collapse; font-size:12px }
      td,th { text-align:left; padding:4px; border-bottom:1px solid #fff4; vertical-align:top }
      [data-scroll] { overflow:auto; max-height:200px }
      .photos { display:flex; gap:8px; overflow:auto }
      img { display:block; width:76px; height:76px; object-fit:contain; background:#FFF6E0 }
    </style>
    <section aria-label="Thrifty Flippaz crosslister">
      <header><strong id="heading">Thrifty Flippaz</strong><span id="count"></span></header>
      <div class="row"><label for="view">View</label><select id="view">
        <option value="queue">Posting queue</option><option value="posted">Show already posted</option>
      </select></div>
      <div class="row"><select id="items" aria-label="Inventory SKU"><option>Loading inventory…</option></select>
        <button id="pick" type="button" aria-haspopup="listbox" aria-expanded="false" disabled>Loading inventory…</button>
        <button id="fill" type="button" disabled>Fill Listing</button></div>
      <div id="picker" role="listbox" aria-label="Choose inventory item" hidden></div>
      <p id="context"></p><p id="pace" hidden></p><p id="status" role="status" aria-live="polite"></p>
      <footer>
        <button id="mark" type="button" hidden>Mark as posted</button>
        <button id="undo" type="button" hidden>Undo local post</button>
        <button id="save" type="button" hidden>Save Photos</button>
      </footer>
      <div class="photos" hidden></div>
      <details><summary>Inventory status</summary>
        <div data-scroll><table><thead></thead><tbody></tbody></table></div>
        <footer><button id="baseline" type="button" disabled>Confirm empty baseline</button></footer>
      </details>
    </section>`;
  const $ = (selector) => shadow.querySelector(selector);
  const view = $('#view');
  const select = $('#items');
  const pick = $('#pick');
  const picker = $('#picker');
  const fill = $('#fill');
  const mark = $('#mark');
  const undo = $('#undo');
  const save = $('#save');
  const baseline = $('#baseline');
  const status = $('#status');
  const gallery = $('.photos');

  function matrix() {
    if (!$('details').open) return;
    const columns = Object.keys(platformNames);
    const row = (values, tag) => {
      const tr = document.createElement('tr');
      for (const value of values) {
        const cell = document.createElement(tag);
        cell.textContent = value;
        tr.append(cell);
      }
      return tr;
    };
    $('thead').replaceChildren(row(['SKU', ...Object.values(platformNames)], 'th'));
    $('tbody').replaceChildren(...[...inventory.values()].map((item) =>
      row([item.sku, ...columns.map((key) => labels[effectiveRecord(item, key)?.status] || 'Unknown')], 'td')));
  }

  function controls() {
    const item = inventory.get(select.value);
    const record = item && effectiveRecord(item, target);
    const posted = record?.status === 'posted';
    select.disabled = view.disabled = busy || !ready;
    pick.disabled = busy || !ready || select.options.length <= 1;
    fill.hidden = !adapter.form;
    fill.disabled = busy || !ready || !item || posted;
    mark.hidden = !item || posted;
    undo.hidden = !item || !stored.has(recordKey(target, item.sku));
    const hasBaseline = stored.has(baselineKey(target));
    baseline.textContent = hasBaseline ? 'Undo empty baseline' : 'Confirm empty baseline';
    baseline.disabled = busy || !ready || (!hasBaseline && [...inventory.values()].some((entry) =>
      effectiveRecord(entry, target)?.status === 'posted'));
    mark.disabled = undo.disabled = busy || !ready;
    if (adapter.dailyLimit) {
      $('#pace').hidden = false;
      try {
        const pace = readPace();
        $('#pace').textContent = `FB Today: ${pace.count} / ${adapter.dailyLimit}`;
      } catch {
        $('#pace').textContent = 'Marketplace pacing storage unavailable.';
      }
    }
    $('#context').textContent = item ? ['ebay', 'facebook_marketplace', target]
      .filter((key, i, keys) => keys.indexOf(key) === i)
      .map((key) => `${platformNames[key]}: ${labels[effectiveRecord(item, key)?.status] || 'Unknown'}`).join(' · ') : '';
  }

  function render(preferred = select.value) {
    const postedView = view.value === 'posted';
    const options = ledger.targetQueue(inventory.values(), target, stored, postedView);
    select.replaceChildren(new Option(options.length ? 'Choose an item' : 'No items in this view', ''),
      ...options.map((item) => new Option(`${item.price} · ${item.title}`, item.sku)));
    if (options.some((item) => item.sku === preferred)) select.value = preferred;
    picker.hidden = true;
    pick.setAttribute('aria-expanded', 'false');
    picker.replaceChildren(...options.map((item) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.sku = item.sku;
      button.setAttribute('role', 'option');
      button.textContent = `${item.price} · ${item.title}`;
      button.addEventListener('click', () => {
        select.value = item.sku;
        picker.hidden = true;
        pick.setAttribute('aria-expanded', 'false');
        select.dispatchEvent(new Event('change', { bubbles: true }));
      });
      return button;
    }));
    pick.textContent = select.value ? select.selectedOptions[0]?.textContent || 'Choose an item'
      : options.length ? 'Choose an item' : 'No items in this view';
    $('#heading').textContent = `Thrifty Flippaz · ${platformNames[target]} · v2.1.4`;
    $('#count').textContent = `${options.length} ${postedView ? 'posted' : 'in queue'}`;
    controls();
    matrix();
  }

  function resetPhotos() {
    savedFiles = [];
    save.hidden = gallery.hidden = true;
    gallery.replaceChildren();
  }

  pick.addEventListener('click', () => {
    if (pick.disabled) return;
    picker.hidden = !picker.hidden;
    pick.setAttribute('aria-expanded', String(!picker.hidden));
  });
  select.addEventListener('change', () => {
    resetPhotos();
    picker.hidden = true;
    pick.setAttribute('aria-expanded', 'false');
    pick.textContent = select.value ? select.selectedOptions[0]?.textContent || 'Choose an item' : 'Choose an item';
    status.textContent = '';
    controls();
  });
  view.addEventListener('change', () => {
    resetPhotos();
    status.textContent = '';
    render();
  });
  $('details').addEventListener('toggle', matrix);

  async function recordAction(action) {
    if (busy || !ready) return;
    const sku = select.value;
    const item = inventory.get(sku);
    if (action !== 'baseline' && !item) return;
    busy = true;
    controls();
    try {
      await refreshLedger();
      const key = action === 'baseline' ? baselineKey(target) : recordKey(target, sku);
      const label = platformNames[target];
      if (action === 'baseline') {
        if (stored.has(key)) {
          if (!window.confirm(`Remove your empty baseline for ${label}?`)) return;
          await GM.deleteValue(key);
        } else {
          if ([...inventory.values()].some((entry) => effectiveRecord(entry, target)?.status === 'posted')) return;
          if (!window.confirm(`Confirm you have never posted inventory on ${label}. This applies only to ${label}.`)) return;
          await GM.setValue(key, new Date().toISOString());
        }
      } else if (action === 'undo') {
        if (!stored.has(key) || !window.confirm(`Remove the local ${label} post record for “${item.title}”?`)) return;
        await GM.deleteValue(key);
      } else {
        if (effectiveRecord(item, target)?.status === 'posted') return;
        const match = location.pathname.match(adapter.listing || /$^/);
        const url = match ? location.origin + location.pathname : null;
        const message = url
          ? `Confirm the current page is your published ${label} listing for “${item.title}”. Save this link? ${url}`
          : `Confirm you already published “${item.title}” on ${label}. Record it on this device?`;
        if (!window.confirm(message)) return;
        const now = new Date().toISOString();
        await GM.setValue(key, {
          status: 'posted', url, listingId: match?.[1] || null, postedAt: now,
          verifiedAt: now, evidence: ['Seller confirmed manual publication in Safari'],
          ...(!url ? { note: 'Listing URL unavailable at confirmation' } : {}),
        });
      }
      await refreshLedger();
      resetPhotos();
      status.textContent = action === 'mark' ? `Recorded for ${label} on this device.` : 'Local ledger updated.';
    } catch {
      status.textContent = 'Could not update the local ledger.';
    } finally {
      busy = false;
      render(sku);
    }
  }

  mark.addEventListener('click', () => recordAction('mark'));
  undo.addEventListener('click', () => recordAction('undo'));
  baseline.addEventListener('click', () => recordAction('baseline'));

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
    status.textContent = 'Touch and hold a photo to save it, then add it in the photo picker.';
  });

  function readPace() {
    const date = dateFormat.format(new Date());
    const saved = JSON.parse(localStorage.getItem(countKey) || 'null');
    return saved?.date === date
      ? { date, count: Number(saved.count) || 0, lastFill: Number(saved.lastFill) || 0,
        skus: Array.isArray(saved.skus) ? saved.skus : [] }
      : { date, count: 0, lastFill: 0, skus: [] };
  }

  function checkFillPace(sku) {
    if (!adapter.dailyLimit) return '';
    const pace = readPace();
    if (pace.skus.includes(sku)) return '';
    if (pace.count >= adapter.dailyLimit) return 'Daily listing limit reached.';
    const delay = pace.lastFill + adapter.gap - Date.now();
    return delay > 0 ? `Wait ${Math.ceil(delay / 1000)}s before filling a different item.` : '';
  }

  function commitFillPace(sku) {
    if (!adapter.dailyLimit) return;
    const pace = readPace();
    if (pace.skus.includes(sku)) return;
    localStorage.setItem(countKey, JSON.stringify({
      date: pace.date, count: pace.count + 1, lastFill: Date.now(), skus: [...pace.skus, sku],
    }));
  }

  async function locateListingFields() {
    let result = {};
    for (let attempt = 0; attempt < 40; attempt++) {
      const title = field(adapter.labels, adapter.title);
      const scope = title?.closest('form, [role=dialog], main, [role=main]') || document;
      const price = field(['price', 'listing price'],
        '#price, input[name="price"], input[aria-label*="price" i]', scope);
      const description = field(['description', 'listing description'],
        '#PostingBody, textarea[name="PostingBody"], textarea[name="description"], textarea[aria-label*="description" i], [contenteditable=true][aria-label*="description" i]',
        scope);
      const input = photoInput(scope) || photoInput();
      result = { title, scope, price, description, input };
      if ((title && price && description) || (adapter.stagedPhotos && input)) return result;
      status.textContent = 'Waiting for the listing fields to finish loading…';
      await wait(250);
    }
    return result;
  }

  async function fillListing(photosOnly = false) {
    const item = inventory.get(select.value);
    if (!ready || busy || !item) return;
    if (!canFill()) {
      status.textContent = fillRouteMessage();
      return;
    }
    busy = true;
    controls();
    try {
      if (craigslistWizard()) {
        const radios = [...document.querySelectorAll('input[type="radio"]')];
        const santaCruz = radios.find((radio) => normalize(
          radio.labels?.[0]?.textContent || radio.closest('label')?.textContent ||
          radio.parentElement?.textContent || '').includes('santa cruz co'));
        if (santaCruz && !santaCruz.checked) {
          santaCruz.click();
          santaCruz.dispatchEvent(new Event('change', { bubbles: true }));
        }
        const continueButton = [...document.querySelectorAll('button, input[type="submit"], input[type="button"]')]
          .find((button) => /continue/i.test(button.textContent || button.value || ''));
        if (!santaCruz || !continueButton) {
          status.textContent = 'Choose Santa Cruz County and tap Craigslist continue.';
          return;
        }
        try { sessionStorage.setItem(draftKey, item.sku); } catch { /* The item remains selected when storage is available. */ }
        status.textContent = 'Continuing with Santa Cruz County…';
        continueButton.click();
        return;
      }
      await refreshLedger();
      const current = effectiveRecord(item, target)?.status;
      if (current === 'posted') {
        status.textContent = 'This SKU is already posted on this platform.';
        return;
      }
      if (current === 'unknown' && !photosOnly &&
        !window.confirm(`Have you checked that “${item.title}” has no existing ${platformNames[target]} listing?`)) return;
      const { title, scope, price, description, input } = await locateListingFields();
      if ((!title || !price || !description) && !(adapter.stagedPhotos && input)) {
        const missing = [
          !title && 'title', !price && 'price', !description && 'description',
        ].filter(Boolean).join(', ');
        status.textContent = `Could not find: ${missing}. Reload this form once, then tap Fill Listing.`;
        return;
      }
      const waitMessage = checkFillPace(item.sku);
      if (waitMessage) {
        status.textContent = waitMessage;
        return;
      }
      resetPhotos();
      const missing = [];
      if (!photosOnly && title) {
        if (!setValue(title, item.title)) missing.push('title');
        if (!setValue(price, String(item.price))) missing.push('price');
        if (!setValue(description, item.description)) missing.push('description');
        if (adapter.location && !setValue(field(['city or neighborhood', 'location'], adapter.location, scope), 'Santa Cruz')) missing.push('location');
        if (adapter.condition && !await setCondition(item, scope)) missing.push('condition');
        try { sessionStorage.setItem(draftKey, item.sku); } catch { /* Choose the SKU again after navigation. */ }
      }
      const coreMissing = missing.filter((name) => ['title', 'price', 'description'].includes(name));
      if (!photosOnly && !coreMissing.length) commitFillPace(item.sku);
      const review = missing.length ? `Fill ${missing.join(', ')} manually. ` : '';
      if (adapter.stagedPhotos && !input) {
        try { sessionStorage.setItem(photoKey, JSON.stringify({ sku: item.sku, until: Date.now() + 30 * 60000 })); }
        catch { /* The photo step also accepts an explicit fill tap. */ }
        status.textContent = review + 'Continue to the Craigslist photo step.';
        return;
      }
      status.textContent = review + 'Preparing photos…';
      try { savedFiles = await filesFor(item); } catch { /* The original photos can still be opened. */ }
      const attached = await attach(input, savedFiles);
      if (adapter.stagedPhotos && attached) {
        try { sessionStorage.removeItem(photoKey); } catch { /* Storage is optional for manual fills. */ }
      }
      save.hidden = attached && !adapter.condition;
      status.textContent = review + (attached
        ? 'Photos sent to the form. Check the previews before publishing.'
        : 'Use Save Photos if the photo picker did not accept the photos.');
    } catch (error) {
      status.textContent = `Fill error: ${error?.message || 'unknown error'}. Reload once and retry.`;
    } finally {
      busy = false;
      render(item.sku);
    }
  }

  fill.addEventListener('click', () => fillListing());
  async function mount() {
    try {
      if (!ledger) throw new Error('Shared queue engine missing');
      const feed = JSON.parse(await request(`${site}/ops/local-feed.json`, 'text'));
      if (feed.version !== 2 || !feed.platforms?.[target] || !Array.isArray(feed.items)) throw new Error('Invalid feed version');
      platformNames = feed.platforms;
      for (const item of feed.items) {
        if (item.sku && item.title && item.platforms?.ebay?.status === 'posted'
          && Number.isFinite(item.price) && item.images?.length
          && item.images.every(trustedImage)) inventory.set(item.sku, item);
      }
      await refreshLedger();
      ready = true;
      let previous = '';
      try { previous = sessionStorage.getItem(draftKey) || ''; } catch { /* Optional navigation context. */ }
      render(previous);
      if (adapter.stagedPhotos && select.value && photoInput()) {
        let pending;
        try { pending = JSON.parse(sessionStorage.getItem(photoKey) || 'null'); } catch { /* Manual fill remains available. */ }
        if (pending?.sku === select.value && pending.until > Date.now()) await fillListing(true);
      }
      if (!adapter.form) status.textContent = 'Use this queue to review SKUs and record manual posts.';
    } catch {
      select.replaceChildren(new Option('Queue unavailable', ''));
      status.textContent = 'Update the script or reload to reconnect to the feed and Userscripts storage.';
    }
  }

  let mounted = false;
  function updateRoute() {
    if (lastPath === location.pathname) return;
    lastPath = location.pathname;
    const active = target === 'craigslist' || (adapter.active.test(lastPath) && (!adapter.stagedPhotos ||
      location.hostname === 'post.craigslist.org' || /\/posting(?:\/|$)|\/\d+\.html$/.test(lastPath)));
    if (!active) {
      host.remove();
      return;
    }
    document.body.append(host);
    if (!mounted) {
      mounted = true;
      mount();
    } else controls();
  }

  window.addEventListener('focus', async () => {
    if (!ready || busy || !host.isConnected) return;
    try { await refreshLedger(); render(); } catch { /* Mutation still requires a fresh ledger read. */ }
  });
  updateRoute();
  setInterval(updateRoute, 750);
})();
