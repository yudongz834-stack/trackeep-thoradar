# 阿里云 ECS 日报补触发与巡检

北京时间 03:05 若日报日期仍与北京今天不同，ECS 向 `main` 发一次手动触发请求（PI 2026-12-14 定：日报提前到凌晨 3 点）。日期直接读存储桶里的 `api/v1/daily.json`，与网站上是同一个文件，只是不经过加速节点（2026-12-14 加速节点成片卡顿，服务器连读 6 次都没连上，存储桶同期一直正常）。触发请求要经 `api.github.com`，大陆的服务器连它时好时坏（2026-12-14 阿里云广州的服务器连试 3 次都超时），所以 03:05 没触发成时 04:05、05:05 各再试一次；每次都先读日报日期，当天已更新就跳过。GitHub 自身的 05:03 定时此后才到，清单已是今日，定时任务自动跳过；GitHub 定时迟到时，这次手动触发就是当天首发。07:05 巡检。工作流串行运行，手动触发仍可能重复构建。自动部署按上站前后的内容日期防止同日重复通知。

## 1. 准备 GitHub 令牌

在 GitHub 的 **Settings → Developer settings → Personal access tokens → Fine-grained tokens** 新建有期限的令牌。只选 `yudongz834-stack/trackeep-thoradar`，仅授予 **Actions → Read and write**。记录到期日，勿把令牌写进脚本、日志或 crontab。

## 2. 安装脚本和配置

在已合并版本的仓库根目录执行。先确认 Bash、curl 和 Python 3.6 以上可用，日期自检应打印 `2026-12-13`。

```bash
bash --version
curl --version
python3 -c 'from datetime import datetime; print(datetime.strptime("2026-12-13", "%Y-%m-%d").date().isoformat())'
sudo install -Dm755 tools/ecs-trigger/trigger-daily.sh /opt/thoradar/trigger-daily.sh
sudo install -d -m700 /etc/thoradar
sudo touch /var/log/thoradar-trigger.log
sudo chmod 600 /var/log/thoradar-trigger.log
```

脚本优先读取环境变量 `THORADAR_GH_TOKEN`。也可用 `sudoedit /etc/thoradar/gh_trigger.env` 填一行 `THORADAR_GH_TOKEN=实际值`，再执行 `sudo chmod 600 /etc/thoradar/gh_trigger.env`。文件权限为 600 或 400 时不告警。可选的 `FEISHU_WEBHOOK` 只通过巡检进程的受保护环境注入。

## 3. 演练

```bash
sudo /opt/thoradar/trigger-daily.sh --dry-run
sudo /opt/thoradar/trigger-daily.sh --check-0700 --dry-run
```

演练只读存储桶里的日报，不发 POST。日报已更新会打印跳过。读取最多 6 次（单次连接 20 秒、整体 45 秒，失败后隔 10 秒再试），每次读不到都记一行原因（curl 退出码，或内容里没有规范的日期）；试满仍读不到、缺少日期或日期不是规范的 `YYYY-MM-DD` 时停止。触发和提醒的 POST 只发一次；触发的一次连接最多等 30 秒、整体 60 秒。正式补触发只认 HTTP 204。触发失败时分两种写进日志：没连上 GitHub 接口（带 curl 退出码），或 GitHub 答了别的状态码（401 令牌无效，403 权限不够，404 找不到工作流）。

`--check-0700` 只巡检。退出码 `0` 表示已更新，`1` 表示迟到（包括演练、未配提醒和提醒已发），`2` 表示读取或解析失败、提醒发送失败。

## 4. 设置定时任务

用 `man 5 crontab` 核对本机 cron 是否支持 `CRON_TZ`，再用 `sudo crontab -e` 安装下列任务。核对实际执行时间和 `sudo tail /var/log/thoradar-trigger.log` 的结果。前三条是同一件事：03:05 没触发成（多半是没连上 GitHub）时 04:05、05:05 再试，日报已更新就跳过。

```cron
CRON_TZ=Asia/Shanghai
5 3 * * * /opt/thoradar/trigger-daily.sh >> /var/log/thoradar-trigger.log 2>&1
5 4 * * * /opt/thoradar/trigger-daily.sh >> /var/log/thoradar-trigger.log 2>&1
5 5 * * * /opt/thoradar/trigger-daily.sh >> /var/log/thoradar-trigger.log 2>&1
5 7 * * * /opt/thoradar/trigger-daily.sh --check-0700 >> /var/log/thoradar-trigger.log 2>&1
```

若 cron 不支持 `CRON_TZ` 且调度时区为 UTC，改用下面四行。两组只选一组。

```cron
5 19 * * * /opt/thoradar/trigger-daily.sh >> /var/log/thoradar-trigger.log 2>&1
5 20 * * * /opt/thoradar/trigger-daily.sh >> /var/log/thoradar-trigger.log 2>&1
5 21 * * * /opt/thoradar/trigger-daily.sh >> /var/log/thoradar-trigger.log 2>&1
5 23 * * * /opt/thoradar/trigger-daily.sh --check-0700 >> /var/log/thoradar-trigger.log 2>&1
```

## 撤销

从 root crontab 移除本次两条任务及专用时区设置，在 GitHub 的 **Fine-grained tokens** 撤销该令牌，移除对应环境变量和专用配置文件。保留日志供复核。
