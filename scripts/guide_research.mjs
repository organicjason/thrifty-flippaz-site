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
  const rows = Array.isArray(data?.rows) ? data.rows : [];
  const row = hasText(record.exactQuery)
    ? rows.find((candidate) => candidate.keys?.[0] === record.exactQuery && candidate.keys?.[1] === record.productionUrl)
    : [...rows].sort((a, b) => (b.impressions ?? 0) - (a.impressions ?? 0))[0];
  if (!row) throw new Error("Search Console returned no query for the production page");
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
    rank: index + 1,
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

export async function collectGsc(record, env, fetchFn) {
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

async function fetchResult(result, fetchFn) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 30000);
  try {
    const response = await fetchFn(result.url, { headers: { "user-agent": "ThriftyFlippazGuideResearch/1.0" }, signal: controller.signal });
    const html = await response.text();
    return { ...result, fetched: response.ok, status: response.status, text: htmlToText(html) };
  } catch (error) {
    return { ...result, fetched: false, status: null, error: error.message, text: "" };
  } finally {
    clearTimeout(timer);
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
  const organicResults = [];
  for (const result of serp.results) organicResults.push(await fetchResult(result, fetchFn));
  if (options.progress) options.progress({slug:record.guideSlug, query:exactQuery,
    competitors:organicResults.map(r => ({url:r.url,opened:r.fetched && hasText(r.text)}))});
  if (organicResults.some((result) => !result.fetched || !hasText(result.text))) {
    const failed = organicResults.filter((result) => !result.fetched || !hasText(result.text)).map((result) => `rank ${result.rank} (${result.status ?? result.error ?? "empty"})`);
    throw new Error(`could not open every organic result: ${failed.join(", ")}`);
  }
  return {
    schemaVersion: 1,
    collectedAt: new Date().toISOString(),
    guideSlug: record.guideSlug,
    exactQuery,
    productionUrl: record.productionUrl,
    searchConsole: gsc,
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
