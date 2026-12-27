#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Thoradar 一键配置飞书 + SMTP 邮件推送（GitHub Secrets，人机两用，零第三方依赖）。

安全红线：
- 绝不接受密钥作为命令行参数（防止进入 shell 历史与进程列表）；
- 绝不将密钥写盘；
- 绝不向 stdout/stderr 打印密码或完整 Webhook URL；
- 密钥仅通过环境变量（THORADAR_NEW_FEISHU_WEBHOOK / THORADAR_NEW_SMTP_PASS）、
  标准输入（--feishu-stdin / --pass-stdin）或交互隐藏输入（getpass）读取，
  并仅通过 `gh secret set <NAME>` 的 stdin 管道写入 GitHub Secrets。
"""

import argparse
import getpass
import ipaddress
import json
import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import notify_common as nc  # noqa: E402

FEISHU_SECRET = "FEISHU_WEBHOOK"
EMAIL_REQUIRED_SECRETS = ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS", "MAIL_TO")
EMAIL_OPTIONAL_SECRETS = ("MAIL_FROM", "MAIL_REPLY_TO")
LEGACY_WECOM_SECRET = "WECOM_WEBHOOK"

ENV_FEISHU_WEBHOOK = "THORADAR_NEW_FEISHU_WEBHOOK"
ENV_SMTP_PASS = "THORADAR_NEW_SMTP_PASS"

DEPLOY_WORKFLOW = "deploy_oss.yml"
DEFAULT_BRANCH = "main"
VALID_MODES = ("daily", "weekly", "monthly")
VALID_GUIDE_TOPICS = ("all", "feishu", "email")
GH_TIMEOUT_SECONDS = 60

FEISHU_GUIDE_STEPS: tuple[str, ...] = (
    "用飞书电脑端打开要收日报的群（只想自己看：点左上角「+」→「创建群组」→ 先拉 1 位同事建群，建好后再将其移出即可）。",
    "点群聊天窗口右上角「···（设置）」→ 点击「群机器人」→ 点「添加机器人」。",
    "在列表里找到「自定义机器人」点「添加」，名称填 Thoradar → 点「添加」。",
    "点复制生成的「Webhook 地址」（https://open.feishu.cn/open-apis/bot/v2/hook/...）；安全设置只勾「自定义关键词」并填入 Thoradar（切勿勾「签名校验」或「IP 白名单」）→ 点「完成」。",
)

EMAIL_GUIDE_STEPS: dict[str, tuple[str, ...]] = {
    "qq": (
        "用电脑浏览器打开 mail.qq.com 登录 QQ 邮箱。",
        "点顶部「设置」→ 切到「账户」→ 下滑找到「POP3/SMTP 服务」点「开启」。",
        "按提示完成短信验证，复制弹窗里的 16 位授权码（注意：不要填 QQ 登录密码）。",
    ),
    "163": (
        "用电脑浏览器打开 mail.163.com 登录 163 邮箱。",
        "点顶部「设置」→「POP3/SMTP/IMAP」→ 开启「IMAP/SMTP 服务」或点「新增授权密码」。",
        "按提示完成手机验证，复制 16 位授权密码（注意：不要填邮箱登录密码）。",
    ),
    "gmail": (
        "打开 Google 账号「安全性」页面并确认已开启「两步验证」。",
        "搜索并进入「应用专用密码」，创建一个名为 Thoradar 的专用密码并复制 16 位密码。",
    ),
}

SMTP_PRESETS: dict[str, dict[str, object]] = {
    "qq": {
        "host": "smtp.qq.com",
        "port": 465,
        "hint": "QQ 邮箱（密码填邮箱设置里生成的 16 位授权码）",
    },
    "163": {
        "host": "smtp.163.com",
        "port": 465,
        "hint": "163 邮箱（密码填客户端授权密码）",
    },
    "gmail": {
        "host": "smtp.gmail.com",
        "port": 465,
        "hint": "Gmail（密码填 Google 应用专用密码）",
    },
    "outlook": {
        "host": "smtp.office365.com",
        "port": 587,
        "hint": "Outlook / Office 365",
    },
    "aliyun": {
        "host": "smtp.qiye.aliyun.com",
        "port": 465,
        "hint": "阿里企业邮箱",
    },
    "exmail": {
        "host": "smtp.exmail.qq.com",
        "port": 465,
        "hint": "腾讯企业邮箱",
    },
}

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_PASS_CTRL_RE = re.compile(r"[\r\n\x00]")
_REPO_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)?$")
_DOMAIN_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_LOCAL_PART_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+$")
_ANGLE_ADDR_RE = re.compile(r"^[^<>]*<([^<>\s]+)>$")
_AUTH_ERROR_HINTS = (
    "gh auth login",
    "not logged into",
    "not logged in",
    "authentication",
    "http 401",
    "401 unauthorized",
    "bad credentials",
    "to get started with github cli",
)


class SetupError(Exception):
    """可预期配置或外部命令错误，携带非零退出码、安全提示文案与可选结构化详情。"""

    def __init__(self, message: str, *, exit_code: int = 1, details: dict | None = None):
        super().__init__(message)
        self.exit_code = exit_code
        self.details = dict(details) if details else {}


def _ensure_utf8_stdio() -> None:
    """在非 UTF-8 控制台/管道（如 Windows cp1252）下安全切换 stdout/stderr 编码。"""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def mask_webhook(url: str) -> str:
    """仅保留 Webhook 路径末 4 位，防止完整地址进入日志或回执。"""
    tail = url.rstrip("/").rsplit("/", 1)[-1]
    if len(tail) <= 4:
        return "****"
    return "****" + tail[-4:]


def _scrub_secrets(text: str, secrets: tuple[str, ...] = ()) -> str:
    cleaned = text
    variants: list[str] = []
    for secret in secrets:
        if not secret:
            continue
        variants.append(secret)
        escaped = repr(secret)[1:-1]
        if escaped and escaped != secret:
            variants.append(escaped)
        json_escaped = json.dumps(secret)[1:-1]
        if json_escaped and json_escaped not in (secret, escaped):
            variants.append(json_escaped)
    for token in sorted(set(variants), key=len, reverse=True):
        cleaned = cleaned.replace(token, "***")
    return cleaned


def _strip_single_trailing_newline(raw: str) -> str:
    if raw.endswith("\r\n"):
        return raw[:-2]
    if raw.endswith("\n"):
        return raw[:-1]
    return raw


def _is_valid_email_domain(addr: str) -> bool:
    local, sep, domain = addr.partition("@")
    if not local or not sep or not domain or "@" in domain:
        return False
    if local.startswith(".") or local.endswith(".") or ".." in local or not _LOCAL_PART_RE.fullmatch(local):
        return False
    if len(domain) > 253 or "." not in domain:
        return False
    labels = domain.split(".")
    if len(labels) < 2 or any(not _DOMAIN_LABEL_RE.fullmatch(label) for label in labels):
        return False
    tld = labels[-1]
    return len(tld) >= 2 and not tld.isdigit()


def _parse_strict_mail_item(raw_item: str, *, allow_display_name: bool) -> tuple[str, str]:
    """严格解析单个邮箱项，拦截 parseaddr 吞空格静默拼接（如 `a@b.com extra`）。"""
    if not isinstance(raw_item, str) or _CTRL_RE.search(raw_item):
        return ("", "")
    item = raw_item.strip()
    if not item:
        return ("", "")

    if "<" not in item and ">" not in item:
        if any(ch.isspace() for ch in item) or any(ch in item for ch in ',;:，"；'):
            return ("", "")
        parsed = nc.parse_mail_recipients(item)
        if len(parsed) != 1 or parsed[0] != item or not _is_valid_email_domain(parsed[0]):
            return ("", "")
        return (item, parsed[0])

    if not allow_display_name:
        return ("", "")
    match = _ANGLE_ADDR_RE.fullmatch(item)
    if not match:
        return ("", "")
    bracket_addr = match.group(1)
    parsed = nc.parse_mail_recipients(item)
    if len(parsed) != 1 or parsed[0] != bracket_addr or not _is_valid_email_domain(parsed[0]):
        return ("", "")
    return (item, parsed[0])


def validate_repo(repo: str | None) -> str | None:
    if repo is None:
        return None
    if not isinstance(repo, str) or _CTRL_RE.search(repo):
        raise SetupError("--repo 含非法控制字符。", exit_code=2)
    text = repo.strip()
    if not text or not _REPO_RE.fullmatch(text):
        raise SetupError("--repo 格式无效：请使用 owner/repo 或 host/owner/repo。", exit_code=2)
    parts = text.split("/")
    if any(seg in (".", "..") or seg.startswith("-") for seg in parts):
        raise SetupError("--repo 格式无效：路径段不能为 . / .. 或以 - 开头。", exit_code=2)
    return text


def validate_feishu_webhook(value: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or _CTRL_RE.search(value)
        or any(ch.isspace() for ch in value)
        or not value.startswith("https://")
    ):
        raise SetupError(
            "飞书 Webhook 格式无效：必须以 https:// 开头，且不能包含空白、换行或控制字符。",
            exit_code=2,
        )
    try:
        parsed = urllib.parse.urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise SetupError(
            "飞书 Webhook 格式无效：URL 主机或端口解析失败，请提供合法的 https:// 地址。",
            exit_code=2,
        ) from exc
    if parsed.scheme != "https" or not parsed.hostname:
        raise SetupError(
            "飞书 Webhook 格式无效：必须包含有效主机名且以 https:// 开头。",
            exit_code=2,
        )
    if parsed.username is not None or parsed.password is not None:
        raise SetupError(
            "飞书 Webhook 格式无效：不允许在 https:// URL 中嵌入用户名或密码。",
            exit_code=2,
        )
    if port is not None and not (1 <= port <= 65535):
        raise SetupError(
            "飞书 Webhook 格式无效：端口必须在 1 到 65535 之间（https://）。",
            exit_code=2,
        )
    return value


def validate_smtp_host(value: str) -> str:
    if not isinstance(value, str) or _CTRL_RE.search(value):
        raise SetupError("SMTP 主机名含非法控制字符。", exit_code=2)
    host = value.strip()
    if not host or len(host) > 253 or any(ch.isspace() for ch in host):
        raise SetupError("SMTP 主机名格式无效：请填写标准域名或 IPv4 地址（如 smtp.qq.com）。", exit_code=2)
    if all(ch.isdigit() or ch == "." for ch in host):
        try:
            ipaddress.IPv4Address(host)
            return host
        except ValueError as exc:
            raise SetupError("SMTP 主机名 IPv4 格式无效。", exit_code=2) from exc
    labels = host.split(".")
    if any(not _DOMAIN_LABEL_RE.fullmatch(label) for label in labels):
        raise SetupError("SMTP 主机名格式无效：请填写标准域名或 IPv4 地址（如 smtp.qq.com）。", exit_code=2)
    if len(labels) > 1 and labels[-1].isdigit():
        raise SetupError("SMTP 主机名格式无效：顶级域名不能全为数字。", exit_code=2)
    return host


def validate_smtp_port(value) -> int:
    if isinstance(value, bool):
        raise SetupError("SMTP 端口必须是 1 到 65535 之间的整数。", exit_code=2)
    if isinstance(value, str):
        if _CTRL_RE.search(value) or not value.strip():
            raise SetupError("SMTP 端口必须是 1 到 65535 之间的整数。", exit_code=2)
        raw = value.strip()
    elif isinstance(value, int):
        raw = str(value)
    else:
        raise SetupError("SMTP 端口必须是 1 到 65535 之间的整数。", exit_code=2)
    try:
        port = int(raw)
    except ValueError as exc:
        raise SetupError("SMTP 端口必须是 1 到 65535 之间的整数。", exit_code=2) from exc
    if not (1 <= port <= 65535):
        raise SetupError("SMTP 端口超出合法范围：必须在 1 到 65535 之间。", exit_code=2)
    return port


def validate_smtp_user(value: str) -> str:
    if not isinstance(value, str) or _CTRL_RE.search(value):
        raise SetupError("--smtp-user 必须是纯邮箱地址，且不能包含换行或控制字符。", exit_code=2)
    if not value or any(ch.isspace() for ch in value):
        raise SetupError("--smtp-user 必须是纯邮箱地址（如 name@qq.com），不含空白或显示名。", exit_code=2)
    _, bare = _parse_strict_mail_item(value, allow_display_name=False)
    if not bare or bare != value:
        raise SetupError("--smtp-user 不是有效的纯邮箱地址。", exit_code=2)
    return value


def validate_mail_to(value: str) -> list[str]:
    if not isinstance(value, str) or _CTRL_RE.search(value):
        raise SetupError("--mail-to 含非法控制字符或换行。", exit_code=2)
    raw_items = [part.strip() for part in re.split(r"[,;，；]+", value) if part.strip()]
    if not raw_items:
        raise SetupError("--mail-to 不能为空：请提供至少一个收件邮箱。", exit_code=2)
    for item in raw_items:
        _, bare = _parse_strict_mail_item(item, allow_display_name=True)
        if not bare:
            raise SetupError("--mail-to 包含无效邮箱地址：请用逗号或分号分隔有效邮箱。", exit_code=2)
    recipients = nc.parse_mail_recipients(value)
    if not recipients or any(not _is_valid_email_domain(addr) for addr in recipients):
        raise SetupError("--mail-to 未解析出有效收件邮箱。", exit_code=2)
    return recipients


def validate_optional_mail_address(value: str, flag_name: str) -> str:
    if not isinstance(value, str) or _CTRL_RE.search(value):
        raise SetupError(f"{flag_name} 含非法控制字符或换行。", exit_code=2)
    text = value.strip()
    if not text or len(re.split(r"[,;，；]+", text)) != 1:
        raise SetupError(f"{flag_name} 必须是单个有效邮箱地址。", exit_code=2)
    normalized, bare = _parse_strict_mail_item(text, allow_display_name=True)
    if not bare:
        raise SetupError(f"{flag_name} 不是有效的邮箱地址。", exit_code=2)
    return normalized


def validate_smtp_pass(value: str) -> str:
    if not isinstance(value, str) or not value or not value.strip():
        raise SetupError("SMTP 密码/授权码不能为空。", exit_code=2)
    if _PASS_CTRL_RE.search(value):
        raise SetupError("SMTP 密码/授权码不能包含换行或空字节控制字符。", exit_code=2)
    return value


def read_secret(*, env_name: str, from_stdin: bool, prompt: str, stdin_flag: str) -> str:
    if from_stdin:
        if sys.stdin is None:
            raise SetupError("标准输入不可用，无法读取敏感输入。", exit_code=2)
        try:
            buf = getattr(sys.stdin, "buffer", None)
            if buf is not None:
                raw = buf.read().decode("utf-8")
            else:
                raw = sys.stdin.read()
        except UnicodeDecodeError as exc:
            raise SetupError(
                "标准输入不是有效的 UTF-8 编码：请以 UTF-8 管道或环境变量传入敏感输入。",
                exit_code=2,
            ) from exc
        except OSError as exc:
            raise SetupError(f"读取标准输入失败：{exc}", exit_code=2) from exc
        return _strip_single_trailing_newline(raw)
    if env_name in os.environ:
        return os.environ[env_name]
    if sys.stdin is None or not sys.stdin.isatty():
        raise SetupError(
            f"非交互环境无法交互输入，请改用环境变量 {env_name} 或 {stdin_flag} 管道传入。",
            exit_code=2,
        )
    try:
        return getpass.getpass(prompt)
    except (EOFError, KeyboardInterrupt, OSError) as exc:
        raise SetupError(
            f"未能读取敏感输入：非交互环境请改用环境变量 {env_name} 或 {stdin_flag} 管道传入。",
            exit_code=2,
        ) from exc


def _is_auth_error(text: str) -> bool:
    low = (text or "").lower()
    return any(hint in low for hint in _AUTH_ERROR_HINTS)


def _decode_stream_fragment(value) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, str):
        return value
    return ""


def _run_gh(
    args: list[str],
    *,
    repo: str | None = None,
    stdin_text: str | None = None,
    secrets_to_scrub: tuple[str, ...] = (),
) -> str:
    cmd = ["gh", *args]
    if repo:
        cmd.extend(["--repo", repo])
    for secret in secrets_to_scrub:
        if secret and any(secret in part for part in cmd):
            raise SetupError("内部安全拦截：禁止将密钥放入命令行参数。", exit_code=1)
    env = {**os.environ, "GH_PROMPT_DISABLED": "1"}
    try:
        proc = subprocess.run(
            cmd,
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=GH_TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError as exc:
        raise SetupError(
            "未检测到 gh CLI：请先安装 GitHub CLI（https://cli.github.com/）并运行 gh auth login 登录后再试。",
            exit_code=1,
        ) from exc
    except subprocess.TimeoutExpired as exc:
        partial = _scrub_secrets(
            (_decode_stream_fragment(exc.stderr) or _decode_stream_fragment(exc.output)).strip(),
            secrets_to_scrub,
        )
        suffix = f"（{re.sub(r'\\s+', ' ', partial)[:120]}）" if partial else ""
        raise SetupError(
            f"gh 命令执行超时（超过 {GH_TIMEOUT_SECONDS} 秒），请检查网络或重试{suffix}。",
            exit_code=1,
        ) from exc
    except OSError as exc:
        detail = _scrub_secrets(str(exc), secrets_to_scrub)
        raise SetupError(f"调用 gh CLI 失败：{detail}", exit_code=1) from exc
    if proc.returncode != 0:
        raw_err = (proc.stderr or proc.stdout or "").strip()
        combined = _scrub_secrets(raw_err, secrets_to_scrub)
        if _is_auth_error(combined):
            raise SetupError(
                "gh CLI 尚未登录或登录已失效：请先运行 gh auth login 完成授权后再试。",
                exit_code=1,
            )
        detail = re.sub(r"\s+", " ", combined)[:200] or f"退出码 {proc.returncode}"
        raise SetupError(f"gh 命令执行失败：{detail}", exit_code=1)
    return proc.stdout or ""


def _list_secrets(repo: str | None = None) -> dict[str, str]:
    raw = _run_gh(["secret", "list", "--json", "name,updatedAt"], repo=repo)
    try:
        items = json.loads(raw or "[]")
    except json.JSONDecodeError as exc:
        raise SetupError("无法解析 gh secret list 返回的 JSON。", exit_code=1) from exc
    if not isinstance(items, list):
        raise SetupError("gh secret list 返回格式异常。", exit_code=1)
    out: dict[str, str] = {}
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            out[item["name"]] = str(item.get("updatedAt") or "")
    return out


def prepare_feishu(*, from_stdin: bool = False) -> str:
    """前置读取并校验飞书 Webhook，不触发任何外部命令。"""
    guide_block = "\n".join(f"  {idx}. {step}" for idx, step in enumerate(FEISHU_GUIDE_STEPS, 1))
    raw = read_secret(
        env_name=ENV_FEISHU_WEBHOOK,
        from_stdin=from_stdin,
        prompt=(
            "【4 步获取飞书群机器人 Webhook（建议用飞书电脑端）】\n"
            f"{guide_block}\n"
            "请粘贴复制好的 Webhook 地址后按回车（屏幕不显示字是正常的）: "
        ),
        stdin_flag="--feishu-stdin",
    )
    return validate_feishu_webhook(raw)


def prepare_email_args(
    *,
    preset: str | None = None,
    smtp_host: str | None = None,
    smtp_port: str | int | None = None,
    smtp_user: str | None = None,
    mail_to: str | None = None,
    mail_from: str | None = None,
    mail_reply_to: str | None = None,
) -> dict:
    """前置校验所有非敏感邮件参数，不读取密码、不触发任何外部命令。"""
    preset_key: str | None = None
    preset_hint = ""
    resolved_host = smtp_host
    resolved_port = smtp_port

    if preset is not None:
        if _CTRL_RE.search(preset):
            raise SetupError("--preset 含非法控制字符。", exit_code=2)
        preset_key = preset.strip().lower()
        if preset_key not in SMTP_PRESETS:
            valid = ", ".join(SMTP_PRESETS)
            raise SetupError(f"未知邮箱预设 '{preset}'；可选：{valid}。", exit_code=2)
        preset_cfg = SMTP_PRESETS[preset_key]
        preset_hint = str(preset_cfg["hint"])
        if not resolved_host:
            resolved_host = str(preset_cfg["host"])
        if resolved_port is None:
            resolved_port = int(preset_cfg["port"])

    if not resolved_host:
        raise SetupError("请指定 --preset <名称> 或显式提供 --smtp-host。", exit_code=2)
    if resolved_port is None:
        resolved_port = 465

    host = validate_smtp_host(resolved_host)
    port = validate_smtp_port(resolved_port)

    if not smtp_user:
        raise SetupError("请通过 --smtp-user 提供发件登录邮箱。", exit_code=2)
    user = validate_smtp_user(smtp_user)

    if not mail_to:
        raise SetupError("请通过 --mail-to 提供收件邮箱（多个用逗号或分号分隔）。", exit_code=2)
    recipients = validate_mail_to(mail_to)

    validated_from: str | None = None
    if mail_from is not None:
        validated_from = validate_optional_mail_address(mail_from, "--mail-from")

    validated_reply_to: str | None = None
    if mail_reply_to is not None:
        validated_reply_to = validate_optional_mail_address(mail_reply_to, "--mail-reply-to")

    return {
        "preset": preset_key,
        "preset_hint": preset_hint,
        "host": host,
        "port": port,
        "user": user,
        "recipients": recipients,
        "mail_from": validated_from,
        "mail_reply_to": validated_reply_to,
    }


def prepare_email_secret(email_args: dict, *, pass_stdin: bool = False) -> dict:
    """读取并校验 SMTP 密码，返回可直接写入的邮件计划。"""
    preset_key = email_args.get("preset")
    preset_hint = email_args["preset_hint"]
    steps = EMAIL_GUIDE_STEPS.get(str(preset_key or ""))
    prefix = ""
    if steps:
        guide_block = "\n".join(f"  {idx}. {step}" for idx, step in enumerate(steps, 1))
        prefix = f"【获取 {preset_key} 邮箱授权码步骤】\n{guide_block}\n"
    prompt = (
        f"{prefix}请输入 SMTP 密码/授权码（{preset_hint}，输入不显示字是正常的）: "
        if preset_hint
        else "请输入 SMTP 密码/授权码（输入不显示字是正常的）: "
    )
    raw_pass = read_secret(
        env_name=ENV_SMTP_PASS,
        from_stdin=pass_stdin,
        prompt=prompt,
        stdin_flag="--pass-stdin",
    )
    smtp_pass = validate_smtp_pass(raw_pass)
    return {**email_args, "smtp_pass": smtp_pass}


def action_guide(topic: str = "all") -> dict:
    if topic not in VALID_GUIDE_TOPICS:
        raise SetupError(f"--guide 仅支持 {', '.join(VALID_GUIDE_TOPICS)}。", exit_code=2)
    payload: dict[str, object] = {"ok": True, "action": "guide", "topic": topic}
    if topic in ("all", "feishu"):
        payload["feishu"] = {
            "title": "飞书群自定义机器人 4 步创建（建议用飞书电脑端）",
            "keyword": "Thoradar",
            "avoid": ["签名校验", "IP 白名单"],
            "steps": list(FEISHU_GUIDE_STEPS),
            "command": "python tools/setup_push.py --set-feishu --test",
        }
    if topic in ("all", "email"):
        payload["email"] = {
            "title": "常用邮箱 16 位 SMTP 授权码获取（切勿填邮箱登录密码）",
            "guides": {k: list(v) for k, v in EMAIL_GUIDE_STEPS.items()},
            "command": "python tools/setup_push.py --set-email --preset qq --smtp-user <你的QQ邮箱> --mail-to <收件邮箱> --test",
        }
    return payload


def action_list_presets() -> dict:
    return {
        "ok": True,
        "action": "list-presets",
        "presets": {k: dict(v) for k, v in SMTP_PRESETS.items()},
    }


def action_check(repo: str | None = None) -> dict:
    secrets = _list_secrets(repo=repo)
    feishu_ok = FEISHU_SECRET in secrets
    email_present = [name for name in EMAIL_REQUIRED_SECRETS if name in secrets]
    email_missing = [name for name in EMAIL_REQUIRED_SECRETS if name not in secrets]
    email_optional_present = [name for name in EMAIL_OPTIONAL_SECRETS if name in secrets]
    email_ok = len(email_missing) == 0
    legacy_wecom = LEGACY_WECOM_SECRET in secrets

    if not feishu_ok and not email_ok:
        if legacy_wecom:
            next_step = (
                "先清理废弃 WECOM_WEBHOOK 并配置新通道："
                "python tools/setup_push.py --clean-legacy && python tools/setup_push.py --set-feishu"
            )
        elif email_present:
            next_step = (
                f"邮件尚缺 {', '.join(email_missing)}，请运行："
                "python tools/setup_push.py --set-email --preset qq --smtp-user <发件邮箱> --mail-to <收件邮箱>"
            )
        else:
            next_step = (
                "先配置飞书或邮件通道：python tools/setup_push.py --set-feishu"
                " 或 python tools/setup_push.py --set-email --preset qq --smtp-user <发件邮箱> --mail-to <收件邮箱>"
            )
    elif legacy_wecom:
        next_step = "清理已废弃的 WECOM_WEBHOOK：python tools/setup_push.py --clean-legacy"
    elif feishu_ok and not email_ok:
        if email_present:
            next_step = (
                f"飞书已就绪，邮件尚缺 {', '.join(email_missing)}；"
                "可先验飞书：python tools/setup_push.py --test"
            )
        else:
            next_step = (
                "飞书已就绪，触发一次真推验收：python tools/setup_push.py --test"
                "（如需补配邮件可运行 --set-email --preset qq）"
            )
    elif email_ok and not feishu_ok:
        next_step = (
            "邮件已就绪，触发一次真推验收：python tools/setup_push.py --test"
            "（如需补配飞书可运行 --set-feishu）"
        )
    else:
        next_step = "飞书与邮件均已配齐，触发一次真推验收：python tools/setup_push.py --test"

    return {
        "ok": True,
        "action": "check",
        "feishu": {
            "configured": feishu_ok,
            "updated_at": secrets.get(FEISHU_SECRET),
        },
        "email": {
            "configured": email_ok,
            "present": email_present,
            "missing": email_missing,
            "optional_present": email_optional_present,
        },
        "legacy": {
            "wecom_webhook_present": legacy_wecom,
        },
        "next_step": next_step,
    }


def action_set_feishu(
    *,
    repo: str | None = None,
    from_stdin: bool = False,
    webhook: str | None = None,
) -> dict:
    resolved_webhook = (
        validate_feishu_webhook(webhook)
        if webhook is not None
        else prepare_feishu(from_stdin=from_stdin)
    )
    _run_gh(
        ["secret", "set", FEISHU_SECRET],
        repo=repo,
        stdin_text=resolved_webhook,
        secrets_to_scrub=(resolved_webhook,),
    )
    return {
        "ok": True,
        "action": "set-feishu",
        "secret": FEISHU_SECRET,
        "masked": mask_webhook(resolved_webhook),
        "next_step": "python tools/setup_push.py --test",
    }


def action_set_email(
    *,
    repo: str | None = None,
    preset: str | None = None,
    smtp_host: str | None = None,
    smtp_port: str | int | None = None,
    smtp_user: str | None = None,
    mail_to: str | None = None,
    mail_from: str | None = None,
    mail_reply_to: str | None = None,
    pass_stdin: bool = False,
    plan: dict | None = None,
) -> dict:
    if plan is None:
        email_args = prepare_email_args(
            preset=preset,
            smtp_host=smtp_host,
            smtp_port=smtp_port,
            smtp_user=smtp_user,
            mail_to=mail_to,
            mail_from=mail_from,
            mail_reply_to=mail_reply_to,
        )
        plan = prepare_email_secret(email_args, pass_stdin=pass_stdin)

    host = plan["host"]
    port = plan["port"]
    user = plan["user"]
    recipients = plan["recipients"]
    validated_from = plan["mail_from"]
    validated_reply_to = plan["mail_reply_to"]
    smtp_pass = plan["smtp_pass"]
    preset_key = plan["preset"]

    pairs: list[tuple[str, str]] = [
        ("SMTP_HOST", host),
        ("SMTP_PORT", str(port)),
        ("SMTP_USER", user),
        ("SMTP_PASS", smtp_pass),
        ("MAIL_TO", ",".join(recipients)),
    ]
    if validated_from is not None:
        pairs.append(("MAIL_FROM", validated_from))
    if validated_reply_to is not None:
        pairs.append(("MAIL_REPLY_TO", validated_reply_to))

    all_names = [name for name, _ in pairs]
    written: list[str] = []
    for idx, (name, value) in enumerate(pairs):
        try:
            _run_gh(
                ["secret", "set", name],
                repo=repo,
                stdin_text=value,
                secrets_to_scrub=(smtp_pass,),
            )
        except SetupError as exc:
            remaining = all_names[idx:]
            written_text = ", ".join(written) if written else "无"
            remaining_text = ", ".join(remaining)
            recovery_hint = "修复问题后直接重跑同一命令即可幂等补齐。"
            raise SetupError(
                f"写入 {name} 失败：{exc}（已写入：{written_text}；未完成：{remaining_text}）。{recovery_hint}",
                exit_code=exc.exit_code,
                details={
                    "failed_secret": name,
                    "secrets_written": list(written),
                    "secrets_remaining": remaining,
                    "recovery_hint": recovery_hint,
                },
            ) from exc
        written.append(name)

    result: dict[str, object] = {
        "ok": True,
        "action": "set-email",
        "preset": preset_key,
        "smtp_host": host,
        "smtp_port": port,
        "mail_from": validated_from or user,
        "recipients_count": len(recipients),
        "secrets_set": written,
        "next_step": "python tools/setup_push.py --test",
    }
    if validated_from is None:
        result["note"] = "未覆写可选 MAIL_FROM（若远端曾单独配置，请确认与当前账号一致）"
    return result


def action_clean_legacy(*, repo: str | None = None) -> dict:
    secrets = _list_secrets(repo=repo)
    if LEGACY_WECOM_SECRET not in secrets:
        return {
            "ok": True,
            "action": "clean-legacy",
            "secret": LEGACY_WECOM_SECRET,
            "deleted": False,
            "message": "远端未发现已废弃的 WECOM_WEBHOOK，无需清理。",
        }
    _run_gh(["secret", "delete", LEGACY_WECOM_SECRET], repo=repo)
    return {
        "ok": True,
        "action": "clean-legacy",
        "secret": LEGACY_WECOM_SECRET,
        "deleted": True,
        "message": "已删除废弃的 GitHub Secret: WECOM_WEBHOOK。",
    }


def action_test(*, repo: str | None = None, mode: str = "daily") -> dict:
    if mode not in VALID_MODES:
        raise SetupError(f"--mode 仅支持 {', '.join(VALID_MODES)}。", exit_code=2)
    input_flag = f"notify_{mode}=true"
    out = _run_gh(
        ["workflow", "run", DEPLOY_WORKFLOW, "--ref", DEFAULT_BRANCH, "-f", input_flag],
        repo=repo,
    )
    return {
        "ok": True,
        "action": "test",
        "workflow": DEPLOY_WORKFLOW,
        "ref": DEFAULT_BRANCH,
        "mode": mode,
        "input": input_flag,
        "output": out.strip(),
    }


def _format_human(result: dict) -> str:
    action = result.get("action")
    if action == "guide":
        blocks: list[str] = []
        feishu = result.get("feishu")
        if isinstance(feishu, dict):
            lines = [f"【{feishu['title']}】"]
            for idx, step in enumerate(feishu["steps"], 1):
                lines.append(f"  {idx}. {step}")
            lines.append(f"  配置并试推：{feishu['command']}")
            blocks.append("\n".join(lines))
        email = result.get("email")
        if isinstance(email, dict):
            lines = [f"【{email['title']}】"]
            for provider, steps in email["guides"].items():
                lines.append(f"  [{provider}]")
                for idx, step in enumerate(steps, 1):
                    lines.append(f"    {idx}. {step}")
            lines.append(f"  配置并试推：{email['command']}")
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks)

    if action == "list-presets":
        lines = ["内置邮箱 SMTP 预设（使用 --set-email --preset <名称>）："]
        for key, cfg in result["presets"].items():
            lines.append(f"  - {key:<8} {cfg['host']}:{cfg['port']}  {cfg['hint']}")
        return "\n".join(lines)

    if action == "check":
        feishu = result["feishu"]
        email = result["email"]
        legacy = result["legacy"]
        f_status = (
            "已配置" + (f"（更新于 {feishu['updated_at']}）" if feishu.get("updated_at") else "")
            if feishu["configured"]
            else "未配置"
        )
        if email["configured"]:
            e_status = "已配齐"
            if email["optional_present"]:
                e_status += f"（另含可选：{', '.join(email['optional_present'])}）"
        elif email["present"]:
            e_status = f"未配齐（缺少：{', '.join(email['missing'])}）"
        else:
            e_status = f"未配置（需要：{', '.join(email['missing'])}）"
        l_status = (
            "发现残留 WECOM_WEBHOOK（建议 --clean-legacy 清理）"
            if legacy["wecom_webhook_present"]
            else "无废弃 Secret 残留"
        )
        return "\n".join([
            f"飞书推送（FEISHU_WEBHOOK）：{f_status}",
            f"邮件推送（SMTP + MAIL_TO）：{e_status}",
            f"历史遗留检查：{l_status}",
            f"下一步：{result['next_step']}",
        ])

    if action == "set-feishu":
        return "\n".join([
            f"已安全写入 GitHub Secret: {result['secret']}（{result['masked']}）",
            f"下一步：{result['next_step']}",
        ])

    if action == "set-email":
        preset_note = f"（预设 {result['preset']}）" if result.get("preset") else ""
        lines = [
            f"已安全写入邮件推送配置{preset_note}：{result['smtp_host']}:{result['smtp_port']}，收件人 {result['recipients_count']} 位",
            f"已写入 Secrets：{', '.join(result['secrets_set'])}",
        ]
        if result.get("note"):
            lines.append(f"提示：{result['note']}")
        lines.append(f"下一步：{result['next_step']}")
        return "\n".join(lines)

    if action == "clean-legacy":
        return str(result["message"])

    if action == "test":
        lines = [f"已触发真推验收：{result['workflow']}（ref={result['ref']}，{result['input']}）"]
        if result.get("output"):
            lines.append(result["output"])
        return "\n".join(lines)

    return json.dumps(result, ensure_ascii=False)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="一键检查与配置 Thoradar 飞书 / SMTP 邮件推送（GitHub Secrets）",
    )
    parser.add_argument("--check", action="store_true", help="检查当前飞书/邮件 Secrets 配置与遗留项")
    parser.add_argument(
        "--guide",
        nargs="?",
        const="all",
        choices=VALID_GUIDE_TOPICS,
        help="查看零基础分步操作指引（不触网；可选 feishu / email / all）",
    )
    parser.add_argument("--list-presets", action="store_true", help="列出内置常用邮箱 SMTP 预设（不触网）")
    parser.add_argument(
        "--set-feishu",
        action="store_true",
        help=f"配置 FEISHU_WEBHOOK（仅从 {ENV_FEISHU_WEBHOOK} / --feishu-stdin / getpass 读取）",
    )
    parser.add_argument("--feishu-stdin", action="store_true", help="从标准输入读取飞书 Webhook")
    parser.add_argument(
        "--set-email",
        action="store_true",
        help=f"配置 SMTP 邮件 Secrets（密码仅从 {ENV_SMTP_PASS} / --pass-stdin / getpass 读取）",
    )
    parser.add_argument("--preset", help=f"邮箱预设：{', '.join(SMTP_PRESETS)}")
    parser.add_argument("--smtp-host", help="自定义 SMTP 主机地址（未用 --preset 时必填）")
    parser.add_argument("--smtp-port", help="SMTP 端口（1..65535，默认 465 或预设端口）")
    parser.add_argument("--smtp-user", help="发件登录邮箱（纯邮箱地址）")
    parser.add_argument("--mail-to", help="收件邮箱列表（多个用逗号或分号分隔）")
    parser.add_argument("--mail-from", help="可选发件人地址（默认使用 --smtp-user）")
    parser.add_argument("--mail-reply-to", help="可选回复地址")
    parser.add_argument("--pass-stdin", action="store_true", help="从标准输入读取 SMTP 密码/授权码")
    parser.add_argument("--clean-legacy", action="store_true", help="若远端存在废弃的 WECOM_WEBHOOK 则清理")
    parser.add_argument("--test", action="store_true", help="触发一次 deploy_oss.yml 真推验收")
    parser.add_argument("--mode", choices=VALID_MODES, default="daily", help="配合 --test 指定推送类型（默认 daily）")
    parser.add_argument("--repo", help="可选覆写目标仓库（格式 owner/repo）")
    parser.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果，便于 Agent 解析")
    return parser


def main(argv=None) -> int:
    _ensure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)

    requested = [
        flag
        for flag, enabled in (
            ("guide", args.guide is not None),
            ("list-presets", args.list_presets),
            ("clean-legacy", args.clean_legacy),
            ("set-feishu", args.set_feishu),
            ("set-email", args.set_email),
            ("check", args.check),
            ("test", args.test),
        )
        if enabled
    ]

    try:
        if not requested:
            raise SetupError(
                "请至少指定一项操作：--guide / --check / --list-presets / --set-feishu / --set-email / --clean-legacy / --test",
                exit_code=2,
            )
        if args.feishu_stdin and args.pass_stdin:
            raise SetupError("不能在同一次调用中同时使用 --feishu-stdin 与 --pass-stdin。", exit_code=2)
        if args.set_feishu and args.set_email:
            if args.feishu_stdin and ENV_SMTP_PASS not in os.environ:
                raise SetupError(
                    f"同时配置飞书与邮件且使用 --feishu-stdin 时，请通过环境变量 {ENV_SMTP_PASS} 传入 SMTP 密码。",
                    exit_code=2,
                )
            if args.pass_stdin and ENV_FEISHU_WEBHOOK not in os.environ:
                raise SetupError(
                    f"同时配置飞书与邮件且使用 --pass-stdin 时，请通过环境变量 {ENV_FEISHU_WEBHOOK} 传入飞书 Webhook。",
                    exit_code=2,
                )

        # 第一阶段：前置完成全部参数校验与密钥读取，确认无误后再执行任何 gh 写操作
        repo = validate_repo(args.repo)
        if args.test and args.mode not in VALID_MODES:
            raise SetupError(f"--mode 仅支持 {', '.join(VALID_MODES)}。", exit_code=2)

        email_args = (
            prepare_email_args(
                preset=args.preset,
                smtp_host=args.smtp_host,
                smtp_port=args.smtp_port,
                smtp_user=args.smtp_user,
                mail_to=args.mail_to,
                mail_from=args.mail_from,
                mail_reply_to=args.mail_reply_to,
            )
            if args.set_email
            else None
        )
        prepared_webhook = prepare_feishu(from_stdin=args.feishu_stdin) if args.set_feishu else None
        prepared_email_plan = (
            prepare_email_secret(email_args, pass_stdin=args.pass_stdin)
            if email_args is not None
            else None
        )

        # 第二阶段：执行已校验的操作
        results: list[dict] = []
        for action in requested:
            if action == "guide":
                results.append(action_guide(topic=args.guide))
            elif action == "list-presets":
                results.append(action_list_presets())
            elif action == "clean-legacy":
                results.append(action_clean_legacy(repo=repo))
            elif action == "set-feishu":
                results.append(action_set_feishu(repo=repo, webhook=prepared_webhook))
            elif action == "set-email":
                results.append(action_set_email(repo=repo, plan=prepared_email_plan))
            elif action == "check":
                results.append(action_check(repo=repo))
            elif action == "test":
                results.append(action_test(repo=repo, mode=args.mode))

        if args.as_json:
            payload = results[0] if len(results) == 1 else {"ok": True, "actions": results}
            print(json.dumps(payload, ensure_ascii=False))
        else:
            print("\n\n".join(_format_human(item) for item in results))
        return 0
    except SetupError as exc:
        if args.as_json:
            err_payload = {"ok": False, "error": str(exc), **exc.details}
            print(json.dumps(err_payload, ensure_ascii=False))
        else:
            print(f"错误：{exc}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
