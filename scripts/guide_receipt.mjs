#!/usr/bin/env node

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const STAGES = new Set(["research", "revision", "photos", "screenshots", "independentReview"]);

function text(value) {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

export function recordReceipt(record, { stage, runId, checkedAt, artifact, result = "pass", mode = "automatic" }) {
  if (!STAGES.has(stage)) throw new Error(`unknown stage: ${stage}`);
  if (mode !== "automatic") throw new Error("guide pipeline receipts must be automatic");
  if (!text(runId) || !text(checkedAt)) throw new Error("runId and checkedAt are required");
  if (!['pass', 'blocked'].includes(result)) throw new Error("result must be pass or blocked");
  const next = structuredClone(record);
  if (next.pipeline && (next.pipeline.mode !== "automatic" || next.pipeline.manualSteps !== 0))
    throw new Error("Cannot relabel manual evidence as automatic");
  next.pipeline ??= {};
  next.pipeline.mode = "automatic";
  next.pipeline.manualSteps = 0;
  next.pipeline.stages ??= {};
  next.pipeline.stages[stage] = {
    result,
    runId: text(runId),
    checkedAt: text(checkedAt),
    ...(text(artifact) ? { artifact: text(artifact) } : {})
  };
  if (result === "blocked" && next.status !== "live_verified") next.status = "draft";
  return next;
}

function args(argv) {
  const take = (name) => {
    const index = argv.indexOf(name);
    return index >= 0 ? argv[index + 1] : undefined;
  };
  return {
    slug: take("--slug"), stage: take("--stage"), runId: take("--run-id"),
    checkedAt: take("--checked-at"), artifact: take("--artifact"), result: take("--result") ?? "pass"
  };
}

export function run(argv = process.argv.slice(2), root = process.cwd()) {
  const options = args(argv);
  if (!text(options.slug)) throw new Error("--slug is required");
  const file = path.join(root, "data", "guide-quality", `${options.slug}.json`);
  const record = JSON.parse(fs.readFileSync(file, "utf8"));
  const next = recordReceipt(record, options);
  fs.writeFileSync(file, JSON.stringify(next, null, 2) + "\n");
}

const invokedDirectly = process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1]);
if (invokedDirectly) {
  try { run(); } catch (error) { console.error(`Guide receipt error: ${error.message}`); process.exitCode = 1; }
}
