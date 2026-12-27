"""C14/C15 离线验收。按 PMID 核对分片、公开订阅件和推送各分组（订阅只生成，部署后统一推送）。"""

import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta

import pytest

import thoradar_engine as engine
from engine import publication
from test_paper_i18n import archived_paper, no_network, read_json, status, workspace, write_json
from tools import notify_common as nc, push_notify as pn, subscribe_build as sb


def pmids(text):
    return re.findall(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)/", text)


def site_pmids(text):
    return re.findall(r"#pmid=(\d+)", text)


@pytest.mark.parametrize("mode,anchor,first,last,label", [
    ("weekly", "2026-12-14", "2026-12-07", "2026-12-13", "周报（12-07~12-13）"),
    ("weekly", "2026-12-15", "2026-12-07", "2026-12-13", "周报（12-07~12-13）"),
    ("weekly", "2027-01-04", "2026-12-28", "2027-01-03", "周报（2026-12-28~2027-01-03）"),
    ("monthly", "2026-12-01", "2026-11-01", "2026-11-30", "月报（2026-11）"),
    ("monthly", "2026-12-02", "2026-11-01", "2026-11-30", "月报（2026-11）"),
    ("monthly", "2026-03-01", "2026-02-01", "2026-02-28", "月报（2026-02）"),
    ("monthly", "2024-03-01", "2024-02-01", "2024-02-29", "月报（2024-02）"),
    ("monthly", "2027-01-01", "2026-12-01", "2026-12-31", "月报（2026-12）"),
])
def test_complete_period(workspace, monkeypatch, mode, anchor, first, last, label):
    root = workspace.data.parent
    before = (date.fromisoformat(first) - timedelta(days=1)).isoformat()
    after = (date.fromisoformat(last) + timedelta(days=1)).isoformat()
    for pid, day in enumerate(dict.fromkeys([before, first, last, after, anchor]), 1):
        workspace.cold(day, [archived_paper(str(pid), day, score_total=pid)])
    assert engine.main(["--regenerate-i18n"]) == 0
    manifest = read_json(workspace.manifest)
    manifest["generated_at"] = "2027-06-01 04:00"  # 生成时间不能改变按 anchor_date 选取的自然期
    write_json(workspace.manifest, manifest)
    # 即使配了 FEISHU_WEBHOOK，subscribe_build --weekly/--monthly 也不得在部署前偷偷推送
    monkeypatch.setenv("FEISHU_WEBHOOK", "https://example.invalid/should-not-call")
    assert sb.main(["--root", str(root), f"--{mode}"]) == 0
    payload = read_json(root / f"api/v1/{mode}.json")
    papers = payload["papers"]
    assert {k: v for k, v in payload.items() if k != "papers"} == dict(
        period=label, period_start=first, period_end=last, anchor_date=anchor,
        generated_at=manifest["generated_at"], count=2,
    )
    assert [(p["pmid"], p["briefing_date"]) for p in papers] == [("3", last), ("2", first)]
    assert all("curated" not in p for p in papers)
    title, body = pn.compose_period_feishu(payload)
    subj, plain, _ = pn.compose_period_email(payload)
    assert label in title and f"Thoradar {label}" == title and "本期收录 2 篇" in body
    assert f"Thoradar {label}｜2 篇" == subj
    assert "精选" not in body and "暂无精选" not in body
    assert "金雷达" not in body and "金雷达" not in plain
    assert site_pmids(body) == ["3", "2"]
    assert site_pmids(plain) == ["3", "2"]
    assert pmids(plain) == ["3", "2"]


def test_empty_week_does_not_fall_back_to_current_or_older_days(workspace):
    for pid, day in enumerate(["2026-12-06", "2026-12-14"], 1):
        workspace.cold(day, [archived_paper(str(pid), day)])
    assert engine.main(["--regenerate-i18n"]) == 0
    root = workspace.data.parent
    assert sb.main(["--root", str(root), "--weekly"]) == 0
    doc = read_json(root / "api/v1/weekly.json")
    assert doc["period"] == "周报（12-07~12-13）"
    assert doc["count"] == 0 and doc["papers"] == []
    body = pn.compose_period_feishu(doc)[1]
    assert "本期暂无新收录。" in body and not site_pmids(body)
    subj, plain, _ = pn.compose_period_email(doc)
    assert subj == "Thoradar 周报（12-07~12-13）｜暂无新收"
    assert "本期暂无新收录。" in plain and not pmids(plain)


def test_updated_shards_override_stale_interpretations(workspace):
    # 12-01（周二）补跑时，11-29 同时在上周、上月和 RSS 范围内。
    root = workspace.data.parent
    anchor, previous = "2026-12-01", "2026-11-29"
    for day, ids in [(anchor, ["1", "2"]), (previous, ["3", "4"])]:
        workspace.cold(day, [archived_paper(pid, day) for pid in ids])
    assert engine.main(["--regenerate-i18n"]) == 0
    assert sb.main(["--root", str(root)]) == 0
    initial = read_json(root / "api/v1/daily.json")
    assert initial["count"] == 2 and all("curated" not in p for p in initial["papers"])

    # 保留旧日分片，在新清单中指向含警示、却还夹带四项旧解读的新分片。
    manifest = read_json(workspace.manifest)
    for day in (anchor, previous):
        meta = manifest["days"][day]
        shard = read_json(root / meta["path"])
        for pid, detail in shard["details"].items():
            detail.update(dict.fromkeys(publication.DETAIL_SECTIONS, "STALE"))
            if pid == "2":
                detail["paused"] = True
            if pid == "3":
                detail["status"] = status("corrected", impact_known=False)
            if pid == "4":
                detail["status"] = status("concern")
        content = publication.json_text(shard)
        meta["path"] = f"data/v2/days/{day}.{publication.digest(content)[:8]}.json"
        (root / meta["path"]).write_bytes(content.encode())
    index_meta = manifest["index_shards"]["1d"]
    index = read_json(root / index_meta["path"])
    next(row for row in index["papers"] if row["pmid"] == "1")["paused"] = True
    write_json(root / index_meta["path"], index)
    index_meta["sha256"] = publication.digest((root / index_meta["path"]).read_bytes())
    write_json(workspace.manifest, manifest)

    for mode in ("daily", "weekly", "monthly"):
        args = [] if mode == "daily" else [f"--{mode}"]
        assert sb.main(["--root", str(root), *args]) == 0
        doc = read_json(root / f"api/v1/{mode}.json")
        assert doc["count"] == 2
        for p in doc["papers"]:
            assert "curated" not in p and p["publish_state"] == "degraded"
            assert p["pico"] == {"p": "", "ic": ""}
            assert p["results"] == p["authors_conclusion"] == ""
        if mode == "daily":
            assert doc["window_days"] == 1 and doc["timezone"] == "Asia/Shanghai"
            radar_1d = sb.load_v2(root, 1)
            body = pn.compose_feishu(radar_1d)[1]
            subj, plain, _ = pn.compose_email(radar_1d)
            assert subj.endswith("｜暂停推荐")
        else:
            body = pn.compose_period_feishu(doc)[1]
            subj, plain, _ = pn.compose_period_email(doc)
            assert subj.endswith("｜暂停推荐")
        prefix = "今日新收" if mode == "daily" else "本期收录"
        assert "另有 2 篇" in body and not site_pmids(body)
        assert f"{prefix} 2 篇，均处于停读或待核实状态，暂不推荐。" in body
        assert f"{prefix} 2 篇，均处于停读或待核实状态，暂不推荐。" in plain
        assert "精选" not in body and "STALE" not in body and "STALE" not in plain

    channel = ET.parse(root / "feed.xml").find("channel")
    assert "近 7 天（2026-11-25～2026-12-01，最多 50 篇）" in channel.findtext("description")
    items = channel.findall("item")
    assert len(items) == 4
    assert all(i.findtext("description").startswith("[暂停解读·存在出版警示] ") for i in items)


def test_public_projection_clears_interpretations_even_without_v2_loader():
    paper = archived_paper("123", curated=True, status=status("retracted"),
                           pico={"p": "P", "ic": "IC"}, results="R", authors_conclusion="C")
    row = sb.build_daily_api({"papers": [paper]})["papers"][0]
    assert "curated" not in row and row["publish_state"] == "degraded"
    assert row["pico"] == {"p": "", "ic": ""}
    assert row["results"] == row["authors_conclusion"] == ""
    assert paper["pico"]["p"] == "P"


def test_status_stale_survives_weekly_and_daily_json_and_blocks_push(workspace, capsys):
    """P1 #1 端到端回归：status_stale=True 经 weekly.json/daily.json 保留，推送必排且明示撤稿核查滞后。"""
    root = workspace.data.parent
    anchor, prev_week_day = "2026-12-14", "2026-12-10"
    workspace.cold(prev_week_day, [
        archived_paper("10", prev_week_day, score_total=95, title_zh="高分但回查滞后文"),
        archived_paper("11", prev_week_day, score_total=60, title_zh="正常可推荐文"),
    ])
    workspace.cold(anchor, [
        archived_paper("20", anchor, score_total=98, title_zh="今日回查滞后文"),
        archived_paper("21", anchor, score_total=55, title_zh="今日正常文"),
    ])
    write_json(workspace.status, {"papers": {
        "10": dict(status("ok", impact_known=True), stale=True),
        "11": status("ok", impact_known=True),
        "20": dict(status("ok", impact_known=True), stale=True),
        "21": status("ok", impact_known=True),
    }})
    assert engine.main(["--regenerate-i18n"]) == 0
    assert sb.main(["--root", str(root)]) == 0
    assert sb.main(["--root", str(root), "--weekly"]) == 0
    capsys.readouterr()

    weekly = read_json(root / "api/v1/weekly.json")
    by_id = {p["pmid"]: p for p in weekly["papers"]}
    assert by_id["10"].get("status_stale") is True
    assert "status_stale" not in by_id["11"]

    assert pn.main(["--mode", "weekly", "--dry-run", "--root", str(root)]) == 0
    weekly_out = capsys.readouterr().out
    assert "撤稿核查滞后" in weekly_out
    assert site_pmids(weekly_out) == ["11", "11"]
    assert pmids(weekly_out) == ["11"]
    assert "高分但回查滞后文" not in weekly_out

    # 日报降级读 api/v1/daily.json（无 manifest.json）路径也必须拦截 status_stale 文献
    daily = read_json(root / "api/v1/daily.json")
    daily_by_id = {p["pmid"]: p for p in daily["papers"]}
    assert daily_by_id["20"].get("status_stale") is True
    assert "status_stale" not in daily_by_id["21"]
    workspace.manifest.unlink()
    assert pn.main(["--mode", "daily", "--dry-run", "--root", str(root)]) == 0
    daily_out = capsys.readouterr().out
    assert "撤稿核查滞后" in daily_out
    assert site_pmids(daily_out) == ["21", "21"]
    assert pmids(daily_out) == ["21"]
    assert "今日回查滞后文" not in daily_out


def test_feed_uses_inclusive_seven_days_and_caps_at_fifty():
    rows = [archived_paper(str(n), f"2026-12-{n:02d}") for n in range(6, 15)]
    radar = {"anchor_date": "2026-12-13", "papers": rows}
    xml = sb.build_feed(radar)
    assert pmids(xml) == [str(n) for n in range(13, 6, -1)]
    assert "2026-12-07～2026-12-13" in xml and "暂停解读" not in xml
    rows.extend(archived_paper(str(n), "2026-12-13") for n in range(100, 151))
    assert len(pmids(sb.build_feed(radar))) == 50


@pytest.mark.parametrize("kind,feishu_limit,email_limit", [
    ("daily", 8, 15), ("weekly", 6, 15), ("monthly", 6, 15),
])
def test_score_sorted_single_list_excluding_paused(kind, feishu_limit, email_limit):
    day = "2026-12-12"
    rows = [archived_paper(str(i), day, score_total=i) for i in range(1, 21)]
    rows[-1].update(paused=True)
    rows[-2].update(status=status("retracted"))
    rows[-3].update(status=status("concern"))
    rows[-4].update(status=status("corrected", impact_known=False))
    rows[-5].update(status=status("corrected", impact_known=True))
    expected_feishu_ids = [str(i) for i in range(16, 16 - feishu_limit, -1)]
    expected_email_ids = [str(i) for i in range(16, 16 - email_limit, -1)]

    if kind == "daily":
        radar = dict(anchor_date=day, papers=rows)
        body = pn.compose_feishu(radar)[1]
        _, plain, _ = pn.compose_email(radar)
    else:
        payload = dict(period="周报" if kind == "weekly" else "月报", generated_at=f"{day} 08:00", papers=rows)
        body = pn.compose_period_feishu(payload)[1]
        _, plain, _ = pn.compose_period_email(payload)

    assert "另有 4 篇存在撤稿或更正警示（已暂停解读，请到全量看板查看原通知）" in body
    assert "*" not in body and "金雷达" not in body and len(body.encode()) <= nc.FEISHU_SAFE_LIMIT
    assert "精选" not in body and "暂无精选" not in body
    assert site_pmids(body) == expected_feishu_ids
    assert f"其余 {16 - feishu_limit} 篇请打开全量看板查看" in body
    assert site_pmids(plain) == expected_email_ids
    assert pmids(plain) == expected_email_ids
    assert "其余 1 篇请打开全量看板查看" in plain


def test_real_release_december_12_and_13():
    radar = sb.load_v2(sb.ROOT, 7)
    if radar["anchor_date"] != "2026-12-13":
        pytest.skip("12-13 的 v2 快照已滚动更新")
    assert radar["total_papers"] == 1770
    today = sb.build_daily_api(radar)
    assert today["count"] == 0 and today["date"] == "2026-12-13"
    assert today["window_days"] == 1 and today["timezone"] == "Asia/Shanghai"
    assert "今日暂无新收录。" in pn.compose_feishu(radar)[1]
    radar["anchor_date"] = "2026-12-12"
    daily = sb.build_daily_api(radar)
    assert daily["count"] == 11
    assert all("curated" not in p for p in daily["papers"])
    expected_ids = [p["pmid"] for p in sorted(daily["papers"], key=lambda p: p.get("score_total") or 0, reverse=True)][:8]
    body = pn.compose_feishu(radar)[1]
    assert "精选" not in body and "暂无精选" not in body
    assert site_pmids(body) == expected_ids
