import json
from datetime import date, timedelta

import pytest

import thoradar_engine as engine
from engine import publication
from test_paper_i18n import DAY, archived_paper, no_network, read_json, status, workspace, write_json
from tools import subscribe_build, verify_daily_surfaces


def publish(workspace):
    assert engine.main(["--regenerate-i18n"]) == 0
    return read_json(workspace.manifest)


def day_details(workspace, manifest, day=DAY):
    return read_json(workspace.data.parent / manifest["days"][day]["path"])["details"]


def test_v2_ranges_sort_and_deduplicate(workspace):
    def at(delta):
        return (date.fromisoformat(DAY) - timedelta(days=delta)).isoformat()

    def ids(name):
        return [p["id"] for p in read_json(workspace.data / f"v2/index/{name}.json")["papers"]]

    for delta in (0, 1, 6, 7, 29, 30, 89, 90):
        day = at(delta)
        rows = [archived_paper(str(100 + delta), day)]
        if delta == 0:
            rows.extend([archived_paper("200", day, score_total=55), archived_paper("99", day)])
        if delta == 1:
            rows.append(archived_paper("200", day, score_total=99))
        workspace.cold(day, rows)
    manifest = publish(workspace)
    assert manifest["total_papers"] == 9
    assert ids("1d") == ["200", "100", "99"]
    assert ids("7d") == ["101", "106"]
    assert ids("30d") == ["107", "129"]
    assert ids("90d") == ["130", "189"]
    boot = workspace.home()
    assert boot["first_detail"]["id"] == "200"
    assert boot["manifest"] == manifest
    assert all("i18n" not in paper for paper in boot["papers"])


@pytest.mark.parametrize("kind, impact, paused", [
    ("retracted", True, True), ("concern", False, True),
    ("corrected", None, True), ("corrected", 1, True), ("corrected", True, False),
])
def test_v2_status_cuts_all_eight_and_keeps_original_abstract(workspace, kind, impact, paused):
    paper = archived_paper("720", DAY, curated=True)
    workspace.cold(DAY, [paper])
    store = engine.PaperI18nStore(workspace.store)
    _, wanted = store.prepare(paper)
    store.record_success(paper, wanted, dict.fromkeys(wanted, "MODEL INTERPRETATION"))
    store.save()
    initial = publish(workspace)
    before = workspace.data.parent / initial["days"][DAY]["path"]
    old_bytes, old_mtime = before.read_bytes(), before.stat().st_mtime_ns
    assert all(day_details(workspace, initial)["720"][key] == "MODEL INTERPRETATION"
               for key in publication.DETAIL_SECTIONS)
    write_json(workspace.status, {"papers": {"720": status(kind, note="Notice", impact_known=impact)}})
    final = publish(workspace)
    assert before.read_bytes() == old_bytes and before.stat().st_mtime_ns == old_mtime
    new_path = workspace.data.parent / final["days"][DAY]["path"]
    assert new_path != before
    assert new_path.name == f"{DAY}.{publication.digest(new_path.read_bytes())[:8]}.json"
    detail = day_details(workspace, final)["720"]
    assert detail["paused"] is paused
    assert detail["abstract_en"] == paper["abstract_en"] and detail["abstract_zh"] == "MODEL INTERPRETATION"
    assert all(detail[key] == ("" if paused else "MODEL INTERPRETATION") for key in publication.DETAIL_SECTIONS)
    boot = workspace.home()
    assert "curated" not in boot["papers"][0] and boot["papers"][0]["paused"] is paused
    assert "curated" not in boot["funnel"]
    assert "journal_meta" not in boot and "journal_ids" not in boot
    after_mtime = new_path.stat().st_mtime_ns
    assert publish(workspace) == final and new_path.stat().st_mtime_ns == after_mtime


def test_detail_projection_crops_even_if_upstream_supplies_all_eight_sections():
    paper = archived_paper("720", DAY, curated=True, status=status("retracted"))
    supplied = {lang: dict.fromkeys(publication.SECTION_FIELDS.values(), f"{lang} text")
                for lang in ("zh", "en")}
    row, detail = publication.project(paper, supplied, paused=True)
    assert row["paused"] and "curated" not in row
    assert [detail[key] for key in publication.DETAIL_SECTIONS] == [""] * 8


def test_boot_only_changes_marker_block_and_escapes_script_end(workspace):
    payload = "</script><script>alert(1)</script>"
    shell = f"BEFORE\r\n{publication.BOOT_START}OLD{publication.BOOT_END}\r\nAFTER"
    workspace.index.write_bytes(shell.encode())
    workspace.cold(DAY, [archived_paper("1", DAY, title_en=payload, abstract_en="Lung cancer study")])
    publish(workspace)
    html = workspace.index.read_bytes().decode()
    assert html.startswith(f"BEFORE\r\n{publication.BOOT_START}")
    assert html.endswith(f"{publication.BOOT_END}\r\nAFTER")
    assert payload not in html and publication.stored_boot(html)["papers"][0]["title_en"] == payload


def test_inject_boot_updates_importmap_and_assets_atomically(workspace):
    shell = (
        '<link rel="stylesheet" href="./assets/app.css?v=old">\n'
        f"{publication.IMPORTMAP_START}\n"
        '<script type="importmap">{"imports":{"./assets/catalog.js":"./assets/catalog.js?v=old"}}</script>\n'
        f"{publication.IMPORTMAP_END}\n"
        f"{publication.BOOT_START}OLD{publication.BOOT_END}\n"
        '<script type="module" src="./assets/app.js?v=old"></script>'
    )
    workspace.index.write_text(shell, encoding="utf-8")
    workspace.cold(DAY, [archived_paper("1", DAY)])
    manifest = publish(workspace)
    rel = manifest["release_id"]
    html = workspace.index.read_text(encoding="utf-8")
    assert f'href="./assets/app.css?v={rel}"' in html
    assert f'src="./assets/app.js?v={rel}"' in html
    im_block = html.partition(publication.IMPORTMAP_START)[2].partition(publication.IMPORTMAP_END)[0]
    expected_map = {"imports": {m: f"{m}?v={rel}" for m in publication.IMPORTMAP_MODULES}}
    assert im_block == f'\n<script type="importmap">{publication.json_text(expected_map)}</script>\n'
    # Idempotent on repeat injection.
    assert publication.inject_boot(html, workspace.home()) is None
    # Broken importmap markers fail before mutating outputs.
    workspace.index.write_text(
        f"{publication.IMPORTMAP_START}\n{publication.BOOT_START}{publication.BOOT_END}",
        encoding="utf-8",
    )
    workspace.cold(DAY, [archived_paper("2", DAY)])
    assert engine.main(["--regenerate-i18n"]) == 1
    assert read_json(workspace.manifest) == manifest


def test_legacy_archive_with_curation_fields_stays_read_only_and_clean(workspace):
    legacy = workspace.archive / f"{DAY}.json"
    write_json(legacy, {
        "briefing_date": DAY,
        "funnel": {"fetched": 1, "final": 1, "curated": 1},
        "historical_curation": {"1": True},
        "papers": [archived_paper("1", DAY, curated=True, curation_reason="old")],
    })
    before = legacy.read_bytes()
    publish(workspace)
    assert legacy.read_bytes() == before
    boot = workspace.home()
    assert boot["funnel"] == {"fetched": 1, "final": 1}
    assert "curated" not in boot["papers"][0]
    assert "journal_meta" not in boot and "journal_ids" not in boot


def test_old_html_gets_sidecar_and_bad_markers_leave_outputs_intact(workspace):
    workspace.cold(DAY, [archived_paper("1", DAY)])
    workspace.index.write_bytes(b"<script>const SITE_DATA={}</script>")
    initial = publish(workspace)
    assert workspace.index.read_bytes() == b"<script>const SITE_DATA={}</script>"
    assert read_json(workspace.data / "v2/boot.json")["manifest"] == initial
    workspace.index.write_text(publication.BOOT_START, encoding="utf-8")
    workspace.cold(DAY, [archived_paper("2", DAY)])
    assert engine.main(["--regenerate-i18n"]) == 1
    assert read_json(workspace.manifest) == initial


def test_real_snapshot_oncology_and_subscription_crosscheck(tmp_path):
    root = engine.ROOT
    assert subscribe_build.main(["--root", str(root), "--output-root", str(tmp_path)]) == 0
    receipt = verify_daily_surfaces.verify(root, subscription_root=tmp_path)
    if receipt["day"] == "2026-12-11":
        raw = engine.read_daily_archives(root / "data/archive", strict=True)
        assert len(engine.radar_window(raw, 90)[0]) == 2705
        assert receipt["total_papers"] == 1309 and receipt["paused"] == 6
        assert list(receipt["index_counts"].values()) == [12, 114, 433, 750]
        assert receipt["days"] == 48
    daily = read_json(tmp_path / "api/v1/daily.json")
    assert daily["count"] == receipt["index_counts"]["1d"]
    rss = (tmp_path / "feed.xml").read_text(encoding="utf-8")
    assert rss.count("<item>") == min(50, daily["count"] + receipt["index_counts"]["7d"])
    # The real snapshot rolls forward every day: compare against whatever day the release actually carries.
    # 当日可以零篇（周末没有新收，或当天候选都没有可译的英文题摘）：这时没有「第一篇」可查，改查 count 并篡改 count。
    if daily["papers"]:
        assert "i18n" not in daily["papers"][0]
        daily["papers"][0]["title_en"] = "Fabricated subscription title"
    else:
        assert daily["count"] == 0
        daily["count"] = 1
    write_json(tmp_path / "api/v1/daily.json", daily)
    with pytest.raises(ValueError, match="Daily API differs"):
        verify_daily_surfaces.verify(root, receipt["day"], subscription_root=tmp_path)


def test_verifier_detects_corrupt_day_and_rejects_paused_leak_even_with_valid_new_hash(workspace):
    workspace.cold(DAY, [archived_paper("1", DAY, status=status("concern"))])
    manifest = publish(workspace)
    root = workspace.data.parent
    assert subscribe_build.main(["--root", str(root)]) == 0
    assert verify_daily_surfaces.verify(root, require_html=True)["paused"] == 1
    original = workspace.index.read_bytes()
    workspace.index.write_bytes(original.replace(b'"schema":2', b'"schema":1', 1))
    assert not verify_daily_surfaces.verify(root)["html_boot"]
    with pytest.raises(ValueError, match="Embedded HTML boot differs"):
        verify_daily_surfaces.verify(root, require_html=True)
    workspace.index.write_bytes(original)
    path = root / manifest["days"][DAY]["path"]
    shard = read_json(path)
    shard["details"]["1"]["results_en"] = "Leaked text"
    changed = publication.json_text(shard)
    path.write_bytes(changed.encode())
    with pytest.raises(ValueError, match="content hash differs"):
        verify_daily_surfaces.verify(root)
    name = f"data/v2/days/{DAY}.{publication.digest(changed)[:8]}.json"
    (root / name).write_bytes(changed.encode())
    manifest["days"][DAY]["path"] = name
    write_json(workspace.manifest, manifest)
    with pytest.raises(ValueError, match="paused interpretation leaked"):
        verify_daily_surfaces.verify(root)


def test_week_and_month_keep_subscription_shapes(workspace):
    # PI 2026-12-13 拍板 C14：11-30（周一）的上周是 11-23~29，上月是 10 月。
    # 原来的 7/31 天滚动窗会把锚定日和本月文献也收入报告。
    # 周月报生成阶段只落盘 JSON，不提前推送（由部署验真后统一经 push_notify 推送）。
    dates = [DAY, "2026-11-29", "2026-11-14", "2026-10-31", "2026-10-01"]
    for idx, day in enumerate(dates, 1):
        workspace.cold(day, [archived_paper(str(idx), day)])
    publish(workspace)
    root = workspace.data.parent
    for mode, expected in (("weekly", ["2"]), ("monthly", ["4", "5"])):
        assert subscribe_build.main(["--root", str(root), f"--{mode}"]) == 0
        payload = read_json(root / f"api/v1/{mode}.json")
        assert [paper["pmid"] for paper in payload["papers"]] == expected
        assert payload["count"] == len(expected)
        assert all("i18n" not in paper and "curated" not in paper for paper in payload["papers"])


def test_same_day_error_and_recovery_preserve_original_ids(workspace, monkeypatch):
    from test_paper_i18n import source_article

    workspace.articles = [source_article("12")]
    assert workspace.run_daily() == 0
    before = workspace.manifest.read_bytes()
    workspace.articles.append(source_article("13"))
    merge = engine._merge_daily_papers
    monkeypatch.setattr(engine, "_merge_daily_papers", lambda old, incoming: list(incoming.values()))
    assert workspace.run_daily() == 1
    assert workspace.manifest.read_bytes() == before
    assert [row["pmid"] for row in read_json(workspace.archive / f"{DAY}.json")["papers"]] == ["12"]
    monkeypatch.setattr(engine, "_merge_daily_papers", merge)
    assert workspace.run_daily() == 0
    assert [row["pmid"] for row in workspace.home()["papers"]] == ["12", "13"]


def test_frontend_asset_edit_bumps_release_id_and_importmap(workspace):
    root = workspace.data.parent
    assets = root / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    for rel in ("app.css", "app.js", "catalog.js", "i18n.js", "personal.js", "radar.js", "reader.js"):
        (assets / rel).write_text(f"/* {rel} v1 */\n", encoding="utf-8")
    workspace.index.write_text(
        f'<html><head><link rel="stylesheet" href="./assets/app.css?v=old">'
        f'{publication.IMPORTMAP_START}<script type="importmap">{{"imports":{{}}}}</script>{publication.IMPORTMAP_END}'
        f'</head><body>{publication.BOOT_START}<script id="thoradar-boot" type="application/json">{{}}</script>{publication.BOOT_END}'
        f'<script type="module" src="./assets/app.js?v=old"></script></body></html>',
        encoding="utf-8",
    )
    workspace.cold(DAY, [archived_paper("1", DAY)])
    first = publish(workspace)
    (assets / "app.js").write_text("/* app.js v2 */\n", encoding="utf-8")
    second = publish(workspace)
    assert second["release_id"] != first["release_id"]
    html = workspace.index.read_text(encoding="utf-8")
    assert f'./assets/app.js?v={second["release_id"]}' in html
    assert f'./assets/catalog.js?v={second["release_id"]}' in html
