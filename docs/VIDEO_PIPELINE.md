# Phone video pipeline

[The Thrifty Flippaz Way](THRIFTY_FLIPPAZ_WAY.md) sets the acceptance standard. The production job uses TF Intake and the indexed vault. Contact-sheet classification and Studio reserve from one private $2 UTC daily ledger. The two jobs share the production concurrency group. A request that does not fit waits. Keep the original decisions unchanged. The one-time correction in #303 is complete. Existing unknowns reuse saved decisions. The separate #296 owner authorization covers one first classification of the fixed 12-source cohort missed by the old alias filter. The production push claims this group once in private Drive, then records each attempt before spending. The total reservation cannot exceed $0.24 within the existing $2 UTC daily limit. A rerun, scheduled scan, prior attempt or changed cohort cannot trigger another charge. A timing suggestion in day review has no power to grant access. Explicit holds cover the entire digest across aliases.

## Footage rule (Jay, 2026-12-15)

People in the background, shoppers, staff, faces and names in chats never hold a clip. The contact-sheet classifier no longer has a privacy verdict. It lists only the seconds where a phone number, a bank or card account number or a home address is readable, and those seconds are cut from the clip's usable ranges (`sensitive_seconds`). Screen recordings are intentional story sources, not intrinsically private. For an owner-selected story, the Director uses a focused crop of the reviewed source region/seconds after the branded opening. Crop to the actual message bubbles or sales evidence; exclude irrelevant sensitive identifiers. Screens are not proof of a completed sale by themselves. Camera clips held under the old rule get one re-check (`labels/v4/`). A valid receipt supersedes only the people or names hold it names. Intake, Studio and history all check it with `video_labels.recheck_state`, and an invalid or interrupted one blocks in all three. Only a run on #309's own merge commit (checked against GitHub's `merge_commit_sha`) claims the batch, once, whether it was started by a push or by the auto-merge's dispatch. If an older label covers more time, Studio keeps its ranges but still drops the re-check's cut seconds (`labels/privacy-recheck-296.json`, at most 21 sources and $0.42 under the $2 daily cap). A run on any other commit claims nothing. An interrupted attempt waits and never buys again. Nothing auto-posts; Jay approves every draft.

## Integration record for [#296](https://github.com/organicjason/thrifty-flippaz-site/issues/296)

| Handoff | Producer and consumer | Proof or remaining gap |
| --- | --- | --- |
| Capture to intake | TF Intake and vault to video_source and video_intake | Read originals in place. Match receipt, MD5, SHA-256, capture clock and all alias restrictions. Unclassified duplicates enter review once with no extra purchase of labels. |
| Mixed media to story | video_timeline, video_memory and chapter hints to compile_graph | Pacific days, location hints and event evidence supply the same windows to the day review and the selector. An intervening screen is context. Only verified eligible windows can supply pixels. |
| Story to rules cut | Story Bible, editorial brief, technique recipes and example measurements to video_story and Studio | Hunt and Morning Grind use the shared Studio B engine. Automatic selection requires eligible phone footage. Proposed timings stay off screen. A shot can only depict the action it documents. |
| Direction to replay | Studio workspace, optional Director, comparison and history | Use an explicitly selected rules draft for an alternate. Keep requested variants private. Identical-source comparisons read private plans, with read-only support for older named plans. No automatic model request for a rules edit. |
| Speech to captions | Owner interval receipt to transcription and shot_caption | Both workflows require hash-bound owner cues inside a shot. Verify actual words and frames on a new draft. |
| Render to history | Private preview MP4, source plan, review, graph and story history | An orphan plan does not prove delivery. Check the encoded file and source provenance. Story history can resolve an in-place index without a second vault video. |
| Owner review to feed | approved_queue and the IG worker | Explicitly bind exact caption, URL order, bytes, ID and channel. The private export is a dry run. Transfer to KV and publication remain unverified. |
| Product evidence to sale and haul | History and Studio haul checks | The manual haul still has its own compositor. Sale, product doc and multi-find parity require verified evidence and a same-input comparison before any retirement. |
| Screens, research and voice | Chapter and story events, local picture matching, research store and editorial continuity | Owner-selected message and sales-report recordings are eligible for focused POV insertion after a branded opening; the Director chooses a source crop within safe display windows. Raw credentials and irrelevant identifiers remain excluded. Research import and publication-aware callbacks are incomplete. A shelf photo or a screen cannot supply transaction proof. |
| Other creation paths | Legacy hunt workflow, nightly media and Remotion, SOLD assets, feed cards, IG audio review and music list | These still have separate output paths. The old hunt path uses link-shared inputs and a release. Keep private originals out. A legacy manifest flag cannot authorize a destination post. No profile or audio parity claimed. |
| Other destinations | Marketplace export, site feeds and crosslisting | Their own stock filters remain in place. The private approval queue is not yet the common delivery source. No automatic activation. |

## Production Hunt assembly

The script chooses chronological, non-overlapping evidence windows from the same outing. Studio B supplies the hook, visible details, reveal and sign-off on the 24 fps grid. A private 15-second draft requires 360 decoded frames at 1080×1920. Verify its bytes, scene evidence, captions and ending before claiming success. A bare camera review fails this standard. New Studio plans and MP4s stay in `02_INDEXED_VAULT/_pipeline/previews`.

A phone filename never establishes who spoke. Only Jay can confirm a sole-speaker interval in the access-controlled `_pipeline/owner-speech-v1/<source SHA-256>.json` record. The record requires `version` 1, the same `sha256`, `speaker` and `approved_by` both Jay, `private` false and sorted `ranges` with integer `start_ms`, exclusive `end_ms` and `only_speaker` true. Each span is at most 30 seconds. The runner transcribes only those spans locally and draws only safe complete cues within the actual selected frames. No receipt means no voice caption. Story text is separate from speech.

## Every clip is transcribed at intake (Jay, 2026-12-25)

"I just want the transcripts for the clips to be available and included." Before this, intake only transcribed files named `JASON_`, so phone clips never had their words saved: 2 of 150 indexed videos had any speech.

- **Once per original, free:** intake runs the local recognizer on every indexed clip, newest first, 25 a run, until the older library is done. Saved as `_pipeline/transcripts/<source SHA-256>.json` with a status: `speech`, `no_speech`, `no_audio` or `unreadable`. A lost connection stays waiting and is never saved as silence.
- **Carried forward:** day memory `transcripts`, then each source's `transcript` in the Studio index projection, even when the picture label still needs review. Studio reuses the saved words for every request, not only owner bundles, and does not transcribe again.
- **Whole sentences:** only an email or a phone or account length number is blanked. The old filter dropped a whole line for being over 100 characters or saying "street", "road" or "order".
- **A voice layer, not a script:** `creative_brief.spoken_context` gives the Director his words from these clips and from other clips on the same outing, to draw on freely ([the Way](THRIFTY_FLIPPAZ_WAY.md)).
- **What it is for:** understanding, brand voice, cut timing, room tone and effects. The speaker is not assumed. A voice caption on screen still uses the approved interval above, and a spoken price is not a verified sale.
- **Before naming:** new footage is transcribed before its picture label, so the words can help name it.
- **Long clips:** a clip over the 180 second limit is still never indexed or cut, but its words are saved, one a run, up to 30 minutes.
- **Left out:** screen recordings and excluded tests.

## Earlier 30 fps profiles and offline references

Within a capture group, fit each usable source once in time order. Keep a clean opening of at least 45 frames. Allow short inserts from 18 frames and reserve two end frames for camera timing. Prefer a 4.5 second shot ceiling, relaxing it when there is too little footage. Target 15 seconds, shortening down to 8 seconds. A single long clip can still use the existing highlight sequence. The allocator scores subsecond starts against the cached contact sheet, favors complete supported speech and sharp endings, and never loops a source range.

A waiting batch lacks a clean opening or enough footage. It stays indexed and is reconsidered with new compatible clips. Unrelated sessions remain separate. Errors in files, sale evidence, rendering or upload still fail the job. Inspect the private encoded samples under `_pipeline/previews` alongside the review JSON and delivery hashes. Brightness and contrast checks do not certify privacy. Review the final cut before posting.


## Existing footage

The phone drop and the indexed vault are one pool of originals. Use the phone copy when both aliases match.
A private activity review can suggest technically usable seconds without changing source permission.
In Studio, an unclassified clip, or one held only because the label model was unsure, is opened from its own measurements (Jay 2026-12-25; see [Footage access](STUDIO_CONTEXT_HANDOFF.md#footage-access-measurements-decide-not-the-label-model)). Elsewhere an unclassified clip still needs content evidence. A held source cannot be admitted by a note or a matching location.
The day files in the private review folder link back to the original sources. Use the date, revision and row to correct boundaries.

## Connect Drive once

On a trusted computer with Python 3, rclone and GitHub CLI authenticated to the
repository, run `python3 scripts/connect_video_drive.py` from the checkout.
Approve Google in the browser. This uses rclone's built-in OAuth client and
requires no Google Cloud client setup. The token permits full access to that
account's Drive. Prefer a dedicated account with access only to the production
folders. The helper checks all four folders, saves the secret directly to
Actions and requests check mode. It will not overwrite an existing secret.
Confirm four readable folders in the GitHub intake job. Scheduled runs can now
process media by script.

### Alternative with an owner-managed OAuth client

1. Give the runner a Google OAuth client with a refresh token for the Drive account that can write to the four folders. The ChatGPT Drive connection is separate. For a browser-only grant, use an owner-controlled web OAuth client with the [OAuth Playground](https://developers.google.com/oauthplayground/) redirect URI, use that client's credentials in Playground, request offline Drive access and exchange the authorization code there. Full Drive scope is broad. Prefer an account limited to this production folder. Never paste credentials into chat, logs or this repository.
2. In [Actions secrets](https://github.com/organicjason/thrifty-flippaz-site/settings/secrets/actions), save VIDEO_DRIVE_JSON as one JSON object containing three string fields, client_id, client_secret and refresh_token. The runner writes a temporary private rclone config scoped to the existing folder. Run check. Expect four readable folders. This checks read access only.
3. Only use audio cleared for this use. If no approved track exists, the script can export without one.
4. Use prepare for sidecars only. Process runs the script-only edit and private delivery.

## Editing defaults

| Archetype | Routes | Standard |
| --- | --- | --- |
| [Story_Cut](../templates/story_cut.json) | Storage, slow inventory, payouts, empty trips and collection follow-ups. Editorial default for Santa Cruz community, photography and Vintage Soul. | 2.2–4.5 seconds per shot. Warm grade, grain, cream and green, four-frame dissolves between unobstructed shots. More room for the supplied bed in pauses. |
| [Proof_Cut](../templates/proof_cut.json) | Treasure and verified sales. Default for ID, maker details and product reveals. Collection episodes use it with a linked sale. | 1.2–2.8 seconds. Clean cuts, true-color contrast, gold and rust. A supported detail can receive a pointer. Verified receipts spring in. |

The [Story Bible](../config/story_bible.json) names ten content types, six plots and nine named series. Series routing takes precedence over category defaults. A community-only clip without a matching series stays in B-roll. The compiler currently delivers vertical Reels. A reference hash identifies the underlying example, with its original name independent of the style ID.

For an approved change, edit only the relevant JSON settings, increment version, run the offline checks and merge the reviewed change. Keep both names permanent. cut_rhythm_sec sets the bounds for dividing each beat into even shots. badge_duration_frames caps a receipt at the shorter of the configured duration and the actual shot. Spoken captions always cover their entire selected segment. A card that would be unreadable holds the edit. The graph records the selected version and a digest. A mismatched renderer refuses the graph. Finished receipts remain tied to the old version, and the next compilation reads the merged settings. Preserve winning examples separately. Registry effects outside the supported renderer are design references.

## Source evidence

- The legacy JASON_ prefix has no speaker authority in TF Intake. Use verified owner intervals above. A transcription cannot establish identity. Keep private conversations out of intake.
- Filenames and descriptions alone cannot prove a sale. Use matched sale evidence.
- Allow two minutes for uploads to settle. Clips up to 180 seconds enter the capture day by phone time. An event can continue across several hours. Missing times stay undated. Capture order and eligibility are separate decisions.
- The automatic story must have a hook, evidence, payoff and ending. Only approved owner speech can supply captions.

## Processing and recovery

The job reuses a one-frame-per-second contact sheet and the private index. It checks the original hash before cutting. It never moves a phone original. On a missing or changed delivery receipt, reconcile the draft before considering a retry.

Private story drafts require 1080 × 1920 at 24 fps, 30 frames per beat and the correct total frame count. The job stores a source-bound Studio plan, private MP4 and receipt. Reviewers verify the Drive bytes and decoded frames at the destination. Publication is a separate owner decision.

The vault's _pipeline folder holds requests, graphs and review receipts. Check the receipt against the uploaded MD5 and the source hashes. Completed inputs are skipped.

PR tests use isolated local rclone storage, generated test patterns, nonmusical test noise and simulated answers. They exercise timing, template changes, refused evidence, receipt visibility, QA failure, resume and duplicate suppression. The live acceptance test still requires an authorized private run, its review receipt and inspection of the actual Drive MP4 with sound on and off.

## Shared story history

The private source of truth for story links is a set of append-only event batches in
`02_INDEXED_VAULT/_pipeline/story-events-*.json`. Each editor writes a fresh batch
with a unique suffix. Repeated identical events collapse. A conflicting event ID, a
shared listing or a product image assigned to different units stops the replay.
Keep these files, source material and generated indexes out of Git.

Run from the production checkout with the existing phone environment and Drive
credentials. During review use the branch linked in #252. The reader only lists
files and reads metadata JSON. The working snapshot is an exclusive local write.

```sh
umask 077
python3 -m unittest discover -s scripts/story_history
python3 scripts/story_history/history.py --drive --out "$HOME/story-$(date +%s).json"
```

Use `--scan /private/scan.json` instead of `--drive` to replay a saved metadata
scan. Supply additional batches via repeated `--events`. Supply a freshly built
`--feed dist/ops/local-feed.json` and current `--posted /private/posted.json`
for shop review. Without these inputs availability or prior posting can remain
unknown. A review candidate is never authority to publish. Recheck live eligibility
in the existing publisher. No schedules, site updates, paid calls or social writes
are part of this command.

**Approved queue (#264, dry run).** Jay approves an output by adding a receipt made with
`approved_queue.approve()` to a private queue file. The receipt is bound to subject, channel, purpose,
caption and ordered media digests. At dispatch time, rebuild history and run
`python3 scripts/story_history/approved_queue.py --history <fresh history> --queue <private queue> --posted <posting log> --as-of <date>`.
Every receipt is rechecked: it must be in review, inside 7 days, unchanged and unposted, Shop posts may use only
available units' product photos, and What_Sold needs a verified sale. The live worker holds when its approval queue is empty. The offline control mode grants no authority.
To bind an exact Shop or What Sold feed revision, supply destination to approve at the time of Jay’s approval.
Use --poster-feed with a private JSON object keyed by current feed ID to export only matching URL and byte receipts.
Older Drive-only approvals cannot be upgraded automatically. The worker independently checks live availability and byte hashes.

**Studio bridge (#270, dry run).** `python3 scripts/story_history/studio_request.py --history <history.json>`
turns each Reel output in review into a Studio request: `motion: b`, notes built only from the events' date,
summary, unit names and recorded paid_cents, and the output's explicitly cleared Drive IDs in order (an index decision or a digest-matched public label; a missing privacy field never clears). It holds outputs
with fewer than two distinct videos, outputs covered by a delivered preview plan or historical plan, and held outputs.
Use `--write /private/studio-request.txt` to prepare a private request outside the checkout. On explicit owner instruction, the existing Studio dispatch can read the private `_pipeline/studio-request.txt` from Drive. No source IDs belong in GitHub. This does not grant publication.

Each batch has an `events` array. Example using fictional identifiers:

```json
{
  "events": [{
    "id": "trip-1/discovery",
    "story": "trip-1",
    "arc": "sourcing",
    "date": "2026-01-15",
    "summary": "Two items from one rack.",
    "evidence": "Owner note and inspected rack clip",
    "units": {"unit-a": {"name": "Item A"}, "unit-b": {"name": "Item B"}},
    "media": [{"role": "context", "id": "rack-drive-id"}],
    "route": {"series": "The_Hunt", "content": "the_hunt", "fmt": "Reel", "payoff": "watch"}
  }]
}
```

Use the capture day in Pacific time for an observation and retain the original
capture timestamp on archive assets. Assign each physical item a stable unit ID.
Subsequent events reuse that ID and can add paid_cents, slug and ebay (string)
once confirmed. Link product details, research and candidate references to a
single unit with `unit`. Only product details can enter a shop draft. Context
belongs to the outing, archive is illustrative and edit means a rendered file.
An edited shot has no bearing on publication or a sale. Receipt IDs come from
the existing poster. No receipt proves a sale on its own.

Read `week` for a rolling seven-day view, `stories` for ongoing threads,
`units` for the full history, and `outputs` for Story Bible routing and holds.
Review pending clips and candidate links against the actual sources. Legacy
shots without stable references remain unresolved. Run again after the next
capture, edit, verified sale or posting receipt. Scheduled ingestion and
automatic reuse by the poster remain outside this review.

### First Look and repeat stories

A photo-only find can be previewed socially before a marketplace listing exists.
Keep the preview ID stable across platforms and across later listing creation.
A social receipt prevents another introduction. It never creates a marketplace
listing. Record an acquisition when paid_cents first appears. Later photography
does not make the purchase new again. Sales and acquisitions outside the weekly
window stay in history. A sold item cannot be a new find.

For private replay, an event may supply first_look on its unit with checked_on
(Pacific date), source, asking_cents, and verified flags for available,
never_listed, first_social_look, eligible and open_to_inquiries. A product photo
must belong to the exact unit. Research screenshots, contextual footage and likely
matches cannot qualify. Missing evidence holds the draft. The dated evidence is
a snapshot, so check again at publication time. No request to post is emitted.

The editorial idea is the moment Jay realizes the preview itself has done the
work of a listing. Use only documented steps. Keep the punchline open for Jay’s
review. No recurring caption has been approved.

## Requested alternate

Only on Jay’s request, the existing Studio request may reference a private rules graph with an alternate field instead of a list of media IDs. Do not commit private evidence to GitHub. The workspace resolves the graph, checks the original MP4 receipt, stages only the same originals, and limits eligibility to the already selected evidence. The regular shared budget applies. A new draft has no publication approval.

## Chapter notes and the library pool (#289)

- **Notes:** Jay's one-tap Shortcut saves `yyyyMMdd_HHmmss_<TYPE>.txt` into TF Intake, containing `<TYPE> | <dictated words>`. The types are MORNING, HUSTLE, HUNT, STORAGE, SUPPLIES, PREP, LISTING, SOLD and DONE. The time in the file name is the clock. Drive upload time never is.
- **Chapters:** a chapter runs until the next note, DONE, or 6 hours. Clips join it by original capture time once they are 15 minutes old. Everything is recomputed on each run, so late notes and late uploads regroup.
- **Hints only:** a HUNT splits into items at gaps of more than 240 s. HUNT and STORAGE suggest their series. PREP, LISTING and SOLD link to a HUNT from the last 14 days on exact words, or record a lead. Nothing reroutes, names a price or claims a sale.
- **Reviews:** unclassified footage stays visible in the private day review. A chapter hint cannot authorize a raw preview.
- **Privacy:** hints and words live in the private `_pipeline/chapters/` receipt. Logs show counts per type only. Code: `scripts/video_chapters.py`.
- **Library pool:** indexed originals in `02_INDEXED_VAULT/<series>/<sha256>/source.MOV` join TF Intake clips under the same eligibility rules, deduped by SHA-256 with the TF Intake copy preferred. Editing copies, exports, previews and the loose My Drive clips stay out.

### Confirmed story runtime (December 16, #317)
The explicit owner bundle consumes its saved story receipt, capture timeline and existing day-memory report. Read the pinned inventory once, fetch only selected digest/MD5 decisions plus global notes/batch labels, and hand that same-run manifest to Studio. Staging independently validates SHA-256 and MD5, with at most three concurrent downloads in original capture order. Do not rebuild history or reclassify other library assets. Speech approval records are read only for these digests; context speech uses one local recognizer, skips screen inserts, reports recognition failures and retains actual source audio. An unavailable transcript is not invented; an owner-bundle recognition failure holds before a paid Director request. A successful recognition with no usable speech is valid. The result receipt distinguishes recognition failures from rendered output. Time the live input, stage, transcription and render steps; do not call a local replay delivery proof.


The shared UTC $2 budget reserves the full configured model bound and reconciles explicit successful-response token usage in an immutable settlement ledger. Timeouts, missing or invalid usage and legacy reservations retain their full charge. The Director makes at most two planning calls (initial and one validation correction); no model fallback on a failed or ambiguous request. A valid owner-bundle plan renders once and goes to owner review without a paid reviewer loop. Non-bundle requests may have one advisory review, never a paid rewrite. Cross-run checkpoint reuse and a smaller safe request-specific reservation are not yet implemented. Jay 2026-12-16 ("no cap"): a confirmed owner bundle's Director calls are never deferred by the daily cap (`openai_budget.owner_render`); they still reserve, settle and count, each bundle renders once with at most two plan calls, and labels and other scheduled callers keep the $2 cap.

### Studio source analysis (December 19)
After checked staging and before speech/Director, the existing Studio job runs `scripts/studio/source_analysis.py`. It delegates to `scripts/video_tools/analyze.py` (FFmpeg proxy, PySceneDetect, auto-editor audio/activity ranges, OpenCV half-second sharpness and Tesseract). Stills use the same sharpness/OCR tools on verified working JPEG or native still bytes. No automatic model or speech/subject-model download is added; existing owner speech and caption permissions stay separate. Music beat and subject tracking are used only by their existing explicit paths.

Each selected original SHA-256 gets one immutable claim and one COMPLETED or FAILED receipt in the existing private Drive `02_INDEXED_VAULT/_pipeline/source-analysis-v1`. A missing result after a claim is terminal FAILED, never a queued rerun. Cache hits require matching original and working-byte identity and receipt digest; the same measured source sheet, half-second scores and analysis are used in Director survey, even after an alias rename. No full library sweep or repeated provider call. OCR text stays private in the receipt; the Director sees candidate seconds, dimensions, scene boundaries, audio activity and inactive ranges, not unverified OCR claims or new clearance. Capture chronology and verified labels remain authoritative. No render or publish from analysis.
