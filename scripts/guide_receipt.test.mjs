import assert from "node:assert/strict";
import test from "node:test";
import { recordReceipt } from "./guide_receipt.mjs";

test("writes an automatic zero-manual stage receipt", () => {
  const next = recordReceipt({ status: "draft" }, {
    stage: "research", runId: "run-1", checkedAt: "2026-12-11T16:00:00Z", artifact: "research.json"
  });
  assert.equal(next.pipeline.mode, "automatic");
  assert.equal(next.pipeline.manualSteps, 0);
  assert.equal(next.pipeline.stages.research.result, "pass");
});

test("rejects manual, unknown, and untraceable receipts", () => {
  assert.throws(() => recordReceipt({}, { stage: "research", mode: "manual", runId: "1", checkedAt: "now" }));
  assert.throws(() => recordReceipt({}, { stage: "publish", runId: "1", checkedAt: "now" }));
  assert.throws(() => recordReceipt({}, { stage: "research", runId: "", checkedAt: "now" }));
});
