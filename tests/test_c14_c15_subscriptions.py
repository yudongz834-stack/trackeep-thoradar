"""C14/C15 离线验收。按 PMID 核对分片、公开订阅件和推送各分组。"""

import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta

import pytest

import thoradar_engine as engine
from engine import publication
from test_paper_i18n import archived_paper, no_network, read_json, status, workspace, write_json
from tools import push_notify as pn, subscribe_build as sb


@pytest.fixture
def cards(monkeypatch):
    captured = {}
    monkeypatch.setattr(sb, "_push", lambda title, body, kind: captured.update({kind: (title, body)}))
    return captured


def pmids(text):
    return re.findall(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)/", text)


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
def test_complete_period(workspace, cards, mode, anchor, first, last, label):
    root = workspace.data.parent
    before = (date.fromisoformat(first) - timedelta(days=1)).isoformat()
    after = (date.fromisoformat(last) + timedelta(days=1)).isoformat()
    for pid, day in enumerate(dict.fromkeys([before, first, last, after, anchor]), 1):
        workspace.cold(day, [archived_paper(str(pid), day, curated=pid == 2, score_total=pid)])
    assert engine.main(["--regenerate-i18n"]) == 0
    manifest = read_json(workspace.manifest)
    manifest["generated_at"] = "2027-06-01 04:00"  # 生成时间不能改变按 anchor_date 选取的自然期
    write_json(workspace.manifest, manifest)
    assert sb.main(["--root", str(root), f"--{mode}"]) == 0
    payload = read_json(root / f"api/v1/{mode}.json")
    papers = payload.pop("papers")
    assert payload == dict(period=label, period_start=first, period_end=last, anchor_date=anchor,
                           generated_at=manifest["generated_at"], count=2)
    assert [(p["pmid"], p["briefing_date"]) for p in papers] == [("3", last), ("2", first)]
    title, body = cards[mode]
    assert label in title and "窗内共 2 篇" in body
    assert "本期新收文献（按分数排序）" in body
    assert "精选" not in body and "暂无精选" not in body
    assert pmids(body) == ["3", "2"]


def test_empty_week_does_not_fall_back_to_current_or_older_days(workspace, cards):
    for pid, day in enumerate(["2026-12-06", "2026-12-14"], 1):
        workspace.cold(day, [archived_paper(str(pid), day, curated=True)])
    assert engine.main(["--regenerate-i18n"]) == 0
    root = workspace.data.parent
    assert sb.main(["--root", str(root), "--weekly"]) == 0
    doc = read_json(root / "api/v1/weekly.json")
    assert doc["period"] == "周报（12-07~12-13）"
    assert doc["count"] == 0 and doc["papers"] == []
    assert "本期暂无新收录。" in cards["weekly"][1] and not pmids(cards["weekly"][1])


def test_updated_shards_override_stale_curated_and_interpretations(workspace, cards):
    # 12-01（周二）补跑时，11-29 同时在上周、上月和 RSS 范围内。
    root = workspace.data.parent
    anchor, previous = "2026-12-01", "2026-11-29"
    for day, ids in [(anchor, ["1", "2"]), (previous, ["3", "4"])]:
        workspace.cold(day, [archived_paper(pid, day, curated=True) for pid in ids])
    assert engine.main(["--regenerate-i18n"]) == 0
    assert sb.main(["--root", str(root)]) == 0
    initial = read_json(root / "api/v1/daily.json")
    assert initial["count"] == 2 and all(p["curated"] for p in initial["papers"])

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
            assert p["curated"] is False and p["publish_state"] == "degraded"
            assert p["pico"] == {"p": "", "ic": ""}
            assert p["results"] == p["authors_conclusion"] == ""
        if mode == "daily":
            assert doc["window_days"] == 1 and doc["timezone"] == "Asia/Shanghai"
            body = pn.compose_feishu(sb.load_v2(root, 1))[1]
        else:
            body = cards[mode][1]
        when = "今日" if mode == "daily" else "本期"
        assert "另有 2 篇" in body and not pmids(body)
        assert f"{when}暂无可推荐文献。" in body
        assert "精选" not in body and "新收文献（按分数排序）" not in body

    channel = ET.parse(root / "feed.xml").find("channel")
    assert "近 7 天（2026-11-25～2026-12-01，最多 50 篇）" in channel.findtext("description")
    items = channel.findall("item")
    assert len(items) == 4
    assert all(i.findtext("description").startswith("[暂停解读·存在出版警示] ") for i in items)


def test_public_projection_clears_stale_curated_even_without_v2_loader():
    paper = archived_paper("123", curated=True, status=status("retracted"),
                           pico={"p": "P", "ic": "IC"}, results="R", authors_conclusion="C")
    row = sb.build_daily_api({"papers": [paper]})["papers"][0]
    assert row["curated"] is False and row["pico"] == {"p": "", "ic": ""}
    assert row["results"] == row["authors_conclusion"] == ""
    assert paper["curated"] and paper["pico"]["p"] == "P"


def test_feed_uses_inclusive_seven_days_and_caps_at_fifty():
    rows = [archived_paper(str(n), f"2026-12-{n:02d}") for n in range(6, 15)]
    radar = {"anchor_date": "2026-12-13", "papers": rows}
    xml = sb.build_feed(radar)
    assert pmids(xml) == [str(n) for n in range(13, 6, -1)]
    assert "2026-12-07～2026-12-13" in xml and "暂停解读" not in xml
    rows.extend(archived_paper(str(n), "2026-12-13") for n in range(100, 151))
    assert len(pmids(sb.build_feed(radar))) == 50


@pytest.mark.parametrize("kind,limit", [("daily", 8), ("weekly", 15), ("monthly", 15)])
def test_score_sorted_single_list_excluding_paused(kind, limit):
    day = "2026-12-12"
    rows = [archived_paper(str(i), day, score_total=i, curated=i in (1, 2)) for i in range(1, 21)]
    rows[-1].update(paused=True, curated=True)
    rows[-2].update(status=status("retracted"))
    rows[-3].update(status=status("concern"), curated=True)
    rows[-4].update(status=status("corrected", impact_known=False))
    rows[-5].update(status=status("corrected", impact_known=True))
    radar = dict(anchor_date=day, papers=rows)
    when = "今日" if kind == "daily" else "本期"
    expected_ids = [str(i) for i in range(16, 16 - limit, -1)]

    def render():
        if kind == "daily":
            return pn.compose_feishu(radar)[1]
        label, days = ("周报", 7) if kind == "weekly" else ("月报", 31)
        return sb.compose_period(radar, label, days)[1]

    body = render()
    assert "另有 4 篇存在撤稿或更正警示（已暂停解读，请到全量看板查看原通知）" in body
    assert "*" not in body and "金雷达出品" in body and len(body.encode()) <= 4096
    assert f"{when}新收文献（按分数排序）" in body
    assert "精选" not in body and "暂无精选" not in body
    assert pmids(body) == expected_ids
    for p in rows:
        p["curated"] = False
    empty_curated = render()
    assert f"{when}新收文献（按分数排序）" in empty_curated
    assert "精选" not in empty_curated and "暂无精选" not in empty_curated
    assert pmids(empty_curated) == expected_ids
    for p in rows:
        p["curated"] = True
    all_curated = render()
    assert f"{when}新收文献（按分数排序）" in all_curated
    assert "精选" not in all_curated and "暂无精选" not in all_curated
    assert pmids(all_curated) == expected_ids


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
    assert [p["pmid"] for p in daily["papers"] if p["curated"]] == ["43172629"]
    expected_ids = [p["pmid"] for p in sorted(daily["papers"], key=lambda p: p.get("score_total") or 0, reverse=True)][:8]
    for body in (pn.compose_feishu(radar)[1], pn.compose_digest(radar)):
        assert "今日新收文献（按分数排序）" in body
        assert "精选" not in body and "暂无精选" not in body
        assert pmids(body) == expected_ids
