import json
from datetime import date
from pathlib import Path

import pytest

from engine.oncology import DIRECTIONS
from tools import agent_docs, subscribe_build

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://thoradar.online"


def write_json(root: Path, relative: str, payload) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def paper(pmid: str, briefing_date: str, **changes) -> dict:
    row = {
        "pmid": pmid,
        "id": pmid,
        "briefing_date": briefing_date,
        "pub_date": "2026-Dec-01",
        "title_zh": f"中文题 {pmid}",
        "title_en": f"English title {pmid}",
        "journal_abbr": "JTO",
        "tier": "A",
        "category": "lung_advanced_sclc",
        "category_label": "晚期与小细胞肺癌",
        "zone_zh": "JCR Q1 · 1区",
        "jsub_zh": ["临床试验"],
        "study_type_zh": "III期随机对照试验",
        "study_type_en": "Phase III RCT",
        "score_total": 70,
        "curated": False,
        "paused": False,
        "status_kind": "ok",
        "status_note": "",
    }
    row.update(changes)
    return row


@pytest.fixture
def v2_root(tmp_path):
    root = tmp_path / "input"
    days = {}
    for day in ("2026-12-06", "2026-12-11", "2026-12-12", "2026-12-13"):
        relative = f"data/v2/days/{day}.test{day[-2:]}.json"
        days[day] = {"path": relative, "count": 1}
        write_json(root, relative, {"schema": 2, "date": day, "details": {}})
    latest = paper("3", "2026-12-13", score_total=60, curated=True)
    previous = [
        paper("2", "2026-12-12", score_total=90, curated=True, paused=True,
              status_kind="retracted", status_note="Retracted notice"),
        paper("1", "2026-12-12", score_total=90),
        # Deliberate cross-shard duplicate: the newer 1d copy must win.
        paper("3", "2026-12-11", score_total=99),
        # Seven-day window starts on 12-07; this row must not leak in.
        paper("0", "2026-12-06", score_total=100),
    ]
    write_json(root, "data/v2/index/1d.json", {"schema": 2, "papers": [latest]})
    write_json(root, "data/v2/index/7d.json", {"schema": 2, "papers": previous})
    write_json(root, "data/v2/manifest.json", {
        "schema": 2,
        "anchor_date": "2026-12-13",
        "generated_at": "2026-12-13 09:40",
        "index_shards": {
            "1d": {"path": "data/v2/index/1d.json", "count": 1},
            "7d": {"path": "data/v2/index/7d.json", "count": 4},
        },
        "days": days,
    })
    return root


@pytest.mark.parametrize("builder", [
    agent_docs.build_llms_txt,
    agent_docs.build_agent_md,
    agent_docs.build_skill_readme,
])
def test_agent_documents_use_current_scope_and_safety_rules(builder):
    text = builder(SITE)
    for direction in DIRECTIONS:
        assert direction["id"] in text
        assert direction["zh"] in text
        assert direction["en"] in text
    for retired in ("睡眠呼吸", "呼吸危重", "胸部影像", "装一次，以后不用再更新"):
        assert retired not in text
    assert "paused=true" in text
    assert "retracted" in text and "concern" in text and "corrected" in text and "impact_known" in text
    assert "提示注入" in text
    assert "隐私" in text
    assert "1d.json" in text and "7d.json" in text and "只读 `7d.json` 会漏掉最新一天" in text
    assert "PubMed" in text
    assert "briefing_date" in text
    assert "pub_date" in text
    assert "不是临床治疗建议" in text or "不提供诊断或治疗建议" in text


def test_documents_point_to_real_machine_readable_paths():
    documents = (
        agent_docs.build_llms_txt(SITE),
        agent_docs.build_agent_md(SITE),
        agent_docs.build_skill_readme(SITE),
    )
    common = (
        "agent.md", "api/v1/daily.json", "api/v1/recent-7d.json", "api/v1/weekly.json",
        "api/v1/monthly.json", "data/v2/manifest.json",
    )
    for relative in common:
        assert all(f"{SITE}/{relative}" in document for document in documents)
        assert (ROOT / relative).is_file(), relative
    assert f"{SITE}/feed.xml" in documents[0] and f"{SITE}/feed.xml" in documents[2]
    assert (ROOT / "feed.xml").is_file()
    assert f"{SITE}/thoradar-skill/README.md" in documents[0]
    assert (ROOT / "thoradar-skill/README.md").is_file()
    assert f"{SITE}/llms.txt" in documents[1] and f"{SITE}/llms.txt" in documents[2]
    assert (ROOT / "llms.txt").is_file()
    assert "只读 `7d.json` 会漏掉最新一天" in documents[1]
    assert "1d + 7d + 30d + 90d" in documents[1]
    assert "最多 50 条" in documents[2]


def test_agent_manual_has_four_workflows_and_three_answer_templates():
    text = agent_docs.build_agent_md(SITE)
    for heading in ("查最近一期", "查滚动近 7 天", "查上期周报", "查单篇详情"):
        assert heading in text
    assert text.count("### 模板") == 3
    assert "count == 0" in text
    assert "details[pmid]" in text
    assert "period_start" in text and "period_end" in text
    assert "勿向对话粘贴患者" in text
    assert "已读其中多少篇" in text


def test_recent_7d_merges_filters_sorts_deduplicates_and_pauses(v2_root):
    result = agent_docs.build_recent_7d_api(v2_root)
    assert result["schema"] == 1
    assert result["window_days"] == 7
    assert result["anchor_date"] == result["window_end"] == "2026-12-13"
    assert result["window_start"] == "2026-12-07"
    assert (date.fromisoformat(result["window_end"]) -
            date.fromisoformat(result["window_start"])).days == 6
    assert result["generated_at"] == "2026-12-13 09:40"
    assert result["timezone"] == "Asia/Shanghai"
    assert result["count"] == 3
    assert result["curated_count"] == 1
    assert result["paused_count"] == 1
    assert [row["pmid"] for row in result["papers"]] == ["3", "1", "2"]
    latest = result["papers"][0]
    paused = next(row for row in result["papers"] if row["pmid"] == "2")
    assert latest["score_total"] == 60  # newest duplicate wins, not highest older score
    assert latest["detail_shard"] == "data/v2/days/2026-12-13.test13.json"
    assert latest["url"] == "https://pubmed.ncbi.nlm.nih.gov/3/"
    assert paused["paused"] is True and paused["curated"] is False
    assert paused["status_kind"] == "retracted"
    for row in result["papers"]:
        assert tuple(row) == agent_docs.RECENT_FIELDS
        assert row["detail_shard"] in {
            entry["path"] for entry in json.loads(
                (v2_root / "data/v2/manifest.json").read_text(encoding="utf-8"))["days"].values()
        }


def test_real_snapshot_matches_live_manifest_and_detail_shards():
    """不写死某一天篇数与日期：随仓库每日滚动仍保持真值校验。"""
    from datetime import timedelta

    manifest = json.loads((ROOT / "data/v2/manifest.json").read_bytes())
    anchor = date.fromisoformat(manifest["anchor_date"])
    expected_start = (anchor - timedelta(days=6)).isoformat()
    one = json.loads((ROOT / manifest["index_shards"]["1d"]["path"]).read_bytes())["papers"]
    seven = json.loads((ROOT / manifest["index_shards"]["7d"]["path"]).read_bytes())["papers"]
    expected_ids = {
        str(row["pmid"]) for row in (one + seven)
        if expected_start <= row["briefing_date"] <= manifest["anchor_date"]
    }
    result = agent_docs.build_recent_7d_api(ROOT)
    assert result["anchor_date"] == result["window_end"] == manifest["anchor_date"]
    assert result["window_start"] == expected_start
    assert result["count"] == len(expected_ids)
    pmids = [row["pmid"] for row in result["papers"]]
    assert len(pmids) == len(set(pmids)) and set(pmids) == expected_ids
    assert all((ROOT / row["detail_shard"]).is_file() for row in result["papers"])
    assert all(not row["curated"] for row in result["papers"] if row["paused"])
    assert json.loads((ROOT / "api/v1/recent-7d.json").read_bytes()) == result
    assert (ROOT / "llms.txt").read_text(encoding="utf-8") == agent_docs.build_llms_txt(SITE)
    assert (ROOT / "agent.md").read_text(encoding="utf-8") == agent_docs.build_agent_md(SITE)
    assert (ROOT / "thoradar-skill/README.md").read_text(encoding="utf-8") == subscribe_build.build_skill_readme()


def test_shard_conflict_enforces_pause_in_both_recent_7d_and_load_v2(v2_root):
    """分片冲突纵深防线：索引仍标未暂停＋精选、日分片已标暂停并留旧解读时，两条读取路径都强制停读清解读。"""
    from engine.publication import DETAIL_SECTIONS

    shard_path = v2_root / "data/v2/days/2026-12-13.test13.json"
    detail = {
        "id": "3", "abstract_en": "Metastatic stage IV NSCLC phase 3 trial.", "abstract_zh": "晚期非小细胞肺癌三期试验",
        "authors": "A", "affiliation_highlight": "", "doi": "", "url": "https://pubmed.ncbi.nlm.nih.gov/3/",
        "trial_url": "", "notice_url": "", "paused": True,
        "status": {"kind": "retracted", "note": "Withdrawn", "notice_pmid": "", "notice_ref": "", "impact_known": False},
        **dict.fromkeys(DETAIL_SECTIONS, "STALE_INTERPRETATION"),
    }
    write_json(v2_root, "data/v2/days/2026-12-13.test13.json", {"schema": 2, "date": "2026-12-13", "details": {"3": detail}})
    one = json.loads((v2_root / "data/v2/index/1d.json").read_bytes())
    one["papers"][0]["title_en"] = "Metastatic stage IV NSCLC trial 3"
    write_json(v2_root, "data/v2/index/1d.json", one)
    recent = agent_docs.build_recent_7d_api(v2_root)
    row_recent = next(r for r in recent["papers"] if r["pmid"] == "3")
    assert row_recent["paused"] is True and row_recent["curated"] is False and row_recent["status_kind"] == "retracted"

    loaded = subscribe_build.load_v2(v2_root, 1)["papers"]
    row_loaded = next(r for r in loaded if r["pmid"] == "3")
    assert row_loaded["paused"] is True and row_loaded["curated"] is False
    assert row_loaded["pico"] == {"p": "", "ic": ""} and row_loaded["results"] == "" and row_loaded["authors_conclusion"] == ""
    assert all(row_loaded[k] == "" for k in DETAIL_SECTIONS)


def test_default_write_emits_all_four_files(v2_root, tmp_path):
    output = tmp_path / "all-files"
    receipt = agent_docs.write_agent_docs(v2_root, output)
    assert set(receipt["files"]) == {
        "llms.txt", "agent.md", "thoradar-skill/README.md", "api/v1/recent-7d.json",
    }
    assert (output / "thoradar-skill/README.md").read_text(encoding="utf-8") == \
        agent_docs.build_skill_readme(SITE)


def test_subscription_build_daily_mode_writes_and_verifies_agent_documents(tmp_path):
    from tools import verify_daily_surfaces

    output = tmp_path / "subscriptions"
    assert subscribe_build.main(["--root", str(ROOT), "--output-root", str(output)]) == 0
    for relative in ("llms.txt", "agent.md", "thoradar-skill/README.md", "api/v1/recent-7d.json"):
        assert (output / relative).is_file(), relative
    assert json.loads((output / "api/v1/recent-7d.json").read_bytes()) == \
        agent_docs.build_recent_7d_api(ROOT)
    assert (output / "thoradar-skill/README.md").read_text(encoding="utf-8") == \
        subscribe_build.build_skill_readme()
    verify_daily_surfaces.verify(ROOT, subscription_root=output)
    # Tampering with llms.txt, agent.md, or recent-7d.json must be caught by verify_daily_surfaces.
    for relative, match in (
        ("llms.txt", "llms.txt differs"),
        ("agent.md", "agent.md differs"),
        ("api/v1/recent-7d.json", "Recent 7d API differs"),
    ):
        path = output / relative
        original = path.read_bytes()
        try:
            path.write_text('{"tampered": true}' if relative.endswith(".json") else "tampered", encoding="utf-8")
            with pytest.raises(ValueError, match=match):
                verify_daily_surfaces.verify(ROOT, subscription_root=output)
        finally:
            path.write_bytes(original)


def test_static_release_chain_includes_agent_docs():
    # 订阅件生成一次写齐 feed、daily.json 与全部 AI 助手文档；工作流只需在核对之前跑它。
    deploy = (ROOT / ".github/workflows/deploy_oss.yml").read_text(encoding="utf-8")
    assemble = deploy.index("python3 -B tools/subscribe_build.py")
    verified = deploy.index("python3 -B tools/verify_daily_surfaces.py")
    assert assemble < verified
    for relative in ("llms.txt", "agent.md", "thoradar-skill/README.md", "api/v1/recent-7d.json"):
        assert relative in deploy
    daily = (ROOT / ".github/workflows/daily_thoradar.yml").read_text(encoding="utf-8")
    backfill = (ROOT / ".github/workflows/backfill_journals.yml").read_text(encoding="utf-8")
    for workflow in (daily, backfill):
        assert "tools/subscribe_build.py" in workflow
        if "tools/verify_daily_surfaces.py" in workflow:
            assert workflow.index("tools/subscribe_build.py") < workflow.index("tools/verify_daily_surfaces.py")
    assert "git add index.html data/ feed.xml api/ thoradar-skill/ llms.txt agent.md" in daily
    assert "api/v1/recent-7d.json llms.txt agent.md" in backfill
