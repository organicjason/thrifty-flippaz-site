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

const baseline = { keys: [record.exactQuery, record.productionUrl], clicks: 1, impressions: 4, ctr: 0.25, position: 12 };
const organic = [1, 2, 3].map(position => ({ position, title: "Guide " + position, link: "https://result" + position + ".test/" }));
const evidence = () => new Response("<article>Read the maker's mark under the handle.</article>");

function simulate({rows = [baseline], results = organic, open = evidence, guide = record} = {}) {
  const calls = [], delays = [];
  const research = collectGuideResearch(guide, {
    env: {GSC_ACCESS_TOKEN:"fixture", SERPER_API_KEY:"fixture"},
    sleep: async ms => { delays.push(ms); },
    fetchFn: async url => {
      const host = new URL(url).hostname;
      calls.push(host);
      if (host === "searchconsole.googleapis.com") return Response.json({rows});
      if (host === "google.serper.dev") return Response.json({organic:results});
      return open(host);
    }
  });
  return {research, calls, delays};
}

test("automatic selection ranks only queries for this exact URL", () => {
  const wrong = {...baseline, keys:["popular", record.productionUrl + "other"], impressions:500};
  const fresh = {...record, exactQuery:""};
  assert.equal(normalizeGsc({rows:[wrong, baseline]}, fresh).exactQuery, record.exactQuery);
  assert.throws(() => normalizeGsc({rows:[wrong]}, fresh), /no query/);
});

test("invalid Search Console evidence stops before search and preserves valid zeros", async () => {
  for (const change of [{clicks:null}, {impressions:undefined}, {ctr:1.1}, {position:0},
    {clicks:5}, {impressions:-1}, {keys:["", record.productionUrl]}]) {
    const {research,calls} = simulate({rows:[{...baseline,...change}], guide:{...record,exactQuery:""}});
    await assert.rejects(research);
    assert.deepEqual(calls, ["searchconsole.googleapis.com"]);
  }
  assert.equal(normalizeGsc({rows:[{...baseline, clicks:0, ctr:0}]}, record).clicks, 0);
});

test("missing, repeated and displaced ranks never become three opened results", async () => {
  for (const last of [{position:4}, {link:organic[0].link+"#section"}, {link:""}, {title:""}]) {
    const {research,calls} = simulate({results:[organic[0], organic[1], {...organic[2], ...last}]});
    await assert.rejects(research, /organic/);
    assert.equal(calls.length, 2);
  }
});

test("resume only the transient competitor request without repeating search or prior pages", async () => {
  let count = 0;
  const {research,calls,delays} = simulate({open:host => {
    if (host === "result2.test" && ++count <= 2) return new Response(null, {status:count === 1 ? 429 : 503});
    return evidence();
  }});
  assert.deepEqual((await research).organicResults.map(r=>r.rank), [1,2,3]);
  assert.deepEqual(delays, [1000,2000]);
  assert.deepEqual(calls, ["searchconsole.googleapis.com", "google.serper.dev", "result1.test",
    "result2.test", "result2.test", "result2.test", "result3.test"]);
});

test("permanent blocks, challenge pages and exhausted retries keep the packet closed", async () => {
  for (const [fail,tries] of [
    [() => new Response("Denied", {status:403}), 1],
    [() => new Response("<title>Just a moment...</title><p>Verify you are human</p>"), 1],
    [() => new Response("<script>loading()</script>"), 1],
    [() => new Response(null, {status:503}), 3],
    [() => { throw new DOMException("fixture_private", "AbortError"); }, 3]
  ]) {
    const {research,calls} = simulate({open:host => host === "result2.test" ? fail() : evidence()});
    await assert.rejects(research, e => /rank 2/.test(e.message) && !e.message.includes("fixture_private"));
    assert.equal(calls.filter(h=>h==="result2.test").length, tries);
    assert.equal(calls.filter(h=>h==="google.serper.dev").length, 1);
  }
});

test("two ranks redirecting to one page do not pass and redirect metadata is discarded", async () => {
  const redirected = url => Object.defineProperty(evidence(), "url", {value:url});
  await assert.rejects(simulate({open:() => redirected("https://same.test/")}).research, /rank 2/);
  const packet = await simulate({open:host => redirected("https://" + host + "/?private=fixture")}).research;
  assert.doesNotMatch(JSON.stringify(packet), /private=fixture/);
});
