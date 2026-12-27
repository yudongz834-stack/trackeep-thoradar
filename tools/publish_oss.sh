#!/usr/bin/env bash
# Upload the verified static release from the checked-out repository root.
# Strictly ordered in 3 waves:
#   Wave 1 (bounded parallel): immutable day shards, frontend assets, static metadata, SW retire
#   Wave 2 (bounded parallel): mutable indexes, APIs, feeds, agent docs, boot.json, manifest.json
#   Wave 3 (strictly last, sequential): index.html
set -euo pipefail
ossutil=$1
bucket=$2
max_jobs=${THORADAR_OSS_JOBS:-6}
if ! [[ "$max_jobs" =~ ^[1-9][0-9]*$ ]]; then
  max_jobs=6
fi
staging=$(mktemp -d)
trap 'rm -rf -- "$staging"' EXIT
short_cache='public, max-age=60, s-maxage=300'
immutable='public, max-age=31536000, immutable'

upload_compressed() {
  local source=$1 target=$2 type=$3 cache=$4
  shift 4
  local safe_name=${target//\//__}
  local packed="$staging/${safe_name}.gz"
  gzip -n -9 -c "$source" > "$packed"
  "$ossutil" cp -f "$@" \
    --meta "Content-Encoding:gzip#Content-Type:$type#Cache-Control:$cache" \
    "$packed" "$bucket/$target"
}
upload_plain() {
  "$ossutil" cp -f --meta "Content-Type:$3#Cache-Control:$4" "$1" "$bucket/$2"
}

wave_pids=()
wait_wave() {
  local rc=0 pid
  for pid in "${wave_pids[@]}"; do
    if ! wait "$pid"; then
      rc=1
    fi
  done
  wave_pids=()
  return "$rc"
}
run_bg() {
  "$@" &
  wave_pids+=("$!")
  if (( ${#wave_pids[@]} >= max_jobs )); then
    wait_wave
  fi
}

"${THORADAR_PYTHON:-python3}" -c '
import json
import sys
from pathlib import Path
manifest = json.loads(Path("data/v2/manifest.json").read_bytes())
for day in manifest["days"].values():
    sys.stdout.buffer.write((day["path"] + "\n").encode("ascii"))
' > "$staging/day-paths"

remote_days="$staging/remote-days"
: > "$remote_days"
if "$ossutil" ls -s "$bucket/data/v2/days/" > "$staging/ls.out" 2>&1; then
  "${THORADAR_PYTHON:-python3}" -c '
import re
import sys
text = sys.stdin.read()
for match in sorted(set(re.findall(r"data/v2/days/[^\s/\"'\'']+\.json", text))):
    sys.stdout.buffer.write((match + "\n").encode("ascii"))
' < "$staging/ls.out" > "$remote_days"
else
  printf 'Warning: ossutil ls failed for %s/data/v2/days/, falling back to upload all day shards\n' "$bucket" >&2
fi

# Wave 1: immutable day shards, frontend assets, static metadata, SW retire
while IFS= read -r shard; do
  if grep -Fxq -- "$shard" "$remote_days"; then
    printf 'Existing immutable object %s\n' "$shard"
    continue
  fi
  run_bg upload_compressed "$shard" "$shard" application/json "$immutable" --update
done < "$staging/day-paths"

for asset in assets/*; do
  [[ -f "$asset" ]] || continue
  case "$asset" in
    *.css) run_bg upload_compressed "$asset" "$asset" text/css "$short_cache" ;;
    *.js) run_bg upload_compressed "$asset" "$asset" application/javascript "$short_cache" ;;
    *.json) run_bg upload_compressed "$asset" "$asset" application/json "$short_cache" ;;
    *.html) run_bg upload_compressed "$asset" "$asset" text/html "$short_cache" ;;
    *) run_bg "$ossutil" cp -f "$asset" "$bucket/$asset" ;;
  esac
done
run_bg upload_plain favicon.ico favicon.ico image/x-icon "$short_cache"
run_bg upload_plain robots.txt robots.txt text/plain "$short_cache"
run_bg upload_plain sitemap.xml sitemap.xml application/xml "$short_cache"
for file in google*.html; do
  if [[ -f "$file" ]]; then run_bg upload_compressed "$file" "$file" text/html "$short_cache"; fi
done
run_bg upload_compressed sw-retire.js sw-retire.js application/javascript no-store
run_bg upload_compressed sw-retire.js sw.js application/javascript no-store
wait_wave

# Wave 2: mutable indexes, APIs, feeds, agent docs, boot.json, manifest.json
for name in 1d 7d 30d 90d; do
  shard="data/v2/index/$name.json"
  run_bg upload_compressed "$shard" "$shard" application/json "$short_cache"
done
run_bg upload_plain llms.txt llms.txt "text/plain; charset=utf-8" no-cache
run_bg upload_plain agent.md agent.md "text/markdown; charset=utf-8" no-cache
for file in api/v1/*.json; do
  [[ -f "$file" ]] || continue
  run_bg upload_compressed "$file" "$file" application/json no-cache
done
run_bg upload_plain feed.xml feed.xml application/rss+xml no-cache
run_bg upload_plain thoradar-skill/README.md thoradar-skill/README.md "text/markdown; charset=utf-8" no-cache
run_bg upload_compressed data/v2/boot.json data/v2/boot.json application/json "$short_cache"
run_bg upload_compressed data/v2/manifest.json data/v2/manifest.json application/json "$short_cache"
wait_wave

# Wave 3: index.html MUST be switched strictly last
upload_compressed index.html index.html text/html no-store

# 桶站点配置（首页与错误页都指到 index.html）：仅核对 IndexDocument/Suffix 与 ErrorDocument/Key，
# 兼容阿里云 OSS 返回的默认附加节点，一致就不重写。
site_config_expected="$staging/website-expected.xml"
site_config_current="$staging/website-current.xml"
cat > "$site_config_expected" <<'XML'
<?xml version="1.0" encoding="UTF-8"?>
<WebsiteConfiguration>
  <IndexDocument><Suffix>index.html</Suffix></IndexDocument>
  <ErrorDocument><Key>index.html</Key></ErrorDocument>
</WebsiteConfiguration>
XML
if "$ossutil" website --method get "$bucket" "$site_config_current" >/dev/null 2>&1 \
   && "${THORADAR_PYTHON:-python3}" -c '
import sys
import xml.etree.ElementTree as ET

def local(tag):
    return tag.rsplit("}", 1)[-1]

def child_text(parent, a, b):
    for node in parent:
        if local(node.tag) == a:
            for sub in node:
                if local(sub.tag) == b:
                    return (sub.text or "").strip()
    return ""

try:
    root = ET.parse(sys.argv[1]).getroot()
except Exception:
    sys.exit(1)

ok = (
    local(root.tag) == "WebsiteConfiguration"
    and child_text(root, "IndexDocument", "Suffix") == "index.html"
    and child_text(root, "ErrorDocument", "Key") == "index.html"
)
sys.exit(0 if ok else 1)
' "$site_config_current"; then
  printf 'Website config unchanged\n'
else
  "$ossutil" website --method put "$bucket" "$site_config_expected"
fi
