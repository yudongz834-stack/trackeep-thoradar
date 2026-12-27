#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通知与订阅公共底层：停读/未核实判据、分数排序推荐、截断、飞书/企微发送与核心刊静默提醒。"""

import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from engine.common import bj_today  # noqa: E402
from engine.i18n import status_pauses_interpretation  # noqa: E402

SITE_URL = os.environ.get("SITE_URL", "https://thoradar.online/")
MSG_LIMIT = 4096  # 企微 markdown／飞书卡片正文同此上限（字节），宁保守
# 「金雷达出品」＝关键词安全桥，截断正文时也必须保留。
DIGEST_FOOTER = f"[🌐 全量看板]({SITE_URL}) · 由胸科专科判官自动筛选 ｜ 金雷达出品"
PERIOD_FOOTER = f"[🌐 全量看板]({SITE_URL}) ｜ 金雷达出品"


def interpretation_paused(paper: dict) -> bool:
    if paper.get("paused") is True or paper.get("publish_state") == "degraded":
        return True
    status = paper.get("status")
    return isinstance(status, dict) and status_pauses_interpretation(status)


def status_unverified(paper: dict) -> bool:
    """只认明示的回查失败或未知状态，兼容未带状态字段的旧调用方。"""
    if paper.get("status_stale") is True or paper.get("status_kind") == "unknown":
        return True
    status = paper.get("status")
    return isinstance(status, dict) and (status.get("stale") is True or status.get("kind") == "unknown")


def _score_key(paper: dict):
    value = paper.get("score_total")
    if type(value) is int:
        return value
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return 0.0
    return value if isinstance(value, float) and math.isfinite(value) else 0.0


def recommendation_lines(rows: list, *, period: bool = False) -> list:
    """日推与周月报统一按分数降序推荐，暂停或待核实文献只计数不入推荐。"""
    when, limit = ("本期", 15) if period else ("今日", 8)
    if not rows:
        return [f"{when}暂无新收录。"]

    eligible = []
    paused = unverified = overlap = 0
    for paper in rows:
        is_paused = interpretation_paused(paper)
        pending = status_unverified(paper)
        paused += is_paused
        unverified += pending
        overlap += is_paused and pending
        if not is_paused and not pending:
            eligible.append(paper)
    eligible.sort(key=_score_key, reverse=True)
    top = eligible[:limit]
    lines = []
    if paused:
        lines.append(f"另有 {paused} 篇存在撤稿或更正警示（已暂停解读，请到全量看板查看原通知）")
    if unverified:
        lines.append(f"另有 {unverified} 篇撤稿核查滞后（状态待核实，暂不入推荐，将在下次复查优先补齐）")
        if overlap:
            lines.append(f"其中 {overlap} 篇也计入了上方暂停解读的篇数。")
    if not top:
        lines.append(f"{when}暂无可推荐文献。")
        return lines
    lines.append(f"**{when}新收文献（按分数排序）**")
    for i, p in enumerate(top, 1):
        t = (p.get("title_zh") or p.get("title_en") or "(无题)")[:42]
        url = p.get("url") or f"https://pubmed.ncbi.nlm.nih.gov/{p.get('pmid', '')}/"
        lines.append(f"{i}. [{t}]({url})")
        lines.append(f"   {p.get('journal_abbr', '?')} · {p.get('tier', '')} · {p.get('score_total', 0)} 分")
    return lines


def _clip(content: str, footer: str = "") -> str:
    suffix = f"\n\n{footer}" if footer else ""
    data = content.encode("utf-8")
    budget = MSG_LIMIT - len(suffix.encode("utf-8"))
    if len(data) > budget:
        content = data[:budget - len("\n…".encode("utf-8"))].decode("utf-8", "ignore") + "\n…"
    return content + suffix


def _direct_post(url: str, payload: bytes) -> dict:
    """强制直连 POST（绕过系统代理）。"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with opener.open(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _key_hint(url: str) -> str:
    return "****" + url.rstrip("/").rsplit("/", 1)[-1][-4:]


def _send(url: str, payload: bytes, ok_test) -> dict:
    """网络抖动 3 发指数退避；业务拒绝立断不重试；回执掩码。"""
    last = ""
    for attempt in range(3):
        try:
            body = _direct_post(url, payload)
            if ok_test(body):
                return {"ok": True, "attempts": attempt + 1, "key": _key_hint(url)}
            return {"ok": False, "attempts": attempt + 1, "key": _key_hint(url),
                    "error": f"业务拒绝 {str(body)[:100]}"}
        except Exception as e:  # noqa: BLE001 网络抖动重试
            last = str(e)
        time.sleep(2 * (attempt + 1))
    return {"ok": False, "attempts": 3, "key": _key_hint(url), "error": last[:120]}


def send_wecom(webhook: str, content: str) -> dict:
    payload = json.dumps({"msgtype": "markdown", "markdown": {"content": content}}).encode("utf-8")
    return _send(webhook, payload, lambda b: b.get("errcode") == 0)


def send_feishu(webhook: str, title: str, body: str) -> dict:
    """飞书自定义群机器人：卡片优先，卡片被拒（code≠0）降级纯文本。"""
    card = {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {"title": {"tag": "plain_text", "content": title}, "template": "blue"},
            "elements": [{"tag": "markdown", "content": body}],
        },
    }
    r = _send(webhook, json.dumps(card).encode("utf-8"),
              lambda b: b.get("code") == 0 or b.get("StatusCode") == 0)
    if r["ok"]:
        return r
    text = json.dumps({"msg_type": "text", "content": {"text": f"{title}\n{body}"[:MSG_LIMIT]}}).encode("utf-8")
    r2 = _send(webhook, text, lambda b: b.get("code") == 0 or b.get("StatusCode") == 0)
    r2["fallback"] = "card→text"
    return r2


def journal_health_red_line(root: Path, today=None, red_days: int = 100) -> str:
    """检查官方 103 本核心刊在 data/journal_health.json 中的静默天数。

    若存在官方核心刊距上次命中 >= red_days 天（或日期损坏），返回单行提醒；无异常返回空串。
    """
    root = Path(root)
    health_path = root / "data" / "journal_health.json"
    tax_path = root / "config" / "journals_taxonomy.json"
    if not health_path.is_file() or not tax_path.is_file():
        return ""
    try:
        health = json.loads(health_path.read_text(encoding="utf-8"))
        taxonomy = json.loads(tax_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return ""
    if not isinstance(health, dict) or not isinstance(taxonomy, dict):
        return ""
    if today is None:
        ref_day = bj_today()
    elif isinstance(today, str):
        ref_day = date.fromisoformat(today)
    else:
        ref_day = today

    official = []
    seen = set()
    for journal in taxonomy.get("journals", []):
        if journal.get("pool") != "official":
            continue
        iso = (journal.get("iso_abbr") or "").strip()
        if iso and iso not in seen:
            seen.add(iso)
            official.append(iso)

    red = []
    for iso in official:
        if iso not in health:
            continue
        try:
            last_hit = date.fromisoformat(str(health[iso]).strip())
        except (ValueError, TypeError):
            red.append(iso)
            continue
        if (ref_day - last_hit).days >= red_days:
            red.append(iso)
    if not red:
        return ""
    red.sort()
    shown = ", ".join(red[:8]) + ("…" if len(red) > 8 else "")
    return f"⚠️ 核心刊静默提醒（≥{red_days}天未命中，共 {len(red)} 本）：{shown}"
