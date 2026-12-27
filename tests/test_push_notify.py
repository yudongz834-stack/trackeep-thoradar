#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""推送模块回归：日报/周报/月报双通道组装、核心刊静默提醒、重试掩码与无 push_log 落盘。"""
import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock as mock
from contextlib import redirect_stdout
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.common import bj_today  # noqa: E402
from tools import notify_common as nc, push_notify as pn  # noqa: E402


def _radar(days_ago: int = 0) -> dict:
    day = (bj_today() - timedelta(days=days_ago)).isoformat()
    return {
        "generated_at": f"{day} 11:45", "anchor_date": day, "count": 10,
        "papers": [
            {"pmid": "1", "briefing_date": day, "title_zh": "肺癌免疫治疗进展", "url": "https://p/1",
             "journal_abbr": "JTO", "tier": "S", "score_total": 92, "category_label": "肺癌"},
            {"pmid": "2", "briefing_date": day, "title_zh": "食管癌微创手术", "url": "https://p/2",
             "journal_abbr": "Ann Surg", "tier": "A", "score_total": 88, "category_label": "食管"},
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

    def test_single_score_sorted_list_ignores_legacy_curated(self):
        radar = _radar()
        radar["papers"][0]["score_total"] = 95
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

    def test_byte_limit_preserves_warning_health_and_keyword(self):
        radar = _radar()
        radar["papers"][0].update(paused=True)
        radar["papers"][1].update(journal_abbr="刊" * 2000)
        alert = "⚠️ 核心刊静默提醒（≥100天未命中，共 1 本）：Mediastinum"
        for text in (pn.compose_digest(radar, health_line=alert), pn.compose_feishu(radar, health_line=alert)[1]):
            self.assertLessEqual(len(text.encode("utf-8")), 4096)
            self.assertIn("另有 1 篇", text)
            self.assertNotIn("肺癌免疫治疗", text)
            self.assertIn("…", text)
            self.assertIn("Mediastinum", text)
            self.assertIn("金雷达出品", text)

    def test_digest_warns_when_stale(self):
        c = pn.compose_digest(_radar(days_ago=5))
        self.assertIn("数据滞后 5 天", c)
        self.assertIn("断粮", c)
        c2 = pn.compose_digest(_radar(days_ago=0))
        self.assertNotIn("断粮", c2)

    def test_lag_and_health_default_to_beijing_today(self):
        fixed_bj = date(2027, 3, 10)
        radar = {
            "generated_at": "2027-03-07 08:00",
            "anchor_date": "2027-03-07",
            "papers": [],
        }
        with mock.patch.object(pn, "bj_today", return_value=fixed_bj):
            c = pn.compose_digest(radar)
        self.assertIn("数据滞后 3 天", c)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "data").mkdir(parents=True, exist_ok=True)
            (root / "config").mkdir(parents=True, exist_ok=True)
            (root / "config/journals_taxonomy.json").write_text(
                json.dumps({"journals": [{"iso_abbr": "BJTestJ", "pool": "official"}]}), encoding="utf-8"
            )
            (root / "data/journal_health.json").write_text(
                json.dumps({"BJTestJ": (fixed_bj - timedelta(days=100)).isoformat()}), encoding="utf-8"
            )
            with mock.patch.object(nc, "bj_today", return_value=fixed_bj):
                line = nc.journal_health_red_line(root)
            self.assertIn("BJTestJ", line)


class JournalHealthRedLineTests(unittest.TestCase):
    def _setup_root(self, tmp: Path, health: dict, journals: list) -> None:
        (tmp / "data").mkdir(parents=True, exist_ok=True)
        (tmp / "config").mkdir(parents=True, exist_ok=True)
        (tmp / "data/journal_health.json").write_text(json.dumps(health), encoding="utf-8")
        (tmp / "config/journals_taxonomy.json").write_text(json.dumps({"journals": journals}), encoding="utf-8")

    def test_official_100_day_threshold_and_extension_ignored(self):
        today = date(2026, 12, 27)
        journals = [
            {"iso_abbr": "At100", "pool": "official"},
            {"iso_abbr": "At99", "pool": "official"},
            {"iso_abbr": "ExtOld", "pool": "extension"},
            {"iso_abbr": "UnseenOfficial", "pool": "official"},
        ]
        health = {
            "At100": (today - timedelta(days=100)).isoformat(),
            "At99": (today - timedelta(days=99)).isoformat(),
            "ExtOld": (today - timedelta(days=200)).isoformat(),
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._setup_root(root, health, journals)
            line = nc.journal_health_red_line(root, today=today)
            self.assertIn("At100", line)
            self.assertNotIn("At99", line)
            self.assertNotIn("ExtOld", line)
            self.assertNotIn("UnseenOfficial", line)
            self.assertIn("共 1 本", line)

    def test_healthy_or_missing_files_return_empty_string(self):
        today = date(2026, 12, 27)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.assertEqual(nc.journal_health_red_line(root, today=today), "")
            self._setup_root(root, {"JTO": today.isoformat()}, [{"iso_abbr": "JTO", "pool": "official"}])
            self.assertEqual(nc.journal_health_red_line(root, today=today), "")

    def test_bad_date_and_more_than_eight_truncated(self):
        today = date(2026, 12, 27)
        journals = [{"iso_abbr": f"J{i:02d}", "pool": "official"} for i in range(10)]
        health = {f"J{i:02d}": (today - timedelta(days=120)).isoformat() for i in range(9)}
        health["J09"] = "not-a-date"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._setup_root(root, health, journals)
            line = nc.journal_health_red_line(root, today=today)
            self.assertIn("共 10 本", line)
            self.assertTrue(line.endswith("…"))


class FeishuAndWecomTests(unittest.TestCase):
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
            if b"interactive" in payload:
                return {"code": 19024, "msg": "Key Words Not Found"}
            return {"code": 0, "msg": "success"}

        with mock.patch.object(nc, "_direct_post", fake), \
             mock.patch.object(nc.time, "sleep"):
            r = nc.send_feishu("https://open.feishu.cn/open-apis/bot/v2/hook/abcd", "T", "B")
        self.assertTrue(r["ok"])
        self.assertEqual(r.get("fallback"), "card→text")
        self.assertEqual(calls["n"], 2, "卡片失败后应降级纯文本重发")

    def test_wecom_retry_then_success(self):
        calls = {"n": 0}

        def fake(url, payload):
            calls["n"] += 1
            if calls["n"] < 3:
                raise OSError("net down")
            return {"errcode": 0, "errmsg": "ok"}

        with mock.patch.object(nc, "_direct_post", fake), \
             mock.patch.object(nc.time, "sleep"):
            r = nc.send_wecom("https://qyapi.weixin.qq.com/x?key=abcd1234", "hi")
        self.assertTrue(r["ok"])
        self.assertEqual(r["attempts"], 3)
        self.assertEqual(r["key"], "****1234", "密钥必须掩码只留尾 4 位")

    def test_wecom_three_failures_reported(self):
        with mock.patch.object(nc, "_direct_post", mock.Mock(side_effect=OSError("down"))), \
             mock.patch.object(nc.time, "sleep"):
            r = nc.send_wecom("https://qyapi.weixin.qq.com/x?key=zz", "hi")
        self.assertFalse(r["ok"])
        self.assertEqual(r["attempts"], 3)
        self.assertIn("error", r)


class PushNotifyCLITests(unittest.TestCase):
    def _seed_api(self, root: Path) -> None:
        today = bj_today().isoformat()
        api = root / "api/v1"
        api.mkdir(parents=True, exist_ok=True)
        (root / "data").mkdir(parents=True, exist_ok=True)
        (root / "config").mkdir(parents=True, exist_ok=True)
        (root / "config/journals_taxonomy.json").write_text(
            json.dumps({"journals": [{"iso_abbr": "QuietJ", "pool": "official"}]}), encoding="utf-8"
        )
        (root / "data/journal_health.json").write_text(
            json.dumps({"QuietJ": (bj_today() - timedelta(days=120)).isoformat()}), encoding="utf-8"
        )
        paper_ok = {
            "pmid": "101", "briefing_date": today, "title_zh": "可推荐论文",
            "journal_abbr": "JTO", "tier": "A", "score_total": 85,
            "category_label": "肺癌外科与围术期", "url": "https://pubmed.ncbi.nlm.nih.gov/101/",
            "publish_state": "full", "status": {"kind": "ok", "impact_known": True},
        }
        paper_paused = {
            **paper_ok, "pmid": "102", "title_zh": "已停读论文", "score_total": 99,
            "publish_state": "degraded", "status": {"kind": "retracted", "impact_known": False},
        }
        (api / "daily.json").write_text(json.dumps({
            "date": today, "window_days": 1, "generated_at": f"{today} 06:00",
            "count": 2, "papers": [paper_ok, paper_paused],
        }, ensure_ascii=False), encoding="utf-8")
        for mode, period in (("weekly", "周报（12-07~12-13）"), ("monthly", "月报（2026-11）")):
            (api / f"{mode}.json").write_text(json.dumps({
                "period": period, "period_start": "2026-12-07", "period_end": "2026-12-13",
                "generated_at": f"{today} 06:00", "count": 2, "papers": [paper_ok, paper_paused],
            }, ensure_ascii=False), encoding="utf-8")

    def test_daily_weekly_monthly_dual_channel_and_no_push_log(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._seed_api(root)
            sent = []

            def fake_feishu(hook, title, body):
                sent.append(("feishu", title, body))
                return {"ok": True, "attempts": 1, "key": "****1111"}

            def fake_wecom(hook, content):
                sent.append(("wecom", content))
                return {"ok": True, "attempts": 1, "key": "****2222"}

            env = {"FEISHU_WEBHOOK": "https://feishu.invalid/1111", "WECOM_WEBHOOK": "https://wecom.invalid/2222"}
            with mock.patch.dict(os.environ, env, clear=False), \
                 mock.patch.object(nc, "send_feishu", fake_feishu), \
                 mock.patch.object(nc, "send_wecom", fake_wecom):
                for mode in ("daily", "weekly", "monthly"):
                    buf = io.StringIO()
                    with redirect_stdout(buf):
                        rc = pn.main(["--mode", mode, "--root", str(root)])
                    self.assertEqual(rc, 0)
                    receipts = [json.loads(line) for line in buf.getvalue().splitlines()]
                    self.assertEqual([(r["mode"], r["channel"], r["ok"]) for r in receipts],
                                     [(mode, "feishu", True), (mode, "wecom", True)])

            self.assertFalse((root / "data/push_log.json").exists(), "不再写 data/push_log.json")
            # 日报带核心刊静默提醒，周报月报不重复附核心刊静默提醒，且三者均排除停读篇
            daily_feishu = sent[0][2]
            daily_wecom = sent[1][1]
            self.assertIn("QuietJ", daily_feishu)
            self.assertIn("QuietJ", daily_wecom)
            self.assertNotIn("已停读论文", daily_feishu)
            self.assertIn("可推荐论文", daily_feishu)
            weekly_feishu = sent[2][2]
            monthly_wecom = sent[5][1]
            self.assertNotIn("QuietJ", weekly_feishu)
            self.assertIn("可推荐论文", weekly_feishu)
            self.assertNotIn("已停读论文", weekly_feishu)
            self.assertTrue(monthly_wecom.startswith("# 🫁 胸科雷达 · 月报（2026-11）"))

    def test_dry_run_all_modes_never_sends(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._seed_api(root)
            with mock.patch.object(nc, "_direct_post", side_effect=AssertionError("must not post")):
                for mode in ("daily", "weekly", "monthly"):
                    buf = io.StringIO()
                    with redirect_stdout(buf):
                        rc = pn.main(["--mode", mode, "--dry-run", "--root", str(root)])
                    self.assertEqual(rc, 0)
                    out = buf.getvalue()
                    self.assertIn(f"mode={mode}", out)
                    self.assertIn("不发送", out)


if __name__ == "__main__":
    unittest.main()
