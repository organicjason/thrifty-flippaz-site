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

export default {
  async scheduled(event, env) { await tick(env); },
  async fetch(request, env) {   // read-only status: last tick and what it did; no secrets
    return new Response((await env.STATE.get("last")) || "{}", { headers: { "Content-Type": "application/json" } });
  },
};
