# Check a private Studio batch

Use this before reviewing a silent 24 fps Studio cut. It reads product records and local files without network access. Use [the existing delivery checks](../scripts/video_tools/qa.py) for 30 fps Hunt exports.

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
- A private cut must have one silent 1080 × 1920 video stream at 24 fps, continuous shot ranges, cues within those ranges and the expected decoded frame count. The check cannot establish what each frame shows. Inspect privacy, readability, evidence and narrative before approval.

Reuse the same private report to avoid decoding unchanged files again. Only use a report you created and trust. The script rereads the timeline and product records every time. A nonzero exit means the check needs attention. Private inputs and reports stay outside the repository. No publishing step runs.
