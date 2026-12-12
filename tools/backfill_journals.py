#!/usr/bin/env python3
"""Backfill missing 90-day PubMed papers for targeted official thoracic oncology journals.

Writes ONLY new `data/archive/<YYYY-MM-DD>-backfill.json` shards (never modifying existing
daily archive files), dedupes strictly against currently archived PMIDs/DOIs so papers lost
in historic same-day overwrites (e.g. JTO) are recovered cleanly, and preserves true PubMed
entry dates (`entrez_date`) so the 1d/7d/30d/90d timeline and trend radar stay accurate.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine import publication
from engine.archive import (
    _merge_daily_papers,
    _target_archive_index,
    radar_window,
    read_daily_archives,
    strict_pmid_index,
)
from engine.collection import Collector
from engine.common import atomic_write_text, log
from engine.i18n import I18N_WINDOW_DAYS, PaperI18nStore, source_is_english
from engine.model import LLMClient
from engine.oncology import is_official_thoracic_oncology
from engine.review import heuristic_prescreen, llm_prescreen, review_one
from thoradar_engine import (
    DATA_DIR,
    JOURNALS_FILE,
    PAPER_WORKERS,
    JournalMatcher,
    apply_status_overlay,
    load_seen,
    load_seen_dois,
    load_status_db,
    norm_doi,
    paper_i18n_writer,
    publish,
    save_seen,
    save_seen_dois,
    save_status_db,
    upsert_today_status,
)

# 11 new/fixed-name official journals + 12 core thoracic specialty journals
NEW_OR_FIXED_11 = [
    "Esophagus",
    "Thorax",
    "BMJ",
    "Interdiscip Cardiovasc Thorac Surg",
    "JTCVS Tech",
    "Thorac Cancer",
    "Radiother Oncol",
    "Eur J Surg Oncol",
    "Endoscopy",
    "Eur J Nucl Med Mol Imaging",
    "Lancet Public Health",
]
CORE_THORACIC_12 = [
    "J Thorac Oncol",
    "JTO Clin Res Rep",
    "Lung Cancer",
    "Clin Lung Cancer",
    "Transl Lung Cancer Res",
    "J Thorac Dis",
    "Ann Thorac Surg",
    "J Thorac Cardiovasc Surg",
    "Eur J Cardiothorac Surg",
    "Dis Esophagus",
    "Mediastinum",
    "JTCVS Open",
]
PURE_THORACIC_JOURNALS = {
    "Esophagus",
    "Interdiscip Cardiovasc Thorac Surg",
    "JTCVS Tech",
    "Thorac Cancer",
    "J Thorac Oncol",
    "JTO Clin Res Rep",
    "Lung Cancer",
    "Clin Lung Cancer",
    "Transl Lung Cancer Res",
    "Dis Esophagus",
    "Mediastinum",
}
THORACIC_QUERY_FILTER = (
    '(lung OR pulmonary OR thoracic OR esophag* OR oesophag* OR mediastin* '
    'OR thymom* OR thymic OR mesotheliom* OR pleural OR bronchial OR tracheal '
    'OR nsclc OR sclc OR "small cell" OR pneumonectom* OR lobectom* OR segmentectom*)'
)


def resolve_paper_day(article: dict, start_day: date, anchor_day: date) -> str:
    raw = (article.get("entrez_date") or "").strip()
    if raw:
        try:
            d = date.fromisoformat(raw)
            if d < start_day:
                return start_day.isoformat()
            if d > anchor_day:
                return anchor_day.isoformat()
            return d.isoformat()
        except ValueError:
            pass
    fallback = max(start_day, anchor_day - timedelta(days=1))
    return fallback.isoformat()


def discover_missing_pmids(
    collector: Collector,
    journals: list[str],
    start_day: date,
    anchor_day: date,
    archived_pmids: set[str],
) -> tuple[list[str], dict[str, int]]:
    date_clause = f'("{start_day.strftime("%Y/%m/%d")}"[EDAT] : "{anchor_day.strftime("%Y/%m/%d")}"[EDAT])'
    discovered: list[str] = []
    seen_local: set[str] = set()
    per_journal: dict[str, int] = {}
    pure_list = [j for j in journals if j in PURE_THORACIC_JOURNALS]
    broad_list = [j for j in journals if j not in PURE_THORACIC_JOURNALS]

    def run_batch(batch: list[str], apply_filter: bool) -> None:
        j_clause = "(" + " OR ".join(f'"{abbr}"[Journal]' for abbr in batch) + ")"
        term = f"{j_clause} AND hasabstract AND {date_clause}"
        if apply_filter:
            term = f"{term} AND {THORACIC_QUERY_FILTER}"
        pmids = collector.esearch_pmids(90, query=term)
        missing = [p for p in pmids if p not in archived_pmids and p not in seen_local]
        for p in missing:
            seen_local.add(p)
            discovered.append(p)
        key = batch[0] if len(batch) == 1 else f"batch({len(batch)})"
        per_journal[key] = len(missing)

    for abbr in pure_list:
        run_batch([abbr], apply_filter=False)
    for i in range(0, len(broad_list), 8):
        run_batch(broad_list[i : i + 8], apply_filter=True)
    return discovered, per_journal


def prune_unreferenced_day_shards() -> int:
    manifest_path = DATA_DIR / "v2" / "manifest.json"
    if not manifest_path.is_file():
        return 0
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    referenced = {Path(v["path"]).name for v in manifest.get("days", {}).values()}
    removed = 0
    days_dir = DATA_DIR / "v2" / "days"
    if days_dir.is_dir():
        for shard in sorted(days_dir.glob("*.json")):
            if shard.name not in referenced:
                shard.unlink()
                removed += 1
    return removed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Backfill missing 90-day official thoracic oncology papers")
    parser.add_argument("--window-days", type=int, default=I18N_WINDOW_DAYS)
    parser.add_argument("--dry-run", action="store_true", help="Discover & deterministically filter only (no LLM / no writes)")
    parser.add_argument("--max-papers", type=int, default=0, help="Optional cap on reviewed papers (0 = unlimited)")
    parser.add_argument("--all-official", action="store_true", help="Scan ALL 103 official core journals from taxonomy")
    parser.add_argument("--journals", nargs="*", default=None, help="Override target ISO abbreviations")
    args = parser.parse_args(argv)

    cfg = json.loads(JOURNALS_FILE.read_text(encoding="utf-8"))
    if args.journals:
        target_journals = list(dict.fromkeys(args.journals))
    elif args.all_official:
        target_journals = list(dict.fromkeys(
            (j.get("iso_abbr") or "").strip()
            for j in cfg.get("journals", [])
            if j.get("pool") == "official" and (j.get("iso_abbr") or "").strip()
        ))
    else:
        target_journals = list(dict.fromkeys(NEW_OR_FIXED_11 + CORE_THORACIC_12))
    matcher = JournalMatcher(cfg)
    collector = Collector()

    archive_dir = DATA_DIR / "archive"
    previous = read_daily_archives(archive_dir, strict=True)
    window, anchor_str, _ = radar_window(previous, args.window_days)
    if not anchor_str:
        raise RuntimeError("归档目录为空，无法确定锚点日期")
    anchor_day = date.fromisoformat(anchor_str)
    start_day = anchor_day - timedelta(days=args.window_days - 1)

    archived_pmids = {str(p["pmid"]) for p in window}
    archived_dois = {norm_doi(p.get("doi", "")) for p in window if norm_doi(p.get("doi", ""))}
    log(f"历史补抓窗口：{start_day.isoformat()} .. {anchor_day.isoformat()}（目标期刊 {len(target_journals)} 本，既有归档 {len(archived_pmids)} 篇）")

    missing_pmids, per_j_raw = discover_missing_pmids(collector, target_journals, start_day, anchor_day, archived_pmids)
    log(f"PubMed 发现缺口 PMID：{len(missing_pmids)} 篇（待 EFetch 解析）")
    if not missing_pmids:
        log("无缺口 PMID，退出")
        return 0

    articles = collector.efetch_articles(missing_pmids)
    log(f"EFetch 解析成功：{len(articles)} / {len(missing_pmids)} 篇")

    candidates = []
    seen_dois_batch = set(archived_dois)
    skip_reasons = Counter()
    by_j_cand = Counter()
    for art in articles:
        pmid = str(art["pmid"])
        if pmid in archived_pmids:
            skip_reasons["already_archived"] += 1
            continue
        if art["status"]["kind"] == "notice":
            skip_reasons["notice"] += 1
            continue
        doi = norm_doi(art.get("doi", ""))
        if doi and doi in seen_dois_batch:
            skip_reasons["dup_doi"] += 1
            continue
        jmatch = matcher.match(*(art.get(k, "") for k in ("p_issn", "e_issn", "issn_linking", "nlm_id", "iso_abbr", "journal_title")))
        if jmatch.get("pool") != "official":
            skip_reasons["non_official_pool"] += 1
            continue
        if not source_is_english(art):
            skip_reasons["non_english_or_no_abstract"] += 1
            continue
        if not is_official_thoracic_oncology(art):
            skip_reasons["non_thoracic_oncology"] += 1
            continue
        if doi:
            seen_dois_batch.add(doi)
        paper_day = resolve_paper_day(art, start_day, anchor_day)
        candidates.append(dict(art, _match=jmatch, _suspended=False, _paper_day=paper_day))
        by_j_cand[jmatch.get("abbr") or art.get("iso_abbr") or "unknown"] += 1

    log(f"确定性胸瘤口径筛后候选：{len(candidates)} 篇｜筛除分布：{dict(skip_reasons)}")
    for jname, cnt in sorted(by_j_cand.items(), key=lambda kv: (-kv[1], kv[0])):
        log(f"  候选 {cnt:3d} 篇 | {jname}")

    if args.dry_run:
        return 0
    if not candidates:
        log("无符合官方胸瘤口径的缺口文献，退出")
        return 0

    with paper_i18n_writer():
        store = PaperI18nStore(DATA_DIR / "paper_i18n.json")
        db = load_status_db(strict=True)
        llm = LLMClient()
        if callable(getattr(llm, "summary", None)):
            log(f"LLM 配置：{llm.summary()}")
        if not llm.available:
            raise RuntimeError("历史补抓需要配置 LLM_API_KEY")

        started = time.monotonic()
        passed = llm_prescreen(llm, candidates, workers=PAPER_WORKERS)
        log(f"DeepSeek Flash 临床预筛通过：{len(passed)} / {len(candidates)} 篇（耗时 {time.monotonic() - started:.1f}s）")
        if not passed:
            log("预筛通过 0 篇，退出")
            return 0

        ranked = sorted(passed, key=lambda a: ("SABCD".find(a["_match"]["tier"]), a["_paper_day"], a["pmid"]))
        if args.max_papers > 0:
            ranked = ranked[: args.max_papers]
        to_review = apply_status_overlay(ranked, db)

        started = time.monotonic()
        reviewed_by_day: dict[str, list[dict]] = defaultdict(list)
        all_reviewed: list[dict] = []
        partial_count = 0
        with ThreadPoolExecutor(max_workers=PAPER_WORKERS) as pool:
            futures = {
                pool.submit(review_one, llm, art, matcher, store, art["_paper_day"]): art
                for art in to_review
            }
            for fut in as_completed(futures):
                art = futures[fut]
                paper, wanted, values, reason, attempts = fut.result()
                all_reviewed.append(paper)
                reviewed_by_day[paper["briefing_date"]].append(paper)
                store.record_success(paper, wanted, values, settled=not reason)
                if reason:
                    partial_count += 1
                    store.record_failure(paper, anchor_str, "backfill", attempts, reason, counted=False)
                store.save()
        log(
            f"精评与双语翻译完成：{len(all_reviewed)} 篇（部分字段待自动补翻 {partial_count} 篇，"
            f"耗时 {time.monotonic() - started:.1f}s，估算成本 ${llm.cost_usd:.4f}）"
        )

        # Write independent per-day `<YYYY-MM-DD>-backfill.json` shards (never touch existing daily archives)
        records = dict(previous)
        written_days = 0
        for pday, day_papers in sorted(reviewed_by_day.items()):
            arch_name = f"{pday}-backfill.json"
            old = _target_archive_index(records[arch_name], arch_name, pday) if arch_name in records else {}
            incoming = strict_pmid_index(day_papers, pday)
            merged = _merge_daily_papers(old, incoming)
            records[arch_name] = {
                "briefing_date": pday,
                "funnel": {"backfill_mode": True, "added": len(incoming), "total_in_shard": len(merged)},
                "papers": merged,
            }
            atomic_write_text(archive_dir / arch_name, publication.json_text(records[arch_name]))
            written_days += 1

        store.prune(anchor_str)
        store.save()
        new_status = [p for p in all_reviewed if p["pmid"] not in db["papers"]]
        upsert_today_status(db, new_status)
        save_status_db(db)

        seen, seen_dois = load_seen(), load_seen_dois()
        for p in all_reviewed:
            pid = str(p["pmid"])
            seen[pid] = p["briefing_date"]
            doi = norm_doi(p.get("doi", ""))
            if doi:
                seen_dois[doi] = {"pmid": pid, "date": p["briefing_date"]}
        save_seen(seen)
        save_seen_dois(seen_dois)

        publish(records, store, db, cfg, expected_day=anchor_str)
        pruned = prune_unreferenced_day_shards()
        by_j_done = Counter(p.get("journal_abbr") or p.get("journal_full") or "unknown" for p in all_reviewed)
        log(f"补抓写盘完成：涉及 {written_days} 个历史日档，新增 {len(all_reviewed)} 篇，清理孤儿日分片 {pruned} 个")
        for jname, cnt in sorted(by_j_done.items(), key=lambda kv: (-kv[1], kv[0])):
            log(f"  入库 {cnt:3d} 篇 | {jname}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
