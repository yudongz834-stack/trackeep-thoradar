复核四件齐。独立验了历史分数、两处检查、pytest 失败和公开展示，发布验收仍有阻断项。<br>
PI 可打开本报告的「主控检查」一节，对照影响因子样件两行输出。元格删掉应见 F5a 与 F8c 同红，数值多出 ` · —` 却见 F8 全绿，即复核发现。<br>
还剩 1,741 篇待补。F8 会吞掉部分保留内容变化，出版状态暂停与四段输出冲突，未获原文支持的数值能出站，日更连续失败后的次夜续跑缺持久化。

## 验证状态

复核候选是 `9058a0f` 加本工作树未提交内容。浏览器差分使用同数据的父版外壳，pytest 另用原提交复测固定日期和两个行为样件。

### 一、数字与受保护代码

| 验收项 | 独立做法与结果 |
| --- | --- |
| 2,021 篇 | 枚举 `data/archive/*.json`，按 PMID 去重并检查无重复，滚动冷档 1,956 篇，`2026-12-01-home.json` 65 篇。 |
| 280 篇齐、1,741 篇待补 | 以冷档重新打开 `data/paper_i18n.json`，逐篇调用 `PaperI18nStore.prepare` 检查当前源指纹和缺字段。滚动冷档齐 271、缺 1,685，补回首页齐 9、缺 56。用已齐 PMID 43107796 删掉内存里的 `en.results`，探针立刻报该项待补，随后恢复。此数是续补进度，现行首页 65 篇、滚动热档 1,956 篇各有 **0 篇**四段双语字段全齐。 |
| 0 篇算不了 | 检查 2,021 篇冷档的临床、方法学、期刊三项均为整数。对已知可算的样件删去期刊项后探针判缺。 |
| 32 篇三项求和 | 按 PMID 排序，从原冷档等距取 26 篇、从首页补回批次取 6 篇。分项分别取自 `9058a0f` 原日档和 `7b2cf8e:data/archive/2026-12-01.json`，以原分项手算式对拍当前冷档，32/32 一致。引擎同式见 `thoradar_engine.py:1706`。 |
| 两段数据语义代码 | 用 `git cat-file --filters 9058a0f:index.html` 得到父版检出字节，按边界语句截取。注入文献副本段 111 字节、时间窗过滤段 833 字节，逐字节相同。两段各删一字节的内存负对照都可识别。 |
| 首页外壳 | 当前首页复制到库外子目录，原样重跑施工席 `rescore.py` 后，两个注入标记之外字节相同。当前复跑摘要为 `f82b473c…`，施工席历史留档为 `0f1df81e…`。两次外壳摘要不同，早先迁移瞬间的输入页未验。当前整张外壳与父版不同，施工还改了模板与文案。 |

### 二、主控检查

**F5a 的 10 格成立。** `index.html:2021–2026` 仍渲染 PMID、出版状态、影响因子、分区、预警、雷达日期、卷期、阵地、档位口径、精选状态。父版多一个「评分口径」格。当前真实页面默认收起且 0 格可见，点开可见 10 格。只删影响因子一格，F5a 与 F8c 都红。F5a 本身只验结构、开合和计数，标题中「内容没丢」仍依赖 F8c 核对字段和值。折叠标题里的「口径」还可指保留的档位口径。

**F8 的基线对跑 9/9 通过，退役归一存在误放。** 基线用 `9058a0f` 的外壳装当前数据，两边跑相同种子与动作。独立额外样件用同一个当前页面作基线，只在影响因子元格数值后加 ` · —`，F8 仍 4/4 通过。反向删整个元格会使 F8c 变红，说明内容比对仍运行，短横归一确实吞掉了保留字段上的差异。主控 A、B 样件检出了其选择的摘要标签改坏，覆盖范围见 `f8-check-adjustment.md` §三和 §六。

| 归一位置 | 独立裁决 |
| --- | --- |
| `tests/ux/ux_probe.mjs:421` 评分口径元格 | 锚到完整元格和中英标签，能容纳旧空占位。值仍是 `[^<]*`，任意新内容都会被整个抹掉，且被审页继续保留该格也会被 F8 原谅。适配可限在基线的该节点和已知退役值，被审件另验退役节点缺席。 |
| `:422–423,427–428` 解读块、裸标签与缺字段提示 | 两条整块规则按旧标题带走后面的任意内容。缺字段提示的 `[^<]*` 也能吞掉真实新句或已修改的末尾，复测两段以 `Abstract excerpt unavailable` 开头但结尾不同的文字仍归一相等。按已知节点与精确旧文案识别，保留旁边正文和非退役的尾巴。 |
| `:425–426` 短横和后缀 | 全串匹配，适用于 19 键×3 视图和详情块。影响因子样件已复现误吞，评分来源尾巴应绑定到评分框的小字节点。英版父壳真实旧词是 `first sentence of the source field`，规则写成 `first sentence of the raw field`，直接取归一函数对拍仍不同。 |
| `:429–433` 暂停与替换作用域 | `PAUSED\[[^\]]*\]` 会抹掉暂停块是否存在、标题与说明。F8a 又排除详情键，导致 F8c 对这一差异失明。裸句替换也会改写同文摘要正文。保留暂停状态和标题，按节点归一说明，逐个比较其余字段。 |

检查实际新增 **5 组**措辞映射，说明件写「四对」但同一条列了五组。逐组语义如下。

| 措辞组 | 是否等价及判据建议 |
| --- | --- |
| 影响因子 · 源值 → 影响因子 | 同指影响因子，移除了来源限定。可批准标签缩写，元格数值照旧逐字比。 |
| 分区 · 源值 → 分区 | 同指分区，移除了来源限定。可批准标签缩写，元格数值照旧逐字比。 |
| 未入选 · 不凑数 → 未入选 | 都保留了入选状态，旧词另说明选取方针。登记为删除方针话术，继续核对状态本身及入选结果。 |
| 作者结论 → 结论 | 题材相近，旧词明确归属作者。可以登记去掉标签中的归属限定，保留对正文来源和数字的检查。 |
| 当前仅展示题录与原始摘要，不展示生成解读 → 参阅文献摘要 | 前者承诺暂停生成内容展示，后者只给阅读指向。两句不等价。保留暂停行为断言，说明按独立的文案决定管理。 |

### 三、pytest 失败分拣

在库外克隆重跑 `python -m pytest -q --tb=line`，原始汇总 **29 failed, 304 passed, 3 subtests passed**。与施工卷逐行对照，**27 条 FAILED + 2 条 SUBFAILED** 的清单完全一致。扣除两条已知旧失败与一条起始版已复现的固定日期断路器，余 **26 条失败记录**。两个数值子测试归到同一父用例后是任务书所说的 **25 个用例**。下表保留两条子测试，按失败记录为甲 17、乙 9，按用例为甲 16、乙 9。

- 两条已知旧失败是 `tests/test_gate_files.py::test_reconcile_current_zero_drift`、`tests/test_pin_guard.py::test_judgment_pins_42_in_classify_py`，本轮仍因席定钉正本不可达而红。
- `test_dualsource_integration.py:110::test_open_breaker_routes_full_epmc_even_with_pmids` 在 `9058a0f` 离线重跑仍红。固定 `tripped_at` 已超冷却，路由进 patch，`len(None)` 抛错。建议测试固定当前时钟或构造冷却期内的 OPEN，保留真实路由断言。

#### 甲堆 17 条

下表行号为原测试断言。输出可在 [施工卷 pytest 明细](evidence/pytest-final.txt#L349) 和库外 `evidence/review-pytest.txt` 对照。

| 失败项 | 旧断言与建议判据 |
| --- | --- |
| `test_grok_fix1_1108.py:153` `test_llm_numeric_claim_empty_tuples_not_full[results]` | 要求结果子测试的 `ai_note` 含「数值未经四元组核验」。改为查结构化降级及出站时拒绝无依据结果数字。当前 `publish_state != full` 仍过，新的四段通道另有实质绕过，见乙堆附项。 |
| 同一断言 `[conclusion]` | 结论子测试同样锁住 `ai_note` 文案。用同一改法，独立给结论段造无原文依据的数字，先验不出站。 |
| `tests/test_i18n_lookups.py:59` `test_unregistered_value_names_the_paper_and_the_field[change0-jsub]` | 要求未登记副标抛 `PaperI18nError`。改验题摘四段齐即可发布，英文只显示注册副标。 |
| 同一断言 `[change1-score_source]` | 要求退役评分来源的未知值抛异常。改验来源不作为翻译或发布门的必需字段，且页面不存在相应标签。 |
| 同一断言 `[change2-zone]` | 要求未登记分区抛异常。改验分区不阻题摘发布、已知分区仍正确翻译、未知英文留空。 |
| `test_i18n_lookups.py:89–94` `test_unregistered_value_blocks_every_publication_entry_and_keeps_the_files` | 日更、MeSH 和再生入口被要求遇未知分区都退出 1 且保旧件。改成同样覆盖各入口，元数据缺失允许发布，题摘或必需四段缺失才拒绝且保旧件。 |
| `test_i18n_lookups.py:102–118` `test_backfill_goes_on_and_records_why_one_paper_cannot_be_translated` | 旧分区未登记就要求退出 3、只送两篇翻译、落一笔失败。将阻断样件换为真实的段落缺失，另外验仅未知分区时三篇都可补。 |
| `tests/test_paper_i18n.py:193–204` `test_daily_publishes_both_languages_and_keeps_cold_fields` | 先要求首页、热档、冷档都能取 `ai_note`，后续仍比较旧双语键集。改验原题、原摘要、状态及应保留冷档值相同，公开投影无疑点，双语四段正确。 |
| `test_paper_i18n.py:224–225` `test_downgraded_journal_still_translates_title_and_abstract` | 要求 `Cohort study (rule-based)` 且仅请求标题和摘要。改验 `Cohort study` 与实际缺的题摘和四段请求，继续检验降档刊不走精评。 |
| `test_paper_i18n.py:400–410` `test_legacy_labels_and_status_notes_are_bilingual_without_extra_calls` | 要求只请求 `zh.abstract`，且研究类型有启发式尾巴、两语含评分来源。改验规范化研究类型、登记状态警示及分区仍正确，并核对新内容请求只包含缺字段。暂停状态另外断言。 |
| `test_paper_i18n.py:908` `test_changed_source_needs_new_translation_and_sidecar_rolls_with_the_window` | 原摘要变动只应请求 `zh.abstract` 的旧键集已过期。用新样件实跑请求 9 项（中文摘要及八个段落字段），旧翻译确实失效，补完可再生。继续验窗外侧车清理。 |
| `test_paper_i18n.py:931–965` `test_real_daily_archive_copy_backfills_all_and_preserves_original_bytes` | 拿旧热档锚日 11-30 断言重建后仍相等，之后还有旧窗口内容和解读键集。新增 12-01 首页恢复批次已在冷档，重建锚日实得 12-01。按重建输入档和批准的窗口规则算锚日、PMID 和数目，仍对拍冷档字节、原题、原摘要和真实状态。 |
| `tests/test_paper_i18n_partial.py:178–191` `test_backfill_keeps_the_fields_it_got_and_the_next_round_asks_only_for_the_rest` | 首轮硬写 4 个键并要求存 `en.ai_note`、`en.study_type`。改为新四段样件，继续断言已收字段落盘、下一轮只问余项、完成时清失败。 |
| `test_paper_i18n_partial.py:200–210` `test_backfill_counts_on_across_rounds_while_a_paper_is_only_partly_done` | 硬写首轮新增 2 条、次轮 1 条和老键集，实得首轮 8 条。改为对照样件交付字段数量及下一轮缺项，仍要求失败计数跨轮累积。 |
| `test_paper_i18n_partial.py:231–239` `test_backfill_deadline_keeps_the_fields_a_paper_gained_before_the_round_ended` | 超时前请求固定 4 个旧键。库外改造样件保住 8 个新字段、原失败 3 次／1 轮，续补只问 `en.results`。按该行为重写键集，保留超时和失败计数断言。 |
| `test_paper_i18n_partial.py:249–277` `test_nightly_keeps_partial_progress_and_goes_on_counting_until_the_paper_settles` | 首轮只允许留下 `zh.abstract`、`en.study_type`。新样件同目录保住 8 个翻译字段，失败两轮累计 6 次，恢复后只补缺项。保留旧页面字节和最终清账判据，另覆盖日更跨 runner 的持久化。 |
| `tests/test_paper_i18n_undeclared.py:164–184` `test_backfill_takes_such_replies_and_still_refuses_one_that_is_too_short` | 回复器按旧 `FOUR` 键取值，新四段请求命中未定义键，测试随后因三篇都未存而红。用新请求键重造无标记、标记写在外层与中文摘要过短样件，离线实测 71、72 收下，73 留失败且保住八段，下一轮只问摘要。 |

#### 乙堆 9 条

| 失败项 | 断言、复现与判断 |
| --- | --- |
| `tests/test_i18n_lookups.py:80` `test_unregistered_status_note_is_shown_in_its_original_words_in_both_languages` | 原值向两语言展示的断言仍通过，失败是关注声明本应隐藏解读，`authors_conclusion` 却存在。父版该用例通过。用关注状态与齐四段样件进详情卡，中英两版都显示「解读暂停」及四段。 |
| `tests/test_paper_i18n.py:284` `test_unretried_failure_is_still_logged_after_scan_window` | 前两夜翻译失败保存 6 次／2 轮，第三夜目录为空、失败 PMID 两源都取不到。父版退出 0 并写未复试日志，现版把重试 PMID 算成了有单零解析，在测试桩 `breaker=None` 下抛 `TypeError`。改用真实断路器对象和离线 EPMC 空结果，复现退出 2，失败账本字节仍在，但整轮提前退出并漏掉未复试摘要。测试桩的异常与生产形状分别验证。 |
| `test_paper_i18n.py:302–307` `test_live_overlay_pauses_a_full_paper_before_translation[embedded0]` | 首先撞到冷档 `ai_note` 已退役。用原状态 OK、热覆盖为影响未明更正的 PMID 820 实跑离线日更，覆盖确实生效，公开数据仍输出双语四段。浏览器实测该状态的详情也出四段。新判据要同时验最新状态和公开内容。 |
| 同一断言 `[embedded1]` | 原档为影响已知的更正，更新为影响未明。旧 `ai_note` 断言同样先红，等价样件 PMID 821 的日更输出仍有双语四段。两种嵌入状态都应保住最新覆盖优先。 |
| `test_paper_i18n.py:317–322` `test_later_overlay_hides_already_cached_interpretation_offline` | 第 317 行旧键前置断言要先看到 `ai_note`，实测已退役。PMID 822 缓存齐四段后加撤稿覆盖，再生仍回写双语四段。缓存段落经撤稿覆盖后可保存在内部，公开内容应按暂停口径处理。 |
| `test_paper_i18n.py:336` `test_historical_interpretation_that_resumes_backfills_at_night[within_limit-daily]` | 起手断言暂停篇热档没有解读，补历史再生已带结论，尚未进入日更的解除暂停分支。改造后应分别验暂停不出段和正常状态恢复展示；当夜补译上限逻辑独立保留。 |
| 同一断言 `[within_limit-mesh]` | 同样在共用历史再生出口先红，尚未进入 MeSH 分支。复验证据是共用出口，MeSH 切回正常状态的后半程未验。 |
| 同一断言 `[over_limit-daily]` | 同一暂停前置条件失败，未走到夜间上限断言。独立重跑施工席专项已验 51 篇停止、补后仍缺停止，旧案的暂停到解除再超限链未验。 |
| 同一断言 `[over_limit-mesh]` | 同一暂停前置条件失败，尚未进入 MeSH 的上限分支。保留旧文件字节、超限中止和状态恢复三项判据，组合链未验。 |

另有三项实质问题，与上表分开的证据如下。

1. **数字核验与实际出站脱节。** 在日更入口给离线模型回复喂新四段，其中结果写入原题和摘要没有的 `88.9%`。同一正文交现有 `FourTupleVerifier` 得 `passed=False` 和 `['88.9%']`，日更仍返回 0，中英数值出现在首页、滚动档及简报。定位 `thoradar_engine.py:2104–2112` 与 `:3021–3054`。评分时核验的结果与题摘续补后真正出站的结果来自不同阶段。故旧 `ai_note` 断言可更新，无依据数字拦截须补回到实际发布链。
2. **次夜依赖本地侧车。** 样件两次失败后侧车保住 8 个字段、失败 6 次／2 轮，恢复该文件后即使目录不返回 PMID，次夜仍取回 810 并出站。把侧车恢复为上次提交的空状态模拟新 runner，同一采集桩次夜抓取列表为空，页面保持上一版。日更 `.github/workflows/daily_thoradar.yml:22–40,64–70` 先 checkout 并在当夜重试成功后才走数据提交，且提交步未设失败时执行。远端未运行，影响结论来自工作流静态读法及本地新检出模拟。
3. **旧热档可穿过订阅 API 生成器。** 当前发布输入已清洗，现存 API 文件没有疑点。将父版真实滚动档喂给同一个 `build_daily_api`，生成的 12 条都有原 `ai_note`，合成哨兵也直出。周月 API 共用 `_public`，RSS 和周月卡片只取固定字段。此项是旧发布输入被复用时的真实泄漏路径，现行快照未发现该泄漏。

### 四、展示面与历史疑点

- 按施工卷 `tools/scan_copy.py:8–19` 中英禁词逐字扫描。首页外壳 0、内嵌块 0、滚动档 8 处字面命中，逐一核回同篇原题摘。7 处在原题摘，1 处在 42964354 的英文结论且与原摘要上下文一致，按该清单判制作话术 0 处。取父版跑同一探针，外壳 26、内嵌块 136 处制作话术，滚动档注入「模型评分」报 1 处。
- 冷档 1,426 篇有非空顶层 `ai_note`。汇总冷档、父版首页和父版滚动档得到 1,973 对 PMID 与历史疑点文本。对现行首页、滚动档、三份订阅 API 递归遍历字段拼写并按同一 PMID 匹配原疑点内容，两类均 0。父版首页和滚动档同法分别命中 97 和 2,962 个字符串字段。RSS 与现存简报对长度大于 12 字符的完整历史疑点文本也未命中。该探针验证完整原句及字段，无法判定自由改写。
- 浏览器分别切中英。向顶层及对应语言侧车注入历史疑点哨兵，删掉结论字段，阅读卡一行仍从摘要回退，阅读队列和详情都不含哨兵。把哨兵写入结论作阳性，两处即出现。源码 `index.html:1632–1650,1966–1974,3730–3737,3774–3775,3797` 补核了无 `i18n` 记录、点提示和详情取值，回退经过作者结论、摘要及特定旧记录的 `results`，没有读取 `ai_note` 的分支。订阅生成器的旧热档反例见乙堆。
- 词表零命中只覆盖给定表达式。当前 `index.html:913,1001,3351` 仍将按需深评动作、AI 服务和额度写入详情按钮／悬浮提示，英文仍保留整句旧说明。F5d 已见按钮，源码可见提示。UI 中的按需动作说明与官方文献制作说明需分别裁决。折叠漏斗仍在 DOM 但 `display=none`。公开数据还保留顶层 `score_source` 原始值，首页 65、滚动档 1,956、日／周／月 API 分别 12／268／1,206，标签这一轮已撤掉。
- 现行发布工作流列明的公开件包含首页、滚动档、订阅 API、RSS 和技能说明，见 `.github/workflows/deploy_oss.yml:125–134`。冷日档留有历史疑点用于留证。远端部署、旧缓存与第三方转发事实未验。

## 改动清单

工作树写入仅本报告。无跨边界改动。依据是库外克隆叠加前后逐路径 SHA-256 对照及交卷前原树复核。执行用例、合成数据、浏览器样件和重跑迁移均位于授权库外克隆及该次探针的临时目录。未发布、未推送、未触发工作流。

## 遗留风险

1. 发布仍应阻断。1,741 篇续补待完成，当前展示数据尚无齐备四段。真实模型的段落质量、远端续跑与远端订阅外发均未验。
2. F8 已复现短横吞掉真实差异，暂停内容和标签也能在归一中消失。英文父壳的退役字词已做归一函数对拍，本轮全 F8 浏览器对跑只用默认中文。
3. 出版状态暂停与新四段出口需要同一判据。旧热档直投 API、无依据数字进入四段、失败侧车跨 runner 遗失及重取空结果提前退出均有离线复现。
4. 施工席原次迁移的外壳摘要与当前快照复跑摘要不同，当时的输入页未验。历史暂停用例在共用再生出口已失败，四个后半程入口的组合行为未验。

## 地图影响

无影响。复核席只交本报告，原工作树的产品、检查件、数据、工作流、地图文件均按交卷前快照对拍。判断与证据供主控据其写域回填。

### 证据痕迹

以下在 `D:/claude-tmp/T1203-LITSCOPE/review-clone/` 复核。浏览器每次只跑一个，日志保留在克隆的 `docs/tasks/T1203-LITSCOPE/evidence/`。复核临时脚本留在克隆根目录。

```text
$ git clone --quiet --no-hardlinks -- . D:/claude-tmp/T1203-LITSCOPE/review-clone
overlay tracked=106 untracked=43 sha256_equal=149
9058a0f
EXIT=0

$ python -B review-numbers.py
cold distinct 2021 rolling 1956 home recovery 65
staging complete {'rolling-cold': 271, 'home-recovery': 9} 280 pending {'rolling-cold': 1685, 'home-recovery': 56} 1741
missing component count 0
missing component positive probe: removing journal -> 1
complete positive probe PMID 43107796 remove en.results cache -> ['en.results']
2026-10-18-mesh.json 42802193: 15+10+0=25 stored=25 previous=35
2026-10-18-mesh.json 42827960: 28+15+8=51 stored=51 previous=61
2026-10-18-mesh.json 42855622: 15+10+0=25 stored=25 previous=35
2026-10-15.json 42870856: 20+10+0=30 stored=30 previous=40
2026-10-20.json 42897166: 7+17+0=24 stored=24 previous=38
2026-10-22.json 42903106: 15+10+0=25 stored=25 previous=35
2026-10-27.json 42909608: 22+20+8=50 stored=50 previous=61
2026-10-24.json 42915410: 11+22+0=33 stored=33 previous=43
2026-10-25.json 42922499: 15+15+0=30 stored=30 previous=40
2026-10-28.json 42933461: 28+10+15=53 stored=53 previous=63
2026-10-30.json 42955947: 6+15+8=29 stored=29 previous=33
2026-11-03.json 42969236: 8+18+8=34 stored=34 previous=48
2026-11-04.json 42976223: 15+10+8=33 stored=33 previous=43
2026-11-06.json 42983837: 8+14+0=22 stored=22 previous=32
2026-11-09.json 42996922: 26+19+0=45 stored=45 previous=62
2026-11-09.json 42999632: 12+16+0=28 stored=28 previous=43
2026-11-11.json 43006853: 6+10+0=16 stored=16 previous=22
2026-11-13.json 43014271: 5+10+8=23 stored=23 previous=34
2026-11-14.json 43021226: 28+15+8=51 stored=51 previous=61
2026-11-16.json 43034002: 26+24+0=50 stored=50 previous=59
2026-11-18.json 43043991: 20+17+8=45 stored=45 previous=60
2026-11-20.json 43054285: 10+13+0=23 stored=23 previous=30
2026-11-22.json 43064237: 20+21+12=53 stored=53 previous=72
2026-11-24.json 43073162: 7+15+0=22 stored=22 previous=27
2026-11-26.json 43081023: 17+14+0=31 stored=31 previous=39
2026-11-28.json 43099449: 5+12+0=17 stored=17 previous=22
2026-12-01-home.json 43107796: 21+20+8=49 stored=49 previous=66
2026-12-01-home.json 43108709: 9+17+0=26 stored=26 previous=35
2026-12-01-home.json 43110410: 17+17+0=34 stored=34 previous=43
2026-12-01-home.json 43111047: 14+9+8=31 stored=31 previous=38
2026-12-01-home.json 43111995: 17+22+8=47 stored=47 previous=54
2026-12-01-home.json 43113352: 22+19+0=41 stored=41 previous=48
const INJECTED_PAPERS= 111 e3ac4b2f5d33b4d1235165f212ba240c2c576ccb5141a997d06fa9095275ca78 matches parent checkout; delete-first-byte detectable: True
function inWindow(p){ 833 c0f2328e53ff592cc25dd2b81d981bddf297abfbf8774fd881316d40c57ad467 matches parent checkout; delete-first-byte detectable: True
injection exterior identical f82b473c3823828dc540219969169299e0724fc8f67379a9f82b47b5bea53cb7 home 65
migration shell before==after True matches archived migration hash False
EXIT=0
```

```text
$ python docs/tasks/T1203-LITSCOPE/tools/check.py review-f5f8 node tests/ux/ux_probe.mjs --target index.html --base-html {base} --only F5,F8 --label review-f5f8
  [详情] 元数据折叠 open=false 格 10（可见 0）→点开 open=true 可见 10｜刊源图例 open=false 胶囊 32→点开 open=true 图例高 89｜漏斗 display=none｜说明书 display=none｜混排开关 title 有
==== UX PROBE [review-f5f8] SUMMARY 9 PASS / 0 FAIL：F5a ✓  F5b ✓  F5c ✓  F5d ✓  F5e ✓  F8a ✓  F8b ✓  F8c ✓  F8d ✓ ====
     cleanup | browser pid=25592 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=25592,45804,10228,44964,18728,49500,44112,45228,39132,49200,13928 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
EXIT=0

$ python -B review-ux-fixtures.py
$ node tests/ux/ux_probe.mjs --target review-f8-dash.html --base-html index.html --only F8 --label review-f8-dash
==== UX PROBE [review-f8-dash] SUMMARY 4 PASS / 0 FAIL：F8a ✓  F8b ✓  F8c ✓  F8d ✓ ====
     cleanup | browser pid=55676 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=55676,38376,32868,58748,19300,33852,58384,25204,14216,33652,8484 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
EXIT=0

$ node tests/ux/ux_probe.mjs --target review-f5-delete.html --base-html index.html --only F5,F8 --label review-f5-delete
==== UX PROBE [review-f5-delete] SUMMARY 7 PASS / 2 FAIL：F5a ✗  F5b ✓  F5c ✓  F5d ✓  F5e ✓  F8a ✓  F8b ✓  F8c ✗  F8d ✓ ====
     cleanup | browser pid=34288 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=34288,59508,59376,49304,5712,55620,34840,20488,20952,8824,45164 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
EXIT=1

$ node review-canonical.mjs
keep-value canonicalEqual=false
score-source-retired canonicalEqual=true
score-source-new-unexpected canonicalEqual=true
retained-dash canonicalEqual=true
retained-prefix-suffix canonicalEqual=true
pause-state canonicalEqual=true
pause-label canonicalEqual=true
abstract-prose-collision canonicalEqual=true
english-parent-finding canonicalEqual=false
retired-block-prose canonicalEqual=true
EXIT=0
```

```text
$ python -m pytest -q --tb=line
29 failed, 304 passed, 3 subtests passed in 63.55s (0:01:03)
EXIT=1
builder 29 FAILED 27 SUBFAILED 2
reviewer 29 FAILED 27 SUBFAILED 2
exact list matches True after known 3 26

$ python review-baseline-run.py
PASSED tests/test_paper_i18n.py::test_unretried_failure_is_still_logged_after_scan_window
PASSED tests/test_i18n_lookups.py::test_unregistered_status_note_is_shown_in_its_original_words_in_both_languages
FAILED test_dualsource_integration.py::TestFullEpmcMode::test_open_breaker_routes_full_epmc_even_with_pmids
1 failed, 2 passed in 0.55s
EXIT=1

$ python -m pytest -q docs/tasks/T1203-LITSCOPE/tools/scope_cases.py
6 passed in 0.93s
EXIT=0

$ python -m pytest -q -s review_scope_new.py
failed twice 6 2 saved fields 8 last request ['zh.authors_conclusion']
fresh checkout after two failed steps [] fetched [] home before
same directory with preserved sidecar fetched ['810'] home 810
empty TOC and unavailable retry PMID: rc 2 EPMC requests 1 sidecar unchanged True
legacy envelopes on new keys ['71', '72', '73'] ['73'] saved73 8 attempts 3
resume requests [{'zh.abstract': 'Original English abstract 73.'}]
nightly fabricated False ['88.9%'] retracted 五年生存率为 88.9%。 The study reported 88.9% five-year survival. brief includes number True
deadline kept 8 prior counters 3 1
deadline resume request ['en.results']
revised abstract requested keys ['en.authors_conclusion', 'en.pico_ic', 'en.pico_p', 'en.results', 'zh.abstract', 'zh.authors_conclusion', 'zh.pico_ic', 'zh.pico_p', 'zh.results']
live overlay PMID 820 corrected False present sections across zh/en 8
live overlay PMID 821 corrected False present sections across zh/en 8
regenerate after retraction PMID 822 retracted present sections across zh/en 8
8 passed in 0.91s
EXIT=0
```

```text
$ python -B review-surfaces.py
candidate {('radar_latest', 'research term'): 8}
radar_latest | 1 | 42964354 | .papers.i18n.en.authors_conclusion | rule-based | research term
parent-positive {('shell', 'editorial'): 26, ('embedded', 'editorial'): 136}
rolling-positive {('radar_latest', 'editorial'): 1}
cold ai_note positive rows 1426 reference distinct PMID × note 1973
home rows, note_keys_with_text, old_note_text, top_level_score_source, examples: (65, 0, 0, 65, [])
rolling rows, note_keys_with_text, old_note_text, top_level_score_source, examples: (1956, 0, 0, 1956, [])
daily.json rows, note_keys_with_text, old_note_text, top_level_score_source, examples: (12, 0, 0, 12, [])
monthly.json rows, note_keys_with_text, old_note_text, top_level_score_source, examples: (1206, 0, 0, 1206, [])
weekly.json rows, note_keys_with_text, old_note_text, top_level_score_source, examples: (268, 0, 0, 268, [])
RSS exact old note texts 0
historical-briefs exact old note texts 0
home bilingual four sections 0 publication-warning records Counter()
rolling bilingual four sections 0 publication-warning records Counter({('corrected', 0): 5})
current-rolling regenerated daily API (12, 0, 0, 12) generated RSS note tag False generated weekly body note tag False
old-rolling regenerated daily API (12, 12, 12, 12) generated RSS note tag False generated weekly body note tag False
old input sentinel projected: True False False
EXIT=0

$ node review-browser.mjs
{"kind":"fallback","lang":"zh","visibleQueue":"样件摘要第一句。","noteInQueue":false,"noteInDetail":false,"pause":"深评 · 默认关闭","sections":[]}
{"kind":"positive-control","lang":"zh","visibleQueue":"R2V_NOTE_735_ONLY","noteInQueue":true,"noteInDetail":true,"pause":"深评 · 默认关闭","sections":["authors_conclusion"]}
{"kind":"retracted","lang":"zh","visibleQueue":"参阅文献摘要。","noteInQueue":false,"noteInDetail":false,"pause":"解读暂停","sections":["pico_p","pico_ic","results","authors_conclusion"]}
{"kind":"concern","lang":"en","visibleQueue":"See the abstract.","noteInQueue":false,"noteInDetail":false,"pause":"Interpretation paused","sections":["pico_p","pico_ic","results","authors_conclusion"]}
{"kind":"corrected","lang":"en","visibleQueue":"See the abstract.","noteInQueue":false,"noteInDetail":false,"pause":"Interpretation paused","sections":["pico_p","pico_ic","results","authors_conclusion"]}
browser errors=0
     cleanup | browser pid=17048 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=17048,37612,37840,59676,26716,29904,55368,53188,59976,33552,43820 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
EXIT=0
```

```text
$ python -B D:/claude-tmp/T1203-LITSCOPE/review-clone/review-boundary.py
source snapshot matched=149 mismatched=0 staged=0
sole new worktree path: docs/tasks/T1203-LITSCOPE/review-r2.md
report headings=5 calculations=32 classified=17+9
EXIT=0
```
