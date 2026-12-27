#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/verify_cdn.py 并发公网 CDN 逐字节与 www 跳转核验单测（零网络、零真实等待）。"""

import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import verify_cdn as vc  # noqa: E402


def _make_site(tmp_path: Path) -> Path:
    files = {
        "index.html": b"<html>v2</html>",
        "sw-retire.js": b"// retire",
        "data/v2/manifest.json": json.dumps({"release_id": "2026-12-27-deadbeef"}).encode(),
        "data/v2/boot.json": b'{"schema":2}',
        "api/v1/daily.json": b'{"date":"2026-12-27"}',
        "api/v1/weekly.json": b'{"period_end":"2026-12-20"}',
        "api/v1/monthly.json": b'{"period_end":"2026-11-30"}',
        "assets/app.css": b"body{color:#111}",
        "assets/app.js": b"console.log(1);",
    }
    for rel, content in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
    return tmp_path


def test_verify_all_checks_all_targets_and_www_in_parallel(tmp_path):
    root = _make_site(tmp_path)
    targets = dict(vc.build_verify_targets(root, "https://thoradar.online", "2026-12-27-deadbeef"))
    assert "https://thoradar.online/" in targets
    assert "https://thoradar.online/api/v1/weekly.json" in targets
    assert "https://thoradar.online/api/v1/monthly.json" in targets
    assert "https://thoradar.online/assets/app.js?v=2026-12-27-deadbeef" in targets

    sleeps = []
    ok, ok_lines, err_lines = vc.verify_all(
        root,
        "https://thoradar.online",
        "2026-12-27-deadbeef",
        bytes_fetcher=lambda url: targets[url].read_bytes(),
        redirect_fetcher=lambda url: (301, "https://thoradar.online/"),
        sleeper=sleeps.append,
    )
    assert ok is True
    assert err_lines == []
    assert sleeps == []
    assert len(ok_lines) == len(targets) + 1
    assert any("Verified redirect 301 https://thoradar.online/" in x for x in ok_lines)


def test_verify_only_retries_failed_urls_and_recovers(tmp_path):
    root = _make_site(tmp_path)
    targets = dict(vc.build_verify_targets(root, "https://thoradar.online", "2026-12-27-deadbeef"))
    attempts = {}
    sleeps = []

    def flaky_fetch(url):
        attempts[url] = attempts.get(url, 0) + 1
        if url.endswith("/api/v1/monthly.json") and attempts[url] < 3:
            return b"stale-old-monthly"
        return targets[url].read_bytes()

    ok, ok_lines, err_lines = vc.verify_all(
        root,
        "https://thoradar.online",
        "2026-12-27-deadbeef",
        delays=(3, 5, 8),
        bytes_fetcher=flaky_fetch,
        redirect_fetcher=lambda url: (308, "https://thoradar.online/"),
        sleeper=sleeps.append,
    )
    assert ok is True and err_lines == []
    assert attempts["https://thoradar.online/api/v1/monthly.json"] == 3
    assert attempts["https://thoradar.online/index.html"] == 1
    assert sleeps == [3, 5]


def test_verify_reports_byte_mismatch_and_bad_redirect(tmp_path):
    root = _make_site(tmp_path)
    targets = dict(vc.build_verify_targets(root, "https://thoradar.online", "2026-12-27-deadbeef"))
    ok, _, err_lines = vc.verify_all(
        root,
        "https://thoradar.online",
        "2026-12-27-deadbeef",
        delays=(1,),
        www_delays=(1,),
        bytes_fetcher=lambda url: b"corrupt" if url.endswith("/sw.js") else targets[url].read_bytes(),
        redirect_fetcher=lambda url: (200, ""),
        sleeper=lambda _: None,
    )
    assert ok is False
    assert any("sw.js" in e for e in err_lines)
    assert any("Redirect check failed" in e for e in err_lines)


def test_fetch_bytes_auto_decompresses_gzip(monkeypatch):
    payload = b"hello thoradar"
    compressed = gzip.compress(payload)

    class _Resp:
        headers = {"Content-Encoding": "gzip"}
        def read(self): return compressed
        def __enter__(self): return self
        def __exit__(self, *exc): return False

    monkeypatch.setattr(vc.urllib.request, "urlopen", lambda req, timeout: _Resp())
    assert vc._fetch_bytes("https://thoradar.online/index.html") == payload
