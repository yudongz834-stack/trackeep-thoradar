#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""日报 / 周报 / 月报统一推送（飞书 + 企微双通道，配哪个发哪个，stdout 输出结构化回执）。

用法：python3 tools/push_notify.py [--mode daily|weekly|monthly] [--dry-run] [--root DIR]
密钥：FEISHU_WEBHOOK / WECOM_WEBHOOK 环境变量（GitHub secret 同名注入）。
"""

import argparse
import json
import os
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.common import bj_today  # noqa: E402
from tools import notify_common as nc  # noqa: E402
from tools.notify_common import (  # noqa: E402
    DIGEST_FOOTER,
    MSG_LIMIT,
    PERIOD_FOOTER,
    SITE_URL,
    _clip,
    _direct_post,
    _key_hint,
    _send,
    interpretation_paused,
    journal_health_red_line,
    recommendation_lines,
    send_feishu,
    send_wecom,
    status_unverified,
)


def _compose_parts(radar: dict) -> tuple:
    """组装日报标题＋正文行（通道无关）。返回 (title, lines)。"""
    papers = radar.get("papers", [])
    gen_at = (radar.get("generated_at") or "")[:16]
    days = (
        radar.get("anchor_date")
        or radar.get("date")
        or (papers and max((p.get("briefing_date") or "") for p in papers))
        or (radar.get("generated_at") or "")[:10]
        or ""
    )
    todays = [p for p in papers if p.get("briefing_date") == days]
    title = f"🫁 胸科雷达 · {days} 日报"

    lines = []
    # 断粮告警：数据产物生成时间距今 >2 天
    try:
        gen_date = date.fromisoformat((radar.get("generated_at") or "")[:10])
        lag = (bj_today() - gen_date).days
    except ValueError:
        lag = -1
    if lag > 2:
        lines.append(f"⚠️ **数据滞后 {lag} 天，管线可能断粮，下文仅供参考**")
    else:
        lines.append(f"数据时间 {gen_at}（正常）")

    pool_total = radar.get("total_papers")
    if pool_total is not None:
        lines.append(f"今日新收 **{len(todays)}** 篇（90 天池共 {pool_total} 篇）")
    elif radar.get("window_days") == 1:
        lines.append(f"今日新收 **{len(todays)}** 篇")
    else:
        lines.append(f"今日新收 **{len(todays)}** 篇（90 天池共 {radar.get('count', len(papers))} 篇）")
    cats = Counter(p.get("category_label") or p.get("category") or "其他" for p in todays)
    if cats:
        lines.append("分类速览：" + " ｜ ".join(f"{k} {v}" for k, v in cats.most_common(6)))
    lines.append("")

    lines.extend(recommendation_lines(todays))
    return title, lines


def _daily_footer(health_line: str) -> str:
    return f"{health_line}\n\n{DIGEST_FOOTER}" if health_line else DIGEST_FOOTER


def compose_digest(radar: dict, *, health_line: str = "") -> str:
    """企微 markdown 日报（含 # 标题行）。"""
    title, lines = _compose_parts(radar)
    content = "\n".join([f"# {title}", ""] + lines)
    return _clip(content, _daily_footer(health_line))


def compose_feishu(radar: dict, *, health_line: str = "") -> tuple:
    """飞书卡片日报（标题进卡片头，正文 lark_md——无斜体无井号，去 *）。"""
    title, lines = _compose_parts(radar)
    body = _clip("\n".join(lines).replace("*", ""), _daily_footer(health_line.replace("*", "")))
    return title, body


def _compose_period_parts(payload: dict) -> tuple:
    """组装周报 / 月报标题＋正文行（通道无关）。返回 (title, lines)。"""
    label = payload.get("period") or "周期汇总"
    rows = payload.get("papers") or []
    title = f"🫁 胸科雷达 · {label}"
    lines = [f"数据时间 {(payload.get('generated_at') or '')[:16]} · 窗内共 **{len(rows)}** 篇"]
    cats = Counter(p.get("category_label") or p.get("category") or "其他" for p in rows)
    if cats:
        lines.append("分类分布：" + " ｜ ".join(f"{k} {v}" for k, v in cats.most_common(8)))
    lines.append("")
    lines.extend(recommendation_lines(rows, period=True))
    return title, lines


def compose_period_digest(payload: dict) -> str:
    """企微 markdown 周报 / 月报（含 # 标题行）。"""
    title, lines = _compose_period_parts(payload)
    content = "\n".join([f"# {title}", ""] + lines)
    return _clip(content, PERIOD_FOOTER)


def compose_period_feishu(payload: dict) -> tuple:
    """飞书卡片周报 / 月报。"""
    title, lines = _compose_period_parts(payload)
    body = _clip("\n".join(lines).replace("*", ""), PERIOD_FOOTER)
    return title, body


def _load_daily(root: Path) -> dict:
    if (root / "data/v2/manifest.json").is_file():
        from tools.subscribe_build import load_v2
        return load_v2(root, 1)
    return json.loads((root / "api/v1/daily.json").read_bytes())


def _load_period(root: Path, mode: str) -> dict:
    return json.loads((root / f"api/v1/{mode}.json").read_bytes())


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Push ThorRadar daily/weekly/monthly notifications")
    parser.add_argument("--mode", choices=("daily", "weekly", "monthly"), default="daily")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)

    if args.mode == "daily":
        radar = _load_daily(args.root)
        health_line = nc.journal_health_red_line(args.root)
        feishu_title, feishu_body = compose_feishu(radar, health_line=health_line)
        wecom_content = compose_digest(radar, health_line=health_line)
    else:
        payload = _load_period(args.root, args.mode)
        feishu_title, feishu_body = compose_period_feishu(payload)
        wecom_content = compose_period_digest(payload)

    if args.dry_run:
        print(feishu_title)
        print(feishu_body)
        print(f"--- dry-run · mode={args.mode} · {len(feishu_body.encode('utf-8'))} bytes · 不发送 ---")
        return 0

    feishu = os.environ.get("FEISHU_WEBHOOK", "").strip()
    wecom = os.environ.get("WECOM_WEBHOOK", "").strip()
    if not feishu and not wecom:
        print(f"[{args.mode}] FEISHU_WEBHOOK / WECOM_WEBHOOK 均未配置，跳过推送")
        return 0

    ok_all = True
    if feishu:
        r = nc.send_feishu(feishu, feishu_title, feishu_body)
        print(json.dumps({"mode": args.mode, "channel": "feishu", **r}, ensure_ascii=False))
        ok_all = ok_all and r["ok"]
    if wecom:
        r = nc.send_wecom(wecom, wecom_content)
        print(json.dumps({"mode": args.mode, "channel": "wecom", **r}, ensure_ascii=False))
        ok_all = ok_all and r["ok"]
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
