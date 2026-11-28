#!/usr/bin/env bash
# Download listing photos named in data/ebay/photo-list.txt (id index url).
set -u
mkdir -p data/ebay/photos
while read -r id n url; do
  [ -z "$id" ] && continue
  curl -sfL "$url" -o "data/ebay/photos/${id}-${n}.jpg" || echo "fail $id $n"
done < data/ebay/photo-list.txt
ls data/ebay/photos | wc -l
