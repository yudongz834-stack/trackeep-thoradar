## N7a 独立复核回报（复核席·只读）——第一轮：ac69e42 与 4cbcd08

首行：卡点无。两个提交都复核完毕，未改任何被审文件、未跑任何改状态的 git 命令；浏览器检查未跑。临时件全在 `D:/claude-tmp/T1130-I18N-BUILD/review-followup/`（`old/`＝f081bc3、`new/`＝ac69e42 的 `git archive` 导出，`probes/` 探针脚本，`out/` 原始输出）。

### 一、发现项（共 6 条，重的在前）

**1. [medium] 补历史到点时，在途文献本轮已收的字段整篇丢失**
- 位置：`thoradar_engine.py`（ac69e42）第 2103–2104、2110–2111 行（`translate` 里 `except TranslationDeadline: raise`，`accepted` 是局部变量随异常一起丢）；第 2550–2551 行（`translate_historical_papers` 里 `except TranslationDeadline: continue`，不调 `record_success`）。
- 序列：文献第 1 次回复收下 3/4 字段（日志已写「第 1 次回复后还缺 zh.authors_conclusion」），第 2 次调用中轮次到期。结果：本篇一字不存、无失败记录、不计完成也不计失败；下一轮仍要全部 4 个键。与任务书第 5 点「未完成也存收下的字段」相抵；每个限时轮末尾都会发生在最多 4 篇（每工 1 篇）身上，而且那条「还缺…」日志会让人以为字段已留下。
- 已复现：`E:/Python/python.exe -B probes/probe_deadline.py <scratch>`（8 篇、deadline 1 s、第 2 次调用挂 1.5 s）。输出：`round took 1.01s | completed 0 | failed 0`；`stored papers: 0 | stored fields per paper: {}`；`failure records: {}`；`next round asks for (per pmid): {'1': ['en.ai_note','en.study_type','zh.abstract','zh.authors_conclusion'], …}`；`diagnostic lines: 4`；`line the workflow reads would say: 本轮补齐 0 篇，剩余 8 篇，失败 0 篇`。

**2. [medium] 「本轮补齐 N 篇」只数整篇补齐的文献；只存下部分字段的一轮会被补历史工作流判成「没有任何文献补齐」并停轮（退出码 4）**
- 位置：引擎第 2589–2591 行（`completed` 只在 `reason` 为空时加一）；`.github/workflows/i18n_backfill.yml` 第 92 行读该数、第 105–106 行 `completed <= 0` 即 `::error::第 N 轮没有任何文献补齐，不再续轮`。
- 序列：模型对某一类键系统性失败（任务书说实测失败「集中在一次要翻两个中文字段的文献」）→ 本轮每篇都存下部分字段、0 篇补齐 → 工作流停轮报错，而译文库确实长了、下一轮每篇只需 1 次调用。旧引擎下「0 篇」＝什么都没存，判得对；新引擎下这个信号不再等于「没进展」。
- 证据：仓内自己的测试 `tests/test_paper_i18n_partial.py::test_backfill_keeps_the_fields_it_got_and_the_next_round_asks_only_for_the_rest` 在存下 3 个字段后断言 `"本轮补齐 0 篇，剩余 1 篇，失败 1 篇" in out`（`pytest` 通过）；工作流逻辑只读未跑。数字本身（N/M/F）算术上没错，M 仍含部分文献。

**3. [low] `::` 仍能进入新日志行：`complete` 的 repr 与键名没过 `excerpt`**
- 位置：第 2028–2034 行 `shape()`：`complete={reply.get('complete')!r}`、`sorted(map(str, reply))[:6]`、`sorted(map(str, values))[:8]` 原样拼入；只有首尾摘录做了空白折叠与 `::→∶`。另外这三处都不限长（2 万字的 `complete` → 每条日志 2 万字，3 条共 60828 字符），且 `excerpt` 的 `split()` 不处理 `\x1b` 等控制字符（ESC 原样入日志）。
- 已复现：`probes/probe_log.py`：`complete holds :: | contains '::': True`（行内出现 `complete='::warning::pwned'`）；`top-level key holds ::` → `顶层键 ['::warning::pwned', 'complete', 'translations']`；`translations key holds ::` → `译文键 ['::warning::pwned', 'zh.abstract']`；`value has ESC … | ESC: True`。减轻因素：`log()` 加了时间戳前缀，`::` 不在行首，GitHub Actions 不会当命令；但违反任务书第 6 点的字面要求，测试只盖住了摘录部分。

**4. [low] 测试盲区：`settled=False` 这条新分支没有任何测试能守住**
- 把两处调用改成 `settled=True` 的变异体（`mut4-settled-always/`）跑三个测试文件：`82 passed`。探针 `probes/probe_two_rounds.py`：同一篇连续两轮都有部分进展时，正本失败记录 `{'attempts': 6, 'runs': 2}`，变异体 `{'attempts': 3, 'runs': 1}`（累计数被清零）。原因：夜班测试第二轮 `values` 为空（不走 `record_success`），补历史测试第二轮整篇补齐。正本行为正确（探针已验），只是没测。

**5. [low] 测试盲区：`test_a_rejected_reply_leaves_one_line_that_cannot_break_the_log` 看不见落在「结尾」摘录里的换行**
- 该测试用 `out.splitlines()` 再按 `"PMID 61：第 "` 过滤，断点之后的片段被滤掉；换行只在首 60 字时才会被「结尾「 in lines[0]」抓到。去掉空白折叠的变异体 `mut1-no-ws-normalise` 在这条用例上确实红，但换成换行只在末 60 字的回复（`probes/probe_test_blind.py`）：`physical lines in output: 6 | lines the test looks at: 3 | test assertions hold: True`。正本 `excerpt` 对首尾都折叠，无缺陷。

**6. [low] 被截断的回复（`IncompleteLLMResponse`）不留任何诊断行**
- 第 2112–2114 行 `continue` 在写日志之前。任务书第 6 点说「每个留下缺口的回复写一行」。复现 `probes/probe_paths.py`：`incomplete after partial: … requests 3 | log lines: 1`（两次截断回复无行，只有失败记录的原因「模型输出未完整结束」）。旧代码同样不留，属新增日志的覆盖缺口而非回归。

另两条只读备注：`tests/i18n/scan.mjs` 第 164 行的容忍是按形状 `粤公网安备\d+号`（任意数字），不是任务书说的「恰好这个号」；任务书列了两个提交，分支上两提交之间还有 `b0e6ee6`（只刷 `架构.md` 的统计表），未深审。

### 二、核过无误（各一行，命令前缀均为 `cd <scratch> && E:/Python/python.exe -B`）

- 逐字段收法与旧版一致：`probes/probe_reply.py` 27 个样本，旧新差异只有「少键/坏值时新收合格字段」，所有破格式样本（非 JSON、多顶层键、`complete` 为 "true"/1/null、多译文键、值是列表/对象/空/null/数字、`null`、None、空串、围栏 JSON、截断）两版结果逐字相同。
- 三个尝试后返回（收下的字段、末次原因、3）；成本熔断与接口异常返回已收字段＋原因，异常原文不入原因：`probes/probe_paths.py`（`模型接口调用失败（RuntimeError）`，原文里的假地址与假 key 未出现）。
- `max_tokens` 每次按剩余源文重算：`limits [495→4145, 4116, 4116]`（按剩余字数递减，余量 4096 不变，不会更小）。
- 空源文不会由 `paper_i18n_parts` 产生；同一字段两种语言（非拉丁非汉字源文）先收 zh 再只问 en：`probes/probe_edges.py`。
- 4 工并发＋随机部分回复，9 轮（含 3 轮短 deadline）：计数、存值来源、已结清文献齐全、每条留缺口回复恰一行、尝试号有序、汇总算术全部 `problems none`；`translator.calls − fake.calls` 恰等于假客户端提前抛错的次数，无重复计数：`probes/probe_stress.py`，输出在 `out/probe-stress.log`。
- 部分文献不发布：`prepare_bilingual_outputs` 第 2475–2477 行任一缺口即抛 `PaperI18nError`；夜班 `failed_pmids/failed_dois` 仍把它当未收录，次日重试。
- 新测试在旧引擎上：12 failed / 6 passed，6 个通过的全是 `test_a_reply_that_breaks_the_format_is_still_rejected_as_a_whole` 的参数（守旧行为，本该两边都绿）；变异体 mut1/mut2/mut3/mut5/mut6 各被 3–7 条测试抓红（`out/mutants.log`）。
- 页脚：嵌入数据块与 f081bc3 逐字节相同（65497 字节，sha256 `8c271674…3241a`）；整页只有第 172–175、831–834 行不同；base64 解出 4060 字节 PNG、62×67、8 位索引色、块为 IHDR/PLTE/tRNS/IDAT/IEND、无元数据块、CRC 全对，sha256 `d76f91ab…904266`；链接 `https://beian.mps.gov.cn/#/query/webSearch?code=44010402003973` 与文字 `粤公网安备44010402003973号` 数字一致、`target="_blank" rel="noopener"`、`<img alt="" width="16" height="17">`；页脚链接无 `data-i18n`，两种界面同显；页内无 CSP；`.beian` 类名只出现在页脚两处锚点（`.beians` 无直接文本节点）；`ux_probe.mjs` 的 `/ICP备/` 断言仍成立，其 CJK 扫描跳过含 6 位以上数字的文本；窄屏规则隐藏快捷键并放开页脚高度。命令：`probes/footer_check.py`、`probes/footer_text.py`。

### 关于 `fix-sim.py`

- 对比有一处对新引擎不利：`hard = crc32(requests.get('zh.abstract','')) % 20 == 0`，而 `crc32(b'') == 0`，所以凡是没问 `zh.abstract` 的调用一律算「难缠文献」（80% 丢键）；只有新引擎会发这种调用（旧引擎永远问全量）。实测一轮 20 s：新引擎 580 次调用里 76 次没问 zh.abstract，其中 64 次是 drop a key；旧引擎 0 次。偏差方向是压低新引擎的收益，结论方向不受影响，数字偏保守。
- 「wrong language in one key」只对 `zh.` 键是错语言，对 `en.` 键是一句英语废译文，两版都当好译文收下——两边一样，但有效占比低于设定。
- 模拟只按 `exit != 3` 停轮，没模工作流的 `completed <= 0 → exit 4`（见发现 2）；我跑的 3 轮里两边 N 都大于 0，未触发。
- 读法（本轮补齐 N＝整篇补齐数、带字段的失败记录＝部分进展数）没有读错。数字不作预测：我的重跑（25 s×3 轮，`out/sim-rv-old.log`、`out/sim-rv-new.log`）旧 462/421/374、新 528/509/444 篇补齐，只说明在假定份额下的方向。

### 三、测试汇总（`cd <export> && E:/Python/python.exe -B -m pytest tests -q -p no:cacheprovider -rfE --no-header`）

- ac69e42：`2 failed, 212 passed, 3 subtests passed in 35.22s`；失败＝`tests/test_gate_files.py::ExportReconcileTests::test_reconcile_current_zero_drift`、`tests/test_pin_guard.py::PinGuardTests::test_judgment_pins_42_in_classify_py`（均为 `D:\workbench\thoradar-journal-class\classify.py` 不在本机，已知旧红）。
- f081bc3：`2 failed, 194 passed, 3 subtests passed in 34.56s`；失败同上两条。差 18 条＝新文件 `test_paper_i18n_partial.py` 的 18 条，其余逐条同名同结果。
- 新测试文件放到旧引擎（`hybrid/`）：`12 failed, 6 passed`。
- 自测 `--self-test`：两版退出码 0，`=== 自测全部通过 ===` 9/9 PASS，去时间戳后日志逐行相同（`out/selftest-old.log`、`out/selftest-new.log`）。

体系摩擦：任务书写两个提交，分支实际三个（中间 `b0e6ee6` 只刷架构图计数），任务书与盘上略有出入，不影响本次结论。

（补记，第二轮复核时发现：第一轮漏看了 ac69e42 测试文件里 `extra-key-in-translations` 这条参数其实把 `extra` 放在了顶层而不是 `translations` 之下——用例名不副实，当时「多出译文键」的拒绝只由我的探针 `probe_reply.py` 验过，测试并没盖住。主控在 4c0cfce 已自行改正。）
