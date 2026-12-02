暂缓放行 `fd9e5bd`。已复现两处 F12 覆盖偏差，共用浏览器闸仍挡住独立 Chrome 验证。
当前发现 3 条（高 0 条、中 2 条、低 1 条）。
未验 Chrome 真实鼠标与触屏派发、实际命中边界、浏览器 F12、真机触摸及非 Chromium 浏览器。

## 一、放行判定与发现

对象是 `169309c..fd9e5bd`。以下日志和脚本相对于 `D:/claude-tmp/T1130-I18N-BUILD/v5-evidence/`，复现命令在该目录的 `clone/` 执行。浏览器检查和离线结果分别记录。

### 中｜F12 合成场景把 RCT、AI 和综述归成默认形状

`tests/ux/ux_radar.mjs:111–116` 给三类研究分别填 `Randomized controlled trial`、`Machine learning` 和 `Systematic review`。把这三串交给候选 `index.html:1652–1659` 的 `protoStudyKind()`，均返回 `pending`。随机场景与容量场景漏掉了声称覆盖的两种旋转方点和综述三角。运行 `node ../fixture-kinds.mjs`，退出 1，原始输出 `fixture-kinds.log`。建议构造样本后先断言实际 `.proto-kind-*` 类名和点宽。

### 中｜F12 提示对账漏计真实列表行

`tests/ux/ux_radar.mjs:75–76,104–106` 以 `filtered().length` 作为列表行数。`index.html:1860,1922,3462` 的实际列表可以混排个人池外缓存。运行 `node ../oracle-static.mjs`，退出 0。它提取候选判定代码并用受控输入重放两边偏差。291 行、122 篇上盘时，F12 把正确的 122 与 169 判成错，要求 122 与 168。另一样本增加一条重复列表行，F12 仍接受旧提示。证据 `oracle-static.log`。建议以 `#queue-list` 实际按钮行与盘点 ID 的交集对账。

### 低｜归档复跑脚本忽略浏览器闸的失败

`docs/tasks/T1130-I18N/radar-acc/tools/local-m1.sh:25–34`。把等待程序换成只返回 3 的替身、把 node 换成只打印的替身，保留归档脚本的函数体。等待失败后仍调用 node。期望测试退出 1、实际退出 0 时，函数也返回 0。运行 `E:/Python/python.exe ../archive-wait-fault.py`，退出 0，见 `archive-wait-fault.log`。建议检查等待退出码，并传播与期望不符的测试结果。

## 二、八项核对

| 项 | 复现命令、退出码和原始输出 | 独立结果 |
| --- | --- | --- |
| 1 范围 | `git show fd9e5bd --stat --oneline`，0，`scope.log`。`E:/Python/python.exe ../source-check.py`，1，`source-check.log`。`git diff --check 169309c fd9e5bd`，2，`diff-check.log` | 12 个路径都在允许范围。证据克隆跑前跑后均为 0 条变更，见 status-before.log 与 status-after.log。第四提交与父提交和 `7b2cf8e` 的嵌入块、注入复制、时间窗合并三段逐字节相同。指定 `73dd34e` 的块长 184342，候选 470346 字节。两段逻辑各 111、816 字节且相同。中间有日报数据更新。归档文本 9 行有行尾空白 |
| 2 队列点真击与负对照 | `pwsh -NoProfile -File ../run.ps1 native` | `inset-back.html` 已从 git blob 只替换唯一一处 `-7px` 为 `-5px`。按样式计算，2px 边框使伪元素基准宽度为 w−4，外扩 7px 后直径 w+10，回退到 5px 则为 w+6。受共享浏览器闸阻塞，未复现原鼠标/触屏现象 |
| 3 实际重叠及间隙 | `pwsh -NoProfile -File ../run.ps1 geometry` | 真实 1 天/7 天及合成双 9px 方点、六窗口、DPR 1/3 和四种亚像素相位的浏览器测试未跑。没有把名义圆与事件目标互相替代 |
| 4 提示数字与显示性 | `node ../render-static.mjs`，0，`render-static.log`。浏览器入口 `pwsh -NoProfile -File ../run.ps1 counts` 待跑 | 用候选的筛选、队列渲染和盘点渲染函数，输入仓内 7 天数据及六种盘宽，逐条从生成的按钮标记计数。11 个状态含五类筛选和空态，双语共 132 幕，68 幕有提示、64 幕空串，0 对账差异。1440×900 默认 290 行、121 篇上盘，提示 121 与 169。真实浏览器控件及样式仍待核 |
| 5 44% 常规与坏样本 | `node ../packing-static.mjs`，0，`packing-static.log`。`pwsh -NoProfile -File ../run.ps1 fixed` 与 `edge-443` 等闸 | 式算六档正常均低于 44.05%，最大 43.8000%。只把 `.44` 改成 `.443`，按同一盘宽输入有 5/6 档超 44.05%。1440×900 约 44.0083%，处在现容差以内。F12 真实浏览器退出码未取得 |
| 6 采样圈深度 | `pwsh -NoProfile -File ../run.ps1 holes` | F12 取 `R−1.5` 和 `R−2.8`，`inner` 被同一行的比较过滤掉。1.5／1.2／1.0／0.5px 在 Chrome 的检出分母未验，源码只能确定无取整时浅于 1.5px 的洞可躲过这两圈 |
| 7 七种自检 | `node ../measure-static.mjs`，0，`measure-static.log`。浏览器入口 `pwsh -NoProfile -File ../run.ps1 controls` | 把实际 `measurePage` 接上独立受控的元素与几何输入。七项变坏指标依次 1、1、24、1、1、1、1，恢复全为 0。44.2% 在旧 0.3 容差下仍是 0。F12 原自检在浏览器的七次结果未取得 |
| 8 今日及 9px 容量 | `node ../packing-static.mjs`、`E:/Python/python.exe ../packing-opt.py`、`E:/Python/python.exe ../packing-global.py`，皆 0。`packing-static.log`、`packing-opt.log`、`packing-global.log` | 按桌面、窄桌面、390、验收档、矮屏、320 的顺序，今日公式 55／55／55／55／51／52。单 9px 点的 21 篇场景是 21／21／21／21／17／17。现两档小窗的 55/55 有计算构造，Chrome 验证待跑 |

### 容量构造

`packing-input.json` 使用候选的 55 枚实际点尺寸和研究类型。`packing-full-witnesses.json` 给出 331.5px 与 300px 盘各 55 枚坐标。计算为方点热区在名义半径外再留 2.4px、其余留 1.45px。两盘的最小加余量热区间距各 0.20 CSS px，最外缘分别 43.9819%、43.9800%，并验证可见形状留在扇区、不同分数径向有序。这个构造的浏览器结论取决于实际边界是否落在输入余量内。没有把计算构造当作现页面已经放下 55 篇。

## 三、地图影响

建议在 `docs/tasks/T1130-I18N/task-map.md` 的 D37 记录本次目标提交、F12 的两处覆盖偏差和独立浏览器验收状态。架构说明若引用容量，分别注明当前页面实装数和计算构造。任务地图原文件未写入。

## 四、遗留风险

两次共享闸回执均为 `still busy after 840s (count 4); nothing started`。`busy-details.log` 记录到其他席位的主进程 PID 34824 和 3 个派生进程。独立浏览器启动数为 0。`wait-coordination.log` 留有本席曾撤回重复等待的两个 PID 的身份核对及逐 PID 终止后复查。第二次超时后撤掉本席队列和轮询，PID 460、51156、41828 逐一复查均已退出。原始记录见 `fixed-gate.log` 和 `final-pid-check.log`。

原始日志中的数字是命令输出或已标注的计算。上一席、主控的浏览器数未计入独立复跑结果。
