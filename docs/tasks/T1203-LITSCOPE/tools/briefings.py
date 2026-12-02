"""Update old Markdown editions in place, using their own dated records for scores."""
from collections import defaultdict
import json
import re
import subprocess
from rescore import ROOT, total


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def main():
    changed = kept = 0
    missing = []
    for path in sorted((ROOT / "data").glob("daily_briefing_*.md")):
        text = path.read_text(encoding="utf8")
        day = path.stem.removeprefix("daily_briefing_")
        headings = re.findall(r"^## .*?$", text, re.M)
        if not headings:
            continue
        scores = defaultdict(set)
        archives = list((ROOT / "data/archive").glob(day + "*.json"))
        for archive in archives:
            filename = archive.relative_to(ROOT).as_posix()
            for rev in git("log", "--format=%H", "9058a0f", "--", filename).decode().split():
                body = subprocess.run(["git", "show", f"{rev}:{filename}"], cwd=ROOT, capture_output=True)
                if body.returncode:
                    continue
                for p in json.loads(body.stdout)["papers"]:
                    value = total(p)
                    if value is not None:
                        scores[(p["pmid"], p["score_total"], p["title_en"])].add(value)
        def paper(match):
            nonlocal changed, kept
            heading, block = match[1], match[2]
            pid = re.search(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)", heading)
            old = re.search(r"评分 (\d+)", heading)
            original = re.search(r"^- \*\*英文原题\*\*: \*(.+)\*\s*$", block, re.M)
            if pid and old and original:
                candidates = scores.get((pid[1], int(old[1]), original[1]), set())
                if len(candidates) == 1:
                    value = next(iter(candidates))
                    heading = heading[:old.start(1)] + str(value) + heading[old.end(1):]
                    changed += 1
                else:
                    missing.append(pid[1])
            else:
                kept += 1
            heading = heading.replace(" · 启发式]", "]")
            block = re.sub(r"^- (?:⭐ )?\*\*(?:AI 疑点|解读暂停|核验状态|规则精选)\*\*[^\n]*(?:\n(?!- |## |\s*$)[^\n]+)*\n?", "", block, flags=re.M)
            return heading + "\n" + block.rstrip() + "\n\n"
        text = re.sub(r"^(## [^\n]+)\n(.*?)(?=^## |\Z)", paper, text, flags=re.M | re.S)
        text = re.sub(r"^漏斗：.*\n", "", text, flags=re.M)
        path.write_bytes((text.rstrip() + "\n").encode())
    print("Markdown edition rows matched by PMID, old score and verbatim title:", changed)
    print("Unmatched (prior score preserved):", len(missing), "unparsed:", kept)
    print("Unmatched PMID:", sorted(set(missing)))


if __name__ == "__main__":
    main()
