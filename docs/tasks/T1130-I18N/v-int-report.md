干了什么　独立复核 `106b2c7` 的双语发布、旧文补译、浏览器切换和订阅产物，复现了词条与语言门禁漏检。
PI 怎么亲手验　打开本报告，点[发布旁路](#release-findings)，看第一条的两个热出口是否都把 `更正补充了随访日期。` 列在英文 `status_note` 下。
还剩什么坑　引擎和发布检查仍有漏检，补历史的进度判定与并发收尾也需修正。发布机与线上尚待复核。

## 验证状态

复核对象是隔离工作树的 detached `HEAD` `106b2c7`。`14cde0d..HEAD` 的五个变更文件全部属于委任状允许范围。以 `1285d91` 为变更起点。初次跑测试前 `git status --porcelain=v1 --untracked-files=all` 输出为空。

<a id="release-findings"></a>

### 发布旁路

**高｜未知元数据沿用原文，英文站产物带中文（A）。** `thoradar_engine.py:1824–1829,1855–1872,2381–2401`。一篇全译齐的合成记录同时使用未登记的区划、期刊子标签和影响已知的更正说明。补历史、`--build-archive` 和 `--regenerate-i18n` 均退出 0。窗口与首页都把 `第二区待复核`、`更正补充了随访日期。` 和 `外科专刊` 写进 `i18n.en`。复现 `node "$reviewTemp/run.cjs" engine-unknown-metadata E:/Python/python.exe -B "$reviewTemp/engine.py" unknown-metadata`。建议让未知值进入翻译队列，并校验最终物化的字段及数组元素。原始输出 [引擎门禁](#raw-engine)。

**高｜译文语言检查会把其他拉丁字母语言当作英语（A、E）。** `thoradar_engine.py:1809–1815,2047–2055`，`tests/i18n/scan.mjs:155–176`。以假模型给英文解读返回一整句西班牙语，补历史和离线重建接受该值。发布检查的正文判据独立调用时也未报错。对照组的纯英文中文摘要、纯中文英文摘要均被识别为错语。复现 `node "$reviewTemp/run.cjs" engine-latin E:/Python/python.exe -B "$reviewTemp/engine.py" latin` 与 `node "$reviewTemp/run.cjs" prose node "$reviewTemp/prose.mjs"`。建议用可识别实际语言的校验覆盖完整正文，给中英文常见期刊缩写与标识符留测试样本。原始输出 [引擎门禁](#raw-engine)。

**高｜发布检查漏掉未抽样历史文献的缺键和错语（A、E）。** `tests/i18n/probe.mjs:457–465,472–493,495–523,542–554`。在真实形状窗口的临时副本里，PMID `43105567` 缺 `zh.abstract`，`43105581` 的同字段整段为英文。两条仍有 `i18n` 对象，全量计数报 `missingI18n=0`，两条均未进入历史浏览样本。原样发布探针也退出 0，漏检得以端到端复现。 复现先生成历史补译产物，再跑 `subscription.py` 与 `node "$reviewTemp/run.cjs" census node "$reviewTemp/census.mjs"`。用探针端到端重跑时将 `--archive` 指向 `$reviewTemp/mutated-archive.json`。建议对首页和窗口的每一条分别做字段级必填及语言验证，保留浏览器抽样做渲染核对。原始输出 [发布语言检查](#raw-gate)。

**低｜Python 构建函数可直接写出无 `i18n` 的窗口（A）。** `thoradar_engine.py:2369–2375`。在临时数据目录直接调用 `build_radar_archive()` 可写出一篇缺译的窗口记录。现有日报、月扫和两个离线 CLI 入口走各自的双语检查，仓内另有兼容测试调用该函数。复现 `node "$reviewTemp/run.cjs" engine-direct E:/Python/python.exe -B "$reviewTemp/engine.py" direct`。建议把无门禁的写文件函数收为内部实现，或让可调用构建入口同样检查。原始输出 [引擎门禁](#raw-engine)。

### 其他发现

**中｜旧文缺 `publish_state` 时，引擎和页面对解读的处理分歧（C）。** `thoradar_engine.py:1836–1843`，`index.html:1615–1618,1641–1655,1915–1922`。浏览器对原格式旧文显示解读，也允许英文界面沿用中文原文。相同旧格式记录若带有按引擎规则生成的 `i18n`，浏览器判定为可显示，但解读落入空态。当前重建窗口有 56 条缺 `publish_state`，其中 0 条带原站方解读。复现 `$reviewTemp/engine.py legacy` 中的 `94000004`，再看 `$reviewTemp/browser.mjs` 的 `94000004`、`94000005` 浏览器对照，运行 `$reviewTemp/source-data.py` 盘点真实窗口。建议为缺状态的记录确定共享默认值，再对中英两端使用同一判定。原始输出 [独立浏览器核对](#raw-browser)、[源码与订阅对拍](#raw-source)。

**中｜服务方回写七字符钥匙时，两种界面都会显示原值（E）。** `index.html:2575–2578,2789–2797,3021–3040`。本机假端点将收到的合成钥匙带入 HTTP 401 报文。长钥匙场景保留报错原文并显示 `[key]`，七字符场景检测到原值。旧版同有 `length>=8` 条件。复现 `node "$reviewTemp/run.cjs" browser-verified node "$reviewTemp/browser.mjs"`，看 `PROVIDER long/short`。原始浏览器证据只输出布尔值和经过遮盖的文本。建议在报错出口覆盖允许提交的所有凭证长度。原始输出 [独立浏览器核对](#raw-browser)。

**中｜补历史会把现有 PMID 的新增译文判成零进展（F）。** `.github/workflows/i18n_backfill.yml:53–62,71–88`。真实引擎测试中，状态恢复时已有 PMID 增加两个译文字段，译文库篇数仍是 `1 -> 1`。把同样的篇数变化和引擎退出 3 喂给工作流原 shell，工作流先提交进度，再退出 4，余下轮次停止。复现引擎 `unpaused2` 和 `$reviewTemp/workflow.py` 的 `fixedcardinality` 场景。建议按本轮补齐记录数或新增有效字段判断进展。原始输出 [引擎门禁](#raw-engine)、[工作流模拟](#raw-workflow)。

**中｜补历史与日报同时改两份热数据会使收尾中断（F）。** `.github/workflows/i18n_backfill.yml:24–26,96–103`，`.github/workflows/daily_thoradar.yml:13–15,64–70`。重建与日报分别改首页同一数据行。让日报在重建首次取回之后先提交，`git merge-file -p` 模拟同一行变化返回冲突。工作流 shell 在第二次取回返回非零时中止。日常任务与补历史使用两组并发键，日报路径直接推送。复现 `$reviewTemp/workflow.py` 的 `conflict`，实际 GitHub 并发留待验证。建议让改热数据的作业共用并发组，并在远端前进后从新基线重建。原始输出 [工作流模拟](#raw-workflow)。

**中｜工作流可接收超出总预算的轮次，发布语言检查也缺独立时限（F）。** `.github/workflows/i18n_backfill.yml:33,63–70` 与 `.github/workflows/deploy_oss.yml:24,60–62`。默认四轮共 180 分钟，工作流还接受四轮各 90 分钟，声明轮次合计 360 分钟。发布检查只有所在任务 25 分钟总限。本机并行验证期间，真实形状数据的严格语言检查用时 349.35 秒，单独跑带两个历史变异的同规模档案用时 57.24 秒。复现 `$reviewTemp/workflow.py` 的 `four90`，并查看 `i18n-real-corpus.stdout.txt`。建议校验总轮次预算并扣除取回、提交和重建余量，给语言检查单步设五分钟限。原始输出 [发布语言检查](#raw-gate)、[工作流模拟](#raw-workflow)。

**中｜Chrome 启动超时时，发布探针留下本次的浏览器进程（F）。** `tests/aicls/lib.mjs:189–208`，`tests/i18n/probe.mjs:499–501,536–541`。本机两次 DevTools 启动超时，探针已经写出 `HARNESS`，带本次 profile 的 Chrome 主进程与子进程仍在。PID 清理后命令才退出 2。复现原命令见 `i18n-unsampled.stdout.txt`，此失败依赖实际进程启动时序。建议在等待 DevTools 的失败分支也清理已启动 PID，并在报告中区分探测失败和查询结果确为零。原始输出 [PID 清理](#raw-process)。

**低｜AICLS 同版本对拍能截到窗口加载前后两种状态（D）。** `tests/aicls/aicls_regress.mjs:185–209`。`R30` 重载后只等固定 400 毫秒再取快照。首轮同一 `HEAD` 两侧的快照分别呈现当日队列和已加载的窗口队列。复现 `node tests/aicls/aicls_regress.mjs --target index.html --baseline HEAD`，记录 R30 的两个队列首条和总量。建议等窗口请求和渲染完成再采样。原始输出 [回归套件](#raw-suite)。

**低｜首轮尚无译文库时，工作流无条件暂存这个文件（F）。** `.github/workflows/i18n_backfill.yml:73–81`。模拟引擎正常退出 0 且没有写 `paper_i18n.json`，本轮停在 `git add` 并返回 128。实际 1,956 篇的窗口补历史成功后有文件。复现 `$reviewTemp/workflow.py` 的 `empty`。建议按本轮落盘结果有条件暂存，且保留引擎的退出原因。原始输出 [工作流模拟](#raw-workflow)。

### A–F 逐项对账

| 项目 | 实测结果 |
| --- | --- |
| A 日报、月扫和五分钟重跑 | 假模型让同批两篇中一篇失败，日报、月扫均退出 0，产物只含译齐的 `93000001`。施工任务书第三节第 1–2 条明确这道筛选，发布前门禁针对准备出站的记录。本单「缺一篇」按该出站集核对。全批失败退出 1，同一目录重跑仍失败，首页、窗口档、日档和简报的 SHA 或缺席状态保持一致。月扫与日报均在第一次非零后进重跑分支，两次均非零则后续步骤收不到成功状态。 |
| A 离线入口和上限 | 窗内 51 篇缺译时，日报与月扫均退出 1，模型调用数为零。旧文因状态恢复而缺解读译文时，两个离线 CLI 均退出 1，补齐后返回 0。映射和语言判据的实测漏检列在发布旁路。 |
| B 429、错语言、失败回查 | 持续 429 在假 HTTP 层每篇三次，日志记录 PMID 与 `HTTP 429`。纯英文返回给中文字段时，每篇三次并记录「模型输出语言不符」。全失败时四类发布产物字节或缺席状态保持一致，失败账累加。旧文恢复后缺两个 `en` 字段，原始状态照样按最新状态计算，离线和日报出站均受阻，补历史再重建成功。 |
| B 到点与续跑 | 首轮在 0.72 秒预算下保存 1 篇，退出 3，并记录在途请求数。续跑只请求剩余 6 篇，退出 0。发布产物的哈希与缺席状态保持一致。线程在调用端到点停止等候，实际网络取消仍有盲区。 |
| C 两种语言的真实 DOM | 单独合成五种记录。未知影响的更正在详情、阅读卡、雷达一致暂停。句中的 `<`、引号、换行按文本保留。缺键与 `null` 走现有占位，池外原文回退并显示本地化未核查标识。旧格式的分歧和凭证回显见上。 |
| D 结构、筛选、顺序、存储 | 用同一组记录对比 `1285d91` 与 `HEAD`。抽查的详情元素和类名、筛选详情、队列及浏览器存储匹配。官方 `PAPERS` 初始化和 `inWindow` / `mergePapers` 两段等字节。首页数据块从 11 月 29 日的 39 篇变为 11 月 30 日的 12 篇，变更来自 `59ef693` 并由 `14cde0d` 带入，前端相关提交的数据块哈希均等于 `1285d91`。 |
| E 分组标签与订阅 | 五类分组保留。中文综述组从 `综述 / Meta` 本地化为 `综述 / 荟萃分析`，详情仍用单篇长描述。1,956 个中文题名通过正文语言判据，其中 1,674 个含拉丁字母，1,363 个直接沿用档案原有中文题名。三个 JSON、RSS 与 Skill 说明对真实形状的同一日输入逐字节一致。删掉订阅过滤的对照让三个 JSON 都发生变化。 |
| E 其他读取方 | `tools/push_notify.py:30–88,161` 的企业微信/飞书内容与 `tools/journal_qc.py:120,365–369` 的阵地周报，在带译文与去掉译文时逐值等同。`sw.js:49–65` 解析首页的站点数据并检查基础结构。部署脚本上传窗口档案，设计稿和测试也有离线读取入口。 |
| F 工作流控制与真实机 | 轮末执行暂存、提交、`pull --rebase`、推送，退出 3 有进展才续轮，退出 0 才进重建。本地逐路径模拟还原这些控制点。发布语言检查使用 Node 24、固定 Chrome 路径和 `RUNNER_TEMP`。正常场景 Chrome 按 profile 对照 PID 并清理，启动异常见上。 |

### 命令结果

测试由工作树根目录运行。`$reviewTemp` 指系统临时目录下的隔离子目录，原始输出摘录及对应文件名在后文。运行包装器仅把系统路径与运行时必需变量传给子进程。

| 命令 | 结果 |
| --- | --- |
| `E:/Python/python.exe -B thoradar_engine.py --self-test` | 9/9，退出 0。 |
| `E:/Python/python.exe -B -m pytest -q -p no:cacheprovider tests` | 179 通过、2 失败，另有 3 子测试通过。两处失败均报本机 `classify.py` 不可达。 |
| `node tests/smooth/verify-source.mjs "$reviewTemp/verify-source.json" --ci` | 退出 0，官方结构、写域和语法均过。 |
| `node tests/smooth/verify-deploy.mjs "$reviewTemp/verify-deploy.json"` | 并行首轮 24 通过、8 失败，复跑 12 通过、20 失败，单独跑 32 通过、0 失败。前两次失败日志为 Windows Bash 的 `ETIMEDOUT`。 |
| `node tests/smooth/verify-s1.mjs "$reviewTemp/verify-s1.json"`，同样运行 `verify-s2.mjs`、`verify-s3.mjs` | 三项退出 0。 |
| `node tests/ux/ux_probe.mjs --target index.html --base HEAD` | 全过，退出 0。 |
| `node tests/aicls/aicls_regress.mjs --target index.html --baseline HEAD` 和 `node tests/poolup/poolup_regress.mjs --target index.html --baseline HEAD` | 首轮 AICLS 38 通过、2 失败，PoolUp 39 通过、1 失败。两次均见 R08。AICLS 的 R30 同一版本两侧快照一侧仍为当日数据，另一侧已载入窗口。 第一次重跑在 Chrome DevTools 启动超时处退出 2。 AICLS 单独跑 39 通过、1 失败。 |
| `node tests/i18n/fixtures.mjs "$reviewTemp/fixtures"` | 夹具生成成功，首页 8 条，窗口 9 条。 |
| `node tests/i18n/probe.mjs <结果路径> --target <base.html 或 candidate.html> --archive <archive.json>` | 旧版退出 1，候选退出 0。两者走同一份临时窗口档案。 |
| `node tests/i18n/probe.mjs "$reviewTemp/i18n-official.json"` | 退出 1，窗口 1,956 篇缺译，本机当前检出首页带的是未补译数据。 |
| `node "$reviewTemp/run.cjs" mutations node "$reviewTemp/mutate.mjs"` 后对各副本运行同一探针 | 写死英文评分、主题面板切换后不重绘、一条缺整份 `i18n`、暂停阅读卡露出解读，全部退出 1。整段英文当中文摘要的额外对照也退出 1。 |
| `node "$reviewTemp/run.cjs" engine-corpus E:/Python/python.exe -B "$reviewTemp/engine.py" corpus` 后对重建首页与窗口跑严格模式 | 补历史与重建均退出 0，窗口 1,956 篇、首页 12 篇，严格门禁退出 0。 |
| `node "$reviewTemp/run.cjs" browser-verified node "$reviewTemp/browser.mjs"` | 逐字段对照 24 篇，来自首页 12 篇、历史 12 篇。中英两次合计 432 项比对，0 处不一致、0 个页面异常。退出 0。 |

## 改动清单

本工作树新增 `docs/tasks/T1130-I18N/v-int-report.md`。报告附复现脚本及原始输出摘录。其余脚本、夹具、浏览器 profile 和重建产物均位于系统临时目录。

## 地图影响

读取本工作树的引擎、站点、日档、窗口档、状态库、测试、工作流、订阅生成与消费端。对照本仓 `1285d91`、`14cde0d` 与 `106b2c7` 的 Git 对象。任务地图 `106b2c7:docs/tasks/T1130-I18N/task-map.md` 用于定位 N4 独立复核及其与 N3 整合的关系，机器证据位于本报告。最终写域为报告一件。

按任务书、法库安全红线及用工法的独立复核和证据要求执行。管家入口在当前会话采用本地字面检索。 本次临时根目录的最终清理结果见下文。

## 遗留风险

- 真实模型的限流、耗时、正确语种和译文质量超出假模型覆盖。由获授权的环境记录真实请求耗时与错误分布，再由双语读者核验样本含义。
- GitHub Windows 发布机的 Chrome 路径、启动稳定性和五分钟预算仍需同镜像实测。本次有本机成功跑完的验证，也有 Bash 模拟超时。
- GitHub 上日报和补历史的真实并发时序及远端推送结果未复现。模拟已覆盖相同数据行冲突的控制流，后续可在隔离分支用双作业复验。
- 线上 OSS/CDN 与服务工作线程缓存需要在授权发布后验同一版本的首页和窗口，再复查旧客户端缓存的切换。
- 本次 DOM 对拍覆盖抽取的结构和已列场景。完整视觉像素级差异，真实读者的浏览器扩展及本地持久化历史仍需专项核对。

## 原始输出与复现

下列代码块保留此次运行的命令和原始关键行。产生这些输出的临时文件在收尾清理，保留的摘录与复现代码由本报告承载。所有探针使用隔离 Chrome profile 与假端点。

### 工作树

```text
$ git rev-parse --short HEAD
106b2c7
$ git diff --stat 14cde0d HEAD
 docs/tasks/T1130-I18N/brief-v-int.md | 73 ++++++++++++++++++++++++++++++++++++
 docs/tasks/T1130-I18N/task-map.md    | 14 +++----
 tests/test_subscribe_payload.py      | 73 ++++++++++++++++++++++++++++++++++++
 tools/subscribe_build.py             | 14 +++++--
 架构.md                              |  2 +-
 5 files changed, 165 insertions(+), 11 deletions(-)
$ git status --porcelain=v1 --untracked-files=all
?? docs/tasks/T1130-I18N/v-int-report.md
```

<a id="raw-engine"></a>

### 引擎门禁

`engine-unknown-metadata.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine.py unknown-metadata
[14:44:20] 文献双语 PMID 93000001：zone 未知取值 '第二区待复核'，两种语言沿用原值
[14:44:20] 文献双语 PMID 93000001：status_note 未知取值 '更正补充了随访日期。'，两种语言沿用原值
[14:44:20] 文献双语 PMID 93000001：jsub 未知取值 '外科专刊'，两种语言沿用原值
MAIN ['--backfill-i18n', '--i18n-max-minutes', '1'] EXIT=0 ELAPSED=0.031s
[14:44:20] 文献双语 PMID 93000001：zone 未知取值 '第二区待复核'，两种语言沿用原值
[14:44:20] 文献双语 PMID 93000001：status_note 未知取值 '更正补充了随访日期。'，两种语言沿用原值
[14:44:20] 文献双语 PMID 93000001：jsub 未知取值 '外科专刊'，两种语言沿用原值
MAIN ['--build-archive'] EXIT=0 ELAPSED=0.024s
RADAR_EN {"study_type": "Retrospective cohort", "zone": "第二区待复核", "status_note": "更正补充了随访日期。", "jsub": ["外科专刊"]}
[14:44:20] 文献双语 PMID 93000001：zone 未知取值 '第二区待复核'，两种语言沿用原值
[14:44:20] 文献双语 PMID 93000001：status_note 未知取值 '更正补充了随访日期。'，两种语言沿用原值
[14:44:20] 文献双语 PMID 93000001：jsub 未知取值 '外科专刊'，两种语言沿用原值
[14:44:20] 文献双语 PMID 93000001：zone 未知取值 '第二区待复核'，两种语言沿用原值
[14:44:20] 文献双语 PMID 93000001：status_note 未知取值 '更正补充了随访日期。'，两种语言沿用原值
[14:44:20] 文献双语 PMID 93000001：jsub 未知取值 '外科专刊'，两种语言沿用原值
MAIN ['--regenerate-i18n'] EXIT=0 ELAPSED=0.019s
HOME_EN {"study_type": "Retrospective cohort", "zone": "第二区待复核", "status_note": "更正补充了随访日期。", "jsub": ["外科专刊"]}
OUTPUT_SHA {"data\\archive\\2026-11-30-mesh.json": {"after": "absent", "before": "absent"}, "data\\archive\\2026-11-30.json": {"after": "024301257c3c98bd", "before": "absent"}, "data\\daily_briefing_2026-11-30.md": {"after": "bca24c9d6361e4f1", "before": "bca24c9d6361e4f1"}, "data\\radar_latest.json": {"after": "43c222fec19d4064", "before": "7d1e80d565486166"}, "index.html": {"after": "856f0d961063e321", "before": "cbc14f0813e4dfe3"}}
EXIT=0 SIGNAL=null ELAPSED_S=0.64
```

`engine-legacy.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine.py legacy
MAIN ['--backfill-i18n', '--i18n-max-minutes', '1'] EXIT=0 ELAPSED=0.051s
MAIN ['--regenerate-i18n'] EXIT=0 ELAPSED=0.057s
LEGACY_ENGINE {"pmid": "94000004", "publish_state": false, "raw_interpretation": true, "zh_keys": ["abstract", "study_type", "title"], "en_keys": ["study_type"]}
EXIT=0 SIGNAL=null ELAPSED_S=10.57
```

`engine-latin.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine.py latin
MAIN ['--backfill-i18n', '--i18n-max-minutes', '1'] EXIT=0 ELAPSED=0.049s
MAIN ['--regenerate-i18n'] EXIT=0 ELAPSED=0.051s
LATIN_MODEL_IN_EN Este artículo presenta resultados comparables en la cohorte estudiada. RULE_ACCEPTS True
EXIT=0 SIGNAL=null ELAPSED_S=8.31
```

`prose-titles-verified.stdout.txt`

```text
$ node D:/claude-tmp/T1130-I18N-V1-44bd734f45/prose.mjs
PROSE zh ASCII English wrongLanguage=true
PROSE en Chinese wrongLanguage=true
PROSE en Spanish wrongLanguage=false
PROSE zh Japanese wrongLanguage=false
REBUILT_ZH_TITLE {"count":1956,"withLatin":1674,"flagged":0,"retainedOriginals":1363,"flaggedOriginals":0}
EXIT=0 SIGNAL=null ELAPSED_S=0.17
```

`engine-direct.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine.py direct
[15:02:57] 滚动窗档案：1 篇去重 → 近 90 天 1 篇 → radar_latest.json
DIRECT_WINDOW 1 I18N_PRESENT False
EXIT=0 SIGNAL=null ELAPSED_S=3.05
```

`engine-partial.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine.py partial
[14:44:21] 文献双语 PMID 93000002：本轮未齐（模型输出语言不符），累计翻译调用 3 次、未齐 1 轮
MAIN ['--min-final', '0'] EXIT=0 ELAPSED=0.042s
OUTPUT_SHA {"data\\archive\\2026-11-30-mesh.json": {"after": "absent", "before": "absent"}, "data\\archive\\2026-11-30.json": {"after": "fbf6814c9e26d3df", "before": "absent"}, "data\\daily_briefing_2026-11-30.md": {"after": "7e0f8a4d9a67a337", "before": "bca24c9d6361e4f1"}, "data\\radar_latest.json": {"after": "2120a2e6e9162846", "before": "7d1e80d565486166"}, "index.html": {"after": "2f8f593bddd18773", "before": "cbc14f0813e4dfe3"}}
PUBLISHED ['93000001'] ['93000001']
EXIT=0 SIGNAL=null ELAPSED_S=0.68
```

`engine-partial-mesh.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine.py partial-mesh
[14:44:27] 文献双语 PMID 93000002：本轮未齐（模型输出语言不符），累计翻译调用 3 次、未齐 1 轮
MAIN ['--min-final', '0', '--mesh-backstop', '90'] EXIT=0 ELAPSED=0.048s
OUTPUT_SHA {"data\\archive\\2026-11-30-mesh.json": {"after": "f1f86e9937a1d5e5", "before": "absent"}, "data\\archive\\2026-11-30.json": {"after": "absent", "before": "absent"}, "data\\daily_briefing_2026-11-30.md": {"after": "7e0f8a4d9a67a337", "before": "bca24c9d6361e4f1"}, "data\\radar_latest.json": {"after": "2120a2e6e9162846", "before": "7d1e80d565486166"}, "index.html": {"after": "8332af161231e6c1", "before": "cbc14f0813e4dfe3"}}
PUBLISHED ['93000001'] ['93000001']
EXIT=0 SIGNAL=null ELAPSED_S=0.58
```

`engine-all-429.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine.py all-429
[14:44:26] 文献双语 PMID 93000001：本轮未齐（模型接口调用失败（HTTP 429）），累计翻译调用 1 次、未齐 1 轮
[14:44:26] 文献双语 PMID 93000002：本轮未齐（模型接口调用失败（HTTP 429）），累计翻译调用 1 次、未齐 1 轮
[14:44:26] 当天进入翻译 2 篇，全部未齐，保留现有网站、日档与简报
MAIN ['--min-final', '0'] EXIT=1 ELAPSED=6.018s
OUTPUT_SHA {"data\\archive\\2026-11-30-mesh.json": {"after": "absent", "before": "absent"}, "data\\archive\\2026-11-30.json": {"after": "absent", "before": "absent"}, "data\\daily_briefing_2026-11-30.md": {"after": "bca24c9d6361e4f1", "before": "bca24c9d6361e4f1"}, "data\\radar_latest.json": {"after": "7d1e80d565486166", "before": "7d1e80d565486166"}, "index.html": {"after": "cbc14f0813e4dfe3", "before": "cbc14f0813e4dfe3"}}
HTTP_CALLS {'93000001': 3, '93000002': 3}
RETRY same directory after code 1
[14:44:26] 文献双语 PMID 93000001：本轮未齐（模型输出语言不符），累计翻译调用 4 次、未齐 2 轮
[14:44:26] 文献双语 PMID 93000002：本轮未齐（模型输出语言不符），累计翻译调用 4 次、未齐 2 轮
[14:44:26] 当天进入翻译 2 篇，全部未齐，保留现有网站、日档与简报
MAIN ['--min-final', '0'] EXIT=1 ELAPSED=0.028s
OUTPUT_SHA {"data\\archive\\2026-11-30-mesh.json": {"after": "absent", "before": "absent"}, "data\\archive\\2026-11-30.json": {"after": "absent", "before": "absent"}, "data\\daily_briefing_2026-11-30.md": {"after": "bca24c9d6361e4f1", "before": "bca24c9d6361e4f1"}, "data\\radar_latest.json": {"after": "7d1e80d565486166", "before": "7d1e80d565486166"}, "index.html": {"after": "cbc14f0813e4dfe3", "before": "cbc14f0813e4dfe3"}}
EXIT=0 SIGNAL=null ELAPSED_S=6.41
```

`engine-wrong-lang.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine.py wrong-lang
[14:44:27] 文献双语 PMID 93000001：本轮未齐（模型输出语言不符），累计翻译调用 3 次、未齐 1 轮
[14:44:27] 文献双语 PMID 93000002：本轮未齐（模型输出语言不符），累计翻译调用 3 次、未齐 1 轮
[14:44:27] 当天进入翻译 2 篇，全部未齐，保留现有网站、日档与简报
MAIN ['--min-final', '0'] EXIT=1 ELAPSED=0.020s
OUTPUT_SHA {"data\\archive\\2026-11-30-mesh.json": {"after": "absent", "before": "absent"}, "data\\archive\\2026-11-30.json": {"after": "absent", "before": "absent"}, "data\\daily_briefing_2026-11-30.md": {"after": "bca24c9d6361e4f1", "before": "bca24c9d6361e4f1"}, "data\\radar_latest.json": {"after": "7d1e80d565486166", "before": "7d1e80d565486166"}, "index.html": {"after": "cbc14f0813e4dfe3", "before": "cbc14f0813e4dfe3"}}
HTTP_CALLS {'93000001': 3, '93000002': 3}
EXIT=0 SIGNAL=null ELAPSED_S=0.40
```

`engine-cap.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine.py cap
[14:44:28] 窗口旧文 51 篇缺译，超过当夜补译上限 50 篇，停止发布
MAIN ['--min-final', '0'] EXIT=1 ELAPSED=0.030s
[14:44:28] 窗口旧文 51 篇缺译，超过当夜补译上限 50 篇，停止发布
MAIN ['--mesh-backstop', '90'] EXIT=1 ELAPSED=0.041s
OUTPUT_SHA {"data\\archive\\2026-11-30-mesh.json": {"after": "absent", "before": "absent"}, "data\\archive\\2026-11-30.json": {"after": "absent", "before": "absent"}, "data\\daily_briefing_2026-11-30.md": {"after": "bca24c9d6361e4f1", "before": "bca24c9d6361e4f1"}, "data\\radar_latest.json": {"after": "7d1e80d565486166", "before": "7d1e80d565486166"}, "index.html": {"after": "cbc14f0813e4dfe3", "before": "cbc14f0813e4dfe3"}}
EXIT=0 SIGNAL=null ELAPSED_S=0.43
```

`engine-unpaused2.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine.py unpaused2
MAIN ['--backfill-i18n', '--i18n-max-minutes', '1'] EXIT=0 ELAPSED=0.016s
PAUSED_SAVED_FIELDS ['zh.abstract', 'zh.study_type']
[14:47:00] 发布前双语检查未通过：1 篇未齐，PMID 93000001 (en.authors_conclusion,en.ai_note)
MAIN ['--build-archive'] EXIT=1 ELAPSED=0.002s
[14:47:00] 发布前双语检查未通过：1 篇未齐，PMID 93000001 (en.authors_conclusion,en.ai_note)
MAIN ['--regenerate-i18n'] EXIT=1 ELAPSED=0.002s
OUTPUT_SHA {"data\\archive\\2026-11-30-mesh.json": {"after": "absent", "before": "absent"}, "data\\archive\\2026-11-30.json": {"after": "absent", "before": "absent"}, "data\\daily_briefing_2026-11-30.md": {"after": "bca24c9d6361e4f1", "before": "bca24c9d6361e4f1"}, "data\\radar_latest.json": {"after": "7d1e80d565486166", "before": "7d1e80d565486166"}, "index.html": {"after": "cbc14f0813e4dfe3", "before": "cbc14f0813e4dfe3"}}
[14:47:00] 文献双语 PMID 93000001：本轮未齐（模型输出语言不符），累计翻译调用 3 次、未齐 1 轮
[14:47:00] 发布前双语检查未通过：1 篇未齐，PMID 93000001 (en.authors_conclusion,en.ai_note)
MAIN ['--min-final', '0'] EXIT=1 ELAPSED=0.018s
OUTPUT_SHA {"data\\archive\\2026-11-30-mesh.json": {"after": "absent", "before": "absent"}, "data\\archive\\2026-11-30.json": {"after": "absent", "before": "absent"}, "data\\daily_briefing_2026-11-30.md": {"after": "bca24c9d6361e4f1", "before": "bca24c9d6361e4f1"}, "data\\radar_latest.json": {"after": "7d1e80d565486166", "before": "7d1e80d565486166"}, "index.html": {"after": "cbc14f0813e4dfe3", "before": "cbc14f0813e4dfe3"}}
MAIN ['--backfill-i18n', '--i18n-max-minutes', '1'] EXIT=0 ELAPSED=0.033s
CACHE_SIZE 1 -> 1 FIELDS_AFTER ['en.ai_note', 'en.authors_conclusion', 'zh.abstract', 'zh.study_type']
MAIN ['--regenerate-i18n'] EXIT=0 ELAPSED=0.017s
UNPAUSED_EN_FIELDS ['ai_note', 'authors_conclusion', 'study_type']
EXIT=0 SIGNAL=null ELAPSED_S=2.92
```

`engine-resume.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine.py resume
[14:44:21] 补历史：本轮补齐 1 篇，剩余 6 篇，失败 0 篇
MAIN ['--backfill-i18n', '--i18n-max-minutes', '.012'] EXIT=3 ELAPSED=0.727s
FIRST started ['93000001', '93000002', '93000003', '93000004', '93000005'] finished ['93000001'] saved ['93000001']
IN_FLIGHT_AFTER_EXIT 4
OUTPUT_SHA {"data\\archive\\2026-11-30-mesh.json": {"after": "absent", "before": "absent"}, "data\\archive\\2026-11-30.json": {"after": "absent", "before": "absent"}, "data\\daily_briefing_2026-11-30.md": {"after": "bca24c9d6361e4f1", "before": "bca24c9d6361e4f1"}, "data\\radar_latest.json": {"after": "7d1e80d565486166", "before": "7d1e80d565486166"}, "index.html": {"after": "cbc14f0813e4dfe3", "before": "cbc14f0813e4dfe3"}}
[14:44:21] 补历史：本轮补齐 6 篇，剩余 0 篇，失败 0 篇
MAIN ['--backfill-i18n', '--i18n-max-minutes', '1'] EXIT=0 ELAPSED=0.032s
RESUME requested ['93000002', '93000003', '93000004', '93000005', '93000006', '93000007'] saved ['93000001', '93000002', '93000003', '93000004', '93000005', '93000006', '93000007']
OUTPUT_SHA {"data\\archive\\2026-11-30-mesh.json": {"after": "absent", "before": "absent"}, "data\\archive\\2026-11-30.json": {"after": "absent", "before": "absent"}, "data\\daily_briefing_2026-11-30.md": {"after": "bca24c9d6361e4f1", "before": "bca24c9d6361e4f1"}, "data\\radar_latest.json": {"after": "7d1e80d565486166", "before": "7d1e80d565486166"}, "index.html": {"after": "cbc14f0813e4dfe3", "before": "cbc14f0813e4dfe3"}}
EXIT=0 SIGNAL=null ELAPSED_S=1.31
```

`engine-corpus.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine.py corpus
CORPUS 46 1956 2026-11-30 1956 BAD_ENGLISH_SOURCE []
[14:44:43] 补历史：本轮补齐 1956 篇，剩余 0 篇，失败 0 篇
MAIN ['--backfill-i18n', '--i18n-max-minutes', '8'] EXIT=0 ELAPSED=21.114s
MAIN ['--regenerate-i18n'] EXIT=0 ELAPSED=0.648s
REBUILT home_day 2026-11-30 home_papers 12 archive_papers 1956 FAKE_HTTP_REQUESTS 1956
EXIT=0 SIGNAL=null ELAPSED_S=24.53
```

<a id="raw-gate"></a>

### 发布语言检查

`i18n-fixtures.stdout.txt`

```text
$ node tests/i18n/fixtures.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures
FIXTURE 8 embedded / 9 archive · bilingual · D:\claude-tmp\T1130-I18N-V1-44bd734f45\fixtures
EXIT=0 SIGNAL=null ELAPSED_S=0.39
```

`i18n-base.stdout.txt`

```text
$ node tests/i18n/probe.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/i18n-base.json --target D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures/base.html --archive D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures/archive.json
     cleanup | browser pid=17880 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=17880,45444,56236,2772,29132,57800,35616,35684 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
COVERAGE {"zh":91,"en":91}
SUMMARY {"hits":{"zh":235,"en":299,"static":0},"scenes":182,"missingI18n":0,"missingFailed":false,"elapsedMs":271016}
EXIT=1 SIGNAL=null ELAPSED_S=271.30
```

`i18n-candidate.stdout.txt`

```text
$ node tests/i18n/probe.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/i18n-candidate.json --target D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures/candidate.html --archive D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures/archive.json
     cleanup | browser pid=30248 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=30248,22368,36108,36672,40460,53508,65688,16876 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
COVERAGE {"zh":102,"en":94}
SUMMARY {"hits":{"zh":0,"en":0,"static":0},"scenes":196,"missingI18n":0,"missingFailed":false,"elapsedMs":272248}
EXIT=0 SIGNAL=null ELAPSED_S=272.58
```

`i18n-official.stdout.txt`

```text
$ node tests/i18n/probe.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/i18n-official.json
     cleanup | browser pid=48236 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=48236,56644,62704,55084,68120,3428,26308,61524 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
COVERAGE {"zh":90,"en":88}
SUMMARY {"hits":{"zh":0,"en":0,"static":0},"scenes":178,"missingI18n":1956,"missingFailed":true,"elapsedMs":218191}
EXIT=1 SIGNAL=null ELAPSED_S=218.78
```

`i18n-hardcoded.stdout.txt`

```text
$ node tests/i18n/probe.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/i18n-hardcoded.json --target D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures/hardcoded.html --archive D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures/archive.json
     cleanup | browser pid=17060 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=17060,55928,44588,64384,41744,57116,60996,68716 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
COVERAGE {"zh":102,"en":94}
SUMMARY {"hits":{"zh":14,"en":0,"static":0},"scenes":196,"missingI18n":0,"missingFailed":false,"elapsedMs":377240}
EXIT=1 SIGNAL=null ELAPSED_S=377.40
```

`i18n-stale-topic.stdout.txt`

```text
$ node tests/i18n/probe.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/i18n-stale-topic.json --target D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures/stale-topic.html --archive D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures/archive.json
     cleanup | browser pid=10512 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=10512,66120,60464,39380,36372,54300,46024,1500 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
COVERAGE {"zh":102,"en":94}
SUMMARY {"hits":{"zh":15,"en":17,"static":0},"scenes":196,"missingI18n":0,"missingFailed":false,"elapsedMs":439490}
EXIT=1 SIGNAL=null ELAPSED_S=439.64
```

`i18n-missing-record.stdout.txt`

```text
$ node tests/i18n/probe.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/i18n-missing-record.json --target D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures/missing-record.html --archive D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures/archive.json
     cleanup | browser pid=26524 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=26524,16416,7148,6644,37440,51420,14060,58408 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
COVERAGE {"zh":99,"en":92}
SUMMARY {"hits":{"zh":0,"en":0,"static":0},"scenes":191,"missingI18n":1,"missingFailed":true,"elapsedMs":371019}
EXIT=1 SIGNAL=null ELAPSED_S=371.24
```

`i18n-paused-reading.stdout.txt`

```text
$ node tests/i18n/probe.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/i18n-paused-reading.json --target D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures/paused-reading.html --archive D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures/archive.json
     cleanup | browser pid=17376 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=17376,36340,35436,54328,26564,16228,69524,7812 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
COVERAGE {"zh":102,"en":94}
SUMMARY {"hits":{"zh":2,"en":6,"static":0},"scenes":196,"missingI18n":0,"missingFailed":false,"elapsedMs":395636}
EXIT=1 SIGNAL=null ELAPSED_S=396.03
```

`i18n-english-in-zh.stdout.txt`

```text
$ node tests/i18n/probe.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/i18n-english-in-zh.json --target D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures/english-in-zh.html --archive D:/claude-tmp/T1130-I18N-V1-44bd734f45/fixtures/archive.json
     cleanup | browser pid=53280 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=53280,58884,38976,61984,40392,62796,65584,20484 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
COVERAGE {"zh":102,"en":94}
SUMMARY {"hits":{"zh":2,"en":0,"static":0},"scenes":196,"missingI18n":0,"missingFailed":false,"elapsedMs":379746}
EXIT=1 SIGNAL=null ELAPSED_S=379.99
```

`i18n-real-corpus.stdout.txt`

```text
$ node tests/i18n/probe.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/i18n-real-corpus.json --target D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine-corpus/index.html --archive D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine-corpus/data/radar_latest.json
     cleanup | browser pid=30672 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=30672,23016,57724,54828,52768,64464,68752,9100 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
COVERAGE {"zh":90,"en":88}
SUMMARY {"hits":{"zh":0,"en":0,"static":0},"scenes":178,"missingI18n":0,"missingFailed":false,"elapsedMs":349079}
EXIT=0 SIGNAL=null ELAPSED_S=349.35
```

`i18n-unsampled.stdout.txt`

```text
$ node tests/i18n/probe.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/i18n-unsampled.json --target D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine-corpus/index.html --archive D:/claude-tmp/T1130-I18N-V1-44bd734f45/mutated-archive.json
COVERAGE {"zh":0,"en":0}
HARNESS Error: 浏览器 DevTools 端口 20s 未起
SUMMARY {"hits":{"zh":0,"en":0,"static":0},"scenes":0,"missingI18n":0,"missingFailed":false,"elapsedMs":33604}
EXIT=2 SIGNAL=null ELAPSED_S=302.57
```

`i18n-unsampled-retry.stdout.txt`

```text
$ node tests/i18n/probe.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/i18n-unsampled-retry.json --target D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine-corpus/index.html --archive D:/claude-tmp/T1130-I18N-V1-44bd734f45/mutated-archive.json
COVERAGE {"zh":0,"en":0}
HARNESS Error: 浏览器 DevTools 端口 20s 未起
SUMMARY {"hits":{"zh":0,"en":0,"static":0},"scenes":0,"missingI18n":0,"missingFailed":false,"elapsedMs":33553}
EXIT=2 SIGNAL=null ELAPSED_S=372.58
```

`i18n-unsampled-isolated.stdout.txt`

```text
$ node tests/i18n/probe.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/i18n-unsampled-isolated.json --target D:/claude-tmp/T1130-I18N-V1-44bd734f45/engine-corpus/index.html --archive D:/claude-tmp/T1130-I18N-V1-44bd734f45/mutated-archive.json
     cleanup | browser pid=67800 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=67800,69460,55792,51420,66424,18184,58728,65552 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
COVERAGE {"zh":90,"en":88}
SUMMARY {"hits":{"zh":0,"en":0,"static":0},"scenes":178,"missingI18n":0,"missingFailed":false,"elapsedMs":52423}
EXIT=0 SIGNAL=null ELAPSED_S=57.24
```

`i18n-hardcoded.stdout.txt`

```text
FAIL zh other-language button.queue-btn[data-select="pmid_88000101"] > span.proto-card-top > span.proto-score-ring > span.proto-score-number > small "Score" → "Copy in zh" [reading, reading normal, off-pool mixed reading, narrow reading, reading normal · switch from en, narrow reading · switch from en]
FAIL zh other-language button.queue-btn[data-select="pmid_88000102"] > span.proto-card-top > span.proto-score-ring > span.proto-score-number > small "Score" → "Copy in zh" [reading, off-pool mixed reading, narrow reading, narrow reading · switch from en]
FAIL zh other-language button.queue-btn[data-select="pmid_88000103"] > span.proto-card-top > span.proto-score-ring > span.proto-score-number > small "Score" → "Copy in zh" [reading, reading degraded, off-pool mixed reading, narrow reading, reading degraded · switch from en, narrow reading · switch from en]
```

`i18n-stale-topic.stdout.txt`

```text
FAIL en other-language #topic-run-stats "抓取 2 · 相关 1 · 不相关 1 · 未判 0" → "Copy in en" [archived topic results · switch from zh, topic caches after reload en]
FAIL en other-language #topic-run-body > div.tr-note "存档时间 2026/1/3 17:00:00" → "Copy in en" [archived topic results · switch from zh]
FAIL en other-language #topic-run-body > div.tr-list > article.tr-card > div.tr-card-top > span.tr-badge "相关" → "Copy in en" [archived topic results · switch from zh, topic caches after reload en]
```

`i18n-paused-reading.stdout.txt`

```text
FAIL zh pause-reading #queue-list .proto-article[data-select="pmid_88000103"] .proto-card-extra .proto-extra-block:first-child "生成解读 · 未经人审旧版站方解读 3。" → "解读暂停" [reading degraded, reading degraded · switch from en]
FAIL en other-language #queue-list > li.queue-item > button.queue-btn[data-select="pmid_88000103"] > span.proto-card-extra > span.proto-extra-block "旧版站方解读 3。" → "Copy in en" [reading degraded · switch from zh, narrow reading · switch from zh, reading degraded, off-pool mixed reading, narrow reading]
FAIL en pause-reading #queue-list .proto-article[data-select="pmid_88000103"] .proto-card-extra .proto-extra-block:first-child "Generated interpretation · not human-reviewed旧版站方解读 3。" → "Interpretation paused" [reading degraded · switch from zh, reading degraded]
```

`i18n-english-in-zh.stdout.txt`

```text
FAIL zh other-language #detail > div.detail-inner > div.interpretation > p.excerpt "This entire paragraph is in English and contains no Chinese text." → "Copy in zh" [overview, dark theme, filters, filters open, journal legend open, detail normal, original title opened, reading normal, personal review output zh, English review finished while Chinese is displayed, deep caches after reload zh, dark theme · switch from en, filters open · switch from en, journal legend open · switch from en, detail normal · switch from en, reading normal · switch from en]
FAIL zh other-language #queue-list > li.queue-item > button.queue-btn[data-select="pmid_88000101"] > span.proto-card-extra > span.proto-extra-block "This entire paragraph is in English and contains no Chinese text." → "Copy in zh" [reading normal, off-pool mixed reading, narrow reading, reading normal · switch from en, narrow reading · switch from en]
```

`census.stdout.txt`

```text
$ node D:/claude-tmp/T1130-I18N-V1-44bd734f45/census.mjs
RELEASE_CENSUS {"officialWindow":1956,"missingI18n":0,"sampled":["42866146","42865789","42869886","42869495","42857111","42852084","42900736","42907568","42949746"],"mutated":["43105567","43105581"],"mutantsSampled":[]}
EXIT=0 SIGNAL=null ELAPSED_S=3.77
```

<a id="raw-browser"></a>

### 独立浏览器核对

`browser-verified.stdout.txt`

```text
$ node D:/claude-tmp/T1130-I18N-V1-44bd734f45/browser.mjs
DETAIL zh 94000001 {"title":"界限 < 4，「原样」\n下一行","abs":"独立结果第一行 < 4\n第二行 \"引号\"","study":"随机对照","interpretation":{"copy":"作者结论独立作者解读","paused":false}}
CORRECTION zh {"detail":{"paused":true,"notes":0},"radar":"解读暂停","card":"解读暂停"}
DETAIL zh 94000003 {"title":"—","abs":"摘要摘录暂缺，请通过题录链接查阅原文。","study":"—","interpretation":{"copy":"作者结论独立作者解读","paused":false}}
DETAIL zh 94000004 {"title":"共同临床题目 4","abs":"First line of the synthetic abstract with < 4.\nSecond line \"quoted\".","study":"机器学习","interpretation":{"copy":"作者结论独立作者解读","paused":false}}
DETAIL zh 94000005 {"title":"共同临床题目 5","abs":"独立结果第一行 < 4\n第二行 \"引号\"","study":"病例报告","interpretation":{"copy":"作者结论与疑点未生成，本版留白不硬写。评分只用于文献排序，不代表临床推荐。","paused":false}}
POOL zh {"title":"Off-pool independent title","status":"出版状态 · 未核查"}
DETAIL en 94000001 {"title":"Threshold < 4, \"as written\"\nnext line","abs":"First line of the synthetic abstract with < 4.\nSecond line \"quoted\".","study":"Synthetic design label","interpretation":{"copy":"Authors' conclusionIndependent author interpretation","paused":false}}
CORRECTION en {"detail":{"paused":true,"notes":0},"radar":"Interpretation paused","card":"Interpretation paused"}
DETAIL en 94000003 {"title":"Shared title 3","abs":"First line of the synthetic abstract with < 4.\nSecond line \"quoted\".","study":"—","interpretation":{"copy":"Generated interpretation · not human-reviewedIndependent reviewer interpretation","paused":false}}
DETAIL en 94000004 {"title":"Shared title 4","abs":"First line of the synthetic abstract with < 4.\nSecond line \"quoted\".","study":"机器学习","interpretation":{"copy":"Authors' conclusion独立作者解读","paused":false}}
DETAIL en 94000005 {"title":"Shared title 5","abs":"First line of the synthetic abstract with < 4.\nSecond line \"quoted\".","study":"Synthetic design label","interpretation":{"copy":"Authors' conclusion and caveats not generated — this build leaves it blank rather than inventing. Scores only prioritize papers; they are not clinical recommendations.","paused":false}}
POOL en {"title":"Off-pool independent title","status":"Publication status · not checked"}
PROVIDER long en {"hasRaw":false,"consoleLeak":false,"matchedRequest":true,"text":"Failed: AI service returned HTTP 401: Review provider said [key] is rejected."}
PROVIDER long zh {"hasRaw":false,"consoleLeak":false,"matchedRequest":true,"text":"失败：AI 服务返回 HTTP 401：Review provider said [key] is rejected."}
PROVIDER short en {"hasRaw":true,"consoleLeak":false,"matchedRequest":true,"text":"Failed: AI service returned HTTP 401: Review provider said [synthetic credential] is rejected."}
PROVIDER short zh {"hasRaw":true,"consoleLeak":false,"matchedRequest":true,"text":"失败：AI 服务返回 HTTP 401：Review provider said [synthetic credential] is rejected."}
CASE_PAGE_ERRORS 0
LAYOUT_COMPARE {"before":true,"filtered":true,"chips":false,"store":true}
REAL_SUMMARY {"records":24,"home":12,"history":12,"loaded":1956,"checks":432,"failures":[],"pageErrors":0}
     cleanup | browser pid=52548 exitCode=null signalCode=SIGTERM | 带 profile 标记的进程：收尾前=52548,65892,40328,18268,50692,55696,15004,44196 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
EXIT=0 SIGNAL=null ELAPSED_S=1002.15
```

`browser-verified.stdout.txt`

```text
REAL 43106948 zh home 2026-11-30 paused=true fields=title,study_type,zone,score_source,abstract
REAL 43106771 zh home 2026-11-30 paused=true fields=title,study_type,zone,score_source,abstract
REAL 43106649 zh home 2026-11-30 paused=true fields=title,study_type,zone,score_source,abstract
REAL 43107504 zh home 2026-11-30 paused=true fields=title,study_type,zone,score_source,abstract
REAL 43107247 zh home 2026-11-30 paused=true fields=title,study_type,zone,score_source,abstract
REAL 43106571 zh home 2026-11-30 paused=false fields=title,study_type,ai_note,zone,score_source,abstract,authors_conclusion
REAL 43107408 zh home 2026-11-30 paused=true fields=title,study_type,zone,score_source,abstract
REAL 43106549 zh home 2026-11-30 paused=false fields=title,study_type,ai_note,zone,score_source,abstract,authors_conclusion
REAL 43107227 zh home 2026-11-30 paused=true fields=title,study_type,zone,score_source,abstract
REAL 43106556 zh home 2026-11-30 paused=false fields=title,study_type,ai_note,zone,score_source,abstract,authors_conclusion
REAL 43106892 zh home 2026-11-30 paused=true fields=title,study_type,zone,score_source,abstract
REAL 43106621 zh home 2026-11-30 paused=true fields=title,study_type,zone,score_source,abstract
REAL 42866146 zh archive 2026-10-15 paused=false fields=study_type,zone,score_source,title,abstract
REAL 42841858 zh archive 2026-10-18 paused=false fields=study_type,zone,score_source,title,abstract
REAL 42902489 zh archive 2026-10-22 paused=false fields=study_type,zone,score_source,title,abstract
REAL 42915230 zh archive 2026-10-24 paused=true fields=title,study_type,zone,score_source,abstract
REAL 42946213 zh archive 2026-10-29 paused=false fields=title,study_type,authors_conclusion,ai_note,zone,score_source,abstract
REAL 42972085 zh archive 2026-11-04 paused=true fields=title,study_type,zone,score_source,abstract
REAL 42997187 zh archive 2026-11-09 paused=true fields=title,study_type,zone,score_source,abstract
REAL 43013707 zh archive 2026-11-12 paused=false fields=study_type,zone,score_source,title,abstract
REAL 43034002 zh archive 2026-11-16 paused=true fields=title,study_type,zone,score_source,abstract
REAL 43051668 zh archive 2026-11-20 paused=false fields=title,study_type,authors_conclusion,ai_note,zone,score_source,jsub,abstract
REAL 43080409 zh archive 2026-11-26 paused=true fields=title,study_type,zone,score_source,abstract
REAL 43105581 zh archive 2026-11-29 paused=false fields=title,study_type,ai_note,zone,score_source,abstract,authors_conclusion
REAL 43106948 en home 2026-11-30 paused=true fields=zone,score_source,study_type
REAL 43106771 en home 2026-11-30 paused=true fields=zone,score_source,study_type
REAL 43106649 en home 2026-11-30 paused=true fields=zone,score_source,study_type
REAL 43107504 en home 2026-11-30 paused=true fields=zone,score_source,study_type
REAL 43107247 en home 2026-11-30 paused=true fields=zone,score_source,study_type
REAL 43106571 en home 2026-11-30 paused=false fields=authors_conclusion,zone,score_source,study_type,ai_note
REAL 43107408 en home 2026-11-30 paused=true fields=zone,score_source,study_type
REAL 43106549 en home 2026-11-30 paused=false fields=authors_conclusion,zone,score_source,study_type,ai_note
REAL 43107227 en home 2026-11-30 paused=true fields=zone,score_source,study_type
REAL 43106556 en home 2026-11-30 paused=false fields=authors_conclusion,zone,score_source,study_type,ai_note
REAL 43106892 en home 2026-11-30 paused=true fields=zone,score_source,study_type
REAL 43106621 en home 2026-11-30 paused=true fields=zone,score_source,study_type
REAL 42866146 en archive 2026-10-15 paused=false fields=study_type,zone,score_source
REAL 42841858 en archive 2026-10-18 paused=false fields=study_type,zone,score_source
REAL 42902489 en archive 2026-10-22 paused=false fields=study_type,zone,score_source
REAL 42915230 en archive 2026-10-24 paused=true fields=zone,score_source,study_type
REAL 42946213 en archive 2026-10-29 paused=false fields=zone,score_source,study_type,authors_conclusion,ai_note
REAL 42972085 en archive 2026-11-04 paused=true fields=zone,score_source,study_type
REAL 42997187 en archive 2026-11-09 paused=true fields=zone,score_source,study_type
REAL 43013707 en archive 2026-11-12 paused=false fields=study_type,zone,score_source
REAL 43034002 en archive 2026-11-16 paused=true fields=zone,score_source,study_type
REAL 43051668 en archive 2026-11-20 paused=false fields=zone,score_source,jsub,study_type,authors_conclusion,ai_note
REAL 43080409 en archive 2026-11-26 paused=true fields=zone,score_source,study_type
REAL 43105581 en archive 2026-11-29 paused=false fields=authors_conclusion,zone,score_source,study_type,ai_note
```

`browser-verified.stdout.txt`

```text
LAYOUT before {"before":{"order":[["pmid_94000001","queue-btn selected"],["pmid_94000002","queue-btn "],["pmid_94000003","queue-btn "],["pmid_94000004","queue-btn "],["pmid_94000005","queue-btn "],["pmid_94000006","queue-btn "]],"scope":[["pmid_94000001",null],["pmid_94000002",null],["pmid_94000003",null],["pmid_94000004",null],["pmid_94000005",null],["pmid_94000006",null]],"attrs":["overview","false"],"structure":[["DIV","detail-inner "],["DIV","detail-journal"],["DIV","interpretation"],["DIV","detail-actions"],["DETAILS","meta-fold"],["DIV","detail-nav"]]},"filtered":{"order":[["pmid_94000003","queue-btn selected"]],"scope":[["pmid_94000001",null],["pmid_94000002",null],["pmid_94000003",null],["pmid_94000004",null],["pmid_94000005",null],["pmid_94000006",null]],"attrs":["overview","true"],"structure":[["DIV","detail-inner "],["DIV","detail-journal"],["DIV","interpretation"],["DIV","detail-actions"],["DETAILS","meta-fold"],["DIV","detail-nav"]]},"chips":[["pmid_94000001","RCT"],["pmid_94000002","队列 / 观察"],["pmid_94000003","综述 / Meta"],["pmid_94000004","AI / 数字"],["pmid_94000005","队列 / 观察"],["pmid_94000006","其他设计"]],"store":{"thoradar.view.v1":"{\"v\":1,\"jcat\":null,\"gsec\":null,\"gsecFolded\":[],\"tiers\":[\"A\",\"B\",\"C\",\"D\",\"S\"],\"days\":1,\"dark\":false,\"jcatFolded\":[\"8\"]}"}}
LAYOUT after {"before":{"order":[["pmid_94000001","queue-btn selected"],["pmid_94000002","queue-btn "],["pmid_94000003","queue-btn "],["pmid_94000004","queue-btn "],["pmid_94000005","queue-btn "],["pmid_94000006","queue-btn "]],"scope":[["pmid_94000001",null],["pmid_94000002",null],["pmid_94000003",null],["pmid_94000004",null],["pmid_94000005",null],["pmid_94000006",null]],"attrs":["overview","false"],"structure":[["DIV","detail-inner "],["DIV","detail-journal"],["DIV","interpretation"],["DIV","detail-actions"],["DETAILS","meta-fold"],["DIV","detail-nav"]]},"filtered":{"order":[["pmid_94000003","queue-btn selected"]],"scope":[["pmid_94000001",null],["pmid_94000002",null],["pmid_94000003",null],["pmid_94000004",null],["pmid_94000005",null],["pmid_94000006",null]],"attrs":["overview","true"],"structure":[["DIV","detail-inner "],["DIV","detail-journal"],["DIV","interpretation"],["DIV","detail-actions"],["DETAILS","meta-fold"],["DIV","detail-nav"]]},"chips":[["pmid_94000001","RCT"],["pmid_94000002","队列 / 观察"],["pmid_94000003","综述 / 荟萃分析"],["pmid_94000004","AI / 数字"],["pmid_94000005","队列 / 观察"],["pmid_94000006","其他设计"]],"store":{"thoradar.view.v1":"{\"v\":1,\"jcat\":null,\"gsec\":null,\"gsecFolded\":[],\"tiers\":[\"A\",\"B\",\"C\",\"D\",\"S\"],\"days\":1,\"dark\":false,\"jcatFolded\":[\"8\"]}"}}
```

<a id="raw-source"></a>

### 源码与订阅对拍

`blobs-retry.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/blobs.py
EXACT init equal True bytes 110 110 sha256 f253bf84f3e0101f9b8f699f60167cfeaedd1a14716b5000ca4d83ec0a93ad17 const INJECTED_PAPERS=Array.isArray(SITE_DATA.papers)?SITE_DATA.papers:[];
BLOB 1285d91 166887 954577c5d01c7535 2026-11-29 39 0
BLOB 59ef693 65414 aa3cdb9f155948a3 2026-11-30 12 0
BLOB 2b43769 166887 954577c5d01c7535 2026-11-29 39 0
BLOB 1452321 166887 954577c5d01c7535 2026-11-29 39 0
BLOB 713c495 166887 954577c5d01c7535 2026-11-29 39 0
BLOB c145e3c 166887 954577c5d01c7535 2026-11-29 39 0
BLOB 14cde0d 65414 aa3cdb9f155948a3 2026-11-30 12 0
BLOB HEAD 65414 aa3cdb9f155948a3 2026-11-30 12 0
EXIT=0 SIGNAL=null ELAPSED_S=2.94
```

`source-data.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/source-data.py
SOURCE inWindow/mergePapers bytes 768 768 equal True sha256 c47dced561f27482ef526aa3168b1821ddd00cd8248f08138cf3c945f9e7eb4d
LEGACY 0 example_pmids []
STATES {'<missing>': 56, 'full': 1068, 'degraded': 832}
REDACTION 1285d91 if(key&&key.length>=8)s=s.split(key).join('[key]');   // 太短的 Key（本地网关常用的 x／none 之类占位串）不抹：分不清是钥匙还是正文，抹了会把正文打烂
REDACTION HEAD if(key&&key.length>=8)s=s.split(key).join('[key]');   // 太短的 Key（本地网关常用的 x／none 之类占位串）不抹：分不清是钥匙还是正文，抹了会把正文打烂
EXIT=0 SIGNAL=null ELAPSED_S=5.50
```

`subscription-retry.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/subscription.py
BYTE feed.xml 22880 fb3a10f3e5305f9a7362ecb719c89110b2cdffaff9739188150b3e95842c3a73 old_plain_vs_new_plain True old_plain_vs_new_i18n True old_plain_vs_old_i18n True
BYTE api/v1/daily.json 48770 46b843d507449c086d702a7c4983c37d302f25d9c83077bf04aeb0381f583241 old_plain_vs_new_plain True old_plain_vs_new_i18n True old_plain_vs_old_i18n False
BYTE api/v1/weekly.json 1141165 9afcae7c64ef13962a0d3eb50b314678a12ed7cd8b3cb9442178991975a90c27 old_plain_vs_new_plain True old_plain_vs_new_i18n True old_plain_vs_old_i18n False
BYTE api/v1/monthly.json 5035686 191406598871a8d356111e6d134a11a35ac4dcdb7ab00f34703fd5b61241da3e old_plain_vs_new_plain True old_plain_vs_new_i18n True old_plain_vs_old_i18n False
BYTE thoradar-skill/README.md 1066 4385fc555a26ced78a8a25fbf7b262783706c2f002b115de851f83f457d90a39 old_plain_vs_new_plain True old_plain_vs_new_i18n True old_plain_vs_old_i18n True
CONSUMER compose_digest unchanged True
CONSUMER compose_feishu unchanged True
CONSUMER category_weekly unchanged True
UNSAMPLED 43105567 missing zh.abstract 43105581 wrong-language zh.abstract first_four ['42866146', '42865789', '42869886', '42869495']
EXIT=0 SIGNAL=null ELAPSED_S=4.60
```

<a id="raw-workflow"></a>

### 工作流模拟

`nightly-retry.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/nightly-retry.py
RETRY daily_thoradar.yml 0 1
SIM self-test 0
SIM regression 1
::warning::工程回归有漏拦/误拦，见 data/regression/report.json（不阻断当日发布，人工看板跟进）
SIM engine thoradar_engine.py code=0
SIM next_step_reachable
RETRY_EXIT 0
RETRY daily_thoradar.yml 1 0
SIM self-test 0
SIM regression 1
::warning::工程回归有漏拦/误拦，见 data/regression/report.json（不阻断当日发布，人工看板跟进）
SIM engine thoradar_engine.py code=1
::warning::首次运行失败，5 分钟后自动重试一次
SIM sleep 300
SIM engine thoradar_engine.py code=0
SIM next_step_reachable
RETRY_EXIT 0
RETRY daily_thoradar.yml 1 1
SIM self-test 0
SIM regression 1
::warning::工程回归有漏拦/误拦，见 data/regression/report.json（不阻断当日发布，人工看板跟进）
SIM engine thoradar_engine.py code=1
::warning::首次运行失败，5 分钟后自动重试一次
SIM sleep 300
SIM engine thoradar_engine.py code=1
RETRY_EXIT 1
RETRY daily_thoradar.yml 2 1
SIM self-test 0
SIM regression 1
::warning::工程回归有漏拦/误拦，见 data/regression/report.json（不阻断当日发布，人工看板跟进）
SIM engine thoradar_engine.py code=2
::warning::首次运行失败，5 分钟后自动重试一次
SIM sleep 300
SIM engine thoradar_engine.py code=1
RETRY_EXIT 1
RETRY mesh_backstop.yml 0 1
SIM self-test 0
SIM engine thoradar_engine.py --mesh-backstop 90 code=0
SIM next_step_reachable
RETRY_EXIT 0
RETRY mesh_backstop.yml 1 0
SIM self-test 0
SIM engine thoradar_engine.py --mesh-backstop 90 code=1
::warning::MeSH 兜底首跑失败，5 分钟后自动重试一次
SIM sleep 300
SIM engine thoradar_engine.py --mesh-backstop 90 code=0
SIM next_step_reachable
RETRY_EXIT 0
RETRY mesh_backstop.yml 1 1
SIM self-test 0
SIM engine thoradar_engine.py --mesh-backstop 90 code=1
::warning::MeSH 兜底首跑失败，5 分钟后自动重试一次
SIM sleep 300
SIM engine thoradar_engine.py --mesh-backstop 90 code=1
RETRY_EXIT 1
RETRY mesh_backstop.yml 2 1
SIM self-test 0
SIM engine thoradar_engine.py --mesh-backstop 90 code=2
::warning::MeSH 兜底首跑失败，5 分钟后自动重试一次
SIM sleep 300
SIM engine thoradar_engine.py --mesh-backstop 90 code=1
RETRY_EXIT 1
EXIT=0 SIGNAL=null ELAPSED_S=0.64
```

`backfill-workflow.stdout.txt`

```text
$ E:/Python/python.exe -B D:/claude-tmp/T1130-I18N-V1-44bd734f45/workflow.py
FLOW fixedcardinality round_minutes 45 max_rounds 4
SIM git config user.name thoradar-bot
SIM git config user.email bot@thoradar.local
SIM engine round=1 requested_minutes=45
round 1: exit 3, translated papers 1 -> 1
SIM git add data/paper_i18n.json
SIM git commit -q -m chore(i18n): 补历史进度 第 1 轮 [skip ci]
SIM git pull --rebase
SIM git push
::error::第 1 轮没有任何文献补齐（1 -> 1），不再续轮；原因见上面「本轮未齐」各行
::error::补历史没有做完（退出码 4：3＝本轮到点仍有剩余，4＝某一轮没有进展，1＝程序出错）
FLOW EXIT fixedcardinality 4
FLOW empty round_minutes 45 max_rounds 4
SIM git config user.name thoradar-bot
SIM git config user.email bot@thoradar.local
SIM engine round=1 requested_minutes=45
round 1: exit 0, translated papers 0 -> 0
SIM git add data/paper_i18n.json
SIM pathspec data/paper_i18n.json has no file
FLOW EXIT empty 128
FLOW four90 round_minutes 90 max_rounds 4
SIM git config user.name thoradar-bot
SIM git config user.email bot@thoradar.local
SIM engine round=1 requested_minutes=90
round 1: exit 3, translated papers 0 -> 1
SIM git add data/paper_i18n.json
SIM git commit -q -m chore(i18n): 补历史进度 第 1 轮 [skip ci]
SIM git pull --rebase
SIM git push
SIM engine round=2 requested_minutes=90
round 2: exit 3, translated papers 1 -> 2
SIM git add data/paper_i18n.json
SIM git commit -q -m chore(i18n): 补历史进度 第 2 轮 [skip ci]
SIM git pull --rebase
SIM git push
SIM engine round=3 requested_minutes=90
round 3: exit 3, translated papers 2 -> 3
SIM git add data/paper_i18n.json
SIM git commit -q -m chore(i18n): 补历史进度 第 3 轮 [skip ci]
SIM git pull --rebase
SIM git push
SIM engine round=4 requested_minutes=90
round 4: exit 3, translated papers 3 -> 4
SIM git add data/paper_i18n.json
SIM git commit -q -m chore(i18n): 补历史进度 第 4 轮 [skip ci]
SIM git pull --rebase
SIM git push
::error::补历史没有做完（退出码 3：3＝本轮到点仍有剩余，4＝某一轮没有进展，1＝程序出错）
FLOW EXIT four90 3
DECLARED_MINUTES 360 JOB_CAP_MINUTES 200
FLOW conflict round_minutes 45 max_rounds 4
SIM git pull --rebase
SIM offline regeneration
SIM git add index.html data/
SIM git commit -q -m chore(i18n): 90 天窗口两种语言补齐，重生成首页与窗口档案 [skip ci]
SIM git pull --rebase
SIM CONFLICT (content): Merge conflict in index.html after a daily writer wins
FLOW EXIT conflict 1
<<<<<<< regen.html
const SITE_DATA = {"day":"2026-11-29","i18n":true};
=======
const SITE_DATA = {"day":"2026-11-30","i18n":true};
>>>>>>> daily.html
MERGE_FILE_EXIT 1
EXIT=0 SIGNAL=null ELAPSED_S=51.77
```

<a id="raw-suite"></a>

### 回归套件

`self-test.stdout.txt`

```text
$ E:/Python/python.exe -B thoradar_engine.py --self-test
[14:38:27] === 自测全部通过 ===
EXIT=0 SIGNAL=null ELAPSED_S=0.33
```

`pytest.stdout.txt`

```text
$ E:/Python/python.exe -B -m pytest -q -p no:cacheprovider tests
E         ✗ 硬数字: 席定钉正本不可达 D:\workbench\thoradar-journal-class\classify.py——书码对拍失眼即停（四.6）
>           self.fail(f"席定钉正本不可达：{CLASSIFY_PY} 不存在——书码对拍失眼即停（四.6 fail-closed）")
E           AssertionError: 席定钉正本不可达：D:\workbench\thoradar-journal-class\classify.py 不存在——书码对拍失眼即停（四.6 fail-closed）
FAILED tests/test_gate_files.py::ExportReconcileTests::test_reconcile_current_zero_drift
FAILED tests/test_pin_guard.py::PinGuardTests::test_judgment_pins_42_in_classify_py
2 failed, 179 passed, 3 subtests passed in 39.18s
EXIT=1 SIGNAL=null ELAPSED_S=40.81
```

`verify-source.stdout.txt`

```text
$ node tests/smooth/verify-source.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/verify-source.json --ci
PASS official-data {"name":"official-data","pass":true,"briefingDate":"2026-11-30","paperCount":12,"candidateSha256":"73b6dfa702beb5f78a2e38dd5fd29ac271e69eb25ef1bce4a6f2e1f003d2fab7"}
PASS official-paper-initialization {"name":"official-paper-initialization","pass":true,"baselineSha256":"f253bf84f3e0101f9b8f699f60167cfeaedd1a14716b5000ca4d83ec0a93ad17","candidateSha256":"f253bf84f3e0101f9b8f699f60167cfeaedd1a14716b5000ca4d83ec0a93ad17"}
PASS official-window-and-merge {"name":"official-window-and-merge","pass":true,"baselineSha256":"6aba436d17874eac447eb7e35be557de612ca9a7985f97ad262ad9e75e08c795","candidateSha256":"6aba436d17874eac447eb7e35be557de612ca9a7985f97ad262ad9e75e08c795"}
PASS write-scope {"name":"write-scope","pass":true,"tracked":[],"untracked":[],"outOfScope":[]}
PASS node-syntax-and-git-diff-check {"name":"node-syntax-and-git-diff-check","pass":true,"syntax":["sw.js","sw-retire.js","tests/smooth/verify-s1.mjs","tests/smooth/verify-s2.mjs","tests/smooth/run-regressions.mjs","tests/smooth/verify-source.mjs","tests/smooth/official-data.mjs","tests/smooth/prepare-ci-ux-baseline.mjs","tests/ux/ux_probe.mjs"]}
EXIT=0 SIGNAL=null ELAPSED_S=1.95
```

`verify-deploy.stdout.txt`

```text
$ node tests/smooth/verify-deploy.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/verify-deploy.json
PASS Windows Node 24 gate runs the real checks in order before the same revision deploys
FAIL stale www worker is polled before the retirement worker verifies: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL main-domain CDN can take six minutes with two 5s sleeps followed by nine 40s sleeps: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL post-publish verification rejects www-root-200: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL post-publish verification rejects head-error: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL post-publish verification rejects www-active-worker: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL post-publish verification rejects www-worker-html: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL post-publish verification rejects www-worker-redirect: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL HTTPS origin preflight rejects 304 and blocks CDN refresh: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
SUMMARY {"passed":24,"failed":8}
EXIT=1 SIGNAL=null ELAPSED_S=815.10
```

`verify-deploy-retry.stdout.txt`

```text
$ node tests/smooth/verify-deploy.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/verify-deploy-retry.json
PASS Windows Node 24 gate runs the real checks in order before the same revision deploys
FAIL normal uploads workers then index, refreshes only four main URLs and verifies both domains: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL retire uploads workers then index, refreshes only four main URLs and verifies both domains: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL CRLF checkout still verifies against the Git blobs: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL unreadable Git blob fails before public object verification: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL CDN refresh-retry uses at most one retry and requires a task ID: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL CDN missing-task-id uses at most one retry and requires a task ID: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL stale www worker is polled before the retirement worker verifies: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL main-domain CDN can take six minutes with two 5s sleeps followed by nine 40s sleeps: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL post-publish verification rejects www-root-200: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL post-publish verification rejects www-index-200: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL post-publish verification rejects www-redirect-302: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL post-publish verification rejects www-redirect-wrong-location: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL post-publish verification rejects www-redirect-lost-query: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL post-publish verification rejects www-redirect-wrong-host: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL post-publish verification rejects homepage-octet-stream-root with the correct blob MD5: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
FAIL post-publish verification rejects homepage-octet-stream-index with the correct blob MD5: spawnSync C:\Program Files\Git\bin\bash.exe ETIMEDOUT
```

`verify-deploy-isolated.stdout.txt`

```text
$ node tests/smooth/verify-deploy.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/verify-deploy-isolated.json
PASS Windows Node 24 gate runs the real checks in order before the same revision deploys
SUMMARY {"passed":32,"failed":0}
EXIT=0 SIGNAL=null ELAPSED_S=230.49
```

`verify-s1.stdout.txt`

```text
$ node tests/smooth/verify-s1.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/verify-s1.json
SUMMARY {"passed":9,"failed":0,"endedAt":"2026-11-30T06:38:35.146Z"}
EXIT=0 SIGNAL=null ELAPSED_S=10.50
```

`verify-s2.stdout.txt`

```text
$ node tests/smooth/verify-s2.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/verify-s2.json
SUMMARY {"passed":24,"failed":0}
EXIT=0 SIGNAL=null ELAPSED_S=38.10
```

`verify-s3.stdout.txt`

```text
$ node tests/smooth/verify-s3.mjs D:/claude-tmp/T1130-I18N-V1-44bd734f45/verify-s3.json
     cleanup | browser pid=66356 exitCode=0 signalCode=null | 带 profile 标记的进程：收尾前=无 | 主进程结束后残留=无 | 逐 PID 结束=无 | 复查仍存活=无
SUMMARY {"passed":9,"failed":0}
EXIT=0 SIGNAL=null ELAPSED_S=16.66
```

`ux.stdout.txt`

```text
$ node tests/ux/ux_probe.mjs --target index.html --base HEAD
==== UX PROBE [run] SUMMARY 46 PASS / 0 FAIL：F2a ✓  F2b ✓  F2c ✓  F2d ✓  F2e ✓  F2f ✓  F2g ✓  F2h ✓  F3a ✓  F3b ✓  F3b2 ✓  F3c ✓  F3d ✓  F3e ✓  F4a ✓  F4b ✓  F4c ✓  F4d ✓  F4e ✓  F5a ✓  F5b ✓  F5c ✓  F5d ✓  F5e ✓  F6a ✓  F6b ✓  F7a ✓  F7b ✓  F7c ✓  F7d ✓  F7e ✓  F10a ✓  F10b ✓  F10c ✓  F10d ✓  F11a ✓  F11b ✓  F11c ✓  F11d ✓  F9a ✓  F9b ✓  F9c ✓  F8a ✓  F8b ✓  F8c ✓  F8d ✓ ====
EXIT=0 SIGNAL=null ELAPSED_S=193.00
```

`aicls.stdout.txt`

```text
$ node tests/aicls/aicls_regress.mjs --target index.html --baseline HEAD
FAIL R08 检索框输入一个词（当场挑：搜得到、但搜不全）
     · 场景自检 基线 {"query":"Radiological","list":0,"noQuery":7}｜施工后 {"query":"Radiological","list":0,"noQuery":7}
FAIL R30 删完回概览→再重载一次
     ✗ 页面／存储快照与基线不一致：第 70 字｜基线「…queue-item \"><button class=\"queue-btn selected\" data-select=\"pmid_43106948\" aria-label=\"锁定：根治性切除肺癌术后强化影像随访（更高频率或CT为基础的策略）未改善总生存的系统评价与荟萃分析\"><spa」｜施工后「…queue-item \"><button class=\"queue-btn \" data-select=\"pmid_43018949\" aria-label=\"锁定：Izalontamab brengitecan对比化疗二线治疗复发/转移性食管鳞癌：PANKU-Esophagus01开放」
==== AICLS REGRESS [run] SUMMARY 38 PASS / 2 FAIL / 0 SKIP：R00 ✓  R01 ✓  R02 ✓  R03 ✓  R04 ✓  R05 ✓  R05b ✓  R06 ✓  R06b ✓  R07 ✓  R07b ✓  R08 ✗  R08b ✓  R09 ✓  R10 ✓  R11 ✓  R12 ✓  R13 ✓  R14 ✓  R15 ✓  R15b ✓  R15c ✓  R16 ✓  R17 ✓  R18 ✓  R19 ✓  R20 ✓  R20b ✓  R21 ✓  R22 ✓  R22b ✓  R23 ✓  R24 ✓  R25 ✓  R26 ✓  R27 ✓  R28 ✓  R29 ✓  R30 ✗  R99 ✓ ====
EXIT=1 SIGNAL=null ELAPSED_S=229.95
```

`aicls-retry.stdout.txt`

```text
$ node tests/aicls/aicls_regress.mjs --target index.html --baseline HEAD
探针崩溃：Error: 浏览器 DevTools 端口 20s 未起
EXIT=2 SIGNAL=null ELAPSED_S=31.41
```

`aicls-isolated.stdout.txt`

```text
$ node tests/aicls/aicls_regress.mjs --target index.html --baseline HEAD
FAIL R08 检索框输入一个词（当场挑：搜得到、但搜不全）
     · 场景自检 基线 {"query":"Radiological","list":0,"noQuery":7}｜施工后 {"query":"Radiological","list":0,"noQuery":7}
==== AICLS REGRESS [run] SUMMARY 39 PASS / 1 FAIL / 0 SKIP：R00 ✓  R01 ✓  R02 ✓  R03 ✓  R04 ✓  R05 ✓  R05b ✓  R06 ✓  R06b ✓  R07 ✓  R07b ✓  R08 ✗  R08b ✓  R09 ✓  R10 ✓  R11 ✓  R12 ✓  R13 ✓  R14 ✓  R15 ✓  R15b ✓  R15c ✓  R16 ✓  R17 ✓  R18 ✓  R19 ✓  R20 ✓  R20b ✓  R21 ✓  R22 ✓  R22b ✓  R23 ✓  R24 ✓  R25 ✓  R26 ✓  R27 ✓  R28 ✓  R29 ✓  R30 ✓  R99 ✓ ====
EXIT=1 SIGNAL=null ELAPSED_S=117.57
```

`poolup.stdout.txt`

```text
$ node tests/poolup/poolup_regress.mjs --target index.html --baseline HEAD
FAIL R08 检索框输入一个词（当场挑：搜得到、但搜不全）
     · 场景自检 基线 {"query":"Radiological","list":0,"noQuery":7}｜施工后 {"query":"Radiological","list":0,"noQuery":7}
==== POOLUP REGRESS [run] SUMMARY 39 PASS / 1 FAIL / 0 SKIP：R00 ✓  R01 ✓  R02 ✓  R03 ✓  R04 ✓  R05 ✓  R05b ✓  R06 ✓  R06b ✓  R07 ✓  R07b ✓  R08 ✗  R08b ✓  R09 ✓  R10 ✓  R11 ✓  R12 ✓  R13 ✓  R14 ✓  R15 ✓  R15b ✓  R15c ✓  R16 ✓  R17 ✓  R18 ✓  R19 ✓  R20 ✓  R20b ✓  R21 ✓  R22 ✓  R22b ✓  R23 ✓  R24 ✓  R25 ✓  R26 ✓  R27 ✓  R28 ✓  R29 ✓  R30 ✓  R99 ✓ ====
EXIT=1 SIGNAL=null ELAPSED_S=230.43
```

<a id="raw-process"></a>

### PID 清理

`startup-cleanup.stdout.txt`

```text
STARTUP_FAILURE_PROFILE=thoradar-i18n-yEj29B
PID=66648 PROFILE_VERIFIED=1
PID=66648 EXISTS_AFTER=1
PID=8864 PROFILE_VERIFIED=1
PID=8864 EXISTS_AFTER=0
PID=35572 EXISTS_AFTER=0
PID=57984 EXISTS_AFTER=0
PID=34616 EXISTS_AFTER=0
PID=69312 EXISTS_AFTER=0
PID=41128 EXISTS_AFTER=0
PID=59432 EXISTS_AFTER=0
REMAINING=0
```

`startup-retry-cleanup.stdout.txt`

```text
STARTUP_FAILURE_PROFILE=thoradar-i18n-wIP6g9
PID=55476 PROFILE_VERIFIED=1
PID=46888 PROFILE_VERIFIED=1
PID=55476 EXISTS_AFTER=0
PID=46888 EXISTS_AFTER=0
PID=21988 EXISTS_AFTER=0
PID=48096 EXISTS_AFTER=0
PID=66412 EXISTS_AFTER=0
PID=32944 EXISTS_AFTER=0
PID=63344 EXISTS_AFTER=0
PID=9948 EXISTS_AFTER=0
REMAINING=0
```

`review-process-final.stdout.txt`

```text
PID=8864 EXISTS_AFTER=0 MATCHES_REVIEW=0
PID=34616 EXISTS_AFTER=0 MATCHES_REVIEW=0
PID=35572 EXISTS_AFTER=0 MATCHES_REVIEW=0
PID=41128 EXISTS_AFTER=0 MATCHES_REVIEW=0
PID=57984 EXISTS_AFTER=0 MATCHES_REVIEW=0
PID=59432 EXISTS_AFTER=0 MATCHES_REVIEW=0
PID=66648 EXISTS_AFTER=0 MATCHES_REVIEW=0
PID=69312 EXISTS_AFTER=0 MATCHES_REVIEW=0
CHROME_MATCHING_REVIEW_ROOT=0
```

### 重跑隔离用例

从复核工作树根目录把下方脚本展开到新的系统临时子目录。脚本名取注释里的文件名。历史窗口、订阅对拍、档案哨兵和浏览器抽样依次使用相同临时目录。工作流模拟以本地 shell 函数代替 Git 工作流命令，只对三份临时 HTML 使用真实 Git 的文件合并算法。

```powershell
$reviewTemp = Join-Path ([System.IO.Path]::GetTempPath()) ('T1130-I18N-V1-replay-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $reviewTemp | Out-Null
New-Item -ItemType Directory -Path (Join-Path $reviewTemp 'fixtures') | Out-Null
$reviewText = Get-Content -Raw -LiteralPath 'docs/tasks/T1130-I18N/v-int-report.md' -Encoding UTF8
$reviewFence = [string][char]96 * 3
$reviewRegex = '(?ms)^<!-- script: (?<name>[a-z0-9_.-]+) -->\r?\n' + $reviewFence + '[^\r\n]*\r?\n(?<code>.*?)\r?\n' + $reviewFence + '$'
foreach ($reviewMatch in [Regex]::Matches($reviewText,$reviewRegex)) {
  $reviewScript = Join-Path $reviewTemp $reviewMatch.Groups['name'].Value
  [IO.File]::WriteAllText($reviewScript,$reviewMatch.Groups['code'].Value)
}
node "$reviewTemp/run.cjs" i18n-fixtures node tests/i18n/fixtures.mjs "$reviewTemp/fixtures"
node "$reviewTemp/run.cjs" mutations node "$reviewTemp/mutate.mjs"
node "$reviewTemp/run.cjs" engine-corpus E:/Python/python.exe -B "$reviewTemp/engine.py" corpus
node "$reviewTemp/run.cjs" subscription-retry E:/Python/python.exe -B "$reviewTemp/subscription.py"
node "$reviewTemp/run.cjs" browser-verified node "$reviewTemp/browser.mjs"

```

<details>
<summary>run.cjs</summary>

<!-- script: run.cjs -->
```javascript
const { spawn } = require('node:child_process');
const { createWriteStream, mkdirSync } = require('node:fs');
const { join } = require('node:path');
const root = __dirname;
const [tag, exe, ...args] = process.argv.slice(2);
const tmp = tag.startsWith('i18n-') || tag === 'fixtures' ? root : join(root, 'tmp-' + tag);
mkdirSync(tmp, { recursive: true });
const log = createWriteStream(join(root, tag + '.stdout.txt'), { flags: 'wx', encoding: 'utf8' });
const env = {};
for (const name of ['PATH','SystemRoot','windir','ComSpec','PATHEXT','ProgramFiles','ProgramFiles(x86)','ProgramW6432','ProgramData','USERPROFILE','LOCALAPPDATA','APPDATA','HOMEDRIVE','HOMEPATH','PROCESSOR_ARCHITECTURE','NUMBER_OF_PROCESSORS','OS','SYSTEMDRIVE','PSModulePath']) {
  if (process.env[name] !== undefined) env[name] = process.env[name];
}
Object.assign(env, { TEMP: tmp, TMP: tmp, RUNNER_TEMP: tmp, PYTHONDONTWRITEBYTECODE: '1', PYTHONIOENCODING: 'utf-8',
  GIT_TERMINAL_PROMPT: '0', XREV_SCRATCH: join(tmp,'ux'), AICLS_SCRATCH: join(tmp,'aicls'), POOLUP_SCRATCH: join(tmp,'poolup') });
const command = [exe, ...args].map(s => s.includes(' ') ? JSON.stringify(s) : s).join(' ');
log.write('$ ' + command + '\n');
const start = Date.now();
const child = spawn(exe, args, { env, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
for (const stream of [child.stdout, child.stderr]) stream.on('data', chunk => log.write(chunk));
child.on('error', error => log.write(String(error) + '\n'));
child.on('close', (code, signal) => {
  const elapsed = ((Date.now() - start) / 1000).toFixed(2);
  const summary = 'EXIT=' + code + ' SIGNAL=' + signal + ' ELAPSED_S=' + elapsed;
  log.end('\n' + summary + '\n', () => {
    console.log(tag + ' ' + summary);
    process.exitCode = code === 0 ? 0 : (code ?? 99);
  });
});
```

</details>

<details>
<summary>engine.py</summary>

<!-- script: engine.py -->
```python
from collections import Counter
from datetime import date
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError
import json
import os
import re
import shutil
import sys
import uuid
import threading
import time

repo = Path.cwd()
sys.path.insert(0, str(repo))
import thoradar_engine as eng

scratch = Path(__file__).resolve().parent
scenario = sys.argv[1]
stage = scratch / ("engine-" + scenario)
stage.mkdir()
eng.DATA_DIR = stage / "data"
eng.INDEX_HTML = stage / "index.html"
eng.STATUS_FILE = eng.DATA_DIR / "status.json"
archive = eng.DATA_DIR / "archive"
archive.mkdir(parents=True)
eng.bj_today = lambda: date(2026, 11, 30)
day, yesterday = "2026-11-30", "2026-11-29"
eng.dualbridge.load_breaker = lambda: None
eng.recheck_stale_statuses = lambda *_args: None
eng.llm_prescreen = lambda _llm, articles: articles
eng.llm_score_one = lambda *_args: {"title_zh": "独立复核题名", "study_type": "随机试验",
                                    "authors_conclusion": "作者报告效果相近。", "ai_note": "尚需追加验证。",
                                    "category": "surgery", "score_clinical": 82}
eng.SCOPE_GATE_MODE = "shadow"

def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf8")

def stat(kind="ok", note="", known=True):
    return {"kind": kind, "note": note, "impact_known": known, "notice_ref": "", "notice_pmid": ""}

def hist(pmid, date_tag=yesterday, **extras):
    return {"pmid": str(pmid), "id": "pmid_" + str(pmid), "briefing_date": date_tag,
            "pub_date": date_tag, "title_en": f"An independent paper {pmid}",
            "title_zh": "独立复核研究", "abstract_en": f"Independent abstract for record {pmid}.",
            "publish_state": "full", "status": stat(), "score_total": 85,
            "study_type": "Retrospective cohort", "journal_abbr": "J Thorac Oncol",
            "jsub": [], "category": "surgery", **{}} | extras

def fresh(pmid):
    return {"pmid": str(pmid), "title_en": f"Independent study {pmid}",
            "abstract_en": f"This is a thoracic surgery cohort for record {pmid}.",
            "status": stat(), "iso_abbr": "J Thorac Oncol", "journal_title": "Journal of Thoracic Oncology",
            "p_issn": "", "e_issn": "", "issn_linking": "", "nlm_id": "", "authors": ""}

class Collector:
    batch = []
    def fetch_journal_toc(self, *_args, **_kwargs):
        return [a["pmid"] for a in self.batch], {}, 0
    def efetch_articles(self, pmids):
        return [a.copy() for a in self.batch if a["pmid"] in pmids]
    def esearch_pmids(self, *_args, **_kwargs):
        return [a["pmid"] for a in self.batch]

eng.Collector = Collector
orig_client = eng.LLMClient
def fake_client():
    client = orig_client()
    client.key = uuid.uuid4().hex
    client.base = "https://model.invalid/v1"
    client.model = "fake-review"
    return client
eng.LLMClient = fake_client
mode = "good"
started, finished = [], []
release = threading.Event()

def fake_http(req, timeout):
    assert req.full_url == "https://model.invalid/v1/chat/completions"
    requested = json.loads(json.loads(req.data)["messages"][-1]["content"])
    source = requested.get("zh.abstract", "")
    identifier = (re.findall(r"\b93\d{6}\b", source) or ["corpus"])[0]
    started.append(identifier)
    if mode == "429":
        raise HTTPError(req.full_url, 429, "simulated throttling", {}, None)
    if mode == "deadline" and not identifier.endswith("01"):
        release.wait(3)
    wrong = mode == "wrong" or (mode == "partial" and identifier == "93000002")
    translated = {}
    for key, original in requested.items():
        signature = sha256(original.encode()).hexdigest()[:12]
        if key.startswith("zh."):
            translated[key] = ("This is entirely English prose from the fake model."
                if wrong else "独立测试用译文，逐字段核对 " + signature + "。")
        else:
            translated[key] = ("纯中文应答" if mode == "wrong" else
                "Este artículo presenta resultados comparables en la cohorte estudiada." if mode == "latin" else
                "English text for comparison, reference " + signature + ".")
    finished.append(identifier)
    return BytesIO(json.dumps({"choices": [{"finish_reason": "stop", "message": {
        "content": json.dumps({"translations": translated, "complete": True}, ensure_ascii=False)
    }}]}).encode())
eng.urllib.request.urlopen = fake_http

def install(rows, date_tag=yesterday, suffix=""):
    dump(archive / (date_tag + suffix + ".json"), {"briefing_date": date_tag, "funnel": {}, "papers": rows})

def before_outputs():
    shutil.copyfile(repo / "index.html", eng.INDEX_HTML)
    paths = [eng.INDEX_HTML, eng.DATA_DIR / "radar_latest.json",
             eng.DATA_DIR / f"daily_briefing_{day}.md", archive / f"{day}.json", archive / f"{day}-mesh.json"]
    paths[1].write_bytes(b'{"papers":[]}')
    paths[2].write_bytes(b"previously published briefing\n")
    return paths, digests(paths)

def digests(paths):
    return {str(path.relative_to(stage)): sha256(path.read_bytes()).hexdigest()[:16]
            if path.exists() else "absent" for path in paths}

def run(*args):
    start = time.monotonic()
    exit_code = eng.main(list(args))
    print(f"MAIN {list(args)} EXIT={exit_code} ELAPSED={time.monotonic()-start:.3f}s", flush=True)
    return exit_code

def contrast(paths, before):
    after = digests(paths)
    print("OUTPUT_SHA", json.dumps({k: {"before": before[k], "after": after[k]}
          for k in before}, sort_keys=True), flush=True)
    return after

def radar():
    return json.loads((eng.DATA_DIR / "radar_latest.json").read_text(encoding="utf8"))["papers"]

def home():
    return json.loads(re.search(r"\bconst SITE_DATA = ([^\r\n]+);",
        eng.INDEX_HTML.read_text(encoding="utf8")).group(1))

paths, before = before_outputs()

if scenario in {"all-429", "wrong-lang", "partial", "partial-mesh"}:
    Collector.batch = [fresh(93000001), fresh(93000002)]
    mode = {"all-429": "429", "wrong-lang": "wrong"}.get(scenario, "partial")
    args = ["--min-final", "0"] + (["--mesh-backstop", "90"] if scenario.endswith("mesh") else [])
    code = run(*args)
    after = contrast(paths, before)
    print("HTTP_CALLS", dict(sorted(Counter(started).items())))
    store = eng.PaperI18nStore(eng.DATA_DIR / "paper_i18n.json")
    print("FAILURE_LEDGER", json.dumps(store.failures, ensure_ascii=False))
    if mode != "partial":
        assert code == 1 and before == after and len(store.failures) == 2
        if mode == "429":
            print("RETRY same directory after code 1")
            mode = "wrong"
            assert run(*args) == 1 and before == contrast(paths, before)
    else:
        print("PUBLISHED", [p["pmid"] for p in home()["papers"]], [p["pmid"] for p in radar()])
        assert code == 0 and before != after
elif scenario == "unknown-metadata":
    note = "更正补充了随访日期。"
    row = hist(93000001, day, status=stat("corrected", note, True),
               zone="第二区待复核", jsub=["外科专刊"])
    install([row], day)
    assert run("--backfill-i18n", "--i18n-max-minutes", "1") == 0
    print("BUILD_ARCHIVE")
    assert run("--build-archive") == 0
    print("RADAR_EN", json.dumps(radar()[0]["i18n"]["en"], ensure_ascii=False))
    assert run("--regenerate-i18n") == 0
    print("HOME_EN", json.dumps(home()["papers"][0]["i18n"]["en"], ensure_ascii=False))
    contrast(paths, before)
    assert radar()[0]["i18n"]["en"]["status_note"] == note and home()["papers"][0]["i18n"]["en"]["status_note"] == note
elif scenario == "cap":
    install([hist(93000000 + i) for i in range(1, 52)])
    assert run("--min-final", "0") == 1
    assert run("--mesh-backstop", "90") == 1
    assert before == contrast(paths, before) and not started
elif scenario == "resume":
    install([hist(93000000 + i) for i in range(1, 8)])
    mode = "deadline"
    assert run("--backfill-i18n", "--i18n-max-minutes", ".012") == 3
    print("FIRST started", sorted(started), "finished", sorted(finished),
          "saved", sorted(eng.PaperI18nStore(eng.DATA_DIR / "paper_i18n.json").papers))
    print("IN_FLIGHT_AFTER_EXIT", len(started)-len(finished))
    assert before == contrast(paths, before)
    release.set()
    time.sleep(.1)
    started.clear()
    mode = "good"
    assert run("--backfill-i18n", "--i18n-max-minutes", "1") == 0
    print("RESUME requested", sorted(started), "saved", sorted(eng.PaperI18nStore(eng.DATA_DIR / "paper_i18n.json").papers))
    assert "93000001" not in started and len(started) == 6
    assert before == contrast(paths, before)
elif scenario in {"unpaused", "unpaused2"}:
    yrow = hist(93000001, authors_conclusion="作者公布中期结论。", ai_note="审核解读待验证。",
                status=stat("corrected", "原文存在更正启事；更正对结论的影响未明，解读暂停", False))
    install([yrow])
    assert run("--backfill-i18n", "--i18n-max-minutes", "1") == 0
    store = eng.PaperI18nStore(eng.DATA_DIR / "paper_i18n.json")
    fields = store.papers[yrow["pmid"]]["fields"]
    print("PAUSED_SAVED_FIELDS", sorted(fields))
    assert set(fields) == {"zh.abstract", "zh.study_type"}
    dump(eng.STATUS_FILE, {"papers": {yrow["pmid"]: stat("ok")}})
    for flag in ("--build-archive", "--regenerate-i18n"):
        assert run(flag) == 1
    assert before == contrast(paths, before)
    mode = "wrong"
    assert run("--min-final", "0") == 1
    assert before == contrast(paths, before)
    mode = "good"
    assert run("--backfill-i18n", "--i18n-max-minutes", "1") == 0
    after = eng.PaperI18nStore(eng.DATA_DIR / "paper_i18n.json").papers
    print("CACHE_SIZE", len(store.papers), "->", len(after), "FIELDS_AFTER", sorted(after[yrow["pmid"]]["fields"]))
    assert run("--regenerate-i18n") == 0
    print("UNPAUSED_EN_FIELDS", sorted(radar()[0]["i18n"]["en"]))
elif scenario == "legacy":
    row = hist(94000004, day, authors_conclusion="独立作者解读", ai_note="独立审核解读", study_type="机器学习")
    del row["publish_state"]
    install([row], day)
    assert run("--backfill-i18n", "--i18n-max-minutes", "1") == 0
    assert run("--regenerate-i18n") == 0
    projected = home()["papers"][0]
    print("LEGACY_ENGINE", json.dumps({"pmid": projected["pmid"], "publish_state": "publish_state" in projected,
           "raw_interpretation": bool(projected["authors_conclusion"] and projected["ai_note"]),
           "zh_keys": sorted(projected["i18n"]["zh"]), "en_keys": sorted(projected["i18n"]["en"])},ensure_ascii=False))
    assert all(field not in projected["i18n"][lang] for lang in ("zh","en") for field in ("authors_conclusion","ai_note"))
elif scenario == "latin":
    mode = "latin"
    row = hist(93000001, day, ai_note="等待独立证据复核。")
    install([row], day)
    assert run("--backfill-i18n", "--i18n-max-minutes", "1") == 0
    assert run("--regenerate-i18n") == 0
    observed = home()["papers"][0]["i18n"]["en"]["ai_note"]
    print("LATIN_MODEL_IN_EN", observed, "RULE_ACCEPTS", eng.i18n_language_matches("en", observed))
    assert observed.startswith("Este artículo ") and eng.i18n_language_matches("en", observed)
elif scenario == "direct":
    install([hist(93000001)])
    result = eng.build_radar_archive(out_path=eng.DATA_DIR/"radar_latest.json")
    print("DIRECT_WINDOW", len(result["papers"]), "I18N_PRESENT", "i18n" in result["papers"][0])
    assert "i18n" not in result["papers"][0]
elif scenario == "corpus":
    for path in (repo / "data" / "archive").glob("*.json"):
        shutil.copyfile(path, archive / path.name)
    shutil.copyfile(repo / "data" / "status.json", eng.STATUS_FILE)
    initial = eng.read_daily_archives(archive, strict=True)
    window, anchor, total = eng.radar_window(initial, 90)
    db = eng.load_status_db(strict=True)
    bad_src = [(p["pmid"], key) for p in window for key in eng.I18N_ENGLISH_FIELDS
               if not eng.i18n_language_matches("en", p.get(key))]
    print("CORPUS", len(initial), len(window), anchor, total, "BAD_ENGLISH_SOURCE", bad_src, flush=True)
    assert run("--backfill-i18n", "--i18n-max-minutes", "8") == 0
    assert run("--regenerate-i18n") == 0
    print("REBUILT", "home_day", home()["briefing_date"], "home_papers", len(home()["papers"]),
          "archive_papers", len(radar()), "FAKE_HTTP_REQUESTS", len(started))
else:
    raise ValueError(scenario)
```

</details>

<details>
<summary>prose.mjs</summary>

<!-- script: prose.mjs -->
```javascript
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
const {wrongLanguage}=await import(pathToFileURL(resolve('tests/i18n/scan.mjs')));
for(const [lang, name, prose] of [
 ['zh','ASCII English','This is the entire abstract in the wrong language.'],
 ['en','Chinese','此处是一段完整的中文摘要，目标是英文。'],
 ['en','Spanish','Este artículo presenta resultados comparables en la cohorte estudiada.'],
 ['zh','Japanese','この研究は術後の臨床経過を比較した。']
]){
 const marked=wrongLanguage(lang,{where:'.honesty-note',attribute:'',prose:true,value:prose,remaining:prose});
 console.log('PROSE',lang,name,'wrongLanguage='+marked);
}

import {readFileSync} from 'node:fs';
import {join} from 'node:path';
const archive=JSON.parse(readFileSync(join(import.meta.dirname,'engine-corpus','data','radar_latest.json'),'utf8'));
const titles=archive.papers.map(p=>p.i18n.zh.title);
const isFlagged=p=>wrongLanguage('zh',{where:'.detail-title',attribute:'',prose:true,value:p,remaining:p});
const flagged=titles.filter(isFlagged);
const retained=archive.papers.filter(p=>p.title_zh===p.i18n.zh.title).map(p=>p.title_zh);
console.log('REBUILT_ZH_TITLE',JSON.stringify({count:titles.length,withLatin:titles.filter(x=>/[A-Za-z]/.test(x)).length,flagged:flagged.length,retainedOriginals:retained.length,flaggedOriginals:retained.filter(isFlagged).length}));
if(flagged.length)process.exitCode=1;
```

</details>

<details>
<summary>mutate.mjs</summary>

<!-- script: mutate.mjs -->
```javascript
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
const root = import.meta.dirname;
const fixture = join(root,'fixtures');
const html = readFileSync(join(fixture, 'candidate.html'), 'utf8');
const patch = (src, old, value) => {
  const first = src.indexOf(old);
  if (first < 0 || src.indexOf(old, first + old.length) >= 0) throw new Error('Mutation target unavailable: ' + old);
  return src.slice(0, first) + value + src.slice(first + old.length);
};
const dataLine = /\bconst SITE_DATA = ([^\r\n]+);/.exec(html);
if (!dataLine) throw new Error('Fixture data missing');
const data = JSON.parse(dataLine[1]);
const drop = structuredClone(data);
const dropped = drop.papers.at(-1).pmid;
delete drop.papers.at(-1).i18n;
const enOnly = structuredClone(data);
enOnly.papers[0].i18n.zh.abstract = 'This entire paragraph is in English and contains no Chinese text.';
const dataPatch = obj => patch(html, dataLine[0], 'const SITE_DATA = ' + JSON.stringify(obj).replaceAll('<','\\u003c') + ';');
const cases = new Map([
  ['hardcoded', patch(html, "<small>${t('detail.score')}</small></span></span></span>", "<small>Score</small></span></span></span>")],
  ['stale-topic', patch(html, 'renderHeader();renderFunnel();renderTopicOverlay();renderPoolPanel();renderAITestStatus();renderToast();',
    'renderHeader();renderFunnel();renderPoolPanel();renderAITestStatus();renderToast();')],
  ['missing-record', dataPatch(drop)],
  ['paused-reading', patch(html, "const note=paused?t('interp.paused.t'):paperText(p,'ai_note')||t('ai.note.missing');",
    "const note=paused?(p.ai_note||p.authors_conclusion||'独立复核发现暂停解读漏出'):paperText(p,'ai_note')||t('ai.note.missing');")],
  ['english-in-zh', dataPatch(enOnly)]
]);
for (const [name, body] of cases) {
  writeFileSync(join(fixture, name + '.html'), body, {flag:'wx'});
  console.log('MUTATION', name, name === 'missing-record' ? dropped : '');
}
```

</details>

<details>
<summary>subscription.py</summary>

<!-- script: subscription.py -->
```python
from datetime import date
from hashlib import sha256
from pathlib import Path
import importlib.util
import json
import re
import subprocess
import sys

repo = Path.cwd()
root = Path(__file__).resolve().parent
sys.path.insert(0, str(repo / "tools"))
import journal_qc
import push_notify
import subscribe_build as feature

archive = root / "engine-corpus" / "data" / "radar_latest.json"
with_zh_en = json.loads(archive.read_text(encoding="utf8"))
bare = {**with_zh_en, "papers": [{k:v for k,v in p.items() if k != "i18n"} for p in with_zh_en["papers"]]}
assert len(bare["papers"]) and all("i18n" in p for p in with_zh_en["papers"])
old_file = root / "old_subscribe.py"
old_file.write_bytes(subprocess.check_output(["git","show","1285d91:tools/subscribe_build.py"]))
spec = importlib.util.spec_from_file_location("old_subscription", old_file)
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)

def build(module, tag, payload):
    out = root / (tag+"-retry")
    out.mkdir()
    module.ROOT = out
    module.DATA = out / "data"
    module.DATA.mkdir()
    (module.DATA / "radar_latest.json").write_text(json.dumps(payload,ensure_ascii=False),encoding="utf8")
    module._push = lambda _title, _body, period: print("LOCAL ONLY", period)
    for mode in ("", "--weekly", "--monthly"):
        sys.argv = ["subscribe_build.py", mode]
        assert module.main() == 0
    return out

a = build(old, "subscribe-base", bare)
b = build(feature, "subscribe-no-i18n", bare)
c = build(feature, "subscribe-with-i18n", with_zh_en)
original_with_i18n = build(old, "subscribe-base-with-i18n", with_zh_en)
for path in ["feed.xml","api/v1/daily.json","api/v1/weekly.json","api/v1/monthly.json","thoradar-skill/README.md"]:
    plain, new_plain, new_bilingual, old_bilingual = ((d/path).read_bytes() for d in (a,b,c,original_with_i18n))
    print("BYTE", path, len(plain), sha256(plain).hexdigest(),
          "old_plain_vs_new_plain", plain==new_plain, "old_plain_vs_new_i18n", plain==new_bilingual,
          "old_plain_vs_old_i18n", plain==old_bilingual, flush=True)
    assert plain == new_plain == new_bilingual
    assert (plain != old_bilingual) == path.startswith("api/")
for consumer in (push_notify.compose_digest,push_notify.compose_feishu):
    unchanged=consumer(bare)==consumer(with_zh_en)
    print("CONSUMER",consumer.__name__,"unchanged",unchanged)
    assert unchanged
tax=json.loads((repo/"config"/"journals_taxonomy.json").read_text(encoding="utf8"))
weekly=lambda rs:journal_qc.category_weekly(tax,rs,date(2026,11,30))
unchanged=weekly(bare["papers"])==weekly(with_zh_en["papers"])
print("CONSUMER category_weekly unchanged",unchanged)
assert unchanged

# Sentinels in archive entries the deployment gate does not sample.
index= (root/"engine-corpus"/"index.html").read_text(encoding="utf8")
home=json.loads(re.search(r"\bconst SITE_DATA = ([^\r\n]+);",index)[1])
ids={p["pmid"] for p in home["papers"]}
past=[p for p in with_zh_en["papers"] if p["pmid"] not in ids]
first, second= [p for p in past[5:] if (p.get("status") or {}).get("kind")=="ok"][-2:]
del first["i18n"]["zh"]["abstract"]
second["i18n"]["zh"]["abstract"]="This is a completely English abstract for release-gate verification."
print("UNSAMPLED", first["pmid"], "missing zh.abstract", second["pmid"], "wrong-language zh.abstract",
      "first_four", [p["pmid"] for p in past[:4]], flush=True)
(root/"mutated-archive.json").write_text(json.dumps(with_zh_en,ensure_ascii=False),encoding="utf8")
```

</details>

<details>
<summary>census.mjs</summary>

<!-- script: census.mjs -->
```javascript
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
const t=import.meta.dirname;
const f=join(t,'engine-corpus','index.html');
const src=readFileSync('tests/i18n/probe.mjs','utf8');
const html=readFileSync(f,'utf8');
const archive=readFileSync(join(t,'mutated-archive.json'),'utf8');
const dataSource=/\bconst SITE_DATA = ([^\r\n]+);/;
const readPage=s=>JSON.parse(dataSource.exec(s)[1]);
const day=86_400_000;
const result={inputs:{}};
const opts={};
const from=src.indexOf('  const data = readPage(html);');
const to=src.indexOf('  const dictionary = readI18n(html);',from);
const begin=src.indexOf('  const current = new Set(data.papers.map(id));');
const end=src.indexOf('  // Keep the official census',begin);
const startSample=src.indexOf('  const sample = [...past.slice(0,4)');
const endSample=src.indexOf('  if (![...data.papers,...sample]',startSample);
if([from,to,begin,end,startSample,endSample].some(n=>n<0))throw new Error('probe spans missing');
const correctedUnknown=p=>p.status?.kind==='corrected'&&p.status.impact_known!==true;
const measured=eval(src.slice(from,to)+src.slice(begin,end)+src.slice(startSample,endSample)+
  '({result, sample:sample.map(id), presentInFile:past.filter(p=>!p.i18n?.zh?.abstract||p.i18n.zh.abstract.startsWith("This is a completely English abstract")).map(id)})');
console.log('RELEASE_CENSUS',JSON.stringify({officialWindow:measured.result.inputs.officialWindow,
  missingI18n:measured.result.missingI18n.length, sampled:measured.sample,
  mutated:measured.presentInFile, mutantsSampled:measured.presentInFile.filter(id=>measured.sample.includes(id))}));
if(measured.result.missingI18n.length||measured.presentInFile.length!==2||
  measured.presentInFile.some(id=>measured.sample.includes(id)))process.exitCode=1;
```

</details>

<details>
<summary>blobs.py</summary>

<!-- script: blobs.py -->
```python
from pathlib import Path
from hashlib import sha256
from subprocess import check_output
import json
import re
root=Path(__file__).resolve().parent
a,b=[check_output(["git","show",f"{r}:index.html"]) for r in ("1285d91","HEAD")]
m=re.compile(rb"/\*__THORADAR_DATA_START__\*/\s*const SITE_DATA\s*=\s*(.*?);\s*/\*__THORADAR_DATA_END__\*/",re.S)
cut=re.compile(rb"const INJECTED_PAPERS=[^\r\n]*\r?\nlet PAPERS=[^\r\n]*")
for label,x,y in [("init",cut.search(a).group(),cut.search(b).group())]:
    print("EXACT",label,"equal",x==y,"bytes",len(x),len(y),"sha256",sha256(y).hexdigest(),y.decode())
refs=check_output(["git","log","--format=%h","1285d91..HEAD","--","index.html"]).decode().splitlines()
for rev in ["1285d91",*reversed(refs),"HEAD"]:
    data=m.search(check_output(["git","show",f"{rev}:index.html"])).group(1)
    obj=json.loads(data)
    print("BLOB",rev,len(data),sha256(data).hexdigest()[:16],obj["briefing_date"],len(obj["papers"]),
          sum(bool(p.get("i18n")) for p in obj["papers"]))
```

</details>

<details>
<summary>source-data.py</summary>

<!-- script: source-data.py -->
```python
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import re
import subprocess

root=Path(__file__).resolve().parent
official=Path("index.html")
def blob(rev):
    return subprocess.check_output(["git","show",f"{rev}:index.html"])
def span(data,left,right):
    start=data.index(left)
    return data[start:data.index(right,start)]
a,b=blob("1285d91"),blob("HEAD")
for name,left,right in (
     ("injected SITE_DATA blob",b"/*__THORADAR_DATA_START__*/",b"/*__THORADAR_DATA_END__*/"),
     ("inWindow/mergePapers",b"function inWindow(p){",b"const windowPapers=()=>PAPERS.filter(inWindow);")):
    x,y=span(a,left,right),span(b,left,right)
    print("SOURCE",name,"bytes",len(x),len(y),"equal",x==y,"sha256",sha256(y).hexdigest())

window=json.loads((root/"engine-corpus/data/radar_latest.json").read_text(encoding="utf8"))["papers"]
legacy=[p for p in window if "publish_state" not in p and (p.get("authors_conclusion") or p.get("ai_note"))]
print("LEGACY",len(legacy),"example_pmids",[p["pmid"] for p in legacy[:5]])
print("STATES",dict(Counter(p.get("publish_state","<missing>") for p in window)))
for p in legacy[:3]:
    print("LEGACY_TRANSLATION",p["pmid"],
          [key for key in ("authors_conclusion","ai_note") if p.get(key)],
          sorted(p["i18n"]["zh"]),sorted(p["i18n"]["en"]))
for rev in ("1285d91","HEAD"):
    data=blob(rev).decode("utf8")
    redaction=next(line.strip() for line in data.splitlines() if "key&&key.length>=8" in line)
    print("REDACTION",rev,redaction)
```

</details>

<details>
<summary>browser.mjs</summary>

<!-- script: browser.mjs -->
```javascript
import assert from 'node:assert/strict';
import {createHash,randomBytes} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {readFileSync,writeFileSync} from 'node:fs';
import {createServer} from 'node:http';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const root=import.meta.dirname;
const repo=process.cwd();
const {Tab,connect,freePort,launch,wire}=await import(pathToFileURL(join(repo,'tests/aicls/lib.mjs')));
const candidate=readFileSync('index.html','utf8');
const baseline=execFileSync('git',['show','1285d91:index.html'],{encoding:'utf8',maxBuffer:16*1024*1024});
const dataRx=/\bconst SITE_DATA = ([^\r\n]+);/;
const parse=html=>JSON.parse(dataRx.exec(html)[1]);
const inject=(html,data)=>html.replace(dataRx,()=> 'const SITE_DATA = '+JSON.stringify(data).replaceAll('<','\\u003c')+';');
const coral='界限 < 4，「原样」\n下一行';
const quote='Threshold < 4, "as written"\nnext line';
const blurb='独立结果第一行 < 4\n第二行 "引号"';
const source='First line of the synthetic abstract with < 4.\nSecond line "quoted".';
const day=parse(candidate).briefing_date;
function row(n, type, extras={}){
  const pmid='9400000'+n;
  const fields={zone:'JCR Q1',score_source:'模型评分',study_type:type, jsub:['综述']};
  return {pmid,id:'pmid_'+pmid, title_en:'Shared title '+n,title_zh:'共同临床题目 '+n,abstract_en:source,
    briefing_date:day,pub_date:day, journal_abbr:'J Thorac Oncol',journal_full:'Journal of Thoracic Oncology',
    category:'surgery',tier:'A',tier_scheme:'v4',jcat:'2',score_total:89-n,score_source:'llm',jsub:['综述'],
    study_type:type,zone:'JCR Q1',authors_conclusion:'独立作者解读',ai_note:'独立审核解读',
    status:{kind:'ok',impact_known:true},publish_state:'full',
    i18n:{zh:{...fields,title:'共同临床题目 '+n,abstract:blurb,authors_conclusion:'独立作者解读',ai_note:'独立审核解读'},
      en:{...fields,study_type:'Synthetic design label',score_source:'AI-scored',jsub:['Review'],
          authors_conclusion:'Independent author interpretation',ai_note:'Independent reviewer interpretation'}},
    ...extras};
}
const types=['随机对照','回顾队列','荟萃综述','机器学习','其他观察待定'];
const normal=row(1,types[0],{title_en:quote,title_zh:coral});
normal.i18n.zh.title=coral;
const corrected=row(2,types[1],{status:{kind:'corrected',impact_known:false,note:'更正影响未知'}});
corrected.i18n.zh.status_note='更正影响未知';
corrected.i18n.en.status_note='Correction impact unknown';
const sparse=row(3,types[2]);
Object.assign(sparse.i18n.zh,{title:null,abstract:null,study_type:null,jsub:null});
delete sparse.i18n.zh.ai_note;
sparse.i18n.en.study_type=null;
delete sparse.i18n.en.authors_conclusion;
const legacy=row(4,types[3]);
delete legacy.publish_state;
delete legacy.i18n;
const filledLegacy=row(5,'病例报告');
delete filledLegacy.publish_state;
for(const lang of ['zh','en']){
  delete filledLegacy.i18n[lang].authors_conclusion;
  delete filledLegacy.i18n[lang].ai_note;
}
const finalRow=row(6,'定性访谈');
const rows=[normal,corrected,sparse,legacy,filledLegacy,finalRow];
const pageData={...parse(candidate),papers:rows};
const sameData={...pageData,papers:rows.map((p,i)=>({...p,title_zh:'共同临床题目 '+i,title_en:'Shared title '+i,
  i18n:{...(p.i18n||{}),zh:{...(p.i18n?.zh||{}),title:'共同临床题目 '+i}}}))};
const realFile=join(root,'engine-corpus','index.html');
const realArchive=join(root,'engine-corpus','data','radar_latest.json');
const realHtml=readFileSync(realFile,'utf8');
const realBytes=readFileSync(realArchive);
const realWindow=JSON.parse(realBytes).papers;
const realHome=parse(realHtml).papers;
const realIds=new Set(realHome.map(p=>p.pmid));
const historical=realWindow.filter(p=>!realIds.has(p.pmid));
const chosen=[...realHome,...Array.from({length:12},(_,i)=>historical[Math.floor((historical.length-1)*i/11)])];
assert.equal(new Set(chosen.map(p=>p.pmid)).size,chosen.length);
const longKey=randomBytes(16).toString('hex');
const shortKey=randomBytes(4).toString('hex').slice(0,7);
const log=[];
const payloads={
  '/case.html':inject(candidate,pageData),
  '/before.html':inject(baseline,sameData),
  '/after.html':inject(candidate,sameData),
  '/real.html':realHtml
};
const server=createServer((req,res)=>{
  const {pathname}=new URL(req.url,'http://review.invalid');
  if(pathname==='/v1/messages'){
    req.resume();
    const got=req.headers['x-api-key'];
    log.push({sent:got===longKey?'long':got===shortKey?'short':'unknown'});
    res.writeHead(401,{'content-type':'application/json'});
    res.end(JSON.stringify({error:{message:'Review provider said '+String(got)+' is rejected.'}}));
    return;
  }
  if(pathname==='/data/radar_latest.json'){
    res.writeHead(200,{'content-type':'application/json'});
    res.end(realBytes);
    return;
  }
  if(payloads[pathname]){
    res.writeHead(200,{'content-type':'text/html; charset=utf-8'});
    res.end(payloads[pathname]);
    return;
  }
  res.writeHead(204);
  res.end();
});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const origin='http://127.0.0.1:'+server.address().port;
class ReviewTab extends Tab{
  async goto(url){
    await this.h.cdp.send('Fetch.enable',{patterns:[{urlPattern:'*',requestStage:'Request'}]},this.sid);
    return super.goto(url);
  }
  async paused(p){
    const same=new URL(p.request.url).origin===origin;
    const params={requestId:p.requestId};
    return same?this.h.cdp.send('Fetch.continueRequest',params,this.sid)
      :this.h.cdp.send('Fetch.failRequest',{...params,errorReason:'BlockedByClient'},this.sid);
  }
}
let browser,cdp;
const j=JSON.stringify;
const fmt=s=>String(s??'').replace(/\s+/g,' ').trim();
const pm=p=>p.id;
const click=(tab,selector)=>tab.eval('document.querySelector('+j(selector)+').click()');
const clickPaper=(tab,p)=>click(tab,'#queue-list [data-select="'+pm(p)+'"]');
const search=(tab,term)=>tab.eval('(()=>{const e=document.querySelector("#search"); e.value='+j(term)+'; e.dispatchEvent(new Event("input",{bubbles:true}));})()');
const thing=(tab,selector)=>tab.eval('document.querySelector('+j(selector)+')?.textContent ?? ""');
function same(actual,expected,id,field,failures){
  if(j(actual)!==j(expected))failures.push({id,field,actual,expected});
}
try{
  browser=await launch({chrome:'C:/Program Files/Google/Chrome/Application/chrome.exe',
    profile:join(root,'review-cdp-profile-'+process.pid),port:await freePort(),label:'review-own'});
  cdp=await connect(browser.ver.webSocketDebuggerUrl);
  const h={cdp,tabs:new Map(),origin};
  wire(h);
  const poolNlm='99887766';
  const at=Date.now();
  const poolDay=new Date().toLocaleDateString('sv-SE');
  const external={pmid:'94009999',title:'Off-pool independent title',journal:'Independent Journal',day:poolDay,
                  date:poolDay,abstract:'Off-pool original abstract for independent verification.'};
  const prepareCase='localStorage.clear();'+[
    ['thoradar.journals.ext.v1',{v:1,journals:[{k:'INDEPENDENT JOURNAL',nlm:poolNlm,title:external.journal,isoabbr:'Indep J',addedAt:at}]}],
    ['thoradar.poolcache.v1',{v:1,byNlm:{[poolNlm]:{at,until:at+86400000,total:1,pmids:[external.pmid],items:[external]}}}],
    ['thoradar.poolview.v1',{v:1,mix:true}]
  ].map(([k,v])=>'localStorage.setItem('+j(k)+','+j(j(v))+');').join('');
  const open=async(name,pre='localStorage.clear();')=>{
    const tab=new ReviewTab(h,name);
    tab.preScript=pre;
    await tab.open(origin+'/'+name+'.html');
    return tab;
  };

  const tab=await open('case',prepareCase);
  for(const lang of ['zh','en']){
    if(await tab.eval('LANG')!==lang)await click(tab,'#lang-btn');
    for(const p of rows.slice(0,5)){
      await search(tab,p.pmid);
      await clickPaper(tab,p);
      if(p===corrected){
        const d=await tab.eval('({paused:!!document.querySelector("#detail .interpretation > .interpretation-paused:not(.deep-paused)"),notes:document.querySelectorAll("#detail .honesty-note").length})');
        const radar=await tab.eval('(()=>{const b=document.querySelector("#blips [data-select=\\"'+p.id+'\\"]");if(!b)return null;b.dispatchEvent(new Event("mouseenter"));return document.querySelector("#proto-radar-tip p")?.textContent;})()');
        await click(tab,'[data-proto-view="reading"]');
        await click(tab,'[data-proto-density="immersive"]');
        const card=await thing(tab,'.proto-finding-label');
        await click(tab,'[data-proto-view="overview"]');
        console.log('CORRECTION',lang,j({detail:d,radar,card}));
        assert.equal(d.paused,true);
        assert.equal(d.notes,0);
        assert.equal(radar,card);
      }else{
        const title=await thing(tab,'#detail .detail-title');
        const abs=await thing(tab,'#detail .excerpt');
        const study=await thing(tab,'#detail .badges .badge:nth-child(2)');
        const interpretation=await tab.eval('({copy:document.querySelector("#detail .honesty-note")?.textContent??"",paused:!!document.querySelector("#detail .interpretation > .interpretation-paused:not(.deep-paused)")})');
        console.log('DETAIL',lang,p.pmid,j({title,abs,study,interpretation}));
        if(p===normal){
          assert.equal(title,lang==='zh'?coral:quote);
          assert.equal(abs,lang==='zh'?blurb:source);
        }
        if(p===sparse){
          assert.equal(study,'—');
          assert.ok(abs.trim());
        }
      }
    }
    await search(tab,external.pmid);
    const derived=await tab.eval('poolPapersDerived().find(p=>p.pmid==='+j(external.pmid)+')?.id');
    assert.ok(derived);
    await clickPaper(tab,{id:derived});
    const extTitle=await thing(tab,'#detail .detail-title');
    const extStatus=await thing(tab,'#detail .status-pill');
    console.log('POOL',lang,j({title:extTitle,status:extStatus}));
    assert.equal(extTitle,external.title);
    await search(tab,'');
  }

  await click(tab,'[data-proto-view="personal"]');
  await click(tab,'[data-proto-personal-tab="topics"]');
  for(const [tag,key] of [['long',longKey],['short',shortKey]]){
    await tab.eval('document.querySelector("#ai-baseurl").value='+j(origin)+'; document.querySelector("#ai-key").value='+j(key)+'; document.querySelector("#ai-model").value="independent-test";');
    await click(tab,'#ai-test');
    await tab.waitFor('document.querySelector("#ai-test-status").classList.contains("bad")');
    for(const lang of ['en','zh']){
      if(await tab.eval('LANG')!==lang)await click(tab,'#lang-btn');
      const actual=await thing(tab,'#ai-test-status');
      const hasRaw=actual.includes(key);
      const consoleLeak=tab.consoleTexts.some(line=>line.includes(key));
      console.log('PROVIDER',tag,lang,j({hasRaw,consoleLeak,matchedRequest:log.at(-1).sent===tag,
        text:actual.replaceAll(key,'[synthetic credential]')}));
      if(tag==='long')assert.ok(!hasRaw&&actual.includes('Review provider said [key] is rejected.'));
    }
  }
  console.log('CASE_PAGE_ERRORS',tab.errors.length);
  assert.equal(tab.errors.length,0);
  await tab.close();

  const inventory=async name=>{
    const tab=await open(name);
    const snapshot=()=>tab.eval('(()=>({order:[...document.querySelectorAll("#queue-list .queue-btn")].map(e=>[e.dataset.select,e.className]),'+
      'scope:[...document.querySelectorAll("#blips .blip")].map(e=>[e.dataset.select,e.className.baseVal]),'+
      'attrs:[document.body.dataset.protoView,document.querySelector(".filters-toggle").getAttribute("aria-expanded")],'+
      'structure:[...document.querySelectorAll("#detail :is(.detail-inner,.detail-journal,.interpretation,.detail-actions,.meta-fold,.detail-nav)")].map(e=>[e.tagName,e.className])}))()');
    const before=await snapshot();
    await click(tab,'.filters-toggle');
    await search(tab,rows[2].pmid);
    await click(tab,'#mark-read');
    await tab.eval('persistView();');
    const filtered=await snapshot();
    await search(tab,'');
    await click(tab,'[data-proto-view="reading"]');
    const chips=await tab.eval('[...document.querySelectorAll("#queue-list .proto-article")].map(e=>[e.dataset.select,e.querySelector(".proto-type").textContent.trim()])');
    const store=await tab.eval('Object.fromEntries(Object.entries(localStorage).filter(([k])=>/view|read/i.test(k)))');
    console.log('LAYOUT',name,j({before,filtered,chips,store}));
    await tab.close();
    return {before,filtered,chips,store};
  };
  const previous=await inventory('before');
  const current=await inventory('after');
  console.log('LAYOUT_COMPARE',j(Object.fromEntries(Object.keys(previous).map(k=>[k,j(previous[k])===j(current[k])]))));

  const real=await open('real');
  await real.eval('state.days=90; ensureRollingData()');
  const loaded=await real.eval('PAPERS.length');
  assert.equal(loaded,realWindow.length);
  let checks=0;
  const failures=[];
  for(const lang of ['zh','en']){
    if(await real.eval('LANG')!==lang)await click(real,'#lang-btn');
    for(const p of chosen){
      await search(real,p.pmid);
      await clickPaper(real,p);
      const d=await real.eval('(()=>{const v=s=>document.querySelector(s)?.textContent??"";return {'+
        'title:v("#detail .detail-title"),abstract:v("#detail .excerpt"),study_type:v("#detail .badges .badge:nth-child(2)"),'+
        'zone:v("#detail .meta-cell:nth-child(4) b"),score_source:v("#detail .meta-cell:nth-child(10) b"),'+
        'jsub:[...document.querySelectorAll("#detail .journal-meta .badge")].map(e=>e.textContent),'+
        'status_note:v("#detail .notice-banner"),interpretation:v("#detail .interpretation"),'+
        'paused:!!document.querySelector("#detail .interpretation > .interpretation-paused:not(.deep-paused)"), selected:state.selected};})()');
      const loc=p.i18n[lang];
      const expected={selected:p.id,title:lang==='en'?p.title_en:loc.title,abstract:lang==='en'?p.abstract_en:loc.abstract,
        study_type:loc.study_type??'—',zone:loc.zone??'—',score_source:loc.score_source??'—',jsub:loc.jsub??[],
        paused:p.publish_state==='degraded'||['retracted','concern'].includes(p.status?.kind)||
          (p.status?.kind==='corrected'&&p.status.impact_known!==true)};
      const from=realIds.has(p.pmid)?'home':'archive';
      if(from==='home'){
        same(p.i18n,realWindow.find(x=>x.pmid===p.pmid)?.i18n,p.pmid,'home/archive',failures);
        checks++;
      }
      for(const [field,expect] of Object.entries(expected)){
        const actual=d[field];
        same(typeof expect==='string'?fmt(actual):actual,typeof expect==='string'?fmt(expect):expect,p.pmid,lang+'.'+field,failures);
        checks++;
      }
      for(const key of ['status_note','authors_conclusion','ai_note']){
        if(loc[key]){
          const content=key==='status_note'?d.status_note:d.interpretation;
          same(fmt(content).includes(fmt(loc[key])),true,p.pmid,lang+'.'+key,failures);
          checks++;
        }
      }
      console.log('REAL',p.pmid,lang,from,p.briefing_date,'paused='+d.paused,'fields='+Object.keys(loc).join(','));
    }
  }
  console.log('REAL_SUMMARY',j({records:chosen.length,home:realHome.length,history:chosen.length-realHome.length,
    loaded,checks,failures,pageErrors:real.errors.length}));
  assert.equal(failures.length,0);
  assert.equal(real.errors.length,0);
  await real.close();
}finally{
  if(cdp)cdp.close();
  if(browser)assert.equal(await browser.stop(),0);
  server.closeAllConnections();
  await new Promise(r=>server.close(r));
}
```

</details>

<details>
<summary>workflow.py</summary>

<!-- script: workflow.py -->
```python
from pathlib import Path
import json
import os
import subprocess

root = Path(__file__).resolve().parent
source = Path(".github/workflows/i18n_backfill.yml").read_text(encoding="utf8")
daily = Path(".github/workflows/daily_thoradar.yml").read_text(encoding="utf8")
def block(text, name):
    step = text.split("- name: " + name + "\n", 1)[1].split("\n      - name:", 1)[0]
    lines = step.split("        run: |\n", 1)[1].splitlines()
    return "\n".join(line[10:] for line in lines) + "\n"

bash = r"C:/Program Files/Git/bin/bash.exe"
transcript = r'''
set -e
calls=0
git() {
  echo "SIM git $*"
  if [[ "$1" == add && ! -e "$2" ]]; then echo "SIM pathspec $2 has no file"; return 128; fi
  if [[ "$1 $2" == 'pull --rebase' && "$MODE" == conflict && -e renewed ]]; then
    echo 'SIM CONFLICT (content): Merge conflict in index.html after a daily writer wins'
    return 1
  fi
  return 0
}
python3() {
  case "$1 $2" in
    "- "*) command "$REAL_PY" -B "$@";;
    "thoradar_engine.py --backfill-i18n")
      calls=$((calls + 1))
      echo "SIM engine round=$calls requested_minutes=$4"
      if [[ "$MODE" == empty ]]; then return 0; fi
      if [[ "$MODE" == fixedcardinality ]]; then
        printf '{"papers":{"review-1":{"newField":true}}}' > data/paper_i18n.json
      else
        local i
        printf '{"papers":{' > data/paper_i18n.json
        for ((i=1; i<=calls; i++)); do
          if ((i>1)); then printf ',' >> data/paper_i18n.json; fi
          printf '"%s":{}' "$i" >> data/paper_i18n.json
        done
        printf '}}' >> data/paper_i18n.json
      fi
      return 3;;
    "thoradar_engine.py --regenerate-i18n")
      echo "SIM offline regeneration"
      touch renewed
      return 0;;
    *) echo "UNEXPECTED python $1 $2"; return 77;;
  esac
}
'''
for name, length, rounds, expectation in [
    ("fixedcardinality",45,4,4), ("empty",45,4,128), ("four90",90,4,3), ("conflict",45,4,1)
]:
    case=root/("flow-"+name)
    (case/"data").mkdir(parents=True)
    if name=="fixedcardinality":
        (case/"data"/"paper_i18n.json").write_text('{"papers":{"review-1":{"oldField":true}}}')
    if name=="conflict":
        (case/"index.html").write_text("simulated present")
    stage=block(source,"Regenerate website files offline once the window is complete" if name=="conflict"
                else "Backfill rounds (each round saves its progress and commits it)")
    path=case/"run.sh"
    path.write_bytes((transcript+stage).encode())
    args=dict(os.environ,MODE=name,REAL_PY="E:/Python/python.exe",ROUND_MINUTES=str(length),MAX_ROUNDS=str(rounds))
    print("FLOW",name,"round_minutes",length,"max_rounds",rounds,flush=True)
    p=subprocess.run([bash,"--noprofile","--norc",path.as_posix()],cwd=case,env=args,check=False)
    print("FLOW EXIT",name,p.returncode,flush=True)
    assert p.returncode==expectation
    if name=="four90":
        print("DECLARED_MINUTES",length*rounds,"JOB_CAP_MINUTES",200,flush=True)

# Real Git file merge algorithm, outside any repository and without refs, commits or a remote.
case=root/"flow-conflict"
for tag, value in [("old",'{"day":"2026-11-29","i18n":false}'),
                   ("regen",'{"day":"2026-11-29","i18n":true}'),
                   ("daily",'{"day":"2026-11-30","i18n":true}')]:
    (case/(tag+".html")).write_text("<script>\nconst SITE_DATA = "+value+";\n</script>\n",encoding="utf8")
p=subprocess.run(["git","merge-file","-p","regen.html","old.html","daily.html"],cwd=case,check=False)
print("MERGE_FILE_EXIT",p.returncode,flush=True)
assert p.returncode==1
```

</details>

<details>
<summary>nightly-retry.py</summary>

<!-- script: nightly-retry.py -->
```python
from pathlib import Path
import os
import subprocess

root = Path(__file__).resolve().parent
bash = "C:/Program Files/Git/bin/bash.exe"
shim = r'''
set -e
calls=0
sleep(){ echo "SIM sleep $1"; }
python3(){
  if [[ "$2" == "--self-test" ]]; then echo "SIM self-test 0"; return 0; fi
  if [[ "$2" == "--regression" ]]; then echo "SIM regression 1"; return 1; fi
  calls=$((calls+1))
  if ((calls==1)); then
    echo "SIM engine $* code=$FIRST"
    return "$FIRST"
  fi
  echo "SIM engine $* code=$SECOND"
  return "$SECOND"
}
'''
for filename in ("daily_thoradar.yml", "mesh_backstop.yml"):
    text = (Path(".github/workflows")/filename).read_text(encoding="utf8")
    key="        run: |\n          python3 thoradar_engine.py --self-test\n"
    step=key.split("\n",1)[1]+text.split(key,1)[1].split("\n      - name:",1)[0].rstrip()+"\n"
    step="\n".join(line[10:] for line in step.splitlines())+"\necho SIM next_step_reachable\n"
    pth=root/(filename+".sh")
    pth.write_bytes((shim+step).encode())
    for first,second,want in ((0,1,0),(1,0,0),(1,1,1),(2,1,1)):
        print("RETRY",filename,first,second,flush=True)
        env=dict(os.environ,FIRST=str(first),SECOND=str(second))
        p=subprocess.run([bash,"--noprofile","--norc",pth.as_posix()],cwd=root,env=env,check=False)
        print("RETRY_EXIT",p.returncode,flush=True)
        assert p.returncode==want
```

</details>

### 收尾核验

```text
$ Test-Path -LiteralPath D:/claude-tmp/T1130-I18N-V1-44bd734f45
TEMP_EXISTS=False
$ git status --porcelain=v1 --untracked-files=all
?? docs/tasks/T1130-I18N/v-int-report.md
```
