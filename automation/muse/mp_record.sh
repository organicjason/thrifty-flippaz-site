#!/usr/bin/env bash
# Record a Marketplace listing in the repo, so the site and tomorrow's picks know it's up (or gone).
#   mp_record.sh posted <slug> <listing url or id> [YYYY-MM-DD]
#   mp_record.sh ended  <slug> <listing url or id> [why]
# Writes data/marketplace/marketplace-posted.json on main through the GitHub API (same pattern as the
# sales file). sync-from-main.yml copies it to the live site and runs scripts/apply_marketplace_posted.py.
# Safe to repeat: the same slug + listing is updated, not duplicated. Retries once if the file changed underneath.
set -euo pipefail
REPO="organicjason/thrifty-flippaz-site"
FILE="data/marketplace/marketplace-posted.json"
kind="${1:?posted|ended}"; slug="${2:?slug}"; ref="${3:?listing url or id}"; extra="${4:-}"
case "$kind" in posted|ended) ;; *) echo "first argument must be posted or ended" >&2; exit 2;; esac
lid="$(echo "$ref" | grep -oE '[0-9]{6,}' | head -1 || true)"
[ -n "$lid" ] || { echo "no Marketplace listing id in '$ref'" >&2; exit 2; }
today="$(TZ=America/Los_Angeles date +%F)"

for attempt in 1 2; do
  resp="$(gh api "repos/$REPO/contents/$FILE?ref=main" 2>/dev/null || echo '{}')"
  sha="$(echo "$resp" | jq -r '.sha // empty')"
  current="$(echo "$resp" | jq -r '.content // empty' | base64 -d 2>/dev/null || true)"
  [ -n "$current" ] || current='{"posted":[],"ended":[]}'
  updated="$(echo "$current" | jq --arg kind "$kind" --arg slug "$slug" --arg lid "$lid" --arg today "$today" --arg extra "$extra" '
    .posted //= [] | .ended //= [] | .updated = $today |
    (if $kind == "posted"
      then {slug: $slug, listing_id: $lid, url: ("https://www.facebook.com/marketplace/item/" + $lid + "/"), date: (if $extra == "" then $today else $extra end)}
      else {slug: $slug, listing_id: $lid, url: ("https://www.facebook.com/marketplace/item/" + $lid + "/"), date: $today, why: $extra} end) as $row |
    .[$kind] = ([.[$kind][] | select(.slug != $slug or .listing_id != $lid)] + [$row]) |
    (if $kind == "ended" then .posted = [.posted[] | select(.listing_id != $lid)] else . end)')"
  tmp="$(mktemp)"; echo "$updated" > "$tmp"
  args=(-X PUT "repos/$REPO/contents/$FILE" -f branch=main -f message="Marketplace $kind: $slug ($lid)" -f content="$(base64 -w0 "$tmp")")
  [ -n "$sha" ] && args+=(-f sha="$sha")
  if gh api "${args[@]}" --jq '.commit.sha' ; then rm -f "$tmp"; exit 0; fi
  rm -f "$tmp"; sleep 3
done
echo "could not write $FILE (changed twice underneath, or no access)" >&2; exit 1
