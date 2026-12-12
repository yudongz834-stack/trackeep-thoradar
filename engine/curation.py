"""Rule-based selection and cold-archive curation metadata."""

import os
import re
from typing import Any, Dict, List

from engine.oncology import is_official_thoracic_oncology, map_to_six_directions
from engine.i18n import status_pauses_interpretation
from engine.archive import _pmid_key, _same_day_sources, _score_sorted_papers


CURATION_PROBLEM_BY_CATEGORY: Dict[str, str] = {
    "nodule_early": "肺结节评估、筛查与早癌局部治疗",
    "lung_surg_periop": "肺癌手术方式与围术期管理",
    "lung_advanced_sclc": "晚期肺癌与各期小细胞肺癌治疗选择",
    "esophageal": "食管肿瘤诊疗决策",
    "mediastinal_pleural": "原发纵隔与胸膜肿瘤及恶性胸水管理",
    "basic_translational": "胸部肿瘤机制与转化研究的验证",
}

NEGATIVE_RESULT_PHRASES = (
    "no significant difference", "did not significantly", "not significantly different",
    "failed to meet", "no statistically significant", "did not improve",
    "no improvement in", "did not reach", "no significant reduction",
    "no significant increase", "did not translate",
)

def detect_curation_signals(title_en: str, abstract_en: str) -> Dict[str, Any]:
    """从标题+摘要抽四个文本信号：研究设计 / 主要终点陈述 / 严谨阴性 / III 期标记。"""
    blob = (title_en + " " + abstract_en).lower()
    if "case report" in blob:
        design = "case_report"
    elif "randomized" in blob or "randomised" in blob or re.search(r"phase\s*(?:3|iii)\b", blob):
        design = "rct"                      # RCT 与 III 期同档（III 期未写 randomized 的少见，保守同判）
    elif (("prospective" in blob or "registry" in blob)
          and ("propensity" in blob or "match" in blob)):
        design = "prospective_matched"
    elif "prospective" in blob:
        design = "prospective"
    elif "retrospective" in blob:
        design = "retrospective"
    else:
        design = "unknown"
    return {
        "design": design,
        "phase3": bool(re.search(r"phase\s*(?:3|iii)\b", blob)),
        "primary_endpoint": ("primary endpoint" in blob or "primary outcome" in blob
                             or "primary end point" in blob),
        "negative_rigorous": bool(design in ("rct", "prospective_matched")
                                  and any(p in blob for p in NEGATIVE_RESULT_PHRASES)),
    }

def apply_curation(papers: List[Dict[str, Any]]) -> int:
    """
    规则式精选（阅读优先级），两模式同规则：
      【规则部分】四信号（design/primary_endpoint/tier/negative_rigorous，均出自文本与期刊字典）决定
        curated 布尔与理由骨架——三条入选线（全部要求 S/A 级期刊、排除个案、解读暂停不入选、预警刊不入选；
        这里的解读暂停＝出版状态暂停（撤稿／关注声明／影响未明的更正），不是 publish_state 的降级标记）：
          A. RCT/III 期于 S/A 级期刊；
          B. 前瞻匹配队列于 S/A 级期刊且明确陈述主要终点；
          C. 严谨阴性/证伪结果于 S/A 级期刊（保护阴性研究）。
      【模型部分·仅 LLM 模式】不改入选布尔（模型不能把稿抬进精选、也不能挤掉）——只在理由尾部追加
        模型 reason（标注「模型补充」）；排序仍按 score_total（LLM 模式下即模型分数）。
    精选不删稿：非精选照常发布；精选可为空（不凑数），也可全选（不设上限、不硬删）。
    返回：curated 计数（写进 funnel）。
    """
    n = 0
    for p in papers:
        sig = detect_curation_signals(p.get("title_en", ""), p.get("abstract_en", ""))
        tier = p.get("tier", "D")  # 兜底档随换册 v4＝D（新 S/A 仍是顶刊集，门槛语义不动）
        tier_ok = tier in ("S", "A")
        gate_open = (is_official_thoracic_oncology(p)
                     and not status_pauses_interpretation(p.get("status") or {})
                     and sig["design"] != "case_report" and not p.get("warned", False))
        path_trial = sig["design"] == "rct" and tier_ok
        path_cohort = sig["design"] == "prospective_matched" and tier_ok and sig["primary_endpoint"]
        path_negative = sig["negative_rigorous"] and tier_ok
        curated = bool(gate_open and (path_trial or path_cohort or path_negative))

        problem = CURATION_PROBLEM_BY_CATEGORY[map_to_six_directions(p)]
        design_desc = {"rct": "RCT/III 期", "prospective_matched": "前瞻匹配队列"}.get(sig["design"], "")
        if curated:
            detail = f"{design_desc}证据发表于 {tier} 级期刊"
            if sig["primary_endpoint"]:
                detail += "且明确陈述主要终点"
            if sig["negative_rigorous"]:
                detail = f"严谨阴性/证伪结果（{detail}）"
            reason = f"{detail}，直接影响{problem}"
            clinical = f"阅读后可直接核对{problem}的现有依据是否需要更新"
            research = ("阴性结果可限定现有证据边界，其设计与分析可借鉴" if sig["negative_rigorous"]
                        else f"{design_desc}设计可作为同类研究的对照与方法学参照")
            if p.get("score_source") == "llm" and p.get("reason"):
                reason += f"（模型补充：{str(p['reason'])[:80]}）"
        else:
            reason = clinical = research = ""
        p["curation_signals"] = {**sig, "tier": tier}
        p["curated"] = curated
        p["curation_reason"] = reason
        p["curation_clinical_value"] = clinical
        p["curation_research_value"] = research
        n += int(curated)
    # 同刊每日限量（挪威式稀释）：量大刊不降档，但同刊一天最多 N 篇进精选，其余让位（全量库照常可查）
    cap = int(os.environ.get("CURATED_PER_JOURNAL_CAP", "2"))
    if cap > 0:
        counts: Dict[str, int] = {}
        for p in sorted((x for x in papers if x.get("curated")),
                        key=lambda x: -int(x.get("score_total", 0) or 0)):
            j = str(p.get("journal_abbr", "")) or "?"
            counts[j] = counts.get(j, 0) + 1
            if counts[j] > cap:
                p["curated"] = False
                p["curation_reason"] = (p.get("curation_reason") or "入选") + f"；同刊每日限量 {cap} 篇，本轮让位"
        n = sum(1 for x in papers if x.get("curated"))
    return n

def _curate_publication_day(records: dict, day: str, db: dict, overlay) -> set[str]:
    sources = _same_day_sources(records, day)
    ranked = _score_sorted_papers({pmid: dict(paper) for pmid, (_, paper) in sources.items()})
    ranked = overlay(ranked, db)
    apply_curation(ranked)
    selected = {_pmid_key(paper["pmid"]): paper for paper in ranked}
    production = [name for name in (f"{day}.json", f"{day}-mesh.json") if name in records]
    historical = {pmid: selected[pmid]["curated"] for pmid, (name, paper) in sources.items()
                  if name not in production and selected[pmid]["curated"] != bool(paper.get("curated"))}
    cleared = {"curated": False, "curation_reason": "", "curation_clinical_value": "",
               "curation_research_value": ""}
    written = set()
    for name in production:
        record = records[name]
        rows = []
        for paper in record["papers"]:
            if paper["briefing_date"] == day:
                pmid = _pmid_key(paper["pmid"])
                if sources[pmid][0] == name:
                    scored = selected[pmid]
                    paper = {**paper, **{field: scored[field] for field in cleared},
                             "curation_signals": scored["curation_signals"]}
                else:
                    paper = {**paper, **cleared}
            rows.append(paper)
        funnel = {**record.get("funnel", {}), "final": len(rows),
                  "curated": sum(bool(paper.get("curated")) for paper in rows)}
        updated = dict(record, papers=rows, funnel=funnel)
        updated.pop("historical_curation", None)
        if historical and name == production[0]:
            # 把历史来源的精选变动记在当日档；历史源行可原样用于空跑和离线重建。
            updated["historical_curation"] = historical
        if updated != record:
            written.add(name)
        records[name] = updated
    return written
