import { execFileSync } from "node:child_process";
import { writeFile } from "node:fs/promises";
import { collectGsc } from "./guide_research.mjs";
import { loadRecords, systemStatus } from "./guide_system_gate.mjs";

const origin = "https://thriftyflippaz.com";
const DAY = 86_400_000;
const day = (time) => new Date(time).toISOString().slice(0, 10);
const git = (...args) => execFileSync("git", args, { encoding: "utf8" }).trim();

async function readLive(url) {
  const response = await fetch(url, { redirect: "error", signal: AbortSignal.timeout(20_000), cache: "no-store" });
  if (!response.ok) throw new Error(`HTTP ${response.status} from ${url}`);
  return response.text();
}

async function liveRevision() {
  const revision = (await readLive(`${origin}/hosting-revision.txt?verification=${Date.now()}`)).trim();
  if (!/^[a-f0-9]{40}$/.test(revision)) throw new Error("Invalid live hosting revision");
  return revision;
}

const revision = await liveRevision();
git("merge-base", "--is-ancestor", revision, "HEAD");
const checkedAt = new Date().toISOString();
const endDate = day(Date.parse(checkedAt) - 3 * DAY);
const runId = process.env.GITHUB_RUN_ID;
if (!runId) throw new Error("Verification requires a GitHub Actions run ID");
const outcomes = [];
const verified = [];
for (const record of loadRecords().filter(({ status }) => status === "review_ready" || status === "live_verified")) {
  try {
    const slug = record.guideSlug;
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug) || !record.exactQuery) throw new Error("Invalid guide or missing query");
    const destination = `${origin}/guides/${slug}/`;
    if (record.productionUrl !== destination) throw new Error("Guide destination does not match canonical path");
    const guide = `src/content/guide-data/${slug}.json`;
    const benchmark = `data/guide-quality/${slug}.json`;
    if (git("diff", "--name-only", revision, "HEAD", "--", guide, benchmark)) throw new Error("Latest guide and benchmark have not deployed");
    const html = await readLive(destination);
    if (!html.includes(destination) || !/<h1\b/i.test(html)) throw new Error("Live response does not identify the canonical guide");
    const mergedAt = Date.parse(git("log", "-1", "--first-parent", "--format=%cI", revision, "--", guide));
    if (!Number.isFinite(mergedAt)) throw new Error("Guide deployment history unavailable");
    const startDate = day(mergedAt + 2 * DAY);
    if (startDate > endDate) throw new Error("Waiting for a complete post-merge Search Console day");
    const metrics = await collectGsc({
      ...record,
      searchConsoleBaseline: { ...record.searchConsoleBaseline, startDate, endDate }
    }, process.env, fetch);
    const repeatRun = { result: "pass", checkedAt, runId, destination, revision, metrics };
    verified.push({ ...record, status: "live_verified", repeatRun });
    outcomes.push({ slug, ...repeatRun });
  } catch (error) {
    outcomes.push({ slug: record.guideSlug, result: "pending", reason: error.message });
  }
}
if (await liveRevision() !== revision) throw new Error("Hosting revision changed during verification");
const status = systemStatus(verified);
await writeFile("guide-live-verification.json", JSON.stringify({ revision, runId, checkedAt, status, outcomes }, null, 2) + "\n");
console.log(JSON.stringify(status));
if (!status.certified) process.exitCode = 1;
