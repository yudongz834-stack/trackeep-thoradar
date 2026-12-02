口径五条收齐。已复现删除评分来源与 F8c 的冲突，并对历史分数做了只读试算。  
PI 可打开 [探针原始输出](evidence/preflight.txt)，查看两行 SUMMARY 中的 F8c 从 ✓ 变为 ✗。  
施工已按第六节停在验收冲突处。主控需亲自调整 F8 对详情内容的判据，产品与历史数据尚未改写。

## 遗留风险

起始提交为 `bdaeeec`。部署链用父提交的页面外壳搭配当前数据作基线。旧外壳把评分来源写进详情卡，F8c 要求卡片各块与基线逐字相同。即使只删掉分数旁的来源后缀、保留其余页面和全部数据，也会触发 F8c。主控需让这项检查认可新口径规定的详情改动，并保留对其他内容的比对。全量改造后的其他 F 项尚未实测。

## 地图影响

产品地图无影响。本次只新增任务复现脚本、证据和这份阻塞报告。工作树的引擎、首页、数据、测试及工作流均保持起始版本。

### 证据痕迹

在工作树根目录运行下列命令。脚本在一次性副本中移除一个 45 字节的模板后缀，使用同一份数据、同一基线和原有浏览器探针运行两次。

```powershell
python -X utf8 docs/tasks/T1203-LITSCOPE/tools/preflight.py
```

```text
archive rows=1956 unique_pmids=1956 scorable=1956 incomplete=0
removed suffix:  · ${esc(show(paperText(p,'score_source')))}
removed bytes: 45
==== UX PROBE [parent] SUMMARY 4 PASS / 0 FAIL：F8a ✓  F8b ✓  F8c ✓  F8d ✓ ====
EXIT=0
  [详情卡各块内容（不管先后/折叠包裹/刊源行 IF 尾巴）] 归一后仍不一致：blocksOv｜仅认可的措辞差异：无
==== UX PROBE [without-score-source] SUMMARY 3 PASS / 1 FAIL：F8a ✓  F8b ✓  F8c ✗  F8d ✓ ====
EXIT=1
```

两轮浏览器 PID 复查、完整分差分布和两条探针命令见[原始输出](evidence/preflight.txt)。复现使用[随卷脚本](tools/preflight.py)。

## 验证状态

| 项目 | 验证结果 |
| --- | --- |
| 评分来源与 F8c | 已复现。原件 4/4 通过，删除一个后缀后仅 F8c 失败，定位到概览详情块 `blocksOv`。 |
| 历史总分试算 | 逐 PMID 读取 `data/archive`，以 `score_breakdown.clinical + methodology + journal` 计算。1956 篇分项齐全，无法计算 0 篇。新总分比旧总分低 1 至 20 分，其中 663 篇低 10 分。 |
| 正式评分、数据回写及重注入 | 未施工，未验。 |
| 四段双语、缺段续补、两道齐全检查、20 篇抽样 | 未施工，未验。 |
| 全站禁词、订阅件、当日简报、出版状态回归 | 未验。 |
| 引擎自测、pytest、verify-source/deploy/s1/s2/s3、UX 全节及 F12 七检、语言检查 | 未验，本次仅运行 UX 的 F8 节。 |

## 改动清单

- 新增 `tools/preflight.py`。复用仓内 F8 探针复现详情冲突，同时只读计算每篇分差。
- 新增 `evidence/preflight.txt`，保存试算、原件对照、变异样件及进程复查的输出。
- 新增本报告。跨产品边界改动为零，本次按停手条款上报，等待主控裁决。
