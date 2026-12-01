## 首页删去状态句的独立复核回报（复核席·只读·第一批，2026-12-01 09:54–10:10；被审＝提交 `e945375`＋`76e203f`）

> 这份文件是复核席最终回复的原文，由主控代存（复核席没有写权限）。处理结果见 `o2-report.md` 第七节。

**总判断：代码层无卡点（没有推送前必须改的缺陷）；有 1 项须 PI 知情确认、1 项建议推送前补跑、2 项潜伏风险。** 以下全部来自只读核对（按委任状未跑任何命令；`git log` 看不到，提交说明未验）。

### 发现项（按严重程度，共 10 条）

**1. [须 PI 确认·非代码缺陷] 删掉状态行后，≤1350px 视口默认看不到数据日期，「有新版」提示也没了**
- `index.html:227,233,514`（`.scan-meta{display:none}`，`#scan-date` 在 ≤1350 全隐）、`:562-565`（`.filters` 默认收起，`#window-label` 看不到）、`:588`（`#scope-subtitle` 隐）。
- 失败情形：手机或 1280 宽的读者打开首页 → 页面任一处默认不显示 briefing_date；服务工作线程按 `sw.js:126-130` 先给缓存、新版下次打开才生效（`sw.js:142-143` 的主动推送现在无人收）→ 读者看着前一天的清单，既不知道是哪天的数据，也不知道有新版。改前状态行在全部 84 个视口都带日期（`p2-g/s1-old-page.stdout.txt:10` 在 390 视口横幅＝「数据 2026-12-01 · 本地副本 · 已核对…」）。PI 原话引用的整句里含「数据 2026-11-30 ·」，但 PI 是否知道它是窄屏唯一的日期指示，没有证据。
- 不是代码卡点；是 PI 要不要认下这个后果。

**2. [中·证据缺口] 发布闸 7 步只跑了 6 步，`ux_probe` 没在候选上跑**
- `.github/workflows/deploy_oss.yml:52-58`（Verify UX 是发布前一步）；`clone-gates-p1.txt` 与 `clone-gates-p2.txt` 只列 verify-source/deploy/s1/s2/s3＋pytest，`p1-g/`、`p2-g/` 无 ux 产物。
- 我读 `tests/ux/ux_probe.mjs:379` 的 F8 逐键清单不含顶栏，F3/F7 是绝对判据（新页 1440×714 页脚 bottom=714、gap=0），我猜会绿；缺的证据＝在 76e203f 上实跑一次。非卡点，建议推送前补。

**3. [中·潜伏] 「不显示这句话」的检查扫的是全文（含内嵌论文摘要），日常数据里出现同词就会把发布闸打红**
- `tests/smooth/verify-s1.mjs:44` 静态正则含 `已核对|Local copy`，`sourceHtml` 是整份 `index.html`（内嵌摘要与题名）；`:162` 与 `tests/smooth/verify-s2.mjs:188-189` 的 `shown` 扫 `document.body.innerText`（含详情卡摘要），s2 还含 `next visit`。
- 失败情形：某天头条 RCT 摘要写「…at the next visit」或英文摘要句首「Local copy number…」→ s2 的 `state()` 全红／s1 静态红 → 当日不部署。今天数据零命中；出现频率我猜不高但会累积，缺的证据＝对历史几天数据回放。非卡点。

**4. [低] s1 运行期「没显示」判据有两个洞**
- `verify-s1.mjs:162` 的正则不含「有新版」「联网打开」→ 旧页面上 `background-update-keeps-document-and-reading-state` 照过；`?sw=0` 一步不断言 `shown`（横幅「本地副本已停用」仍 PASS）。静态检查的 `'shell\.` 仍能拦字典式回潮，硬编码文案拦不住。非卡点。

**5. [低] s2 退役检查名不副实**
- `verify-s2.mjs:505-518`：名字仍叫 `…notifies-open-reader`，实际验的是测试自己注入的监听器收到了 `thoradar-shell-retired`，页面这条路已不存在。判据本身没松（cleared、unregistered 都要看）。非卡点。

**6. [低] 主控自报「英文 901×700 主区多出一像素滚动条」与实测不符**
- `topbar-after.json` en 901x700 overview：顶栏 `58.9844px`→`--proto-header-h`=59，主区 605，页脚 bottom=700.0，docSW=901 → 刚好填满，无溢出。缺的证据＝主控看到滚动条的那张截图或 scrollHeight。

**7. [低] README 把带日期的决策注写进了说明书**
- `README.md:44`「（页面不显示副本的状态，PI 2026-12-01 要求去掉顶栏里的那句话）」——是沿革不是操作信息；同句其余与实测一致。非卡点。

**8. [信息] 「controls missing on one side: 84」与「deck did not move up…: 28」都是对比脚本自身的假象**
- 84＝旧顶栏第 7 个子元素 `shell-status#6`，`topbar-compare.py:25` 的排除条件 `'#shell-status' not in c['key']` 永远匹配不上 `topbar-measure.mjs:26` 生成的键 `shell-status#6`（# 在尾不在头）。28＝全部 personal 视图行（`.deck{display:none}` 盒子全零）。对线上态的真结论是：控件尺寸 0 变、0 变高、主区随顶栏上移；对无横幅旧页的真差异只有 en 901×700 顶栏 58→58.98（内容撑高所致）。

**9. [信息] 两个小点**
- `verify-s1.mjs:126` `until`=8s 与 `sw.js:43` 取新超时 8s 相等：加一个 8s 挂起场景就会偶发红；s2 的 14s 有 6s 余量。`index.html:634` 的 `grid-template-rows:56px` 无媒体查询：手机上档案拉取失败时首行从自动高（zh 43.1）跳到 56（旧页横幅常驻所以首行恒 56）。

**10. [体系摩擦] 主控的闸脚本在自己「want 1」没满足时仍 `exit=0`**
- `clone-gates-p2.txt`：红样本拿 HEAD~1（已是无横幅页）跑出 0 项红、总退出码仍 0，主控手工补跑才得 4 红。归监察席。

### 逐项回答（只写结论）

1. **脚本**：注册条件化简后与旧的完全等价；`?sw=0` 注销全部登记、只删 `thoradar-shell-` 前缀、异常吞掉，与旧逐字相同；旧脚本里没有无关功能被带走。
2. **样式**：≥901 无提示——顶栏高由 `.topbar{height:auto;min-height:58px}` 定，主区由 `.topbar+.deck{…}` 定（`protoMeasure` 经 ResizeObserver 更新）；≥901 有提示——首行 52／64／56px（46px 是死规则），提示行 16.8px，与旧线上态一致；≤900——三行自动高、`gap:10px`、sticky，主区 `height:auto`；有提示时首行强制 56。84 行测量里无横向溢出、无控件出框；`.topbar+.deck` 只命中 `<main class="deck">`，页面只有一个 `.deck`。
3. **s1／s2**：逐项对照，真正松了的只有 s1 第三开（不再断言 390 视口上有可见日期——因为已无可见日期元素）；其余是「等横幅文字→问工作线程」等价替换。`event.source !== controller` 在 Chrome 可靠。zero-quota：旧 `.catch` 只是超时后留证，结局同样红；`sw.js` 两条路径都会记下 `fallback`，不会新增偶发红。
4. **无人收的消息**：`client.postMessage` 对无监听页面零副作用，退役版同理。失去的提示里，「哪天的数据」（第 1 条）和「有新版」是读者该知道的；`?sw=0` 与退役确认属次要。
5. **残留引用**：活代码与测试零残留；`verify-s3.mjs` 用 `?.` 取 null、自带监听器，不受影响；`tests/i18n/*`、`tests/ux/*`、README 无引用；`#lang-btn` 主监听器在。只剩 `docs/tasks/T1128-*` 历史件与 `design/ux-parent.html` 设计稿还带旧代码，不发布。
6. **README 与说明**：与实测一致（措辞见第 7 条）；「英文 901×700 一像素滚动条」实测不成立（第 6 条）；提交说明本身未验。
7. **三份测量**：抽看均与两份对比表、与 CSS 算术吻合；两个数字的含义见第 8 条。

体系摩擦：第 10 条；另 pytest 的两条旧红只在 e96e40d 与两个候选提交上一致，ff492d5 基线上未亲验。
