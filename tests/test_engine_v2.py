import io
import json
from threading import Barrier
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

import thoradar_engine as engine
from engine import model, review, transport
from engine.collection import Collector
from test_paper_i18n import DAY, FakeLLM, archived_paper, no_network, read_json, source_article, status, workspace


def test_grouped_discovery_official_journals_and_windows(monkeypatch):
    collector = Collector()
    calls = []

    def search(days, *, query):
        calls.append((days, query))
        return ["1"]

    monkeypatch.setattr(collector, "esearch_pmids", search)
    journals = [{"iso_abbr": f"Journal {i}", "pool": "official" if i < 103 else "extension"}
                for i in range(208)]
    checkpoint = {"Journal 102": "2026-11-20"}
    groups, skipped = collector.fetch_journal_toc(
        journals, 3, ckpt=checkpoint, today_iso=DAY, suspended={"Journal 101": {}},
    )
    assert skipped == 1
    assert [(group.days, len(group.journals)) for group in groups] == [(3, 50), (3, 50), (3, 1), (12, 1)]
    assert sorted(query.count("[ta]") for _, query in calls) == [1, 1, 50, 50]
    assert sorted(query.count(" OR ") for _, query in calls) == [0, 0, 49, 49]
    assert checkpoint == {"Journal 102": "2026-11-20"}


def test_search_uses_first_page_without_count_probe_and_fetches_200(monkeypatch):
    collector = Collector()
    trace = []

    def get(endpoint, params):
        if endpoint == "esearch":
            start, length = params["retstart"], params["retmax"]
            trace.append((start, length))
            return json.dumps({"esearchresult": {"count": "503", "idlist": [
                str(i) for i in range(start, min(503, start + length))
            ]}}).encode()
        ids = params["id"].split(",")
        trace.append(len(ids))
        elem = "".join(f"<PubmedArticle><MedlineCitation><PMID>{pid}</PMID></MedlineCitation></PubmedArticle>"
                       for pid in ids)
        return f"<PubmedArticleSet>{elem}</PubmedArticleSet>".encode()

    monkeypatch.setattr(collector, "_get", get)
    ids = collector.esearch_pmids(3, query='"Journal"[ta]')
    assert len(ids) == 503
    assert trace == [(0, 500), (500, 3)]
    assert len(collector.efetch_articles(ids)) == 503
    assert trace[2:] == [200, 200, 103]
    assert len(collector.efetch_articles(ids[:5])) == collector.cache_hits == 5


def test_broken_search_never_marks_group_complete(monkeypatch):
    collector = Collector()
    monkeypatch.setattr(collector, "_get", lambda *_: b'{"esearchresult":{"count":"100","idlist":[]}}')
    groups, _ = collector.fetch_journal_toc(
        [{"iso_abbr": "Test", "pool": "official"}], 3, ckpt={}, today_iso=DAY, suspended={},
    )
    assert groups[0].pmids is None


@pytest.mark.parametrize("rescue", [True, False])
def test_zero_parse_falls_back_or_fails(workspace, monkeypatch, rescue):
    from engine.collection import JournalGroup
    from dualsource import CircuitBreaker
    import epmc_adapter

    article = source_article("12")
    collector = engine.Collector()
    monkeypatch.setattr(collector, "fetch_journal_toc", lambda *a, **k: ([JournalGroup(3, ("Test",), ("12",))], 0))
    monkeypatch.setattr(collector, "efetch_articles", lambda pmids: [])
    breaker = CircuitBreaker(str(workspace.data / "test-circuit.json"))
    monkeypatch.setattr(engine.dualbridge, "load_breaker", lambda: breaker)
    fake_record = {"pmid": "12", "title": article["title_en"], "abstract": article["abstract_en"]}
    monkeypatch.setattr(epmc_adapter, "epmc_fetch_pmids", lambda *_: [fake_record] if rescue else [])
    monkeypatch.setattr(engine.dualbridge, "record_to_article", lambda rec: article)
    args = SimpleNamespace(mesh_backstop=0, days_back=3, min_final=0)
    if rescue:
        funnel = {}
        got, _, checkpoint, *_ = engine.collect_articles(collector, {"journals": []}, args, DAY, {}, funnel)
        assert got == [article] and funnel["dualsource_mode"] == "patch"
        assert checkpoint == {"Test": DAY}
    else:
        with pytest.raises(engine.CollectionError, match="零解析"):
            engine.collect_articles(collector, {"journals": []}, args, DAY, {}, {})


def test_prescreen_batches_really_run_concurrently_and_keep_scope():
    rendezvous = Barrier(3, timeout=2)
    batches = []

    class Screen:
        def chat(self, system, listing, **kwargs):
            assert system == review.LIBRARY_PRESCREEN_SYSTEM
            lines = listing.splitlines()
            batches.append(lines)
            rendezvous.wait()
            return json.dumps({"decisions": [
                {"i": i, "keep": True, "anchor": "breast cancer" if i == 0 else "lung cancer"}
                for i in range(len(lines))
            ]})

    articles = [source_article(str(i), abstract_en="A" * 300 + " OMIT-THIS-SUFFIX") for i in range(123)]
    result = review.llm_prescreen(Screen(), articles)
    assert sorted(map(len, batches)) == [23, 50, 50]
    assert all(line.endswith("A" * 300) for lines in batches for line in lines)
    assert [paper["pmid"] for paper in result] == [str(i) for i in range(123) if i not in (0, 50, 100)]


def test_nightly_one_request_keeps_exact_partial_text(workspace, capsys):
    mark = "  No values reported. !!! 123456.  "
    llm = FakeLLM(lambda requests: json.dumps({"translations": {"zh.abstract": mark, "en.results": "甲", "zh.results": "!"}}))
    workspace.set_llm(llm)
    workspace.articles = [source_article("230")]
    assert workspace.run_daily() == 0
    assert len(llm.reviews) == 1
    request, options = llm.reviews[0]
    assert options["attempts"] == 1 and len(request["translation_fields"]) == 10
    assert llm.requests == []
    stored = read_json(workspace.store)
    assert stored["failures"]["230"]["attempts"] == 1 and stored["failures"]["230"]["runs"] == 0
    assert stored["papers"]["230"]["fields"]["zh.abstract"]["text"] == mark
    boot = workspace.home()
    assert boot["papers"][0]["category"] == "lung_surg_periop"
    assert boot["papers"][0]["score_total"] == 40
    assert boot["papers"][0]["study_type_en"] == "Real-world study"
    assert boot["first_detail"]["results_en"] == "甲"
    assert boot["first_detail"]["results_zh"] == "!"
    assert boot["first_detail"]["conclusion_zh"] == ""
    paper = read_json(workspace.archive / f"{DAY}.json")["papers"][0]
    assert not ({"tuple_audit", "semantic_audit", "publish_state"} & paper.keys())
    lines = capsys.readouterr().out
    assert all(f"阶段 {name}" in lines for name in ("采集", "预筛", "精评双语", "产出"))
    assert "请求数=1 缓存命中数=0" in next(line for line in lines.splitlines() if "阶段 精评双语" in line)
    assert workspace.run_daily() == 0 and len(llm.reviews) == 1


@pytest.mark.parametrize("changes", [
    {"title_en": ""}, {"abstract_en": ""}, {"title_en": "非英文题名"}, {"abstract_en": "非英文摘要"},
    {"languages": ["fre"], "title_en": "Étude clinique pour le poumon"},
])
def test_invalid_english_source_has_zero_model_calls(workspace, changes):
    article = source_article("71", **changes)

    class NoCall:
        available = True

        def chat(self, *args, **kwargs):
            pytest.fail("Invalid source entered a model prompt")

    assert review.llm_prescreen(NoCall(), [article]) == []
    result = review.review_one(NoCall(), article, engine.JournalMatcher({}),
                               engine.PaperI18nStore(workspace.store), DAY)
    assert result[-1] == 0 and result[2] == {}


@pytest.mark.parametrize("kind, impact", [("retracted", True), ("concern", True), ("corrected", 1)])
def test_status_excludes_interpretation_from_request(workspace, kind, impact):
    workspace.articles = [source_article("19", status=status(kind, impact_known=impact))]
    workspace.status.write_text(json.dumps({"papers": {"19": status()}}), encoding="utf-8")
    llm = FakeLLM()
    workspace.set_llm(llm)
    assert workspace.run_daily() == 0
    assert llm.reviews[0][0]["translation_fields"] == ["zh.title", "zh.abstract"]
    assert workspace.home()["first_detail"]["paused"] is True


def test_daily_persists_a_fast_review_before_slow_review_finishes(workspace, monkeypatch):
    from threading import Event

    fast_saved = Event()
    workspace.articles = [source_article("51"), source_article("52")]
    real_save = engine.PaperI18nStore.save

    class OrderedLLM(FakeLLM):
        def chat(self, system, user, max_tokens, **kwargs):
            if system == review.REVIEW_SYSTEM and json.loads(user)["title"].endswith("51"):
                assert fast_saved.wait(5), "Second review must save before the first finishes"
                raise KeyboardInterrupt
            return super().chat(system, user, max_tokens, **kwargs)

    def save_progress(store):
        real_save(store)
        if "52" in store.papers:
            fast_saved.set()

    monkeypatch.setattr(engine.PaperI18nStore, "save", save_progress)
    workspace.set_llm(OrderedLLM())
    with pytest.raises(KeyboardInterrupt):
        workspace.run_daily()
    assert "draft" in read_json(workspace.store)["papers"]["52"]
    llm = FakeLLM()
    workspace.set_llm(llm)
    assert workspace.run_daily() == 0
    assert [call[0]["title"] for call in llm.reviews] == [workspace.articles[0]["title_en"]]
    assert workspace.home()["manifest"]["total_papers"] == 2


def test_retry_after_and_exponential_backoff_are_background_only(monkeypatch):
    llm = model.LLMClient()
    llm.key = "synthetic"
    llm.base = "https://stub.invalid"
    llm.protocol = "openai"
    llm.bucket = SimpleNamespace(acquire=lambda deadline: None)
    waits, calls = [], []
    monkeypatch.setattr(model.time, "sleep", waits.append)
    monkeypatch.setattr(transport.random, "uniform", lambda *_: 0.25)

    def reply(request, timeout):
        calls.append(timeout)
        if len(calls) < 3:
            headers = {"Retry-After": "7"} if len(calls) == 1 else {}
            raise HTTPError("https://stub.invalid", 429, "rate limited", headers, None)
        return io.BytesIO(b'{"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}')

    monkeypatch.setattr(model.urllib.request, "urlopen", reply)
    assert llm.chat("system", "user", require_complete=True) == "{}"
    assert waits == [7, 2.25] and llm.http_requests == 3
    waits.clear()
    calls.clear()
    with pytest.raises(model.LLMCallError, match="429"):
        llm.chat("system", "user", attempts=1)
    assert len(calls) == 1 and waits == []
