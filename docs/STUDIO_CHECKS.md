# Check a private Studio batch

Use this before reviewing a silent 30 fps Studio cut (or a 24 fps reference sheet). It reads product records and local files without network access. Use [the existing delivery checks](../scripts/video_tools/qa.py) for 30 fps Hunt exports.

Use Python 3.11 or newer, ffprobe and [Studio dependencies](../scripts/studio/requirements.txt). Run from the repository root. Set `PRIVATE` to a private working folder outside Git. The existing eBay audit provides `data/ebay/items.json` on the `ebay-data` branch. Use a local snapshot and record its date.

```sh
python3 scripts/studio/video_check.py \
  --audit "$PRIVATE/items.json" --find "$ITEM_ID" \
  --photos "$PRIVATE/gallery" \
  --film "$PRIVATE/review.mp4" "$PRIVATE/timeline.json" \
  --report "$PRIVATE/checks.json"
```

- Run the catalog, gallery and film checks together or separately. Repeat `--film` for several cuts. Use the timeline from [edit examples](EDIT_EXAMPLES.md) or [haul assembly](HAUL.md).
- Search by listing ID, product slug or title phrase. Check the full product gallery and sold records before treating a front photo as the only source. A missing or ambiguous search needs an exact match. Verify availability separately before any promotion.
- Use one item's photos at a time. The checker hashes each file, then uses the shop's existing image comparison helper to flag similar views. It keeps all originals. Inspect flagged pairs before choosing a crop.
- A private cut must have one silent 1080 × 1920 video stream at the plan's 30 or 24 fps, continuous shot ranges, cues within those ranges and the expected decoded frame count. The check cannot establish what each frame shows. Inspect privacy, readability, evidence and narrative before approval.

Reuse the same private report to avoid decoding unchanged files again. Only use a report you created and trust. The script rereads the timeline and product records every time. A nonzero exit means the check needs attention. Private inputs and reports stay outside the repository. No publishing step runs.

## Test a video request before spending

Run the local check on **reviewed** label exports and original media. Keep both outside Git. Use an empty report path on each run.

```sh
python3 scripts/studio/footage_check.py --labels "$PRIVATE/labels" \
  --media "$PRIVATE/originals" --request config/studio-request.txt \
  --report "$PRIVATE/preflight.json"
```

The checker reads version 1 `media-labels-*.json` batches. Request IDs look up the recorded digests. It hashes the files in the supplied directory, discards aliases and groups by explicit session. It checks each requested group alone and with local alternatives from that session. Omit `--request` to scan all sessions. No Drive reads, edits, model calls or uploads occur.

The private report compares the original selection and each candidate. The timing probe uses whole 1.25-second intervals inside permitted ranges, video only, with up to 15 seconds counted per source. It asks the Studio validator to check time and source balance. A pass means at least one candidate fits that probe. The suggested timing is for an editor, with placeholder captions. Keep the original request unchanged until the editor checks the story, privacy, source mapping, sharpness and prior use. Review-only sections and extra photos cannot satisfy this video-only check.

Exit 0 means a timing candidate exists, 2 means hold, and 1 means the inputs or output path need attention. A hold can still leave enough material for a separately reviewed manual edit. Never change privacy or evidence labels to make the check pass.
