import assert from "node:assert/strict";
import test from "node:test";
import { finalizeRecord } from "./guide_finalize.mjs";

test("never promotes incomplete automatic evidence", () => {
  const { record, errors } = finalizeRecord({ schemaVersion: 1, status: "draft", guideSlug: "x" }, { slug: "x" });
  assert.equal(record.status, "draft");
  assert.ok(errors.length > 0);
});
