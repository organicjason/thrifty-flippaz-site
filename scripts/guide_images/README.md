# Guide identification photos

Goal (Jay, 2026-12-02): every guide rich with identification photos, added automatically on a schedule.
Workflow `.github/workflows/guide-images.yml`, nightly 2:33 AM Pacific. Registry: docs/AUTOMATIONS.md.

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
