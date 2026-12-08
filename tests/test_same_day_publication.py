"""Offline coverage of same-day archive growth and the publication write gate."""

import hashlib
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import pytest

import thoradar_engine as eng
from test_paper_i18n import (
    DAY,
    FakeLLM,
    archived_paper,
    no_network,
    read_json,
    source_article,
    status,
    translated_response,
    workspace,
    write_json,
)
from tools.subscribe_build import build_daily_api


MESH_ARGS = ("--mesh-backstop", "90")
OLD_IDS = {str(n) for n in range(100_000, 100_200)}
BATCH_IDS = {str(n) for n in range(100_168, 100_216)}


class ScoringLLM(FakeLLM):
    def __init__(self, scores, respond=translated_response):
        super().__init__(respond)
        self.scores = scores

    def chat(self, system, user, max_tokens, **kwargs):
        if system == eng.SCORE_SYSTEM:
            pmid = user.splitlines()[0].split()[-1]
            return json.dumps({"title_zh": "新版文献标题", "score_clinical": self.scores[pmid],
                               "results": "新版研究结果", "study_type": "真实世界研究"})
        return super().chat(system, user, max_tokens, **kwargs)


def pmids(rows):
    return [row["pmid"] for row in rows]


def ranked_pmids(rows):
    return pmids(sorted(rows, key=lambda row: (-row["score_total"], int(row["pmid"]))))


def curated_pmids(rows):
    return {row["pmid"] for row in rows if row.get("curated")}


def briefing(app, day=DAY):
    return app.data / f"daily_briefing_{day}.md"


def today_radar(app, day=DAY):
    return [row for row in read_json(app.radar)["papers"] if row["briefing_date"] == day]


def assert_public_day(app, day, expected):
    home = app.home()
    radar = read_json(app.radar)
    api = build_daily_api(radar)
    assert home["briefing_date"] == radar["anchor_date"] == api["date"] == day
    assert pmids(home["papers"]) == pmids(today_radar(app, day)) == pmids(api["papers"]) == expected
    assert home["funnel"]["final"] == api["count"] == len(expected)
    report = briefing(app, day).read_text(encoding="utf-8")
    assert day in report.splitlines()[0]
    assert re.findall(r"(?m)^## .*\(https://pubmed\.ncbi\.nlm\.nih\.gov/([0-9]+)/\)", report) == expected


def protected_outputs(app):
    return [app.index, app.radar, app.status, app.store, briefing(app),
            app.archive / f"{DAY}.json", app.archive / f"{DAY}-mesh.json",
            app.data / "mesh_backstop_report.json", app.data / "seen_pmids.json",
            app.data / "seen_dois.json"]


def file_hashes(paths):
    return {path: hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
            for path in paths}


def allow_rescoring(app, ids):
    ledger = app.data / "seen_pmids.json"
    seen = read_json(ledger)
    write_json(ledger, {pmid: day for pmid, day in seen.items() if pmid not in ids})


@pytest.fixture
def edition_batches(workspace):
    app = workspace
    old = [archived_paper(pmid, DAY, title_en=f"First lung cancer study {pmid}",
                          results="旧版研究结果", doi=f"10.1/first{pmid}",
                          score_total=int(pmid) % 17, first_edition_only=True)
           for pmid in sorted(OLD_IDS, reverse=True)]
    cold = app.cold(DAY, old)
    store = eng.PaperI18nStore(app.store)
    for paper in old:
        _, requests = store.prepare(paper)
        store.record_success(paper, requests, json.loads(translated_response(requests))["translations"])
    store.save()

    app.articles = [source_article(pmid, title_en=f"Revised lung cancer study {pmid}",
                                   abstract_en=f"Revised prospective lung cancer abstract {pmid}.")
                    for pmid in sorted(BATCH_IDS, reverse=True)]
    scores = {pmid: 18 + int(pmid) % 13 for pmid in BATCH_IDS}
    app.set_llm(ScoringLLM(scores))
    return app, cold, {paper["pmid"]: paper for paper in old}, scores


def test_rerun_keeps_all_old_pmids_and_takes_new_records_whole(edition_batches):
    app, cold, first, scores = edition_batches
    assert len(OLD_IDS & BATCH_IDS) == 32 and len(BATCH_IDS - OLD_IDS) == 16
    assert app.run_daily() == 0

    archive = read_json(cold)
    rows = archive["papers"]
    by_pmid = {row["pmid"]: row for row in rows}
    assert archive["funnel"]["final"] == len(rows) == len(by_pmid) == 216
    assert set(by_pmid) == OLD_IDS | BATCH_IDS
    assert set(by_pmid) - OLD_IDS == BATCH_IDS - OLD_IDS
    for pmid in OLD_IDS - BATCH_IDS:
        assert all(by_pmid[pmid][field] == value for field, value in first[pmid].items())
    for article in app.articles:
        pmid = article["pmid"]
        row = by_pmid[pmid]
        assert (row["title_en"], row["abstract_en"], row["doi"]) == (
            article["title_en"], article["abstract_en"], article["doi"])
        assert row["score_total"] == scores[pmid]
        assert row["results"] == "新版研究结果"
        assert "first_edition_only" not in row
    ordering = ranked_pmids(rows)
    assert pmids(rows) == ordering
    assert_public_day(app, DAY, ordering)
    assert set(read_json(app.data / "seen_pmids.json")) == BATCH_IDS

    third = source_article("100216", title_en="Third lung cancer study 100216")
    app.articles = [third]
    app.set_llm(ScoringLLM({third["pmid"]: 35}))
    for _ in range(2):
        assert app.run_daily() == 0
        rows = read_json(cold)["papers"]
        assert pmids(rows) == [third["pmid"], *ordering]
        assert_public_day(app, DAY, [third["pmid"], *ordering])
        allow_rescoring(app, {third["pmid"]})


@pytest.mark.parametrize(("candidate_shape", "counts"), [
    ("replace-archive", "old=200 batch=48 candidate=48 missing_old=168 missing_batch=0"),
    ("same-count", "old=200 batch=48 candidate=216 missing_old=1 missing_batch=0"),
    ("missing-batch", "old=200 batch=48 candidate=215 missing_old=0 missing_batch=1"),
], ids=["replace-archive", "same-count", "missing-batch"])
def test_regressed_candidate_is_rejected_before_publication(edition_batches, monkeypatch, capsys,
                                                            candidate_shape, counts):
    app, _, _, _ = edition_batches
    briefing(app).write_bytes(b"Prior published Markdown\n")
    write_json(app.status, {"papers": {}})
    write_json(app.data / "seen_pmids.json", {"999": DAY})
    write_json(app.data / "seen_dois.json", {"10.1/old": {"pmid": "999", "date": DAY}})
    before = file_hashes(protected_outputs(app))
    attempts = []
    merge = eng._merge_daily_papers
    atomic_write = eng.atomic_write_text
    save_status = eng.save_status_db
    save_store = eng.PaperI18nStore.save

    def regress(old, incoming):
        if candidate_shape == "replace-archive":
            return merge({}, incoming)
        rows = merge(old, incoming)
        if candidate_shape == "missing-batch":
            return [row for row in rows if row["pmid"] != "100215"]
        return [dict(row, pmid="999999", url="https://pubmed.ncbi.nlm.nih.gov/999999/")
                if row["pmid"] == "100000" else row for row in rows]

    def record_atomic_write(path, content):
        if path in before:
            attempts.append(path.name)
        return atomic_write(path, content)

    def record_status_save(db):
        attempts.append("status_db")
        return save_status(db)

    def record_store_save(store):
        attempts.append("i18n_store")
        return save_store(store)

    monkeypatch.setattr(eng, "_merge_daily_papers", regress)
    monkeypatch.setattr(eng, "atomic_write_text", record_atomic_write)
    monkeypatch.setattr(eng, "save_status_db", record_status_save)
    monkeypatch.setattr(eng.PaperI18nStore, "save", record_store_save)
    assert app.run_daily() == 1
    assert attempts == []
    assert file_hashes(before) == before
    logs = capsys.readouterr().out
    assert "【同日合并拒绝】" in logs
    for count in counts.split():
        assert count in logs


@pytest.mark.parametrize("bad_archive", ["broken-json", "top-date", "row-date", "empty-pmid", "duplicate-pmid"])
def test_bad_old_archive_is_rejected_before_publication(workspace, bad_archive):
    app = workspace
    paper = archived_paper("14", DAY)
    cold = app.cold(DAY, [paper])
    record = read_json(cold)
    if bad_archive == "broken-json":
        cold.write_bytes(b'{"papers": [')
    elif bad_archive == "top-date":
        write_json(cold, dict(record, briefing_date="2026-11-29"))
    elif bad_archive == "row-date":
        write_json(cold, dict(record, papers=[dict(paper, briefing_date="2026-11-29")]))
    elif bad_archive == "empty-pmid":
        write_json(cold, dict(record, papers=[dict(paper, pmid=" ")]))
    else:
        write_json(cold, dict(record, papers=[paper, dict(paper, pmid=" 14 ")]))
    before = file_hashes(protected_outputs(app))
    app.articles = [source_article("15")]
    assert app.run_daily() == 1
    assert file_hashes(before) == before


def test_unreadable_archive_directory_is_not_an_empty_archive(workspace, monkeypatch):
    app = workspace
    app.cold(DAY, [archived_paper("14", DAY)])
    before = file_hashes(protected_outputs(app))
    path_type = type(app.archive)
    iterdir = path_type.iterdir

    def refuse_archive(path):
        if path == app.archive:
            raise PermissionError("simulated archive directory access failure")
        return iterdir(path)

    monkeypatch.setattr(path_type, "iterdir", refuse_archive)
    app.articles = [source_article("15")]
    assert app.run_daily() == 1
    assert file_hashes(before) == before


def test_same_day_rerun_keeps_archive_opened_through_a_case_alias(workspace):
    app = workspace
    case_alias = app.archive / f"{DAY}.JSON"
    cold = app.archive / f"{DAY}.json"
    write_json(case_alias, {"briefing_date": DAY, "funnel": {}, "papers": [archived_paper("14", DAY)]})
    if not cold.is_file():
        pytest.skip("case variants are separate files on this filesystem")

    app.articles = [source_article("15")]
    assert app.run_daily() == 0
    rows = read_json(cold)["papers"]
    assert set(pmids(rows)) == {"14", "15"}
    assert sum(path.name.casefold() == cold.name for path in app.archive.iterdir()) == 1
    assert_public_day(app, DAY, ranked_pmids(rows))


@pytest.mark.parametrize("papers", [None, [None], [{}], [{"pmid": True, "briefing_date": DAY}],
                                    [{"pmid": "not-numeric", "briefing_date": DAY}],
                                    [{"pmid": "15", "briefing_date": "2026-11-29"}]])
def test_strict_pmid_index_rejects_bad_rows(papers):
    with pytest.raises(ValueError):
        eng.strict_pmid_index(papers, DAY)


def test_strict_pmid_index_normalizes_keys_without_editing_records():
    paper = archived_paper(14, DAY)
    copy = dict(paper)
    assert eng.strict_pmid_index([paper], DAY) == {"14": copy}
    assert paper == copy
    with pytest.raises(ValueError):
        eng.strict_pmid_index([paper, dict(paper, pmid=" 14 ")], DAY)


def test_same_day_union_respects_source_priority_and_row_dates():
    primary = archived_paper("14", DAY, title_en="Daily paper")
    backstop = archived_paper("15", DAY)
    legacy = archived_paper("16", DAY)
    records = {
        f"{DAY}-mesh.json": {"briefing_date": DAY, "papers": [dict(primary, title_en="Backstop copy"), backstop]},
        "2026-11-29.json": {"briefing_date": "2026-11-29", "papers": [legacy, archived_paper("17")]},
        f"{DAY}.json": {"briefing_date": DAY, "papers": [primary]},
    }
    before = json.dumps(records)
    assert eng.same_day_union(records, DAY) == {"14": primary, "15": backstop, "16": legacy}
    assert json.dumps(records) == before
    records[f"{DAY}.json"]["papers"].append(dict(primary, pmid=" 14 "))
    with pytest.raises(ValueError):
        eng.same_day_union(records, DAY)


def test_initial_empty_run_and_later_empty_day_keep_valid_publication(workspace):
    app = workspace
    app.index.write_text(f"<script>\n{eng.DATA_START}\nconst SITE_DATA = {{\"papers\":[]}};\n"
                         f"{eng.DATA_END}\n</script>", encoding="utf-8")
    assert app.run_daily() == 0
    cold = app.archive / f"{DAY}.json"
    assert read_json(cold)["papers"] == app.home()["papers"] == []
    assert "今日无新增文献" in briefing(app).read_text(encoding="utf-8")

    app.articles = [source_article("14")]
    assert app.run_daily() == 0
    before = file_hashes([cold, briefing(app)])
    app.current_date += timedelta(days=1)
    app.articles = []
    later = app.current_date.isoformat()
    assert app.run_daily() == 0
    assert read_json(app.archive / f"{later}.json")["papers"] == []
    assert "今日无新增文献" in briefing(app, later).read_text(encoding="utf-8")
    assert file_hashes(before) == before
    assert_public_day(app, DAY, ["14"])


def test_same_day_empty_run_uses_persisted_curation(workspace, monkeypatch):
    app = workspace
    eligible = archived_paper("14", DAY, tier="A", curated=False,
                             title_en="Randomized lung cancer trial 14")
    cold = app.cold(DAY, [eligible])
    before = file_hashes([cold])

    def unexpected_curation(_):
        pytest.fail("an empty rerun must use the persisted curation")

    monkeypatch.setattr(eng, "apply_curation", unexpected_curation)
    assert app.run_daily() == 0
    assert file_hashes(before) == before
    assert_public_day(app, DAY, ["14"])
    assert curated_pmids(app.home()["papers"]) == curated_pmids(today_radar(app)) == set()


def test_rerun_reuses_only_translations_with_the_same_source_hash(workspace):
    app = workspace
    articles = [source_article("14"), source_article("15")]

    def response_with(abstract):
        def respond(requests):
            response = json.loads(translated_response(requests))
            if "zh.abstract" in requests:
                response["translations"]["zh.abstract"] = abstract
            return json.dumps(response)
        return respond

    app.articles = articles
    app.set_llm(FakeLLM(response_with("首轮完整中文摘要")))
    assert app.run_daily() == 0
    original = read_json(app.store)["papers"]
    allow_rescoring(app, {"14", "15"})
    app.articles = [articles[0], dict(articles[1], abstract_en="Revised lung cancer abstract 15.")]
    llm = FakeLLM(response_with("复跑完整中文摘要"))
    app.set_llm(llm)
    assert app.run_daily() == 0
    assert len(llm.requests) == 1
    assert llm.requests[0]["zh.abstract"] == app.articles[1]["abstract_en"]
    rows = {row["pmid"]: row for row in app.home()["papers"]}
    assert rows["14"]["i18n"]["zh"]["abstract"] == "首轮完整中文摘要"
    assert rows["15"]["i18n"]["zh"]["abstract"] == "复跑完整中文摘要"
    saved = read_json(app.store)["papers"]
    assert saved["14"] == original["14"]
    assert saved["15"]["fields"]["zh.abstract"]["source_sha256"] == hashlib.sha256(
        app.articles[1]["abstract_en"].encode()).hexdigest()


@pytest.mark.parametrize("first_mesh", [False, True], ids=["daily-then-mesh", "mesh-then-daily"])
def test_daily_and_mesh_share_one_publication_day(workspace, first_mesh):
    app = workspace
    daily = [source_article("9", title_en="Daily lung cancer study 9"), source_article("11")]
    mesh = [source_article("9", title_en="MeSH lung cancer study 9"), source_article("12")]
    runs = [(daily, ()), (mesh, MESH_ARGS)]
    if first_mesh:
        runs.reverse()
    for articles, args in runs:
        app.articles = articles
        assert app.run_daily(*args) == 0
        allow_rescoring(app, {"9"})

    assert_public_day(app, DAY, ["9", "11", "12"])
    assert app.home()["papers"][0]["title_en"] == daily[0]["title_en"]
    assert today_radar(app)[0]["title_en"] == daily[0]["title_en"]
    assert app.home()["funnel"]["toc_fetched"] == 2
    normal, backstop = (read_json(app.archive / name) for name in (f"{DAY}.json", f"{DAY}-mesh.json"))
    assert pmids(normal["papers"]) == ["9", "11"]
    assert pmids(backstop["papers"]) == ["9", "12"]
    assert backstop["papers"][0]["title_en"] == mesh[0]["title_en"]
    assert read_json(app.data / "mesh_backstop_report.json")["final"] == 2


@pytest.mark.parametrize("empty_daily", [False, True], ids=["mesh-only", "empty-daily"])
def test_mesh_can_publish_without_nonempty_normal_archive(workspace, empty_daily):
    app = workspace
    if empty_daily:
        app.cold(DAY, [])
    app.articles = [source_article("17")]
    assert app.run_daily(*MESH_ARGS) == 0
    assert_public_day(app, DAY, ["17"])
    assert app.home()["funnel"]["query_fetched"] == 1
    cold = app.archive / f"{DAY}-mesh.json"
    before = file_hashes([cold])
    app.articles = []
    assert app.run_daily() == 0
    assert file_hashes(before) == before
    assert_public_day(app, DAY, ["17"])


def test_second_mesh_run_merges_its_archive_and_counts_only_the_batch(workspace):
    app = workspace
    app.articles = [source_article("21"), source_article("22")]
    assert app.run_daily(*MESH_ARGS) == 0
    allow_rescoring(app, {"22"})
    replacement = source_article("22", title_en="Revised lung cancer study 22")
    app.articles = [replacement, source_article("23")]
    assert app.run_daily(*MESH_ARGS) == 0
    assert_public_day(app, DAY, ["21", "22", "23"])
    archive = read_json(app.archive / f"{DAY}-mesh.json")
    assert archive["funnel"]["final"] == 3
    assert pmids(archive["papers"]) == ["21", "22", "23"]
    assert archive["papers"][1]["title_en"] == replacement["title_en"]
    assert read_json(app.data / "mesh_backstop_report.json")["final"] == 2


def test_cross_batch_curation_runs_once_and_persists_source_winners(workspace, monkeypatch):
    app = workspace
    cfg = read_json(app.config)
    cfg["journals"][0]["tier"] = "A"
    write_json(app.config, cfg)
    monkeypatch.setenv("CURATED_PER_JOURNAL_CAP", "2")
    apply_curation = eng.apply_curation
    calls = []

    def record_curation(rows):
        calls.append(pmids(rows))
        return apply_curation(rows)

    monkeypatch.setattr(eng, "apply_curation", record_curation)
    app.set_llm(ScoringLLM({"21": 10, "22": 20}))
    app.articles = [source_article(pmid, title_en=f"Randomized lung cancer study {pmid}")
                    for pmid in ("21", "22")]
    assert app.run_daily(*MESH_ARGS) == 0
    mesh = app.archive / f"{DAY}-mesh.json"
    original_mesh = read_json(mesh)["papers"]
    assert curated_pmids(original_mesh) == {"21", "22"}

    allow_rescoring(app, {"21"})
    db = read_json(app.status)
    db["papers"]["21"].update(status("retracted"), last_checked=datetime.now().strftime("%Y-%m-%d %H:%M"))
    write_json(app.status, db)
    app.set_llm(ScoringLLM({"21": 33, "23": 28, "24": 35}))
    app.articles = [source_article(pmid, title_en=f"Revised randomized lung cancer study {pmid}")
                    for pmid in ("21", "23", "24")]
    assert app.run_daily() == 0
    assert calls == [["22", "21"], ["24", "21", "23", "22"]]

    expected = {"23", "24"}
    home = app.home()
    assert home["funnel"]["curated"] == len(expected)
    assert home["papers"][1]["pmid"] == "21" and home["papers"][1]["status"]["kind"] == "retracted"
    for rows in (home["papers"], today_radar(app), build_daily_api(read_json(app.radar))["papers"]):
        assert curated_pmids(rows) == expected
    saved_mesh = read_json(mesh)
    saved_daily = read_json(app.archive / f"{DAY}.json")
    assert saved_mesh["funnel"]["curated"] == 0
    assert saved_daily["funnel"]["curated"] == 2
    assert curated_pmids(saved_mesh["papers"]) == set()
    assert curated_pmids(saved_daily["papers"]) == expected
    fields = "pmid", "title_en", "abstract_en", "score_total", "status"
    assert [[row[key] for key in fields] for row in saved_mesh["papers"]] == [
        [row[key] for key in fields] for row in original_mesh]


def test_historical_source_curation_survives_empty_rerun_and_regeneration(workspace, monkeypatch):
    app = workspace
    legacy = app.archive / f"{DAY}-home.json"
    historical = archived_paper("14", DAY, tier="A", curated=False,
                                title_en="Randomized lung cancer trial 14")
    write_json(legacy, {"briefing_date": DAY, "papers": [historical]})
    app.articles = [source_article("15")]

    class FixedTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 30, 12, tzinfo=tz)

    monkeypatch.setattr(eng, "datetime", FixedTime)
    legacy_before = file_hashes([legacy])
    assert app.run_daily() == 0
    assert curated_pmids(app.home()["papers"]) == curated_pmids(today_radar(app)) == {"14"}
    assert file_hashes([legacy]) == legacy_before

    app.articles = []
    unchanged = file_hashes([app.archive / f"{DAY}.json", legacy])
    assert app.run_daily() == 0
    assert curated_pmids(app.home()["papers"]) == curated_pmids(today_radar(app)) == {"14"}
    assert file_hashes(unchanged) == unchanged

    html = app.index.read_bytes()
    app.radar.write_bytes(b"{}")
    assert eng.main(["--regenerate-i18n", "--briefing-date", DAY]) == 0
    assert curated_pmids(app.home()["papers"]) == curated_pmids(today_radar(app)) == {"14"}
    assert app.index.read_bytes() == html
    assert file_hashes(unchanged) == unchanged


@pytest.mark.parametrize("pin", [False, True], ids=["infer-day", "pin-day"])
def test_offline_regeneration_uses_row_dates_and_writes_only_home_and_radar(workspace, monkeypatch, pin):
    app = workspace
    recent = archived_paper("13", DAY, curated=True, title_en="Daily lung cancer study 13")
    retained = archived_paper("14", DAY, curated=True)
    normal = app.cold(DAY, [recent, retained])
    write_json(normal, dict(read_json(normal), funnel={"fetched": 42, "final": 61, "curated": 61}))
    mesh = app.archive / f"{DAY}-mesh.json"
    write_json(mesh, {"briefing_date": DAY, "funnel": {"fetched": 99},
                      "papers": [archived_paper("15", DAY), dict(recent, title_en="Mesh duplicate")]})
    legacy = app.archive / f"{DAY}-home.json"
    write_json(legacy, {"briefing_date": DAY, "funnel": {},
                        "papers": [archived_paper("16", DAY), dict(recent, title_en="Legacy duplicate")]})
    drift = app.cold("2026-12-04", [archived_paper("17", "2026-11-29"),
                                    archived_paper("13", "2026-11-29", title_en="Older duplicate")])
    empty = app.cold("2026-12-05", [])
    boundary = (date.fromisoformat(DAY) - timedelta(days=89)).isoformat()
    outside = (date.fromisoformat(DAY) - timedelta(days=90)).isoformat()
    included = app.cold(boundary, [archived_paper("18", boundary)])
    excluded = app.cold(outside, [archived_paper("19", outside)])
    write_json(app.store, {"papers": {"19": {"briefing_date": outside, "fields": {}}}, "failures": {}})
    write_json(app.status, {"papers": {"13": status("retracted")}})
    api = app.index.parent / "api" / "v1" / "daily.json"
    api.parent.mkdir(parents=True)
    rss = app.index.parent / "feed.xml"
    for path in (api, rss, briefing(app)):
        path.write_bytes(b"Existing published file\n")
    untouched = file_hashes([normal, mesh, legacy, drift, empty, included, excluded,
                             app.store, app.status, api, rss, briefing(app)])

    def unexpected_model():
        pytest.fail("offline regeneration must not open a model client")

    monkeypatch.setattr(eng, "LLMClient", unexpected_model)
    args = ["--regenerate-i18n"] + (["--briefing-date", DAY] if pin else [])
    assert eng.main(args) == 0
    assert file_hashes(untouched) == untouched
    home = app.home()
    radar = read_json(app.radar)
    assert home["briefing_date"] == radar["anchor_date"] == DAY
    assert pmids(home["papers"]) == pmids(today_radar(app)) == ["13", "14", "15", "16"]
    assert home["funnel"]["fetched"] == 42
    assert home["funnel"]["final"] == 4 and home["funnel"]["curated"] == 1
    by_pmid = {row["pmid"]: row for row in radar["papers"]}
    assert set(by_pmid) == {"13", "14", "15", "16", "17", "18"}
    assert by_pmid["13"]["title_en"] == recent["title_en"]
    assert by_pmid["17"]["briefing_date"] == "2026-11-29"
    assert by_pmid["18"]["briefing_date"] == boundary
    assert curated_pmids(home["papers"]) == curated_pmids(today_radar(app)) == {"14"}


@pytest.mark.parametrize("args", [["--briefing-date", DAY],
                                  ["--regenerate-i18n", "--briefing-date", "20261130"],
                                  ["--regenerate-i18n", "--briefing-date", "2026-02-30"],
                                  ["--regenerate-i18n", "--briefing-date", DAY, "--backfill-i18n"]])
def test_bad_briefing_date_arguments_exit_two(workspace, args):
    before = file_hashes(protected_outputs(workspace))
    with pytest.raises(SystemExit) as error:
        eng.main(args)
    assert error.value.code == 2
    assert file_hashes(before) == before


@pytest.mark.parametrize("day", ["2026-11-29", "2026-12-01", "2026-12-02"],
                         ids=["superseded", "empty", "missing"])
def test_explicit_day_must_be_latest_nonempty_archive(workspace, day):
    app = workspace
    app.cold("2026-11-29", [archived_paper("14")])
    app.cold(DAY, [archived_paper("15", DAY)])
    app.cold("2026-12-01", [])
    before = file_hashes(protected_outputs(app))
    assert eng.main(["--regenerate-i18n", "--briefing-date", day]) == 1
    assert file_hashes(before) == before


@pytest.mark.parametrize("retry_batch", [True, False], ids=["repeat-batch", "empty-batch"])
def test_recovers_surfaces_from_archive_after_home_write_fails(edition_batches, monkeypatch, retry_batch):
    app, cold, _, _ = edition_batches
    previous_home = app.index.read_bytes()
    atomic_write = eng.atomic_write_text

    def fail_home(path, content):
        if path == app.index:
            assert len(read_json(cold)["papers"]) == 216
            raise OSError("simulated home replacement failure")
        return atomic_write(path, content)

    with monkeypatch.context() as patch:
        patch.setattr(eng, "atomic_write_text", fail_home)
        assert app.run_daily() == 1
    assert app.index.read_bytes() == previous_home
    assert set(pmids(read_json(cold)["papers"])) == OLD_IDS | BATCH_IDS
    if not retry_batch:
        app.articles = []
    before = file_hashes([cold])
    assert app.run_daily() == 0
    if not retry_batch:
        assert file_hashes(before) == before
    rows = read_json(cold)["papers"]
    expected = ranked_pmids(rows)
    assert len(expected) == 216 and set(expected) == OLD_IDS | BATCH_IDS
    assert_public_day(app, DAY, expected)


def test_overlapping_engine_entries_leave_outputs_to_first_writer(workspace, monkeypatch):
    app = workspace
    app.articles = [source_article("14")]
    entered, release = threading.Event(), threading.Event()
    load_status = eng.load_status_db

    def pause_first_writer(*, strict=False):
        entered.set()
        assert release.wait(5)
        return load_status(strict=strict)

    monkeypatch.setattr(eng, "load_status_db", pause_first_writer)
    before = file_hashes(protected_outputs(app))
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(app.run_daily)
        try:
            assert entered.wait(5)
            assert eng.main(["--regenerate-i18n"]) == 1
            assert file_hashes(before) == before
        finally:
            release.set()
        assert first.result(timeout=5) == 0
    assert_public_day(app, DAY, ["14"])
