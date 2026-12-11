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
    return { state: "active" };
  };
  assert.deepEqual(await reconcile("guide-improve.yml", { api, now }), { action: "retry", runId: 71 });
  assert.deepEqual(calls.at(-1), ["/actions/runs/71/rerun-failed-jobs", "POST"]);
});

test("a newer success, active run, recent retry or explicit cancellation suppresses retries", () => {
  for (const newer of [
    { conclusion: "success" }, { status: "in_progress" },
    { run_attempt: 3 }, { conclusion: "cancelled" }
  ]) assert.equal(recoveryDecision([run, { ...run, run_number: 3, ...newer }], now).action, "wait");
  assert.equal(recoveryDecision([{ ...run, event: "workflow_dispatch" }], now).action, "wait");
});
