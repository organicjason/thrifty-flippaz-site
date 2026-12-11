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

export async function reconcile(workflow, { api, now = Date.now() }) {
  const path = `/actions/workflows/${encodeURIComponent(workflow)}`;
  const definition = await api(path);
  if (definition.state !== "active") return { action: "wait", reason: definition.state };
  const result = await api(`${path}/runs?event=schedule&per_page=30`);
  const decision = recoveryDecision(result.workflow_runs, now);
  if (decision.action === "retry") {
    await api(`/actions/runs/${decision.runId}/rerun-failed-jobs`, "POST");
  }
  return decision;
}

async function main() {
  const { GH_TOKEN, GITHUB_API_URL, GITHUB_REPOSITORY } = process.env;
  if (!GH_TOKEN || !GITHUB_API_URL || !GITHUB_REPOSITORY) throw new Error("Missing GitHub Actions environment");
  const api = async (path, method = "GET") => {
    const response = await fetch(`${GITHUB_API_URL}/repos/${GITHUB_REPOSITORY}${path}`, {
      method,
      headers: { authorization: `Bearer ${GH_TOKEN}`, accept: "application/vnd.github+json" },
      signal: AbortSignal.timeout(30_000)
    });
    if (!response.ok) throw new Error(`${method} ${path}: GitHub returned ${response.status}`);
    return response.status === 204 || method === "POST" ? null : response.json();
  };
  const results = await Promise.allSettled(process.argv.slice(2).map(async (workflow) => {
    const decision = await reconcile(workflow, { api });
    console.log(JSON.stringify({ workflow, ...decision }));
  }));
  for (const result of results) {
    if (result.status !== "rejected") continue;
    console.error(result.reason.message);
    process.exitCode = 1;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await main();
