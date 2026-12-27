#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""订阅件不带网站译文与退役内部/curated 字段，且停读篇强制清空解读。"""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import subscribe_build as sb  # noqa: E402

I18N = {"zh": {"title": "今日甲", "abstract": "摘要甲"}, "en": {"ai_note": "a note"}}


def _radar() -> dict:
    today = date.today().isoformat()
    return {"generated_at": f"{today} 11:45", "count": 3, "papers": [
        {"pmid": "1", "briefing_date": today, "title_zh": "今日A", "title_en": "Lung cancer study A",
         "abstract_en": "Abstract A", "curated": True, "i18n": I18N},
        {"pmid": "2", "briefing_date": (date.today() - timedelta(days=2)).isoformat(),
         "title_zh": "本周B", "title_en": "Esophageal cancer study B", "curated": False, "i18n": I18N},
        {"pmid": "3", "briefing_date": (date.today() - timedelta(days=20)).isoformat(),
         "title_zh": "月内C 肺腺癌", "i18n": I18N},
    ]}


def _strip(papers):
    return [{k: v for k, v in p.items() if k not in ("i18n", "curated")} for p in papers]


class PayloadTests(unittest.TestCase):
    def test_daily_api_leaves_out_translations_and_retired_fields(self):
        radar = _radar()
        api = sb.build_daily_api(radar)
        self.assertEqual([p["pmid"] for p in api["papers"]], ["1"])
        out = api["papers"][0]
        for retired in ("i18n", "ai_note", "reason", "score_source", "curated"):
            self.assertNotIn(retired, out)
        kept = _strip(radar["papers"][:1])[0]
        for key, value in kept.items():
            self.assertEqual(out.get(key), value)
        self.assertIsNone(out.get("score_total"))

    def test_radar_without_translations_is_untouched(self):
        radar = _radar()
        for p in radar["papers"]:
            p.pop("i18n", None)
            p.pop("curated", None)
        out = sb._public(radar["papers"])
        self.assertEqual([p["pmid"] for p in out], ["1", "2", "3"])
        for src, got in zip(radar["papers"], out):
            for key, value in src.items():
                self.assertEqual(got.get(key), value)
            for retired in ("ai_note", "reason", "score_source", "curated"):
                self.assertNotIn(retired, got)

    def test_paused_record_clears_pico_results_and_conclusion(self):
        paused = {
            "pmid": "9", "title_en": "Retracted lung trial", "title_zh": "撤稿肺癌试验",
            "abstract_en": "Original abstract.", "curated": True, "publish_state": "full",
            "status": {"kind": "retracted", "note": "Withdrawn", "impact_known": False},
            "pico": {"p": "P", "ic": "IC"}, "results": "R", "authors_conclusion": "C",
        }
        out = sb._public([paused])[0]
        self.assertNotIn("curated", out)
        self.assertEqual(out["publish_state"], "degraded")
        self.assertEqual(out["pico"], {"p": "", "ic": ""})
        self.assertEqual(out["results"], "")
        self.assertEqual(out["authors_conclusion"], "")
        self.assertEqual(out["abstract_en"], "Original abstract.")

    def test_public_preserves_brief_fields_and_status_stale_for_notifications(self):
        record = {
            "pmid": "42",
            "title_en": "Phase III lung trial",
            "title_zh": "三期肺癌试验",
            "status_stale": True,
            "status": {"kind": "ok", "note": "", "impact_known": True},
            "pico": {"p": "NSCLC", "ic": "随机对照试验（300 例）"},
            "results": "中位OS为20.1个月（95% CI 17.5-22.8）。",
            "authors_conclusion": "生存获益显著。",
        }
        out = sb._public([record])[0]
        self.assertTrue(out.get("status_stale"))
        self.assertEqual(out["title_en"], "Phase III lung trial")
        self.assertEqual(out["pico"], {"p": "NSCLC", "ic": "随机对照试验（300 例）"})
        self.assertEqual(out["results"], "中位OS为20.1个月（95% CI 17.5-22.8）。")
        self.assertEqual(out["authors_conclusion"], "生存获益显著。")


if __name__ == "__main__":
    unittest.main()
