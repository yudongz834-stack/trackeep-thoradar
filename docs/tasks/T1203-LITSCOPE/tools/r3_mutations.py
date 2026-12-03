"""Delete guards in disposable copies, rerun the corresponding assertion, copy back and rerun."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[4]
CASES = Path("docs/tasks/T1203-LITSCOPE/tools/r3_cases.py")
BROWSER = ROOT / CASES.with_name("r3_detail.mjs")


def run(command, cwd, expected):
    proc = subprocess.run(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          encoding="utf8", errors="replace")
    print("$", " ".join(map(str, command)), flush=True)
    for line in proc.stdout.splitlines():
        if any(s in line for s in ("failed", "passed", "AssertionError", "StopIteration",
                                   "expected:", "actual:", "cleanup |", "✗")):
            print(line[:550])
    print("rc=", proc.returncode, flush=True)
    assert proc.returncode == expected, proc.stdout[-1200:]


def main():
    with tempfile.TemporaryDirectory(dir=os.environ["TEMP"]) as tmp:
        copy = Path(tmp)
        files = [CASES, "tests/test_paper_i18n.py", "thoradar_engine.py", "abstract_sections.py",
                 "thoradar_dualsource.py", "dualsource.py", "epmc_adapter.py", "tools/push_notify.py",
                 "tools/subscribe_build.py", "index.html"]
        for name in files:
            (copy / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, copy / name)
        for name, path, old, new, selector in [
            ("pause requests", "thoradar_engine.py",
             "(() if status_pauses_interpretation(status) else SUMMARY_FIELDS)", "SUMMARY_FIELDS", "pause_and_resume"),
            ("number verification", "thoradar_engine.py",
             'FourTupleVerifier.verify(source, text, [])["ungrounded_numbers"]', "[]", "bad_result_on_the_wire"),
            ("unretried log", "thoradar_engine.py", 'and pmid not in attempted:', 'and False:', "unretried"),
            ("targeted retry", "thoradar_engine.py", "if retry_ids:", "if False:", "retry_only_epmc"),
            ("subscription schema", "tools/subscribe_build.py",
             "{k: paper[k] for k in API_FIELDS if k in paper}", "dict(paper)", "subscription"),
            ("cached-card publication pause", "index.html", "publicationPausesInterpretation(p)||(", "(", None),
            ("English button", "index.html", "Generate reading notes", "Deep review with my AI key", None),
        ]:
            target = copy / path
            clean = target.read_bytes()
            assert clean.count(old.encode()) == 1
            command = ([sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q", "--tb=line",
                        str(CASES), "-k", selector] if selector else ["node", str(BROWSER), str(target)])
            print("mutation:", name, flush=True)
            target.write_bytes(clean.replace(old.encode(), new.encode(), 1))
            try:
                run(command, copy, 1)
            finally:
                shutil.copyfile(ROOT / path, target)
            assert clean == target.read_bytes()
            run(command, copy, 0)


if __name__ == "__main__":
    main()
