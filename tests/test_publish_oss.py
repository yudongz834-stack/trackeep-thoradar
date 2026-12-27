import gzip
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def release(tmp_path):
    if os.name == "nt":
        git = shutil.which("git")
        candidates = (parent / "bin/bash.exe" for parent in Path(git).parents) if git else ()
        bash = next((path for path in candidates if path.is_file()), Path("C:/Program Files/Git/bin/bash.exe"))
    else:
        bash = shutil.which("bash")
    if not bash or not Path(bash).is_file():
        pytest.skip("Git Bash is required for the OSS command simulation")
    paths = (
        "assets/app.css", "assets/app.js", "index.html", "sw-retire.js", "feed.xml", "favicon.ico",
        "robots.txt", "sitemap.xml", "llms.txt", "agent.md", "thoradar-skill/README.md",
        "api/v1/daily.json", "api/v1/monthly.json", "api/v1/recent-7d.json",
        "data/v2/boot.json",
        "data/v2/index/1d.json", "data/v2/index/7d.json", "data/v2/index/30d.json", "data/v2/index/90d.json",
        "data/v2/days/2026-12-10.old00000.json", "data/v2/days/2026-12-11.new00000.json",
    )
    for name in paths:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
    manifest = tmp_path / "data/v2/manifest.json"
    manifest.write_text(json.dumps({"days": {name: {"path": name} for name in paths[-2:]}}), encoding="utf-8")
    mock = tmp_path / "ossutil"
    mock.write_bytes(b"""#!/usr/bin/env bash
set -euo pipefail
if [[ $1 == stat ]]; then
  echo "stat must not be called" >&2
  exit 99
fi
if [[ $1 == ls ]]; then
  printf '%s\n' "$*" >> ls.log
  if [[ "${OSS_MOCK_LS_FAIL:-0}" == 1 ]]; then
    printf 'AccessDenied\n' >&2
    exit 1
  fi
  printf 'oss://test/data/v2/days/2026-12-10.old00000.json\n'
  printf 'Object Number is: 1\n'
  exit 0
fi
if [[ $1 == website ]]; then
  if [[ $2 == --method && $3 == get ]]; then
    if [[ -f remote-website.xml ]]; then
      cat remote-website.xml > "${@: -1}"
      echo get >> website.log
      exit 0
    fi
    printf 'NoSuchWebsiteConfig\n' >&2
    exit 1
  fi
  if [[ $2 == --method && $3 == put ]]; then
    cp "${@: -1}" remote-website.xml
    echo put >> website.log
    exit 0
  fi
  printf 'unexpected website call\n' >&2
  exit 1
fi
if [[ $1 == cp ]]; then
  target=${@: -1}
  if [[ -n "${OSS_MOCK_FAIL_TARGET:-}" && "$target" == *"$OSS_MOCK_FAIL_TARGET"* ]]; then
    printf 'simulated upload failure for %s\n' "$target" >&2
    exit 1
  fi
fi
[[ $1 == cp ]]
target=${@: -1}
source=${@: -2:1}
relative=${target#oss://test/}
printf '%s\n' "$*" >> upload.log
mkdir -p "uploaded/$(dirname "$relative")"
cp "$source" "uploaded/$relative"
""")
    mock.chmod(0o755)

    def run(*, ls_fail=False, fail_target=""):
        return subprocess.run(
            [str(bash), (ROOT / "tools/publish_oss.sh").as_posix(), "./ossutil", "oss://test"],
            cwd=tmp_path,
            env={**os.environ, "THORADAR_PYTHON": sys.executable.replace("\\", "/"),
                 "OSS_MOCK_LS_FAIL": "1" if ls_fail else "0",
                 "OSS_MOCK_FAIL_TARGET": fail_target},
            capture_output=True, text=True, timeout=90,
        )

    return tmp_path, run


def test_oss_upload_only_new_immutable_via_single_ls_and_gzips_all_web_types(release):
    root, run = release
    result = run()
    assert result.returncode == 0, result.stdout + result.stderr
    ls_calls = (root / "ls.log").read_text(encoding="utf-8").splitlines()
    assert ls_calls == ["ls -s oss://test/data/v2/days/"], "必须用 1 次 ossutil ls -s 替代逐片 stat"
    lines = (root / "upload.log").read_text(encoding="utf-8").splitlines()
    assert "Existing immutable object data/v2/days/2026-12-10.old00000.json" in result.stdout
    assert not any("old00000" in line or "radar_latest" in line for line in lines)
    assert any("new00000" in line for line in lines)
    for line in lines:
        target = line.split("oss://test/")[-1]
        original = root / ("sw-retire.js" if target == "sw.js" else target)
        if original.suffix in (".json", ".css", ".js", ".html"):
            assert "Content-Encoding:gzip#Content-Type:" in line
            assert gzip.decompress((root / "uploaded" / target).read_bytes()) == original.read_bytes()
        if "/days/" in target:
            assert "--update" in line and "Cache-Control:public, max-age=31536000, immutable" in line
        if target in ("index.html", "sw.js"):
            assert "Cache-Control:no-store" in line
    uploads = {line.split("oss://test/")[-1]: line for line in lines}
    assert {"data/v2/boot.json", "llms.txt", "agent.md", "thoradar-skill/README.md", "api/v1/recent-7d.json"} <= uploads.keys()
    assert "Content-Encoding:gzip#Content-Type:application/json#Cache-Control:public, max-age=60, s-maxage=300" in uploads["data/v2/boot.json"]
    for target, content_type in (("llms.txt", "text/plain; charset=utf-8"),
                                 ("agent.md", "text/markdown; charset=utf-8"),
                                 ("thoradar-skill/README.md", "text/markdown; charset=utf-8")):
        assert f"Content-Type:{content_type}#Cache-Control:no-cache" in uploads[target]
        assert (root / "uploaded" / target).read_bytes() == (root / target).read_bytes()
    recent = "api/v1/recent-7d.json"
    assert "Content-Encoding:gzip#Content-Type:application/json#Cache-Control:no-cache" in uploads[recent]
    assert gzip.decompress((root / "uploaded" / recent).read_bytes()) == (root / recent).read_bytes()
    assert lines[-1].endswith("oss://test/index.html")


def test_oss_ls_failure_falls_back_to_uploading_all_day_shards(release):
    root, run = release
    result = run(ls_fail=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ossutil ls failed" in result.stderr
    lines = (root / "upload.log").read_text(encoding="utf-8").splitlines()
    assert any("old00000" in line for line in lines)
    assert any("new00000" in line for line in lines)


def test_website_config_written_on_first_publish_and_skipped_when_unchanged(release):
    root, run = release
    first = run()
    assert first.returncode == 0, first.stdout + first.stderr
    assert "Website config unchanged" not in first.stdout
    assert (root / "website.log").read_text(encoding="utf-8").splitlines() == ["put"]

    # 阿里云 OSS 返回默认附加节点（SupportSubDir / Type / HttpStatus / RoutingRules / xmlns）时也应判一致、不重写。
    (root / "remote-website.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<WebsiteConfiguration xmlns="http://doc.oss-cn-hangzhou.aliyuncs.com">\n'
        '  <IndexDocument><Suffix>index.html</Suffix><SupportSubDir>false</SupportSubDir><Type>0</Type></IndexDocument>\n'
        '  <ErrorDocument><Key>index.html</Key><HttpStatus>404</HttpStatus></ErrorDocument>\n'
        '  <RoutingRules/>\n'
        '</WebsiteConfiguration>',
        encoding="utf-8",
    )
    second = run()
    assert second.returncode == 0, second.stdout + second.stderr
    assert "Website config unchanged" in second.stdout
    assert (root / "website.log").read_text(encoding="utf-8").splitlines() == ["put", "get"]

    # 远端配置确实不同，应重新写入。
    (root / "remote-website.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><WebsiteConfiguration>'
        '<IndexDocument><Suffix>home.html</Suffix></IndexDocument></WebsiteConfiguration>',
        encoding="utf-8",
    )
    third = run()
    assert third.returncode == 0, third.stdout + third.stderr
    assert "Website config unchanged" not in third.stdout
    assert (root / "website.log").read_text(encoding="utf-8").splitlines() == ["put", "get", "get", "put"]


def test_wave_failure_aborts_before_switching_index_html(release):
    root, run = release
    res = run(fail_target="assets/app.js")
    assert res.returncode != 0
    uploaded_index = root / "uploaded/index.html"
    assert not uploaded_index.exists(), "Wave 1 失败时绝不能切换 index.html"
