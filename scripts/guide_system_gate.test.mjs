import assert from "node:assert/strict";
import test from "node:test";
import { automaticLiveProof, systemStatus } from "./guide_system_gate.mjs";

const record = (slug, suffix = slug) => ({
  guideSlug: slug,
  status: "live_verified",
  pipeline: {
    mode: "automatic",
    manualSteps: 0,
    stages: Object.fromEntries(["research", "revision", "photos", "screenshots", "independentReview"].map((stage) => [stage, { result: "pass", runId: `${stage}-${suffix}`, checkedAt: "2026-12-11" }]))
  },
  repeatRun: { result: "pass", runId: `live-${suffix}`, destination: `https://example.com/${slug}`, checkedAt: "2026-12-18" }
});

test("one successful guide never certifies the creation system", () => {
  const status = systemStatus([record("one")]);
  assert.equal(status.certified, false);
  assert.equal(status.remaining, 1);
});

test("two distinct zero-manual live proofs certify the system", () => {
  const status = systemStatus([record("one"), record("two")]);
  assert.equal(status.certified, true);
  assert.deepEqual(status.passingGuides, ["one", "two"]);
});

test("manual steps or reused research run do not count", () => {
  const manual = record("manual");
  manual.pipeline.manualSteps = 1;
  assert.equal(automaticLiveProof(manual), false);
  const first = record("one", "same");
  const second = record("two", "same");
  assert.equal(systemStatus([first, second]).certified, false);
});
