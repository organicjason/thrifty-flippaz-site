// ==UserScript==
// @name         Thrifty Flippaz Local Crosslister
// @namespace    https://thriftyflippaz.com/
// @version      1.1.0
// @match        https://*.craigslist.org/*
// @match        https://facebook.com/*
// @match        https://*.facebook.com/*
// @run-at       document-end
// @inject-into  content
// @grant        GM.xmlHttpRequest
// @noframes
// ==/UserScript==

(() => {
  'use strict';

  const site = 'https://thriftyflippaz.com';
  const facebook = /(^|\.)facebook\.com$/.test(location.hostname);
  const limit = 8;
  const minimumGap = 3 * 60 * 1000;
  const countKey = 'tf-crosslister-marketplace';
  const postedKey = 'tf-crosslister-posted';
  const selectionKey = 'tf-crosslister-last-marketplace-item';
  const statuses = {
    not_posted: 'Not on Facebook',
    unknown: 'Needs review',
    posted: 'Already posted',
    all: 'All inventory',
  };
  const draftKey = 'tf-crosslister-craigslist-photos';
  const dateFormat = new Intl.DateTimeFormat('en-US', { timeZone: 'America/Los_Angeles' });
  const normalize = (value) => value.trim().toLowerCase().replace(/\s+/g, ' ');
  const visible = (node) => node.getClientRects().length > 0;
  const fields = 'input:not([type=hidden],[type=file]), textarea, select, [contenteditable=true]';
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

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
    if (target.origin !== site) throw new Error('Unexpected feed or photo host');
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
      !node.disabled && (/image|\.(?:jpe?g|png|webp)/i.test(node.accept) || (!node.accept && !facebook)));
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

  function readPace() {
    const date = dateFormat.format(new Date());
    const saved = JSON.parse(localStorage.getItem(countKey) || 'null');
    return saved?.date === date ? saved : { date, count: 0, lastFill: 0 };
  }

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
      header, .controls { display: flex; align-items: center; gap: 8px; }
      header { justify-content: space-between; margin-bottom: 5px; }
      header strong { color: #FFC72C; }
      select, button { min-height: 44px; border: 0; border-radius: 8px; padding: 5px 8px;
        font: 600 16px system-ui, sans-serif; color: #0B3D24; }
      select { flex: 1; width: 0; background: #FFF6E0; }
      button { flex: none; background: #FFC72C; cursor: pointer; }
      button:disabled { opacity: .65; cursor: default; }
      .filters { display: flex; gap: 8px; align-items: center; margin-bottom: 5px; }
      .filters select { width: auto; }
      .item-status { margin-top: 5px; color: #FFC72C; overflow-wrap: anywhere; }
      footer { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 5px; }
      p { margin: 0; flex: 1 1 150px; }
      .photos { display: flex; gap: 8px; overflow: auto; margin-top: 8px; }
      img { display: block; width: 76px; height: 76px; object-fit: contain; background: #FFF6E0; }
    </style>
    <section aria-label="Thrifty Flippaz crosslister">
      <header><strong>Thrifty Flippaz</strong><span id="count" hidden></span></header>
      <label class="filters" for="tf-queue">Facebook queue
        <select id="tf-queue">
          <option value="not_posted">Not on Facebook</option>
          <option value="unknown">Needs review</option>
          <option value="posted">Already posted</option>
          <option value="all">All inventory</option>
        </select>
      </label>
      <div class="controls">
        <select aria-label="Inventory item"><option value="">Loading inventory…</option></select>
        <button id="fill" type="button" disabled>Fill Listing</button>
      </div>
      <p class="item-status" hidden></p>
      <footer>
        <p role="status" aria-live="polite"></p>
        <button id="save" type="button" hidden>Save Photos</button>
        <button id="mark" type="button" hidden>Mark as posted</button>
        <button id="undo" type="button" hidden>Undo local mark</button>
      </footer>
      <div class="photos" hidden></div>
    </section>`;
  const select = shadow.querySelector('[aria-label="Inventory item"]');
  const filter = shadow.querySelector('#tf-queue');
  const itemStatus = shadow.querySelector('.item-status');
  const mark = shadow.querySelector('#mark');
  const undo = shadow.querySelector('#undo');
  const fill = shadow.querySelector('#fill');
  const save = shadow.querySelector('#save');
  const status = shadow.querySelector('[role=status]');
  const count = shadow.querySelector('#count');
  const gallery = shadow.querySelector('.photos');
  const inventory = new Map();
  let savedFiles = [];
  let loading = false;
  let loaded = false;
  let localMarks = {};
  let storageAvailable = true;
  let busy = false;

  function readMarks() {
    if (!facebook) return;
    try {
      const marks = JSON.parse(localStorage.getItem(postedKey) || '{}');
      if (!marks || typeof marks !== 'object' || Array.isArray(marks)) throw new Error('Invalid marks');
      localMarks = marks;
      storageAvailable = true;
    } catch {
      storageAvailable = false;
    }
  }

  function localMark(slug) {
    return Object.prototype.hasOwnProperty.call(localMarks, slug) ? localMarks[slug] : null;
  }

  function effectiveStatus(item) {
    if (localMark(item.slug) || item.facebook?.status === 'posted') return 'posted';
    if (item.facebook?.status === 'not_posted' && item.facebook.evidence?.length) return 'not_posted';
    return 'unknown';
  }

  function canFill(item) {
    return item && (!facebook || (storageAvailable && /^\/marketplace\/create(?:\/|$)/.test(location.pathname)
      && effectiveStatus(item) !== 'posted'));
  }

  function refreshControls() {
    const item = inventory.get(select.value);
    const statusLabel = item && effectiveStatus(item);
    fill.disabled = busy || !canFill(item);
    fill.hidden = facebook && !/^\/marketplace\/create(?:\/|$)/.test(location.pathname);
    mark.hidden = !facebook || !storageAvailable || !item || statusLabel === 'posted';
    undo.hidden = !facebook || !storageAvailable || !item || !localMark(item.slug);
    mark.disabled = undo.disabled = busy;
    itemStatus.hidden = !item || filter.value === 'not_posted';
    itemStatus.textContent = item ? statuses[statusLabel] + (localMark(item.slug) ? ' · marked on this device' : '') : '';
  }

  function renderQueue(preferred = select.value) {
    const options = [];
    for (const item of inventory.values()) {
      const itemState = effectiveStatus(item);
      if (filter.value !== 'all' && filter.value !== itemState) continue;
      const label = filter.value === 'not_posted' ? '' : `${statuses[itemState]} · `;
      options.push(new Option(`${label}$${item.price} · ${item.title}`, item.slug));
    }
    select.replaceChildren(new Option(options.length ? 'Choose an item' : 'No items in this queue', ''), ...options);
    select.value = options.some((option) => option.value === preferred) ? preferred : '';
    refreshControls();
    if (!storageAvailable) status.textContent = 'Safari storage is unavailable. Marketplace fills are paused.';
    else if (!options.length && filter.value === 'not_posted') status.textContent = 'No confirmed items. Check Needs review.';
    else status.textContent = '';
  }

  function updateLocalMark(remove) {
    const item = inventory.get(select.value);
    if (!facebook || !item || busy) return;
    readMarks();
    if (!storageAvailable || (remove ? !localMark(item.slug) : effectiveStatus(item) === 'posted')) return;
    const question = remove
      ? `Remove the local posted mark for “${item.title}”?`
      : `Confirm you already published “${item.title}” on Facebook Marketplace. Save a posted mark on this device?`;
    if (!window.confirm(question)) return;
    try {
      const next = { ...localMarks };
      if (remove) delete next[item.slug];
      else next[item.slug] = new Date().toISOString();
      localStorage.setItem(postedKey, JSON.stringify(next));
      localMarks = next;
      resetPhotos();
      renderQueue();
      status.textContent = remove ? 'Local mark removed.' : 'Marked as posted on this device. Undo from Already posted.';
    } catch {
      status.textContent = 'Safari could not save the change.';
    }
  }

  mark.addEventListener('click', () => updateLocalMark(false));
  undo.addEventListener('click', () => updateLocalMark(true));

  function refreshCount() {
    if (!facebook) return;
    count.hidden = false;
    try {
      count.textContent = `FB Today: ${readPace().count} / ${limit}`;
    } catch {
      count.textContent = 'FB count unavailable';
    }
  }

  function resetPhotos() {
    savedFiles = [];
    save.hidden = true;
    gallery.hidden = true;
    gallery.replaceChildren();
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

  function craigslistPhotoStep() {
    try {
      const pending = JSON.parse(sessionStorage.getItem(draftKey) || 'null');
      if (pending && Date.now() - pending.time < 30 * 60 * 1000) return pending.slug;
    } catch { /* A separate photo step is still fillable by selecting the item again. */ }
    return '';
  }

  async function fillListing({ photosOnly = false } = {}) {
    const item = inventory.get(select.value);
    if (!item || busy) return;
    readMarks();
    if (!canFill(item)) {
      renderQueue();
      return;
    }
    if (facebook && effectiveStatus(item) === 'unknown' &&
      !window.confirm(`Have you checked Facebook Marketplace and confirmed “${item.title}” is not already listed?`)) return;
    busy = fill.disabled = select.disabled = filter.disabled = true;
    refreshControls();
    resetPhotos();
    try {
      const title = facebook ? field(['title'], 'input[name="title"]')
        : field(['posting title', 'title'], '#PostingTitle, input[name="PostingTitle"]');
      const scope = title?.closest('form, [role=dialog], main, [role=main]') || document;
      const price = field(['price'], '#price, input[name="price"]', scope);
      const description = field(['description'], '#PostingBody, textarea[name="PostingBody"], textarea[name="description"]', scope);
      const locationField = facebook ? null : field(['city or neighborhood', 'specific location', 'location'], '#GeographicArea, input[name="GeographicArea"]', scope);
      const input = photoInput(scope) || photoInput();
      if (!photosOnly && facebook) {
        if (!title || !price || !description) {
          status.textContent = 'Open the Marketplace item listing form first.';
          return;
        }
        const pace = readPace();
        if (pace.count >= limit) {
          status.textContent = 'Daily Marketplace fill limit reached.';
          return;
        }
        if (Date.now() - pace.lastFill < minimumGap) {
          const seconds = Math.ceil((minimumGap - Date.now() + pace.lastFill) / 1000);
          status.textContent = `Wait ${seconds}s before the next Marketplace fill.`;
          return;
        }
        // Record synchronously before touching the form, including partial fills.
        localStorage.setItem(countKey, JSON.stringify({ date: pace.date, count: pace.count + 1, lastFill: Date.now() }));
        refreshCount();
      } else if (!facebook && (!title || !price || !description) && !input) {
        status.textContent = 'Open a Craigslist listing or photo step first.';
        return;
      }

      const missing = [];
      if (!photosOnly && title) {
        if (!setValue(title, item.title)) missing.push('title');
        if (!setValue(price, String(item.price))) missing.push('price');
        if (!setValue(description, item.description)) missing.push('description');
        if (!facebook && !setValue(locationField, 'Santa Cruz')) missing.push('location');
        if (facebook && !await setCondition(item, scope)) missing.push('condition');
      }
      const review = missing.length ? `Fill ${missing.join(', ')} manually. ` : '';
      if (!facebook && !input) {
        try {
          sessionStorage.setItem(draftKey, JSON.stringify({ slug: item.slug, time: Date.now() }));
          status.textContent = review + 'Continue to the photo step to attach photos.';
        } catch {
          status.textContent = review + 'Select the same item on the photo step, then tap Fill Listing.';
        }
        return;
      }

      status.textContent = review + 'Preparing photos…';
      try { savedFiles = await filesFor(item); } catch { /* Safari can still open the original photos. */ }
      const attached = await attach(input, savedFiles);
      if (!facebook && attached) {
        try { sessionStorage.removeItem(draftKey); } catch { /* Storage may be disabled. */ }
      }
      save.hidden = attached && !facebook;
      status.textContent = review + (attached
        ? 'Photos sent to the form. Check the previews before publishing.'
        : 'Check the photo picker, or use Save Photos to add them manually.');
    } catch {
      status.textContent = 'Could not finish the fill. Check the form before retrying.';
    } finally {
      busy = false;
      select.disabled = filter.disabled = false;
      refreshControls();
    }
  }

  fill.addEventListener('click', () => fillListing());
  select.addEventListener('change', () => {
    resetPhotos();
    if (facebook) {
      try { sessionStorage.setItem(selectionKey, select.value); } catch { /* Select again after navigation. */ }
    }
    refreshControls();
    status.textContent = '';
  });
  filter.addEventListener('change', () => {
    resetPhotos();
    renderQueue();
  });
  window.addEventListener('storage', (event) => {
    if (event.key === countKey) refreshCount();
    if (facebook && (event.key === postedKey || event.key === null) && loaded) {
      readMarks();
      if (!busy) {
        resetPhotos();
        renderQueue();
      }
    }
  });

  async function loadInventory() {
    if (loading || loaded) return;
    loading = true;
    try {
      const items = JSON.parse(await request(`${site}/ops/local-feed.json`, 'text'));
      for (const item of items) {
        if (!item.slug || !item.title || !Number.isFinite(item.price) ||
          !item.images?.length || !item.images.every((url) => url.startsWith(`${site}/assets/`))) continue;
        inventory.set(item.slug, item);
      }
      loaded = true;
      readMarks();
      const pending = !facebook && photoInput() && craigslistPhotoStep();
      if (pending && inventory.has(pending)) {
        filter.value = effectiveStatus(inventory.get(pending));
        renderQueue(pending);
        await fillListing({ photosOnly: true });
      } else {
        let previous = '';
        if (facebook && !/^\/marketplace\/create(?:\/|$)/.test(location.pathname)) {
          try { previous = sessionStorage.getItem(selectionKey) || ''; } catch { /* Optional context. */ }
          if (inventory.has(previous)) filter.value = effectiveStatus(inventory.get(previous));
        }
        renderQueue(previous);
      }
    } catch {
      select.replaceChildren(new Option('Inventory unavailable', ''));
      status.textContent = 'Reload this page to retry the inventory feed.';
    } finally {
      loading = false;
    }
  }

  // Keep the mark action available after Marketplace returns to its selling or item page.
  let lastPath = '';
  function updateRoute() {
    if (lastPath === location.pathname && host.isConnected) return;
    lastPath = location.pathname;
    const active = facebook ? /^\/marketplace\/(?:create|you|item)(?:\/|$)/.test(location.pathname)
      : location.hostname === 'post.craigslist.org' || /\/posting(?:\/|$)/.test(location.pathname);
    if (!active || host.isConnected) {
      if (!active) host.remove();
      else refreshControls();
      return;
    }
    document.body.append(host);
    refreshCount();
    loadInventory();
  }

  updateRoute();
  if (facebook) setInterval(updateRoute, 750);
})();
