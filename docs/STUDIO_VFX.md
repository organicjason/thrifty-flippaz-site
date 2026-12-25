# Studio VFX — private native asset library

One existing Studio renderer; no new scheduler, paid service, renderer, or publication path.
The private effects archive contains the original 31 Canvas nodes and four native Blender
recipes. The v2 archive adds the official Blender 4.2+ Add Camera Rigs 1.9.2, Poly Haven
Studio Small 03/09 HDRIs and ambientCG Paper001/Asphalt001 material packs. The source
and model file URLs, byte counts, checksums and licenses are in
[`external_vfx_assets.json`](../scripts/studio/external_vfx_assets.json).
The original v1 archive remains valid. Neither archive nor media/weights belong in Git.

## Install and verify (private working checkout)

Use Blender 4.3.2, Node and the existing Studio runtime. For model calls use an isolated
Python 3.12 environment with Studio requirements and CPU torch:
```sh
python3 -m venv .venv-vfx
. .venv-vfx/bin/activate
python -m pip install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r scripts/studio/requirements.txt -r scripts/studio/requirements-vfx.txt
python scripts/studio/effects_library.py install /private/TF-Effects-Library-v2.zip /private/tf-effects
export TF_VFX_LIBRARY=/private/tf-effects
npm install --prefix "$TF_VFX_LIBRARY/kit" --no-save --package-lock=false @napi-rs/canvas@0.1.100
python scripts/studio/external_vfx.py install
python scripts/studio/external_vfx.py verify
python scripts/studio/effects_library.py list
```
Installer is explicit and checks each immutable source file SHA-256; render never fetches
weights. Install only needed groups with `--group sam2`, `--group tapir`, `--group depth`,
`--group video-depth`, `--group birefnet`, `--group camera`, `--group lighting` or
`--group materials`. Use `--source /private/downloaded-cache` to import already downloaded
matching files. Torch inference is CPU-only in this trial; HF offline and telemetry opt-out are explicit.
BiRefNet weights were downloaded and verified, but its ONNX runtime attempted unexpected
outbound Microsoft traffic despite telemetry opt-out. The cutout path is disabled and
ONNX/rembg are not part of the Studio model requirements. No external inference API.

## Use the normal Studio renderer

Create a private reviewed shot in the same Studio plan; normalized seed points refer to
the first rendered (cropped/framed) frame, not the original source pixel coordinates.
Plan data is editor-authored, not a live AI Director default. Every analysis is bounded to
60 output frames (two seconds) maximum, exact 30fps coverage; raw footage and model output stay private.

```json
{
  "motion": "b",
  "shots": [{
    "piece": "footage", "src": "clip.mp4", "at": 0, "dur": 0.5,
    "output_frames": 15, "camera": "static", "focal": [0.5, 0.5],
    "vfx": {
      "analysis": {
        "track_points": [[0.46, 0.40]],
        "mask_point": [0.46, 0.40], "holdout": true,
        "depth_provider": "video-depth-anything-small",
        "focus_point": [0.46, 0.40], "focus_strength": 0.6
      },
      "nodes": [{"id": "reticle.target", "track_point": 0, "x": 250,
                 "y": 384, "w": 190, "h": 240, "progress": 1}]
    }
  }]
}
```
Run `python scripts/studio/render.py plan.json /private/media /private/review.mp4`.
Use any subset of analysis keys. Tracker visibility suppresses hidden tracked nodes;
mask holdout applies to the selected VFX layer, and depth drives relative photographic
defocus without claiming a 3D camera solve or metric depth.
One-shot analysis cache keys hash source bytes, exact shot/camera inputs, model lock and
adapter/renderer versions. Editing a node position/animation or focus strength does not
change model input. Changing shot/crop/seed/provider does. Cached analysis is private.
No overlay on reviewed owner-screen evidence. No silent fallback on missing requested model.

## Native assets

The four registered native Blender scenes are saved authoring examples with bundled media, not production-ready rigs for arbitrary footage. The existing catalog marks three as fixture-only. Explicit diagnostic replay requires `--fixture`:
```sh
python scripts/studio/effects_library.py native spatial-title "$TF_VFX_LIBRARY" /private/preview.png --frame 12 --fixture
```
The legacy product-reveal scene is rejected because of the embedded paper card and
sample plate. Its archive and dependency bindings are preserved for authoring
diagnosis; native replay is blocked even with `--fixture`. Do not use it in production
or quietly substitute its original sample. The registered HDRIs, PBR maps and camera
rig remain available independently; the old material/camera binding test does not
establish a reusable scene for new footage. The Canvas node and real-footage analysis
paths are unchanged. No asset files were moved or deleted.

## Bounded real-footage verification

On a CPU-only test checkout, the existing Studio renderer exported actual owner product
footage to 1080x1920, 24fps: TAPIR (8 frames, 20s), SAM2 holdout (4 frames, 72s),
relative still-depth defocus (8 frames, 51s) and temporal-depth defocus (8 frames, 64s).
Independent TAPIR inference returned 32/32 visibility estimates across 4 points × 8 frames.
SAM2 output 8 finite masks; the body seed retained the body but did not capture the whole
cape. The model lacks the optional CUDA postprocessing on CPU. No ground-truth motion or
depth/segmentation accuracy benchmark and no full-length production test yet.
A Blender frame of the existing product reveal rendered with the HDRI/paper maps and
a packed scene containing the official Dolly rig. Original camera remained active.
These are private capability tests, not final creative output or live workflow delivery.

Paid Instant Compositor, license-gated ActionVFX and Blender-version-incompatible packs
remain outside this install. No purchase or Blender upgrade.

## Owner-shot optical acquisition (review only)
Register the existing native optical rig as `optical-acquisition`, not a fixture
or an automatic Director reference. The supplied private recipe must include
the actual source, stabilized and motion-interpolated plate, track evidence,
editable native scene, sparse choreography, and checksum manifest. The sealed
core library is verified separately; no source or scene bytes enter Git.
```sh
python scripts/studio/effects_library.py native optical-acquisition "$TF_VFX_LIBRARY" /private/review.mp4 \
  --recipe /private/owner-shot --recipe-sha256 SHA256_OF_RECIPE_MANIFEST \
  --scene-output /private/editable/Optical-Acquisition.blend
```
The source adapter reuses Studio's `snap_in` time map with dense FFmpeg optical
interpolation, so the source decelerates into the real held inspection frame.
The established native camera/geometry/type controls use only sparse
auto-clamped Bezier keys and Blender motion blur. The final Studio shot uses
`camera: "static"` to preserve authored camera movement without applying a
second push. No new graphics renderer. Require fresh source tracking and
choreography for another shot; this is a private recipe, not full automatic
content treatment or volumetric reconstruction.


### Hunt: evidence-bound treatment, not fixture replay

`scripts/studio/hunt_treatments.py SPEC MEDIA WORK OUTPUT.mp4` is a private
review entry point using the verified effects-library root, the existing
spatial-title scene/alpha compositor and Studio renderer. Supply ordered
`moments` with role (`arrival`, `browse`, `inspection`, `exit`), staged
`src` basename, source `at` seconds and `frames` at 30fps (a native-title arrival needs 34).
An arrival with a reviewed `plane` (`corners` in 540×960 TL/TR/BR/BL order,
approximate width/height `aspect`, optional `focal_px`) regenerates the
native camera animation from actual optical flow; failed pose quality stops
the review, rather than replaying bundled footage. The Blender scene's
original typography, lighting and reveal curves remain in use. A reviewed
inspection `point` (normalized xy at the first frame) enables existing TAPIR
reticle/loupe nodes. Roles without evidence pass through cleanly. Original
source audio is preserved through Studio. This is a planar approximation,
not full camera reconstruction, automatic moment detection, or editorial
approval. No private input or generated video is committed. Product-reveal
remains rejected, and other native scenes remain fixture-only.

**Surface-matched title variant.** Add `"surface": "concrete"` (or
`"asphalt"`) to the reviewed arrival plane. Studio rectifies the actual
first-frame surface using the approved corners and extracts a robust median
color and fine grain; coarse illumination and extreme debris contrast are
suppressed. The generated, shot-private color/height maps are bound to the
existing native title using fixed world-plane coordinates, a rough dielectric
material, subtle bump, and reduced extrusion/height. Existing camera motion,
type, bevel, light rig, shadow catcher, compositing and other Studio moments
are retained. Omitting surface preserves the brass treatment. Concrete is
the real-footage review case; asphalt is a parameter profile, not yet visually
qualified. These photo-derived maps are approximations, not measured PBR
scans, and the surface type and plane must be reviewed rather than inferred.


## Execution quality: preview and final

`quality_profiles` in `scripts/studio/effects_catalog.json` is the only place these values live.
A plan, Hunt spec or `effects_library.py native --profile` names `preview` or `final`; no name means
`final`, and an unknown name stops. Preview is for looking at timing and never passes delivery.

| Setting | preview | final |
|---|---|---|
| Cycles samples / noise threshold | 32 / 0.1 | 128 / 0.01, adaptive |
| Denoise | OpenImageDenoise | OpenImageDenoise, albedo + normal; footage plate layer never denoised |
| Native frame size | 50% | 1080x1920, 16-bit PNG |
| SAM2 / TAPIR / video depth input | 270x480 / 256 / 224 | 1080x1920 soft mask / 512 / 392 |
| Track jump withheld above | 24 px | 8 px (delivery pixels) |
| Plane tracking / camera error limit | 4 / 24 px | 1.5 / 4 px (delivery pixels) |
| H.264 | veryfast, CRF 23 | slow, CRF 16, closed 2 s GOP, 25 Mb/s cap |
| Technical acceptance | off | required |

- One clock: `FPS` in `scripts/studio/motion.py` is 30. Benchmark cues stay written in their measured 24 fps frames and
  are scaled by time. Native scenes keep their 24 fps keys; Blender's time remapping plays them at the same speed.
  A plan from another clock is refused; saved 24 fps effect recipes go through `effects_library.retime_plan`.
- SAM2.1 tiny is kept: the pinned README lists 76.5 for tiny and 76.6 for small on SA-V. SAM2 resizes
  every input to 1024x1024, so full-size frames cost the same as 270x480.
- Colour: RGB is encoded with the BT.709 matrix and tagged. Untagged HD sources are read as BT.709. HDR goes
  through the existing tone map; if it cannot run, the render fails.
- Precision: camera and grade run above 8 bits and round once. Plates between FFmpeg and Blender are lossless 4:4:4.
  The sealed `compose.sh` keeps its own encoder; its output is measured in the hosted preflight.
- Sound: composed mixes go to -14 LUFS integrated, limited to -2 dBTP so the AAC file stays under -1. Gain is
  bounded to 12 dB and silence is never boosted. Platforms do not publish a target; -14 is common practice.
- Acceptance (`scripts/video_tools/qa.py`, called by `render.py`): size, frame count and rate, codec, colour tags,
  clean decode, black/frozen spans compared with the source, sound sync, loudness, true peak, bitrate and file layout.
  The report is sealed in the plan. A failed file is kept as `*.rejected.mp4`; `seal` refuses anything else.
- Blender must be the official 4.3.2 build. Ubuntu's 4.0.2 package has no denoiser, and the tool check rejects it.
- Measurement keys include these settings, so shot measurements made at the old size are not reused for final
  renders. Immutable original-source receipts are unaffected and are never re-run.

## Context continuity and readiness (no footage test)

Run the existing source adapter's read-only preflight before staging:
`python scripts/studio/source_analysis.py --check-tools --with-vfx` in the existing private
environment, with the checksum-pinned YOLO11n weights (`YOLO_MODEL`), local base.en snapshot,
and `TF_VFX_LIBRARY`. It verifies the required source executables, imports, model files,
registered VFX assets, Blender and exact Canvas package. No inference, claim, paid request or
render. The existing Studio owner-only workflow provisions the source dependencies and runs
the complete source/OCR/VFX check before staging after provisioning the exact private effects archive and checksum-locked assets. Hosted execution is not yet verified.

One content-addressed source-analysis-v1 receipt preserves technical measurements, contact sheet,
OCR candidates, and timed multi-object detector candidates. Existing receipts without detector
data remain immutable and report legacy_not_measured; never analyze again implicitly. Reviewed
semantic labels and owner-provided context remain authoritative; YOLO evidence is a candidate,
not proof of identity, activity or absence. A completed speech scope is stored in the same
private cache by source hash, context/verified-caption scope and exact approval hash. A changed
approval is a different scope; unidentified speech never becomes owner captions. Empty successful
results stay explicit; errors/interrupted claims fail terminally.

The Director must consume every staged source. It receives actual label/moment context plus
bounded candidate data and the contact sheet, and the completed private plan stores
source_context_handoff with that evidence plus exact full receipt hashes/keys, label manifest,
source/working bytes and speech receipt references. Existing descriptions, objects, indexed moments and scoped speech
are retained and verified rather than reclassified. The render boundary and seal both verify
this contract; missing or changed sources, measured fields or speech references block. Complete
raw measurements stay in the immutable cache, not just the bounded Director packet. No new
analysis on replay. The admitted edit spans and approved VFX seeds remain distinct from detector
guesses; dense depth, tracking, mask and surface/camera measurements continue through the existing
shot-specific bridge/cache and previously verified native tools.

Local dependency/asset preflight and fixture-only contract checks are readiness evidence, not
an actual new media run or a creative quality pass. The deterministic context resolver selects only qualified timed optical/relative-depth seeds; no automatic native plane/material selection or semantic model retry. BiRefNet remains intentionally disabled; legacy rembg/RVM are not
qualified as Studio providers. A separately authorized real private input is required for
full end-to-end verification. Do not rerun completed source or speech receipts.

Field-by-field source/index/shot consumption audit: [STUDIO_CONTEXT_HANDOFF.md](STUDIO_CONTEXT_HANDOFF.md).
The existing capture and moment indexes now project into both staging routes; compiled shot
windows retain full-receipt selection references. Exact VFX arrays are sealed with private
content references, and safe OCR candidates are passed without raw arbitrary text.


The draft Studio resolver uses saved native OCR geometry and stable detector observations only on qualified source windows. It routes to the existing Hunt optical recipe and TAPIR/SAM2/Video Depth Anything bridge, retains decision and execution evidence, and stores exact dense arrays in the private source-analysis-v1/spatial-v1 cache when configured. No guessed plane, new renderer or synthetic graphic substitute is introduced. Native Blender scene binding still needs an independently reviewed plane and canonical source window. The hosted workflow remains undispatched; fixture and local preflight evidence is not a footage-quality claim.
