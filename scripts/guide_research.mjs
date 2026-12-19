#!/usr/bin/env node

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = process.cwd();
const SITE = "sc-domain:thriftyflippaz.com";

function hasText(value) {
  return typeof value === "string" && value.trim().length > 0;
}

function decodeHtml(value) {
  return value
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/&quot;/gi, '"')
    .replace(/&#39;|&apos;/gi, "'")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/&#(\d+);/g, (_, n) => String.fromCodePoint(Number(n)))
    .replace(/&#x([0-9a-f]+);/gi, (_, n) => String.fromCodePoint(parseInt(n, 16)));
}

export function htmlToText(html, limit = 12000) {
  const withoutNoise = String(html)
    .replace(/<(script|style|svg|noscript|template)\b[^>]*>[\s\S]*?<\/\1>/gi, " ")
    .replace(/<!--[^]*?-->/g, " ")
    .replace(/<(br|\/p|\/li|\/h[1-6]|\/tr|\/section|\/article)>/gi, "\n")
    .replace(/<[^>]+>/g, " ");
  return decodeHtml(withoutNoise)
    .replace(/[\t\r ]+/g, " ")
    .replace(/ *\n */g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
    .slice(0, limit);
}

export function normalizeGsc(data, record) {
  const rows = (Array.isArray(data?.rows) ? data.rows : []).filter(candidate =>
    Array.isArray(candidate?.keys) && candidate.keys.length === 2 &&
    hasText(candidate.keys[0]) && hasText(record.productionUrl) && candidate.keys[1] === record.productionUrl);
  const row = hasText(record.exactQuery)
    ? rows.find((candidate) => candidate.keys?.[0] === record.exactQuery && candidate.keys?.[1] === record.productionUrl)
    : [...rows].sort((a, b) => (b.impressions ?? 0) - (a.impressions ?? 0))[0];
  if (!row) throw new Error("Search Console returned no query for the production page");
  if (!Number.isSafeInteger(row.clicks) || !Number.isSafeInteger(row.impressions) ||
      row.clicks < 0 || row.impressions < row.clicks ||
      !Number.isFinite(row.ctr) || row.ctr < 0 || row.ctr > 1 ||
      !Number.isFinite(row.position) || row.position <= 0)
    throw new Error("Invalid Search Console page/query metrics");
  return {
    startDate: record.searchConsoleBaseline.startDate,
    endDate: record.searchConsoleBaseline.endDate,
    searchType: record.searchConsoleBaseline.searchType || "Web",
    clicks: row.clicks,
    impressions: row.impressions,
    ctr: Number((row.ctr * 100).toFixed(2)),
    averagePosition: Number(row.position.toFixed(2)),
    exactQuery: row.keys?.[0],
    keys: row.keys
  };
}

export function normalizeSerper(data) {
  return (data?.organic ?? []).slice(0, 3).map((item, index) => ({
    rank: item.position ?? index + 1,
    title: item.title,
    url: item.link,
    snippet: item.snippet || "",
    date: item.date || ""
  }));
}

export function normalizeCse(data) {
  return (data?.items ?? []).slice(0, 3).map((item, index) => ({
    rank: index + 1,
    title: item.title,
    url: item.link,
    snippet: item.snippet || "",
    date: ""
  }));
}

async function jsonRequest(url, options, fetchFn) {
  const response = await fetchFn(url, options);
  if (!response.ok) throw new Error(`Research provider returned HTTP ${response.status}`);
  return response.json();
}

async function googleAccessToken(env, fetchFn) {
  if (hasText(env.GSC_ACCESS_TOKEN)) return env.GSC_ACCESS_TOKEN.trim();
  for (const key of ["GSC_CLIENT_ID", "GSC_CLIENT_SECRET", "GSC_REFRESH_TOKEN"]) {
    if (!hasText(env[key])) throw new Error(`missing ${key}; Search Console collection requires one-time OAuth secret setup`);
  }
  const body = new URLSearchParams({
    client_id: env.GSC_CLIENT_ID,
    client_secret: env.GSC_CLIENT_SECRET,
    refresh_token: env.GSC_REFRESH_TOKEN,
    grant_type: "refresh_token"
  });
  const data = await jsonRequest("https://oauth2.googleapis.com/token", {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body
  }, fetchFn);
  if (!hasText(data.access_token)) throw new Error("Google OAuth response did not contain an access token");
  return data.access_token;
}

// Existing Windsor Search Console connection is read-only. Select a single
// configured provider up front, not a retry to another provider on error.
export function configuredGscProvider(env) {
  if (hasText(env.GSC_ACCESS_TOKEN) || ["GSC_CLIENT_ID", "GSC_CLIENT_SECRET", "GSC_REFRESH_TOKEN"].every(k => hasText(env[k]))) return "Google Search Console";
  if (hasText(env.WINDSOR_API_KEY)) return "Windsor Search Console";
  return null;
}

// Windsor selects the Search Console property by its source ID, but reports the
// domain property's site as the bare domain. Keep these identities separate.
function windsorSite(property) {
  return property.startsWith("sc-domain:") ? property.slice("sc-domain:".length) : property;
}

export function normalizeWindsorGsc(data, record, site = SITE) {
  if (!Array.isArray(data?.data)) throw new Error("Invalid Windsor Search Console response");
  const type = String(record.searchConsoleBaseline.searchType || "web").toLowerCase();
  const rows = data.data.filter(row => row.site === windsorSite(site) && row.page === record.productionUrl &&
    row.search_type === type && hasText(row.query) && (!hasText(record.exactQuery) || row.query === record.exactQuery));
  // No averaging duplicate aggregates, mixing properties or guessing CTR units.
  if (new Set(rows.map(row => row.query)).size !== rows.length) throw new Error("Ambiguous Windsor Search Console page/query metrics");
  for (const row of rows) {
    if (!Number.isSafeInteger(row.clicks) || !Number.isSafeInteger(row.impressions) ||
        row.clicks < 0 || row.impressions <= 0 || row.clicks > row.impressions ||
        !Number.isFinite(row.position) || row.position < 1) throw new Error("Invalid Windsor Search Console page/query metrics");
  }
  return normalizeGsc({ rows: rows.map(row => ({ keys: [row.query, row.page], clicks: row.clicks,
    impressions: row.impressions, ctr: row.clicks / row.impressions, position: row.position })) }, record);
}

async function collectWindsorGsc(record, env, fetchFn) {
  const site = env.GSC_SITE_URL || SITE;
  const searchType = String(record.searchConsoleBaseline.searchType || "web").toLowerCase();
  const filters = [["page", "eq", record.productionUrl], "and", ["search_type", "eq", searchType]];
  if (hasText(record.exactQuery)) filters.push("and", ["query", "eq", record.exactQuery]);
  const url = new URL("https://connectors.windsor.ai/searchconsole");
  const params = { api_key: env.WINDSOR_API_KEY.trim(), fields: "site,page,query,search_type,clicks,impressions,position",
    date_from: record.searchConsoleBaseline.startDate, date_to: record.searchConsoleBaseline.endDate,
    select_accounts: site, filter: JSON.stringify(filters), _renderer: "json" };
  for (const [k,v] of Object.entries(params)) url.searchParams.set(k,v);
  let data;
  try {
    // Windsor only accepts keys in the query. Never log this URL; forbid redirects.
    data = await jsonRequest(url, { redirect: "error", signal: AbortSignal.timeout(30000) }, fetchFn);
  } catch (error) {
    if (/^Research provider returned HTTP \d{3}$/.test(error?.message)) throw new Error(error.message);
    throw new Error("Windsor Search Console request failed");
  }
  return normalizeWindsorGsc(data, record, site);
}

export async function collectGsc(record, env, fetchFn) {
  if (configuredGscProvider(env) === "Windsor Search Console") return collectWindsorGsc(record, env, fetchFn);
  const token = await googleAccessToken(env, fetchFn);
  const filters = [{ dimension: "page", operator: "equals", expression: record.productionUrl }];
  if (hasText(record.exactQuery)) filters.unshift({ dimension: "query", operator: "equals", expression: record.exactQuery });
  const body = {
    startDate: record.searchConsoleBaseline.startDate,
    endDate: record.searchConsoleBaseline.endDate,
    type: String(record.searchConsoleBaseline.searchType || "web").toLowerCase(),
    dimensions: ["query", "page"],
    dimensionFilterGroups: [{ filters }],
    rowLimit: hasText(record.exactQuery) ? 10 : 250
  };
  const url = `https://searchconsole.googleapis.com/webmasters/v3/sites/${encodeURIComponent(env.GSC_SITE_URL || SITE)}/searchAnalytics/query`;
  const data = await jsonRequest(url, {
    method: "POST",
    headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
    body: JSON.stringify(body)
  }, fetchFn);
  return normalizeGsc(data, record);
}

async function collectSerp(query, env, fetchFn) {
  if (hasText(env.SERPER_API_KEY)) {
    const data = await jsonRequest("https://google.serper.dev/search", {
      method: "POST",
      headers: { "content-type": "application/json", "X-API-KEY": env.SERPER_API_KEY },
      body: JSON.stringify({ q: query, gl: "us", hl: "en", num: 10 })
    }, fetchFn);
    return { provider: "Serper Google Search", results: normalizeSerper(data) };
  }
  if (hasText(env.GOOGLE_CSE_API_KEY) && hasText(env.GOOGLE_CSE_CX)) {
    const url = new URL("https://www.googleapis.com/customsearch/v1");
    url.searchParams.set("key", env.GOOGLE_CSE_API_KEY);
    url.searchParams.set("cx", env.GOOGLE_CSE_CX);
    url.searchParams.set("q", query);
    url.searchParams.set("num", "3");
    const data = await jsonRequest(url, {}, fetchFn);
    return { provider: "Google Programmable Search", results: normalizeCse(data) };
  }
  throw new Error("missing SERPER_API_KEY or GOOGLE_CSE_API_KEY + GOOGLE_CSE_CX; top-three collection must be automatic");
}

function pageKey(value) {
  if (!hasText(value) || !URL.canParse(value)) return null;
  const url = new URL(value);
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return null;
  url.hash = "";
  return url.href;
}

// Retries apply to individual public pages only, never to the search provider.
async function fetchResult(result, fetchFn, sleep = ms => new Promise(resolve => setTimeout(resolve, ms))) {
  for (let attempt = 0; attempt < 3; attempt++) {
    if (attempt) await sleep(1000 * 2 ** (attempt - 1));
    try {
      const response = await fetchFn(result.url, {
        headers: { "user-agent": "ThriftyFlippazGuideResearch/1.0" }, signal: AbortSignal.timeout(30000)
      });
      const status = response.status;
      if (!response.ok) {
        await response.body?.cancel().catch(() => {});
        if (attempt < 2 && (status === 429 || status >= 500)) continue;
        return { ...result, fetched:false, status, text:"" };
      }
      const text = htmlToText(await response.text());
      const challenge = /^(?:just a moment\b|access denied\b|verify (?:that )?you are (?:a )?human\b|attention required! \| cloudflare)/i.test(text);
      return { ...result, fetched:hasText(text) && !challenge, status, text:challenge ? "" : text,
        openedUrl:response.url || result.url };
    } catch (error) {
      if (attempt < 2 && ["TimeoutError","AbortError","TypeError"].includes(error?.name)) continue;
      return { ...result, fetched:false, status:null, error:"page request failed", text:"" };
    }
  }
}

export async function collectGuideResearch(record, options = {}) {
  const env = options.env ?? process.env;
  const fetchFn = options.fetchFn ?? fetch;
  const gsc = await collectGsc(record, env, fetchFn);
  const exactQuery = gsc.exactQuery;
  if (!hasText(exactQuery)) throw new Error("Search Console did not provide a usable query for this guide");
  const serp = await collectSerp(exactQuery, env, fetchFn);
  if (serp.results.length !== 3) throw new Error(`search provider returned ${serp.results.length} organic results; exactly 3 are required`);
  const pages = serp.results.map(item => pageKey(item.url));
  if (pages.includes(null) || new Set(pages).size !== 3 ||
      serp.results.some((item, i) => item.rank !== i + 1 || !hasText(item.title)))
    throw new Error("Expected distinct organic results at ranks 1–3 with titles and URLs");
  const organicResults = [];
  const opened = new Set();
  for (const result of serp.results) {
    const page = await fetchResult(result, fetchFn, options.sleep);
    const key = pageKey(page.openedUrl);
    delete page.openedUrl; // Do not retain redirect parameters in the research artifact.
    if (!key || opened.has(key)) page.fetched = false;
    if (page.fetched) opened.add(key);
    organicResults.push(page);
  }
  if (options.progress) options.progress({slug:record.guideSlug, query:exactQuery,
    competitors:organicResults.map(r => ({url:r.url,opened:r.fetched && hasText(r.text)}))});
  if (organicResults.some((result) => !result.fetched || !hasText(result.text))) {
    const failed = organicResults.filter(result => !result.fetched).map(result =>
      `rank ${result.rank} (${result.status === 200 ? "empty, blocked or duplicate page" : result.status ?? result.error})`);
    throw new Error(`could not open every organic result: ${failed.join(", ")}`);
  }
  return {
    schemaVersion: 1,
    collectedAt: new Date().toISOString(),
    guideSlug: record.guideSlug,
    exactQuery,
    productionUrl: record.productionUrl,
    searchConsole: gsc,
    searchConsoleProvider: configuredGscProvider(env),
    searchProvider: serp.provider,
    organicResults
  };
}

export function buildResearchAnalysisPrompt(record, research) {
  return [
    `# Complete the guide benchmark: ${record.guideSlug}`,
    "",
    `Edit only \`data/guide-quality/${record.guideSlug}.json\`.`,
    "Use the attached machine-collected research artifact as evidence. Do not edit the raw artifact and do not invent missing facts.",
    "Copy the selected exactQuery and Search Console metrics exactly. For each opened rank 1–3 record: title, URL, observed date, intent match, first-screen answer, required sections, decision method, evidence, visual instruction, failure modes, freshness, usability, commercial pressure, strengths, requirements, and weaknesses.",
    "Translate the useful competitor behavior into measurable competitorRequirements with sourceRanks and acceptance. Keep each status open until the revised guide visibly meets it.",
    "Define sectionRequirements for every existing guide check: requiredPhotos must be 1 or 2, comparisonRequired must be boolean, and acceptance must state what remains readable at 390 px. Add one photoTargets entry per required photo with a concrete search query and visual description; comparison pairs must be tagged Older/Later or Real/Fake.",
    "Preserve the requested reader outcome and correction history. Do not change status, copyReview, screenshots, or live verification.",
    "",
    "## Machine-collected research",
    "",
    "```json",
    JSON.stringify(research, null, 2),
    "```",
    ""
  ].join("\n");
}

function parseArgs(argv) {
  const value = (name) => { const i = argv.indexOf(name); return i >= 0 ? argv[i + 1] : undefined; };
  return { slug: value("--slug"), output: value("--out"), promptOutput: value("--prompt-out") };
}

export async function run(argv = process.argv.slice(2), root = ROOT) {
  const args = parseArgs(argv);
  if (!hasText(args.slug)) throw new Error("Pass --slug <guide-slug>");
  const recordPath = path.join(root, "data", "guide-quality", `${args.slug}.json`);
  if (!fs.existsSync(recordPath)) throw new Error(`Missing benchmark record: ${path.relative(root, recordPath)}`);
  const record = JSON.parse(fs.readFileSync(recordPath, "utf8"));
  const research = await collectGuideResearch(record, { progress: process.env.RUNNER_TEMP ? data => {
    try { fs.writeFileSync(path.join(process.env.RUNNER_TEMP, "guide-fetch-status.json"), JSON.stringify(data)); } catch { /* telemetry is optional */ }
  } : undefined });
  const output = args.output || path.join("data", "guide-quality", `${args.slug}.research.json`);
  fs.writeFileSync(path.resolve(root, output), JSON.stringify(research, null, 2) + "\n");
  if (args.promptOutput) fs.writeFileSync(path.resolve(root, args.promptOutput), buildResearchAnalysisPrompt(record, research));
  return 0;
}

const invokedDirectly = process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1]);
if (invokedDirectly) {
  run().then((code) => { process.exitCode = code; }).catch((error) => {
    console.error(`Guide research error: ${error.message}`);
    process.exitCode = 1;
  });
}
