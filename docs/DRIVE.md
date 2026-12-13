# Google Drive: map, rules and cleanup

Every coder (Claude, ChatGPT, Codex, DeepSeek, Dash, others) follows this before adding, moving or deleting
anything in Drive. Drive account: **thriftyflippaz@gmail.com**. Main folder:
[Thrifty Flippaz](https://drive.google.com/drive/folders/1swhlbQDTxVyrIR1T5yRi1SF0ACphTkTp).
A copy of this page sits in that folder as "00 READ FIRST - Drive map and cleanup".

Inventory taken 2026-12-13 by Claude: 349 files (1.23 GB) in 37 folders. 33 of them are extra copies (0.59 GB).

## What's live (don't rename or move: scripts find these by name or ID)

| Folder | Used by | What goes in |
|---|---|---|
| `Thrifty Flippaz/01_RAW_INTAKE` | video pipeline (`scripts/video_intake.py`, `video-pipeline.yml`) | phone videos to edit |
| `Thrifty Flippaz/02_INDEXED_VAULT` (+ `Unsorted_B_Roll`, `_pipeline/archive-delivered`) | video pipeline | sorted originals and edit receipts; the pipeline writes here |
| `Thrifty Flippaz/03_GOLDEN_SNAPSHOTS`, `04_READY_TO_POST` | video pipeline | finished stills and exports |
| `Thrifty Flippaz/06 B-roll (thrift clips for reels)` and `01 Inbox (drop new item photos here)` | video pipeline reads them as archives | old drop folders |
| `TF Hunts` (My Drive top level, ID `1f5AJ2sYbKdPvVdhD4t15OICbdKVBX7yK`) | hunt reels (`scripts/hunt_reels/watch.py`, `hunt-watch.yml`) | a subfolder per shoot |
| `TF Intake` (top level) | only open PR #108 (not merged) | nothing yet |

## Jay's one drop folder: 01 Inbox (Jay 2026-12-13: "one folder of entry for me and a sub folder system that organizes it all by type")

Jay drops everything (photos, videos, screenshots, voice memos, documents) into **Thrifty Flippaz/01 Inbox**. Nothing else.
The **inbox sorter** (`automation/drive/inbox_sorter.gs`, Google Apps Script in organicjason's account, every 10 minutes)
files each upload into `01 Inbox/Videos`, `Photos`, `Screenshots`, `Audio`, `Documents` or `Other`, and trashes exact copies.
The video pipeline scans 01 Inbox with its subfolders, so sorted videos still reach it. No coder adds another drop folder.

Setup (once, at a computer, signed in as organicjason): open https://script.google.com, New project, paste the file,
save, choose `setup` in the function menu, Run, and approve access. To stop it: delete the project's trigger.

## Rules

1. **No copies.** One file lives in one place. To show it somewhere else, use a Drive shortcut, never a copy.
   Scripts that sort footage move files or write a receipt; they don't duplicate originals.
2. **No new top-level folders** and no new folder schemes. Add a folder only inside the map above, and add it to this page in the same change.
3. **Don't rename or move a live folder** without changing every script that uses it in the same PR (search the repo for the name and the ID).
4. **Don't delete anything Jay shot** (photos, videos) unless it's an exact copy (same name and same size) of a file kept elsewhere.
   Everything else that looks outdated goes on the question list below for Jay, never straight to the trash.
5. Drive is storage. The site's photos live in the repo (`public/`); Drive copies of them are backups, not the source.

## Cleanup step 1: exact duplicates (safe; same name and same size)

Keep the first link, trash the others. Kept copy is the one the video pipeline indexes
(`02_INDEXED_VAULT` first, then `06 B-roll`, then `01 Inbox`).
Claude's Drive connector can't trash these (Drive only lets a connector trash files it made), so ChatGPT with
its own Drive access, or Jay, does this step. Trash, don't delete forever: Drive keeps trash 30 days.

| File | Keep | Trash |
|---|---|---|
| IMG_6218.JPG (1 MB) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1KWLpSSF4SBuwi7_5NVkrWoGU8wzILDp3/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1anE_SyryP5wamHBO20pQ2dkgARkqWMwr/view?usp=drivesdk) |
| IMG_6219.JPG (1 MB) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1uT6xWB2WWl8-AzpneDDv-92fCOPCfTam/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1GJ7biDMLrO3P56dUWTbM0IMb3IKpFX1s/view?usp=drivesdk) |
| IMG_6220.JPG (1 MB) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1tFD-BFO1i-6AJ3-16zFyIeCZhZd6ODVA/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1QqX1bseMlJSR-SuFdNhqFBRWFNMsp3ZK/view?usp=drivesdk) |
| IMG_6221.JPG (1 MB) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1jnPWfO_kZFqx4DUZQWwgmrT0EgZOPSs-/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1dOx_JlXKPnD3aV-PoRtNN2mCb_hupnAp/view?usp=drivesdk) |
| IMG_6222.MOV (45 MB) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1eeh4KU-NYFphBHENCDiCvPI-2XzwhGL9/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1t95fTCMwdw_NdUqoMYZJodyK83iw2xKU/view?usp=drivesdk)<br>[06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/173Rh1LVQXpX5kfkOq7vxbilVkdVEaaHs/view?usp=drivesdk) |
| IMG_6237.MOV (9 MB) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1HrfQpQbiAFKkD_R4p0xVxYQ_2zNyjFLm/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1pdFUKyy34kgiOGMBxNxhmkaHryHRcClW/view?usp=drivesdk) |
| IMG_6240.HEIC (1 MB) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1qtwVKU9DudCS1m4I4SEMHs5EL_pe6Sjl/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1fMRr4z_h-aDNZHSVwcX6LMqfzoDFOXFN/view?usp=drivesdk) |
| IMG_6258.MOV (18 MB) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1cilIcGAfi-GdujGM_wbEntauCY19TN_O/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1rJMH9xfhWCNfoCDhZ_rEZnp7H9dd8nOP/view?usp=drivesdk) |
| IMG_6455.MOV (19 MB) | [02_INDEXED_VAULT/Unsorted_B_Roll/2026-12-12_121750_sidewalk_walk_e243e481/IMG_6455_sidewalk_walk_e243e48193b3](https://drive.google.com/file/d/1OZRjvLUHYhHqfQif-yOzHSgHLOEvg8w7/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1sbq5fWY1_NGbdn26DR495NZnwV3FTGmE/view?usp=drivesdk)<br>[06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/18uOO91XwtgWV_GMEBW0j59y-Kk3AELqk/view?usp=drivesdk)<br>[01 Inbox (drop new item photos here)](https://drive.google.com/file/d/15v25MpuHd27msBLAnjKLw2iucd7269ON/view?usp=drivesdk) |
| IMG_6456.MOV (20 MB) | [02_INDEXED_VAULT/Unsorted_B_Roll/2026-12-12_121835_goodwill_sign_dbf90a3a/IMG_6456_goodwill_sign_dbf90a3aff50](https://drive.google.com/file/d/1eSO5J3esPYAWwybulx9QLDe26foQnayP/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1jucCvRFCxyXrd0YR9AMhhES9WbGUjCFE/view?usp=drivesdk)<br>[06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1C76sNMsEjSgX7OqL-I0vaP0rLslq5fov/view?usp=drivesdk)<br>[01 Inbox (drop new item photos here)](https://drive.google.com/file/d/1XVCTjsO2xI1kQ0oUEthPfZuNNtAeeU4w/view?usp=drivesdk) |
| IMG_6457.MOV (47 MB) | [02_INDEXED_VAULT/Unsorted_B_Roll/2026-12-12_121843_store_entry_e52cba54/IMG_6457_store_entry_e52cba54fbf6](https://drive.google.com/file/d/1y0lOSy7XS5Qow9p6D4arsC6P2R9ybe8R/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/178O26SjRplx0VwL2CgXApUKyi0gRrFSB/view?usp=drivesdk)<br>[06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1K72crb8oI3nwyaNudSsTcpqm2PVo7fR7/view?usp=drivesdk)<br>[01 Inbox (drop new item photos here)](https://drive.google.com/file/d/1fX0b6nm44KxAtCXVCe2cvjs1FBH_Tb4t/view?usp=drivesdk) |
| IMG_6459.MOV (51 MB) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1mfm9c0WUrD_pQbGwJNCttz--J10fDAEl/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/19pGQzOcubMvdOFG-A282N-lnoreehREW/view?usp=drivesdk)<br>[01 Inbox (drop new item photos here)](https://drive.google.com/file/d/1d-SZ6c9wFmzeeY0Q0jnllqEc9NHIHlY9/view?usp=drivesdk) |
| IMG_6460.MOV (17 MB) | [02_INDEXED_VAULT/Unsorted_B_Roll/2026-12-12_122020_clothing_rack_06527efe/IMG_6460_clothing_rack_06527efe3b09](https://drive.google.com/file/d/1iR31F853buAOns3J2CAQHrZffxEWbRj0/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1phRMVBc0HFfsMuiMnqbrq376QNYru12u/view?usp=drivesdk)<br>[06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1ikU3yIIng35cIKpJtGHmg9LWZCZMkQqx/view?usp=drivesdk)<br>[01 Inbox (drop new item photos here)](https://drive.google.com/file/d/10MfLlYaWxwBgcIlUEnPhfSkPM73cppeH/view?usp=drivesdk) |
| IMG_6461.MOV (13 MB) | [02_INDEXED_VAULT/Unsorted_B_Roll/2026-12-12_122445_rolling_rack_d0f8506a/IMG_6461_rolling_rack_d0f8506a1ee6](https://drive.google.com/file/d/1VupM6vrTCv-k6BTmkmvJYp8OR0g13yH-/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1YrMh-TUsUS46lQMAuxmmoKaXfEeW7iyB/view?usp=drivesdk)<br>[06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1F2SvmWV83O7E9ITS9NaUbuksBXmTy1Ig/view?usp=drivesdk)<br>[01 Inbox (drop new item photos here)](https://drive.google.com/file/d/11ZMQz2ZM7Zh1zFr4s7qaMDN5GVtxPdeR/view?usp=drivesdk)<br>[01 Inbox (drop new item photos here)](https://drive.google.com/file/d/1U59l70SwcmP6lu7QF9t1z0BYJNfJ5Zyy/view?usp=drivesdk) |
| IMG_6462.PNG (4 MB) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1o65Q9gbByuVljbIhwdZzn_qpaObCUXvy/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1kuLgsDy61D074vRVtJPmHMwTOxHsFdsl/view?usp=drivesdk)<br>[01 Inbox (drop new item photos here)](https://drive.google.com/file/d/18T-qX3W5THTR5r_5lX1tyE1cCVPBLWYX/view?usp=drivesdk) |
| IMG_6463.PNG (1 MB) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1nF7Uu9PM5gPvOa0TwLwv1lY_-gMK6kzT/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1KUYAA-0DaviWBHnuaENIjirU1eXu4MOQ/view?usp=drivesdk) |
| IMG_6464.PNG (2 MB) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1906Rrzbd_dnXzZRRPkBo5-coUVfvBIYE/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1Kqc5kKVyJjX9zoUFUbf6t2HQc3Nv7sl8/view?usp=drivesdk) |
| IMG_6465.PNG (1 MB) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1faabBp8XOZyFZkoVMzPu0FLsSrH0bCvF/view?usp=drivesdk) | [06 B-roll (thrift clips for reels)](https://drive.google.com/file/d/1QHY05lQ_ykEaqOUP-u6Q0dW0Zug5wJYB/view?usp=drivesdk) |
| index.json (0 MB) | [02_INDEXED_VAULT/Unsorted_B_Roll/2026-12-12_121835_goodwill_sign_dbf90a3a/IMG_6456_goodwill_sign_dbf90a3aff50](https://drive.google.com/file/d/1Txfzsg_8nmriK42jFcN4ZU-S8dubSchb/view?usp=drivesdk) | [02_INDEXED_VAULT/Unsorted_B_Roll/2026-12-12_122445_rolling_rack_d0f8506a/IMG_6461_rolling_rack_d0f8506a1ee6](https://drive.google.com/file/d/1xLMbx7xWsRu06r0u3m6oSSY8yq22Rhfi/view?usp=drivesdk) |

## Cleanup step 2: questions for Jay (nothing moves until he answers)

1. **Two video drop folders:** `TF Hunts` (hunt reels, Dec 8) and `01_RAW_INTAKE` (video pipeline, Dec 12) both take phone videos. Which one is the drop folder going forward? The other gets retired in the repo first, then in Drive.
2. **`01 Inbox`: 176 item photos from Nov 30** (uploaded from organicjason). Have these items been listed? If yes, they can go to an archive folder; if no, they're the backlog to process.
3. **`02 Products` (92 photos, Nov 29):** copies of the site's product photos (80 match items still for sale, 12 have no page). Keep as backup, or trash since the site holds the originals?
4. **8 loose files at the top of My Drive** (Dec 8 and Dec 13: IMG_6372, 6374, 6379, 6380, 6383, 6399, 6400, 6470). Which folder do they belong in?
5. **Empty folders:** `03 Past Finds`, `04 Vault & Sold`, `05 Brand`, `02 Products/Stickers` (Nov 29 scheme, never used) and `TF Intake`. Remove them? The empty folders inside `02_INDEXED_VAULT` (Treasure_Acquired, What_Sold, etc.) belong to the video pipeline and stay.

## Cleanup step 3: burn down old files in Jay's other Drive (organicjason@gmail.com)

Jay, 2026-12-13: "duplicates and old files for long gone projects ... anything that looks like a resume, recent, keep,
and any other important docs; everything else burn it down." The thriftyflippaz Drive has no documents or old
projects (checked 2026-12-13), so this applies to **organicjason@gmail.com's My Drive**. Whoever runs it (ChatGPT or Jay):

**Keep:**
- Resumes and cover letters: the newest version of each (trash older drafts of the same one).
- Important documents: ID, tax, bank, legal, contracts, insurance, medical, car, housing, receipts for the business.
- Current work: Thrifty Flippaz, The Heart Revolution, Phil / Healing Haven, and every live folder in the map above.
- Anything Jay starred.

**Trash everything else**, including exact duplicates, old drafts, and files for projects that are over.

**How:**
1. Make a Google Sheet first called "Trashed 2026-12 (undo list)" with name, folder, date and link of every file about to be trashed.
   Then trash them. Use Trash, not "delete forever": Drive keeps trash 30 days, so anything can come back.
2. When unsure whether a file is important, keep it and add it to a short "Ask Jay" list at the top of that sheet. Don't stop the cleanup for it.
3. Leave "Shared with me" alone: those files belong to other people.
4. Add a line to the log below when done: how many files trashed, how much space freed, link to the undo list.

## Log
- 2026-12-13: Map, rules and duplicate list written (Claude). Burn-down rules for organicjason's Drive added (step 3). Nothing moved or trashed yet.
