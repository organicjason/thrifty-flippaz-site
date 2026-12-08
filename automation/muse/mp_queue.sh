#!/usr/bin/env bash
# Posting queue for Dash. State: ~/hooks/state/mp-poster.json
#   mp_queue.sh approve picks.json   Jay said yes: queue today's picks (from marketplace_picks.py --out)
#   mp_queue.sh done <slug> <listing url or id>   posted: records it in the repo (mp_record.sh),
#                                    drops it from the queue, counts it, next post in 3-10 minutes at random
#   mp_queue.sh skip <slug> <why>    couldn't post: drops it, not counted
#   mp_queue.sh clear <slug>         the poster hook is holding <slug> (create gave no id): Dash checked
#                                    my-listings and it did NOT post. Releases the hold; the item stays queued.
#                                    If it DID post, use `done <slug> <url>` instead.
#   mp_queue.sh status
# Hard limits (Jay, to protect the account): max 8 new listings per Pacific day, 3-10 minutes apart.
set -euo pipefail
STATE="$HOME/hooks/state/mp-poster.json"; mkdir -p "$(dirname "$STATE")"
HERE="$(cd "$(dirname "$0")" && pwd)"
today="$(TZ=America/Los_Angeles date +%F)"; now="$(date +%s)"
[ -f "$STATE" ] || echo '{}' > "$STATE"
state="$(jq --arg d "$today" 'if .date != $d then {date: $d, posted_today: 0, next_at: 0, queue: (.queue // []), in_flight: .in_flight, log: []} else . end' "$STATE")"
save() { echo "$1" > "$STATE.tmp" && mv "$STATE.tmp" "$STATE"; }

case "${1:-status}" in
  approve)
    picks="$(jq '[.picks[]]' "${2:?picks.json}")"
    save "$(echo "$state" | jq --argjson p "$picks" '.queue = ([.queue[]] + $p | unique_by(.slug))')"
    echo "queued $(echo "$picks" | jq length) item(s)";;
  done)
    slug="${2:?slug}"; ref="${3:?listing url or id}"
    "$HERE/mp_record.sh" posted "$slug" "$ref"
    gap=$(( 180 + RANDOM % 421 ))
    save "$(echo "$state" | jq --arg s "$slug" --arg r "$ref" --argjson n "$now" --argjson g "$gap" '
      .in_flight = null | .queue = [.queue[] | select(.slug != $s)] | .posted_today += 1 | .next_at = ($n + $g) |
      .log += [{slug: $s, listing: $r, at: $n}]')"
    echo "recorded $slug; next post not before $(date -d "@$(( now + gap ))" +%H:%M)";;
  skip)
    save "$(echo "$state" | jq --arg s "${2:?slug}" --arg w "${3:-}" '.queue = [.queue[] | select(.slug != $s)] | .log += [{slug: $s, skipped: $w}]')"
    echo "skipped ${2}";;
  clear)
    save "$(echo "$state" | jq --arg s "${2:?slug}" 'if .in_flight == $s then .in_flight = null else . end')"
    echo "released ${2}";;
  status) echo "$state" | jq '{date, posted_today, next_at: (.next_at | todate), in_flight, stopped, queued: [.queue[].slug], log}';;
  *) echo "usage: mp_queue.sh approve|done|skip|clear|status" >&2; exit 2;;
esac
