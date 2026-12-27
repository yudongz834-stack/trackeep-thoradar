#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通知与订阅公共底层：停读/未核实判据、要点提取、分数排序、飞书/SMTP 邮件发送与核心刊静默提醒。"""

import json
import math
import os
import re
import smtplib
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from email.message import EmailMessage
from email.utils import formataddr, formatdate, parseaddr
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from engine.common import bj_today  # noqa: E402
from engine.i18n import status_pauses_interpretation  # noqa: E402

SITE_URL = os.environ.get("SITE_URL", "https://thoradar.online/")
PUBMED_ROOT = "https://pubmed.ncbi.nlm.nih.gov"
FEISHU_SAFE_LIMIT = 3900
FEISHU_HARD_LIMIT = 4096

_BOILERPLATE_PREFIX_RE = re.compile(
    r"^(?:"
    r"(?:设计|方法|干预/对照|干预与对照|主要结果|结果|结论|作者结论)\s*[：:]\s*"
    r"|(?:作者认为|这些发现提示|这些真实世界结局显示|这些结果显示|研究结果显示|研究表明|本研究表明|结果显示)[，,:：]?\s*"
    r")+"
)
_SAMPLE_RE = re.compile(r"(?<!\d)(\d{1,3}(?:[, ]\d{3})+|\d[\d,]*)\s*(例|名|项研究|患者)")
_SCREENED_PREFIX_RE = re.compile(r"(?:初步)?筛选\s*$")
_EFFECT_MARKER_RE = re.compile(
    r"(?<![A-Za-z])(?:OR|HR|aHR|RR|OS|PFS|iPFS|rwPFS|ORR|DOR|DFS|RFS)(?![A-Za-z])"
    r"|%|率|个月|周|年|倍|死亡|切除|生存|缓解"
)
_CALENDAR_YEAR_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}\s*年(?:\s*\d{1,2}\s*月)?")
_DIGIT_RE = re.compile(r"\d")
_ASCII_TOKEN_CHAR_RE = re.compile(r"[A-Za-z0-9._/%+\-–—]")
_OPEN_BRACKETS = {"（": "）", "(": ")", "[": "]", "「": "」", "《": "》"}
_CLOSE_BRACKETS = {v: k for k, v in _OPEN_BRACKETS.items()}
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_HEADER_CTRL_RE = re.compile(r"[\r\n\x00]")
_CI_LABEL_PAT = r"95%\s*(?:CI|c\.?\s*i\.?)"


def interpretation_paused(paper: dict) -> bool:
    if (
        paper.get("paused") is True
        or paper.get("publish_state") == "degraded"
        or paper.get("status_kind") in ("retracted", "concern")
    ):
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


def paper_pmid(paper: dict) -> str:
    """提取纯数字 PMID；无有效纯数字 PMID 时返回空串。"""
    raw = str(paper.get("pmid") or paper.get("id") or "").strip()
    if raw.startswith("pmid_"):
        raw = raw[5:]
    return raw if raw.isdigit() else ""


def paper_site_url(paper: dict) -> str:
    """返回站内精读锚点链接，无纯数字 PMID 时兜底站点根地址。"""
    base = SITE_URL.rstrip("/")
    pmid = paper_pmid(paper)
    return f"{base}/#pmid={pmid}" if pmid else f"{base}/"


def is_safe_http_url(url: str) -> bool:
    """仅放行无控制字符与空白的 http(s) URL，拦截 javascript:/data: 等不安全协议。"""
    if not isinstance(url, str) or _HEADER_CTRL_RE.search(url):
        return False
    val = url.strip()
    return val.startswith(("https://", "http://")) and not any(ch.isspace() for ch in val)


def paper_pubmed_url(paper: dict) -> str:
    """返回真实 PubMed 原文链接；兜底仅放行安全 http(s) URL，否则返回空串。"""
    url = str(paper.get("url") or "").strip()
    if url.startswith(f"{PUBMED_ROOT}/") and is_safe_http_url(url):
        return url
    pmid = paper_pmid(paper)
    if pmid:
        return f"{PUBMED_ROOT}/{pmid}/"
    return url if is_safe_http_url(url) else ""


def partition_papers(rows: list) -> dict:
    """按 PMID 去重分桶：可推荐篇（按分数降序）、去重全量、停读篇、待核实篇与交集计数。"""
    unique_papers = []
    eligible = []
    paused_ids = set()
    unverified_ids = set()
    seen = set()
    for idx, paper in enumerate(rows):
        key = paper_pmid(paper) or f"_row_{idx}"
        if key in seen:
            continue
        seen.add(key)
        unique_papers.append(paper)
        is_paused = interpretation_paused(paper)
        is_unverified = status_unverified(paper)
        if is_paused:
            paused_ids.add(key)
        if is_unverified:
            unverified_ids.add(key)
        if not is_paused and not is_unverified:
            eligible.append(paper)
    eligible.sort(key=_score_key, reverse=True)
    return {
        "total": len(seen),
        "unique_papers": unique_papers,
        "eligible": eligible,
        "paused": len(paused_ids),
        "unverified": len(unverified_ids),
        "overlap": len(paused_ids & unverified_ids),
        "excluded": len(paused_ids | unverified_ids),
    }


def _clean_text(value) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip()


def _strip_boilerplate(text: str) -> str:
    cleaned = _BOILERPLATE_PREFIX_RE.sub("", text.strip())
    return cleaned.strip(" ；;，,。.")


def _split_top_level(text: str, delimiters: str) -> list[str]:
    """按顶层标点拆句，绝不在括号内切分。"""
    parts = []
    buf = []
    stack = []
    for ch in text:
        if ch in _OPEN_BRACKETS:
            stack.append(_OPEN_BRACKETS[ch])
            buf.append(ch)
        elif ch in _CLOSE_BRACKETS:
            if stack and stack[-1] == ch:
                stack.pop()
            buf.append(ch)
        elif ch in delimiters and not stack:
            chunk = "".join(buf).strip()
            if chunk:
                parts.append(chunk)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _strip_ci_segments(text: str) -> str:
    """先整段剥除 95% CI / 95% c.i. 括段与随附子句（含方括号区间），防止切逗号留下半括号。"""
    if not text:
        return ""
    # 1) 独立 CI 括号段：按各自配对闭合符整段移除，避免 （95% CI [88.9, 91.3]） 被提前截在内层 ]
    out = re.sub(rf"（\s*{_CI_LABEL_PAT}[^）]*）", "", text, flags=re.I)
    out = re.sub(rf"\(\s*{_CI_LABEL_PAT}[^)]*\)", "", out, flags=re.I)
    out = re.sub(rf"\[\s*{_CI_LABEL_PAT}[^\]]*\]", "", out, flags=re.I)
    # 2a) 括号内随附方括号区间的 CI 段，如 "（OR 0.72，95% CI [0.58, 0.89]）"
    out = re.sub(rf"[，,；;]?\s*{_CI_LABEL_PAT}\s*[:：]?\s*\[[^\]]*\]", "", out, flags=re.I)
    # 2b) 括号内或句中以逗号/分号引出的 95% CI 段（在右括号、句逗分号或 vs 前收口）
    out = re.sub(
        rf"[，,；;]\s*{_CI_LABEL_PAT}(?:\s*[:：])?(?:(?![，；。）)\]]|\s+vs\b|,(?!\s*\d)).)*",
        "",
        out,
        flags=re.I,
    )
    # 3) 清理残留空括号与括号边缘多余标点及多余空格
    out = re.sub(r"[（(\[]\s*[）)\]]", "", out)
    out = re.sub(r"([（(\[])\s*[，,；;]\s*", r"\1", out)
    out = re.sub(r"\s*[，,；;]\s*([）)\]])", r"\1", out)
    out = re.sub(r"\s+([，,；;。.)）\]])", r"\1", out)
    out = re.sub(r"\s{2,}", " ", out)
    return out.strip()


def _unclosed_bracket_pos(text: str) -> int | None:
    """返回首个未闭合左括号的索引；括号平衡时返回 None。"""
    stack = []
    for i, ch in enumerate(text):
        if ch in _OPEN_BRACKETS:
            stack.append((i, _OPEN_BRACKETS[ch]))
        elif ch in _CLOSE_BRACKETS and stack and stack[-1][1] == ch:
            stack.pop()
    return stack[0][0] if stack else None


def _is_mid_token(text: str, pos: int) -> bool:
    """判断在 pos 处切分是否会劈断英文词、数字、小数或范围表达式。"""
    if pos <= 0 or pos >= len(text):
        return False
    left, right = text[pos - 1], text[pos]
    if _ASCII_TOKEN_CHAR_RE.match(left) and _ASCII_TOKEN_CHAR_RE.match(right):
        return True
    # 千分位数字如 15,415
    if left.isdigit() and right == "," and pos + 1 < len(text) and text[pos + 1].isdigit():
        return True
    if left == "," and pos >= 2 and text[pos - 2].isdigit() and right.isdigit():
        return True
    return False


def _trim_natural(text: str, max_len: int, *, punct_only: bool = False) -> str:
    """在 max_len 字内按自然标点或非词中边界收口，绝不劈断英文词/数字或留下半括号。"""
    text = text.strip().rstrip("。；;，,、：:")
    if len(text) <= max_len:
        return text

    # 1) 优先找顶层自然标点截断点（保留闭合右括号，丢弃尾部逗号/顿号/分号/冒号）
    min_punct = max(8, int(max_len * 0.45))
    min_paren = max(min_punct, int(max_len * 0.72))
    best_punct = ""
    stack = []
    for i, ch in enumerate(text[:max_len]):
        if ch in _OPEN_BRACKETS:
            stack.append(_OPEN_BRACKETS[ch])
        elif ch in _CLOSE_BRACKETS:
            if stack and stack[-1] == ch:
                stack.pop()
            next_ch = text[i + 1] if i + 1 < len(text) else ""
            # 仅当右括号靠后或后接标点/空白时作截断点，避免在标题前半段缩写括号处过早截断
            if not stack and (i + 1 >= min_paren or (i + 1 >= min_punct and next_ch in "。；;，,、：: ")):
                best_punct = text[: i + 1]
        elif not stack and ch in "。；;，,、：:":
            if i >= min_punct:
                best_punct = text[:i]
    if best_punct:
        return best_punct.strip().rstrip("。；;，,、：:")
    if punct_only:
        return ""

    # 2) 回退到不超过 max_len 的非词中、括号平衡边界
    pos = max_len
    while pos > 0 and _is_mid_token(text, pos):
        pos -= 1
    candidate = text[:pos]
    unclosed = _unclosed_bracket_pos(candidate)
    if unclosed is not None:
        candidate = candidate[:unclosed]
    candidate = candidate.strip().rstrip("。；;，,、：:（([「《-–—")
    if candidate:
        return candidate

    # 3) 极端情况（单个超长连续英文/数字串）：硬截回退，永不越界
    return text[:max_len].strip()


def _find_sample_size(text: str) -> tuple[str, str] | None:
    """从文本中提取样本量 (数字串, 单位)，如 ('135', '例')；优先避开'初步筛选N例'。"""
    matches = list(_SAMPLE_RE.finditer(text))
    if not matches:
        return None
    for m in matches:
        prefix = text[max(0, m.start() - 8): m.start()]
        if not _SCREENED_PREFIX_RE.search(prefix):
            return re.sub(r"\s+", ",", m.group(1)), m.group(2)
    return re.sub(r"\s+", ",", matches[0].group(1)), matches[0].group(2)


def _has_numeric_effect(sentence: str) -> bool:
    stripped = _CALENDAR_YEAR_RE.sub("", sentence)
    return bool(_DIGIT_RE.search(stripped) and _EFFECT_MARKER_RE.search(stripped))


def extract_paper_brief(paper: dict, *, compact: bool = True) -> tuple[str, str]:
    """提取 (what_did, finding)：兼容 load_v2 扁平字段与 API 嵌套字段；停读/待核实一律返回空。"""
    if interpretation_paused(paper) or status_unverified(paper):
        return ("", "")

    pico = paper.get("pico") if isinstance(paper.get("pico"), dict) else {}
    pico_ic = _clean_text(paper.get("pico_ic_zh")) or _clean_text(pico.get("ic"))
    results = _clean_text(paper.get("results_zh")) or _clean_text(paper.get("results"))
    conclusion = _clean_text(paper.get("conclusion_zh")) or _clean_text(paper.get("authors_conclusion"))

    # --- 1. what_did（做了什么） ---
    what_limit = 44 if compact else 140
    ic_clauses = _split_top_level(pico_ic, "；。;") if pico_ic else []
    raw_what = _strip_boilerplate(ic_clauses[0]) if ic_clauses else ""
    what_did = _trim_natural(raw_what, what_limit) if raw_what else ""

    if what_did and not _SAMPLE_RE.search(what_did):
        ic_rest = "；".join(ic_clauses[1:]) if len(ic_clauses) > 1 else ""
        res_first = _split_top_level(results, "。；;")[0] if results else ""
        sample = _find_sample_size(ic_rest) or _find_sample_size(res_first)
        if sample:
            num, unit = sample
            tag_spaced = f"（{num} {unit}）"
            tag_tight = f"（{num}{unit}）"
            if len(what_did) + len(tag_spaced) <= what_limit:
                what_did = f"{what_did}{tag_spaced}"
            elif len(what_did) + len(tag_tight) <= what_limit:
                what_did = f"{what_did}{tag_tight}"
            elif what_limit - len(tag_spaced) >= 16:
                # 仅在存在自然标点断句时收缩再拼样本量，绝不硬截已有完整中文词
                trimmed = _trim_natural(raw_what, what_limit - len(tag_spaced), punct_only=True)
                if trimmed and len(trimmed) >= 12 and len(trimmed) + len(tag_spaced) <= what_limit:
                    what_did = f"{trimmed}{tag_spaced}"

    # --- 2. finding（主要发现，硬数字优先） ---
    finding = ""
    if results:
        clean_res = _strip_boilerplate(results)
        if compact:
            # 先整句剥除 95% CI 括段，再按句号/分号拆句（括号感知），绝不留下半括号
            res_no_ci = _strip_ci_segments(clean_res)
            sentences = [_strip_boilerplate(s) for s in _split_top_level(res_no_ci, "。；;")]
            sentences = [s for s in sentences if s]
            picked = next((s for s in sentences if _has_numeric_effect(s)), "")
            if not picked and sentences:
                picked = sentences[0]
            finding = _trim_natural(picked, 58) if picked else ""
        else:
            # 邮件版保留完整 95% CI，取含数字效应指标的 1–2 个完整句（≤180 字）
            sentences = [_strip_boilerplate(s) for s in _split_top_level(clean_res, "。")]
            sentences = [s for s in sentences if s]
            first_idx = next((i for i, s in enumerate(sentences) if _has_numeric_effect(s)), None)
            if first_idx is not None:
                chosen = [sentences[first_idx]]
                if first_idx + 1 < len(sentences):
                    nxt = sentences[first_idx + 1]
                    if _has_numeric_effect(nxt) and len(chosen[0]) + 1 + len(nxt) <= 180:
                        chosen.append(nxt)
                finding = _trim_natural("。".join(chosen), 180)
            elif sentences:
                finding = _trim_natural(sentences[0], 180)
    elif conclusion:
        clean_conc = _strip_boilerplate(conclusion)
        conc_sentences = _split_top_level(clean_conc, "。；;" if compact else "。")
        first_conc = _strip_boilerplate(conc_sentences[0]) if conc_sentences else clean_conc
        finding = _trim_natural(first_conc, 58 if compact else 180)

    return (what_did, finding)


def feishu_markdown_to_plain(text: str) -> str:
    """将飞书卡片 lark_md 转为干净纯文本，[text](url) -> text (url)，绝不留裸 Markdown 符号。"""
    plain = _LINK_RE.sub(r"\1 (\2)", text)
    plain = re.sub(r"(?m)^#{1,6}\s+", "", plain)
    plain = plain.replace("**", "").replace("__", "").replace("`", "")
    return plain.strip()


def _truncate_utf8_lines(text: str, limit_bytes: int) -> str:
    """按整行收缩至 UTF-8 字节上限内，避免在 URL 或汉字中间截断。"""
    if len(text.encode("utf-8")) <= limit_bytes:
        return text
    kept = []
    for line in text.splitlines():
        candidate = "\n".join(kept + [line])
        if len(candidate.encode("utf-8")) > limit_bytes:
            break
        kept.append(line)
    if kept:
        return "\n".join(kept)
    return text.encode("utf-8")[:limit_bytes].decode("utf-8", "ignore")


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
            return {
                "ok": False,
                "attempts": attempt + 1,
                "key": _key_hint(url),
                "error": f"业务拒绝 {str(body)[:100]}",
            }
        except Exception as e:  # noqa: BLE001 网络抖动重试
            last = str(e)
        time.sleep(2 * (attempt + 1))
    return {"ok": False, "attempts": 3, "key": _key_hint(url), "error": last[:120]}


def send_feishu(webhook: str, title: str, body: str) -> dict:
    """飞书自定义群机器人：卡片优先，卡片被拒（code≠0）降级干净纯文本。"""
    card = {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {"title": {"tag": "plain_text", "content": title}, "template": "blue"},
            "elements": [{"tag": "markdown", "content": body}],
        },
    }
    r = _send(
        webhook,
        json.dumps(card).encode("utf-8"),
        lambda b: b.get("code") == 0 or b.get("StatusCode") == 0,
    )
    if r["ok"]:
        return r
    plain_text = _truncate_utf8_lines(f"{title}\n\n{feishu_markdown_to_plain(body)}", FEISHU_HARD_LIMIT)
    text_payload = json.dumps({"msg_type": "text", "content": {"text": plain_text}}).encode("utf-8")
    r2 = _send(
        webhook,
        text_payload,
        lambda b: b.get("code") == 0 or b.get("StatusCode") == 0,
    )
    r2["fallback"] = "card→text"
    return r2


def _parse_single_address(raw: str) -> tuple[str, str]:
    """解析单个邮箱地址，拒绝含控制字符或非法裸地址；返回 (display_name, bare_addr) 或 ('', '')。"""
    if not isinstance(raw, str) or _HEADER_CTRL_RE.search(raw):
        return ("", "")
    text = raw.strip()
    if not text:
        return ("", "")
    display_name, bare = parseaddr(text)
    bare = bare.strip()
    if (
        not bare
        or _HEADER_CTRL_RE.search(display_name)
        or _HEADER_CTRL_RE.search(bare)
        or any(ch in bare for ch in ' \t\r\n<>:;,"')
    ):
        return ("", "")
    local, sep, domain = bare.partition("@")
    if not local or not sep or not domain or "@" in domain:
        return ("", "")
    return (display_name.strip(), bare)


def _split_recipient_items(raw) -> list[str]:
    if isinstance(raw, (list, tuple)):
        return [str(x) for x in raw if str(x).strip()]
    if isinstance(raw, str):
        return [part for part in re.split(r"[,;，；]+", raw) if part.strip()]
    return []


def parse_mail_recipients(raw) -> list[str]:
    """解析逗号/分号分隔或列表形式的收件人，拒绝含 \\r/\\n 控制字符或非法地址，去重保序。"""
    seen = set()
    result = []
    for item in _split_recipient_items(raw):
        _, bare = _parse_single_address(item)
        if not bare:
            continue
        key = bare.lower()
        if key not in seen:
            seen.add(key)
            result.append(bare)
    return result


def _sanitize_smtp_error(exc: Exception, secrets: list[str]) -> str:
    text = f"{type(exc).__name__}: {exc}"
    variants = []
    for secret in secrets:
        if not secret:
            continue
        variants.append(secret)
        escaped = repr(secret)[1:-1]
        if escaped and escaped != secret:
            variants.append(escaped)
        byte_escaped = repr(secret.encode("utf-8"))[2:-1]
        if byte_escaped and byte_escaped not in (secret, escaped):
            variants.append(byte_escaped)
    # 先替换较长变体，避免短子串提前破坏长串匹配
    for token in sorted(set(variants), key=len, reverse=True):
        text = text.replace(token, "***")
    text = _EMAIL_RE.sub("***@***", text)
    return text[:120]


def send_email(
    subject: str,
    plain_text: str,
    html_body: str = "",
    *,
    host: str | None = None,
    port: int | None = None,
    user: str | None = None,
    password: str | None = None,
    mail_from: str | None = None,
    mail_to: str | list[str] | None = None,
    reply_to: str | None = None,
    timeout: int = 30,
) -> dict:
    """使用 Python 标准库 SMTP 发送日报/周报/月报邮件（465 走 SSL，587/其他支持 STARTTLS）。"""
    raw_host = os.environ.get("SMTP_HOST", "") if host is None else str(host)
    if _HEADER_CTRL_RE.search(raw_host):
        return {
            "ok": False,
            "attempts": 0,
            "host": "",
            "recipients": 0,
            "error": "SMTP_HOST 含非法控制字符",
        }
    smtp_host = raw_host.strip()
    if isinstance(port, bool):
        return {
            "ok": False,
            "attempts": 0,
            "host": smtp_host,
            "recipients": 0,
            "error": "SMTP_PORT 非法",
        }
    port_raw = (os.environ.get("SMTP_PORT", "465") if port is None else str(port)).strip() or "465"
    try:
        smtp_port = int(port_raw)
    except ValueError:
        return {
            "ok": False,
            "attempts": 0,
            "host": smtp_host,
            "recipients": 0,
            "error": "SMTP_PORT 非法",
        }
    if not (1 <= smtp_port <= 65535):
        return {
            "ok": False,
            "attempts": 0,
            "host": smtp_host,
            "recipients": 0,
            "error": "SMTP_PORT 非法",
        }

    smtp_user = (os.environ.get("SMTP_USER", "") if user is None else str(user)).strip()
    smtp_pass = (os.environ.get("SMTP_PASS", "") if password is None else str(password)).strip("\r\n")
    raw_from = os.environ.get("MAIL_FROM", "") if mail_from is None else str(mail_from)
    raw_to = os.environ.get("MAIL_TO", "") if mail_to is None else mail_to
    raw_reply = os.environ.get("MAIL_REPLY_TO", "") if reply_to is None else str(reply_to)

    if (isinstance(raw_to, str) and _HEADER_CTRL_RE.search(raw_to)) or (
        isinstance(raw_to, (list, tuple)) and any(_HEADER_CTRL_RE.search(str(x)) for x in raw_to)
    ):
        return {
            "ok": False,
            "attempts": 0,
            "host": smtp_host,
            "recipients": 0,
            "error": "MAIL_TO 含非法地址或控制字符",
        }
    if _HEADER_CTRL_RE.search(raw_from):
        return {
            "ok": False,
            "attempts": 0,
            "host": smtp_host,
            "recipients": 0,
            "error": "MAIL_FROM 非法或含控制字符",
        }
    if _HEADER_CTRL_RE.search(raw_reply):
        return {
            "ok": False,
            "attempts": 0,
            "host": smtp_host,
            "recipients": 0,
            "error": "MAIL_REPLY_TO 非法或含控制字符",
        }

    raw_recipient_items = _split_recipient_items(raw_to)
    recipients = []
    seen_rcpt = set()
    for item in raw_recipient_items:
        _, bare = _parse_single_address(item)
        if not bare:
            return {
                "ok": False,
                "attempts": 0,
                "host": smtp_host,
                "recipients": 0,
                "error": "MAIL_TO 含非法地址或控制字符",
            }
        key = bare.lower()
        if key not in seen_rcpt:
            seen_rcpt.add(key)
            recipients.append(bare)

    if not smtp_host or not recipients:
        return {
            "ok": False,
            "attempts": 0,
            "host": smtp_host,
            "recipients": len(recipients),
            "error": "SMTP_HOST 或 MAIL_TO 未配置",
        }

    sender_raw = raw_from if raw_from.strip() else (os.environ.get("SMTP_USER", "") if user is None else str(user))
    if not sender_raw.strip():
        return {
            "ok": False,
            "attempts": 0,
            "host": smtp_host,
            "recipients": len(recipients),
            "error": "MAIL_FROM / SMTP_USER 未配置",
        }
    from_name, from_addr = _parse_single_address(sender_raw)
    if not from_addr:
        return {
            "ok": False,
            "attempts": 0,
            "host": smtp_host,
            "recipients": len(recipients),
            "error": "MAIL_FROM 非法或含控制字符",
        }

    reply_header = ""
    reply_bare = ""
    if raw_reply.strip():
        reply_name, reply_bare = _parse_single_address(raw_reply)
        if not reply_bare:
            return {
                "ok": False,
                "attempts": 0,
                "host": smtp_host,
                "recipients": len(recipients),
                "error": "MAIL_REPLY_TO 非法或含控制字符",
            }
        reply_header = formataddr((reply_name, reply_bare)) if reply_name else reply_bare

    clean_subject = re.sub(r"[\r\n\x00]+", " ", str(subject or "")).strip()

    msg = EmailMessage()
    msg["Subject"] = clean_subject
    msg["From"] = formataddr((from_name or "Thoradar", from_addr))
    msg["To"] = recipients[0] if len(recipients) == 1 else "undisclosed-recipients:;"
    msg["Date"] = formatdate(localtime=True)
    if reply_header:
        msg["Reply-To"] = reply_header
    msg.set_content(plain_text, subtype="plain", charset="utf-8")
    if html_body:
        msg.add_alternative(html_body, subtype="html", charset="utf-8")

    secrets_to_mask = [smtp_pass, smtp_user, from_addr, reply_bare, *recipients]
    context = ssl.create_default_context()
    last_error = ""

    for attempt in range(3):
        try:
            if smtp_port == 465:
                with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=timeout, context=context) as server:
                    if smtp_user:
                        server.login(smtp_user, smtp_pass)
                    refused = server.send_message(msg, from_addr=from_addr, to_addrs=recipients)
            else:
                with smtplib.SMTP(smtp_host, smtp_port, timeout=timeout) as server:
                    server.ehlo()
                    if smtp_port == 587 or server.has_extn("starttls"):
                        server.starttls(context=context)
                        server.ehlo()
                    if smtp_user:
                        server.login(smtp_user, smtp_pass)
                    refused = server.send_message(msg, from_addr=from_addr, to_addrs=recipients)
            if refused:
                return {
                    "ok": False,
                    "attempts": attempt + 1,
                    "host": smtp_host,
                    "port": smtp_port,
                    "recipients": len(recipients),
                    "error": f"部分收件人被拒（{len(refused)}/{len(recipients)}）",
                }
            return {
                "ok": True,
                "attempts": attempt + 1,
                "host": smtp_host,
                "port": smtp_port,
                "recipients": len(recipients),
            }
        except (
            smtplib.SMTPAuthenticationError,
            smtplib.SMTPRecipientsRefused,
            smtplib.SMTPSenderRefused,
            smtplib.SMTPDataError,
            smtplib.SMTPNotSupportedError,
        ) as exc:
            # 永久业务/认证/配置拒绝立即失败，不重试
            return {
                "ok": False,
                "attempts": attempt + 1,
                "host": smtp_host,
                "port": smtp_port,
                "recipients": len(recipients),
                "error": _sanitize_smtp_error(exc, secrets_to_mask),
            }
        except smtplib.SMTPResponseException as exc:
            err = _sanitize_smtp_error(exc, secrets_to_mask)
            if 500 <= exc.smtp_code < 600:
                return {
                    "ok": False,
                    "attempts": attempt + 1,
                    "host": smtp_host,
                    "port": smtp_port,
                    "recipients": len(recipients),
                    "error": err,
                }
            last_error = err
        except (OSError, smtplib.SMTPException) as exc:
            last_error = _sanitize_smtp_error(exc, secrets_to_mask)
        if attempt < 2:
            time.sleep(2 * (attempt + 1))

    return {
        "ok": False,
        "attempts": 3,
        "host": smtp_host,
        "port": smtp_port,
        "recipients": len(recipients),
        "error": last_error,
    }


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
