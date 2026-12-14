#!/usr/bin/env node

import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { checkPhotoAdditions } from "./guide_photo_additions.mjs";
import { benchmarkBlockers } from "./guide_improve.mjs";

const ROOT = process.cwd();
const GUIDE_PREFIXES = ["src/content/guides/", "src/content/guide-data/"];
const READY_STATES = new Set(["review_ready", "live_verified"]);
const AUTOMATIC_STAGES = ["research", "revision", "photos", "screenshots", "independentReview"];

function hasText(value) {
  return typeof value === "string" && value.trim().length > 0;
}

function slugFromGuidePath(file) {
  return path.basename(file).replace(/\.(md|json)$/i, "");
}

function isGuidePath(file) {
  return GUIDE_PREFIXES.some((prefix) => file.startsWith(prefix)) && /\.(md|json)$/i.test(file);
}

export function auditGuideRecord(record, guide, options = {}) {
  const errors = [];
  const slug = options.slug ?? guide?.slug ?? record?.guideSlug;
  const fail = (message) => errors.push(message);

  if (!record || typeof record !== "object") return ["benchmark record is missing or invalid JSON"];
  if (record.schemaVersion !== 1) fail("schemaVersion must be 1");
  if (record.guideSlug !== slug) fail(`guideSlug must equal ${slug}`);
  if (!["draft", "review_ready", "live_verified"].includes(record.status)) {
    fail("status must be draft, review_ready, or live_verified");
  }
  if (!hasText(record.exactQuery)) fail("exactQuery is required");
  if (!hasText(record.searchIntent)) fail("searchIntent is required");
  if (!hasText(record.productionUrl)) fail("productionUrl is required");
  if (!hasText(record.productionRevision)) fail("productionRevision is required");

  const baseline = record.searchConsoleBaseline;
  if (!baseline || typeof baseline !== "object") {
    fail("searchConsoleBaseline is required");
  } else {
    if (!hasText(baseline.startDate) || !hasText(baseline.endDate)) fail("Search Console startDate and endDate are required");
    for (const metric of ["clicks", "impressions"]) {
      if (typeof baseline[metric] !== "number" || !Number.isFinite(baseline[metric])) {
        fail(`Search Console ${metric} must be a number`);
      }
    }
    if (READY_STATES.has(record.status) && (typeof baseline.averagePosition !== "number" || !Number.isFinite(baseline.averagePosition))) {
      fail("Search Console averagePosition must be a number before review");
    }
  }

  if (READY_STATES.has(record.status)) {
    for (const error of benchmarkBlockers(record, guide)) fail(error);

    if (record.pipeline?.mode !== "automatic" || record.pipeline?.manualSteps !== 0) {
      fail("review-ready guides require pipeline mode automatic with manualSteps 0");
    }
    for (const stage of AUTOMATIC_STAGES) {
      const receipt = record.pipeline?.stages?.[stage];
      if (!receipt || receipt.result !== "pass" || !hasText(receipt.runId) || !hasText(receipt.checkedAt)) {
        fail(`automatic pipeline stage ${stage} needs pass, runId, and checkedAt`);
      }
    }

    const top = Array.isArray(record.topOrganicResults) ? record.topOrganicResults : [];
    if (top.length !== 3 || top.map((item) => item.rank).sort().join(",") !== "1,2,3") {
      fail("topOrganicResults must contain ranks 1, 2, and 3");
    }
    for (const result of top) {
      if (!hasText(result.url) || !hasText(result.observedDate)) fail(`rank ${result.rank ?? "?"} needs url and observedDate`);
      if (!Array.isArray(result.strengths) || result.strengths.filter(hasText).length === 0) fail(`rank ${result.rank ?? "?"} needs at least one observed strength`);
      if (!Array.isArray(result.requirements) || result.requirements.filter(hasText).length === 0) fail(`rank ${result.rank ?? "?"} needs at least one requirement our guide must match`);
    }

    if (!Array.isArray(record.competitorRequirements) || record.competitorRequirements.length === 0) {
      fail("competitorRequirements are required");
    } else {
      for (const requirement of record.competitorRequirements) {
        if (!hasText(requirement.id) || !hasText(requirement.requirement)) fail("each competitor requirement needs id and requirement");
        if (requirement.status !== "met" || !hasText(requirement.evidence)) fail(`requirement ${requirement.id ?? "?"} must be met with evidence`);
      }
    }
    if (!hasText(record.measurableAdvantage)) fail("measurableAdvantage is required");

    const checks = Array.isArray(guide?.checks) ? guide.checks : [];
    if (checks.length === 0) {
      fail("guide must expose checks for section-level photo validation");
    } else {
      for (const check of checks) {
        const requirement = record.sectionRequirements?.find((item) => item.title === check.title);
        const figures = Array.isArray(check.figures) ? check.figures : [];
        const required = requirement?.requiredPhotos ?? 1;
        if (figures.length < required) {
          fail(`section has ${figures.length}/${required} required photos: ${check.title ?? "untitled"}`);
        }
        if (requirement?.comparisonRequired && required === 2 && figures.length >= 2) {
          const tags = figures.slice(0, 2).map((figure) => figure.tag).sort().join(",");
          if (tags !== "Later,Older" && tags !== "Fake,Real") {
            fail(`section comparison must be tagged Older/Later or Real/Fake: ${check.title ?? "untitled"}`);
          }
        }
      }
    }

    if (!Array.isArray(guide?.sources) || guide.sources.length < 3) fail("guide needs at least three named sources");
    if (!hasText(record.copyReview?.reviewer) || !hasText(record.copyReview?.reviewedAt) || record.copyReview?.result !== "pass") {
      fail("copyReview must identify reviewer, reviewedAt, and pass result");
    }
    if (!hasText(record.screenshots?.mobile390) || !hasText(record.screenshots?.desktop1280)) {
      fail("390px mobile and 1280px desktop screenshot evidence are required");
    }
  }

  if (record.status === "live_verified") {
    const followup = record.repeatRun;
    if (!followup || !hasText(followup.checkedAt) || !hasText(followup.destination) || !hasText(followup.runId) || followup.result !== "pass") {
      fail("live_verified requires a passing real repeatRun with checkedAt, destination, and runId");
    }
  }

  return [...new Set(errors)];
}

function changedFiles(base) {
  const explicit = process.argv.filter((arg) => arg.startsWith("src/content/guides/") || arg.startsWith("src/content/guide-data/"));
  if (explicit.length) return explicit;
  if (!base) throw new Error("Pass --base <sha/ref> or explicit guide file paths");
  return execFileSync("git", ["diff", "--no-renames", "--name-only", base, "HEAD"], { encoding: "utf8" })
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

function parseArgs() {
  const index = process.argv.indexOf("--base");
  return { base: index >= 0 ? process.argv[index + 1] : process.env.GUIDE_BASE_SHA };
}

export async function runGate(files, root = ROOT, base) {
  const changedGuides = files.filter(isGuidePath);
  if (changedGuides.length === 0) {
    console.log("Guide completion gate: no guide content changed.");
    return 0;
  }

  const failures = [];
  for (const file of changedGuides) {
    const slug = slugFromGuidePath(file);
    const recordPath = path.join(root, "data", "guide-quality", `${slug}.json`);
    const guidePath = path.join(root, file);
    if (base && !fs.existsSync(recordPath) &&
        !files.includes("data/guide-quality/" + slug + ".json") &&
        ((file.endsWith(".md") && !fs.existsSync(path.join(root, "src/content/guide-data", slug + ".json"))) ||
         (file.endsWith(".json") && !fs.existsSync(path.join(root, "src/content/guides", slug + ".md"))))) {
      try {
        const count = await checkPhotoAdditions({root, file, base, files});
        console.log(file + ": " + count + " verified photo inserts, no guide completion credit.");
      } catch (error) {
        failures.push(file + ": photo-only check failed: " + error.message);
      }
      continue;
    }
    if (!fs.existsSync(recordPath)) {
      failures.push(`${file}: missing ${path.relative(root, recordPath)}`);
      continue;
    }
    if (!file.endsWith(".json")) {
      failures.push(`${file}: completion gate currently requires guides-as-data JSON; keep this acceptance criterion open`);
      continue;
    }
    const record = JSON.parse(fs.readFileSync(recordPath, "utf8"));
    const guide = JSON.parse(fs.readFileSync(guidePath, "utf8"));
    if (!READY_STATES.has(record.status)) failures.push(`${file}: benchmark status is ${record.status}; changed guides require review_ready or live_verified`);
    for (const error of auditGuideRecord(record, guide, { slug })) failures.push(`${file}: ${error}`);
  }

  if (failures.length) {
    console.error("Guide completion gate failed:\n- " + failures.join("\n- "));
    return 1;
  }
  console.log(`Guide change checks passed for ${changedGuides.length} changed guide(s).`);
  return 0;
}

const invokedDirectly = process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1]);
if (invokedDirectly) {
  try {
    const { base } = parseArgs();
    process.exitCode = await runGate(changedFiles(base), ROOT, base);
  } catch (error) {
    console.error(`Guide completion gate error: ${error.message}`);
    process.exitCode = 1;
  }
}
