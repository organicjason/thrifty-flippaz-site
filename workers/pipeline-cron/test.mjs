// node workers/pipeline-cron/test.mjs — offline: a busy pipeline is skipped, idle jobs are started.
import assert from "node:assert";
import clock, { tick, intakeTick, INTAKE_CRON } from "./index.js";
const calls = [];
globalThis.fetch = async (url, init = {}) => {
  calls.push([init.method || "GET", url]);
  if (url.includes("video-pipeline.yml/runs?status=in_progress")) return new Response(JSON.stringify({ total_count: 1 }));
  if (url.includes("/runs?")) return new Response(JSON.stringify({ total_count: 0 }));
  return new Response(null, { status: 204 });
};
const kv = {}; const env = { DISPATCH_TOKEN: "x", STATE: { get: async k => kv[k] || null, put: async (k, v) => { kv[k] = v; } } };
const log = await tick(env);
assert.deepEqual(log, ["video-pipeline.yml: already running", "joint-automerge.yml: started"]);
assert.ok(!calls.some(([m, u]) => m === "POST" && u.includes("video-pipeline.yml")));
assert.ok(JSON.parse(kv.last).log.length === 2);
console.log("pipeline-cron ok");

const slots = Date.parse("2026-12-19T18:33:00.000Z");
const event = { cron: INTAKE_CRON, scheduledTime: slots };
const seen = [];
let mode = "ok";
globalThis.fetch = async (url, init = {}) => {
  seen.push({ url, method: init.method || "GET", body: init.body });
  if (!url.includes("/intake.yml/")) throw new Error("unrelated dispatch");
  if (url.includes("/runs?")) {
    if (mode === "rate") return new Response(null, { status: 403 });
    return new Response(JSON.stringify({total_count: mode === "busy" ? 1 : 0}));
  }
  if (mode === "new-api") return new Response(JSON.stringify({workflow_run_id:12345}), {status:200});
  if (mode === "invalid-receipt") return new Response(JSON.stringify({}), {status:200});
  return new Response(null, {status: mode === "dispatch-error" ? 503 : 204});
};
const fresh = () => {
  const kv = {};
  return { DISPATCH_TOKEN: "x", STATE: { get: async k => kv[k] || null, put: async (k,v) => {kv[k]=v;} }, kv };
};
const good = fresh();
assert.equal((await intakeTick(event, good, slots + 1000)).state, "COMPLETED");
assert.deepEqual(JSON.parse(seen.find(c => c.method === "POST").body), {ref: "production/cloudflare",inputs: {dry:false,clock_slot:"2026-12-19T18:33:00.000Z"}});
assert.equal(seen.filter(c=>c.method==="POST").length,1);
assert.equal((await intakeTick(event, good, slots + 2000)).error, "SLOT_ALREADY_CONSUMED");
assert.equal(seen.filter(c=>c.method==="POST").length,1);
assert.equal((await intakeTick({...event,cron:"*/20 * * * *"},fresh(),slots)).error,"INVALID_OR_STALE_SLOT");
assert.equal((await intakeTick(event,fresh(),slots+1800000)).error,"INVALID_OR_STALE_SLOT");
for (const [m, expected] of [["busy","INTAKE_ALREADY_RUNNING"],["rate","RUN_CHECK_403"],["dispatch-error","DISPATCH_503"]]) {
  mode=m; const state=fresh(); const start=seen.filter(c=>c.method==="POST").length;
  assert.equal((await intakeTick(event,state,slots)).error,expected);
  assert.equal(JSON.parse(state.kv["intake-last"]).state,"FAILED");
  assert.equal((await intakeTick(event,state,slots)).error,"SLOT_ALREADY_CONSUMED");
  assert.equal(seen.filter(c=>c.method==="POST").length-start,m==="dispatch-error"?1:0);
}
console.log("inventory clock: one dispatch, no unrelated jobs, duplicate/stale/busy/API-error rejection");

mode = "new-api"; assert.deepEqual(await intakeTick(event, fresh(), slots), {slot:"2026-12-19T18:33:00.000Z",state:"COMPLETED",error:"",run_id:12345});
mode = "invalid-receipt"; assert.equal((await intakeTick(event, fresh(), slots)).error,"DISPATCH_RECEIPT_INVALID");
mode = "ok"; const dispatches = seen.length;
const savedNow = Date.now; Date.now = () => slots + 1000;
try {
  await clock.scheduled({cron:"unknown",scheduledTime:slots}, fresh());
  assert.equal(seen.length,dispatches);
  // Actual cron history shows a :03 invocation delivered 23 seconds into its minute.
  Date.now = () => slots + 24_000;
  const live = fresh(); await clock.scheduled({...event,scheduledTime:slots+23_456},live);
  assert.equal(JSON.parse(live.kv["intake-last"]).state,"COMPLETED");
  assert.equal(seen.slice(dispatches).filter(x=>x.method==="POST").length,1);
  assert.equal(JSON.parse(live.kv["intake-last"]).slot, "2026-12-19T18:33:00.000Z");
  assert.equal((await intakeTick({...event,scheduledTime:slots+24_000},live,slots+25_000)).error,"SLOT_ALREADY_CONSUMED");
  assert.equal(seen.slice(dispatches).filter(x=>x.method==="POST").length,1);
  assert.equal((await intakeTick({...event,scheduledTime:slots+60_000},fresh(),slots+60_000)).error,"INVALID_OR_STALE_SLOT");
} finally { Date.now = savedNow; }
console.log("scheduled handler dispatches only the isolated fixed trigger");


// Daily monitor shares the existing minute-33 clock but cannot dispatch other jobs.
const {monitorTick} = await import('./index.js');
const time = Date.parse('2026-12-20T00:33:00Z');
const daily = {cron:INTAKE_CRON, scheduledTime:time+23_000};
let monitorCalls = [];
globalThis.fetch = async (url,init={}) => {
  monitorCalls.push([url,init.method||'GET',init.body]);
  assert.ok(url.includes('/ops-snapshot.yml/'));
  if (url.includes('/runs?')) return new Response(JSON.stringify({total_count:mode==='busy'?1:0}),{status: mode==='rate'?403:200});
  return new Response(JSON.stringify({workflow_run_id:1234}), {status:mode==='dispatch-error'?503:200});
};
mode='ok'; const dailyEnv=fresh();
assert.deepEqual(await monitorTick(daily,dailyEnv,time+25_000),{slot:'2026-12-20T00:33:00.000Z',state:'COMPLETED',error:'',run_id:1234});
assert.deepEqual(JSON.parse(monitorCalls.find(c=>c[1]==='POST')[2]),{ref:'production/cloudflare',inputs:{clock_slot:'2026-12-20T00:33:00.000Z'}});
assert.equal((await monitorTick(daily,dailyEnv,time+26_000)).error,'SLOT_ALREADY_CONSUMED');
assert.equal(monitorCalls.filter(c=>c[1]==='POST').length,1);
assert.equal((await monitorTick({...daily,scheduledTime:time+3600000},fresh(),time+3605000)).error,'INVALID_OR_STALE_MONITOR_SLOT');
for (const [m,error] of [['busy','MONITOR_ALREADY_RUNNING'],['rate','RUN_CHECK_403'],['dispatch-error','DISPATCH_503']]) {
  mode=m; const env=fresh(); const count=monitorCalls.filter(c=>c[1]==='POST').length;
  assert.equal((await monitorTick(daily,env,time+25_000)).error,error);
  assert.equal(JSON.parse(env.kv['monitor-last']).state,'FAILED');
  assert.equal((await monitorTick(daily,env,time+26_000)).error,'SLOT_ALREADY_CONSUMED');
  assert.equal(monitorCalls.filter(c=>c[1]==='POST').length-count,m==='dispatch-error'?1:0);
}
mode='ok'; monitorCalls=[];
globalThis.fetch = async (url,init={}) => {
  monitorCalls.push([url,init.method||'GET',init.body]);
  if (url.includes('/runs?')) return new Response(JSON.stringify({total_count:0}));
  return new Response(null,{status:204});
};
const clockEnv=fresh(); Date.now=()=>time+25_000;
try {await clock.scheduled(daily,clockEnv);} finally {Date.now=savedNow;}
assert.equal(monitorCalls.filter(c=>c[1]==='POST' && c[0].includes('ops-snapshot.yml')).length,1);
assert.equal(monitorCalls.filter(c=>c[1]==='POST' && c[0].includes('intake.yml')).length,1);
assert.equal(JSON.parse(clockEnv.kv['monitor-last']).state,'COMPLETED');
console.log('monitor clock: one isolated daily dispatch, duplicate/busy/stale/API failures terminal, existing intake unaffected');
