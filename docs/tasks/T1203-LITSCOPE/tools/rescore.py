"""Migrate the stored scoring components and existing editions without running a model."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
import thoradar_engine as engine

def total(paper):
    parts = paper.get("score_breakdown") or {}
    values = [parts.get(name) for name in ("clinical", "methodology", "journal")]
    return sum(values) if all(type(n) is int for n in values) else None


def dump(path, obj, indent=None):
    engine.atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=indent))


def main():
    archive = ROOT / "data/archive"
    index = ROOT / "index.html"
    html = index.read_bytes()
    decl = re.compile(rb"(const SITE_DATA\s*=\s*)(\{[^\r\n]+\})(;)")
    block = decl.search(html, html.index(engine.DATA_START.encode()), html.index(engine.DATA_END.encode()))
    home = json.loads(block[2])
    recovered = archive / "2026-12-01-home.json"
    if not recovered.exists():
        # The second run stored an empty day. The first run has the full records for the retained homepage.
        first = json.loads(subprocess.check_output(["git", "show", "7b2cf8e:data/archive/2026-12-01.json"], cwd=ROOT))
        keys = ("pmid", "title_en", "abstract_en", "score_total")
        assert len(home["papers"]) == 65
        assert [tuple(r[k] for k in keys) for r in first["papers"]] == [tuple(r[k] for k in keys) for r in home["papers"]]
        dump(recovered, first)
    scores, incomplete = {}, []
    for group, files in (("archive", sorted(set(archive.glob("*.json")) - {recovered})), ("home-snapshot", [recovered])):
        delta = Counter()
        for path in files:
            batch = json.loads(path.read_bytes())
            for paper in batch["papers"]:
                score = total(paper)
                if score is None:
                    incomplete.append(paper["pmid"])
                    continue
                delta[score - paper["score_total"]] += 1
                paper["score_total"] = scores[paper["pmid"]] = score
            if batch["papers"]:
                dump(path, batch)
        print(group, "scorable", sum(delta.values()), "delta frequencies", sorted(delta.items()))
    print("unique scorable", len(scores), "incomplete", len(incomplete), "pmids", incomplete)

    def update_edition(edition):
        for paper in edition["papers"]:
            pid = paper["pmid"]
            if pid in scores:
                paper["score_total"] = scores[pid]
            else:
                assert pid in incomplete, pid
            paper.pop("reason", None)
            paper.pop("ai_note", None)
            study = engine.LEGACY_STUDY_TYPES.get(paper.get("study_type"))
            if study:
                paper["study_type"] = study
            for lang, local in paper.get("i18n", {}).items():
                local.pop("ai_note", None)
                local.pop("score_source", None)
                if study:
                    local["study_type"] = study if lang == "zh" else engine.I18N_STUDY_TYPE_EN[study]

    for path in [ROOT / "data/radar_latest.json", *sorted((ROOT / "api/v1").glob("*.json"))]:
        edition = json.loads(path.read_bytes())
        update_edition(edition)
        dump(path, edition, 1 if "api" in path.parts else None)
        print(path.relative_to(ROOT), "records", len(edition["papers"]))

    update_edition(home)
    body = json.dumps(home, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").encode()
    after = html[:block.start(2)] + body + html[block.end(2):]
    index.write_bytes(after)
    def shell(page):
        return page.split(engine.DATA_START.encode())[0] + page.split(engine.DATA_END.encode())[1]
    assert shell(html) == shell(after)
    print("injection exterior identical", hashlib.sha256(shell(after)).hexdigest(), "home", len(home["papers"]))

    feed = ROOT / "feed.xml"
    text = feed.read_bytes().decode()
    def rss_item(match):
        item = ElementTree.fromstring(match[0])
        pid = item.findtext("link").rstrip("/").split("/")[-1]
        if pid in scores:
            return re.sub(r" · \d+ 分 · ", f" · {scores[pid]} 分 · ", match[0])
        assert pid in incomplete, pid
        return match[0]
    text, count = re.subn(r"<item>.*?</item>", rss_item, text, flags=re.S)
    feed.write_bytes(text.replace("197 刊自动扫描、专科判官筛选", "197 本期刊的胸科文献").encode())
    print("RSS items", count)


if __name__ == "__main__":
    main()
