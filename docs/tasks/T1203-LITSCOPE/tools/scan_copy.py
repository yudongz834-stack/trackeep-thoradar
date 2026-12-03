"""Audit production-language phrases on the shell, embedded data and public archive."""
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[4]
PATTERNS = (
    r"机器(?:评价|评分|生成|翻译)", r"未经(?:人审|人工审[核阅])", r"无人工审核",
    r"(?:模型|规则)评分", r"AI\s*(?:疑点|生成)", r"自动翻译", r"仅供参考",
    r"启发式(?:模式|判定)", r"未接入语言模型", r"生成解读", r"原(?:始|文)字段",
    r"\bAI[- ]scored\b", r"\brule[- ]based\b", r"\bAI[- ]generated\b",
    r"not human[- ]reviewed", r"(?:automatically|machine)[- ]translated",
    r"generated (?:interpretation|by (?:your own )?AI)", r"for reference only",
    r"raw field", r"first sentence of the source field",
)
RX = re.compile("|".join(PATTERNS), re.I)


def inspect(html, archive):
    start = html.index("/*__THORADAR_DATA_START__*/")
    end = html.index("/*__THORADAR_DATA_END__*/")
    site = json.loads(re.search(r"const SITE_DATA\s*=\s*(\{.*\})\s*;", html[start:end], re.S)[1])
    shell = html[:start] + "\n" * html[start:end].count("\n") + html[end:]
    findings = []
    for i, line in enumerate(shell.splitlines(), 1):
        for hit in RX.finditer(line):
            findings.append(("shell", i, "", "", hit[0], "editorial"))

    def walk(value, at, location, line, pid, source=""):
        if isinstance(value, dict):
            if "abstract_en" in value:
                source = value.get("title_en", "") + "\n" + value["abstract_en"]
            for key, item in value.items():
                walk(item, at + "." + key, location, line, str(value.get("pmid", pid)), source)
        elif isinstance(value, list):
            for item in value:
                walk(item, at, location, line, pid, source)
        elif isinstance(value, str):
            for hit in RX.finditer(value):
                # These words describe the article's research subject. Report them individually.
                context = value[max(0, hit.start()-25):hit.end()+35]
                research_term = (hit[0].lower() in {"rule-based", "ai-generated"} and len(context) > 40
                                 and context in source)
                findings.append((location, line, pid, at, hit[0], "research term" if research_term else "editorial"))
    walk(site, "", "embedded", html[:html.index("const SITE_DATA", start)].count("\n") + 1, "")
    walk(archive, "", "radar_latest", 1, "")
    return findings


if __name__ == "__main__":
    print("Patterns:", json.dumps(PATTERNS, ensure_ascii=False))
    rows = inspect((ROOT / "index.html").read_text(encoding="utf8"),
                   json.loads((ROOT / "data/radar_latest.json").read_bytes()))
    for row in rows:
        print(*row, sep=" | ")
    for surface in ("shell", "embedded", "radar_latest"):
        selected = [r for r in rows if r[0] == surface]
        print(surface, "literal hits", len(selected), "editorial hits", sum(r[-1] == "editorial" for r in selected))
    sys.exit(int(any(r[-1] == "editorial" for r in rows)))
