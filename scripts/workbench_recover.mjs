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
  const cooldown = Math.min(24, 2 ** Math.min(attempt - 1, 5)) * HOUR;
  if (now - updated < cooldown) return { action: "wait", reason: "retry cooldown" };
  return { action: "retry", runId: run.id };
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

export const reconcile = resume;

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
    const decision = await resume(workflow, { api, env: process.env });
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
  return decision("inspect", "verify live revision and next Search Console cycle", {
    sha, prNumber: pr.number, mergeSha: pr.merge_commit_sha, artifactId: heads[0].id,
    branch: pr.head.ref, mergedAt: pr.merged_at
  });
}

export async function resume(workflow, {api, env = {}, now = Date.now()}) {
  const verify = "guide-verify-live.yml";
  const path = "/actions/workflows/" + encodeURIComponent(workflow);
  const definition = await api(path);
  if (definition.state !== "active") return {action:"wait",reason:definition.state};
  const {workflow_runs:history} = await api(path + "/runs?per_page=30");
  // A successful connection probe never supersedes a delivery attempt.
  const runs = history.filter(r => workflow !== "guide-improve.yml" || r.event !== "push");
  const readinessCatchup = run => run.event === "workflow_dispatch" && run.head_branch === "production/cloudflare" &&
    run.display_title?.startsWith("Guide readiness catch-up ");
  const active = runs.find(r => r.status !== "completed");
  if (active) return {action:now-Date.parse(active.run_started_at ?? active.created_at)>2*HOUR?"repair":"wait",
    runId:active.id,reason:"in flight, suppress duplicate"};
  const scheduled = runs.filter(r=>r.event==="schedule");
  const latest = workflow===verify ? runs[0] : scheduled[0];
  if (workflow === "guide-improve.yml" && env.GUIDE_AUTOMATION_ENABLED !== "true") {
    const slot = new Date(now);
    slot.setUTCHours(11, 17, 0, 0);
    if (+slot > now) slot.setUTCDate(slot.getUTCDate() - 1);
    if (!latest || Date.parse(latest.created_at) < +slot) {
      const due = slot.toISOString();
      const receipt = runs.find(run => readinessCatchup(run) && Date.parse(run.created_at) >= +slot &&
        run.display_title === "Guide readiness catch-up " + due);
      if (receipt?.conclusion === "success") return inspectGuideDelivery(receipt, api, env);
      if (receipt) return {action: receipt.conclusion === "cancelled" ? "wait" : "repair",
        due, runId: receipt.id, reason: "inspect readiness catch-up outcome"};
      if (now - slot < HOUR) return {action: "wait", due, reason: "schedule grace"};
      await api(path + "/dispatches", "POST", {ref: "production/cloudflare", inputs: {readiness_slot: due}});
      return {action: "dispatch", due, reason: "research readiness only"};
    }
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
      if (latest.event!=="schedule") return {action:"repair",runId:latest.id,reason:"recheck missing receipt"};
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
  const continuation = failed.length > 0 && failed.every(job =>
    ["open-candidate", "promote-candidate"].includes(job.name));
  if (workflow === "guide-improve.yml" && env.GUIDE_AUTOMATION_ENABLED === "true" &&
      continuation && runs.find(run => !readinessCatchup(run))?.id === latest.id) {
    if (failed.length !== 1 || latest.run_attempt >= 4)
      return {action:"repair",runId:latest.id,reason:"inspect repeated handoff failure"};
    if (failed[0].name === "open-candidate") {
      const blocked = reason => ({action:"repair",runId:latest.id,reason});
      if (latest.head_branch !== "main" || !env.GITHUB_REPOSITORY ||
          latest.repository?.full_name !== env.GITHUB_REPOSITORY ||
          !jobs.some(j => j.name==="build-guide" && j.conclusion==="success"))
        return blocked("unverified build");
      const {artifacts} = await api("/actions/runs/"+latest.id+"/artifacts?per_page=100");
      const receipts = artifacts.filter(a => !a.expired && a.size_in_bytes>0 &&
        a.name.startsWith("guide-head-") && a.name.endsWith("-"+latest.id));
      if (receipts.length !== 1) return blocked("missing or ambiguous head receipt");
      const sha = receipts[0].name.split("-")[2];
      if (!/^[0-9a-f]{40}$/.test(sha)) return blocked("invalid head receipt");
      const pulls = await api("/commits/"+sha+"/pulls?per_page=100");
      const matching = pulls.filter(p => p.base.repo?.full_name === env.GITHUB_REPOSITORY &&
        ((p.state === "open" && !p.draft) || (p.state === "closed" && p.merged_at && p.merge_commit_sha)) &&
        p.base.ref==="production/cloudflare" && p.head.repo?.full_name===env.GITHUB_REPOSITORY &&
        p.head.sha===sha && /^deepseek\/guide-[a-z0-9]+(?:-[a-z0-9]+)*$/.test(p.head.ref) &&
        p.head.ref.endsWith("-"+latest.id));
      if (matching.length !== 1) return {...blocked("connector handoff required"),sha};
    }
    await api("/actions/runs/" + latest.id + "/rerun-failed-jobs", "POST");
    return decision;
  }
  if (workflow!=="guide-improve.yml" || env.GUIDE_AUTOMATION_ENABLED!=="true" ||
      env.GUIDE_PAID_RETRIES_AUTHORIZED!=="true" || latest.run_attempt>=3 || now-Date.parse(latest.created_at)>maxAge*HOUR ||
      !failed.length || !failed.every(j=>j.name==="build-guide") ||
      runs.find(run => !readinessCatchup(run))?.id!==latest.id) {
    return {action:"repair",runId:latest.id,reason:step?.name??"inspect failed job"};
  }
  await api("/actions/runs/"+latest.id+"/rerun-failed-jobs","POST");
  return decision;
}
