#!/usr/bin/env bash
# Orchestrator: the interface check on the acceptance worktree's uncommitted working copy, run the way the publish workflow
# runs it (all sections).  The workflow's baseline is the first parent's shell with the release data block; the first parent
# (33c3df8) carries the same data block as the working copy, so its page is that baseline (the data blocks are compared
# first).  Then the radar section alone on the builder's page (33c3df8, before the orchestrator's small change of this
# evening: places were given by score only), which must come out red on the "listed papers first" rule.
# Usage: local-full.sh <label>
set -u
LABEL="$1"
WT=D:/trackeep/trackeep-product/trackeep-thoradar-wt/T1130-radar-acc
B=D:/claude-tmp/T1130-I18N-BUILD
OUT=$B/accept/int/$LABEL
rm -rf "$OUT"; mkdir -p "$OUT"
cd "$WT" || exit 9
git show 33c3df8:index.html > "$OUT/ux-baseline.html"
E:/Python/python.exe "$B/same-data-block.py" "$OUT/ux-baseline.html" index.html || exit 8
E:/Python/python.exe "$B/wait-probe-free.py" 15; echo "wait exit=$?"
XREV_SCRATCH="$OUT/ux" node tests/ux/ux_probe.mjs --target index.html --base-html "$OUT/ux-baseline.html" --label "$LABEL" > "$OUT/ux.stdout.txt" 2>&1
echo "interface check exit=$?"
echo "passes $(grep -cE '^PASS ' "$OUT/ux.stdout.txt") | fails $(grep -cE '^FAIL ' "$OUT/ux.stdout.txt") | radar section passes $(grep -cE '^PASS F12' "$OUT/ux.stdout.txt")"
grep -E "^(PASS|FAIL) " "$OUT/ux.stdout.txt" | cut -c1-330
grep -E "^==== UX PROBE" "$OUT/ux.stdout.txt" | cut -c1-300
echo "--- radar section alone on the builder's page (33c3df8), where places were given by score only"
E:/Python/python.exe "$B/wait-probe-free.py" 15
XREV_SCRATCH="$OUT/ux-builder" node tests/ux/ux_probe.mjs --target D:/claude-tmp/T1130-I18N-BUILD/shots-ref/after-33c3df8.html --only F12 --label "$LABEL-builder" > "$OUT/ux-builder.stdout.txt" 2>&1
echo "builder page exit=$?"
grep -E "^(PASS|FAIL) " "$OUT/ux-builder.stdout.txt" | cut -c1-420
grep -E "放不下＋筛选|检测器自检\] 放不下" "$OUT/ux-builder.stdout.txt" | cut -c1-330
echo LOCAL_FULL_DONE
