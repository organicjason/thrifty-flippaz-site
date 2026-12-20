// Pipeline clock (Jay 2026-12-14): GitHub's own schedule skips most runs, and workflows started by
// GitHub's built-in token can't start other workflows. Every 20 minutes this Worker starts the intake
// pipeline (unless a run is already queued or running) and the joint auto-merge, using a fine-grained
// token that can only start workflows (Actions: read and write on this one repository). Nothing else.
// Deployed once the PIPELINE_DISPATCH_TOKEN secret exists (Jay added it 2026-12-14).
const REPO = "organicjason/thrifty-flippaz-site";
const REF = "production/cloudflare";
const JOBS = [
  { file: "video-pipeline.yml", inputs: { mode: "process" }, single: true },
  { file: "joint-automerge.yml", inputs: {}, single: true },
];

async function gh(env, path, init = {}) {
  return fetch(`https://api.github.com/repos/${REPO}/${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${env.DISPATCH_TOKEN}`,
      Accept: "application/vnd.github+json",
      "User-Agent": "tf-pipeline-cron",
      "Content-Type": "application/json",
    },
  });
}

async function busy(env, file) {
  for (const status of ["queued", "in_progress"]) {
    const r = await gh(env, `actions/workflows/${file}/runs?status=${status}&per_page=1`);
    if (r.ok && ((await r.json()).total_count || 0) > 0) return true;
  }
  return false;
}

export async function tick(env) {
  const log = [];
  for (const job of JOBS) {
    if (job.single && (await busy(env, job.file))) { log.push(`${job.file}: already running`); continue; }
    const r = await gh(env, `actions/workflows/${job.file}/dispatches`,
      { method: "POST", body: JSON.stringify({ ref: REF, inputs: job.inputs }) });
    log.push(`${job.file}: ${r.status === 204 ? "started" : "error " + r.status}`);
  }
  await env.STATE.put("last", JSON.stringify({ at: new Date().toISOString(), log }));
  return log;
}

// Inventory has its own fixed half-hour tick on this same clock. No other job is
// dispatched on this trigger, and the existing 20-minute tick is unchanged.
export const INTAKE_CRON = "3,33 * * * *";
const INTAKE_RECEIPT = "intake-last";
export async function intakeTick(event, env, now = Date.now()) {
  const when = event.scheduledTime;
  if (event.cron !== INTAKE_CRON || !Number.isFinite(when) ||
      when > now || now - when >= 30 * 60_000 ||
      ![3, 33].includes(new Date(when).getUTCMinutes())) {
    return { state: "FAILED", error: "INVALID_OR_STALE_SLOT" };
  }
  // Cloudflare records trigger delivery with seconds/milliseconds (19:03:23).
  // Canonicalize the scheduled minute for deduplication and the intake input.
  const slot = new Date(Math.floor(when / 60_000) * 60_000).toISOString();
  // Reuse the existing clock KV, not an inventory queue. Claim a slot once with
  // a final failure default; interruption cannot create a retry or pending task.
  const previous = await env.STATE.get(INTAKE_RECEIPT);
  if (previous && JSON.parse(previous).slot >= slot) {
    return { state: "FAILED", error: "SLOT_ALREADY_CONSUMED", slot };
  }
  const save = async (state, error = "", run_id = null) => {
    const receipt = { slot, state, error, ...(run_id === null ? {} : { run_id }) };
    await env.STATE.put(INTAKE_RECEIPT, JSON.stringify(receipt));
    return receipt;
  };
  await save("FAILED", "INTERRUPTED_BEFORE_RECEIPT");
  try {
    // Fail closed on every API/read error. Never enqueue behind an active run.
    for (const status of ["queued", "in_progress", "waiting", "requested", "pending"]) {
      const r = await gh(env, `actions/workflows/intake.yml/runs?status=${status}&per_page=1`,
        { signal: AbortSignal.timeout(10_000) });
      if (!r.ok) return await save("FAILED", "RUN_CHECK_" + r.status);
      const count = (await r.json()).total_count;
      if (!Number.isSafeInteger(count) || count < 0) return await save("FAILED", "RUN_CHECK_INVALID");
      if (count > 0) return await save("FAILED", "INTAKE_ALREADY_RUNNING");
    }
    const r = await gh(env, "actions/workflows/intake.yml/dispatches", {
      method: "POST", signal: AbortSignal.timeout(10_000),
      body: JSON.stringify({ ref: REF, inputs: { dry: false, clock_slot: slot } }),
    });
    // No retry even on timeout or ambiguous result. The actual job owns its
    // COMPLETED/FAILED ledger receipt and uses non-forced Git compare-and-swap.
    if (r.status === 204) return await save("COMPLETED");
    // Newer GitHub API versions return a 200 with the exact workflow-run ID.
    if (r.status === 200) {
      const id = (await r.json()).workflow_run_id;
      return Number.isSafeInteger(id) && id > 0 ? await save("COMPLETED", "", id) : await save("FAILED", "DISPATCH_RECEIPT_INVALID");
    }
    return await save("FAILED", "DISPATCH_" + r.status);
  } catch {
    return await save("FAILED", "DISPATCH_IO");
  }
}

// Once daily on the existing :33 clock; the intake path remains independent.
const MONITOR_RECEIPT = "monitor-last";
export async function monitorTick(event, env, now = Date.now()) {
  const when = event.scheduledTime, time = new Date(when);
  if (event.cron !== INTAKE_CRON || !Number.isFinite(when) || when > now ||
      now - when >= 30 * 60_000 || time.getUTCHours() !== 0 || time.getUTCMinutes() !== 33)
    return {state:"FAILED", error:"INVALID_OR_STALE_MONITOR_SLOT"};
  const slot = new Date(Math.floor(when / 60_000) * 60_000).toISOString();
  const old = await env.STATE.get(MONITOR_RECEIPT);
  if (old && JSON.parse(old).slot >= slot) return {state:"FAILED", error:"SLOT_ALREADY_CONSUMED", slot};
  const save = async (state, error = "", run_id = null) => {
    const receipt = {slot,state,error,...(run_id === null ? {} : {run_id})};
    await env.STATE.put(MONITOR_RECEIPT, JSON.stringify(receipt));
    return receipt;
  };
  await save("FAILED", "INTERRUPTED_BEFORE_RECEIPT");
  try {
    for (const status of ["queued", "in_progress", "waiting", "requested", "pending"]) {
      const r = await gh(env, `actions/workflows/ops-snapshot.yml/runs?status=${status}&per_page=1`, {signal:AbortSignal.timeout(10_000)});
      if (!r.ok) return await save("FAILED", "RUN_CHECK_" + r.status);
      const count = (await r.json()).total_count;
      if (!Number.isSafeInteger(count) || count < 0) return await save("FAILED", "RUN_CHECK_INVALID");
      if (count) return await save("FAILED", "MONITOR_ALREADY_RUNNING");
    }
    const r = await gh(env, "actions/workflows/ops-snapshot.yml/dispatches", {
      method:"POST", signal:AbortSignal.timeout(10_000), body:JSON.stringify({ref:REF,inputs:{clock_slot:slot}})
    });
    if (r.status === 204) return await save("COMPLETED");
    if (r.status === 200) {
      const id = (await r.json()).workflow_run_id;
      return Number.isSafeInteger(id) && id > 0 ? await save("COMPLETED", "", id) : await save("FAILED", "DISPATCH_RECEIPT_INVALID");
    }
    return await save("FAILED", "DISPATCH_" + r.status);
  } catch { return await save("FAILED", "DISPATCH_IO"); }
}

export default {
  async scheduled(event, env) {
    if (event.cron === INTAKE_CRON) {
      const jobs = [intakeTick(event, env)];
      const time = new Date(event.scheduledTime);
      if (time.getUTCHours() === 0 && time.getUTCMinutes() === 33) jobs.push(monitorTick(event, env));
      const receipts = await Promise.allSettled(jobs);
      receipts.forEach((r, i) => {
        if (r.status === "rejected" || r.value.state === "FAILED") console.warn("FAILED " + (i ? "monitor" : "intake") + " clock: " + (r.value?.error || "IO"));
      });
    }
    else if (event.cron === "*/20 * * * *") await tick(env);
  },
  async fetch(request, env) {   // read-only status: last tick and what it did; no secrets
    const last = JSON.parse((await env.STATE.get("last")) || "{}");
    const intake = JSON.parse((await env.STATE.get(INTAKE_RECEIPT)) || "null");
    const monitor = JSON.parse((await env.STATE.get(MONITOR_RECEIPT)) || "null");
    return new Response(JSON.stringify({ ...last, intake, monitor }), { headers: { "Content-Type": "application/json" } });
  },
};

