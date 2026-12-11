#!/usr/bin/env node

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = process.cwd();
const REQUIRED_RESULT_FIELDS = [
  "title",
  "url",
  "observedDate",
  "searchIntentMatch",
  "firstScreenAnswer",
  "decisionMethod",
  "freshness",
  "usability",
  "commercialPressure"
];
const REQUIRED_RESULT_LISTS = [
  "requiredSections",
  "evidence",
  "visualInstruction",
  "failureModes",
  "strengths",
  "requirements",
  "weaknesses"
];

function hasText(value) {
  return typeof value === "string" && value.trim().length > 0;
}

function hasList(value) {
  return Array.isArray(value) && value.some(hasText);
}

function quote(value) {
  return hasText(value) ? value.trim() : "[missing]";
}

function bulletList(values) {
  return (Array.isArray(values) ? values : []).map((value) => `  - ${value}`).join("\n") || "  - [missing]";
}

export function benchmarkBlockers(record, guide) {
  const blockers = [];
  const need = (condition, message) => {
    if (!condition) blockers.push(message);
  };

  need(record && typeof record === "object", "benchmark record is missing");
  if (!record || typeof record !== "object") return blockers;
  need(hasText(record.exactQuery), "exactQuery is missing");
  need(hasText(record.searchIntent), "searchIntent is missing");
  need(hasText(record.searcherQuestion), "searcherQuestion is missing");
  need(hasText(record.readerCan), "readerCan is missing");
  need(hasText(record.productionUrl), "productionUrl is missing");
  need(hasText(record.productionRevision), "productionRevision is missing");

  const baseline = record.searchConsoleBaseline ?? {};
  for (const field of ["startDate", "endDate", "searchType"]) {
    need(hasText(baseline[field]), `Search Console ${field} is missing`);
  }
  for (const field of ["clicks", "impressions", "ctr", "averagePosition"]) {
    need(typeof baseline[field] === "number" && Number.isFinite(baseline[field]), `Search Console ${field} is missing`);
  }

  const results = Array.isArray(record.topOrganicResults) ? record.topOrganicResults : [];
  need(results.length === 3 && results.map((result) => result.rank).sort().join(",") === "1,2,3", "opened topOrganicResults must contain ranks 1, 2, and 3");
  for (const result of results) {
    for (const field of REQUIRED_RESULT_FIELDS) {
      need(hasText(result[field]), `rank ${result.rank ?? "?"} ${field} is missing`);
    }
    for (const field of REQUIRED_RESULT_LISTS) {
      need(hasList(result[field]), `rank ${result.rank ?? "?"} ${field} is missing`);
    }
  }

  const requirements = Array.isArray(record.competitorRequirements) ? record.competitorRequirements : [];
  need(requirements.length > 0, "competitorRequirements are missing");
  for (const requirement of requirements) {
    need(hasText(requirement.id), "a competitor requirement is missing id");
    need(hasText(requirement.requirement), `requirement ${requirement.id ?? "?"} is missing requirement text`);
    need(Array.isArray(requirement.sourceRanks) && requirement.sourceRanks.length > 0, `requirement ${requirement.id ?? "?"} is missing sourceRanks`);
    need(hasText(requirement.acceptance), `requirement ${requirement.id ?? "?"} is missing measurable acceptance`);
  }

  const checks = Array.isArray(guide?.checks) ? guide.checks : [];
  need(checks.length > 0, "guide checks are missing");
  const sectionRequirements = Array.isArray(record.sectionRequirements) ? record.sectionRequirements : [];
  for (const check of checks) {
    const section = sectionRequirements.find((item) => item.title === check.title);
    need(Boolean(section), `section requirement is missing for: ${check.title}`);
    if (!section) continue;
    need(Number.isInteger(section.requiredPhotos) && section.requiredPhotos >= 1 && section.requiredPhotos <= 2, `section ${check.title} requiredPhotos must be 1 or 2`);
    need(typeof section.comparisonRequired === "boolean", `section ${check.title} comparisonRequired must be true or false`);
    need(hasText(section.acceptance), `section ${check.title} is missing photo acceptance`);
    const targets = Array.isArray(section.photoTargets) ? section.photoTargets : [];
    need(targets.length === section.requiredPhotos, `section ${check.title} needs one automatic photo target per required photo`);
    for (const target of targets) {
      need(hasText(target.query), `section ${check.title} has a photo target without a search query`);
      need(hasText(target.description), `section ${check.title} has a photo target without a visual description`);
    }
    if (section.comparisonRequired && targets.length === 2) {
      const tags = targets.map((target) => target.tag).sort().join(",");
      need(tags === "Later,Older" || tags === "Fake,Real", `section ${check.title} comparison targets must be Older/Later or Real/Fake`);
    }
  }

  return [...new Set(blockers)];
}

export function buildGuideImprovementBrief(record, guide) {
  const blockers = benchmarkBlockers(record, guide);
  const slug = guide?.slug ?? record?.guideSlug ?? "unknown-guide";
  const lines = [
    `# Guide improvement packet: ${slug}`,
    "",
    `**Phase:** ${blockers.length ? "research" : "revision"}`,
    `**Authoritative guide file:** \`src/content/guide-data/${slug}.json\``,
    `**Benchmark record:** \`data/guide-quality/${slug}.json\``,
    ""
  ];

  if (blockers.length) {
    lines.push(
      "## Stop before drafting",
      "",
      "The evidence needed to revise this guide is incomplete. Do not spend a model job or rewrite the guide yet.",
      "",
      ...blockers.map((blocker) => `- ${blocker}`),
      "",
      "## Exact next action",
      "",
      "Fill only the missing benchmark fields with evidence from the exact Search Console page-query pair and opened current organic results 1–3. Keep the guide and its status unchanged until this packet reports Phase: revision.",
      ""
    );
    return { phase: "research", blockers, markdown: lines.join("\n") };
  }

  const baseline = record.searchConsoleBaseline;
  lines.push(
    "## Reader and search target",
    "",
    `- Exact query: **${record.exactQuery}**`,
    `- Search intent: ${record.searchIntent}`,
    `- Reader asks: ${record.searcherQuestion}`,
    `- Successful reader can: ${record.readerCan}`,
    `- Baseline (${baseline.startDate}–${baseline.endDate}, ${baseline.searchType}): ${baseline.clicks} clicks / ${baseline.impressions} impressions / ${baseline.ctr}% CTR / position ${baseline.averagePosition}`,
    `- Production page: ${record.productionUrl}`,
    `- Production revision: \`${record.productionRevision}\``,
    "",
    "## Opened top-three benchmark",
    ""
  );

  for (const result of [...record.topOrganicResults].sort((a, b) => a.rank - b.rank)) {
    lines.push(
      `### Rank ${result.rank}: ${result.title}`,
      "",
      `- URL: ${result.url}`,
      `- Observed: ${result.observedDate}`,
      `- Intent match: ${result.searchIntentMatch}`,
      `- First-screen answer: ${result.firstScreenAnswer}`,
      `- Decision method: ${result.decisionMethod}`,
      `- Freshness: ${result.freshness}`,
      `- Usability: ${result.usability}`,
      `- Commercial pressure: ${result.commercialPressure}`,
      "- Required sections:", bulletList(result.requiredSections),
      "- Evidence:", bulletList(result.evidence),
      "- Visual instruction:", bulletList(result.visualInstruction),
      "- Failure modes:", bulletList(result.failureModes),
      "- Strengths:", bulletList(result.strengths),
      "- Requirements to match:", bulletList(result.requirements),
      "- Weaknesses to beat:", bulletList(result.weaknesses),
      ""
    );
  }

  lines.push("## Required guide changes", "");
  for (const requirement of record.competitorRequirements) {
    lines.push(
      `### ${requirement.id}: ${requirement.requirement}`,
      `- Source ranks: ${requirement.sourceRanks.join(", ")}`,
      `- Acceptance: ${requirement.acceptance}`,
      `- Current status: ${requirement.status ?? "open"}`,
      `- Existing evidence: ${quote(requirement.evidence)}`,
      ""
    );
  }

  lines.push("## Photo and comparison work", "");
  for (const check of guide.checks) {
    const section = record.sectionRequirements.find((item) => item.title === check.title);
    const current = Array.isArray(check.figures) ? check.figures.length : 0;
    lines.push(
      `- **${check.title}:** ${current}/${section.requiredPhotos} required photos now; comparison ${section.comparisonRequired ? "required" : "not required"}. Pass when: ${section.acceptance}`
    );
  }

  lines.push(
    "",
    "## Worker instructions",
    "",
    `1. Edit only \`src/content/guide-data/${slug}.json\`. The template owns layout; do not add Markdown or HTML.`,
    "2. Preserve supported facts and useful behavior. Add no date, value, authenticity, manufacturing, ownership, or condition claim without a named source in the guide.",
    "3. Put the direct answer first. Every check must tell the reader exactly where to look, what visible detail to read, what it supports, and what independent clue confirms it.",
    "4. Meet every benchmark requirement above. Do not copy competitor wording.",
    "5. Every check needs its required readable, rights-cleared photo beside the text it proves. Appearance-dependent distinctions need two tagged figures with a useful contrast.",
    "6. Captions state what to notice and what the detail supports. A hero image never satisfies a detail-photo requirement.",
    "7. Resolve exceptions in the same row; distinguish clue, corroboration, and proof; give one practical next step for every unresolved result.",
    "8. Keep one restrained end-of-guide CTA supplied by the site. Do not add a sales pitch inside the educational answer.",
    "9. Leave the benchmark status open. Independent review—not the writer—changes it to review_ready.",
    "",
    "## Acceptance after the worker finishes",
    "",
    "- `npm run guide:check` passes.",
    "- `npm run guide:completion:test` passes.",
    "- Every competitor requirement has evidence on the rendered guide.",
    "- Every check meets its photo/comparison requirement at 390 px.",
    "- Independent copy review passes with no generic AI filler, broken sentences, repeated pitches, or unsupported certainty.",
    "- 390 px and 1280 px screenshots are recorded.",
    "- The guide remains Partial until the completion gate and later live repeat check pass.",
    ""
  );

  return { phase: "revision", blockers: [], markdown: lines.join("\n") };
}

function parseArgs(argv) {
  const take = (name) => {
    const index = argv.indexOf(name);
    return index >= 0 ? argv[index + 1] : undefined;
  };
  return {
    slug: take("--slug") ?? argv.find((arg) => !arg.startsWith("--")),
    output: take("--out"),
    requireRevisionReady: argv.includes("--require-revision-ready")
  };
}

export function run(argv = process.argv.slice(2), root = ROOT) {
  const args = parseArgs(argv);
  if (!hasText(args.slug)) throw new Error("Pass --slug <guide-slug>");
  const guidePath = path.join(root, "src", "content", "guide-data", `${args.slug}.json`);
  const recordPath = path.join(root, "data", "guide-quality", `${args.slug}.json`);
  if (!fs.existsSync(guidePath)) throw new Error(`Missing guide: ${path.relative(root, guidePath)}`);
  if (!fs.existsSync(recordPath)) throw new Error(`Missing benchmark record: ${path.relative(root, recordPath)}`);
  const guide = JSON.parse(fs.readFileSync(guidePath, "utf8"));
  const record = JSON.parse(fs.readFileSync(recordPath, "utf8"));
  const packet = buildGuideImprovementBrief(record, guide);
  if (args.output) fs.writeFileSync(path.resolve(root, args.output), packet.markdown);
  else process.stdout.write(packet.markdown);
  if (args.requireRevisionReady && packet.phase !== "revision") return 2;
  return 0;
}

const invokedDirectly = process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1]);
if (invokedDirectly) {
  try {
    process.exitCode = run();
  } catch (error) {
    console.error(`Guide improvement error: ${error.message}`);
    process.exitCode = 1;
  }
}
