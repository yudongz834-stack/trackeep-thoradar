#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""日报 / 周报 / 月报统一推送（飞书 + SMTP 邮件双通道，配哪个发哪个，stdout 输出结构化回执）。

用法：python3 tools/push_notify.py [--mode daily|weekly|monthly] [--dry-run] [--root DIR]
密钥：FEISHU_WEBHOOK / SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASS / MAIL_FROM / MAIL_TO / MAIL_REPLY_TO。
"""

import argparse
import html
import json
import os
import re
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
    FEISHU_SAFE_LIMIT,
    SITE_URL,
    extract_paper_brief,
    interpretation_paused,
    journal_health_red_line,
    paper_pmid,
    paper_pubmed_url,
    paper_site_url,
    partition_papers,
    send_email,
    send_feishu,
    status_unverified,
)

FEISHU_DAILY_LIMIT = 8
FEISHU_PERIOD_LIMIT = 6
EMAIL_PAPER_LIMIT = 15
HEALTH_LINE_MAX_BYTES = 360


def _safe_href(url: str) -> str:
    val = (url or "").strip()
    return val if nc.is_safe_http_url(val) else ""


def _one_line(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _clean_title(paper: dict, *, max_len: int | None = None) -> str:
    raw = str(paper.get("title_zh") or paper.get("title_en") or "(无题)").strip()
    raw = re.sub(r"\s+", " ", raw)
    # 去掉中文末尾句号（或英文原题作为兜底时的单个末尾句点）
    raw = re.sub(r"[。．]+$", "", raw)
    if not re.search(r"[\u4e00-\u9fff]", raw) and raw.endswith(".") and not raw.endswith("..."):
        raw = raw[:-1]
    if max_len is not None and len(raw) > max_len:
        raw = nc._trim_natural(raw, max_len)
    return raw or "(无题)"


def _meta_line(paper: dict) -> str:
    parts = []
    tier = _one_line(paper.get("tier"))
    if tier:
        parts.append(f"{tier} 档")
    journal = _one_line(paper.get("journal_abbr")) or "?"
    if len(journal) > 80:
        journal = journal[:80].rstrip() + "…"
    parts.append(journal)
    cat = _one_line(paper.get("category_label") or paper.get("category"))
    if cat:
        parts.append(cat)
    pmid = paper_pmid(paper)
    if pmid:
        parts.append(f"PMID {pmid}")
    return " · ".join(parts)


def _direction_summary(rows: list, *, max_cats: int = 6) -> str:
    cats = Counter(
        (p.get("category_label") or p.get("category") or "其他")
        for p in rows
    )
    if not cats:
        return ""
    return " · ".join(f"{k} {v}" for k, v in cats.most_common(max_cats))


def _warning_lines(bucket: dict) -> list[str]:
    lines = []
    if bucket["paused"]:
        lines.append(
            f"另有 {bucket['paused']} 篇存在撤稿或更正警示（已暂停解读，请到全量看板查看原通知）"
        )
    if bucket["unverified"]:
        lines.append(
            f"另有 {bucket['unverified']} 篇撤稿核查滞后（状态待核实，暂不入推荐，将在下次复查优先补齐）"
        )
    if bucket["overlap"]:
        lines.append(
            f"其中 {bucket['overlap']} 篇同时存在出版警示与核查滞后（共排除 {bucket['excluded']} 篇）。"
        )
    return lines


def _daily_context(radar: dict) -> dict:
    papers = radar.get("papers", [])
    gen_at = (radar.get("generated_at") or "")[:16]
    day = (
        radar.get("anchor_date")
        or radar.get("date")
        or (papers and max((p.get("briefing_date") or "") for p in papers))
        or (radar.get("generated_at") or "")[:10]
        or ""
    )
    todays = [p for p in papers if p.get("briefing_date") == day]
    try:
        gen_date = date.fromisoformat((radar.get("generated_at") or "")[:10])
        lag = (bj_today() - gen_date).days
    except ValueError:
        lag = -1
    bucket = partition_papers(todays)
    return {
        "day": day,
        "gen_at": gen_at,
        "lag": lag,
        "rows": bucket["unique_papers"],
        "bucket": bucket,
        "directions": _direction_summary(bucket["unique_papers"], max_cats=6),
    }


def _period_context(payload: dict) -> dict:
    label = payload.get("period") or "周期汇总"
    gen_at = (payload.get("generated_at") or "")[:16]
    rows = payload.get("papers") or []
    bucket = partition_papers(rows)
    return {
        "label": label,
        "gen_at": gen_at,
        "rows": bucket["unique_papers"],
        "bucket": bucket,
        "directions": _direction_summary(bucket["unique_papers"], max_cats=8),
    }


def _feishu_paper_block(index: int, paper: dict) -> str:
    title = _clean_title(paper, max_len=65).replace("[", "【").replace("]", "】").replace("*", "")
    url = paper_site_url(paper)
    meta = _meta_line(paper).replace("*", "")
    what_did, finding = extract_paper_brief(paper, compact=True)
    brief_parts = [part.replace("*", "") for part in (what_did, finding) if part]
    lines = [f"{index}. [{title}]({url})", meta]
    if brief_parts:
        lines.append("；".join(brief_parts))
    return "\n".join(lines)


def _clip_utf8_bytes(text: str, limit: int) -> str:
    raw = text.encode("utf-8")
    if len(raw) <= limit:
        return text
    ellipsis = "…".encode("utf-8")
    budget = max(0, limit - len(ellipsis))
    return raw[:budget].decode("utf-8", "ignore").rstrip() + "…"


def _feishu_footer(gen_at: str, health_line: str = "") -> str:
    site = nc.SITE_URL
    tail = f"[打开全量看板]({site}) · 收录截至 {gen_at}" if gen_at else f"[打开全量看板]({site})"
    clean_health = _one_line(health_line.replace("*", ""))
    if clean_health:
        clean_health = _clip_utf8_bytes(clean_health, HEALTH_LINE_MAX_BYTES)
    return f"{clean_health}\n\n{tail}" if clean_health else tail


def _assemble_feishu_body(
    header_lines: list[str],
    eligible: list[dict],
    *,
    max_items: int,
    empty_line: str,
    footer_text: str,
) -> str:
    """按整篇块粒度装配飞书正文，严格控制在 FEISHU_SAFE_LIMIT UTF-8 字节内，绝不劈断链接。"""
    header_text = "\n".join(line.replace("*", "") for line in header_lines if line)
    if not eligible:
        sections = [s for s in (header_text, empty_line, footer_text) if s]
        body = "\n\n".join(sections)
        if len(body.encode("utf-8")) <= FEISHU_SAFE_LIMIT:
            return body
        # 极端情况：仅当头部或告警超长时按整行收缩头部，保留空态提示与页脚
        fixed_bytes = len("\n\n".join(s for s in (empty_line, footer_text) if s).encode("utf-8")) + 2
        trimmed_header = nc._truncate_utf8_lines(header_text, max(0, FEISHU_SAFE_LIMIT - fixed_bytes))
        return "\n\n".join(s for s in (trimmed_header, empty_line, footer_text) if s)

    candidates = eligible[:max_items]
    chosen_blocks: list[str] = []

    def _join_sections(blocks: list[str], rest_count: int) -> str:
        sections = []
        if header_text:
            sections.append(header_text)
        sections.extend(blocks)
        if rest_count > 0:
            sections.append(f"其余 {rest_count} 篇请打开全量看板查看")
        if footer_text:
            sections.append(footer_text)
        return "\n\n".join(sections)

    for idx, paper in enumerate(candidates, 1):
        block = _feishu_paper_block(idx, paper)
        rest_if_added = len(eligible) - idx
        candidate_body = _join_sections(chosen_blocks + [block], rest_if_added)
        if len(candidate_body.encode("utf-8")) <= FEISHU_SAFE_LIMIT:
            chosen_blocks.append(block)
        else:
            break

    rest = len(eligible) - len(chosen_blocks)
    body = _join_sections(chosen_blocks, rest)
    if len(body.encode("utf-8")) <= FEISHU_SAFE_LIMIT:
        return body
    # 极端兜底（例如 header + health_line 本身超限）：只保留提示行与页脚，确保永不超限
    tail_sections = []
    if rest > 0:
        tail_sections.append(f"其余 {rest} 篇请打开全量看板查看")
    if footer_text:
        tail_sections.append(footer_text)
    tail_text = "\n\n".join(tail_sections)
    budget = max(0, FEISHU_SAFE_LIMIT - len(tail_text.encode("utf-8")) - 2)
    trimmed_header = nc._truncate_utf8_lines(header_text, budget)
    return "\n\n".join(s for s in (trimmed_header, tail_text) if s)


def compose_feishu(radar: dict, *, health_line: str = "") -> tuple[str, str]:
    """飞书卡片日报：无 emoji 标题，整篇块 3,900 B 安全装配。"""
    ctx = _daily_context(radar)
    bucket = ctx["bucket"]
    title = f"Thoradar 日报｜{ctx['day']}"

    header = []
    if ctx["lag"] > 2:
        header.append(f"⚠️ 数据滞后 {ctx['lag']} 天，管线可能断粮，下文仅供参考")
    overview = f"今日新收 {bucket['total']} 篇"
    if ctx["directions"]:
        overview += f"｜{ctx['directions']}"
    header.append(overview)
    header.extend(_warning_lines(bucket))

    if bucket["total"] == 0:
        empty_line = "今日暂无新收录。"
    else:
        empty_line = f"今日新收 {bucket['total']} 篇，均处于停读或待核实状态，暂不推荐。"

    footer = _feishu_footer(ctx["gen_at"], health_line=health_line)
    body = _assemble_feishu_body(
        header,
        bucket["eligible"],
        max_items=FEISHU_DAILY_LIMIT,
        empty_line=empty_line,
        footer_text=footer,
    )
    return title, body


def compose_period_feishu(payload: dict) -> tuple[str, str]:
    """飞书卡片周报 / 月报：无 emoji 标题，最多 6 篇，整篇块 3,900 B 安全装配。"""
    ctx = _period_context(payload)
    bucket = ctx["bucket"]
    title = f"Thoradar {ctx['label']}"

    header = []
    overview = f"本期收录 {bucket['total']} 篇"
    if ctx["directions"]:
        overview += f"｜{ctx['directions']}"
    header.append(overview)
    header.extend(_warning_lines(bucket))

    if bucket["total"] == 0:
        empty_line = "本期暂无新收录。"
    else:
        empty_line = f"本期收录 {bucket['total']} 篇，均处于停读或待核实状态，暂不推荐。"

    footer = _feishu_footer(ctx["gen_at"])
    body = _assemble_feishu_body(
        header,
        bucket["eligible"],
        max_items=FEISHU_PERIOD_LIMIT,
        empty_line=empty_line,
        footer_text=footer,
    )
    return title, body


def _build_email_bodies(
    *,
    heading: str,
    overview: str,
    lag_notice: str,
    warnings: list[str],
    eligible: list[dict],
    empty_line: str,
    gen_at: str,
    health_line: str = "",
) -> tuple[str, str]:
    site = nc.SITE_URL
    shown = eligible[:EMAIL_PAPER_LIMIT]
    rest = len(eligible) - len(shown)

    # --- 纯文本版 ---
    plain_sections = []
    top_lines = [heading]
    if lag_notice:
        top_lines.append(lag_notice)
    top_lines.append(overview)
    top_lines.extend(warnings)
    plain_sections.append("\n".join(top_lines))

    if not shown:
        plain_sections.append(empty_line)
    else:
        for idx, paper in enumerate(shown, 1):
            title_main = _clean_title(paper)
            title_en = _one_line(paper.get("title_en"))
            meta = _meta_line(paper)
            what_did, finding = extract_paper_brief(paper, compact=False)
            site_url = _safe_href(paper_site_url(paper))
            pubmed_url = _safe_href(paper_pubmed_url(paper))

            block = [f"{idx}. {title_main}"]
            if title_en and title_en != title_main and title_en.rstrip(".") != title_main:
                block.append(title_en)
            block.append(meta)
            if what_did:
                block.append(f"做了什么：{what_did}")
            if finding:
                block.append(f"主要发现：{finding}")
            if site_url:
                block.append(f"站内精读：{site_url}")
            if pubmed_url:
                block.append(f"PubMed：{pubmed_url}")
            plain_sections.append("\n".join(block))
        if rest > 0:
            plain_sections.append(f"其余 {rest} 篇请打开全量看板查看")

    if health_line:
        plain_sections.append(health_line)

    stamp_line = f"收录截至 {gen_at}\n" if gen_at else ""
    footer_plain = (
        f"---\n{stamp_line}全量看板：{site} ｜ 本邮件由 Thoradar 自动生成，"
        "仅供文献检索参考，不构成诊疗建议。如需退订，请直接回复「退订」。"
    )
    plain_sections.append(footer_plain)
    plain_text = "\n\n".join(plain_sections)

    # --- HTML 版（白底、细灰分割线、暖棕 #B2604B、零外链图片、完整转义） ---
    esc = lambda s: html.escape(str(s or ""), quote=True)
    font_stack = (
        '-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",'
        '"Hiragino Sans GB","Microsoft YaHei",sans-serif'
    )
    html_parts = [
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">',
        f"<title>{esc(heading)}</title></head>",
        f'<body style="margin:0;padding:24px 16px;background:#ffffff;color:#1f2328;'
        f'font-family:{font_stack};font-size:15px;line-height:1.65;">',
        '<div style="max-width:680px;margin:0 auto;background:#ffffff;">',
        '<div style="border-bottom:2px solid #B2604B;padding-bottom:12px;margin-bottom:16px;">',
        f'<div style="font-size:20px;font-weight:700;color:#1f2328;">{esc(heading)}</div>',
        f'<div style="margin-top:6px;font-size:13px;color:#57606a;">{esc(overview)}</div>',
        "</div>",
    ]
    if lag_notice:
        html_parts.append(
            '<div style="padding:10px 12px;margin-bottom:14px;border-left:3px solid #B2604B;'
            f'background:#faf6f4;color:#7a3826;font-size:13px;">{esc(lag_notice)}</div>'
        )
    if warnings:
        warn_html = "<br>".join(esc(w) for w in warnings)
        html_parts.append(
            '<div style="padding:10px 12px;margin-bottom:16px;border:1px solid #e5e7eb;'
            f'background:#f9fafb;color:#4b5563;font-size:13px;">{warn_html}</div>'
        )

    if not shown:
        html_parts.append(
            f'<p style="margin:18px 0;color:#4b5563;font-size:15px;">{esc(empty_line)}</p>'
        )
    else:
        for idx, paper in enumerate(shown, 1):
            title_main = _clean_title(paper)
            title_en = _one_line(paper.get("title_en"))
            meta = _meta_line(paper)
            what_did, finding = extract_paper_brief(paper, compact=False)
            site_href = _safe_href(paper_site_url(paper))
            pubmed_href = _safe_href(paper_pubmed_url(paper))

            title_node = (
                f'<a href="{esc(site_href)}" style="color:#1f2328;text-decoration:none;">'
                f"{idx}. {esc(title_main)}</a>"
                if site_href
                else f"{idx}. {esc(title_main)}"
            )
            item_html = [
                '<div style="padding:14px 0;border-bottom:1px solid #e5e7eb;">',
                f'<div style="font-size:16px;font-weight:600;line-height:1.45;">{title_node}</div>',
            ]
            if title_en and title_en != title_main and title_en.rstrip(".") != title_main:
                item_html.append(
                    f'<div style="margin-top:3px;font-size:13px;color:#6b7280;">{esc(title_en)}</div>'
                )
            item_html.append(
                f'<div style="margin-top:6px;font-size:12px;color:#B2604B;font-weight:600;">{esc(meta)}</div>'
            )
            if what_did:
                item_html.append(
                    '<div style="margin-top:8px;font-size:14px;color:#1f2328;">'
                    f'<span style="color:#57606a;font-weight:600;">做了什么：</span>{esc(what_did)}</div>'
                )
            if finding:
                item_html.append(
                    '<div style="margin-top:4px;font-size:14px;color:#1f2328;">'
                    f'<span style="color:#57606a;font-weight:600;">主要发现：</span>{esc(finding)}</div>'
                )
            link_nodes = []
            if site_href:
                link_nodes.append(
                    f'<a href="{esc(site_href)}" style="color:#B2604B;text-decoration:none;'
                    'font-weight:600;">站内精读</a>'
                )
            if pubmed_href:
                link_nodes.append(
                    f'<a href="{esc(pubmed_href)}" style="color:#57606a;text-decoration:none;">PubMed</a>'
                )
            if link_nodes:
                item_html.append(
                    '<div style="margin-top:8px;font-size:13px;">'
                    + ' <span style="color:#d1d5db;">·</span> '.join(link_nodes)
                    + "</div>"
                )
            item_html.append("</div>")
            html_parts.append("".join(item_html))

        if rest > 0:
            html_parts.append(
                '<div style="margin:14px 0;font-size:13px;color:#57606a;">'
                f"其余 {rest} 篇请打开全量看板查看</div>"
            )

    if health_line:
        html_parts.append(
            '<div style="margin-top:16px;padding:10px 12px;border:1px solid #e5e7eb;'
            f'background:#faf6f4;color:#7a3826;font-size:13px;">{esc(health_line)}</div>'
        )

    site_href = _safe_href(site)
    board_link = (
        f'<a href="{esc(site_href)}" style="color:#B2604B;text-decoration:none;">{esc(site)}</a>'
        if site_href
        else esc(site)
    )
    stamp_html = f'<div style="margin-bottom:4px;">收录截至 {esc(gen_at)}</div>' if gen_at else ""
    html_parts.append(
        '<div style="margin-top:20px;padding-top:12px;border-top:1px solid #e5e7eb;'
        'font-size:12px;color:#6b7280;line-height:1.6;">'
        f"{stamp_html}<div>全量看板：{board_link} ｜ 本邮件由 Thoradar 自动生成，"
        "仅供文献检索参考，不构成诊疗建议。如需退订，请直接回复「退订」。</div></div>"
    )
    html_parts.append("</div></body></html>")
    return plain_text, "".join(html_parts)


def compose_email(radar: dict, *, health_line: str = "") -> tuple[str, str, str]:
    """日报邮件，返回 (subject, plain_text, html_body)。"""
    ctx = _daily_context(radar)
    bucket = ctx["bucket"]
    eligible = bucket["eligible"]
    if bucket["total"] == 0:
        subject = f"Thoradar 日报｜{ctx['day']}｜暂无新收"
        empty_line = "今日暂无新收录。"
    elif not eligible:
        subject = f"Thoradar 日报｜{ctx['day']}｜暂停推荐"
        empty_line = f"今日新收 {bucket['total']} 篇，均处于停读或待核实状态，暂不推荐。"
    else:
        subject = f"Thoradar 日报｜{ctx['day']}｜{len(eligible)} 篇"
        empty_line = ""

    heading = f"Thoradar 日报｜{ctx['day']}"
    overview = f"今日新收 {bucket['total']} 篇"
    if ctx["directions"]:
        overview += f"｜{ctx['directions']}"
    lag_notice = (
        f"注意：数据滞后 {ctx['lag']} 天，管线可能断粮，下文仅供参考"
        if ctx["lag"] > 2
        else ""
    )
    plain_text, html_body = _build_email_bodies(
        heading=heading,
        overview=overview,
        lag_notice=lag_notice,
        warnings=_warning_lines(bucket),
        eligible=eligible,
        empty_line=empty_line,
        gen_at=ctx["gen_at"],
        health_line=health_line,
    )
    return subject, plain_text, html_body


def compose_period_email(payload: dict) -> tuple[str, str, str]:
    """周报 / 月报邮件，返回 (subject, plain_text, html_body)。"""
    ctx = _period_context(payload)
    bucket = ctx["bucket"]
    eligible = bucket["eligible"]
    if bucket["total"] == 0:
        subject = f"Thoradar {ctx['label']}｜暂无新收"
        empty_line = "本期暂无新收录。"
    elif not eligible:
        subject = f"Thoradar {ctx['label']}｜暂停推荐"
        empty_line = f"本期收录 {bucket['total']} 篇，均处于停读或待核实状态，暂不推荐。"
    else:
        subject = f"Thoradar {ctx['label']}｜{len(eligible)} 篇"
        empty_line = ""

    heading = f"Thoradar {ctx['label']}"
    overview = f"本期收录 {bucket['total']} 篇"
    if ctx["directions"]:
        overview += f"｜{ctx['directions']}"
    plain_text, html_body = _build_email_bodies(
        heading=heading,
        overview=overview,
        lag_notice="",
        warnings=_warning_lines(bucket),
        eligible=eligible,
        empty_line=empty_line,
        gen_at=ctx["gen_at"],
    )
    return subject, plain_text, html_body


def _load_daily(root: Path) -> dict:
    if (root / "data/v2/manifest.json").is_file():
        from tools.subscribe_build import load_v2
        return load_v2(root, 1)
    return json.loads((root / "api/v1/daily.json").read_bytes())


def _load_period(root: Path, mode: str) -> dict:
    return json.loads((root / f"api/v1/{mode}.json").read_bytes())


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Push Thoradar daily/weekly/monthly notifications")
    parser.add_argument("--mode", choices=("daily", "weekly", "monthly"), default="daily")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)

    if args.mode == "daily":
        radar = _load_daily(args.root)
        health_line = nc.journal_health_red_line(args.root)
        feishu_title, feishu_body = compose_feishu(radar, health_line=health_line)
        email_subject, email_plain, email_html = compose_email(radar, health_line=health_line)
    else:
        payload = _load_period(args.root, args.mode)
        feishu_title, feishu_body = compose_period_feishu(payload)
        email_subject, email_plain, email_html = compose_period_email(payload)

    if args.dry_run:
        feishu_bytes = len(feishu_body.encode("utf-8"))
        print("=== Feishu ===")
        print(feishu_title)
        print(feishu_body)
        print(f"--- feishu · mode={args.mode} · {feishu_bytes} bytes ---")
        print()
        print("=== Email ===")
        print(f"Subject: {email_subject}")
        print(email_plain)
        print(
            f"--- dry-run · mode={args.mode} · feishu={feishu_bytes} bytes · "
            f"email_text={len(email_plain.encode('utf-8'))} bytes · "
            f"email_html={len(email_html.encode('utf-8'))} bytes · 不发送 ---"
        )
        return 0

    feishu = os.environ.get("FEISHU_WEBHOOK", "").strip()
    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    mail_to = nc.parse_mail_recipients(os.environ.get("MAIL_TO", ""))
    email_ready = bool(smtp_host and mail_to)

    if not feishu and not email_ready:
        print(f"[{args.mode}] FEISHU_WEBHOOK 与 SMTP_HOST/MAIL_TO 均未配置，跳过推送")
        return 0

    ok_all = True
    if feishu:
        r = nc.send_feishu(feishu, feishu_title, feishu_body)
        print(json.dumps({"mode": args.mode, "channel": "feishu", **r}, ensure_ascii=False))
        ok_all = ok_all and r["ok"]
    if email_ready:
        r = nc.send_email(email_subject, email_plain, email_html)
        print(json.dumps({"mode": args.mode, "channel": "email", **r}, ensure_ascii=False))
        ok_all = ok_all and r["ok"]
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
