# Intake: phone photos → listings

Jay's whole job: drop photos in a folder, answer a few questions. Everything after
publishing (site page, Google/Meta product feed, Instagram/Facebook poster, Marketplace file)
already runs from the product file this makes.

## The loop

1. **Jay** puts photos in the Google Drive folder **TF Intake** (shared "Anyone with the link",
   Viewer; its link is the repo variable `INTAKE_FOLDER`). **One subfolder per item**, any name.
   Optional `note.txt` in the subfolder: price paid, where from, anything known. A loose photo in
   the top folder counts as its own item.
2. **12:47 AM PT** `intake.yml` → `prepare.py`: new or changed subfolders only → branch
   `intake-data`, `items/<id>/photos/1.jpg…` (HEIC converted, auto-rotated, long side 1600),
   `sheet.jpg` (numbered), `item.json`.
3. **1:17 AM PT nightly Claude run** (AGENTS.md §6.10) writes `items/<id>/draft.json` for each new
   item: identification from the photos, real sold comps, price, description. Anything it can't
   confirm from the photos becomes a question and stays out of the listing. Questions go on the
   **Intake review** issue (one comment per night).
4. **Jay** answers on the issue or in a Claude chat ("2: no holes, OK at $45"). The agent writes the
   answers in, edits the draft to match, sets `"approved": true`.
5. **Next 12:47 AM** `publish.py`: approved drafts with every question answered → photos to
   `public/assets/<slug>-front.jpg`, `-2.jpg`… and `src/content/products/<slug>.md` → branch
   `intake/<date>` + PR → the agent checks and merges (AGENTS.md §2/§4).

Posting is separate. The Instagram/Facebook poster only picks new items up when Jay unpauses it.

## draft.json

```json
{
  "approved": false,
  "slug": "vintage-levis-501-jeans-copper-tab",
  "title": "…", "price": 45, "category": "clothes",
  "maker": "Levi's", "era": "1990s", "keyMarks": "…", "condition": "…", "included": "The jeans as pictured",
  "photo_order": ["2.jpg", "1.jpg"],
  "bestOffer": true, "shipping": 8, "stockNote": "One only.",
  "soldCompRange": "$40–$60", "priceWhy": "…",
  "comps": [{"title": "…", "price": 52, "date": "2026-11-20", "source": "eBay", "url": "…", "note": "…"}],
  "questions": [{"q": "Any holes or stains not in the photos?", "answer": ""}],
  "body": "Markdown description, with a ## Condition section."
}
```

`category`: clothes, coins, stickers or antiques. `photo_order` lists cover first (defaults to the
folder order). `publish.py` refuses a draft with an unanswered question, a missing field, a bad
slug or a slug already in use, and says why in the run summary.

## Run by hand

```
python3 scripts/intake/prepare.py --local <photos dir> --data <intake-data dir>
python3 scripts/intake/publish.py --data <intake-data dir> --dry
```

## Rules for this automation (moved from AGENTS.md so the PR no longer overlaps it)

10. **Intake drafts (every night, Jay 2026-12-02: listing must be easy when he pushes go).** On
   branch `intake-data`, every `items/<id>/` with `item.json` but no `draft.json`: look at `sheet.jpg`
   and the full photos, read `note` (what Jay knows), identify the item, find **real sold comps**
   (eBay sold, auction results: title, price, date, link; never invent one), and write `draft.json`
   (format in `scripts/intake/README.md`) in the house voice of existing `src/content/products`.
   **Never guess:** anything the photos don't show for sure (maker, era, material, size, damage,
   authenticity) becomes a `questions` entry and stays out of the title and body until answered.
   Then one comment on the **Intake review** issue (label `needs-jay`; open it if missing): per item,
   the cover photo link, title, price and why, and the numbered questions. When Jay answers (that
   issue or a chat), write the answers in, fix the draft to match, set `"approved": true`, push. The
   12:47 AM job publishes approved drafts as a PR `intake/<date>`; check and merge it under §2/§4.
   Never unpause posting from here; that is Jay's call.
