"""离线执行 C9 与发布瘦身链的实际 Bash 步骤。只替换时钟、HTTP 和有发送副作用的命令。"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
TRIGGER = ROOT / "tools/ecs-trigger/trigger-daily.sh"
TODAY = "2026-12-13"
OLD = "2026-12-12"
BUCKET = "https://thoradar-online.oss-cn-shenzhen.aliyuncs.com"


def find_bash():
    candidates = []
    if os.name == "nt":
        git = shutil.which("git")
        roots = list(Path(git).parents) if git else []
        roots.append(Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git")
        candidates.extend(root / name for root in roots for name in ("usr/bin/bash.exe", "bin/bash.exe"))
    if path := shutil.which("bash"):
        candidates.append(Path(path))
    return next((str(path) for path in candidates if path.is_file()), None)


BASH = find_bash()


def workflow(name):
    text = (ROOT / f".github/workflows/{name}.yml").read_text(encoding="utf-8")
    doc = yaml.safe_load(text)
    job = next(iter(doc["jobs"].values()))
    return doc, job, text


DAILY, PIPELINE, DAILY_TEXT = workflow("daily_thoradar")
DEPLOY, RELEASE, DEPLOY_TEXT = workflow("deploy_oss")
STEPS = {step["name"]: step for step in RELEASE["steps"] if "name" in step}
BEFORE = "Record live state before deploy"
NOTIFY = "Notify after live verification"
VERIFY = "Refresh CDN and verify public files"
READ_ATTEMPTS = 4        # 部署前直读 OSS 存储桶的最多次数
READ_LIVE_ATTEMPTS = 6   # 服务器脚本读日报日期的最多次数


def test_bash_syntax():
    assert BASH, "需要 Bash 或 Git Bash"
    assert b"\r" not in TRIGGER.read_bytes()
    subprocess.run([BASH, "-n", TRIGGER.as_posix()], check=True)
    for step in PIPELINE["steps"] + RELEASE["steps"]:
        if "run" in step:
            subprocess.run([BASH, "-n"], input=step["run"].encode(), check=True)


def test_daily_workflow_gates_all_work_after_the_check():
    assert not (ROOT / "tools/delivery_ledger.py").exists()
    assert not (ROOT / ".github/workflows/weekly_journal_qc.yml").exists()
    for absent in ("delivery_ledger", "push_notify.py", "FEISHU_WEBHOOK"):
        assert absent not in DAILY_TEXT
    assert "git diff --quiet -- index.html data/; then" in DAILY_TEXT
    assert DAILY_TEXT.count("date +") == 1
    assert "3 21 * * *" in DAILY_TEXT and "previous_period" in DAILY_TEXT
    assert "actions/setup-node@v4" in DAILY_TEXT and "node-version: '22'" in DAILY_TEXT
    assert DAILY["name"] == "Thoradar Daily Pipeline"
    assert "ThorRadar" not in DAILY_TEXT
    assert "胸科雷达" not in DAILY_TEXT
    assert DAILY["concurrency"] == DEPLOY["concurrency"]
    assert DAILY["concurrency"]["cancel-in-progress"] is False
    runs = [s for s in PIPELINE["steps"] if "run" in s]
    assert "SKIP_DAILY" in runs[0]["run"]
    assert all(s["if"] == "env.SKIP_DAILY != '1'" for s in runs[1:])
    for command in (
        "thoradar_engine.py", "git diff", "tools/subscribe_build.py", "period_end",
        "tools/verify_daily_surfaces.py --require-html", "node tests/v2/test_frontend_contract.mjs", "git push",
    ):
        assert any(command in s["run"] for s in runs[1:])
    assert DAILY_TEXT.index("verify_daily_surfaces.py --require-html") < DAILY_TEXT.index("git commit")
    assert DAILY_TEXT.index("test_frontend_contract.mjs") < DAILY_TEXT.index("git commit")


def test_deploy_read_only_fast_and_ordered():
    assert DEPLOY["permissions"] == {"contents": "read"}
    assert STEPS["Checkout current main under the publication lock"]["with"]["persist-credentials"] is False
    for removed in (
        "delivery_ledger", "git pull", "git add", "git commit", "git push", "[skip ci]",
        "--regenerate-i18n", "tools/subscribe_build.py", "website --method put",
    ):
        assert removed not in DEPLOY_TEXT
    names = list(STEPS)
    assert names.index("Verify release from this checkout") < names.index("Cache OSS and CDN tools")
    assert names.index(BEFORE) < names.index("Publish verified static files") < names.index(VERIFY) < names.index(NOTIFY)
    assert STEPS["Cache OSS and CDN tools"]["uses"] == "actions/cache@v4"
    assert STEPS[BEFORE]["if"] == "github.event_name == 'workflow_run'"
    # 部署前直读 OSS 存储桶，不再经抖动的 CDN
    assert BUCKET in STEPS[BEFORE]["run"]
    assert "thoradar.online" not in STEPS[BEFORE]["run"]
    for key in ("LIVE_BEFORE_DATE", "LIVE_BEFORE_WEEKLY_END", "LIVE_BEFORE_MONTHLY_END"):
        assert key in STEPS[BEFORE]["run"]
    # 公网逐字节核验覆盖核心入口 + 全量带参 assets/*.css 与 assets/*.js + www 301/308 跳转
    verify_run = STEPS[VERIFY]["run"]
    assert 'cmp -s "$source"' in verify_run
    assert 'data/v2/boot.json' in verify_run
    assert 'versioned_assets+=("$asset?v=$release_id")' in verify_run
    assert 'verify_bytes "$site/$asset?v=$release_id" "$asset"' in verify_run
    assert 'for path in index.html data/v2/manifest.json data/v2/boot.json api/v1/daily.json sw.js; do' in verify_run
    assert 'verify_bytes "$site/" index.html' in verify_run
    assert 'for path in "${objects[@]}"; do' not in verify_run
    for kind in ("weekly", "monthly"):
        assert f"api/v1/{kind}.json" in verify_run
    events = DEPLOY.get("on", DEPLOY.get(True))
    assert events["workflow_run"]["workflows"] == [DAILY["name"]] == ["Thoradar Daily Pipeline"]
    assert "WECOM_WEBHOOK" not in DEPLOY_TEXT
    assert "ThorRadar" not in DEPLOY_TEXT
    notify_env = STEPS[NOTIFY]["env"]
    for key in (
        "FEISHU_WEBHOOK", "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS",
        "MAIL_FROM", "MAIL_TO", "MAIL_REPLY_TO",
    ):
        assert key in notify_env
    inputs = events["workflow_dispatch"]["inputs"]
    for key in ("notify_daily", "notify_weekly", "notify_monthly"):
        assert inputs[key]["default"] is False and inputs[key]["type"] == "boolean"
    assert "inputs.notify_daily || inputs.notify_weekly || inputs.notify_monthly" in STEPS[NOTIFY]["if"]
    assert "set -euo pipefail" in STEPS[NOTIFY]["run"]
    assert "push_notify.py --mode daily" in STEPS[NOTIFY]["run"]
    assert 'push_notify.py --mode "$mode"' in STEPS[NOTIFY]["run"]


STUBS = r"""
date() { [[ "$TZ" == Asia/Shanghai && "$1" == +%F ]] || return 91; echo "$TODAY"; }
stat() { echo "$MODE"; }
sleep() { :; }
python3() {
  case "$*" in
    '-B tools/push_notify.py --mode '*) echo "notify:$4" >> calls; return "$PUSH_RC" ;;
    'tools/subscribe_build.py --'*) echo "$2" >> calls ;;
    *) "$PYTHON" -B "$@" ;;
  esac
}
curl() {
  case "$*" in
    *https://thoradar-online.oss-cn-shenzhen.aliyuncs.com/api/v1/daily.json)
      echo get:daily >> calls
      if [[ -n "${FAIL_FIRST:-}" ]] && (( $(grep -c '^get:daily$' calls) <= FAIL_FIRST )); then
        case "${BAD:-}" in
          timeout) return 28 ;;
          partial) printf '%s' '{"date":"2026-12-1'; return 0 ;;
          baddate) printf '%s' '{"date":"2026-02-30"}'; return 0 ;;
        esac
      fi
      echo "$LIVE"; return "$GET_RC" ;;
    *https://thoradar-online.oss-cn-shenzhen.aliyuncs.com/api/v1/weekly.json)
      echo get:weekly >> calls
      echo "$LIVE_WEEKLY"; return "${GET_WEEKLY_RC:-0}" ;;
    *https://thoradar-online.oss-cn-shenzhen.aliyuncs.com/api/v1/monthly.json)
      echo get:monthly >> calls
      echo "$LIVE_MONTHLY"; return "${GET_MONTHLY_RC:-0}" ;;
    *https://api.github.com/repos/yudongz834-stack/trackeep-thoradar/actions/workflows/daily_thoradar.yml/dispatches)
      echo dispatch >> calls
      [[ "$*" == *'{"ref":"main"}'* && "$*" == *'-H @-'* ]] || return 92
      read -r auth && [[ "$auth" == "Authorization: Bearer $EXPECTED_TOKEN" ]] || return 93
      echo "$HTTP"; return "${DISPATCH_RC:-0}" ;;
    *"$FEISHU_WEBHOOK")
      echo alert >> calls; echo "$REPLY_JSON"; return "$ALERT_RC" ;;
    *) echo unexpected >> calls; return 94 ;;
  esac
}
"""


def run_step(tmp_path, script, *, rc=0, calls=(), **params):
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR") if k in os.environ}
    token, hook = uuid4().hex, "https://example.invalid/" + uuid4().hex
    env.update(PYTHON=Path(sys.executable).as_posix(), PYTHONPATH=str(ROOT), PYTHONUTF8="1",
               TODAY=TODAY, GITHUB_ENV="github.env", THORADAR_GH_TOKEN=token, FEISHU_WEBHOOK=hook,
               LIVE=json.dumps({"date": OLD}),
               LIVE_WEEKLY=json.dumps({"period_end": "2026-12-06"}),
               LIVE_MONTHLY=json.dumps({"period_end": "2026-11-30"}),
               HTTP="204", GET_RC="0", PUSH_RC="0",
               EXPECTED_TOKEN=token, REPLY_JSON='{"code":0}', ALERT_RC="0")
    if "MODE" in params:
        (tmp_path / "gh_trigger.env").write_text(f"THORADAR_GH_TOKEN={token}\n", encoding="utf-8")
    env.update(params)
    log = tmp_path / "calls"
    log.write_bytes(b"")
    result = subprocess.run([BASH, "--noprofile", "--norc", "-e", "-c", STUBS + script],
                            cwd=tmp_path, env=env, capture_output=True, timeout=30)
    output = (result.stdout + result.stderr).decode()
    if token in output or hook in output:
        pytest.fail("测试凭据出现在脚本输出中", pytrace=False)
    assert result.returncode == rc, output
    assert log.read_text().splitlines() == list(calls), output
    return output


def write_json(path, **values):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(values), encoding="utf-8")


def parse_env_file(path):
    return dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines() if "=" in line)


@pytest.mark.parametrize("event,anchor,skip", [
    ("schedule", TODAY, True), ("schedule", OLD, False), ("workflow_dispatch", TODAY, False),
])
def test_daily_skip_only_scheduled_repeat(tmp_path, event, anchor, skip):
    write_json(tmp_path / "data/v2/manifest.json", anchor_date=anchor)
    check = next(s["run"] for s in PIPELINE["steps"] if "run" in s)
    output = run_step(tmp_path, check, GITHUB_EVENT_NAME=event)
    lines = (tmp_path / "github.env").read_text().splitlines()
    assert f"bj_day={TODAY}" in lines
    assert ("SKIP_DAILY=1" in lines) is skip
    assert ("定时触发检测到今日数据已入库，跳过重复运行" in output) is skip


@pytest.mark.parametrize("day,weekly,monthly,calls", [
    ("2026-06-01", None, None, ["--weekly", "--monthly"]),  # 周一恰逢月初
    ("2026-06-01", "2026-05-31", "2026-05-31", []),
    ("2026-06-01", "2026-05-24", "2026-05-31", ["--weekly"]),
    ("2026-06-01", "2026-05-31", "2026-04-30", ["--monthly"]),
    ("2026-12-01", None, None, ["--monthly"]),
    ("2026-12-14", None, None, ["--weekly"]),
    (TODAY, None, None, []),
])
def test_period_end_from_frozen_beijing_day(tmp_path, day, weekly, monthly, calls):
    for kind, end in (("weekly", weekly), ("monthly", monthly)):
        if end:
            write_json(tmp_path / f"api/v1/{kind}.json", period_end=end)
    period = next(s["run"] for s in PIPELINE["steps"] if "周报月报" in s["name"])
    run_step(tmp_path, period, bj_day=day, calls=calls)


@pytest.mark.parametrize("before,new,send", [
    ("2026-12-11", OLD, True), (OLD, TODAY, True), (TODAY, TODAY, False),
    ("20261212", TODAY, False), ("2026-02-30", TODAY, False), (OLD, "20261213", False),
])
def test_automatic_notification_by_content_day(tmp_path, before, new, send):
    env = dict(RELEASE["env"], GITHUB_EVENT_NAME="workflow_run")
    unreadable = before in ("20261212", "2026-02-30")
    expected_calls = ["get:daily"] * (READ_ATTEMPTS if unreadable else 1) + ["get:weekly", "get:monthly"]
    output = run_step(tmp_path, STEPS[BEFORE]["run"], LIVE=json.dumps({"date": before}),
                      calls=expected_calls, **env)
    recorded = parse_env_file(tmp_path / "github.env")
    if unreadable:
        assert "::warning::" in output and recorded["LIVE_BEFORE_DATE"] == ""
        assert output.count("未读到 OSS 日报日期") == READ_ATTEMPTS
    else:
        assert "::warning::" not in output
        assert recorded["LIVE_BEFORE_DATE"] == before
    assert recorded["LIVE_BEFORE_WEEKLY_END"] == "2026-12-06"
    assert recorded["LIVE_BEFORE_MONTHLY_END"] == "2026-11-30"
    write_json(tmp_path / "api/v1/daily.json", date=new)
    write_json(tmp_path / "api/v1/weekly.json", period_end="2026-12-06")
    write_json(tmp_path / "api/v1/monthly.json", period_end="2026-11-30")
    run_step(tmp_path, STEPS[NOTIFY]["run"], **recorded,
             calls=["notify:daily"] if send else [], **env)


def test_post_deploy_unified_daily_weekly_monthly_notifications(tmp_path):
    """部署后按新旧比对统一发日报、周报、月报；三者独立防重。"""
    env = dict(RELEASE["env"], GITHUB_EVENT_NAME="workflow_run")
    run_step(tmp_path, STEPS[BEFORE]["run"],
             LIVE=json.dumps({"date": "2026-05-31"}),
             LIVE_WEEKLY=json.dumps({"period_end": "2026-05-24"}),
             LIVE_MONTHLY=json.dumps({"period_end": "2026-04-30"}),
             calls=["get:daily", "get:weekly", "get:monthly"], **env)
    recorded = parse_env_file(tmp_path / "github.env")
    assert recorded == {
        "LIVE_BEFORE_DATE": "2026-05-31",
        "LIVE_BEFORE_WEEKLY_END": "2026-05-24",
        "LIVE_BEFORE_MONTHLY_END": "2026-04-30",
    }
    write_json(tmp_path / "api/v1/daily.json", date="2026-06-01")
    write_json(tmp_path / "api/v1/weekly.json", period_end="2026-05-31")
    write_json(tmp_path / "api/v1/monthly.json", period_end="2026-05-31")
    run_step(tmp_path, STEPS[NOTIFY]["run"], **recorded,
             calls=["notify:daily", "notify:weekly", "notify:monthly"], **env)

    # 某一项部署前未读到时，仅跳过该项，不影响其他项发送。
    run_step(tmp_path, STEPS[NOTIFY]["run"],
             LIVE_BEFORE_DATE="2026-05-31", LIVE_BEFORE_WEEKLY_END="", LIVE_BEFORE_MONTHLY_END="2026-04-30",
             calls=["notify:daily", "notify:monthly"], **env)


@pytest.mark.parametrize("live,rc", [('{"date":"2026-12-12"}', "28"), ("{}", "0"), ("bad json", "0")])
def test_preflight_failure_skips_daily_without_breaking_periods(tmp_path, live, rc):
    env = dict(RELEASE["env"], GITHUB_EVENT_NAME="workflow_run")
    output = run_step(tmp_path, STEPS[BEFORE]["run"], LIVE=live, GET_RC=rc,
                      calls=["get:daily"] * READ_ATTEMPTS + ["get:weekly", "get:monthly"], **env)
    assert "::warning::" in output
    assert output.count("未读到 OSS 日报日期") == READ_ATTEMPTS
    recorded = parse_env_file(tmp_path / "github.env")
    assert recorded["LIVE_BEFORE_DATE"] == ""
    assert recorded["LIVE_BEFORE_WEEKLY_END"] == "2026-12-06"
    write_json(tmp_path / "api/v1/daily.json", date=TODAY)
    write_json(tmp_path / "api/v1/weekly.json", period_end="2026-12-13")
    write_json(tmp_path / "api/v1/monthly.json", period_end="2026-11-30")
    run_step(tmp_path, STEPS[NOTIFY]["run"], **recorded, calls=["notify:weekly"], **env)


@pytest.mark.parametrize("bad", ["timeout", "partial", "baddate"])
def test_preflight_keeps_trying_then_recovers(tmp_path, bad):
    before = "2026-12-12"
    env = dict(RELEASE["env"], GITHUB_EVENT_NAME="workflow_run", BAD=bad, FAIL_FIRST="2")
    output = run_step(tmp_path, STEPS[BEFORE]["run"],
                      LIVE=json.dumps({"date": before}),
                      calls=["get:daily"] * 3 + ["get:weekly", "get:monthly"], **env)
    assert "::warning::" not in output
    assert output.count("未读到 OSS 日报日期") == 2
    recorded = parse_env_file(tmp_path / "github.env")
    assert recorded["LIVE_BEFORE_DATE"] == before
    write_json(tmp_path / "api/v1/daily.json", date=TODAY)
    write_json(tmp_path / "api/v1/weekly.json", period_end="2026-12-06")
    write_json(tmp_path / "api/v1/monthly.json", period_end="2026-11-30")
    run_step(tmp_path, STEPS[NOTIFY]["run"], **recorded, calls=["notify:daily"], **env)


def test_manual_opt_in_can_resend_selected_modes_and_failure_only_warns(tmp_path):
    write_json(tmp_path / "api/v1/daily.json", date=TODAY)
    write_json(tmp_path / "api/v1/weekly.json", period_end="2026-12-13")
    write_json(tmp_path / "api/v1/monthly.json", period_end="2026-11-30")
    output = run_step(tmp_path, STEPS[NOTIFY]["run"], GITHUB_EVENT_NAME="workflow_dispatch",
                      INPUT_NOTIFY_DAILY="true", INPUT_NOTIFY_WEEKLY="false", INPUT_NOTIFY_MONTHLY="false",
                      PUSH_RC="1", calls=["notify:daily"], **RELEASE["env"])
    assert "::warning::" in output
    # 单独手动补发周报/月报互不干扰、不误发日报
    run_step(tmp_path, STEPS[NOTIFY]["run"], GITHUB_EVENT_NAME="workflow_dispatch",
             INPUT_NOTIFY_DAILY="false", INPUT_NOTIFY_WEEKLY="true", INPUT_NOTIFY_MONTHLY="false",
             calls=["notify:weekly"], **RELEASE["env"])
    run_step(tmp_path, STEPS[NOTIFY]["run"], GITHUB_EVENT_NAME="workflow_dispatch",
             INPUT_NOTIFY_DAILY="false", INPUT_NOTIFY_WEEKLY="false", INPUT_NOTIFY_MONTHLY="true",
             calls=["notify:monthly"], **RELEASE["env"])
    run_step(tmp_path, STEPS[NOTIFY]["run"], GITHUB_EVENT_NAME="workflow_dispatch",
             INPUT_NOTIFY_DAILY="true", INPUT_NOTIFY_WEEKLY="true", INPUT_NOTIFY_MONTHLY="true",
             calls=["notify:daily", "notify:weekly", "notify:monthly"], **RELEASE["env"])


def trigger(tmp_path, args="", **params):
    script = TRIGGER.read_text(encoding="utf-8")
    assert "/runs" not in script
    script = script.replace("/etc/thoradar/gh_trigger.env", "./gh_trigger.env")
    return run_step(tmp_path, f"set -- {args}\n" + script, **params)


def test_ecs_dispatch_and_dry_run(tmp_path):
    assert "204" in trigger(tmp_path, calls=["get:daily", "dispatch"])
    trigger(tmp_path, HTTP="200", rc=1, calls=["get:daily", "dispatch"])
    trigger(tmp_path, "--dry-run", calls=["get:daily"])
    trigger(tmp_path, THORADAR_GH_TOKEN="", rc=2, calls=["get:daily"])
    for args in ("", "--check-0700"):
        trigger(tmp_path, args, LIVE=json.dumps({"date": TODAY}), calls=["get:daily"])


@pytest.mark.parametrize("mode", ["400", "600", "644"])
def test_ecs_token_file_permissions(tmp_path, mode):
    output = trigger(tmp_path, THORADAR_GH_TOKEN="", MODE=mode, calls=["get:daily", "dispatch"])
    assert ("警告" in output) is (mode == "644")


@pytest.mark.parametrize("live,rc", [
    ("{", "0"), ("{}", "0"), ('{"date":null}', "0"), ('{"date":"2026-02-30"}', "0"),
    ('{"date":"20261212"}', "0"), ('{"date":"2026-W50-6"}', "0"), ('{"date":"2026-12-12"}', "28"),
])
def test_ecs_invalid_or_failed_read_never_posts(tmp_path, live, rc):
    output = trigger(tmp_path, LIVE=live, GET_RC=rc, rc=2, calls=["get:daily"] * READ_LIVE_ATTEMPTS)
    assert output.count("未读到日报日期") == READ_LIVE_ATTEMPTS
    reason = "curl 退出码 " + rc if rc != "0" else "内容里没有规范的日期"
    assert output.count("未读到日报日期（" + reason + "）") == READ_LIVE_ATTEMPTS


def test_ecs_read_is_patient_but_posts_are_not_retried():
    script = TRIGGER.read_text(encoding="utf-8")
    assert "金雷达" not in script
    assert "Thoradar" in script
    assert "03:05 补触发" in script and "05:05" not in script
    assert "https://thoradar-online.oss-cn-shenzhen.aliyuncs.com/api/v1/daily.json" in script
    assert "thoradar.online" not in script
    assert "curl 退出码" in script and "内容里没有规范的日期" in script
    assert "--connect-timeout 20 --max-time 45" in script
    assert "for attempt in 1 2 3 4 5 6" in script and READ_LIVE_ATTEMPTS == 6
    assert "sleep 10" in script and "--retry" not in script
    assert script.count("--connect-timeout") == 3
    assert script.count("/dispatches") == 1
    assert '-qs --connect-timeout 30 --max-time 60 -o /dev/null' in script
    assert '"${options[@]}" -o /dev/null' not in script
    assert '--connect-timeout 10 --max-time 30' in script


def test_ecs_trigger_failure_names_the_kind(tmp_path):
    out = trigger(tmp_path, DISPATCH_RC="28", rc=1, calls=["get:daily", "dispatch"])
    assert "触发失败：没连上 GitHub 接口（curl 退出码 28），这次没触发" in out
    out = trigger(tmp_path, DISPATCH_RC="7", rc=1, calls=["get:daily", "dispatch"])
    assert "没连上 GitHub 接口（curl 退出码 7）" in out
    for code in ("401", "403", "404", "200"):
        out = trigger(tmp_path, HTTP=code, rc=1, calls=["get:daily", "dispatch"])
        assert "触发失败：GitHub 答了 HTTP " + code in out


@pytest.mark.parametrize("bad", ["timeout", "partial", "baddate"])
@pytest.mark.parametrize("args,rc,done", [("", 0, ["dispatch"]), ("--dry-run", 0, []),
                                          ("--check-0700", 1, ["alert"])])
def test_ecs_keeps_reading_then_proceeds(tmp_path, args, rc, done, bad):
    output = trigger(tmp_path, args, BAD=bad, FAIL_FIRST="3", rc=rc, calls=["get:daily"] * 4 + done)
    assert output.count("未读到日报日期") == 3
    reason = "curl 退出码 28" if bad == "timeout" else "内容里没有规范的日期"
    assert output.count("未读到日报日期（" + reason + "）") == 3
    assert "停止操作" not in output


def test_ecs_gives_up_after_the_last_read(tmp_path):
    output = trigger(tmp_path, BAD="timeout", FAIL_FIRST="999", rc=2,
                     calls=["get:daily"] * READ_LIVE_ATTEMPTS)
    assert output.count("未读到日报日期（curl 退出码 28）") == READ_LIVE_ATTEMPTS
    assert "停止操作" in output


def test_ecs_late_exit_codes(tmp_path):
    assert "迟到" in trigger(tmp_path, "--check-0700 --dry-run", rc=1, calls=["get:daily"])
    trigger(tmp_path, "--check-0700", FEISHU_WEBHOOK="", rc=1, calls=["get:daily"])
    trigger(tmp_path, "--check-0700", rc=1, calls=["get:daily", "alert"])
    trigger(tmp_path, "--check-0700", REPLY_JSON='{"code":1}', rc=2, calls=["get:daily", "alert"])
    trigger(tmp_path, "--check-0700", ALERT_RC="22", rc=2, calls=["get:daily", "alert"])
