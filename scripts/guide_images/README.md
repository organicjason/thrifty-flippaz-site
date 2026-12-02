# Guide identification photos

Goal (Jay, 2026-12-02): every guide rich with identification photos, added automatically on a schedule.
Workflow `.github/workflows/guide-images.yml`, nightly 2:33 AM Pacific. Registry: docs/AUTOMATIONS.md.

- `find.py`: per guide, ID points (what a reader must see), then one search round per night on
  Wikimedia Commons + Openverse. Only CC0, public domain, CC BY, CC BY-SA (commercial reuse).
  Writes `guide-images-data:<slug>/r<N>/sheet.jpg` + `candidates.json`; `state.json` remembers every
  image seen. Two rounds in a row with nothing new closes a point (only rounds where both sources answered count; a timeout or error leaves the point open and the same search is retried next run); all points closed = guide complete.
- Review (nightly Claude agent, AGENTS.md §6.9): write `r<N>/picks.json`: correct photos, plus
  "wrong" examples where image search misleads (with why).
- `apply.py`: downloads picks to `public/assets/guide-photos/<slug>/`, inserts `<figure class="tf-idfig">`
  after the paragraph it belongs to, with caption + credit + license link (style in `src/styles/tf.css`).

## Test

`python3 -I scripts/guide_images/test_find.py` runs the stopping rule offline (both sources timing out, one timing out, recovery, two empty rounds). Run it after any change to `find.py`.
