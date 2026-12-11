import assert from "node:assert/strict";
import test from "node:test";
import { reconcile, recoveryDecision } from "./workbench_recover.mjs";

const now = Date.parse("2026-12-11T15:00:00Z");
const run = {
  id: 71, event: "schedule", status: "completed", conclusion: "failure",
  run_attempt: 1, run_number: 2, updated_at: "2026-12-11T12:00:00Z", created_at: "2026-12-11T11:00:00Z"
};

test("retry survives a restarted controller and dispatches only the failed run", async () => {
  const calls = [];
  const api = async (path, method = "GET") => {
    calls.push([path, method]);
    if (path.includes("/runs?")) return { workflow_runs: [run] };
    if (path.includes("/jobs")) return {jobs:[{name:"build-guide",conclusion:"failure"}]};
    return { state: "active" };
  };
  assert.deepEqual(await reconcile("guide-improve.yml", { api, now, env:{GUIDE_AUTOMATION_ENABLED:"true",GUIDE_PAID_RETRIES_AUTHORIZED:"true"} }), { action: "retry", runId: 71 });
  assert.deepEqual(calls.at(-1), ["/actions/runs/71/rerun-failed-jobs", "POST"]);
});

test("a newer success, active run, recent retry or explicit cancellation suppresses retries", () => {
  for (const newer of [
    { conclusion: "success" }, { status: "in_progress" },
    { run_attempt: 3 }, { conclusion: "cancelled" }
  ]) assert.equal(recoveryDecision([run, { ...run, run_number: 3, ...newer }], now).action, "wait");
  assert.equal(recoveryDecision([{ ...run, event: "workflow_dispatch" }], now).action, "wait");
});

import {resume} from "./workbench_recover.mjs";
test("automatic continuation handles absent, partial, stale and overlapping runs", async ()=>{
 const calls=[];
 let runs=[], artifacts=[];
 const api=async (p,m,b)=>{
   if(m==="POST") return calls.push([p,b]);
   if(p.includes("runs?"))return {workflow_runs:runs};
   if(p.endsWith("artifacts"))return {artifacts};
   if(p.includes("jobs"))return {jobs:[{name:"build-guide",conclusion:"failure",steps:[{name:"collect",conclusion:"failure"}]}]};
   return {state:"active"};
 };
 const env={GUIDE_AUTOMATION_ENABLED:"true"};
 const check=(w="guide-verify-live.yml")=>resume(w,{api,env,now});
 assert.equal((await check()).action,"verify");
 assert.equal(calls[0][1].ref,"production/cloudflare");
 runs=[{...run,event:"workflow_dispatch",status:"queued",created_at:new Date(now).toISOString()}];
 assert.equal((await check()).action,"wait");
 runs=[{...run,event:"workflow_dispatch",conclusion:"success"}];
 assert.equal((await check()).action,"repair");
 artifacts=[{id:4,name:"guide-live-verification-71",size_in_bytes:500}];
 assert.equal((await check()).action,"inspect");
 runs=[run];
 assert.equal((await check("guide-improve.yml")).reason,"collect");
 assert.equal(calls.length,1);
 env.GUIDE_PAID_RETRIES_AUTHORIZED="true";
 assert.equal((await check("guide-improve.yml")).action,"retry");
 assert.equal(calls.length,2);
});

test("retries the guide PR handoff without authorizing a new model run", async () => {
  const calls = [];
  const api = async (path, method = "GET") => {
    calls.push([path, method]);
    if (path.includes("/runs?")) return { workflow_runs: [run] };
    if (path.includes("/jobs")) return { jobs: [{ name: "open-candidate", conclusion: "failure" }] };
    return { state: "active" };
  };
  const env = { GUIDE_AUTOMATION_ENABLED: "true" };
  assert.deepEqual(await resume("guide-improve.yml", { api, env, now }), { action: "retry", runId: 71 });
  assert.equal(calls.at(-1)[1], "POST");
});
