"""Check dates, score components, verbatim originals, retry-state and sampled bilingual paragraphs."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

TASK = Path(__file__).resolve().parents[1]
ROOT = TASK.parents[2]
sys.path.insert(0, str(ROOT))
import thoradar_engine as engine


def stored(ref, path):
    return subprocess.check_output(["git", "show", f"{ref}:{path}"], cwd=ROOT)


def embedded(content):
    return json.loads(re.search(rb"const SITE_DATA\s*=\s*(\{[^\r\n]+\});", content)[1])["papers"]


def main():
    page = (ROOT / "index.html").read_bytes()
    original_page = subprocess.check_output(["git", "cat-file", "--filters", "9058a0f:index.html"], cwd=ROOT)
    for start, end in ((b"const INJECTED_PAPERS=", b"let PAPERS=INJECTED_PAPERS.slice();"),
                       (b"function inWindow(p){", b"const windowPapers=()=>PAPERS.filter(inWindow);")):
        def section(body):
            return body[body.index(start):body.index(end) + len(end)]
        assert section(page) == section(original_page)
        print("Protected JS matches checkout byte for byte:", start.decode(), len(section(page)),
              hashlib.sha256(section(page)).hexdigest())

    source = {}
    paper_files = sorted((ROOT / "data/archive").glob("*.json"))
    for path in paper_files:
        acquired = path.name == "2026-12-01-home.json"
        name = "data/archive/2026-12-01.json" if acquired else path.relative_to(ROOT).as_posix()
        previous = json.loads(stored("7b2cf8e" if acquired else "9058a0f", name))["papers"]
        records = json.loads(path.read_bytes())["papers"]
        assert len(previous) == len(records)
        for before, paper in zip(previous, records):
            parts = before["score_breakdown"]
            assert paper["score_total"] == sum(parts[k] for k in ("clinical", "methodology", "journal"))
            assert dict(paper, score_total=before["score_total"]) == before
            source[paper["pmid"]] = paper
    print("Cold records: every original property except the recalculated total matches:", len(source))
    for name in ["index.html", "data/radar_latest.json", "api/v1/daily.json", "api/v1/weekly.json", "api/v1/monthly.json"]:
        data = (ROOT/name).read_bytes()
        rows = embedded(data) if name == "index.html" else json.loads(data)["papers"]
        old_data = stored("9058a0f", name)
        before = embedded(old_data) if name == "index.html" else json.loads(old_data)["papers"]
        assert len(before) == len(rows)
        for a, b in zip(before, rows):
            assert [a[k] for k in ("pmid", "title_en", "abstract_en", "status") if k in a] == [
                b[k] for k in ("pmid", "title_en", "abstract_en", "status") if k in a]
            assert b["score_total"] == source[b["pmid"]]["score_total"]
        print(name, "matching records, originals, status and total:", len(rows))
    store = engine.PaperI18nStore(ROOT / "data/paper_i18n.json")
    ready = []
    missing = Counter()
    for pid, paper in source.items():
        local, pending = store.prepare(paper)
        if pending:
            missing.update(pending.keys())
        else:
            assert all(engine.summary_text_ok(lang, local[lang][k]) for lang in ("zh", "en") for k in engine.SUMMARY_FIELDS)
            ready.append((pid, local))
    print("Staging: complete", len(ready), "pending", len(source)-len(ready), "missing per field", dict(missing))
    selected = sorted(ready)[::max(1, len(ready)//20)][:20]
    assert len(selected) == 20
    lines = ["# 双语四段抽样", "", "按已齐全记录的 PMID 排序等距抽取 20 篇。每段可在同篇中英文摘要的对应小节核对。"]
    for pid, local in selected:
        lines.extend(["", f"## PMID {pid}", "", local["zh"]["title"], "", source[pid]["title_en"]])
        for key, label in zip(engine.SUMMARY_FIELDS, ("研究问题", "设计", "主要发现", "结论")):
            lines.extend(["", f"**{label}**", "", local["zh"][key], "", local["en"][key]])
    (TASK/"evidence/sample-20.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    print("Sample", len(selected), "bilingual sections", len(selected)*4, "language-specific paragraphs", len(selected)*8)
    print("PMID:", " ".join(pid for pid, _ in selected))


if __name__ == "__main__":
    main()
