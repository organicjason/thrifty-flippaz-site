#!/usr/bin/env bash
# Jay's active Marketplace listings -> ~/tf/live.json for marketplace_picks.py --live. Run by the picks task.
set -euo pipefail
HERE="$HOME/tf"; source "$HERE/mp_fb.sh"
out="${1:-$HERE/live.json}"
fb_live_listings > "$out.tmp" && mv "$out.tmp" "$out"
echo "$(jq length "$out") active listing(s) -> $out"
