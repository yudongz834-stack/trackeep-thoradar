#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""推送模块回归（2026-11-09 通道①企微群机器人）：
组装（含断粮告警线）＋重试回执（3 发指数退避）＋台账落盘。
"""
import json
import sys
import unittest
import unittest.mock as mock
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import push_notify as pn  # noqa: E402


def _radar(days_ago: int = 0) -> dict:
    day = (date.today() - timedelta(days=days_ago)).isoformat()
    return {
        "generated_at": f"{day} 11:45", "anchor_date": day, "count": 10,
        "papers": [
            {"pmid": "1", "briefing_date": day, "title_zh": "肺癌免疫治疗进展", "url": "https://p/1",
             "journal_abbr": "JTO", "tier": "S", "score_total": 92, "category_label": "肺癌", "curated": True},
            {"pmid": "2", "briefing_date": day, "title_zh": "食管癌微创手术", "url": "https://p/2",
             "journal_abbr": "Ann Surg", "tier": "A", "score_total": 88, "category_label": "食管", "curated": True},
            {"pmid": "3", "briefing_date": (date.fromisoformat(day) - timedelta(days=1)).isoformat(),
             "title_zh": "旧文", "score_total": 99},
        ],
    }


class ComposeDigestTests(unittest.TestCase):
    def test_digest_lists_today_top_sorted(self):
        radar = _radar()
        radar["papers"].reverse()
        c = pn.compose_digest(radar)
        self.assertTrue(c.startswith("# "))
        self.assertIn("今日新收 **2** 篇", c)
        self.assertIn("**今日新收文献（按分数排序）**", c)
        self.assertNotIn("精选", c)
        self.assertNotIn("暂无精选", c)
        self.assertIn("肺癌免疫治疗进展", c)
        i1, i2 = c.index("肺癌免疫治疗"), c.index("食管癌微创")
        self.assertLess(i1, i2, "新收文献应按分数降序")
        self.assertNotIn("旧文", c, "非今日批次不得混入")

    def test_single_score_sorted_list_ignores_curated_grouping(self):
        radar = _radar()
        radar["papers"][0]["curated"] = False
        radar["papers"][0]["score_total"] = 95
        radar["papers"][1]["curated"] = True
        radar["papers"][1]["score_total"] = 80
        for text in (pn.compose_digest(radar), pn.compose_feishu(radar)[1]):
            self.assertNotIn("精选", text)
            self.assertNotIn("暂无精选", text)
            self.assertIn("今日新收文献（按分数排序）", text)
            self.assertLess(text.index("今日新收文献（按分数排序）"), text.index("肺癌免疫治疗"))
            self.assertLess(text.index("肺癌免疫治疗"), text.index("食管癌微创"))

    def test_mixed_scores_sort_numerically_and_keep_ties_and_original_text(self):
        scores = ["9", "bad", "010.50", None, 10.5, -1, 0]
        rows = [{"pmid": str(i), "score_total": score} for i, score in enumerate(scores)]
        rows.append({"pmid": "7"})
        for period in (False, True):
            lines = pn.recommendation_lines(rows, period=period)
            self.assertEqual([line.split("/")[-2] for line in lines[1::2]],
                             ["2", "4", "0", "1", "3", "6", "7", "5"])
            self.assertIn("010.50 分", lines[2])
            self.assertIn("bad 分", lines[8])

    def test_nonfinite_scores_rank_as_zero(self):
        for value in (float("nan"), float("inf"), float("-inf"), "NaN", "inf", "-Infinity", "1e500", []):
            rows = [{"pmid": str(i), "score_total": x} for i, x in enumerate((-1, value, 1))]
            lines = pn.recommendation_lines(rows)
            self.assertEqual([line.split("/")[-2] for line in lines[1::2]], ["2", "1", "0"])

    def test_all_paused_or_unverified_shows_no_recommendable(self):
        radar = _radar()
        radar["papers"][0]["paused"] = True
        radar["papers"][1]["status_stale"] = True
        for text in (pn.compose_digest(radar), pn.compose_feishu(radar)[1]):
            self.assertIn("另有 1 篇存在撤稿或更正警示", text)
            self.assertIn("另有 1 篇撤稿核查滞后", text)
            self.assertIn("今日暂无可推荐文献。", text)
            self.assertNotIn("精选", text)
            self.assertNotIn("新收文献（按分数排序）", text)

    def test_byte_limit_preserves_warning_and_keyword(self):
        radar = _radar()
        radar["papers"][0].update(paused=True)
        radar["papers"][1].update(journal_abbr="刊" * 2000)
        for text in (pn.compose_digest(radar), pn.compose_feishu(radar)[1]):
            self.assertLessEqual(len(text.encode("utf-8")), 4096)
            self.assertIn("另有 1 篇", text)
            self.assertNotIn("肺癌免疫治疗", text)
            self.assertIn("…", text)
            self.assertIn("金雷达出品", text)

    def test_digest_warns_when_stale(self):
        c = pn.compose_digest(_radar(days_ago=5))
        self.assertIn("数据滞后 5 天", c)
        self.assertIn("断粮", c)
        c2 = pn.compose_digest(_radar(days_ago=0))
        self.assertNotIn("断粮", c2)


class FeishuTests(unittest.TestCase):
    def test_card_parts_no_heading_no_italics(self):
        title, body = pn.compose_feishu(_radar())
        self.assertTrue(title.startswith("🫁 胸科雷达"))
        self.assertNotIn("#", body, "lark_md 无标题语法")
        self.assertNotIn("*", body, "lark_md 无斜体，星号必须清掉")
        self.assertIn("肺癌免疫治疗进展", body)
        self.assertIn("[🌐 全量看板](", body, "链接保留")

    def test_card_fail_falls_back_to_text(self):
        calls = {"n": 0}

        def fake(url, payload):
            calls["n"] += 1
            if b"interactive" in payload:   # 卡片被拒（如关键词安全设置拦截）
                return {"code": 19024, "msg": "Key Words Not Found"}
            return {"code": 0, "msg": "success"}

        with mock.patch.object(pn, "_direct_post", fake), \
             mock.patch.object(pn.time, "sleep"):
            r = pn.send_feishu("https://open.feishu.cn/open-apis/bot/v2/hook/abcd", "T", "B")
        self.assertTrue(r["ok"])
        self.assertEqual(r.get("fallback"), "card→text")
        self.assertEqual(calls["n"], 2, "卡片失败后应降级纯文本重发")


class SendWecomTests(unittest.TestCase):
    def test_retry_then_success(self):
        calls = {"n": 0}

        def fake(url, payload):
            calls["n"] += 1
            if calls["n"] < 3:
                raise OSError("net down")
            return {"errcode": 0, "errmsg": "ok"}

        with mock.patch.object(pn, "_direct_post", fake), \
             mock.patch.object(pn.time, "sleep"):
            r = pn.send_wecom("https://qyapi.weixin.qq.com/x?key=abcd1234", "hi")
        self.assertTrue(r["ok"])
        self.assertEqual(r["attempts"], 3)
        self.assertEqual(r["key"], "****1234", "密钥必须掩码只留尾 4 位")

    def test_three_failures_reported(self):
        with mock.patch.object(pn, "_direct_post", mock.Mock(side_effect=OSError("down"))), \
             mock.patch.object(pn.time, "sleep"):
            r = pn.send_wecom("https://qyapi.weixin.qq.com/x?key=zz", "hi")
        self.assertFalse(r["ok"])
        self.assertEqual(r["attempts"], 3)
        self.assertIn("error", r)


if __name__ == "__main__":
    unittest.main()
