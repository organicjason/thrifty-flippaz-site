import { addedPhotos, checkPhotoAdditions } from "./guide_photo_additions.mjs";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import assert from "node:assert/strict";
import test from "node:test";
import { auditGuideRecord } from "./guide_completion_gate.mjs";

const guide = {
  slug: "example-guide",
  checks: [
    { title: "Label", figures: [{ src: "/label.webp" }] },
    { title: "Stitching", figures: [{ src: "/stitching.webp" }] }
  ],
  sources: [{ title: "A" }, { title: "B" }, { title: "C" }]
};

const organicResult = (rank) => ({
  rank,
  title: `Result ${rank}`,
  url: `https://example.com/${rank}`,
  observedDate: "2026-12-11",
  searchIntentMatch: "Exact",
  firstScreenAnswer: "Direct answer",
  requiredSections: ["Label", "Stitching"],
  decisionMethod: "Comparison table",
  evidence: ["Dated specimen"],
  visualInstruction: ["Readable detail photo"],
  failureModes: ["Reissue"],
  freshness: "Reviewed 2026",
  usability: "Mobile-scannable",
  commercialPressure: "One end CTA",
  strengths: ["Clear examples"],
  requirements: ["Show visible evidence"],
  weaknesses: ["No worked example"]
});

const record = {
  schemaVersion: 1,
  guideSlug: "example-guide",
  status: "review_ready",
  exactQuery: "how to identify example",
  searchIntent: "Identify an item",
  searcherQuestion: "How do I identify this example?",
  readerCan: "Reach the narrowest supported result and know what to photograph next.",
  productionUrl: "https://thriftyflippaz.com/guides/example-guide/",
  productionRevision: "abc123",
  searchConsoleBaseline: { startDate: "2026-12-01", endDate: "2026-12-07", searchType: "Web", clicks: 1, impressions: 10, ctr: 10, averagePosition: 12.4 },
  topOrganicResults: [1, 2, 3].map(organicResult),
  competitorRequirements: [{ id: "R1", requirement: "Show evidence", sourceRanks: [1, 2], acceptance: "Readable example beside the explanation", status: "met", evidence: "Label section" }],
  sectionRequirements: [
    { title: "Label", requiredPhotos: 1, comparisonRequired: false, acceptance: "Label is readable at 390 px",
      photoTargets: [{ query: "example label", description: "Readable example label" }] },
    { title: "Stitching", requiredPhotos: 1, comparisonRequired: false, acceptance: "Stitching is readable at 390 px",
      photoTargets: [{ query: "example stitching", description: "Readable example stitching" }] }
  ],
  pipeline: {
    mode: "automatic",
    manualSteps: 0,
    stages: Object.fromEntries(["research", "revision", "photos", "screenshots", "independentReview"].map((stage) => [stage, { result: "pass", runId: `${stage}-123`, checkedAt: "2026-12-11" }]))
  },
  measurableAdvantage: "Two original comparison photos per identification point.",
  copyReview: { reviewer: "independent-review", reviewedAt: "2026-12-11", result: "pass" },
  screenshots: { mobile390: "https://github.com/example/mobile.png", desktop1280: "https://github.com/example/desktop.png" }
};

test("review-ready record passes when every proof is present", () => {
  assert.deepEqual(auditGuideRecord(record, guide), []);
});

test("missing section image and rank evidence fail", () => {
  const badGuide = structuredClone(guide);
  delete badGuide.checks[1].figures;
  const badRecord = structuredClone(record);
  badRecord.topOrganicResults = badRecord.topOrganicResults.slice(0, 2);
  const errors = auditGuideRecord(badRecord, badGuide);
  assert.ok(errors.some((error) => error.includes("ranks 1, 2, and 3")));
  assert.ok(errors.some((error) => error.includes("section has 0/1 required photos: Stitching")));
});

test("live verified requires a real repeat delivery", () => {
  const live = { ...structuredClone(record), status: "live_verified" };
  assert.ok(auditGuideRecord(live, guide).some((error) => error.includes("repeatRun")));
  live.repeatRun = { checkedAt: "2026-12-18", destination: "production guide URL", runId: "site-check-123", result: "pass" };
  assert.deepEqual(auditGuideRecord(live, guide), []);
});

test("draft preserves incomplete real evidence without inventing it", () => {
  const draft = { ...structuredClone(record), status: "draft" };
  draft.searchConsoleBaseline.averagePosition = null;
  draft.topOrganicResults = [];
  draft.competitorRequirements = [];
  draft.screenshots = { mobile390: "", desktop1280: "" };
  assert.deepEqual(auditGuideRecord(draft, guide), []);
});

test("review-ready rejects any manual or missing pipeline stage", () => {
  const manual = structuredClone(record);
  manual.pipeline.manualSteps = 1;
  assert.ok(auditGuideRecord(manual, guide).some((error) => error.includes("manualSteps 0")));
  const missing = structuredClone(record);
  delete missing.pipeline.stages.photos;
  assert.ok(auditGuideRecord(missing, guide).some((error) => error.includes("stage photos")));
});

const article = "---\nslug: coins\n---\n\nCheck the date.\n\nMore details.\n";
const block = '<figure class="tf-idfig"><img src="/assets/guide-photos/coins/r1-1A.webp" alt="Coin edge" width="320" height="200" loading="lazy" /><figcaption>Check this edge.<span class="tf-idfig__credit">Photo: <a href="https://commons.wikimedia.org/wiki/File:Coin.jpg" rel="noopener" target="_blank">Photographer</a>, Public domain, via Wikimedia Commons</span></figcaption></figure>';
const inserted = article.replace("More details.", block + "\n\nMore details.");

test("existing Markdown accepts a credited insert without changing the article", () => {
  assert.equal(addedPhotos(article, inserted, "coins").length, 1);
  const cc0 = inserted.replace("Public domain", '<a href="https://creativecommons.org/publicdomain/zero/1.0/deed.en" rel="license noopener" target="_blank">CC0</a>');
  assert.equal(addedPhotos(article, cc0, "coins").length, 1);
});

test("article, attribution, image and markup changes cannot use the photo path", () => {
  for (const bad of [
    inserted.replace("slug: coins", "slug: altered"), inserted.replace("Check the date.", "Changed."),
    inserted.replace("More details.", ""), inserted.replace("Coin edge", " "),
    inserted.replace("Check this edge.", "<script>bad()</script>"),
    inserted.replace("Photographer", ""), inserted.replace("Public domain", "CC BY-NC"),
    inserted.replace("commons.wikimedia.org", "example.org"), inserted.replace("/coins/", "/other/"),
    inserted.replace("r1-1A.webp", "../bad.webp"), inserted.replace(block, block+"\n\n"+block),
    inserted.replace("loading", 'onerror="bad()" loading'), article
  ]) assert.throws(() => addedPhotos(article, bad, "coins"));
  assert.throws(() => addedPhotos(inserted, article, "coins"));
});

test("verify the base revision and decode new assets before allowing photo additions", async t => {
  const {default: sharp} = await import("sharp");
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "guide-photos-"));
  t.after(() => fs.rmSync(root, {recursive:true, force:true}));
  const git = (...args) => execFileSync("git", ["-c","user.name=Test","-c","user.email=test@example.org",...args],{cwd:root});
  const file = "src/content/guides/coins.md", asset = "public/assets/guide-photos/coins/r1-1A.webp";
  const write = (p, data) => fs.writeFileSync(path.join(root,p),data);
  for (const p of [file,asset]) fs.mkdirSync(path.dirname(path.join(root,p)), {recursive:true});
  git("init","-q"); write(file, article); git("add","."); git("commit","-qm","base");
  const base = git("rev-parse","HEAD").toString().trim();
  const run = () => checkPhotoAdditions({root, file, base, files:[file,asset]});
  const pixels = await sharp({create:{width:320,height:200,channels:3,background:"white"}}).webp().toBuffer();
  write(asset,pixels); write(file,inserted); git("add","."); git("commit","-qm","add photo");
  assert.equal(await run(),1);
  write(file,inserted.replace('width="320"', 'width="321"'));
  await assert.rejects(run, /dimensions/);
  write(file,inserted); write(asset, "broken"); await assert.rejects(run);
  fs.unlinkSync(path.join(root, asset)); await assert.rejects(run);
});

test("added data figures preserve the entire article and require matched license and credit", async () => {
  const { addedDataPhotos } = await import("./guide_photo_additions.mjs");
  const original = {slug:"coins", checks:[{title:"Read the edge"},{title:"Find the date",figures:[]}]};
  const candidate = structuredClone(original);
  const image = {src:"/assets/guide-photos/coins/r1-1A.webp", alt:"Reeded edge", caption:"Inspect these ridges.",
    width:320, height:200, credit:{name:"Author",url:"https://commons.wikimedia.org/wiki/File:Edge.jpg",
      license:"CC BY-SA 4.0",licenseUrl:"https://creativecommons.org/licenses/by-sa/4.0/",via:"Wikimedia Commons"}};
  candidate.checks[0].figures = [image];
  const parse = (next, base = original) => addedDataPhotos(JSON.stringify(base),JSON.stringify(next),"coins");
  assert.equal(parse(candidate).length, 1);
  for (const change of [
    g => g.checks.reverse(), g => g.checks[0].title="Rewrite", g => g.extra=true,
    g => g.checks[0].figures[0].credit.license="CC BY-NC 4.0",
    g => g.checks[0].figures[0].credit.license="CC BY 4.0",
    g => g.checks[0].figures[0].tag="Real", g => g.checks[1].figures.push(image),
    g => g.checks[0].figures[0].src="/assets/guide-photos/other/r1-1A.webp"
  ]) {
    const altered = structuredClone(candidate);
    change(altered);
    assert.throws(() => parse(altered));
  }
  assert.throws(() => parse(original,candidate));
  const by = inserted.replace("Public domain", '<a href="https://creativecommons.org/licenses/by/4.0/" rel="license noopener" target="_blank">CC BY 4.0</a>');
  assert.equal(addedPhotos(article, by, "coins").length, 1);
  assert.throws(() => addedPhotos(article, by.replace("CC BY 4.0","CC BY-SA 4.0"), "coins"));
});
