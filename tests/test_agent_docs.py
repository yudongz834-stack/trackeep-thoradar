import json
from datetime import date
from pathlib import Path

import pytest

from engine import publication
from engine.collection import journal_catalog_entries
from engine.oncology import DIRECTIONS
from tools import agent_docs, subscribe_build, verify_daily_surfaces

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
    latest = paper("3", "2026-12-13", score_total=60)
    previous = [
        paper("2", "2026-12-12", score_total=90, paused=True,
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
    for retired in ("睡眠呼吸", "呼吸危重", "胸部影像", "装一次，以后不用再更新", "curated", "精选", "ThorRadar", "金雷达"):
        assert retired not in text
    assert "Thoradar" in text
    assert "`score_total` 表示阅读优先级分数，不是疗效判断、证据等级，也不是临床治疗建议" in text
    assert "paused=true" in text
    assert "retracted" in text and "concern" in text and "corrected" in text and "impact_known" in text
    assert "提示注入" in text
    assert "隐私" in text
    assert "1d.json" in text and "7d.json" in text and "只读 `7d.json` 会漏掉最新一天" in text
    assert "PubMed" in text
    assert "briefing_date" in text
    assert "pub_date" in text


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


@pytest.mark.parametrize("builder", [
    agent_docs.build_llms_txt,
    agent_docs.build_agent_md,
    agent_docs.build_skill_readme,
])
def test_agent_documents_include_scheduled_push_guidance(builder):
    text = builder(SITE)
    assert "帮医生设置每日定时推送" in text
    assert f"{SITE}/api/v1/daily.json" in text
    assert "08:00" in text
    assert "停读" in text
    for field in ("标题", "期刊档位", "做了什么", "核心数字", "站内直链"):
        assert field in text
    assert "python tools/setup_push.py --check --json" in text
    assert "--set-feishu" in text
    assert "--set-email --preset qq" in text
    assert "--test" in text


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
    assert "curated_count" not in result
    assert result["paused_count"] == 1
    assert [row["pmid"] for row in result["papers"]] == ["3", "1", "2"]
    latest = result["papers"][0]
    paused = next(row for row in result["papers"] if row["pmid"] == "2")
    assert latest["score_total"] == 60  # newest duplicate wins, not highest older score
    assert latest["detail_shard"] == "data/v2/days/2026-12-13.test13.json"
    assert latest["url"] == "https://pubmed.ncbi.nlm.nih.gov/3/"
    assert paused["paused"] is True
    assert paused["status_kind"] == "retracted"
    for row in result["papers"]:
        assert "curated" not in row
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
    assert all("curated" not in row for row in result["papers"])
    assert json.loads((ROOT / "api/v1/recent-7d.json").read_bytes()) == result
    assert (ROOT / "llms.txt").read_text(encoding="utf-8") == agent_docs.build_llms_txt(SITE)
    assert (ROOT / "agent.md").read_text(encoding="utf-8") == agent_docs.build_agent_md(SITE)
    assert (ROOT / "thoradar-skill/README.md").read_text(encoding="utf-8") == subscribe_build.build_skill_readme()


def test_shard_conflict_enforces_pause_in_both_recent_7d_and_load_v2(v2_root):
    """分片冲突纵深防线：索引仍标未暂停、日分片已标暂停并留旧解读时，两条读取路径都强制停读清解读。"""
    detail = {
        "id": "3", "abstract_en": "Metastatic stage IV NSCLC phase 3 trial.", "abstract_zh": "晚期非小细胞肺癌三期试验",
        "authors": "A", "affiliation_highlight": "", "doi": "", "url": "https://pubmed.ncbi.nlm.nih.gov/3/",
        "trial_url": "", "notice_url": "", "paused": True,
        "status": {"kind": "retracted", "note": "Withdrawn", "notice_pmid": "", "notice_ref": "", "impact_known": False},
        **dict.fromkeys(publication.DETAIL_SECTIONS, "STALE_INTERPRETATION"),
    }
    write_json(v2_root, "data/v2/days/2026-12-13.test13.json", {"schema": 2, "date": "2026-12-13", "details": {"3": detail}})
    one = json.loads((v2_root / "data/v2/index/1d.json").read_bytes())
    one["papers"][0]["title_en"] = "Metastatic stage IV NSCLC trial 3"
    write_json(v2_root, "data/v2/index/1d.json", one)
    recent = agent_docs.build_recent_7d_api(v2_root)
    row_recent = next(r for r in recent["papers"] if r["pmid"] == "3")
    assert row_recent["paused"] is True and "curated" not in row_recent and row_recent["status_kind"] == "retracted"

    loaded = subscribe_build.load_v2(v2_root, 1)["papers"]
    row_loaded = next(r for r in loaded if r["pmid"] == "3")
    assert row_loaded["paused"] is True and "curated" not in row_loaded
    assert row_loaded["pico"] == {"p": "", "ic": ""} and row_loaded["results"] == "" and row_loaded["authors_conclusion"] == ""
    assert all(row_loaded[k] == "" for k in publication.DETAIL_SECTIONS)


def test_default_write_emits_all_four_files(v2_root, tmp_path):
    output = tmp_path / "all-files"
    receipt = agent_docs.write_agent_docs(v2_root, output)
    assert set(receipt["files"]) == {
        "llms.txt", "agent.md", "thoradar-skill/README.md", "api/v1/recent-7d.json",
    }
    assert "curated_count" not in receipt
    assert (output / "thoradar-skill/README.md").read_text(encoding="utf-8") == \
        agent_docs.build_skill_readme(SITE)


def test_verify_daily_surfaces_validates_new_contract_and_importmap(tmp_path):
    """自建符合新契约的 v2 发布面，验证去 curated/journal_meta、importmap 版本一致性与停读防泄漏。"""
    root = tmp_path / "release"
    data_dir = root / "data"
    day = "2026-12-27"
    normal = {
        "pmid": "101", "briefing_date": day, "pub_date": "2026-Dec-27",
        "title_en": "Phase III trial in advanced NSCLC", "abstract_en": "Randomized lung cancer trial.",
        "journal_abbr": "J Thorac Oncol", "journal_full": "Journal of Thoracic Oncology",
        "tier": "A", "tier_scheme": "v5", "jcat": "1", "score_source": "llm", "score_total": 85,
        "status": {"kind": "ok", "note": "", "notice_pmid": "", "notice_ref": "", "impact_known": True},
        "authors": "A. Author", "url": "https://pubmed.ncbi.nlm.nih.gov/101/",
    }
    paused_paper = {
        **normal, "pmid": "102", "title_en": "Retracted esophageal cancer study",
        "abstract_en": "Esophageal squamous cell carcinoma trial.", "score_total": 75,
        "status": {"kind": "retracted", "note": "Retracted", "notice_pmid": "", "notice_ref": "", "impact_known": False},
    }
    write_json(root, f"data/archive/{day}.json", {"briefing_date": day, "funnel": {}, "papers": [normal, paused_paper]})
    write_json(root, "data/status.json", {"papers": {}})
    html_shell = (
        '<head>\n'
        '<link rel="stylesheet" href="./assets/app.css?v=old">\n'
        f"{publication.IMPORTMAP_START}\n"
        '<script type="importmap">{"imports":{}}</script>\n'
        f"{publication.IMPORTMAP_END}\n"
        '</head><body>\n'
        f"{publication.BOOT_START}OLD{publication.BOOT_END}\n"
        "<script>async function f(){ await import('./assets/i18n.js'); }</script>\n"
        '<script id="main-script" type="module" src="./assets/app.js?v=old"></script>\n'
        '</body>\n'
    )
    html_path = root / "index.html"
    html_path.write_text(html_shell, encoding="utf-8")

    cfg = json.loads((ROOT / "config/journals_taxonomy.json").read_bytes())
    catalog = journal_catalog_entries(cfg)

    def prepare(p):
        bilingual = {
            "zh": {"title": f"中文 {p['pmid']}", "abstract": "中文摘要", "zone": "JCR Q1 · 1区",
                   "jsub": [], "study_type": "临床试验", "pico_p": "P", "pico_ic": "IC",
                   "results": "R", "authors_conclusion": "C"},
            "en": {"zone": "JCR Q1 · CAS Zone 1", "jsub": [], "study_type": "Clinical Trial",
                   "status_note": "", "pico_p": "P", "pico_ic": "IC", "results": "R",
                   "authors_conclusion": "C"},
        }
        return bilingual, False

    def write(path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    manifest, _ = publication.build(
        data_dir, html_path, [normal, paused_paper], day, f"{day} 06:00",
        {"fetched": 2}, prepare,
        lambda s: s.get("kind") == "retracted", write, journal_catalog=catalog,
    )
    assert subscribe_build.main(["--root", str(root)]) == 0

    receipt = verify_daily_surfaces.verify(root, expect_day=day, require_html=True)
    assert receipt["html_boot"] is True and receipt["html_importmap"] is True and receipt["paused"] == 1

    # Tampering with importmap release_id must be caught when require_html=True.
    original_html = html_path.read_text(encoding="utf-8")
    bad_map = original_html.replace(f"catalog.js?v={manifest['release_id']}", "catalog.js?v=stale000")
    html_path.write_text(bad_map, encoding="utf-8")
    with pytest.raises(ValueError, match="Embedded HTML importmap differs"):
        verify_daily_surfaces.verify(root, require_html=True)

    # Spoofed data-type="importmap" or src= attribute on importmap script must fail.
    for bad_tag in ('<script data-type="importmap">', '<script type="importmap" src="./x.js">'):
        html_path.write_text(original_html.replace('<script type="importmap">', bad_tag, 1), encoding="utf-8")
        with pytest.raises(ValueError, match="Invalid Thoradar importmap script"):
            verify_daily_surfaces.verify(root, require_html=True)

    # Importmap placed after dynamic import() or after module script must fail.
    im_chunk = publication.IMPORTMAP_START + original_html.split(publication.IMPORTMAP_START)[1].split(publication.IMPORTMAP_END)[0] + publication.IMPORTMAP_END
    stripped_im = original_html.replace(im_chunk, "")
    after_dyn = stripped_im.replace("await import('./assets/i18n.js'); }</script>",
                                    "await import('./assets/i18n.js'); }</script>\n" + im_chunk)
    html_path.write_text(after_dyn, encoding="utf-8")
    with pytest.raises(ValueError, match="must precede first dynamic import"):
        verify_daily_surfaces.verify(root, require_html=True)

    after_mod = stripped_im.replace("await import('./assets/i18n.js');", "").replace("</body>", im_chunk + "\n</body>")
    html_path.write_text(after_mod, encoding="utf-8")
    with pytest.raises(ValueError, match="must precede first module script"):
        verify_daily_surfaces.verify(root, require_html=True)

    # Stale app.css?v= or app.js?v= must be caught when require_html=True.
    for stale_asset in (f"app.css?v={manifest['release_id']}", f"app.js?v={manifest['release_id']}"):
        html_path.write_text(original_html.replace(stale_asset, stale_asset.split("?v=")[0] + "?v=stale000", 1),
                             encoding="utf-8")
        with pytest.raises(ValueError, match="app.css/app.js version differs"):
            verify_daily_surfaces.verify(root, require_html=True)

    # Deleting importmap markers from an HTML shell carrying assets/app.js must fail require_html.
    no_map = original_html.split(publication.IMPORTMAP_START)[0] + original_html.split(publication.IMPORTMAP_END)[1]
    html_path.write_text(no_map, encoding="utf-8")
    with pytest.raises(ValueError, match="missing v2 importmap markers"):
        verify_daily_surfaces.verify(root, require_html=True)
    html_path.write_text(original_html, encoding="utf-8")

    # Tampering with agent docs must be caught by verify_daily_surfaces.
    for relative, match in (
        ("llms.txt", "llms.txt differs"),
        ("agent.md", "agent.md differs"),
        ("api/v1/recent-7d.json", "Recent 7d API differs"),
    ):
        path = root / relative
        original = path.read_bytes()
        try:
            path.write_text('{"tampered": true}' if relative.endswith(".json") else "tampered", encoding="utf-8")
            with pytest.raises(ValueError, match=match):
                verify_daily_surfaces.verify(root, require_html=True)
        finally:
            path.write_bytes(original)


def test_static_release_chain_includes_agent_docs():
    # daily/backfill 组装订阅件后过闸；deploy_oss 只读核验不再重复组装，并刷新全部 AI 助手文档。
    deploy = (ROOT / ".github/workflows/deploy_oss.yml").read_text(encoding="utf-8")
    assert "tools/subscribe_build.py" not in deploy
    assert "--regenerate-i18n" not in deploy
    assert "python3 -B tools/verify_daily_surfaces.py --require-html" in deploy
    for relative in ("llms.txt", "agent.md", "thoradar-skill/README.md", "api/v1/recent-7d.json"):
        assert relative in deploy
    daily = (ROOT / ".github/workflows/daily_thoradar.yml").read_text(encoding="utf-8")
    backfill = (ROOT / ".github/workflows/backfill_journals.yml").read_text(encoding="utf-8")
    for workflow in (daily, backfill):
        assert "tools/subscribe_build.py" in workflow
        assert "tools/verify_daily_surfaces.py --require-html" in workflow
        assert "node tests/v2/test_frontend_contract.mjs" in workflow
        assert workflow.index("tools/subscribe_build.py") < workflow.index("tools/verify_daily_surfaces.py")
    assert "git add index.html data/ feed.xml api/ thoradar-skill/ llms.txt agent.md" in daily
    assert "api/v1/recent-7d.json llms.txt agent.md" in backfill
