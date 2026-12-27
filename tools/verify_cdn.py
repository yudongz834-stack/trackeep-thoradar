#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Parallel public CDN byte-for-byte & www redirect verifier (stdlib only).

Uses isolated in-memory buffers per URL, bounded worker concurrency, and adaptive
per-URL retry backoff (short initial intervals for fast happy paths + long-tail
coverage for Aliyun CDN propagation).
"""

import argparse
import concurrent.futures
import gzip
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SITE = "https://thoradar.online"
DEFAULT_WWW = "https://www.thoradar.online/"
DEFAULT_DELAYS = (3, 5, 8, 12, 20, 30, 30, 30, 30, 30)
DEFAULT_WWW_DELAYS = (3, 5, 10, 15, 15, 15)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _fetch_bytes(url: str, *, timeout: float = 15.0) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "Accept-Encoding": "gzip",
            "Cache-Control": "no-cache",
            "User-Agent": "Thoradar-CDN-Verifier/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        encoding = (resp.headers.get("Content-Encoding") or "").lower()
        if encoding == "gzip" or raw[:2] == b"\x1f\x8b":
            return gzip.decompress(raw)
        return raw


def _fetch_redirect(url: str, *, timeout: float = 20.0) -> tuple[int, str]:
    opener = urllib.request.build_opener(_NoRedirect())
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Thoradar-CDN-Verifier/1.0"},
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, resp.headers.get("Location") or ""
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Location") or ""


def verify_one_bytes(
    url: str,
    source: Path,
    *,
    delays: tuple[float, ...] = DEFAULT_DELAYS,
    fetcher=_fetch_bytes,
    sleeper=time.sleep,
) -> tuple[bool, str]:
    expected = source.read_bytes()
    total_attempts = len(delays) + 1
    last_reason = "mismatch"
    for attempt in range(total_attempts):
        try:
            actual = fetcher(url)
            if actual == expected:
                return True, f"Verified {url}"
            last_reason = f"bytes differ (expected {len(expected)}, got {len(actual)})"
        except Exception as exc:  # noqa: BLE001 network / decode jitter
            last_reason = f"{type(exc).__name__}: {exc}"
        if attempt < len(delays):
            sleeper(delays[attempt])
    return False, f"Public bytes differ: {url} ({last_reason})"


def verify_www_redirect(
    www_url: str,
    expected_site: str,
    *,
    delays: tuple[float, ...] = DEFAULT_WWW_DELAYS,
    fetcher=_fetch_redirect,
    sleeper=time.sleep,
) -> tuple[bool, str]:
    target = expected_site.rstrip("/") + "/"
    total_attempts = len(delays) + 1
    last_reason = "unexpected status"
    for attempt in range(total_attempts):
        try:
            code, location = fetcher(www_url)
            if code in (301, 308) and location == target:
                return True, f"Verified redirect {code} {location}"
            last_reason = f"got {code} {location!r}"
        except Exception as exc:  # noqa: BLE001 network jitter
            last_reason = f"{type(exc).__name__}: {exc}"
        if attempt < len(delays):
            sleeper(delays[attempt])
    return False, f"Redirect check failed: {www_url} -> expected 301/308 {target} ({last_reason})"


def build_verify_targets(root: Path, site: str, release_id: str) -> list[tuple[str, Path]]:
    base = site.rstrip("/")
    targets: list[tuple[str, Path]] = [
        (f"{base}/index.html", root / "index.html"),
        (f"{base}/", root / "index.html"),
        (f"{base}/data/v2/manifest.json", root / "data/v2/manifest.json"),
        (f"{base}/data/v2/boot.json", root / "data/v2/boot.json"),
        (f"{base}/api/v1/daily.json", root / "api/v1/daily.json"),
        (f"{base}/sw.js", root / "sw-retire.js"),
    ]
    for period in ("api/v1/weekly.json", "api/v1/monthly.json"):
        path = root / period
        if path.is_file():
            targets.append((f"{base}/{period}", path))
    assets_dir = root / "assets"
    if assets_dir.is_dir():
        assets = sorted(
            p for p in assets_dir.iterdir()
            if p.is_file() and p.suffix in (".css", ".js")
        )
        for asset in assets:
            rel = f"assets/{asset.name}"
            targets.append((f"{base}/{rel}?v={release_id}", asset))
    return targets


def verify_all(
    root: Path,
    site: str,
    release_id: str,
    *,
    www_url: str | None = DEFAULT_WWW,
    max_workers: int = 8,
    delays: tuple[float, ...] = DEFAULT_DELAYS,
    www_delays: tuple[float, ...] = DEFAULT_WWW_DELAYS,
    bytes_fetcher=_fetch_bytes,
    redirect_fetcher=_fetch_redirect,
    sleeper=time.sleep,
) -> tuple[bool, list[str], list[str]]:
    targets = build_verify_targets(root, site, release_id)
    ok_lines: list[str] = []
    err_lines: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
        futures = [
            pool.submit(
                verify_one_bytes, url, src,
                delays=delays, fetcher=bytes_fetcher, sleeper=sleeper,
            )
            for url, src in targets
        ]
        if www_url:
            futures.append(
                pool.submit(
                    verify_www_redirect, www_url, site,
                    delays=www_delays, fetcher=redirect_fetcher, sleeper=sleeper,
                )
            )
        for fut in futures:
            ok, msg = fut.result()
            if ok:
                ok_lines.append(msg)
            else:
                err_lines.append(msg)
    return len(err_lines) == 0, ok_lines, err_lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--site", default=DEFAULT_SITE)
    parser.add_argument("--www", default=DEFAULT_WWW)
    parser.add_argument("--release-id", default="")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args(argv)

    release_id = args.release_id.strip()
    if not release_id:
        manifest = json.loads((args.root / "data/v2/manifest.json").read_bytes())
        release_id = str(manifest["release_id"])

    ok, ok_lines, err_lines = verify_all(
        args.root,
        args.site,
        release_id,
        www_url=args.www or None,
        max_workers=args.workers,
    )
    for line in ok_lines:
        print(line)
    for line in err_lines:
        print(line, file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
