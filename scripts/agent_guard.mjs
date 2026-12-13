#!/usr/bin/env node
// Keeps the repo safe when Jay switches between AI coders (AGENTS.md §11).
//
//   node scripts/agent_guard.mjs            files check (runs in Site check on every PR)
//   node scripts/agent_guard.mjs --overlap  fails if this PR edits the same files as another
//                                           coder's open PR (needs GITHUB_TOKEN, PR_NUMBER, GITHUB_REPOSITORY)
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const fail = [];

// 1. Files no coder may delete.
const PROTECTED = [
  "AGENTS.md",
  "docs/NOW.md",
  "docs/AUTOMATIONS.md",
  "docs/HANDOFF.md",
  "docs/PROJECT-MAP.md",
  "public/googlea5b9b6c8dc4e283f.html", // Google Search Console verification (§9)
  "public/16b85b28459289745515f69d5fe74bc2.txt", // IndexNow key (§9)
  "src/components/SiteHeader.astro", // locked banner (§4)
  "src/components/PageHero.astro",
  "src/styles/tf.css", // the one stylesheet (§4)
  "workers/ig-poster/index.js", // the one social publisher (§8)
];

// 2. Instruction files other coders read on their own. Each must stay a short pointer to AGENTS.md.
const POINTERS = ["CLAUDE.md", "GEMINI.md", ".github/copilot-instructions.md", ".cursorrules"];

// 3. Places other tools keep their own rulebooks. Anything there must also be a pointer.
const OTHER_RULE_PLACES = [".clinerules", ".windsurfrules", ".cursor/rules", ".github/instructions", ".claude/CLAUDE.md", "CODEX.md", "DEEPSEEK.md"];

const isPointer = (text) => text.includes("AGENTS.md") && text.split("\n").filter((l) => l.trim()).length <= 8;

function filesUnder(p) {
  if (!existsSync(p)) return [];
  if (!statSync(p).isDirectory()) return [p];
  return readdirSync(p).flatMap((n) => filesUnder(join(p, n)));
}

function checkFiles() {
  for (const f of PROTECTED) if (!existsSync(f)) fail.push(`Protected file is missing: ${f} (AGENTS.md §11). Put it back.`);
  for (const f of POINTERS) {
    if (!existsSync(f)) fail.push(`${f} is missing. It must exist and point to AGENTS.md so every coder gets the rules.`);
    else if (!isPointer(readFileSync(f, "utf8"))) fail.push(`${f} has grown into its own rulebook. Move its rules into AGENTS.md and leave a short pointer.`);
  }
  for (const f of OTHER_RULE_PLACES.flatMap(filesUnder)) {
    if (!isPointer(readFileSync(f, "utf8"))) fail.push(`${f} is a second rulebook. Put its rules in AGENTS.md; this file may only point there.`);
  }
}

// Files every PR may touch at once (append-only logs).
const SHARED = new Set(["docs/NOW.md", "docs/AUTOMATIONS.md"]);
const STALE_DAYS = Number(process.env.STALE_DAYS || 3);

async function checkOverlap() {
  const { GITHUB_TOKEN: token, PR_NUMBER: num, GITHUB_REPOSITORY: repo } = process.env;
  if (!token || !num || !repo) { console.log("Overlap check skipped (not a pull request)."); return; }
  const gh = async (path) => {
    const r = await fetch(`https://api.github.com/repos/${repo}/${path}`, { headers: { authorization: `Bearer ${token}`, accept: "application/vnd.github+json" } });
    if (!r.ok) throw new Error(`GitHub API ${path}: ${r.status}`);
    return r.json();
  };
  const files = async (n) => (await gh(`pulls/${n}/files?per_page=100`)).map((f) => f.filename).filter((f) => !SHARED.has(f));
  const me = await gh(`pulls/${num}`);
  const mine = new Set(await files(num));
  const open = await gh(`pulls?state=open&base=${encodeURIComponent(me.base.ref)}&per_page=100`);
  const cutoff = Date.now() - STALE_DAYS * 864e5;
  for (const pr of open) {
    if (pr.number >= me.number || Date.parse(pr.updated_at) < cutoff) continue; // only older, still-active PRs
    const shared = (await files(pr.number)).filter((f) => mine.has(f));
    if (!shared.length) continue;
    // Building on top of the other PR is allowed (AGENTS.md §2).
    const cmp = await gh(`compare/${pr.head.sha}...${me.head.sha}`);
    if (cmp.status === "ahead" || cmp.status === "identical") continue;
    fail.push(`PR #${pr.number} (${pr.head.ref}) is editing the same files: ${shared.join(", ")}. Build on its branch, wait for it to merge, or close it if abandoned (AGENTS.md §2, §11).`);
  }
}

if (process.argv.includes("--overlap")) await checkOverlap();
else checkFiles();

if (fail.length) {
  console.error("Agent guard failed:\n- " + fail.join("\n- "));
  process.exit(1);
}
console.log("Agent guard passed.");
