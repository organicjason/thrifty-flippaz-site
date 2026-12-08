#!/usr/bin/env bash
# Muse hook, every 5 minutes: posts ONE approved Marketplace item when it's time. No agent turn
# (credit-free); wakes Dash only on a problem, or after every post while MP_POSTER_WATCH=1.
# Due = 7:00 AM-9:00 PM Pacific, fewer than 8 posted today, past next_at (3-10 min after the last post).
# Queue: ~/hooks/state/mp-poster.json, filled by `mp_queue.sh approve` after Jay's yes.
# Safety: an item that may have posted (create ran, no id back) is never retried; Dash checks it.
# Rate limit / 403 / blocked: stops posting for the rest of the day and wakes Dash. No other route.
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"
HERE="$HOME/tf"; source "$HERE/mp_fb.sh"
STATE="$HOME/hooks/state/mp-poster.json"; IMG="$HOME/hooks/state/mp-img"
WATCH="${MP_POSTER_WATCH:-1}"     # 1 = wake Dash after each post to confirm it (first days). 0 = silent.
DRY="${HATCH_HOOK_DRY_RUN:-0}"
[ -f "$STATE" ] || { silent "no queue"; exit 0; }
today="$(TZ=America/Los_Angeles date +%F)"; hm="$(TZ=America/Los_Angeles date +%H%M)"; now="$(date +%s)"
if [ "$hm" -lt 0700 ] || [ "$hm" -gt 2100 ]; then silent "outside posting hours"; exit 0; fi
state="$(jq --arg d "$today" 'if .date != $d then .date = $d | .posted_today = 0 | .next_at = 0 | .stopped = null else . end' "$STATE")"
save() { [ "$DRY" = "1" ] || { echo "$1" > "$STATE.tmp" && mv "$STATE.tmp" "$STATE"; }; }
[ "$(echo "$state" | jq -r '.stopped // empty')" = "" ] || { silent "posting stopped today: $(echo "$state" | jq -r .stopped)"; exit 0; }
[ "$(echo "$state" | jq -r '.in_flight // empty')" = "" ] || { silent "waiting for Dash to check $(echo "$state" | jq -r .in_flight)"; exit 0; }
[ "$(echo "$state" | jq '.posted_today // 0')" -lt 8 ] || { silent "8 posted today"; exit 0; }
[ "$now" -ge "$(echo "$state" | jq '.next_at // 0')" ] || { silent "next post not due yet"; exit 0; }
pick="$(echo "$state" | jq -c '.queue[0] // empty')"
[ -n "$pick" ] || { silent "queue empty"; exit 0; }
slug="$(echo "$pick" | jq -r .slug)"

# Photos: the feed's eBay image URLs -> local files (listing create takes paths). Up to 10.
rm -rf "$IMG/$slug"; mkdir -p "$IMG/$slug"; photos=()
i=0; for url in $(echo "$pick" | jq -r '.images[]' | head -10); do
  i=$((i+1)); f="$IMG/$slug/$i.jpg"
  curl --fail --silent --show-error --max-time 20 -o "$f" "$url" && photos+=("$f") || log "photo $i failed for $slug"
done
if [ "${#photos[@]}" -eq 0 ]; then
  save "$(echo "$state" | jq --arg s "$slug" '.queue |= map(select(.slug != $s)) | .log += [{slug: $s, skipped: "no photo downloaded"}]')"
  silent "skipped $slug: no photo downloaded"; exit 0
fi
if [ "$DRY" = "1" ]; then silent "dry run: would post $slug with ${#photos[@]} photo(s)"; exit 0; fi

# Mark in flight BEFORE the write, so a crash can never lead to a double post.
state="$(echo "$state" | jq --arg s "$slug" '.in_flight = $s')"; save "$state"
out="$(fb_create "$pick" "${photos[@]}" || true)"
if echo "$out" | grep -qiE '429|rate.?limit|too many|403|blocked|temporarily|restrict'; then
  save "$(echo "$state" | jq --arg s "$slug" '.stopped = "Facebook refused: rate limit or block" | .in_flight = null | .log += [{slug: $s, error: "rate limit/block"}]')"
  wake "marketplace poster stopped" "{\"slug\": \"$slug\", \"why\": \"Facebook rate limit or block; posting stopped for today\", \"output\": $(echo "$out" | jq -Rs '.[0:500]')}"
  exit 0
fi
lid="$(echo "$out" | fb_created_id || true)"
if [ -z "$lid" ] || ! fb_details "$lid" >/dev/null; then
  # Unknown outcome: leave in_flight set so nothing posts until Dash looks.
  wake "marketplace poster needs a check" "{\"slug\": \"$slug\", \"why\": \"create gave no listing id I could read back; check my-listings before anything else posts\", \"output\": $(echo "$out" | jq -Rs '.[0:800]')}"
  exit 0
fi
url="https://www.facebook.com/marketplace/item/$lid/"
rec="ok"; "$HERE/mp_record.sh" posted "$slug" "$url" >/dev/null 2>&1 || rec="repo write failed"
gap=$(( 180 + RANDOM % 421 ))
save "$(echo "$state" | jq --arg s "$slug" --arg u "$url" --arg r "$rec" --argjson n "$now" --argjson g "$gap" '
  .in_flight = null | .queue |= map(select(.slug != $s)) | .posted_today = ((.posted_today // 0) + 1) |
  .next_at = ($n + $g) | .log += [{slug: $s, url: $u, at: $n, record: $r}]')"
rm -rf "$IMG/$slug"
if [ "$WATCH" = "1" ] || [ "$rec" != "ok" ]; then
  wake "marketplace item posted" "{\"slug\": \"$slug\", \"url\": \"$url\", \"repo_record\": \"$rec\"}"
  exit 0
fi
silent "posted $slug"
