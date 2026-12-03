"""Run the controller's DOM dump on the actual candidate and deployment-style baseline."""
import difflib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[4]
baseline, tmp = map(Path, sys.argv[1:])
source = Path(__file__).with_name("f8c-dump-queue-blocks.mjs").read_text(encoding="utf8")
source = re.sub(r"from 'file:[^']+'", "from " + json.dumps((ROOT/"tests/aicls/lib.mjs").as_uri()), source)
for key, value in (("CAND", ROOT/"index.html"), ("BASE", baseline), ("OUT", tmp)):
    source = re.sub("const "+key+"=.*?;", lambda _: "const "+key+"="+json.dumps(value.as_posix())+";", source, count=1)
script = tmp/"dump.mjs"
script.write_text(source, encoding="utf8")
subprocess.run(["node", str(script)], cwd=ROOT, check=True)
a, b = [(tmp/("queue-"+name+"-rd.txt")).read_text(encoding="utf8") for name in ("baseline", "swept")]
for op, i, j, k, l in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
    if op != "equal":
        print("reading.queue", op, repr(a[max(0,i-18):j+18]), "=>", repr(b[max(0,k-18):l+18]))
