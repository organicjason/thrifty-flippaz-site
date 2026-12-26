# Intake and footage connections

The phone workflow reads the same private Drive records as the history reader in #252.
The two share evidence. Day memory helps an editor assemble a plan. The item history
checks listing eligibility, sales and prior publication. Neither is a second publisher.

## Read the day first

The existing production intake groups dated originals in Pacific capture order. It keeps undated
media separate. Matching location cells give approximate proximity. Missing GPS stays unknown.
Story events, chapter notes, supported visible actions and stable matches can connect a sequence
across hours. Private screens and intervening photos provide context. A later item match outside
the store can suggest a purchase. Only an owner statement or a purchase record confirms it.

The two most recent capture days get linked views under the private pipeline review folder.
Each view comes from the same day memory used to select footage for Studio. Gold denotes a
candidate for review. Source permissions, evidence ranges and previous delivery still apply.
Each story receipt points back to its day memory. The views contain no precise coordinates.

For a correction, resolve the date, view revision and last row Jay saw to the source SHA-256.
Save a new version 1 Jay editorial note with a boundaries object. Its stop_after and exclude
lists hold source hashes. Its group and activity maps use source hashes as keys. A boundary
survives a late upload and never grants consent. A correction can span an outing but cannot
join different Pacific dates.

## One source at a time

1. Keep the original in Drive. Check byte digests before another classification.
   Group exact copies and preserve aliases. A duplicate filename with different
   bytes needs reconciliation. Never discard one to make the other fit.
2. Extract a contact sheet and capture time. The existing vision request describes
   a shot, its use and visible objects. No key, low confidence, errors and old generic
   labels wait for review. A reviewed SHA-256 correction takes priority without
   editing a saved index or a delivery receipt.
3. Read private `media-labels-*.json` batches under `02_INDEXED_VAULT/_pipeline`.
   Each has version 1 and a labels map from source SHA-256 to kind, subject, use,
   description, captured (Unix seconds), session, private (boolean) and ids (Drive
   originals). Optional thread connects messages. Optional candidate_unit is a lead.
   A batch can include private screenshots for chronology without admitting pixels
   to a cut. Do not put private files, names, screenshots or IDs in GitHub.
4. Store sampled image descriptors in the same private location. Compare new sources
   against prior stills and clips. Reuse cached comparisons when no source changed.
   A geometry match may be the same background. A color match may be different objects.
   Neither connects an item, condition, price or transaction without corroboration.
   The photo index also scans the existing Library/Photos and Library/Screenshots
   folders on the pinned Thrifty Flippaz drive. TF Intake remains the phone drop.
   Day memory joins both sources by SHA-256, keeps the original Drive IDs and
   counts a matching photo once. The capture timeline still describes phone input.
   Check the private day-memory labels and copies for the combined photo count.
   A screenshot alias or a private phone label restricts the whole digest.
   Unreviewed photos wait for review. Indexing grants no publication rights.
5. Keep event evidence separate from daily intent. Read the same story-events batches
   as the shared history reader. A day-plan file is optional. Example for a private
   `day-plan-YYYYMMDD.json` in the same folder:

```json
{"date":"2026-12-14","beats":[{"use":"morning"},{"use":"buyer_message"},{"use":"hustle"},{"use":"browsing"},{"use":"processing"},{"use":"inspection","unit":"example-item"}]}
```

The immutable day-memory result contains a capture timeline in Pacific time, threads,
object leads, aliases, unit events, matches, observations for each planned beat and
separate illustrative suggestions. It never fills a product reveal with archive
footage. Use only real item evidence for a reveal. A request for a missing shot
stays open. Exact unit and shop slug bindings are required for a sales lookup.
Only the existing phone job produces automatic edits. Evergreen selections are
suggestions for an editor and do not trigger a second post.

## Archive and privacy

Morning, travel, approach, interior and rack clips are reusable as context.
Store signs are location-specific. Keep the original date. Use a cutaway from a
different day without implying it documents the specific find. A private frame
or a close-up of a different item cannot stand in for that reveal.

A first name or icon alone need not rule out a conversation. Keep full names,
pickup details, addresses, other conversations and account screens outside the
selected region. Use the original recording. Never draw chat bubbles or invent
a reply. A reviewed buyer_message entry may carry a crop with x, y, w, h,
start_ms, end_ms, reviewed and source_only. Recheck the complete crop after
decoding. Use a fresh private output outside Git.

```sh
python3 scripts/video_crop.py "$LABEL_FILE" "$ORIGINAL" "$OUTPUT"
python3 scripts/video_pipeline_test.py
```

## Verification

The first production run still needs to verify the Drive receipts. Compare a known
mixed day, one long isolated shot, two copies, a public store exterior, a private
message and an unconfirmed shelf find. Repeat the same input. Require no duplicate
render, no changes to originals, distinct sources in an edit, and an actual outcome
before using a sale. Capture only aggregate counts in GitHub. No live deployment
or scheduled reliability is implied by offline results.

## Evidence checks before selection

A subject, visible action, use and privacy state travel together. A range is
half-open [start, end) in source seconds. Round the start up and end down to
whole frames. Phone selection and the final graph both check the bounds.
A browsing range can never extend through a tag close-up to satisfy duration.
Guessed, overlapping, private or contradictory inputs stay out. Only reviewed
illustrative windows may enter the reusable pool. A camera shot with a sale
filename also needs a matching reviewed sale_slug and verified transaction.

Studio reads the same reviewed batches via its existing temporary rclone config.
For local review set TF_MEDIA_LABELS to the private batch file. Missing inputs
and raw screens stay out of the survey. A tag or item reveal requires explicit
item evidence. Replay of an already sealed legacy plan remains a separate path.

Check input classification independently from routing. A replay of reviewed
labels measures enforcement. Evaluate automatic predictions on unseen clips
against separately reviewed subjects, uses, privacy and timing, including
missed and incorrect matches. Keep the raw counts and list uncertain examples.
Never count an abstention as a correct identification.

## How the editor locates a find

The phone job builds a private moment index during the existing intake pass.
Look up a moment by item, date, place, story, activity, source or use. The same
frame may belong to several stories. A group photo can show two items without
becoming the individual product photo for either listing. A morning routine
link is contextual. A buyer inquiry, account check or research screen does
not establish a sale. Private screens stay outside the automatic cut.

For each new pair of sources captured within seven days, video_moments.py
checks local photo features against frames about 200 ms apart from time zero.
It looks for an embedded image in the upper right of a phone lookup. A new
screenshot can generate a private lead before classification. Geometry can
miss a folded item or match its background. A lead only suggests timing.
The results keep separate occurrences, peak time, match strength and supporting
image time. The cache includes negatives and accepts a photo arriving later.
Event and unit links persist beyond the automatic comparison window.

A rollout gets up to two seconds from its own beginning. A sustained match
inside an eligible search range reserves the first appearance, up to 0.7 s
of approach and a hold. Nearby speech can extend it within the source limits.
The graph rejects a plan that drops this interval. Both windows may come
from one source. The existing distinct-source and duration checks still apply.
A visual lead cannot assign an inventory identity or authorize playback.
Treat an unresolved pull as missing. An evergreen shot is context only.

Keep the source hash, overlapping evidence, evergreen ranges, speech and
unclassified gaps. Never use an unclassified gap or a single missed match as
a reason to remove an original. The private moment index reports gaps for
review. It does not delete files or replace a previously delivered edit.


## Capture time groups

The phone job refreshes the private capture timeline before editing. The manual
`timeline` mode runs only that step. The ordinary `process` mode also updates
day memory and passes group membership to the editor.

- Read original QuickTime dates first, then timezone-aware media creation times.
  Read EXIF Original or Digitized dates on stills. Offset-free phone dates use
  Los Angeles time. Ambiguous daylight-saving times stay undated.
- Date-prefixed archive video filenames provide a `filename_date` hint only
  when no embedded timestamp was recognized. The separate `date_only` index
  makes those sources discoverable without creating a capture time or activity
  group. Recheck the name on a byte-identical cache hit; conflicting alias dates
  remain unresolved. Neither Drive arrival time nor a filename date establishes
  acquisition or sale evidence.
- Order by media time and SHA-256. Split at Pacific midnight or at least
  3,600 seconds between consecutive starts. Rebuild on each scan so late uploads
  land in their original place. Drive arrival times and file numbers never set order.
- Screenshots stay private. Context can connect events in time without proving a
  sale or a product match. Explicit session, series, sale and item boundaries
  still apply. Unknown dates stay separate unless an editor supplied a session.
- The owner-approved source in `_pipeline/capture-source.json` is read only.
  The private `capture-timeline.json` caches dates by Drive ID and checksum,
  merges copies by SHA-256 and flags known exports. The production timeline joins
  indexed library originals with TF Intake (#289); the library is the base and TF
  Intake is its phone drop. The shared workspace holds receipts and outputs. The only mutable output is
  this index. An unchanged rescan writes nothing. Original files remain in place.
  A new phone-only item stays in review until it has eligible footage and labels.
  Keep both JSON files out of the repository.
- Studio reads the clock from each staged, SHA-256 verified original before any
  working-media conversion. The private input manifest carries `capture_clock`
  (timestamp and basis, or a filename date hint); the Director receives it as
  context only. Source authorization, selection windows and request order are
  unchanged.

### Private capture review

Process reads the approved phone folder’s version 1 TF-Intake-Labels batches.
Two eligible shopping labels in one capture group bound a silent camera review.
Original iPhone clips between them may appear for owner review only. An explicit
privacy restriction, screen recording, export, conflicting role or other session
breaks the sequence. Stills can establish chronology but supply no pixels.
A sustained sticker can steer the closing cut. It supplies no sale or price.
The script editor and encoder check the result and keep the MP4 and its contact
sheet in the vault’s private `_pipeline/previews` directory. On replay the job
checks the MP4 digest against its review receipt before reading the clips.
It creates no delivered markers or publishing permissions for a preview.

For a new camera batch without editorial labels, two or more shortcut
originals with QuickTime camera dates can produce a private chronological
review. No story, price or sale is assigned. A known restricted file prevents
that route. Studio checks request IDs against the live TF Intake folder
before staging. The service login does not determine the source folder.

Verify each digest on use. Group the entire
day before matching. Only undelivered candidates and references in their own
time block enter expensive matching. Collection and comparison loops check
the remaining budget. Earlier private receipts survive a deferred scan.


## Find and haul context (#296)

The private day-memory record keeps a `find_context` index, ordered by capture time within each outing. Check the neighboring videos, stills, screenshots and screen recordings before requesting a label. Stored location tokens represent overlapping approximate areas. They cannot name a store or decide that a video and a photo show the same item. Missing GPS stays unknown. Backfill is limited to twenty media files and 600 MB per scan, with notes and nearby stills first. No raw coordinates go to GitHub or the label provider.

Use existing private `story-events-` batches to record an owner's haul update. Bind a purchase only to the distinct unit named in the confirmation. When a description fits several pieces, leave the media association unresolved until the owner distinguishes them. Use a product media reference with the matching unit. Set `acquisition` on that unit to `bought` or `passed`, set `acquisition_source` to `owner` or `purchase_record`, and retain the supporting evidence in that event. Include `paid_cents` only for a documented amount. Do not spread a haul total across individual items.

An in-store observation followed by a car or outside photo of the same item is a private purchase lead. A time neighbor, a different location, research or an image match alone leaves acquisition unconfirmed. Conflicting records stay unresolved. No inference or purchase confirmation grants permission to publish or establishes a sale.
