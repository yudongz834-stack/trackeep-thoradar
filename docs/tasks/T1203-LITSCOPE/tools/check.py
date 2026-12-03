"""Run an offline gate with an OS-only environment and retain shareable output."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

TASK = Path(__file__).resolve().parents[1]
ROOT = TASK.parents[2]
OUT = TASK / "evidence"


def run(label, command):
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "COMSPEC", "PATH", "PATHEXT",
                                       "ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA",
                                       "USERPROFILE", "APPDATA", "SYSTEMDRIVE") if k in os.environ}
    with tempfile.TemporaryDirectory(prefix="scratch-", dir=OUT, ignore_cleanup_errors=True) as tmp:
        scratch = Path(tmp)
        env.update(TEMP=tmp, TMP=tmp, TMPDIR=tmp, XREV_SCRATCH=tmp, PYTHONUTF8="1",
                   PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
        base = scratch / "parent.html"
        if any("{base}" in arg for arg in command):
            parent = subprocess.check_output(["git", "show", "9058a0f:index.html"], cwd=ROOT)
            target = (ROOT / "index.html").read_bytes()
            pattern = rb"/\*__THORADAR_DATA_START__\*/.*?/\*__THORADAR_DATA_END__\*/"
            block = re.search(pattern, target, re.S)[0]
            base.write_bytes(re.sub(pattern, lambda _: block, parent, flags=re.S))
        result = scratch / "result.json"
        args = [arg.replace("{base}", str(base)).replace("{json}", str(result))
                .replace("{scratch}", tmp) for arg in command]
        proc = subprocess.run(args, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

        def shareable(value):
            for path, alias in ((tmp, "<scratch>"), (str(ROOT), "."), (env.get("USERPROFILE"), "<profile>")):
                if path:
                    for spelling in (path.replace("\\", "\\\\"), path, path.replace("\\", "/")):
                        value = value.replace(spelling, alias)
            value = re.sub(r"https?://[^\s\"'<>]+", "<address>", value)
            value = re.sub(r"(?i)(?:sk-|test-key-|fake-key-)[a-z0-9_-]{6,}", "<test-value>", value)
            return value

        raw = shareable(proc.stdout.decode("utf8", errors="replace")).replace("\r\n", "\n")
        (OUT / (label + ".txt")).write_text("$ " + " ".join(command) + "\n" + raw
                                            + f"\nEXIT={proc.returncode}\n", encoding="utf8")
        if result.exists():
            data = json.loads(result.read_bytes())
            # Structured logs may include fixture inputs, request bodies, or browser configuration.
            keep = {k: data[k] for k in ("summary", "cleanup", "error", "badFields", "missingI18n") if k in data}
            if "hits" in data:
                keep["hits"] = [{k: h.get(k) for k in ("check", "where", "lang", "scenes")} for h in data["hits"]]
            (OUT / (label + ".json")).write_text(shareable(json.dumps(keep, ensure_ascii=False, indent=1)), encoding="utf8")
        if label == "f8":
            from difflib import SequenceMatcher
            diagnostic = json.loads(next(scratch.rglob("f8-diff.json")).read_bytes())
            differences = []
            for scene in diagnostic["blockDiff"]:
                def blocks(side):
                    return dict(part.split("=", 1) for part in json.loads(diagnostic[side][scene]))
                a, b = blocks("a"), blocks("b")
                for key in a.keys() | b.keys():
                    old, new = a.get(key, ""), b.get(key, "")
                    for op, i, j, k, l in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
                        if op != "equal":
                            differences.append([scene, key, op, old[max(0,i-18):j+18], new[max(0,k-18):l+18]])
            (OUT / "f8-components.json").write_text(shareable(json.dumps(differences, ensure_ascii=False, indent=1)), encoding="utf8")
        print(label, f"EXIT={proc.returncode}")
        for line in raw.splitlines():
            if "SUMMARY" in line or " failed," in line or line.startswith("ERROR "):
                print(line[:1200])
        return proc.returncode


if __name__ == "__main__":
    sys.exit(run(sys.argv[1], sys.argv[2:]))
