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
  SAM2_BUILD_CUDA=0 python3 -m pip install -q "git+https://github.com/facebookresearch/sam2.git"
fi
ffmpeg -hide_banner -filters 2>/dev/null | grep -q vidstabdetect || echo "::warning::this ffmpeg has no vidstab; clean.py will fail on stabilize"
