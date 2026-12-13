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
  case $2 in
    *old00000*) exit 0 ;;
    *new00000*) printf '%s\n' "${OSS_MOCK_STATUS:-NoSuchKey}" >&2; exit 1 ;;
  esac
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

    def run(status="NoSuchKey"):
        return subprocess.run(
            [str(bash), (ROOT / "tools/publish_oss.sh").as_posix(), "./ossutil", "oss://test"],
            cwd=tmp_path, env={**os.environ, "THORADAR_PYTHON": sys.executable.replace("\\", "/"),
                               "OSS_MOCK_STATUS": status}, capture_output=True, text=True, timeout=90,
        )

    return tmp_path, run


def test_oss_upload_only_new_immutable_and_gzips_all_web_types(release):
    root, run = release
    result = run()
    assert result.returncode == 0, result.stdout + result.stderr
    lines = (root / "upload.log").read_text(encoding="utf-8").splitlines()
    assert "Existing immutable object" in result.stdout
    assert not any("old00000" in line or "radar_latest" in line for line in lines)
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
    assert {"llms.txt", "agent.md", "thoradar-skill/README.md", "api/v1/recent-7d.json"} <= uploads.keys()
    for target, content_type in (("llms.txt", "text/plain; charset=utf-8"),
                                 ("agent.md", "text/markdown; charset=utf-8"),
                                 ("thoradar-skill/README.md", "text/markdown; charset=utf-8")):
        assert f"Content-Type:{content_type}#Cache-Control:no-cache" in uploads[target]
        assert (root / "uploaded" / target).read_bytes() == (root / target).read_bytes()
    recent = "api/v1/recent-7d.json"
    assert "Content-Encoding:gzip#Content-Type:application/json#Cache-Control:no-cache" in uploads[recent]
    assert gzip.decompress((root / "uploaded" / recent).read_bytes()) == (root / recent).read_bytes()
    assert lines[-1].endswith("oss://test/index.html")


def test_oss_stat_permissions_failure_aborts_before_upload(release):
    root, run = release
    result = run("AccessDenied")
    assert result.returncode == 1 and "AccessDenied" in result.stderr
    assert not (root / "upload.log").exists()


def test_oss_stat_read_acl_denied_treats_existing_immutable_as_present(release):
    root, run = release
    result = run('ErrorCode=AccessDenied, ErrorMessage="You do not have read acl permission on this object."')
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Existing immutable object (no GetObjectACL)" in result.stdout
    lines = (root / "upload.log").read_text(encoding="utf-8").splitlines()
    assert not any("new00000" in line for line in lines)
