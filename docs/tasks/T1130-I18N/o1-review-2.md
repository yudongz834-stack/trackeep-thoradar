## N7a 独立复核回报（复核席·只读）——第二轮：复核修正 `d5acad5`＋`4c0cfce`

首行：卡点无。修正复核完毕：六条发现全部已解，另报 4 条新发现（1 条 low 级行为备注、2 条测试盲区、1 条抖动风险），没有 high/medium。工作树与所有 git 状态只读；未跑浏览器检查；未跑补历史工作流（含 git 的沙箱演练不在本席权限内），工作流只读代码并用现成日志文本单独验了两处 `sed`。临时件仍在 `D:/claude-tmp/T1130-I18N-BUILD/review-followup/`（`new2/`＝4c0cfce 的 `git archive` 导出，`new2/m2-*`＝本席自建变异体，`probes/`、`out/`）。

### 一、六条发现的复核结论

**1. 到点丢字段 —— 已解。** `translate` 第 2093–2097、2135–2136 行新增 `progress` 字典随收随写；`translate_historical_papers` 第 2550–2551 行每篇随任务各带一个字典，第 2561–2564 行在 `TranslationDeadline` 时以 `settled=False` 存下并 `save()`。
- 复现：`probes/probe_deadline2.py`（8 篇、deadline 1 s、第 2 次调用挂 1.5 s）：`stored papers: 4 | stored fields per paper: {'1': ['en.ai_note','en.study_type','zh.abstract'], …}`，4 篇在途各存 3 字段，`next round asks for … {'1': ['zh.authors_conclusion'], …}`，未提交的 5–8 篇仍问 4 键，`failure records: {}`。
- 四工＋期限专项：`probes/probe_cut.py`（60 篇，每篇第 2 次调用都拖过本轮，三轮 0.25/0.45/0.7 s）：到点被切的文献每个恰好存 3 字段、存值与客户端所返逐字相同、晚归的回复一条也没再存、无重复存、下一轮只问 `zh.authors_conclusion`。
- 变异体 `m2-04`（不写 progress）、`m2-05`（到点不存）、`m2-06`（到点存成 settled）各被 `test_backfill_deadline_keeps_the_fields_a_paper_gained_before_the_round_ended` 抓红（`out/mutants2-a.log`）。
- 备注（设计如此，测试也这样断言）：被切的那一轮不扩也不抹失败记录，所以「累计翻译调用 N 次」不计这一轮实际打过的调用（每篇最多 2 次）。

**2. 「补齐 0 篇」被当成没进展 —— 已解。** 引擎第 2590 行在 `prune` 与 blocked 记账之后取 `fields_before`，第 2607–2610 行在末行追加 `，新存译文 N 条`（旧子串原样保留）；工作流第 92–96 行多读一个数、第 107–109 行改为两数皆 0 才停轮。
- 走真实入口的探针 `probes/test_stored_count.py`（6 passed）：部分进展一轮 → `…失败 1 篇，新存译文 3 条`；整篇补齐＋blocked → `…失败 0 篇（其中 1 篇有字段没登记英文说法，补上对照表后才会再翻），新存译文 4 条`；库里有旧文献被 `prune` 清掉 → 不为负（2 条）；轮子一开始就到点 → `新存译文 0 条`、零次调用、不写库文件；到点前存下的字段 → 计入 3 条。
- 工作流两处 `sed`（`C:/PROGRA~1/Git/usr/bin/bash.exe out/wf/read.sh`，喂 6 份现成日志，不碰 git；`out/probe-wf-sed.log`）：汇总行之前的诊断行里即使含「本轮补齐 99 篇，新存译文 9 条」（模型回复摘录）也不被选中（`tail -n 1`）；旧引擎行（无新存数）→ `stored=[]` → 按 0；空日志 → 停轮并报「日志没有写出来」（原有行为）；补齐 12 存 0 → 续轮；补齐 0 存 1 → 续轮。
- 变异体 `m2-10`（不取基线）、`m2-12`（有整篇补齐就报 0）各被抓红。

**3. `::`、控制字符、不限长 —— 已解。** `excerpt`（第 2022–2025 行）先只留可打印字符与空白、折叠空白、截 60、再换 `::`；`shape()`（第 2034–2037 行）顶层键名、`complete` 的 repr、译文键名全部过 `excerpt`。
- `probes/probe_log2.py`：`complete holds :: | contains '::': False`（行内为 `complete='∶warning∶pwned'`），顶层键、译文键同样；ESC 已去；2 万字 `complete` 三行合计 1002 字符（原 60828）。
- `probes/probe_log3.py`：NUL/BEL/ESC/DEL/ZWSP/RLO/LRM/BOM/LS/PS/NEL 共 10 种字符分别放进译文键名与顶层键名（20 例）→ 日志里控制与格式字符 0 个、`::` 无、物理行恰 3；`complete` 为 3×5000 字符的列表/深嵌套字典、14 个长译文键、6 个长顶层键、3000 字首尾 → 最长一行 334 字符（有界）。
- 变异体 `m2-07`（顶层键原样）、`m2-08`（complete 原样）、`m2-03`（去可打印过滤）各被抓红；但见新发现 2、3。

**4. `settled=False` 无测试守 —— 已解。** `test_backfill_counts_on_across_rounds_while_a_paper_is_only_partly_done`（两轮各有部分进展，记录到 6 次 2 轮）与改写后的夜班测试（第二晚也存下一个字段）断言与代码一致（我逐调用推演，并通过）：补历史调用点的变异体 `m2-01` 被前者抓红，夜班调用点的变异体 `m2-14` 被后者抓红（`out/mutants2-a.log`、`out/mutants2-c.log`）；`probes/probe_two_rounds2.py` 正本 (6, 2)、变异体 (3, 1)。

**5. 日志测试看不见尾部换行 —— 已解。** 改写后的测试断言 3 次回复恰 3 个物理行、无 `\x1b`、含 `::` 的用例行内必有 `∶warning∶`，并新增换行只在末 60 字、`::` 在顶层键名及其值、`complete` 为带冒号文本、转义字符四条用例。变异体 `m2-02`（去空白折叠）5 条红，含 `raw-line-break-only-at-the-end`；`probes/probe_test_blind2.py` 对同一输入正本 3 行、变异体 6 行。

**6. 截断回复无诊断行 —— 已解。** 第 2120–2122 行在 `continue` 之前写「第 N 次回复没有完整结束，这一条作废」（在日志锁内，不嵌套锁）。`probes/probe_paths2.py`：`incomplete after partial: … requests 3 | log lines: 3`。变异体 `m2-11` 被 `test_a_reply_the_provider_cut_short_leaves_a_line_too` 抓红。

### 二、修正带来的新发现（共 4 条，无 high/medium）

**N1. [low] 「新存译文」是净增字段数：源文变了、同一键被重存的一轮不算进展，单独出现时工作流仍按「没有任何进展」停轮**
- 位置：引擎第 2607 行（存后总数 − 存前总数）；工作流第 107–109 行。
- 序列：第 1 轮存下 `zh.abstract`（源文 A）；日档重生成后摘要改成 B → 下一轮该键哈希不符被重要，模型只把它翻回来、其余仍缺 → 字段确实重存了（`source_sha256` 已是 B 的哈希），行里却是 `新存译文 0 条`，补齐也是 0 → 退出码 4。
- 复现：`probes/test_stored_count.py::test_a_field_stored_again_over_a_changed_source_is_not_counted`（通过＝行为如上）。现实里只有日档重生成才会改源文，概率很低；记为口径备注。

**N2. [low] 测试盲区：译文键名（`译文键`）没过 `excerpt` 没有测试能抓**
- 变异体 `new2/m2-09-raw-translation-keys`：`25 passed`（`out/mutants2-b.log`）。用例里 `::` 只放进顶层键名和 `complete`，`extra-key-in-translations` 那条又不看日志。代码本身正确（probe_log2 已验），只是没测。

**N3. [low] 测试盲区：`excerpt` 的 60 字上限没有测试能抓**
- 变异体 `new2/m2-13-no-excerpt-cap`：`25 passed`。没有任何用例断言日志行长度。代码本身正确（probe_log3 最长 334 字符）。

**N4. [low] 抖动风险：到点测试用墙钟上界**
- `test_backfill_deadline_keeps_the_fields_a_paper_gained_before_the_round_ended` 断言 `time.monotonic() - started < 1.3`（期限 0.6 s）。本机连跑 6 次 0.63–0.83 s（`out/flaky-deadline.log`）；仓内没有任何工作流跑 pytest（只有 `--self-test`），所以只影响本地跑测。

其余只读备注：被到点切掉的那一轮不扩失败记录（见发现 1 备注）；一条合格译文值本身允许带控制字符（只要有一个汉字）是旧规则，不是本次修正引入，不在本轮范围。

### 三、核过无误

- 4 工并发＋随机部分回复 6 轮（3 轮无期限、3 轮 4.8 s 期限）在 4c0cfce 上 `problems none`：计数、存值来源、结清文献齐全、每条留缺口回复恰一行、尝试号有序、汇总算术；`translator.calls − fake.calls` 恰为假客户端提前抛错数（期限轮再多出至多未到客户端的超时调用）：`probes/probe_stress2.py`，`out/probe-stress2.log`。
- 日志锁：`finally` 块先释放再进 `with self.lock: log(...)`，截断行同样在锁内，无嵌套；四工下无重复计数（上条）。
- `translate` 只有两个调用方（补历史带 progress、夜班不带）：`grep translator.translate(` 引擎 2551、2964 行；`新存译文` 只出现在 2610 行；`本轮补齐` 另见 3009 行（夜班「当夜就地补译旧文」，另一条命令的日志，不进补历史工作流）。
- `extra-key-in-translations` 用例在 4c0cfce 已把 `extra` 真正放进 `translations`（第一轮我用例名不副实没看出来，见 review-1.md 补记）。
- 变异体 13 个＋1 个调用点变异：12 个被抓（各 1–5 条红），`m2-09`、`m2-13` 漏网（即 N2、N3）：`out/mutants2-build.log`、`out/mutants2-a.log`、`out/mutants2-b.log`、`out/mutants2-c.log`。

### 四、测试汇总（4c0cfce）

- `cd new2 && E:/Python/python.exe -B -m pytest tests -q -p no:cacheprovider -rfE --no-header`：`2 failed, 219 passed, 3 subtests passed in 35.40s`；失败＝`tests/test_gate_files.py::ExportReconcileTests::test_reconcile_current_zero_drift`、`tests/test_pin_guard.py::PinGuardTests::test_judgment_pins_42_in_classify_py`（两条已知旧红，原因同第一轮）。
- 新测试文件放到 f081bc3 引擎（`hybrid2/`）：`19 failed, 6 passed`，6 个通过的全是 `test_a_reply_that_breaks_the_format_is_still_rejected_as_a_whole` 的参数；文件共 25 条（18＋7）。
- 自测 `--self-test`：退出码 0，`=== 自测全部通过 ===`，去时间戳后与 ac69e42 逐行相同（`out/selftest-new2.log`）。

体系摩擦：无。
