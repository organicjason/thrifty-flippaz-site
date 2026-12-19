import assert from "node:assert/strict";
import test from "node:test";
import { automaticLiveProof, systemStatus } from "./guide_system_gate.mjs";

function proof(slug, runId) {
  const destination = `https://thriftyflippaz.com/guides/${slug}/`;
  const stages = Object.fromEntries(["research","revision","photos","screenshots","independentReview"].map(stage =>
    [stage, {result:"pass", runId, checkedAt:"2026-12-10T10:00Z", artifact:stage + ".json"}]));
  return {guideSlug:slug, productionUrl:destination, exactQuery:"date denim", status:"live_verified",
    pipeline:{mode:"automatic", manualSteps:0, stages},
    repeatRun:{result:"pass", runId:"999", checkedAt:"2026-12-18T12:00Z", destination, revision:"a".repeat(40), guideSha256:"a".repeat(64),
      build:{event:"schedule",runId,prNumber:8,artifactId:10,branch:`deepseek/guide-${slug}-${runId}`,
        sha:"b".repeat(40),mergeSha:"c".repeat(40),mergedAt:"2026-12-10T12:00Z"},
      metrics:{startDate:"2026-12-12",endDate:"2026-12-15",exactQuery:"date denim",keys:["date denim",destination],
        clicks:0,impressions:3,ctr:0,averagePosition:25}}};
}

test("only distinct guides and distinct scheduled builds advance the count", () => {
  const first = proof("one","101");
  assert.equal(systemStatus([first,first]).remaining,1);
  assert.equal(systemStatus([first,proof("two","101")]).remaining,1);
  assert.equal(systemStatus([first,proof("two","102")]).certified,true);
});

test("incomplete evidence fails closed and can be rechecked after recovery", () => {
  for (const mutate of [
    r => {delete r.repeatRun.guideSha256}, r => {r.repeatRun.guideSha256 = "wrong"},
    r => {delete r.repeatRun.metrics}, r => {delete r.repeatRun.build}, r => {r.repeatRun.destination += "wrong"},
    r => {r.repeatRun.revision = ""}, r => {r.repeatRun.build.event = "workflow_dispatch"},
    r => {r.repeatRun.build.branch += "-wrong"}, r => {r.repeatRun.metrics.keys[1] += "wrong"},
    r => {r.repeatRun.metrics.averagePosition = null}, r => {r.repeatRun.metrics.startDate = "2026-12-09"},
    r => {r.pipeline.manualSteps = 1}, r => {r.pipeline.stages.photos.runId = "103"},
    r => {delete r.pipeline.stages.independentReview.artifact}
  ]) {
    const original = proof("denim","101"), broken = structuredClone(original);
    mutate(broken);
    assert.equal(automaticLiveProof(broken),false);
    assert.equal(automaticLiveProof(original),true);
  }
});
