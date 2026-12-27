#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/setup_push.py 完整单测（全量 mock subprocess.run，绝不触碰远端 GitHub Secrets）。"""

import io
import json
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import setup_push as sp  # noqa: E402


def _completed(stdout: str = "", stderr: str = "", returncode: int = 0):
    return subprocess.CompletedProcess(args=["gh"], returncode=returncode, stdout=stdout, stderr=stderr)


@pytest.fixture(autouse=True)
def _clean_secret_env(monkeypatch):
    """确保每个用例环境干净，且意外漏 mock 时绝不调用真实 gh。"""
    monkeypatch.delenv(sp.ENV_FEISHU_WEBHOOK, raising=False)
    monkeypatch.delenv(sp.ENV_SMTP_PASS, raising=False)


def _run_main(argv: list[str], capsys) -> tuple[int, str, str]:
    code = sp.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


# ---------------------------------------------------------------------------
# 1. --list-presets（纯本地输出，不触网）
# ---------------------------------------------------------------------------


def test_guide_human_and_json_no_subprocess(capsys):
    with mock.patch.object(sp.subprocess, "run", side_effect=AssertionError("不得调用 subprocess")) as mocked:
        code, out, err = _run_main(["--guide"], capsys)
        assert code == 0 and err == ""
        assert "自定义机器人" in out and "Thoradar" in out and "签名校验" in out
        assert "mail.qq.com" in out and "mail.163.com" in out

        code_f, out_f, err_f = _run_main(["--guide", "feishu", "--json"], capsys)
        assert code_f == 0 and err_f == ""
        data_f = json.loads(out_f)
        assert data_f["ok"] is True and data_f["action"] == "guide" and data_f["topic"] == "feishu"
        assert data_f["feishu"]["keyword"] == "Thoradar"
        assert len(data_f["feishu"]["steps"]) == 4
        assert "email" not in data_f

        code_e, out_e, err_e = _run_main(["--guide", "email", "--json"], capsys)
        assert code_e == 0 and err_e == ""
        data_e = json.loads(out_e)
        assert data_e["ok"] is True and data_e["topic"] == "email"
        assert {"qq", "163", "gmail"} <= set(data_e["email"]["guides"])
        assert "feishu" not in data_e
        mocked.assert_not_called()


def test_list_presets_human_and_json_no_subprocess(capsys):
    with mock.patch.object(sp.subprocess, "run", side_effect=AssertionError("不得调用 subprocess")) as mocked:
        code, out, err = _run_main(["--list-presets"], capsys)
        assert code == 0 and err == ""
        for name, cfg in sp.SMTP_PRESETS.items():
            assert name in out
            assert str(cfg["host"]) in out
            assert str(cfg["port"]) in out

        code_j, out_j, err_j = _run_main(["--list-presets", "--json"], capsys)
        assert code_j == 0 and err_j == ""
        payload = json.loads(out_j)
        assert payload["ok"] is True
        assert payload["action"] == "list-presets"
        assert set(payload["presets"]) == {"qq", "163", "gmail", "outlook", "aliyun", "exmail"}
        assert payload["presets"]["qq"]["host"] == "smtp.qq.com"
        assert payload["presets"]["qq"]["port"] == 465
        assert payload["presets"]["outlook"]["host"] == "smtp.office365.com"
        assert payload["presets"]["outlook"]["port"] == 587
        mocked.assert_not_called()


# ---------------------------------------------------------------------------
# 2. --check（未配 / 仅飞书 / 邮件缺项 / 双配 / 含废弃 WECOM_WEBHOOK / --repo）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("remote_secrets", "expect_feishu", "expect_email", "expect_missing", "expect_wecom", "hint_token"),
    [
        ([], False, False, list(sp.EMAIL_REQUIRED_SECRETS), False, "--set-feishu"),
        (
            [{"name": "FEISHU_WEBHOOK", "updatedAt": "2026-12-27T01:00:00Z"}],
            True,
            False,
            list(sp.EMAIL_REQUIRED_SECRETS),
            False,
            "--test",
        ),
        (
            [
                {"name": "FEISHU_WEBHOOK", "updatedAt": "2026-12-27T01:00:00Z"},
                {"name": "SMTP_HOST", "updatedAt": "2026-12-27T01:00:00Z"},
                {"name": "SMTP_USER", "updatedAt": "2026-12-27T01:00:00Z"},
            ],
            True,
            False,
            ["SMTP_PORT", "SMTP_PASS", "MAIL_TO"],
            False,
            "SMTP_PASS",
        ),
        (
            [
                {"name": "FEISHU_WEBHOOK", "updatedAt": "2026-12-27T01:00:00Z"},
                {"name": "SMTP_HOST", "updatedAt": "2026-12-27T01:00:00Z"},
                {"name": "SMTP_PORT", "updatedAt": "2026-12-27T01:00:00Z"},
                {"name": "SMTP_USER", "updatedAt": "2026-12-27T01:00:00Z"},
                {"name": "SMTP_PASS", "updatedAt": "2026-12-27T01:00:00Z"},
                {"name": "MAIL_TO", "updatedAt": "2026-12-27T01:00:00Z"},
                {"name": "MAIL_FROM", "updatedAt": "2026-12-27T01:00:00Z"},
                {"name": "MAIL_REPLY_TO", "updatedAt": "2026-12-27T01:00:00Z"},
            ],
            True,
            True,
            [],
            False,
            "--test",
        ),
        (
            [
                {"name": "FEISHU_WEBHOOK", "updatedAt": "2026-12-27T01:00:00Z"},
                {"name": "WECOM_WEBHOOK", "updatedAt": "2026-11-01T01:00:00Z"},
            ],
            True,
            False,
            list(sp.EMAIL_REQUIRED_SECRETS),
            True,
            "--clean-legacy",
        ),
    ],
)
def test_check_states_json_and_human(
    remote_secrets,
    expect_feishu,
    expect_email,
    expect_missing,
    expect_wecom,
    hint_token,
    capsys,
):
    raw = json.dumps(remote_secrets)
    with mock.patch.object(sp.subprocess, "run", return_value=_completed(stdout=raw)) as mocked:
        code, out, err = _run_main(["--check", "--json", "--repo", "octo/thoradar"], capsys)
        assert code == 0 and err == ""
        data = json.loads(out)
        assert data["ok"] is True
        assert data["action"] == "check"
        assert data["feishu"]["configured"] is expect_feishu
        assert data["email"]["configured"] is expect_email
        assert data["email"]["missing"] == expect_missing
        assert data["legacy"]["wecom_webhook_present"] is expect_wecom
        assert hint_token in data["next_step"]
        cmd = mocked.call_args.args[0]
        assert cmd == ["gh", "secret", "list", "--json", "name,updatedAt", "--repo", "octo/thoradar"]

        code_h, out_h, err_h = _run_main(["--check"], capsys)
        assert code_h == 0 and err_h == ""
        assert "飞书推送" in out_h and "邮件推送" in out_h and "下一步" in out_h
        for missing_name in expect_missing:
            assert missing_name in out_h
        if expect_wecom:
            assert "WECOM_WEBHOOK" in out_h


# ---------------------------------------------------------------------------
# 3. --set-feishu（env / stdin / getpass、脱敏、绝不进 argv 与零泄露、拒绝非法输入）
# ---------------------------------------------------------------------------


def test_set_feishu_via_env_uses_stdin_pipe_and_never_leaks(monkeypatch, capsys):
    secret_url = "https://open.feishu.cn/open-apis/bot/v2/hook/secret-token-9f8e7d6c"
    monkeypatch.setenv(sp.ENV_FEISHU_WEBHOOK, secret_url)

    with mock.patch.object(sp.subprocess, "run", return_value=_completed()) as mocked:
        code, out, err = _run_main(["--set-feishu", "--repo", "octo/thoradar"], capsys)
        assert code == 0 and err == ""
        assert secret_url not in out and secret_url not in err
        assert "secret-token" not in out
        assert "****7d6c" in out

        cmd = mocked.call_args.args[0]
        kwargs = mocked.call_args.kwargs
        assert cmd == ["gh", "secret", "set", "FEISHU_WEBHOOK", "--repo", "octo/thoradar"]
        assert all(secret_url not in part for part in cmd)
        assert kwargs["input"] == secret_url

        code_j, out_j, err_j = _run_main(["--set-feishu", "--json"], capsys)
        assert code_j == 0 and err_j == ""
        assert secret_url not in out_j
        payload = json.loads(out_j)
        assert payload["ok"] is True
        assert payload["secret"] == "FEISHU_WEBHOOK"
        assert payload["masked"] == "****7d6c"


def test_set_feishu_via_stdin_and_getpass(monkeypatch, capsys):
    secret_stdin = "https://open.feishu.cn/open-apis/bot/v2/hook/from-stdin-1234abcd"
    monkeypatch.setattr(sys, "stdin", io.StringIO(secret_stdin + "\r\n"))

    with mock.patch.object(sp.subprocess, "run", return_value=_completed()) as mocked:
        code, out, err = _run_main(["--set-feishu", "--feishu-stdin", "--json"], capsys)
        assert code == 0 and err == ""
        assert secret_stdin not in out
        assert mocked.call_args.kwargs["input"] == secret_stdin
        assert json.loads(out)["masked"] == "****abcd"

    secret_prompt = "https://open.feishu.cn/open-apis/bot/v2/hook/from-prompt-wxyz"
    fake_tty = mock.MagicMock()
    fake_tty.isatty.return_value = True
    with (
        mock.patch.object(sp.sys, "stdin", fake_tty),
        mock.patch.object(sp.getpass, "getpass", return_value=secret_prompt),
        mock.patch.object(sp.subprocess, "run", return_value=_completed()) as mocked2,
    ):
        code2, out2, err2 = _run_main(["--set-feishu"], capsys)
        assert code2 == 0 and err2 == ""
        assert secret_prompt not in out2
        assert "****wxyz" in out2
        assert mocked2.call_args.kwargs["input"] == secret_prompt


@pytest.mark.parametrize(
    ("bad_url", "via_stdin"),
    [
        ("", False),
        ("   ", False),
        ("http://open.feishu.cn/open-apis/bot/v2/hook/insecure1234", False),
        ("https://open.feishu.cn/hook/abc\r\nX-Inject: 1", False),
        ("https://open.feishu.cn/hook/abc\ndef", False),
        ("https://open.feishu.cn/hook/abc def", False),
        ("https://open.feishu.cn/hook/abc\x00def", True),
        ("https://", False),
        ("https://[::1/x", False),
        ("https://open.feishu.cn:badport/hook/12345", False),
        ("https://open.feishu.cn:0/hook/12345", False),
        ("https://open.feishu.cn:70000/hook/12345", False),
        ("https://user:pass@open.feishu.cn/hook/12345", False),
        ("https://user@open.feishu.cn/hook/12345", False),
        ("javascript:alert(1)", False),
    ],
)
def test_set_feishu_rejects_invalid_urls_without_calling_gh(bad_url, via_stdin, monkeypatch, capsys):
    argv = ["--set-feishu", "--feishu-stdin"] if via_stdin else ["--set-feishu"]
    if via_stdin:
        monkeypatch.setattr(sys, "stdin", io.StringIO(bad_url))
    else:
        monkeypatch.setenv(sp.ENV_FEISHU_WEBHOOK, bad_url)
    with mock.patch.object(sp.subprocess, "run", side_effect=AssertionError("非法输入不得调用 gh")) as mocked:
        code, out, err = _run_main(argv, capsys)
        assert code != 0
        assert out == ""
        assert "https://" in err
        if bad_url.strip() and bad_url != "https://":
            assert bad_url not in err
        mocked.assert_not_called()


def test_set_feishu_scrubs_secret_even_if_gh_stderr_echoes_it(monkeypatch, capsys):
    secret_url = "https://open.feishu.cn/open-apis/bot/v2/hook/leak-check-9988"
    monkeypatch.setenv(sp.ENV_FEISHU_WEBHOOK, secret_url)
    with mock.patch.object(
        sp.subprocess,
        "run",
        return_value=_completed(stderr=f"failed to encrypt {secret_url}", returncode=1),
    ):
        code, out, err = _run_main(["--set-feishu"], capsys)
        assert code != 0
        assert secret_url not in out and secret_url not in err
        assert "***" in err


def test_cli_refuses_secret_as_argv_flags(capsys):
    for bad_flag in ("--webhook", "--smtp-pass", "--password"):
        with pytest.raises(SystemExit) as excinfo:
            sp.main(["--set-feishu", bad_flag, "TOP_SECRET"])
        assert excinfo.value.code == 2
        capsys.readouterr()


# ---------------------------------------------------------------------------
# 4. --set-email（预设 / 自定义 / 可选头 / 严格校验 / 零密码泄露）
# ---------------------------------------------------------------------------


def test_set_email_qq_preset_via_env_writes_all_required_secrets_via_stdin(monkeypatch, capsys):
    secret_pass = "QQAuthCode!SuperSecret#2026"
    monkeypatch.setenv(sp.ENV_SMTP_PASS, secret_pass)

    calls: list[tuple[list[str], str]] = []

    def fake_run(cmd, *, input=None, **kwargs):
        calls.append((list(cmd), input))
        return _completed()

    with mock.patch.object(sp.subprocess, "run", side_effect=fake_run):
        code, out, err = _run_main(
            [
                "--set-email",
                "--preset",
                "qq",
                "--smtp-user",
                "sender@qq.com",
                "--mail-to",
                "doc1@hospital.cn, doc2@hospital.cn; doc1@hospital.cn",
                "--json",
            ],
            capsys,
        )

    assert code == 0 and err == ""
    assert secret_pass not in out and secret_pass not in err
    payload = json.loads(out)
    assert payload["ok"] is True
    assert payload["preset"] == "qq"
    assert payload["smtp_host"] == "smtp.qq.com"
    assert payload["smtp_port"] == 465
    assert payload["recipients_count"] == 2
    assert payload["secrets_set"] == ["SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS", "MAIL_TO"]
    assert "未覆写可选 MAIL_FROM" in payload["note"]

    expected = [
        (["gh", "secret", "set", "SMTP_HOST"], "smtp.qq.com"),
        (["gh", "secret", "set", "SMTP_PORT"], "465"),
        (["gh", "secret", "set", "SMTP_USER"], "sender@qq.com"),
        (["gh", "secret", "set", "SMTP_PASS"], secret_pass),
        (["gh", "secret", "set", "MAIL_TO"], "doc1@hospital.cn,doc2@hospital.cn"),
    ]
    assert calls == expected
    for cmd, _ in calls:
        assert all(secret_pass not in arg for arg in cmd)


def test_set_email_outlook_preset_via_stdin_with_optional_from_and_reply(monkeypatch, capsys):
    secret_pass = "OutlookAppPass-98765"
    monkeypatch.setattr(sys, "stdin", io.StringIO(secret_pass + "\n"))

    calls: list[tuple[list[str], str]] = []

    def fake_run(cmd, *, input=None, **kwargs):
        calls.append((list(cmd), input))
        return _completed()

    with mock.patch.object(sp.subprocess, "run", side_effect=fake_run):
        code, out, err = _run_main(
            [
                "--set-email",
                "--preset",
                "Outlook",
                "--smtp-user",
                "bot@outlook.com",
                "--mail-to",
                "chief@hospital.org",
                "--mail-from",
                "Thoradar <bot@outlook.com>",
                "--mail-reply-to",
                "reply@hospital.org",
                "--pass-stdin",
                "--repo",
                "team/thoradar",
            ],
            capsys,
        )

    assert code == 0 and err == ""
    assert secret_pass not in out and secret_pass not in err
    assert "smtp.office365.com:587" in out
    assert "未覆写可选 MAIL_FROM" not in out
    assert [cmd[3] for cmd, _ in calls] == [
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USER",
        "SMTP_PASS",
        "MAIL_TO",
        "MAIL_FROM",
        "MAIL_REPLY_TO",
    ]
    assert dict((cmd[3], val) for cmd, val in calls) == {
        "SMTP_HOST": "smtp.office365.com",
        "SMTP_PORT": "587",
        "SMTP_USER": "bot@outlook.com",
        "SMTP_PASS": secret_pass,
        "MAIL_TO": "chief@hospital.org",
        "MAIL_FROM": "Thoradar <bot@outlook.com>",
        "MAIL_REPLY_TO": "reply@hospital.org",
    }
    assert all(cmd[-2:] == ["--repo", "team/thoradar"] for cmd, _ in calls)
    assert all(secret_pass not in part for cmd, _ in calls for part in cmd)


def test_set_email_custom_host_port_via_getpass(capsys):
    secret_pass = "CustomMailSecret$77"
    calls: list[tuple[list[str], str]] = []

    def fake_run(cmd, *, input=None, **kwargs):
        calls.append((list(cmd), input))
        return _completed()

    fake_tty = mock.MagicMock()
    fake_tty.isatty.return_value = True
    with (
        mock.patch.object(sp.sys, "stdin", fake_tty),
        mock.patch.object(sp.getpass, "getpass", return_value=secret_pass),
        mock.patch.object(sp.subprocess, "run", side_effect=fake_run),
    ):
        code, out, err = _run_main(
            [
                "--set-email",
                "--smtp-host",
                "mail.medcenter.edu.cn",
                "--smtp-port",
                "587",
                "--smtp-user",
                "radar@medcenter.edu.cn",
                "--mail-to",
                "thoracic@medcenter.edu.cn",
                "--json",
            ],
            capsys,
        )

    assert code == 0 and err == ""
    assert secret_pass not in out
    data = json.loads(out)
    assert data["preset"] is None
    assert data["smtp_host"] == "mail.medcenter.edu.cn"
    assert data["smtp_port"] == 587
    assert dict((cmd[3], val) for cmd, val in calls)["SMTP_PASS"] == secret_pass


@pytest.mark.parametrize(
    ("extra_args", "env_pass", "via_stdin"),
    [
        # 越界端口与非法端口
        (["--smtp-host", "smtp.qq.com", "--smtp-port", "0", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "okpass", False),
        (["--smtp-host", "smtp.qq.com", "--smtp-port", "65536", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "okpass", False),
        (["--smtp-host", "smtp.qq.com", "--smtp-port", "abc", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "okpass", False),
        # 非法 smtp-user（非纯邮箱 / CRLF / 缺域名点 / 非法域名标签 / 尾随空格垃圾）
        (["--preset", "qq", "--smtp-user", "not-an-email", "--mail-to", "b@qq.com"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "Admin <a@qq.com>", "--mail-to", "b@qq.com"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com\r\nBcc:x@y.com", "--mail-to", "b@qq.com"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@localhost", "--mail-to", "b@qq.com"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@-b.com", "--mail-to", "b@qq.com"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@b-.com", "--mail-to", "b@qq.com"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@b..com", "--mail-to", "b@qq.com"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@b!c.com", "--mail-to", "b@qq.com"], "okpass", False),
        # 非法 mail-to（部分非法、CRLF、空、parseaddr 吞空格垃圾、非法域名标签）
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "good@qq.com, bad_addr"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "a@qq.com\r\nBcc:evil@x.com"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "   "], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "bot@outlook.com extra"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "Thoradar <bot@outlook.com> extra"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "a@-b.com"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "a@b-.com"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "a@b..com"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "a@b!c.com"], "okpass", False),
        # 非法可选头
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com", "--mail-from", "a@qq.com\r\nX:1"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com", "--mail-from", "bot@outlook.com extra"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com", "--mail-reply-to", "a@qq.com,b@qq.com"], "okpass", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com", "--mail-reply-to", "Name <a@b.com> trailing"], "okpass", False),
        # 非法 smtp-host（空标签 / 前导点 / 尾随点 / 非法符号 / 非法 IPv4）
        (["--smtp-host", "smtp..qq.com", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "okpass", False),
        (["--smtp-host", ".smtp.qq.com", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "okpass", False),
        (["--smtp-host", "smtp.qq.com.", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "okpass", False),
        (["--smtp-host", "smtp!qq.com", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "okpass", False),
        (["--smtp-host=-smtp.qq.com", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "okpass", False),
        (["--smtp-host", "smtp-.qq.com", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "okpass", False),
        (["--smtp-host", "999.999.999.999", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "okpass", False),
        # 非法密码（空 / 仅空格 / CRLF / NUL）
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "   ", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "secret\r\npass", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "secret\npass", False),
        (["--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "secret\x00pass", True),
        # 未知 preset / 缺少主机
        (["--preset", "unknown", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "okpass", False),
        (["--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"], "okpass", False),
    ],
)
def test_set_email_rejects_invalid_inputs_without_calling_gh(extra_args, env_pass, via_stdin, monkeypatch, capsys):
    argv = ["--set-email", *extra_args]
    if via_stdin:
        argv.append("--pass-stdin")
        monkeypatch.setattr(sys, "stdin", io.StringIO(env_pass))
    else:
        monkeypatch.setenv(sp.ENV_SMTP_PASS, env_pass)
    with mock.patch.object(sp.subprocess, "run", side_effect=AssertionError("非法参数不得调用 gh")) as mocked:
        code, out, err = _run_main(argv, capsys)
        assert code != 0
        assert out == ""
        assert err != ""
        if env_pass.strip():
            assert env_pass not in err
        mocked.assert_not_called()


def test_set_email_scrubs_password_if_gh_stderr_echoes_it(monkeypatch, capsys):
    secret_pass = "VerySecretSmtpPass_42"
    monkeypatch.setenv(sp.ENV_SMTP_PASS, secret_pass)
    with mock.patch.object(
        sp.subprocess,
        "run",
        return_value=_completed(stderr=f"error setting {secret_pass}", returncode=1),
    ):
        code, out, err = _run_main(
            ["--set-email", "--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"],
            capsys,
        )
        assert code != 0
        assert secret_pass not in out and secret_pass not in err
        assert "***" in err


def test_rejects_both_stdin_flags_together(capsys):
    with mock.patch.object(sp.subprocess, "run", side_effect=AssertionError("不得调用 gh")):
        code, out, err = _run_main(
            ["--set-feishu", "--feishu-stdin", "--set-email", "--pass-stdin", "--json"],
            capsys,
        )
        assert code != 0
        data = json.loads(out)
        assert data["ok"] is False
        assert "--feishu-stdin" in data["error"]


# ---------------------------------------------------------------------------
# 5. --clean-legacy
# ---------------------------------------------------------------------------


def test_clean_legacy_deletes_when_present_and_skips_when_absent(capsys):
    calls: list[list[str]] = []

    def fake_run_present(cmd, **kwargs):
        calls.append(list(cmd))
        if cmd[:3] == ["gh", "secret", "list"]:
            return _completed(stdout=json.dumps([{"name": "WECOM_WEBHOOK", "updatedAt": "2026-11-01T00:00:00Z"}]))
        return _completed()

    with mock.patch.object(sp.subprocess, "run", side_effect=fake_run_present):
        code, out, err = _run_main(["--clean-legacy", "--json", "--repo", "org/repo"], capsys)
        assert code == 0 and err == ""
        data = json.loads(out)
        assert data["ok"] is True and data["deleted"] is True
        assert calls == [
            ["gh", "secret", "list", "--json", "name,updatedAt", "--repo", "org/repo"],
            ["gh", "secret", "delete", "WECOM_WEBHOOK", "--repo", "org/repo"],
        ]

    calls.clear()

    def fake_run_absent(cmd, **kwargs):
        calls.append(list(cmd))
        return _completed(stdout=json.dumps([{"name": "FEISHU_WEBHOOK", "updatedAt": "2026-12-27T00:00:00Z"}]))

    with mock.patch.object(sp.subprocess, "run", side_effect=fake_run_absent):
        code2, out2, err2 = _run_main(["--clean-legacy", "--json"], capsys)
        assert code2 == 0 and err2 == ""
        data2 = json.loads(out2)
        assert data2["ok"] is True and data2["deleted"] is False
        assert calls == [["gh", "secret", "list", "--json", "name,updatedAt"]]


# ---------------------------------------------------------------------------
# 6. --test（daily / weekly / monthly）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["daily", "weekly", "monthly"])
def test_trigger_workflow_modes(mode, capsys):
    argv = ["--test", "--json"] if mode == "daily" else ["--test", "--mode", mode, "--json"]
    with mock.patch.object(
        sp.subprocess,
        "run",
        return_value=_completed(stdout="Created workflow_dispatch event for deploy_oss.yml at main\n"),
    ) as mocked:
        code, out, err = _run_main(argv, capsys)
        assert code == 0 and err == ""
        data = json.loads(out)
        assert data["ok"] is True
        assert data["action"] == "test"
        assert data["mode"] == mode
        assert data["input"] == f"notify_{mode}=true"
        assert mocked.call_args.args[0] == [
            "gh",
            "workflow",
            "run",
            "deploy_oss.yml",
            "--ref",
            "main",
            "-f",
            f"notify_{mode}=true",
        ]


# ---------------------------------------------------------------------------
# 7. gh 未安装 / 未登录提示
# ---------------------------------------------------------------------------


def test_missing_gh_cli_reports_clear_chinese_message(capsys):
    with mock.patch.object(sp.subprocess, "run", side_effect=FileNotFoundError("gh")):
        code, out, err = _run_main(["--check"], capsys)
        assert code != 0
        assert out == ""
        assert "gh CLI" in err and "gh auth login" in err

        code_j, out_j, err_j = _run_main(["--check", "--json"], capsys)
        assert code_j != 0 and err_j == ""
        data = json.loads(out_j)
        assert data["ok"] is False and "gh auth login" in data["error"]


def test_unauthenticated_gh_cli_reports_clear_chinese_message(capsys):
    gh_err = "To get started with GitHub CLI, please run:  gh auth login\n"
    with mock.patch.object(sp.subprocess, "run", return_value=_completed(stderr=gh_err, returncode=4)):
        code, out, err = _run_main(["--check"], capsys)
        assert code != 0
        assert out == ""
        assert "尚未登录" in err and "gh auth login" in err


def test_combined_set_feishu_and_test_flow(monkeypatch, capsys):
    secret_url = "https://open.feishu.cn/open-apis/bot/v2/hook/combo-9090"
    monkeypatch.setenv(sp.ENV_FEISHU_WEBHOOK, secret_url)
    calls: list[list[str]] = []

    def fake_run(cmd, *, input=None, **kwargs):
        calls.append(list(cmd))
        return _completed()

    with mock.patch.object(sp.subprocess, "run", side_effect=fake_run):
        code, out, err = _run_main(["--set-feishu", "--test", "--mode", "weekly", "--json"], capsys)
        assert code == 0 and err == ""
        assert secret_url not in out
        data = json.loads(out)
        assert data["ok"] is True
        assert [item["action"] for item in data["actions"]] == ["set-feishu", "test"]
        assert calls == [
            ["gh", "secret", "set", "FEISHU_WEBHOOK"],
            ["gh", "workflow", "run", "deploy_oss.yml", "--ref", "main", "-f", "notify_weekly=true"],
        ]


# ---------------------------------------------------------------------------
# 8. P1 / P2 专项回归（非 TTY 护栏、前置校验防半写、cp1252 输出、中途失败细节、超时/脱敏/repo）
# ---------------------------------------------------------------------------


def test_non_tty_refuses_getpass_immediately_with_exit_2(monkeypatch, capsys):
    fake_pipe = mock.MagicMock()
    fake_pipe.isatty.return_value = False
    monkeypatch.setattr(sp.sys, "stdin", fake_pipe)

    with (
        mock.patch.object(sp.getpass, "getpass", side_effect=AssertionError("非交互环境绝不得调用 getpass")),
        mock.patch.object(sp.subprocess, "run", side_effect=AssertionError("不得调用 gh")),
    ):
        code_f, out_f, err_f = _run_main(["--set-feishu", "--json"], capsys)
        assert code_f == 2 and err_f == ""
        data_f = json.loads(out_f)
        assert data_f["ok"] is False and sp.ENV_FEISHU_WEBHOOK in data_f["error"]

        code_e, out_e, err_e = _run_main(
            ["--set-email", "--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"],
            capsys,
        )
        assert code_e == 2 and out_e == "" and sp.ENV_SMTP_PASS in err_e


def test_combo_preflight_blocks_partial_feishu_write_when_email_invalid(monkeypatch, capsys):
    monkeypatch.setenv(sp.ENV_FEISHU_WEBHOOK, "https://open.feishu.cn/open-apis/bot/v2/hook/valid-9999")
    monkeypatch.setenv(sp.ENV_SMTP_PASS, "ValidPass123")
    with mock.patch.object(sp.subprocess, "run", side_effect=AssertionError("前置校验失败不得写入飞书")) as mocked:
        code, out, err = _run_main(
            [
                "--set-feishu",
                "--set-email",
                "--preset",
                "qq",
                "--smtp-user",
                "a@qq.com",
                "--mail-to",
                "bot@outlook.com extra",
                "--json",
            ],
            capsys,
        )
        assert code == 2
        assert json.loads(out)["ok"] is False
        mocked.assert_not_called()


def test_combo_stdin_requires_other_secret_in_env(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("https://open.feishu.cn/hook/abcd1234\n"))
    with (
        mock.patch.object(sp.getpass, "getpass", side_effect=AssertionError("不得调用 getpass")),
        mock.patch.object(sp.subprocess, "run", side_effect=AssertionError("不得调用 gh")),
    ):
        code1, out1, _ = _run_main(
            ["--set-feishu", "--feishu-stdin", "--set-email", "--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com", "--json"],
            capsys,
        )
        assert code1 == 2 and sp.ENV_SMTP_PASS in json.loads(out1)["error"]

        code2, out2, _ = _run_main(
            ["--set-feishu", "--set-email", "--pass-stdin", "--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com", "--json"],
            capsys,
        )
        assert code2 == 2 and sp.ENV_FEISHU_WEBHOOK in json.loads(out2)["error"]


def test_cp1252_console_output_and_invalid_utf8_stdin(monkeypatch, capsys):
    env = {**sp.os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    for flag in (["--list-presets"], ["--list-presets", "--json"]):
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "tools" / "setup_push.py"), *flag],
            env=env,
            capture_output=True,
            timeout=15,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
        decoded = proc.stdout.decode("utf-8")
        assert "smtp.qq.com" in decoded
        if "--json" in flag:
            assert json.loads(decoded)["ok"] is True

    bad_stdin = io.TextIOWrapper(io.BytesIO(b"\xff\xfe\x80"), encoding="utf-8")
    monkeypatch.setattr(sp.sys, "stdin", bad_stdin)
    with mock.patch.object(sp.subprocess, "run", side_effect=AssertionError("坏编码 stdin 不得调用 gh")):
        code, out, err = _run_main(["--set-feishu", "--feishu-stdin", "--json"], capsys)
        assert code == 2
        assert "UTF-8" in json.loads(out)["error"]


def test_set_email_mid_write_failure_reports_written_and_remaining(monkeypatch, capsys):
    secret_pass = 'Pass"With\\Quote'
    monkeypatch.setenv(sp.ENV_SMTP_PASS, secret_pass)
    call_count = 0

    def fake_run(cmd, *, input=None, **kwargs):
        nonlocal call_count
        call_count += 1
        assert kwargs["env"]["GH_PROMPT_DISABLED"] == "1"
        assert kwargs["timeout"] == sp.GH_TIMEOUT_SECONDS
        if cmd[3] == "SMTP_USER":
            return _completed(stderr=f'API error with {json.dumps(secret_pass)}', returncode=1)
        return _completed()

    with mock.patch.object(sp.subprocess, "run", side_effect=fake_run):
        code, out, err = _run_main(
            ["--set-email", "--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com", "--json"],
            capsys,
        )
        assert code == 1 and err == ""
        assert secret_pass not in out and json.dumps(secret_pass)[1:-1] not in out
        data = json.loads(out)
        assert data["ok"] is False
        assert data["failed_secret"] == "SMTP_USER"
        assert data["secrets_written"] == ["SMTP_HOST", "SMTP_PORT"]
        assert data["secrets_remaining"] == ["SMTP_USER", "SMTP_PASS", "MAIL_TO"]
        assert "重跑" in data["recovery_hint"]

        code_h, out_h, err_h = _run_main(
            ["--set-email", "--preset", "qq", "--smtp-user", "a@qq.com", "--mail-to", "b@qq.com"],
            capsys,
        )
        assert code_h == 1 and out_h == ""
        assert "SMTP_USER" in err_h and "SMTP_HOST, SMTP_PORT" in err_h and "MAIL_TO" in err_h
        assert secret_pass not in err_h


def test_run_gh_timeout_and_oserror_are_scrubbed(monkeypatch, capsys):
    secret_url = "https://open.feishu.cn/open-apis/bot/v2/hook/timeout-secret-7777"
    monkeypatch.setenv(sp.ENV_FEISHU_WEBHOOK, secret_url)

    timeout_exc = subprocess.TimeoutExpired(
        cmd=["gh", "secret", "set", "FEISHU_WEBHOOK"],
        timeout=sp.GH_TIMEOUT_SECONDS,
        stderr=f"hanging on {secret_url}".encode("utf-8"),
    )
    with mock.patch.object(sp.subprocess, "run", side_effect=timeout_exc):
        code, out, err = _run_main(["--set-feishu"], capsys)
        assert code == 1 and "超时" in err
        assert secret_url not in err and secret_url not in out

    with mock.patch.object(sp.subprocess, "run", side_effect=PermissionError(f"denied {secret_url}")):
        code2, out2, err2 = _run_main(["--set-feishu", "--json"], capsys)
        assert code2 == 1
        assert secret_url not in out2 and secret_url not in err2
        assert json.loads(out2)["ok"] is False


@pytest.mark.parametrize(
    "bad_repo",
    ["octo/..", "./repo", "octo/.", "octo/-bad", "-octo/repo", "a/b/c/d", "octo/repo\n"],
)
def test_validate_repo_rejects_invalid_segments(bad_repo, capsys):
    with mock.patch.object(sp.subprocess, "run", side_effect=AssertionError("非法 repo 不得调用 gh")):
        code, out, err = _run_main(["--check", f"--repo={bad_repo}", "--json"], capsys)
        assert code == 2
        assert json.loads(out)["ok"] is False


def test_set_email_accepts_valid_ipv4_host(monkeypatch, capsys):
    monkeypatch.setenv(sp.ENV_SMTP_PASS, "ValidPass123")
    with mock.patch.object(sp.subprocess, "run", return_value=_completed()):
        code, out, err = _run_main(
            [
                "--set-email",
                "--smtp-host",
                "127.0.0.1",
                "--smtp-port",
                "587",
                "--smtp-user",
                "a@qq.com",
                "--mail-to",
                "b@qq.com",
                "--json",
            ],
            capsys,
        )
        assert code == 0 and err == ""
        assert json.loads(out)["smtp_host"] == "127.0.0.1"
