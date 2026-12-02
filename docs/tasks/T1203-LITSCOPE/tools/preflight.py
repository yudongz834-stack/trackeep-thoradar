"""Run the unmodified F8 probe against the parent page and a one-edit copy."""

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile


TASK = Path(__file__).resolve().parents[1]
ROOT = TASK.parents[2]
PAGE = ROOT / "index.html"
ARCHIVES = ROOT / "data" / "archive"
SCORE_SOURCE = " · ${esc(show(paperText(p,'score_source')))}".encode()


def inventory():
    records = {}
    visits = 0
    for path in sorted(ARCHIVES.glob("*.json")):
        for paper in json.loads(path.read_bytes()).get("papers", []):
            visits += 1
            records[str(paper["pmid"])] = paper
    changes = Counter()
    incomplete = []
    for pmid, paper in records.items():
        parts = paper.get("score_breakdown") or {}
        numbers = [parts.get(k) for k in ("clinical", "methodology", "journal")]
        if not all(type(n) is int for n in numbers):
            incomplete.append(pmid)
        else:
            changes[sum(numbers) - paper["score_total"]] += 1
    print(f"archive rows={visits} unique_pmids={len(records)} "
          f"scorable={sum(changes.values())} incomplete={len(incomplete)}")
    print("dry_run score delta -> unique_pmids", sorted(changes.items()))
    print("incomplete_pmids", incomplete)


def run_probe(target, baseline, scratch, label):
    env = dict(os.environ, XREV_SCRATCH=str(scratch))
    command = ["node", "tests/ux/ux_probe.mjs", "--target", str(target),
               "--base-html", str(baseline), "--only", "F8", "--label", label]
    print("node tests/ux/ux_probe.mjs --target", target.name,
          "--base-html", baseline.name, "--only F8 --label", label, flush=True)
    result = subprocess.run(command, cwd=ROOT, env=env, encoding="utf-8",
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for line in result.stdout.splitlines():
        if any(key in line for key in ("[详情卡各块内容", "SUMMARY", "cleanup | browser",
                                        "探针自身故障", "Error:")):
            print(line)
    print(f"EXIT={result.returncode}", flush=True)
    return result


if __name__ == "__main__":
    inventory()
    parent = subprocess.check_output(["git", "show", "bdaeeec:index.html"], cwd=ROOT)
    page = PAGE.read_bytes()
    if parent.replace(b"\r\n", b"\n") != page.replace(b"\r\n", b"\n"):
        raise SystemExit("The checked-out page differs from the starting revision")
    if page.count(SCORE_SOURCE) != 1:
        raise SystemExit("Expected exactly one scoring-source suffix in the score box")
    with tempfile.TemporaryDirectory(dir=TASK) as tmp:
        scratch = Path(tmp)
        changed = scratch / "score-only.html"
        changed.write_bytes(page.replace(SCORE_SOURCE, b""))
        print("removed suffix:", SCORE_SOURCE.decode())
        print("removed bytes:", len(page) - changed.stat().st_size)
        before = hashlib.sha256(PAGE.read_bytes()).digest()
        control = run_probe(PAGE, PAGE, scratch, "parent")
        mutation = run_probe(changed, PAGE, scratch, "without-score-source")
        if (control.returncode != 0 or mutation.returncode != 1
                or "F8c ✗" not in mutation.stdout):
            raise SystemExit("F8c conflict not reproduced")
        assert hashlib.sha256(PAGE.read_bytes()).digest() == before
