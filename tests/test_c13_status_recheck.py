"""C13：离线回查、状态分片和推送。真实归档只在内存中对账。"""

from copy import deepcopy
from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest

import thoradar_engine as eng
from engine import publication
from test_paper_i18n import archived_paper, no_network, read_json, source_article, status, workspace, write_json
from tools import push_notify as pn, subscribe_build, verify_daily_surfaces


def ago(days, minutes=0):
    return (datetime.now() - timedelta(days=days, minutes=minutes)).strftime("%Y-%m-%d %H:%M")


def healthy(pmids):
    return [{"pmid": pid, "status": status()} for pid in pmids]


def test_prune_only_inactive_and_preserve_notices(capsys):
    tracked = {str(i): dict(status(), last_checked=ago(1)) for i in range(10)}
    for pid, kind in enumerate(("retracted", "corrected", "concern")):
        tracked[str(pid)].update(kind=kind, notice_pmid="123", notice_ref="ref", note="notice", impact_known=False)
    expected = deepcopy(tracked)
    tracked.update({str(i): {"last_checked": ""} for i in range(10, 60)})
    collector = Mock()
    active = [archived_paper(pid) for pid in expected]
    db = {"papers": tracked}
    eng.recheck_stale_statuses(collector, db, active_papers=active)
    assert db["papers"] == expected
    collector.efetch_articles.assert_not_called()
    assert "公开=10 清理下架=50 补缺=0 到期=0" in capsys.readouterr().out
    eng.recheck_stale_statuses(collector, db, active_papers=[])
    assert db["papers"] == {}


def test_missing_first_keep_embedded_and_register_unknown(capsys):
    db = {"papers": {"9": dict(status(), last_checked=ago(30))}}
    active = [archived_paper("9", curated=True), archived_paper("3", status=None),
              archived_paper("2", status=status("corrected", "notice", False)),
              archived_paper("1", curated=True)]
    original = deepcopy(active)
    collector = Mock()
    collector.efetch_articles.return_value = healthy(["1"])
    eng.recheck_stale_statuses(collector, db, active_papers=active, max_batch=3)
    collector.efetch_articles.assert_called_once_with(["1", "2", "3"])
    assert active == original
    tracked = db["papers"]
    assert set(tracked) == {"1", "2", "3", "9"}
    assert tracked["1"]["last_checked"] and not tracked["1"]["stale"]
    assert active[2]["status"].items() <= tracked["2"].items()
    assert tracked["3"]["kind"] == "unknown"
    for pid in ("2", "3"):
        assert tracked[pid]["last_checked"] == "" and tracked[pid]["stale"] is True
    assert ("状态回查：公开=4 清理下架=0 补缺=3 到期=4 本轮复查=3 成功=1 失败=2 "
            "剩余到期=3 最久未查=30天") in capsys.readouterr().out


def test_priority_before_limit_and_following_round():
    same = ago(8)
    tracked = {pid: dict(status(), last_checked=same) for pid in "987654321"}
    tracked["1"]["last_checked"] = ago(8, 30)
    tracked["2"]["last_checked"] = ago(15)
    tracked["3"].update(last_checked=ago(1), stale=True, stale_since=ago(1))
    tracked["4"]["last_checked"] = ""
    tracked["5"]["last_checked"] = ago(1)
    scores = {"3": 1, "4": 2, "6": 10, "7": 99, "8": 99, "9": 98}
    active = [archived_paper(pid, score_total=scores.get(pid, 0), curated=pid in "56") for pid in tracked]
    db = {"papers": tracked}
    collector = Mock()
    collector.efetch_articles.side_effect = healthy
    eng.recheck_stale_statuses(collector, db, max_batch=6, active_papers=active)
    collector.efetch_articles.assert_called_once_with(["4", "3", "2", "1", "7", "8"])
    assert tracked["3"]["stale"] is False and "stale_since" not in tracked["3"]
    eng.recheck_stale_statuses(collector, db, active_papers=active)
    collector.efetch_articles.assert_called_with(["9", "6"])


def test_batch_exception_and_partial_response_never_clear_warnings(capsys):
    tracked = {str(i): dict(status(kind, "notice", False), last_checked=ago(9), notice_pmid="42")
               for i, kind in enumerate(("retracted", "corrected", "concern"), 1)}
    db = {"papers": tracked}
    original = deepcopy(tracked)
    collector = Mock()
    collector.efetch_articles.side_effect = OSError("private request parameters")
    assert eng.recheck_stale_statuses(collector, db) == 0
    collector.efetch_articles.assert_called_once()
    log = capsys.readouterr().out
    assert "OSError" in log and "失败=3" in log and "private request parameters" not in log
    for pid, rec in tracked.items():
        assert rec["stale"] is True and rec["stale_since"]
        assert original[pid].items() <= rec.items()

    tracked["2"]["stale_since"] = ago(2)
    failed = deepcopy(tracked)
    collector.efetch_articles.side_effect = None
    collector.efetch_articles.return_value = [{"pmid": "1", "status": status("retracted", "updated")},
                                              {"pmid": "3", "status": status("unknown")}]
    assert eng.recheck_stale_statuses(collector, db) == 1
    assert tracked["1"]["note"] == "updated" and "stale_since" not in tracked["1"]
    for pid in ("2", "3"):
        assert tracked[pid] == failed[pid]


def test_legacy_default_rotates_six_hundred_then_unlimited():
    ids = [str(i) for i in range(1, 604)]
    db = {"papers": {pid: {"last_checked": ago(int(pid) + 7)} for pid in ids}}
    collector = Mock()
    collector.efetch_articles.side_effect = healthy
    entire = deepcopy(db)
    eng.recheck_stale_statuses(collector, db)
    collector.efetch_articles.assert_called_once_with(ids[::-1][:600])
    eng.recheck_stale_statuses(collector, db)
    collector.efetch_articles.assert_called_with(["3", "2", "1"])
    assert set(db["papers"]) == set(ids)
    eng.recheck_stale_statuses(collector, entire, max_batch=0)
    collector.efetch_articles.assert_called_with(ids[::-1])


@pytest.mark.parametrize("period", [False, True])
def test_only_explicitly_unverified_skipped_in_both_groups(period):
    rows = [
        dict(pmid="101", title_en="stale index", score_total=100, status_stale=True),
        dict(pmid="102", title_en="stale detail", score_total=99, status={"kind": "ok", "stale": True}),
        dict(pmid="103", title_en="unknown index", score_total=98, status_kind="unknown"),
        dict(pmid="104", title_en="unknown detail", score_total=97, status={"kind": "unknown"}),
        dict(pmid="105", title_en="paused", score_total=96, paused=True),
        dict(pmid="106", title_en="verified", score_total=20, status=status()),
        dict(pmid="107", title_en="legacy", score_total=10),
    ]
    assert [pn.status_unverified(p) for p in rows] == [True] * 4 + [False] * 3
    if period:
        payload = {"period": "周报（12-01~12-07）", "generated_at": "2026-12-08 00:15", "papers": rows}
        _, body = pn.compose_period_feishu(payload)
    else:
        radar = {"anchor_date": "2026-12-08", "generated_at": "2026-12-08 00:15",
                 "papers": [dict(r, briefing_date="2026-12-08") for r in rows]}
        _, body = pn.compose_feishu(radar)
    assert "另有 4 篇撤稿核查滞后（状态待核实，暂不入推荐，将在下次复查优先补齐）" in body
    assert "另有 1 篇存在撤稿或更正警示" in body
    assert "精选" not in body and "暂无精选" not in body
    assert "[verified](https://thoradar.online/#pmid=106)" in body
    assert "[legacy](https://thoradar.online/#pmid=107)" in body
    assert body.index("verified") < body.index("legacy")
    for blocked in ("#pmid=101", "#pmid=102", "#pmid=103", "#pmid=104", "#pmid=105"):
        assert blocked not in body


def test_stale_retraction_keeps_both_warnings_without_implying_two_papers():
    paper = {"pmid": "201", "briefing_date": "2026-12-08", "status": dict(status("retracted"), stale=True)}
    _, body = pn.compose_feishu({"anchor_date": "2026-12-08", "generated_at": "2026-12-08 00:15", "papers": [paper]})
    assert "另有 1 篇存在撤稿" in body and "另有 1 篇撤稿核查滞后" in body
    assert "其中 1 篇同时存在出版警示与核查滞后（共排除 1 篇）。" in body
    assert "均处于停读或待核实状态，暂不推荐。" in body and "精选" not in body
    assert "#pmid=201" not in body


def test_sparse_record_failure_keeps_embedded_kind_and_marks_stale():
    paper = archived_paper("9", status=status("corrected", "notice", True))
    db = {"papers": {"9": {"last_checked": ""}}}
    collector = Mock()
    collector.efetch_articles.return_value = []
    eng.recheck_stale_statuses(collector, db, active_papers=[paper])
    shown, = eng.apply_status_overlay([paper], db)
    assert shown["status"] == dict(paper["status"], stale=True)
    assert pn.status_unverified(shown)


def test_status_only_failure_reaches_v2_push_then_recovers(workspace, monkeypatch):
    day = workspace.current_date.isoformat()
    archive = workspace.cold(day, [archived_paper("1", day, curated=True), archived_paper("2", day),
                                   archived_paper("3", day, abstract_en="")])
    original = archive.read_bytes()
    write_json(workspace.status, {"papers": {"3": status(), "4": status()}})
    monkeypatch.setattr(eng, "LLMClient", lambda: pytest.fail("status-only must not load a model"))
    collector = Mock()
    monkeypatch.setattr(eng, "Collector", lambda: collector)
    collector.efetch_articles.side_effect = OSError()
    assert eng.main(["--recheck-status-only", "--status-max-batch", "1"]) == 0
    collector.efetch_articles.assert_called_once_with(["1"])
    tracked = read_json(workspace.status)["papers"]
    assert set(tracked) == {"1", "2"} and tracked["1"]["stale"] is True
    assert tracked["2"]["last_checked"] == ""
    root = workspace.data.parent
    radar = subscribe_build.load_v2(root, 1)
    assert radar["papers"][0]["status_stale"] is True
    body = pn.compose_feishu(radar)[1]
    assert "另有 1 篇撤稿核查滞后" in body and "#pmid=1" not in body and "#pmid=2" in body
    assert subscribe_build.main(["--root", str(root)]) == 0
    verify_daily_surfaces.verify(root, require_html=True)

    # 伪造分片并同步摘要：核对器仍须发现被抹去的故障标记。
    manifest = read_json(workspace.manifest)
    meta = manifest["index_shards"]["1d"]
    path = root / meta["path"]
    index = read_json(path)
    del index["papers"][0]["status_stale"]
    write_json(path, index)
    meta["sha256"] = publication.digest(path.read_bytes())
    write_json(workspace.manifest, manifest)
    with pytest.raises(ValueError, match="missing stale status flag"):
        verify_daily_surfaces.verify(root)

    collector.efetch_articles.side_effect = None
    collector.efetch_articles.return_value = healthy(["1"]) + [{"pmid": "2", "status": status("retracted")}]
    assert eng.main(["--recheck-status-only", "--status-max-batch", "0"]) == 0
    collector.efetch_articles.assert_called_with(["1", "2"])
    current = read_json(workspace.manifest)
    assert current["days"][day]["path"] != manifest["days"][day]["path"]
    details = read_json(root / current["days"][day]["path"])["details"]
    assert details["2"]["paused"] is True and details["2"]["status"]["kind"] == "retracted"
    _, body, _ = pn.compose_email(subscribe_build.load_v2(root, 1))
    assert "撤稿核查滞后" not in body and "#pmid=1" in body and "#pmid=2" not in body
    assert archive.read_bytes() == original and not workspace.store.exists()


def test_status_only_rejects_negative_limit_and_missing_archive(workspace):
    write_json(workspace.status, {"papers": {"1": status("concern")}})
    original = workspace.status.read_bytes()
    with pytest.raises(SystemExit):
        eng.main(["--recheck-status-only", "--status-max-batch", "-1"])
    assert eng.main(["--recheck-status-only"]) == 1
    write_json(workspace.archive / "empty.json", {"papers": []})
    assert eng.main(["--recheck-status-only"]) == 1
    assert workspace.status.read_bytes() == original


def test_daily_rechecks_previous_public_then_aligns_with_new_window(workspace, capsys):
    yesterday = (workspace.current_date - timedelta(days=1)).isoformat()
    end = (workspace.current_date - timedelta(days=eng.I18N_WINDOW_DAYS)).isoformat()
    workspace.cold(end, [archived_paper("4", end)])
    workspace.cold(yesterday, [archived_paper("1", yesterday), archived_paper("2", yesterday, abstract_en="")])
    write_json(workspace.status, {"papers": {"2": status(), "4": dict(status(), last_checked=ago(1))}})
    workspace.articles = [source_article("3")]
    assert workspace.run_daily() == 0
    assert "公开=2 清理下架=1 补缺=1 到期=1" in capsys.readouterr().out
    tracked = read_json(workspace.status)["papers"]
    assert set(tracked) == {"1", "3"}
    assert tracked["1"]["stale"] is True and tracked["3"]["stale"] is False


def test_real_archive_reconciliation_is_read_only():
    before = eng.STATUS_FILE.read_bytes()
    records = eng.read_daily_archives(eng.DATA_DIR / "archive", strict=True)
    active = publication.official_publications(eng.radar_window(records, eng.I18N_WINDOW_DAYS)[0])
    public = {str(p["pmid"]) for p in active}
    tracked = eng.load_status_db(strict=True)["papers"]
    old = set(tracked)
    _, pruned, added = eng._sync_status_papers(tracked, active, ago(0))
    assert pruned == len(old - public)
    if old - public:  # 首次清账后，日常快照应当允许零下架。
        assert pruned > 0
    assert added == len(public - old) >= 0
    assert set(tracked) == public and public
    assert eng._sync_status_papers(tracked, active, ago(0))[1:] == (0, 0)
    assert eng.STATUS_FILE.read_bytes() == before
