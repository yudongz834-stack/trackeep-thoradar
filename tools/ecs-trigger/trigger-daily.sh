#!/usr/bin/env bash
# 北京时间 03:05 补触发，07:05 巡检。只读日报日期（存储桶里的那一份，不经加速节点），不查询任务列表。
set +x
set -euo pipefail
dry=0
check=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) dry=1 ;;
    --check-0700) check=1 ;;
    *) echo '用法：trigger-daily.sh [--check-0700] [--dry-run]' >&2; exit 2 ;;
  esac
done

repo=yudongz834-stack/trackeep-thoradar
workflow=actions/workflows/daily_thoradar.yml
options=(-qs --connect-timeout 10 --max-time 30)   # 迟到提醒的 POST
today=$(TZ=Asia/Shanghai date +%F)
# 日报日期直接读存储桶里的那一份：和网站上是同一个文件，只是不经过加速节点。2026-12-14 实况：加速节点
# 成片卡顿，阿里云广州的服务器连读 6 次都没连上，同一时段存储桶一直正常。读不到就不触发，所以最多读 6 次，
# 失败后隔 10 秒再试，试满仍读不到才停，每次失败都记下原因。触发与提醒的 POST 不重试。
daily=https://thoradar-online.oss-cn-shenzhen.aliyuncs.com/api/v1/daily.json
read_live() {
  local attempt body rc why
  live=
  for attempt in 1 2 3 4 5 6; do
    rc=0
    body=$(curl -qs --connect-timeout 20 --max-time 45 -f --compressed "$daily" 2>/dev/null) || rc=$?
    if (( rc == 0 )) && live=$(printf '%s' "$body" | python3 -c '
import json, sys
from datetime import datetime
v = json.load(sys.stdin)["date"]
if not isinstance(v, str) or datetime.strptime(v, "%Y-%m-%d").date().isoformat() != v:
    sys.exit(1)
print(v)' 2>/dev/null); then
      return 0
    fi
    live=
    why="curl 退出码 $rc"
    (( rc != 0 )) || why='内容里没有规范的日期'
    echo "第 $attempt 次未读到日报日期（$why）" >&2
    [[ $attempt == 6 ]] || sleep 10
  done
  return 1
}
if ! read_live; then
  echo '日报读取失败或日期无效，停止操作' >&2
  exit 2
fi
if [[ "$live" == "$today" ]]; then
  echo "线上已更新为今日（$today），跳过触发"
  exit 0
fi

if (( check )); then
  message="Thoradar 07:05 日报迟到提醒，线上为 $live，今天是 $today。请核查 https://github.com/$repo/$workflow"
  echo "$message"
  if (( dry )) || [[ -z "${FEISHU_WEBHOOK:-}" ]]; then exit 1; fi
  if curl "${options[@]}" -f -H 'Content-Type: application/json' \
    --data "{\"msg_type\":\"text\",\"content\":{\"text\":\"$message\"}}" --url "$FEISHU_WEBHOOK" |
    python3 -c '
import json, sys
body = json.load(sys.stdin)
code = body.get("code", body.get("StatusCode"))
sys.exit(0 if type(code) is int and code == 0 else 1)' 2>/dev/null; then
    echo '已发迟到提醒'
    exit 1
  fi
  echo '迟到提醒发送失败' >&2
  exit 2
fi
if (( dry )); then
  echo "dry-run：线上为 $live，今天是 $today，本次未发 POST"
  exit 0
fi

file=/etc/thoradar/gh_trigger.env
token=${THORADAR_GH_TOKEN:-}
if [[ -z "$token" && -r "$file" ]]; then
  mode=$(stat -c %a "$file")
  if [[ "$mode" != 600 && "$mode" != 400 ]]; then
    echo "警告：请将 $file 权限设为 600 或 400" >&2
  fi
  while IFS= read -r line || [[ -n "$line" ]]; do
    line=${line%$'\r'}
    if [[ ${line#export } == THORADAR_GH_TOKEN=* ]]; then
      token=${line#*=}
      token=${token%\"}; token=${token#\"}
      token=${token%\'}; token=${token#\'}
    fi
  done < "$file"
fi
[[ -n "$token" ]] || { echo '未配置 THORADAR_GH_TOKEN' >&2; exit 2; }
# 触发只发一次、不重试（重发可能让同一天跑两遍）。大陆的服务器连 GitHub 时好时坏（2026-12-14 实况：
# 阿里云广州的服务器连试 3 次都超时），所以连接等得久一些；连不上就明说是哪一种，由后面几次定时再试。
rc=0
status=$(curl -qs --connect-timeout 30 --max-time 60 -o /dev/null -w '%{http_code}' -X POST \
  -H @- -H 'Content-Type: application/json' --data '{"ref":"main"}' \
  "https://api.github.com/repos/$repo/$workflow/dispatches" <<< "Authorization: Bearer $token") || rc=$?
if (( rc != 0 )); then
  echo "触发失败：没连上 GitHub 接口（curl 退出码 $rc），这次没触发" >&2
  exit 1
fi
if [[ "$status" != 204 ]]; then
  echo "触发失败：GitHub 答了 HTTP $status（401＝令牌无效，403＝权限不够，404＝找不到工作流）" >&2
  exit 1
fi
echo '已触发日报（main，HTTP 204）'
