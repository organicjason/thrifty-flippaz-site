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

Use the existing scene and launcher, with actual HDRI lighting, paper maps and camera
add-on in the scene's temporary working copy:
```sh
python scripts/studio/effects_library.py native product-reveal "$TF_VFX_LIBRARY" /private/preview.png \
  --frame 48 --hdri studio_small_03 --paper --camera-rig DOLLY \
  --scene-output /private/editable.blend
```
This preserves the calibrated source camera and choreography. The additional official rig
is editable; selecting/animating it is a deliberate editorial step, never an automatic
replacement of the matched camera. The optional BiRefNet still-matte binding is disabled until a network-isolated runtime
passes privacy and image-quality checks; the verified weight is available for that test.
Use Paper001 as physical roughness/normal while retaining the brand cream color. Asphalt001
and Studio Small 09 are available in the same catalog; do not replace actual camera footage
with texture plates. Verify imported materials in new scenes before using them.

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

### Hunt: evidence-bound treatment, not fixture replay

`scripts/studio/hunt_treatments.py SPEC MEDIA WORK OUTPUT.mp4` is a private
review entry point using the verified effects-library root, the existing
spatial-title scene/alpha compositor and Studio renderer. Supply ordered
`moments` with role (`arrival`, `browse`, `inspection`, `exit`), staged
`src` basename, source `at` seconds and `frames` at 24fps.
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
