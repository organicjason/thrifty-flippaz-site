# Guide identification photos

Goal (Jay, 2026-12-02): every guide rich with identification photos, added automatically on a schedule.
The existing Guide ID photos workflow starts at 10:33 UTC. Its full sweep precedes the deeper searches. The daily workbench review follows in the morning, Pacific time.

1. Read `guide-images-data:.daily/latest.md` and `.daily/YYYY-MM-DD.json`. Each row names a guide, its existing figure count, search result and options. An empty row remains visible. Compare run dates. A repeated day skips the search. New slugs enter on their title until given subject terms in subjects.json. Held guides get read-only coverage. Discovery never changes the public site.
2. Review the actual images, source pages and licenses against guide sections. Prioritize guides lacking figures and include a detail readers can inspect. Exclude topical filler, uncertain rights, previous images and claimed guides. Prior dated files are retained for unused candidates.
3. With the data branch checked out at gi, prepare a local approvals JSON array. Each entry needs `slug`, the exact Commons `page` from that guide's results, exact heading or check title as `section`, factual `alt` and a short `caption` explaining where to look. Run `GUIDE_PHOTO_EXCLUDE="$(python3 scripts/guide_claims.py)" python3 scripts/guide_images/insert_reviewed.py gi/.daily/YYYY-MM-DD.json approvals.json` with Pillow. Existing checks, unlicensed files, reused sources, ambiguous sections and missing images stay out. Use a single batch for the day.
4. Run `npm run build` then `python3 scripts/guide_images/proof.py YYYYMMDD` using Python Playwright, Chromium and Pillow. Inspect both widths. Include the proofs in the PR. Run the usual Site check. Verify each live figure, source, credit and image after deployment. Report distinct guides and new images separately and keep missing coverage visible.

## Deeper research

- `find.py`: per guide, ID points (what a reader must see), then one search round per night on
  Wikimedia Commons + Openverse. Only CC0, public domain, CC BY, CC BY-SA (commercial reuse).
  Writes `guide-images-data:<slug>/r<N>/sheet.jpg` + `candidates.json`; `state.json` remembers every
  image seen. Two valid empty rounds close a search point. A failed provider with no usable
  result preserves the query and counter. A broken thumbnail gets three attempts. Exhausted
  search does not satisfy a photo target. Run `python3 -I scripts/guide_images/test_find.py` offline.
- `auto_pick.py` scores candidates locally and records ambiguous matches as blocked.
- After one hour without a run the controller can recover the 10:33 UTC slot with paid planning
  disabled. Check `guide-images-data:.nightly/YYYY-MM-DD` for the original run, source revision,
  optional branch and search summary. A started record blocks replay until writes are reconciled.
- `apply.py`: downloads picks to `public/assets/guide-photos/<slug>/`, inserts `<figure class="tf-idfig">`
  after the paragraph it belongs to, with caption + credit + license link (style in `src/styles/tf.css`).
