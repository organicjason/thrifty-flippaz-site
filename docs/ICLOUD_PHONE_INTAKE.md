# iCloud selected phone intake (manual pilot, #296)

One new transport replaces the failing iOS Drive share sheet. No editor, paid
model, rerender, new storage hierarchy, or publishing change.

- Phone: create a **regular** Photos album named `TF Studio Queue`. Select only
  the wanted originals in the camera roll and use Photos' native Add to Album
  action, which adds existing assets without copying them. Do not use a public
  or Shared Album. For the first proof, select ten new videos, lock during
  synchronization, interrupt connectivity, reconnect, leave the phone locked.
  Do NOT delete the originals. The existing shortcut's encode/share action is
  not part of this transfer: re-encoding changes digests and can make copies.
- Source: Rclone v1.74+ has read-only iCloud Photos support. This workflow pins
  v1.76.1. Scope reads to `icloudphotos:PrimarySync/TF Studio Queue/`, no broad
  camera-roll import. A missing album, missing credentials, ambiguous filename
  or changed file length fails closed.
- Destination: existing private capture-source receipt pins TF Intake through
  `video_source.intake_remote`; the bridge uses the existing `VIDEO_DRIVE_JSON`
  or video OAuth secrets. The existing receipt folder contains one pre-created
  `icloud-intake-state.json`, bound by ID digest; it is the single writer's
  durable reservation ledger. Do not create or rename another copy or reset it.
  All credentials, source names, asset keys, hashes, IDs and media stay out of
  public GitHub logs and files. No source deletion, uploads of partial local
  files, or name-only dedupe. Exact original bytes are preserved.
- The bridge SHA-256/MD5 hashes each downloaded original; it uses an existing
  exact TF Intake object if present or obtains a Google-generated ID and writes,
  then reads back, the reservation before it creates a resumable upload. A lost
  final response is checked by ID before a retry. A dropped upload requests the
  committed byte range during that run; a runner crash/expired session may
  restart the file with the **same** reserved ID. It never deliberately
  allocates another ID for the digest. Missing verified files are a hold, not
  silently recreated. Independent software uploading/re-encoding the same
  capture by another route is not detected as the same bytes; stop using the old
  bulk share sheet for the selected cohort.
- Apple authentication: Rclone needs the owner's ordinary Apple account
  password and trusted-device 2FA (not an app-specific password), and its trust
  token can expire after roughly 30 days. This is **broad account credential
  access**, despite the script limiting reads to the album; no password or
  config may be pasted into chat, committed to the repository or included in
  artifacts. Use a trusted owner-controlled terminal with Rclone 1.76.1:
  `rclone config`, create only remote `icloudphotos` (type `iclouddrive`,
  service `photos`), enter credentials and 2FA directly, and set the config
  encryption password. Confirm with
  `rclone lsjson 'icloudphotos:PrimarySync/TF Studio Queue/' --files-only`.
  The owner must explicitly approve using the encrypted config and decryption
  passphrase as secrets in a restricted Actions environment `icloud-intake`
  (production/cloudflare only); never print them. Secrets are named
  `TF_ICLOUD_RCLONE_CONF` and `TF_ICLOUD_RCLONE_PASS`. Repository/workflow
  administrators can run code accessing environment secrets, so if this is
  unacceptable use the bridge on a trusted private host instead. Do not store
  Apple credentials in a public repository file, use a public login tunnel,
  or expose a web UI accepting a password.
- Manual check first: after reviewed merge and owner setup, run iCloud selected
  phone intake on production/cloudflare with mode check; verify ten selected.
  Then mode transfer, inspect ten matching unique full files in TF Intake;
  repeat with the same selected album and require zero new files. Retry an
  actual interrupted locked-phone sync; confirm missing captures arrive,
  and that Apple capture times are retained in the existing index. No schedule
  or auto-delete until real proof. The local test is a fault-injection test, not
  proof of connectivity/device behavior. A scheduled workflow after successful
  proof must continue full album reconciliation rather than cap old unfinished
  files or use a date cutoff.
