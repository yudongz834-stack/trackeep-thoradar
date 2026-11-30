# T1130-I18N-B2 引擎施工交付

① 日报和 MeSH 回扫译齐后收录。补历史最多并行 4 篇，支持逐篇续跑和可供工作流使用的退出码。\
② 打开同目录的 `b2r-evidence.md`，在「真实日档复制件」看到 1,944 篇齐全和 45 份日档 SHA256 一致。\
③ 本机回归有三项基线失败，真实端点待验，自动清理被拒的验证副本暂留。

## 按哪几条干的

按本单的数据契约、隔离工作树、离线验证和写域执行。直接读了法库的安全红线、原则、软件生产法和用工法。使用本机登记的 `E:/Python/python.exe`。任务指定的法条已有正本路径，语义管家未调用，本次未取法。R2 独立复核由派遣方安排。

## 结论

日报和 MeSH 回扫使用原有四线程池。每篇评分、核验并组装后，紧接着翻译缺少的语言。三次格式或语言失败后，该篇当天没有网站记录、日档记录或简报条目。PMID 和 DOI 都留出重抓机会。同 DOI 的另一条记录也不会替这篇在 DOI 账上记一笔。

译文逐字段换行存到 `data/paper_i18n.json`，以 PMID 索引。原文改动后对应译文需要补齐，副标、分区、评分口径和状态说明随发布时的原记录取用。译文随窗口滚动，未解决的失败记录保留。日志给出 PMID、原因、累计未齐轮数和翻译调用次数。四处模型接口错误记录使用 HTTP 状态码或异常类名。翻译单次网络等待 300 秒，预筛和精评为 120 秒。翻译汇总的总时长和最长时长含客户端的网络重试。

首页和窗口档案在写入前一起检查。出版状态覆盖层决定是否显示解读，包括同为更正但影响从已知变成未知的情况。旧文按最新状态缺译时，日报和 MeSH 回扫最多补 50 篇。超过上限或补后仍缺时退出 1。当天进入翻译而一篇也没齐时同样退出 1，保留现有网站、日档和简报。原始研究字段继续留在原来的位置，只有两个网站视图生成约定的 `i18n`。

## 改动清单

### 命令

从仓库根目录执行。Actions 中使用已配置的 `python3` 替换 Windows 的解释器路径。

| 目的 | 命令 | 完成判据 |
| --- | --- | --- |
| 补 90 天历史 | `E:/Python/python.exe thoradar_engine.py --backfill-i18n --i18n-max-minutes 100` | 最新日期先做，同时最多 4 篇，每篇保存，每完成或失败满 50 篇报进度。时限为分钟，默认 100，可输入小数。整窗全齐退出 0，到时限或全轮试完仍缺退出 3，运行错误退出 1 |
| 离线重生成首页和窗口档案 | `E:/Python/python.exe thoradar_engine.py --regenerate-i18n` | 退出 0 且两个文件已生成。首页选最近一份非空日档，同日有两份时优先日报。缺译退出 1 并点名 |
| 离线重建窗口档案 | `E:/Python/python.exe thoradar_engine.py --build-archive` | 只生成窗口档案。缺译退出 1 |
| 日报或 MeSH 回扫 | `E:/Python/python.exe thoradar_engine.py` 或 `E:/Python/python.exe thoradar_engine.py --mesh-backstop 90` | 单篇缺译时扣下该篇并留失败记录。当天进入翻译且全批未齐，或旧文仍缺导致发布检查失败，退出 1。零篇候选时仍走原有流程 |

补历史退出 0 后可以运行离线重生成。退出 3 的轮次已有逐篇保存进度，可以从同一数据目录续跑。译文进度文件损坏时，程序保留坏件并退出。可先还原到已知有效的进度，再续跑和重生成。日档是重建的原始输入。

### 固定研究类型

| 中文原值 | 英文 |
| --- | --- |
| 研究类型待评定（启发式模式） | Study type pending (rule-based) |
| RCT（启发式判定） | Randomized controlled trial (rule-based) |
| 队列研究（启发式判定） | Cohort study (rule-based) |

### 分区、评分口径和副标

| 原值 | 中文 | 英文 |
| --- | --- | --- |
| JCR Q1 · 1区 | JCR Q1 · 1区 | JCR Q1 · CAS Zone 1 |
| JCR Q1 · 2区 | JCR Q1 · 2区 | JCR Q1 · CAS Zone 2 |
| JCR Q1 · 3区 | JCR Q1 · 3区 | JCR Q1 · CAS Zone 3 |
| JCR Q2 · 2区 | JCR Q2 · 2区 | JCR Q2 · CAS Zone 2 |
| JCR Q2 · 3区 | JCR Q2 · 3区 | JCR Q2 · CAS Zone 3 |
| JCR Q3 · 3区 | JCR Q3 · 3区 | JCR Q3 · CAS Zone 3 |
| JCR Q2 · 中科院3区 (胸外专科) | JCR Q2 · 中科院3区 (胸外专科) | JCR Q2 · CAS Zone 3 (Thoracic Surgery) |
| 3区 | 3区 | CAS Zone 3 |
| JCR Q1 | JCR Q1 | JCR Q1 |
| JCR Q2 | JCR Q2 | JCR Q2 |
| JCR Q1 · 未收录 | JCR Q1 · 未收录 | JCR Q1 · Not indexed |
| JCR Q2 · 未收录 | JCR Q2 · 未收录 | JCR Q2 · Not indexed |
| PubMed 收录期刊 | PubMed 收录期刊 | PubMed-indexed journal |
| 未收录 | 未收录 | Not indexed |
| `llm` | 模型评分 | AI-scored |
| `heuristic` | 规则评分 | Rule-based |
| 综述 | 综述 | Review |
| 数字 | 数字 | Digital |

### 出版状态说明

| 中文原值 | 英文 |
| --- | --- |
| 本文为撤稿/更正/关注声明类通知，不作为研究文献收录 | This is a retraction, correction, or expression-of-concern notice and is not indexed as a research article. |
| 原文已被撤稿（Retracted Publication） | The original article has been retracted. |
| 原文存在更正启事；更正对结论的影响未明，解读暂停 | A correction has been issued. Its impact on the conclusions is unclear, so interpretation is paused. |
| 原文被发布关注声明（Expression of Concern），解读暂停 | An expression of concern has been issued for the original article, so interpretation is paused. |

任务书建议的词沿用。遇到查表之外的值，两种语言沿用原值并在日志点名。

## 验证状态

- 引擎自测 9 项全过。测试目录 176 过 2 败，根目录五文件 81 过 1 败，失败项与返工前基线相同。
- 双语专项现有 49 项通过。七项返工各有改坏后报红、恢复后报绿的记录。40 次各 0.2 秒的假请求并行用时 2.278 秒，顺序对照 8.127 秒。
- 45 份真实日档复制件跑出窗口 1,944 篇和首页 39 篇。14 种分区逐篇核对，3 篇原为 `full` 的更正论文均暂停解读，45 份日档 SHA256 全部一致。
- 引擎和测试提交 `7bdc1123713f3c8f943b89b82d0141fa2428e991` 已经本地钩子放行。随后在干净工作树跑源码门禁，5 过 0 败。

当前验收命令和原始输出见 [b2r-evidence.md](./b2r-evidence.md)。线上次日行为未复现。

## 遗留风险

- 本机回归仍有两项名册用例失败和一项未完整模拟 Europe PMC 的旧用例失败，详情见返工证据。
- 两个网站文件先统一检查，每件分别原子替换。遇到跨文件写入中断，同一份日档和进度可用离线重生成恢复。跨 Actions 运行器的并发由工作流调度管理。
- 同一次回查出现超过 50 篇缺译旧文时，当夜发布退出失败，窗口可用补历史命令处理。
- 语言检查只验规则要求的文字和字段，实际生物医学术语、长文本语义和端点吞吐要在真实运行中观察。
- 本次的验证临时目录受到自动清理命令审批限制，仍留在系统临时目录。 [清理回执](./b2r-evidence.md#临时验证目录清理)

## 地图影响

写入 `thoradar_engine.py`、`tests/test_paper_i18n.py` 和本目录下的引擎报告、记录与证据。源文件核对涉及仓内配置、日档、既有测试、工作流和首页，以及仓外法库与提交钩子。会写数据的验证在系统临时目录运行。工作树内的历史和网站原文件由 Git 差异复核。

## 证据

当前引擎位置、命令和回归输出见 [b2r-report.md](./b2r-report.md) 和 [b2r-evidence.md](./b2r-evidence.md)。首轮历史见 [b2-evidence.md](./b2-evidence.md)。

## 未验范围

真实模型的翻译质量、调用耗时、限流与输出上限，实际 PubMed／MeSH 的下一次扫描，工作流接线、发布、浏览器整合和派遣方独立复核均待验。根目录旧用例失败已保留在离线回归原始输出中。
