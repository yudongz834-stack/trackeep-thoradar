#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""模型回复没有声明 complete（T1130-I18N 补历史第四次运行实测后的第二次修正）。

第四次运行留下 26 条作废的回复，涉及 11 篇文献。23 条只差一个 complete：顶层只有 translations，要的字段都在，结尾
是完整的句子。另外 3 条把 complete 写在了顶层对象外面（…}} , "complete": true}），被当成不是完整 JSON。同一篇会
反复给出这两种形状；到第十六轮还有 7 篇没齐，各连败 18–48 次，窗口因此补不齐。现在的判法：声明写了就必须是 true
（照旧）；没写的，长度和数字对得上原文的字段照收；写在对象外面的只认实测到的那一种写法，按写在里面读。"""
import json

import pytest

import thoradar_engine as eng
from test_paper_i18n import (FakeLLM, archived_paper, no_network,  # noqa: F401
                             read_json, translated_response, workspace)

TITLE = "Tetra-specific antibodies with ex vivo expanded NK cell infusions improve esophageal cancer control"
ABSTRACT = " ".join(f"In subset {n} of 120 patients, {n + 5}% responded and the hazard ratio was {n}.{n + 1}."
                    for n in range(1, 19))            # 18 句，每句 4 个数
ZH_TITLE = "四特异性抗体联合体外扩增NK细胞输注改善食管癌控制"
ZH_ABSTRACT = "".join(f"第{n}组120例患者中{n + 5}%有效，风险比为{n}.{n + 1}。" for n in range(1, 19))
REQUESTS = {"zh.title": TITLE, "zh.abstract": ABSTRACT}
GOOD = {"zh.title": ZH_TITLE, "zh.abstract": ZH_ABSTRACT}
# 长度正常、数字只有三分之一：前 6 句照译（24 个数），后面用没有数字的话凑长度
TRIMMED = "".join(f"第{n}组120例患者中{n + 5}%有效，风险比为{n}.{n + 1}。" for n in range(1, 7)) + \
    "该队列的随访仍在继续，相关数据将在后续报告中给出。" * 12
WORDS = "one two three four five six seven eight nine ten eleven twelve".split()
CN_WORDS = "一二三四五六七八九十十一十二".split()
PROSE = " ".join(f"Subset {WORDS[n]} of this cohort was followed after surgery and every outcome was recorded in full."
                 for n in range(12))                   # 没有一个数字的英文原文
ZH_PROSE = "本队列第一组患者术后均获随访，各项结局完整记录。"
NOTE = "本研究为单中心回顾性分析，样本量有限，随访时间不长，结论需要在更大规模的前瞻性研究中验证。"
FOUR = {"zh.abstract": "完整中文摘要", "en.study_type": "English translation.",
        "zh.authors_conclusion": "中文译文", "en.ai_note": "English translation."}
TOO_SHORT = "模型没有声明译完，译文相对原文短得不合常理"


def no_flag(values):
    return json.dumps({"translations": values}, ensure_ascii=False)


def flagged(values):
    return json.dumps({"translations": values, "complete": True}, ensure_ascii=False)


def script(*replies):
    """按调用顺序给回复；每一项是现成的文字，或是按本次请求生成回复的函数；用完后重复最后一个。"""
    def respond(requests):
        item = replies[min(len(llm.requests), len(replies)) - 1]
        return item(requests) if callable(item) else item
    llm = FakeLLM(respond)
    return llm


def lines(capsys):
    return [line.split("] ", 1)[1] for line in capsys.readouterr().out.splitlines()]   # 去掉时间戳


def test_a_complete_reply_that_left_out_the_flag_is_taken_and_leaves_one_line(capsys):
    llm = script(no_flag(GOOD))
    assert eng.PaperTranslator(llm).translate(archived_paper("71", title_en=TITLE, abstract_en=ABSTRACT), REQUESTS) == (
        GOOD, "", 1)
    assert len(llm.requests) == 1
    said = lines(capsys)
    assert len(said) == 1
    assert said[0] == "文献双语 PMID 71：第 1 次回复没有声明 complete，长度与数字对得上原文，收下 zh.title、zh.abstract"


def test_without_the_flag_a_translation_that_keeps_only_a_third_of_the_numbers_is_asked_again(capsys):
    assert len(TRIMMED) >= 0.15 * len(ABSTRACT) and len(eng.I18N_NUMBER.findall(TRIMMED)) * 3 == len(
        eng.I18N_NUMBER.findall(ABSTRACT))
    llm = script(no_flag({"zh.title": ZH_TITLE, "zh.abstract": TRIMMED}),
                 lambda requests: flagged({"zh.abstract": ZH_ABSTRACT}))
    assert eng.PaperTranslator(llm).translate(archived_paper("71", title_en=TITLE, abstract_en=ABSTRACT), REQUESTS) == (
        GOOD, "", 2)
    # 题名是好的，第一次就留下；第二次只向模型要摘要
    assert llm.requests == [REQUESTS, {"zh.abstract": ABSTRACT}]
    said = lines(capsys)
    assert len(said) == 2
    assert said[0] == "文献双语 PMID 71：第 1 次回复没有声明 complete，长度与数字对得上原文，收下 zh.title"
    assert said[1].startswith("文献双语 PMID 71：第 1 次回复后还缺 zh.abstract（" + TOO_SHORT +
                              "）｜顶层键 ['translations']｜complete=None｜译文键 ['zh.abstract', 'zh.title']｜回复 ")
    assert said[1].endswith("｜缺 ['zh.abstract']｜太短 ['zh.abstract']")


SHORT = [
    pytest.param("zh.abstract", PROSE, ZH_PROSE, id="chinese-far-shorter-than-the-english-source"),
    pytest.param("en.ai_note", NOTE, "Short note.", id="english-far-shorter-than-the-chinese-source"),
    pytest.param("zh.abstract", ABSTRACT, TRIMMED, id="chinese-with-a-third-of-the-numbers"),
]


@pytest.mark.parametrize("key, source, text", SHORT[:2])
def test_without_the_flag_a_translation_far_shorter_than_its_source_is_asked_again(capsys, key, source, text):
    assert not eng.I18N_NUMBER.search(source)            # 这里只有长度这一条在把关
    llm = script(no_flag({key: text}))
    assert eng.PaperTranslator(llm).translate(archived_paper("71", abstract_en=ABSTRACT), {key: source}) == (
        {}, TOO_SHORT, 3)
    assert lines(capsys)[0].endswith(f"｜缺 ['{key}']｜太短 ['{key}']")


@pytest.mark.parametrize("key, source, text", SHORT)
def test_with_the_flag_the_same_short_translation_is_taken_as_before(capsys, key, source, text):
    llm = script(flagged({key: text}))
    assert eng.PaperTranslator(llm).translate(archived_paper("71", abstract_en=ABSTRACT), {key: source}) == (
        {key: text}, "", 1)
    assert lines(capsys) == []                       # 声明过、字段也齐：一行日志都不留，与改动前相同


@pytest.mark.parametrize("after", [
    pytest.param(' , "complete": true}', id="as-seen-in-the-run"),
    pytest.param(',"complete":true}', id="without-spaces"),
    pytest.param('\n, "complete": true }', id="line-break-before"),
])
def test_the_flag_written_after_the_object_is_read_like_one_written_inside(capsys, after):
    llm = script(no_flag(GOOD) + after)
    assert eng.PaperTranslator(llm).translate(archived_paper("71", title_en=TITLE, abstract_en=ABSTRACT), REQUESTS) == (
        GOOD, "", 1)
    assert lines(capsys) == []                       # 模型声明了：不按「没有声明」留那行日志


def test_a_flag_written_after_the_object_saying_false_still_rejects_the_whole_reply(capsys):
    llm = script(no_flag(GOOD) + ' , "complete": false}', translated_response)
    assert eng.PaperTranslator(llm).translate(archived_paper("71", title_en=TITLE, abstract_en=ABSTRACT), REQUESTS) == (
        {"zh.title": "肺癌文献标题", "zh.abstract": "完整中文摘要"}, "", 2)
    assert llm.requests == [REQUESTS, REQUESTS]       # 整条作废：题名也不留
    said = lines(capsys)
    assert len(said) == 1
    assert "（模型输出字段不齐或格式错误）｜顶层键 ['complete', 'translations']｜complete=False｜译文键 " in said[0]
    assert said[0].endswith('｜complete 写在顶层对象外面')


NOT_THE_FLAG = [
    pytest.param(no_flag(GOOD) + " Hope this helps!", id="commentary-after"),
    pytest.param(no_flag(GOOD) + ' , "note": "done"}', id="another-key-set-to-text-after"),
    pytest.param(no_flag(GOOD) + ' , "finished": true}', id="another-key-set-to-true-after"),
    pytest.param(no_flag(GOOD) + " , true}", id="only-the-value-after"),
    pytest.param(no_flag(GOOD) + ' , "complete": "true"}', id="flag-set-to-true-as-text"),
    pytest.param(no_flag(GOOD) + ' , "complete": true', id="last-brace-missing"),
    pytest.param(no_flag(GOOD) + ' , "complete": true} Done.', id="words-after-the-flag"),
    pytest.param(flagged(GOOD) + ' , "complete": true}', id="declared-twice"),
    pytest.param('{"translations": {"zh.abstract": "完整\n::warning::中文"}} , "complete": true}', id="line-break-inside"),
    pytest.param('Here you are:\n' + no_flag(GOOD) + ' , "complete": true}', id="words-before-the-object"),
]


@pytest.mark.parametrize("raw", NOT_THE_FLAG)
def test_words_after_the_object_are_not_read_as_the_flag(capsys, raw):
    llm = script(raw)
    wanted = {"zh.abstract": ABSTRACT} if "zh.abstract\":" in raw and "zh.title\":" not in raw else REQUESTS
    assert eng.PaperTranslator(llm).translate(archived_paper("71", title_en=TITLE, abstract_en=ABSTRACT), wanted) == (
        {}, "模型输出不是完整 JSON", 3)
    said = lines(capsys)
    assert len(said) == 3 and all("（模型输出不是完整 JSON）｜回复 " in line and "::" not in line for line in said)


def test_backfill_takes_such_replies_and_still_refuses_one_that_is_too_short(workspace, capsys):
    # T1203-LITSCOPE（主控改检查，2026-12-03，按 Sol 复核改写）：回复样件按新 9 键集重造（旧 FOUR 键已退役）；
    # 守的决定不变：没声明的合格回复照收、写在外面的声明照读、太短的那篇留失败且保住其余段、下一轮只问缺的。
    app = workspace
    app.cold("2026-11-29", [archived_paper("71"), archived_paper("72"), archived_paper("73")])
    zh_text = "本段以一两句话总结该研究的问题、设计、主要发现与结论。"
    en_text = ("This section summarises the research question, the design, "
               "the main findings and the conclusion of the study.")

    def respond(requests):
        # 每篇文献的请求里带着它自己的编号（archived_paper 的摘要以编号结尾）
        pmid = requests.get("zh.title", requests["zh.abstract"]).rstrip(".").rsplit(" ", 1)[1]
        values = {}
        for key in requests:
            if pmid == "73" and key == "zh.abstract":
                values[key] = "短"
            elif key.startswith("zh."):
                values[key] = zh_text
            else:
                values[key] = en_text
        return no_flag(values) + (' , "complete": true}' if pmid == "72" else "")   # 71 没有声明；72 声明写在对象外面

    app.set_llm(FakeLLM(respond))
    assert eng.main(["--backfill-i18n"]) == 3                     # 73 三次都没齐，退出码仍是 3
    saved = read_json(app.store)
    assert set(saved["papers"]) == {"71", "72", "73"} and set(saved["failures"]) == {"73"}
    assert all(len(saved["papers"][pmid]["fields"]) == 9 for pmid in ("71", "72"))
    assert set(saved["papers"]["73"]["fields"]) == {
        "zh.pico_p", "zh.pico_ic", "zh.results", "zh.authors_conclusion",
        "en.pico_p", "en.pico_ic", "en.results", "en.authors_conclusion"}
    assert {key: saved["failures"]["73"][key] for key in ("attempts", "runs", "reason")} == {
        "attempts": 3, "runs": 1, "reason": TOO_SHORT}
    out = capsys.readouterr().out
    assert "文献双语 PMID 71：第 1 次回复没有声明 complete，长度与数字对得上原文，收下 zh.abstract" in out
    assert "PMID 72：第 1 次回复没有声明 complete" not in out and "PMID 73：第 3 次回复后还缺 zh.abstract" in out

    good = FakeLLM()
    app.set_llm(good)
    assert eng.main(["--backfill-i18n"]) == 0
    assert good.requests == [{"zh.abstract": "Original English abstract 73."}]
    assert not read_json(app.store)["failures"] and len(read_json(app.store)["papers"]["73"]["fields"]) == 9


def outside(values):
    """标志写在顶层对象外面：{"translations": <values>} , "complete": true}"""
    return '{"translations": ' + json.dumps(values, ensure_ascii=False) + '} , "complete": true}'


@pytest.mark.parametrize("values, usable, reason, tail", [
    pytest.param(dict(GOOD, extra="额外要求"), {}, "模型输出字段不齐或格式错误", "｜多出没要的键｜complete 写在顶层对象外面",
                 id="extra-translation-key"),
    pytest.param({"zh.title": "The English title", "zh.abstract": "完整中文摘要"}, {"zh.abstract": "完整中文摘要"},
                 "模型输出语言不符", "｜complete 写在顶层对象外面｜缺 ['zh.title']", id="title-in-the-wrong-language"),
])
def test_the_log_shape_says_when_the_flag_was_written_outside_the_object(values, usable, reason, tail):
    got, why, seen, undeclared = eng.translation_reply(outside(values), REQUESTS)
    assert (got, why, undeclared) == (usable, reason, False)
    assert seen.endswith(tail)


def test_numbers_written_as_chinese_numerals_are_asked_again_without_the_flag(capsys):
    # 已知的一道缝：原文 6 个数，译文把其中 4 个写成了汉字，数字这一条会把它当成没译完。这一次不收；模型下一次
    # 回复写了声明（下面第二次）或者把数写成阿拉伯数字，就收。带声明的同样译文照收。
    source = "In phase 1, 14 patients and 10 professionals took part; phase 2 involved 2 patients and 3 professionals."
    numerals = "第一阶段纳入14名患者和10名专业人员；第二阶段由两名患者和三名专业人员参与。"
    assert eng.translation_too_short(numerals, source, "zh")
    llm = script(no_flag({"zh.abstract": numerals}), flagged({"zh.abstract": numerals}))
    assert eng.PaperTranslator(llm).translate(archived_paper("71", abstract_en=source), {"zh.abstract": source}) == (
        {"zh.abstract": numerals}, "", 2)
    assert lines(capsys)[0].endswith(f"｜缺 ['zh.abstract']｜太短 ['zh.abstract']")


def test_the_guard_uses_the_floors_measured_on_the_accepted_translations():
    """下限取自已收下的 1949 篇译文（4931 个字段）的实测——那一次实测的原始输出在仓外（guard-on-real.txt）：
    长度这一条碰不到其中任何一条，数字这一条碰到 3 条。这里只钉下限本身的用法。"""
    assert eng.I18N_NUMBER.findall("p = 0.04，HR 0.71 and 120 of 1,000") == ["0.04", "0.71", "120", "1", "000"]
    assert not eng.translation_too_short("甲" * 15, "A" * 100, "zh")      # 长度比 0.15
    assert eng.translation_too_short("甲" * 14, "A" * 100, "zh")
    assert not eng.translation_too_short("B" * 50, "丙" * 100, "en")      # 长度比 0.5
    assert eng.translation_too_short("B" * 49, "丙" * 100, "en")
    source = "共 120 例，有效 45 例，p = 0.04，HR 0.71，95% CI 0.6-0.9。"                 # 7 个数
    assert not eng.translation_too_short("三组共 120 例，有效 45 例，p = 0.04，HR 0.71。", source, "zh")   # 4 个，过半
    assert eng.translation_too_short("三组共 120 例，有效 45 例。", source, "zh")          # 2 个，不到一半
    assert not eng.translation_too_short("甲" * 300, "共 120 例，有效 45 例。", "zh")      # 原文只有 2 个数：数字这一条不查
