#!/usr/bin/env bash
# Install the video tools on a GitHub runner (ubuntu-latest). Free, open source, CPU only.
#   scripts/video_tools/setup.sh           clean + analyze + render + qa
#   scripts/video_tools/setup.sh --heavy   also rembg, RobustVideoMatting (torch hub), SAM 2 (masks.py)
set -euo pipefail
sudo apt-get update -qq >/dev/null
sudo apt-get install -y -qq --no-install-recommends ffmpeg tesseract-ocr >/dev/null
python3 -m pip install -q --upgrade pip >/dev/null
# CPU torch first (small), so ultralytics doesn't pull the multi-GB CUDA build
python3 -m pip install -q torch torchvision --index-url https://download.pytorch.org/whl/cpu
python3 -m pip install -q pillow pillow-heif fonttools brotli gdown numpy opencv-python-headless \
  scenedetect auto-editor faster-whisper librosa ultralytics
if [ "${1:-}" = "--heavy" ]; then
  python3 -m pip install -q "rembg[cpu]"
  # SAM 2 builds from source (slow); build the wheel once into the cached folder and reuse it
  W="$HOME/.cache/tf-wheels"; mkdir -p "$W"
  python3 -m pip install -q setuptools wheel
  ls "$W"/*.whl >/dev/null 2>&1 || SAM2_BUILD_CUDA=0 python3 -m pip wheel -q --no-deps --no-build-isolation -w "$W" "git+https://github.com/facebookresearch/sam2.git"
  python3 -m pip install -q "$W"/*.whl hydra-core iopath  # the wheel is named sam_2-*.whl
fi
ffmpeg -hide_banner -filters 2>/dev/null | grep -q vidstabdetect || echo "::warning::this ffmpeg has no vidstab; clean.py will fail on stabilize"
