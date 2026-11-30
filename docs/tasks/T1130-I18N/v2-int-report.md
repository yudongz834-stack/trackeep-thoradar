干了什么　独立复核 Thoradar 中英切换第二轮修正，重建窗口并对照发布检查与补历史工作流。
PI 怎么亲手验　打开 [gate-optional-delete.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-optional-delete.stdout.txt>)，查看末行。删掉一篇文献的全部英文字段后，严格检查仍退出 0。
还剩什么坑　严格检查仍会放过缺译或错语，也会拦下允许原样展示的英文状态说明。补历史的轮次上限和提交失败处理仍有缺口。

## 验证状态

复核对象为隔离工作树的 detached HEAD `5dbc297`，代码定稿 `af58fb5`。从 `106b2c7` 起只有任务书列出的五个产品文件发生变化，`af58fb5..HEAD` 只有文档。测试前工作树干净。发布门禁仍有可复现的放行和拦截错误，N4 不能据此结案。部署工作流第 62 行使用这个严格探针，部署任务依赖该验证作业。原始输出 [source.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/source.stdout.txt>)。

### 发布旁路与阻断

**高｜历史文献少了全部英文译文字段，严格检查仍通过。** `tests/i18n/probe.mjs:485`、`tests/i18n/probe.mjs:491`。在自建的 1,956 篇窗口里，把未抽样 PMID `42869881` 的 `i18n.en` 改成 `{}`。原有研究类型、作者结论、AI 解读、分区和评分来源仍在记录上。探针只要求两个中文键，再检查已存在的英文字段，因此输出 `badFields=0`、`missingI18n=0`、178 幕零命中并退出 0。浏览器实际显示研究类型 `—`，也缺作者结论和解读。建议按原始字段和解读状态推导两种语言各自的必填键，把这条未抽样文献作为反例。复现 `& $py -B "$ev/gate.py" optional-delete/-replay`。样本和原始输出 [cases.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/cases.stdout.txt>)、[gate-optional-delete.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-optional-delete.stdout.txt>)。

**高｜严格检查漏看窗口独有条目的英文题名和摘要。** `tests/i18n/probe.mjs:485`、`tests/i18n/probe.mjs:491`、`index.html:1644`。未抽样 PMID `42865638` 的 `title_en` 改成整句中文，`abstract_en` 删除，其他字段保留。页面英文模式显示了中文题名，摘要也为空。探针逐字段部分只看 `i18n`。原版探针退出 0，`badFields=0`，178 幕零命中。建议把 `title_en`、`abstract_en` 纳入与引擎相同的非空和语种检查。复现 `& $py -B "$ev/gate.py" english-original/-replay`。样本和原始输出 [cases.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/cases.stdout.txt>)、[gate-english-original.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-english-original.stdout.txt>)。

**高｜窗口档同 PMID 的坏副本被首页正常副本遮住。** `tests/i18n/probe.mjs:476`、`tests/i18n/probe.mjs:477`、`tests/i18n/probe.mjs:504`。只在窗口档把 PMID `43106948` 的中文摘要改成英文，首页同 PMID 保留干净。探针在普查前以首页覆盖窗口副本，原始窗口档未被逐条校验，严格检查退出 0、`badFields=0`。当前页面合并也优先用当天的首页副本，复现针对发布文件本身。建议分别普查两个原始文件，再构建供浏览场景使用的合并集，对重叠条目另做一致性核对。复现 `& $py -B "$ev/gate.py" shadowed-archive/-replay`。样本和原始输出 [cases.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/cases.stdout.txt>)、[gate-shadowed-archive.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-shadowed-archive.stdout.txt>)。

**高｜未经登记的英文出版状态原文仍会拦住发布。** `thoradar_engine.py:1892`、`tests/i18n/probe.mjs:495`。以真实日档文献为形状造一条英文更正说明，引擎补历史和离线重建均退出 0。两栏都按约定保留原文，浏览器的中英文提示条也都显示原句。严格检查只给英文栏原文相等的例外，163 幕界面零命中，仍以 `BADFIELD 93006099 zh.status_note` 退出 1。当前 1,956 篇窗口实际有 5 条带说明的状态记录，5 条都已登记。建议两栏共用同一个未登记原文条件，先检查值的形状。复现 `& $py -B "$ev/gate.py" notice-real-en/-replay`。产物、DOM 和判词 [引擎](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/notice-shapes-fixed.stdout.txt>)、[浏览器](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/browser-verified.stdout.txt>)、[发布检查](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-notice-real-en.stdout.txt>)、[当前窗口盘点](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/inventory.stdout.txt>)。

**中｜字段类型与状态原文例外能放过无效值。** `tests/i18n/probe.mjs:491`、`tests/i18n/probe.mjs:495`、`tests/i18n/scan.mjs:178`、`index.html:1641`。真实形状窗口同一份副本里，PMID `42869881` 的单值 `en.study_type` 被改成字符串数组，`en.ai_note` 改成只有数字和标点，另一个 PMID `42869299` 的 `en.status_note` 与原始值同为 `null`。严格检查仍退出 0，`badFields=0`。UI 对单值字段的数组会显示空态，数字和标点也不能确认正文语种。建议按字段限制形状，先检查非空再比较状态原文，并对正文使用与引擎一致的字母判据。复现 `& $py -B "$ev/gate.py" shape-and-no-letters/-replay`。样本和原始输出 [cases.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/cases.stdout.txt>)、[gate-shape-and-no-letters.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-shape-and-no-letters.stdout.txt>)。

**中｜已登记的出版状态也会被当作可沿用原文。** `thoradar_engine.py:1898`、`tests/i18n/probe.mjs:495`、`tests/i18n/scan.mjs:105`。把一个已在英文对照表里的更正说明同时写入两栏，模拟漏掉已登记译文。严格探针 178 幕零命中、`badFields=0`、退出 0。现实现只比较原文相等，跳过了“未登记”的前提。建议让普查能区分已知词条与原文保留状态，已登记词条检查其应有的英文结果。复现 `& $py -B "$ev/gate.py" known-notice-original/-replay`。样本和原始输出 [cases.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/cases.stdout.txt>)、[gate-known-notice-original.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-known-notice-original.stdout.txt>)。

### 补历史工作流

**中｜带前导零的分钟数绕过 180 分钟上限。** `.github/workflows/i18n_backfill.yml:58`、`.github/workflows/i18n_backfill.yml:61`。同一段 Bash 对 `90 × 4` 退出 1、0 轮，对 `050 × 4` 跑满 4 轮，传给引擎的十进制预算合计 200 分钟。`090 × 4` 在算术求值报错后也继续跑 4 轮，声明合计 360 分钟。实际作业上限仍为 200 分钟，长轮次可能被截断。建议在算乘积前统一按十进制归一，并让解析错误退出。复现 `& $py -B "$ev/run.py" one workflow-replay $py -B "$ev/workflow.py" replay`。原始输出 [workflow.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/workflow.stdout.txt>)。

**中｜轮末取回、推送失败会被引擎退出码盖住。** `.github/workflows/i18n_backfill.yml:54`、`.github/workflows/i18n_backfill.yml:77`、`.github/workflows/i18n_backfill.yml:88`。假远端拒收两轮提交，脚本继续耗完两轮，最终报告引擎退出 3，模拟远端仍为零提交。首次 `pull --rebase` 冲突且推送失败时，若引擎退出 0，轮次步骤照样退出 0，再到重建步骤才报错。建议逐条处理取回与推送失败，把成功保存已补译文作为续轮条件。复现同上。原始输出 [workflow.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/workflow.stdout.txt>)。

### 探针诊断

**低｜进程查询失败会被记成零残留。** `tests/i18n/probe.mjs:456`、`tests/i18n/probe.mjs:457`、`tests/i18n/probe.mjs:461`。保留真实 Chrome 启动，只阻断它的调试口，并受控让探针的 CIM 查询抛错，两次查询均打出 `PERTURBED_CIM_FAILURE`。探针仍报告 `带 profile 标记的进程：无 | 结束后残留=无`，退出 2。独立 CIM 复查为 0，残留本轮未复现。建议把查询错误与空列表分开，并在等待 DevTools 前保存本次 Chrome 的 PID，查询异常时仍有明确的清理对象。复现 `& $py -B "$ev/gate.py" timeout-query-fail/-replay` 后运行 `& "$ev/pid-check.ps1" timeout-query-fail-replay`。原始输出 [探针](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-timeout-query-fail.stdout.txt>)、[独立复查](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/timeout-query-fail-pids.stdout.txt>)。

### 上轮改动复测

运行命令均从产品工作树根目录发起。下文 `$py` 指向 `E:/Python/python.exe`，`$ev` 指向本轮证据目录。探针可用 `病例名/-replay` 写出新文件。原始日志首行保留实际命令。夹具生成器要求其输出位于 Node 所认的临时根下，运行器为这一条把 `TEMP` 指向 `$ev`。首个尝试被目录检查拒绝，改用同一授权目录后的夹具生成记录是 `fixtures-rerun.stdout.txt`。

~~~powershell
$py = 'E:/Python/python.exe'
$ev = 'D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297'
~~~

| 自跑检查 | 结果 | 原始输出 |
| --- | --- | --- |
| 引擎 `--self-test`，再用 `-m pytest -q -p no:cacheprovider --basetemp "$ev/pytest-temp" tests` | 自测退出 0。pytest 192 过、2 败、3 个子测试过，退出 1。失败是 `test_gate_files.py::ExportReconcileTests::test_reconcile_current_zero_drift` 和 `test_pin_guard.py::PinGuardTests::test_judgment_pins_42_in_classify_py`，均报本机外部 `classify.py` 不可达。 | [self-test](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/self-test.stdout.txt>)、[pytest](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/pytest.stdout.txt>) |
| 五个 `tests/smooth/verify-*.mjs` | `verify-source --ci` 5/5、`verify-deploy` 32/32、S1 9/9、S2 24/24、S3 9/9，均退出 0。部署脚本用本机假命令模拟。 | [Source](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/verify-source.stdout.txt>)、[Deploy](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/verify-deploy.stdout.txt>)、[S1](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/verify-s1.stdout.txt>)、[S2](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/verify-s2.stdout.txt>)、[S3](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/verify-s3.stdout.txt>) |
| `node tests/ux/ux_probe.mjs --target index.html --base HEAD` | 46 过、0 败，退出 0。 | [UX](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/ux.stdout.txt>) |
| `node tests/aicls/aicls_regress.mjs --target index.html --baseline HEAD`，同法执行 PoolUp | 各 39 过、1 败，只有已知 R08，均退出 1。本轮 R30 未复现。 | [AICLS](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/aicls.stdout.txt>)、[PoolUp](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/poolup.stdout.txt>) |
| `& $py -B "$ev/run.py" one guard $py -B "$ev/guard.py"`，报告所用原始运行。 | 同一份 13 项新测试，在 `106b2c7` 引擎副本上 13 败、在当前副本 13 过。将查表报错换回沿用原值，选中的测试 2 败。把未知分区报错换回沿用原值，选中的 7 项全败。试验分别在证据目录独立副本执行。 | [guard](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/guard.stdout.txt>) |
| `metadata.py` 的 15 组 CLI 哨兵及 2 组新入库哨兵 | 三字段各跑日报、月扫、两个离线入口与补历史。前四入口退出 1，原样保留首页、窗口档、日档和简报。补历史每组退出 3，记下 PMID、字段、取值及 0 次调用，同批另一篇仍译完。日报和月扫的运行簿如检查点、健康记录、状态库、拒件日志及译文边车可能发生本地写入。两个离线入口无写入。新入库一篇坏评分来源也拦住日产物和月扫产物。 | [metadata](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/metadata.stdout.txt>) |
| 分区、副标复合输入 | `JCR Q3 · 2区` 得到 `JCR Q3 · CAS Zone 2`。197 本名册可拼出的 11 种标签全部可译。一段已登记一段未知与只含分隔符均拒绝。空串在直接翻译函数中报未知，字段物化时按缺席处理。副标第二元素未知照样拒绝，记录上其他已登记项照常识别。 | [metadata](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/metadata.stdout.txt>) |
| 上轮引擎额外哨兵，`engine.py` 的 `all-429`、`wrong-lang`、`cap`、`unpaused2`、`resume`、`partial`、`partial-mesh` 与 `nightly-retry.py` | 假 429 和整段错语导致当批全部失败时退出 1。51 篇待补触发日常上限。状态恢复时两个离线入口拒绝缺的解读译文，补齐后重建通过。短预算先保存 1 篇后退出 3，续跑补完 6 篇后退出 0。两篇新文仅一篇译齐时，日报和月扫均只发已齐篇。日报、月扫的 5 分钟重试分支各重放四组退出码。 | [429](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/engine-all-429.stdout.txt>)、[错语](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/engine-wrong-lang.stdout.txt>)、[上限](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/engine-cap.stdout.txt>)、[状态恢复](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/engine-unpaused2.stdout.txt>)、[续跑](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/engine-resume.stdout.txt>)、[部分失败日报](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/engine-partial.stdout.txt>)、[部分失败月扫](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/engine-partial-mesh.stdout.txt>)、[重试](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/nightly-retry.stdout.txt>) |
| 假模型真实形状重建与干净探针 | 冷日档补齐 1,956 篇、首页 12 篇，补历史和重建都退出 0。严格探针 178 幕、命中 0、缺译 0、坏字段 0、退出 0。140 篇纯拉丁的中文分区标签正常通过。 | [构建](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/engine-corpus.stdout.txt>)、[窗口盘点](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/inventory.stdout.txt>)、[严格检查](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-clean.stdout.txt>) |

### 发布语言检查对照

命令格式 `& $py -B "$ev/gate.py" <用例>`，实际为各用例启动原版 `tests/i18n/probe.mjs`。四个页面改坏件是原报告的变异方法重建的副本。真实形状档案从当前日档和状态库用假模型重建。五个坏字段哨兵的 PMID 都在首页和浏览器历史抽样之外，取样清单及改动记录见 [cases.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/cases.stdout.txt>)。

| 用例 | 退出 | 原始输出摘录或结果 |
| --- | ---: | --- |
| `base` 旧页 | 1 | 235 条中文界面问题、296 条英文界面问题。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-base.stdout.txt>) |
| `candidate` 候选 | 0 | 196 幕，命中、缺译和坏字段都为 0。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-candidate.stdout.txt>) |
| `hardcoded` 标签写死英文 | 1 | 中文界面命中 14。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-hardcoded.stdout.txt>) |
| `stale-topic` 主题面板切换后不重绘 | 1 | 中英文共 32 命中。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-stale-topic.stdout.txt>) |
| `missing-record` 去掉一篇完整 `i18n` | 1 | 缺译 1、`missingFailed=true`。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-missing-record.stdout.txt>) |
| `paused-reading` 暂停文献在阅读卡露出解读 | 1 | 8 命中。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-paused-reading.stdout.txt>) |
| `english-in-zh` 候选中文版摘要写成英文 | 1 | `BADFIELD 88000101 zh.abstract`。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-english-in-zh.stdout.txt>) |
| `official-strict` 正式页严格模式 | 1 | 1,956 篇缺译、`missingFailed=true`。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-official-strict.stdout.txt>) |
| `official-transition` 正式页过渡开关 | 0 | 同样 1,956 篇缺译，`missingFailed=false`，0 命中。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-official-transition.stdout.txt>) |
| `missing-key` 普查缺必填键 | 1 | `BADFIELD 42869299 zh.abstract missing`。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-missing-key.stdout.txt>) |
| `wrong-language` 普查整段错语 | 1 | `BADFIELD 42866190 zh.abstract`。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-wrong-language.stdout.txt>) |
| `null-field` 普查 `null` | 1 | `BADFIELD 42869881 en.ai_note`。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-null-field.stdout.txt>) |
| `empty-field` 普查空串 | 1 | `BADFIELD 42865638 zh.title`，另加同 PMID 的 `zh.title missing`。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-empty-field.stdout.txt>) |
| `array-empty` 普查数组中的空串 | 1 | `BADFIELD 42918785 en.jsub`。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-array-empty.stdout.txt>) |
| `mixed-prose` 中英科研混排 | 0 | 178 幕零命中、零坏字段。 中英各用一条非浏览样本和一条首页样本，中文含 EGFR、ALK、NSCLC 及 42%，英文含一个汉字与全角括号。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-mixed-prose.stdout.txt>) |
| `v1-unsampled` 上轮两个原 PMID 对照 | 1 | 逐一输出这两个 PMID 的 `BADFIELD`。 `43105567` 缺中文摘要、`43105581` 整段摘要是英文。 [输入](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/v1-unsampled-fixed.stdout.txt>)、[日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-v1-unsampled.stdout.txt>) |
| `notice-wrong` 英文说明用另一句中文 | 1 | `BADFIELD 42869299 en.status_note`。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-notice-wrong.stdout.txt>) |
| `notice-real-zh` 原文中文 | 0 | 已登记档位的真形状夹具，163 幕，零命中、零坏字段。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-notice-real-zh.stdout.txt>) |
| `notice-real-en` 原文英文 | 1 | 163 幕零命中，惟一坏字段 `93006099 zh.status_note`。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-notice-real-en.stdout.txt>) |
| `notice-real-outside` 把同一句放到提示条外 | 1 | 惟一命中 `FAIL en other-language #independent-notice-outside`，坏字段 0。 [日志](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-notice-real-outside.stdout.txt>) |
| `missing-chrome` 指向不存在的可执行文件 | 2 | `HARNESS ... DevTools 端口 20s 未起`，报告成功落盘，`PROFILE_MATCH_AFTER=0`。 [探针](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-missing-chrome.stdout.txt>)、[独立复查](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/missing-chrome-pids.stdout.txt>) |
| `timeout/-boundless` Chrome 启动但请求的调试口未起 | 2 | 探针识别 11 个带本次 profile 标记的 PID，逐一结束，复查残留 0。独立检查发现一个 PID 已被其他进程复用，其 profile 不匹配。 [探针](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-timeout-boundless.stdout.txt>)、[独立复查](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/timeout-boundless-pids.stdout.txt>) |
| `timeout-query-fail` 调试口与进程查询同时故障 | 2 | 查询报错被记录为零进程。独立查验结束后为 0，残留未复现。 [探针](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-timeout-query-fail.stdout.txt>)、[独立复查](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/timeout-query-fail-pids.stdout.txt>) |

首版出版状态夹具缺档位，在队列选中场景报错。用真实日档的 B 档记录重建后再对照中文原文、英文原文及提示条外同句。首版 Chrome 故障注入也曾因 Windows 的 `--import` 路径格式停在 Node 加载器，改用文件 URI 后复跑。上表引用两项复跑判词。

独立浏览器以重建全窗抽 24 篇，首页和历史各 12 篇。中英文合计 432 项 DOM 对照，无差异、无页面异常。受损 `42869881` 在英文详情的研究类型显示 `—`，未生成作者结论和解读。`42865638` 的英文详情显示中文题名，摘要为空。两组出版状态原文在切换语言后都可见，标题随语言切换。 [独立抽查](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/browser-verified.stdout.txt>)。

### 工作流对照

`& $py -B "$ev/run.py" one workflow-replay $py -B "$ev/workflow.py" replay` 提取两个原始 `run: |` 块，调用本机 Git Bash。假 `python3` 发真实形状的引擎日志，假 `git` 用文件保留每轮本地提交和模拟远端状态，重建仅在轮次步骤退出 0 时执行。逐轮的 `SIM push` 和 `ROUNDS_EXIT` 是证据。日志路径 [workflow.stdout.txt](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/workflow.stdout.txt>)。

| 输入或故障 | 轮次步骤退出 | 模拟远端提交（轮后 → 重建后） | 重建 |
| --- | ---: | --- | --- |
| 同一 PMID 新增字段，`3` 且有进展，限两轮 | 3 | 轮 1 有 1 笔，轮 2 有 2 笔 | 跳过 |
| `3`、补齐 0 篇 | 4 | 第 1 轮有 1 笔模拟边车变更，未续轮 | 跳过 |
| `0`，译文库文件缺席 | 0 | 0 → 1，最后一笔仅来自假重建 | 执行成功 |
| `90 × 4` | 1 | 0，假引擎调用 0 次 | 跳过 |
| `050 × 4` 和 `090 × 4` | 各 3 | 各 4 笔，四轮都启动 | 跳过 |
| `tee` 无法创建日志，假引擎退出 `3` 且实际有进展 | 4 | 1，原始日志注释保留引擎 `3`，因无法判进展停一轮 | 跳过 |
| `tee` 无法创建日志，假引擎退出 `0` | 0 | 1 → 2 | 执行成功 |
| 假引擎退出 `1`／`4` | 同为原码 | 各 1 笔模拟边车变更 | 跳过 |
| 引擎退出 `0`、生成译文库 | 0 | 1 → 2 | 执行成功 |
| 有进展但推送两次均被拒 | 3 | 0 | 跳过 |
| 首轮推送被拒，假引擎退出 `0` | 0 | 0 → 2，重建后的第二次推送成功 | 执行成功 |
| 首轮取回和推送均失败，假引擎退出 `0` | 0 | 0 | 重建前取回失败，重建步骤退出 1 |

日报与补历史同用 `thoradar-daily`，日报为 `cancel-in-progress: true`，补历史为 `false`。依据 GitHub 文档，同一仓库的同组最多一个运行中作业。补历史入队时会等待正在运行的日报，日报入队能取消正在运行的补历史。默认只有一个等待槽，新排入的作业可以取代同组已等待的作业，所以手工补历史也可能挤掉正在等待的日报。已取消补历史只保有此前成功推送的轮次。月扫仍使用 `thoradar-mesh`，并发组没有覆盖这个热文件写入者。实际调度和取消未复现。最便宜的办法是当前人工补历史避开日报和月扫，随后评估把第三个写入者接入同一组。依据 [工作流行号](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/callers.stdout.txt>)、[GitHub Actions 并发文档](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency)。

### 上轮 12 条处置核对

| # | 上轮发现 | 判断 | 独立核对与最低成本处置 |
| --- | --- | --- | --- |
| 1 | 未登记查表词沿用原文 | 不同意整体结案 | 分区、副标、来源确实修复，见 15 组入口和守卫失效对照。同意保留未登记的出版状态原文，当前英文原文会被中文版普查拦下，已登记词的误用也会通过。一起补齐两栏的原文例外条件。 [引擎](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/metadata.stdout.txt>)、[已登记词对照](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-known-notice-original.stdout.txt>) |
| 2 | 其他拉丁语种被当成英语 | 同意按质量边界留后 | 假西语解读能经引擎补译和重建，JS 对西语英文、含汉字的日语中文均判过。当晚继续用粗判据区分整段中英对调，历史补齐后用离线语言识别复核长句，缩写和专名独立看。 [引擎](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/engine-latin.stdout.txt>)、[JS](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/prose.stdout.txt>) |
| 3 | 未抽样文献缺键或错语 | 不同意已完全修复 | 中文必填键和已存在错语字段得到验证。英文缺键、顶层英文题名和摘要、首页覆盖的档案副本仍漏过。第一节列出逐项复现。 [案例生成](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/cases.stdout.txt>)、[漏检](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-optional-delete.stdout.txt>) |
| 4 | 直接调用构建函数可写出无译文窗口 | 同意留后 | `engine.py direct` 仍可写出 1 条无 `i18n` 的记录。仓内静态检索找出三处测试调用，包括根目录 `test_grok_fix1_1108.py`，两个生产 CLI 仍走门禁。可在有授权改兼容测试时收窄接口。 [执行](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/engine-direct.stdout.txt>)、[调用](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/callers.stdout.txt>) |
| 5 | 缺 `publish_state` 时解读判据分歧 | 同意留后 | 一篇合成旧文经引擎物化后保留原解读字段，两种语言均未物化解读。真实窗口 56 条缺状态、0 条带解读。原状态缺席的统一默认值留给页面和引擎一起处理。 [引擎](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/engine-legacy.stdout.txt>)、[盘点](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/inventory.stdout.txt>) |
| 6 | 服务端回写七字符凭证 | 不同意按长度推断安全 | 原因可理解，服务端确有可能用极短占位，但浏览器提交当前输入时，响应回显是否为同一个值可以确定。把当前请求已发送值的替换限制在报错位置，保留其他原文。 [浏览器](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/browser-verified.stdout.txt>) |
| 7 | 同一 PMID 新译字段被判零进展 | 同意 | 引擎实测边车篇数 1→1 且增加解读字段。模拟工作流读到补齐篇数 1，连续两轮分别写入模拟远端。 [引擎](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/engine-unpaused2.stdout.txt>)、[工作流](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/workflow.stdout.txt>) |
| 8 | 日报和补历史并发写入 | 同意限于日报与补历史 | 相同并发组解决同时运行。默认待运行槽仍可被下一次排队取代，月扫另用一组。实际 GitHub 并发未复现。 [代码](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/callers.stdout.txt>)、[GitHub 文档](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency) |
| 9 | 总轮次超预算、发布探针无单步时限 | 不同意预算完全修复，同意暂缓单步限时 | `90 × 4` 被拒，`090 × 4` 仍跑四轮。干净窗口探针本机约 43 秒，任务总限 25 分钟，发布机数据未复现。补十进制验参，依据发布机耗时再定单步限时。 [工作流](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/workflow.stdout.txt>)、[探针](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-clean.stdout.txt>) |
| 10 | Chrome 启动超时残留 | 同意常规超时修复 | 缺 Chrome 和 Chrome 已启动但调试口未起均退出 2、报告落盘。后者清除 11 个标记 PID，独立复查 0。进程查询失败时日志仍会把查询错误记成 0，残留未复现。 [真实超时](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-timeout-boundless.stdout.txt>)、[进程复查](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/timeout-boundless-pids.stdout.txt>)、[查询失败](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/gate-timeout-query-fail.stdout.txt>) |
| 11 | AICLS 同版本加载时序造成 R30 差分 | 同意留后 | 以自身为基准的本轮手工回归 R30 两侧通过，旧错本轮未复现。固定等待仍在，最便宜的后续做法是重载后等待窗口请求与渲染确认再截取。 [AICLS](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/aicls.stdout.txt>) |
| 12 | 首轮译文库尚未生成，`git add` 报错 | 同意 | 假引擎出 0、没有边车，原轮次脚本退出 0，进入重建。其他 Git 故障须与文件缺席分别处理。 [工作流](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/workflow.stdout.txt>) |

## 改动清单

新增本报告 `docs/tasks/T1130-I18N/v2-int-report.md`。复现器、输入副本、浏览器结果、模拟远端和原始输出位于 [指定证据子目录](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297>)。收尾 `git diff --exit-code` 返回 0，`git status` 只列本报告。整个证据子目录的 Chrome profile 独立复查为 0。 [工作树](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/finish.stdout.txt>)、[进程复查](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/final-browser-pids.stdout.txt>)。

## 地图影响

对应 `T1130-I18N` 的 N4 第二轮独立复核。核对范围含引擎、窗口档、首页、订阅、三个数据写入工作流和部署门禁。`source.stdout.txt` 的 Git 对象证实 `index.html`、`tools/subscribe_build.py`、`tests/test_subscribe_payload.py` 与 `106b2c7` 同一内容，`api/v1` 和 `feed.xml` 同批差异为零。N4 仍有第一节列出的红项，影响 N5 的发布验收与 N8 的正式发布判断。 [范围与哈希](<D:/claude-tmp/T1130-I18N-BUILD/v2-evidence/rev-5dbc297/source.stdout.txt>)。

## 遗留风险

- 假模型覆盖错误、限流、语言判据和续跑。真实端点吞吐、包月限流、实际译文语种与翻译质量未复现。西语和含汉字日语的误判是已知边界。
- GitHub 实际排队、取消、远端 rebase、Windows 发布机和 OSS/CDN 更新未复现。本机 `verify-deploy` 只验证模拟部署对照。线上应核同一版本首页、窗口和旧客户端缓存。
- 浏览器逐字段核对覆盖所列样本。所有分辨率、浏览器扩展和读者原有本地状态尚待专项核对。
- 该工作树检出的正式页来自补历史前。正式门禁和本地合成绿灯的证据分别见语言检查表。
