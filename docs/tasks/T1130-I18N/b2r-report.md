# T1130-I18N-B2R 引擎返工报告

① 补历史改为四路同时请求并逐篇保存。日报和 MeSH 回扫会在当天全批缺译时退出失败，也会在发布前补齐少量缺译旧文。\
② 打开同目录的 `b2r-evidence.md`，在「真实日档复制件」看到窗口 1,944 篇、首页 39 篇及 45 份日档的 SHA256 全部一致。\
③ 本机回归仍有三项基线失败，真实端点待验，自动清理被拒的验证副本暂留。

## 按哪几条干的

沿用这张 R2 施工单的隔离工作树、写域、双语数据约定和离线验收判据。读了法库入口、裁决条款及指定的原则、软件生产法、安全红线正本。管家调用涉及本单禁止的真实模型调用，本次未取法。独立复核由派遣方安排。

## 结论

补历史对 40 次各等待 0.2 秒的假请求实测为 2.278 秒，同样负载的单线程对照为 8.127 秒。到时限即停止派新请求，已落盘的进度可续跑。每完成或失败满 50 篇会打印进度，其中「剩余」是本轮尚未处理完的篇数。末行仍统计窗口里缺译的总数，含本轮失败的篇数。

日报和 MeSH 回扫已按序验证。旧文先按最新出版状态检查应显示的字段，缺译在 50 篇以内就地补，补完仍缺会在原发布检查退出。现有两条离线发布命令仍可用已存译文重建。

最终引擎与测试提交为 `7bdc1123713f3c8f943b89b82d0141fa2428e991`。现有 `lite` 钩子已放行。源码门禁在该提交的干净工作树运行，原始输出由后续文档提交回填。

## 改动清单

七项均完成。用下列命令在系统临时目录里的副本上逐项验。表中的选择器与输出摘自改坏和恢复两次实际运行，完整输出在证据中。

```powershell
E:/Python/python.exe -B -m pytest -s -q -p no:cacheprovider tests/test_paper_i18n.py -k $selector --basetemp (Join-Path $runRoot "$key-$phase-tmp")
```

| 项目 | 引擎位置与行为 | 选择器 | 改坏与恢复的原始输出摘录 |
| --- | --- | --- | --- |
| 1. 并行补历史 | `thoradar_engine.py:2419`、`:2430`、`:2465`。新日期先入队，同时最多 4 篇，主线程逐篇落盘 | `backfill_parallel_four` | `elapsed=8.127s; peak=1; saved=40` → `elapsed=2.278s; peak=4; saved=40` |
| 2. 退出码 | `thoradar_engine.py:2471`、`:2492`、`:2527`。整窗全齐 `0`，仍缺 `3`，运行错误 `1` | `backfill_exits_three` | `AssertionError: assert 0 == 3` → `1 passed, 48 deselected in 0.23s` |
| 3. 当天全批失败 | `thoradar_engine.py:2866`。先存每篇失败原因，再退出 `1`。网站、日档、简报及见过账本保留原状 | `endpoint_outage and fresh and daily` | `assert 0 == 1` → `1 passed, 48 deselected in 0.23s` |
| 4. 当夜补旧文 | `thoradar_engine.py:1754`、`:2884`、`:2889`。排除本轮新做的 PMID，缺译超过 50 篇拦下发布 | `historical_interpretation and within_limit and daily` | `assert 1 == 0` → `1 passed, 48 deselected in 0.38s` |
| 5. 失败类别 | `thoradar_engine.py:1006`、`:1095`、`:1620`、`:2026`、`:2818`。客户端、预筛、精评及翻译使用同一脱敏分类 | `llm_error_categories and 429` | `AssertionError: assert '预筛批失败（本批全保留，HTTP 429）'` → `HTTP 429: pre-screen, scoring, translation logs and both stored reasons matched; sentinel absent` |
| 6. 请求等待 | `thoradar_engine.py:1070`。翻译单次网络等待 300 秒，再按补历史的剩余轮次时限取小值。打分和预筛仍用 120 秒 | `translation_transport_timeout` | `translation=[120, 120]` → `translation=[300, 300]`，`scoring and prescreen=[120, 120]` |
| 7. 每字段一行 | `thoradar_engine.py:1966`。译文文件以 `indent=1` 原子写入，仍读旧版单行文件 | `sidecar_writes` | `assert 1 > 1` → `SIDECAR 35 lines; 1 complete; 1 failed; round-trip matches` |

## 验证状态

- 已验七项定向测试及七处改坏对照。并发测试同时检查最新日期优先、单一写手和逐篇可读。假客户端中断时 4 篇做完、4 篇读回。原子替换故障时能读回上一份完整文件。续跑及没有新译文时的字节和修改时间均有检查。
- 已验本地整窗补齐、超时、三次失败和文件错误的返回码。调用真实命令入口、把时限设为 0 的进程实测退出 3。
- 已验日报与 MeSH 的全批故障、同日重跑和零篇新文。旧文真实回查逻辑接收假采集结果，恢复后新文进首页、旧文两种语言的解读进窗口。把旧文上限设为 0 时退出 1，两个网站文件逐字节一致。离线重建入口缺译时也保持网站文件的字节。
- 已验错误类别 429、400、401、`ReadTimeout` 和包装后的 `TimeoutError`。网络桩实测翻译 300 秒，短轮次取剩余时限，打分和预筛各 120 秒。
- 已验 9 项引擎自测、测试目录 176 过 2 败、根目录五文件 81 过 1 败。失败项与基线相同。原有真实日档判据完整重跑，输出窗口 1,944 篇、首页 39 篇、覆盖 14 种分区及 3 篇 `full` 更正文献，45 份日档 SHA256 全部一致。
- 已验提交后的源码门禁，`node tests/smooth/verify-source.mjs <临时目录>/source.json --ci` 输出 `SUMMARY {"passed":5,"failed":0}`，退出 0。真实端点和独立复核未验。

## 遗留风险

- 两项名册用例仍因本机读不到席定钉正本 `D:/workbench/thoradar-journal-class/classify.py` 失败。旧双源用例有一次未被其桩接管的 Europe PMC 请求，本轮离线守卫拦住该请求，对应用例仍失败。
- 当夜窗口超过 50 篇缺译时会留给补历史命令处理。两个网站文件各自用原子替换，写入两件之间若断开，可用同一份日档及译文进度离线重建。
- 命令审批两次拒绝清理临时验证目录，回执为 `blocked by policy`。验证副本暂留 `D:/claude-tmp/thoradar-t1130-i18n-b2r-2e6c84b91b`。 [清理回执](./b2r-evidence.md#临时验证目录清理)

## 地图影响

写入 `thoradar_engine.py`、`tests/test_paper_i18n.py` 与本目录的 `b2-report.md`、`b2-evidence.md`、`b2-notes.md`、`b2r-report.md`、`b2r-evidence.md`、`b2r-notes.md`。读取本工作树的 `data/`、`config/`、`tools/`、`tests/`、`.github/workflows/`、根目录回归入口和仓内地图，以及指定法库正本和提交钩子。基线数据、网页和工作流的 Git 差异检查退出 0。旧文补译仍接在同一引擎入口，两种语言的字段和文档中的查表约定沿用。

## 证据

定向测试、七项原始改坏对照、真实日档、自测、两组回归和源码门禁见 [b2r-evidence.md](./b2r-evidence.md)。

## 未验范围

真实端点上的等待时间、限流和长文译文质量，实际采集的次日重跑，GitHub Actions 接线、网页联调与独立复核均待验。
