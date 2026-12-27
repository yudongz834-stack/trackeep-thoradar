# Thoradar

胸部肿瘤与胸外科文献每日雷达：每日自动扫描 103 本官方核心期刊在 PubMed 新入库的英文文献（含 Europe PMC 双源回退），完成六大官方研究方向映射、并发预筛、单次结构化双语精评（默认 DeepSeek Flash）与出版状态复查，发布为 v2 静态单页网站、RSS / REST API / AI 助手查阅文档及飞书 / SMTP 邮件推送。

> **离线双源核验入口**：`tests/managed_dualsource.py` 经 `E:/Trackeep-Builds/Start-Lab.ps1` 受管调用（完全离线、不触发模型与发布）；本地直接运行双源单测可用 `python -m unittest test_dualsource test_thoradar_dualsource`。

## 快速使用

- **访问网站**：联网打开 [Thoradar](https://thoradar.online/)。
- **本地运行与核验**：
  ```bash
  python thoradar_engine.py --self-test                  # 离线自测
  python thoradar_engine.py                              # 正式运行（无 LLM_API_KEY 自动降级启发式模式）
  python thoradar_engine.py --regenerate-i18n            # 基于归档、译文与状态离线重建 v2
  python tools/subscribe_build.py                        # 生成 feed.xml、api/v1/、llms.txt、agent.md、Skill 说明
  python tools/verify_daily_surfaces.py --require-html   # 核验 v2 清单、索引、日分片、HTML boot/importmap 与订阅件
  node tests/v2/test_frontend_contract.mjs               # 前端契约与双备案号检查
  ```
- **全自动流水线**：
  - 每天北京时间 **05:03** 由 `.github/workflows/daily_thoradar.yml` 运行（阿里云服务器 `tools/ecs-trigger/` 于 **03:05** 检查并补触发、**07:05** 迟到巡检）。
  - 日报主流程完成采集精评、15 分钟自动补翻、重建 v2、清理孤儿日分片与订阅件生成（周一 / 每月 1 日同步生成周报 / 月报 JSON），在 `git commit` 前通过 `verify_daily_surfaces.py --require-html` 与前端契约检查。
  - 随后由只读工作流 `.github/workflows/deploy_oss.yml` 复核并上传阿里云 OSS、刷新 CDN、逐字节核验公网核心入口，确认上线后再由 `tools/push_notify.py` 统一推送日报 / 周报 / 月报（飞书 + SMTP 邮件双通道）。

## 环境变量（GitHub Secrets 或本地环境变量）

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `LLM_API_KEY` | 否 | 模型接口密钥；不填则降级启发式模式 |
| `LLM_BASE_URL` / `LLM_MODEL` | 否 | 默认 `deepseek-flash` |
| `LLM_PRICE_IN` / `LLM_PRICE_OUT` | 否 | 每百万 token 单价（美元），用于成本估算 |
| `MAX_DAILY_COST_USD` | 否 | LLM 成本熔断上限（美元），默认 `0`（不封顶） |
| `NCBI_API_KEY` | 否 | [免费申请](https://www.ncbi.nlm.nih.gov/account/)，限速 3→10 req/s |
| `FEISHU_WEBHOOK` | 否 | 飞书群机器人 Webhook 地址；未配置时自动跳过 |
| `SMTP_HOST` / `SMTP_PORT` | 否 | SMTP 邮件服务器主机与端口（默认 `465` 走 SSL，`587` 走 STARTTLS） |
| `SMTP_USER` / `SMTP_PASS` | 否 | SMTP 登录账号与授权码/密码 |
| `MAIL_FROM` / `MAIL_TO` / `MAIL_REPLY_TO` | 否 | 发件地址（默认同 `SMTP_USER`）、收件列表（逗号/分号分隔，多人自动 Bcc 隐私投递）与可选回复地址 |

密钥永不入库（`.gitignore` 已挡 `.env`）；GitHub Actions 通过 Secrets 注入。

### 一键配置飞书 / 邮件推送

已安装并登录 `gh` CLI 后，可用 `tools/setup_push.py` 一键检查与配置 GitHub Secrets（纯标准库，密钥仅经环境变量 `THORADAR_NEW_FEISHU_WEBHOOK` / `THORADAR_NEW_SMTP_PASS`、标准输入 `--feishu-stdin` / `--pass-stdin` 或隐藏输入写入，绝不走命令行参数或落盘）：

```bash
python tools/setup_push.py --guide                                                             # 查看飞书建机器人 & 邮箱授权码分步指引（不触网）
python tools/setup_push.py --check                                                             # 检查飞书/邮件状态与废弃项
python tools/setup_push.py --list-presets                                                      # 查看常用邮箱预设（qq/163/gmail/outlook/aliyun/exmail）
python tools/setup_push.py --set-feishu --test                                                 # 配置飞书 Webhook 并立即试推验收
python tools/setup_push.py --set-email --preset qq --smtp-user you@qq.com --mail-to a@b.com --test  # 配置 SMTP 邮件并试推
python tools/setup_push.py --clean-legacy                                                      # 清理远端残留的废弃 WECOM_WEBHOOK
python tools/setup_push.py --test                                                              # 触发 deploy_oss.yml 真推验收（可选 --mode daily|weekly|monthly）
```

**零基础 4 步建飞书群机器人（建议用飞书电脑端）**：
1. 打开要收日报的飞书群（只想自己看：点左上角 `+` →「创建群组」→ 先拉 1 位同事建群，建好后再将其移出即可）。
2. 点群聊天窗口右上角 **`···`（设置）** → 点击 **「群机器人」** → 点 **「添加机器人」**。
3. 找到 **「自定义机器人」** 点「添加」，名称填 **`Thoradar`** → 点「添加」。
4. 复制生成的 **Webhook 地址**（`https://open.feishu.cn/open-apis/bot/v2/hook/...`）；安全设置只勾 **「自定义关键词」** 填 **`Thoradar`**（**不要勾**「签名校验」或「IP 白名单」）→ 点「完成」。接着运行 `python tools/setup_push.py --set-feishu --test` 右键粘贴地址回车即可。

**零基础拿邮箱 16 位授权码（不要填邮箱登录密码）**：
- **QQ 邮箱**：浏览器打开 `mail.qq.com` →「设置」→「账户」→ 开启「POP3/SMTP 服务」→ 短信验证后复制 16 位授权码。
- **163 邮箱**：浏览器打开 `mail.163.com` →「设置」→「POP3/SMTP/IMAP」→ 开启「IMAP/SMTP 服务」→ 手机验证后复制 16 位授权密码。
- **Gmail**：在 Google 账号安全页开启两步验证后生成「应用专用密码」。

## 数据职责（权威源与派生物）

| 文件 | 角色 | 规则 |
| --- | --- | --- |
| `data/archive/<date>.json` | **权威日档** | 保存当日抓到与发布的内容；当日重跑可并档，**隔日永不回改** |
| `data/paper_i18n.json` | **双语译文库** | 按原文指纹缓存中英文标题、摘要与结构化要点 |
| `data/status.json` | **出版状态覆盖层** | 跟踪 90 天窗口文献最新状态（ok / 撤稿 / 更正 / 关注声明）与回查时间 |
| `data/journal_health.json` | **目录健康台账** | 记录各刊最后命中日；官方核心刊静默 ≥100 天时在日报末尾自动提醒 |
| `data/v2/` | **静态发布件** | `manifest.json`、四份互斥轻索引（`1d`/`7d`/`30d`/`90d`）、不可变哈希日分片与 `boot.json` |
| `index.html` | **派生视图** | 内嵌首屏 `thoradar-boot` 与 5 个前端子模块带 `?v=<release_id>` 的原生 `importmap`（勿手改） |
| `api/v1/` · `feed.xml` · `llms.txt` · `agent.md` · `thoradar-skill/README.md` | **开放订阅面** | 匿名只读 JSON / RSS 与联网 AI 助手查阅入口 |

## 访问、缓存与个人设置

- 每次打开或刷新首页均需联网；`index.html` 与 `/sw.js` 均返回 `no-store`，旧访客联网后由 `sw-retire.js` 自动清理旧缓存并注销 Service Worker。
- 内嵌首屏数据缺失或损坏时，页面会请求 `data/v2/boot.json` 恢复首屏；仍失败则退回清单与分片加载。
- 个人研究方向、选刊、自由加刊、收藏与已读记录保存在当前浏览器的 `localStorage`，支持 JSON 备份导入导出。

## 访问统计与隐私

页面 `load` 完成后接入 A7s 访问统计。首次访问时，统计脚本在当前浏览器的 `localStorage` 保存随机访客编号 `a7s_vid`，随页面地址和屏幕宽度上报以统计访问量。本站不在统计记录中发送你的个人方向、选刊、收藏或阅读记录；清除本站浏览器存储可重置 `a7s_vid`。

## 诚实边界（读数据前必读）

- **自动生成、无人审校**：中文标题、译文与结构化要点由程序与语言模型自动生成，可能存在误差；重要临床或科研判断请点开 PubMed 原文。
- **出版警示与停读保护**：撤稿、关注声明或影响未明的更正文献自动「暂停解读」，双语结构化要点全部清空，仅保留题录、摘要与原文/通知链接，并被所有推送通道排除。
- **期刊指标与评分口径**：详情页展示的期刊分区与影响因子取自 `config/journals_taxonomy.json`（分区年份 `tiering.data_year` 为 2025 年）。`score_total` 仅表示阅读优先级分数，不是证据等级，也不构成临床建议。
- **版权说明**：详情页展示 PubMed 收录摘要及译文，论文全文版权归原权利人所有，请通过原文链接查阅。

## 目录结构

```
index.html                              首页壳（内嵌 thoradar-boot 与 importmap，勿手改）
sw-retire.js                            旧 Service Worker 退役脚本（发布时同步为 /sw.js）
assets/                                 前端 ES 模块与样式（app/catalog/i18n/personal/radar/reader）
thoradar_engine.py                      每日流水线主入口
engine/                                 采集、双语、预筛精评、归档、六方向与 v2 发布模块
config/journals_taxonomy.json           208 本期刊字典（103 官方核心池 + 105 扩展池）
tools/notify_common.py                  推送与订阅公共底座（停读判据、排序、发送、核心刊静默提醒）
tools/push_notify.py                    日报 / 周报 / 月报统一推送（飞书 + SMTP 邮件双通道）
tools/setup_push.py                     一键检查与配置飞书 / SMTP 邮件推送（GitHub Secrets）
tools/subscribe_build.py                RSS / daily / weekly / monthly / AI 文档生成
tools/agent_docs.py                     llms.txt / agent.md / recent-7d.json / Skill 说明生成
tools/verify_daily_surfaces.py          v2 静态发布面、HTML boot/importmap 与订阅件一致性校验
tools/publish_oss.sh                    OSS 上传（单次 ls 跳过已有日分片、gzip、website 配置按需更新）
tools/mcp_server.py                     匿名只读 MCP stdio 服务
tools/ecs-trigger/                      阿里云 ECS 定时补触发与迟到巡检脚本
tests/                                  引擎、双源、管线、订阅、推送与前端契约测试
docs/架构地图.md                        系统详细架构与运行契约说明
```

## 免责声明

本站为医学文献检索与学习辅助工具，所有摘要译文与要点均由自动流程生成，可能存在错误；不构成医疗建议，临床决策请以原始文献与权威指南为准。
