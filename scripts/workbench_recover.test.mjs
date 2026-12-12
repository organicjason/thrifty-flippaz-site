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
test("cancelled verification holds its slot and resumes on the next eligible day", async () => {
  const writes = [];
  let history = [{...run, conclusion: "cancelled", created_at: "2026-12-10T17:00:00Z"}];
  const api = async (path, method = "GET", payload) => {
    if (method === "POST") {
      writes.push([path, payload]);
      return null;
    }
    if (path.includes("/runs?")) return {workflow_runs: history};
    return {state: "active"};
  };
  const check = (time, enabled = true) => resume("guide-verify-live.yml", {
    api, now: Date.parse(time), env: {GUIDE_AUTOMATION_ENABLED: String(enabled)}
  });
  assert.equal((await check("2026-12-10T22:00Z")).action, "wait");
  assert.equal((await check("2026-12-11T17:15Z")).action, "wait");
  assert.equal((await check("2026-12-11T18:00Z", false)).action, "wait");
  assert.equal(writes.length, 0);
  assert.equal((await check("2026-12-11T18:00Z")).action, "verify");
  history = [{...run, event: "workflow_dispatch", status: "queued", created_at: "2026-12-11T18:00Z"}, ...history];
  assert.equal((await check("2026-12-11T18:02Z")).action, "wait");
  assert.deepEqual(writes, [["/actions/workflows/guide-verify-live.yml/dispatches", {ref: "production/cloudflare"}]]);
});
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


test("handoff waits for the saved head, then resumes without repeating the writer", async () => {
  const repo = "org/project", sha = "c".repeat(40);
  const saved = {...run, head_branch:"main", repository:{full_name:repo}};
  const jobs = [{name:"build-guide",conclusion:"success"}, {name:"open-candidate",conclusion:"failure"}];
  const artifacts = [{name:"guide-head-"+sha+"-71", size_in_bytes:108}];
  const pulls = [], posts = [];
  const api = async (path, method = "GET") => {
    if (method==="POST") return posts.push(path);
    if (path.includes("/runs?")) return {workflow_runs:[{event:"push",id:72},saved]};
    if (path.includes("/jobs")) return {jobs};
    if (path.includes("/artifacts")) return {artifacts};
    if (path.includes("/commits/")) return pulls;
    if (path.startsWith("/commits?")) return [];
    return {state:"active"};
  };
  const env = {GUIDE_AUTOMATION_ENABLED:"true",GITHUB_REPOSITORY:repo};
  const check = () => resume("guide-improve.yml", {api,env,now});
  assert.equal((await check()).sha,sha);
  const head={repo:{full_name:repo},ref:"deepseek/guide-denim-71",sha:"b".repeat(40)};
  pulls.push({state:"open",base:{ref:"production/cloudflare",repo:{full_name:repo}},head});
  assert.equal((await check()).action,"repair");
  head.sha=sha;
  artifacts[0].expired=true;
  assert.equal((await check()).action,"repair");
  artifacts[0].expired=false;
  saved.run_attempt=4;
  saved.updated_at="2026-12-11T01:00:00Z";
  assert.equal((await check()).action,"repair");
  saved.run_attempt=1;
  assert.deepEqual(posts,[]);
  assert.equal((await check()).action,"retry");
  const candidate = pulls[0];
  candidate.state = "closed";
  assert.equal((await check()).action, "repair");
  candidate.merged_at = "2026-12-11T13:00:00Z";
  assert.equal((await check()).action, "repair");
  candidate.merge_commit_sha = "e".repeat(40);
  candidate.base.repo.full_name = "other/project";
  assert.equal((await check()).action, "repair");
  candidate.base.repo.full_name = repo;
  assert.equal((await check()).action, "retry");
  saved.status="in_progress";
  saved.run_started_at = new Date(now).toISOString();
  assert.equal((await check()).action,"wait");
  assert.deepEqual(posts,Array(2).fill("/actions/runs/71/rerun-failed-jobs"));
});

function handoffFixture() {
  const repo = {full_name:"org/site"}, sha = "b".repeat(40);
  const env = {GITHUB_REPOSITORY:repo.full_name, GUIDE_AUTOMATION_ENABLED:"true"};
  const saved = {...run, head_branch:"main", repository:repo};
  const history = [saved], writes = [], changes = [];
  const jobs = [{name:"build-guide",conclusion:"success"}, {name:"open-candidate",conclusion:"failure"}];
  const artifacts = [{name:"guide-head-"+sha+"-71",size_in_bytes:41}];
  const pr = {number:123,state:"open",draft:false,base:{ref:"production/cloudflare",repo},
    head:{repo,ref:"deepseek/guide-old-denim-71",sha}};
  const pulls = [pr];
  const api = async (path, method = "GET") => {
    if (method === "POST") return writes.push(path);
    if (path.includes("/runs?event=schedule")) return {workflow_runs:history.filter(r=>r.event==="schedule")};
    if (path.includes("/runs?")) return {workflow_runs:history.slice(0,30)};
    if (path.includes("/71/jobs?")) return {jobs};
    if (path.includes("/71/artifacts?")) return {artifacts};
    if (path === "/commits/"+sha+"/pulls?per_page=100") return pulls;
    if (path.startsWith("/commits?")) {
      const query = new URLSearchParams(path.split("?")[1]);
      assert.equal(query.get("path"), "src/content/guide-data/old-denim.json");
      assert.equal(query.get("sha"), "production/cloudflare");
      assert.equal(query.get("since"), saved.created_at);
      return changes;
    }
    if (path.includes("/jobs?")) return {jobs:[{name:"build-guide",conclusion:"skipped"}]};
    assert.equal(path,"/actions/workflows/guide-improve.yml");
    return {state:"active"};
  };
  return {check:()=>resume("guide-improve.yml",{api,env,now}), history, saved, jobs, artifacts,
    env, pulls, pr, writes, changes};
}

test("a later schedule and diagnostic cannot bury a saved handoff or repeat its writer", async () => {
  const f = handoffFixture();
  f.history.unshift({...run,id:73,event:"workflow_dispatch",conclusion:"success"},
    {...run,id:72,run_number:3,created_at:"2026-12-11T11:30:00Z",conclusion:"success"});
  f.pulls.pop();
  const pending = await f.check();
  assert.equal(pending.pendingHandoffs[0].runId,71);
  assert.equal(pending.pendingHandoffs[0].sha,f.pr.head.sha);
  f.pulls.push(f.pr);
  f.changes.push({sha:"newer"});
  assert.equal((await f.check()).pendingHandoffs[0].reason,"guide changed in production");
  f.changes.pop();
  f.saved.updated_at = new Date(now-1000).toISOString();
  await f.check();
  f.saved.updated_at = run.updated_at;
  f.saved.run_attempt = 4;
  await f.check();
  f.saved.run_attempt = 1;
  f.env.GUIDE_AUTOMATION_ENABLED = "false";
  await f.check();
  f.env.GUIDE_AUTOMATION_ENABLED = "true";
  assert.deepEqual(f.writes,[]);
  assert.equal((await f.check()).runId,71);
  f.saved.status = "queued";
  await f.check();
  f.saved.status = "completed";
  f.saved.conclusion = "success";
  await f.check();
  assert.deepEqual(f.writes,["/actions/runs/71/rerun-failed-jobs"]);
});

test("probe traffic cannot displace schedules or replay an older failed writer", async () => {
  const f = handoffFixture();
  f.history.unshift({...run,id:72,run_number:3,conclusion:"success"});
  for (let i=0; i<30; i++) f.history.unshift({...run,id:100+i,event:"push"});
  f.saved.status = "in_progress";
  assert.equal((await f.check()).action,"wait");
  f.saved.status = "completed";
  f.jobs[0].conclusion = "failure";
  f.jobs[1].conclusion = "skipped";
  f.env.GUIDE_PAID_RETRIES_AUTHORIZED = "true";
  await f.check();
  assert.deepEqual(f.writes,[]);
  f.jobs[0].conclusion = "success";
  f.jobs[1].conclusion = "failure";
  assert.equal((await f.check()).action,"retry");
  assert.deepEqual(f.writes,["/actions/runs/71/rerun-failed-jobs"]);
});

test("promotion retry requires the original trusted build, saved head, PR and Site check", async () => {
  const f = handoffFixture();
  f.jobs[1].conclusion = "success";
  const check = {name:"check-candidate / check",conclusion:"skipped"};
  f.jobs.push(check,{name:"promote-candidate",conclusion:"failure"});
  const reject = async () => assert.equal((await f.check()).action,"repair");
  await reject();
  check.conclusion = "success";
  for (const [obj,key,bad] of [[f.saved,"head_branch","other"],[f.jobs[0],"conclusion","failure"],
    [f.artifacts[0],"expired",true],[f.artifacts[0],"name","guide-head-"+f.pr.head.sha+"-fake-71"],
    [f.pr,"draft",true],[f.pr.head,"sha","a".repeat(40)],[f.pr.head,"ref","deepseek/guide-old-denim-72"],
    [f.pr.head,"repo",{full_name:"other/fork"}],[f.pr,"state","closed"]]) {
    const previous = obj[key];
    obj[key] = bad;
    await reject();
    obj[key] = previous;
  }
  f.pulls.push(f.pr);
  await reject();
  f.pulls.pop();
  assert.deepEqual(f.writes,[]);
  assert.equal((await f.check()).action,"retry");
  Object.assign(f.pr,{state:"closed",merged_at:"2026-12-11T12:15Z",merge_commit_sha:"f".repeat(40)});
  check.conclusion = "skipped";
  assert.equal((await f.check()).action,"retry");
  assert.deepEqual(f.writes,Array(2).fill("/actions/runs/71/rerun-failed-jobs"));
});

test("offline OpenAI path", async () => {
  const {execFileSync} = await import("node:child_process");
  execFileSync("python3", ["scripts/guide_openai_test.py"], {stdio:"inherit"});
});

test("Sales Hub checks the last Pacific slot across quiet days, DST and missed delivery", async () => {
  async function check(clock, receipt) {
    const run = {id: 22, head_branch: "main", created_at: receipt, event: "schedule", status: "completed", conclusion: "success"};
    const api = async path => path.includes("/runs?") ? {workflow_runs: [run]} :
      path.endsWith("/artifacts") ? {artifacts: [{id: 90, name: "sales-hub-preview-22", size_in_bytes: 10}]} : {state: "active"};
    return resume("sales-hub.yml", {api, now: Date.parse(clock)});
  }
  assert.equal((await check("2026-12-09T18:00Z", "2026-12-07T13:17Z")).action, "inspect");
  assert.equal((await check("2026-12-10T13:35Z", "2026-12-07T13:17Z")).action, "wait");
  assert.equal((await check("2026-12-10T15:00Z", "2026-12-07T13:17Z")).due, "2026-12-10T13:17:00.000Z");
  assert.equal((await check("2026-07-11T02:00Z", "2026-07-11T01:37Z")).action, "inspect");
  assert.equal((await check("2026-07-11T14:00Z", "2026-07-11T01:37Z")).due, "2026-07-11T12:07:00.000Z");
});

test("green guide only advances on an exact merged destination; repeated inspection never dispatches", async () => {
  const repo = "org/site", sha = "d".repeat(40);
  const completed = {...run, head_branch:"main", repository:{full_name:repo},
    path:".github/workflows/guide-improve.yml", created_at:"2026-12-11T11:17:00Z", conclusion:"success"};
  const env = {GITHUB_REPOSITORY:repo};
  const jobs = [{name:"build-guide", conclusion:"skipped"}];
  const artifacts = [], pulls = [], writes = [];
  const api = async (path, method = "GET") => {
    if (method !== "GET") writes.push(path);
    if (path.includes("/runs?")) return {workflow_runs:[completed]};
    if (path.includes("/jobs?")) return {jobs};
    if (path.includes("/artifacts?")) return {artifacts};
    if (path.includes("/pulls?")) return pulls;
    return {state:"active"};
  };
  const inspect = () => resume("guide-improve.yml", {api, env, now});
  assert.equal((await inspect()).action, "repair");
  jobs.push({name:"research-readiness", conclusion:"success"});
  artifacts.push({id:4, name:"guide-readiness-71-2", size_in_bytes:100});
  assert.equal((await inspect()).action, "repair");
  artifacts[0].name = "guide-readiness-71-1";
  artifacts[0].expired = true;
  assert.equal((await inspect()).action, "repair");
  artifacts[0].expired = false;
  const readiness = await inspect();
  assert.equal(readiness.action, "inspect");
  assert.equal(readiness.artifactId, 4);
  assert.deepEqual(await inspect(), readiness);
  env.GUIDE_AUTOMATION_ENABLED = "true";
  assert.equal((await inspect()).action, "repair");
  jobs[0].conclusion = "success";
  jobs.push({name:"open-candidate",conclusion:"success"}, {name:"promote-candidate",conclusion:"success"});
  assert.equal((await inspect()).action, "repair");
  artifacts.push({id:3,name:"guide-head-"+sha+"-71",size_in_bytes:41});
  const pr = {number:9,merged_at:"2026-12-11T14:00Z",merge_commit_sha:"e".repeat(40),
    base:{ref:"production/cloudflare",repo:{full_name:repo}},
    head:{ref:"deepseek/guide-denim-71",sha,repo:{full_name:"other/fork"}}};
  pulls.push(pr);
  assert.equal((await inspect()).action, "repair");
  pr.head.repo.full_name = repo;
  pr.merged_at = null;
  assert.equal((await inspect()).action, "repair");
  pr.merged_at = "2026-12-11T14:00Z";
  assert.match((await inspect()).reason,/Site check/);
  const check = {name:"check-candidate / check",run_id:71,id:808,run_attempt:1,status:"completed",
    conclusion:"success",completed_at:"2026-12-11T13:59Z"};
  jobs.push(check);
  for (const [key,value] of [["run_id",72],["status","queued"],["conclusion","failure"],
      ["completed_at","2026-12-11T14:01Z"],["run_attempt",2],["conclusion","skipped"]]) {
    const old = check[key];
    check[key]=value;
    assert.match((await inspect()).reason,/Site check/);
    check[key]=old;
  }
  const result = await inspect();
  assert.equal(result.checkJobId,808);
  assert.equal(result.prNumber, 9);
  assert.equal(result.action, "inspect");
  assert.deepEqual(await inspect(), result);
  assert.deepEqual(writes, []);
});

test("missed hunt slot resumes once and reconciles the actual catch-up run", async () => {
  const writes = [];
  const scheduled = {...run, head_branch: "main", created_at: "2026-12-11T23:46:17Z", conclusion: "success"};
  let history = [scheduled];
  const api = async (path, method = "GET", payload) => {
    if (method === "POST") return writes.push([path, payload]);
    if (path.includes("/runs?")) return {workflow_runs: history};
    return {state: "active"};
  };
  const check = time => resume("hunt-watch.yml", {api, now: Date.parse(time)});
  assert.equal((await check("2026-12-12T01:22:59Z")).action, "wait");
  const catchup = {...scheduled, id: 72, created_at: "2026-12-12T01:24:00Z",
    event: "workflow_dispatch", head_branch: "production/cloudflare"};
  history.unshift({...catchup, head_branch: "unrelated", created_at: "2026-12-12T00:35:00Z"});
  const decision = await check("2026-12-12T01:23:00Z");
  assert.equal(decision.action, "dispatch");
  assert.equal(decision.due, "2026-12-12T00:23:00.000Z");
  history.unshift(catchup);
  catchup.status = "queued";
  assert.equal((await check("2026-12-12T01:25:00Z")).action, "wait");
  catchup.status = "completed";
  for (const [conclusion, action] of [["success","inspect"], ["failure","repair"], ["cancelled","wait"]]) {
    catchup.conclusion = conclusion;
    const next = await check("2026-12-12T02:22:00Z");
    assert.equal(next.runId, 72);
    assert.equal(next.action, action);
  }
  history = [{...scheduled, created_at: "2026-12-12T02:29:00Z"}];
  assert.equal((await check("2026-12-12T03:30:00Z")).action, "inspect");
  assert.deepEqual(writes, [["/actions/workflows/hunt-watch.yml/dispatches", {ref: "production/cloudflare"}]]);
});

test("Sales Hub resumes a missed occurrence once and inspects its own artifact", async () => {
  const slot = "2026-12-12T02:37:00.000Z";
  const history = [{id: 1, event: "workflow_dispatch", head_branch: "production/cloudflare",
    created_at: slot, status: "completed", conclusion: "success", display_title: "Diagnostic preview"}];
  const writes = [], artifacts = [];
  const api = async (path, method, payload) => {
    if (method === "POST") { writes.push(payload); return; }
    if (path.includes("/runs?")) return {workflow_runs: history};
    if (path.endsWith("/artifacts")) return {artifacts};
    return {state: "active"};
  };
  const check = () => reconcile("sales-hub.yml", {api, now: Date.parse(slot) + 2 * 3600000});
  assert.equal((await check()).action, "dispatch");
  assert.deepEqual(writes[0], {ref: "production/cloudflare", inputs: {fetch_permitted_sources: true, recovery_slot: slot}});
  history.unshift({...history[0], id: 2, display_title: "Sales Hub catch-up " + slot, status: "queued"});
  assert.equal((await check()).action, "wait");
  history[0].status = "completed";
  assert.equal((await check()).action, "repair");
  artifacts.push({id: 99, name: "sales-hub-preview-2", size_in_bytes: 1024});
  assert.equal((await check()).artifactId, 99);
  history[0].conclusion = "cancelled";
  assert.equal((await check()).action, "wait");
  assert.equal(writes.length, 1);
});

test("a missed guide slot recovers readiness only and reuses its exact destination", async () => {
  const due = "2026-12-12T11:17:00.000Z";
  const history = [], writes = [];
  const api = async (path, method, body) => {
    if (method === "POST") return writes.push(body);
    if (path.includes("/runs?")) return {workflow_runs: history};
    if (path.includes("/jobs?")) return {jobs: [
      {name: "build-guide", conclusion: "skipped"}, {name: "research-readiness", conclusion: "success"}]};
    if (path.includes("/artifacts?")) return {artifacts: [{id: 5, name: "guide-readiness-77-1", size_in_bytes: 125}]};
    return {state: "active"};
  };
  const check = (minutes, env = {}) => resume("guide-improve.yml", {api, env, now: Date.parse(due) + minutes * 60000});
  assert.equal((await check(59)).action, "wait");
  assert.equal((await check(61, {GUIDE_AUTOMATION_ENABLED: "true"})).action, "repair");
  const catchup = {...run, id: 77, event: "workflow_dispatch", created_at: due,
    display_title: "Guide readiness catch-up " + due, head_branch: "production/cloudflare", conclusion: "success"};
  history.push({...catchup, head_branch: "other"}, {...catchup, display_title: "Unrelated pilot"});
  assert.equal((await check(60)).action, "dispatch");
  history.unshift({...catchup, status: "queued"});
  assert.equal((await check(61)).action, "wait");
  history[0] = {...catchup, conclusion: "failure"};
  assert.equal((await check(62)).action, "repair");
  history[0] = {...catchup, conclusion: "cancelled"};
  assert.equal((await check(63)).action, "wait");
  history[0] = catchup;
  assert.equal((await check(64)).artifactId, 5);
  assert.equal((await check(65)).runId, 77);
  assert.deepEqual(writes, [{ref: "production/cloudflare", inputs: {readiness_slot: due}}]);
});

function readinessFixture() {
  const due = "2026-12-12T11:17:00.000Z";
  const repo = "org/site";
  const receipt = {...run, id: 77, event: "workflow_dispatch", created_at: due,
    updated_at: "2026-12-12T11:20:00Z", head_branch: "production/cloudflare",
    display_title: "Guide readiness catch-up " + due, repository: {full_name: repo},
    path: ".github/workflows/guide-improve.yml"};
  const jobs = [{id: 501, run_id: 77, run_attempt: 1, name: "research-readiness",
    conclusion: "failure", steps: [{name: "Run actions/upload-artifact@v4", conclusion: "failure"}]},
    {name: "build-guide", conclusion: "skipped"}];
  const history = [receipt], dispatches = [receipt], writes = [];
  const api = async (path, method = "GET") => {
    if (method === "POST") return writes.push(path);
    if (path.includes("event=workflow_dispatch")) return {workflow_runs: dispatches};
    if (path.includes("event=schedule")) return {workflow_runs: []};
    if (path.includes("/runs?")) return {workflow_runs: history};
    if (path.includes("/jobs?")) return {jobs};
    if (path.includes("/artifacts?")) return {artifacts: [
      {id: 998, name: "guide-readiness-77-1", size_in_bytes: 120},
      {id: 999, name: "guide-readiness-77-2", size_in_bytes: 130}]};
    return {state: "active"};
  };
  const check = (minutes = 180) => resume("guide-improve.yml", {api,
    env: {GITHUB_REPOSITORY: repo}, now: Date.parse(due) + minutes * 60000});
  return {history, dispatches, receipt, jobs, writes, check};
}

test("a page of probes cannot hide a readiness receipt, active pilot or cancellation", async () => {
  const f = readinessFixture();
  f.history.length = 0;
  for (let i = 0; i < 30; i++) f.history.push({...run, id: 100 + i, event: "push"});
  f.jobs[0].conclusion = f.receipt.conclusion = "success";
  assert.equal((await f.check()).artifactId, 998);
  f.receipt.conclusion = "cancelled";
  assert.equal((await f.check()).reason, "inspect readiness catch-up outcome");
  f.receipt.status = "queued";
  f.receipt.display_title = "Automatic guide pipeline";
  assert.equal((await f.check(80)).action, "wait");
  assert.deepEqual(f.writes, []);
});

test("only the failed readiness job retries with backoff, then its new receipt wins", async () => {
  const f = readinessFixture();
  assert.equal((await f.check(62)).action, "wait");
  assert.equal((await f.check(63)).action, "retry");
  f.receipt.status = "queued";
  assert.equal((await f.check(64)).action, "wait");
  f.receipt.status = "completed";
  f.jobs[0].run_attempt = f.receipt.run_attempt = 2;
  f.receipt.updated_at = "2026-12-12T12:22:00Z";
  assert.equal((await f.check(184)).action, "wait");
  f.jobs[0].conclusion = f.receipt.conclusion = "success";
  assert.equal((await f.check(185)).artifactId, 999);
  assert.equal((await f.check(186)).artifactId, 999);
  assert.deepEqual(f.writes, ["/actions/jobs/501/rerun"]);
});

test("readiness recovery rejects untrusted, repeated, mixed and deterministic failures", async () => {
  const f = readinessFixture();
  for (const [obj, key, bad] of [
    [f.receipt, "path", "other.yml"], [f.receipt.repository, "full_name", "other/site"],
    [f.jobs[0], "run_id", 78], [f.jobs[0], "run_attempt", 2], [f.jobs[0], "id", undefined],
    [f.jobs[0].steps[0], "name", "Test readiness outcomes offline"],
    [f.jobs[1], "conclusion", "success"], [f.jobs[1], "conclusion", "failure"]
  ]) {
    const original = obj[key];
    obj[key] = bad;
    assert.equal((await f.check()).action, "repair");
    obj[key] = original;
  }
  f.jobs[0].run_attempt = f.receipt.run_attempt = 3;
  assert.equal((await f.check(600)).action, "repair");
  assert.deepEqual(f.writes, []);
});

test("scheduled readiness retries only the default branch and holds a saturated history", async () => {
  const f = readinessFixture();
  f.receipt.event = "schedule";
  assert.equal((await f.check()).action, "repair");
  f.receipt.head_branch = "main";
  assert.equal((await f.check()).jobId, 501);
  assert.deepEqual(f.writes, ["/actions/jobs/501/rerun"]);

  const full = readinessFixture();
  full.history.length = 0;
  for (let i = 0; i < 30; i++) full.history.push({...run, id: 100 + i, event: "push"});
  full.dispatches.length = 0;
  for (let i = 0; i < 100; i++)
    full.dispatches.push({...full.receipt, id: 200 + i, display_title: "Automatic guide pipeline"});
  assert.equal((await full.check()).action, "repair");
  assert.deepEqual(full.writes, []);
});

test("nightly photos recover one missed UTC slot, then reconcile without repeating the writer", async () => {
  const due = "2026-12-12T10:33:00.000Z";
  const history = [{...run, head_branch: "main", created_at: "2026-12-12T03:37:52Z"}];
  let body = "run=94\nrevision=" + "a".repeat(40) + "\nstatus=started\n";
  const writes = [];
  const api = async (path, method, payload) => {
    if (path === "/contents/.nightly/2026-12-12?ref=guide-images-data")
      return {content:Buffer.from(body).toString("base64")};
    if (method === "POST") { writes.push([path, payload]); return; }
    if (path.includes("/runs?")) return {workflow_runs: history};
    if (path.includes("/jobs")) return {jobs:[]};
    return {state:"active"};
  };
  const check = minutes => resume("guide-images.yml", {api, now: Date.parse(due) + minutes * 60000});
  assert.equal((await check(59)).action, "wait");
  assert.equal((await check(60)).action, "dispatch");
  const receipt = {...run, id: 94, event:"workflow_dispatch", head_branch:"production/cloudflare",
    display_title:"Guide photo catch-up " + due, created_at:"2026-12-12T11:33:00Z"};
  history.unshift({...receipt, status:"in_progress"});
  assert.equal((await check(61)).action, "wait");
  for (const [conclusion, action] of [["failure","repair"],["cancelled","wait"],["success","repair"]]) {
    history[0] = {...receipt, conclusion};
    const result = await check(75);
    assert.equal(result.action, action);
    assert.equal(result.runId, 94);
  }
  body = body.replace("started", "searched");
  assert.equal((await check(80)).action, "inspect");
  history.unshift({...receipt, id:95, event:"schedule", head_branch:"main", conclusion:"success"});
  assert.equal((await check(90)).runId, 94);
  body = body.replace("94", "97");
  assert.equal((await check(91)).action, "repair");
  assert.deepEqual(writes, [["/actions/workflows/guide-images.yml/dispatches",
    {ref:"production/cloudflare", inputs:{recovery_slot: due}}]]);
  assert.equal((await check(1440 + 60)).action, "dispatch");
});

function verificationFixture(event = "schedule") {
  const env = { GITHUB_REPOSITORY: "org/site", GUIDE_AUTOMATION_ENABLED: "true" };
  const receipt = {...run, event, repository: {full_name: env.GITHUB_REPOSITORY},
    head_branch: event === "schedule" ? "main" : "production/cloudflare",
    path: ".github/workflows/guide-verify-live.yml"};
  const job = {id: 94, run_id: receipt.id, run_attempt: 1, status:"completed", name:"verify",
    conclusion:"failure", steps:[{name:"Preserve live verification and open gaps", conclusion:"failure"}]};
  const jobs = [job], artifacts = [], writes = [];
  const api = async (path, method) => {
    if (method === "POST") return writes.push(path);
    if (path.includes("/runs?")) return {workflow_runs:[receipt]};
    if (path.endsWith("/artifacts")) return {artifacts};
    if (path.includes("/jobs?")) return {jobs};
    return {state:"active"};
  };
  return {check: () => resume("guide-verify-live.yml",{api,env,now}), receipt, job, jobs, artifacts, writes, env};
}

test("live verification resumes the original job, then inspects its receipt without another dispatch", async () => {
  for (const event of ["schedule","workflow_dispatch"]) {
    const {check, receipt, job, artifacts, writes} = verificationFixture(event);
    assert.equal((await check()).action,"retry");
    receipt.status = "queued";
    receipt.run_started_at = new Date(now).toISOString();
    assert.equal((await check()).action,"wait");
    receipt.status = "completed";
    receipt.run_attempt = job.run_attempt = 2;
    receipt.updated_at = new Date(now - 90*60000).toISOString();
    assert.equal((await check()).action,"wait");
    receipt.updated_at = run.updated_at;
    job.id = 95;
    job.conclusion = receipt.conclusion = "timed_out";
    assert.equal((await check()).action,"retry");
    receipt.run_attempt = job.run_attempt = 3;
    assert.equal((await check()).action,"repair");
    artifacts.push({id:31,name:"guide-live-verification-71",size_in_bytes:205});
    assert.equal((await check()).artifactId,31);
    receipt.conclusion = "success";
    assert.equal((await check()).action,"inspect");
    assert.deepEqual(writes,["/actions/jobs/94/rerun","/actions/jobs/95/rerun"]);
  }
});

test("missing verification evidence cannot trigger untrusted, disabled or deterministic retries", async () => {
  for (const mutate of [
    f => f.receipt.repository.full_name = "other/site", f => f.receipt.head_branch = "feature",
    f => f.receipt.event = "push", f => f.receipt.path = "different",
    f => f.receipt.conclusion = "success", f => f.receipt.conclusion = "cancelled",
    f => f.receipt.updated_at = "invalid", f => f.receipt.run_attempt = 0,
    f => f.env.GUIDE_AUTOMATION_ENABLED = "false", f => f.job.run_id++, f => f.job.run_id = f.receipt.id = 0,
    f => f.job.run_attempt++, f => f.job.id = 0, f => f.job.name = "build-guide",
    f => f.job.conclusion = "cancelled", f => f.jobs.push({...f.job}),
    f => f.job.steps.unshift({name:"Verify deployed revision and collect fresh Search Console evidence",conclusion:"failure"}),
    f => f.artifacts.push({id:32,name:"guide-live-verification-71",size_in_bytes:120})
  ]) {
    const f = verificationFixture();
    mutate(f);
    assert.ok(["repair","wait"].includes((await f.check()).action), String(mutate));
    assert.deepEqual(f.writes,[]);
  }
});

function siteCheckFixture() {
  const f = handoffFixture();
  f.saved.path = ".github/workflows/guide-improve.yml";
  f.saved.created_at = "2026-12-11T11:17:00Z";
  f.jobs[1].conclusion = "success";
  const job = {name:"check-candidate / check", id:921, run_id:71, run_attempt:1,
    status:"completed", conclusion:"failure", steps:[{name:"Run actions/checkout@v4", conclusion:"failure"}]};
  f.jobs.push(job, {name:"promote-candidate", conclusion:"skipped"});
  return {...f, job};
}

test("Site check resumes only its failed job and follows promotion to the saved destination", async () => {
  for (const name of ["Run actions/checkout@v4", "Run actions/setup-node@v4", "Run actions/upload-artifact@v4"]) {
    const f = siteCheckFixture();
    f.job.steps[0].name = name;
    f.saved.updated_at = new Date(now-3599000).toISOString();
    assert.equal((await f.check()).action,"wait");
    f.saved.updated_at = new Date(now-3600000).toISOString();
    const result = await f.check();
    assert.equal(result.sha,f.pr.head.sha);
    assert.equal(result.jobId,921);
    assert.equal(result.prNumber,f.pr.number);
    f.saved.status = "queued"; f.saved.run_started_at = new Date(now-2000).toISOString();
    assert.equal((await f.check()).action,"wait");
    Object.assign(f.saved,{status:"completed",conclusion:"success",run_attempt:2});
    Object.assign(f.job,{id:922,run_attempt:2,conclusion:"success",completed_at:"2026-12-11T14:54Z"});
    f.jobs[3].conclusion = "success";
    Object.assign(f.pr,{state:"closed",merged_at:"2026-12-11T14:55Z",merge_commit_sha:"c".repeat(40)});
    const delivered = await f.check();
    assert.equal(delivered.action,"inspect");
    assert.equal(delivered.mergeSha,f.pr.merge_commit_sha);
    assert.deepEqual(f.writes,["/actions/jobs/921/rerun"]);
  }
});

test("a later schedule cannot bury an interrupted Site check or reset its retry limit", async () => {
  const f = siteCheckFixture();
  f.history.unshift({...run,id:72,run_number:3,conclusion:"success"});
  f.saved.run_attempt = f.job.run_attempt = 2;
  f.saved.updated_at = new Date(now-7199000).toISOString();
  assert.equal((await f.check()).pendingHandoffs[0].action,"wait");
  f.saved.updated_at = new Date(now-7200000).toISOString();
  assert.equal((await f.check()).runId,71);
  f.saved.run_attempt = f.job.run_attempt = 3;
  assert.equal((await f.check()).pendingHandoffs[0].action,"repair");
  assert.deepEqual(f.writes,["/actions/jobs/921/rerun"]);
});

test("a failed Site check cannot bypass gates, changes or untrusted receipts", async () => {
  for (const change of [
    f=>f.job.steps[0].name="Run npm run build", f=>f.job.steps[0].name="Test the candidate with the current production base",
    f=>f.job.steps.push({name:"Run npm ci",conclusion:"failure"}), f=>f.job.steps=[],
    f=>f.job.run_id=33, f=>f.job.run_attempt=2, f=>f.job.id=0, f=>f.job.status="queued",
    f=>f.jobs[1].conclusion="skipped", f=>f.jobs[3].conclusion="success", f=>f.jobs.push({...f.job}),
    f=>f.jobs.push({name:"research-readiness",conclusion:"failure"}), f=>f.jobs[0].conclusion="cancelled",
    f=>f.saved.path="other", f=>f.saved.head_branch="other", f=>f.saved.repository={full_name:"fork/repo"},
    f=>f.artifacts.length=0, f=>f.artifacts[0].expired=true, f=>f.pr.head.sha="d".repeat(40),
    f=>f.pulls.length=0, f=>f.pulls.push(f.pr), f=>f.pr.draft=true, f=>f.pr.head.ref="deepseek/guide-other-72",
    f=>Object.assign(f.pr,{state:"closed",merged_at:"2026-12-11T13:45Z",merge_commit_sha:"d".repeat(40)}),
    f=>f.changes.push({sha:"newer"}), f=>f.env.GUIDE_AUTOMATION_ENABLED="false"
  ]) {
    const f = siteCheckFixture();
    change(f);
    assert.equal((await f.check()).action,"repair",String(change));
    assert.deepEqual(f.writes,[],String(change));
  }
});
