import test from "node:test";
import assert from "node:assert/strict";
import { inspectInputs } from "./guide_readiness.mjs";

const record = { guideSlug: "denim", productionUrl: "https://example.org/denim/",
  exactQuery: "date denim", searchConsoleBaseline: { startDate: "2026-11-01", endDate: "2026-11-28" } };
const env = { GSC_CLIENT_ID: "local", GSC_CLIENT_SECRET: "fixture_secret", GSC_REFRESH_TOKEN: "local", HAS_CSE: "true" };

test("missing setup and empty queue issue zero requests", async () => {
  const never = () => assert.fail("unexpected request");
  assert.equal((await inspectInputs(null, {}, never)).slug, null);
  const result = await inspectInputs(record, { HAS_SERPER: "true" }, never);
  assert.equal(result.missingGscSecrets.length, 3);
  assert.equal(result.configuredSearchProvider, "Serper");
  assert.equal(result.baseline, null);
});

test("a later configured run reads the exact Google row without a paid request", async () => {
  const hosts = [];
  const response = await inspectInputs(record, env, async (url, opts) => {
    hosts.push(new URL(url).hostname);
    if (hosts.length === 1) return Response.json({access_token:"fixture_token"});
    const body = JSON.parse(opts.body);
    assert.deepEqual(body.dimensionFilterGroups[0].filters.map(f => f.expression), [record.exactQuery, record.productionUrl]);
    return Response.json({rows:[{ keys:[record.exactQuery,record.productionUrl], clicks:1, impressions:4, ctr:0.25, position:22 }]});
  });
  assert.deepEqual(hosts, ["oauth2.googleapis.com","searchconsole.googleapis.com"]);
  assert.equal(response.baseline.averagePosition, 22);
  assert.equal(response.configuredSearchProvider, "Google CSE");
  assert.doesNotMatch(JSON.stringify(response), /fixture_|local/);
});

test("provider rejection and network failure expose no secret", async () => {
  const rejected = await inspectInputs(record, env, async () => new Response(null, {status:403}));
  assert.equal(rejected.gscStatus, "provider HTTP 403");
  const broken = await inspectInputs(record, env, async () => { throw new Error(env.GSC_CLIENT_SECRET); });
  assert.equal(broken.gscStatus, "request failed");
  assert.doesNotMatch(JSON.stringify(broken), /fixture_secret/);
});
