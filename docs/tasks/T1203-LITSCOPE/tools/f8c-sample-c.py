# One-off evidence builder (2026-12-03, after Sol's review): sample C = the review's counterexample page.
# A kept meta cell (impact factor) gets an extra ' · --' tail on its value. Before the normalization was tightened,
# F8 forgave this; after tightening it must come out RED (kept-field differences must survive).
# usage: E:/Python/python.exe f8c-sample-c.py <index.html source> <output html>
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
src = Path(sys.argv[1])
out = Path(sys.argv[2])
text = src.read_text(encoding='utf-8')
old = "<b>${esc(show(p.if_val || null))}</b>"
new = "<b>${esc(show(p.if_val || null))} · —</b>"
assert text.count(old) == 1, text.count(old)
out.write_text(text.replace(old, new), encoding='utf-8', newline='')
print('sample C (kept value gains a retired-style tail) ->', out, out.stat().st_size, 'bytes')
