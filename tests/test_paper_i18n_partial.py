#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""模型回复按字段收（T1130-I18N 补历史实测后的修正）。

补历史前四轮：成功的文献平均要 1.5 次调用才过，每轮约四百次调用里约三分之一回来后整条作废；作废的原因多数是
「字段不齐或格式错误」，并且集中在一次要翻两个中文字段的文献上。此前一条回复只要少给一个字段，同一次回复里合格的
字段也一起丢掉，下一次再从头全要。现在交了的字段先收下，下一次只向模型要还缺的；读不出来的回复（不是完整 JSON、
没有 translations 这一层）仍是一条也不收。
PI 2026-12-11 令「写完就写完，翻译完不检查」：回复里多出来的键、complete 写成什么都不再让整条作废，写成什么样
也不查。「交没交」的完整规矩逐处钉在 test_paper_i18n_as_written.py。"""
import json
import time
from datetime import date

import pytest

import thoradar_engine as eng
from test_paper_i18n import (FakeLLM, archived_paper, no_network,  # noqa: F401
                             read_json, source_article, translated_response, workspace)

TITLE, ABSTRACT = "Lung cancer study 61", "Original English abstract 61."
REQUESTS = {"zh.title": TITLE, "zh.abstract": ABSTRACT}
GOOD = {"zh.title": "肺癌文献标题", "zh.abstract": "完整中文摘要"}
EVERYTHING = json.dumps({"translations": GOOD}, ensure_ascii=False)[:-1] + ', "complete": true}'


def answer(values, complete=True, **top):
    return json.dumps({"translations": values, "complete": complete, **top}, ensure_ascii=False)


def without(requests, *drop):
    """合格回复，只是少给 drop 里的字段。"""
    return answer({key: text for key, text in json.loads(translated_response(requests))["translations"].items()
                   if key not in drop})


def almost_all(requests):
    """四字段文献的回复：三条合格，少给作者结论的中文。"""
    return without(requests, "zh.authors_conclusion")


def script(*replies):
    """按调用顺序给回复；每一项是现成的文字，或是按本次请求生成回复的函数；用完后重复最后一个。"""
    def respond(requests):
        item = replies[min(len(llm.requests), len(replies)) - 1]
        return item(requests) if callable(item) else item
    llm = FakeLLM(respond)
    return llm


def test_good_fields_are_kept_and_only_the_missing_one_is_asked_again():
    llm = script(answer({"zh.abstract": GOOD["zh.abstract"]}), answer({"zh.title": GOOD["zh.title"]}))
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == (GOOD, "", 2)
    assert llm.requests == [REQUESTS, {"zh.title": TITLE}]
    assert llm.token_limits[1] < llm.token_limits[0]


def test_bare_key_recognised_only_when_it_matches_one_requested_field():
    # PI 2026-12-07「连」批（2026-12-08，主控施工）：模型把 zh.title 答成裸键 title 的键形漂移收编回
    # 原字段（实测这类整条作废把每篇拖成三倍重试）。只收「不带语言前缀、且唯一对上本次要过的字段、
    # 且没撞上正牌键」的键。
    llm = script(answer({"title": GOOD["zh.title"], "abstract": GOOD["zh.abstract"]}))
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == (GOOD, "", 1)
    assert llm.requests == [REQUESTS]

    # 两个同名字段都缺时裸键有歧义：不猜，两个字段都还缺
    both = {"zh.title": TITLE, "en.title": "English title source."}
    llm = script(answer({"title": GOOD["zh.title"]}))
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), both) == (
        {}, "模型输出字段不齐或格式错误", 3)

    # 撞上正牌键的重复答案不算收编：取正牌键，多出来的那个只是不取（正牌在前／裸键在前两个顺序都钉）
    llm = script(answer({"zh.title": GOOD["zh.title"], "title": "另一份题名",
                         "zh.abstract": GOOD["zh.abstract"]}))
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == (GOOD, "", 1)
    llm = script(answer({"title": "另一份题名", "zh.title": GOOD["zh.title"],
                         "zh.abstract": GOOD["zh.abstract"]}))
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == (GOOD, "", 1)


@pytest.mark.parametrize("bad", [
    pytest.param('{"translations":{"zh.abstract":"截断', id="truncated-json"),
    pytest.param("{}", id="empty-object"),
    pytest.param('{"translations": "一段话"}', id="translations-is-not-an-object"),
    pytest.param("[]", id="top-level-list"),
], )
def test_a_reply_that_cannot_be_read_is_rejected_as_a_whole(bad):
    # 不是检查内容，是没交稿：读不出 translations 这一层，一条也不收
    llm = script(bad, EVERYTHING)
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == (GOOD, "", 2)
    assert llm.requests == [REQUESTS, REQUESTS]


@pytest.mark.parametrize("oddity", [
    pytest.param(answer(dict(GOOD, extra="额外要求")), id="extra-key-in-translations"),
    pytest.param(answer(GOOD, note="多出来的顶层键"), id="extra-top-level-key"),
    pytest.param(answer(GOOD, complete=False), id="complete-false"),
    pytest.param(answer(GOOD, complete="true"), id="complete-as-text"),
], )
def test_extra_keys_and_the_complete_flag_no_longer_void_a_reply(oddity):
    # PI 2026-12-11 令翻译完不检查：此前这几种回复整条作废，现在要的字段交了就收，多出来的键不取
    llm = script(oddity)
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == (GOOD, "", 1)
    assert llm.requests == [REQUESTS]


def test_after_three_tries_the_kept_fields_come_back_with_the_reason():
    llm = script(answer({"zh.abstract": GOOD["zh.abstract"]}))
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == (
        {"zh.abstract": GOOD["zh.abstract"]}, "模型输出字段不齐或格式错误", 3)
    assert llm.requests == [REQUESTS, {"zh.title": TITLE}, {"zh.title": TITLE}]


@pytest.mark.parametrize("last, reason", [
    ('{"translations":{}}', "模型输出字段不齐或格式错误"),
    ("not json at all", "模型输出不是完整 JSON"),
])
def test_the_reason_is_that_of_the_last_reply(last, reason):
    llm = script(answer({"zh.abstract": GOOD["zh.abstract"]}), last)
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == (
        {"zh.abstract": GOOD["zh.abstract"]}, reason, 3)


@pytest.mark.parametrize("bad, kept, head", [
    pytest.param(answer({"zh.abstract": GOOD["zh.abstract"]}, note="::warning::injected"),
                 {"zh.abstract": GOOD["zh.abstract"]}, "还缺 zh.title（模型输出字段不齐或格式错误）",
                 id="extra-top-level-key"),
    pytest.param('{"translations": {"zh.abstract": "完整\n::warning::中文摘要"}, "complete": true}',
                 {}, "还缺 zh.title、zh.abstract（模型输出不是完整 JSON）", id="raw-line-break"),
    pytest.param('{"translations": {"zh.abstract": "' + "甲" * 80 + '\n::warning::tail"}, "complete": true}',
                 {}, "还缺 zh.title、zh.abstract（模型输出不是完整 JSON）", id="raw-line-break-only-at-the-end"),
    pytest.param(answer({"zh.abstract": GOOD["zh.abstract"]}, **{"::warning::key": "::warning::value"}),
                 {"zh.abstract": GOOD["zh.abstract"]}, "还缺 zh.title（模型输出字段不齐或格式错误）",
                 id="colons-in-a-top-level-key-and-its-value"),
    pytest.param('{"translations": {"zh.abstract": "完整中文摘要"}, "complete": "::warning::not-true"}',
                 {"zh.abstract": "完整中文摘要"}, "还缺 zh.title（模型输出字段不齐或格式错误）",
                 id="complete-is-text-with-colons"),
    pytest.param('{"translations": {"zh.abstract": "完整\x1b[31m::warning::中文"}, "complete": true}',
                 {}, "还缺 zh.title、zh.abstract（模型输出不是完整 JSON）", id="escape-character"),
    pytest.param('```json\n{"translations":{"zh.abstract":"截断', {}, "还缺 zh.title、zh.abstract（模型输出不是完整 JSON）",
                 id="fenced-and-truncated"),
], )
def test_a_reply_that_leaves_a_field_missing_leaves_exactly_one_clean_line(capsys, bad, kept, head):
    # 读得出来、只是少给了字段：交了的先收下，留一行；读不出来：整条不收，也留一行。三种读不出来的回复里
    # 藏着换行与控制字符，照样只能留下一行干净的日志
    llm = script(bad)
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == (
        kept, "模型输出字段不齐或格式错误" if kept else "模型输出不是完整 JSON", 3)
    # 三次回复就是三行：回复里无论哪里藏着换行，都会多出一行而被这里抓到
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 3 and all(line == line.strip() and "::" not in line and "\x1b" not in line for line in lines)
    said = [line.split("] ", 1)[1] for line in lines]   # 去掉时间戳
    assert all(line.startswith("文献双语 PMID 61：第 ") for line in said)
    assert [line.split("：第 ", 1)[1].split(" 次回复")[0] for line in said] == ["1", "2", "3"]
    assert said[0].startswith(f"文献双语 PMID 61：第 1 次回复后{head}｜")
    if "::" in bad:
        assert "∶warning∶" in said[0]
    for seen in ("回复 ", "开头「", "结尾「"):
        assert seen in said[0]


def test_the_log_line_names_the_shape_of_the_reply(capsys):
    llm = script(answer({"zh.abstract": GOOD["zh.abstract"]}, note="::warning::injected"))
    eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS)
    line = [line for line in capsys.readouterr().out.splitlines() if "PMID 61：第 1 次回复后" in line][0]
    for seen in ("（模型输出字段不齐或格式错误）｜顶层键 ['complete', 'note', 'translations']",
                 "｜complete=True｜译文键 ['zh.abstract']｜回复 ", "∶warning∶injected"):
        assert seen in line


def test_a_reply_the_provider_cut_short_leaves_a_line_too(capsys):
    class CutShort(FakeLLM):
        def chat(self, system, user, max_tokens, *, require_complete=False, deadline=None):
            self.requests.append(json.loads(user))
            if len(self.requests) == 1:
                raise eng.IncompleteLLMResponse
            return translated_response(json.loads(user))

    llm = CutShort()
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == (GOOD, "", 2)
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1 and "文献双语 PMID 61：第 1 次回复没有完整结束，这一条作废" in lines[0]


def test_the_ends_of_an_unparseable_reply_are_logged_on_one_line(capsys):
    fenced = '```json\n{"translations":{"zh.abstract":"截断'
    broken = '{"translations": {"zh.abstract": "完整\n::warning::中文摘要"}, "complete": true}'
    for raw, head in ((fenced, "```json {"), (broken, '{"translations": {"zh.abstract": "完整 ∶warning∶中文摘要"}')):
        llm = script(raw)
        eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS)
        lines = [line for line in capsys.readouterr().out.splitlines() if "PMID 61：第 1 次回复后" in line]
        assert len(lines) == 1 and "（模型输出不是完整 JSON）｜回复 " in lines[0] and f"开头「{head}" in lines[0]


@pytest.mark.parametrize("bad", [
    pytest.param(answer({"zh.abstract": GOOD["zh.abstract"], "::note::" + "译" * 600: "多出来的键"},
                        **{"::warning::" + "键" * 600: "多出来的顶层键"}), id="colons-and-length-in-key-names"),
    pytest.param(answer({"zh.abstract": GOOD["zh.abstract"]}, complete=["长" * 5000] * 3), id="long-complete"),
], )
def test_every_part_of_the_log_line_is_cleaned_and_cut_short(capsys, bad):
    llm = script(bad)
    assert eng.PaperTranslator(llm).translate(archived_paper("61"), REQUESTS) == (
        {"zh.abstract": GOOD["zh.abstract"]}, "模型输出字段不齐或格式错误", 3)
    lines = capsys.readouterr().out.splitlines()
    # 键名和 complete 的取值各留最多 60 个字，整行因此有上限；原样写出来会超过一千字
    assert len(lines) == 3 and all(len(line) < 800 and "::" not in line for line in lines)
    if "warning" in bad:
        assert "∶warning∶键" in lines[0] and "∶note∶译" in lines[0]


def test_backfill_keeps_the_fields_it_got_and_the_next_round_asks_only_for_the_rest(workspace, capsys):
    # T1203-LITSCOPE（主控改检查，2026-12-03，按 Sol 复核改写）：补译请求收题摘＋四段 9 键（口径②③），
    # 旧断言钉的是含 en.ai_note/en.study_type 的旧 4 键集。守的决定不变：已收字段落盘、下一轮只问余项、完成清失败。
    app = workspace
    app.cold("2026-11-29", [archived_paper("62")])
    llm = script(almost_all, lambda requests: "{}", "not json")
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 3
    assert len(llm.requests) == 3 and len(llm.requests[0]) == 9
    assert all(set(requests) == {"zh.authors_conclusion"} for requests in llm.requests[1:])
    saved = read_json(app.store)
    assert set(saved["papers"]["62"]["fields"]) == {
        "zh.abstract", "zh.pico_p", "zh.pico_ic", "zh.results",
        "en.pico_p", "en.pico_ic", "en.results", "en.authors_conclusion"}
    assert {key: saved["failures"]["62"][key] for key in ("attempts", "runs", "reason")} == {
        "attempts": 3, "runs": 1, "reason": "模型输出不是完整 JSON"}
    out = capsys.readouterr().out
    assert "PMID 62：本轮未齐（模型输出不是完整 JSON），累计翻译调用 3 次、未齐 1 轮" in out
    assert "本轮补齐 0 篇，剩余 1 篇，失败 1 篇" in out

    app.set_llm(FakeLLM())
    assert eng.main(["--backfill-i18n"]) == 0
    assert app.store and read_json(app.store)["papers"]["62"]["fields"]["zh.authors_conclusion"]
    assert not read_json(app.store)["failures"]


def test_backfill_counts_on_across_rounds_while_a_paper_is_only_partly_done(workspace, capsys):
    # T1203-LITSCOPE（主控改检查，2026-12-03，按 Sol 复核改写）：样件交付按新 9 键集计数；
    # 守的决定不变：分轮落盘的字段数对得上、下一轮只问缺项、失败计数跨轮累积不清零。
    app = workspace
    app.cold("2026-11-29", [archived_paper("65")])
    app.set_llm(script(lambda requests: without(requests, "zh.authors_conclusion", "en.results"),
                       lambda requests: "{}"))
    assert eng.main(["--backfill-i18n"]) == 3
    assert "本轮补齐 0 篇，剩余 1 篇，失败 1 篇，新存译文 7 条" in capsys.readouterr().out
    llm = script(almost_all, lambda requests: "{}")
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 3
    assert "本轮补齐 0 篇，剩余 1 篇，失败 1 篇，新存译文 1 条" in capsys.readouterr().out
    asked = [sorted(requests) for requests in llm.requests]
    assert asked == [["en.results", "zh.authors_conclusion"], ["zh.authors_conclusion"], ["zh.authors_conclusion"]]
    saved = read_json(app.store)
    assert set(saved["papers"]["65"]["fields"]) == {
        "zh.abstract", "zh.pico_p", "zh.pico_ic", "zh.results",
        "en.pico_p", "en.pico_ic", "en.results", "en.authors_conclusion"}
    failure = saved["failures"]["65"]
    assert (failure["attempts"], failure["runs"]) == (6, 2)   # 两轮都存下过字段，累计次数没有被清零


def test_backfill_deadline_keeps_the_fields_a_paper_gained_before_the_round_ended(workspace):
    app = workspace
    app.cold("2026-11-29", [archived_paper("64")])
    app.set_llm(script(lambda requests: "{}"))
    assert eng.main(["--backfill-i18n"]) == 3                      # 前一轮整篇没成，留下失败记录：3 次、1 轮
    asked = []

    def respond(requests):
        asked.append(sorted(requests))
        if len(requests) == 1:            # 第二次只要作者结论，这一回一直等到本轮到点以后很久
            time.sleep(4)
        return almost_all(requests)

    app.set_llm(FakeLLM(respond))
    started = time.monotonic()
    assert eng.main(["--backfill-i18n", "--i18n-max-minutes", "0.01"]) == 3
    # 本轮限时 0.6 秒：到点就走，不等那一次还没回来的调用（它要 4 秒才回）
    assert 0.5 < time.monotonic() - started < 2.5
    assert asked[0] == ["en.authors_conclusion", "en.pico_ic", "en.pico_p", "en.results",
                        "zh.abstract", "zh.authors_conclusion", "zh.pico_ic", "zh.pico_p", "zh.results"]
    saved = read_json(app.store)
    assert set(saved["papers"]["64"]["fields"]) == {
        "zh.abstract", "zh.pico_p", "zh.pico_ic", "zh.results",
        "en.pico_p", "en.pico_ic", "en.results", "en.authors_conclusion"}
    assert (saved["failures"]["64"]["attempts"], saved["failures"]["64"]["runs"]) == (3, 1)   # 到点这一轮不记失败，也不抹掉以前的记录
    llm = FakeLLM()
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 0
    assert len(llm.requests) == 1 and set(llm.requests[0]) == {"zh.authors_conclusion"}
    assert not read_json(app.store)["failures"]


def test_nightly_keeps_partial_progress_and_goes_on_counting_until_the_paper_settles(workspace, capsys):
    # T1203-LITSCOPE（主控改检查，2026-12-07，PI 令废除「不全不出」）：旧断言钉「不齐不上站、站面字节不动」。
    # 守的决定不变：逐夜落盘的字段不丢、失败计数跨夜累积、恢复后只补缺项、最终清账；
    # 新规矩：缺段照发——首页当天就见这篇，缺的字段空着，补齐后滚动窗里全。
    app = workspace
    app.articles = [source_article("63")]
    app.set_llm(script(lambda requests: without(requests, "zh.authors_conclusion", "en.results"),
                       lambda requests: "{}"))
    assert app.run_daily() == 0
    saved = read_json(app.store)
    assert set(saved["papers"]["63"]["fields"]) == {
        "zh.abstract", "zh.pico_p", "zh.pico_ic", "zh.results",
        "en.pico_p", "en.pico_ic", "en.authors_conclusion"}
    assert (saved["failures"]["63"]["attempts"], saved["failures"]["63"]["runs"]) == (3, 1)
    row = app.home()["papers"][0]
    assert row["pmid"] == "63" and not row["i18n"]["zh"].get("authors_conclusion") and not row["i18n"]["en"].get("results")

    # 第二晚：en.results 这次交了，zh.authors_conclusion 还是没交——这一篇仍然没齐，累计次数要接着数
    app.current_date = date(2026, 12, 1)
    asked = []

    def record(requests):
        asked.append(sorted(requests))
        return without(requests, "zh.authors_conclusion")

    app.set_llm(FakeLLM(record))
    assert app.run_daily() == 0
    assert asked == [["en.results", "zh.authors_conclusion"], ["zh.authors_conclusion"], ["zh.authors_conclusion"]]
    saved = read_json(app.store)
    assert set(saved["papers"]["63"]["fields"]) == {
        "zh.abstract", "zh.pico_p", "zh.pico_ic", "zh.results",
        "en.pico_p", "en.pico_ic", "en.results", "en.authors_conclusion"}
    failure = saved["failures"]["63"]
    assert (failure["attempts"], failure["runs"], failure["reason"]) == (6, 2, "模型输出字段不齐或格式错误")
    assert app.home()["papers"][0]["pmid"] == "63"

    app.current_date = date(2026, 12, 2)
    llm = FakeLLM()
    app.set_llm(llm)
    assert app.run_daily() == 0
    assert len(llm.requests) == 1 and set(llm.requests[0]) == {"zh.authors_conclusion"}
    assert [paper["pmid"] for paper in app.home()["papers"]] == ["63"]
    assert "63" not in read_json(app.store)["failures"]
