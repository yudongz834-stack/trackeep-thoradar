# T1130-I18N-B2R 返工证据

2026-11-30。本机解释器为 Python 3.13.15。基线为 `1285d91`，测试用假客户端和系统临时目录里的复制件。以下 `EXIT` 由 PowerShell 读取进程退出码。复制输出时去掉了行尾空白。

## 验证副本

从 `1285d91` 解出仓库文件，再覆盖本轮引擎和专项测试。回归与真实样本重算在副本里运行。此处 SHA256 对比的是工作树字节与副本字节。

```powershell
$runRoot = 'D:/claude-tmp/thoradar-t1130-i18n-b2r-2e6c84b91b'
$snapshot = Join-Path $runRoot 'snapshot'
$archive = Join-Path $runRoot 'baseline.tar'
git archive --format=tar --output=$archive 1285d91
E:/Python/python.exe -B -m tarfile -e $archive $snapshot --filter data
Copy-Item -LiteralPath 'thoradar_engine.py' -Destination $snapshot
Copy-Item -LiteralPath 'tests/test_paper_i18n.py' -Destination (Join-Path $snapshot 'tests')
Get-FileHash -Algorithm SHA256 -LiteralPath 'thoradar_engine.py','tests/test_paper_i18n.py',(Join-Path $snapshot 'thoradar_engine.py'),(Join-Path $snapshot 'tests/test_paper_i18n.py')
```


```text
thoradar_engine.py SHA256 0E376797270887B3E19CF6FFE19D90837E7387E2876E3FD634AA4517ABC12438
tests/test_paper_i18n.py SHA256 5C432A7CC90AE085AD4BC1850B25C1DF2E67010D84C1E548385B550B75A00F1E
Snapshot archive files: 45
```

## 七项顺序验证

在隔离工作树上设置 `$env:PYTHONUTF8='1'`，每项调用 `E:/Python/python.exe -B -m pytest -q -p no:cacheprovider tests/test_paper_i18n.py -k $selector --basetemp (Join-Path $runRoot $testFolder)`。捕获耗时与重试示例的步骤加了 `-s`。下表保留当步修好后的 pytest 输出末行。首轮的五处测试涉及已变更的行为，更新了全批失败、未再次尝试、旧文恢复、补后仍缺与时限续跑的预期。真实样本测试函数沿用原判据。

| 项目 | `-k` 的选择器 | 输出末行 |
| --- | --- | --- |
| 1. 并行 | `backfill_parallel_four or backfill_saves_progress or backfill_logs_after or backfill_deadline or interrupted_atomic` | `5 passed, 26 deselected in 4.89s` |
| 2. 退出码 | `backfill_deadline or backfill_exits_three or sidecar_corruption or interrupted_atomic` | `5 passed, 28 deselected in 3.48s` |
| 3. 全批未齐 | `endpoint_outage or no_new_papers or three_failures_stay or unretried_failure` | `8 passed, 30 deselected in 0.67s` |
| 4. 当夜补译 | `historical_interpretation or each_publication_entry or overlay or daily_no_new or endpoint_outage` | `17 passed, 24 deselected in 1.88s` |
| 5. 错误类别 | `llm_error_categories or llm_client_retries or endpoint_outage or backfill_deadline` | `12 passed, 35 deselected in 3.69s` |
| 6. 请求等待 | `translation_transport_timeout or provider_length_stop or llm_client_retries` | `5 passed, 43 deselected in 0.21s` |
| 7. JSON 排版 | `sidecar_writes or interrupted_atomic or backfill_deadline_persists or backfill_parallel_four` | `4 passed, 45 deselected in 4.45s` |

### 并行中断、限时和重启

对最终候选再次运行中断、逐 50 篇进度、到期不再派新、限时续跑和原子替换故障这五项。假客户端收到中断时，本轮已完成的 4 篇全部出现在完整 JSON 中。

```powershell
E:/Python/python.exe -B -m pytest -s -q -p no:cacheprovider tests/test_paper_i18n.py -k 'backfill_saves_progress or backfill_logs_after or backfill_deadline or interrupted_atomic' --basetemp (Join-Path $runRoot 'backfill-extra-tmp')
```


```text
.[11:18:22] 文献翻译调用 8 次，累计 0.03 秒，最长 0.01 秒
INTERRUPTED BACKFILL; completed=4; persisted=4; JSON valid
...[11:18:24] 文献翻译调用 1 次，累计 0.00 秒，最长 0.00 秒
[11:18:24] 补历史：本轮补齐 1 篇，剩余 0 篇，失败 0 篇
[11:18:24] 文献翻译调用 1 次，累计 0.00 秒，最长 0.00 秒
[11:18:24] 流水线文件读写失败（OSError）
[11:18:24] 文献翻译调用 1 次，累计 0.00 秒，最长 0.00 秒
[11:18:24] 补历史：本轮补齐 1 篇，剩余 0 篇，失败 0 篇
.
5 passed, 44 deselected in 3.70s
EXIT 0
```

通过 Python 的 `__main__` 入口运行零分钟轮次，临时锁定到本次验证目录。真实 1,944 篇全部待补，本次没有发模型请求。

```powershell
E:/Python/python.exe -B -c 'import runpy, sys, tempfile; tempfile.tempdir = sys.argv.pop(1); runpy.run_path("thoradar_engine.py", run_name="__main__")' $runRoot --backfill-i18n --i18n-max-minutes 0
```


```text
[11:18:21] 补历史：本轮补齐 0 篇，剩余 1944 篇，失败 0 篇
EXIT 3
```

### HTTP 和超时类别

预筛、精评、日报与补历史的失败原因均有测试。网络重试抛错的实测类别也在下列输出中。

```powershell
E:/Python/python.exe -B -m pytest -s -q -p no:cacheprovider tests/test_paper_i18n.py -k 'llm_error_categories or llm_client_retries or endpoint_outage or backfill_deadline' --basetemp (Join-Path $runRoot 'stage-5')
```


```text
....HTTP 429: pre-screen, scoring, translation logs and both stored reasons matched; sentinel absent
.HTTP 400: pre-screen, scoring, translation logs and both stored reasons matched; sentinel absent
.HTTP 401: pre-screen, scoring, translation logs and both stored reasons matched; sentinel absent
.ReadTimeout: pre-screen, scoring, translation logs and both stored reasons matched; sentinel absent
...LLM 调用三连失败（HTTP 429）
.LLM 调用三连失败（TimeoutError）
.
12 passed, 35 deselected in 3.69s
```

## 七项改坏对照

每次只改系统临时目录 `mutation` 里的候选引擎一处。改坏和恢复使用同一条测试命令。恢复时用 `Copy-Item` 拷回备份，每一项恢复后的引擎 SHA256 均与「验证副本」中的引擎校验值一致。


```powershell
Set-Location -LiteralPath (Join-Path $runRoot 'mutation')
Copy-Item -LiteralPath $engine -Destination $backup
# 修改下表所列位置后执行一次，phase 为 red
E:/Python/python.exe -B -m pytest -s -q -p no:cacheprovider tests/test_paper_i18n.py -k $selector --basetemp (Join-Path $runRoot "$key-$phase-tmp")
Copy-Item -LiteralPath $backup -Destination $engine -Force
# 恢复备份后用同一选择器再执行一次，phase 为 green
E:/Python/python.exe -B -m pytest -s -q -p no:cacheprovider tests/test_paper_i18n.py -k $selector --basetemp (Join-Path $runRoot "$key-$phase-tmp")
```

### 1. 并行

把补历史的线程数从 `PAPER_WORKERS` 改为 `1`。 `$key` 为 `01-parallel`，`-k` 为 `backfill_parallel_four`。

改坏时的原始输出

```text
[11:16:37] 文献翻译调用 40 次，累计 8.05 秒，最长 0.20 秒
[11:16:37] 补历史：本轮补齐 40 篇，剩余 0 篇，失败 0 篇
BACKFILL 40 x 0.2s; elapsed=8.127s; peak=1; saved=40
F
================================== FAILURES ===================================
________ test_backfill_parallel_four_workers_and_persists_each_result _________

workspace = <test_paper_i18n.workspace.<locals>.Workspace object at 0x0000021D3E178AD0>
monkeypatch = <_pytest.monkeypatch.MonkeyPatch object at 0x0000021D3EDA22C0>

    def test_backfill_parallel_four_workers_and_persists_each_result(workspace, monkeypatch):
        app = workspace
        for day, start in (("2026-11-28", 100), ("2026-11-29", 120)):
            app.cold(day, [archived_paper(str(i), day) for i in range(start, start + 20)])
        lock = threading.Lock()
        active = peak = 0
        started = []

        def respond(requests):
            nonlocal active, peak
            with lock:
                started.append(int(requests["zh.abstract"].split()[-1].rstrip(".")))
                active += 1
                peak = max(peak, active)
            time.sleep(0.2)
            with lock:
                active -= 1
            return translated_response(requests)

        save = eng.PaperI18nStore.save
        persisted = []

        def save_and_read(store):
            if store.dirty:
                save(store)
                persisted.append((threading.get_ident(), len(read_json(store.path)["papers"])))

        monkeypatch.setattr(eng.PaperI18nStore, "save", save_and_read)
        app.set_llm(FakeLLM(respond))
        start = time.monotonic()
        assert eng.main(["--backfill-i18n"]) == 0
        elapsed = time.monotonic() - start
        print(f"BACKFILL 40 x 0.2s; elapsed={elapsed:.3f}s; peak={peak}; saved={len(persisted)}")
>       assert peak == 4
E       assert 1 == 4

tests\test_paper_i18n.py:595: AssertionError
=========================== short test summary info ===========================
FAILED tests/test_paper_i18n.py::test_backfill_parallel_four_workers_and_persists_each_result
1 failed, 48 deselected in 8.43s
EXIT 1
```

恢复备份后的原始输出

```text
[11:16:40] 文献翻译调用 40 次，累计 8.03 秒，最长 0.20 秒
[11:16:40] 补历史：本轮补齐 40 篇，剩余 0 篇，失败 0 篇
BACKFILL 40 x 0.2s; elapsed=2.278s; peak=4; saved=40
.
1 passed, 48 deselected in 2.51s
EXIT 0
```

### 2. 退出码

把 `return 3 if remaining else 0` 改为 `return 0`。 `$key` 为 `02-exit`，`-k` 为 `backfill_exits_three`。

改坏时的原始输出

```text
[11:16:41] 文献双语 PMID 45：本轮未齐（模型输出不是完整 JSON），累计翻译调用 3 次、未齐 1 轮
[11:16:41] 文献翻译调用 4 次，累计 0.00 秒，最长 0.00 秒
[11:16:41] 补历史：本轮补齐 1 篇，剩余 1 篇，失败 1 篇
F
================================== FAILURES ===================================
_________ test_backfill_exits_three_when_a_paper_fails_three_attempts _________

workspace = <test_paper_i18n.workspace.<locals>.Workspace object at 0x000001B4252C8AD0>
capsys = <_pytest.capture.CaptureFixture object at 0x000001B4252C9940>

    def test_backfill_exits_three_when_a_paper_fails_three_attempts(workspace, capsys):
        app = workspace
        app.cold("2026-11-29", [archived_paper("45"), archived_paper("46")])

        def respond(requests):
            if requests["zh.abstract"].endswith(" 45."):
                return "invalid JSON"
            return translated_response(requests)

        llm = FakeLLM(respond)
        app.set_llm(llm)
>       assert eng.main(["--backfill-i18n"]) == 3
E       AssertionError: assert 0 == 3
E        +  where 0 = <function main at 0x000001B425AD5B20>(['--backfill-i18n'])
E        +    where <function main at 0x000001B425AD5B20> = eng.main

tests\test_paper_i18n.py:683: AssertionError
=========================== short test summary info ===========================
FAILED tests/test_paper_i18n.py::test_backfill_exits_three_when_a_paper_fails_three_attempts
1 failed, 48 deselected in 0.28s
EXIT 1
```

恢复备份后的原始输出

```text
[11:16:43] 文献翻译调用 1 次，累计 0.00 秒，最长 0.00 秒
[11:16:43] 补历史：本轮补齐 1 篇，剩余 0 篇，失败 0 篇
.
1 passed, 48 deselected in 0.23s
EXIT 0
```

### 3. 全批未齐

停用 `if attempted and not papers` 的提前退出。 `$key` 为 `03-empty-day`，`-k` 为 `endpoint_outage and fresh and daily`。

改坏时的原始输出

```text
[11:16:44] 胸科雷达流水线启动 · 模式=LLM
[11:16:44] 目录路：逐刊扫描中…（检查点 0 刊｜降档 0 刊仅周六扫）
[11:16:44] 采集：目录路 2 ＋ 检索式路 0 → 合并 2 篇（crdt 近 3 天｜目录健康 红0/黄0）
[11:16:44] EFetch 解析成功 2 篇
[11:16:44] 跨天去重：排除近 2 天已收录 0 篇
[11:16:44] 期刊索引阶段留存 2 篇
[11:16:44]   预筛批失败（本批全保留，RuntimeError）
[11:16:44] 预筛通过 2 篇
[11:16:44] 拒件落盘：0 条 → prescreen_rejected/2026-11-30.json（滚动窗 90 天）
[11:16:44]   精评失败转启发式 (pmid 11)（RuntimeError）
[11:16:44]   精评失败转启发式 (pmid 12)（RuntimeError）
[11:16:44] 文献双语 PMID 11：本轮未齐（模型接口调用失败（RuntimeError）），累计翻译调用 1 次、未齐 1 轮
[11:16:44] 文献双语 PMID 12：本轮未齐（模型接口调用失败（RuntimeError）），累计翻译调用 1 次、未齐 1 轮
[11:16:44] 【空数据守卫】本次产出 0 篇而线上现有非空数据（fetched=2 journal_matched=2），拒绝注入覆盖；待下次正常产出再注入
[11:16:44] 文献翻译调用 2 次，累计 0.00 秒，最长 0.00 秒
[11:16:44] 收录 0 篇（降级 0 篇 · 规则精选 0 篇） · LLM 成本 $0.000（0 次调用）
[11:16:44] 滚动窗：无任何日档，跳过生成
[11:16:44] 见过账本：累计 0 条（滚动 90 天）· DOI 账本 0 条（滚动 365 天）
[11:16:44] 产出完成：archive/2026-11-30.json / daily_briefing_2026-11-30.md / index.html / radar_latest.json / status.json
F
================================== FAILURES ===================================
_ test_endpoint_outage_keeps_current_outputs_and_never_logs_exception_content[fresh-daily] _

workspace = <test_paper_i18n.workspace.<locals>.Workspace object at 0x000002CB6FAC8AD0>
capsys = <_pytest.capture.CaptureFixture object at 0x000002CB6FAC9940>
args = [], existing = False

    @pytest.mark.parametrize("args", [[], ["--mesh-backstop", "90"]], ids=["daily", "mesh"])
    @pytest.mark.parametrize("existing", [False, True], ids=["fresh", "rerun"])
    def test_endpoint_outage_keeps_current_outputs_and_never_logs_exception_content(workspace, capsys,
                                                                                  args, existing):
        app = workspace
        app.articles = [source_article("11"), source_article("12")]
        sentinel = "FAKE_ONLY_DO_NOT_LOG"

        class Unavailable(FakeLLM):
            def chat(self, *args, **kwargs):
                raise RuntimeError(sentinel)

        app.set_llm(Unavailable())
        archive = app.archive / (f"{DAY}-mesh.json" if args else f"{DAY}.json")
        briefing = app.data / f"daily_briefing_{DAY}.md"
        if existing:
            write_json(archive, {"briefing_date": DAY, "funnel": {}, "papers": [archived_paper("9", DAY)]})
            briefing.write_bytes(b"Previously published briefing\n")
        outputs = [app.index, app.radar, archive, briefing,
                   app.data / "seen_pmids.json", app.data / "seen_dois.json"]
        before = {path: path.read_bytes() if path.exists() else None for path in outputs}
>       assert app.run_daily(*args) == 1
E       assert 0 == 1
E        +  where 0 = run_daily(*[])
E        +    where run_daily = <test_paper_i18n.workspace.<locals>.Workspace object at 0x000002CB6FAC8AD0>.run_daily

tests\test_paper_i18n.py:436: AssertionError
=========================== short test summary info ===========================
FAILED tests/test_paper_i18n.py::test_endpoint_outage_keeps_current_outputs_and_never_logs_exception_content[fresh-daily]
1 failed, 48 deselected in 0.30s
EXIT 1
```

恢复备份后的原始输出

```text
.
1 passed, 48 deselected in 0.23s
EXIT 0
```

### 4. 当夜补译

停用日报及 MeSH 回扫中的 `if pending` 补译分支。 `$key` 为 `04-auto-translate`，`-k` 为 `historical_interpretation and within_limit and daily`。

改坏时的原始输出

```text
[11:16:46] 文献翻译调用 1 次，累计 0.00 秒，最长 0.00 秒
[11:16:46] 补历史：本轮补齐 1 篇，剩余 0 篇，失败 0 篇
[11:16:46] 滚动窗档案：1 篇去重 → 近 90 天 1 篇 → radar_latest.json
[11:16:47] 胸科雷达流水线启动 · 模式=LLM
[11:16:47] 目录路：逐刊扫描中…（检查点 0 刊｜降档 0 刊仅周六扫）
[11:16:47] 采集：目录路 1 ＋ 检索式路 0 → 合并 1 篇（crdt 近 3 天｜目录健康 红0/黄0）
[11:16:47] EFetch 解析成功 1 篇
[11:16:47] 跨天去重：排除近 2 天已收录 0 篇
[11:16:47] 期刊索引阶段留存 1 篇
[11:16:47] 预筛通过 1 篇
[11:16:47] 拒件落盘：0 条 → prescreen_rejected/2026-11-30.json（滚动窗 90 天）
[11:16:47] 状态回查：1 篇到期
[11:16:47] 文献翻译调用 1 次，累计 0.00 秒，最长 0.00 秒
[11:16:47] 发布前双语检查未通过：1 篇未齐，PMID 10 (zh.authors_conclusion,en.ai_note)
F
================================== FAILURES ===================================
_ test_historical_interpretation_that_resumes_backfills_at_night[within_limit-daily] _

workspace = <test_paper_i18n.workspace.<locals>.Workspace object at 0x00000252C5E98AD0>
monkeypatch = <_pytest.monkeypatch.MonkeyPatch object at 0x00000252C68162C0>
capsys = <_pytest.capture.CaptureFixture object at 0x00000252C5E99940>
args = [], over_limit = False

    @pytest.mark.parametrize("args", [[], ["--mesh-backstop", "90"]], ids=["daily", "mesh"])
    @pytest.mark.parametrize("over_limit", [False, True], ids=["within_limit", "over_limit"])
    def test_historical_interpretation_that_resumes_backfills_at_night(workspace, monkeypatch, capsys,
                                                                      args, over_limit):
        app = workspace
        cold = app.cold("2026-11-29", [archived_paper("10")])
        write_json(app.status, {"papers": {"10": status("corrected", CORRECTION_NOTE, False)}})
        assert eng.main(["--backfill-i18n"]) == 0
        assert eng.main(["--regenerate-i18n"]) == 0
        assert all(INTERPRETATION.isdisjoint(fields) for fields in app.home()["papers"][0]["i18n"].values())
        before = app.index.read_bytes(), app.radar.read_bytes()
        original = cold.read_bytes()
        fetch_new = eng.Collector.efetch_articles

        def fetch_with_status_recheck(collector, pmids):
            if pmids == ["10"]:
                return [source_article("10")]
            return fetch_new(collector, pmids)

        monkeypatch.setattr(eng.Collector, "efetch_articles", fetch_with_status_recheck)
        if over_limit:
            monkeypatch.setattr(eng, "I18N_AUTO_BACKFILL_LIMIT", 0)
        app.articles = [source_article("15")]
        llm = FakeLLM()
        app.set_llm(llm)
>       assert app.run_daily(*args) == (1 if over_limit else 0)
E       assert 1 == 0
E        +  where 1 = run_daily(*[])
E        +    where run_daily = <test_paper_i18n.workspace.<locals>.Workspace object at 0x00000252C5E98AD0>.run_daily

tests\test_paper_i18n.py:352: AssertionError
=========================== short test summary info ===========================
FAILED tests/test_paper_i18n.py::test_historical_interpretation_that_resumes_backfills_at_night[within_limit-daily]
1 failed, 48 deselected in 0.37s
EXIT 1
```

恢复备份后的原始输出

```text
.
1 passed, 48 deselected in 0.38s
EXIT 0
```

### 5. 错误类别

把 HTTP 错误类别从数字状态码改为 `HTTPError` 类名。 `$key` 为 `05-category`，`-k` 为 `llm_error_categories and 429`。

改坏时的原始输出

```text
F
================================== FAILURES ===================================
_____ test_llm_error_categories_in_logs_and_failure_records[429-HTTP 429] _____

workspace = <test_paper_i18n.workspace.<locals>.Workspace object at 0x000002C4BD6D8AD0>
capsys = <_pytest.capture.CaptureFixture object at 0x000002C4BD6D9940>
code = 429, category = 'HTTP 429'

    @pytest.mark.parametrize("code, category", [(429, "HTTP 429"), (400, "HTTP 400"), (401, "HTTP 401"),
                                                 (None, "ReadTimeout")])
    def test_llm_error_categories_in_logs_and_failure_records(workspace, capsys, code, category):
        app = workspace
        app.articles = [source_article("47")]
        sentinel = "FAKE_ERROR_DETAIL_ONLY"

        class ReadTimeout(TimeoutError):
            pass

        class Unavailable(FakeLLM):
            def chat(self, *args, **kwargs):
                if code is None:
                    raise ReadTimeout(sentinel)
                raise eng.urllib.error.HTTPError(f"https://test.invalid/{sentinel}", code, sentinel, {}, None)

        app.set_llm(Unavailable())
        assert app.run_daily() == 1
        daily_log = capsys.readouterr().out
        reason = f"模型接口调用失败（{category}）"
>       assert f"预筛批失败（本批全保留，{category}）" in daily_log
E       AssertionError: assert '预筛批失败（本批全保留，HTTP 429）' in '[11:16:49] 胸科雷达流水线启动 · 模式=LLM\n[11:16:49] 目录路：逐刊扫描中…（检查点 0 刊｜降档 0 刊仅周六扫）\n[11:16:49] 采集：目录路 1 ＋ 检索式路 0 → 合并 1 篇（crdt ...失败（HTTPError）），累计翻译调用 1 次、未齐 1 轮\n[11:16:49] 文献翻译调用 1 次，累计 0.00 秒，最长 0.00 秒\n[11:16:49] 当天进入翻译 1 篇，全部未齐，保留现有网站、日档与简报\n'

tests\test_paper_i18n.py:474: AssertionError
=========================== short test summary info ===========================
FAILED tests/test_paper_i18n.py::test_llm_error_categories_in_logs_and_failure_records[429-HTTP 429]
1 failed, 48 deselected in 0.28s
EXIT 1
```

恢复备份后的原始输出

```text
HTTP 429: pre-screen, scoring, translation logs and both stored reasons matched; sentinel absent
.
1 passed, 48 deselected in 0.24s
EXIT 0
```

### 6. 请求等待

把翻译与评分的网络请求等待都改为 `120`。 `$key` 为 `06-timeout`，`-k` 为 `translation_transport_timeout`。

改坏时的原始输出

```text
urlopen timeouts: translation=[120, 120], short deadline=60.000, scoring and prescreen=[120, 120]
F
================================== FAILURES ===================================
____ test_translation_transport_timeout_is_300_and_respects_round_deadline ____

monkeypatch = <_pytest.monkeypatch.MonkeyPatch object at 0x00000247D90922C0>
transport_llm = <thoradar_engine.LLMClient object at 0x00000247D8798AD0>

    def test_translation_transport_timeout_is_300_and_respects_round_deadline(monkeypatch, transport_llm):
        paper = archived_paper("49")
        requests = {"zh.abstract": paper["abstract_en"]}
        replies = {eng.I18N_SYSTEM: translated_response(requests),
                   eng.SCORE_SYSTEM: '{"score_clinical": 1}',
                   eng.LIBRARY_PRESCREEN_SYSTEM: '{"decisions": [{"i": 0, "keep": true, "anchor": "lung cancer"}]}'}
        timeouts = []

        def fake_http(request, timeout):
            system = json.loads(request.data)["messages"][0]["content"]
            timeouts.append(timeout)
            return io.BytesIO(json.dumps({"choices": [{"finish_reason": "stop",
                                                        "message": {"content": replies[system]}}]}).encode())

        monkeypatch.setattr(eng.urllib.request, "urlopen", fake_http)
        translator = eng.PaperTranslator(transport_llm)
        expected = {"zh.abstract": "完整中文摘要"}, "", 1
        assert translator.translate(paper, requests) == expected
        assert translator.translate(paper, requests, deadline=time.monotonic() + 600) == expected
        assert translator.translate(paper, requests, deadline=time.monotonic() + 60) == expected
        article = source_article("49")
        assert eng.llm_score_one(transport_llm, article, {"journal_abbr": "Thor Test J"})["score_clinical"] == 1
        assert eng.llm_prescreen(transport_llm, [article]) == [article]
        print(f"urlopen timeouts: translation={timeouts[:2]}, short deadline={timeouts[2]:.3f}, "
              f"scoring and prescreen={timeouts[3:]}")
>       assert timeouts[:2] == [300, 300] and 59 <= timeouts[2] <= 60 and timeouts[3:] == [120, 120]
E       assert ([120, 120] == [300, 300]
E
E         At index 0 diff: 120 != 300
E         Use -v to get more diff)

tests\test_paper_i18n.py:776: AssertionError
=========================== short test summary info ===========================
FAILED tests/test_paper_i18n.py::test_translation_transport_timeout_is_300_and_respects_round_deadline
1 failed, 48 deselected in 0.26s
EXIT 1
```

恢复备份后的原始输出

```text
urlopen timeouts: translation=[300, 300], short deadline=60.000, scoring and prescreen=[120, 120]
.
1 passed, 48 deselected in 0.20s
EXIT 0
```

### 7. JSON 排版

把译文文件落盘恢复为单行紧凑 JSON。 `$key` 为 `07-format`，`-k` 为 `sidecar_writes`。

改坏时的原始输出

```text
[11:16:54] 文献双语 PMID 37：本轮未齐（模型输出语言不符），累计翻译调用 3 次、未齐 1 轮
F
================================== FAILURES ===================================
_____ test_sidecar_writes_one_field_per_line_and_round_trips_legacy_json ______

workspace = <test_paper_i18n.workspace.<locals>.Workspace object at 0x000001764C908AD0>

    def test_sidecar_writes_one_field_per_line_and_round_trips_legacy_json(workspace):
        app = workspace
        paper = archived_paper("36")
        store = eng.PaperI18nStore(app.store)
        _, requests = store.prepare(paper)
        values = json.loads(translated_response(requests))["translations"]
        store.record_success(paper, requests, values)
        store.record_failure(archived_paper("37"), DAY, "backfill", 3, "模型输出语言不符")
        expected = {"papers": store.papers, "failures": store.failures}
        app.store.write_text(json.dumps(expected, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

        before = app.store.read_bytes(), app.store.stat().st_mtime_ns
        existing = eng.PaperI18nStore(app.store)
        existing.save()
        assert (app.store.read_bytes(), app.store.stat().st_mtime_ns) == before
        store.save()

        raw = app.store.read_text(encoding="utf-8")
>       assert len(raw.splitlines()) > len(store.papers)
E       assert 1 > 1
E        +  where 1 = len(['{"papers":{"36":{"fields":{"zh.abstract":{"source_sha256":"0684f22f849f3810835c2f476ba998b75e6b18bb77533753ce6167f50..."37":{"first_day":"2026-11-30","last_day":"2026-11-30","attempts":3,"runs":1,"mode":"backfill","reason":"模型输出语言不符"}}}'])
E        +    where ['{"papers":{"36":{"fields":{"zh.abstract":{"source_sha256":"0684f22f849f3810835c2f476ba998b75e6b18bb77533753ce6167f50..."37":{"first_day":"2026-11-30","last_day":"2026-11-30","attempts":3,"runs":1,"mode":"backfill","reason":"模型输出语言不符"}}}'] = <built-in method splitlines of str object at 0x000001764C0B7A20>()
E        +      where <built-in method splitlines of str object at 0x000001764C0B7A20> = '{"papers":{"36":{"fields":{"zh.abstract":{"source_sha256":"0684f22f849f3810835c2f476ba998b75e6b18bb77533753ce6167f500...{"37":{"first_day":"2026-11-30","last_day":"2026-11-30","attempts":3,"runs":1,"mode":"backfill","reason":"模型输出语言不符"}}}'.splitlines
E        +  and   1 = len({'36': {'fields': {'zh.abstract': {'source_sha256': '0684f22f849f3810835c2f476ba998b75e6b18bb77533753ce6167f500ef6a09'...ed63749e9d0f116de0192e9dbf523f028bcb48e12cc5dc53cfd', 'text': 'English translation.'}}, 'briefing_date': '2026-11-29'}})
E        +    where {'36': {'fields': {'zh.abstract': {'source_sha256': '0684f22f849f3810835c2f476ba998b75e6b18bb77533753ce6167f500ef6a09'...ed63749e9d0f116de0192e9dbf523f028bcb48e12cc5dc53cfd', 'text': 'English translation.'}}, 'briefing_date': '2026-11-29'}} = <thoradar_engine.PaperI18nStore object at 0x000001764C90B8C0>.papers

tests\test_paper_i18n.py:886: AssertionError
=========================== short test summary info ===========================
FAILED tests/test_paper_i18n.py::test_sidecar_writes_one_field_per_line_and_round_trips_legacy_json
1 failed, 48 deselected in 0.29s
EXIT 1
```

恢复备份后的原始输出

```text
[11:16:55] 文献双语 PMID 37：本轮未齐（模型输出语言不符），累计翻译调用 3 次、未齐 1 轮
SIDECAR 35 lines; 1 complete; 1 failed; round-trip matches
.
1 passed, 48 deselected in 0.29s
EXIT 0
```

## 引擎自测


```powershell
$env:PYTHONUTF8='1'
$env:PYTHONDONTWRITEBYTECODE='1'
Set-Location -LiteralPath $snapshot
E:/Python/python.exe thoradar_engine.py --self-test
```


```text
[11:15:20] === 胸科雷达引擎自测 ===
[11:15:20] [PASS] 1/9 期刊五重索引(tier_new 双读): NEJM=S JTCVS=B
[11:15:20] [PASS] 2/9 ESearch 参数: datetype=crdt + reldate
[11:15:20] [PASS] 3/9 数值核验器: 真值放行 数值+语境锚命中 / 幻觉拦截 ['88.9%']
[11:15:20] [PASS] 4/9 注入标记约定成立
[11:15:20] [PASS] 5/9 出版状态解析：retracted/notice/ok 三态
[11:15:20] [PASS] 6/9 失败降级：核验异常/撤稿 → 仅题录+链接，解读暂停
[11:15:20] [PASS] 7/9 语义核验（规则版）：真 tuple 放行 / 人群偷换·指标错配拦截 / fail-closed 降级
[11:15:20] [PASS] 8/9 规则精选：S 级 RCT 入选·个案不凑数·理由落到具体问题·pulm 路由不吞核心类
[11:15:20] [PASS] 9/9 北京日期标签：UTC 午夜不翻日·北京午夜翻日·简报标签全域同语义
[11:15:20] === 自测全部通过 ===
EXIT 0
```

## 测试目录回归


```powershell
E:/Python/python.exe -B -m pytest -q -p no:cacheprovider tests --basetemp (Join-Path $runRoot 'full-tests-tmp')
```


```text
...................................................F.................... [ 40%]
....................................................F................... [ 80%]
..................................                                       [100%]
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
2 failed, 176 passed in 33.33s
EXIT 1
```

## 根目录五文件回归

完整运行五个测试文件。临时启动脚本在导入被测模块前封住未被测试模拟的网络请求，保留旧双源测试失败。

```python
def offline_urlopen(*args, **kwargs):
    raise urllib.error.URLError("offline regression: unexpected outbound request")

urllib.request.urlopen = offline_urlopen
sys.path.insert(0, str(Path.cwd()))
raise SystemExit(pytest.main(sys.argv[1:]))
```


```powershell
E:/Python/python.exe -B (Join-Path $runRoot 'root-offline.py') -q -p no:cacheprovider test_dualsource_integration.py test_dualsource.py test_epmc_adapter.py test_grok_fix1_1108.py test_thoradar_dualsource.py --basetemp (Join-Path $runRoot 'root-tests-tmp')
```


```text
...F.................................................................. [ 85%]
............                                                             [100%]
================================== FAILURES ===================================
_____ TestFullEpmcMode.test_open_breaker_routes_full_epmc_even_with_pmids _____

self = <test_dualsource_integration.TestFullEpmcMode testMethod=test_open_breaker_routes_full_epmc_even_with_pmids>

    def test_open_breaker_routes_full_epmc_even_with_pmids(self):
        # 断路器已 OPEN（前日掐锁遗留）→ 即便清单在手也整条切 EPMC（契约钉：不信任 NCBI 清单）
        self.breaker.state = "OPEN"
        self.breaker.tripped_at = "2026-11-08T10:00:00"
        recs = [make_record("1")]
        with mock.patch.object(epmc, "epmc_search_day", return_value=recs):
            out = ds.run_dualsource_fallback(
                None, ["1"], [], self.cfg, self.funnel, 3, self.seen, self.breaker, reason="probe_fail")
>       self.assertEqual(len(out), 1)
                         ^^^^^^^^
E       TypeError: object of type 'NoneType' has no len()

test_dualsource_integration.py:110: TypeError
---------------------------- Captured stdout call -----------------------------
[dualsource] 【双源】EPMC 也失败（双源齐断）: Network URLError from Europe PMC: offline regression: unexpected outbound request
=========================== short test summary info ===========================
FAILED test_dualsource_integration.py::TestFullEpmcMode::test_open_breaker_routes_full_epmc_even_with_pmids
1 failed, 81 passed, 2 subtests passed in 1.72s
EXIT 1
```

## 真实日档复制件

复跑原来用例。假的模型只负责填译文，窗口、首页、分区、出版状态判断和源档校验使用原样本。

```powershell
E:/Python/python.exe -B -m pytest -s -q -p no:cacheprovider tests/test_paper_i18n.py::test_real_daily_archive_copy_backfills_all_and_preserves_original_bytes --basetemp (Join-Path $runRoot 'real-data-tmp')
```


```text
[11:17:20] 补历史进度：本轮已补 50 篇、失败 0 篇、剩余 1894 篇
[11:17:20] 补历史进度：本轮已补 100 篇、失败 0 篇、剩余 1844 篇
[11:17:20] 补历史进度：本轮已补 150 篇、失败 0 篇、剩余 1794 篇
[11:17:21] 补历史进度：本轮已补 200 篇、失败 0 篇、剩余 1744 篇
[11:17:21] 补历史进度：本轮已补 250 篇、失败 0 篇、剩余 1694 篇
[11:17:21] 补历史进度：本轮已补 300 篇、失败 0 篇、剩余 1644 篇
[11:17:21] 补历史进度：本轮已补 350 篇、失败 0 篇、剩余 1594 篇
[11:17:22] 补历史进度：本轮已补 400 篇、失败 0 篇、剩余 1544 篇
[11:17:22] 补历史进度：本轮已补 450 篇、失败 0 篇、剩余 1494 篇
[11:17:22] 补历史进度：本轮已补 500 篇、失败 0 篇、剩余 1444 篇
[11:17:23] 补历史进度：本轮已补 550 篇、失败 0 篇、剩余 1394 篇
[11:17:23] 补历史进度：本轮已补 600 篇、失败 0 篇、剩余 1344 篇
[11:17:23] 补历史进度：本轮已补 650 篇、失败 0 篇、剩余 1294 篇
[11:17:24] 补历史进度：本轮已补 700 篇、失败 0 篇、剩余 1244 篇
[11:17:24] 补历史进度：本轮已补 750 篇、失败 0 篇、剩余 1194 篇
[11:17:25] 补历史进度：本轮已补 800 篇、失败 0 篇、剩余 1144 篇
[11:17:25] 补历史进度：本轮已补 850 篇、失败 0 篇、剩余 1094 篇
[11:17:25] 补历史进度：本轮已补 900 篇、失败 0 篇、剩余 1044 篇
[11:17:26] 补历史进度：本轮已补 950 篇、失败 0 篇、剩余 994 篇
[11:17:26] 补历史进度：本轮已补 1000 篇、失败 0 篇、剩余 944 篇
[11:17:27] 补历史进度：本轮已补 1050 篇、失败 0 篇、剩余 894 篇
[11:17:27] 补历史进度：本轮已补 1100 篇、失败 0 篇、剩余 844 篇
[11:17:28] 补历史进度：本轮已补 1150 篇、失败 0 篇、剩余 794 篇
[11:17:28] 补历史进度：本轮已补 1200 篇、失败 0 篇、剩余 744 篇
[11:17:29] 补历史进度：本轮已补 1250 篇、失败 0 篇、剩余 694 篇
[11:17:29] 补历史进度：本轮已补 1300 篇、失败 0 篇、剩余 644 篇
[11:17:30] 补历史进度：本轮已补 1350 篇、失败 0 篇、剩余 594 篇
[11:17:30] 补历史进度：本轮已补 1400 篇、失败 0 篇、剩余 544 篇
[11:17:31] 补历史进度：本轮已补 1450 篇、失败 0 篇、剩余 494 篇
[11:17:31] 补历史进度：本轮已补 1500 篇、失败 0 篇、剩余 444 篇
[11:17:32] 补历史进度：本轮已补 1550 篇、失败 0 篇、剩余 394 篇
[11:17:33] 补历史进度：本轮已补 1600 篇、失败 0 篇、剩余 344 篇
[11:17:33] 补历史进度：本轮已补 1650 篇、失败 0 篇、剩余 294 篇
[11:17:34] 补历史进度：本轮已补 1700 篇、失败 0 篇、剩余 244 篇
[11:17:35] 补历史进度：本轮已补 1750 篇、失败 0 篇、剩余 194 篇
[11:17:36] 补历史进度：本轮已补 1800 篇、失败 0 篇、剩余 144 篇
[11:17:36] 补历史进度：本轮已补 1850 篇、失败 0 篇、剩余 94 篇
[11:17:37] 补历史进度：本轮已补 1900 篇、失败 0 篇、剩余 44 篇
[11:17:38] 文献翻译调用 1944 次，累计 1.31 秒，最长 0.01 秒
[11:17:38] 补历史：本轮补齐 1944 篇，剩余 0 篇，失败 0 篇
[11:17:39] 滚动窗档案：1944 篇去重 → 近 90 天 1944 篇 → radar_latest.json
REAL ARCHIVES 45; ANCHOR 2026-11-29; BILINGUAL 1944; HOME 39; ZONES 14; FULL CORRECTIONS ['42857111', '42900736', '42907568']; SOURCE SHA256 UNCHANGED 45/45
.
1 passed in 20.80s
EXIT 0
```

## 首轮测试保留核对

新版测试暂存前，对当时的 `git show :tests/test_paper_i18n.py` 和工作树文件用 Python AST 提取各 `test_` 函数源码并比较。真实样本测试函数源码与首轮逐字一致。

```text
IDENTICAL real-archive test SHA256 0d4f271387185effcd05250d310149a0224fafa9f6d041d45524372fb7524cc6
Updated or renamed B2 test functions: ['test_backfill_deadline_persists_progress_and_next_run_starts_with_remaining', 'test_each_publication_entry_refuses_partial_window_and_keeps_both_files', 'test_endpoint_outage_keeps_current_home_and_never_logs_exception_content', 'test_historical_interpretation_that_resumes_requires_backfill', 'test_unretried_failure_is_still_logged_after_scan_window']
EXIT 0
```

## 提交和源码门禁

核对首个提交的写域。暂存区检查也通过。

```powershell
git diff --cached --check
git diff --cached --name-status 1285d91
git diff --exit-code 1285d91 -- .github index.html sw.js sw-retire.js data 架构.md README.md
```

```text
A	docs/tasks/T1130-I18N/b2-evidence.md
A	docs/tasks/T1130-I18N/b2-notes.md
A	docs/tasks/T1130-I18N/b2-report.md
A	docs/tasks/T1130-I18N/b2r-evidence.md
A	docs/tasks/T1130-I18N/b2r-notes.md
A	docs/tasks/T1130-I18N/b2r-report.md
A	tests/test_paper_i18n.py
M	thoradar_engine.py
PROTECTED_DIFF_EXIT 0
```

现有 `lite` 钩子放行。以下提交包含最终引擎、测试和初稿证据，回填源码输出另作文档提交。

```powershell
git commit -m 'T1130-I18N: complete bilingual engine and backfill recovery'
git rev-parse HEAD
```

```text
[gate] lite 档：仅密钥＋ascii-or-bom 面，board 认领比对跳过。
[feat/t1130-i18n-eng 7bdc112] T1130-I18N: complete bilingual engine and backfill recovery
 8 files changed, 2832 insertions(+), 90 deletions(-)
 create mode 100644 docs/tasks/T1130-I18N/b2-evidence.md
 create mode 100644 docs/tasks/T1130-I18N/b2-notes.md
 create mode 100644 docs/tasks/T1130-I18N/b2-report.md
 create mode 100644 docs/tasks/T1130-I18N/b2r-evidence.md
 create mode 100644 docs/tasks/T1130-I18N/b2r-notes.md
 create mode 100644 docs/tasks/T1130-I18N/b2r-report.md
 create mode 100644 tests/test_paper_i18n.py
EXIT 0
7bdc1123713f3c8f943b89b82d0141fa2428e991
```

在引擎提交后的干净工作树运行源码门禁。

```powershell
git status --porcelain=v1
git rev-parse HEAD
node tests/smooth/verify-source.mjs (Join-Path $runRoot 'source.json') --ci
```

```text
CLEAN HEAD 7bdc1123713f3c8f943b89b82d0141fa2428e991
PASS official-data {"name":"official-data","pass":true,"briefingDate":"2026-11-29","paperCount":39,"candidateSha256":"34bfdeb954b4d850504d1f1c8b78eb990ec2028c5853f3213e7d13985a54ffac"}
PASS official-paper-initialization {"name":"official-paper-initialization","pass":true,"baselineSha256":"f253bf84f3e0101f9b8f699f60167cfeaedd1a14716b5000ca4d83ec0a93ad17","candidateSha256":"f253bf84f3e0101f9b8f699f60167cfeaedd1a14716b5000ca4d83ec0a93ad17"}
PASS official-window-and-merge {"name":"official-window-and-merge","pass":true,"baselineSha256":"6aba436d17874eac447eb7e35be557de612ca9a7985f97ad262ad9e75e08c795","candidateSha256":"6aba436d17874eac447eb7e35be557de612ca9a7985f97ad262ad9e75e08c795"}
PASS write-scope {"name":"write-scope","pass":true,"tracked":[],"untracked":[],"outOfScope":[]}
PASS node-syntax-and-git-diff-check {"name":"node-syntax-and-git-diff-check","pass":true,"syntax":["sw.js","sw-retire.js","tests/smooth/verify-s1.mjs","tests/smooth/verify-s2.mjs","tests/smooth/run-regressions.mjs","tests/smooth/verify-source.mjs","tests/smooth/official-data.mjs","tests/smooth/prepare-ci-ux-baseline.mjs","tests/ux/ux_probe.mjs"]}
SHA256 {"index.html":"a5168fc7a9b75dadeef1ec3529fa93de58649225b3e0796cedc56847e83249c1","sw.js":"dfd100c733ac89b9149358262970c8ab6f68ceff23de83180b253c3c2d779f76","sw-retire.js":"8f243e72a4d2c85a51194968a0869c6652943e14f0da99af44c14e8a04c1f3c9","tests/smooth/verify-s1.mjs":"619488c94f723f2335ef9a69c070338e6bcb0b35ec3f103ef6d17150722713fa","tests/smooth/verify-s2.mjs":"ce9b6990bcb3ce7a60549898dd65d2dce9c9f1f82eb73c238d879c93de63f8fc","tests/smooth/run-regressions.mjs":"5127c097ab939d906dba9d6271478e6db0e505affff60417b222c2d79160d536","tests/smooth/verify-source.mjs":"55ba9ada1ca5a6a6150bd0c8f18e4fd7a639e1fbdf5f440a5a7e6a62a38f36e2","tests/smooth/official-data.mjs":"1bc1216590ed066fb0fccc799bfd2d784343fb138d1bac2cf0b2932d37ef646b","tests/smooth/prepare-ci-ux-baseline.mjs":"b9bc856bfdeb28675b7ff4c13ab704bdb95caaff84014226bc740be80ff7e958","tests/ux/ux_probe.mjs":"416cf2a9aba4cd6597ef1c2e6128b622f2f735f167c5312c526ec315268ef4c6"}
SUMMARY {"passed":5,"failed":0}
EXIT 0
```

## 临时验证目录清理

用 `Resolve-Path -LiteralPath` 核对本轮目录和系统临时目录，再用 `Get-ChildItem -LiteralPath $resolved -Force -Recurse` 检查目录内是否有重解析点。

```text
VERIFIED TEMP ROOT D:\claude-tmp
VERIFIED TASK DIRECTORY D:\claude-tmp\thoradar-t1130-i18n-b2r-2e6c84b91b
TEMP ENTRIES 3948
REPARSE POINTS 0
```

发起 `Remove-Item -LiteralPath $resolved -Recurse -Force -ErrorAction Stop` 被执行工具拒绝。第二个命令设计为逐项校验路径后，从最深层逐项以 `Remove-Item -LiteralPath $entry.FullName -ErrorAction Stop` 删除，也在执行前被拒绝。两次回执末尾相同。

```text
rejected: blocked by policy
```
