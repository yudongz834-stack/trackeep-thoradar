"""Read-only pre-release reconciliation of the daily publications and RSS."""
import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))

from thoradar_engine import (
    DATA_END, DATA_START, PaperI18nError, read_daily_archives, same_day_union,
    strict_pmid_index,
)
from tools.subscribe_build import build_feed

ARCHIVE = "data/archive"
HOME = "index.html"
RADAR = "data/radar_latest.json"
API = "api/v1/daily.json"
FEED = "feed.xml"
PASS = "【发布跨面对账通过】"
FAIL = "【发布跨面对账拒绝】"


def iso_day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("expected=YYYY-MM-DD actual=invalid_date")
    return value


def require_value(field, expected, actual):
    if type(actual) is not type(expected) or actual != expected:
        raise ValueError(f"field={field} expected={expected} actual={actual!r}")


def dated_indices(rows):
    """Validate mixed-date rows, including PMID uniqueness across date groups."""
    if not isinstance(rows, list):
        raise ValueError("expected=papers_list actual=invalid_shape")
    grouped = defaultdict(list)
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("expected=paper_object actual=invalid_shape")
        grouped[iso_day(row.get("briefing_date"))].append(row)
    indices = {}
    seen = set()
    for day, group in grouped.items():
        ids = set(strict_pmid_index(group, day))
        duplicates = ids & seen
        if duplicates:
            raise ValueError(f"expected=unique_pmid actual=duplicate sample_pmids={min(duplicates)}")
        seen.update(ids)
        indices[day] = ids
    return indices


def archive_day(root):
    records = read_daily_archives(root / ARCHIVE, strict=True)
    latest = ""
    for name, record in records.items():
        try:
            dates = dated_indices(record["papers"])
        except ValueError as exc:
            raise ValueError(f"file={name} {exc}") from exc
        latest = max(latest, max(dates, default=""))
    if not latest:
        raise ValueError("expected=nonempty_publication_day actual=0")
    for name in (f"{latest}.json", f"{latest}-mesh.json"):
        if name in records:
            require_value(f"{name}.briefing_date", latest, records[name].get("briefing_date"))
            strict_pmid_index(records[name]["papers"], latest)
    return latest, set(same_day_union(records, latest))


class SiteDataParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inline_js = False
        self.blocks = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            attrs = dict(attrs)
            self.inline_js = ("src" not in attrs and attrs.get("type", "") in
                              ("", "text/javascript", "application/javascript", "module"))

    def handle_endtag(self, tag):
        if tag == "script":
            self.inline_js = False

    def handle_data(self, data):
        if self.inline_js and DATA_START in data:
            self.blocks.append(data)


def site_data(html):
    for marker in (DATA_START, DATA_END):
        require_value(marker, 1, html.count(marker))
    parser = SiteDataParser()
    parser.feed(html)
    parser.close()
    require_value("inline_SITE_DATA_script", 1, len(parser.blocks))
    before, _, after = parser.blocks[0].partition(DATA_START)
    assignment, end, _ = after.partition(DATA_END)
    match = re.fullmatch(r"\s*const\s+SITE_DATA\s*=\s*(\{.*\})\s*;\s*", assignment, re.S)
    if before.strip() or not end or not match:
        raise ValueError("expected=SITE_DATA_assignment actual=invalid_injection_block")
    return json.loads(match[1])


def markdown_ids(text, day):
    lines = text.splitlines()
    require_value("heading", f"# 胸科雷达 · 每日文献（{day}）", lines[0] if lines else "")
    rows = []
    fence = None
    for line in lines[1:]:
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = None
            continue
        if marker:
            fence = marker[1]
            continue
        if not re.match(r"^##(?:\s|$)", line):
            continue
        match = re.fullmatch(r"##\s+[0-9]+\.\s+\[.+\]\(https?://pubmed\.ncbi\.nlm\.nih\.gov/([0-9]+)/?\)\s*", line)
        if not match or len(re.findall(r"\]\(https?://pubmed\.ncbi\.nlm\.nih\.gov/", line)) != 1:
            raise ValueError("expected=PubMed_article_heading actual=invalid_heading")
        rows.append({"pmid": match[1], "briefing_date": day})
    return set(strict_pmid_index(rows, day))


def reconcile(day, archive, surfaces):
    comparisons = [(name, archive, ids, ARCHIVE) for name, ids in surfaces.items()]
    # Show both directions when the archive and all four projections disagree.
    # A single snapshot cannot tell which side was replaced.
    consensus = next(iter(surfaces.values()))
    if consensus != archive and all(ids == consensus for ids in surfaces.values()):
        comparisons.append((ARCHIVE, consensus, archive, "home+radar+api+md"))
    ok = True
    for surface, reference, actual, source in comparisons:
        if actual == reference:
            continue
        missing = sorted(reference - actual)
        extra = sorted(actual - reference)
        print(f"{FAIL}date={day} surface={surface} expected={len(reference)} actual={len(actual)} "
              f"missing={len(missing)} extra={len(extra)} sample_pmids={','.join(missing[:8])} "
              f"extra_sample_pmids={','.join(extra[:8])} reference={source}")
        ok = False
    return ok


def feed_count(path, radar):
    expected = ET.fromstring(build_feed(radar))
    actual = ET.parse(path).getroot()
    expected_items = expected.findall("./channel/item")
    actual_items = actual.findall("./channel/item")
    # Ignore layout whitespace between tags, preserve exact field text and child order.
    for tree in (expected, actual):
        for node in tree.iter():
            if len(node) and not (node.text or "").strip():
                node.text = None
            if not (node.tail or "").strip():
                node.tail = None
    if ET.tostring(actual) != ET.tostring(expected):
        difference = next((i for i, (a, b) in enumerate(zip(actual_items, expected_items), 1)
                           if ET.tostring(a) != ET.tostring(b)), None)
        if difference is None and len(expected_items) != len(actual_items):
            difference = min(len(expected_items), len(actual_items)) + 1
        raise ValueError(f"first_difference={difference or 'channel'} "
                         f"expected_items={len(expected_items)} actual_items={len(actual_items)}")
    return len(actual_items)


def verify(root, expect_day=None):
    root = Path(root)
    day, surface = "unknown", ARCHIVE
    try:
        day, archive = archive_day(root)
        if expect_day is not None:
            require_value("expect_day", expect_day, day)

        surface = HOME
        home = site_data((root / HOME).read_text(encoding="utf-8"))
        require_value("briefing_date", day, home.get("briefing_date"))
        home_ids = set(strict_pmid_index(home["papers"], day))
        require_value("funnel.final", len(home_ids), home["funnel"]["final"])

        surface = RADAR
        radar = json.loads((root / RADAR).read_text(encoding="utf-8"))
        require_value("anchor_date", day, radar["anchor_date"])
        by_day = dated_indices(radar["papers"])
        require_value("count", len(radar["papers"]), radar["count"])
        if any(row_day > day for row_day in by_day):
            raise ValueError(f"field=briefing_date expected=<={day} actual={max(by_day)}")
        if "window_days" in radar:
            days = radar["window_days"]
            if type(days) is not int or days < 1:
                raise ValueError("field=window_days expected=positive_integer actual=invalid")
            if by_day and (date.fromisoformat(day) - date.fromisoformat(min(by_day))).days >= days:
                raise ValueError(f"field=briefing_date expected=within_{days}_days actual={min(by_day)}")
        today = by_day.get(day, set())

        surface = API
        api = json.loads((root / API).read_text(encoding="utf-8"))
        require_value("date", day, api["date"])
        api_ids = set(strict_pmid_index(api["papers"], day))
        require_value("count", len(api_ids), api["count"])

        surface = f"data/daily_briefing_{day}.md"
        md_ids = markdown_ids((root / surface).read_text(encoding="utf-8"), day)
        if not reconcile(day, archive, {HOME: home_ids, RADAR: today, API: api_ids, surface: md_ids}):
            return 1

        surface = FEED
        rss = feed_count(root / FEED, radar)
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError, PaperI18nError) as exc:
        detail = str(exc)
        if "expected=" not in detail and "expected_items=" not in detail:
            detail = f"expected=valid_surface actual={type(exc).__name__} detail={detail}"
        print(f"{FAIL}date={day} surface={surface} {detail}")
        return 1
    print(f"{PASS}date={day} archive={len(archive)} home={len(home_ids)} radar_today={len(today)} "
          f"api={len(api_ids)} md={len(md_ids)} rss={rss}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--expect-day", type=iso_day, metavar="YYYY-MM-DD")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code
    return verify(args.root, args.expect_day)


if __name__ == "__main__":
    raise SystemExit(main())
