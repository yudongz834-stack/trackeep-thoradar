结论　候选 fd9e5bd 的部署模拟和源码闸已过，整套发布闸和三方数字仍待浏览器实测，且任务书所列 73dd34e 内嵌数据同字节的断言已被实测证伪。
发现　高 0 条、中 0 条、低 1 条（任务书数据基准写错），另有 2 条既有 pytest 失败和共享探针占位。
未验　S1/S2/S3、全量 UX、语言检查、F8 旧页基线、F12 旧摆法负对照、真实输入矩阵及三方数字。

## 第一节　发布拦截、重叠误开、提示对账

浏览器前置检查两次退出 3，请求原席释放探针后同一进程仍在。V6 的浏览器未启动，发布拦截、重叠误开、提示错数均未验。

~~~text
s1 browser guard 3 still busy after 840s (count 4); nothing started
s1 browser guard 3 still busy after 840s (count 4); nothing started
shared_busy_count=4
shared_browser_PID=34824 parent_PID=49224 runner=real-click-sweep.mjs
V6 profile Chrome process count=0
Shared browser PID=34824 present=True
~~~

## 第二节　任务书 1–5 核对

在证据夹的 clone 中运行。以下 E 指 D:/claude-tmp/T1130-I18N-BUILD/v6-evidence，命令中的文件名省略了同一输出目录前缀。runs.jsonl 保留完整入参、退出码、计时，同行 stdout/stderr 保留原始输出。

| 项 | 命令 | 退出码 | 结果 |
|---|---|---:|---|
| 1 | git status --porcelain=v1 --untracked-files=all | 0 | 运行前后，隔离工作树与克隆的状态均为 0 行（后测在写交付文件前） |
| 1 | git diff --stat 7b2cf8e..HEAD，git diff --name-only 7b2cf8e..HEAD | 0 | 共 63 条路径，全在 index.html、tests/ux/、docs/tasks/T1130-I18N/ |
| 1 | Python compare.py E | 1 | 仅 SITE_DATA 与 73dd34e 不同，它与 7b2cf8e 和第一父提交逐字节相同。两段数据语义和 .blip 词法规则对照符合预期 |
| 2 | node tests/smooth/verify-deploy.mjs E/smooth-deploy.json | 0 | 32 过／0 败，242.032 s |
| 2 | node tests/smooth/verify-source.mjs E/smooth-source.json --ci | 0 | 5 过／0 败，0.856 s |
| 2 | node tests/smooth/prepare-ci-ux-baseline.mjs $(git rev-parse HEAD) E/ux-baseline-preflight.html | 0 | 原脚本空档预跑。生成文件等于第一父提交 169309c 的整页，844,875 字节 |
| 2 | E:/Python/python.exe -m pytest tests --basetemp E/scratch/pytest | 1 | 247 过／2 败，38.439 s。两个失败均因席判钉表路径不可达。两份测试与对账脚本在 7b2cf8e..HEAD 无文件差异 |
| 2 | E:/Python/python.exe D:/claude-tmp/T1130-I18N-BUILD/wait-probe-free.py 15 | 3 | 两次等窗超时，未起浏览器 |
| 2 | verify-s1.mjs、verify-s2.mjs、verify-s3.mjs、ux_probe.mjs、tests/i18n/probe.mjs | 未执行 | 浏览器闸未放行，含全量 UX、F8 旧基线及 F12 旧摆法负对照 |
| 3 | node --check E/measure.mjs 和 node E/measure.mjs E | 0／未执行 | 独立脚本语法通过。两档视口、两个时间窗、两种指针和两档 DPR 均未运行 |
| 4 | E:/Python/python.exe E/window-input.py | 0 | 静态核到今天列表 65、默认展开扇区入盘候选 55，7 天列表 290、入盘候选 256。实际摆点待测 |
| 5 | 读 deploy_oss.yml 和 runs.jsonl | 0 | 工作流限额 1,500 s，已计时的两个工作流步骤合计 242.888 s，整套时长与余量未量。预先生成基准的检查另有原始输出 |

~~~text
HEAD: briefing_date=2026-12-01, paper_count=65
73dd34e: briefing_date=2026-11-27, paper_count=40
SITE_DATA HEAD==73dd34e: False; bytes=470345; ref_bytes=184341
SITE_DATA HEAD==7b2cf8e: True; bytes=470345
SITE_DATA HEAD==HEAD^1: True; bytes=470345
injected-papers HEAD==73dd34e: True; bytes=110
window-merge HEAD==73dd34e: True; bytes=815
blip rules: 73dd34e=27, HEAD=28
+ .blip.proto-blip.cohort::after{inset:-7px}
changed paths=63; outside scope=[]
prepared baseline bytes=844875; first-parent bytes=844875; exact_full_page_match=True
FAILED tests/test_gate_files.py::ExportReconcileTests::test_reconcile_current_zero_drift
FAILED tests/test_pin_guard.py::PinGuardTests::test_judgment_pins_42_in_classify_py
======================= 2 failed, 247 passed in 35.61s ========================
~~~

## 第三节　数字对拍

在独立浏览器采样完成前，两份对拍记录保留未读。题面已给出的先验数字保留原样。

| 项目 | 主控数（题面） | 上一席数（题面） | V6 实测 | 判断 |
|---|---|---|---|---|
| 今天六档上盘 | 55/55/55/55/51/52 | 55/55/55/55/55/55 | 未量 | 只能核到 55 篇入盘候选 |
| 7 天六档上盘 | 题面未给 | 124/119/122/110/82/85 | 未量 | 只能核到 290 行列表、256 篇入盘候选 |
| 7 天提示三态、合成容量、重画和点选中位数 | 待对拍 | 待对拍 | 未量 | 等浏览器 |

## 第四节　范围与留存

第三次等窗已入队。相同共享阻塞仍在，退出 V6 自己的三个排队进程。以下为 wait-cleanup.stdout.txt 原文节选。

~~~text
Stop-Process -Id 43960 -Force
V6 PID=43960 after=False
Stop-Process -Id 42908 -Force
V6 PID=42908 after=False
Stop-Process -Id 46420 -Force
V6 PID=46420 after=False
V6 profile Chrome process count=0
Shared browser PID=34824 present=True
~~~

V6 的报告、脚本和证据均为本地文件。任务书列出的 73dd34e 是 11 月 27 日快照。D37 的起点 7b2cf8e 已包含 12 月 1 日日报，发布源码验证对实际日报块给出 PASS。部署模拟以模拟命令回放发布逻辑。真实外部发布、真实模型调用、托管 Windows 机器装机耗时和真机输入均未测。
