# Inventory intake — phone photos to RAW

Existing private **TF Intake** is the only intake source. The product collector does not
touch the shared loose photos, clips, Studio renderer, content approvals or publishing.

1. In TF Intake, create **one direct subfolder per inventory item**. Put its original
   photos there (up to 24). Upload the existing `note.txt` **last**, after the photos:
   ```
   cost: 12.50
   bin: A1
   Optional factual measurements, condition and source notes.
   ```
   An unsubmitted group without a note is not inventory. No public sharing is needed.
2. Every 30 minutes, the existing intake workflow lists direct folders via the
   existing private Drive connection and verified TF Intake configuration. At most ten
   new submitted groups are processed. Each folder ID maps deterministically to a
   stable `tf-…` SKU, even if the folder is renamed. The SKU stays with the item.
3. Validate the submitted note, sizes, every photo's source MD5 and decoded/rotated
   JPEG (including HEIC); compare the source listing before/after. Temporary derived
   photos are discarded. Original source photos and notes remain in the same folder,
   accessible to downstream adapters by re-deriving the SKU from its folder ID.
4. Commit only the existing `src/data/platform-listings.json` row's two lifecycle
   fields through `ledger_adapter.py`: RAW with empty last_error, or FAILED with
   one sanitized intake error. No product page, public photo, price, second ledger,
   agent task, draft branch, or listing is created. A known SKU is untouched on
   subsequent runs, including failed submissions. No automatic retries. An owner
   correction to a terminal receipt requires explicit authorization; there is no
   queue or automatic transition from FAILED. The original group remains available.
   Source access/atomic commit failure terminates without staged work; no retry.

Run read-only against the actual inbox from Actions: **Inventory intake (phone photos
to RAW)** → Run workflow → leave dry enabled. A zero-item result is a valid empty
scan, not proof of a real item conversion. For a disposable checkout and local images:

```sh
python scripts/intake/prepare.py --local /path/to/fixture --root /path/to/disposable/repo --dry
python scripts/intake/test_prepare.py
```

This completes inventory intake only. It does not identify, research, list, publish,
or promise that other adapters work.
