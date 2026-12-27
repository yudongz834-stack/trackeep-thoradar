"""Project canonical archive rows into the frozen v2 static contract."""

import hashlib
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

from engine.i18n import source_is_english
from engine.oncology import (
    CATEGORIES, DIRECTIONS, deduplicate_guidelines, is_official_thoracic_oncology, map_to_six_directions,
)


BOOT_START = "<!--THORADAR_BOOT_START-->"
BOOT_END = "<!--THORADAR_BOOT_END-->"
IMPORTMAP_START = "<!--THORADAR_IMPORTMAP_START-->"
IMPORTMAP_END = "<!--THORADAR_IMPORTMAP_END-->"
IMPORTMAP_MODULES = (
    "./assets/catalog.js",
    "./assets/i18n.js",
    "./assets/personal.js",
    "./assets/radar.js",
    "./assets/reader.js",
)
WINDOWS = {"1d": 1, "7d": 7, "30d": 30, "90d": 90}
SECTION_FIELDS = {
    "pico_p": "pico_p", "pico_ic": "pico_ic",
    "results": "results", "conclusion": "authors_conclusion",
}
DETAIL_SECTIONS = tuple(f"{key}_{lang}" for lang in ("zh", "en") for key in SECTION_FIELDS)


def json_text(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(content):
    if isinstance(content, str):
        content = content.encode("utf-8")
    return hashlib.sha256(content).hexdigest()


def range_key(delta):
    if delta < 0:
        raise ValueError(f"Invalid window delta: {delta}")
    return next(name for name, days in WINDOWS.items() if delta < days)


def sort_key(row):
    return -date.fromisoformat(row["briefing_date"]).toordinal(), -row["score_total"], row["id"]


def text(value):
    return value if isinstance(value, str) else ""


def project(paper, bilingual, paused):
    """One title/label per language, with long text confined to the detail."""
    zh, en = bilingual["zh"], bilingual["en"]
    source = paper.get("status") or {}
    status = {key: text(source.get(key)) for key in ("kind", "note", "notice_pmid", "notice_ref")}
    status["kind"] = status["kind"] or "unknown"
    status["impact_known"] = source.get("impact_known") is True
    pid = str(int(paper["pmid"]))
    row = {
        key: text(paper.get(key)) for key in (
            "briefing_date", "pub_date", "journal_abbr", "journal_full", "jcat",
            "tier", "tier_scheme", "score_source", "nct_id",
        )
    }
    category = map_to_six_directions(paper)
    row.update(
        category=category, category_label=CATEGORIES[category],
        id=pid, pmid=pid, title_en=text(paper.get("title_en")), title_zh=text(zh.get("title")),
        zone_zh=text(zh.get("zone")), zone_en=text(en.get("zone")),
        jsub_zh=zh.get("jsub", []), jsub_en=en.get("jsub", []),
        if_val=paper.get("if_val"), score_total=paper.get("score_total") or 0,
        study_type_zh=text(zh.get("study_type")), study_type_en=text(en.get("study_type")),
        warned=bool(paper.get("warned")),
        paused=paused, status_kind=status["kind"], status_note=status["note"],
        status_note_en=text(en.get("status_note")),
    )
    if source.get("stale") is True:
        row["status_stale"] = True
    detail = {key: text(paper.get(key)) for key in (
        "abstract_en", "authors", "affiliation_highlight", "doi", "url", "trial_url", "notice_url",
    )}
    if status["notice_pmid"]:
        detail["notice_url"] = f"https://pubmed.ncbi.nlm.nih.gov/{status['notice_pmid']}/"
    detail.update(id=pid, abstract_zh=text(zh.get("abstract")), status=status, paused=paused)
    for lang, fields in bilingual.items():
        for public, source_key in SECTION_FIELDS.items():
            detail[f"{public}_{lang}"] = "" if paused else text(fields.get(source_key))
    return row, detail


def inject_boot(html, boot):
    """Return None for the pre-v2 shell or the shell already carrying this boot."""
    if BOOT_START not in html and BOOT_END not in html:
        return None
    if html.count(BOOT_START) != 1 or html.count(BOOT_END) != 1:
        raise ValueError("Expected exactly one Thoradar boot marker pair")
    before, rest = html.split(BOOT_START)
    if BOOT_END not in rest:
        raise ValueError("Thoradar boot markers are reversed")
    _, after = rest.split(BOOT_END)
    payload = json_text(boot).replace("<", r"\u003c")
    block = f'\n<script id="thoradar-boot" type="application/json">{payload}</script>\n'
    updated = f"{before}{BOOT_START}{block}{BOOT_END}{after}"
    rel = boot.get("release_id") if isinstance(boot, dict) else ""
    if isinstance(rel, str) and rel:
        updated = re.sub(r'href="\./assets/app\.css(?:\?v=[^"]*)?"', f'href="./assets/app.css?v={rel}"', updated)
        updated = re.sub(r'src="\./assets/app\.js(?:\?v=[^"]*)?"', f'src="./assets/app.js?v={rel}"', updated)
        if IMPORTMAP_START in updated or IMPORTMAP_END in updated:
            if updated.count(IMPORTMAP_START) != 1 or updated.count(IMPORTMAP_END) != 1:
                raise ValueError("Expected exactly one Thoradar importmap marker pair")
            im_before, im_rest = updated.split(IMPORTMAP_START)
            if IMPORTMAP_END not in im_rest:
                raise ValueError("Thoradar importmap markers are reversed")
            _, im_after = im_rest.split(IMPORTMAP_END)
            imports = {module: f"{module}?v={rel}" for module in IMPORTMAP_MODULES}
            im_payload = json_text({"imports": imports}).replace("<", r"\u003c")
            im_block = f'\n<script type="importmap">{im_payload}</script>\n'
            updated = f"{im_before}{IMPORTMAP_START}{im_block}{IMPORTMAP_END}{im_after}"
    return updated if updated != html else None


def stored_boot(html):
    if html.count(BOOT_START) != 1 or html.count(BOOT_END) != 1:
        raise ValueError("Expected exactly one Thoradar boot marker pair")
    block = html.partition(BOOT_START)[2].partition(BOOT_END)[0]
    match = re.fullmatch(r'\s*<script id="thoradar-boot" type="application/json">(.*?)</script>\s*',
                         block, re.S)
    if not match:
        raise ValueError("Invalid Thoradar boot script")
    return json.loads(match[1])


def timestamp(value, anchor):
    """Old archives carry no build timestamp. Use their status date when available."""
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", value):
        return value
    return f"{anchor} 00:00"


def official_publications(papers):
    """Select once across the whole window before splitting into individual days.

    A record without an English title and abstract (a letter, an editorial) has nothing to
    translate or interpret. It never reaches readers, even when an older archive still holds it.
    The release verifier recomputes the same set, so the two filters must stay identical."""
    eligible = (p for p in papers if is_official_thoracic_oncology(p) and source_is_english(p))
    return deduplicate_guidelines(eligible)


def _frontend_asset_hashes(html_path):
    """Hash live frontend JS/CSS files so editing assets always bumps release_id and ?v= URLs."""
    if not html_path:
        return {}
    base = Path(html_path).parent
    rel_paths = ("assets/app.css", "assets/app.js", *(m.lstrip("./") for m in IMPORTMAP_MODULES))
    hashes = {}
    for rel in rel_paths:
        target = base / rel
        if target.is_file():
            hashes[rel] = digest(target.read_bytes())[:16]
    return hashes


def build(data_dir, html_path, papers, anchor, generated_at, funnel,
          prepare, pauses, write, *, journal_catalog):
    """Build every candidate before publishing, and retain existing immutable bytes."""
    folders = defaultdict(dict)
    buckets = {name: [] for name in WINDOWS}
    ids = set()
    today = date.fromisoformat(anchor)
    cache_hits = 0
    for paper in official_publications(papers):
        bilingual, missing = prepare(paper)
        cache_hits += not missing
        row, detail = project(paper, bilingual, pauses(paper.get("status") or {}))
        if row["id"] in ids:
            raise ValueError(f"Duplicate publication id {row['id']}")
        ids.add(row["id"])
        day = row["briefing_date"]
        buckets[range_key((today - date.fromisoformat(day)).days)].append(row)
        folders[day][row["id"]] = detail

    output = {}
    indices = {}
    for name, rows in buckets.items():
        rows.sort(key=sort_key)
        path = f"data/v2/index/{name}.json"
        content = json_text(dict(schema=2, range=name, anchor_date=anchor, papers=rows))
        indices[name] = dict(path=path, count=len(rows), sha256=digest(content))
        output[path] = content
    days = {}
    for day, details in sorted(folders.items()):
        content = json_text(dict(schema=2, date=day, details=dict(sorted(details.items()))))
        path = f"data/v2/days/{day}.{digest(content)[:8]}.json"
        days[day] = dict(path=path, count=len(details))
        output[path] = content
    rows = buckets["1d"]
    funnel = {k: v for k, v in funnel.items() if k != "curated"}
    funnel["final"] = len(rows)
    asset_hashes = _frontend_asset_hashes(html_path)
    identity_parts = [indices, days, generated_at, funnel, DIRECTIONS, journal_catalog]
    if asset_hashes:
        identity_parts.append(asset_hashes)
    identity = json_text(identity_parts)
    release = f"{anchor}-{digest(identity)[:8]}"
    manifest = dict(schema=2, release_id=release, anchor_date=anchor, generated_at=generated_at,
                    window_days=90, total_papers=len(ids), index_shards=indices, days=days)
    boot = dict(schema=2, release_id=release, generated_at=generated_at, briefing_date=anchor,
                funnel=funnel, directions=DIRECTIONS, journal_catalog=journal_catalog,
                manifest=manifest, papers=rows,
                first_detail=folders[anchor][rows[0]["id"]] if rows else {})
    html = html_path.read_bytes().decode("utf-8") if html_path and html_path.exists() else ""
    updated = inject_boot(html, boot)
    output["data/v2/boot.json"] = json_text(boot)
    output["data/v2/manifest.json"] = json_text(manifest)
    root = data_dir / "v2"
    paths = {root / Path(path).relative_to("data/v2"): content for path, content in output.items()}
    changed = {}
    for path, content in paths.items():
        if path.exists():
            if path.read_bytes() == content.encode("utf-8"):
                continue
            if path.parent.name == "days":
                raise ValueError(f"Immutable shard hash collision: {path.name}")
        changed[path] = content
    for path, content in changed.items():
        write(path, content)
    if updated is not None:
        write(html_path, updated)
    return manifest, cache_hits
