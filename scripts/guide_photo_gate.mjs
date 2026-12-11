#!/usr/bin/env node

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export function photoBlockers(record, guide) {
  const blockers = [];
  const used = new Set();
  if (!record.sectionRequirements?.length || !guide.checks?.length) blockers.push("empty photo plan or guide");
  for (const check of guide.checks ?? []) {
    if (record.sectionRequirements?.filter(s => s.title === check.title).length !== 1)
      blockers.push("missing or duplicate plan for " + check.title);
  }
  for (const section of record.sectionRequirements ?? []) {
    const check = guide.checks?.find((item) => item.title === section.title);
    if (!check) { blockers.push(`missing guide section: ${section.title}`); continue; }
    const figures = Array.isArray(check.figures) ? check.figures : [];
    if (![1,2].includes(section.requiredPhotos) || figures.length !== section.requiredPhotos ||
        section.comparisonRequired !== (section.requiredPhotos === 2)) {
      blockers.push(`${section.title}: ${figures.length}/${section.requiredPhotos} photos`);
      continue;
    }
    if (section.comparisonRequired) {
      const tags = figures.slice(0, section.requiredPhotos).map((item) => item.tag).sort().join(",");
      if (tags !== "Later,Older" && tags !== "Fake,Real") {
        blockers.push(`${section.title}: comparison is not tagged Older/Later or Real/Fake`);
      }
    }
    for (const figure of figures.slice(0, section.requiredPhotos)) {
      if (used.has(figure.src)) blockers.push(section.title + ": repeated photo");
      used.add(figure.src);
      if (!/^(?:cc0|public domain|pd|pdm|cc by(?:-sa)?)(?: \d(?:\.\d)?)?$/i.test(figure.credit?.license ?? ""))
        blockers.push(section.title + ": unsupported license");
      if (!figure.src || !figure.alt || !figure.caption || !figure.credit?.license || !figure.credit?.url) {
        blockers.push(`${section.title}: photo lacks src, alt, caption, or license receipt`);
      }
    }
  }
  return [...new Set(blockers)];
}

export function run(argv = process.argv.slice(2), root = process.cwd()) {
  const index = argv.indexOf("--slug");
  const slug = index >= 0 ? argv[index + 1] : argv[0];
  if (!slug) throw new Error("--slug is required");
  const record = JSON.parse(fs.readFileSync(path.join(root, "data/guide-quality", `${slug}.json`), "utf8"));
  const guide = JSON.parse(fs.readFileSync(path.join(root, "src/content/guide-data", `${slug}.json`), "utf8"));
  const blockers = photoBlockers(record, guide);
  if (blockers.length) { console.error(blockers.join("\n")); return 2; }
  console.log(`Guide photo gate passed: ${slug}`);
  return 0;
}

const invokedDirectly = process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1]);
if (invokedDirectly) {
  try { process.exitCode = run(); } catch (error) { console.error(error.message); process.exitCode = 1; }
}
