已复跑旧基线，并用两份临时网页复现三套旧检查会拦下本单要求的文案修改。
PI 点开[评分角标对照原始输出](b1-score-proof-aicls.stdout.txt)，看到 `FAIL R02` 下同一张卡从 `SCORE` 变为 `评分`，即可核对冲突。
页面施工停在开工前。主控需裁决旧检查如何识别本单明定的差异。正式语言检查和三阶段交付仍待完成。

# T1130-I18N-B1 阻塞回执

## 按哪几条干的

- 任务书第一、五节要求动手前复跑原检查并保存原始输出。第四节要求本单另建能判旧版红、候选绿的检查。第五节禁止编辑既有检查，第六节规定既有检查与要求无法两全时停手。
- 按法库 `README.md` 和委任状所列正本，读取了 `principles.md`、`software-production-law.md` 与 `safety-redlines.md`。软件生产法 §4.7 与 §8.4 对应回归和原始证据，R2 的独立复核由主控另行组织。所有浏览器复现走旧检查的本地假接口。

## 结论

**既有检查的验收判据与任务书冲突。** 同时满足「按中文显示评分」和「阅读卡 HTML 与 `1285d91` 逐字相同」在 `R02` 无法成立。AI 设置的「接口地址」也会被 UX 旧差分拦住。依据任务书第六节，页面和检查代码均停在起点。

| 单项改动 | 同一旧基线上的结果 | 旧检查判红的直接原因 |
| --- | --- | --- |
| 阅读卡 `SCORE` 复用 `detail.score`，中文显示「评分」 | AICLS、池外回归的 `R02` 均从通过变为失败。`R00` 通过，`R08` 延续基线失败 | 两份脚本第 44–53 行对 `#queue-list` 的 HTML 取快照，第 277–278 行直接比相等。两份日志均在第 1031 字报 `SCORE` → `评分` |
| AI 设置把「BaseURL」接入中英词表，中文显示「接口地址」 | UX `F8a` 从通过变为失败，`F8b`、`F8c`、`F8d` 通过 | `ux_probe.mjs:376–379` 取设置区 HTML，`398–419` 仅对五组旧措辞作归一。概览、阅读、个性化的设置区均出现同一处差异 |

对照补记：评分角标单独跑 UX `F8` 得到 4 过 0 败。该幕合集种子使两侧阅读队列都是 0 张卡，各加载 39 篇，评分角标没有进入这份快照。随后用确实被 `F8` 取到的接口地址做对照。[UX 评分对照](b1-score-proof-ux.stdout.txt) · [队列篇数](b1-score-proof-ux-context.stdout.txt)

`R00` 还有一项同方向的限制。AICLS 脚本 `34–43`、`232–244` 只允许既有键 `ai.title` 改值，池外脚本另允许 `ext.hint`。任务书规定的 `shelf.eyebrow` 和主题词占位均是现有键。此处为源码核对，两份 `R02` 证据已经单独证明即使复用旧键也会在运行时被拦。

**请主控裁决**是否按任务书列出的具体文案、题名和解读差异更新旧检查的比对口径，并保留旧基线上的筛选结果、队列顺序、请求节拍和存储行为核对。静态词表、运行时 HTML 快照与部署使用的 UX 差分都涉及这次裁决。若由主控负责检查调整，施工席仍可沿本单原写域继续。

## 改动清单

隔离工作树内新增本目录的报告、施工记录和检查实录。两份单项改变只写入系统临时目录。三阶段均未完成，因此本轮没有阶段提交。

临时对照的词表改动如下。工作树的中英表没有变更。

| 键 | 中文 | 英文 | 用途 |
| --- | --- | --- | --- |
| `detail.score` | 评分 | Score | 评分对照重用原有键 |
| `ai.field.base` | 接口地址 | BaseURL | 接口地址对照新增键 |

既有两套自证件脚本的定位条目在本工作树未受变更影响。下表的行号以 `1285d91:index.html` 为准。“预期”列记录任务书的验收口径与示例，供后续执行定位。除标明单项对照的两条，其余尚无新检查命中记录。

| # | 位置 | 基线显示 | 中文预期 | 英文预期 | 证据 |
| --- | --- | --- | --- | --- | --- |
| 1 | 684、1894–1896，明暗按钮的 `aria-label` | 英文首开仍是「切换深色模式」 | 切换深色／浅色模式 | Switch to dark/light mode | 主控 `live2-attrs.txt`，页面源码 |
| 2 | 1770，详情期刊行分区 | `JCR Q1 · 1区` | `JCR Q1 · 1区` | `JCR Q1 · CAS Zone 1` | 页面源码与分区实录 |
| 3 | 1784，元数据表分区 | `JCR Q1 · 1区` | `JCR Q1 · 1区` | `JCR Q1 · CAS Zone 1` | 页面源码与分区实录 |
| 4 | 1645，队列卡分类副行 | 数据里的中文分类名 | 对照表名，如「晚期靶向/免疫」 | 对照表名，如 Advanced targeted / immunotherapy | 页面源码 |
| 5 | 1773，详情分类徽章 | 数据里的中文分类名 | 同图例、筛选 | 同图例、筛选 | 页面源码 |
| 6 | 3496，阅读卡分类副行 | 数据里的中文分类名 | 同图例、筛选 | 同图例、筛选 | 页面源码 |
| 7 | 776，抽屉副题 | Collections · sectors · topics · bookshelf | 合集 · 阵地 · 主题 · 书架 | Collections · sectors · topics · bookshelf | 主控 `live2-zh.txt`，页面源码 |
| 8 | 865，期刊书架副题 | JOURNAL BOOKSHELF | 期刊书架 | JOURNAL BOOKSHELF | 主控 `live2-zh.txt`，页面源码 |
| 9 | 810，主题结果副题 | Topic sweep · on demand | 主题检索 · 按需运行 | Topic sweep · on demand | 主控 `live2-zh.txt`，页面源码 |
| 10 | 820，池外题录副题 | Off-pool journal · on demand | 池外期刊 · 按需拉取 | Off-pool journal · on demand | 主控 `live2-zh.txt`，页面源码 |
| 11 | 3492，阅读卡评分角标 | SCORE | 评分 | Score | 两套旧检查的 `R02` 均报单项对照差异 |
| 12 | 794，AI 设置接口地址 | BaseURL | 接口地址 | BaseURL | UX `F8a` 报单项对照差异 |
| 13 | 795，AI 设置密钥 | API Key | API 密钥 | API Key | 主控 `live2-zh.txt`，页面源码 |
| 14 | 796，AI 设置模型 | Model | 模型 | Model | 主控 `live2-zh.txt`，页面源码 |
| 15 | 877，主题词包含输入框 | `include` 和 `Enter` | 包含词、回车 | include, Enter | 页面源码 `tw.include.ph` |
| 16 | 877，主题词排除输入框 | `exclude` 和 `Enter` | 排除词、回车 | exclude, Enter | 页面源码 `tw.exclude.ph` |
| 17 | 1770，详情评分框的评分口径 | `llm`／`heuristic` | 模型评分／启发式评分 | AI-scored / Heuristic score | 页面源码与字段实录 |
| 18 | 1787，元数据表评分口径 | `llm`／`heuristic` | 模型评分／启发式评分 | AI-scored / Heuristic score | 页面源码与字段实录 |
| 19 | 2715–2735，开着主题结果切换 | 统计、存档时间、相关、不相关四处留旧语言 | 抓取、存档时间、相关、不相关 | Fetched, Archived, Relevant, Unrelated | 主控 `switch-stale.stdout.txt:1–18` |
| 20 | 3364，开着池外题录失败页切换 | 失败原因保留旧语言 | 拉取失败：网络请求失败… | Fetch failed: Network request failed… | 主控 `switch-stale.stdout.txt:19–24` |
| 21 | 3576，开着抽屉切换的关闭键 `aria-label` | 返回概览／Back to Overview 留在旧语言 | 返回概览 | Back to Overview | 主控 `switch-stale.stdout.txt` 的 `drawer-shelf` 两幕 |
| 22 | 2727，主题跨域提示的末尾 | 写死 `。` | `。` | `.` | 页面源码，本席未触发 |
| 23 | 2586，AI 错误详情前 | 写死 `：` | `：` | `: ` | 页面源码，本席未触发 |
| 24 | 1720–1727，出版状态说明 | 两种界面透传中文说明 | 按状态显示中文说明 | 按状态显示英文说明 | 页面源码 |
| 25 | 1749–1752，期刊副标 | 两种界面透传「综述／数字」 | 综述／数字 | Review / Digital | 页面源码与字段实录 |

## 验证状态

已验

- 基线 UX 46 过 0 败。AICLS 与池外回归各 39 过 1 败，唯一失败 `R08` 与主控基线一致。[UX](b1-base-ux-probe.stdout.txt) · [AICLS](b1-base-aicls-regress.stdout.txt) · [池外](b1-base-poolup-regress.stdout.txt)
- 基线 `verify-source --ci` 在干净工作树 5 过 0 败。主控旧实录的这一项为 4 过 1 败，报当时的未跟踪 `task-map.md`。本轮原始输出给出两段保护代码的相同哈希和内嵌数据块哈希。[源文件检查](b1-base-verify-source.stdout.txt)
- 基线部署模拟首跑 31 过 1 败，唯一失败是 Git Bash 启动的子命令在 `stale www worker` 一项超时。单独复跑 32 过 0 败，与主控基线相同。两次均使用假部署工具。[首跑](b1-base-verify-deploy.stdout.txt) · [复跑](b1-base-verify-deploy-retry.stdout.txt)
- 缓存与退役回归 `verify-s1/s2/s3` 分别 9／24／9 过，均 0 败。[缓存 S1](b1-base-verify-s1.stdout.txt) · [缓存 S2](b1-base-verify-s2.stdout.txt) · [缓存 S3](b1-base-verify-s3.stdout.txt)
- 额外复跑主控基线目录列出的 Python 检查。引擎离线自测九项通过。`pytest` 127 过 2 败，均报 `D:\workbench\thoradar-journal-class\classify.py` 不可达，与主控实录一致。[引擎自测](b1-base-engine-self-test.stdout.txt) · [pytest](b1-base-pytest-tests.stdout.txt)
- 日版 39 篇，90 天窗 1944 篇，均缺 `i18n`。窗内 823 篇为 `degraded`，另有 3 篇状态为 `full` 且更正影响未明。分区值 14 种、副标值 2 种。此为对当前嵌入数据与历史档案按网页合并规则的只读复算。[数据复算](b1-base-data.stdout.txt)
- 阵地 AI 分类经源码核对只要求输出 `pmid` 和 `sec`，解析及落库只消费编码。对应 `index.html:2865`、`2932` 与 `2952`，本席未修改。

未验

- 三阶段候选网页、双语样本、在途语言切换与双语个人缓存尚无实现可跑。
- 新语言检查的正式命令、旧版红候选绿和四个改坏对照仍待施工。现有两份单项对照仅复现停手条件。

## 遗留风险

将逐字相等用在本次有意修改的文案上会让验收拒绝正确页面。若放宽过多，回归也会漏掉本来要保护的行为。需要主控先裁决允许差异的具体范围，施工席再据此继续。

## 地图影响

- 写入 `docs/tasks/T1130-I18N/b1-report.md`、`b1-notes.md` 和本目录中的 `b1-*.stdout.txt`。两份网页副本与浏览器资料目录均在系统临时目录。
- 只读查看本工作树的 `index.html`、`data/radar_latest.json`、`thoradar_engine.py`、`.github/workflows/deploy_oss.yml`、`tests/{ux,aicls,poolup,smooth}/`，以及法库、任务清单和主控的两处基线证据目录。
- 产品代码、既有检查、工作流与数据均无跟踪文件差异。未读取引擎席的工作树。原始 CRLF 行尾与文件哈希一致。[收尾记录](b1-scope.stdout.txt)

## 证据

旧基线命令在本工作树根目录运行。下列 `$B1_TMP` 为系统临时目录，`--label` 是探针本次的运行标识。

```powershell
node tests/ux/ux_probe.mjs --target index.html --base 1285d91 --label t1130-b1-base
node tests/aicls/aicls_regress.mjs --target index.html --baseline 1285d91 --label t1130-b1-base-cls
node tests/poolup/poolup_regress.mjs --target index.html --baseline 1285d91 --label t1130-b1-base-pool
node tests/smooth/verify-source.mjs (Join-Path $B1_TMP 'base-source.json') --ci
node tests/smooth/verify-deploy.mjs (Join-Path $B1_TMP 'base-deploy-mock.json')
node tests/smooth/verify-deploy.mjs (Join-Path $B1_TMP 'base-deploy-retry.json')
node tests/smooth/verify-s1.mjs (Join-Path $B1_TMP 'base-cache-s1.json')
node tests/smooth/verify-s2.mjs (Join-Path $B1_TMP 'base-cache-s2.json')
node tests/smooth/verify-s3.mjs (Join-Path $B1_TMP 'base-cache-s3.json')
& 'E:/Python/python.exe' -B -m pytest -q -p no:cacheprovider tests
& 'E:/Python/python.exe' -B -X utf8 thoradar_engine.py --self-test
```

两个对照都从 `git show 1285d91:index.html` 读取 UTF-8 源码。以下命令可重建同样的临时输入并复跑，不依赖本次保留浏览器资料或工作树产物。用 PowerShell 7 在仓根运行。

```powershell
$B1_TMP = Join-Path $env:TEMP ('thoradar-i18n-b1-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $B1_TMP | Out-Null
@'
import { execFileSync } from 'node:child_process';
import { writeFileSync } from 'node:fs';
import { join } from 'node:path';
const source = execFileSync('git', ['show', '1285d91:index.html'], { encoding: 'utf8' });
const save = (name, changes) => {
  let html = source;
  for (const [from, to] of changes) {
    if (html.split(from).length !== 2) throw new Error('Expected one source match: ' + from);
    html = html.replace(from, to);
  }
  writeFileSync(join(process.argv[2], name), html, { flag: 'wx' });
};
save('score-only.html', [[ '<small>SCORE</small>', "<small>${t('detail.score')}</small>" ]]);
save('interface-address-only.html', [
  ['<label class="ai-field"><span>BaseURL</span><input id="ai-baseurl"', '<label class="ai-field"><span data-i18n="ai.field.base">接口地址</span><input id="ai-baseurl"'],
  ["\nzh:{\n'doc.title':", "\nzh:{\n'ai.field.base':'接口地址',\n'doc.title':"],
  ["\nen:{\n'doc.title':", "\nen:{\n'ai.field.base':'BaseURL',\n'doc.title':"]
]);
'@ | node --input-type=module - $B1_TMP

$env:XREV_SCRATCH = Join-Path $B1_TMP 'ux-address'
node tests/ux/ux_probe.mjs --target (Join-Path $B1_TMP 'interface-address-only.html') --base 1285d91 --only F8 --label t1130-b1-interface-address
node tests/aicls/aicls_regress.mjs --target (Join-Path $B1_TMP 'score-only.html') --baseline 1285d91 --only 'R00,R02,R08' --label t1130-b1-score-cls
node tests/poolup/poolup_regress.mjs --target (Join-Path $B1_TMP 'score-only.html') --baseline 1285d91 --only 'R00,R02,R08' --label t1130-b1-score-pool
```

原始输出和输入哈希。[接口地址对照](b1-baseurl-proof-ux.stdout.txt) · [接口地址替换实录](b1-baseurl-proof-source.stdout.txt) · [评分 AICLS 对照](b1-score-proof-aicls.stdout.txt) · [评分池外对照](b1-score-proof-poolup.stdout.txt) · [评分替换实录](b1-score-proof-source.stdout.txt)

## 未验范围

译文显示合同、缺词与旧记录回退、暂停解读的三处一致性、个人 AI 与缓存、两种语言场景遍历、正式检查退出码和新增检查的变异测试，均停在开工前。生产资料还没有 `i18n`，集成检查、独立复核和部署接线也未进行。部署流程的 UX 比对使用第一父提交的页面及发布提交的数据块，实际工作流未触发。

### 正式检查的白名单边界

后续按任务书白名单施工，当前尚没有实际生效的过滤规则。

| 位置或判据 | 仅放行的内容与理由 |
| --- | --- |
| `.brand-name` 或标题中的准确品牌词，`#lang-btn` 的语言标识 | `Thoradar`、`EN` 或「中文」是品牌和切换目标 |
| `.beian`、`.meta-cell` 与题录动作内的编号字段，`#tier-filters .tier-chip` 的档位字母 | 只放行备案号、PMID、DOI、试验注册号、期刊标识以及 S/A/B/C/D 单字母，均为标识 |
| `.journal-name`、`#journal-legend [data-journal]`、`.shelf-journal-text`、`.coll-journal > span` | 中文界面只放行与记录或注册刊表相符的期刊名和缩写。与界面词混合的节点只消去对应刊名 |
| 按完整词匹配行业通名 | AI、API、PubMed、DOI、PMID、NLM、RCT、JCR、CAS、IF、ISSN 等保存专业写法，其周围仍扫描 |
| 用户编辑的名称、检索式、主题词、自定义期刊名 | 只豁免可核对的输入值或其展示位置，例如 `#topic-run-title`、`#topic-list .coll-row-main > small[title]` 和 `#pool-title` 的对应值，提示文字照扫 |
| `.pool-ext-item` 与 `#pool-body` 中经缓存识别的私加题录 | 放行题录原文。池外标识、按钮、状态行和错误提示照扫 |
| 文献正文中可核对的专名、缩写、人名和机构原文 | 只在中文正文对应字段放行这些值，完整拉丁语句按正文语言判定 |

旧版缺 `i18n` 的正式记录应单独按篇计数。命令未带 `--allow-missing-i18n` 时必须判败，使用开关时仍需报告计数。此项尚未接入。
