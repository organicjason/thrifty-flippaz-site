#!/usr/bin/env bash
# Every facebook-cli call the Marketplace scripts make, in one place. Sourced, not run.
# VERIFY each against `facebook-cli marketplace ... --help` and one dry run before enabling a hook:
# Claude wrote these from Dash's brief (Dec 8) without seeing the CLI's JSON output. Field names
# below use fallbacks; fix them here once and every script picks it up.
FB="${FB_CLI:-facebook-cli}"

# jq -s normalisation: the CLI prints _meta/event lines next to the data document (Dash, Dec 8).
fb_norm() { jq -sc '[.[] | select(type == "object" and has("data")) | .data] | (.[0] // {})'; }

# Active listings, every page, as [{title, price, listing_id, url}]  (my-listings caps at 20 a page).
# VERIFIED Dec 8 (Dash): output is one JSON doc with .data = [listings], each having
# .listing_id (string), .title, .price as a STRING ("$125" / "CA$45"), .product_url.
# Pagination is --after <paging.cursors.after> (script route); --next-page is a bare flag for
# interactive use and takes no value. Fixed from Claude's original, which passed --next-page "$page"
# and read .listings/.items/.results off the .data array (always empty).
fb_live_listings() {
  local all="[]" after="" out rows next
  for _ in $(seq 1 30); do
    if [ -n "$after" ]; then out="$("$FB" marketplace my-listings --status active --limit 20 --after "$after" 2>/dev/null)" || return 1
    else out="$("$FB" marketplace my-listings --status active --limit 20 2>/dev/null)" || return 1; fi
    rows="$(echo "$out" | jq -sc '[ .[] | select(type == "object") | .data // empty | select(type == "array") | .[] | {
        title: (.title // ""),
        price: ((.price // null) | if type == "string" then (gsub("[^0-9.]"; "") | tonumber? // null) elif type == "object" then (.amount // null) else . end),
        listing_id: ((.listing_id // .id // "") | tostring),
        url: (.product_url // .url // (if (.listing_id // .id) then "https://www.facebook.com/marketplace/item/\((.listing_id // .id) | tostring)" else null end))}]')"
    all="$(jq -c --argjson a "$all" --argjson b "$rows" -n '$a + $b')"
    next="$(echo "$out" | jq -sr '.[] | select(type == "object") | .paging.cursors.after // empty' | head -1)"
    [ -n "$next" ] && [ "$next" != "$after" ] || break
    after="$next"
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
# Fixed Dec 8 (Dash): create returns listing_id flat at top level, no .data wrapper —
# fb_norm dropped it, so the id came back empty and stalled the queue. Look at .data if
# present, else the doc itself. The create output also mixes in plain-text "Uploading..."
# lines, which break jq -s — keep only lines starting with "{" first.
fb_created_id() { grep '^{' | jq -sr '[.[] | select(type == "object") | (.data // .) | (.listing_id // .id // .listing.id // ((.url // "") | capture("item/(?<i>[0-9]+)").i) // empty)] | map(select(. != null and . != "")) | (.[0] // empty | tostring)' 2>/dev/null; }

# Read a listing back: prints the listing object, or fails (non-zero) if it doesn't exist.
# VERIFIED Dec 8 (Dash): the flag is --listing-id (NOT --id), and details come back under
# .listings (array), not .data. A bogus id returns {"listings": []} with exit 0, so this
# errors out explicitly -- otherwise the poster's "verify it posted" check would pass
# for a listing that doesn't exist. Fixed from Claude's original (--id + fb_norm).
fb_details() { "$FB" marketplace listing details --listing-id "$1" 2>/dev/null | jq -e -s '[.[] | select(type == "object") | (.listings // .data // []) | if type == "array" then .[] else . end] | (.[0] // error("listing not found"))'; }
