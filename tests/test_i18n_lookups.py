#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查表字段没有登记的取值不得混进发布（T1130-I18N 独立复核后的修正）。

独立复核查出：分区、副标、出版状态说明这些查表翻译的字段，遇到表里没有的取值时原先沿用中文原值，
齐全检查照样放行，英文界面上就会出现中文。现在按「不全」处理，并且分区标签改成逐段翻译。"""
import json
import re
from pathlib import Path

import pytest

import thoradar_engine as eng
from engine import i18n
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
        assert english and not i18n.I18N_HAN.search(english), label
    for journal in journals:
        for tag in journal.get("subtags") or []:
            assert tag in i18n.I18N_JSUB_EN, (journal.get("iso_abbr"), tag)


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
def test_unregistered_value_keeps_english_clean_without_blocking(change, field):
    # T1203-LITSCOPE（主控改检查，2026-12-03，按 Sol 复核改写）：查表元数据缺英文说法不再拦发——
    # 发布门只看题摘四段双语（PI 12-03 口径①②③）。守的决定不变：英文界面不得混进中文未登记取值——
    # 改为英文留空（jsub 只出注册副标；score_source 已退役、不进双语表）。旧断言钉的是抛错拦发。
    i18n, requests = eng.paper_i18n_parts(archived_paper("77", **change))
    assert "zh.abstract" in requests and "zh.title" not in requests
    if field == "jsub":
        assert i18n["zh"]["jsub"] == ["外科专刊"] and i18n["en"]["jsub"] == []
    elif field == "score_source":
        assert "score_source" not in i18n["zh"] and "score_source" not in i18n["en"]
        assert all("score_source" not in key for key in requests)
    else:
        assert i18n["zh"]["zone"] == UNMAPPED_ZONE and "zone" not in i18n["en"]


# ---- 出版状态说明：两种语言沿用原文是给「还没登记的说法」留的例外 ----------------------------------------------
# 发布前的语言检查要知道一句话有没有登记，才能分清「没登记所以沿用原文」和「登记了却漏了英文」。它和夜里的程序各存一份
# 对照表，下面两条把两份表钉在一起：程序能写出的每一句都已登记；检查用的表与程序的表逐项相同。

SCAN = Path(__file__).resolve().parent / "i18n" / "scan.mjs"


def test_every_status_note_the_pipeline_can_write_has_an_english_wording():
    import xml.etree.ElementTree as ET

    def article(types=(), refs=()):
        pts = "".join(f"<PublicationType>{pt}</PublicationType>" for pt in types)
        cc = "".join(f'<CommentsCorrections RefType="{kind}"><PMID>1</PMID><RefSource>J. 2026</RefSource></CommentsCorrections>'
                     for kind in refs)
        # the parser is given the whole record and looks for the citation below it
        return ET.fromstring(f"<PubmedArticle><MedlineCitation><Article><PublicationTypeList>{pts}</PublicationTypeList></Article>"
                             f"<CommentsCorrectionsList>{cc}</CommentsCorrectionsList></MedlineCitation></PubmedArticle>")

    C = eng.Collector
    cases = [
        ("ok", article()),
        ("notice", article([C.PT_RETRACTION_NOTICE])), ("notice", article([C.PT_ERRATUM_NOTICE])),
        ("notice", article(refs=["retractionof"])), ("notice", article(refs=["erratumfor"])),
        ("retracted", article([C.PT_RETRACTED])), ("retracted", article(refs=[C.REF_RETRACTED_IN])),
        ("corrected", article([C.PT_CORRECTED_REPUB])), ("corrected", article(refs=[C.REF_ERRATUM_IN])),
        ("concern", article(refs=[C.REF_EOC_IN])),
    ]
    written = set()
    for kind, elem in cases:
        status = C.parse_status(elem)
        assert status["kind"] == kind, (kind, status)
        if status["note"]:
            written.add(status["note"])
    assert written == set(eng.I18N_STATUS_NOTE_EN), {
        "程序会写、却没有登记英文说法": sorted(written - set(eng.I18N_STATUS_NOTE_EN)),
        "登记了、程序却不再写出": sorted(set(eng.I18N_STATUS_NOTE_EN) - written)}
