#!/usr/bin/env python3
"""ThorRadar daily collection, backfill and static publication entry points."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import tempfile
import time
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import thoradar_dualsource as dualbridge
from engine import publication
from engine.archive import (
    _briefing_day, _check_same_day_candidate, _merge_daily_papers, _pmid_key, _publication_funnel,
    _publication_index, _score_sorted_papers, _target_archive_index, radar_window, read_daily_archives,
    same_day_union, strict_pmid_index,
)
from engine.collection import (
    CollectionError, Collector, MESH_BACKSTOP_TERMS, journal_catalog_entries, journal_query,
    official_journals, toc_window,
)
from engine.oncology import (
    CATEGORIES, deduplicate_guidelines, is_official_thoracic_oncology, map_to_six_directions,
)
from engine.common import BJ_TZ, PaperI18nError, atomic_write_text, bj_today, log, stage
from engine.curation import CURATION_PROBLEM_BY_CATEGORY, _curate_publication_day, apply_curation
from engine.i18n import (
    I18N_BACKFILL_PARK_ROUNDS, I18N_ENGLISH_FIELDS, I18N_RULE_VERSION, I18N_STATUS_NOTE_EN,
    I18N_WINDOW_DAYS, SUMMARY_FIELDS, PaperI18nStore, PaperI18nUnmapped, PaperTranslator,
    TranslationDeadline, backfill_queue, i18n_language_matches, paper_i18n_parts, paper_text,
    source_is_english, status_pauses_interpretation, translation_reply, translation_source_hash,
    zone_label_en,
)
from engine.model import BudgetExceeded, IncompleteLLMResponse, LLMClient, llm_error_category
from engine.review import (
    LIBRARY_PRESCREEN_SYSTEM, REVIEW_HARD_CAP, REVIEW_SYSTEM, build_paper, guess_category,
    heuristic_prescreen, heuristic_score, llm_prescreen, review_one, thoracic_scope_gate,
)


ROOT = Path(__file__).resolve().parent

DATA_DIR = ROOT / "data"

INDEX_HTML = ROOT / "index.html"

JOURNALS_FILE = ROOT / "config" / "journals_taxonomy.json"

PAPER_WORKERS = int(os.environ.get("PAPER_WORKERS", "16"))

SCOPE_GATE_MODE = "block"


class JournalMatcher:
    """ISSN-L / P-ISSN / E-ISSN / NlmUniqueID / ISO 缩写 五重主键匹配期刊层级。"""

    def __init__(self, cfg: Dict[str, Any]) -> None:
        self.tiers = cfg.get("tiers", {})
        self.index: Dict[str, Dict[str, Any]] = {}
        for j in cfg.get("journals", []):
            for field in ("issn_l", "p_issn", "e_issn", "nlm_id", "iso_abbr", "title"):
                val = str(j.get(field, "")).strip().upper()
                if val:
                    self.index[val] = j
            # Historical names and identifiers must not displace a current primary key.
            for field in ("name", "former_nlm_id"):
                val = str(j.get(field, "")).strip().upper()
                if val:
                    self.index.setdefault(val, j)
            for alias in (j.get("name_aliases") or []):  # 换册 v4：别名并册行并入索引（setdefault 不夺已有主键）
                val = str(alias or "").strip().upper()
                if val:
                    self.index.setdefault(val, j)

    def match(self, p_issn: str = "", e_issn: str = "", issn_linking: str = "",
              nlm_id: str = "", iso_abbr: str = "", title: str = "") -> Dict[str, Any]:
        for cand in (issn_linking, p_issn, e_issn, nlm_id, iso_abbr, title):
            key = str(cand or "").strip().upper()
            if key and key in self.index:
                j = self.index[key]
                tier = j.get("tier_new", j.get("tier", "B"))  # 换册 v4 双读：新册读 tier_new，回滚旧册（无 tier_new）回落 tier
                meta = self.tiers.get(tier, {})
                return {
                    "matched": True,
                    "pool": j.get("pool"),
                    "tier": tier,
                    "if_val": j.get("if_2025") or None,
                    "zone": " · ".join(([f"JCR {j['jcr_quartile']}"] if j.get("jcr_quartile") else [])
                                       + ([j["cas_zone"]] if j.get("cas_zone") else [])) or "已收录期刊",
                    "journal_bonus": int(meta.get("score_bonus", 0)),
                    "whitelist_exempt": bool(meta.get("whitelist_exempt", False)),
                    "warned": bool(j.get("warned", False)),
                    "journal_abbr": j.get("iso_abbr") or j.get("name") or iso_abbr or title,
                    "journal_full": j.get("title") or j.get("name") or title,
                    "journal_category": str(j.get("category", "") or ""),  # 类目读处归一 str（配置层 1497 int＋1「待定」str 混装）
                    "journal_subtags": j.get("subtags", []),
                }
        return {
            "matched": False,
            "tier": "D",
            "if_val": None,
            "zone": "PubMed 收录期刊",
            "journal_bonus": 0,
            "whitelist_exempt": False,
            "warned": False,
            "journal_abbr": iso_abbr or title or "Unknown",
            "journal_full": title or "Unknown Journal",
            "journal_category": "",
            "journal_subtags": [],
        }

def journal_category_index(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """刊名（ISO 缩写/题名，大写）→ 阵地类目（1-10/待定）映射。
    唯一事实源：前端 SITE_DATA.journal_meta 注入与 tools/journal_qc 阵地周报复算共用，
    两处不得各写一份（防抄来漂移）。"""
    idx: Dict[str, Any] = {}
    for j in cfg.get("journals", []):
        cat = str(j.get("category", "") or "")  # 类目读处归一 str（配置层 int/str 混装）
        for field in ("iso_abbr", "title", "name"):  # name＝28 本空 ID 刊唯一身份（末位弱键）
            val = str(j.get(field, "")).strip().upper()
            if val:
                idx.setdefault(val, cat)
        for alias in (j.get("name_aliases") or []):
            val = str(alias or "").strip().upper()
            if val:
                idx.setdefault(val, cat)
    return idx

def journal_id_index(cfg: Dict[str, Any]) -> Dict[str, str]:
    """刊键（与 journal_abbr 生成链同源：iso_abbr→name→title，大写）→ NLM ID 映射。
    供前端期刊合集的稳定键（nlm_id 不可变；缩写会随改名漂移）；nlm_id 缺失的刊不进映射。
    平行于 journal_category_index 新增，不改其结构（tools/journal_qc 共用旧结构）。"""
    idx: Dict[str, str] = {}
    for j in cfg.get("journals", []):
        nlm = str(j.get("nlm_id", "") or "").strip()
        if not nlm:
            continue
        for name in (j.get("iso_abbr"), j.get("title"), j.get("name"), *j.get("name_aliases", [])):
            key = str(name or "").strip().upper()
            if key:
                idx.setdefault(key, nlm)
    return idx

HEALTH_YELLOW_DAYS = 45          # 静默 ≥45 天：提示（低频刊/季刊可能正常）

HEALTH_RED_DAYS = 100            # 静默 ≥100 天：报警（疑改名/停刊/检索键失效，人工核）

SEEN_LEDGER_DAYS = 90            # PMID 见过账本滚动窗（与站上滚动档案同宽）

DOI_LEDGER_DAYS = 365            # DOI 账本窗独拉一年（2026-10-26 与 PMID 账本解耦）：

def load_seen(path: Optional[Path] = None) -> Dict[str, str]:
    """见过账本：{pmid: 最后见到日期}，滚动 90 天。凡检查过（examined）的文章不再重看——
    这是双路架构的防重复税闸：目录路 3 天窗每日重拉，不去重预筛量会逐日滚雪球。"""
    path = path or (DATA_DIR / "seen_pmids.json")
    cutoff = (bj_today() - timedelta(days=SEEN_LEDGER_DAYS)).isoformat()
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 账本损坏从零重建（宁重看，勿漏看）
        state = {}
    if not isinstance(state, dict):
        state = {}
    clean: Dict[str, str] = {}
    for p, d in state.items():
        if not isinstance(d, str):
            continue
        try:
            if date.fromisoformat(d) >= date.fromisoformat(cutoff):
                clean[p] = d
        except ValueError:        # 坏日期串＝剪（与账本「宁重看，勿漏看」方向一致）
            continue
    return clean

def save_seen(state: Dict[str, str], path: Optional[Path] = None) -> None:
    path = path or (DATA_DIR / "seen_pmids.json")
    atomic_write_text(path, json.dumps(state, ensure_ascii=False))

def norm_doi(d: str) -> str:
    """DOI 归一：去 https://doi.org/ 与 doi: 前缀、统一小写——同论文双 PMID 靠归一后对上。"""
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)\s*", "", (d or "").strip()).lower()

def load_seen_dois(path: Optional[Path] = None) -> Dict[str, Dict[str, str]]:
    """DOI 见过账本：{doi: {pmid, date}}，滚动 365 天（2026-10-26 起与 PMID 账本解耦拉长）。
    二级去重闸：出版方把同一论文双录成两个 PMID（ahead-of-print 与进刊版各自入库，
    PMID 不变但两条记录并存）——实测 7 组/3,985 篇≈0.38%，多发 Lancet/NEJM 等 S/A 档大刊，
    PMID 账本拦不住同 DOI 的另一条记录，DOI 对上即拦（收一弃一）。"""
    path = path or (DATA_DIR / "seen_dois.json")
    cutoff = (bj_today() - timedelta(days=DOI_LEDGER_DAYS)).isoformat()
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 账本损坏从零重建（宁重看，勿漏看）
        state = {}
    if not isinstance(state, dict):
        state = {}
    clean: Dict[str, Dict[str, str]] = {}
    for d, v in state.items():
        if not (isinstance(v, dict) and isinstance(v.get("pmid"), str)
                and isinstance(v.get("date"), str)):
            continue
        try:
            if date.fromisoformat(v["date"]) >= date.fromisoformat(cutoff):
                clean[d] = v
        except ValueError:        # 坏日期串＝剪（与 PMID 账本同方向）
            continue
    return clean

def save_seen_dois(state: Dict[str, Dict[str, str]], path: Optional[Path] = None) -> None:
    path = path or (DATA_DIR / "seen_dois.json")
    atomic_write_text(path, json.dumps(state, ensure_ascii=False))

def log_scope_shadow(day: str, articles: List[Dict[str, Any]], path: Optional[Path] = None) -> None:
    """范围闸影子账：按日存「若拦截会拦哪些」，供两周对账与判官一致性复核。"""
    path = path or (DATA_DIR / "scope_gate_shadow.json")
    try:
        state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except Exception:  # noqa: BLE001 账本损坏从零重建
        state = {}
    state[day] = [{"pmid": a.get("pmid", ""), "title": (a.get("title_en", "") or "")[:100]}
                  for a in articles]
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

def log_prescreen_rejected(day: str, stage_journal: List[Dict[str, Any]],
                           prescreened: List[Dict[str, Any]],
                           dir_path: Optional[Path] = None) -> None:
    """拒件落盘（T-THR-REJLOG 审计基建）：进了预筛（stage_journal）但不在幸存列表者，
    记 {pmid, ta} 轻量日档 data/prescreen_rejected/{day}.json——供未来审计席抽样判卷与
    错杀率监控（10-25 双盲审计被迫整窗重放 40 分钟×两席，此档把审计降级为抽样判卷）。
    纯增量观测：不动预筛判定、不动 funnel 语义；不存标题摘要（控体积）。
    ta＝期刊缩写（iso_abbr 缺则落 journal_title，供分刊/分档统计）。
    同日多跑（daily＋mesh 兜底同天）：按 pmid 并集累积，每批不丢、不重条。
    整段 fail-open：审计日志永远不许打断主管线，异常仅一行警告。"""
    try:
        d = dir_path or (DATA_DIR / "prescreen_rejected")
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"{day}.json"
        entries: Dict[str, str] = {}
        if f.exists():
            try:
                prev = json.loads(f.read_text(encoding="utf-8"))
                for r in prev.get("rejected", []):
                    if isinstance(r, dict) and isinstance(r.get("pmid"), str):
                        entries[r["pmid"]] = str(r.get("ta") or "")
            except Exception:  # noqa: BLE001 当日旧档损坏→从本批重建（宁丢档，勿断管）
                entries = {}
        survivors = {a["pmid"] for a in prescreened}
        for a in stage_journal:
            if a["pmid"] not in survivors:
                entries[a["pmid"]] = (a.get("iso_abbr") or a.get("journal_title") or "").strip()
        payload = {"generated_at": datetime.now(BJ_TZ).isoformat(timespec="seconds"),
                   "rejected": [{"pmid": p, "ta": t} for p, t in entries.items()]}
        f.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                     encoding="utf-8")
        # 滚动窗清档：与 PMID 账本同宽（SEEN_LEDGER_DAYS=90），窗语义同账本（保留 ≥ cutoff）；
        # 只认 {YYYY-MM-DD}.json 名，他名不动
        cutoff = (bj_today() - timedelta(days=SEEN_LEDGER_DAYS)).isoformat()
        for old in d.glob("*.json"):
            name = old.stem
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", name):
                continue
            try:
                if date.fromisoformat(name) < date.fromisoformat(cutoff):
                    old.unlink(missing_ok=True)
            except ValueError:
                continue
        log(f"拒件落盘：{len(entries)} 条 → prescreen_rejected/{f.name}（滚动窗 {SEEN_LEDGER_DAYS} 天）")
    except Exception as e:  # noqa: BLE001 fail-open：审计日志永不打断主管线
        log(f"⚠ 拒件落盘失败（跳过，主管线不受影响）: {e}")

def load_toc_checkpoint(path: Optional[Path] = None) -> Dict[str, str]:
    """目录路检查点：{ta: 上次完整成功扫描日}。窗宽＝距检查点天数＋2 天重叠（回补防漏）；
    检索失败的刊不推进检查点＝下次自动重扫缺口（修「停机超窗宽＝永久漏扫」雷，
    2026-11-01 生命周期外审 codex 抓出；方案 v2 排期①）。"""
    path = path or (DATA_DIR / "toc_checkpoint.json")
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except Exception:  # noqa: BLE001 无档/坏档＝从默认窗起（宁重看勿漏看）
        return {}

def save_toc_checkpoint(state: Dict[str, str], path: Optional[Path] = None) -> None:
    path = path or (DATA_DIR / "toc_checkpoint.json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

def load_suspended(path: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    """降档名册（方案 v2·SUSPENDED 缓冲带）：{ta: {since, reason}}。
    降档刊＝仅周六扫（检查点自动补齐整周窗）＋规则快筛不送全量 LLM＋启发式打分；
    MeSH 月扫独立于名册照常兜底其真货。降档不禁刊——恢复＝删行。"""
    path = path or (DATA_DIR / "journal_suspended.json")
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except Exception:  # noqa: BLE001 无档＝无降档刊
        return {}

def update_journal_health(counts: Dict[str, int], path: Optional[Path] = None) -> Dict[str, Any]:
    """逐刊目录健康台账：命中>0 即刷新最后命中日；45–99 天静默提示、≥100 天报警。
    （覆盖月刊/季刊的正常出刊间隔；≥100 天仍静默＝疑改名/停刊/检索键失效，人工核。）"""
    path = path or (DATA_DIR / "journal_health.json")
    today = bj_today()
    state: Dict[str, str] = {}
    if path.exists():
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 台账损坏从零重建
            state = {}
    for ta in counts:
        state.setdefault(ta, today.isoformat())       # 首见即登记（假设部署时健康）
        if counts[ta] > 0:
            state[ta] = today.isoformat()
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

    def _age(d: str) -> int:
        try:
            return (today - date.fromisoformat(d)).days
        except (ValueError, TypeError):
            return 0
    stale = sorted(ta for ta, d in state.items() if _age(d) >= HEALTH_RED_DAYS)
    quiet = sorted(ta for ta, d in state.items()
                   if HEALTH_YELLOW_DAYS <= _age(d) < HEALTH_RED_DAYS)
    if quiet:
        log(f"目录静默 45–99 天 {len(quiet)} 刊（季刊可能正常）: {', '.join(quiet[:8])}"
            + ("…" if len(quiet) > 8 else ""))
    if stale:
        log(f"⚠ 目录零命中 ≥100 天 {len(stale)} 刊——疑改名/停刊/键失效，人工核: "
            f"{', '.join(stale[:10])}" + ("…" if len(stale) > 10 else ""))
    return {"red": stale, "yellow": quiet, "green": len(state) - len(stale) - len(quiet),
            "total": len(state)}

STATUS_FILE = DATA_DIR / "status.json"

RECHECK_INTERVAL_DAYS = 7      # 每篇已跟踪文献的最小回查间隔

RECHECK_MAX_BATCH = 600        # 默认最多三批 EFetch，0 表示查完全部到期项

def load_status_db(*, strict: bool = False) -> Dict[str, Any]:
    if STATUS_FILE.exists():
        try:
            db = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
            if not isinstance(db, dict) or not isinstance(db.get("papers"), dict):
                raise ValueError("status.json 缺少 papers")
            return db
        except Exception as e:  # noqa: BLE001 损坏即重建，不拖垮主流程
            if strict:
                raise PaperI18nError("status.json 无法读取，无法确认出版状态") from None
            log(f"⚠ status.json 损坏，重建: {e}")
    return {"updated_at": "", "papers": {}}

def save_status_db(db: Dict[str, Any]) -> None:
    db["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    atomic_write_text(STATUS_FILE, json.dumps(db, ensure_ascii=False, indent=1))

def _sync_status_papers(tracked: dict, papers: Sequence[Dict[str, Any]], stamp: str) -> tuple[dict, int, int]:
    """只保留公开 PMID。补登记沿用日档警示，不把登记时间当成核查时间。"""
    active = {str(p["pmid"]).strip(): p for p in papers}
    removed = tracked.keys() - active.keys()
    for pmid in removed:
        del tracked[pmid]
    added = 0
    for pmid, paper in active.items():
        if pmid not in tracked:
            embedded = paper.get("status") or {}
            tracked[pmid] = dict(embedded, kind=embedded.get("kind") or "unknown",
                                 first_seen=stamp, last_checked="")
            added += 1
    return active, len(removed), added


def _status_window(records: dict) -> list:
    window, anchor, _ = radar_window(records, I18N_WINDOW_DAYS)
    if not anchor:
        raise PaperI18nError("无可发布日档，保留原状态库")
    return publication.official_publications(window)


def recheck_stale_statuses(collector: "Collector", db: Dict[str, Any],
                           recheck_days: int = RECHECK_INTERVAL_DAYS,
                           max_batch: int = RECHECK_MAX_BATCH, *,
                           active_papers: Sequence[Dict[str, Any]] | None = None) -> int:
    """每轮只提交一次到期队列，由 Collector 分批。返回成功查到非 ok 状态的篇数。"""
    if max_batch < 0:
        raise ValueError("max_batch 必须非负")
    now = datetime.now()
    stamp = now.strftime("%Y-%m-%d %H:%M")
    tracked = db["papers"]
    active = tracked
    pruned = added = 0
    if active_papers is not None:
        active, pruned, added = _sync_status_papers(tracked, active_papers, stamp)

    due = []
    oldest = 0
    for pmid, rec in tracked.items():
        try:
            checked = datetime.strptime(rec.get("last_checked") or "", "%Y-%m-%d %H:%M")
        except (TypeError, ValueError):
            checked = None
        stale = rec.get("stale") is True
        if checked is not None:
            age = (now - checked).days
            oldest = max(oldest, age)
            if age < recheck_days and not stale:
                continue
        # 未查或上次失败排最前。其余按实际核查时刻排序，避免按整天取整丢失先后。
        priority = datetime.min if checked is None or stale else checked
        paper = active[pmid]
        due.append((priority, paper.get("curated") is not True, -float(paper.get("score_total") or 0), pmid))
    due.sort()
    batch = [key[-1] for key in due[:max_batch or None]]
    articles = []
    if batch:
        try:
            articles = collector.efetch_articles(batch)
        except Exception as exc:  # 接口异常可能带有请求参数，只记录异常类型。
            log(f"⚠ 状态回查接口失败（保留旧状态，标 stale）：{type(exc).__name__}")

    got = {str(a["pmid"]): a.get("status") for a in articles or [] if isinstance(a, dict) and "pmid" in a}
    success = flagged = 0
    for pmid in batch:
        rec, st = tracked[pmid], got.get(pmid)
        if not isinstance(st, dict) or not st.get("kind") or st["kind"] == "unknown":
            rec["stale"] = True
            rec["stale_since"] = rec.get("stale_since") or stamp
            continue
        rec.update(kind=st["kind"], notice_pmid=st.get("notice_pmid", ""),
                   notice_ref=st.get("notice_ref", ""), impact_known=st.get("impact_known"),
                   note=st.get("note", ""), last_checked=stamp, stale=False)
        rec.pop("stale_since", None)
        success += 1
        flagged += st["kind"] != "ok"
    log(f"状态回查：公开={len(tracked)} 清理下架={pruned} 补缺={added} 到期={len(due)} "
        f"本轮复查={len(batch)} 成功={success} 失败={len(batch) - success} "
        f"剩余到期={len(due) - success} 最久未查={oldest}天")
    return flagged

def upsert_today_status(db: Dict[str, Any], papers: List[Dict[str, Any]]) -> None:
    """当日文献首次入库即登记状态（含 ok）。"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    for p in papers:
        st = p["status"]
        db["papers"][p["pmid"]] = {
            "kind": st["kind"], "notice_pmid": st["notice_pmid"],
            "notice_ref": st["notice_ref"], "impact_known": st["impact_known"],
            "note": st["note"], "first_seen": now, "last_checked": now, "stale": False,
        }

def apply_status_overlay(papers: List[Dict[str, Any]],
                         db: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """热出口按最新状态显示，包含同类更正的影响或说明变化。冷档不回改。"""
    if db is None:
        db = load_status_db()
    overlay = db.get("papers") if isinstance(db, dict) else None
    if not isinstance(overlay, dict) or not overlay:
        return list(papers)
    out: List[Dict[str, Any]] = []
    for p in papers:
        pmid = str(p.get("pmid", "")).strip()
        rec = overlay.get(pmid)
        embedded = p.get("status") if isinstance(p.get("status"), dict) else {}
        overlay_kind = rec.get("kind") if isinstance(rec, dict) else None
        if not overlay_kind and isinstance(rec, dict) and rec.get("stale") is True:
            overlay_kind = embedded.get("kind") or "unknown"
        if overlay_kind not in (None, ""):
            old = embedded if overlay_kind == embedded.get("kind") else {}
            p = dict(p)
            p["status"] = {
                "kind": overlay_kind,
                "notice_pmid": rec.get("notice_pmid", old.get("notice_pmid", "")),
                "notice_ref": rec.get("notice_ref", old.get("notice_ref", "")),
                "impact_known": rec.get("impact_known", old.get("impact_known")),
                "note": rec.get("note", old.get("note", "")),
            }
            if rec.get("stale") is True:
                p["status"]["stale"] = True
            # 状态复查把篇打成暂停后，精选标记跟着收（解读暂停不入选）——Astra 2026-12-08 审出：
            # 覆盖只改状态不改精选，撤稿篇会带着 curated=True 上站。冷档不回改，这里只动热出口。
            if status_pauses_interpretation(p["status"]) and p.get("curated"):
                p["curated"] = False
                p["curation_reason"] = ""
                p["curation_clinical_value"] = ""
                p["curation_research_value"] = ""
        out.append(p)
    return out

def missing_historical_translations(papers: List[Dict[str, Any]], store: PaperI18nStore,
                                    db: Dict[str, Any],
                                    blocked: Optional[List[tuple[Dict[str, Any], str]]] = None
                                    ) -> List[tuple[Dict[str, Any], Dict[str, str]]]:
    """Return papers missing a bilingual title, abstract or summary section."""
    pending = []
    for paper in apply_status_overlay(papers, db):
        try:
            _, requests = store.prepare(paper)
        except PaperI18nError as exc:
            if blocked is None:
                raise
            blocked.append((paper, str(exc)))
            continue
        if requests or not source_is_english(paper):
            pending.append((paper, requests))
    pending.sort(key=lambda item: item[0]["briefing_date"], reverse=True)
    return pending

def translate_historical_papers(pending: List[tuple[Dict[str, Any], Dict[str, str]]],
                                store: PaperI18nStore, translator: PaperTranslator,
                                deadline: Optional[float] = None) -> tuple[int, int]:
    completed = failed = 0
    day = bj_today().isoformat()
    queue = iter(pending)
    with ThreadPoolExecutor(max_workers=PAPER_WORKERS) as pool:
        in_flight = {}

        def submit_next() -> None:
            if deadline is not None and time.monotonic() >= deadline:
                return
            item = next(queue, None)
            if item is not None:
                paper, requests = item
                progress: Dict[str, str] = {}
                in_flight[pool.submit(translator.translate, paper, requests, deadline, progress)] = (item, progress)

        for _ in range(PAPER_WORKERS):
            submit_next()
        while in_flight:
            ready, _ = wait(in_flight, return_when=FIRST_COMPLETED)
            for future in ready:
                (paper, requests), progress = in_flight.pop(future)
                try:
                    values, reason, attempts = future.result()
                except TranslationDeadline:
                    if progress:   # 本轮到点：这一篇到点前收下的字段留下，下一轮只补缺的
                        store.record_success(paper, requests, progress, settled=False)
                        store.save()
                    continue
                if values:
                    store.record_success(paper, requests, values, settled=not reason)   # 收到的字段先存下
                if reason:
                    store.record_failure(paper, day, "backfill", attempts, reason)
                    failed += 1
                else:
                    completed += 1
                store.save()
                if deadline is not None and (completed + failed) % 50 == 0:
                    log(f"补历史进度：本轮已补 {completed} 篇、失败 {failed} 篇、"
                        f"剩余 {len(pending) - completed - failed} 篇")
                submit_next()
    return completed, failed

def reuse_bilingual_abstracts(pending, store: PaperI18nStore, deadline: float) -> None:
    from abstract_sections import paired_sections

    for index, (paper, requests) in enumerate(pending):
        if time.monotonic() >= deadline:
            break
        prepared, _ = store.prepare(paper)
        abstract = prepared["zh"].get("abstract")
        if not abstract or not source_is_english(paper):
            continue
        values = paired_sections(paper["abstract_en"], abstract)
        # This shortcut handles historical summaries sourced from both abstracts.
        # A new paper's prepared Chinese section needs a translation of that exact section.
        accepted = {key: val for key, val in values.items()
                    if key in requests and requests[key].startswith('{"title":')
                    and isinstance(val, str) and val.strip()}
        if accepted:
            store.record_success(paper, requests, accepted, settled=accepted.keys() == requests.keys())
        if (index + 1) % 50 == 0:
            store.save()
    store.save()

def backfill_paper_i18n(store: PaperI18nStore, db: Dict[str, Any], max_minutes: float,
                        cached_only: bool = False) -> int:
    deadline = time.monotonic() + max_minutes * 60
    records = read_daily_archives(DATA_DIR / "archive", strict=True)
    window, anchor, _ = radar_window(records, I18N_WINDOW_DAYS)
    window = [p for p in window if is_official_thoracic_oncology(p) and source_is_english(p)]
    store.prune(anchor)
    blocked: List[tuple[Dict[str, Any], str]] = []
    pending = missing_historical_translations(window, store, db, blocked)
    for paper, reason in blocked:
        # 查表缺登记的篇不向模型要，不计轮，也不适用下面的重试上限：窗口里还有这种篇时这一轮收不了口（退出码 3），
        # 等人补上对照表；补上之后它照常排队——从没要过的排在最前面。
        store.record_failure(paper, bj_today().isoformat(), "backfill", 0, reason, counted=False)
    fields_before = sum(len(entry.get("fields", {})) for entry in store.papers.values() if isinstance(entry, dict))

    before = len(pending)
    reuse_bilingual_abstracts(pending, store, deadline)
    pending = missing_historical_translations([p for p, _ in pending], store, {})
    reused = before - len(pending)
    # 不再自动重试的篇这一轮不问模型，也不计入剩余；否则窗口里只要还有翻不过去的篇，补历史就永远收不了口。
    pending, parked = backfill_queue(pending, store)
    completed = failed = 0
    translator = None
    try:
        if pending and not cached_only and time.monotonic() < deadline:
            llm_bf = LLMClient()
            if callable(getattr(llm_bf, "summary", None)):
                log(f"LLM 配置：{llm_bf.summary()}")
            translator = PaperTranslator(llm_bf)
            if not translator.llm.available:
                raise PaperI18nError("补历史需要配置模型客户端")
            completed, failed = translate_historical_papers(pending, store, translator, deadline)
    finally:
        if translator:
            translator.log_stats()
    store.save()
    remaining = len(pending) - completed + len(blocked)
    # 新存译文条数：整篇补齐的文献存下的条数，加上只补了一部分的文献存下的条数——
    # 「补齐 0 篇」不再等于「这一轮什么都没存」，补历史工作流读这两个数来判断还要不要续轮
    stored = sum(len(entry.get("fields", {})) for entry in store.papers.values() if isinstance(entry, dict)) - fields_before
    # 这一行是一整行：补历史工作流从同一行里读「本轮补齐多少篇」与「新存译文多少条」来判断还要不要续轮。
    log(f"补历史：本轮补齐 {completed + reused} 篇，剩余 {remaining} 篇，失败 {failed} 篇"
        + (f"（其中 {len(blocked)} 篇有字段没登记英文说法，补上对照表后才会再翻）" if blocked else "")
        + (f"；另有 {len(parked)} 篇未齐已满 {I18N_BACKFILL_PARK_ROUNDS} 轮，不再自动重试"
           "（失败记录清掉后才会再翻）" if parked else "")
        + f"，新存译文 {stored} 条")
    return 3 if remaining else 0

@contextmanager
def paper_i18n_writer():
    """同一数据目录的命令共享系统文件锁；退出或崩溃时操作系统释放锁。"""
    key = translation_source_hash(os.path.normcase(str(DATA_DIR.resolve())))[:24]
    lock_path = Path(tempfile.gettempdir()) / f"thoradar-i18n-{key}.lock"
    with lock_path.open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise PaperI18nError("同一数据目录已有命令在写入，请待本轮结束") from None
        yield


def collect_articles(collector, cfg, args, day, seen, funnel):
    """Delay checkpoint advancement until all records in that group are accounted for."""
    started = time.monotonic()
    breaker = dualbridge.load_breaker()
    probe_ok = dualbridge.efetch_probe_ok(collector) if breaker is not None else True
    if breaker is not None:
        breaker.record_probe(probe_ok)
    groups, suspended = [], {}
    cfg = dict(cfg, journals=official_journals(cfg))
    days = args.mesh_backstop or args.days_back
    checkpoint = load_toc_checkpoint() if not args.mesh_backstop else {}
    discovery_failed = False
    if args.mesh_backstop:
        limit = journal_query(j["iso_abbr"] for j in cfg["journals"])
        try:
            discovered = list(dict.fromkeys(
                pmid for term in MESH_BACKSTOP_TERMS
                for pmid in collector.esearch_pmids(days, query=f'"{term}"[Mesh] AND {limit}')
            ))
        except (CollectionError, ValueError, KeyError):
            discovered, discovery_failed = [], True
        funnel.update(toc_fetched=0, query_fetched=len(discovered), mesh_mode=True)
    else:
        suspended = load_suspended()
        for window in (days, 7) if days < 7 else (days,):
            days = window
            groups, skipped = collector.fetch_journal_toc(
                cfg["journals"], days, ckpt=checkpoint, today_iso=day, suspended=suspended,
            )
            discovered = list(dict.fromkeys(pmid for group in groups for pmid in group.pmids or ()))
            if sum(pmid not in seen for pmid in discovered) >= args.min_final:
                break
        discovery_failed = any(group.pmids is None for group in groups)
        funnel.update(toc_fetched=len(discovered), query_fetched=0, suspended_skipped=skipped)
    pending = [pmid for pmid in discovered if pmid not in seen]
    funnel["fetched"] = len(pending)
    epmc_only = breaker is not None and breaker.route() == "epmc"
    articles = [] if epmc_only or not discovered else collector.efetch_articles(discovered)
    ids = {article["pmid"] for article in articles}
    missing = [pmid for pmid in pending if pmid not in ids]
    fresh = [article for article in articles if article["pmid"] not in seen]
    stripped = bool(fresh) and not any(paper_text(article.get("abstract_en")) for article in fresh)

    def recover(pmids, existing, reason):
        if breaker is None:
            return None
        funnel["epmc_fallback_calls"] = funnel.get("epmc_fallback_calls", 0) + 1
        return dualbridge.run_dualsource_fallback(
            collector, pmids, existing, cfg, funnel, days, seen, breaker, reason=reason,
        )

    if missing or stripped:
        recovered = recover(pending if stripped or not fresh else missing, fresh, "stripped" if stripped else "empty")
        if recovered:
            fresh = recovered
        elif not fresh:
            stage("采集", started, collector.requests, collector.cache_hits)
            raise CollectionError("有待取 PMID，但 PubMed 与 EPMC 零解析")
    if discovery_failed:
        recovered = recover([], [], "empty_discovery")
        if recovered:
            merged = {article["pmid"]: article for article in recovered}
            merged.update({article["pmid"]: article for article in fresh})
            fresh = list(merged.values())
        elif not groups or all(group.pmids is None for group in groups):
            stage("采集", started, collector.requests, collector.cache_hits)
            raise CollectionError("PubMed 检索分组全败，EPMC 回退也无结果")

    # Whole EFetch results give per-journal health counts without per-journal ESearch.
    observed = {article["pmid"]: article for article in articles + fresh}
    counts = Counter(str(article.get("iso_abbr", "")).upper() for article in observed.values())
    health = {}
    for group in groups:
        complete = group.pmids is not None and all(pmid in observed for pmid in group.pmids)
        for journal in group.journals:
            health[journal] = counts[journal.upper()] if complete else -1
            if complete and not stripped:
                checkpoint[journal] = day
    if groups:
        update_journal_health(health)
    return fresh, suspended, checkpoint, bool(groups), days, started


def select_candidates(articles, matcher, suspended, seen_dois, records, day, days, funnel):
    cutoff = (date.fromisoformat(day) - timedelta(days=max(0, days - 1))).isoformat()
    recent = {str(paper["pmid"]) for record in records.values() for paper in record["papers"]
              if cutoff <= paper["briefing_date"] < day}
    unique, dois, result = set(), set(), []
    for article in articles:
        pmid, doi = article["pmid"], norm_doi(article.get("doi", ""))
        if pmid in unique or pmid in recent or article["status"]["kind"] == "notice":
            continue
        if doi and (doi in dois or (doi in seen_dois and seen_dois[doi]["pmid"] != pmid)):
            continue
        journal = matcher.match(*(article.get(key, "") for key in
                                  ("p_issn", "e_issn", "issn_linking", "nlm_id", "iso_abbr", "journal_title")))
        if journal.get("pool") != "official":
            continue
        # 没有可译的英文题摘（来信、评论、社论）不进库：精评环节本来就拒译这类来源，进了库也只会以空译文上首页
        # （2026-12-13 两篇无摘要件实证）。刊级豁免不再放行无摘要件。
        if not source_is_english(article):
            continue
        unique.add(pmid)
        if doi:
            dois.add(doi)
        result.append(dict(article, _match=journal, _suspended=article["iso_abbr"] in suspended))
    funnel["journal_matched"] = len(result)
    out_of_scope = [paper for paper in result if not thoracic_scope_gate(paper)]
    if SCOPE_GATE_MODE == "block":
        funnel["scope_rejected"] = len(out_of_scope)
        return [paper for paper in result if thoracic_scope_gate(paper)]
    funnel["scope_shadow"] = len(out_of_scope)
    if out_of_scope:
        try:
            log_scope_shadow(day, out_of_scope)
        except OSError:
            log("范围影子账写入失败")
    return result


def publish(records, store, db, cfg, expected_day=None, empty_day=None, *, data_only=False):
    started = time.monotonic()
    window, anchor, _ = radar_window(records, I18N_WINDOW_DAYS)
    anchor = anchor or max((record.get("briefing_date", "") for record in records.values()), default="")
    if expected_day and expected_day != anchor:
        raise PaperI18nError(f"指定发布日 {expected_day} 与最新非空归档日 {anchor or '无'} 不一致")
    anchor = anchor or empty_day
    if not anchor:
        raise PaperI18nError("无可发布日档")
    window = apply_status_overlay(window, db)
    today = [paper for paper in window if paper["briefing_date"] == anchor]
    if set(_publication_index(records, anchor)) != {str(int(paper["pmid"])) for paper in today}:
        raise PaperI18nError(f"日档与首页的当日范围不一致 ({anchor})")
    funnel = _publication_funnel(records, anchor, today)
    manifest, hits = publication.build(
        DATA_DIR, None if data_only else INDEX_HTML, window, anchor, publication.timestamp(db.get("updated_at"), anchor),
        funnel, journal_category_index(cfg), journal_id_index(cfg), store.prepare,
        status_pauses_interpretation, atomic_write_text, journal_catalog=journal_catalog_entries(cfg),
    )
    stage("产出", started, cache_hits=hits)
    log(f"v2 {manifest['release_id']} total_papers={manifest['total_papers']} "
        f"index_counts={','.join(str(shard['count']) for shard in manifest['index_shards'].values())} "
        f"day_shards={len(manifest['days'])}")
    return manifest


def write_briefing(papers, store, day):
    lines = [f"# 胸科雷达 · 每日文献（{day}）", ""]
    if not papers:
        lines.append("今日无新增文献。")
    for index, paper in enumerate(papers, 1):
        fields, _ = store.prepare(paper)
        zh = fields["zh"]
        title = (zh.get("title") or paper["title_en"]).replace("\r", " ").replace("\n", " ")
        lines.append(f"## {index}. [{title}]({paper['url']})")
        journal = paper["journal_full"] if paper.get("guideline_sources") else paper["journal_abbr"]
        lines.append(f"{journal} · {paper['score_total']} 分")
        lines.extend(filter(None, ((paper.get("status") or {}).get("note"), zh.get("abstract"))))
        if not status_pauses_interpretation(paper.get("status") or {}):
            for field, label in zip(SUMMARY_FIELDS, ("研究问题", "设计", "主要发现", "结论")):
                if zh.get(field):
                    lines.append(f"- **{label}**　{zh[field]}")
        lines.append("")
    atomic_write_text(DATA_DIR / f"daily_briefing_{day}.md", "\n".join(lines))


def run_daily_pipeline(args, store, db):
    day = bj_today().isoformat()
    arch_name = f"{day}-mesh.json" if args.mesh_backstop else f"{day}.json"
    archive_dir = DATA_DIR / "archive"
    previous = read_daily_archives(archive_dir, strict=True)
    old = _target_archive_index(previous[arch_name], arch_name, day) if arch_name in previous else {}
    cfg = json.loads(JOURNALS_FILE.read_text(encoding="utf-8"))
    matcher = JournalMatcher(cfg)
    collector = Collector()
    seen, seen_dois, funnel = load_seen(), load_seen_dois(), {}
    articles, suspended, checkpoint, has_toc, days, started = collect_articles(
        collector, cfg, args, day, seen, funnel,
    )
    recheck_stale_statuses(collector, db, active_papers=_status_window(previous) if previous else [])
    for article in articles:
        pid = article["pmid"]
        # A new explicit pause overrides an older healthy status before any model dispatch.
        if pid in db["papers"] and status_pauses_interpretation(article["status"]):
            db["papers"][pid].update(article["status"])
    stage("采集", started, collector.requests, collector.cache_hits)
    if funnel.get("epmc_fallback_calls"):
        log(f"EPMC 回退调用数={funnel['epmc_fallback_calls']}（采集阶段请求数统计直接发出的 NCBI 请求）")

    started = time.monotonic()
    candidates = select_candidates(articles, matcher, suspended, seen_dois, previous, day, days, funnel)
    llm = LLMClient()
    if callable(getattr(llm, "summary", None)):
        log(f"LLM 配置：{llm.summary()}")
    known = _publication_index(previous, day)
    # A completed review always survives a rerun of the same briefing day.
    resumed, unreviewed = [], []
    for article in candidates:
        cached = store.papers.get(article["pmid"], {}).get("draft") or known.get(article["pmid"])
        if (cached and cached["briefing_date"] == day
                and all(cached.get(key) == article.get(key) for key in I18N_ENGLISH_FIELDS)):
            resumed.append(dict(cached, status=article["status"]))
        else:
            unreviewed.append(article)
    use_llm, use_rules = [], []
    for article in unreviewed:
        target = use_llm if llm.available and not article["_suspended"] and source_is_english(article) else use_rules
        target.append(article)
    passed = llm_prescreen(llm, use_llm, workers=PAPER_WORKERS) + heuristic_prescreen(use_rules)
    log_prescreen_rejected(day, unreviewed, passed)
    funnel["prescreened"] = len(passed) + len(resumed)
    stage("预筛", started, llm.http_requests, len(resumed))

    started = time.monotonic()
    llm_before = llm.http_requests
    ranked = sorted(passed, key=lambda article: "SABCD".find(article["_match"]["tier"]))
    candidates = apply_status_overlay(ranked[:REVIEW_HARD_CAP], db)
    papers = list(resumed)
    with ThreadPoolExecutor(max_workers=PAPER_WORKERS) as pool:
        futures = [pool.submit(review_one, llm, article, matcher, store, day) for article in candidates]
        for future in as_completed(futures):
            paper, wanted, values, reason, attempts = future.result()
            papers.append(paper)
            store.record_success(paper, wanted, values, settled=not reason)
            if reason:
                store.record_failure(paper, day, "daily", attempts, reason, counted=False)
            entry = store.papers[paper["pmid"]]
            entry["draft"] = paper
            store.dirty = True
            store.save()
    stage("精评双语", started, llm.http_requests - llm_before, len(resumed))

    incoming = strict_pmid_index(papers, day)
    records = dict(previous)
    if incoming or arch_name not in records:
        records[arch_name] = {"briefing_date": day, "funnel": funnel,
                              "papers": _merge_daily_papers(old, incoming)}
    writes = {name for name in (arch_name,) if records[name] != previous.get(name)}
    if incoming:
        writes.update(_curate_publication_day(records, day, db, apply_status_overlay))
    _check_same_day_candidate(previous, records, arch_name, day, old, incoming)
    for name in sorted(writes):
        if name != arch_name and _target_archive_index(previous[name], name, day).keys() != (
            _target_archive_index(records[name], name, day).keys()
        ):
            raise PaperI18nError(f"精选同步改变了 {name} 的 PMID 集合")
        atomic_write_text(archive_dir / name, publication.json_text(records[name]))
    for paper in papers:
        if store.papers.get(paper["pmid"], {}).pop("draft", None):
            store.dirty = True
    window, anchor, _ = radar_window(records, I18N_WINDOW_DAYS)
    store.prune(anchor)
    store.save()
    new_status = [paper for paper in papers if paper["pmid"] not in db["papers"]]
    upsert_today_status(db, new_status)
    public = publication.official_publications(apply_status_overlay(window, db))
    # 当日新档可能移动窗口或改变合刊代表。落盘前对齐最终集合，不重复请求。
    _sync_status_papers(db["papers"], public, datetime.now().strftime("%Y-%m-%d %H:%M"))
    save_status_db(db)
    briefing = [p for p in public if p["briefing_date"] == day]
    write_briefing(briefing, store, day)
    if args.mesh_backstop:
        atomic_write_text(DATA_DIR / "mesh_backstop_report.json", publication.json_text({
            "briefing_date": day, "window_days": days, **funnel,
            "final": len(briefing), "curated": sum(bool(paper.get("curated")) for paper in briefing),
            "llm_cost_usd": round(llm.cost_usd, 4),
        }))
    publish(records, store, db, cfg, empty_day=day)

    for article in articles:
        if not article["abstract_en"] and article["pmid"] not in incoming:
            continue
        pid = article["pmid"]
        seen[pid] = day
        doi = norm_doi(article.get("doi", ""))
        if doi and (doi not in seen_dois or pid in incoming):
            seen_dois[doi] = {"pmid": pid, "date": day}
    save_seen(seen)
    save_seen_dois(seen_dois)
    if has_toc:
        save_toc_checkpoint(checkpoint)
    return 0


def run_self_test():
    assert publication.range_key(0) == "1d"
    assert publication.range_key(89) == "90d"
    assert status_pauses_interpretation({"kind": "corrected", "impact_known": False})
    assert source_is_english({"title_en": "Thoracic surgery", "abstract_en": "A clinical trial."})
    llm_smoke = LLMClient()
    if callable(getattr(llm_smoke, "summary", None)):
        log(f"LLM 配置：{llm_smoke.summary()}")
    log("ThorRadar v2 smoke test passed")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="ThorRadar daily pipeline")
    parser.add_argument("--days-back", type=int, default=3)
    parser.add_argument("--min-final", type=int, default=3)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--self-test", action="store_true")
    mode.add_argument("--backfill-i18n", action="store_true")
    mode.add_argument("--regenerate-i18n", "--build-archive", action="store_true")
    mode.add_argument("--recheck-status-only", action="store_true",
                      help="只向 PubMed 回查公开文献状态并重建 v2，不改日档、不调模型")
    mode.add_argument("--mesh-backstop", type=int, metavar="DAYS", default=0)
    parser.add_argument("--status-max-batch", type=int, metavar="N",
                        help=f"独立状态回查上限（默认 {RECHECK_MAX_BATCH}，0 查完全部到期项）")
    parser.add_argument("--briefing-date")
    parser.add_argument("--cached-abstracts-only", action="store_true")
    parser.add_argument("--i18n-max-minutes", type=float, default=100)
    args = parser.parse_args(argv)
    if args.status_max_batch is not None and (args.status_max_batch < 0 or not args.recheck_status_only):
        parser.error("--status-max-batch requires --recheck-status-only and a nonnegative limit")
    if args.briefing_date is not None:
        if not args.regenerate_i18n:
            parser.error("--briefing-date requires --regenerate-i18n")
        try:
            _briefing_day(args.briefing_date)
        except ValueError:
            parser.error("--briefing-date must be YYYY-MM-DD")
    if args.cached_abstracts_only and not args.backfill_i18n:
        parser.error("--cached-abstracts-only requires --backfill-i18n")
    if not math.isfinite(args.i18n_max_minutes) or args.i18n_max_minutes < 0:
        parser.error("--i18n-max-minutes must be finite and nonnegative")
    if PAPER_WORKERS < 1 or args.days_back < 1 or args.mesh_backstop < 0 or args.min_final < 0:
        parser.error("invalid worker count or discovery window")
    if args.self_test:
        return run_self_test()
    try:
        with paper_i18n_writer():
            store = PaperI18nStore(DATA_DIR / "paper_i18n.json")
            db = load_status_db(strict=True)
            if args.backfill_i18n:
                return backfill_paper_i18n(store, db, args.i18n_max_minutes, args.cached_abstracts_only)
            if args.regenerate_i18n or args.recheck_status_only:
                cfg = json.loads(JOURNALS_FILE.read_text(encoding="utf-8"))
                records = read_daily_archives(DATA_DIR / "archive", strict=True)
                if args.recheck_status_only:
                    active = _status_window(records)
                    limit = RECHECK_MAX_BATCH if args.status_max_batch is None else args.status_max_batch
                    recheck_stale_statuses(Collector(), db, max_batch=limit, active_papers=active)
                    save_status_db(db)
                publish(records, store, db, cfg, args.briefing_date,
                        data_only=os.environ.get("THORADAR_DATA_ONLY") == "1")
                return 0
            return run_daily_pipeline(args, store, db)
    except CollectionError as exc:
        log(str(exc))
        return 2
    except (PaperI18nError, OSError, ValueError) as exc:
        log(str(exc) if isinstance(exc, PaperI18nError) else f"流水线失败（{type(exc).__name__}）")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
