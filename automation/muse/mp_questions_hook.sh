#!/usr/bin/env bash
# Muse hook, every 5 minutes: wakes the buyer-replies agent when a Marketplace buyer's LAST message is
# a question or an offer that Jay hasn't answered yet. Built on Dash's inbox watcher (same CLI, same
# normalising, same 6:30 AM-9:30 PM Pacific window). Separate state file, so the two watchers don't
# move each other's watermarks.
# Set SELF_NAMES to the sender name(s) Jay's own messages show in the CLI ("Jay Sunshine" by default).
# Credit-free replies: when MP_REPLY_SEND=1, a bare "Is this available?" on an item that's still for sale
# (in the site feed) and not promised to another buyer (~/hooks/state/mp-pending.json, kept by Dash) gets
# Jay's answer, "Yes", straight from the script. Everything else wakes Dash. MP_REPLY_SEND=0 (default):
# nothing is sent; every question wakes Dash.
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"
CLI="/opt/hatch/bin/hatch_messenger_cli"
STATE_FILE="$HOME/hooks/state/mp-questions-seen.json"
SELF_NAMES="${SELF_NAMES:-Jay Sunshine}"
DRY_RUN="${HATCH_HOOK_DRY_RUN:-0}"
SEND="${MP_REPLY_SEND:-0}"
FEED_CACHE="$HOME/hooks/state/feed.json"; PENDING="$HOME/hooks/state/mp-pending.json"
mkdir -p "$(dirname "$STATE_FILE")"
# Site feed, refreshed at most hourly (available items only).
if [ ! -s "$FEED_CACHE" ] || [ $(( $(date +%s) - $(stat -c %Y "$FEED_CACHE") )) -gt 3600 ]; then
  curl --fail --silent --show-error --max-time 10 -o "$FEED_CACHE.tmp" https://www.thriftyflippaz.com/ops/local-feed.json \
    && jq -e '.items | length > 0' "$FEED_CACHE.tmp" >/dev/null && mv "$FEED_CACHE.tmp" "$FEED_CACHE" || log "feed refresh failed; using the last copy"
fi
pending="$( [ -s "$PENDING" ] && cat "$PENDING" || echo '{}')"
AVAILABLE_ONLY='^[[:space:]]*((hi|hello|hey)[[:space:],!.]*)?(is (this|it) )?(still )?(available|for sale)[[:space:]?!.]*$'
# Thread name is "Buyer · <listing title>": the item = a feed title equal to, or starting with, the part after " · ".
item_for() {
  local t; t="$(echo "$1" | sed 's/^[^·]*·[[:space:]]*//' | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9]\+/ /g; s/^ //; s/ $//')"
  [ -n "$t" ] && [ -s "$FEED_CACHE" ] || return 0
  jq -r --arg t "$t" '.items[] | (.title | ascii_downcase | gsub("[^a-z0-9]+"; " ") | ltrimstr(" ") | rtrimstr(" ")) as $f
    | select($f == $t or ($t | length >= 20 and ($f | startswith($t)))) | .slug' "$FEED_CACHE" | head -1
}

hm="$(TZ=America/Los_Angeles date +%H%M)"
if [ "$hm" -lt 0630 ] || [ "$hm" -gt 2130 ]; then silent "outside reply hours"; exit 0; fi

"$CLI" sync both --since-days 2 >/dev/null 2>&1 || { log "messenger sync failed"; silent "messenger sync failed"; exit 0; }
threads="$("$CLI" threads --folder mplace --limit 50 2>/dev/null | jq -sc '[.[].data.threads // [] | .[]] | unique_by(.conversation_id)')" \
  || { log "threads fetch/parse failed"; silent "threads fetch failed"; exit 0; }
state="$( [ -f "$STATE_FILE" ] && cat "$STATE_FILE" || echo '{}')"

# Questions and offers: a question mark, availability, size/measurements, pickup, shipping, price, offers.
ASK='\?|available|still have|still for sale|size|measure|dimension|how (big|tall|long|wide|old)|pick ?up|ship|deliver|price|firm|obo|offer|would you take|take \$|\$[0-9]|interested'
SYSEVENT='named the group|changed the group photo|marked the listing as|started this chat'

items="[]"; new_state="$state"
for cid in $(echo "$threads" | jq -r --argjson s "$state" '.[] | select((.updated_at|tonumber) > (($s[.conversation_id] // 0)|tonumber)) | .conversation_id'); do
  upd="$(echo "$threads" | jq -r --arg c "$cid" '.[] | select(.conversation_id==$c) | .updated_at')"
  name="$(echo "$threads" | jq -r --arg c "$cid" '.[] | select(.conversation_id==$c) | (.name // "")')"
  msgs="$("$CLI" messages --cid "$cid" --limit 20 2>/dev/null | jq -sc '[.[].data.messages // [] | .[]] | unique_by(.message_id) | sort_by(.timestamp|tonumber)')" || continue
  new_state="$(echo "$new_state" | jq -c --arg c "$cid" --argjson u "$upd" '.[$c] = $u')"
  # Only when the buyer spoke last (Jay or Dash hasn't answered) and that last message asks something.
  last="$(echo "$msgs" | jq -c --arg sys "$SYSEVENT" '[.[] | select(((.body // "") | test($sys; "i")) | not)] | last // empty')"
  [ -n "$last" ] || continue
  sender="$(echo "$last" | jq -r '.sender_name // ""')"
  if echo "$SELF_NAMES" | tr ',' '\n' | grep -qixF -- "$sender"; then continue; fi
  if echo "$last" | jq -e --arg p "$ASK" '(.body // "") | test($p; "i")' >/dev/null; then
    body="$(echo "$last" | jq -r '.body // ""')"
    slug="$(item_for "$name")"
    if [ "$SEND" = "1" ] && [ "$DRY_RUN" != "1" ] && [ -n "$slug" ] \
       && echo "$body" | grep -qiE "$AVAILABLE_ONLY" \
       && [ "$(echo "$pending" | jq -r --arg s "$slug" '.[$s] // empty')" = "" ]; then
      if printf 'Yes' | "$CLI" send --cid "$cid" --text-stdin >/dev/null 2>&1; then
        log "answered availability: $slug ($cid)"; continue
      fi
      log "send failed for $cid; waking Dash"
    fi
    recent="$(echo "$msgs" | jq -c '[.[-8:][] | {at: .timestamp, sender: (.sender_name // ""), body: ((.body // "") | .[0:300])}]')"
    items="$(echo "$items" | jq -c --arg c "$cid" --arg n "$name" --arg s "$slug" --argjson m "$recent" '. + [{conversation_id: $c, name: $n, slug: (if $s == "" then null else $s end), recent: $m}]')"
  fi
done
[ "$DRY_RUN" = "1" ] || { echo "$new_state" > "$STATE_FILE.tmp" && mv "$STATE_FILE.tmp" "$STATE_FILE"; }
if [ "$(echo "$items" | jq length)" -gt 0 ]; then wake "marketplace buyer questions" "{\"items\": $items}"; exit 0; fi
silent "no unanswered buyer questions"
