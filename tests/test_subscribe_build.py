#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""订阅件回归：RSS 转义与频道元数据、日报 API 形状、去 curated、且 subscribe_build 不依赖/不调用推送。"""
import ast
import inspect
import json
import sys
import unittest
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import push_notify as pn, subscribe_build as sb  # noqa: E402


def _radar() -> dict:
    today = date.today().isoformat()
    old = (date.today() - timedelta(days=20)).isoformat()
    return {"generated_at": f"{today} 11:45", "count": 3, "papers": [
        {"pmid": "1", "briefing_date": today, "title_zh": "今日A", "title_en": "Lung cancer screening", "score_total": 90,
         "category_label": "肺癌", "url": "https://p/1", "journal_abbr": "JTO", "tier": "S"},
        {"pmid": "2", "briefing_date": (date.today() - timedelta(days=2)).isoformat(),
         "title_zh": "本周B", "title_en": "Esophageal carcinoma", "score_total": 80, "category_label": "食管", "url": "https://p/2"},
        {"pmid": "3", "briefing_date": old, "title_zh": "窗外C", "title_en": "Thymoma", "score_total": 99},
    ]}


class SubscribeBuildTests(unittest.TestCase):
    def test_subscribe_build_is_decoupled_from_push_notify(self):
        tree = ast.parse(inspect.getsource(sb))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.add(node.module)
                imported.update(alias.name for alias in node.names)
        self.assertFalse(any("push_notify" in name for name in imported), imported)
        self.assertFalse(hasattr(sb, "_push"))
        self.assertNotIn("curated", sb.API_FIELDS)

    def test_period_digest_uses_payload_papers(self):
        payload = {
            "period": "周报（测试）",
            "generated_at": f"{date.today().isoformat()} 11:45",
            "papers": _radar()["papers"][:2],
        }
        title, body = pn.compose_period_feishu(payload)
        self.assertIn("今日A", body)
        self.assertIn("本周B", body)
        self.assertNotIn("窗外C", body)
        self.assertEqual(title, "Thoradar 周报（测试）")
        subj, plain, _ = pn.compose_period_email(payload)
        self.assertEqual(subj, "Thoradar 周报（测试）｜2 篇")
        self.assertIn("今日A", plain)
        self.assertIn("本周B", plain)
        self.assertNotIn("窗外C", plain)

    def test_feed_escapes_and_lists_recent(self):
        r = _radar()
        r["papers"][0]["title_zh"] = "A<B>&C"
        xml = sb.build_feed(r)
        self.assertIn("<title>Thoradar</title>", xml)
        self.assertNotIn("ThorRadar", xml)
        self.assertNotIn("胸科雷达", xml)
        self.assertIn("A&lt;B&gt;&amp;C", xml)
        self.assertIn('<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">', xml)
        self.assertNotIn("窗外C", xml)

    def test_feed_channel_metadata(self):
        radar = _radar()
        del radar["generated_at"]  # 无发布时刻时使用本次构建时间。
        for papers in (radar["papers"], []):
            with self.subTest(count=len(papers)):
                start = datetime.now(timezone.utc).replace(microsecond=0)
                xml = sb.build_feed(dict(radar, papers=papers))
                end = datetime.now(timezone.utc)
                channel = ET.fromstring(xml).find("channel")
                self.assertEqual(channel.findtext("language"), "zh-cn")
                stamp = channel.findtext("lastBuildDate")
                self.assertIsNotNone(stamp)
                built = parsedate_to_datetime(stamp)
                self.assertIsNotNone(built.utcoffset())
                self.assertEqual(stamp, format_datetime(built))
                self.assertLessEqual(start, built)
                self.assertLessEqual(built, end)
                links = channel.findall("{http://www.w3.org/2005/Atom}link[@rel='self']")
                self.assertEqual(len(links), 1)
                self.assertEqual(links[0].get("href"), "https://thoradar.online/feed.xml")
                self.assertEqual(links[0].get("type"), "application/rss+xml")

    def test_feed_uses_release_generation_time(self):
        radar = dict(_radar(), generated_at="2026-12-15 15:18")
        xml = sb.build_feed(radar)
        self.assertEqual(ET.fromstring(xml).findtext("channel/lastBuildDate"),
                         "Tue, 15 Dec 2026 15:18:00 +0800")
        self.assertEqual(sb.build_feed(radar), xml)

    def test_scope_and_empty_current_day(self):
        radar = _radar()
        radar["papers"][0].update(category="pulm", title_en="COPD")
        self.assertEqual(sb.build_daily_api(radar)["count"], 0)
        feed = sb.build_feed(radar)
        self.assertNotIn("今日A", feed)
        self.assertIn("<category>食管肿瘤</category>", feed)
        self.assertNotIn("197 本", feed)

    def test_daily_api_shape(self):
        d = sb.build_daily_api(_radar())
        self.assertEqual(d["count"], 1)
        self.assertEqual(d["date"], date.today().isoformat())
        self.assertEqual(len(d["papers"]), 1)
        self.assertNotIn("curated", d["papers"][0])
        json.dumps(d, ensure_ascii=False)  # 可序列化

    def test_apply_latest_safety_to_period_blanks_paused_and_preserves_period_end(self):
        payload = {
            "period": "月报（2026-11）",
            "period_start": "2026-11-01",
            "period_end": "2026-11-30",
            "generated_at": "2026-12-13 09:40",
            "count": 2,
            "papers": [
                {
                    "pmid": "43054085",
                    "publish_state": "full",
                    "status": {"kind": "ok", "note": "", "notice_pmid": "", "notice_ref": "", "impact_known": True},
                    "notice_url": "",
                    "pico": {"p": "P", "ic": "IC"},
                    "results": "显著获益",
                    "authors_conclusion": "建议推广",
                },
                {
                    "pmid": "99999999",
                    "publish_state": "full",
                    "status": {"kind": "ok", "note": "", "notice_pmid": "", "notice_ref": "", "impact_known": True},
                    "notice_url": "",
                    "pico": {"p": "P2", "ic": "IC2"},
                    "results": "正常结果",
                    "authors_conclusion": "正常结论",
                },
            ],
        }
        v2_safety = {
            "43054085": {
                "status": {
                    "kind": "corrected",
                    "note": "原文存在更正启事；更正对结论的影响未明，解读暂停",
                    "notice_pmid": "43201998",
                    "notice_ref": "Front Pharmacol.",
                    "impact_known": False,
                },
                "paused": True,
                "status_stale": False,
                "notice_url": "https://pubmed.ncbi.nlm.nih.gov/43201998/",
            }
        }
        refreshed, changed = sb.apply_latest_safety_to_period(payload, v2_safety=v2_safety)
        self.assertEqual(changed, 1)
        self.assertEqual(refreshed["period_end"], "2026-11-30")
        self.assertEqual(refreshed["generated_at"], "2026-12-13 09:40")
        p0, p1 = refreshed["papers"]
        self.assertEqual(p0["publish_state"], "degraded")
        self.assertEqual(p0["status"]["kind"], "corrected")
        self.assertFalse(p0["status"]["impact_known"])
        self.assertEqual(p0["notice_url"], "https://pubmed.ncbi.nlm.nih.gov/43201998/")
        self.assertEqual(p0["pico"], {"p": "", "ic": ""})
        self.assertEqual(p0["results"], "")
        self.assertEqual(p0["authors_conclusion"], "")
        # 未变更文献保持完好
        self.assertEqual(p1["publish_state"], "full")
        self.assertEqual(p1["results"], "正常结果")
        # 幂等：再次同步无变更
        _, changed_again = sb.apply_latest_safety_to_period(refreshed, v2_safety=v2_safety)
        self.assertEqual(changed_again, 0)

    def test_apply_latest_safety_marks_stale_from_status_overlay(self):
        payload = {
            "period": "周报（测试）",
            "period_end": "2026-12-20",
            "papers": [
                {"pmid": "12345", "publish_state": "full", "status": {"kind": "ok", "impact_known": True}},
            ],
        }
        refreshed, changed = sb.apply_latest_safety_to_period(
            payload,
            status_overlay={"12345": {"kind": "ok", "impact_known": True, "stale": True}},
        )
        self.assertEqual(changed, 1)
        self.assertTrue(refreshed["papers"][0]["status_stale"])


if __name__ == "__main__":
    unittest.main()
