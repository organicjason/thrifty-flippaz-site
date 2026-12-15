# Phone video pipeline

[The Thrifty Flippaz Way](THRIFTY_FLIPPAZ_WAY.md) sets the acceptance standard. The production job uses TF Intake and the indexed vault. Contact-sheet classification and Studio reserve from one private $2 UTC daily ledger. The two jobs share the production concurrency group. A request that does not fit waits. Keep the original decisions unchanged. Only eligible in-place originals with the old unclassified default can get a new `labels/v2` receipt. Explicit restrictions still apply.

## Production Hunt assembly

The script chooses chronological, non-overlapping evidence windows from the same outing. Studio B supplies the hook, visible details, reveal and sign-off on the 24 fps grid. A private 15-second draft requires 360 decoded frames at 1080×1920. Verify its bytes, scene evidence, captions and ending before claiming success. A bare camera review fails this standard. New Studio plans and MP4s stay in `02_INDEXED_VAULT/_pipeline/previews`.

A phone filename never establishes who spoke. Only Jay can confirm a sole-speaker interval in the access-controlled `_pipeline/owner-speech-v1/<source SHA-256>.json` record. The record requires `version` 1, the same `sha256`, `speaker` and `approved_by` both Jay, `private` false and sorted `ranges` with integer `start_ms`, exclusive `end_ms` and `only_speaker` true. Each span is at most 30 seconds. The runner transcribes only those spans locally and draws only safe complete cues within the actual selected frames. No receipt means no transcript and no voice caption. Story text is separate from speech.

## Earlier 30 fps profiles and offline references

Within a capture group, fit each usable source once in time order. Keep a clean opening of at least 45 frames. Allow short inserts from 18 frames and reserve two end frames for camera timing. Prefer a 4.5 second shot ceiling, relaxing it when there is too little footage. Target 15 seconds, shortening down to 8 seconds. A single long clip can still use the existing highlight sequence. The allocator scores subsecond starts against the cached contact sheet, favors complete supported speech and sharp endings, and never loops a source range.

A waiting batch lacks a clean opening or enough footage. It stays indexed and is reconsidered with new compatible clips. Unrelated sessions remain separate. Errors in files, sale evidence, rendering or upload still fail the job. Inspect the private encoded samples under `_pipeline/previews` alongside the review JSON and delivery hashes. Brightness and contrast checks do not certify privacy. Review the final cut before posting.


> **One media home (Jay 2026-12-15: "I have 100's of videos on my thrifty flipped library so let's use that as the base").** The Thrifty Flippaz library (the shared folder's vault, `Library/` and the two Nov 29 archives) is the base that edits draw from. **TF Intake** stays the phone drop that feeds the library: new clips, photos and chapter notes land there and are indexed into the library, never moved or deleted. Status: production still reads only TF Intake (#288). Widening edits to the whole library is in [joint review #289](https://github.com/organicjason/thrifty-flippaz-site/issues/289). Until it merges, older library clips can't enter new edits.

Today the production [workflow](https://github.com/organicjason/thrifty-flippaz-site/actions/workflows/video-pipeline.yml)
uses only the Thrifty Flippaz **TF Intake** folder. Both the phone job and new
Studio requests check the private source configuration. An inaccessible source
stops work. The shared vault holds historical records, private previews and receipts.
No original moves. A scheduled start can be delayed.

## Existing footage

Currently only files present directly in TF Intake qualify for new edits (to be widened to the whole library per #289). Archive
copies and old requests cannot add clips. The timeline groups by capture
time and merges identical files. For each private draft, compare the
source IDs in its receipt with the intake inventory and check the encoded
MP4 digest. Historical plans can still be replayed separately.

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

The [Story Bible](../config/story_bible.json) names ten content types, six plots and seven executable series. Series routing takes precedence over category defaults. A community-only clip without a matching series stays in B-roll. No invented eighth series. The compiler currently delivers vertical Reels. A reference hash identifies the underlying example, with its original name independent of the style ID.

For an approved change, edit only the relevant JSON settings, increment version, run the offline checks and merge the reviewed change. Keep both names permanent. cut_rhythm_sec sets the bounds for dividing each beat into even shots. badge_duration_frames caps a receipt at the shorter of the configured duration and the actual shot. Spoken captions always cover their entire selected segment. A card that would be unreadable holds the edit. The graph records the selected version and a digest. A mismatched renderer refuses the graph. Finished receipts remain tied to the old version, and the next compilation reads the merged settings. Preserve winning examples separately. Registry effects outside the supported renderer are design references.

## Source evidence

- The legacy JASON_ prefix has no speaker authority in TF Intake. Use verified owner intervals above. A transcription cannot establish identity. Keep private conversations out of intake.
- For a sale episode, use SALE_exact-shop-slug__ followed by the clip name on each related input. JASON_ can precede SALE_. Match one exact verified record in src/data/recent-sales.json. Missing shipping displays as unknown. A guessed item name, asking price or spoken estimate cannot supply a sold price.
- Allow two minutes after upload. Clips up to 180 seconds are grouped by series, item, sale reference and capture gaps under ten minutes, up to twelve clips. Missing capture time leaves a clip separate. Use simple filenames with letters, numbers, spaces, periods, underscores, hyphens or parentheses.
- Every selected shot must fit an evidenced beat. The opening is clean for at least 45 frames at 30 fps. Receipt cards and captions must fit the clear opposite corner. A centered subject needs an explicitly clear corner. An unsupported story waits for evidence.

## Processing and recovery

FFmpeg reads each new source once on the runner for extraction. The [vault](https://drive.google.com/drive/folders/1tSooZ0ax6pw33TV9HsruMVfEbM7N9XZk) caches a 1 fps contact sheet up to 300 KB and mono AAC parts up to 250 KB each. Only marked owner dialogue is eligible for playback. Local speech detection on ordinary hunt and handling clips retains timing and discards unverified words. Fixed rules select the route and frame ranges. An index and move intent preserve the destination across interrupted moves. Only referenced originals are fetched for assembly. No model receives a full video.

The renderer measures the encoded 1080 × 1920 MP4, checks 30 fps, frame count, audio duration, loudness near −14 LUFS, −18 dB speech ducking in the mix and burned-in graphics. Local checks measure brightness and contrast on sampled frames. Sampling cannot certify every frame. Only a passing review can put an MP4 in [Ready to post](https://drive.google.com/drive/folders/1ld0TH7KBWOY0NaqEv9sgBkS-dTAfOPm-). Nothing here posts to social accounts.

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
available units' product photos, and What_Sold needs a verified sale. No queue file means the existing feed
posting runs unchanged. A malformed queue holds everything in it. The publisher is not wired to the queue yet.

**Studio bridge (#270, dry run).** `python3 scripts/story_history/studio_request.py --history <history.json>`
turns each Reel output in review into a Studio request: `motion: b`, notes built only from the events' date,
summary, unit names and recorded paid_cents, and the output's explicitly cleared Drive IDs in order (an index decision or a digest-matched public label; a missing privacy field never clears). It holds outputs
with fewer than two distinct videos, outputs an existing 04_READY_TO_POST plan already covers, and held outputs.
`--write` replaces `config/studio-request.txt`, which starts Studio once merged. Nothing posts.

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

## Chapter notes and the library pool (#289)

- **Notes:** Jay's one-tap Shortcut saves `yyyyMMdd_HHmmss_<TYPE>.txt` into TF Intake, containing `<TYPE> | <dictated words>`. The types are MORNING, HUSTLE, HUNT, STORAGE, SUPPLIES, PREP, LISTING, SOLD and DONE. The time in the file name is the clock. Drive upload time never is.
- **Chapters:** a chapter runs until the next note, DONE, or 6 hours. Clips join it by original capture time once they are 15 minutes old. Everything is recomputed on each run, so late notes and late uploads regroup.
- **Hints only:** a HUNT splits into items at gaps of more than 240 s. HUNT and STORAGE suggest their series. PREP, LISTING and SOLD link to a HUNT from the last 14 days on exact words, or record a lead. Nothing reroutes, names a price or claims a sale.
- **Reviews:** unknown, undelivered clips in one chapter get their own private silent review, which keeps MORNING and HUSTLE footage findable.
- **Privacy:** hints and words live in the private `_pipeline/chapters/` receipt. Logs show counts per type only. Code: `scripts/video_chapters.py`.
- **Library pool:** indexed originals in `02_INDEXED_VAULT/<series>/<sha256>/source.MOV` join TF Intake clips under the same eligibility rules, deduped by SHA-256 with the TF Intake copy preferred. Editing copies, exports, previews and the loose My Drive clips stay out.
