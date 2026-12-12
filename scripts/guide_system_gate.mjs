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
  const { guideSlug, exactQuery, repeatRun: live } = record;
  const build = live?.build;
  const metrics = live?.metrics;
  const sha = value => typeof value === "string" && /^[a-f0-9]{40}$/.test(value);
  const id = value => typeof value === "string" && /^[1-9][0-9]*$/.test(value);
  if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(guideSlug ?? "") || !hasText(exactQuery)) return false;
  const destination = `https://thriftyflippaz.com/guides/${guideSlug}/`;
  if (record.productionUrl !== destination || live?.destination !== destination || live.result !== "pass" ||
      !id(live.runId) || !sha(live.revision) || !Number.isFinite(Date.parse(live.checkedAt))) return false;
  if (build?.event !== "schedule" || !id(build.runId) || build.runId === live.runId ||
      build.branch !== `deepseek/guide-${guideSlug}-${build.runId}` || !sha(build.sha) || !sha(build.mergeSha) ||
      !Number.isSafeInteger(build.prNumber) || build.prNumber < 1 || !Number.isSafeInteger(build.artifactId) ||
      build.artifactId < 1 || !Number.isFinite(Date.parse(build.mergedAt))) return false;
  const start = Date.parse(metrics?.startDate), end = Date.parse(metrics?.endDate);
  if (!Number.isFinite(start) || !Number.isFinite(end) || start <= Date.parse(build.mergedAt) ||
      end < start || end >= Date.parse(live.checkedAt) || metrics.exactQuery !== exactQuery ||
      metrics.keys?.[0] !== exactQuery || metrics.keys?.[1] !== destination ||
      ![metrics.clicks, metrics.impressions].every(n => Number.isSafeInteger(n) && n >= 0) ||
      metrics.impressions < 1 || metrics.clicks > metrics.impressions || !Number.isFinite(metrics.ctr) ||
      metrics.ctr < 0 || metrics.ctr > 100 || !Number.isFinite(metrics.averagePosition) || metrics.averagePosition < 1) return false;
  return STAGES.every(stage => {
    const receipt = record.pipeline.stages?.[stage];
    return receipt?.result === "pass" && receipt.runId === build.runId && hasText(receipt.artifact) &&
      Number.isFinite(Date.parse(receipt.checkedAt)) && Date.parse(receipt.checkedAt) <= Date.parse(build.mergedAt);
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
    remaining: Math.max(0, requiredGuides - Math.min(distinctGuides.size, distinctResearchRuns.size)),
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
