#!/usr/bin/env bash
# Orchestrator: the release-time checks on a fresh local clone of the radar candidate (the branch tip), run the way the
# publish workflow runs them, plus the samples that show the checks are not blind:
#   - the gate-and-tests chain (run-int-a.sh: verify-source in its publish mode, verify-deploy, s1, s2, s3, pytest)
#   - the interface check with the baseline prepared from the first parent, exactly as in the workflow (all sections,
#     including the new section F12 and the changed F8a): every check must pass
#   - the new section on the first parent's page (the old layout): must come out red
#   - the interface and paper language check
#   - the broken workers each of s1 / s2 carries: every one must come out red
#   - a red sample and a green sample for s1 / s2 (the status sentence removal of earlier today)
# The script's exit code is 1 when any expectation is not met.
# Usage: clone-gates-r.sh <label> <worktree> <older commit whose page still carries the status sentence> <older commit whose s1 looked at the whole page> <commit whose page has the old radar layout>
#   (the third and the fourth are different commits: 451d74e still carries the sentence in its page but its s1 no longer looks at papers' text;
#    76e203f has the s1 that looked at the whole page.  The first run of this script used one commit for both and that control came out green.
#    The fifth: the publish workflow prepares the baseline from the first parent.  For the first candidate (33c3df8) that parent had the old
#    layout and the differential section came out red in the two views where the radar is not shown; the interface check was changed after that,
#    so the whole check is run once more against the old layout to show that a page commit landing directly on it passes too.)
set -u
LABEL="$1"; WT="$2"; OLD="$3"; WHOLE="$4"; LAYOUT="$5"
B=D:/claude-tmp/T1130-I18N-BUILD
A=$B/accept
CLONE=$B/gateclone-r
OUT=$A/int/$LABEL-g
rm -rf "$CLONE" "$OUT"; mkdir -p "$OUT"
git clone -q "$WT" "$CLONE" || exit 9
cd "$CLONE" || exit 9
BAD=0
expect() { if [ "$1" = "$2" ]; then echo "ok   $3"; else echo "FAIL $3 (got $1, want $2)"; BAD=$((BAD+1)); fi; }
echo "clone of $(git rev-parse HEAD) | dirty paths: $(git status --porcelain | wc -l) | commits after the base 7b2cf8e: $(git rev-list --count 7b2cf8e..HEAD) | branch: $(git rev-parse --abbrev-ref HEAD)"
echo "--- files the two commits after the base touch"
git diff --stat 7b2cf8e..HEAD | tail -n 1
echo "paths outside tests/ux and docs/tasks/T1130-I18N and index.html: $(git diff --name-only 7b2cf8e..HEAD | grep -v -E '^(tests/ux/|docs/tasks/T1130-I18N/|index\.html$)' | wc -l)"
expect "$(git diff --name-only 7b2cf8e..HEAD | grep -v -E '^(tests/ux/|docs/tasks/T1130-I18N/|index\.html$)' | wc -l)" 0 "only index.html, tests/ux and the campaign folder are touched"
echo "--- gate and tests chain"
C:/PROGRA~1/Git/usr/bin/bash.exe "$A/run-int-a.sh" "$LABEL-g" "$CLONE" | tee "$OUT/chain.txt"
for check in verify-source verify-deploy verify-s1 verify-s2 verify-s3; do expect "$(grep -E "^$check exit=" "$OUT/chain.txt" | sed 's/.*exit=//')" 0 "$check exit code"; done
expect "$(grep -c "^FAILED" "$A/int/$LABEL-g-a/pytest.stdout.txt")" 2 "pytest: exactly the two old failures (counted in pytest's own output)"
echo "--- interface check, the way the publish workflow runs it (baseline prepared from the first parent)"
full_check() {   # $1 = baseline page file, $2 = tag for the output files
  E:/Python/python.exe D:/claude-tmp/T1130-I18N-BUILD/wait-probe-free.py 15 > /dev/null 2>&1
  local t0=$(date +%s)
  XREV_SCRATCH="$OUT/ux-$2" node tests/ux/ux_probe.mjs --target index.html --base-html "$1" --label "radar-ci-$2" > "$OUT/ux-$2.stdout.txt" 2>&1
  local rc=$? t1=$(date +%s)
  expect "$rc" 0 "[$2] interface check exit code | $(grep -E '^==== UX PROBE' "$OUT/ux-$2.stdout.txt" | cut -c1-120)"
  echo "     [$2] interface check took $((t1-t0)) seconds (the publish job allows 25 minutes for all its checks together)"
  expect "$(grep -cE '^PASS ' "$OUT/ux-$2.stdout.txt")" 53 "[$2] interface check: passes counted (46 before + 7 new)"
  expect "$(grep -cE '^FAIL ' "$OUT/ux-$2.stdout.txt")" 0 "[$2] interface check: no failing check"
  expect "$(grep -cE '^PASS F12' "$OUT/ux-$2.stdout.txt")" 7 "[$2] all seven checks of the new section pass"
  expect "$(grep -cE '^PASS F8a ' "$OUT/ux-$2.stdout.txt")" 1 "[$2] F8a passes"
}
node tests/smooth/prepare-ci-ux-baseline.mjs "$(git rev-parse HEAD)" "$OUT/ux-baseline-parent.html" > "$OUT/ux-baseline-parent.stdout.txt" 2>&1
expect "$?" 0 "baseline prepared from the first parent | $(cut -c1-200 "$OUT/ux-baseline-parent.stdout.txt")"
full_check "$OUT/ux-baseline-parent.html" parent
echo "--- the same against the old layout ($LAYOUT): the case of a page commit that lands directly on the old layout"
git show "$LAYOUT:index.html" > "$OUT/ux-baseline-old-layout.html"
E:/Python/python.exe D:/claude-tmp/T1130-I18N-BUILD/same-data-block.py "$OUT/ux-baseline-old-layout.html" "$OUT/ux-baseline-parent.html"
expect "$?" 0 "the old layout's page carries the same data block, so it stands in for a baseline with that shell"
echo "baseline pages differ (first parent against old layout): $(cmp -s "$OUT/ux-baseline-parent.html" "$OUT/ux-baseline-old-layout.html" && echo no || echo yes)"
full_check "$OUT/ux-baseline-old-layout.html" old-layout
cp "$OUT/ux-parent.stdout.txt" "$OUT/ux.stdout.txt"
echo "--- negative control: the new section on the old layout's page must come out red"
XREV_SCRATCH="$OUT/ux-base" node tests/ux/ux_probe.mjs --page baseline --base-html "$OUT/ux-baseline-old-layout.html" --only F12 --label radar-ci-base > "$OUT/ux-base.stdout.txt" 2>&1
expect "$?" 1 "new section on the old layout | $(grep -E '^==== UX PROBE' "$OUT/ux-base.stdout.txt")"
echo "--- interface and paper language check"
node tests/i18n/probe.mjs "$OUT/i18n.json" > "$OUT/i18n.stdout.txt" 2>&1
expect "$?" 0 "interface and paper language check | $(grep -E '^SUMMARY' "$OUT/i18n.stdout.txt" | cut -c1-170)"
echo "--- broken workers: each must be red"
node tests/smooth/verify-s1.mjs "$OUT/s1-no-local-return.json" no-local-return > "$OUT/s1-no-local-return.stdout.txt" 2>&1
expect "$?" 1 "s1 no-local-return comes out red | $(grep -E '^FAIL' "$OUT/s1-no-local-return.stdout.txt" | cut -d' ' -f2 | tr '\n' ' ')"
node tests/smooth/verify-s1.mjs "$OUT/s1-allow-truncated.json" allow-truncated > "$OUT/s1-allow-truncated.stdout.txt" 2>&1
expect "$?" 1 "s1 allow-truncated comes out red | $(grep -E '^FAIL' "$OUT/s1-allow-truncated.stdout.txt" | cut -d' ' -f2 | tr '\n' ' ')"
node tests/smooth/verify-s2.mjs "$OUT/s2-no-retire-cleanup.json" no-retire-cleanup > "$OUT/s2-no-retire-cleanup.stdout.txt" 2>&1
expect "$?" 1 "s2 no-retire-cleanup comes out red | $(grep -E '^FAIL' "$OUT/s2-no-retire-cleanup.stdout.txt" | cut -d' ' -f2 | tr '\n' ' ')"
echo "--- red sample: verify-s1 on the page that still carries the sentence ($OLD)"
git show "$OLD:index.html" > index.html
expect "$(grep -c 'id="shell-status"' index.html)" 1 "the red sample really is the page with the sentence"
node tests/smooth/verify-s1.mjs "$OUT/s1-old-page.json" > "$OUT/s1-old-page.stdout.txt" 2>&1
expect "$?" 1 "s1 on the page with the sentence comes out red | $(grep -E '^FAIL' "$OUT/s1-old-page.stdout.txt" | cut -d' ' -f2 | tr '\n' ' ') | $(grep -E '^SUMMARY' "$OUT/s1-old-page.stdout.txt")"
git checkout -q -- index.html
echo "--- green sample: the words of the sentence inside a paper's text must not turn s1 or s2 red"
E:/Python/python.exe "$A/inject-words.py" index.html
echo "words now inside the data block: $(E:/Python/python.exe "$A/inject-words.py" index.html --count)"
git show "$WHOLE:index.html" > index.html
E:/Python/python.exe "$A/inject-words.py" index.html
git show "$WHOLE:tests/smooth/verify-s1.mjs" > tests/smooth/earlier-verify-s1.mjs
expect "$(git show "$WHOLE:tests/smooth/verify-s1.mjs" | wc -c)" 21207 "the control uses the check that looked at the whole page ($WHOLE, 21207 bytes)"
echo "--- control: the earlier check ($WHOLE), which looked at the whole page, must come out red on this same page"
node tests/smooth/earlier-verify-s1.mjs "$OUT/s1-paper-words-earlier.json" > "$OUT/s1-paper-words-earlier.stdout.txt" 2>&1
expect "$?" 1 "the earlier s1 on a page whose papers carry the words comes out red | $(grep -E '^FAIL' "$OUT/s1-paper-words-earlier.stdout.txt" | cut -d' ' -f2 | tr '\n' ' ')"
rm -f tests/smooth/earlier-verify-s1.mjs
git checkout -q -- index.html
echo "--- the check as it is now, on the same page whose papers carry the words"
E:/Python/python.exe "$A/inject-words.py" index.html
node tests/smooth/verify-s1.mjs "$OUT/s1-paper-words.json" > "$OUT/s1-paper-words.stdout.txt" 2>&1
expect "$?" 0 "s1 on a page whose papers carry the words | $(grep -E '^SUMMARY' "$OUT/s1-paper-words.stdout.txt")"
node tests/smooth/verify-s2.mjs "$OUT/s2-paper-words.json" > "$OUT/s2-paper-words.stdout.txt" 2>&1
expect "$?" 0 "s2 on a page whose papers carry the words | $(grep -E '^SUMMARY' "$OUT/s2-paper-words.stdout.txt")"
git checkout -q -- index.html
echo "page restored: $(git status --porcelain | wc -l) dirty paths"
echo "expectations not met: $BAD"
echo CLONE_GATES_R_DONE
exit $((BAD > 0 ? 1 : 0))
