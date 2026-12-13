#!/usr/bin/env bash
# Upload the verified static release from the checked-out repository root.
set -euo pipefail
ossutil=$1
bucket=$2
staging=$(mktemp -d)
trap 'rm -f -- "$staging"/*; rmdir -- "$staging"' EXIT
short_cache='public, max-age=60, s-maxage=300'
immutable='public, max-age=31536000, immutable'

upload_compressed() {
  local source=$1 target=$2 type=$3 cache=$4
  shift 4
  local packed="$staging/$(basename "$target").gz"
  gzip -n -9 -c "$source" > "$packed"
  "$ossutil" cp -f "$@" \
    --meta "Content-Encoding:gzip#Content-Type:$type#Cache-Control:$cache" \
    "$packed" "$bucket/$target"
}
upload_plain() {
  "$ossutil" cp -f --meta "Content-Type:$3#Cache-Control:$4" "$1" "$bucket/$2"
}

"${THORADAR_PYTHON:-python3}" -c '
import json
import sys
from pathlib import Path
manifest = json.loads(Path("data/v2/manifest.json").read_bytes())
for day in manifest["days"].values():
    sys.stdout.buffer.write((day["path"] + "\n").encode("ascii"))
' > "$staging/day-paths"
while IFS= read -r shard; do
  if result=$("$ossutil" stat "$bucket/$shard" 2>&1); then
    printf 'Existing immutable object %s\n' "$shard"
    continue
  fi
  if [[ "$result" == *"read acl permission"* ]]; then
    printf 'Existing immutable object (no GetObjectACL) %s\n' "$shard"
    continue
  fi
  if [[ "$result" != *NoSuchKey* ]]; then
    printf 'Unable to determine immutable object state: %s\n%s\n' "$shard" "$result" >&2
    exit 1
  fi
  upload_compressed "$shard" "$shard" application/json "$immutable" --update
done < "$staging/day-paths"

for asset in assets/*; do
  case "$asset" in
    *.css) upload_compressed "$asset" "$asset" text/css "$short_cache" ;;
    *.js) upload_compressed "$asset" "$asset" application/javascript "$short_cache" ;;
    *.json) upload_compressed "$asset" "$asset" application/json "$short_cache" ;;
    *.html) upload_compressed "$asset" "$asset" text/html "$short_cache" ;;
    *) "$ossutil" cp -f "$asset" "$bucket/$asset" ;;
  esac
done
for name in 1d 7d 30d 90d; do
  shard="data/v2/index/$name.json"
  upload_compressed "$shard" "$shard" application/json "$short_cache"
done
upload_plain llms.txt llms.txt "text/plain; charset=utf-8" no-cache
upload_plain agent.md agent.md "text/markdown; charset=utf-8" no-cache
for file in api/v1/*.json; do
  upload_compressed "$file" "$file" application/json no-cache
done
upload_plain feed.xml feed.xml application/rss+xml no-cache
upload_plain thoradar-skill/README.md thoradar-skill/README.md "text/markdown; charset=utf-8" no-cache
upload_plain favicon.ico favicon.ico image/x-icon "$short_cache"
upload_plain robots.txt robots.txt text/plain "$short_cache"
upload_plain sitemap.xml sitemap.xml application/xml "$short_cache"
for file in google*.html; do
  if [[ -f "$file" ]]; then upload_compressed "$file" "$file" text/html "$short_cache"; fi
done
upload_compressed sw-retire.js sw-retire.js application/javascript no-store
upload_compressed sw-retire.js sw.js application/javascript no-store
upload_compressed data/v2/manifest.json data/v2/manifest.json application/json "$short_cache"
upload_compressed index.html index.html text/html no-store
