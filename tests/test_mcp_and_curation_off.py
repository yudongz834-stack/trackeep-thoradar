#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""B5 离线验收：MCP 修正、CDN 刷新对象清单、前端与文档全面退场精选。"""

import json
import re
from pathlib import Path

import pytest

from tools import agent_docs, mcp_server

ROOT = Path(__file__).resolve().parents[1]


def test_mcp_tool_descriptions_drop_retired_scope_and_curation():
    blob = json.dumps(mcp_server.TOOLS, ensure_ascii=False)
    assert "睡眠呼吸" not in blob
    assert "精选" not in blob
    by_name = {tool["name"]: tool for tool in mcp_server.TOOLS}
    assert "上一完整自然周（周一至周日）按分数排序 Top20＋分类分布" in by_name["thoradar_weekly"]["description"]
    assert "上一完整自然月按分数排序 Top20＋分类分布" in by_name["thoradar_monthly"]["description"]
    query_desc = by_name["thoradar_search"]["inputSchema"]["properties"]["query"]["description"]
    assert "肺癌 / esophageal / EGFR" in query_desc


def test_mcp_search_reads_recent_7d_and_exposes_pause_fields(monkeypatch):
    requested = []
    payload = {
        "window_start": "2026-12-07",
        "window_end": "2026-12-13",
        "papers": [
            {
                "pmid": "1001",
                "briefing_date": "2026-12-12",
                "pub_date": "2026-Dec-10",
                "title_zh": "EGFR 突变非小细胞肺癌三期试验",
                "title_en": "Phase III trial in EGFR-mutant NSCLC",
                "journal_abbr": "JTO",
                "tier": "S",
                "score_total": 91,
                "category_label": "晚期与小细胞肺癌",
                "url": "https://pubmed.ncbi.nlm.nih.gov/1001/",
                "paused": True,
                "status_kind": "retracted",
            },
            {
                "pmid": "1002",
                "briefing_date": "2026-12-11",
                "pub_date": "2026-Dec-09",
                "title_zh": "食管鳞癌新辅助治疗",
                "title_en": "Neoadjuvant therapy in esophageal cancer",
                "journal_abbr": "Ann Surg",
                "tier": "A",
                "score_total": 82,
                "category_label": "食管与纵隔食管交界",
                "url": "https://pubmed.ncbi.nlm.nih.gov/1002/",
                "paused": False,
                "status_kind": "ok",
            },
        ],
    }

    def fake_get_json(path: str):
        requested.append(path)
        return payload

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)
    result = json.loads(mcp_server.call_tool("thoradar_search", {"query": "EGFR"}))
    assert requested == ["/recent-7d.json"]
    assert result["query"] == "EGFR"
    assert len(result["hits"]) == 1
    hit = result["hits"][0]
    assert hit["pmid"] == "1001"
    assert hit["briefing_date"] == "2026-12-12"
    assert hit["paused"] is True
    assert hit["status_kind"] == "retracted"
    assert "curated" not in hit


def test_mcp_weekly_and_monthly_include_period_bounds_and_nested_pause(monkeypatch):
    requested = []
    payloads = {
        "/weekly.json": {
            "period": "周报（12-07~12-13）",
            "period_start": "2026-12-07",
            "period_end": "2026-12-13",
            "generated_at": "2026-12-14 07:00",
            "count": 2,
            "papers": [
                {
                    "pmid": "2001",
                    "briefing_date": "2026-12-13",
                    "title_zh": "低分文",
                    "score_total": 60,
                    "publish_state": "full",
                    "status": {"kind": "ok", "impact_known": False},
                },
                {
                    "pmid": "2002",
                    "briefing_date": "2026-12-10",
                    "title_zh": "高分停读文",
                    "score_total": 95,
                    "publish_state": "degraded",
                    "status": {"kind": "concern", "impact_known": False},
                },
            ],
        },
        "/monthly.json": {
            "period": "月报（2026-11）",
            "period_start": "2026-11-01",
            "period_end": "2026-11-30",
            "generated_at": "2026-12-01 07:00",
            "count": 1,
            "papers": [
                {
                    "pmid": "3001",
                    "briefing_date": "2026-11-28",
                    "title_zh": "月报文",
                    "score_total": 88,
                    "publish_state": "full",
                    "status": {"kind": "corrected", "impact_known": True},
                },
            ],
        },
    }

    def fake_get_json(path: str):
        requested.append(path)
        return payloads[path]

    monkeypatch.setattr(mcp_server, "_get_json", fake_get_json)

    weekly = json.loads(mcp_server.call_tool("thoradar_weekly", {}))
    assert weekly["period_start"] == "2026-12-07"
    assert weekly["period_end"] == "2026-12-13"
    assert [p["pmid"] for p in weekly["papers"]] == ["2002", "2001"]
    assert weekly["papers"][0]["briefing_date"] == "2026-12-10"
    assert weekly["papers"][0]["paused"] is True
    assert weekly["papers"][0]["status_kind"] == "concern"
    assert weekly["papers"][1]["paused"] is False
    assert weekly["papers"][1]["status_kind"] == "ok"

    monthly = json.loads(mcp_server.call_tool("thoradar_monthly", {}))
    assert monthly["period_start"] == "2026-11-01"
    assert monthly["period_end"] == "2026-11-30"
    assert monthly["papers"][0]["briefing_date"] == "2026-11-28"
    assert monthly["papers"][0]["paused"] is False
    assert monthly["papers"][0]["status_kind"] == "corrected"
    assert requested == ["/weekly.json", "/monthly.json"]


@pytest.mark.parametrize("fields", [
    {}, {"status": None}, {"status": []}, {"status": "ok"}, {"status": {}},
    {"status": {"kind": ""}}, {"status": {"kind": "  "}}, {"status": {"kind": 1}},
    {"status": {"impact_known": True}, "status_kind": "ok"}, {"paused": "false"},
])
def test_mcp_full_without_valid_status_is_unknown(fields):
    assert mcp_server._brief({"publish_state": "full", **fields})["paused"] is None


def test_mcp_pause_priority_and_corrections():
    brief = mcp_server._brief
    assert brief({"publish_state": "degraded"})["paused"] is True
    # 保守停读并集：冲突的顶层 paused=False 不得压过 degraded 或嵌套警示
    assert brief({"paused": False, "publish_state": "degraded"})["paused"] is True
    assert brief({"paused": False, "status": {"kind": "retracted"}})["paused"] is True
    assert brief({"paused": False, "status": {"kind": "corrected", "impact_known": False}})["paused"] is True
    assert brief({"paused": False, "status_kind": "retracted"})["paused"] is True
    assert brief({"paused": False, "status_kind": "ok"})["paused"] is False
    assert brief({"paused": False, "status_kind": "corrected"})["paused"] is False
    assert brief({"paused": True, "status": {"kind": "ok"}})["paused"] is True
    for kind in ("retracted", "concern", "corrected"):
        assert brief({"status": {"kind": kind}})["paused"] is True
    assert brief({"status": {"kind": "corrected", "impact_known": 1}})["paused"] is True
    assert brief({"status": {"kind": "corrected", "impact_known": True}})["paused"] is False


def test_deploy_oss_cdn_objects_include_weekly_and_monthly():
    deploy = (ROOT / ".github/workflows/deploy_oss.yml").read_text(encoding="utf-8")
    match = re.search(r"objects=\(([^)]+)\)", deploy)
    assert match is not None
    objects = match.group(1).split()
    assert "api/v1/weekly.json" in objects
    assert "api/v1/monthly.json" in objects
    assert (ROOT / "api/v1/weekly.json").is_file()
    assert (ROOT / "api/v1/monthly.json").is_file()


def test_architecture_map_documents_current_publication_flow():
    text = (ROOT / "docs/架构地图.md").read_text(encoding="utf-8").split("## 运行和发布", 1)[1]
    for term in ("05:03", "03:05", "07:05", "tools/ecs-trigger/", "只读", "逐字节", "notify_daily"):
        assert term in text
    assert "delivery_ledger" not in text and "[skip ci]" not in text
    assert "企微" not in text and "SMTP" in text


def test_frontend_removes_curation_ui_and_filter():
    app_js = (ROOT / "assets/app.js").read_text(encoding="utf-8")
    reader_js = (ROOT / "assets/reader.js").read_text(encoding="utf-8")
    for retired in ("filter.curatedOnly", "curated:", "savedView.curated", "savedView?.curated"):
        assert retired not in app_js
    for retired in ("list.pick", "detail.curated", "curated"):
        assert retired not in reader_js


def test_agent_docs_drop_curated_wording():
    site = "https://thoradar.online"
    for text in (
        agent_docs.build_llms_txt(site),
        agent_docs.build_agent_md(site),
        agent_docs.build_skill_readme(site),
    ):
        assert "curated" not in text
        assert "精选" not in text
        assert "`score_total` 表示阅读优先级分数，不是疗效判断、证据等级，也不是临床治疗建议" in text
