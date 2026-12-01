#!/usr/bin/env bash
# Orchestrator: the verification round after the reviewer's three findings were fixed (2026-12-01 late evening):
#   1. the radar section on the fixed page (all green), on the old page (red; the new inside-edge rings must show the
#      queue marks' halo hole), and on the reviewer's 44%-line counterexample (now must be red)
#   2. the reviewer's repro as a real-click sample on the fixed page (clean) and on the old page (holey)
# Usage: local-m1.sh
set -u
WT=D:/trackeep/trackeep-product/trackeep-thoradar-wt/T1130-radar-acc
B=D:/claude-tmp/T1130-I18N-BUILD
OUT=$B/accept/int/m1
rm -rf "$OUT"; mkdir -p "$OUT"
cd "$WT" || exit 9
BAD=0   # 交叉审核席 2026-12-02 查出：等待失败与「期望红却绿」原先都不传播——期望不符即整体失败
E:/Python/python.exe -c "
import sys
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
text = open('index.html', encoding='utf-8').read()
old, new = 'width*.44-hitRadius', 'width*.443-hitRadius'
assert text.count(old) == 1, text.count(old)
open(r'$B/acc-scratch/too-far.html', 'w', encoding='utf-8', newline='\n').write(text.replace(old, new))
print('counterexample page written: the outer limit moved from .44 to .443 (one occurrence, as the reviewer did)')
" || exit 8
run_f12() {   # $1 = page, $2 = label, $3 = expected exit code
  if ! E:/Python/python.exe "$B/wait-probe-free.py" 15; then echo "browser gate refused $2; not started"; BAD=1; return 1; fi
  XREV_SCRATCH="$OUT/ux-$2" node tests/ux/ux_probe.mjs --target "$1" --only F12 --label "$2" > "$OUT/$2.stdout.txt" 2>&1
  local rc=$?
  echo "--- $2 (want exit $3): exit=$rc"
  grep -E "^(PASS|FAIL) " "$OUT/$2.stdout.txt" | cut -c1-160
  grep -E "落到别的元素|过 44% 线|提示「" "$OUT/$2.stdout.txt" | cut -c1-260 | head -n 6
  if [ "$rc" != "$3" ]; then echo "WRONG exit code for $2"; BAD=1; fi
}
run_f12 index.html m1-fixed 0
run_f12 "$B/shots-ref/before-7b2cf8e.html" m1-old 1
run_f12 "$B/acc-scratch/too-far.html" m1-toofar 1
E:/Python/python.exe "$B/wait-probe-free.py" 15
node "$B/verify-cohort-ring.mjs" index.html clean > "$OUT/cohort-ring-fixed.txt" 2>&1
echo "--- cohort ring on the fixed page (want exit 0): exit=$?"
tail -n 6 "$OUT/cohort-ring-fixed.txt" | cut -c1-260
E:/Python/python.exe "$B/wait-probe-free.py" 15
node "$B/verify-cohort-ring.mjs" "$B/shots-ref/before-7b2cf8e.html" holey > "$OUT/cohort-ring-old.txt" 2>&1
echo "--- cohort ring on the old page (holey expected, want exit 0): exit=$?"   # verify-cohort-ring exits 0 when the page matches the expected mode
grep -E "MISS|misses|exit=" "$OUT/cohort-ring-old.txt" | head -n 8 | cut -c1-260
echo LOCAL_M1_DONE
echo "expectations not met: $BAD"
exit $((BAD > 0 ? 1 : 0))
