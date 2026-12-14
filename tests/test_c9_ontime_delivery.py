"""离线执行 C9 的实际 Bash 步骤。只替换时钟、HTTP 和有发送副作用的命令。"""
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
BEFORE = "Record live date before deploy"
NOTIFY = "Notify daily after live verification"
READ_ATTEMPTS = 8   # 部署前读公网日报日期的最多次数（读不到就不发通知，所以要多试）
READ_LIVE_ATTEMPTS = 6   # 服务器脚本读日报日期的最多次数（读不到就不触发，所以要多试）


def test_bash_syntax():
    assert BASH, "需要 Bash 或 Git Bash"
    assert b"\r" not in TRIGGER.read_bytes()
    subprocess.run([BASH, "-n", TRIGGER.as_posix()], check=True)
    for step in PIPELINE["steps"] + RELEASE["steps"]:
        if "run" in step:
            subprocess.run([BASH, "-n"], input=step["run"].encode(), check=True)


def test_daily_workflow_gates_all_work_after_the_check():
    assert not (ROOT / "tools/delivery_ledger.py").exists()
    assert "delivery_ledger" not in DAILY_TEXT and "push_notify.py" not in DAILY_TEXT
    assert "git diff --quiet -- index.html data/; then" in DAILY_TEXT
    assert DAILY_TEXT.count("date +") == 1
    assert "3 21 * * *" in DAILY_TEXT and "previous_period" in DAILY_TEXT
    assert DAILY["concurrency"] == DEPLOY["concurrency"]
    assert DAILY["concurrency"]["cancel-in-progress"] is False
    runs = [s for s in PIPELINE["steps"] if "run" in s]
    assert "SKIP_DAILY" in runs[0]["run"]
    assert all(s["if"] == "env.SKIP_DAILY != '1'" for s in runs[1:])
    for command in ("thoradar_engine.py", "git diff", "tools/subscribe_build.py", "period_end", "git push"):
        assert any(command in s["run"] for s in runs[1:])


def test_deploy_read_only_and_ordered():
    assert DEPLOY["permissions"] == {"contents": "read"}
    assert STEPS["Checkout current main under the publication lock"]["with"]["persist-credentials"] is False
    for removed in ("delivery_ledger", "git pull", "git add", "git commit", "git push", "[skip ci]"):
        assert removed not in DEPLOY_TEXT
    names = list(STEPS)
    verify = "Refresh CDN and verify public files"
    assert names.index(BEFORE) < names.index("Publish verified static files") < names.index(verify) < names.index(NOTIFY)
    assert STEPS[BEFORE]["if"] == "github.event_name == 'workflow_run'"
    # 2026-12-14 实况：公网连接卡顿，单条 curl 四连败，当天日报通知被跳过。现为放宽等待＋分散重试。
    assert "--connect-timeout 20 --max-time 45" in STEPS[BEFORE]["run"]
    assert "for attempt in {1..8}" in STEPS[BEFORE]["run"] and READ_ATTEMPTS == 8
    assert "sleep 10" in STEPS[BEFORE]["run"] and "--retry" not in STEPS[BEFORE]["run"]
    assert 'cmp -s "$source"' in STEPS[verify]["run"]
    for kind in ("weekly", "monthly"):
        assert f"api/v1/{kind}.json" in STEPS[verify]["run"]
    events = DEPLOY.get("on", DEPLOY.get(True))
    assert events["workflow_dispatch"]["inputs"]["notify_daily"]["default"] is False
    assert STEPS[NOTIFY]["if"] == ("github.event_name == 'workflow_run' || "
                                   "(github.event_name == 'workflow_dispatch' && inputs.notify_daily)")
    assert "set -euo pipefail" in STEPS[NOTIFY]["run"]


STUBS = r"""
date() { [[ "$TZ" == Asia/Shanghai && "$1" == +%F ]] || return 91; echo "$TODAY"; }
stat() { echo "$MODE"; }
sleep() { :; }
python3() {
  case "$*" in
    '-B tools/push_notify.py') echo notify >> calls; return "$PUSH_RC" ;;
    'tools/subscribe_build.py --'*) echo "$2" >> calls ;;
    *) "$PYTHON" -B "$@" ;;
  esac
}
curl() {
  case "$*" in
    *https://thoradar.online/api/v1/daily.json) echo get >> calls; echo "$LIVE"; return "$GET_RC" ;;   # the deploy workflow reads the public site
    *https://thoradar-online.oss-cn-shenzhen.aliyuncs.com/api/v1/daily.json)   # the server script reads the storage bucket
      echo get >> calls
      if [[ -n "${FAIL_FIRST:-}" ]] && (( $(wc -l < calls) <= FAIL_FIRST )); then
        case "${BAD:-}" in
          timeout) return 28 ;;
          partial) printf '%s' '{"date":"2026-12-1'; return 0 ;;
          baddate) printf '%s' '{"date":"2026-02-30"}'; return 0 ;;
        esac
      fi
      echo "$LIVE"; return "$GET_RC" ;;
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
               LIVE=json.dumps({"date": OLD}), HTTP="204", GET_RC="0", PUSH_RC="0",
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
    unreadable = before in ("20261212", "2026-02-30")   # 日期格式不对：每次都读不成，试满为止
    output = run_step(tmp_path, STEPS[BEFORE]["run"], LIVE=json.dumps({"date": before}),
                      calls=["get"] * (READ_ATTEMPTS if unreadable else 1), **env)
    recorded = (tmp_path / "github.env").read_text().strip()
    if unreadable:
        assert "::warning::" in output and recorded == "LIVE_BEFORE_DATE="
        assert output.count("未读到公网日报日期") == READ_ATTEMPTS
    else:
        assert "::warning::" not in output and "未读到公网日报日期" not in output
        assert recorded == f"LIVE_BEFORE_DATE={before}"
    write_json(tmp_path / "api/v1/daily.json", date=new)
    run_step(tmp_path, STEPS[NOTIFY]["run"], LIVE_BEFORE_DATE=recorded.split("=")[1],
             calls=["notify"] if send else [], **env)


@pytest.mark.parametrize("live,rc", [('{"date":"2026-12-12"}', "28"), ("{}", "0"), ("bad json", "0")])
def test_preflight_failure_skips_notification(tmp_path, live, rc):
    env = dict(RELEASE["env"], GITHUB_EVENT_NAME="workflow_run")
    output = run_step(tmp_path, STEPS[BEFORE]["run"], LIVE=live, GET_RC=rc,
                      calls=["get"] * READ_ATTEMPTS, **env)
    assert "::warning::" in output
    assert output.count("未读到公网日报日期") == READ_ATTEMPTS
    assert (tmp_path / "github.env").read_text().strip() == "LIVE_BEFORE_DATE="
    write_json(tmp_path / "api/v1/daily.json", date=TODAY)
    run_step(tmp_path, STEPS[NOTIFY]["run"], LIVE_BEFORE_DATE="", **env)


# The first FAIL_FIRST reads fail in one of three real-world ways, then the site answers.
# (The counter lives in the calls log: a shell variable would not survive the command substitution.)
TRANSIENT_CURL = r"""
curl() {
  case "$*" in
    *https://thoradar.online/api/v1/daily.json) echo get >> calls ;;
    *) echo unexpected >> calls; return 94 ;;
  esac
  n=$(wc -l < calls)
  if (( n <= FAIL_FIRST )); then
    case "$BAD" in
      timeout) return 28 ;;
      partial) printf '%s' '{"date":"2026-12-1'; return 18 ;;
      baddate) printf '%s' '{"date":"2026-02-30"}' ;;
    esac
    return 0
  fi
  printf '%s' "$LIVE"
}
"""


@pytest.mark.parametrize("bad", ["timeout", "partial", "baddate"])
def test_preflight_keeps_trying_then_recovers(tmp_path, bad):
    # 2026-12-14 实况：前几次读不到。读不到就不发通知，所以必须读到为止。
    before = "2026-12-12"
    env = dict(RELEASE["env"], GITHUB_EVENT_NAME="workflow_run", BAD=bad, FAIL_FIRST="3")
    output = run_step(tmp_path, TRANSIENT_CURL + STEPS[BEFORE]["run"],
                      LIVE=json.dumps({"date": before}), calls=["get"] * 4, **env)
    assert "::warning::" not in output
    assert output.count("未读到公网日报日期") == 3
    recorded = (tmp_path / "github.env").read_text().strip()
    assert recorded == f"LIVE_BEFORE_DATE={before}"
    write_json(tmp_path / "api/v1/daily.json", date=TODAY)
    run_step(tmp_path, STEPS[NOTIFY]["run"], LIVE_BEFORE_DATE=before, calls=["notify"], **env)


def test_preflight_gives_up_after_the_last_attempt(tmp_path):
    # 一直读不到：试满 READ_ATTEMPTS 次就停，不停地下。
    env = dict(RELEASE["env"], GITHUB_EVENT_NAME="workflow_run", BAD="timeout", FAIL_FIRST="999")
    output = run_step(tmp_path, TRANSIENT_CURL + STEPS[BEFORE]["run"],
                      LIVE=json.dumps({"date": "2026-12-12"}), calls=["get"] * READ_ATTEMPTS, **env)
    assert "::warning::" in output
    assert output.count("未读到公网日报日期") == READ_ATTEMPTS
    assert (tmp_path / "github.env").read_text().strip() == "LIVE_BEFORE_DATE="


def test_manual_opt_in_can_resend_and_failure_only_warns(tmp_path):
    write_json(tmp_path / "api/v1/daily.json", date=TODAY)
    output = run_step(tmp_path, STEPS[NOTIFY]["run"], GITHUB_EVENT_NAME="workflow_dispatch",
                      PUSH_RC="1", calls=["notify"], **RELEASE["env"])
    assert "::warning::" in output


def trigger(tmp_path, args="", **params):
    script = TRIGGER.read_text(encoding="utf-8")
    assert "/runs" not in script
    script = script.replace("/etc/thoradar/gh_trigger.env", "./gh_trigger.env")
    return run_step(tmp_path, f"set -- {args}\n" + script, **params)


def test_ecs_dispatch_and_dry_run(tmp_path):
    assert "204" in trigger(tmp_path, calls=["get", "dispatch"])
    trigger(tmp_path, HTTP="200", rc=1, calls=["get", "dispatch"])
    trigger(tmp_path, "--dry-run", calls=["get"])
    trigger(tmp_path, THORADAR_GH_TOKEN="", rc=2, calls=["get"])
    for args in ("", "--check-0700"):
        trigger(tmp_path, args, LIVE=json.dumps({"date": TODAY}), calls=["get"])


@pytest.mark.parametrize("mode", ["400", "600", "644"])
def test_ecs_token_file_permissions(tmp_path, mode):
    output = trigger(tmp_path, THORADAR_GH_TOKEN="", MODE=mode, calls=["get", "dispatch"])
    assert ("警告" in output) is (mode == "644")


@pytest.mark.parametrize("live,rc", [
    ("{", "0"), ("{}", "0"), ('{"date":null}', "0"), ('{"date":"2026-02-30"}', "0"),
    ('{"date":"20261212"}', "0"), ('{"date":"2026-W50-6"}', "0"), ('{"date":"2026-12-12"}', "28"),
])
def test_ecs_invalid_or_failed_read_never_posts(tmp_path, live, rc):
    output = trigger(tmp_path, LIVE=live, GET_RC=rc, rc=2, calls=["get"] * READ_LIVE_ATTEMPTS)
    assert output.count("未读到日报日期") == READ_LIVE_ATTEMPTS
    # 每次读不到都写明是哪一种：没连上，还是连上了但内容里没有规范的日期。
    reason = "curl 退出码 " + rc if rc != "0" else "内容里没有规范的日期"
    assert output.count("未读到日报日期（" + reason + "）") == READ_LIVE_ATTEMPTS


def test_ecs_read_is_patient_but_posts_are_not_retried():
    script = TRIGGER.read_text(encoding="utf-8")
    assert "03:05 补触发" in script and "05:05" not in script   # PI 2026-12-14 定：凌晨 3 点
    # 2026-12-14 实况：加速节点成片卡顿（GitHub 机房连试 4 次未成；阿里云广州的服务器连读 6 次都没连上），
    # 同一时段存储桶一直正常。所以日期直接读存储桶里的同一个文件，脚本里不再出现网站域名。
    assert "https://thoradar-online.oss-cn-shenzhen.aliyuncs.com/api/v1/daily.json" in script
    assert "thoradar.online" not in script
    assert "curl 退出码" in script and "内容里没有规范的日期" in script   # 读不到时记下是哪一种
    # 读不到就不触发，所以要读得够久。
    assert "--connect-timeout 20 --max-time 45" in script
    assert "for attempt in 1 2 3 4 5 6" in script and READ_LIVE_ATTEMPTS == 6
    assert "sleep 10" in script and "--retry" not in script
    assert script.count("--connect-timeout") == 3   # 读日报、迟到提醒、触发各一处
    # 触发仍只发一次；但大陆的服务器连 GitHub 时好时坏（2026-12-14 阿里云广州连试 3 次都超时），所以连接等得更久。
    assert script.count("/dispatches") == 1
    assert '-qs --connect-timeout 30 --max-time 60 -o /dev/null' in script
    assert '"${options[@]}" -o /dev/null' not in script
    assert '--connect-timeout 10 --max-time 30' in script   # 迟到提醒的 POST 仍是短等待、只发一次


def test_ecs_trigger_failure_names_the_kind(tmp_path):
    # 触发失败分两种写进日志：没连上（带 curl 退出码），还是 GitHub 答了别的状态码。各只发一次 POST。
    out = trigger(tmp_path, DISPATCH_RC="28", rc=1, calls=["get", "dispatch"])
    assert "触发失败：没连上 GitHub 接口（curl 退出码 28），这次没触发" in out
    out = trigger(tmp_path, DISPATCH_RC="7", rc=1, calls=["get", "dispatch"])
    assert "没连上 GitHub 接口（curl 退出码 7）" in out
    for code in ("401", "403", "404", "200"):
        out = trigger(tmp_path, HTTP=code, rc=1, calls=["get", "dispatch"])
        assert "触发失败：GitHub 答了 HTTP " + code in out


@pytest.mark.parametrize("bad", ["timeout", "partial", "baddate"])
@pytest.mark.parametrize("args,rc,done", [("", 0, ["dispatch"]), ("--dry-run", 0, []),
                                          ("--check-0700", 1, ["alert"])])
def test_ecs_keeps_reading_then_proceeds(tmp_path, args, rc, done, bad):
    output = trigger(tmp_path, args, BAD=bad, FAIL_FIRST="3", rc=rc, calls=["get"] * 4 + done)
    assert output.count("未读到日报日期") == 3
    reason = "curl 退出码 28" if bad == "timeout" else "内容里没有规范的日期"
    assert output.count("未读到日报日期（" + reason + "）") == 3
    assert "停止操作" not in output


def test_ecs_gives_up_after_the_last_read(tmp_path):
    # 一直读不到：试满 READ_LIVE_ATTEMPTS 次就停，不触发、不提醒。
    output = trigger(tmp_path, BAD="timeout", FAIL_FIRST="999", rc=2,
                     calls=["get"] * READ_LIVE_ATTEMPTS)
    assert output.count("未读到日报日期（curl 退出码 28）") == READ_LIVE_ATTEMPTS
    assert "停止操作" in output


def test_ecs_late_exit_codes(tmp_path):
    assert "迟到" in trigger(tmp_path, "--check-0700 --dry-run", rc=1, calls=["get"])
    trigger(tmp_path, "--check-0700", FEISHU_WEBHOOK="", rc=1, calls=["get"])
    trigger(tmp_path, "--check-0700", rc=1, calls=["get", "alert"])
    trigger(tmp_path, "--check-0700", REPLY_JSON='{"code":1}', rc=2, calls=["get", "alert"])
    trigger(tmp_path, "--check-0700", ALERT_RC="22", rc=2, calls=["get", "alert"])
