#!/usr/bin/env node

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { auditGuideRecord } from "./guide_completion_gate.mjs";

export function finalizeRecord(record, guide) {
  const candidate = { ...structuredClone(record), status: "review_ready" };
  const errors = auditGuideRecord(candidate, guide);
  if (errors.length) return { record, errors };
  candidate.openItems = [];
  return { record: candidate, errors: [] };
}

export function run(argv = process.argv.slice(2), root = process.cwd()) {
  const index = argv.indexOf("--slug");
  const slug = index >= 0 ? argv[index + 1] : argv[0];
  if (!slug) throw new Error("--slug is required");
  const recordPath = path.join(root, "data/guide-quality", `${slug}.json`);
  const guidePath = path.join(root, "src/content/guide-data", `${slug}.json`);
  const current = JSON.parse(fs.readFileSync(recordPath, "utf8"));
  const guide = JSON.parse(fs.readFileSync(guidePath, "utf8"));
  const result = finalizeRecord(current, guide);
  if (result.errors.length) {
    console.error("Guide remains draft:\n- " + result.errors.join("\n- "));
    return 2;
  }
  fs.writeFileSync(recordPath, JSON.stringify(result.record, null, 2) + "\n");
  console.log(`Guide is review_ready: ${slug}`);
  return 0;
}

const invokedDirectly = process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1]);
if (invokedDirectly) {
  try { process.exitCode = run(); } catch (error) { console.error(error.message); process.exitCode = 1; }
}
