import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { benchmarkBlockers, buildGuideImprovementBrief, run } from "./guide_improve.mjs";

const guide = {
  slug: "example-guide",
  checks: [
    { title: "Read the label", figures: [{ src: "/label.webp" }] },
    { title: "Compare the stitching", figures: [] }
  ]
};

const result = (rank) => ({
  rank,
  title: `Result ${rank}`,
  url: `https://example.com/${rank}`,
  observedDate: "2026-12-11",
  searchIntentMatch: "Exact",
  firstScreenAnswer: "Direct answer",
  requiredSections: ["Label", "Construction"],
  decisionMethod: "Comparison table",
  evidence: ["Dated specimen"],
  visualInstruction: ["Readable label photo"],
  failureModes: ["Reissue"],
  freshness: "Reviewed 2026",
  usability: "Scannable on mobile",
  commercialPressure: "One end CTA",
  strengths: ["Clear comparison"],
  requirements: ["Show the label"],
  weaknesses: ["No worked example"]
});

const record = {
  guideSlug: "example-guide",
  exactQuery: "how to identify example",
  searchIntent: "Identify an item from visible clues",
  searcherQuestion: "How do I identify this example?",
  readerCan: "Reach the narrowest supported identification and know what to photograph next.",
  productionUrl: "https://thriftyflippaz.com/guides/example-guide/",
  productionRevision: "abc123",
  searchConsoleBaseline: {
    startDate: "2026-12-01",
    endDate: "2026-12-07",
    searchType: "Web",
    clicks: 1,
    impressions: 10,
    ctr: 10,
    averagePosition: 12.4
  },
  topOrganicResults: [1, 2, 3].map(result),
  competitorRequirements: [
    { id: "R1", requirement: "Show the label", sourceRanks: [1, 2], acceptance: "Readable label photo beside the decoder", status: "open", evidence: "" }
  ],
  sectionRequirements: [
    { title: "Read the label", requiredPhotos: 1, comparisonRequired: false, acceptance: "Label remains readable at 390 px",
      photoTargets: [{ query: "example label close up", description: "Readable example label" }] },
    { title: "Compare the stitching", requiredPhotos: 2, comparisonRequired: true, acceptance: "Older and later stitching appear side by side",
      photoTargets: [
        { tag: "Older", query: "vintage example stitching", description: "Older stitching construction" },
        { tag: "Later", query: "modern example stitching", description: "Later stitching construction" }
      ] }
  ]
};

test("complete benchmark compiles a revision packet", () => {
  assert.deepEqual(benchmarkBlockers(record, guide), []);
  const packet = buildGuideImprovementBrief(record, guide);
  assert.equal(packet.phase, "revision");
  assert.match(packet.markdown, /Edit only `src\/content\/guide-data\/example-guide\.json`/);
  assert.match(packet.markdown, /Compare the stitching.*0\/2 required photos/);
  assert.match(packet.markdown, /Independent review—not the writer/);
});

test("missing Search Console and rank evidence stops before drafting", () => {
  const incomplete = structuredClone(record);
  incomplete.searchConsoleBaseline.averagePosition = null;
  incomplete.topOrganicResults[2].visualInstruction = [];
  const packet = buildGuideImprovementBrief(incomplete, guide);
  assert.equal(packet.phase, "research");
  assert.match(packet.markdown, /Do not spend a model job/);
  assert.match(packet.markdown, /Search Console averagePosition is missing/);
  assert.match(packet.markdown, /rank 3 visualInstruction is missing/);
});

test("every guide check needs a section-level photo requirement", () => {
  const incomplete = structuredClone(record);
  incomplete.sectionRequirements.pop();
  assert.ok(benchmarkBlockers(incomplete, guide).includes("section requirement is missing for: Compare the stitching"));
});

test("automatic photo targets must be complete and paired", () => {
  const incomplete = structuredClone(record);
  incomplete.sectionRequirements[1].photoTargets[1].tag = "Older";
  const errors = benchmarkBlockers(incomplete, guide);
  assert.ok(errors.some((error) => error.includes("Older/Later or Real/Fake")));
});

test("CLI refuses a paid-worker-ready packet when research is incomplete", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "guide-improve-"));
  fs.mkdirSync(path.join(root, "src/content/guide-data"), { recursive: true });
  fs.mkdirSync(path.join(root, "data/guide-quality"), { recursive: true });
  fs.writeFileSync(path.join(root, "src/content/guide-data/example-guide.json"), JSON.stringify(guide));
  const incomplete = structuredClone(record);
  incomplete.topOrganicResults = [];
  fs.writeFileSync(path.join(root, "data/guide-quality/example-guide.json"), JSON.stringify(incomplete));
  const output = path.join(root, "task.md");
  assert.equal(run(["--slug", "example-guide", "--out", output, "--require-revision-ready"], root), 2);
  assert.match(fs.readFileSync(output, "utf8"), /Phase:\*\* research/);
});
