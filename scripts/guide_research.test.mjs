import assert from "node:assert/strict";
import test from "node:test";
import { buildResearchAnalysisPrompt, collectGuideResearch, htmlToText, normalizeCse, normalizeGsc, normalizeSerper } from "./guide_research.mjs";

const record = {
  guideSlug: "example-guide",
  exactQuery: "how to identify example",
  productionUrl: "https://thriftyflippaz.com/guides/example-guide/",
  searchConsoleBaseline: { startDate: "2026-12-01", endDate: "2026-12-07", searchType: "Web" }
};

test("normalizes the exact Search Console row", () => {
  const data = { rows: [{ keys: [record.exactQuery, record.productionUrl], clicks: 2, impressions: 8, ctr: 0.25, position: 12.345 }] };
  assert.deepEqual(normalizeGsc(data, record), {
    startDate: "2026-12-01", endDate: "2026-12-07", searchType: "Web",
    clicks: 2, impressions: 8, ctr: 25, averagePosition: 12.35,
    exactQuery: record.exactQuery,
    keys: [record.exactQuery, record.productionUrl]
  });
});

test("discovers the highest-impression query for a fresh guide", () => {
  const fresh = structuredClone(record);
  fresh.exactQuery = "";
  const out = normalizeGsc({ rows: [
    { keys: ["small query", fresh.productionUrl], clicks: 0, impressions: 2, ctr: 0, position: 8 },
    { keys: ["best query", fresh.productionUrl], clicks: 1, impressions: 19, ctr: 1 / 19, position: 11.2 }
  ] }, fresh);
  assert.equal(out.exactQuery, "best query");
  assert.equal(out.impressions, 19);
});

test("normalizes both supported Google result providers", () => {
  assert.equal(normalizeSerper({ organic: [{ title: "A", link: "https://a", snippet: "a" }] })[0].rank, 1);
  assert.equal(normalizeCse({ items: [{ title: "B", link: "https://b", snippet: "b" }] })[0].url, "https://b");
});

test("extracts readable text without scripts", () => {
  const text = htmlToText("<h1>Guide &amp; facts</h1><script>bad()</script><p>Read the label.</p>");
  assert.equal(text, "Guide & facts\nRead the label.");
});

test("collects metrics and opens exactly three organic results", async () => {
  const calls = [];
  const fetchFn = async (url) => {
    calls.push(String(url));
    if (String(url).includes("searchAnalytics")) return new Response(JSON.stringify({ rows: [{ keys: [record.exactQuery, record.productionUrl], clicks: 1, impressions: 4, ctr: 0.25, position: 12.3 }] }), { status: 200 });
    if (String(url).includes("serper.dev")) return new Response(JSON.stringify({ organic: [1, 2, 3].map((n) => ({ title: `R${n}`, link: `https://result${n}.test`, snippet: `S${n}` })) }), { status: 200 });
    return new Response(`<html><h1>${url}</h1><p>Useful opened evidence.</p></html>`, { status: 200 });
  };
  const research = await collectGuideResearch(record, { env: { GSC_ACCESS_TOKEN: "token", SERPER_API_KEY: "key" }, fetchFn });
  assert.equal(research.searchConsole.averagePosition, 12.3);
  assert.equal(research.organicResults.length, 3);
  assert.ok(research.organicResults.every((result) => result.fetched && result.text.includes("Useful opened evidence")));
  assert.equal(calls.length, 5);
});

test("research prompt restricts the analysis worker to the benchmark record", () => {
  const prompt = buildResearchAnalysisPrompt(record, { searchConsole: {}, organicResults: [] });
  assert.match(prompt, /Edit only `data\/guide-quality\/example-guide\.json`/);
  assert.match(prompt, /Do not change status, copyReview, screenshots, or live verification/);
});

test("provider errors never echo query credentials or response bodies", async () => {
  const fetchFn = async url => String(url).includes("searchAnalytics")
    ? Response.json({ rows: [{ keys: [record.exactQuery, record.productionUrl], clicks: 1, impressions: 4, ctr: 0.25, position: 12.3 }] })
    : new Response("sensitive error content", {status:403});
  await assert.rejects(collectGuideResearch(record, {fetchFn, env:{
    GSC_ACCESS_TOKEN:"fixture", GOOGLE_CSE_API_KEY:"fake-example", GOOGLE_CSE_CX:"engine"
  }}), {message:"Research provider returned HTTP 403"});
});
