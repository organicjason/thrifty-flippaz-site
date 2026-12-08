#!/usr/bin/env bash
# Muse hook, every 5 minutes: wakes the poster agent for ONE queued Marketplace item when it's time.
# Time = 7:00 AM-9:00 PM Pacific, fewer than 8 posted today, and past next_at (3-10 min after the last post).
# Cheap: no Facebook calls here. The agent posts, then runs: mp_queue.sh done <slug> <listing url>.
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"
STATE="$HOME/hooks/state/mp-poster.json"
[ -f "$STATE" ] || { silent "no queue"; exit 0; }
today="$(TZ=America/Los_Angeles date +%F)"; hm="$(TZ=America/Los_Angeles date +%H%M)"; now="$(date +%s)"
if [ "$hm" -lt 0700 ] || [ "$hm" -gt 2100 ]; then silent "outside posting hours"; exit 0; fi
state="$(cat "$STATE")"
posted="$(echo "$state" | jq --arg d "$today" 'if .date == $d then .posted_today else 0 end')"
next_at="$(echo "$state" | jq --arg d "$today" 'if .date == $d then .next_at else 0 end')"
if [ "$posted" -ge 8 ]; then silent "8 posted today"; exit 0; fi
if [ "$now" -lt "$next_at" ]; then silent "next post not due yet"; exit 0; fi
item="$(echo "$state" | jq -c '.queue[0] // empty')"
[ -n "$item" ] || { silent "queue empty"; exit 0; }
wake "post next marketplace item" "{\"item\": $item, \"posted_today\": $posted}"
