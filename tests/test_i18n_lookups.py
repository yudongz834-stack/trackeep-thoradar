#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查表字段没有登记的取值不得混进发布（T1130-I18N 独立复核后的修正）。

独立复核查出：分区、副标、出版状态说明这些查表翻译的字段，遇到表里没有的取值时原先沿用中文原值，
齐全检查照样放行，英文界面上就会出现中文。现在按「不全」处理，并且分区标签改成逐段翻译。"""
import json
from pathlib import Path

import pytest

import thoradar_engine as eng
from test_paper_i18n import (DAY, ZONE_EN, FakeLLM, archived_paper, no_network,  # noqa: F401
                             read_json, source_article, workspace)

TAXONOMY = Path(__file__).resolve().parent.parent / "config" / "journals_taxonomy.json"
UNMAPPED_ZONE = "第二区待复核"


def zone_of(journal):
    # 与引擎拼分区标签的写法保持一致
    return " · ".join(([f"JCR {journal['jcr_quartile']}"] if journal.get("jcr_quartile") else [])
                      + ([journal["cas_zone"]] if journal.get("cas_zone") else [])) or "已收录期刊"


def test_whole_roster_has_an_english_zone_label_and_english_subtags():
    journals = json.loads(TAXONOMY.read_text(encoding="utf-8"))["journals"]
    labels = {zone_of(journal) for journal in journals}
    assert len(labels) >= 10
    for label in labels:
        english = eng.zone_label_en(label)
        assert english and not eng.I18N_HAN.search(english), label
    for journal in journals:
        for tag in journal.get("subtags") or []:
            assert tag in eng.I18N_JSUB_EN, (journal.get("iso_abbr"), tag)


def test_zone_labels_are_composed_from_parts():
    for chinese, english in ZONE_EN.items():
        assert eng.zone_label_en(chinese) == english, chinese
    assert eng.zone_label_en("JCR Q3 · 2区") == "JCR Q3 · CAS Zone 2"       # 名册里有、窗口里还没出现过的一种
    assert eng.zone_label_en("已收录期刊") == "Indexed journal"
    assert eng.zone_label_en("JCR Q4 · 4区") == "JCR Q4 · CAS Zone 4"       # 名册里现在也没有的组合


@pytest.mark.parametrize("zone", [UNMAPPED_ZONE, "JCR Q5 · 1区", "JCR Q1 · ", "1区 · 未登记段", "Q1"])
def test_zone_with_an_unregistered_part_is_refused(zone):
    with pytest.raises(eng.PaperI18nUnmapped):
        eng.zone_label_en(zone)


@pytest.mark.parametrize("change, field", [
    ({"jsub": ["外科专刊"]}, "jsub"),
    ({"score_source": "hybrid"}, "score_source"),
    ({"zone": UNMAPPED_ZONE}, "zone"),
])
def test_unregistered_value_names_the_paper_and_the_field(change, field):
    with pytest.raises(eng.PaperI18nError) as caught:
        eng.paper_i18n_parts(archived_paper("77", **change))
    assert "文献双语 PMID 77" in str(caught.value) and field in str(caught.value)


def test_unregistered_status_note_is_shown_in_its_original_words_in_both_languages(workspace, capsys):
    # 撤稿、关注声明这类提示宁可是外文也必须让读者看到：不因为这一句还没有英文说法就不发布
    note = "新增关注声明的说法"
    paper = archived_paper("78", status={"kind": "concern", "note": note, "impact_known": False,
                                         "notice_pmid": "", "notice_ref": ""})
    i18n, requests = eng.paper_i18n_parts(paper)
    assert i18n["zh"]["status_note"] == i18n["en"]["status_note"] == note
    assert not any(key.endswith(".status_note") for key in requests)       # 不为这一句调模型，直接用原文
    logged = capsys.readouterr().out
    assert "文献双语 PMID 78：status_note 没有登记英文说法" in logged and repr(note) in logged
    app = workspace
    app.cold("2026-11-29", [paper])
    assert eng.main(["--backfill-i18n"]) == 0
    assert eng.main(["--regenerate-i18n"]) == 0
    shown = read_json(app.radar)["papers"][0]["i18n"]
    assert shown["zh"]["status_note"] == shown["en"]["status_note"] == note
    assert {"authors_conclusion", "ai_note"}.isdisjoint(shown["en"])           # 关注声明：解读暂停


def test_unregistered_value_blocks_every_publication_entry_and_keeps_the_files(workspace, capsys):
    app = workspace
    app.articles = [source_article("13")]
    yesterday = app.cold("2026-11-29", [archived_paper("14", zone=UNMAPPED_ZONE), archived_paper("15")])
    before = app.index.read_bytes(), app.radar.read_bytes(), yesterday.read_bytes()
    for args in ([], ["--mesh-backstop", "90"], ["--build-archive"], ["--regenerate-i18n"]):
        assert app.run_daily(*args) == 1, args
        assert (app.index.read_bytes(), app.radar.read_bytes(), yesterday.read_bytes()) == before
        assert f"文献双语 PMID 14：zone 取值 {UNMAPPED_ZONE!r} 没有登记英文说法" in capsys.readouterr().out
    assert not (app.archive / f"{DAY}.json").exists()
    assert not (app.archive / f"{DAY}-mesh.json").exists()
    assert not app.store.exists() or not read_json(app.store)["papers"].get("14", {}).get("fields", {}).get("en.zone")


def test_backfill_goes_on_and_records_why_one_paper_cannot_be_translated(workspace, monkeypatch, capsys):
    app = workspace
    app.cold("2026-11-29", [archived_paper("45", zone=UNMAPPED_ZONE), archived_paper("46"), archived_paper("47")])
    llm = FakeLLM()
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 3
    assert len(llm.requests) == 2                                   # 只送了能翻的两篇
    saved = read_json(app.store)
    assert set(saved["papers"]) == {"46", "47"}
    assert "没有登记英文说法" in saved["failures"]["45"]["reason"]
    assert saved["failures"]["45"]["attempts"] == 0
    assert "本轮补齐 2 篇，剩余 1 篇，失败 0 篇（其中 1 篇有字段没登记英文说法" in capsys.readouterr().out
    assert eng.main(["--build-archive"]) == 1                        # 缺这一篇，重建仍然拒绝
    # 对照表补上以后，下一轮把这一篇补齐，失败记录随之清掉
    monkeypatch.setitem(eng.I18N_ZONE_PART_EN, UNMAPPED_ZONE, "Zone 2 (pending review)")
    assert eng.main(["--backfill-i18n"]) == 0
    saved = read_json(app.store)
    assert set(saved["papers"]) == {"45", "46", "47"} and not saved["failures"]
    assert eng.main(["--regenerate-i18n"]) == 0
    radar = read_json(app.radar)
    assert radar["count"] == 3
    assert [paper["i18n"]["en"]["zone"] for paper in radar["papers"] if paper["pmid"] == "45"] == ["Zone 2 (pending review)"]
