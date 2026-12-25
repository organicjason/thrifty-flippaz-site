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
48 output frames maximum, exact 24fps coverage; raw footage and model output stay private.

```json
{
  "motion": "b",
  "shots": [{
    "piece": "footage", "src": "clip.mp4", "at": 0, "dur": 0.5,
    "output_frames": 12, "camera": "static", "focal": [0.5, 0.5],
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
