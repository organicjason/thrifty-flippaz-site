// An editorial photo insert is not an automatic guide delivery. Accept only
// complete, standalone blocks from guide_images/apply.py on existing Markdown.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

// Match exactly what the formatter emits. Free-form HTML, inline links,
// malformed credits and other license families require a separate review.
const figure = new RegExp([
  /^<figure class="tf-idfig"><img /.source,
  /src="(?<src>\/assets\/guide-photos\/[a-z0-9-]+\/r[1-9]\d*-\d+[A-Z]\.webp)" /.source,
  /alt="(?<alt>[^"<>]+)" width="(?<width>[1-9]\d*)" height="(?<height>[1-9]\d*)" loading="lazy" \/>/.source,
  /<figcaption>(?<caption>[^<>]+)<span class="tf-idfig__credit">Photo: /.source,
  /<a href="(?<page>https:\/\/commons\.wikimedia\.org\/wiki\/File:[^"<>\s]+)" rel="noopener" target="_blank">/.source,
  /(?<creator>[^<>]+)<\/a>, /.source,
  /(?:Public domain|<a href="https:\/\/creativecommons\.org\/publicdomain\/zero\/1\.0\/(?:deed\.en)?" rel="license noopener" target="_blank">CC0<\/a>)/.source,
  /, via Wikimedia Commons<\/span><\/figcaption><\/figure>$/.source,
].join(""), "u");

export function addedPhotos(before, after, slug) {
  const bodyStart = before.indexOf("\n---\n", 4) + 5;
  if (!before.startsWith("---\n") || bodyStart < 5 || !after.startsWith(before.slice(0, bodyStart))) {
    throw new Error("existing guide and unchanged frontmatter required");
  }
  const parts = before.split("\n\n");
  const additions = [], seen = new Set();
  let next = 0;
  for (const part of after.split("\n\n")) {
    if (part === parts[next]) { next++; continue; }
    const f = figure.exec(part)?.groups;
    if (!f || next < 2 || !f.src.startsWith('/assets/guide-photos/' + slug + '/')) {
      throw new Error("only standalone credited Commons photos after existing paragraphs are allowed");
    }
    if (![f.alt, f.creator, f.caption].every(s => s.trim()) ||
        !/[\p{L}\p{N}]/u.test(f.alt) || !/[\p{L}\p{N}]/u.test(f.caption) ||
        f.alt.length > 250 || f.caption.length > 400) throw new Error("invalid photo details");
    for (const key of [f.src, f.page]) {
      if (seen.has(key) || before.includes(key)) throw new Error("photo already used: " + key);
      seen.add(key);
    }
    additions.push(f);
  }
  if (next !== parts.length || !additions.length) throw new Error("original guide must remain intact");
  return additions;
}

export async function checkPhotoAdditions({root, file, base, files}) {
  const slug = path.basename(file, ".md");
  const git = (...args) => execFileSync("git", args, {cwd: root, encoding:"utf8"});
  const before = git("show", base + ":" + file);
  const photos = addedPhotos(before, fs.readFileSync(path.join(root, file), "utf8"), slug);
  const dir = 'public/assets/guide-photos/' + slug + '/';
  const assets = files.filter(p => p.startsWith(dir));
  const added = new Set(git("diff", "--no-renames", "--diff-filter=A", "--name-only", base, "HEAD", "--", dir).trim().split("\n"));
  if (assets.length !== photos.length || added.size !== photos.length) throw new Error("only referenced new files allowed");
  const {default: sharp} = await import("sharp");
  const hashes = new Set();
  for (const f of photos) {
    const asset = 'public' + f.src;
    const disk = path.join(root, asset);
    if (!added.has(asset) || !assets.includes(asset) || !fs.lstatSync(disk).isFile()) {
      throw new Error("expected a new local image: " + asset);
    }
    const bytes = fs.readFileSync(disk);
    const image = sharp(bytes, {failOn:"warning", limitInputPixels:1200 * 1200});
    const meta = await image.metadata();
    if (meta.format !== "webp" || meta.width !== +f.width || meta.height !== +f.height ||
        Math.max(meta.width,meta.height) > 1200 || (meta.pages ?? 1) !== 1) {
      throw new Error("wrong image format or dimensions: " + asset);
    }
    const hash = createHash("sha256").update(await image.raw().toBuffer()).digest("hex");
    if (hashes.has(hash)) throw new Error("duplicate image: " + asset);
    hashes.add(hash);
  }
  return photos.length;
}
