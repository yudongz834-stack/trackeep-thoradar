# T1128-READABILITY 线上验收

**结论：首屏可读性与正式用语已上线，主控真实线上验收通过。**

- PI 发布提交：`1bd1b7b082c16d0eed4b6bd5159cc45859019401`。
- 工作流：`46176365524`；`smooth-verify` 与 `deploy-oss` 均成功。
- 主域 CDN 刷新任务：`33912594423`。
- 新首页 Content-MD5：`51n+q64EBkSEJN3OSKsdOQ==`，与发布提交的 Git blob 一致。
- 工作流日志末段：`Publish verified on both domains`。

## 主控结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 公网文件与域名 | 首轮 9/1，仅 `www.thoradar.online/index.html` 连续连接超时；原始结果保留，完整复跑 **10/10**。主域四文件 MD5/MIME 正确，www 普通路径 301/308 到主域同路径同查询，www 两个 worker 直接返回退役版 | `public-final-attempt1.json`、`public-final.json`、`verify-public.mjs` |
| 线上本地副本行为 | **9/9**：冷首访原生网络并写入当前副本、复访 Cache Storage、后台核新不重载当前阅读、离线打开实际日期数据、`?sw=0` 单页退出、个人存储保留、无未捕获页面异常 | `browser-shell-final.json`、`browser-shell-final.stdout.txt` |
| 线上中英文与尺寸 | **110/110**：十组场景覆盖 1422、2134、1366、1180、1024、901、900、390；中英文品牌、正式标题与用语、字号、Tab、过滤按钮、顶栏及控件内部不裁切、页面不横溢、无异常 | `browser-final.json`、`browser-final.stdout.txt`、`verify-online.mjs` |
| 线上截图目检 | 1422 中文、1422 英文、901 英文、390 英文均已逐张查看；与认可效果一致 | `screens/candidate-*.png` |

线上中文为 `Thoradar`＋`胸科医学文献 · 每日扫描与个性化追踪`；英文为 `Thoradar`＋`Thoracic Medical Literature · Daily Scanning and Personalized Tracking`。首屏采用 `文献队列 / Literature queue`、`每日新文献 / Daily new research`、`胸科文献雷达 / Thoracic literature radar`、`文献 / PAPERS`、`数据日期 / DATA DATE` 等正式用语。

## 边界

- 公网仍有间歇连接失败：首轮 9/1 未删改，复跑全绿不冒称网络永远稳定。
- 部署日志仍有既有“建桶 403 后跳过”的错误行；随后实际上传、主域刷新和双域验真成功，不能写成日志零错误。
- 本次为正常发布，没有执行完整主域退役演练。
- 线上尺寸来自真实网站在隔离 Chrome 中重放；未做物理双屏拖窗、真机/iOS 或真实跨日验收。
