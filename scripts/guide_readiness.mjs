import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { pathToFileURL } from "node:url";
import { selectGuide } from "./guide_select.mjs";
import { collectGsc, configuredGscProvider } from "./guide_research.mjs";

export async function inspectInputs(record, env, fetchFn = fetch) {
  const provider = configuredGscProvider(env);
  const missing = provider ? [] : ["GSC_CLIENT_ID", "GSC_CLIENT_SECRET", "GSC_REFRESH_TOKEN"]
    .filter(name => !env[name]?.trim());
  const search = env.HAS_SERPER === "true" ? "Serper" : env.HAS_CSE === "true" ? "Google CSE" : null;
  const result = {
    slug: record?.guideSlug ?? null,
    page: record?.productionUrl ?? null,
    scheduledGenerationEnabled: env.GUIDE_AUTOMATION_ENABLED === "true",
    openaiAuthorized: env.GUIDE_OPENAI_PAID_AUTHORIZED === "true",
    deepseekAuthorized: env.GUIDE_DEEPSEEK_PAID_AUTHORIZED === "true",
    configuredSearchProvider: search, configuredGscProvider: provider,
    searchRequestMade: false, missingGscSecrets: missing,
    baseline: null, gscStatus: "no eligible guide"
  };
  if (!record) return result;
  if (missing.length) return { ...result, gscStatus: "missing configuration" };
  try {
    const baseline = await collectGsc(record, env, fetchFn);
    if (!baseline.exactQuery || baseline.keys?.[1] !== record.productionUrl ||
        ![baseline.clicks, baseline.impressions, baseline.ctr, baseline.averagePosition].every(Number.isFinite)) {
      return { ...result, gscStatus: "incomplete page/query row" };
    }
    result.baseline = baseline;
    result.gscStatus = "exact page and query returned";
  } catch (error) {
    // Diagnostics are published as artifacts. Never serialize arbitrary provider errors.
    const status = /^Research provider returned HTTP (\d{3})$/.exec(error.message);
    result.gscStatus = status ? `provider HTTP ${status[1]}`
      : error.message === "Search Console returned no query for the production page"
        ? "no matching page/query row" : "request failed";
  }
  return result;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const root = process.cwd();
  const selected = selectGuide(root, { rotate:process.env.GITHUB_EVENT_NAME === "schedule", skip: (process.argv[2] || "").split(",").filter(Boolean) });
  const record = selected && JSON.parse(fs.readFileSync(path.join(root, "data", "guide-quality", selected.slug + ".json"), "utf8"));
  const report = await inspectInputs(record, process.env);
  if (process.env.GITHUB_STEP_SUMMARY) {
    const messages = [
      report.missingGscSecrets.length > 0 && `GSC OAuth (${report.missingGscSecrets.join(", ")}) or existing Windsor connection (WINDSOR_API_KEY)`,
      !report.configuredSearchProvider && "SERPER_API_KEY or Google CSE configuration",
      !report.scheduledGenerationEnabled && "GUIDE_AUTOMATION_ENABLED",
      !report.openaiAuthorized && !report.deepseekAuthorized && "guide generation authorization",
      report.openaiAuthorized && !["gpt-4.1-mini","gpt-4.1-mini-2025-04-14"].includes(process.env.GUIDE_OPENAI_MODEL) && "supported GUIDE_OPENAI_MODEL",
      !report.baseline && report.gscStatus
    ].filter(Boolean);
    fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, [
      "### Guide research readiness", "Page: " + (report.slug || "none"),
      "Search Console: " + report.gscStatus + (report.configuredGscProvider ? ` (${report.configuredGscProvider})` : ""),
      messages.length ? "Blocked by: " + messages.join(", ") : "Inputs present. Delivery still requires production verification.",
      "This diagnostic does not write or publish a guide.", ""
    ].join("\n\n"));
    if (messages.length) console.log("::warning::Guide inputs blocked: " + messages.join(", "));
  }
  const revision = execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8" }).trim();
  const receipt = { revision, runId: process.env.GITHUB_RUN_ID, attempt: process.env.GITHUB_RUN_ATTEMPT, ...report };
  fs.writeFileSync(process.argv[3], JSON.stringify(receipt, null, 2) + "\n");
  console.log(JSON.stringify(receipt));
}
