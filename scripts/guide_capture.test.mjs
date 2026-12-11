import assert from "node:assert/strict";
import path from "node:path";
import test from "node:test";
import { recordScreenshotEvidence, screenshotPaths } from "./guide_capture.mjs";

test("uses stable repository screenshot paths", () => {
  const paths = screenshotPaths("example-guide", "/repo");
  assert.equal(paths.mobile390, path.join("/repo", "data/guide-quality/screenshots/example-guide-390.png"));
  assert.equal(paths.desktop1280, path.join("/repo", "data/guide-quality/screenshots/example-guide-1280.png"));
});

test("records both required responsive receipts without approving the guide", () => {
  const record = { status: "draft", screenshots: {} };
  const updated = recordScreenshotEvidence(record, "example-guide");
  assert.equal(updated.status, "draft");
  assert.equal(updated.screenshots.mobile390, "data/guide-quality/screenshots/example-guide-390.png");
  assert.equal(updated.screenshots.desktop1280, "data/guide-quality/screenshots/example-guide-1280.png");
});
