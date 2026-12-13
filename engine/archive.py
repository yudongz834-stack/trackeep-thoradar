"""Canonical archive validation, same-day reconciliation and rolling-window selection."""

import json
import os
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from engine.common import PaperI18nError, log


def _briefing_day(value: Any) -> str:
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("briefing_date 必须为 YYYY-MM-DD")
    return value

def _pmid_key(value: Any) -> str:
    text = str(value).strip()
    if not re.fullmatch(r"[0-9]+", text):
        raise ValueError("PMID 必须为非空数字")
    return text.lstrip("0") or "0"

def _index_archive_papers(papers: list, day: Optional[str] = None) -> dict[str, dict]:
    if not isinstance(papers, list):
        raise ValueError("papers 必须为列表")
    indexed = {}
    for paper in papers:
        if not isinstance(paper, dict):
            raise ValueError("日档文献行必须为对象")
        paper_day = _briefing_day(paper.get("briefing_date"))
        if day is not None and paper_day != day:
            raise ValueError("日档文献日期与目标日期不一致")
        pmid = _pmid_key(paper.get("pmid"))
        if pmid in indexed:
            raise ValueError(f"日档内 PMID {pmid} 重复")
        indexed[pmid] = paper
    return indexed

def strict_pmid_index(papers: list, day: str) -> dict[str, dict]:
    """校验要写入单个日档的文献行，按规范化 PMID 建索引。"""
    return _index_archive_papers(papers, _briefing_day(day))

def _archive_rows(record: Any) -> list:
    if not isinstance(record, dict) or not isinstance(record.get("papers"), list):
        raise ValueError("日档缺少 papers 列表")
    return record["papers"]

def _archive_precedence(name: str, day: str) -> tuple[bool, bool, str]:
    return name == f"{day}.json", name == f"{day}-mesh.json", name

def _same_day_sources(records: dict, day: str) -> dict[str, tuple[str, dict]]:
    _briefing_day(day)
    if not isinstance(records, dict) or any(not isinstance(name, str) for name in records):
        raise ValueError("日档索引必须为对象")
    sources = {}
    for name in sorted(records, key=lambda name: _archive_precedence(name, day)):
        # 历史文件名可能与行日期不同，同日成员始终按行日期取。
        for pmid, paper in _index_archive_papers(_archive_rows(records[name])).items():
            if paper["briefing_date"] == day:
                sources[pmid] = name, paper
    return sources

def same_day_union(records: dict, day: str) -> dict[str, dict]:
    """按行日期组装当天并集，日报优先于 MeSH，历史来源补缺。"""
    return {pmid: paper for pmid, (_, paper) in _same_day_sources(records, day).items()}

def _project_historical_curation(records: dict, pmid: str, source: str, paper: dict) -> dict:
    day = paper["briefing_date"]
    production = f"{day}.json", f"{day}-mesh.json"
    if source not in production:
        for name in production:
            overrides = records.get(name, {}).get("historical_curation")
            if isinstance(overrides, dict) and pmid in overrides:
                return dict(paper, curated=overrides[pmid])
    return paper

def _publication_index(records: dict, day: str) -> dict[str, dict]:
    return {pmid: _project_historical_curation(records, pmid, name, paper)
            for pmid, (name, paper) in _same_day_sources(records, day).items()}

def _score_sorted_papers(indexed: dict[str, dict]) -> list[dict]:
    ordered = sorted(indexed, key=lambda pmid: (-float(indexed[pmid].get("score_total") or 0),
                                               len(pmid), pmid))
    return [indexed[pmid] for pmid in ordered]

def _merge_daily_papers(old: dict[str, dict], incoming: dict[str, dict]) -> list[dict]:
    return _score_sorted_papers({**old, **incoming})

def _target_archive_index(record: dict, name: str, day: str) -> dict[str, dict]:
    try:
        if record.get("briefing_date") != day:
            raise ValueError("日档日期与目标日期不一致")
        return strict_pmid_index(record["papers"], day)
    except ValueError as exc:
        raise PaperI18nError(f"【同日合并拒绝】date={day} file={name} {exc}") from None

def _check_same_day_candidate(previous: dict, candidate: dict, name: str, day: str,
                              old: dict[str, dict], incoming: dict[str, dict]) -> None:
    final = _target_archive_index(candidate[name], name, day)
    day_before = same_day_union(previous, day).keys()
    day_after = same_day_union(candidate, day).keys()
    missing_old = (old.keys() - final.keys()) | (day_before - day_after)
    missing_batch = incoming.keys() - final.keys()
    unexpected = final.keys() - (old.keys() | incoming.keys())
    if missing_old or missing_batch or unexpected:
        sample = ",".join(sorted(missing_old | missing_batch | unexpected)[:8])
        raise PaperI18nError(f"【同日合并拒绝】date={day} file={name} old={len(old)} "
                             f"batch={len(incoming)} candidate={len(final)} missing_old={len(missing_old)} "
                             f"missing_batch={len(missing_batch)} unexpected={len(unexpected)} sample_pmids={sample}")
    if incoming:
        log(f"【同日合并完成】date={day} file={name} old={len(old)} batch={len(incoming)} "
            f"overlap={len(old.keys() & incoming.keys())} new={len(incoming.keys() - old.keys())} "
            f"candidate={len(final)}")
    else:
        log(f"【同日合并保留】date={day} file={name} old={len(old)} batch=0 candidate={len(final)}")

def read_daily_archives(archive_dir: Path, *,
                        replacement: Optional[tuple[str, Dict[str, Any]]] = None,
                        strict: bool = False) -> Dict[str, Dict[str, Any]]:
    directory = Path(archive_dir)
    try:
        entries = list(directory.iterdir()) if strict else directory.glob("*.json")
    except FileNotFoundError:
        if directory.is_symlink():
            raise PaperI18nError("无法读取日档目录，无法确认发布范围") from None
        entries = []
    except OSError:
        raise PaperI18nError("无法读取日档目录，无法确认发布范围") from None
    paths = {}
    for path in entries:
        name = os.path.normcase(path.name)
        if not name.endswith(".json"):
            continue
        if strict and name in paths:
            raise PaperI18nError(f"日档文件名 {name} 重复，无法确认发布范围")
        paths[name] = path
    names = set(paths)
    replacement_name = os.path.normcase(replacement[0]) if replacement is not None else None
    if replacement_name is not None:
        names.add(replacement_name)
    records = {}
    for name in sorted(names):
        try:
            rec = (replacement[1] if name == replacement_name else
                   json.loads(paths[name].read_text(encoding="utf-8")))
            rows = _archive_rows(rec)
            if strict:
                _index_archive_papers(rows)
                if "briefing_date" in rec:
                    _briefing_day(rec["briefing_date"])
                if not isinstance(rec.get("funnel", {}), dict):
                    raise ValueError("日档 funnel 必须为对象")
                overrides = rec.get("historical_curation", {})
                if not isinstance(overrides, dict) or any(type(flag) is not bool for flag in overrides.values()):
                    raise ValueError("日档 historical_curation 必须为 PMID 到精选标记的映射")
        except (OSError, TypeError, ValueError):
            if strict:
                raise PaperI18nError(f"日档 {name} 损坏，无法确认发布范围") from None
            log(f"⚠ 日档 {name} 损坏跳过")
            continue
        records[name] = rec
    return records

def radar_window(records: Dict[str, Dict[str, Any]], days: int) -> tuple[List[Dict[str, Any]], str, int]:
    """跨日取最新行，同日按来源优先级选胜，以最新有效日期为锚（含零入库日档）。"""
    by_pmid = {}
    record_days = []
    for name, record in records.items():
        if "briefing_date" in record:
            try:
                record_days.append(_briefing_day(record["briefing_date"]))
            except ValueError:
                pass
        for paper in record["papers"]:
            try:
                pmid = _pmid_key(paper.get("pmid"))
                paper_day = _briefing_day(paper.get("briefing_date"))
            except (AttributeError, ValueError):
                # 宽松的 build_radar_archive 仍可从其他历史行重建。
                continue
            rank = (paper_day, *_archive_precedence(name, paper_day))
            if pmid not in by_pmid or rank >= by_pmid[pmid][0]:
                by_pmid[pmid] = rank, paper
    paper_days = [rank[0] for rank, _ in by_pmid.values()]
    anchor = max(paper_days + record_days, default="")
    if not anchor:
        return [], "", 0
    cutoff = (date.fromisoformat(anchor) - timedelta(days=days - 1)).isoformat()
    latest = {}
    older = []
    for pmid, (rank, paper) in by_pmid.items():
        if cutoff <= rank[0]:
            paper = _project_historical_curation(records, pmid, rank[-1], paper)
            if rank[0] == anchor:
                latest[pmid] = paper
            else:
                older.append(paper)
    window = _score_sorted_papers(latest) + older
    window = [dict(paper, if_val=None) if paper.get("if_val") == 0.0 else paper for paper in window]
    return window, anchor, len(by_pmid)

def _publication_funnel(records: dict, day: str, papers: list[dict]) -> dict:
    sources = [name for name, record in records.items()
               if any(paper["briefing_date"] == day for paper in record["papers"])]
    name = max(sources, key=lambda name: _archive_precedence(name, day), default=f"{day}.json")
    return {**records.get(name, {}).get("funnel", {}),
            "final": len(papers), "curated": sum(bool(paper.get("curated")) for paper in papers)}
