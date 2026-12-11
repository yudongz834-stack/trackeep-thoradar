"""Shared clock, diagnostics and atomic writes."""

import os
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BJ_TZ = timezone(timedelta(hours=8))


class PaperI18nError(RuntimeError):
    pass


def bj_today(now=None) -> date:
    return (now or datetime.now(BJ_TZ)).astimezone(BJ_TZ).date()


def log(message):
    print(f"[{datetime.now(BJ_TZ):%H:%M:%S}] {message}", flush=True)


def atomic_write_text(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                         dir=path.parent, delete=False) as tmp:
            temp_path = Path(tmp.name)
            tmp.write(content)
            tmp.flush()
            os.fsync(tmp.fileno())
        for attempt in range(20):
            try:
                os.replace(temp_path, path)
                break
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(0.05)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def stage(name, started, requests=0, cache_hits=0):
    log(f"阶段 {name} 耗时={time.monotonic() - started:.2f}s 请求数={requests} 缓存命中数={cache_hits}")
