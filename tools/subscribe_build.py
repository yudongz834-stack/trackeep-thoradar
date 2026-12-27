#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""订阅件生成（RSS／REST API／AI 助手文档／Skill 说明读同一份 v2 数据）。

产物（全静态、匿名只读、不要 Key，随 OSS+CDN 发布）：
  feed.xml                 RSS 2.0（近 7 天逐篇，最多 50 篇，阅读器提醒）
  api/v1/daily.json        今日批次（日报同源）
  api/v1/recent-7d.json    完整滚动近 7 天精简索引（合并 1d + 7d）
  api/v1/weekly.json       周报（--weekly，上一个完整自然周；仅生成文件，部署验证后由 push_notify 推送）
  api/v1/monthly.json      月报（--monthly，上一个完整自然月；仅生成文件，部署验证后由 push_notify 推送）
  llms.txt / agent.md      AI 助手路标与完整查阅手册
  thoradar-skill/README.md Agent Skill 接入说明（同源指向 agent.md）
"""
import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone, time as dtime
from email.utils import format_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.common import BJ_TZ, atomic_write_text  # noqa: E402
from engine.i18n import status_pauses_interpretation  # noqa: E402
from engine.oncology import CATEGORIES, is_official_thoracic_oncology, map_to_six_directions  # noqa: E402
from engine.publication import DETAIL_SECTIONS, WINDOWS  # noqa: E402
from tools import agent_docs, notify_common as nc  # noqa: E402

SITE = nc.SITE_URL


def read_json(path):
    return json.loads(path.read_bytes())


def previous_period(anchor: date, mode: str) -> tuple:
    """按 v2 锚定日计算上一完整自然期，补跑仍取同一组闭区间。"""
    if mode == "weekly":
        end = anchor - timedelta(days=anchor.weekday() + 1)
        start = end - timedelta(days=6)
        fmt = "%m-%d" if start.year == end.year else "%Y-%m-%d"
        return start, end, f"周报（{start:{fmt}}~{end:{fmt}}）"
    if mode == "monthly":
        end = anchor.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end, f"月报（{end:%Y-%m}）"
    raise ValueError(f"Unknown period: {mode}")


def load_v2(root, days=31, *, feed_only=False, manifest=None):
    if manifest is None:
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
        # 任一分片要求暂停即生效，避免日分片的 False 覆盖索引的 True；暂停时同步清空全部原始双语解读字段。
        paused = row.get("paused") is True or nc.interpretation_paused(detail)
        source = {**row, **detail, "paused": paused}
        source.pop("curated", None)
        if paused:
            for key in DETAIL_SECTIONS:
                source[key] = ""
        direction = map_to_six_directions(source)
        if (not is_official_thoracic_oncology(source) or row["category"] != direction
                or row["category_label"] != CATEGORIES[direction]):
            raise ValueError(f"{row['id']}: invalid official topic or direction")
        if feed_only and day != manifest["anchor_date"]:
            # A wide title may need the abstract to establish a thoracic endpoint.
            item = dict(row, abstract_en=detail["abstract_en"], paused=paused)
            item.pop("curated", None)
            papers.append(item)
            continue
        papers.append({
            **source, "id": f"pmid_{row['id']}", "zone": row["zone_zh"], "jsub": row["jsub_zh"],
            "study_type": row["study_type_zh"], "study_type_en": row["study_type_en"],
            "pico": {"p": "", "ic": ""} if paused else {"p": detail["pico_p_zh"], "ic": detail["pico_ic_zh"]},
            "results": "" if paused else detail["results_zh"],
            "authors_conclusion": "" if paused else detail["conclusion_zh"],
            "publish_state": "degraded" if paused else "full",
        })
    return {**manifest, "papers": papers}


def _anchor(radar: dict):
    day = (radar.get("anchor_date")
           or max((p.get("briefing_date") or "" for p in radar.get("papers", [])), default="")
           or (radar.get("generated_at") or "")[:10])
    return date.fromisoformat(day) if day else None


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
    end_d = _anchor(radar)
    if not end_d:
        return papers
    start_d = end_d - timedelta(days=days - 1)
    return [p for p in papers
            if start_d <= date.fromisoformat(p.get("briefing_date") or end_d.isoformat()) <= end_d]


# Subscription schema. Legacy hot files can contain internal editorial and audit fields.
API_FIELDS = (
    "id", "pmid", "doi", "nct_id", "url", "notice_url", "trial_url", "pub_date", "briefing_date",
    "journal_abbr", "journal_full", "tier", "tier_scheme", "jcat", "jsub", "if_val", "zone",
    "warned", "study_type", "study_type_en", "category", "category_label", "score_total",
    "publish_state", "status", "title_zh", "title_en", "authors", "affiliation_highlight",
    "pico", "results", "authors_conclusion", "abstract_en",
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
        if paper.get("status_stale") is True or (
            isinstance(paper.get("status"), dict) and paper["status"].get("stale") is True
        ):
            row["status_stale"] = True
        if nc.interpretation_paused(paper):
            row.update(pico={"p": "", "ic": ""}, results="", authors_conclusion="")
            if "publish_state" in row:
                row["publish_state"] = "degraded"
        result.append(row)
    return result


def build_feed(radar: dict) -> str:
    """RSS 2.0：近 7 天逐篇（阅读器订阅面）。"""
    # 与日报共用内容生成时刻，确保同一版数据重建出的 RSS 一致。
    generated_at = radar.get("generated_at")
    built = datetime.fromisoformat(generated_at) if generated_at else datetime.now(BJ_TZ)
    if built.tzinfo is None:
        built = built.replace(tzinfo=BJ_TZ)
    end = _anchor(radar)
    span = f"{end - timedelta(days=6)}～{end}，" if end else ""
    rows = sorted(_window(radar, 7), key=lambda p: p.get("briefing_date") or "", reverse=True)[:50]
    items = []
    for p in rows:
        t = (p.get("title_zh") or p.get("title_en") or "(无题)")
        url = p.get("url") or f"https://pubmed.ncbi.nlm.nih.gov/{p.get('pmid', '')}/"
        desc = f"{p.get('journal_abbr', '')} · {p.get('tier', '')} · {p.get('score_total', 0)} 分 · {p.get('category_label', '')}"
        if nc.interpretation_paused(p):
            desc = "[暂停解读·存在出版警示] " + desc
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
            '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>\n'
            f"  <title>Thoradar</title>\n  <link>{SITE}</link>\n"
            f"  <description>Thoradar · 近 7 天（{span}最多 50 篇） · 103 本核心期刊的胸外科与胸部肿瘤文献</description>\n"
            "  <language>zh-cn</language>\n"
            f"  <lastBuildDate>{format_datetime(built)}</lastBuildDate>\n"
            f'  <atom:link href="{SITE.rstrip("/")}/feed.xml" rel="self" type="application/rss+xml"/>\n'
            + "\n".join(items) + "\n</channel></rss>\n")


def _xml(s) -> str:
    return (str(s or "")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_daily_api(radar: dict) -> dict:
    rows = _window(radar, 1)
    return {"date": max((p.get("briefing_date") or "" for p in rows), default=radar.get("anchor_date", "")),
            "window_days": 1, "timezone": "Asia/Shanghai",
            "generated_at": radar.get("generated_at"), "count": len(rows),
            "categories": dict(Counter(p.get("category_label") or "其他" for p in rows)),
            "papers": _public(rows)}


def build_skill_readme() -> str:
    return agent_docs.build_skill_readme(SITE)


def _load_v2_safety_index(root: Path) -> dict[str, dict]:
    """Build {pmid: {status, paused, status_stale, notice_url}} from current v2 shards."""
    manifest_path = root / "data/v2/manifest.json"
    if not manifest_path.is_file():
        return {}
    manifest = read_json(manifest_path)
    out: dict[str, dict] = {}
    days_meta = manifest.get("days") or {}
    details_cache: dict[str, dict] = {}
    for name in WINDOWS:
        meta = (manifest.get("index_shards") or {}).get(name)
        if not isinstance(meta, dict) or not meta.get("path"):
            continue
        shard_path = root / meta["path"]
        if not shard_path.is_file():
            continue
        for row in read_json(shard_path).get("papers", []):
            pid = str(row.get("pmid") or row.get("id") or "").strip()
            day = str(row.get("briefing_date") or "")
            if not pid or pid in out:
                continue
            detail = {}
            if day in days_meta:
                if day not in details_cache:
                    dpath = root / days_meta[day]["path"]
                    details_cache[day] = read_json(dpath).get("details", {}) if dpath.is_file() else {}
                detail = details_cache[day].get(pid) or {}
            status = detail.get("status") if isinstance(detail.get("status"), dict) else {}
            out[pid] = {
                "status": dict(status),
                "paused": row.get("paused") is True or detail.get("paused") is True or status_pauses_interpretation(status),
                "status_stale": row.get("status_stale") is True or status.get("stale") is True,
                "notice_url": detail.get("notice_url") or "",
            }
    return out


def apply_latest_safety_to_period(
    payload: dict,
    *,
    status_overlay: dict[str, dict] | None = None,
    v2_safety: dict[str, dict] | None = None,
) -> tuple[dict, int]:
    """Overlay latest publication status onto an existing weekly/monthly report without altering period metadata."""
    overlay = status_overlay or {}
    v2_map = v2_safety or {}
    papers = payload.get("papers")
    if not isinstance(papers, list):
        return payload, 0

    changed = 0
    updated_papers = []
    for paper in papers:
        if not isinstance(paper, dict):
            updated_papers.append(paper)
            continue
        pid = nc.paper_pmid(paper)
        v2_entry = v2_map.get(pid) if pid else None
        live = overlay.get(pid) if pid else None

        cur_status = paper.get("status") if isinstance(paper.get("status"), dict) else {}
        merged_status = dict(cur_status)
        is_stale = paper.get("status_stale") is True or cur_status.get("stale") is True
        notice_url = paper.get("notice_url") or ""

        if isinstance(v2_entry, dict) and isinstance(v2_entry.get("status"), dict) and v2_entry["status"]:
            merged_status = dict(v2_entry["status"])
            is_stale = bool(v2_entry.get("status_stale"))
            if v2_entry.get("notice_url"):
                notice_url = str(v2_entry["notice_url"])
        elif isinstance(live, dict):
            if live.get("kind"):
                merged_status = {
                    **(cur_status if cur_status.get("kind") == live["kind"] else {}),
                    **live,
                }
                is_stale = live.get("stale") is True
            elif live.get("stale") is True:
                is_stale = True

        # Keep nested status strictly within public schema keys.
        clean_status = {
            "kind": str(merged_status.get("kind") or cur_status.get("kind") or "unknown"),
            "note": str(merged_status.get("note") or ""),
            "notice_pmid": str(merged_status.get("notice_pmid") or ""),
            "notice_ref": str(merged_status.get("notice_ref") or ""),
            "impact_known": merged_status.get("impact_known") is True,
        }
        if clean_status["notice_pmid"]:
            notice_url = f"https://pubmed.ncbi.nlm.nih.gov/{clean_status['notice_pmid']}/"

        # Conservative pause check: any latest source requiring pause takes precedence;
        # never clear an existing pause unless authoritative status explicitly confirms ok / impact_known=True.
        latest_pauses = status_pauses_interpretation(clean_status) or (
            isinstance(v2_entry, dict) and v2_entry.get("paused") is True
        )
        latest_explicitly_ok = (
            (isinstance(v2_entry, dict) and not v2_entry.get("paused"))
            or (isinstance(live, dict) and bool(live.get("kind")) and not status_pauses_interpretation(clean_status))
        )
        was_paused = nc.interpretation_paused(paper)
        should_pause = latest_pauses or (was_paused and not latest_explicitly_ok)

        row = dict(paper)
        row["status"] = clean_status
        if notice_url or "notice_url" in row:
            row["notice_url"] = notice_url
        if is_stale:
            row["status_stale"] = True
        else:
            row.pop("status_stale", None)

        if should_pause:
            row["publish_state"] = "degraded"
            row["pico"] = {"p": "", "ic": ""}
            row["results"] = ""
            row["authors_conclusion"] = ""
            if "paused" in row:
                row["paused"] = True

        if row != paper:
            changed += 1
        updated_papers.append(row)

    if changed == 0:
        return payload, 0
    return {**payload, "papers": updated_papers}, changed


def sync_existing_period_reports(root: Path, output: Path) -> list[tuple[str, int]]:
    """Re-apply latest publication status onto existing weekly/monthly snapshots without altering period_end."""
    status_path = root / "data/status.json"
    status_overlay = read_json(status_path).get("papers", {}) if status_path.is_file() else {}
    v2_safety = _load_v2_safety_index(root)
    updates: list[tuple[str, int]] = []
    for kind in ("weekly", "monthly"):
        target = output / f"api/v1/{kind}.json"
        if not target.is_file():
            continue
        payload = read_json(target)
        refreshed, count = apply_latest_safety_to_period(
            payload, status_overlay=status_overlay, v2_safety=v2_safety,
        )
        if count > 0:
            atomic_write_text(target, json.dumps(refreshed, ensure_ascii=False, indent=1))
            updates.append((kind, count))
    return updates


INSTALL_PROMPT = """请安装 Thoradar Skill：{site}/thoradar-skill/README.md
装完在你平时执行命令的环境里请求一次 {site}/api/v1/daily.json；连不上的话，告诉我要怎么给你开联网。
装完告诉我是否需要开启新会话。"""


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build Thoradar v2 subscription files")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--weekly", action="store_true")
    mode_group.add_argument("--monthly", action="store_true")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output-root", type=Path)
    args = parser.parse_args(argv)
    output = args.output_root or args.root
    mode = "weekly" if args.weekly else "monthly" if args.monthly else "daily"
    if mode in ("weekly", "monthly"):
        manifest = read_json(args.root / "data/v2/manifest.json")
        anchor = date.fromisoformat(manifest["anchor_date"])
        start, end, label = previous_period(anchor, mode)
        # 索引分片按距锚定日的天数划分。补跑也必须读到上期首日，再排除本期。
        lookback = (anchor - start).days + 1
        radar = load_v2(args.root, lookback, manifest=manifest)
        first, last = start.isoformat(), end.isoformat()
        rows = [p for p in radar["papers"] if first <= p["briefing_date"] <= last]
        payload = {"period": label, "period_start": first, "period_end": last,
                   "anchor_date": manifest["anchor_date"], "generated_at": manifest["generated_at"],
                   "count": len(rows), "papers": _public(rows)}
        atomic_write_text(output / f"api/v1/{mode}.json", json.dumps(payload, ensure_ascii=False, indent=1))
        print(f"订阅件生成：api/v1/{mode}.json · {label} · {len(rows)} 篇")
    else:
        # 日常产物：feed + daily API + AI 助手文档（llms.txt / agent.md / skill README / recent-7d.json）
        radar = load_v2(args.root, 7, feed_only=True)
        atomic_write_text(output / "feed.xml", build_feed(radar))
        atomic_write_text(output / "api/v1/daily.json", json.dumps(build_daily_api(radar), ensure_ascii=False, indent=1))
        agent_docs.write_agent_docs(args.root, output, site=SITE)
        period_updates = sync_existing_period_reports(args.root, output)
        sync_note = (
            " · 周期状态同步(" + ", ".join(f"{k}:{n}篇" for k, n in period_updates) + ")"
            if period_updates else ""
        )
        print(f"订阅件生成：feed.xml {min(50, len(_window(radar, 7)))} 篇 · daily.json · recent-7d.json · agent docs{sync_note}")
        print("安装提示词（给同事/Agent）：\n" + INSTALL_PROMPT.format(site=SITE.rstrip("/")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
