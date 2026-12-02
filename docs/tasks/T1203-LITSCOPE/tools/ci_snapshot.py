"""Exercise verify-source --ci on a disposable local commit, like a clean CI checkout."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[4]


def main():
    paths = subprocess.check_output(["git", "diff", "--name-only", "-z", "9058a0f", "--",
                                     ".", ":(exclude)docs/tasks/**"], cwd=ROOT).decode().split("\0")
    paths += ["abstract_sections.py", "data/archive/2026-12-01-home.json"]
    with tempfile.TemporaryDirectory(dir=os.environ["TEMP"]) as scratch:
        tree = Path(scratch) / "candidate"
        subprocess.run(["git", "clone", "--quiet", "--shared", "--branch", "feat/t1203-litscope",
                        str(ROOT), str(tree)], cwd=ROOT, check=True)
        offline = ("import socket,pytest,sys;socket.socket.connect=lambda *a: "
                   "(_ for _ in ()).throw(OSError('offline baseline'));sys.exit(pytest.main(sys.argv[1:]))")
        base = subprocess.run([sys.executable, "-B", "-c", offline, "-q", "--tb=line",
                               "test_dualsource_integration.py::TestFullEpmcMode::test_open_breaker_routes_full_epmc_even_with_pmids"],
                              cwd=tree)
        print("unchanged starting commit, dated circuit-breaker case EXIT=", base.returncode, flush=True)
        manifest = hashlib.sha256()
        for name in sorted(set(filter(None, paths))):
            target = tree / name
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / name, target)
            manifest.update(name.encode() + b"\0" + hashlib.sha256(target.read_bytes()).digest())
        subprocess.run(["git", "add", "--all"], cwd=tree, check=True, capture_output=True)
        subprocess.run(["git", "-c", "user.name=Offline Verification", "-c", "user.email=verify@invalid",
                        "-c", "core.hooksPath=NUL", "commit", "--quiet", "-m", "Offline verification snapshot"],
                       cwd=tree, check=True)
        print("snapshot product manifest sha256", manifest.hexdigest(), flush=True)
        result = Path(scratch) / "ci-source.json"
        proc = subprocess.run(["node", "tests/smooth/verify-source.mjs", str(result), "--ci"], cwd=tree)
        print("clean snapshot", json.loads(result.read_bytes())["summary"])
        return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
