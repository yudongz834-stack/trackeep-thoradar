"""Offline tests of the paper translation, publication and resume entry points."""

import hashlib
import io
import json
import re
import shutil
import threading
import time
from datetime import date, datetime
from pathlib import Path

import pytest

import thoradar_engine as eng
from engine import model, publication, review
from engine.collection import JournalGroup
from engine.i18n import I18N_SYSTEM


ZONE_EN = {
    "3区": "CAS Zone 3",
    "JCR Q1": "JCR Q1",
    "JCR Q1 · 1区": "JCR Q1 · CAS Zone 1",
    "JCR Q1 · 2区": "JCR Q1 · CAS Zone 2",
    "JCR Q1 · 3区": "JCR Q1 · CAS Zone 3",
    "JCR Q1 · 未收录": "JCR Q1 · Not indexed",
    "JCR Q2": "JCR Q2",
    "JCR Q2 · 2区": "JCR Q2 · CAS Zone 2",
    "JCR Q2 · 3区": "JCR Q2 · CAS Zone 3",
    "JCR Q2 · 中科院3区 (胸外专科)": "JCR Q2 · CAS Zone 3 (Thoracic Surgery)",
    "JCR Q2 · 未收录": "JCR Q2 · Not indexed",
    "JCR Q3 · 3区": "JCR Q3 · CAS Zone 3",
    "PubMed 收录期刊": "PubMed-indexed journal",
    "未收录": "Not indexed",
}
CORRECTION_NOTE = "原文存在更正启事；更正对结论的影响未明，解读暂停"
# T1203-LITSCOPE（主控改检查，2026-12-03）：暂停遮的范围从「解读两字段」改为四段（疑点字段已退役不再产出）；
# 旧集合钉的是 ai_note 展示，与 PI 12-03 口径冲突。守的决定不变：暂停态公开面不出生成内容。
INTERPRETATION = {"pico_p", "pico_ic", "results", "authors_conclusion"}
FOUR = INTERPRETATION
DAY = "2026-11-30"


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def status(kind="ok", note="", impact_known=True):
    return {"kind": kind, "note": note, "impact_known": impact_known,
            "notice_pmid": "", "notice_ref": ""}


def source_article(pmid, **changes):
    return {
        "pmid": pmid, "doi": f"10.1/test{pmid}", "title_en": f"Lung cancer study {pmid}",
        "abstract_en": f"Prospective cohort for lung cancer, abstract {pmid}.",
        "journal_title": "Thoracic Test Journal", "iso_abbr": "Thor Test J",
        "p_issn": "", "e_issn": "", "issn_linking": "", "nlm_id": "",
        "authors": "Test Author", "status": status(), **changes,
    }


def archived_paper(pmid, day="2026-11-29", **changes):
    return {
        "pmid": pmid, "briefing_date": day, "title_en": f"Lung cancer study {pmid}",
        "title_zh": "肺癌研究", "abstract_en": f"Original English abstract {pmid}.",
        "status": status(), "publish_state": "full", "zone": "JCR Q1 · 1区",
        "study_type": "真实世界研究", "score_source": "llm", "jsub": ["综述"],
        "authors_conclusion": " The outcome improved. ", "ai_note": " 解读保留原文。 ",
        # 同日并档后旧篇也会进首页/日报渲染，这三样是渲染必读字段（主控补，2026-12-08）
        "journal_abbr": "J Test", "score_total": 50, "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        **changes,
    }


def translated_response(requests):
    labels = {"zh.title": "肺癌文献标题", "zh.abstract": "完整中文摘要"}
    translations = {key: labels.get(key, "中文译文" if key.startswith("zh.") else "English translation.")
                    for key in requests}
    return json.dumps({"translations": translations, "complete": True})


class FakeLLM:
    available = True
    cost_usd = 0
    calls = 0

    @property
    def http_requests(self):
        return self.calls

    def __init__(self, respond=translated_response):
        self.respond = respond
        self.requests = []
        self.reviews = []
        self.token_limits = []
        self.worker_calls = []

    def chat(self, system, user, max_tokens, *, require_complete=False, deadline=None, **transport):
        self.calls += 1
        if system == I18N_SYSTEM:
            assert require_complete
            requests = json.loads(user)
            self.requests.append(requests)
            self.token_limits.append(max_tokens)
            self.worker_calls.append(("translate", threading.get_ident()))
            return self.respond(requests)
        if system == review.REVIEW_SYSTEM:
            payload = json.loads(user)
            self.reviews.append((payload, transport))
            returned = json.loads(self.respond(dict.fromkeys(payload["translation_fields"], payload["title"])))
            return json.dumps({"score_clinical": 22, "score_methodology": 18,
                               "category": "lung_surg_periop", "study_type": "真实世界研究",
                               "study_type_en": "Real-world study", **returned})
        assert system == eng.LIBRARY_PRESCREEN_SYSTEM
        return json.dumps({"decisions": [{"i": int(i), "keep": True, "anchor": "lung cancer"}
                                        for i in re.findall(r"^\[(\d+)\]", user, re.M)]})


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("Unexpected network request in offline paper translation tests")
    monkeypatch.setattr(model.urllib.request, "urlopen", blocked)


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    class Workspace:
        current_date = date.fromisoformat(DAY)
        articles = []

        def __init__(self):
            self.data = tmp_path / "data"
            self.archive = self.data / "archive"
            self.archive.mkdir(parents=True)
            self.index = tmp_path / "index.html"
            self.config = tmp_path / "taxonomy.json"
            self.status = self.data / "status.json"
            self.manifest = self.data / "v2/manifest.json"
            self.store = self.data / "paper_i18n.json"
            self.index.write_text(
                f"<body>{publication.BOOT_START}{publication.BOOT_END}</body>", encoding="utf-8")
            write_json(self.status, {"papers": {}})
            config = read_json(eng.JOURNALS_FILE)
            # Resolve the offline test journal as a zero-bonus official source.
            test_journal = next(j for j in config["journals"] if j["iso_abbr"] == "J Thorac Imaging")
            test_journal["name_aliases"].append("Thor Test J")
            write_json(self.config, config)

        def set_llm(self, llm):
            monkeypatch.setattr(eng, "LLMClient", lambda: llm)

        def cold(self, day, papers):
            file = self.archive / f"{day}.json"
            write_json(file, {"briefing_date": day, "funnel": {}, "papers": papers})
            return file

        def home(self):
            return publication.stored_boot(self.index.read_text(encoding="utf-8"))

        def run_daily(self, *args):
            return eng.main(["--min-final", "0", *args])

    app = Workspace()
    monkeypatch.setattr(eng, "DATA_DIR", app.data)
    monkeypatch.setattr(eng, "STATUS_FILE", app.status)
    monkeypatch.setattr(eng, "INDEX_HTML", app.index)
    monkeypatch.setattr(eng, "JOURNALS_FILE", app.config)
    monkeypatch.setattr(eng.tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(eng, "bj_today", lambda: app.current_date)
    monkeypatch.setattr(eng.dualbridge, "load_breaker", lambda: None)

    class FakeCollector:
        requests = cache_hits = 0
        def fetch_journal_toc(self, *args, **kwargs):
            ids = [article["pmid"] for article in app.articles]
            return [JournalGroup(3, ("Thor Test J",), tuple(ids))], 0

        def esearch_pmids(self, *args, **kwargs):
            return [article["pmid"] for article in app.articles]

        def efetch_articles(self, pmids):
            return [dict(article) for article in app.articles if article["pmid"] in pmids]

    monkeypatch.setattr(eng, "Collector", FakeCollector)
    app.set_llm(FakeLLM())
    return app


def test_backfill_deadline_persists_progress_and_next_run_starts_with_remaining(workspace, monkeypatch, capsys):
    app = workspace
    app.cold("2026-11-28", [archived_paper("21", day="2026-11-28")])
    app.cold("2026-11-29", [archived_paper("22")])
    release, done = threading.Event(), threading.Event()

    def deliberate_delay(requests):
        if "21." in requests["zh.abstract"]:
            try:
                release.wait(5)
            finally:
                done.set()
        return translated_response(requests)

    llm = FakeLLM(deliberate_delay)
    app.set_llm(llm)
    start = time.monotonic()
    try:
        assert eng.main(["--backfill-i18n", "--i18n-max-minutes", "0.025"]) == 3
        assert time.monotonic() - start < 4
        assert list(read_json(app.store)["papers"]) == ["22"]
        assert {req["zh.abstract"] for req in llm.requests} == {
            "Original English abstract 22.", "Original English abstract 21."}
        assert "本轮补齐 1 篇，剩余 1 篇，失败 0 篇" in capsys.readouterr().out
    finally:
        release.set()
        assert done.wait(2)

    llm = FakeLLM()
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 0
    assert [req["zh.abstract"] for req in llm.requests] == ["Original English abstract 21."]
    assert "本轮补齐 1 篇，剩余 0 篇，失败 0 篇" in capsys.readouterr().out
    original = app.store.read_bytes(), app.store.stat().st_mtime_ns
    monkeypatch.setattr(eng, "LLMClient", lambda: pytest.fail("Nothing should be retranslated"))
    assert eng.main(["--backfill-i18n"]) == 0
    assert (app.store.read_bytes(), app.store.stat().st_mtime_ns) == original
    assert "本轮补齐 0 篇，剩余 0 篇，失败 0 篇" in capsys.readouterr().out


def test_backfill_saves_progress_when_fake_client_is_interrupted(workspace, monkeypatch):
    app = workspace
    app.cold("2026-11-29", [archived_paper(str(i)) for i in range(201, 209)])
    complete = [f"Original English abstract {i}." for i in range(201, 205)]
    finished = []
    release = threading.Event()

    def respond(requests):
        source = requests["zh.abstract"]
        if source not in complete:
            assert release.wait(4)
            raise KeyboardInterrupt
        finished.append(source)
        return translated_response(requests)

    checkpoint = eng.PaperI18nStore.checkpoint

    def checkpoint_before_interrupt(store, pmid):
        checkpoint(store, pmid)
        if len(store.papers) == len(complete):
            release.set()

    monkeypatch.setattr(eng.PaperI18nStore, "checkpoint", checkpoint_before_interrupt)
    app.set_llm(FakeLLM(respond))
    with pytest.raises(KeyboardInterrupt):
        eng.main(["--backfill-i18n"])
    reloaded = eng.PaperI18nStore(app.store)
    assert sorted(finished) == complete
    assert set(reloaded.papers) == {"201", "202", "203", "204"}
    assert not reloaded.failures
    reloaded.save()
    saved = read_json(app.store)
    assert set(saved["papers"]) == {"201", "202", "203", "204"}
    assert not reloaded.journal_path.exists()
    print(f"INTERRUPTED BACKFILL; completed={len(finished)}; persisted={len(saved['papers'])}; JSON valid")


def test_backfill_logs_after_each_fifty_finished_papers(workspace, capsys):
    workspace.cold("2026-11-29", [archived_paper(str(i)) for i in range(301, 403)])
    assert eng.main(["--backfill-i18n"]) == 0
    progress = [line.split("] ", 1)[1] for line in capsys.readouterr().out.splitlines()
                if "补历史进度：" in line]
    assert progress == ["补历史进度：本轮已补 50 篇、失败 0 篇、剩余 52 篇",
                        "补历史进度：本轮已补 100 篇、失败 0 篇、剩余 2 篇"]


def test_backfill_exits_three_when_a_paper_fails_three_attempts(workspace, capsys):
    app = workspace
    app.cold("2026-11-29", [archived_paper("45"), archived_paper("46")])

    def respond(requests):
        if requests["zh.abstract"].endswith(" 45."):
            return "invalid JSON"
        return translated_response(requests)

    llm = FakeLLM(respond)
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 3
    assert len(llm.requests) == 4
    saved = read_json(app.store)
    assert set(saved["papers"]) == {"46"}
    assert saved["failures"]["45"]["attempts"] == 3
    assert "本轮补齐 1 篇，剩余 1 篇，失败 1 篇" in capsys.readouterr().out

    app.set_llm(FakeLLM())
    assert eng.main(["--backfill-i18n"]) == 0
    assert len(read_json(app.store)["papers"]) == 2
    assert not read_json(app.store)["failures"]


@pytest.mark.parametrize("protocol", ["openai", "anthropic"])
def test_provider_length_stop_rejected_even_when_json_parses(monkeypatch, protocol):
    llm = object.__new__(eng.LLMClient)
    llm.key, llm.base, llm.model, llm.protocol = "FAKE", "https://test.invalid", "fake", protocol
    llm.cap_usd = llm.cost_usd = llm.price_in = llm.price_out = llm.calls = 0
    llm.http_requests = 0
    llm.bucket = model.TokenBucket(1000)
    llm._lock = threading.Lock()
    paper = archived_paper("31")
    requests = {"zh.abstract": paper["abstract_en"]}
    valid_json = translated_response(requests)
    transports = []

    def fake_http(request, timeout):
        transports.append(json.loads(request.data))
        stopped = len(transports) > 1
        if protocol == "anthropic":
            reply = {"stop_reason": "end_turn" if stopped else "max_tokens",
                     "content": [{"type": "text", "text": valid_json}]}
        else:
            reply = {"choices": [{"finish_reason": "stop" if stopped else "length",
                                  "message": {"content": valid_json}}]}
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr(model.urllib.request, "urlopen", fake_http)
    values, reason, attempts = eng.PaperTranslator(llm).translate(paper, requests)
    assert (reason, attempts) == ("", 2)
    assert values["zh.abstract"] == "完整中文摘要"
    assert transports[0] == transports[1]


def test_overlapping_commands_share_one_writer(workspace, capsys):
    app = workspace
    before = app.index.read_bytes(), app.manifest.exists()
    with eng.paper_i18n_writer():
        assert eng.main(["--regenerate-i18n"]) == 1
    assert (app.index.read_bytes(), app.manifest.exists()) == before
    assert "同一数据目录已有命令在写入" in capsys.readouterr().out
    app.cold(DAY, [archived_paper('32', DAY)])
    assert eng.main(["--regenerate-i18n"]) == 0


def test_sidecar_corruption_cannot_replace_website_files(workspace, capsys):
    app = workspace
    app.cold("2026-11-29", [archived_paper("32")])
    app.store.write_bytes(b'{"papers":{"32":')
    before = app.store.read_bytes(), app.index.read_bytes(), app.manifest.exists()
    for args in (["--regenerate-i18n"], ["--build-archive"], ["--backfill-i18n"]):
        assert eng.main(args) == 1
        assert (app.store.read_bytes(), app.index.read_bytes(), app.manifest.exists()) == before
    assert "paper_i18n.json 无法读取" in capsys.readouterr().out


def test_interrupted_atomic_save_keeps_last_valid_sidecar(workspace, monkeypatch):
    app = workspace
    app.cold("2026-11-28", [archived_paper("33", day="2026-11-28")])
    assert eng.main(["--backfill-i18n"]) == 0
    app.cold("2026-11-29", [archived_paper("34")])
    original = app.store.read_bytes()
    known_files = set(app.data.iterdir())
    starts = []

    def stop_before_replacement(source, target):
        assert target == app.store
        assert set(read_json(source)["papers"]) == {"33", "34"}
        assert app.store.read_bytes() == original
        starts.append(True)
        raise OSError("simulated replacement failure")

    with monkeypatch.context() as patch:
        patch.setattr(eng.os, "replace", stop_before_replacement)
        assert eng.main(["--backfill-i18n"]) == 1
    assert starts and app.store.read_bytes() == original
    assert set(app.data.iterdir()) == known_files
    assert eng.main(["--backfill-i18n"]) == 0
    assert set(read_json(app.store)["papers"]) == {"33", "34"}


def test_sidecar_writes_one_field_per_line_and_round_trips_legacy_json(workspace):
    app = workspace
    paper = archived_paper("36")
    store = eng.PaperI18nStore(app.store)
    _, requests = store.prepare(paper)
    values = json.loads(translated_response(requests))["translations"]
    store.record_success(paper, requests, values)
    store.record_failure(archived_paper("37"), DAY, "backfill", 3, "模型输出不是完整 JSON")
    expected = {"papers": store.papers, "failures": store.failures}
    app.store.write_text(json.dumps(expected, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    before = app.store.read_bytes(), app.store.stat().st_mtime_ns
    existing = eng.PaperI18nStore(app.store)
    existing.save()
    assert (app.store.read_bytes(), app.store.stat().st_mtime_ns) == before
    store.save()

    raw = app.store.read_text(encoding="utf-8")
    assert len(raw.splitlines()) > len(store.papers)
    assert raw == json.dumps(expected, ensure_ascii=False, indent=1)
    recovered = eng.PaperI18nStore(app.store)
    assert recovered.papers == expected["papers"] and recovered.failures == expected["failures"]
    print(f"SIDECAR {len(raw.splitlines())} lines; {len(recovered.papers)} complete; "
          f"{len(recovered.failures)} failed; round-trip matches")


def test_changed_source_needs_new_translation_and_sidecar_rolls_with_the_window(workspace):
    app = workspace
    app.cold("2026-08-01", [archived_paper("41", day="2026-08-01")])
    assert eng.main(["--backfill-i18n"]) == 0
    paper = archived_paper("42")
    path = app.cold("2026-11-29", [paper])
    assert eng.main(["--backfill-i18n"]) == 0
    assert set(read_json(app.store)["papers"]) == {"42"}
    paper["abstract_en"] = "Revised English abstract."
    write_json(path, {"briefing_date": "2026-11-29", "papers": [paper]})
    # T1203（主控改检查，2026-12-07，PI 令废除「不全不出」）：旧断言钉「源变了而缺译＝再生拒写」。
    # 新规矩：缺段空着也照写——但失效的旧译不许带进产出（摘要一变整套派生译文失效，先空着待补）。
    assert eng.main(["--regenerate-i18n"]) == 0
    assert app.home()["first_detail"]["abstract_zh"] == ""
    llm = FakeLLM()
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 0
    # T1203-LITSCOPE（主控改检查，2026-12-03）：源摘要变动后失效的是全部派生翻译（中文摘要＋八段），
    # 旧断言只等 zh.abstract 一键（旧键集已过期）；仍只补缺项、补完可再生。
    assert len(llm.requests) == 1
    req = llm.requests[0]
    assert req["zh.abstract"] == "Revised English abstract."
    assert set(req) == {"zh.abstract", "zh.pico_p", "zh.pico_ic", "zh.results", "zh.authors_conclusion",
                        "en.pico_p", "en.pico_ic", "en.results", "en.authors_conclusion"}
    assert eng.main(["--regenerate-i18n"]) == 0
