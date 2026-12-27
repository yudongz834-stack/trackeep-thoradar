#!/usr/bin/env python3
"""Validate membership, bytes and subscription projections of a v2 release."""

import argparse
import gzip
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.archive import radar_window, read_daily_archives
from engine.collection import journal_catalog_entries
from engine.oncology import (
    CATEGORIES, DIRECTIONS, deduplicate_guidelines, is_official_thoracic_oncology, map_to_six_directions,
)
from engine.i18n import i18n_language_matches, source_is_english, status_pauses_interpretation
from engine.publication import (
    BOOT_END, BOOT_START, DETAIL_SECTIONS, IMPORTMAP_END, IMPORTMAP_MODULES, IMPORTMAP_START,
    WINDOWS, digest, range_key, sort_key, stored_boot,
)
from tools import agent_docs, subscribe_build as subscriptions

INDEX_TEXT = set("""
id pmid briefing_date pub_date title_en title_zh journal_abbr journal_full jcat zone_zh zone_en category
category_label tier tier_scheme score_source study_type_zh study_type_en nct_id status_kind status_note status_note_en
""".split())
INDEX_LIST = {"jsub_zh", "jsub_en"}
INDEX_BOOL = {"warned", "paused"}
INDEX_NUM = {"score_total", "if_val"}
DETAIL_TEXT = {"id", "abstract_en", "abstract_zh", "authors", "affiliation_highlight", "doi", "url",
               "trial_url", "notice_url", *DETAIL_SECTIONS}
STATUS_TEXT = {"kind", "note", "notice_pmid", "notice_ref"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def iso_day(value):
    require(isinstance(value, str) and date.fromisoformat(value).isoformat() == value, "Invalid ISO date")
    return date.fromisoformat(value)


def stored_importmap(html):
    if html.count(IMPORTMAP_START) != 1 or html.count(IMPORTMAP_END) != 1:
        raise ValueError("Expected exactly one Thoradar importmap marker pair")
    _, rest = html.split(IMPORTMAP_START)
    if IMPORTMAP_END not in rest:
        raise ValueError("Thoradar importmap markers are reversed")
    block = rest.partition(IMPORTMAP_END)[0]
    match = re.fullmatch(
        r'\s*<script(?:\s+(?:id=["\'][^"\']+["\']|nonce=["\'][^"\']*["\']))*'
        r'\s+type=["\']importmap["\']'
        r'(?:\s+(?:id=["\'][^"\']+["\']|nonce=["\'][^"\']*["\']))*\s*>(.*?)</script>\s*',
        block, re.S,
    )
    if not match:
        raise ValueError("Invalid Thoradar importmap script")
    data = json.loads(match[1])
    if not isinstance(data, dict) or not isinstance(data.get("imports"), dict):
        raise ValueError("Invalid Thoradar importmap payload")
    return data["imports"]


def importmap_matches(html, release_id):
    imports = stored_importmap(html)
    expected = {module: f"{module}?v={release_id}" for module in IMPORTMAP_MODULES}
    return imports == expected


def _html_without_boot(html):
    """Mask embedded thoradar-boot JSON content with spaces so paper text cannot spoof HTML/JS tokens."""
    if html.count(BOOT_START) != 1 or html.count(BOOT_END) != 1:
        return html
    start = html.index(BOOT_START) + len(BOOT_START)
    end = html.index(BOOT_END)
    if end < start:
        return html
    return html[:start] + (" " * (end - start)) + html[end:]


def importmap_order_ok(html):
    sanitized = _html_without_boot(html)
    im_end = sanitized.index(IMPORTMAP_END)
    first_dyn_import = re.search(r'\bimport\s*\(', sanitized)
    if first_dyn_import and im_end >= first_dyn_import.start():
        return False, "index.html importmap must precede first dynamic import("
    first_module = re.search(r'<script\b[^>]*\s+type\s*=\s*["\']module["\']', sanitized, re.I)
    if first_module and im_end >= first_module.start():
        return False, "index.html importmap must precede first module script"
    return True, ""


def assets_version_matches(html, release_id):
    sanitized = _html_without_boot(html)
    css_hits = re.findall(r'href=["\']\.?/?assets/app\.css(?:\?v=([^"\']*))?["\']', sanitized)
    js_hits = re.findall(r'src=["\']\.?/?assets/app\.js(?:\?v=([^"\']*))?["\']', sanitized)
    return bool(css_hits) and bool(js_hits) and all(v == release_id for v in css_hits + js_hits)


def archive_day(root):
    records = read_daily_archives(root / "data/archive", strict=True)
    rows, day, _ = radar_window(records, 90)
    status_path = root / "data/status.json"
    overlay = subscriptions.read_json(status_path)["papers"] if status_path.is_file() else {}
    eligible = []
    for paper in rows:
        # Same two filters as publication.official_publications: official scope, and a translatable source.
        if not is_official_thoracic_oncology(paper) or not source_is_english(paper):
            continue
        # Apply each edition's latest notice before merging co-published guidelines.
        status = paper.get("status") or {}
        live = overlay.get(str(paper["pmid"]), {})
        if live.get("kind"):
            status = {**(status if status.get("kind") == live["kind"] else {}), **live}
        elif live.get("stale") is True:
            status = dict(status, stale=True)
        eligible.append(dict(paper, status=status))
    return day, {str(int(p["pmid"])): p for p in deduplicate_guidelines(eligible)}


def read_counted(root, relative, sizes):
    content = (root / relative).read_bytes()
    sizes[relative] = len(content), len(gzip.compress(content, mtime=0))
    return json.loads(content), content


def verify(root, expect_day=None, *, subscription_root=None, require_html=False):
    root = Path(root)
    subscription_root = Path(subscription_root) if subscription_root is not None else root
    sizes = {}
    v2 = "data/v2"
    manifest, _ = read_counted(root, f"{v2}/manifest.json", sizes)
    day = manifest["anchor_date"]
    anchor = iso_day(day)
    require(expect_day is None or day == expect_day, "Manifest date differs from expected day")
    require(manifest["schema"] == 2 and manifest["window_days"] == 90, "Invalid manifest schema or window")
    require(re.fullmatch(re.escape(day) + r"-[0-9a-f]{8}", manifest["release_id"]), "Invalid release id")
    require(re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", manifest["generated_at"]), "Invalid generation time")
    require(manifest["index_shards"].keys() == WINDOWS.keys(), "Unexpected index ranges")
    canonical_day, canonical = archive_day(root)
    require(not canonical_day or canonical_day == day, "Manifest day differs from canonical archive")
    rows_by_day = defaultdict(dict)
    ids = set()
    latest = []
    counts = {}
    for name in WINDOWS:
        meta = manifest["index_shards"][name]
        path = f"{v2}/index/{name}.json"
        require(meta["path"] == path, f"{name}: invalid index path")
        index, raw = read_counted(root, path, sizes)
        require(meta["sha256"] == digest(raw), f"{name}: index sha256 differs")
        rows = index["papers"]
        require(index == dict(schema=2, range=name, anchor_date=day, papers=rows), f"{name}: invalid envelope")
        require(type(meta["count"]) is int and meta["count"] == len(rows), f"{name}: incorrect index count")
        counts[name] = len(rows)
        require(rows == sorted(rows, key=sort_key), f"{name}: incorrect index sort order")
        if name == "1d":
            latest = rows
        for row in rows:
            stale = (canonical.get(row.get("id"), {}).get("status") or {}).get("stale") is True
            expected = INDEX_TEXT | INDEX_BOOL | INDEX_LIST | INDEX_NUM
            if stale:
                expected.add("status_stale")
                require(row.get("status_stale") is True, f"{name}: missing stale status flag")
            require(row.keys() == expected, f"{name}: wrong index fields")
            require(all(isinstance(row[key], str) for key in INDEX_TEXT), f"{name}: invalid text")
            require(all(type(row[key]) is bool for key in INDEX_BOOL), f"{name}: invalid flag")
            require(all(isinstance(row[key], list) and all(isinstance(value, str) for value in row[key])
                        for key in INDEX_LIST), f"{name}: invalid subtags")
            require(type(row["score_total"]) in (int, float) and
                    (row["if_val"] is None or type(row["if_val"]) in (int, float)), f"{name}: invalid score or IF")
            pid, row_day = row["id"], row["briefing_date"]
            require(pid == row["pmid"] and re.fullmatch(r"0|[1-9][0-9]*", pid) and pid not in ids,
                    f"{name}: invalid, inconsistent or duplicate id {pid}")
            delta = (anchor - iso_day(row_day)).days
            require(0 <= delta < 90 and range_key(delta) == name, f"{name}: {pid} belongs in another index")
            require(pid in canonical and canonical[pid]["briefing_date"] == row_day,
                    f"{name}: {pid} does not match canonical date")
            category = map_to_six_directions(canonical[pid])
            require(row["category"] == category and row["category_label"] == CATEGORIES[category],
                    f"{pid}: incorrect direction or label")
            require(row["journal_full"] == (canonical[pid].get("journal_full") or ""),
                    f"{pid}: journal provenance differs")
            require(not row["study_type_en"] or i18n_language_matches("en", row["study_type_en"]),
                    f"{pid}: en.study_type is invalid")
            rows_by_day[row_day][pid] = row
            ids.add(pid)
    require(type(manifest["total_papers"]) is int and len(ids) == manifest["total_papers"],
            "Incorrect manifest total_papers")
    require(ids == canonical.keys(), "Index union differs from canonical archive")
    require(manifest["days"].keys() == rows_by_day.keys(), "Day manifest differs from index dates")

    first = {}
    paused = 0
    for shard_day, meta in manifest["days"].items():
        path = meta["path"]
        require(re.fullmatch(re.escape(f"{v2}/days/{shard_day}.") + r"[0-9a-f]{8}\.json", path),
                f"{shard_day}: invalid shard path")
        shard, raw = read_counted(root, path, sizes)
        require(path == f"{v2}/days/{shard_day}.{digest(raw)[:8]}.json", f"{path}: content hash differs")
        details = shard["details"]
        require(shard == dict(schema=2, date=shard_day, details=details), f"{path}: invalid envelope")
        require(details.keys() == rows_by_day[shard_day].keys() and type(meta["count"]) is int
                and meta["count"] == len(details), f"{path}: detail membership or count differs")
        for pid, detail in details.items():
            row, status = rows_by_day[shard_day][pid], detail["status"]
            require(detail.keys() == DETAIL_TEXT | {"status", "paused"} and detail["id"] == pid
                    and all(isinstance(detail[key], str) for key in DETAIL_TEXT), f"{pid}: wrong detail fields")
            require(status.keys() == STATUS_TEXT | {"impact_known"} and type(status["impact_known"]) is bool
                    and all(isinstance(status[key], str) for key in STATUS_TEXT), f"{pid}: wrong status fields")
            source_status = canonical[pid].get("status") or {}
            should_pause = status_pauses_interpretation(source_status)
            require(row["paused"] is detail["paused"] is should_pause and
                    row["status_kind"] == status["kind"] == (source_status.get("kind") or "unknown") and
                    row["status_note"] == status["note"] == (source_status.get("note") or "") and
                    status["impact_known"] is (source_status.get("impact_known") is True),
                    f"{pid}: publication status differs from canonical status")
            if should_pause:
                require(all(detail[key] == "" for key in DETAIL_SECTIONS),
                        f"{pid}: paused interpretation leaked")
                paused += 1
            if latest and pid == latest[0]["id"]:
                first = detail

    boot, _ = read_counted(root, f"{v2}/boot.json", sizes)
    require(boot["directions"] == DIRECTIONS, "Incorrect six directions")
    config_path = Path("config/journals_taxonomy.json")
    cfg = subscriptions.read_json((root if (root / config_path).is_file() else ROOT) / config_path)
    catalog = boot["journal_catalog"]
    require(catalog == journal_catalog_entries(cfg) and len(catalog) == 208
            and sum(j["pool"] == "official" for j in catalog) == 103
            and sum(j["pool"] == "extension" for j in catalog) == 105
            and all(j["abbr"] and j["nlm_id"] for j in catalog), "Incorrect journal catalog or pools")
    require(boot["manifest"] == manifest and boot["papers"] == latest and boot["first_detail"] == first,
            "Boot does not match manifest, 1d index or first detail")
    require(boot["briefing_date"] == day and all(boot[key] == manifest[key] for key in (
        "schema", "release_id", "generated_at",
    )), "Boot release or date differs")
    require(boot["funnel"]["final"] == len(latest), "Boot funnel differs")
    require("curated" not in boot["funnel"], "Boot funnel must not contain retired curated field")
    require("journal_meta" not in boot and "journal_ids" not in boot,
            "Boot must not contain retired journal_meta or journal_ids")
    html_path = root / "index.html"
    html = html_path.read_bytes().decode("utf-8") if html_path.exists() else ""
    embedded = BOOT_START in html or BOOT_END in html
    require(not require_html or embedded, "index.html is missing v2 boot markers")
    html_matches = embedded and stored_boot(html) == boot
    require(not require_html or html_matches, "Embedded HTML boot differs from boot.json")
    has_importmap = IMPORTMAP_START in html or IMPORTMAP_END in html
    needs_importmap = require_html and (has_importmap or "assets/app.js" in html)
    require(not needs_importmap or has_importmap, "index.html is missing v2 importmap markers")
    importmap_ok = has_importmap and importmap_matches(html, manifest["release_id"])
    require(not needs_importmap or importmap_ok, "Embedded HTML importmap differs from release_id")
    if needs_importmap:
        order_ok, order_err = importmap_order_ok(html)
        require(order_ok, order_err)
        require(assets_version_matches(html, manifest["release_id"]),
                "Embedded HTML app.css/app.js version differs from release_id")

    radar = subscriptions.load_v2(root, 7, feed_only=True)
    require(subscriptions.read_json(subscription_root / "api/v1/daily.json") == subscriptions.build_daily_api(radar),
            "Daily API differs from v2 canonical projection")
    actual_feed = ET.parse(subscription_root / "feed.xml").getroot()
    expected_feed = ET.fromstring(subscriptions.build_feed(radar))
    require(ET.tostring(actual_feed) == ET.tostring(expected_feed), "RSS differs from v2 canonical projection")
    require((subscription_root / "thoradar-skill/README.md").read_text(encoding="utf-8") ==
            subscriptions.build_skill_readme(), "Skill README differs from subscription URLs")
    require((subscription_root / "llms.txt").read_text(encoding="utf-8") ==
            agent_docs.build_llms_txt(subscriptions.SITE), "llms.txt differs from canonical agent guidance")
    require((subscription_root / "agent.md").read_text(encoding="utf-8") ==
            agent_docs.build_agent_md(subscriptions.SITE), "agent.md differs from canonical agent manual")
    require(subscriptions.read_json(subscription_root / "api/v1/recent-7d.json") ==
            agent_docs.build_recent_7d_api(root), "Recent 7d API differs from v2 canonical projection")

    # Verify existing weekly/monthly snapshots against latest canonical & status.json pause/stale rules.
    status_path = root / "data/status.json"
    status_overlay = subscriptions.read_json(status_path).get("papers", {}) if status_path.is_file() else {}
    for period_kind in ("weekly", "monthly"):
        period_path = subscription_root / f"api/v1/{period_kind}.json"
        if not period_path.is_file():
            continue
        period_doc = subscriptions.read_json(period_path)
        for paper in period_doc.get("papers") or []:
            if not isinstance(paper, dict):
                continue
            pid = str(paper.get("pmid") or "").strip()
            if not pid:
                continue
            auth_status = None
            if pid in canonical:
                auth_status = canonical[pid].get("status") or {}
            elif isinstance(status_overlay.get(pid), dict):
                auth_status = status_overlay[pid]
            if not isinstance(auth_status, dict) or not auth_status:
                continue
            if auth_status.get("stale") is True:
                require(paper.get("status_stale") is True,
                        f"{period_kind}.json {pid}: missing status_stale=true")
            if status_pauses_interpretation(auth_status):
                p_status = paper.get("status") if isinstance(paper.get("status"), dict) else {}
                pico = paper.get("pico") if isinstance(paper.get("pico"), dict) else {}
                require(paper.get("publish_state") == "degraded",
                        f"{period_kind}.json {pid}: paused paper must have publish_state=degraded")
                require(status_pauses_interpretation(p_status),
                        f"{period_kind}.json {pid}: paused paper has stale non-pausing status={p_status!r}")
                require(
                    not pico.get("p") and not pico.get("ic")
                    and not paper.get("results") and not paper.get("authors_conclusion"),
                    f"{period_kind}.json {pid}: paused interpretation leaked",
                )
                notice_pmid = str(auth_status.get("notice_pmid") or "").strip()
                if notice_pmid:
                    require(notice_pmid in str(paper.get("notice_url") or ""),
                            f"{period_kind}.json {pid}: missing notice_url for notice_pmid={notice_pmid}")

    return {"day": day, "total_papers": len(ids), "index_counts": counts, "days": len(manifest["days"]),
            "paused": paused, "html_boot": html_matches, "html_importmap": importmap_ok, "raw_gzip": sizes}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--expect-day")
    parser.add_argument("--subscription-root", type=Path)
    parser.add_argument("--require-html", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = verify(args.root, args.expect_day, subscription_root=args.subscription_root,
                        require_html=args.require_html)
    except (KeyError, TypeError, OSError, ValueError, ET.ParseError, RuntimeError) as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1
    sizes = result.pop("raw_gzip")
    days = [size for path, size in sizes.items() if "/days/" in path]
    print("PASS", json.dumps(result))
    for path, (raw, compressed) in sizes.items():
        if "/days/" not in path:
            print(f"{path} raw={raw} gzip={compressed}")
    print(f"day_shards raw={sum(raw for raw, _ in days)} gzip={sum(zipped for _, zipped in days)}")
    print(f"v2_total raw={sum(raw for raw, _ in sizes.values())} gzip={sum(zipped for _, zipped in sizes.values())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
