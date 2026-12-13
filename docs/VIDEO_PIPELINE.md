> **Editing is script-only (Jay 2026-12-13: "allowing AI to edit is asking for drift").** `scripts/video_rules.py`
> answers every step the AI providers used to: shots come from the contact sheets (sharp, steady, well-lit seconds,
> filming order), a `SALE_` clip with one verified sale becomes **What Sold**, everything else becomes **The Hunt**
> (15 s, Story_Cut, no item names or prices), captions are Jay's own words via faster-whisper on the runner (JASON_
> clips only), and the final check is measured, not looked at by a model. Same footage in, same cut out, $0.
> Music: free tracks licensed for business use from Openverse (`scripts/music_pull.py`, workflow `music.yml`):
> candidates land in `03_GOLDEN_SNAPSHOTS/music_candidates/`, Jay picks numbers, they go in
> `config/music_approved.json`, and each video gets the next approved track for its style. CC BY credit lines are
> saved next to the video as `<video>.credit.txt`. The AI path stays only behind repo variable `VIDEO_EDITOR=ai`.

# Phone video pipeline

Drop MOV or MP4 files into the private [intake](https://drive.google.com/drive/folders/1V3kQuIBwlO-_Rb2GN8ERyum8d7gHnHRg). The [workflow](https://github.com/organicjason/thrifty-flippaz-site/actions/workflows/video-pipeline.yml) checks at :08 and :38 past each UTC hour. A scheduled start can be delayed. Use Run workflow from the phone for an on-demand check. A green check alone does not establish a delivery.

## Existing footage

In addition to raw intake, the scanner accepts nested MOV and MP4 originals under
`02_INDEXED_VAULT/Unsorted_B_Roll/<group>/<clip>/`, the photo inbox and the old
06 B-roll folder. Originals in these archives stay in place. The runner treats
them as visuals only. Raw intake has priority. Matching MD5s share one preparation.
A conflicting duplicate name in an archive stops the scan. The runner ignores
archive stills, previews, cached derivatives and finished exports.

For private edits completed outside Actions, record a reviewed export in
`02_INDEXED_VAULT/_pipeline/archive-delivered/<source-md5>.json` with md5, sha256,
output (relative to the production root), output_md5 and output_sha256.
The scanner checks the output MD5 against Drive before skipping those archive
inputs. A missing or changed export puts the item on hold. These receipts
are distinct from automated review. Explicit raw intake still allows a re-edit.

## Connect Drive once

On a trusted computer with Python 3, rclone and GitHub CLI authenticated to the
repository, run `python3 scripts/connect_video_drive.py` from the checkout.
Approve Google in the browser. This uses rclone's built-in OAuth client and
requires no Google Cloud client setup. The token permits full access to that
account's Drive. Prefer a dedicated account with access only to the production
folders. The helper checks all four folders, saves the secret directly to
Actions and requests check mode. It will not overwrite an existing secret.
Confirm four readable folders in the GitHub intake job. Scheduled runs can now
prepare media. Leave paid mode off until separately approved.

### Alternative with an owner-managed OAuth client

1. Give the runner a Google OAuth client with a refresh token for the Drive account that can write to the four folders. The ChatGPT Drive connection is separate. For a browser-only grant, use an owner-controlled web OAuth client with the [OAuth Playground](https://developers.google.com/oauthplayground/) redirect URI, use that client's credentials in Playground, request offline Drive access and exchange the authorization code there. Full Drive scope is broad. Prefer an account limited to this production folder. Never paste credentials into chat, logs or this repository.
2. In [Actions secrets](https://github.com/organicjason/thrifty-flippaz-site/settings/secrets/actions), save VIDEO_DRIVE_JSON as one JSON object containing three string fields, client_id, client_secret and refresh_token. The runner writes a temporary private rclone config scoped to the existing folder. Run check. Expect four readable folders. This checks read access only.
3. In [reference assets](https://drive.google.com/drive/folders/1ZWS--YlOTEGulhqIOKtaJ1oZt1S7Gd-d), supply only audio cleared for this use. Story_Cut reads vintage_soul_instrumental.m4a and Proof_Cut reads percussive_crate_dig_beat.m4a. Supply enough duration for the full edit. Missing audio holds the render.
4. Use prepare to create sidecars without spending or moving originals. Paid process mode requires separate owner authorization through the VIDEO_PAID_AUTHORIZED [Actions variable](https://github.com/organicjason/thrifty-flippaz-site/settings/variables/actions) set to true, plus DEEPSEEKAPI2 and CHATGBTAPI secrets. Enabling it authorizes scheduled processing too. Leave it absent for preparation only. Without Drive the run only reports configuration flags.

## Editing defaults

| Archetype | Routes | Standard |
| --- | --- | --- |
| [Story_Cut](../templates/story_cut.json) | Storage, slow inventory, payouts, empty trips and collection follow-ups. Editorial default for Santa Cruz community, photography and Vintage Soul. | 2.2–4.5 seconds per shot. Warm grade, grain, cream and green, four-frame dissolves between unobstructed shots. More room for the supplied bed in pauses. |
| [Proof_Cut](../templates/proof_cut.json) | Treasure and verified sales. Default for ID, maker details and product reveals. Collection episodes use it with a linked sale. | 1.2–2.8 seconds. Clean cuts, true-color contrast, gold and rust. A supported detail can receive a pointer. Verified receipts spring in. |

The [Story Bible](../config/story_bible.json) names ten content types, six plots and seven executable series. Series routing takes precedence over category defaults. A community-only clip without a matching series stays in B-roll. No invented eighth series. The compiler currently delivers vertical Reels. A reference hash identifies the underlying example, with its original name independent of the style ID.

For an approved change, edit only the relevant JSON settings, increment version, run the offline checks and merge the reviewed change. Keep both names permanent. cut_rhythm_sec sets the bounds for dividing each beat into even shots. badge_duration_frames caps a receipt at the shorter of the configured duration and the actual shot. Spoken captions always cover their entire selected segment. A card that would be unreadable holds the edit. The graph records the selected version and a digest. A mismatched renderer refuses the graph. Finished receipts remain tied to the old version, and the next compilation reads the merged settings. Preserve winning examples separately. Registry effects outside the supported renderer are design references.

## Source evidence

- Use a JASON_ filename prefix only on recordings where Jason is the sole speaker. Other clips provide visuals only. A transcription cannot establish identity. Keep private conversations out of intake.
- For a sale episode, use SALE_exact-shop-slug__ followed by the clip name on each related input. JASON_ can precede SALE_. Match one exact verified record in src/data/recent-sales.json. Missing shipping displays as unknown. A guessed item name, asking price or spoken estimate cannot supply a sold price.
- Allow two minutes after upload. Clips up to 180 seconds are grouped by series, item, sale reference and capture gaps under ten minutes, up to twelve clips. Missing capture time leaves a clip separate. Use simple filenames with letters, numbers, spaces, periods, underscores, hyphens or parentheses.
- Every selected shot must fit an evidenced beat. The opening is clean for at least 45 frames at 30 fps. Receipt cards and captions must fit the clear opposite corner. A centered subject needs an explicitly clear corner. An unsupported story waits for evidence.

## Processing and recovery

FFmpeg reads each new source once on the runner for extraction. The [vault](https://drive.google.com/drive/folders/1tSooZ0ax6pw33TV9HsruMVfEbM7N9XZk) caches a 1 fps contact sheet up to 300 KB and mono AAC parts up to 250 KB each. Whisper receives only owner audio parts. DeepSeek selects JSON routes and frame ranges from sheets and timestamped evidence. An index and move intent preserve the destination across interrupted moves. Only referenced originals are fetched for assembly. No model receives a full video.

The renderer measures the encoded 1080 × 1920 MP4, checks 30 fps, frame count, audio duration, loudness near −14 LUFS, −18 dB speech ducking in the mix and burned-in graphics. OpenAI receives sampled rendered JPEGs for independent review. Sampling cannot certify every frame. Only a passing review can put an MP4 in [Ready to post](https://drive.google.com/drive/folders/1ld0TH7KBWOY0NaqEv9sgBkS-dTAfOPm-). Nothing here posts to social accounts.

The vault's _pipeline folder holds requests, graphs and review receipts. Check the receipt against the uploaded MD5 and the source hashes. Completed inputs are skipped. An ambiguous provider response retains its reservation pending reconciliation. Do not clear a reservation to force a retry. Shared guide-worker-state budget holds cap each provider at $1.50 per UTC day across participating jobs. Other work can consume that headroom. A daily cap can delay a run.

PR tests use isolated local rclone storage, generated test patterns, nonmusical test noise and simulated answers. They exercise timing, template changes, refused evidence, receipt visibility, QA failure, resume and duplicate suppression. The live acceptance test still requires an authorized private run, its review receipt and inspection of the actual Drive MP4 with sound on and off.
