# Inventory intake — one phone submission to READY_TO_LIST

The existing private **TF Intake** folder is the only source. The inventory collector
does not touch loose camera photos or clips, the Studio renderer, content approvals,
or publishing.

## Phone: one shortcut, one item, one upload

Use the same Photos → Shortcuts share sheet → Drive transport as Send to Studio Bulk.
Create a separate shortcut named **Send Inventory**; do not change the video shortcut.
No extra upload service, paid model, new ledger, or Google permission is required.

For a new item:
1. Photograph the item (whole front/back, sides, labels/marks, size, measurements and
   any defects). Select only this item's pictures in Photos; up to 24.
2. Share → Send Inventory. Enter acquisition cost, your asking price, actual storage bin/location,
   and dictate the short facts prompt below. Optional minimum price goes in the note. Share the resulting single ZIP to
   **TF Intake** in the Thrifty Flippaz Drive account. Wait until Drive confirms
   the upload. Send each physical item once. Do not upload individual photos/note
   separately in this mode.
3. At :03 and :33 UTC the existing Cloudflare pipeline clock starts GitHub intake once (no duplicate GitHub cron). GitHub lists submitted folders and exact
   `TFI-<64-character SHA-256>.zip` names. An archive must have one `note.txt`
   and one to 24 supported image files at the archive root, no subdirectories.
   The archive's actual SHA-256 must equal its name. Uploading that exact archive
   twice maps to the same SKU; re-archiving/rephotographing is a different submission.

### Create Send Inventory once on iPhone

Open Shortcuts, create a shortcut (+), name it Send Inventory, turn on Show in
Share Sheet in the shortcut details and choose Images as the allowed input.
Use the following actions, explicitly selecting their named/Magic Variable inputs
rather than relying on the last action's output.

| Order | Action | Input/settings |
|---|---|---|
| 1 | Repeat with Each | Shortcut Input |
| 2 | Set Name | Repeat Item → `photo-[Repeat Index]`; preserve its existing extension (Don't Include File Extension on, if shown). If the image has no usable extension, use Convert Image to JPEG before Set Name and name it `photo-[Repeat Index].jpg`. |
| 3 | Add to Variable | Renamed photo → Packet |
| 4 | End Repeat | The repeat contains only steps 2–3. |
| 5 | Ask for Input | Number: What did you pay for this item in dollars? Save result as Cost. |
| 6 | Ask for Input | Text: Where is the item now? Enter real bin/location. Save result as Bin. |
| 7 | Ask for Input | Text: Dictate item facts using checklist below. Save result as Facts. |
| 8 | Ask for Input | Number: What is your asking price in dollars? Save result as Price. |
| 9 | Text | `cost: [Cost]` newline `bin: [Bin]` newline `price: [Price]` newline `[Facts]` (insert Magic Variables; brackets are not literal). |
| 10 | Set Name | Text from step 9 → `note.txt` (include extension). |
| 11 | Add to Variable | Named note → Packet |
| 12 | Make Archive | Packet, ZIP. |
| 13 | Generate Hash | Archive from step 12, SHA256. |
| 14 | Set Name | Archive from step 12 (not the hash as input); name `TFI-[Hash].zip` (insert SHA256 variable; exactly one ZIP extension). |
| 15 | Share | Renamed ZIP from step 14 → choose Drive → TF Intake → Upload. |

At setup, inspect one created ZIP in Files before a real upload: the name must
start TFI- followed by 64 hex characters and exactly .zip, and the archive must
contain only the images and note.txt at its root. The phone action names/variable
selection can differ by iOS version. This recipe is provided for building on the
owner's iPhone; it is not a newly signed installable shortcut and its execution on
that phone requires the owner's first test. Do not replace the existing signed
video shortcut.

### What to capture (do not guess)

Required:
- **Cost**: actual acquisition cost in USD, e.g. 12.50. Free items may have cost 0
  only if actually free. For a bulk buy record an actual owner-approved allocation;
  don't claim an invented cost. If the item is consignment, include the actual
  agreed terms in the facts note, not an invented acquisition cost.
- **Asking price**: your explicit positive USD amount, e.g. 65.00. This is an asking price, not a verified sold comp or estimated value. No automated markup or research.
- **Optional floor**: enter `floor: 50.00` in the facts note if you have a minimum; leave absent/blank otherwise. A floor must be positive and no higher than your asking price. A deliberately low asking price is allowed if you choose it.
- **Item, category and condition**: give a specific item name, category, and observed condition; these are the listing-readiness fields.
- **Bin/location**: label the physical spot, e.g. B03, SHOE-01, DESK-D2, or a
  designated physical intake tray INBOX. Don't use a made-up bin.
- **Photos**: at least one, ideally 5–10 sharp item-only images including all evidence.

Dictate or type factual observations. Required labels are item, category and condition; unknown optional details may be omitted. Do not use an unknown condition or category to mark an item ready.
```
item: Pendleton navy jacket
maker/mark: Pendleton, size S on tag
category: clothing
measurements: pit-to-pit __ in; length __ in; sleeve __ in
material: read care tag; unknown if missing
condition: inspect cuffs, seams, lining, zipper/buttons; state specific flaws
included: exactly what is in the photos
source/date: Goodwill, Dec 18
notes: any provenance, missing pieces, repairs or constraints
```
For shoes, capture size/width, soles and wear. For collectibles, capture underside,
maker mark, dimensions and chips/cracks. For electronics, capture model/serial
(redact unnecessary personally identifying labels before public use), power and
actual tested functions. Do not claim authenticity, era, tested function or retail
value that is not confirmed. No sold comps required at intake.

## Existing fallback (no shortcut required)

Make one direct subfolder per item in TF Intake, put the original photos inside,
and upload `note.txt` last:
```
cost: 12.50
bin: B03
price: 65.00
floor: 50.00
item: Pendleton navy jacket
category: clothing
condition: intact zipper, small scuff on cuff
Optional factual observations as above.
```
A folder without note.txt is not submitted. This is the same collector and note
format used by the ZIP: no new inventory state.

## What the existing workflow does

- Select at most ten new submitted items per fixed-clock execution. Direct folder
  IDs map to stable SKUs; ZIPs map to stable SKUs from their verified archive hash.
  Direct folders and packaged items must not be submitted twice in different modes.
- Check source size, MD5, archive SHA-256 (ZIP), member count, safe non-nested
  filenames, note shape (cost, bin, explicit asking price, item, category, condition, optional valid floor), and every photo's actual decoded,
  EXIF-rotated JPEG including HEIC. Reject path traversal, duplicates, encryption,
  corrupt and oversized archives; no extraction outside temporary scratch. Original
  folder/ZIP stays in private Drive. Derived photos are temporary.
- Recheck the submitted source snapshot. Write only the existing central
  `src/data/platform-listings.json` row's optional lifecycle fields via
  `ledger_adapter.py`: READY_TO_LIST, empty last_error, or FAILED with one error code. A successful
  item moves through RAW in memory, then bypasses automated research using
  the validated owner price; the commit includes only the final state. Previously
  recorded RAW/FAILED or other SKU rows remain untouched.
  The original note remains the sole private price/facts source; `parse_listing_facts`
  extracts integer cents and the required title/category/condition for subsequent
  adapters. No private cost/price or notes are echoed into public files or logs.
  No public photo, title/price invention, product page, listing, publication,
  agent job, draft, or parallel state. Downstream adapters re-derive the SKU
  from the original folder ID or exact original ZIP hash in the filename.
- Existing SKU (including FAILED) is never requeued. Re-upload the same ZIP only
  after checking Drive if an upload did not finish; do not remake a ZIP to repair
  a completed submission. Owner-authorized corrected records are not automatic.
  A source outage or stale Git push fails once with no staged work left over.

Automatic runs have a UTC `clock_slot` in the run title and summary. The existing clock KV records a terminal dispatch receipt; the intake job still must produce the actual READY_TO_LIST/FAILED ledger receipt. A failed/busy/consumed dispatch slot is never retried.

Read-only support check: GitHub Actions → Inventory intake (phone photos to READY_TO_LIST)
→ Run workflow → leave dry checked. A zero-item result is not proof of admission.
Disposable local tests:
```sh
python scripts/intake/prepare.py --local /path/to/fixture --root /path/to/disposable/repo --dry
python scripts/intake/test_prepare.py
```
Only inventory intake is in scope. New incomplete submissions fail once; no research or publishing is invoked. Optional comp research is owner-requested only. READY_TO_LIST is a validated private handoff, not a marketplace listing.
