import { pathToFileURL } from "node:url";

const HOUR = 60 * 60 * 1000;
const RECOVERABLE = new Set(["failure", "timed_out", "startup_failure"]);

export function recoveryDecision(runs, now = Date.now()) {
  const scheduled = runs.filter((run) => run.event === "schedule");
  if (scheduled.some((run) => run.status !== "completed")) return { action: "wait", reason: "scheduled run in progress" };
  const run = scheduled.sort((a, b) => b.run_number - a.run_number)[0];
  if (!run) return { action: "wait", reason: "no scheduled run yet" };
  if (!RECOVERABLE.has(run.conclusion)) return { action: "wait", reason: run.conclusion };
  const attempt = run.run_attempt;
  const updated = Date.parse(run.updated_at);
  if (!Number.isInteger(attempt) || attempt < 1 || !Number.isFinite(updated)) {
    throw new Error("Missing or invalid GitHub run attempt metadata");
  }
  // GitHub expires reruns after 30 days. The next scheduled occurrence starts
  // on the current revision and independently resumes the unfinished work.
  if (now - Date.parse(run.created_at) >= 29 * 24 * HOUR) return { action: "wait", reason: "run expired" };
  if (now - updated < retryDelay(attempt)) return { action: "wait", reason: "retry cooldown" };
  return { action: "retry", runId: run.id };
}

function retryDelay(attempt) {
  return Math.min(24, 2 ** Math.min(attempt - 1, 5)) * HOUR;
}

// The Sales Hub schedules use America/Los_Angeles, including daylight saving time.
const pacificClock = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/Los_Angeles", weekday: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23"
});
const salesSlots = new Set(["Mon 05:17", "Thu 05:17", "Fri 18:37", "Sat 05:07"]);

function latestSalesSlot(now) {
  // A slot falls within the previous four days. Only the three configured minute
  // values can match, since Pacific hours differ from UTC by whole hours.
  const hour = Math.floor(now / HOUR) * HOUR;
  for (let ago = 0; ago <= 96; ago++) {
    for (const minute of [37, 17, 7]) {
      const time = hour - ago * HOUR + minute * 60_000;
      if (time > now) continue;
      const parts = Object.fromEntries(pacificClock.formatToParts(time).map(p => [p.type, p.value]));
      if (salesSlots.has(parts.weekday + " " + parts.hour + ":" + parts.minute)) return time;
    }
  }
  throw new Error("Missing Sales Hub schedule slot");
}

// The production entry point denies ALL recovery of model-capable workflows.
export async function resumeOneShot(workflow, options) {
  const deterministic = new Set(["guide-verify-live.yml", "guide-images.yml", "hunt-watch.yml", "sales-hub.yml"]);
  if (!deterministic.has(workflow)) return {action:"terminal", reason:"One-shot: no redispatch, rerun, or follow-up"};
  return resume(workflow, options);
}
export const reconcile = resumeOneShot;

async function main() {
  const { GH_TOKEN, GITHUB_API_URL, GITHUB_REPOSITORY } = process.env;
  if (!GH_TOKEN || !GITHUB_API_URL || !GITHUB_REPOSITORY) throw new Error("Missing GitHub Actions environment");
  const api = async (path, method = "GET", payload) => {
    const response = await fetch(`${GITHUB_API_URL}/repos/${GITHUB_REPOSITORY}${path}`, {
      method, body: JSON.stringify(payload),
      headers: { authorization: `Bearer ${GH_TOKEN}`, accept: "application/vnd.github+json", "content-type": "application/json" },
      signal: AbortSignal.timeout(30_000)
    });
    if (!response.ok) throw Object.assign(new Error(`${method} ${path}: GitHub returned ${response.status}`),
      {status:response.status});
    return response.status === 204 || method === "POST" ? null : response.json();
  };
  const decisions = [];
  const results = await Promise.allSettled(process.argv.slice(2).map(async (workflow) => {
    const decision = await resumeOneShot(workflow, { api, env: process.env });
    if (decision.action === "repair") process.exitCode = 1;
    decisions.push({workflow,...decision});
    console.log(JSON.stringify({ workflow, ...decision }));
  }));
  const {writeFile} = await import("node:fs/promises");
  await writeFile("workbench-next.json", JSON.stringify({checkedAt:new Date(),decisions,errors:results.filter(r=>r.status==="rejected").map(r=>r.reason.message)},null,2));
  for (const result of results) {
    if (result.status !== "rejected") continue;
    console.error(result.reason.message);
    process.exitCode = 1;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await main();

export async function inspectGuideDelivery(run, api, env) {
  const decision = (action, reason, evidence = {}) => ({action, reason, runId: run.id, ...evidence});
  const {jobs} = await api("/actions/runs/" + run.id + "/jobs?per_page=100");
  const outcome = name => jobs.find(job => job.name === name)?.conclusion;
  if (outcome("build-guide") === "skipped" && env.GUIDE_AUTOMATION_ENABLED !== "true") {
    if (outcome("research-readiness") !== "success")
      return decision("repair", "scheduled research readiness incomplete");
    const {artifacts} = await api("/actions/runs/" + run.id + "/artifacts?per_page=100");
    const name = "guide-readiness-" + run.id + "-" + run.run_attempt;
    const receipts = artifacts.filter(a => a.name === name && !a.expired && a.size_in_bytes > 0);
    if (receipts.length !== 1) return decision("repair", "missing or ambiguous readiness receipt");
    return decision("inspect", "inspect research inputs; generation disabled", {artifactId: receipts[0].id});
  }
  if (["build-guide", "open-candidate", "promote-candidate"].some(name => outcome(name) !== "success"))
    return decision("repair", "guide writer or candidate handoff incomplete");

  if (!env.GITHUB_REPOSITORY || run.repository?.full_name !== env.GITHUB_REPOSITORY ||
      run.path !== ".github/workflows/guide-improve.yml" || run.head_branch !== "main" ||
      run.event !== "schedule" || run.status !== "completed" || run.conclusion !== "success" ||
      !Number.isSafeInteger(run.run_attempt) || run.run_attempt < 1)
    return decision("repair", "untrusted scheduled guide delivery");

  const {artifacts} = await api("/actions/runs/" + run.id + "/artifacts?per_page=100");
  const heads = artifacts.filter(a => !a.expired && a.size_in_bytes > 0 &&
    a.name.startsWith("guide-head-") && a.name.endsWith("-" + run.id));
  const match = heads.length === 1 && /^guide-head-([a-f0-9]{40})-[0-9]+$/.exec(heads[0].name);
  if (!match) return decision("repair", "missing or ambiguous candidate head receipt");
  const sha = match[1];
  const pulls = await api("/commits/" + sha + "/pulls?per_page=100");
  const candidates = pulls.filter(pr => pr.merged_at && pr.merge_commit_sha &&
    pr.base.ref === "production/cloudflare" && pr.base.repo?.full_name === env.GITHUB_REPOSITORY &&
    pr.head.repo?.full_name === env.GITHUB_REPOSITORY && pr.head.sha === sha &&
    /^deepseek\/guide-[a-z0-9]+(?:-[a-z0-9]+)*$/.test(pr.head.ref) && pr.head.ref.endsWith("-" + run.id));
  if (candidates.length !== 1) return decision("repair", "no unique merged guide PR for saved head", {sha});
  const pr = candidates[0];
  // A rerun can skip the reusable check after a merge. Only accept the
  // most recent actual check of this immutable candidate before the merge.
  const merged = Date.parse(pr.merged_at);
  const history = run.run_attempt === 1 ? {jobs} :
    await api("/actions/runs/" + run.id + "/jobs?filter=all&per_page=100");
  if ((history.total_count ?? history.jobs.length) > history.jobs.length)
    return decision("repair", "incomplete Site check history");
  const checks = history.jobs.filter(j => j.name === "check-candidate / check" && j.conclusion !== "skipped")
    .sort((a,b) => b.run_attempt - a.run_attempt);
  const check = checks[0];
  if (!check || checks[1]?.run_attempt === check.run_attempt || check.run_id !== run.id ||
      !Number.isSafeInteger(check.id) || check.id < 1 || !Number.isSafeInteger(check.run_attempt) ||
      check.run_attempt < 1 || check.run_attempt > run.run_attempt ||
      check.status !== "completed" || check.conclusion !== "success" ||
      !(Date.parse(check.completed_at) <= merged))
    return decision("repair", "missing successful pre-merge candidate Site check", {sha});
  return decision("inspect", "verify live revision and next Search Console cycle", {
    sha, prNumber: pr.number, mergeSha: pr.merge_commit_sha, artifactId: heads[0].id,
    checkJobId: check.id, checkAttempt: check.run_attempt,
    branch: pr.head.ref, mergedAt: pr.merged_at
  });
}

// Failed-jobs reruns can include other jobs. Only resume a single failed
// handoff after the writer succeeded, never a mixed failure or a cancelled run.
async function resumeHandoff(run, jobs, api, env, decision) {
  const failed = jobs.filter(j => RECOVERABLE.has(j.conclusion));
  const siteCheck = "check-candidate / check";
  if (!failed.some(j => ["open-candidate", siteCheck, "promote-candidate"].includes(j.name))) return null;
  const blocked = reason => ({action:"repair", runId:run.id, reason});
  if (failed.length !== 1 || jobs.some(j => j.conclusion === "cancelled") || run.run_attempt >= 4)
    return blocked("inspect repeated or mixed handoff failure");
  const repo = env.GITHUB_REPOSITORY;
  if (!repo || run.head_branch !== "main" || run.repository?.full_name !== repo ||
      !jobs.some(j => j.name === "build-guide" && j.conclusion === "success"))
    return blocked("unverified build");

  const job = failed[0];
  const retryCheck = job.name === siteCheck;
  if (retryCheck) {
    // Only retry isolated runner setup/upload failures on the original check.
    // A failed gate, merge conflict or changed base needs separate inspection.
    const failures = job.steps?.filter(step => RECOVERABLE.has(step.conclusion)) ?? [];
    const transient = ["Run actions/checkout@v4", "Run actions/setup-node@v4", "Run actions/upload-artifact@v4"];
    if (run.event !== "schedule" || run.path !== ".github/workflows/guide-improve.yml" ||
        !Number.isSafeInteger(run.id) || run.id <= 0 || !Number.isSafeInteger(run.run_attempt) ||
        run.run_attempt < 1 || run.run_attempt >= 3 || !Number.isFinite(Date.parse(run.created_at)) ||
        job.status !== "completed" || !Number.isSafeInteger(job.id) || job.id <= 0 ||
        job.run_id !== run.id || job.run_attempt !== run.run_attempt ||
        jobs.filter(j => j.name === siteCheck).length !== 1 ||
        jobs.some(j => j !== job && !["skipped","success"].includes(j.conclusion)) ||
        !jobs.some(j => j.name === "open-candidate" && j.conclusion === "success") ||
        !jobs.some(j => j.name === "promote-candidate" && j.conclusion === "skipped") ||
        failures.length !== 1 || !transient.includes(failures[0].name))
      return blocked("inspect candidate Site check");
  }

  const {artifacts} = await api("/actions/runs/"+run.id+"/artifacts?per_page=100");
  const receipts = artifacts.filter(a => !a.expired && a.size_in_bytes > 0 &&
    a.name.startsWith("guide-head-") && a.name.endsWith("-"+run.id));
  const sha = receipts.length === 1 && /^guide-head-([a-f0-9]{40})-[0-9]+$/.exec(receipts[0].name)?.[1];
  if (!sha) return blocked("missing or ambiguous head receipt");
  const pulls = await api("/commits/"+sha+"/pulls?per_page=100");
  const matching = pulls.filter(pr => pr.base.repo?.full_name === repo &&
    pr.base.ref === "production/cloudflare" && pr.head.repo?.full_name === repo &&
    pr.head.sha === sha && /^deepseek\/guide-[a-z0-9]+(?:-[a-z0-9]+)*-[0-9]+$/.test(pr.head.ref) &&
    pr.head.ref.endsWith("-"+run.id));
  if (!matching.length && failed[0].name === "open-candidate")
    return {...blocked("connector handoff required"),sha};
  if (matching.length !== 1) return {...blocked("ambiguous candidate PR"),sha};
  const pr = matching[0];
  const merged = pr.state === "closed" && pr.merged_at && pr.merge_commit_sha;
  if (retryCheck && merged) return blocked("check already merged candidate");
  if (!merged && (pr.state !== "open" || pr.draft)) return blocked("candidate closed or draft");
  if (failed[0].name === "promote-candidate") {
    const passed = name => jobs.some(j => j.name === name && j.conclusion === "success");
    if (!passed("open-candidate") || (!merged && !passed("check-candidate / check")))
      return blocked("missing successful candidate check");
  }
  if (decision.action !== "retry") return {...decision,runId:run.id};
  if (!merged) {
    // Never replay a superseded guide over a newer production revision.
    const slug = pr.head.ref.slice("deepseek/guide-".length, -String(run.id).length-1);
    const query = new URLSearchParams({sha:"production/cloudflare", path:"src/content/guide-data/"+slug+".json",
      since:run.created_at, per_page:"1"});
    const changes = await api("/commits?"+query);
    if (!Array.isArray(changes) || changes.length) return blocked("guide changed in production");
  }
  if (retryCheck) {
    // Re-running this job includes its dependent promotion, never its writer.
    await api("/actions/jobs/"+job.id+"/rerun", "POST");
    return {...decision, jobId:job.id, sha, prNumber:pr.number, reason:"retry candidate Site check"};
  }
  await api("/actions/runs/"+run.id+"/rerun-failed-jobs","POST");
  return decision;
}

export async function resume(workflow, {api, env = {}, now = Date.now()}) {
  const verify = "guide-verify-live.yml";
  const path = "/actions/workflows/" + encodeURIComponent(workflow);
  const definition = await api(path);
  if (definition.state !== "active") return {action:"wait",reason:definition.state};
  const {workflow_runs:history} = await api(path + "/runs?per_page=30");
  // A successful connection probe never supersedes a delivery attempt.
  let runs = history.filter(r => workflow !== "guide-improve.yml" || r.event !== "push");
  const visibleRuns = runs;
  // Probe pushes can fill the first page. Recover both kinds of run before
  // deciding that a scheduled build or its readiness catch-up is missing.
  if (workflow === "guide-improve.yml" && history.length >= 30) {
    const [schedules, dispatches] = await Promise.all([
      api(path + "/runs?event=schedule&per_page=30"),
      api(path + "/runs?event=workflow_dispatch&per_page=100")
    ]);
    const manual = dispatches.workflow_runs.filter(r => r.event === "workflow_dispatch");
    if (manual.length >= 100 && Date.parse(manual.at(-1).created_at) >= now - 24 * HOUR)
      return {action: "repair", reason: "incomplete guide dispatch history"};
    runs = [...schedules.workflow_runs, ...manual].sort((a, b) => b.run_number - a.run_number);
  }
  const readinessCatchup = run => run.event === "workflow_dispatch" && run.head_branch === "production/cloudflare" &&
    run.display_title?.startsWith("Guide readiness catch-up ");
  const active = visibleRuns.find(r => r.status !== "completed") ??
    runs.find(r => r.event === "workflow_dispatch" && r.status !== "completed");
  if (active) return {action:now-Date.parse(active.run_started_at ?? active.created_at)>2*HOUR?"repair":"wait",
    runId:active.id,reason:"in flight, suppress duplicate"};
  const scheduled = runs.filter(r=>r.event==="schedule");
  const running = scheduled.find(run => run.status !== "completed");
  if (running) return {action:"wait",runId:running.id,reason:"scheduled run in progress"};
  const latest = workflow===verify ? runs[0] : scheduled[0];
  // A later run may belong to another slug. Preserve earlier scheduled
  // handoffs in the receipt, but never replay an old writer. One POST per sweep.
  const pendingHandoffs = [];
  if (workflow === "guide-improve.yml" && env.GUIDE_AUTOMATION_ENABLED === "true" &&
      latest?.conclusion !== "cancelled") {
    for (const prior of scheduled.slice(1).reverse()) {
      if (prior.event !== "schedule" || !RECOVERABLE.has(prior.conclusion) ||
          !Number.isFinite(Date.parse(prior.created_at)) || now-Date.parse(prior.created_at) >= 29*24*HOUR) continue;
      const {jobs} = await api("/actions/runs/"+prior.id+"/jobs?per_page=100");
      const result = await resumeHandoff(prior, jobs, api, env, recoveryDecision([prior],now));
      if (!result) continue;
      if (result.action === "retry") return {...result,pendingHandoffs};
      pendingHandoffs.push(result);
    }
  }
  const current = await resumeCurrent(workflow,{api,env,now,verify,path,runs,visibleRuns,scheduled,latest,readinessCatchup});
  return pendingHandoffs.length ? {...current,pendingHandoffs} : current;
}

async function retryReadinessUpload(run, api, env, now) {
  const repair = reason => ({action: "repair", runId: run.id, reason});
  if (!env.GITHUB_REPOSITORY || run.repository?.full_name !== env.GITHUB_REPOSITORY ||
      run.path !== ".github/workflows/guide-improve.yml" ||
      (run.event === "schedule" && run.head_branch !== "main") ||
      !Number.isSafeInteger(run.run_attempt) || run.run_attempt < 1 || run.run_attempt >= 3 ||
      !Number.isFinite(Date.parse(run.updated_at))) return repair("inspect readiness run");

  const {jobs} = await api("/actions/runs/" + run.id + "/jobs?per_page=100");
  const failed = jobs.filter(job => !["skipped", "success"].includes(job.conclusion));
  const job = failed[0];
  if (failed.length !== 1 || job.name !== "research-readiness" ||
      !Number.isSafeInteger(job.id) || job.id <= 0 || job.run_id !== run.id ||
      job.run_attempt !== run.run_attempt || !RECOVERABLE.has(job.conclusion) ||
      !jobs.some(j => j.name === "build-guide" && j.conclusion === "skipped"))
    return repair("inspect readiness job and writer outcome");
  const failure = job.steps?.find(step => RECOVERABLE.has(step.conclusion));
  if (failure?.name !== "Run actions/upload-artifact@v4")
    return repair("inspect readiness failure before retry");
  if (now - Date.parse(run.updated_at) < retryDelay(run.run_attempt))
    return {action: "wait", runId: run.id, reason: "retry cooldown"};

  // The readiness job has no dependents. Never retry the whole guide workflow.
  await api("/actions/jobs/" + job.id + "/rerun", "POST");
  return {action: "retry", runId: run.id, jobId: job.id, reason: "retry readiness upload"};
}

async function retryVerification(run, api, env, now) {
  const repair = reason => ({action:"repair", runId:run.id, reason});
  if (env.GUIDE_AUTOMATION_ENABLED !== "true") return {action:"wait", reason:"disabled"};
  const trusted = (run.event === "schedule" && run.head_branch === "main") ||
    (run.event === "workflow_dispatch" && run.head_branch === "production/cloudflare");
  if (!trusted || !Number.isSafeInteger(run.id) || run.id <= 0 || !env.GITHUB_REPOSITORY || run.repository?.full_name !== env.GITHUB_REPOSITORY ||
      run.path !== ".github/workflows/guide-verify-live.yml" || !RECOVERABLE.has(run.conclusion) ||
      !Number.isSafeInteger(run.run_attempt) || run.run_attempt < 1 || run.run_attempt >= 3 ||
      !Number.isFinite(Date.parse(run.updated_at))) return repair("inspect missing verification receipt");
  if (now - Date.parse(run.updated_at) < retryDelay(run.run_attempt))
    return {action:"wait",runId:run.id,reason:"retry cooldown"};

  const {jobs} = await api("/actions/runs/"+run.id+"/jobs?per_page=100");
  const job = jobs[0];
  if (jobs.length !== 1 || job.name !== "verify" || job.status !== "completed" ||
      !Number.isSafeInteger(job.id) || job.id <= 0 || job.run_id !== run.id ||
      job.run_attempt !== run.run_attempt || !RECOVERABLE.has(job.conclusion))
    return repair("inspect verification job");
  // A pending guide can deliberately fail the verifier. Retry only a timeout
  // or isolated infrastructure failure, never reset the count by dispatching.
  const failed = job.steps?.filter(s => RECOVERABLE.has(s.conclusion)) ?? [];
  const infrastructure = ["Run actions/checkout@v4","Run actions/setup-node@v4","Preserve live verification and open gaps"];
  if (job.conclusion !== "timed_out" && (failed.length !== 1 || !infrastructure.includes(failed[0].name)))
    return repair("inspect verification failure before retry");
  await api("/actions/jobs/"+job.id+"/rerun", "POST");
  return {action:"retry",runId:run.id,jobId:job.id,reason:"retry missing live verification"};
}

async function resumeCurrent(workflow,{api,env,now,verify,path,runs,visibleRuns,scheduled,latest,readinessCatchup}) {
  if (workflow === "guide-improve.yml" && env.GUIDE_AUTOMATION_ENABLED !== "true") {
    const slot = new Date(now);
    slot.setUTCHours(11, 17, 0, 0);
    if (+slot > now) slot.setUTCDate(slot.getUTCDate() - 1);
    if (!latest || Date.parse(latest.created_at) < +slot) {
      const due = slot.toISOString();
      const receipt = runs.find(run => readinessCatchup(run) && Date.parse(run.created_at) >= +slot &&
        run.display_title === "Guide readiness catch-up " + due);
      if (receipt?.conclusion === "success") return inspectGuideDelivery(receipt, api, env);
      if (RECOVERABLE.has(receipt?.conclusion)) return retryReadinessUpload(receipt, api, env, now);
      if (receipt) return {action: receipt.conclusion === "cancelled" ? "wait" : "repair",
        due, runId: receipt.id, reason: "inspect readiness catch-up outcome"};
      if (now - slot < HOUR) return {action: "wait", due, reason: "schedule grace"};
      await api(path + "/dispatches", "POST", {ref: "production/cloudflare", inputs: {readiness_slot: due}});
      return {action: "dispatch", due, reason: "research readiness only"};
    }
    if (RECOVERABLE.has(latest.conclusion)) return retryReadinessUpload(latest, api, env, now);
  }
  if (workflow===verify) {
    const day = new Date(now);
    day.setUTCHours(16,53,0,0);
    const due = +day > now ? +day-24*HOUR : +day;
    if (latest && Date.parse(latest.created_at)>=due) {
      if (latest.conclusion === "cancelled") return {action: "wait", reason: "cancelled"};
      const artifacts = (await api("/actions/runs/"+latest.id+"/artifacts")).artifacts;
      const receipt = artifacts.find(a=>!a.expired && a.size_in_bytes>0 &&
        a.name==="guide-live-verification-"+latest.id);
      if (receipt) return {action:latest.conclusion==="success"?"inspect":"repair",
        runId:latest.id,artifactId:receipt.id,reason:"inspect individual guide outcomes"};
      if (now-Date.parse(latest.updated_at)<HOUR) return {action:"wait",reason:"receipt grace"};
      return retryVerification(latest, api, env, now);
    }
    if (now-due<HOUR) return {action:"wait",reason:"schedule grace"};
    if (env.GUIDE_AUTOMATION_ENABLED!=="true") return {action:"wait",reason:"disabled"};
    await api(path+"/dispatches","POST",{ref:"production/cloudflare"});
    return {action:"verify",due:new Date(due).toISOString()};
  }
  if (workflow === "guide-images.yml") {
    const slot = new Date(now);
    slot.setUTCHours(10, 33, 0, 0);
    if (+slot > now) slot.setUTCDate(slot.getUTCDate() - 1);
    const due = slot.toISOString();
    const receipt = runs.find(run => Date.parse(run.created_at) >= +slot && (
      (run.event === "schedule" && run.head_branch === "main") ||
      (run.event === "workflow_dispatch" && ["production/cloudflare", "main"].includes(run.head_branch))
    ));
    // A failed run can already have pushed picks or a branch. Never replay it blindly.
    if (receipt) {
      if (receipt.conclusion === "cancelled") return {action:"wait", runId:receipt.id, reason:"cancelled"};
      if (receipt.conclusion !== "success") return {action:"repair", runId:receipt.id, reason:"inspect photo writes"};
      const destination = ".nightly/" + due.slice(0, 10);
      let file;
      try {
        file = await api("/contents/" + destination + "?ref=guide-images-data");
      } catch (error) {
        if (error.status !== 404) throw error;
        return {action:"repair", due, runId:receipt.id, reason:"missing photo search receipt"};
      }
      const body = Buffer.from(file.content ?? "", "base64").toString("utf8");
      const origin = /^run=(\d+)$/m.exec(body)?.[1];
      const writer = runs.find(r => String(r.id) === origin && Date.parse(r.created_at) >= +slot &&
        r.conclusion === "success" && ((r.event === "schedule" && r.head_branch === "main") ||
        (r.event === "workflow_dispatch" && r.head_branch === "production/cloudflare" &&
         r.display_title === "Guide photo catch-up " + due)));
      if (!writer || !/^status=searched$/m.test(body) || !/^revision=[a-f0-9]{40}$/m.test(body))
        return {action:"repair", due, runId:receipt.id, reason:"unverified photo search receipt"};
      return {action:"inspect", due, runId:writer.id, destination, reason:"verify photo targets and staged branch"};
    }
    if (now - slot < HOUR) return {action:"wait", due, reason:"schedule grace"};
    await api(path + "/dispatches", "POST", {ref:"production/cloudflare", inputs:{recovery_slot:due}});
    return {action:"dispatch", due, reason:"resume missing photo round without paid planning"};
  }
  if (workflow === "hunt-watch.yml") {
    // The watcher runs at minute 23 of every even UTC hour.
    const offset = 23 * 60_000;
    const period = 2 * HOUR;
    const due = Math.floor((now - offset) / period) * period + offset;
    const receipt = runs.find(run => Date.parse(run.created_at) >= due && (
      (run.event === "schedule" && run.head_branch === "main") ||
      (run.event === "workflow_dispatch" && ["production/cloudflare", "main"].includes(run.head_branch))
    ));
    if (receipt) {
      if (receipt.conclusion === "success")
        return {action: "inspect", runId: receipt.id, reason: "verify hunt-data before closing"};
      if (receipt.conclusion === "cancelled")
        return {action: "wait", runId: receipt.id, reason: "cancelled"};
      return {action: "repair", runId: receipt.id, reason: "inspect failed watcher before next slot"};
    }
    if (now - due < HOUR) return {action: "wait", reason: "schedule grace"};
    await api(path + "/dispatches", "POST", {ref: "production/cloudflare"});
    return {action: "dispatch", due: new Date(due).toISOString(), reason: "resume missed hunt watch"};
  }
  if (workflow === "sales-hub.yml") {
    const due = latestSalesSlot(now);
    const slot = new Date(due).toISOString();
    const receipt = runs.find(run => Date.parse(run.created_at) >= due && (
      (run.event === "schedule" && run.head_branch === "main") ||
      (run.event === "workflow_dispatch" && run.head_branch === "production/cloudflare" &&
        run.display_title === "Sales Hub catch-up " + slot)
    ));
    if (receipt) {
      if (receipt.conclusion === "cancelled") return {action: "wait", runId: receipt.id, reason: "cancelled"};
      if (receipt.conclusion !== "success") return {action: "repair", runId: receipt.id, reason: "inspect failed preview"};
      const {artifacts} = await api("/actions/runs/" + receipt.id + "/artifacts");
      const preview = artifacts.find(a => !a.expired && a.size_in_bytes > 0 &&
        a.name === "sales-hub-preview-" + receipt.id);
      if (preview) return {action: "inspect", runId: receipt.id, artifactId: preview.id, reason: "verify coverage report"};
      return {action: "repair", runId: receipt.id, reason: "missing Sales Hub preview artifact"};
    }
    if (now - due < HOUR) return {action: "wait", reason: "schedule grace"};
    await api(path + "/dispatches", "POST", {ref: "production/cloudflare",
      inputs: {fetch_permitted_sources: true, recovery_slot: slot}});
    return {action: "dispatch", due: slot, reason: "resume missed Sales Hub preview"};
  }
  if (latest?.conclusion==="cancelled") return {action:"wait",reason:"cancelled"};
  if (!latest) return {action:"repair",reason:"no schedule receipt"};
  const maxAge = 26;
  if (workflow !== "sales-hub.yml" && now-Date.parse(latest.created_at)>maxAge*HOUR && !(workflow==="guide-improve.yml" && latest.conclusion==="failure"))
    return {action:"repair",runId:latest.id,reason:"overdue scheduled delivery"};
  if (latest.conclusion === "success" && workflow === "guide-improve.yml")
    return inspectGuideDelivery(latest, api, env);
  if (latest.conclusion==="success")
    return {action:"inspect",runId:latest.id,reason:"verify destination before closing"};
  const decision = recoveryDecision(scheduled,now);
  if (decision.action!=="retry") return {...decision,runId:latest.id};
  const jobs = (await api("/actions/runs/"+latest.id+"/jobs?per_page=100")).jobs;
  const failed = jobs.filter(j=>RECOVERABLE.has(j.conclusion));
  const step = failed.flatMap(j=>j.steps??[]).find(s=>RECOVERABLE.has(s.conclusion));
  if (workflow === "guide-improve.yml" && env.GUIDE_AUTOMATION_ENABLED === "true") {
    const handoff = await resumeHandoff(latest, jobs, api, env, decision);
    if (handoff) return handoff;
  }
  if (workflow!=="guide-improve.yml" || env.GUIDE_AUTOMATION_ENABLED!=="true" ||
      env.GUIDE_PAID_RETRIES_AUTHORIZED!=="true" || latest.run_attempt>=3 || now-Date.parse(latest.created_at)>maxAge*HOUR ||
      !failed.length || !failed.every(j=>j.name==="build-guide") ||
      visibleRuns.find(run => !readinessCatchup(run))?.id!==latest.id ||
      runs.find(run => !readinessCatchup(run))?.id!==latest.id) {
    return {action:"repair",runId:latest.id,reason:step?.name??"inspect failed job"};
  }
  await api("/actions/runs/"+latest.id+"/rerun-failed-jobs","POST");
  return decision;
}

