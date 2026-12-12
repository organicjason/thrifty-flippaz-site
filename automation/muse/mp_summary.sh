#!/usr/bin/env bash
# Evening summary text for Jay, from local state only (no Facebook calls). The summary task sends it.
#   mp_summary.sh   -> prints the message
set -euo pipefail
S="$HOME/hooks/state"; TF="$HOME/tf"
today="$(TZ=America/Los_Angeles date +%F)"
poster="$( [ -s "$S/mp-poster.json" ] && cat "$S/mp-poster.json" || echo '{}')"
picks="$( [ -s "$TF/picks.json" ] && cat "$TF/picks.json" || echo '{}')"
pending="$( [ -s "$S/mp-pending.json" ] && cat "$S/mp-pending.json" || echo '{}')"
jq -rn --arg d "$today" --argjson p "$poster" --argjson k "$picks" --argjson w "$pending" '
  ($p | if .date == $d then . else {log: [], posted_today: 0, queue: []} end) as $p |
  [ "Marketplace, \($d)",
    "",
    "Posted today: \($p.posted_today // 0)",
    ($p.log // [] | map(select(.url)) | .[] | "- \(.slug): \(.url)\(if .record != "ok" then " (repo record failed)" else "" end)"),
    (if ($p.queue // []) | length > 0 then "Still queued: \([$p.queue[].slug] | join(", "))" else empty end),
    (if $p.stopped then "Posting stopped: \($p.stopped)" else empty end),
    (if $p.in_flight then "Waiting on a check: \($p.in_flight) (may have posted)" else empty end),
    (if ($p.log // [] | map(select(.skipped)) | length) > 0 then "", "Skipped:", ($p.log[] | select(.skipped) | "- \(.slug): \(.skipped)") else empty end),
    (if ($w | length) > 0 then "", "Promised, waiting on pickup:", ($w | to_entries[] | "- \(.key): \(.value)") else empty end),
    (if ($k.mismatches // [] | length) > 0 then "", "Price differs (site vs live listing):", ($k.mismatches[] | "- \(.title): site $\(.site_price), live $\(.live_price)") else empty end),
    (if ($k.needs_hand_category // [] | length) > 0 then "", "\($k.needs_hand_category | length) item(s) need you to pick the category, e.g. \([$k.needs_hand_category[:3][].title] | join("; "))" else empty end)
  ] | .[]'
