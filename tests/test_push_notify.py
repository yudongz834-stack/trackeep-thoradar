#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""推送模块回归：要点提取、停读红线、飞书整块 3900B 装配、SMTP 邮件通道、去企微与去金雷达。"""
import io
import json
import os
import re
import smtplib
import sys
import tempfile
import unittest
import unittest.mock as mock
from contextlib import redirect_stdout
from datetime import date, timedelta
from email import message_from_string
from email.header import decode_header
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.common import bj_today  # noqa: E402
from tools import notify_common as nc, push_notify as pn  # noqa: E402


def _decode_mime_header(value: str) -> str:
    parts = []
    for chunk, charset in decode_header(value):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(charset or "utf-8"))
        else:
            parts.append(chunk)
    return "".join(parts)


def _radar(days_ago: int = 0) -> dict:
    day = (bj_today() - timedelta(days=days_ago)).isoformat()
    return {
        "generated_at": f"{day} 11:45",
        "anchor_date": day,
        "count": 10,
        "papers": [
            {
                "pmid": "43241737",
                "briefing_date": day,
                "title_zh": "脑性瘫痪与食管癌风险。",
                "title_en": "Cerebral palsy and the risk of esophageal cancer.",
                "url": "https://pubmed.ncbi.nlm.nih.gov/43241737/",
                "journal_abbr": "Eur J Cancer",
                "tier": "B",
                "score_total": 92,
                "category_label": "食管肿瘤",
                "pico_ic_zh": "基于北欧四国人群的病例对照研究；匹配10倍对照并采用条件logistic回归估计OR。",
                "results_zh": (
                    "共纳入15,415例食管腺癌病例。脑性瘫痪与食管腺癌风险增加超过5倍相关"
                    "（OR 5.28，95% CI 3.34-8.35），调整GERD后减弱（OR 4.42，95% CI 2.73-7.17）。"
                ),
                "conclusion_zh": "作者认为，脑性瘫痪与食管腺癌风险显著增加相关。",
            },
            {
                "pmid": "43241687",
                "briefing_date": day,
                "title_zh": "KRAS G12C突变非小细胞肺癌伴脑转移患者启动sotorasib后的真实世界结局",
                "title_en": "Real-world outcomes following sotorasib initiation in NSCLC with brain metastases.",
                "url": "https://pubmed.ncbi.nlm.nih.gov/43241687/",
                "journal_abbr": "Lung Cancer",
                "tier": "C",
                "score_total": 88,
                "category_label": "晚期与小细胞肺癌",
                "pico_ic_zh": "回顾性队列研究，使用Flatiron数据库；纳入2L+启动sotorasib的成年患者。",
                "results_zh": (
                    "初步筛选172例，135例接受2L+ sotorasib单药治疗（其中86例为2L）。"
                    "2L+和2L的中位OS分别为9.4个月（95% CI 7.0-11.2）和9.5个月（95% CI 5.5-11.2），"
                    "中位rwPFS分别为4.5和4.7个月。"
                ),
                "conclusion_zh": "这些真实世界结局显示，ECOG PS 0-1患者的结局更有利。",
            },
            {
                "pmid": "99999999",
                "briefing_date": (date.fromisoformat(day) - timedelta(days=1)).isoformat(),
                "title_zh": "旧文不应混入",
                "score_total": 99,
            },
        ],
    }


class BrandAndWecomRemovalTests(unittest.TestCase):
    def test_wecom_and_legacy_brand_completely_removed(self):
        self.assertFalse(hasattr(nc, "send_wecom"))
        self.assertFalse(hasattr(pn, "compose_digest"))
        self.assertFalse(hasattr(pn, "compose_period_digest"))
        self.assertFalse(hasattr(pn, "compose_period_wecom"))

        for rel in (
            "tools/notify_common.py",
            "tools/push_notify.py",
            "tools/ecs-trigger/trigger-daily.sh",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8")
            for forbidden in ("金雷达", "胸科专科判官", "企微", "WECOM_WEBHOOK", "send_wecom", "ThorRadar"):
                self.assertNotIn(forbidden, text, f"{rel} 不得残留 {forbidden}")

        radar = _radar()
        f_title, f_body = pn.compose_feishu(radar)
        e_subj, e_plain, e_html = pn.compose_email(radar)
        for blob in (f_title, f_body, e_subj, e_plain, e_html):
            for forbidden in ("金雷达", "胸科专科判官", "企微", "ThorRadar", "胸科雷达"):
                self.assertNotIn(forbidden, blob)


class ExtractPaperBriefTests(unittest.TestCase):
    def test_flat_and_nested_fields_produce_identical_briefs(self):
        flat = {
            "pmid": "43241769",
            "pico_ic_zh": "系统综述与Meta分析，纳入15项研究（3176例患者）；采用随机效应模型汇总结局。",
            "results_zh": (
                "共纳入15项研究、3176例患者。手术治疗的OMD-NSCLC患者汇总3年OS率为49.0%"
                "（95% CI：39.8%-58.3%）；与非手术相比生存改善（汇总aHR：0.664，95% CI：0.644-0.685）。"
            ),
            "conclusion_zh": "这些发现提示手术治疗具有潜在长期生存获益。",
        }
        nested = {
            "pmid": "43241769",
            "pico": {"p": "P", "ic": flat["pico_ic_zh"]},
            "results": flat["results_zh"],
            "authors_conclusion": flat["conclusion_zh"],
        }
        for compact in (True, False):
            self.assertEqual(
                nc.extract_paper_brief(flat, compact=compact),
                nc.extract_paper_brief(nested, compact=compact),
            )

    def test_compact_strips_ci_before_splitting_leaving_zero_orphan_parens(self):
        cases = [
            "风险显著升高（OR 5.28，95% CI 3.34-8.35），调整后仍显著（OR 4.42，95% CI 2.73-7.17）。",
            "单变量分析显示复发风险升高（HR 4.50；95% CI 1.55-13.1；P=.006）。",
            "HER3-DXd显著改善PFS（HR 0.77 [95% CI 0.63-0.94]，P = 0.011）。",
            "中位OS为9.4个月（95% CI 7.0-11.2），中位PFS为4.5个月(95% CI 3.1-5.9)。",
            "风险下降（RR 0.62），95% CI 0.51-0.76，显著优于对照组。",
            "5年OS率为90.1%（95% CI [88.9, 91.3]），手术安全。",
            "5年OS率为90.1%(95% CI [88.9, 91.3])，手术安全。",
            "显著降低复发（OR 0.72，95% CI [0.58, 0.89]，P=0.002）。",
            "总生存改善（HR 0.68，95%c.i. [0.55, 0.84]）。",
            "死亡风险降低（RR 0.80，95% c.i. 0.69-0.93）。",
        ]
        for res in cases:
            what, finding = nc.extract_paper_brief(
                {"pico_ic_zh": "多中心队列研究", "results_zh": res},
                compact=True,
            )
            self.assertTrue(finding, res)
            self.assertNotIn("95% CI", finding)
            self.assertNotIn("95%c.i.", finding.lower())
            self.assertNotIn("95% c.i.", finding.lower())
            self.assertEqual(finding.count("（"), finding.count("）"), finding)
            self.assertEqual(finding.count("("), finding.count(")"), finding)
            self.assertEqual(finding.count("["), finding.count("]"), finding)
            self.assertLessEqual(len(finding), 58)
            self.assertLessEqual(len(what), 44)

    def test_email_mode_retains_full_ci_and_skips_calendar_year_sentence(self):
        paper = {
            "pico_ic_zh": "多中心随机对照III期试验；比较根治剂量放疗与低剂量放疗。",
            "results_zh": (
                "2014年1月至2021年1月，共从14个癌症中心入组344例患者并随机分配。"
                "DDRT组中位OS为19个月（95% CI 14.54-23.46），LDRT组为16个月（95% CI 11.25-20.75；P=0.040）。"
            ),
        }
        what_c, find_c = nc.extract_paper_brief(paper, compact=True)
        what_e, find_e = nc.extract_paper_brief(paper, compact=False)
        self.assertIn("344 例", what_c)
        self.assertIn("19个月", find_c)
        self.assertNotIn("2014年", find_c)
        self.assertNotIn("95% CI", find_c)
        self.assertIn("95% CI 14.54-23.46", find_e)
        self.assertNotIn("2014年", find_e)
        self.assertLessEqual(len(what_e), 140)
        self.assertLessEqual(len(find_e), 180)

    def test_sample_size_supplement_prefers_enrolled_and_handles_si_space_thousands(self):
        p1 = {
            "pico_ic_zh": "回顾性队列研究，使用Flatiron数据库",
            "results_zh": "初步筛选172例，135例接受2L+ sotorasib单药治疗。中位OS为9.4个月。",
        }
        w1, _ = nc.extract_paper_brief(p1, compact=True)
        self.assertIn("135 例", w1)

        p2 = {
            "pico_ic_zh": "整群随机务实试验",
            "results_zh": "共纳入34 686名参与者。结节检出率为4.7%。",
        }
        w2, _ = nc.extract_paper_brief(p2, compact=True)
        self.assertIn("34,686 名", w2)
        self.assertNotIn("（686", w2)

    def test_never_splits_english_word_or_number_when_trimming(self):
        paper = {
            "pico_ic_zh": "回顾性多中心真实世界研究使用美国Flatiron Health电子健康记录衍生系统sotorasib治疗队列分析",
            "results_zh": "试验组与对照组中位总生存期分别为26.1个月与13.3个月且客观缓解率达到46.5%相比对照21.0%显著提升sotorasib表现优异。",
        }
        what, finding = nc.extract_paper_brief(paper, compact=True)
        self.assertLessEqual(len(what), 44)
        self.assertLessEqual(len(finding), 58)
        self.assertFalse(what.endswith(("sot", "soto", "Flat", "Heal")))
        self.assertFalse(finding.endswith(("26.", "13.", "46.", "21.", "soto")))

    def test_fallback_chain_and_boilerplate_stripping(self):
        no_num_res = {
            "pico_ic_zh": "作者认为，这是一项聚焦性叙述性综述。",
            "results_zh": "结果显示，所纳入良性肺部病变在影像学上可模拟恶性肿瘤。第二句无关。",
            "conclusion_zh": "研究表明，需要多学科评估。",
        }
        w, f = nc.extract_paper_brief(no_num_res, compact=True)
        self.assertFalse(w.startswith("作者认为"))
        self.assertFalse(f.startswith("结果显示"))
        self.assertIn("良性肺部病变", f)

        empty_res = {
            "pico_ic_zh": "单例病例报告",
            "results_zh": "",
            "conclusion_zh": "这些发现提示，远端肺动脉受累仍可保留肺实质。需进一步随访。",
        }
        _, f2 = nc.extract_paper_brief(empty_res, compact=True)
        self.assertFalse(f2.startswith("这些发现提示"))
        self.assertIn("远端肺动脉受累", f2)

    def test_paused_and_unverified_never_leak_brief(self):
        base = {
            "pmid": "123",
            "pico_ic_zh": "随机对照试验（500 例）",
            "results_zh": "OS显著改善（HR 0.65，95% CI 0.50-0.85）。",
            "conclusion_zh": "结论文本不应泄露。",
        }
        blocked_cases = [
            {**base, "paused": True},
            {**base, "publish_state": "degraded"},
            {**base, "status": {"kind": "retracted", "impact_known": True}},
            {**base, "status": {"kind": "concern", "impact_known": False}},
            {**base, "status": {"kind": "corrected", "impact_known": False}},
            {**base, "status_stale": True},
            {**base, "status_kind": "unknown"},
            {**base, "status": {"kind": "ok", "stale": True}},
        ]
        for paper in blocked_cases:
            for compact in (True, False):
                self.assertEqual(nc.extract_paper_brief(paper, compact=compact), ("", ""))

    def test_site_and_pubmed_urls(self):
        self.assertEqual(nc.paper_site_url({"pmid": "43241737"}), "https://thoradar.online/#pmid=43241737")
        self.assertEqual(nc.paper_site_url({"id": "pmid_12345"}), "https://thoradar.online/#pmid=12345")
        self.assertEqual(nc.paper_site_url({"pmid": "invalid"}), "https://thoradar.online/")
        self.assertEqual(
            nc.paper_pubmed_url({"pmid": "43241737"}),
            "https://pubmed.ncbi.nlm.nih.gov/43241737/",
        )
        self.assertEqual(
            nc.paper_pubmed_url({"pmid": "43241737", "url": "https://pubmed.ncbi.nlm.nih.gov/43241737/"}),
            "https://pubmed.ncbi.nlm.nih.gov/43241737/",
        )
        # 无数字 PMID 时兜底必须拒绝 javascript: / data: / 含控制字符的不安全 URL
        self.assertEqual(nc.paper_pubmed_url({"url": "javascript:alert(1)"}), "")
        self.assertEqual(nc.paper_pubmed_url({"url": "data:text/html,<script>alert(1)</script>"}), "")
        self.assertEqual(nc.paper_pubmed_url({"url": "https://pubmed.ncbi.nlm.nih.gov/1/\r\nX: y"}), "")
        self.assertEqual(nc.paper_pubmed_url({"url": "https://example.org/paper"}), "https://example.org/paper")


class FeishuComposeAndSendTests(unittest.TestCase):
    def test_daily_feishu_format_sorted_no_score_no_emoji(self):
        radar = _radar()
        radar["papers"].reverse()
        title, body = pn.compose_feishu(radar)
        self.assertTrue(title.startswith("Thoradar 日报｜"))
        self.assertNotIn("🫁", title)
        self.assertNotIn("🌐", body)
        self.assertNotIn("*", body)
        self.assertNotIn("# ", body)
        self.assertNotIn("90 天池", body)
        self.assertNotIn("92 分", body)
        self.assertIn("今日新收 2 篇｜", body)
        self.assertIn("[脑性瘫痪与食管癌风险](https://thoradar.online/#pmid=43241737)", body)
        self.assertNotIn("[脑性瘫痪与食管癌风险。]", body, "标题末尾中文句号应去除")
        self.assertIn("B 档 · Eur J Cancer · 食管肿瘤 · PMID 43241737", body)
        self.assertIn("[打开全量看板](https://thoradar.online/) · 收录截至 ", body)
        self.assertLess(body.index("43241737"), body.index("43241687"), "按分数降序")
        self.assertNotIn("旧文不应混入", body)

    def test_mixed_and_nonfinite_scores_sort_deterministically(self):
        scores = ["9", "bad", "010.50", None, 10.5, -1, 0, float("nan"), float("inf"), float("-inf")]
        rows = [{"pmid": str(100 + i), "score_total": s} for i, s in enumerate(scores)]
        bucket = nc.partition_papers(rows)
        self.assertEqual([p["pmid"] for p in bucket["eligible"][:4]], ["102", "104", "100", "101"])
        self.assertEqual(bucket["eligible"][-1]["pmid"], "105")

    def test_zero_intake_vs_all_paused_distinct_and_pmid_deduped(self):
        day = bj_today().isoformat()
        empty_radar = {"generated_at": f"{day} 08:00", "anchor_date": day, "papers": []}
        _, empty_body = pn.compose_feishu(empty_radar)
        self.assertIn("今日新收 0 篇", empty_body)
        self.assertIn("今日暂无新收录。", empty_body)
        self.assertNotIn("均处于停读或待核实状态", empty_body)

        # 同 PMID 重复 + 同一篇同时停读且核查滞后，按 PMID 去重计数
        p1 = {"pmid": "10", "briefing_date": day, "title_zh": "撤稿且滞后", "paused": True, "status_stale": True}
        p2 = {"pmid": "10", "briefing_date": day, "title_zh": "撤稿且滞后重复", "paused": True, "status_stale": True}
        p3 = {"pmid": "11", "briefing_date": day, "title_zh": "仅滞后", "status_stale": True}
        paused_radar = {"generated_at": f"{day} 08:00", "anchor_date": day, "papers": [p1, p2, p3]}
        _, paused_body = pn.compose_feishu(paused_radar)
        self.assertIn("今日新收 2 篇", paused_body)
        self.assertIn("另有 1 篇存在撤稿或更正警示", paused_body)
        self.assertIn("另有 2 篇撤稿核查滞后", paused_body)
        self.assertIn("其中 1 篇同时存在出版警示与核查滞后（共排除 2 篇）。", paused_body)
        self.assertIn("今日新收 2 篇，均处于停读或待核实状态，暂不推荐。", paused_body)
        self.assertNotIn("今日暂无新收录。", paused_body)
        self.assertNotIn("#pmid=10", paused_body)
        self.assertNotIn("#pmid=11", paused_body)

    def test_duplicate_pmid_direction_summary_matches_deduped_total_and_footer_caps_health_line(self):
        day = bj_today().isoformat()
        p_dup1 = {
            "pmid": "777",
            "briefing_date": day,
            "title_zh": "重复文献",
            "journal_abbr": "Eur J\nCancer",
            "tier": "B\r\n",
            "category_label": "食管肿瘤",
            "score_total": 80,
        }
        p_dup2 = dict(p_dup1, score_total=50)
        p_other = {
            "pmid": "778",
            "briefing_date": day,
            "title_zh": "另一篇文献",
            "journal_abbr": "JTO",
            "tier": "A",
            "category_label": "肺癌外科与围术期",
            "score_total": 90,
        }
        huge_health = "⚠️ 核心刊静默提醒：" + "长刊名," * 200
        _, body = pn.compose_feishu(
            {"generated_at": f"{day} 08:00", "anchor_date": day, "papers": [p_dup1, p_dup2, p_other]},
            health_line=huge_health,
        )
        self.assertIn("今日新收 2 篇｜", body)
        self.assertIn("食管肿瘤 1", body)
        self.assertNotIn("食管肿瘤 2", body, "重复 PMID 不得在方向分布中被重复计数")
        self.assertIn("B 档 · Eur J Cancer · 食管肿瘤 · PMID 777", body, "_meta_line 应归一换行")
        self.assertLessEqual(len(body.encode("utf-8")), nc.FEISHU_SAFE_LIMIT)
        footer_health = [line for line in body.splitlines() if line.startswith("⚠️ 核心刊静默提醒")][0]
        self.assertLessEqual(len(footer_health.encode("utf-8")), pn.HEALTH_LINE_MAX_BYTES)

    def test_block_granular_3900_byte_limit_never_breaks_links(self):
        day = bj_today().isoformat()
        rows = []
        for i in range(1, 13):
            rows.append({
                "pmid": str(50000000 + i),
                "briefing_date": day,
                "title_zh": f"第{i}篇胸部肿瘤大型多中心三期随机对照临床试验最终总生存期与无进展生存期分析报告" + "详" * 20,
                "journal_abbr": "Journal of Thoracic Oncology",
                "tier": "A",
                "category_label": "晚期与小细胞肺癌",
                "score_total": 100 - i,
                "pico_ic_zh": "多中心双盲随机对照三期临床试验纳入大量局部晚期非小细胞肺癌患者进行对比分析评估。",
                "results_zh": f"试验组中位OS达到{20 + i}.5个月（95% CI 18.0-25.0），显著优于对照组中位OS的11.2个月，降低死亡风险42%。",
            })
        radar = {"generated_at": f"{day} 08:00", "anchor_date": day, "papers": rows}
        alert = "⚠️ 核心刊静默提醒（≥100天未命中，共 1 本）：Mediastinum"
        _, body = pn.compose_feishu(radar, health_line=alert)

        self.assertLessEqual(len(body.encode("utf-8")), nc.FEISHU_SAFE_LIMIT)
        self.assertIn("Mediastinum", body)
        self.assertIn("[打开全量看板](https://thoradar.online/)", body)
        self.assertIn("请打开全量看板查看", body)
        # 校验每一个 Markdown 链接完整成对，无残缺链接
        links = re.findall(r"\[[^\]]+\]\([^)\s]+\)", body)
        self.assertGreaterEqual(len(links), 2)
        self.assertEqual(body.count("]("), len(links))
        self.assertEqual(body.count("["), body.count("]"))
        self.assertNotIn("金雷达", body)

    def test_lag_warning_uses_beijing_today(self):
        fixed_bj = date(2027, 3, 10)
        radar = {"generated_at": "2027-03-07 08:00", "anchor_date": "2027-03-07", "papers": []}
        with mock.patch.object(pn, "bj_today", return_value=fixed_bj):
            _, body = pn.compose_feishu(radar)
        self.assertIn("⚠️ 数据滞后 3 天，管线可能断粮，下文仅供参考", body)

        fresh = {"generated_at": "2027-03-10 06:00", "anchor_date": "2027-03-10", "papers": []}
        with mock.patch.object(pn, "bj_today", return_value=fixed_bj):
            _, body2 = pn.compose_feishu(fresh)
        self.assertNotIn("断粮", body2)

    def test_send_feishu_fallback_converts_markdown_links_cleanly(self):
        payloads = []

        def fake(url, payload):
            payloads.append(json.loads(payload.decode("utf-8")))
            if payloads[-1]["msg_type"] == "interactive":
                return {"code": 19024, "msg": "rejected"}
            return {"code": 0, "msg": "success"}

        body = "1. [脑性瘫痪与食管癌风险](https://thoradar.online/#pmid=43241737)\n\n[打开全量看板](https://thoradar.online/)"
        with mock.patch.object(nc, "_direct_post", fake), mock.patch.object(nc.time, "sleep"):
            r = nc.send_feishu("https://open.feishu.cn/open-apis/bot/v2/hook/abcd1234", "Thoradar 日报｜2026-12-27", body)
        self.assertTrue(r["ok"])
        self.assertEqual(r.get("fallback"), "card→text")
        self.assertEqual(r["key"], "****1234")
        fallback_text = payloads[1]["content"]["text"]
        self.assertIn("脑性瘫痪与食管癌风险 (https://thoradar.online/#pmid=43241737)", fallback_text)
        self.assertIn("打开全量看板 (https://thoradar.online/)", fallback_text)
        self.assertNotIn("](", fallback_text)
        self.assertNotIn("**", fallback_text)

    def test_send_feishu_retries_network_error_three_times(self):
        with mock.patch.object(nc, "_direct_post", mock.Mock(side_effect=OSError("net down"))), \
             mock.patch.object(nc.time, "sleep"):
            r = nc.send_feishu("https://open.feishu.cn/open-apis/bot/v2/hook/abcd9999", "T", "B")
        self.assertFalse(r["ok"])
        self.assertEqual(r["attempts"], 3)
        self.assertEqual(r["key"], "****9999")


class EmailComposeAndSendTests(unittest.TestCase):
    def test_email_subjects_for_normal_zero_and_all_paused(self):
        day = bj_today().isoformat()
        subj, plain, html_body = pn.compose_email(_radar())
        self.assertEqual(subj, f"Thoradar 日报｜{day}｜2 篇")
        self.assertNotIn("🫁", subj)
        self.assertIn("Cerebral palsy and the risk of esophageal cancer.", plain)
        self.assertIn("做了什么：", plain)
        self.assertIn("主要发现：", plain)
        self.assertIn("95% CI 3.34-8.35", plain, "邮件版应保留完整 95% CI")
        # 站内精读与 PubMed 各自独占一行
        plain_lines = plain.splitlines()
        self.assertIn("站内精读：https://thoradar.online/#pmid=43241737", plain_lines)
        self.assertIn("PubMed：https://pubmed.ncbi.nlm.nih.gov/43241737/", plain_lines)
        self.assertIn(
            "全量看板：https://thoradar.online/ ｜ 本邮件由 Thoradar 自动生成，仅供文献检索参考，不构成诊疗建议。如需退订，请直接回复「退订」。",
            plain,
        )
        # HTML 样式与无外链图
        self.assertIn("#B2604B", html_body)
        self.assertIn("background:#ffffff", html_body)
        self.assertNotIn("<img", html_body.lower())

        s0, p0, _ = pn.compose_email({"generated_at": f"{day} 06:00", "anchor_date": day, "papers": []})
        self.assertEqual(s0, f"Thoradar 日报｜{day}｜暂无新收")
        self.assertIn("今日暂无新收录。", p0)

        paused_only = {
            "generated_at": f"{day} 06:00",
            "anchor_date": day,
            "papers": [{"pmid": "1", "briefing_date": day, "title_zh": "撤稿文", "paused": True}],
        }
        sp, pp, _ = pn.compose_email(paused_only)
        self.assertEqual(sp, f"Thoradar 日报｜{day}｜暂停推荐")
        self.assertIn("今日新收 1 篇，均处于停读或待核实状态，暂不推荐。", pp)

    def test_email_omits_missing_title_en_caps_at_15_and_escapes_html(self):
        day = bj_today().isoformat()
        rows = [
            {
                "pmid": str(100 + i),
                "briefing_date": day,
                "title_zh": f'论文 <script>alert({i})</script> & "test"',
                "title_en": "" if i == 1 else f"English title <b>{i}</b>",
                "journal_abbr": "JTO",
                "tier": "A",
                "category_label": "肺癌外科与围术期",
                "score_total": 100 - i,
                "pico_ic_zh": "队列研究 <img>",
                "results_zh": "OS率为55.0%（95% CI 50.0%-60.0%）。",
                "url": "javascript:alert(1)" if i == 1 else f"https://pubmed.ncbi.nlm.nih.gov/{100 + i}/",
            }
            for i in range(1, 19)
        ]
        subj, plain, html_body = pn.compose_period_email({
            "period": "周报（12-14~12-20）",
            "generated_at": f"{day} 08:00",
            "papers": rows,
        })
        self.assertEqual(subj, "Thoradar 周报（12-14~12-20）｜18 篇")
        self.assertIn("其余 3 篇请打开全量看板查看", plain)
        self.assertIn("其余 3 篇请打开全量看板查看", html_body)
        self.assertEqual(plain.count("站内精读："), 15)
        # 第 1 篇缺 title_en，第 2 行直接是 meta 行，无空行
        first_block = plain.split("\n\n")[1].splitlines()
        self.assertTrue(first_block[1].startswith("A 档 · JTO · 肺癌外科与围术期 · PMID 101"))
        # 完整 HTML 转义防 XSS 且禁止 javascript: 链接
        self.assertNotIn("<script>", html_body)
        self.assertNotIn("<img>", html_body)
        self.assertNotIn("javascript:", html_body)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_body)

    def test_send_email_ssl_465_and_bcc_privacy_for_multiple_recipients(self):
        sent = {}

        class FakeSSL:
            def __init__(self, host, port, timeout=None, context=None):
                sent["cls"] = "SMTP_SSL"
                sent["host"] = host
                sent["port"] = port
                sent["context"] = context

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def login(self, user, password):
                sent["login"] = (user, password)

            def send_message(self, msg, from_addr=None, to_addrs=None):
                sent["from_addr"] = from_addr
                sent["to_addrs"] = list(to_addrs)
                sent["raw"] = msg.as_string()
                return {}

        with mock.patch.object(nc.smtplib, "SMTP_SSL", FakeSSL):
            r = nc.send_email(
                "Thoradar 日报｜2026-12-27｜2 篇",
                "纯文本内容",
                "<p>HTML内容</p>",
                host="smtp.example.com",
                port=465,
                user="bot@example.com",
                password="top-secret-password",
                mail_from="noreply@thoradar.online",
                mail_to="doc1@hospital.org, doc2@hospital.org; doc1@hospital.org",
                reply_to="reply@thoradar.online",
            )
        self.assertTrue(r["ok"])
        self.assertEqual(r["recipients"], 2)
        self.assertEqual(r["host"], "smtp.example.com")
        self.assertNotIn("top-secret-password", json.dumps(r))
        self.assertNotIn("doc1@hospital.org", json.dumps(r))
        self.assertEqual(sent["cls"], "SMTP_SSL")
        self.assertEqual(sent["port"], 465)
        self.assertEqual(sent["to_addrs"], ["doc1@hospital.org", "doc2@hospital.org"])
        parsed = message_from_string(sent["raw"])
        self.assertEqual(_decode_mime_header(parsed["Subject"]), "Thoradar 日报｜2026-12-27｜2 篇")
        self.assertEqual(parsed["From"], "Thoradar <noreply@thoradar.online>")
        self.assertEqual(parsed["To"], "undisclosed-recipients:;")
        self.assertEqual(parsed["Reply-To"], "reply@thoradar.online")
        self.assertNotIn("doc1@hospital.org", sent["raw"])
        self.assertNotIn("doc2@hospital.org", sent["raw"])

    def test_send_email_starttls_587_single_recipient_and_retry(self):
        events = []

        class FakeSMTP:
            def __init__(self, host, port, timeout=None):
                events.append(("connect", host, port))

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def ehlo(self):
                events.append(("ehlo",))

            def has_extn(self, name):
                return name == "starttls"

            def starttls(self, context=None):
                events.append(("starttls", context is not None))

            def login(self, user, password):
                events.append(("login", user))

            def send_message(self, msg, from_addr=None, to_addrs=None):
                events.append(("send", msg["To"], list(to_addrs)))
                if sum(1 for e in events if e[0] == "send") == 1:
                    raise OSError("temporary reset")
                return {}

        with mock.patch.object(nc.smtplib, "SMTP", FakeSMTP), mock.patch.object(nc.time, "sleep"):
            r = nc.send_email(
                "Thoradar 日报｜2026-12-27｜1 篇",
                "body",
                host="smtp.example.com",
                port=587,
                user="bot@example.com",
                password="pw",
                mail_to="solo@hospital.org",
            )
        self.assertTrue(r["ok"])
        self.assertEqual(r["attempts"], 2)
        self.assertIn(("starttls", True), events)
        self.assertIn(("send", "solo@hospital.org", ["solo@hospital.org"]), events)

    def test_send_email_auth_failure_redacts_secrets_and_stops_immediately(self):
        class FailAuth:
            def __init__(self, *a, **kw):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def login(self, user, password):
                raise smtplib.SMTPAuthenticationError(
                    535, f"Auth failed for {user} with {password} -> target@hospital.org".encode()
                )

        with mock.patch.object(nc.smtplib, "SMTP_SSL", FailAuth), mock.patch.object(nc.time, "sleep") as slp:
            r = nc.send_email(
                "Subject",
                "Body",
                host="smtp.example.com",
                port=465,
                user="secret_user@example.com",
                password="super_secret_password",
                mail_to="target@hospital.org",
            )
        self.assertFalse(r["ok"])
        self.assertEqual(r["attempts"], 1, "认证拒绝不得重试")
        slp.assert_not_called()
        serialized = json.dumps(r, ensure_ascii=False)
        self.assertNotIn("super_secret_password", serialized)
        self.assertNotIn("secret_user@example.com", serialized)
        self.assertNotIn("target@hospital.org", serialized)

    def test_send_email_unconfigured_returns_error_without_raising(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            r = nc.send_email("Subj", "Plain")
        self.assertFalse(r["ok"])
        self.assertEqual(r["attempts"], 0)

    def test_email_plain_text_omits_unsafe_pubmed_url(self):
        day = bj_today().isoformat()
        paper = {
            "pmid": "",
            "briefing_date": day,
            "title_zh": "无数字编号恶意链接测试",
            "journal_abbr": "JTO",
            "tier": "A",
            "category_label": "肺结节与早癌",
            "url": "javascript:alert(1)",
        }
        _, plain, html_body = pn.compose_email({"anchor_date": day, "generated_at": f"{day} 06:00", "papers": [paper]})
        self.assertNotIn("javascript:", plain)
        self.assertNotIn("PubMed：", plain)
        self.assertNotIn("javascript:", html_body)

    def test_send_email_header_crlf_injection_and_mail_from_parseaddr(self):
        # 1) parse_mail_recipients 拒绝含 \r/\n 的字符串或列表项
        self.assertEqual(nc.parse_mail_recipients("a@x.com\r\nBcc: evil@x.com"), [])
        self.assertEqual(nc.parse_mail_recipients(["ok@x.com", "bad@x.com\r\nBcc: evil@x.com"]), ["ok@x.com"])
        self.assertEqual(nc.parse_mail_recipients(("bad@x.com\nInjected: 1",)), [])

        # 2) send_email 遇非法 MAIL_TO / MAIL_FROM / MAIL_REPLY_TO 立即返回 attempts=0 且不触网
        with mock.patch.object(nc.smtplib, "SMTP_SSL", side_effect=AssertionError("must not connect")):
            for kwargs in (
                dict(mail_to="a@x.com\r\nBcc: evil@x.com", mail_from="bot@x.com"),
                dict(mail_to=["ok@x.com", "bad@x.com\r\nBcc: evil@x.com"], mail_from="bot@x.com"),
                dict(mail_to="ok@x.com", mail_from="bot@x.com\r\nX-Evil: 1"),
                dict(mail_to="ok@x.com", mail_from="not-an-email"),
                dict(mail_to="ok@x.com", mail_from="bot@x.com", reply_to="r@x.com\nBcc: evil@x.com"),
            ):
                r = nc.send_email("Subj", "Plain", host="smtp.example.com", port=465, **kwargs)
                self.assertFalse(r["ok"], kwargs)
                self.assertEqual(r["attempts"], 0, kwargs)

        # 3) subject 含换行会被归一为空格；MAIL_FROM 带显示名时正确拆分且信封只传裸地址
        captured = {}

        class FakeSSL:
            def __init__(self, host, port, timeout=None, context=None):
                captured["port"] = port

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def login(self, user, password):
                pass

            def send_message(self, msg, from_addr=None, to_addrs=None):
                captured["from_addr"] = from_addr
                captured["from_header"] = msg["From"]
                captured["subject"] = msg["Subject"]
                return {}

        with mock.patch.object(nc.smtplib, "SMTP_SSL", FakeSSL):
            r = nc.send_email(
                "Thoradar 日报\r\nBcc: evil@x.com",
                "body",
                host="smtp.example.com",
                port=465,
                mail_from="Thoradar <noreply@thoradar.online>",
                mail_to="doc@hospital.org",
            )
        self.assertTrue(r["ok"])
        self.assertEqual(captured["from_addr"], "noreply@thoradar.online")
        self.assertEqual(captured["from_header"], "Thoradar <noreply@thoradar.online>")
        self.assertNotIn("\r", captured["subject"])
        self.assertNotIn("\n", captured["subject"])

    def test_send_email_port_range_validation_and_empty_env_default(self):
        with mock.patch.object(nc.smtplib, "SMTP_SSL", side_effect=AssertionError("must not connect")), \
             mock.patch.object(nc.smtplib, "SMTP", side_effect=AssertionError("must not connect")):
            for bad_port in (0, -1, 65536, 70000, "abc", True):
                r = nc.send_email(
                    "Subj",
                    "Plain",
                    host="smtp.example.com",
                    port=bad_port,
                    mail_from="bot@example.com",
                    mail_to="doc@hospital.org",
                )
                self.assertFalse(r["ok"], bad_port)
                self.assertEqual(r["attempts"], 0, bad_port)
                self.assertEqual(r["error"], "SMTP_PORT 非法")

        seen_ports = []

        class FakeSSL:
            def __init__(self, host, port, timeout=None, context=None):
                seen_ports.append(port)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def send_message(self, msg, from_addr=None, to_addrs=None):
                return {}

        with mock.patch.dict(os.environ, {"SMTP_PORT": ""}, clear=False), \
             mock.patch.object(nc.smtplib, "SMTP_SSL", FakeSSL):
            r = nc.send_email(
                "Subj",
                "Plain",
                host="smtp.example.com",
                mail_from="bot@example.com",
                mail_to="doc@hospital.org",
            )
        self.assertTrue(r["ok"])
        self.assertEqual(seen_ports, [465])

    def test_send_email_not_supported_no_retry_and_escaped_secret_redaction(self):
        secret_pw = "pa'ss\\密\"码"

        class FailUnsupported:
            def __init__(self, *a, **kw):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def ehlo(self):
                pass

            def has_extn(self, name):
                return False

            def starttls(self, context=None):
                raise smtplib.SMTPNotSupportedError(
                    f"STARTTLS unsupported for {secret_pw.encode('utf-8')!r} / {secret_pw!r}"
                )

        with mock.patch.object(nc.smtplib, "SMTP", FailUnsupported), \
             mock.patch.object(nc.time, "sleep") as slp:
            r = nc.send_email(
                "Subject",
                "Body",
                host="smtp.example.com",
                port=587,
                user="bot@example.com",
                password=secret_pw,
                mail_from="bot@example.com",
                mail_to="doc@hospital.org",
            )
        self.assertFalse(r["ok"])
        self.assertEqual(r["attempts"], 1, "SMTPNotSupportedError 属配置错误，不得重试")
        slp.assert_not_called()
        serialized = json.dumps(r, ensure_ascii=False)
        self.assertNotIn(secret_pw, serialized)
        self.assertNotIn(repr(secret_pw)[1:-1], serialized)
        self.assertNotIn(repr(secret_pw.encode("utf-8"))[2:-1], serialized)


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
            "pmid": "101",
            "briefing_date": today,
            "title_zh": "可推荐论文",
            "title_en": "Recommendable lung cancer study",
            "journal_abbr": "JTO",
            "tier": "A",
            "score_total": 85,
            "category_label": "肺癌外科与围术期",
            "url": "https://pubmed.ncbi.nlm.nih.gov/101/",
            "publish_state": "full",
            "status": {"kind": "ok", "impact_known": True},
            "pico": {"p": "P", "ic": "前瞻性多中心队列研究（200 例）"},
            "results": "3年OS率为78.5%（95% CI 71.0%-86.0%）。",
            "authors_conclusion": "手术有效。",
        }
        paper_paused = {
            **paper_ok,
            "pmid": "102",
            "title_zh": "已停读论文",
            "score_total": 99,
            "publish_state": "degraded",
            "status": {"kind": "retracted", "impact_known": False},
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

    def test_daily_weekly_monthly_feishu_and_email_no_push_log(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._seed_api(root)
            sent = []

            def fake_feishu(hook, title, body):
                sent.append(("feishu", title, body))
                return {"ok": True, "attempts": 1, "key": "****1111"}

            def fake_email(subject, plain, html_body):
                sent.append(("email", subject, plain, html_body))
                return {"ok": True, "attempts": 1, "host": "smtp.invalid", "port": 465, "recipients": 2}

            env = {
                "FEISHU_WEBHOOK": "https://feishu.invalid/1111",
                "SMTP_HOST": "smtp.invalid",
                "MAIL_TO": "a@hospital.org,b@hospital.org",
            }
            with mock.patch.dict(os.environ, env, clear=False), \
                 mock.patch.object(nc, "send_feishu", fake_feishu), \
                 mock.patch.object(nc, "send_email", fake_email):
                for mode in ("daily", "weekly", "monthly"):
                    buf = io.StringIO()
                    with redirect_stdout(buf):
                        rc = pn.main(["--mode", mode, "--root", str(root)])
                    self.assertEqual(rc, 0)
                    receipts = [json.loads(line) for line in buf.getvalue().splitlines()]
                    self.assertEqual(
                        [(r["mode"], r["channel"], r["ok"]) for r in receipts],
                        [(mode, "feishu", True), (mode, "email", True)],
                    )

            self.assertFalse((root / "data/push_log.json").exists(), "不再写 data/push_log.json")
            daily_feishu = sent[0][2]
            daily_email_plain = sent[1][2]
            self.assertIn("QuietJ", daily_feishu)
            self.assertIn("QuietJ", daily_email_plain)
            self.assertNotIn("已停读论文", daily_feishu)
            self.assertNotIn("已停读论文", daily_email_plain)
            self.assertIn("可推荐论文", daily_feishu)
            self.assertIn("95% CI 71.0%-86.0%", daily_email_plain)
            weekly_feishu = sent[2][2]
            monthly_email_subj = sent[5][1]
            self.assertNotIn("QuietJ", weekly_feishu)
            self.assertEqual(monthly_email_subj, "Thoradar 月报（2026-11）｜1 篇")

    def test_unconfigured_channels_skip_silently_with_zero(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._seed_api(root)
            clean_env = {k: v for k, v in os.environ.items()
                         if k not in ("FEISHU_WEBHOOK", "SMTP_HOST", "MAIL_TO")}
            with mock.patch.dict(os.environ, clean_env, clear=True):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = pn.main(["--mode", "daily", "--root", str(root)])
            self.assertEqual(rc, 0)
            self.assertIn("跳过推送", buf.getvalue())

    def test_dry_run_all_modes_previews_feishu_and_email_without_sending(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._seed_api(root)
            with mock.patch.object(nc, "_direct_post", side_effect=AssertionError("must not post")), \
                 mock.patch.object(nc, "send_email", side_effect=AssertionError("must not email")):
                for mode in ("daily", "weekly", "monthly"):
                    buf = io.StringIO()
                    with redirect_stdout(buf):
                        rc = pn.main(["--mode", mode, "--dry-run", "--root", str(root)])
                    self.assertEqual(rc, 0)
                    out = buf.getvalue()
                    self.assertIn("=== Feishu ===", out)
                    self.assertIn("=== Email ===", out)
                    self.assertIn("Subject: Thoradar", out)
                    self.assertIn(f"mode={mode}", out)
                    self.assertIn("不发送", out)


if __name__ == "__main__":
    unittest.main()
