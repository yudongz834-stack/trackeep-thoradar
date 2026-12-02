"""Independently compare the live files with the baseline checkout and archived sources."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[4]


def parent(path, ref="9058a0f"):
    return subprocess.check_output(["git", "show", ref + ":" + path], cwd=ROOT)


def edition(raw, name):
    if name == "index.html":
        raw = re.search(rb"const SITE_DATA\s*=\s*(\{[^\r\n]+\});", raw)[1]
    return json.loads(raw)["papers"]


def main():
    base = subprocess.check_output(["git","cat-file","--filters","9058a0f:index.html"], cwd=ROOT)
    current = (ROOT / "index.html").read_bytes()
    for start, end in [(b"const INJECTED_PAPERS=", b"let PAPERS=INJECTED_PAPERS.slice();"),
                       (b"function inWindow(p){", b"const windowPapers=()=>PAPERS.filter(inWindow);")]:
        def extract(raw):
            i = raw.index(start)
            return raw[i:raw.index(end, i) + len(end)]
        a, b = extract(base), extract(current)
        assert a == b and a != b[:-1]
        print(start.decode(), len(b), hashlib.sha256(b).hexdigest(), "byte-identical")
    for name in ("index.html", "data/radar_latest.json", "api/v1/daily.json", "api/v1/weekly.json", "api/v1/monthly.json"):
        old = edition(parent(name), name)
        rows = edition((ROOT / name).read_bytes(), name)
        keys = ("pmid","title_en","abstract_en")
        assert [[p.get(k) for k in keys] for p in old] == [[p.get(k) for k in keys] for p in rows]
        print(name, len(rows), "ordered PMID and verbatim English title/abstract identical")
    count = 0
    for path in sorted((ROOT / "data/archive").glob("*.json")):
        name = path.relative_to(ROOT).as_posix()
        raw = (parent("data/archive/2026-12-01.json", "7b2cf8e") if name.endswith("-home.json") else parent(name))
        old, rows = json.loads(raw)["papers"], json.loads(path.read_bytes())["papers"]
        assert [[p.get(k) for k in keys] for p in old] == [[p.get(k) for k in keys] for p in rows]
        count += len(rows)
    print("all cold archives", count, "ordered PMID and verbatim English title/abstract identical")


if __name__ == "__main__":
    main()
