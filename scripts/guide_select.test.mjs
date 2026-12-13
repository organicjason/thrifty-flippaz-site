import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { baselineWindow, selectGuide } from "./guide_select.mjs";

function fixture() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "guide-select-"));
  fs.mkdirSync(path.join(root, "src/content/guide-data"), { recursive: true });
  fs.mkdirSync(path.join(root, "data/guide-quality"), { recursive: true });
  for (const slug of ["a-guide", "b-guide"]) fs.writeFileSync(path.join(root, "src/content/guide-data", `${slug}.json`), JSON.stringify({ slug, title: slug }));
  return root;
}

test("uses a complete 28-day window ending three days ago", () => {
  assert.deepEqual(baselineWindow(new Date("2026-12-11T12:00:00Z")), { startDate: "2026-11-11", endDate: "2026-12-08" });
});

test("selects an unfinished record before creating the next one", () => {
  const root = fixture();
  fs.writeFileSync(path.join(root, "data/guide-quality/a-guide.json"), JSON.stringify({ guideSlug: "a-guide", status: "draft" }));
  assert.deepEqual(selectGuide(root, { revision: "abc" }), { slug: "a-guide", created: false });
  fs.writeFileSync(path.join(root, "data/guide-quality/a-guide.json"), JSON.stringify({ guideSlug: "a-guide", status: "review_ready" }));
  assert.equal(selectGuide(root, {revision:"abc"}).slug, "b-guide");
});

test("creates the next benchmark record automatically and respects active skips", () => {
  const root = fixture();
  const result = selectGuide(root, { revision: "abc", now: new Date("2026-12-11T12:00:00Z"), skip: ["a-guide"] });
  assert.deepEqual(result, { slug: "b-guide", created: true });
  const record = JSON.parse(fs.readFileSync(path.join(root, "data/guide-quality/b-guide.json")));
  assert.equal(record.pipeline.manualSteps, 0);
  assert.equal(record.exactQuery, "");
});

test("rotation revisits unfinished work without starving other pages or claiming a busy guide", () => {
  const root=fixture();
  fs.writeFileSync(path.join(root,"data/guide-quality/a-guide.json"),JSON.stringify({guideSlug:"a-guide",status:"draft"}));
  const pick=(day,skip=[])=>selectGuide(root,{rotate:true,peek:true,now:new Date(day*86400000),skip})?.slug;
  assert.equal(pick(0),"a-guide");
  assert.equal(pick(1),"b-guide");
  assert.equal(pick(1,["b-guide"]),"a-guide");
  assert.equal(pick(0,["a-guide","b-guide"]),undefined);
  assert.equal(fs.readdirSync(path.join(root,"data/guide-quality")).length,1);
});
