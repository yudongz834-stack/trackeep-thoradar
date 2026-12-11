#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""补历史不再每轮重翻同一批失败篇（T1203 补齐尾巴实测，2026-12-11）。

2026-12-11 的失败账：211 篇里 192 篇已未齐 8 轮以上（最多 136 轮，中位 92 轮；这一批累计已调模型 49101 次）。
此前补历史每一轮都从待补清单的头上一路重翻，每失败一篇调模型 3 次，一轮 45 分钟被这约 200 篇吃掉大半，
没翻过的约 91 篇排不上——最近 3 班 12 轮里 9 轮只补 0 到 3 篇。
这里钉的决定：没翻过的先翻；翻过没成的按未齐轮数从少到多排在后面；未齐满 8 轮的不再自动重试，也不计入「剩余」
（否则只要还有翻不过去的篇，补历史就永远收不了口）；失败记录与已收下的字段原样留着，清掉失败记录才会再翻。
三条边界（T1203-PARK-R1 独立复核查出后补钉）：①这里的「轮」只数向模型要过的轮——查表缺登记的篇不向模型要、不计轮、
不适用上限，窗口里还有这种篇时收不了口（等人补对照表），补上之后照常排队；②当夜那条路（日报里的就地补译）不用这个上限；
③停翻停的只是向模型要，复用双语摘要那条不要模型的路照走，补齐了才算翻成；
④验收口径换了版本（I18N_RULE_VERSION 加一）：旧口径下记的失败不作数，那一篇排在没翻过的后面重新要、重新计轮。"""
import re
from datetime import date
from pathlib import Path

import pytest

import thoradar_engine as eng
from test_paper_i18n import (FakeLLM, archived_paper, no_network,  # noqa: F401
                             read_json, source_article, workspace, write_json)
from test_paper_i18n_partial import almost_all, script

CAP = eng.I18N_BACKFILL_PARK_ROUNDS
WORKFLOW = Path(eng.__file__).resolve().parent / ".github" / "workflows" / "i18n_backfill.yml"


def seed(app, rounds, papers=None):
    """直接写失败账：这些篇在现行验收口径下已经未齐了多少轮（每轮 3 次调用）。"""
    write_json(app.store, {"papers": papers or {}, "failures": {
        pmid: {"first_day": "2026-11-01", "last_day": "2026-11-29", "attempts": 3 * runs, "runs": runs,
               "mode": "backfill", "reason": "模型输出语言不符", "rule": eng.I18N_RULE_VERSION}
        for pmid, runs in rounds.items()}})


def old_rule(runs, with_version=True):
    """旧验收口径下记的失败：rule 比现行口径小。真实失败账里的旧记录根本没有 rule 这一项（with_version=False）。"""
    record = {"first_day": "2026-11-01", "last_day": "2026-11-29", "attempts": 3 * runs, "runs": runs,
              "mode": "backfill", "reason": "四段数字无题摘依据"}
    if with_version:
        record["rule"] = eng.I18N_RULE_VERSION - 1
    return record


def asked(llm):
    """按问模型的先后，列出每一回问的是哪一篇（摘要请求的末尾带着篇号）。"""
    return [re.search(r"(\d+)\.?$", request["zh.abstract"]).group(1) for request in llm.requests]


def summary(capsys):
    lines = [line for line in capsys.readouterr().out.splitlines() if "本轮补齐" in line]
    assert len(lines) == 1
    return lines[0].split("] ", 1)[1]            # 去掉时间戳


def test_eight_failed_rounds_is_the_limit_and_it_comes_from_the_progress_history():
    assert CAP == 8


def test_a_paper_that_has_failed_eight_rounds_is_not_asked_again_and_the_round_can_close(workspace, capsys):
    app = workspace
    app.cold("2026-11-29", [archived_paper("77")])
    app.set_llm(script(lambda requests: "{}"))
    assert eng.main(["--backfill-i18n"]) == 3
    assert (read_json(app.store)["failures"]["77"]["runs"],
            read_json(app.store)["failures"]["77"]["attempts"]) == (1, 3)
    assert "本轮补齐 0 篇，剩余 1 篇，失败 1 篇，新存译文 0 条" in summary(capsys)
    # 补上前面七轮的账：这一篇已经连续八轮没翻成
    state = read_json(app.store)
    state["failures"]["77"].update(runs=CAP, attempts=3 * CAP)
    write_json(app.store, state)

    llm = FakeLLM()
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 0
    assert llm.requests == []
    assert summary(capsys) == (f"补历史：本轮补齐 0 篇，剩余 0 篇，失败 0 篇；另有 1 篇未齐已满 {CAP} 轮，"
                               "不再自动重试（失败记录清掉后才会再翻），新存译文 0 条")
    assert read_json(app.store)["failures"] == state["failures"]      # 失败记录原样留着，一笔没动
    assert eng.main(["--backfill-i18n", "--cached-abstracts-only"]) == 0


def test_a_paper_is_asked_until_its_eighth_failed_round_and_keeps_what_it_gained(workspace, capsys):
    app = workspace
    app.cold("2026-11-29", [archived_paper("76")])
    seed(app, {"76": CAP - 1})
    # 第一次回复合格但少一项，后两次答不出完整 JSON：八个字段收下，这一篇仍未齐
    app.set_llm(script(almost_all, lambda requests: "{}"))
    assert eng.main(["--backfill-i18n"]) == 3                     # 差一轮才满：这一轮照常问
    assert len(read_json(app.store)["papers"]["76"]["fields"]) == 8
    record = read_json(app.store)["failures"]["76"]
    assert (record["runs"], record["attempts"]) == (CAP, 3 * (CAP - 1) + 3)
    assert "本轮补齐 0 篇，剩余 1 篇，失败 1 篇，新存译文 8 条" in summary(capsys)

    llm = FakeLLM()
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 0                     # 满了：下一轮不再问，也不再计入剩余
    assert llm.requests == []
    assert len(read_json(app.store)["papers"]["76"]["fields"]) == 8


def test_clearing_the_failure_record_is_how_a_parked_paper_is_asked_again(workspace, capsys):
    app = workspace
    app.cold("2026-11-29", [archived_paper("76")])
    seed(app, {"76": CAP})
    llm = FakeLLM()
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 0 and llm.requests == []

    # 对照表或模型提示改好之后：清掉这一篇的失败记录，它就回到队首被重新翻
    state = read_json(app.store)
    del state["failures"]["76"]
    write_json(app.store, state)
    assert eng.main(["--backfill-i18n"]) == 0
    assert asked(llm) == ["76"]
    assert read_json(app.store)["papers"]["76"]["fields"]["zh.authors_conclusion"]
    assert read_json(app.store)["failures"] == {}


def test_papers_never_attempted_go_first_then_the_least_failed(workspace, monkeypatch, capsys):
    app = workspace
    monkeypatch.setattr(eng, "PAPER_WORKERS", 1)                  # 一个工人：问模型的顺序就是排队顺序
    app.cold("2026-11-28", [archived_paper("71", "2026-11-28"), archived_paper("75", "2026-11-28")])
    app.cold("2026-11-29", [archived_paper("73"), archived_paper("72"), archived_paper("74")])
    seed(app, {"72": 1, "73": 3, "75": 1})
    llm = FakeLLM()
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 0
    # 没翻过的两篇按日期从新到旧排在最前；翻过没成的按未齐轮数从少到多排在后面，轮数相同的仍按日期从新到旧
    assert asked(llm) == ["74", "71", "72", "75", "73"]
    assert "本轮补齐 5 篇，剩余 0 篇，失败 0 篇，新存译文 45 条" in summary(capsys)
    assert read_json(app.store)["failures"] == {}


def test_the_round_summary_still_feeds_the_two_numbers_the_workflow_reads(workspace, capsys):
    # 工作流靠两条 sed 从这一行里读「本轮补齐多少篇」「新存译文多少条」来决定续不续轮；这里拿工作流自己的写法来读。
    patterns = re.findall(r"sed -n 's/(\.[^\n]*?)/\\1/p'", WORKFLOW.read_text(encoding="utf-8"))
    assert len(patterns) == 2
    app = workspace
    app.cold("2026-11-28", [archived_paper("81", "2026-11-28"), archived_paper("82", "2026-11-28")])
    seed(app, {"82": CAP})
    app.set_llm(FakeLLM())
    assert eng.main(["--backfill-i18n"]) == 0
    line = summary(capsys)
    read = [re.sub(pattern.replace("\\(", "(").replace("\\)", ")"), r"\1", line) for pattern in patterns]
    assert read == ["1", "9"]


def test_a_paper_held_by_an_unregistered_lookup_does_not_count_rounds_and_is_asked_once_registered(
        workspace, monkeypatch, capsys):
    app = workspace
    monkeypatch.setattr(eng, "PAPER_WORKERS", 1)
    app.cold("2026-11-29", [archived_paper("78"), archived_paper("79"), archived_paper("80")])
    seed(app, {"79": CAP - 1, "80": CAP})          # 79 真的失败过七轮；80 已经满八轮；78 从没要过
    original = eng.PaperI18nStore.prepare
    unregistered = ["新分区"]                       # 对照表里还没有这个分区：这三篇查表都报「没有登记英文说法」

    def prepare(self, paper):
        if unregistered and str(paper["pmid"]) in ("78", "79", "80"):
            raise eng.PaperI18nUnmapped("zone", unregistered[0])
        return original(self, paper)

    monkeypatch.setattr(eng.PaperI18nStore, "prepare", prepare)
    llm = FakeLLM()
    app.set_llm(llm)
    for round_no in range(CAP + 1):                # 对照表一直没补：卡了九轮，比上限还多一轮
        assert eng.main(["--backfill-i18n", "--cached-abstracts-only"]) == 3
        if round_no < CAP:
            capsys.readouterr()
    held_line = summary(capsys)                    # 这种篇不进停翻：收不了口，收尾行点名等人补对照表
    assert "本轮补齐 0 篇，剩余 3 篇，失败 0 篇（其中 3 篇有字段没登记英文说法，补上对照表后才会再翻），新存译文 0 条" in held_line
    assert llm.requests == []
    held = read_json(app.store)["failures"]
    assert {pmid: (rec["runs"], rec["attempts"]) for pmid, rec in held.items()} == {
        "78": (0, 0), "79": (CAP - 1, 3 * (CAP - 1)), "80": (CAP, 3 * CAP)}      # 没向模型要过的轮不记
    assert all("没有登记英文说法" in rec["reason"] for rec in held.values())
    # 对照表补上之后：从没要过的排最前，七轮的跟上；已经满八轮的那一篇按停翻处理，不再要
    unregistered.clear()
    llm = FakeLLM()
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 0
    assert asked(llm) == ["78", "79"]
    assert summary(capsys) == (f"补历史：本轮补齐 2 篇，剩余 0 篇，失败 0 篇；另有 1 篇未齐已满 {CAP} 轮，"
                               "不再自动重试（失败记录清掉后才会再翻），新存译文 18 条")
    assert set(read_json(app.store)["failures"]) == {"80"}


def test_a_parked_paper_can_still_be_completed_by_the_model_free_shortcut(workspace, capsys):
    app = workspace
    english = ("OBJECTIVE: We aimed to compare survival outcomes between two treatment groups. "
               "METHODS: We conducted a prospective cohort study of adults with lung cancer. "
               "RESULTS: Treatment was associated with improved survival compared with control. "
               "CONCLUSIONS: The treatment improved survival and warrants further evaluation.")
    chinese = ("目的：我们的目的是比较两组治疗方案的生存结局。"
               "方法：我们开展了一项针对肺癌成人的前瞻性队列研究。"
               "结果：与对照组相比，治疗组生存结局有所改善。"
               "结论：治疗改善了生存结局，值得进一步评估。")
    app.cold("2026-11-29", [archived_paper("78", abstract_en=english)])
    seed(app, {"78": CAP}, {"78": {"briefing_date": "2026-11-29", "fields": {"zh.abstract": {
        "source_sha256": eng.translation_source_hash(english), "text": chinese}}}})
    llm = FakeLLM()
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 0
    state = read_json(app.store)
    assert llm.requests == [] and state["failures"] == {}            # 没问模型；补齐了，失败账随之清掉
    assert len(state["papers"]["78"]["fields"]) == 9
    assert "本轮补齐 1 篇，剩余 0 篇，失败 0 篇，新存译文 8 条" in summary(capsys)


def test_the_nightly_path_does_not_use_the_limit_a_parked_paper_is_still_asked_at_night(workspace, capsys):
    app = workspace
    app.articles = [source_article("78")]
    app.set_llm(FakeLLM(lambda requests: "{}"))      # 当夜没翻成：留下一份带源草稿的失败记录
    assert app.run_daily() == 0
    state = read_json(app.store)
    state["failures"]["78"].update(runs=CAP, attempts=3 * CAP)
    write_json(app.store, state)
    before = read_json(app.store)["failures"]["78"]

    llm = FakeLLM()
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 0        # 补历史：满了八轮，不要，记录原样
    assert llm.requests == [] and read_json(app.store)["failures"]["78"] == before
    capsys.readouterr()

    app.current_date = date(2026, 12, 1)             # 第二天夜里：当夜那条路照旧向模型要，并且补齐
    llm = FakeLLM()
    app.set_llm(llm)
    assert app.run_daily() == 0
    asked_at_night = [re.search(r"(\d+)\.?$", request["zh.abstract"]).group(1)
                      for request in llm.requests if "zh.abstract" in request]
    assert "78" in asked_at_night and "78" not in read_json(app.store)["failures"]


def test_failures_recorded_under_an_old_rule_are_asked_again_after_the_papers_never_asked(workspace, monkeypatch, capsys):
    app = workspace
    monkeypatch.setattr(eng, "PAPER_WORKERS", 1)
    app.cold("2026-11-29", [archived_paper(pmid) for pmid in ("78", "79", "80", "81")])
    write_json(app.store, {"papers": {}, "failures": {
        "79": {**old_rule(2), "rule": eng.I18N_RULE_VERSION},     # 现行口径下失败过两轮
        "80": old_rule(CAP),                                       # 旧口径下已满八轮
        "81": old_rule(CAP, with_version=False)}})                 # 没写口径的旧记录
    llm = FakeLLM(lambda requests: "{}")            # 毛病还在：三稿都不合格
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 3
    order = asked(llm)
    assert [pmid for index, pmid in enumerate(order) if pmid not in order[:index]] == ["78", "80", "81", "79"]   # 每篇问三次，只看头一回
    assert "本轮补齐 0 篇，剩余 4 篇，失败 4 篇，新存译文 0 条" in summary(capsys)
    after = {pmid: (rec["runs"], rec["attempts"], rec["rule"]) for pmid, rec in read_json(app.store)["failures"].items()}
    assert after == {"78": (1, 3, eng.I18N_RULE_VERSION), "79": (3, 9, eng.I18N_RULE_VERSION),
                     "80": (1, 3 * CAP + 3, eng.I18N_RULE_VERSION),   # 轮数从头计，累计调用次数接着累加
                     "81": (1, 3 * CAP + 3, eng.I18N_RULE_VERSION)}


def test_a_paper_asked_again_under_the_new_rule_gets_a_full_eight_round_budget(workspace, capsys):
    app = workspace
    app.cold("2026-11-29", [archived_paper("78")])
    write_json(app.store, {"papers": {}, "failures": {"78": old_rule(CAP)}})
    app.set_llm(FakeLLM(lambda requests: "{}"))
    for round_no in range(CAP):                    # 新口径下连败八轮：每一轮都照常要
        assert eng.main(["--backfill-i18n"]) == 3
        if round_no < CAP - 1:
            capsys.readouterr()
    assert "本轮补齐 0 篇，剩余 1 篇，失败 1 篇，新存译文 0 条" in summary(capsys)
    llm = FakeLLM()
    app.set_llm(llm)
    assert eng.main(["--backfill-i18n"]) == 0 and llm.requests == []     # 第九轮：满了八轮，不再要


@pytest.mark.parametrize("rule", [2.0, "2", True, [2], 0, -1, None],
                         ids=["float", "string", "bool", "list", "zero", "negative", "null"])
def test_a_rule_that_is_not_a_positive_integer_is_a_format_error(workspace, rule):
    # T1203-TREAT-R3A 独立复核 F3：2.0 会因为等于 2 被当成现行口径直接停翻；"2"、true 这类也不该悄悄当成旧口径。
    # 这一项只由引擎自己写（整数），别的东西混进来就是文件坏了，照既有做法整份不收、保留原文件
    write_json(workspace.store, {"papers": {}, "failures": {"76": {**old_rule(CAP), "rule": rule}}})
    with pytest.raises(eng.PaperI18nError, match="失败记录格式错误"):
        eng.PaperI18nStore(workspace.store)


@pytest.mark.parametrize("rule", [1, 2, 7], ids=["first", "current", "later"])
def test_every_positive_integer_rule_loads_and_is_kept_as_written(workspace, rule):
    write_json(workspace.store, {"papers": {}, "failures": {"76": {**old_rule(CAP), "rule": rule}}})
    assert eng.PaperI18nStore(workspace.store).failures["76"]["rule"] == rule
