#!/usr/bin/env bash
# Orchestrator: the radar section alone (F12) on the acceptance worktree's working copy (must be all green) and on the
# builder's page as delivered (33c3df8; places were given by score only), where the "listed papers first" rule must be red.
# Usage: local-f12.sh <label>
set -u
LABEL="$1"
WT=D:/trackeep/trackeep-product/trackeep-thoradar-wt/T1130-radar-acc
B=D:/claude-tmp/T1130-I18N-BUILD
OUT=$B/accept/int/$LABEL
rm -rf "$OUT"; mkdir -p "$OUT"
cd "$WT" || exit 9
node --check tests/ux/ux_radar.mjs && node --check tests/ux/ux_probe.mjs || exit 7
E:/Python/python.exe "$B/wait-probe-free.py" 15
XREV_SCRATCH="$OUT/ux" node tests/ux/ux_probe.mjs --target index.html --only F12 --label "$LABEL" > "$OUT/ux.stdout.txt" 2>&1
echo "working copy exit=$?"
grep -E "^(PASS|FAIL) " "$OUT/ux.stdout.txt" | cut -c1-200
grep -A3 -E "^FAIL " "$OUT/ux.stdout.txt" | cut -c1-600
grep -E "^\s+· 放不下＋筛选|检测器自检\] 放不下" "$OUT/ux.stdout.txt" | cut -c1-330
echo "--- the builder's page as delivered (33c3df8)"
E:/Python/python.exe "$B/wait-probe-free.py" 15
XREV_SCRATCH="$OUT/ux-builder" node tests/ux/ux_probe.mjs --target D:/claude-tmp/T1130-I18N-BUILD/shots-ref/after-33c3df8.html --only F12 --label "$LABEL-builder" > "$OUT/ux-builder.stdout.txt" 2>&1
echo "builder page exit=$?"
grep -E "^(PASS|FAIL) " "$OUT/ux-builder.stdout.txt" | cut -c1-200
grep -E "✗" "$OUT/ux-builder.stdout.txt" | cut -c1-500
grep -E "放不下＋筛选·筛分数最低的 12 篇·桌面|检测器自检\] 放不下" "$OUT/ux-builder.stdout.txt" | cut -c1-330
echo LOCAL_F12_DONE
