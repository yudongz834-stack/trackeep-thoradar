#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""订阅件生成（照搬 AIHOT 四通道：RSS／REST API／Agent Skill／MCP 读同一份数据）。

产物（全静态、匿名只读、不要 Key，随 Pages 发布）：
  feed.xml                 RSS 2.0（近 7 天逐篇，阅读器可订）
  api/v1/daily.json        今日批次（日报同源）
  api/v1/weekly.json       周报（仅周一 --weekly 生成）
  api/v1/monthly.json      月报（仅每月 1 日 --monthly 生成）
  thoradar-skill/README.md Agent Skill 安装件（装一次免更新）

节奏（照搬 AIHOT）：日报每天；周报周一；月报每月 1 日。
--weekly / --monthly 生成对应件并推飞书卡片（经 push_notify 同一条线）。
"""
import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone, time as dtime
from email.utils import format_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import push_notify as pn  # noqa: E402  复用 _clip/MSG_LIMIT/send_feishu/日志

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from engine.common import atomic_write_text
from engine.publication import WINDOWS
from engine.oncology import CATEGORIES, is_official_thoracic_oncology, map_to_six_directions
from engine.i18n import status_pauses_interpretation

SITE = pn.SITE_URL


def read_json(path):
    return json.loads(path.read_bytes())


def load_v2(root, days=31, *, feed_only=False):
    manifest = read_json(root / "data/v2/manifest.json")
    start = (date.fromisoformat(manifest["anchor_date"]) - timedelta(days=days - 1)).isoformat()
    rows = []
    for name, cutoff in WINDOWS.items():
        rows.extend(read_json(root / manifest["index_shards"][name]["path"])["papers"])
        if cutoff >= days:
            break
    details_by_day = {}
    papers = []
    for row in rows:
        day = row["briefing_date"]
        if day < start:
            continue
        if day not in details_by_day:
            details_by_day[day] = read_json(root / manifest["days"][day]["path"])["details"]
        detail = details_by_day[day][row["id"]]
        source = {**row, **detail}
        direction = map_to_six_directions(source)
        if (not is_official_thoracic_oncology(source) or row["category"] != direction
                or row["category_label"] != CATEGORIES[direction]):
            raise ValueError(f"{row['id']}: invalid official topic or direction")
        if feed_only and day != manifest["anchor_date"]:
            # A wide title may need the abstract to establish a thoracic endpoint.
            papers.append(dict(row, abstract_en=detail["abstract_en"]))
            continue
        papers.append({
            **source, "id": f"pmid_{row['id']}", "zone": row["zone_zh"], "jsub": row["jsub_zh"],
            "study_type": row["study_type_zh"], "study_type_en": row["study_type_en"],
            "pico": {"p": detail["pico_p_zh"], "ic": detail["pico_ic_zh"]},
            "results": detail["results_zh"], "authors_conclusion": detail["conclusion_zh"],
            "publish_state": "degraded" if row["paused"] else "full",
        })
    return {**manifest, "papers": papers}


def _window(radar: dict, days: int) -> list:
    """近 N 天批次（含今天；按 briefing_date 取窗）。"""
    source = radar.get("papers", [])
    papers = []
    for p in source:
        if is_official_thoracic_oncology(p):
            direction = map_to_six_directions(p)
            papers.append(dict(p, category=direction, category_label=CATEGORIES[direction]))
    if not papers:
        return []
    end = (radar.get("anchor_date") or max((p.get("briefing_date") or "") for p in source)
           or (radar.get("generated_at") or "")[:10])
    if not end:
        return list(papers)
    end_d = date.fromisoformat(end)
    start_d = end_d - timedelta(days=days - 1)
    return [p for p in papers
            if start_d <= date.fromisoformat(p.get("briefing_date") or end) <= end_d]


# Subscription schema. Legacy hot files can contain internal editorial and audit fields.
API_FIELDS = (
    "id", "pmid", "doi", "nct_id", "url", "notice_url", "trial_url", "pub_date", "briefing_date",
    "journal_abbr", "journal_full", "tier", "tier_scheme", "jcat", "jsub", "if_val", "zone",
    "warned", "study_type", "study_type_en", "category", "category_label", "score_total",
    "publish_state", "status", "title_zh", "title_en", "authors", "affiliation_highlight",
    "pico", "results", "authors_conclusion", "abstract_en", "curated",
)
API_NESTED = {"status": ("kind", "note", "notice_pmid", "notice_ref", "impact_known"),
              "pico": ("p", "ic")}
# Stable reader-facing fields also exist on sparse legacy records.
API_CORE_TEXT = ("pmid", "title_en", "title_zh", "abstract_en", "journal_abbr", "tier",
                 "category_label", "url", "pub_date", "briefing_date")


def _public(papers: list) -> list:
    result = []
    for paper in papers:
        row = {k: paper[k] for k in API_FIELDS if k in paper}
        # Structured legacy values must not smuggle an internal object through a public text field.
        for k in row.keys() - API_NESTED.keys() - {"jsub"}:
            if isinstance(row[k], (dict, list)):
                row[k] = None
        if "jsub" in row:
            tags = row["jsub"] if isinstance(row["jsub"], list) else []
            row["jsub"] = [tag for tag in tags if isinstance(tag, str)]
        for key in API_CORE_TEXT:
            row.setdefault(key, "")
        row.setdefault("score_total", None)
        for k, keys in API_NESTED.items():
            if k in row:
                fields = row[k] if isinstance(row[k], dict) else {}
                row[k] = {key: fields[key] for key in keys if key in fields
                          and not isinstance(fields[key], (dict, list))}
        if paper.get("paused") is True or status_pauses_interpretation(row.get("status") or {}):
            row.update(pico={"p": "", "ic": ""}, results="", authors_conclusion="")
        result.append(row)
    return result


def compose_period(radar: dict, label: str, days: int) -> tuple:
    """周报/月报卡片：(title, body)。label 如 '周报 (11-03~11-09)'。"""
    rows = _window(radar, days)
    title = f"🫁 胸科雷达 · {label}"
    lines = [f"数据时间 {(radar.get('generated_at') or '')[:16]} · 窗内共 **{len(rows)}** 篇"]
    cats = Counter(p.get("category_label") or "其他" for p in rows)
    if cats:
        lines.append("分类分布：" + " ｜ ".join(f"{k} {v}" for k, v in cats.most_common(8)))
    lines.append("")
    top = sorted(rows, key=lambda p: -(p.get("score_total") or 0))[:15]
    lines.append(f"**窗内精选 Top{len(top)}**")
    for i, p in enumerate(top, 1):
        t = (p.get("title_zh") or p.get("title_en") or "(无题)")[:42]
        url = p.get("url") or f"https://pubmed.ncbi.nlm.nih.gov/{p.get('pmid', '')}/"
        lines.append(f"{i}. [{t}]({url})")
        lines.append(f"   {p.get('journal_abbr', '?')} · {p.get('tier', '')} · {p.get('score_total', 0)} 分")
    lines.append("")
    lines.append(f"[🌐 全量看板]({SITE})")
    return title, pn._clip("\n".join(lines).replace("*", ""))


def build_feed(radar: dict) -> str:
    """RSS 2.0：近 7 天逐篇（阅读器订阅面）。"""
    rows = sorted(_window(radar, 7), key=lambda p: p.get("briefing_date") or "", reverse=True)[:50]
    items = []
    for p in rows:
        t = (p.get("title_zh") or p.get("title_en") or "(无题)")
        url = p.get("url") or f"https://pubmed.ncbi.nlm.nih.gov/{p.get('pmid', '')}/"
        desc = f"{p.get('journal_abbr', '')} · {p.get('tier', '')} · {p.get('score_total', 0)} 分 · {p.get('category_label', '')}"
        try:
            dt = datetime.combine(date.fromisoformat(p.get("briefing_date")), dtime(8, 0),
                                  tzinfo=timezone(timedelta(hours=8)))
            pub = format_datetime(dt)
        except (TypeError, ValueError):
            pub = ""
        items.append(f"    <item>\n      <title>{_xml(t)}</title>\n      <link>{_xml(url)}</link>\n"
                     f"      <description>{_xml(desc)}</description>\n      <pubDate>{pub}</pubDate>\n"
                     f"      <category>{_xml(p.get('category_label') or '')}</category>\n    </item>")
    return ("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
            "<rss version=\"2.0\"><channel>\n"
            f"  <title>胸科雷达 ThorRadar</title>\n  <link>{SITE}</link>\n"
            "  <description>胸科雷达每日精选 · 103 本核心期刊的胸外科与胸部肿瘤文献</description>\n"
            + "\n".join(items) + "\n</channel></rss>\n")


def _xml(s) -> str:
    return (str(s or "")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_daily_api(radar: dict) -> dict:
    rows = _window(radar, 1)
    return {"date": max((p.get("briefing_date") or "" for p in rows), default=radar.get("anchor_date", "")),
            "generated_at": radar.get("generated_at"), "count": len(rows),
            "categories": dict(Counter(p.get("category_label") or "其他" for p in rows)),
            "papers": _public(rows)}


SKILL_MD = """# 胸科雷达 ThorRadar · Agent Skill

> 装一次，以后不用再更新。匿名只读，不用注册，不用 API Key。
> 照搬 AIHOT 的接入形态；数据同源：日报／周报／月报／近 7 天池。

## 你（Agent）怎么取数

- 今日日报：GET {site}/api/v1/daily.json
- 周报（周一更新）：GET {site}/api/v1/weekly.json
- 月报（每月 1 日更新）：GET {site}/api/v1/monthly.json
- 近 7 天逐篇（RSS 同源）：GET {site}/feed.xml

JSON 结构：{{date, generated_at, count, categories, papers[]}}；
papers 每条：title_zh/title_en、journal_abbr、tier(S/A/B/C/D)、score_total（临床价值＋方法学严谨＋期刊加分）、
category_label、url(PubMed)、pmid、pub_date。

## 回答规矩

- 引用文献必须带 PubMed 链接（papers[].url）；
- 注明时间范围与数据时间（generated_at）；
- 只答胸科口径（肺癌/食管/胸外手术/呼吸危重/睡眠呼吸/胸部影像/纵隔）；
  其他科的文在池子里但不作推荐重点。
"""


def build_skill_readme() -> str:
    return SKILL_MD.format(site=SITE.rstrip("/"))


INSTALL_PROMPT = """请安装胸科雷达 Skill：{site}/thoradar-skill/README.md
装完在你平时执行命令的环境里请求一次 {site}/api/v1/daily.json；连不上的话，告诉我要怎么给你开联网。
装完告诉我是否需要开启新会话。"""


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build ThorRadar v2 subscription files")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--weekly", action="store_true")
    mode_group.add_argument("--monthly", action="store_true")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output-root", type=Path)
    args = parser.parse_args(argv)
    output = args.output_root or args.root
    mode = "weekly" if args.weekly else "monthly" if args.monthly else "daily"
    radar = load_v2(args.root, 31 if args.monthly else 7, feed_only=mode == "daily")

    if mode == "weekly":
        d = radar.get("generated_at", "")[:10]
        d = date.fromisoformat(d) if d else date.today()
        monday = d - timedelta(days=d.weekday())
        label = f"周报（{monday.month:02d}-{monday.day:02d}~{(monday + timedelta(days=6)).month:02d}-{(monday + timedelta(days=6)).day:02d}）"
        title, body = compose_period(radar, label, 7)
        atomic_write_text(output / "api/v1/weekly.json", json.dumps(
            {"period": label, "generated_at": radar.get("generated_at"),
             "count": len(_window(radar, 7)), "papers": _public(_window(radar, 7))},
            ensure_ascii=False, indent=1))
        _push(title, body, "weekly")
    elif mode == "monthly":
        d = radar.get("generated_at", "")[:10]
        d = date.fromisoformat(d) if d else date.today()
        first = d.replace(day=1)
        prev_last = first - timedelta(days=1)
        label = f"月报（{prev_last.year}-{prev_last.month:02d}）"
        title, body = compose_period(radar, label, 31)
        atomic_write_text(output / "api/v1/monthly.json", json.dumps(
            {"period": label, "generated_at": radar.get("generated_at"),
             "count": len(_window(radar, 31)), "papers": _public(_window(radar, 31))},
            ensure_ascii=False, indent=1))
        _push(title, body, "monthly")
    else:
        # 日常三件：feed + daily API + skill README
        atomic_write_text(output / "feed.xml", build_feed(radar))
        atomic_write_text(output / "api/v1/daily.json", json.dumps(build_daily_api(radar), ensure_ascii=False, indent=1))
        skill = output / "thoradar-skill/README.md"
        if not skill.exists() or skill.read_text(encoding="utf-8") != build_skill_readme():
            atomic_write_text(skill, build_skill_readme())
        print(f"订阅件生成：feed.xml {min(50, len(_window(radar, 7)))} 篇 · daily.json · skill README")
        print("安装提示词（给同事/Agent）：\n" + INSTALL_PROMPT.format(site=SITE.rstrip("/")))
    return 0


def _push(title: str, body: str, kind: str) -> None:
    hook = pn.os.environ.get("FEISHU_WEBHOOK", "").strip()
    if not hook:
        print(f"{kind} 件已生成（FEISHU_WEBHOOK 未配，不推送）")
        return
    r = pn.send_feishu(hook, title, body)
    pn.log_push({"channel": "feishu", "kind": kind, **r})
    print(f"{kind} 飞书推送 {'成功' if r['ok'] else '失败'}（{r['attempts']} 发）{r.get('error', '')}")


if __name__ == "__main__":
    sys.exit(main())
