// node workers/pipeline-cron/test.mjs — offline: a busy pipeline is skipped, idle jobs are started.
import assert from "node:assert";
import { tick } from "./index.js";
const calls = [];
globalThis.fetch = async (url, init = {}) => {
  calls.push([init.method || "GET", url]);
  if (url.includes("video-pipeline.yml/runs?status=in_progress")) return new Response(JSON.stringify({ total_count: 1 }));
  if (url.includes("/runs?")) return new Response(JSON.stringify({ total_count: 0 }));
  return new Response(null, { status: 204 });
};
const kv = {}; const env = { DISPATCH_TOKEN: "x", STATE: { put: async (k, v) => { kv[k] = v; } } };
const log = await tick(env);
assert.deepEqual(log, ["video-pipeline.yml: already running", "joint-automerge.yml: started"]);
assert.ok(!calls.some(([m, u]) => m === "POST" && u.includes("video-pipeline.yml")));
assert.ok(JSON.parse(kv.last).log.length === 2);
console.log("pipeline-cron ok");
