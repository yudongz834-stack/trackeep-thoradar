"""Delete each guard in a copied engine. The matching regression case must turn red."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[4]
CASES = Path(__file__).with_name("scope_cases.py")


def main():
    with tempfile.TemporaryDirectory(dir=Path(os.environ["TEMP"])) as tmp:
        candidate = Path(tmp) / "thoradar_engine.py"
        backup = candidate.with_suffix(".original")
        shutil.copyfile(ROOT / candidate.name, backup)
        original = backup.read_text(encoding="utf8")
        script = ("import sys;sys.path.insert(0,sys.argv[1]);import thoradar_engine as e;"
                  "assert e.__file__.startswith(sys.argv[1]);import pytest;"
                  "sys.exit(pytest.main(['-q','-p','no:cacheprovider','--tb=line',sys.argv[2]]))")

        def run(test):
            proc = subprocess.run([sys.executable, "-B", "-c", script, tmp, str(CASES)+"::"+test],
                                  cwd=ROOT, capture_output=True)
            print(test, "EXIT=" + str(proc.returncode))
            print(proc.stdout.decode("utf8").strip().splitlines()[-1])
            return proc.returncode

        cases = [
            ("        if len(pending) > I18N_AUTO_BACKFILL_LIMIT:",
             "        if False:", "test_nightly_more_than_fifty_and_postfill_gate"),
            ("    if missing:\n        sample =", "    if False:\n        sample =",
             "test_nightly_more_than_fifty_and_postfill_gate"),
            (" or SUMMARY_PLACEHOLDER.search(value)", "", "test_only_summary_and_originals_gate"),
        ]
        for guard, removed, test in cases:
            shutil.copyfile(backup, candidate)
            assert original.count(guard) == 1
            candidate.write_bytes(original.replace(guard, removed).encode())
            print("Removed:", guard.splitlines()[0].strip())
            assert run(test) == 1
            shutil.copyfile(backup, candidate)
            assert run(test) == 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
