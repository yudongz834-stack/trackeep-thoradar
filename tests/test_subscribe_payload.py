#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""订阅件不带网站译文（T1130-I18N 整合修正）：RSS／日／周／月三个 JSON 与 Skill 说明保持原有字段。"""
import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import subscribe_build as sb  # noqa: E402

I18N = {"zh": {"title": "今日甲", "abstract": "摘要甲"}, "en": {"ai_note": "a note"}}


def _radar() -> dict:
    today = date.today().isoformat()
    return {"generated_at": f"{today} 11:45", "count": 3, "papers": [
        {"pmid": "1", "briefing_date": today, "title_zh": "今日A", "title_en": "Today A",
         "abstract_en": "Abstract A", "i18n": I18N},
        {"pmid": "2", "briefing_date": (date.today() - timedelta(days=2)).isoformat(),
         "title_zh": "本周B", "title_en": "Week B", "i18n": I18N},
        {"pmid": "3", "briefing_date": (date.today() - timedelta(days=20)).isoformat(),
         "title_zh": "月内C", "i18n": I18N},
    ]}


def _strip(papers):
    return [{k: v for k, v in p.items() if k != "i18n"} for p in papers]


class PayloadTests(unittest.TestCase):
    def test_daily_api_leaves_out_translations_and_keeps_every_other_field(self):
        radar = _radar()
        api = sb.build_daily_api(radar)
        self.assertEqual([p["pmid"] for p in api["papers"]], ["1"])
        out = api["papers"][0]
        self.assertNotIn("i18n", out)
        # T1203-LITSCOPE（主控改检查，2026-12-03，按 Sol 复核「订阅 2 条」改写）：公开投影按白名单裁剪——
        # 退役内部字段（疑点/入选理由/评分来源）不得外泄，稀疏记录补显式空值（缺文＝空串、缺分数＝null）。
        # 旧断言的「与输入逐字典相等」会拒绝这两条新口径。守的决定不变：订阅件不带译文；题录内容字段原样保留；内部字段不外泄。
        for retired in ("ai_note", "reason", "score_source"):
            self.assertNotIn(retired, out)
        kept = _strip(radar["papers"][:1])[0]
        for key, value in kept.items():
            self.assertEqual(out.get(key), value)
        self.assertIsNone(out.get("score_total"))

    def test_radar_without_translations_is_untouched(self):
        radar = _radar()
        for p in radar["papers"]:
            del p["i18n"]
        out = sb._public(radar["papers"])
        self.assertEqual([p["pmid"] for p in out], ["1", "2", "3"])
        # T1203-LITSCOPE（主控改检查，2026-12-03）：投影会补显式空值并裁退役字段，不再与输入逐字典相等。
        # 守的决定不变：无译文的记录照常出站、内容字段不丢、篇目顺序不变。
        for src, got in zip(radar["papers"], out):
            for key, value in src.items():
                self.assertEqual(got.get(key), value)
            for retired in ("ai_note", "reason", "score_source"):
                self.assertNotIn(retired, got)

    def test_written_files_leave_out_translations(self):
        for mode, name, expected in ((None, "daily.json", ["1"]), ("--weekly", "weekly.json", ["1", "2"]),
                                     ("--monthly", "monthly.json", ["1", "2", "3"])):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "data").mkdir()
                (root / "data" / "radar_latest.json").write_text(json.dumps(_radar()), encoding="utf-8")
                old_root, old_data, old_argv, old_push = sb.ROOT, sb.DATA, sys.argv, sb._push
                sb.ROOT, sb.DATA, sb._push = root, root / "data", lambda *a: None
                sys.argv = ["subscribe_build.py"] + ([mode] if mode else [])
                try:
                    self.assertEqual(sb.main(), 0)
                finally:
                    sb.ROOT, sb.DATA, sys.argv, sb._push = old_root, old_data, old_argv, old_push
                out = json.loads((root / "api" / "v1" / name).read_text(encoding="utf-8"))
                self.assertEqual([p["pmid"] for p in out["papers"]], expected)
                self.assertEqual(out["count"], len(expected))
                for p in out["papers"]:
                    self.assertNotIn("i18n", p)
                (root / "feed.xml").write_text(sb.build_feed(_radar()), encoding="utf-8")
                self.assertNotIn("i18n", (root / "feed.xml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
