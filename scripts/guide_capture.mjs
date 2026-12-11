#!/usr/bin/env node

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = process.cwd();

export function screenshotPaths(slug, root = ROOT) {
  const dir = path.join(root, "data", "guide-quality", "screenshots");
  return {
    dir,
    mobile390: path.join(dir, `${slug}-390.png`),
    desktop1280: path.join(dir, `${slug}-1280.png`)
  };
}

export function recordScreenshotEvidence(record, slug) {
  return {
    ...record,
    screenshots: {
      mobile390: `data/guide-quality/screenshots/${slug}-390.png`,
      desktop1280: `data/guide-quality/screenshots/${slug}-1280.png`
    }
  };
}

export async function captureGuide(slug, options = {}) {
  const root = options.root ?? ROOT;
  const baseUrl = options.baseUrl ?? "http://127.0.0.1:4321";
  const playwright = options.playwright ?? await import("playwright");
  const paths = screenshotPaths(slug, root);
  fs.mkdirSync(paths.dir, { recursive: true });
  const browser = await playwright.chromium.launch({ headless: true });
  try {
    const cases = [
      { name: "mobile390", width: 390, height: 844, path: paths.mobile390 },
      { name: "desktop1280", width: 1280, height: 900, path: paths.desktop1280 }
    ];
    for (const item of cases) {
      const page = await browser.newPage({ viewport: { width: item.width, height: item.height }, deviceScaleFactor: 1 });
      const response = await page.goto(`${baseUrl}/guides/${slug}/`, { waitUntil: "networkidle" });
      if (!response?.ok()) throw new Error(`${item.name} guide preview returned HTTP ${response?.status() ?? "unknown"}`);
      await page.screenshot({ path: item.path, fullPage: true });
      await page.close();
    }
  } finally {
    await browser.close();
  }

  const recordPath = path.join(root, "data", "guide-quality", `${slug}.json`);
  const record = JSON.parse(fs.readFileSync(recordPath, "utf8"));
  fs.writeFileSync(recordPath, JSON.stringify(recordScreenshotEvidence(record, slug), null, 2) + "\n");
  return paths;
}

function parseArgs(argv) {
  const value = (name) => { const i = argv.indexOf(name); return i >= 0 ? argv[i + 1] : undefined; };
  return { slug: value("--slug"), baseUrl: value("--base-url") };
}

const invokedDirectly = process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1]);
if (invokedDirectly) {
  const args = parseArgs(process.argv.slice(2));
  if (!args.slug) {
    console.error("Guide capture error: pass --slug <guide-slug>");
    process.exitCode = 1;
  } else {
    captureGuide(args.slug, { baseUrl: args.baseUrl }).then((paths) => {
      console.log(`Captured ${path.relative(ROOT, paths.mobile390)} and ${path.relative(ROOT, paths.desktop1280)}`);
    }).catch((error) => {
      console.error(`Guide capture error: ${error.message}`);
      process.exitCode = 1;
    });
  }
}
