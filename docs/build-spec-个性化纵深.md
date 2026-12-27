# Thoradar 个性化纵深 · 施工规格书（DELIVERY-1108-SPEC）

> **适用版本（2026-12-16 核对）**　这是 2026-11-08 单文件前端的历史规格，含 11 月末的施工回填和 12 月初的展示补记。下文的行号、验收记录和「已交付」只适用于当时的版本。
>
> **现行规格**　模块化前端使用 v2 数据。官方雷达按六个方向汇总。旧方案和批量分类已由本地关键词匹配替代；自由加刊仅筛选站内文献，不再抓取池外文章；浏览器端自带模型接口与个人 AI 深读已下线。入口见[架构地图](架构地图.md)。行为以[前端契约测试](../tests/v2/test_frontend_contract.mjs)、[个人设置](../assets/personal.js)、[导入导出](../assets/app.js)和[筛选逻辑](../assets/catalog.js)为准。
>
> **现行保存顺序**　同一浏览器、同一站点的新版标签页用 Web Locks 排队，保存时重新读取本地内容，合并这次编辑。缺少这个锁时，每页自行排队，IndexedDB 读写事务仍能让各页依次处理。数据库 `thoradar.reader` 的 `versions` 对象仓库里，`latest` 只存阅读视图、个人方向、选刊、自由加刊的版本号和语言值。四份内容连同各自的 `readerRevision` 留在 `localStorage`，版本记录不含列表或阅读历史（浏览器端不再提供个人模型设置）。
>
> **跨页边界**　升级后请刷新所有已打开的旧页。旧页不登记版本，整份写回可能覆盖新收藏、已读、方向和选刊，也能让取消的记录回来。旧页写阅读记录会沿用原版本号，新页无法识别这样的改写。本页看到的值可能落后，即使通知只迟 100 毫秒，若版本看似一致也可能先写入。别页修改后，本页显示不会自动跟着变，刷新可见。导出重新读本地最新可见内容。
>
> **等待与例外**　发现版本落后才等通知。相关通知或存储清空后再查，连续 4 秒无通知也要核对版本记录和本地原文。仍失配且两者不变时才按本地内容继续。通知超窗仍可能覆盖，内容一直变化则等待无总上限。本地写入和版本更新都成功才清失配的旧标记，只读导出不清。浏览器有锁接口但申请被拒会报保存失败。版本库不可用时仍可写本地，跨页保护减弱。已读翻页和刷新补存已读只查阅读视图，保留其他标记。
>
> **期刊设置**　选刊读不出时，有官方名册才能在下次改动时按默认列表重建。没有官方刊，期刊修改不保存，带期刊的备份整份拒绝。
>
> **期刊备份**　导出不查名册。只要本地存有可读的第 1 版选刊记录且名单是数组，就原样写入选刊和开关，主动清空的名单也会写入。没存过或读不出时省略选刊和开关，不把临时默认值带到别处。自由加刊按页面读出的本地名单导出（旧版本存下的其他写法，按页面显示的样子写）。只导入自由加刊时，替换本机名单并清理失效的选刊。一本自由加刊的刊名与另一本的编号相同时，导入会把两本合并为一本。
>
> 名册有官方刊时，导入按页面名册、文件和本机自由刊核对选刊。新旧格式任一名单为空或有未知刊，选刊、只看选刊开关、自由加刊全部保持原样。其余有效的收藏、已读、方向、语言、主题和天数照常导入。提示给出未知数量及最多五个名字。全部认识时照常去重并提示。名册恢复后刷新可再导同一文件。
>
> **首屏恢复**　正常首屏直接显示。内嵌数据损坏时马上显示“正在加载页面…”，等待 `data/v2/boot.json` 最多 8 秒。整包取不到、超时或校验失败，改走清单和分片。读者可点“重试分片”恢复阅读。名册须等整包可用后刷新才能恢复。首屏显示前，启动脚本出错会提示“页面没有加载出来”，可点“重新加载”。首屏显示后再出错，不再显示这个重载入口。
>
> **旧数据**　保留旧键不代表自动迁移。当前页面不读取旧合集、阵地方案、分类结果、池外缓存及已下线的个人模型/深读缓存，也不把阵地 v1 自动转为 v2。旧数据请另行保留，按需在「我的方向」「我的期刊」重建。原有视图设置会合并保存。可兼容的方向关键词和自由加刊见 §1，导入导出仅覆盖个人方向、选刊、自由加刊、收藏、已读与视图设置。

> 下述硬编码文案已由 `assets/i18n.js` 替代。旧抽屉已由「我的方向／我的期刊／收藏与备份」三个子页替代。

> 施工状态注记（主控 2026-11-08）：本规格基于无 I18N 的现状写成；语言切换开关（I18N 层）正由并行席施工，合并后本规格新组件的文案一律走 I18N 表。

依据：Astra 架构卷（T1107 只读评估）＋ index.html 现工作树（2072 行）。行号为现树锚点，施工以函数名定位优先。
现状参照：**无 I18N 层**（UI 文案硬编码中文，新组件沿用，不立 i18n 脚手架）；`[hidden]{display:none!important}`（L27）是全站显隐唯一通道；个性化三分区＝coll-drawer 内 collections/sectors/topics 三 tab（L2009 `protoPersonalPanels`，切 tab 只走 hidden）。
总原则：浏览器端独立个人分类层，只写个人 sector_ids；公共管线（SITE_DATA/注入数据/官方 jcat）零动；引擎（thoradar_engine.py）零动。

## 1. 数据形状

### 1.1 thoradar.sectors.v2（`LS_SECTORS` L728 改指 v2；v1 键原样保留不写）

> 已由「我的方向」的名称和关键词替代。方向保存在 `thoradar.topics.v1`，读旧条目时也识别 `query`。

```js
{version:2, active:'s_*'|null, schemes:[{
  id:'s_[\\w-]{1,64}',            // 沿用 v1 id 正则（L736）
  name:'≤60字',
  mode:'journal'|'topic',         // 新增；迁移默认 'journal'
  sectors:[{
    id:'g_[\\w-]{1,64}', name:'≤60字', folded:bool,
    journals:[{k,nlm}],           // mode=journal 生效，v1 语义零改
    words:{include:[词≤40字]≤20条, exclude:[词≤40字]≤20条}  // 新增；journal 模式下为空数组共存
  }],
  order:[gid]                     // 归一规则沿用 sanitizeSchemes（L750：悬空剪＋缺位补尾）
}]}
```
### 1.2 v1→v2 迁移（loadSchemesStore L757 内一次性、幂等）

> 已由直接读取个人方向和已选期刊替代。页面不再执行下述方案迁移。

读 v1 →逐 scheme 补 `mode:'journal'`、`sectors[].words:{include:[],exclude:[]}` →过 v2 sanitize→写 v2；**v1 键不删**（回退锚点）。active/方案顺序/阵地顺序/折叠/刊关联原值透传。仅当用户首次保存主题词时该 scheme 才切 `mode:'topic'`；「转回期刊模式」切回但 words 保留不清（再转主题可续编）。
### 1.3 分类结果存储＝新键 `thoradar.sectorcls.v1`（不内嵌 v2：体积与失效节奏分离）

> 已由浏览器按关键词即时匹配替代，不写入 AI 分类结果。

```js
{v:1, schemes:{[schemeId]:{fp:'配置指纹', items:{[pmid]:{sec:'g_*', src:'llm', ck:'全缓存键', at:epoch}}}}}
```
上限：每方案 items≤2000，超限丢 at 最旧。kw 预分类结果**不落盘**（纯函数即算即用）。删阵地/删方案→连带剪除对应 sec 条目。
### 1.4 缓存键（对应 Astra：PMID＋内容哈希＋配置哈希＋提示版本）

> 已由本地即时匹配替代，不再计算分类缓存键；浏览器端手动深读与个人模型接口也已下线。

```
ck = `${pmid}|${h8(title+'§'+abstract)}|${h8(JSON.stringify([words,order,sectorIds]))}|${CLS_PROMPT_VER}|${cfg.model}`
h8 = crypto.subtle SHA-256 取前 8 hex（GitHub Pages 为 https 可用）；file:// 降级 djb2。fp＝第2/3段合成。
```
命中判定＝ck 全等；不等＝陈旧（重分类或走回退链）。CLS_PROMPT_VER 初版 `'cls-v1'`，提示词变更必须同步升版。
### 1.5 池外扩展名册＝新键 `thoradar.journals.ext.v1`

> 已由「自由加刊」替代。仍读取这个键中的刊名、缩写和 NLM 编号，也接受旧字符串条目。只筛选站内已有文献。

`{v:1, journals:[{k(大写缩写≤120), nlm, title, isoabbr, issn, addedAt}]}`。
`resolveEntryKey`（L665）追加左联：官方名册未中→ext 名册→k；两不中才 null（失效）。池外刊从此不再标失效；其无官方 jcat，分区徽章标「未分类·池外」，不进官方分组。
### 1.6 池外拉取缓存＝新键 `thoradar.poolcache.v1`

> 已由站内文献筛选替代，不再按刊从站外拉取或使用这份 24 小时缓存。

`{v:1, byNlm:{[nlmid]:{at, until(=at+24h), total, pmids:[≤50], items:[≤50]}}}`；过 until 即陈旧。T1125-POOLUP 起 `items[]` 增加 `day:'YYYY-MM-DD'|''`（entrez→ArticleDate→Journal PubDate 首个精确日），仅供个人时间窗；旧缓存仅有年份时不猜日期，须显式刷新补齐。

### 1.7 池外混排偏好＝新键 `thoradar.poolview.v1`

> 已由「我的视角仅看已选期刊」替代。开关保存在 `thoradar.myjournals.v1` 的 `filterOn` 中。

`{v:1,mix:boolean}`；缺键／坏档默认 `mix:true`（PI 五点定案①）。只控制个人派生视图，不触发网络，不写官方数据集。

## 2. UI 组件

### 2.1 方位主题编辑器（sectors tab 内，renderSchemeEditor L1408 的 innerHTML 扩展；**不新增顶层 section**，免改 protoPersonalPanels）

> 已由「我的方向」编辑器替代。关键词按任一命中，方向可以重叠。雷达按方向统计。

- 显示条件：scheme.mode==='topic'（或编辑中点「转主题模式」）且已选中阵地。
- DOM（拼入 assignHtml 分支）：
```
<div id="topic-words">
  <p class="coll-section-title">主题词 · ${sector.name}（include n/20 · exclude n/20）</p>
  <div class="tw-chips">词条 chips[data-tw-del] ＋ <input id="tw-add-include" maxlength="40">（Enter 暂存）</div>
  <div class="tw-chips">exclude 同构（id=tw-add-exclude）</div>
  <div class="coll-toolbar"><button data-tw-mode-topic>转主题模式</button><button data-tw-save>保存并重分类</button><button data-tw-mode-journal>转回期刊模式</button></div>
  <p id="tw-hint">${护栏拒收/钳位提示}</p>
  <p id="cls-progress" hidden>分类中 批次 x/y · 命中缓存 m · 失败 f</p>
</div>
```
- 交互流：输入 Enter→写内存 draft（沿用 topicDraft 模式：不重拼不落盘；焦点保护照抄 L1481-1487 input 分支）→「保存」→护栏① sanitize→`mode='topic'`→persistSchemes→剪 sectorcls[schemeId]→P1 kwClassify 即时 render()；（P2）classifyScheme 异步、每批完成 render()。编辑期间再点保存→clsAbort.abort()＋clsGen++，旧响应不得落盘（见 4.2）。
- **雷达反映＝单点改造 render() L1177-1187**：
```js
const assignOf = keyMap ? p=>sectorAssign(scheme,keyMap,p) : jcatOf;
// sectorAssign: mode==='journal' ? schemeSectorOf(keyMap,p)
//             : (clsHit(scheme,p)?.sec || kwClassify(scheme,p) || UNGROUPED_ID)
```
另两处直接调用 `schemeSectorOf` 的旁路必须同改：`schemeUniverse` L788（盘面归属）、`gsecCounts` L802（徽章计数）——三处共用 sectorAssign，保证扇区标题/扇面位置/计数一致。`scope-subtitle` L1198 追加主题态文案：「方位＝主题阵地（方案：X · 主题词 y 条）」。

### 2.2 期刊勾选导航·按官方分组批量勾选（指派区 L1430-1432）

> 已由「我的期刊」的核心池、扩展池勾选和全选替代。只保存一份选择。

- registryGroups()（L1281）现有输出（9 上盘类＋6+7 合并＋待定）每组表头加 `<input type="checkbox" data-sec-checkall="${g.cat}">`：勾＝该组全部 items 循环 assignJournal 进当前阵地；部分勾用 indeterminate 态。
- ext 名册条目追加尾组 `label:'池外 · 未分类'`，徽章「未分类·池外」。

### 2.3 池外刊添加 UI（指派区工具条「＋ 池外期刊」）

> 已由手动填写刊名或缩写替代，不再从浏览器检索 NLM 目录。

流程：弹出检索 input（复用 coll-search 样式）→防抖 800ms→esearchNlmCatalog（5.1）→候选列表（规范刊名/NLM ID/ISSN）→点选→confirm 卡片确认→push ext 名册→persist→render()。重名保护：k 已在官方名册或 ext→提示已存在，不重复入册。

### 2.4 池外文上个人盘·混排带标（T1125-POOLUP）

> 已由当前时间窗内的站内筛选替代。没有池外混排开关、过期标记或池外篇数配额。
- 队列筛选区新增 `#pool-mix-toggle`，默认开、跨刷新保持；只读已入册刊的 poolcache，经 `poolPapersDerived()`／`personalFiltered()` 并入个人概览与阅读队列。每条沿用 `.badge` 标「池外」，详情明示无官方档位／评分／阵地。FIXK：缓存过 until 照常混排但追加 `.badge.stale[data-pool-stale]`「已过期」；详情「预警状态／精选状态／出版状态」三格与状态胶囊对池外一律「未核查」（池外不做这些核查，中英成对）；阅读卡不再重复英文副标（池外无中文题名，主标题已是原文）。
- 有池外可见条时按日期新→旧混排，同日池外在前，同日官方保持原评分顺序；无池外名册／无可见池外条／开关关时官方结果逐对象同序。FIXK：阅读视图 top12 改经 `readingTop12()`——池外派生条 ≤3 条、其余位置由官方条按混排原序补满（GLM B2-1：17 条高产池外曾把官方挤出前 12），概览完整队列仍全列出；切阅读视图时的选中篇校正与渲染共用这同一份 top12。
- 筛选口径：检索、合集、刊源同官方；池外无 tier，不受档位开关影响；快筛非 all、书架过滤、官方或自定义阵地过滤选中时排除池外。FIXK：池外入窗改走 `poolInWindow()`，上界＝max(官方锚点日, 浏览器本地当天)、下界仍按官方锚点起算（GLM B2-2：官方数据滞后时新拉到的池外新文可入窗），官方 `inWindow()` 一字不动；PubMed 入库美东时区与本地日历的错位只挂账不处理。官方在列为空而池外在列时，雷达空态改写「官方当前筛选下无在列信号；池外缓存有 N 条在信号队列」。
- 官方雷达、扇区计数、设计图例仍只消费 `filtered()`；池外永不写 `PAPERS`／`SITE_DATA`。

## 3. 分类模块

> 已由 `assets/catalog.js` 的 `matchesPersonalDir` 替代。个人方向不再运行批量 AI 分类。

```js
// P1 确定性（零网络零 LLM）
kwClassify(scheme, p) -> secId|UNGROUPED_ID  // 纯函数；按 scheme.order 取首个命中阵地：
//   include 任一词（不分大小写）子串命中 title+abstract，且该阵地 exclude 零命中；未中任何 include→下个阵地→未分组
clsHit(scheme, p) -> {sec}|null              // sectorcls 查表；ck 不全等＝陈旧返回 null
// P2 LLM（复用 aiMessages L1628 原签名不动）
CLS_SYSTEM = '固定常量串（见 4.2；无任何模板插值）'
classifyBatch(cfg, scheme, papers, signal) -> Map<pmid, secId|'none'>
sanitizeClsOutput(text, batchPmids, validSecIds) -> Map|null   // 护栏③；禁止按序兜底
async classifyScheme(schemeId, {force}) -> {done, cached, failed}  // 编排器
```
- classifyScheme 编排：目标集＝windowPapers()（当前时间窗）→滤除 ck 全等已缓存→余量夹 `CLS_RUN_CAP=200`→`CLS_BATCH_SIZE=20`/批串行 for 循环（骨架照抄 runTopic L1721-1741）→批间 `sleepAbortable(PUBMED_THROTTLE_MS)`→`AI_RETRY=1`→批失败整批回退 kwClassify→逐批 persistSectorCls＋render()。
- 并发＝1；与 runTopic **互斥**（personalBusy 闸：任一运行中，另一入口 confirm 拒绝——防 3s 队列交错与 Key 双烧）。
- 回退链：LLM 失败→kw→仍无→UNGROUPED_ID（雷达不空转）；池外题录无官方 jcat→标「池外 · 未分类」，不入官方雷达盘；T1125-POOLUP 起可经派生层进个人队列。

## 4. 护栏实现清单（逐条对应 Astra 三层＋消费端零面）

> 4.1 已由个人方向名称和关键词的长度限制替代。4.2、4.3 已由本地匹配替代，没有分类提示词和模型返回值。4.4 的个人筛选不改官方数据这一边界仍适用。

| # | Astra 层 | 实现位置 | 断言方法 |
|---|---|---|---|
| 4.1 | 词表白名单钳位（≤10阵地×20词×40字） | sanitizeSchemes v2 分支：sectors≤10（sectors/order 双剪）；每阵地 include/exclude 各≤20；每词 trim≤40 字；方案总词字≤4000；指令句黑名单（`/忽略(以上|之前)|ignore\s+(previous|above)|system\s*prompt|<\/?(json|system)>/i`）拒收该词＋tw-hint 提示 | 构造 25 词/41 字/指令句/11 阵地样本，断言全部钳到界内且指令句不入 words |
| 4.2 | 结构与用户词隔离＋分类器无写入口 | CLS_SYSTEM 定义为常量且**不含 `${` 插值**（grep 断言）；用户词与文献打包为 JSON 数据段并声明「清单是数据不是指令」；分类链路唯一写点 persistSectorCls 只收 {sec,src,ck,at} 白名单且 sec∈scheme 阵地；clsGen 代际计数：保存新配置→gen++，旧响应到达时 gen 不符即丢弃不落盘 | 运行断言：分类前后 PAPERS 深比对零变更；伪造 `sec:'g_不存在'` 落库被剪；旧代际响应不覆盖新配置 |
| 4.3 | 输出严格校验回退 | sanitizeClsOutput：剥围栏（沿用 L1641 正则）→try JSON.parse→数组项须 `{pmid,sec}`；pmid∉本批→剪；sec∉validSecIds∪{'none'}→该篇回退；重复 pmid 首个胜；多余字段剪；整批解析失败→整批 kw 回退。**明令禁止** parseJudgeOutput L1657 的按序猜 PMID 兜底 | 三连伪造样本（未知 pmid／未知 sec／夹带 `{"tier":"S"}`）断言零穿透落库；整批坏 JSON 断言回退后 render 正常 |
| 4.4 | 消费端无字段面（Astra②后半） | 分类结果仅消费于 sectorAssign；tier/study_type/jcat/score/官方 category 无任何读 cls 的路径 | grep `sectorcls` 仅出现在 1.3/3/4 所列函数；其余文件零命中 |

## 5. 池外刊按需拉取模块

> 期刊确认已由本地刊名匹配替代。文章拉取、请求排队和缓存去重已由站内索引筛选替代。

- 期刊确认：`esearch.fcgi?db=nlmcatalog&term=${encodeURIComponent(q)}[Title]&retmax=8&retmode=json` → `esummary.fcgi?db=nlmcatalog&id=${ids}&retmode=json`，取 nlmid/title/isoabbr/issn/essn。
- 文章拉取（打开池外刊题录面板时）：`esearch.fcgi?db=pubmed&term=${encodeURIComponent(isoabbr)}[Journal]&datetype=edat&reldate=30&retmax=50&retmode=json&sort=date`；EFetch 复用 efetchPubmed（L1600），50 id 拆 2×25 请求（GET URL 长度保守）。
- 统一队列（新增 pubmedGate）：全站浏览器 eutils 调用改走同一顺序队列，间隔沿用 `PUBMED_THROTTLE_MS=3000`；runTopic L1712/1725/1740 的手工 sleep 迁入 gate（个人层内改，引擎 0.35s 锁不涉及）。429/503→指数退避 3→6→12s＋±20% 抖动，上限 3 次，超限整批失败走回退文案。`navigator.locks`（Web Locks）协调同源多标签页，无该 API 静默降级为单标签页队列。
- 缓存/去重：poolcache 24h；打开面板**先渲缓存再后台刷新**，断网保留旧结果；PMID 去重：与 PAPERS 撞者标「已在官方池」，不重复展示题录也不重复混入个人队列；跨池外刊同 PMID 首个入册刊胜。池外拉取走 `efetchPubmed(...,true)` 另取精确 `day`，主题检索默认输出形状不变。

## 6. 分阶段施工切分

> 以下验收记录只对应旧版，各项替代关系如下。
>
> - P1 已由「我的方向」和官方六方向替代。
> - P2 及其七条回填中的批量分类已由本地关键词匹配替代；浏览器端自带模型接口与手动深读已下线。
> - P3 已由「自由加刊」替代。
> - 池外混排已由「我的视角仅看已选期刊」替代。

**P1（零 LLM 可用）**：v2 schema＋迁移＋主题编辑器＋kwClassify＋render 单点接入＋护栏①。
验收：v1 老库读入→方案 ID/顺序/折叠/active 全保留且 mode=journal，盘面与 v1 逐项等价；编辑主题词保存→雷达方位/徽章/计数即时重排且全程零网络；4.1 样本全部钳位；官方九阵地与合集功能回归无损。

**P2**：CLS_SYSTEM＋classifyBatch＋sanitizeClsOutput＋sectorcls 存储＋进度 UI＋personalBusy 互斥闸。
验收：无 Key 只出 P1 结果不报错；有 Key 20/批串行、批间≥3s；4.3 三连伪造零穿透、坏批回退官方 jcat 渲染不断；编辑后旧响应不落盘（clsGen 断言）；ck 命中零新增请求；PAPERS 深比对零变更。

> **P2 施工回填（T1125-AICLS·2026-11-26·已交付待独立复核）**：实现与上文有七处取舍——
> ① §2.1「保存→剪 sectorcls[schemeId]」落地为「方案配置签名变了才剪」：没改词再点保存时缓存仍 ck 全等有效，不白清、不重花用户的 Key（与上文「ck 命中零新增请求」对齐）；
> ② §1.4「fp＝第2/3段合成」落地为「配置哈希｜提示版本」（降级哈希另带 `~djb2` 标记）：fp 是方案级，容不下逐篇的内容哈希；两种哈希算出的 ck 互不相认；
> ③ personalBusy 闸多管一处：深评（PI 定案新增的按需 AI 任务，缓存键 `thoradar.deepreview.v1`）同样纳入并发＝1；
> ④ §2.1 进度行另加「停止」钮（在途可中止，已落库批次保留）；无 Key 时进度行给一句说明，不算报错；
> ⑤ §4.2 作废判定＝代际 `clsGen`／方案已删／配置签名三条线，「保存」这条线之外的删阵地、删方案同样生效（批间等待睡醒先看一眼，不再发下一批）；
> ⑥ 上文「坏批回退官方 jcat」落地为 §3 的「整批回退 kwClassify」（关键词→未分组），官方 jcat 本就不因 AI 分类而变；另：`aiMessages` 签名与请求构造逐字不动，只在出口两行各套一层打码（钥匙零回显）；编辑器焦点保护延伸到阵地重命名框；
> ⑦ 两处缓存（分类／深评）写不进浏览器存储（配额／隐私模式一类）时各提示一句（`cls.save.fail`／`deep.save.fail`），不抛异常、结果留在内存、本次浏览照常生效。


**P3**（可独立于 P2 并行）：nlmcatalog 确认＋ext 名册＋resolveEntryKey 左联＋池外题录面板＋pubmedGate＋poolcache。
验收：确认入册后该刊不再标失效；24h 内二次打开秒开零请求；与主题运行排队互斥串行；429 退避后拉取成功；断网展示旧缓存；池外论文不出现在官方雷达盘。

**T1125-POOLUP（单B）**：池外缓存派生层＋个人混排开关＋带标概览/阅读/详情。
验收：默认混排带标；开关跨刷新；时间窗与各项筛选按 §2.4 逐项有探针；官方/跨刊 PMID 去重；无缓存零拉取、24h 零请求、显式刷新即时重渲、断网留旧；无池外名册时官方视图与基线逐项等价；单A功能面零回归。FIXK 返修后：阅读上限／独立锚当天／诚实性措辞与空态各有探针（S09–S11），变异原 18＋GLM 并入 15＋FIX 自证 6 全杀。

## 7. 不做什么（机器禁区）

> 本节的单文件数据入口已由首页首屏数据和 v2 索引、日片替代。池外名册和混排已由本地加刊与筛选替代。官方九阵地已由六个方向替代。个人设置仍不改写官方数据。旧引擎参数是否仍适用待核。

- 不动公共数据管线：SITE_DATA、INJECTED_PAPERS、data/radar_latest.json、mergePapers/inWindow 语义零改。
- 不动引擎：thoradar_engine.py 的 min_gap 0.35、LIBRARY_PRESCREEN_SYSTEM、精评七类 category 生成，一行不碰。
- 不动官方名册钉表：SITE_DATA.journal_ids/journal_meta 本体只读；池外刊只进 thoradar.journals.ext.v1。
- 不动官方九阵地：JCATS/jcatOf/JCAT_OFFDIAL/「待定」语义零改；官方数据与筛选语义零改。T1127-UX 起展示层按 §9 原地瘦身，不再要求与旧版 DOM／截图像素逐项等价。
- 分类结果不回写：tier/study_type/score/jcat/官方 category/topicruns 永不被个人分类写入。
- 池外论文不进官方数据集／官方雷达盘：只写 poolcache；T1125-POOLUP 起可经个人派生层进入概览、阅读队列与详情，永不写 `PAPERS`／`SITE_DATA`／官方九阵地。
- 静态站边界：localStorage 配置不进任何 CI/云端；不做自动定时任务。

---

## 遗留风险

> 旧分类与池外检索已由本地匹配替代。历史风险是否在旧版得到验证待核。

分类错分率未经实测，Astra 明示提示词分隔与白名单不能证明注入已消除——格式合法的恶意错分仍可能发生，仅被限制在个人视图扇区归属；kwClassify 的子串匹配对同义表达、否定句、跨主题文章会漏分错分（仅作预览/回退）；nlmcatalog esummary 字段形状、GitHub Pages 上的 CORS 实际表现、共享出口 IP 合并触发 NCBI 限流（无 key 3 req/s 是出口级而非浏览器级）均需 P3 实装后用真样本验证；v1 键保留回退但双键并存期若 builder 误写 v1 会造成分叉，验收须加 grep 断言 v1 只读不写。

---

## 8. 规格偏离追认记录（2026-11-25·T1122-POOL）

> 第 1、2、8 项已由自由加刊表单替代。第 3–7 项已由站内文献筛选替代。下表只记录旧版取舍。

P3 施工共 8 处偏离本规格书字面，均由真实 NCBI 样本逼出（样本档＝`T1122-pool/deliver/T1122-POOL-evidence/logs/ncbi-real-samples.txt`、`ncbi-error-shapes.txt`）。主控 2026-11-25 裁决：**全部追认**（实做正确、规格字面照改如下），其中 ①②③ 三条经 T1122-XREV-K 交叉复核以新样本独立重证（BMC Surg 100968567／Lancet 446079／缓存 50 条 24h 零请求）。

| # | 规格字面 | 实做（追认为正文） | 真样本依据 |
| --- | --- | --- | --- |
| 1 | 目录检索 `q[Title]` | 缩写字段优先（`[Title Abbreviation]`），未中退 `[Title]` 取 20 条，客户端排序展示 8 条 | `Ann Transl Med[Title]` 0 条、`[Title Abbreviation]` 1 条；`BMC Surg[Title]` 0 条、缩写字段 1 条 |
| 2 | 目录详情取 `uid` | NLM 编号取 `nlmuniqueid`；缩写取 `medlineta`（`isoabbreviation` 恒空） | Ann Thorac Surg：`uid=20795`、`nlmuniqueid=15030100R`（后者才等于官方名册值）；Lancet：`uid=446079`、`nlmuniqueid=2985213R` |
| 3 | 缓存形制只有时间、总数、编号列表 | 缓存多存题录正文 `items`（摘要截 300 字） | 不存正文做不到「24h 内零请求」——两条款打架，以验收条款为准 |
| 4 | PubMed 检索只写缩写 | 无缩写时依次退 ISSN、再退题名 | 部分刊 `medlineta` 为空 |
| 5 | 主题运行迁三处手工等待 | 只迁 E-utilities 调用那一处；另两处是 AI 批次节拍，原样保留 | 语义不同，迁移会造成 AI 节拍被限速器误伤 |
| 6 | （无超时规定） | 新增 20 秒兜底超时 | 悬挂请求会攥着跨标签页锁不放 |
| 7 | （无报错形制规定） | NCBI 报错（HTTP 200＋`ERROR` 字段）按失败显示，不缓存 24h | db 名写错、检索式语法坏均回 200＋ERROR；当 0 命中缓存会把错误冻 24 小时 |
| 8 | （无断行样式规定） | 面板头、卡片副行、添加器副行可断行；入口＝指派区工具条（先有方案并点「编辑」才出现） | 超长刊名把面板横向撑出（1475>1406） |

---

## 9. T1127-UX 展示层追认（2026-11-27）

> 本节保留旧版验收记录。当前各项对应关系如下。
>
> - 数据与九阵地契约已由 v2 数据和官方六方向替代。
> - 展示尺寸、字号和三栏比例已由 [当前样式表](../assets/app.css)的响应式布局替代。旧截图的像素对照待核。
> - 双视图筛选折叠已由共用筛选弹窗替代。
> - 前 12 篇和「显示其余」已由当前筛选结果的滚动列表替代。
> - 逐篇雷达点已由按方向汇总的趋势雷达替代，详见[雷达实现](../assets/radar.js)。
> - 当前发布检查见前端契约测试。旧探针能否独立复跑待核。

PI 口令「照此施工」，范围为原地瘦身，不重做三视图结构；后续五轮截图反馈与 GLM 独立复核的返修项同属本单。

- **不改的契约**：`SITE_DATA`／`PAPERS`／`mergePapers`／`inWindow`、官方名册与九阵地、筛选交集和 AI 调用时机均不变。旧考卷的「DOM 逐字等价」只对本节批准的展示改形让位；数据面差分与功能探针仍须全绿。
- **批准的展示改形**：顶栏 58px；桌面主区高度按顶栏 58＋页脚 36 扣；雷达盘同时受实际舞台宽、高约束，桌面最大 420px，窄屏最大 560px；管线漏斗撤下；刊源图例、详情元数据折叠；详情摘要与操作位于元数据之前；暂停/深评说明收进 `title`。
- **筛选折叠**：概览与阅读缺省都收起；`protoFiltersOpen` 分别保留两视图在本次会话里的选择，不持久化；`protoSyncFilters()` 统一同步实际显隐、按钮中英文字与 `aria-expanded`／`aria-controls`。
- **阅读可达性**：默认仍为 `readingTop12()`（池外 ≤3）；底部「显示其余 N 篇」经 `protoReadingShowAll` 展示当前筛选下全部条目，筛选或数据窗改变后回到前 12 篇；选中校正与可见清单同源。
- **字号与窄屏**：详情摘要正文 12px 不缩；阅读紧凑标题 14px、沉浸标题 21px；概览队列标题固定 12px，密度按钮只在阅读出现；390px 展开筛选必须竖排且零横向溢出。
- **雷达标记（PI 2026-11-27 认图）**：视觉点径 `5+round(score/100*4)`（5–9px），≤900px 再乘 75%；透明热区仅外扩 5px，密集处不得抢邻点（摆位先算后摆保证：按盘宽与点径算出每扇区容量再落位，任意两点的可点范围不重叠、点不出自己的扇形，放不下的留左边列表、盘角提示行与列表行数对账——D37，2026-12-02 根治并上线；PI 2026-12-02 定位：雷达盘＝看趋势的概览件，大体切合能看即可，不再做微观排布精雕）。选中靠光圈，低分（<45）未读点 opacity 0.68，0 篇不占外围标签；综述三角形等研究设计语义保留，点击与键盘 Enter 均须可选中。
- **整体比例（PI 2026-11-27 认效果图）**：概览桌面左栏 280px、右详情 350px，901–1180px 左栏 240px、右详情 315px；桌面雷达上限 420px 且继续受舞台宽高约束，顶部主 TAB 最小高度 30px。阅读双列卡片、个性化与手机单栏结构不改，已认可点径不变；390px 盘缘标签既有微裁不在本轮扩项。
- **随仓验收**：`tests/ux/ux_probe.mjs` 覆盖双视图折叠、真鼠标清除、六档视口、展开图例、紧凑/沉浸、英文态、390/深色、阅读第 13 篇、雷达点径/热区/形状、雷达摆点（F12 七检：可点范围不重叠、不出扇形不出盘不过 44% 线、容量下限、放不下与列表对账、切视图重摆、检测器自检七处；F8a 自 D38 起不再比点坐标）、三栏比例/TAB 高度及官方面差分；`tests/aicls/aicls_probe.mjs` 与 `tests/poolup/poolup_probe.mjs` 继续守功能与钥匙红线。


> 旧请求队列已由站内筛选替代，以下补记只适用于旧版。

补记（非偏离）：队列失败路径记账＝T1122-FIXG 返修——任何请求尝试（含失败／超时／被取消）都记账并静默满 3000ms，与本规格「间隔沿用 3000」一致，属补实不属改规格。
