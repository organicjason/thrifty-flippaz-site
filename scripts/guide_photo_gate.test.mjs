import assert from "node:assert/strict";
import test from "node:test";
import { photoBlockers } from "./guide_photo_gate.mjs";

const figure = (tag) => ({
  tag, src: "/photo.webp", alt: "Readable label", caption: "Compare this label",
  credit: { license: "CC BY", url: "https://example.com/photo" }
});

test("passes a complete licensed comparison", () => {
  const record = { sectionRequirements: [{ title: "Label", requiredPhotos: 2, comparisonRequired: true }] };
  const guide = { checks: [{ title: "Label", figures: [figure("Older"), figure("Later")] }] };
  assert.deepEqual(photoBlockers(record, guide), []);
});

test("blocks missing, untagged, and unlicensed photos", () => {
  const record = { sectionRequirements: [{ title: "Label", requiredPhotos: 2, comparisonRequired: true }] };
  const guide = { checks: [{ title: "Label", figures: [figure("Older"), { ...figure("Older"), credit: {} }] }] };
  const errors = photoBlockers(record, guide);
  assert.ok(errors.some((error) => error.includes("not tagged")));
  assert.ok(errors.some((error) => error.includes("license receipt")));
});
