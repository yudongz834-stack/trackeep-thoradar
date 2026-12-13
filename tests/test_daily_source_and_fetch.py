"""日报两处加固（2026-12-13 首次 DeepSeek Flash 日报实跑暴露）。

①没有英文题摘的来信、评论、社论：没有可译、可解读的来源，不进库也不发布。
  当天两篇无摘要件（一封 Letter、一篇评论）进了首页，中文标题、摘要、要点全空。
②NCBI 应答读到半截（http.client.IncompleteRead）按链路抖动重试，重试耗尽转 CollectionError
  交上游按「批失败」处理；此前这个异常不是 OSError，直接把整轮日报打崩，只靠工作流 5 分钟后重试一次救回。
"""

import http.client

import pytest

import thoradar_engine as eng
from engine import publication, transport
from engine.collection import CollectionError, Collector
from engine.i18n import source_is_english
from test_paper_i18n import DAY, archived_paper, read_json, source_article, workspace  # noqa: F401
from tools import identity_check, push_notify, subscribe_build, verify_daily_surfaces


# ---------- ① 进库与发布 ----------

def test_letter_without_abstract_never_enters_archive_or_home(workspace):
    app = workspace
    letter = source_article(
        "91", abstract_en="", title_en='Letter Re: "Outcomes of lung cancer surgery"',
        iso_abbr="J Clin Oncol", journal_title="Journal of Clinical Oncology",
    )
    # 自证样本确实命中「刊级豁免」顶刊，而不是被普通刊条件顺带拦掉
    matcher = eng.JournalMatcher(read_json(eng.JOURNALS_FILE))
    assert matcher.match(iso_abbr=letter["iso_abbr"], title=letter["journal_title"])["whitelist_exempt"] is True
    app.articles = [letter, source_article("92")]
    assert app.run_daily() == 0
    assert [p["pmid"] for p in read_json(app.archive / f"{DAY}.json")["papers"]] == ["92"]
    assert [p["id"] for p in app.home()["papers"]] == ["92"]
    root = app.data.parent
    assert subscribe_build.main(["--root", str(root)]) == 0
    assert verify_daily_surfaces.verify(root, require_html=True)["index_counts"]["1d"] == 1


def test_letter_with_abstract_is_still_admitted(workspace):
    """阳性对照：同一豁免刊、同一封来信只要带英文摘要，照常进库（上一条拒绝的原因是缺摘要，不是标题或刊名）。"""
    app = workspace
    letter = source_article(
        "91", title_en='Letter Re: "Outcomes of lung cancer surgery"',
        iso_abbr="J Clin Oncol", journal_title="Journal of Clinical Oncology",
    )
    matcher = eng.JournalMatcher(read_json(eng.JOURNALS_FILE))
    assert matcher.match(iso_abbr=letter["iso_abbr"], title=letter["journal_title"])["whitelist_exempt"] is True
    app.articles = [letter]
    assert app.run_daily() == 0
    assert [p["pmid"] for p in read_json(app.archive / f"{DAY}.json")["papers"]] == ["91"]


def test_zero_intake_day_keeps_today_anchor_and_push_reports_real_pool(workspace):
    """当天全被无摘要规则挡下（真正零入库）时：锚定日仍是今天，不把昨天文章拉进 1d，推送日期和 90 天池总数都正确。"""
    app = workspace
    app.cold("2026-11-29", [archived_paper("81", "2026-11-29"), archived_paper("82", "2026-11-29")])
    letter = source_article(
        "91", abstract_en="", title_en='Letter Re: "Lung cancer"',
        iso_abbr="J Clin Oncol", journal_title="Journal of Clinical Oncology",
    )
    app.articles = [letter]
    assert app.run_daily() == 0
    assert read_json(app.archive / f"{DAY}.json")["papers"] == []
    boot = app.home()
    assert boot["briefing_date"] == DAY
    assert boot["papers"] == []
    assert boot["first_detail"] == {}
    assert boot["manifest"]["anchor_date"] == DAY
    assert boot["manifest"]["total_papers"] == 2
    assert boot["manifest"]["index_shards"]["1d"]["count"] == 0
    assert boot["manifest"]["index_shards"]["7d"]["count"] == 2
    root = app.data.parent
    assert subscribe_build.main(["--root", str(root)]) == 0
    receipt = verify_daily_surfaces.verify(root, expect_day=DAY, require_html=True)
    assert receipt["day"] == DAY and receipt["index_counts"]["1d"] == 0 and receipt["total_papers"] == 2
    title, body = push_notify.compose_feishu(subscribe_build.load_v2(root, 1))
    assert DAY in title
    assert "今日新收 0 篇（90 天池共 2 篇）" in body
    assert "今日暂无新收录。" in body
    assert "Lung cancer study 81" not in body


def test_archived_paper_without_english_abstract_is_not_published(workspace):
    """已经躺在日档里的无摘要件（2026-12-13 的两篇）不改日档，发布时剔除；发布前检查与首页同一口径。"""
    app = workspace
    app.cold("2026-11-29", [archived_paper("93"), archived_paper("94", abstract_en="")])
    assert eng.main(["--regenerate-i18n"]) == 0
    assert [p["id"] for p in app.home()["papers"]] == ["93"]
    assert [p["pmid"] for p in read_json(app.archive / "2026-11-29.json")["papers"]] == ["93", "94"]
    root = app.data.parent
    assert subscribe_build.main(["--root", str(root)]) == 0
    assert verify_daily_surfaces.verify(root, require_html=True)["index_counts"]["1d"] == 1
    daily = read_json(root / "api/v1/daily.json")
    assert [p["pmid"] for p in daily["papers"]] == ["93"]


def test_backfill_translation_skips_sources_that_cannot_be_translated(workspace, capsys):
    """补翻不再把无摘要件算成「失败」、天天报「未收口」。"""
    app = workspace
    app.cold("2026-11-29", [archived_paper("95"), archived_paper("96", abstract_en="")])
    assert eng.main(["--backfill-i18n"]) == 0
    assert "本轮补齐 1 篇，剩余 0 篇，失败 0 篇" in capsys.readouterr().out
    assert list(read_json(app.store)["papers"]) == ["95"]


@pytest.mark.parametrize("paper, expected", [
    ({"title_en": "Lung cancer surgery outcomes", "abstract_en": "We compared two procedures."}, True),
    ({"title_en": "Lung cancer surgery outcomes", "abstract_en": ""}, False),      # 2026-12-13 的两篇
    ({"title_en": "Lung cancer surgery outcomes"}, False),
    ({"title_en": "Ergebnisse der Lungenkrebschirurgie", "abstract_en": "Wir verglichen zwei Verfahren.",
      "languages": ["ger"]}, False),                                              # 非英文刊种
])
def test_source_is_english_needs_english_title_and_abstract(paper, expected):
    assert source_is_english(paper) is expected


def test_official_publications_exclude_paper_without_english_abstract():
    kept, dropped = archived_paper("97"), archived_paper("98", abstract_en="")
    assert [p["pmid"] for p in publication.official_publications([kept, dropped])] == ["97"]
    assert publication.official_publications([]) == []


# ---------- ② NCBI 应答读到半截 ----------


class _Response:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _no_sleep(monkeypatch):
    monkeypatch.setattr(transport.time, "sleep", lambda seconds: None)


def test_truncated_response_counts_as_retryable():
    assert transport.retryable(http.client.IncompleteRead(b"<PubmedArticleSet>", 200))
    assert transport.retryable(http.client.RemoteDisconnected("remote end closed connection"))


def test_truncated_ncbi_response_is_retried_and_then_succeeds(monkeypatch):
    collector = Collector()
    calls = []

    def urlopen(request, timeout):
        calls.append(request.full_url)
        if len(calls) == 1:
            raise http.client.IncompleteRead(b"<PubmedArticleSet>", 200)
        return _Response(b"complete")

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    _no_sleep(monkeypatch)
    assert collector._get("efetch", {"id": "1"}) == b"complete"
    assert len(calls) == 2 and collector.requests == 2


def test_truncated_ncbi_response_gives_up_as_collection_error_after_three_tries(monkeypatch):
    collector = Collector()

    def urlopen(request, timeout):
        raise http.client.IncompleteRead(b"")

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    _no_sleep(monkeypatch)
    with pytest.raises(CollectionError, match="efetch: IncompleteRead"):
        collector._get("efetch", {"id": "1"})
    assert collector.requests == 3


def test_efetch_batch_failure_is_logged_and_skipped_instead_of_crushing_the_run(monkeypatch, capsys):
    collector = Collector()
    monkeypatch.setattr(collector, "_get", lambda *_: (_ for _ in ()).throw(
        CollectionError("PubMed efetch: IncompleteRead")))
    assert collector.efetch_articles(["1", "2"]) == []
    assert "EFetch 批失败 篇数=2（CollectionError）" in capsys.readouterr().out


def test_identity_check_retries_incomplete_read(monkeypatch):
    client = identity_check.NcbiClient()
    monkeypatch.setattr(client, "_throttle", lambda: None)
    monkeypatch.setattr(identity_check.time, "sleep", lambda _: None)
    calls = []

    def urlopen_once_then_ok(req, timeout):
        calls.append(req.full_url)
        if len(calls) == 1:
            raise http.client.IncompleteRead(b"<e>", 10)
        return _Response(b"ok")

    monkeypatch.setattr("urllib.request.urlopen", urlopen_once_then_ok)
    assert client._get("https://example.invalid/esearch") == b"ok"
    assert len(calls) == 2

    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout: (_ for _ in ()).throw(
        http.client.IncompleteRead(b"")))
    with pytest.raises(identity_check.NcbiUnavailable):
        client._get("https://example.invalid/efetch")
