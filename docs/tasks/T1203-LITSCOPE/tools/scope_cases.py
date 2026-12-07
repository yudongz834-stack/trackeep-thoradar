"""Offline failure-path tests for the new contract. Run explicitly with pytest."""
import json
from datetime import timedelta
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import thoradar_engine as engine
from test_paper_i18n import (FakeLLM, archived_paper, no_network, read_json, source_article,
                             translated_response, workspace)
from rescore import total
from scan_copy import inspect


def test_partial_sections_retried_without_excluding_the_paper(workspace):
    paper = archived_paper("88")
    store = engine.PaperI18nStore(workspace.store)
    requests = store.prepare(paper)[1]

    def wrong_result(query):
        result = json.loads(translated_response(query))
        result["translations"]["en.results"] = {"malformed": True}
        return json.dumps(result)

    model = FakeLLM(wrong_result)
    translator = engine.PaperTranslator(model)
    engine.translate_historical_papers([(paper, requests)], store, translator)
    assert list(store.prepare(paper)[1]) == ["en.results"]
    assert store.failures["88"]["attempts"] == 3
    assert store.failures["88"]["runs"] == 1
    assert model.requests[-1].keys() == {"en.results"}
    assert list(engine.PaperI18nStore(workspace.store).prepare(paper)[1]) == ["en.results"]


def test_only_summary_and_originals_gate(workspace):
    p = archived_paper("99", full_text=None, references=None, zone="没有登记的分区", jsub=["新副标"])
    store = engine.PaperI18nStore(workspace.store)
    req = store.prepare(p)[1]
    result = json.loads(translated_response(req))["translations"]
    store.record_success(p, req, result)
    home, _ = engine.prepare_bilingual_outputs([p], [], store, {})
    assert all(home[0]["i18n"][lang][k] for lang in ("en", "zh") for k in engine.SUMMARY_FIELDS)
    assert engine.summary_text_ok("zh", "本文比较两种随访方式。")
    assert not engine.summary_text_ok("zh", "摘要未报告。")
    assert not engine.summary_text_ok("en", "First sentence. Second sentence. Third sentence.")


def test_nightly_more_than_fifty_and_postfill_gate(workspace, capsys):
    # T1203（主控改检查，2026-12-07，PI 令废除「不全不出」）：旧断言钉「缺译超 50 停发／译不出保留旧站」。
    # 新规矩：缺译再多照发（当夜只补 50 篇）、译不出来也照发（缺段空着），两条停发路径都废除。
    papers = [archived_paper(str(200+i)) for i in range(51)]
    workspace.cold("2026-11-29", papers)
    assert workspace.run_daily() == 0
    assert "当夜只补 50 篇" in capsys.readouterr().out
    # 第二景换全新样件：上一景当夜已把 200 号补进缓存，再用它测不出「缺段空着发」的盘点行。
    workspace.cold("2026-11-29", [archived_paper("300")])
    workspace.set_llm(FakeLLM(lambda _: "{}"))
    assert workspace.run_daily() == 0
    assert "发布前双语盘点" in capsys.readouterr().out
    row = next(p for p in read_json(workspace.radar)["papers"] if p["pmid"] == "300")
    assert not row["i18n"]["zh"].get("pico_p")   # 缺段空着真上了滚动窗，不是只打一行日志


def test_missing_parts_preserve_the_previous_value():
    paper = {"score_total": 64, "score_breakdown": {"clinical": 22, "methodology": 17}}
    assert total(paper) is None and paper["score_total"] == 64
    paper["score_breakdown"].update(journal=11, specialty=14)
    assert total(paper) == 50


def test_next_night_refetches_failed_pmid_outside_the_toc(workspace, monkeypatch):
    workspace.articles = [source_article("810")]
    workspace.set_llm(FakeLLM(lambda _: "{}"))
    before = workspace.index.read_bytes()
    # T1203（主控改检查，2026-12-07，PI 令废除「不全不出」）：译不出也照发——缺段空着上站、失败账本照记。
    assert workspace.run_daily() == 0
    assert workspace.index.read_bytes() != before
    assert json.loads(workspace.store.read_bytes())["failures"]["810"]["paper"]["title_en"] == workspace.articles[0]["title_en"]
    workspace.current_date += timedelta(days=1)
    monkeypatch.setattr(engine.Collector, "fetch_journal_toc", lambda self, *a, **kw: ([], {}, 0))
    fetched = []
    fetch = engine.Collector.efetch_articles

    def spy(self, ids):
        fetched.extend(ids)
        return fetch(self, ids)

    monkeypatch.setattr(engine.Collector, "efetch_articles", spy)
    workspace.set_llm(FakeLLM())
    assert workspace.run_daily() == 0
    assert fetched == ["810"]          # 目录窗挪走后仍按失败账本把源补拉回来
    assert workspace.home()["papers"][0]["pmid"] == "810"
    assert not json.loads(workspace.store.read_bytes())["failures"]


def test_production_copy_guard_negative_control():
    source = (ROOT / "index.html").read_text(encoding="utf8")
    assert inspect(source, {}) == []
    assert inspect(source.replace("<title>", "<title>机器评价", 1), {})[0][0] == "shell"
    marker = '"briefing_date":'
    dirty = source.replace(marker, '"leak":"模型评分",'+marker, 1)
    assert inspect(dirty, {})[0][0] == "embedded"
