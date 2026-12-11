#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""翻译完不检查：模型交了的译文照收（PI 2026-12-11 原话「写完就写完，别检查，不要程序检查，翻译完就别检查」）。

收不收只看交没交：键是这一次要的，值是非空字符串。此前拦的几样——语言不对、不止两句、「未报告」这类话、数字在原文里
没有出处、没声明译完时译得短、回复里多出键或 complete 不是 true——一律不拦，写什么收什么。
同一个规矩用在整条链的每一处，这里逐处钉住（哪一处把检查加回来，对应的测试就会红）：
①收稿 translation_reply；②库存译文 PaperI18nStore.prepare；③出站 project_public_sections；
④复用双语摘要 reuse_bilingual_abstracts（配对成功后不再复查内容；句子配对本身仍由 abstract_sections.paired_sections 决定）；
⑤选路 paper_i18n_parts（文献自己写的中文解读直接当中文段）；
⑥重试时三稿用的是同一句系统提示，不再告诉模型上一稿哪里不合格。
回复读不出来（不是完整 JSON、没有 translations 这一层）或英文原题／原摘要缺失、读不出是英文时仍不收——那不是检查译文内容。"""
import json
import time

import pytest

import abstract_sections
import thoradar_engine as eng
from test_paper_i18n import (FakeLLM, archived_paper, no_network,  # noqa: F401
                             read_json, source_article, status, translated_response, workspace, write_json)
from test_paper_i18n_partial import GOOD, REQUESTS, answer, script

PAPER = archived_paper("91", title_en="Surgery for stage I lung cancer",
                       abstract_en="We followed 120 patients for three years. Survival was good.")
SECTION = json.dumps({"title": PAPER["title_en"], "abstract": PAPER["abstract_en"]}, ensure_ascii=False)
AS_WRITTEN = "共999例患者，有效率为88%，9月入组。第一句。第二句。第三句。其余未报告。"
assert all(number not in PAPER["abstract_en"] for number in ("999", "88", "9"))
assert not eng.summary_text_ok("zh", AS_WRITTEN)       # 打分那一路的尺子量它不合格；收稿这一路不看


# ① 收稿
@pytest.mark.parametrize("key, text", [
    pytest.param("zh.title", "Still the English title", id="english-in-a-chinese-field"),
    pytest.param("zh.results", "Results were fine.", id="english-section-in-a-chinese-field"),
    pytest.param("en.results", "结果良好。", id="chinese-in-an-english-field"),
])
def test_a_field_answered_in_the_other_language_is_taken_as_written(key, text):
    source = SECTION if key.split(".")[-1] in eng.SUMMARY_FIELDS else PAPER["title_en"]
    llm = script(answer({key: text}))
    assert eng.PaperTranslator(llm).translate(PAPER, {key: source}) == ({key: text}, "", 1)


@pytest.mark.parametrize("key", ["zh.results", "en.results"])
def test_numbers_sentences_and_a_disclaimer_are_taken_as_written(key):
    assert eng.translation_reply(answer({key: AS_WRITTEN}), {key: SECTION}) == ({key: AS_WRITTEN}, "", "")


def test_a_translation_far_shorter_than_its_source_is_taken_as_written():
    source = " ".join(f"In subset {n} of 120 patients, {n + 5}% responded and the hazard ratio was {n}.{n + 1}."
                      for n in range(1, 19))
    text = "第1组120例患者中6%有效。"
    llm = script(json.dumps({"translations": {"zh.abstract": text}}))       # 没声明 complete
    assert eng.PaperTranslator(llm).translate(PAPER, {"zh.abstract": source}) == ({"zh.abstract": text}, "", 1)


@pytest.mark.parametrize("value", ["", "   ", None, 12, {"a": 1}, ["x"]],
                         ids=["blank", "spaces", "null", "number", "object", "array"])
def test_a_value_that_is_not_a_non_empty_string_counts_as_not_handed_in(value):
    got, reason, seen = eng.translation_reply(answer({"zh.results": value}), {"zh.results": SECTION})
    assert (got, reason) == ({}, "模型输出字段不齐或格式错误")
    assert seen.startswith("顶层键 ['complete', 'translations']｜complete=True｜译文键 ['zh.results']｜") \
        and seen.endswith("｜缺 ['zh.results']")


def test_a_punctuation_only_string_counts_as_handed_in():
    assert eng.translation_reply(answer({"zh.results": "!!!"}), {"zh.results": SECTION}) == ({"zh.results": "!!!"}, "", "")


@pytest.mark.parametrize("changes", [
    pytest.param({"title_en": ""}, id="missing-english-title"),
    pytest.param({"abstract_en": ""}, id="missing-english-abstract"),
    pytest.param({"title_en": "肺癌术后生存分析"}, id="chinese-in-english-title"),
    pytest.param({"abstract_en": "本研究纳入120例患者并随访三年。"}, id="chinese-in-english-abstract"),
])
def test_missing_or_non_english_source_fields_stop_before_calling_the_model(changes):
    paper = archived_paper("98", **changes)
    llm = script(answer({"zh.title": "中文题名"}))
    assert eng.PaperTranslator(llm).translate(paper, {"zh.title": paper["title_en"] or "x"}) == (
        {}, "英文原题或摘要缺失或语言不符", 0)
    assert llm.requests == []


def test_a_bare_key_is_adopted_whatever_language_it_is_in():
    llm = script(answer({"title": "Still the English title", "abstract": GOOD["zh.abstract"]}))
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == (
        {"zh.title": "Still the English title", "zh.abstract": GOOD["zh.abstract"]}, "", 1)


def test_a_short_answer_in_the_other_language_is_taken_for_a_long_abstract():
    source = "A" * 7172 + " VALIDEND."
    llm = script(json.dumps({"translations": {"zh.abstract": "Wrong language."}, "complete": False}))
    assert eng.PaperTranslator(llm).translate(archived_paper("92", abstract_en=source), {"zh.abstract": source}) == (
        {"zh.abstract": "Wrong language."}, "", 1)
    assert llm.token_limits[0] > 7172


def no_flag(values):
    return json.dumps({"translations": values}, ensure_ascii=False)


@pytest.mark.parametrize("after", [
    pytest.param("", id="left-out"),
    pytest.param(' , "complete": true}', id="written-after-the-object"),
    pytest.param(' , "complete": false}', id="written-after-the-object-as-false"),
    pytest.param(',"complete":true}', id="written-after-the-object-without-spaces"),
])
def test_the_complete_flag_may_be_left_out_or_written_after_the_object(capsys, after):
    llm = script(no_flag(GOOD) + after)
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == (GOOD, "", 1)
    assert capsys.readouterr().out == ""                  # 字段齐了：一行日志都不留


@pytest.mark.parametrize("raw", [
    pytest.param(no_flag(GOOD) + " Hope this helps!", id="commentary-after"),
    pytest.param(no_flag(GOOD) + ' , "finished": true}', id="another-key-set-to-true-after"),
    pytest.param(no_flag(GOOD) + ' , "complete": "true"}', id="flag-set-to-true-as-text"),
    pytest.param(no_flag(GOOD) + ' , "complete": true', id="last-brace-missing"),
    pytest.param("Here you are:\n" + no_flag(GOOD) + ' , "complete": true}', id="words-before-the-object"),
])
def test_words_around_the_object_are_not_guessed_at(raw):
    # 只认实测到的那一种写法；别的前后缀照旧读不出来（这是读回复，不是检查内容）
    llm = script(raw)
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == ({}, "模型输出不是完整 JSON", 3)


# ⑥ 重试
def test_the_three_attempts_send_the_same_prompt_without_naming_what_was_wrong():
    class PromptLLM(FakeLLM):
        prompts = None

        def chat(self, system, user, max_tokens, *, require_complete=False, deadline=None):
            self.prompts.append(system)
            return super().chat(system, user, max_tokens, require_complete=require_complete, deadline=deadline)

    llm = PromptLLM(lambda requests: '{"translations": {}}')
    llm.prompts = []
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == (
        {}, "模型输出字段不齐或格式错误", 3)
    assert llm.prompts == [eng.I18N_SYSTEM] * 3


# ② 库存译文
def test_stored_translations_are_used_without_being_rechecked(workspace):
    write_json(workspace.store, {"papers": {"91": {"briefing_date": "2026-11-29", "fields": {
        "zh.abstract": {"source_sha256": eng.translation_source_hash(PAPER["abstract_en"]),
                        "text": "Not translated at all."},
        "zh.results": {"source_sha256": eng.translation_source_hash(SECTION), "text": AS_WRITTEN}}}}, "failures": {}})
    i18n, missing = eng.PaperI18nStore(workspace.store).prepare(PAPER)
    assert i18n["zh"]["abstract"] == "Not translated at all." and i18n["zh"]["results"] == AS_WRITTEN
    assert not {"zh.abstract", "zh.results"} & set(missing)


def test_a_stored_study_type_wording_is_used_only_when_it_reads_as_english(workspace):
    # 研究类型这一栏是查表得来的说法（早年由模型翻的存量，现在不再向模型要），页面上它的语言没有放开：
    # 读不出是英文的存量不用，回到对照表给出的说法
    paper = archived_paper("97", study_type="一种没有登记英文说法的研究类型")
    fields = {"en.study_type": {"source_sha256": eng.translation_source_hash("一种没有登记英文说法的研究类型"),
                                "text": "还是中文"}}
    write_json(workspace.store, {"papers": {"97": {"briefing_date": "2026-11-29", "fields": fields}}, "failures": {}})
    assert eng.PaperI18nStore(workspace.store).prepare(paper)[0]["en"]["study_type"] == "Other study"
    fields["en.study_type"]["text"] = "An old wording of the study type."
    write_json(workspace.store, {"papers": {"97": {"briefing_date": "2026-11-29", "fields": fields}}, "failures": {}})
    assert eng.PaperI18nStore(workspace.store).prepare(paper)[0]["en"]["study_type"] == "An old wording of the study type."


# ③ 出站
def test_a_stored_section_leaves_for_the_site_without_being_filtered():
    paper = dict(PAPER, i18n={"zh": {"results": AS_WRITTEN}, "en": {"results": "Nine hundred ninety-nine patients."}})
    public = eng.slim_paper(paper)
    assert public["i18n"]["zh"]["results"] == public["results"] == AS_WRITTEN
    assert public["i18n"]["en"]["results"] == "Nine hundred ninety-nine patients."
    # 出版状态要求暂停解读的篇（撤稿、关注声明、影响未明的更正），四段照旧不出站——那不是内容检查
    for paused_status in (status("retracted"), status("concern"), status("corrected", impact_known=False)):
        public = eng.slim_paper(dict(paper, status=paused_status))
        assert "results" not in public["i18n"]["zh"] and "results" not in public["i18n"]["en"] and "results" not in public
    # 影响已明的更正不暂停解读，四段照出站
    public = eng.slim_paper(dict(paper, status=status("corrected", impact_known=True)))
    assert public["i18n"]["zh"]["results"] == public["results"] == AS_WRITTEN
    assert public["i18n"]["en"]["results"] == "Nine hundred ninety-nine patients."


# ④ 复用双语摘要
@pytest.mark.parametrize("pair", [
    pytest.param({"zh.results": AS_WRITTEN, "en.results": "RESULTS: Not reported in 999 patients."},
                 id="numbers-and-disclaimer"),
    pytest.param({"zh.results": "English instead of Chinese.", "en.results": "中文而不是英文。"},
                 id="swapped-languages"),
])
def test_sections_reused_from_the_bilingual_abstracts_are_taken_without_being_rechecked(workspace, monkeypatch, pair):
    english = "RESULTS: 120 patients improved. CONCLUSIONS: Surgery helps."
    paper = archived_paper("93", abstract_en=english)
    write_json(workspace.store, {"papers": {"93": {"briefing_date": "2026-11-29", "fields": {"zh.abstract": {
        "source_sha256": eng.translation_source_hash(english), "text": "结果：120例患者改善。结论：手术有益。"}}}},
        "failures": {}})
    monkeypatch.setattr(abstract_sections, "paired_sections", lambda a, b: pair)
    store = eng.PaperI18nStore(workspace.store)
    pending = eng.missing_historical_translations([paper], store, {})
    assert ("zh.results" in pending[0][1]) and ("en.results" in pending[0][1])
    eng.reuse_bilingual_abstracts(pending, store, time.monotonic() + 60)
    fields = store.papers["93"]["fields"]
    assert {key: fields[key]["text"] for key in pair} == pair


# ⑤ 选路
def test_the_papers_own_chinese_summary_becomes_its_chinese_section_without_being_rechecked():
    for text in (AS_WRITTEN, "English only, no Chinese characters."):
        paper = archived_paper("94", summary_version=1, results=text)
        i18n, requests = eng.paper_i18n_parts(paper)
        assert i18n["zh"]["results"] == text
        assert requests["en.results"] == text and "zh.results" not in requests
    # summary_version 不是整数 1（缺失或字符串 "1"）时，照旧中英两段都向模型要
    for other in (archived_paper("95"), archived_paper("94", summary_version="1", results="中文解读。")):
        i18n, requests = eng.paper_i18n_parts(other)
        assert "results" not in i18n["zh"] and {"zh.results", "en.results"} <= set(requests)


# 整条链走一遍
def test_the_daily_run_publishes_the_interpretation_exactly_as_the_model_wrote_it(workspace):
    app = workspace

    def respond(requests):
        values = json.loads(translated_response(requests))["translations"]
        values.update({"zh.results": "Still in English.", "en.results": AS_WRITTEN})
        return answer(values)

    llm = FakeLLM(respond)
    app.articles = [source_article("96")]
    app.set_llm(llm)
    assert app.run_daily() == 0
    for papers in (app.home()["papers"], read_json(app.radar)["papers"]):
        paper = papers[0]
        assert paper["i18n"]["zh"]["results"] == "Still in English."
        assert paper["i18n"]["en"]["results"] == AS_WRITTEN and paper["results"] == "Still in English."
    assert len(llm.requests) == 1 and "96" not in read_json(app.store)["failures"]
