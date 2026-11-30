# T1130-I18N-B2 施工证据

本页记录首轮候选的历史输出。返工后的提交、回归和源码门禁见 [b2r-evidence.md](./b2r-evidence.md)。

运行于 2026-11-30，基线为 `1285d91`。测试使用系统临时目录中的文件复制件。候选引擎与测试文件的 SHA256 分别为 `300839511f7092052237b9290bebf464b64233bc1fc90cd1055ffd9508627137` 和 `4ae70f1efe2d91f7a8661b723ea07aa92b62465b12083308b24ffaf5661f1e12`，复制后校验一致。

```powershell
$runRoot = Join-Path ([System.IO.Path]::GetTempPath()) 'thoradar-t1130-i18n-b2-verify'
Set-Location -LiteralPath (Join-Path $runRoot 'snapshot')
```

## 引擎自测

```powershell
$env:PYTHONUTF8 = '1'
E:/Python/python.exe thoradar_engine.py --self-test
```

```text
[10:26:09] === 胸科雷达引擎自测 ===
[10:26:09] [PASS] 1/9 期刊五重索引(tier_new 双读): NEJM=S JTCVS=B
[10:26:09] [PASS] 2/9 ESearch 参数: datetype=crdt + reldate
[10:26:09] [PASS] 3/9 数值核验器: 真值放行 数值+语境锚命中 / 幻觉拦截 ['88.9%']
[10:26:09] [PASS] 4/9 注入标记约定成立
[10:26:09] [PASS] 5/9 出版状态解析：retracted/notice/ok 三态
[10:26:09] [PASS] 6/9 失败降级：核验异常/撤稿 → 仅题录+链接，解读暂停
[10:26:09] [PASS] 7/9 语义核验（规则版）：真 tuple 放行 / 人群偷换·指标错配拦截 / fail-closed 降级
[10:26:09] [PASS] 8/9 规则精选：S 级 RCT 入选·个案不凑数·理由落到具体问题·pulm 路由不吞核心类
[10:26:09] [PASS] 9/9 北京日期标签：UTC 午夜不翻日·北京午夜翻日·简报标签全域同语义
[10:26:09] === 自测全部通过 ===
EXIT 0
```

## Python 测试目录

```powershell
$env:PYTHONUTF8 = '1'
E:/Python/python.exe -X utf8 -B -m pytest -q -p no:cacheprovider tests --basetemp (Join-Path $runRoot 'final-suite')
```

```text
...................................................F.................... [ 45%]
...............................F........................................ [ 91%]
.............                                                            [100%]
================================== FAILURES ===================================
___________ ExportReconcileTests.test_reconcile_current_zero_drift ____________

self = <test_gate_files.ExportReconcileTests testMethod=test_reconcile_current_zero_drift>

    def test_reconcile_current_zero_drift(self):
        r = run_cli(TOOLS / "pin_reconcile.py", "--no-snapshot")
>       self.assertEqual(r.returncode, 0, f"现册对拍应零漂移：{r.stdout[-600:]}")
E       AssertionError: 1 != 0 : 现册对拍应零漂移：[FAIL] 书码对拍失配 1 条——fail-closed 保旧册停更（意志书四.6）：
E         ✗ 硬数字: 席定钉正本不可达 D:\workbench\thoradar-journal-class\classify.py——书码对拍失眼即停（四.6）

tests\test_gate_files.py:148: AssertionError
_____________ PinGuardTests.test_judgment_pins_42_in_classify_py ______________

self = <test_pin_guard.PinGuardTests testMethod=test_judgment_pins_42_in_classify_py>

    def test_judgment_pins_42_in_classify_py(self):
        """席定钉 42 条（意志书二.4）：AST 复算 classify.py JUDGMENT_PINS，fail-closed。"""
        if not CLASSIFY_PY.exists():
>           self.fail(f"席定钉正本不可达：{CLASSIFY_PY} 不存在——书码对拍失眼即停（四.6 fail-closed）")
E           AssertionError: 席定钉正本不可达：D:\workbench\thoradar-journal-class\classify.py 不存在——书码对拍失眼即停（四.6 fail-closed）

tests\test_pin_guard.py:123: AssertionError
=========================== short test summary info ===========================
FAILED tests/test_gate_files.py::ExportReconcileTests::test_reconcile_current_zero_drift
FAILED tests/test_pin_guard.py::PinGuardTests::test_judgment_pins_42_in_classify_py
2 failed, 155 passed in 28.08s
EXIT 1
```

## 根目录离线回归

```powershell
$env:PYTHONUTF8 = '1'
E:/Python/python.exe -X utf8 -B -m pytest -q -p no:cacheprovider test_dualsource_integration.py test_dualsource.py test_epmc_adapter.py test_grok_fix1_1108.py test_thoradar_dualsource.py -k 'not test_open_breaker_routes_full_epmc_even_with_pmids' --basetemp (Join-Path $runRoot 'final-roots')
```

```text
...................................................................... [ 86%]
...........                                                              [100%]
81 passed, 1 deselected, 2 subtests passed in 1.26s
EXIT 0
```

## 真实日档复制件

```powershell
E:/Python/python.exe -X utf8 -B -m pytest -s -q -p no:cacheprovider tests/test_paper_i18n.py::test_real_daily_archive_copy_backfills_all_and_preserves_original_bytes --basetemp (Join-Path $runRoot 'real-data')
```

```text
[10:26:30] 文献翻译调用 1944 次，累计 0.88 秒，最长 0.01 秒
[10:26:30] 补历史：本轮补齐 1944 篇，剩余 0 篇，失败 0 篇
[10:26:31] 滚动窗档案：1944 篇去重 → 近 90 天 1944 篇 → radar_latest.json
REAL ARCHIVES 45; ANCHOR 2026-11-29; BILINGUAL 1944; HOME 39; ZONES 14; FULL CORRECTIONS ['42857111', '42900736', '42907568']; SOURCE SHA256 UNCHANGED 45/45
.
1 passed in 21.87s
EXIT 0
```

## 变异测试

每次只改系统临时目录里的一处引擎代码。用 `shutil.copy2(backup, candidate)` 从备份恢复，并逐次比较字节。四个发布入口分别报红。重试、两种协议的截断信号、语言、出版状态、两个去重账、时限、原子替换和日志均有独立失败断言。

在临时副本用以下命令执行逐条检查。`$selector` 对应下方原始输出的 `selector`。

```powershell
E:/Python/python.exe -X utf8 -B -m pytest -q -p no:cacheprovider tests/test_paper_i18n.py -k $selector --basetemp (Join-Path $runRoot "mut-$name")
```

```text
MUTATION publication: exit 1; selector each_publication_entry_refuses
FAILED tests/test_paper_i18n.py::test_each_publication_entry_refuses_partial_window_and_keeps_both_files[args0]
FAILED tests/test_paper_i18n.py::test_each_publication_entry_refuses_partial_window_and_keeps_both_files[args1]
FAILED tests/test_paper_i18n.py::test_each_publication_entry_refuses_partial_window_and_keeps_both_files[args2]
FAILED tests/test_paper_i18n.py::test_each_publication_entry_refuses_partial_window_and_keeps_both_files[args3]
4 failed, 24 deselected in 0.48s
MUTATION pmid: exit 1; selector three_failures_stay_out
FAILED tests/test_paper_i18n.py::test_three_failures_stay_out_of_outputs_and_both_ledgers_then_retry
1 failed, 27 deselected in 0.35s
MUTATION doi: exit 1; selector three_failures_stay_out
FAILED tests/test_paper_i18n.py::test_three_failures_stay_out_of_outputs_and_both_ledgers_then_retry
1 failed, 27 deselected in 0.35s
MUTATION status: exit 1; selector live_overlay_pauses or later_overlay_hides
FAILED tests/test_paper_i18n.py::test_live_overlay_pauses_a_full_paper_before_translation[embedded0]
FAILED tests/test_paper_i18n.py::test_live_overlay_pauses_a_full_paper_before_translation[embedded1]
FAILED tests/test_paper_i18n.py::test_later_overlay_hides_already_cached_interpretation_offline
3 failed, 25 deselected in 0.58s
MUTATION retry: exit 1; selector bad_first_output_retries
FAILED tests/test_paper_i18n.py::test_bad_first_output_retries_and_publishes
1 failed, 27 deselected in 0.29s
MUTATION openai-stop: exit 1; selector provider_length_stop
FAILED tests/test_paper_i18n.py::test_provider_length_stop_rejected_even_when_json_parses[openai]
1 failed, 1 passed, 26 deselected in 0.26s
MUTATION anthropic-stop: exit 1; selector provider_length_stop
FAILED tests/test_paper_i18n.py::test_provider_length_stop_rejected_even_when_json_parses[anthropic]
1 failed, 1 passed, 26 deselected in 0.25s
MUTATION language: exit 1; selector english_response_with_only_han
FAILED tests/test_paper_i18n.py::test_english_response_with_only_han_is_retried
1 failed, 27 deselected in 0.25s
MUTATION deadline: exit 1; selector backfill_deadline_persists
FAILED tests/test_paper_i18n.py::test_backfill_deadline_persists_progress_and_next_run_starts_with_remaining
1 failed, 27 deselected in 5.30s
MUTATION atomic-save: exit 1; selector interrupted_atomic_save
FAILED tests/test_paper_i18n.py::test_interrupted_atomic_save_keeps_last_valid_sidecar
1 failed, 27 deselected in 0.27s
MUTATION redaction: exit 1; selector endpoint_outage_keeps
FAILED tests/test_paper_i18n.py::test_endpoint_outage_keeps_current_home_and_never_logs_exception_content
1 failed, 27 deselected in 0.30s
MUTATIONS 11/11 RED; RESTORED SHA256 300839511f7092052237b9290bebf464b64233bc1fc90cd1055ffd9508627137
EXIT 0
```

| 变异 | 改动 |
| --- | --- |
| publication | 跳过发布前对缺译篇数的拒绝 |
| pmid | 删除 `seen_set.difference_update(failed_pmids)` |
| doi | 删除 DOI 记账的 `nd not in failed_dois` |
| status | 仅按 `publish_state` 决定是否显示解读 |
| retry | 将翻译循环缩成一次 |
| openai-stop | 跳过 OpenAI 兼容的 `finish_reason` |
| anthropic-stop | 跳过 Anthropic 的 `stop_reason` |
| language | 跳过翻译结果的语言检查 |
| deadline | 等待请求结果时移除期限 |
| atomic-save | 直接写目标文件替代 `os.replace` |
| redaction | 将接口异常正文写入失败原因 |

## 本地提交与源码门禁

```powershell
git add -- thoradar_engine.py docs/tasks/T1130-I18N/b2-notes.md
git commit -m 'Add bilingual paper processing and guarded publication'
```

```text
x [gate-router] 仓根 .githooks-mode 缺失或不可读（mode=[unknown]；须 full 或 lite）——fail-closed 拦下。
  接线法：仓根写 .githooks-mode（内容一行 full 或 lite）；档位规则＝系统仓 full、课题 lite（T1005-GATEAUTO）。
```

`git commit` 退出 1。实际工作树仍为 `1285d91`，故任务指定的干净工作树条件未达到。`node tests/smooth/verify-source.mjs <临时目录>/source.json --ci` 未运行。

五件交付物全部暂存后，`git commit -m 'Implement and verify bilingual paper publication'` 再次得到同一钩子错误。暂存范围的原始输出如下。

```text
A	docs/tasks/T1130-I18N/b2-evidence.md
A	docs/tasks/T1130-I18N/b2-notes.md
A	docs/tasks/T1130-I18N/b2-report.md
A	tests/test_paper_i18n.py
M	thoradar_engine.py
PROTECTED DIFF EXIT 0
COMMIT EXIT 1
```

## 写域与旧函数

```powershell
git diff --check HEAD
git diff --exit-code 1285d91 -- .github index.html sw.js data 架构.md README.md
```

```text
PROTECTED DIFF EXIT 0
HOOK MODE EXISTS False
1285d91
```

用 Python AST 逐项提取 `git show 1285d91:thoradar_engine.py` 与当前文件中的源码并比较，原始输出如下。

```text
IDENTICAL run_self_test SHA256 a1c2231b00790023d0b7169838272d955f9d3f13363f87b138b353d09a665e62
IDENTICAL run_regression SHA256 b4e4b50577747984eac478508f4f75a65a2d473fee990f07ce854fba8ebfce5b
IDENTICAL heuristic_score SHA256 489778a2346e88f18c6a2e810fb43e27e374f4da3e415b82f3eea0c28fcfa201
IDENTICAL render_briefing_md SHA256 07f641f2d995b8261246ce5b27bbde11ece85441ad9787e2c24789f8947c8b7a
IDENTICAL SCORE_SYSTEM SHA256 7876e7c21d72e12c881563d3b848c0f997029996db7a118ae71a544e7cad3130
```

## 关键位置

| 功能 | 最后保存后复查的位置 |
| --- | --- |
| 两种协议的结束信号 | `thoradar_engine.py:1024` |
| 研究类型、分区、评分和出版说明查表 | `thoradar_engine.py:1737`、`:1742`、`:1758`、`:1760` |
| 原子保存及译文按原文匹配 | `thoradar_engine.py:1859`、`:1875` |
| 逐篇翻译、时限与重试 | `thoradar_engine.py:1953` |
| 出版状态覆盖与两个网站输出的前置检查 | `thoradar_engine.py:2199`、`:2349` |
| 离线重生成、补历史、命令解析 | `thoradar_engine.py:2380`、`:2398`、`:2456` |
| 四线程接续翻译与两个去重账 | `thoradar_engine.py:2784`、`:2865`、`:2872` |
| 四入口缺译对照、超时续跑、半写恢复和真实日档验证 | `tests/test_paper_i18n.py:419`、`:440`、`:568`、`:611` |
