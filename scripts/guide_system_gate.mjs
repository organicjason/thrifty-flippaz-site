#!/usr/bin/env node

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = process.cwd();
const STAGES = ["research", "revision", "photos", "screenshots", "independentReview"];

function hasText(value) {
  return typeof value === "string" && value.trim().length > 0;
}

export function automaticLiveProof(record) {
  if (record?.status !== "live_verified") return false;
  if (record.pipeline?.mode !== "automatic" || record.pipeline?.manualSteps !== 0) return false;
  if (!record.repeatRun || record.repeatRun.result !== "pass" || !hasText(record.repeatRun.runId) || !hasText(record.repeatRun.destination)) return false;
  return STAGES.every((stage) => {
    const receipt = record.pipeline?.stages?.[stage];
    return receipt?.result === "pass" && hasText(receipt.runId) && hasText(receipt.checkedAt);
  });
}

export function systemStatus(records, requiredGuides = 2) {
  const passing = records.filter(automaticLiveProof);
  const distinctGuides = new Set(passing.map((record) => record.guideSlug));
  const distinctResearchRuns = new Set(passing.map((record) => record.pipeline.stages.research.runId));
  const certified = distinctGuides.size >= requiredGuides && distinctResearchRuns.size >= requiredGuides;
  return {
    certified,
    requiredGuides,
    passingGuides: [...distinctGuides],
    remaining: Math.max(0, requiredGuides - distinctGuides.size),
    reason: certified ? "two distinct guides completed the automatic pipeline and live repeat verification" : "the system is not proven by a single guide or any guide with manual steps"
  };
}

export function loadRecords(root = ROOT) {
  const dir = path.join(root, "data", "guide-quality");
  return fs.readdirSync(dir)
    .filter((name) => name.endsWith(".json") && !name.endsWith(".research.json") && name !== "system.json")
    .map((name) => JSON.parse(fs.readFileSync(path.join(dir, name), "utf8")));
}

const invokedDirectly = process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1]);
if (invokedDirectly) {
  const requireCertified = process.argv.includes("--require-certified");
  const status = systemStatus(loadRecords());
  console.log(JSON.stringify(status, null, 2));
  if (requireCertified && !status.certified) process.exitCode = 2;
}
