#!/usr/bin/env node

import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

function isoDay(date) { return date.toISOString().slice(0, 10); }

export function baselineWindow(now = new Date()) {
  const end = new Date(now);
  end.setUTCDate(end.getUTCDate() - 3);
  const start = new Date(end);
  start.setUTCDate(start.getUTCDate() - 27);
  return { startDate: isoDay(start), endDate: isoDay(end) };
}

function seedRecord(guide, revision, now) {
  const dates = baselineWindow(now);
  return {
    schemaVersion: 1,
    guideSlug: guide.slug,
    status: "draft",
    exactQuery: "",
    searchIntent: "",
    searcherQuestion: "",
    readerCan: "",
    productionUrl: `https://thriftyflippaz.com/guides/${guide.slug}/`,
    productionRevision: revision,
    searchConsoleBaseline: { ...dates, searchType: "Web", clicks: null, impressions: null, ctr: null, averagePosition: null, evidence: "" },
    topOrganicResults: [], competitorRequirements: [], sectionRequirements: [], measurableAdvantage: "",
    copyReview: { reviewer: "", reviewedAt: "", result: "open" },
    screenshots: { mobile390: "", desktop1280: "" },
    pipeline: { mode: "automatic", manualSteps: 0, stages: {} },
    openItems: ["Automatic research has not run yet."]
  };
}

export function selectGuide(root, options = {}) {
  const skip = new Set(options.skip ?? []);
  const guideDir = path.join(root, "src", "content", "guide-data");
  const qualityDir = path.join(root, "data", "guide-quality");
  const guides = fs.readdirSync(guideDir).filter((name) => name.endsWith(".json")).sort()
    .map((name) => JSON.parse(fs.readFileSync(path.join(guideDir, name), "utf8")));
  const existing = new Map(fs.readdirSync(qualityDir).filter((name) => name.endsWith(".json") && name !== "system.json")
    .map((name) => {
      const record = JSON.parse(fs.readFileSync(path.join(qualityDir, name), "utf8"));
      return [record.guideSlug, record];
    }));
  const available = guides.filter(g => !skip.has(g.slug) && g.checks?.length !== 0);
  const drafts = available.filter(g => existing.get(g.slug)?.status === "draft");
  const freshGuides = available.filter(g => !existing.has(g.slug));
  // Alternate a draft retry with a different unclaimed page, deterministically
  // across workers on the same UTC date. Manual selection still prefers drafts.
  const day = options.rotate ? Math.floor((options.now ?? new Date()).getTime()/86400000) : 0;
  const cycle = drafts.length && freshGuides.length ? Math.floor(day/2) : day;
  if (drafts.length && (!freshGuides.length || day%2 === 0))
    return { slug: drafts[cycle%drafts.length].slug, created:false };
  const fresh = freshGuides[cycle%freshGuides.length];
  if (!fresh) return null;
  if (options.peek) return { slug: fresh.slug, created: false };
  const revision = options.revision ?? execFileSync("git", ["rev-parse", "HEAD"], { cwd: root, encoding: "utf8" }).trim();
  fs.writeFileSync(path.join(qualityDir, `${fresh.slug}.json`), JSON.stringify(seedRecord(fresh, revision, options.now ?? new Date()), null, 2) + "\n");
  return { slug: fresh.slug, created: true };
}

function parse(argv) {
  const value = (name) => { const i = argv.indexOf(name); return i >= 0 ? argv[i + 1] : undefined; };
  return { rotate: argv.includes("--rotate"), peek: argv.includes("--peek"), skip: (value("--skip") ?? "").split(",").map((item) => item.trim()).filter(Boolean) };
}

const invokedDirectly = process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1]);
if (invokedDirectly) {
  try {
    const result = selectGuide(process.cwd(), parse(process.argv.slice(2)));
    if (!result) { console.log("No unfinished guide is available."); process.exitCode = 3; }
    else console.log(JSON.stringify(result));
  } catch (error) { console.error(`Guide selection error: ${error.message}`); process.exitCode = 1; }
}
