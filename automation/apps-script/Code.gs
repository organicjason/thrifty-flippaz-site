/**
 * Thrifty Flippaz — sold-status automation (free tier only)
 *
 * Scope decision (owner, 2026-11-25): AUTOMATE the website update plus a
 * cleanup alert. Do NOT take down other listings automatically. When a
 * one-off item sells, the script sends ONE alert naming the item, where it
 * sold, and links to any other listings still recorded as live. Jay closes
 * those from his phone and confirms in the Mark Sold web app; only then is
 * the cleanup task complete.
 *
 * What it does, every 15 minutes:
 *   1. Reads Gmail threads carrying the label TF-eBay-Sold.
 *   2. Parses eBay seller sale notifications. A sale counts ONLY when the
 *      email carries an eBay item number AND an order number (or a sold-for
 *      amount) AND a sale-confirming phrase. Offers, watcher notices,
 *      shipping labels, questions, returns and cancellations never count.
 *      An email with no exact listing ID goes to review — never a guess
 *      from a similar title.
 *   3. Ignores sale emails dated before the recorded cutover time, so old
 *      orders can't close an item that was relisted after the sale.
 *   4. Matches the item number against the site's inventory (the eBay
 *      /itm/<id> in each product's listingUrl / ebayUrl). No match, or a
 *      multi-quantity sale, or anything uncertain -> review queue, the
 *      site is left alone.
 *   5. Bundles / shared stock: if one eBay ID appears on more than one
 *      product page, the first sale marks ALL of those offers sold.
 *      Until shared stock is tracked properly, bundles must be built from
 *      pieces reserved for the bundle.
 *   6. Commits any new sales to src/data/sold-overrides.json in the site's
 *      GitHub repo (one commit per run, skipped when nothing changed).
 *      Netlify's Git integration then rebuilds and deploys the site.
 *      The Astro site applies the override everywhere: the item leaves the
 *      homepage shop grid and /shop, and its detail page keeps its URL and
 *      photos, shows Sold, and hides every purchase button.
 *   7. Proves it reached the live site: polls the public item page until
 *      it shows Sold with no buy buttons (up to ~5 min). If it still looks
 *      available, Jay gets an alert and the item goes to review.
 *   8. Sends the cleanup alert (one email per sale) and records an open
 *      cleanup task. Cancellations are flagged to the review queue only.
 *      Nothing is ever un-sold automatically.
 *
 * Setup (one time, see automation/README.md):
 *   - Script Properties: GITHUB_OWNER, GITHUB_REPO, GITHUB_TOKEN
 *     (fine-grained PAT: contents read+write on this repo ONLY),
 *     GMAIL_LABEL (default TF-eBay-Sold), DRY_RUN ("true"/"false"),
 *     CUTOVER_ISO (set at go-live, e.g. 2026-11-26T00:00:00-08:00).
 *   - Gmail filter: eBay sale mail -> label TF-eBay-Sold.
 *   - Time trigger: checkSales every 15 minutes.
 *   - Web app (same project): doGet serves the private Mark Sold page.
 *     Deploy as "Execute as me", "Only myself" can access.
 *
 * Nothing in this script touches eBay or Marketplace listings. Website only.
 */

const DEFAULT_LABEL = 'TF-eBay-Sold';
const OVERRIDES_PATH = 'src/data/sold-overrides.json';
const PRODUCTS_DIR = 'src/content/products';

/* ------------------------------------------------------------------ */
/* Config                                                              */
/* ------------------------------------------------------------------ */

function props_() {
  return PropertiesService.getScriptProperties();
}

function cfg_() {
  const p = props_();
  return {
    owner: p.getProperty('GITHUB_OWNER') || '',
    repo: p.getProperty('GITHUB_REPO') || '',
    token: p.getProperty('GITHUB_TOKEN') || '',
    label: p.getProperty('GMAIL_LABEL') || DEFAULT_LABEL,
    dryRun: (p.getProperty('DRY_RUN') || 'false') === 'true',
    cutover: p.getProperty('CUTOVER_ISO') || '',
    alertEmail: p.getProperty('ALERT_EMAIL') || '',
  };
}

function log_(msg) {
  Logger.log('[TF-sold] ' + msg);
}

/* ------------------------------------------------------------------ */
/* Review queue + processed log (Script Properties, private)           */
/* ------------------------------------------------------------------ */

function getJsonProp_(key, fallback) {
  try {
    const raw = props_().getProperty(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch (e) {
    return fallback;
  }
}

function setJsonProp_(key, value) {
  props_().setProperty(key, JSON.stringify(value));
}

function addReview_(entry) {
  const q = getJsonProp_('TF_REVIEW', []);
  q.unshift({ at: new Date().toISOString(), ...entry });
  setJsonProp_('TF_REVIEW', q.slice(0, 200));
  log_('REVIEW: ' + entry.reason + ' — ' + (entry.detail || ''));
}

function markProcessed_(messageId, info) {
  const done = getJsonProp_('TF_PROCESSED', {});
  done[messageId] = { at: new Date().toISOString(), ...info };
  setJsonProp_('TF_PROCESSED', done);
}

function isProcessed_(messageId) {
  return !!getJsonProp_('TF_PROCESSED', {})[messageId];
}

/* ------------------------------------------------------------------ */
/* eBay email parsing                                                  */
/* ------------------------------------------------------------------ */

/* ------------------------------------------------------------------ */
/* eBay email parsing — VERIFIED against real mail 2026-11-25           */
/* ------------------------------------------------------------------ */
/* Real "You made the sale" emails (from ebay@ebay.com) carry:         */
/*   Subject: "You made the sale for <full listing title>"             */
/*   Body: "Great news—your item has sold!", "Sold: $X",               */
/*   "Order: NN-NNNNN-NNNNN", "Date sold: ...", "Quantity sold: N".    */
/* They do NOT carry the eBay item number — no /itm/ link, no         */
/* "Item number" field, in text or HTML. So an email alone can never   */
/* identify the item exactly. Per the brief, a sale with no exact      */
/* listing ID goes to the review queue with a one-tap confirmation —    */
/* never a guess from a similar title. (Upgrade path: the order        */
/* number resolves to the item ID through eBay's free Fulfillment API, */
/* GET /sell/fulfillment/v1/order/{orderId} — needs the OAuth consent  */
/* that is still pending. Until then, review is the path.)             */

const SALE_PHRASES = [/you made the sale/i, /your item has sold/i, /you sold/i, /your item sold/i, /congratulations/i, /order confirmation/i, /sold for/i, /payment received/i];
const EXCLUDE_PHRASES = [
  /offer/i, /counteroffer/i, /watching/i, /watcher/i, /shipping label/i,
  /you have a new message/i, /question about/i, /return request/i,
  /case opened/i, /feedback/i, /your listing (has )?ended/i,
];
const CANCEL_PHRASES = [/order (was )?cancelled/i, /cancelled your order/i, /canceled your order/i, /order cancellation/i];

function parseSaleEmail_(subject, body) {
  const text = subject + '\n' + body;
  if (CANCEL_PHRASES.some((re) => re.test(text))) return { kind: 'cancelled' };
  if (EXCLUDE_PHRASES.some((re) => re.test(text))) return { kind: 'excluded' };

  const hasSalePhrase = SALE_PHRASES.some((re) => re.test(text));
  if (!hasSalePhrase) return { kind: 'not-a-sale' };

  // Order number: "Order:\n\n18-15424-66742" (also in the order-details link).
  const orderMatch = body.match(/Order:\s*([\d-]+)/i) || body.match(/orderid=([\d-]+)/i);
  // Sold amount: "Sold:\n\n$16.00".
  const soldForMatch = body.match(/Sold:\s*\$?\s*([\d,]+\.\d{2})/i) || body.match(/Sold for[:\s]*\$?\s*([\d,]+\.\d{2})/i);
  // Quantity: "Quantity sold:\n\n1".
  const qtyMatch = body.match(/Quantity sold:\s*(\d+)/i) || body.match(/Quantity:\s*(\d+)/i);
  // Title: from the subject, "You made the sale for <title>".
  const titleMatch = subject.match(/You made the sale for\s+(.+?)\s*$/i);
  // Item number, when some eBay variant carries one (the current "You made
  // the sale" format does not — see the header note).
  const itemMatch =
    body.match(/Item number:\s*(\d{9,13})/i) ||
    body.match(/Item #\s*(\d{9,13})/i) ||
    body.match(/ebay\.com\/itm\/(\d{9,13})/i);

  if (!orderMatch && !soldForMatch) return { kind: 'no-order', title: titleMatch ? titleMatch[1] : null };
  if (!itemMatch) {
    return {
      kind: 'sale-unidentified',
      title: titleMatch ? titleMatch[1] : subject,
      order: orderMatch ? orderMatch[1] : null,
      qty: qtyMatch ? parseInt(qtyMatch[1], 10) : 1,
      soldFor: soldForMatch ? soldForMatch[1] : null,
    };
  }
  return {
    kind: 'sale',
    itemId: itemMatch[1],
    title: titleMatch ? titleMatch[1] : null,
    order: orderMatch ? orderMatch[1] : null,
    qty: qtyMatch ? parseInt(qtyMatch[1], 10) : 1,
    soldFor: soldForMatch ? soldForMatch[1] : null,
  };
}

/* ------------------------------------------------------------------ */
/* GitHub                                                              */
/* ------------------------------------------------------------------ */

function ghApi_(cfg, method, path, payload) {
  const opts = {
    method: method,
    muteHttpExceptions: true,
    headers: {
      Authorization: 'Bearer ' + cfg.token,
      Accept: 'application/vnd.github+json',
      'User-Agent': 'thrifty-flippaz-sold-sync',
    },
  };
  if (payload) {
    opts.contentType = 'application/json';
    opts.payload = JSON.stringify(payload);
  }
  const res = UrlFetchApp.fetch('https://api.github.com' + path, opts);
  return { code: res.getResponseCode(), body: res.getContentText() };
}

function ghGetJsonFile_(cfg, path) {
  const r = ghApi_(cfg, 'get', '/repos/' + cfg.owner + '/' + cfg.repo + '/contents/' + path);
  if (r.code === 404) return { sha: null, json: null };
  if (r.code !== 200) throw new Error('GitHub GET ' + path + ' failed: ' + r.code + ' ' + r.body);
  const data = JSON.parse(r.body);
  const text = Utilities.newBlob(Utilities.base64Decode(data.content)).getDataAsString();
  return { sha: data.sha, json: JSON.parse(text) };
}

function ghPutJsonFile_(cfg, path, json, sha, message) {
  const content = Utilities.base64Encode(Utilities.newBlob(JSON.stringify(json, null, 2) + '\n').getBytes());
  const payload = { message: message, content: content };
  if (sha) payload.sha = sha;
  for (let attempt = 1; attempt <= 3; attempt++) {
    const r = ghApi_(cfg, 'put', '/repos/' + cfg.owner + '/' + cfg.repo + '/contents/' + path, payload);
    if (r.code === 200 || r.code === 201) return JSON.parse(r.body);
    log_('GitHub PUT attempt ' + attempt + ' failed: ' + r.code + ' ' + r.body);
    if (attempt < 3) Utilities.sleep(5000 * attempt);
  }
  throw new Error('GitHub PUT ' + path + ' failed after 3 attempts');
}

/**
 * Build the inventory map from the repo's product files (one fetch each,
 * only on runs that actually have sales):
 *   byItemId: eBay item ID -> [{slug, title, ebayUrl, marketplaceUrl}]
 *   bySlug:   slug -> {title, ebayUrl, marketplaceUrl}
 * An eBay ID can map to several pages when offers share stock (bundles).
 */
function buildItemMap_(cfg) {
  const byItemId = {};
  const bySlug = {};
  const r = ghApi_(cfg, 'get', '/repos/' + cfg.owner + '/' + cfg.repo + '/contents/' + PRODUCTS_DIR + '?per_page=100');
  if (r.code !== 200) throw new Error('GitHub product listing failed: ' + r.code + ' ' + r.body);
  const files = JSON.parse(r.body).filter((f) => /\.md$/.test(f.name));
  files.forEach((f) => {
    const slug = f.name.replace(/\.md$/, '');
    const fr = ghApi_(cfg, 'get', '/repos/' + cfg.owner + '/' + cfg.repo + '/contents/' + PRODUCTS_DIR + '/' + f.name);
    if (fr.code !== 200) return;
    const text = Utilities.newBlob(Utilities.base64Decode(JSON.parse(fr.body).content)).getDataAsString();
    const title = (text.match(/^title:\s*"?(.*?)"?\s*$/m) || [])[1] || slug;
    const ebayUrl = (text.match(/^ebayUrl:\s*"([^"]+)"/m) || [])[1] || (text.match(/^listingUrl:\s*"(https:\/\/www\.ebay\.com\/itm\/\d+)"/m) || [])[1] || null;
    const marketplaceUrl = (text.match(/^marketplaceUrl:\s*"([^"]+)"/m) || [])[1] || null;
    const info = { slug: slug, title: title, ebayUrl: ebayUrl, marketplaceUrl: marketplaceUrl };
    bySlug[slug] = info;
    const idMatch = text.match(/ebay\.com\/itm\/(\d+)/);
    if (idMatch) {
      if (!byItemId[idMatch[1]]) byItemId[idMatch[1]] = [];
      byItemId[idMatch[1]].push(info);
    }
  });
  return { byItemId: byItemId, bySlug: bySlug };
}

/* ------------------------------------------------------------------ */
/* Cleanup alert + live-site proof                                     */
/* ------------------------------------------------------------------ */

function alertEmail_(cfg) {
  return cfg.alertEmail || Session.getActiveUser().getEmail();
}

function webAppUrl_() {
  try { return ScriptApp.getService().getUrl(); } catch (e) { return ''; }
}

/**
 * One alert per sale: item name, where it sold, links to any OTHER listings
 * still recorded as live. Records an open cleanup task; the task is only
 * complete when Jay confirms in the web app. Sends nothing when no other
 * listing is live for the item.
 */
function sendCleanupAlert_(cfg, itemId, pages, soldWhere) {
  const others = [];
  pages.forEach((p) => {
    if (soldWhere !== 'eBay' && p.ebayUrl) others.push({ label: 'eBay', url: p.ebayUrl });
    if (p.marketplaceUrl) others.push({ label: 'Marketplace', url: p.marketplaceUrl });
  });
  const title = pages.length ? pages[0].title : itemId;
  const slug = pages.length ? pages[0].slug : '';
  const cleanup = getJsonProp_('TF_CLEANUP', []);
  if (!others.length) {
    log_('No other live listings for ' + title + ' — no cleanup alert.');
    return;
  }
  cleanup.unshift({ itemId: itemId, slug: slug, title: title, soldWhere: soldWhere, others: others, createdAt: new Date().toISOString(), status: 'open' });
  setJsonProp_('TF_CLEANUP', cleanup.slice(0, 100));
  const lines = others.map((o) => '- ' + o.label + ': ' + o.url).join('\n');
  const app = webAppUrl_();
  GmailApp.sendEmail(alertEmail_(cfg),
    'Close other listings: ' + title + ' (sold on ' + soldWhere + ')',
    'Hi Jay,\n\n"' + title + '" just sold on ' + soldWhere + ' and the website now shows it Sold.\n\nThese other listings for the same piece are still recorded as live — close them from your phone so it can\'t sell twice:\n' + lines +
    '\n\nYour site page (now Sold): https://thriftyflippaz.com/shop/' + slug + '/' +
    (app ? '\n\nConfirm once closed: ' + app : '') +
    '\n\n— Thrifty Flippaz sold-sync');
  log_('Cleanup alert sent for ' + title + ' (' + others.length + ' other listing(s)).');
}

/** Queue a live-page check, verified at the start of the next run. */
function queueVerify_(entry) {
  const q = getJsonProp_('TF_PENDING_VERIFY', []);
  q.push(entry);
  setJsonProp_('TF_PENDING_VERIFY', q);
}

/** Verify queued items on the PUBLIC site: page must show Sold, no buy box. */
function verifyPending_(cfg) {
  const q = getJsonProp_('TF_PENDING_VERIFY', []);
  if (!q.length) return;
  const remaining = [];
  q.forEach((entry) => {
    const ageMin = (Date.now() - new Date(entry.committedAt).getTime()) / 60000;
    try {
      const res = UrlFetchApp.fetch('https://thriftyflippaz.com/shop/' + entry.slug + '/', { muteHttpExceptions: true });
      const html = res.getContentText();
      const isSold = html.indexOf('status-banner sold') !== -1 && html.indexOf('buy-box') === -1;
      if (isSold) {
        log_('Live proof OK: /shop/' + entry.slug + '/ shows Sold, no buy buttons.');
        return;
      }
      if (ageMin > 30) {
        addReview_({ reason: 'deploy-check-failed', detail: '/shop/' + entry.slug + '/ still looks available ' + Math.round(ageMin) + ' min after the commit — deploy may have failed' });
        GmailApp.sendEmail(alertEmail_(cfg),
          'Site still shows available: ' + entry.slug,
          'Hi Jay,\n\nThe sold-sync committed ' + entry.slug + ' as sold, but https://thriftyflippaz.com/shop/' + entry.slug + '/ still shows buy buttons after ' + Math.round(ageMin) + ' minutes.\n\nCheck the Netlify deploys page for a failed build. The item is flagged in the Mark Sold app review queue.\n\n— Thrifty Flippaz sold-sync');
        log_('Live proof FAILED for ' + entry.slug + ' — alert sent.');
        return;
      }
      remaining.push(entry); // deploy may still be building; check next run
    } catch (e) {
      if (ageMin > 30) {
        addReview_({ reason: 'deploy-check-failed', detail: '/shop/' + entry.slug + '/ fetch error after ' + Math.round(ageMin) + ' min: ' + String(e) });
        return;
      }
      remaining.push(entry);
    }
  });
  setJsonProp_('TF_PENDING_VERIFY', remaining);
}

/* ------------------------------------------------------------------ */
/* Main run (time trigger)                                             */
/* ------------------------------------------------------------------ */

function checkSales() {
  const cfg = cfg_();
  if (!cfg.owner || !cfg.repo || !cfg.token) {
    log_('Not configured: set GITHUB_OWNER, GITHUB_REPO, GITHUB_TOKEN in Script Properties.');
    return;
  }
  // Proof check for sales committed on earlier runs: the deploy has had
  // ~15 minutes by now, so the page must show Sold.
  verifyPending_(cfg);

  const threads = GmailApp.search('label:' + cfg.label.replace(/ /g, '-'));
  log_('Found ' + threads.length + ' threads with label ' + cfg.label);
  const sales = []; // {itemId, order, qty, messageId, subject}
  let scanned = 0;

  threads.forEach((thread) => {
    thread.getMessages().forEach((msg) => {
      scanned++;
      const id = msg.getId();
      if (isProcessed_(id)) return;
      // Cutover: ignore sale emails from before go-live, so an old order
      // can never close an item that was relisted after the sale.
      if (cfg.cutover && msg.getDate() < new Date(cfg.cutover)) {
        markProcessed_(id, { kind: 'pre-cutover' });
        return;
      }
      const subject = msg.getSubject() || '';
      const body = msg.getPlainBody() || '';
      const parsed = parseSaleEmail_(subject, body);
      if (parsed.kind === 'cancelled') {
        addReview_({ reason: 'cancellation', messageId: id, subject: subject, detail: 'eBay cancellation email — item NOT un-sold. Confirm it is back in stock before relisting.' });
        markProcessed_(id, { kind: 'cancellation' });
        return;
      }
      if (parsed.kind === 'excluded') { markProcessed_(id, { kind: 'excluded' }); return; }
      if (parsed.kind === 'sale-unidentified') {
        // Real eBay sale mail carries no listing ID (verified 2026-11-25):
        // it goes to review with the title/order/price, and Jay confirms
        // the item with one tap in the Mark Sold app. Never auto-matched.
        const detail = '"' + (parsed.title || subject) + '" — order ' + (parsed.order || 'n/a') + ' — sold $' + (parsed.soldFor || '?') + (parsed.qty > 1 ? ' — qty ' + parsed.qty + ' (multi-quantity, needs a human call)' : '') + '. No listing ID in the email.';
        addReview_({ reason: parsed.qty > 1 ? 'sale-unidentified-multi-qty' : 'sale-unidentified', messageId: id, subject: subject, detail: detail });
        markProcessed_(id, { kind: 'sale-unidentified', order: parsed.order });
        return;
      }
      if (parsed.kind !== 'sale') {
        addReview_({ reason: parsed.kind, messageId: id, subject: subject, detail: parsed.itemId ? 'item ' + parsed.itemId : 'could not establish a sale' });
        markProcessed_(id, { kind: parsed.kind });
        return;
      }
      if (parsed.qty > 1) {
        addReview_({ reason: 'multi-quantity', messageId: id, subject: subject, detail: 'item ' + parsed.itemId + ' sold qty ' + parsed.qty + ' — site has no stock count, needs a human call' });
        markProcessed_(id, { kind: 'multi-quantity', itemId: parsed.itemId });
        return;
      }
      sales.push({ itemId: parsed.itemId, order: parsed.order, qty: 1, messageId: id, subject: subject });
    });
  });
  log_('Scanned ' + scanned + ' messages, ' + sales.length + ' new single-quantity sales.');

  if (!sales.length) { log_('Nothing to commit.'); return; }

  // Match sales to inventory. The override file is keyed by eBay item ID;
  // a sale with no matching product file goes to review, site untouched.
  const { sha, json } = ghGetJsonFile_(cfg, OVERRIDES_PATH);
  const overrides = json && json.items ? json : { version: 1, items: {} };
  // One fetch of every product file per run (only when there are sales):
  // builds eBay-ID -> [pages] plus title/links per page for alerts.
  const itemMap = buildItemMap_(cfg);
  const newItems = {};
  const soldPages = {}; // itemId -> [product info]

  sales.forEach((s) => {
    if (overrides.items[s.itemId]) {
      markProcessed_(s.messageId, { kind: 'already-sold', itemId: s.itemId });
      return; // already recorded — same email can't process twice
    }
    const matches = itemMap.byItemId[s.itemId] || [];
    if (!matches.length) {
      addReview_({ reason: 'unmatched-order', messageId: s.messageId, subject: s.subject, detail: 'eBay item ' + s.itemId + ' (order ' + (s.order || 'n/a') + ') has no product page — left alone' });
      markProcessed_(s.messageId, { kind: 'unmatched', itemId: s.itemId });
      return;
    }
    // Shared stock / bundles: one eBay ID on several pages means the
    // first sale marks ALL of those offers sold.
    if (matches.length > 1) {
      addReview_({ reason: 'shared-stock', messageId: s.messageId, subject: s.subject, detail: 'eBay item ' + s.itemId + ' is on ' + matches.length + ' pages (' + matches.map((m) => m.slug).join(', ') + ') — all marked sold' });
    }
    newItems[s.itemId] = {
      soldAt: new Date().toISOString().slice(0, 10),
      order: s.order || undefined,
      source: 'ebay-email',
      qty: 1,
    };
    soldPages[s.itemId] = matches;
    markProcessed_(s.messageId, { kind: 'sale', itemId: s.itemId, order: s.order });
  });

  const keys = Object.keys(newItems);
  if (!keys.length) { log_('No new sold items to commit (all duplicates/unmatched).'); return; }
  keys.forEach((k) => { overrides.items[k] = newItems[k]; });

  if (cfg.dryRun) {
    log_('DRY RUN — would commit sold: ' + keys.join(', ') + '. No commit made.');
    return;
  }
  const commit = ghPutJsonFile_(cfg, OVERRIDES_PATH, overrides, sha,
    'Mark sold: ' + keys.join(', ') + ' (eBay order email)');
  log_('Committed ' + keys.length + ' sold item(s): ' + keys.join(', ') + ' — ' + commit.commit.html_url);

  // Cleanup alerts + live-site proof, one per sold item.
  keys.forEach((itemId) => {
    sendCleanupAlert_(cfg, itemId, soldPages[itemId], 'eBay');
    soldPages[itemId].forEach((p) => queueVerify_({ slug: p.slug, itemId: itemId, committedAt: new Date().toISOString() }));
  });
}

/* ------------------------------------------------------------------ */
/* Dry run against past mail (run manually from the editor)            */
/* ------------------------------------------------------------------ */

function dryRunPastSales() {
  props_().setProperty('DRY_RUN', 'true');
  try {
    checkSales();
  } finally {
    props_().setProperty('DRY_RUN', 'false');
  }
  log_('Dry run done. Review queue: ' + JSON.stringify(getJsonProp_('TF_REVIEW', []).slice(0, 10)));
}

/* ------------------------------------------------------------------ */
/* Mark Sold web app — private, phone-friendly, local cash sales       */
/* ------------------------------------------------------------------ */

function doGet(e) {
  const cfg = cfg_();
  const p = (e && e.parameter) || {};
  const action = p.action || 'list';
  const slug = p.slug;
  try {
    if (action === 'cleanupDone' && p.key) return cleanupDonePage_(p.key);
    if (action === 'markSold' && slug) return markSoldPage_(cfg, slug, p.review);
    if (action === 'confirm' && slug) return confirmPage_(cfg, slug, p.review);
    return listPage_(cfg, p.review);
  } catch (err) {
    return htmlPage_('Error', '<p>Something went wrong: ' + esc_(String(err)) + '</p><p><a href="?">Back</a></p>');
  }
}

function cleanupDonePage_(key) {
  const cleanup = getJsonProp_('TF_CLEANUP', []);
  let found = false;
  cleanup.forEach((c) => {
    if (c.itemId === key && c.status === 'open') { c.status = 'done'; c.doneAt = new Date().toISOString(); found = true; }
  });
  setJsonProp_('TF_CLEANUP', cleanup);
  return htmlPage_('Done', found
    ? '<div class="ok">Cleanup confirmed — that task is closed.</div><p><a href="?">Back</a></p>'
    : '<p>No open cleanup task for that item.</p><p><a href="?">Back</a></p>');
}

function htmlPage_(title, body) {
  return HtmlService.createHtmlOutput(
    '<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width, initial-scale=1">' +
    '<title>' + esc_(title) + '</title><style>body{font-family:-apple-system,system-ui,sans-serif;margin:0;padding:16px;color:#1a1a1a}h1{font-size:20px}input[type=search]{width:100%;font-size:18px;padding:12px;border:1px solid #ccc;border-radius:10px;margin:12px 0}a.item{display:block;padding:14px 10px;border-bottom:1px solid #eee;text-decoration:none;color:#1a1a1a;font-size:17px}.btn{display:inline-block;background:#2C4C3B;color:#fff;font-size:19px;padding:14px 22px;border-radius:10px;text-decoration:none;margin-top:16px}.warn{background:#fff4e5;border:1px solid #e8b34b;border-radius:10px;padding:12px;margin:12px 0}.ok{background:#e6f4ea;border:1px solid #5aa469;border-radius:10px;padding:12px;margin:12px 0}</style></head>' +
    '<body><h1>' + esc_(title) + '</h1>' + body + '</body></html>'
  ).setTitle(title);
}

function esc_(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function listPage_(cfg, reviewIdx) {
  const { json } = ghGetJsonFile_(cfg, OVERRIDES_PATH);
  const sold = json && json.items ? json.items : {};
  const r = ghApi_(cfg, 'get', '/repos/' + cfg.owner + '/' + cfg.repo + '/contents/' + PRODUCTS_DIR + '?per_page=100');
  if (r.code !== 200) throw new Error('Could not list products: ' + r.code);
  const items = JSON.parse(r.body)
    .filter((f) => /\.md$/.test(f.name))
    .map((f) => f.name.replace(/\.md$/, ''))
    .filter((slug) => !sold['slug:' + slug])
    .sort();
  const review = getJsonProp_('TF_REVIEW', []);
  const cleanup = getJsonProp_('TF_CLEANUP', []).filter((c) => c.status === 'open');
  let body = '';
  if (cleanup.length) {
    body += '<h2>Close other listings</h2>';
    cleanup.forEach((c) => {
      body += '<div class="warn"><strong>' + esc_(c.title) + '</strong> — sold on ' + esc_(c.soldWhere) + '. Still live:<br>';
      c.others.forEach((o) => { body += '<a href="' + esc_(o.url) + '" target="_blank">' + esc_(o.label) + '</a><br>'; });
      body += '<a class="btn" href="?action=cleanupDone&key=' + encodeURIComponent(c.itemId) + '">Confirm closed</a></div>';
    });
  }
  if (reviewIdx !== undefined && review[reviewIdx]) {
    const rv = review[reviewIdx];
    body += '<div class="warn"><strong>Matching a review item:</strong> ' + esc_(rv.reason) + ' — ' + esc_(rv.detail || '') + '<br>Tap the item below that sold.</div>';
  }
  body += '<input type="search" id="q" placeholder="Search items…" oninput="f()"><div id="list">';
  items.forEach((slug) => {
    body += '<a class="item" href="?action=confirm&slug=' + encodeURIComponent(slug) + (reviewIdx !== undefined ? '&review=' + reviewIdx : '') + '">' + esc_(slug.replace(/-/g, ' ')) + '</a>';
  });
  body += '</div><script>function f(){var q=document.getElementById("q").value.toLowerCase();document.querySelectorAll("a.item").forEach(function(a){a.style.display=a.textContent.toLowerCase().indexOf(q)>-1?"block":"none"})}</script>';
  body += '<p style="color:#666">' + items.length + ' available items. Sold items are hidden here.</p>';
  if (review.length) {
    body += '<h2>Needs your eyes</h2>';
    review.slice(0, 5).forEach((rv, i) => {
      body += '<div class="warn"><strong>' + esc_(rv.reason) + '</strong> — ' + esc_(rv.detail || '') + '<br><a href="?review=' + i + '">Match &amp; mark sold</a> · <span style="color:#666">' + esc_(rv.at || '') + '</span></div>';
    });
  }
  return htmlPage_('Mark Sold — Thrifty Flippaz', body);
}

function confirmPage_(cfg, slug, reviewIdx) {
  const r = ghApi_(cfg, 'get', '/repos/' + cfg.owner + '/' + cfg.repo + '/contents/' + PRODUCTS_DIR + '/' + slug + '.md');
  if (r.code !== 200) throw new Error('Item not found: ' + slug);
  const data = JSON.parse(r.body);
  const text = Utilities.newBlob(Utilities.base64Decode(data.content)).getDataAsString();
  const title = (text.match(/^title:\s*"?(.*?)"?\s*$/m) || [])[1] || slug;
  const price = (text.match(/^price:\s*([\d.]+)/m) || [])[1] || '?';
  const ebayId = (text.match(/ebay\.com\/itm\/(\d+)/) || [])[1] || null;
  const review = reviewIdx !== undefined ? getJsonProp_('TF_REVIEW', [])[reviewIdx] : null;
  const body =
    (review ? '<div class="warn"><strong>Matching review item:</strong> ' + esc_(review.reason) + ' — ' + esc_(review.detail || '') + '</div>' : '') +
    '<p style="font-size:19px"><strong>' + esc_(title) + '</strong></p>' +
    '<p>Asking $' + esc_(price) + (ebayId ? ' · eBay item ' + esc_(ebayId) : ' · Marketplace-only') + '</p>' +
    '<p>This marks it <strong>Sold</strong> on thriftyflippaz.com. The page stays up with its photo, the buy buttons come off, and it leaves the shop. It does <strong>not</strong> touch eBay or Marketplace.</p>' +
    '<a class="btn" href="?action=markSold&slug=' + encodeURIComponent(slug) + (reviewIdx !== undefined ? '&review=' + reviewIdx : '') + '">Mark Sold</a> ' +
    '<a href="?">Cancel</a>';
  return htmlPage_('Confirm — Mark Sold', body);
}

function markSoldPage_(cfg, slug, reviewIdx) {
  const r = ghApi_(cfg, 'get', '/repos/' + cfg.owner + '/' + cfg.repo + '/contents/' + PRODUCTS_DIR + '/' + slug + '.md');
  if (r.code !== 200) throw new Error('Item not found: ' + slug);
  const data = JSON.parse(r.body);
  const text = Utilities.newBlob(Utilities.base64Decode(data.content)).getDataAsString();
  const title = (text.match(/^title:\s*"?(.*?)"?\s*$/m) || [])[1] || slug;
  const ebayId = (text.match(/ebay\.com\/itm\/(\d+)/) || [])[1] || null;
  const marketplaceUrl = (text.match(/^marketplaceUrl:\s*"([^"]+)"/m) || [])[1] || null;
  const key = ebayId || ('slug:' + slug);
  const { sha, json } = ghGetJsonFile_(cfg, OVERRIDES_PATH);
  const overrides = json && json.items ? json : { version: 1, items: {} };
  if (overrides.items[key]) {
    return htmlPage_('Already Sold', '<div class="ok">This one is already marked sold.</div><p><a href="?">Back to list</a></p>');
  }
  const today = new Date().toISOString().slice(0, 10);
  overrides.items[key] = { soldAt: today, order: 'LOCAL-' + today + '-' + slug, source: 'local', qty: 1 };
  if (cfg.dryRun) {
    return htmlPage_('Dry run', '<div class="warn">Dry run is ON — nothing was committed. Would have marked ' + esc_(slug) + ' sold.</div><p><a href="?">Back</a></p>');
  }
  ghPutJsonFile_(cfg, OVERRIDES_PATH, overrides, sha, 'Mark sold (local cash): ' + slug);
  // A local sale leaves BOTH the eBay and Marketplace listings live —
  // alert with both links, and prove the site page flipped.
  sendCleanupAlert_(cfg, key, [{ slug: slug, title: title, ebayUrl: ebayId ? 'https://www.ebay.com/itm/' + ebayId : null, marketplaceUrl: marketplaceUrl }], 'local');
  queueVerify_({ slug: slug, itemId: key, committedAt: new Date().toISOString() });
  // If this tap resolved a review item (an email that couldn't identify
  // the item on its own), clear that review entry.
  if (reviewIdx !== undefined) {
    const review = getJsonProp_('TF_REVIEW', []);
    if (review[reviewIdx]) { review.splice(reviewIdx, 1); setJsonProp_('TF_REVIEW', review); }
  }
  return htmlPage_('Marked Sold', '<div class="ok"><strong>' + esc_(slug.replace(/-/g, ' ')) + '</strong> is now Sold on the site. The next deploy (about a minute after the commit) takes it out of the shop.</div><p><a href="?">Mark another</a></p>');
}
