#!/usr/bin/env bash
# Every facebook-cli call the Marketplace scripts make, in one place. Sourced, not run.
# VERIFY each against `facebook-cli marketplace ... --help` and one dry run before enabling a hook:
# Claude wrote these from Dash's brief (Dec 8) without seeing the CLI's JSON output. Field names
# below use fallbacks; fix them here once and every script picks it up.
FB="${FB_CLI:-facebook-cli}"

# jq -s normalisation: the CLI prints _meta/event lines next to the data document (Dash, Dec 8).
fb_norm() { jq -sc '[.[] | select(type == "object" and has("data")) | .data] | (.[0] // {})'; }

# Active listings, every page, as [{title, price, listing_id, url}]  (my-listings caps at 20 a page).
fb_live_listings() {
  local all="[]" page="" out rows next
  for _ in $(seq 1 30); do
    if [ -n "$page" ]; then out="$("$FB" marketplace my-listings --status active --limit 20 --next-page "$page" 2>/dev/null | fb_norm)" || return 1
    else out="$("$FB" marketplace my-listings --status active --limit 20 2>/dev/null | fb_norm)" || return 1; fi
    rows="$(echo "$out" | jq -c '[(.listings // .items // .results // [])[] | {
        title: (.title // .name // .marketplace_listing_title // ""),
        price: ((.price.amount // .price // .listing_price.amount // .formatted_price // null) | if type == "string" then (gsub("[^0-9.]"; "") | tonumber? // null) else . end),
        listing_id: ((.listing_id // .id // "") | tostring),
        url: (.url // .permalink // (if (.listing_id // .id) then "https://www.facebook.com/marketplace/item/\((.listing_id // .id) | tostring)/" else null end))}]')"
    all="$(jq -c --argjson a "$all" --argjson b "$rows" -n '$a + $b')"
    next="$(echo "$out" | jq -r '.next_page // .next_page_token // .cursor // empty')"
    [ -n "$next" ] && [ "$next" != "$page" ] || break
    page="$next"
  done
  echo "$all"
}

# Create one listing from a pick (JSON) and photo files. Prints the CLI's RAW output (errors included).
fb_create() {
  local pick="$1"; shift
  local args=(marketplace listing create
    --title "$(echo "$pick" | jq -r .title)"
    --price "$(echo "$pick" | jq -r .price)"
    --description "$(echo "$pick" | jq -r .description)"
    --condition "$(echo "$pick" | jq -r .fb_condition)"
    --category "$(echo "$pick" | jq -r .fb_category)"
    --latitude "$(echo "$pick" | jq -r .latitude)" --longitude "$(echo "$pick" | jq -r .longitude)"
    --delivery-type public_meetup)
  local f; for f in "$@"; do args+=(--photo "$f"); done
  "$FB" "${args[@]}" 2>&1
}

# The new listing's id from fb_create's output (empty if none).
fb_created_id() { fb_norm | jq -r '(.listing_id // .id // .listing.id // (.url // "" | capture("item/(?<i>[0-9]+)").i) // empty) | tostring' 2>/dev/null; }

# Read a listing back: prints its normalised details, or fails.
fb_details() { "$FB" marketplace listing details --id "$1" 2>/dev/null | fb_norm; }
