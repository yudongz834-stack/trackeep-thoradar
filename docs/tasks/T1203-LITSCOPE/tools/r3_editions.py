"""Audit the existing editions; --apply updates only their public projections."""
from collections import Counter
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import thoradar_engine as eng
import subscribe_build as api


def main(apply):
    store = eng.PaperI18nStore(ROOT / "data/paper_i18n.json")
    cold, _, _ = eng.radar_window(eng.read_daily_archives(ROOT / "data/archive", strict=True), 90)
    db = eng.load_status_db(strict=True)
    effective = {p["pmid"]: p for p in eng.apply_status_overlay(cold, db)}
    pending = {p["pmid"] for p, _ in eng.missing_historical_translations(cold, store, db)}
    states = Counter((p.get("status") or {}).get("kind") for p in effective.values())
    print("cold", len(cold), "pending", len(pending), "effective status", states)
    unsafe = set()
    for path in [ROOT / "index.html", ROOT / "data/radar_latest.json", *sorted((ROOT / "api/v1").glob("*.json"))]:
        raw = path.read_bytes()
        html = path.suffix == ".html"
        block = re.search(rb"const SITE_DATA\s*=\s*(\{[^\r\n]+\});", raw) if html else None
        edition = json.loads(block[1] if html else raw)
        subscription = path.parent.name == "v1"
        rows, changed, sections = [], 0, 0
        for p in edition["papers"]:
            effective_status = effective[p["pmid"]].get("status") or {}
            # These dated editions already agree with the current pause state.
            # Stop if that assumption changes; the ordinary rebuild applies live overlays.
            assert eng.status_pauses_interpretation(p.get("status") or {}) == eng.status_pauses_interpretation(effective_status)
            revised = eng.project_public_sections(p)
            if p != revised:
                sections += 1
                unsafe.add(p["pmid"])
            if subscription:
                revised, = api._public([revised])
            assert all(p.get(k) == revised.get(k) for k in eng.I18N_ENGLISH_FIELDS)
            rows.append(revised)
            changed += revised != p
        print(path.name, "papers", len(rows), "changed", changed, "section rows", sections)
        if not changed:
            continue
        if not apply:
            raise AssertionError(f"{path.name} needs public projection")
        edition["papers"] = rows
        if html:
            value = json.dumps(edition, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").encode()
            path.write_bytes(raw[:block.start(1)] + value + raw[block.end(1):])
        else:
            eng.atomic_write_text(path, json.dumps(edition, ensure_ascii=False, indent=1 if subscription else None))
    if unsafe:
        print("affected PMID", sorted(unsafe), "pending translation", sorted(unsafe & pending),
              "complete or paused", sorted(unsafe - pending))


if __name__ == "__main__":
    main(sys.argv[1:] == ["--apply"])
