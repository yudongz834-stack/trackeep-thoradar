"""Offline publication regressions. Run explicitly with pytest -q -s."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tests")]
import epmc_adapter
import subscribe_build as subscriptions
import thoradar_engine as eng
from dualsource import CircuitBreaker
from test_paper_i18n import (CORRECTION_NOTE, DAY, FakeLLM, archived_paper, no_network,
                             read_json, source_article, status, translated_response, workspace, write_json)


def shown(app, pmid):
    return [next(p for p in rows if p["pmid"] == pmid) for rows in
            (app.home()["papers"], read_json(app.radar)["papers"])]


def sections(row):
    return tuple(sum(bool(row.get("i18n", {}).get(lang, {}).get(k)) for k in eng.SUMMARY_FIELDS)
                 for lang in ("zh", "en"))


def check_paused(rows):
    for row in rows:
        assert sections(row) == (0, 0), sections(row)
        assert all(set(eng.SUMMARY_FIELDS).isdisjoint(row["i18n"][lang]) for lang in ("zh", "en"))
        assert {"pico", *eng.SUMMARY_FIELDS}.isdisjoint(row)


@pytest.mark.parametrize("pmid,initial,override", [
    ("78", status("concern", "新增关注声明的说法"), None),
    ("820", status(), status("corrected", CORRECTION_NOTE, False)),
    ("821", status("corrected", impact_known=True), status("corrected", CORRECTION_NOTE, False)),
    ("822", status(), status("retracted", "新增撤稿说明")),
])
def test_pause_and_resume(workspace, pmid, initial, override):
    app = workspace
    app.articles = [source_article(pmid, status=initial)]
    # 822 first publishes and caches all eight fields, then receives a retraction.
    if override and pmid != "822":
        write_json(app.status, {"papers": {pmid: dict(override, last_checked=datetime.now().strftime("%Y-%m-%d %H:%M"))}})
    model = FakeLLM()
    app.set_llm(model)
    assert app.run_daily() == 0
    archive = app.archive / (DAY + ".json")
    cold = archive.read_bytes()
    assert read_json(archive)["papers"][0]["status"] == initial
    if pmid == "822":
        assert all(sections(p) == (4, 4) for p in shown(app, pmid))
        saved = app.store.read_bytes()
        write_json(app.status, {"papers": {pmid: override}})
        assert eng.main(["--regenerate-i18n"]) == 0
        assert app.store.read_bytes() == saved
    else:
        assert not any(key.split(".")[1] in eng.SUMMARY_FIELDS for request in model.requests for key in request)
        brief = (app.data / ("daily_briefing_" + DAY + ".md")).read_text(encoding="utf8")
        assert "- **" not in brief
    paused = shown(app, pmid)
    check_paused(paused)
    for p in paused:
        assert p["status"] == (override or initial)
        note = (override or initial)["note"]
        assert p["i18n"]["zh"]["status_note"] == note
        assert p["i18n"]["en"]["status_note"] == eng.I18N_STATUS_NOTE_EN.get(note, note)
    calls = len(model.requests)
    write_json(app.status, {"papers": {pmid: status()}})
    assert eng.main(["--backfill-i18n"]) == eng.main(["--regenerate-i18n"]) == 0
    assert all(sections(p) == (4, 4) and p["status"]["kind"] == "ok" for p in shown(app, pmid))
    assert len(model.requests) - calls == (0 if pmid == "822" else 1)
    assert archive.read_bytes() == cold
    print(f"PMID {pmid}: home/radar paused zh/en=0/0; resumed=4/4; new translation calls={len(model.requests)-calls}; cold unchanged")


@pytest.mark.parametrize("mode,args", [("daily", []), ("mesh", ["--mesh-backstop", "90"])])
@pytest.mark.parametrize("limit", [0, 50])
def test_resumed_history(workspace, monkeypatch, capsys, mode, args, limit):
    app = workspace
    cold = app.cold("2026-11-29", [archived_paper("10")])
    original = cold.read_bytes()
    write_json(app.status, {"papers": {"10": status("corrected", CORRECTION_NOTE, False)}})
    assert eng.main(["--backfill-i18n"]) == eng.main(["--regenerate-i18n"]) == 0
    check_paused(shown(app, "10"))
    before = app.index.read_bytes(), app.radar.read_bytes()
    fetch = eng.Collector.efetch_articles
    monkeypatch.setattr(eng.Collector, "efetch_articles",
                        lambda self, ids: [source_article("10")] if ids == ["10"] else fetch(self, ids))
    monkeypatch.setattr(eng, "I18N_AUTO_BACKFILL_LIMIT", limit)
    app.articles = [source_article("15")]
    model = FakeLLM()
    app.set_llm(model)
    rc = app.run_daily(*args)
    logs = capsys.readouterr().out
    assert read_json(app.status)["papers"]["10"]["kind"] == "ok" and cold.read_bytes() == original
    if limit:
        assert rc == 0 and len(model.requests) == 2
        assert set(model.requests[1]) == {f"{lang}.{f}" for lang in ("zh", "en") for f in eng.SUMMARY_FIELDS}
        restored = next(p for p in read_json(app.radar)["papers"] if p["pmid"] == "10")
        assert sections(restored) == (4, 4)
        expected = "当夜就地补译旧文：本轮补齐 1 篇，失败 0 篇"
    else:
        assert rc == 1 and len(model.requests) == 1
        assert before == (app.index.read_bytes(), app.radar.read_bytes())
        expected = "窗口旧文 1 篇缺译，超过当夜补译上限 0 篇，停止发布"
    print(mode, "limit", limit, "rc", rc, next(line for line in logs.splitlines() if expected in line))


@pytest.mark.parametrize("real", [False, True], ids=["None", "CircuitBreaker"])
def test_unretried(workspace, monkeypatch, capsys, real):
    app = workspace
    app.articles = [source_article(p) for p in ("7", "8")]
    app.set_llm(FakeLLM(lambda _: "{}"))
    if real:
        monkeypatch.setattr(eng.dualbridge, "load_breaker", lambda: CircuitBreaker(str(app.data / "breaker.json")))
        monkeypatch.setattr(eng.dualbridge, "efetch_probe_ok", lambda _: True)
        monkeypatch.setattr(epmc_adapter, "epmc_fetch_pmids", lambda *_: [])
        monkeypatch.setattr(epmc_adapter, "epmc_search_day", lambda *_: [])
    for _ in range(2):
        assert app.run_daily() == 1
        app.current_date += timedelta(days=1)
    before = app.store.read_bytes()
    app.articles = []
    rc = app.run_daily()
    assert rc == 0 and app.store.read_bytes() == before
    logs = capsys.readouterr().out
    for pid in ("7", "8"):
        failure = read_json(app.store)["failures"][pid]
        assert (failure["runs"], failure["attempts"]) == (2, 6)
        expected = f"PMID {pid}：本轮未重试，上次 2026-12-01，累计翻译调用 6 次、未齐 2 轮"
        print(type(eng.dualbridge.load_breaker()).__name__, "rc", rc, "ledger bytes identical",
              next(line for line in logs.splitlines() if expected in line))
    assert read_json(app.archive / (app.current_date.isoformat() + ".json"))["funnel"]["fetched"] == 0


def test_bad_result_on_the_wire(workspace, monkeypatch, capsys):
    app = workspace
    app.articles = [source_article("810", status=status("unregistered"))]
    def respond(request):
        out = json.loads(translated_response(request))
        for k, text in out["translations"].items():
            if k.endswith(".results"):
                out["translations"][k] = text.rstrip(".") + " 88.9%."
        return json.dumps(out)
    app.set_llm(FakeLLM(respond))
    brief = app.data / ("daily_briefing_" + DAY + ".md")
    brief.write_text("Previous edition", encoding="utf8")
    files = [app.index, app.radar, brief]
    before = [p.read_bytes() for p in files]
    rc = app.run_daily()
    hits = [p.name for p in files if b"88.9%" in p.read_bytes()]
    print("unique candidate; rc", rc, "88.9% on surfaces", hits)
    assert not hits and rc == 1 and before == [p.read_bytes() for p in files], (hits,rc)
    assert not (app.archive / (DAY + ".json")).exists()
    failure = read_json(app.store)["failures"]["810"]
    assert failure["attempts"] == 3 and "88.9%" in failure["reason"]
    assert not any(k.endswith(".results") for k in read_json(app.store)["papers"]["810"]["fields"])
    app.current_date += timedelta(days=1)
    monkeypatch.setattr(eng.Collector, "fetch_journal_toc", lambda *args, **kw: ([], {}, 0))
    model = FakeLLM()
    app.set_llm(model)
    assert app.run_daily() == 0
    assert [set(r) for r in model.requests] == [{"en.results", "zh.results"}]
    assert all(sections(p) == (4, 4) for p in shown(app, "810"))
    assert not read_json(app.store)["failures"]
    logs = capsys.readouterr().out
    print("88.9% blocked; three editions unchanged; attempts=3; next night", sorted(model.requests[0]),
          next(line for line in logs.splitlines() if "未知出版状态" in line and "1 篇" in line))


def test_subscription(workspace):
    old = json.loads(subprocess.check_output(["git", "show", "9058a0f:data/radar_latest.json"], cwd=ROOT))
    daily = subscriptions.build_daily_api(old)["papers"]
    for days in (1, 7, 31):
        rows = subscriptions._window(old, days)
        public = subscriptions._public(rows)
        assert [p["pmid"] for p in public] == [p["pmid"] for p in rows]
        leaks = sum("ai_note" in p for p in public)
        print("parent", days, "days", len(rows), "old ai_note", sum(bool(p.get("ai_note")) for p in rows),
              "new ai_note keys", leaks)
        assert not leaks and all("score_source" not in p and "reason" not in p for p in public)
        for orig, result in zip(rows, public):
            assert all(result.get(k) == orig.get(k) for k in eng.I18N_ENGLISH_FIELDS)
            if orig.get("ai_note"):
                assert orig["ai_note"] not in json.dumps(result, ensure_ascii=False)
    assert len(daily) == 12 and daily == subscriptions._public(subscriptions._window(old, 1))
    sample = {"pmid":"42", "title_en":"Paper", "abstract_en":"Evidence", "reason":"SENTINEL",
              "ai_note":"SENTINEL", "score_source":"SENTINEL", "extra":"SENTINEL",
              "status":{"kind":"ok", "reason":"SENTINEL"}, "pico":{"p":"研究问题", "ai_note":"SENTINEL"},
              "i18n":{"en":{"ai_note":"SENTINEL"}}, "results":"Unsupported 88.9%.",
              "affiliation_highlight":{"reason":"SENTINEL"}, "jsub":[{"ai_note":"SENTINEL"}]}
    [row] = subscriptions._public([sample])
    assert row["pmid"] == "42" and row["category_label"] == "" and row["status"]["kind"] == "ok"
    assert row["score_total"] is None
    assert subscriptions.build_daily_api({"papers":[sample]})["papers"] == [row]
    assert all(x not in json.dumps(row) for x in ("SENTINEL","88.9%"))
    print("sparse PMID 42 retained; nested/top-level sentinel hits=0")


def test_cached_sections_and_scoring_draft(workspace):
    app = workspace
    p = archived_paper("901", title_en="Lung cancer study of 37 patients",
                       summary_version=1, pico={"p": "研究了37名患者。", "ic": "比较了88.9%的患者。"},
                       results="主要发现为88.9%。", authors_conclusion="研究结论为88.9%。")
    app.cold("2026-11-29", [p])
    store = eng.PaperI18nStore(app.store)
    ready, req = store.prepare(p)
    assert ready["zh"]["pico_p"] == p["pico"]["p"]  # title-only evidence is valid
    for field in ("pico_ic", "results", "authors_conclusion"):
        assert "88.9%" not in req["en." + field] and "zh." + field in req
    # Inject a correctly fingerprinted pre-fix sidecar, including bad numbers in both languages.
    replies = json.loads(translated_response(req))["translations"]
    for key in req:
        if key.split(".")[1] in eng.SUMMARY_FIELDS:
            replies[key] += " 88.9%"
    store.record_success(p, req, replies)
    store.save()
    before = app.index.read_bytes(), app.radar.read_bytes()
    assert eng.main(["--regenerate-i18n"]) == 1 and before == (app.index.read_bytes(),app.radar.read_bytes())
    model = FakeLLM()
    app.set_llm(model)
    assert eng.main(["--backfill-i18n"]) == eng.main(["--regenerate-i18n"]) == 0
    assert len(model.requests) == 1 and set(model.requests[0]) == set(req) - {"zh.abstract"}
    for row in shown(app, "901"):
        assert sections(row) == (4,4) and "88.9%" not in json.dumps(row)
        assert row["title_en"] == p["title_en"] and row["abstract_en"] == p["abstract_en"]
    assert not read_json(app.store)["failures"]
    print("PMID 901: title-only 37 accepted; bad draft/cache rejected; seven bad cached sections refilled")


def test_retry_only_epmc_and_genuine_discovery_failure(workspace, monkeypatch):
    app = workspace
    app.articles = [source_article("810")]
    app.set_llm(FakeLLM(lambda _: "{}"))
    assert app.run_daily() == 1
    app.current_date += timedelta(days=1)
    app.articles = []
    app.set_llm(FakeLLM())
    monkeypatch.setattr(eng.dualbridge, "load_breaker", lambda: CircuitBreaker(str(app.data / "breaker.json")))
    monkeypatch.setattr(eng.dualbridge, "efetch_probe_ok", lambda _: True)
    monkeypatch.setattr(epmc_adapter, "epmc_search_day", lambda *_: [])
    calls = []
    fetch = eng.Collector.efetch_articles
    def unavailable(self, ids):
        if ids == ["810"]:
            raise OSError("offline retry source")
        return fetch(self, ids)
    monkeypatch.setattr(eng.Collector, "efetch_articles", unavailable)
    def rescue(ids):
        calls.append(ids)
        return [{"pmid":"810", "title": "Lung cancer study 810", "abstract":"Prospective cohort for lung cancer, abstract 810."}]
    monkeypatch.setattr(epmc_adapter, "epmc_fetch_pmids", rescue)
    assert app.run_daily() == 0 and calls == [["810"]] and app.home()["funnel"]["fetched"] == 0
    assert not read_json(app.store)["failures"] and app.home()["papers"][0]["pmid"] == "810"
    before = app.index.read_bytes(), app.radar.read_bytes()
    monkeypatch.setattr(eng.Collector, "fetch_journal_toc", lambda *a, **kw: (["999"], {}, 0))
    monkeypatch.setattr(epmc_adapter, "epmc_fetch_pmids", lambda *_: [])
    assert app.run_daily() == 2
    monkeypatch.setattr(eng.dualbridge, "load_breaker", lambda: None)
    assert app.run_daily() == 2 and before == (app.index.read_bytes(), app.radar.read_bytes())
    print("targeted EPMC rescued 810, fetched=0; genuine fresh list with zero parsed rc=2 for both breakers")


def test_runner_sidecar_replay(workspace, monkeypatch):
    app = workspace
    app.articles = [source_article("810")]
    def incomplete(req):
        out = json.loads(translated_response(req))
        out["translations"].pop("en.results", None)
        return json.dumps(out)
    app.set_llm(FakeLLM(incomplete))
    for _ in range(2):
        assert app.run_daily() == 1
        app.current_date += timedelta(days=1)
    saved = app.store.read_bytes()
    state = json.loads(saved)
    assert len(state["papers"]["810"]["fields"]) == 8
    assert (state["failures"]["810"]["runs"], state["failures"]["810"]["attempts"]) == (2,6)
    monkeypatch.setattr(eng.Collector, "fetch_journal_toc", lambda *a, **kw: ([], {}, 0))
    fetch = eng.Collector.efetch_articles
    fetched = []
    def spy(self, ids):
        fetched.extend(ids)
        return fetch(self, ids)
    monkeypatch.setattr(eng.Collector, "efetch_articles", spy)
    model = FakeLLM()
    app.set_llm(model)
    write_json(app.store, {"papers":{}, "failures":{}})
    before = app.index.read_bytes()
    assert app.run_daily() == 0 and not fetched and not model.requests and app.index.read_bytes() == before
    app.store.write_bytes(saved)
    assert app.run_daily() == 0 and fetched == ["810"] and set(model.requests[0]) == {"en.results"}
    assert app.home()["papers"][0]["pmid"] == "810" and not read_json(app.store)["failures"]
    print("new-runner simulation: empty checkout fetched=[]; restored sidecar fields=8 attempts=6 rounds=2, fetched=[810], missing=[en.results], published=1")
