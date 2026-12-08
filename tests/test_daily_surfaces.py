"""Offline release-gate regressions, with the two incident PMID lists pinned."""
import json
import shutil
import socket
import subprocess
import sys
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import verify_daily_surfaces as gate
from tools.subscribe_build import build_feed

DAY = "2026-12-08"
DAILY = f"data/archive/{DAY}.json"
MESH = f"data/archive/{DAY}-mesh.json"
MD = f"data/daily_briefing_{DAY}.md"
HOME, RADAR, API, RSS = "index.html", "data/radar_latest.json", "api/v1/daily.json", "feed.xml"
SURFACES = (DAILY, HOME, RADAR, API, MD)
# In their original order, from the two data/archive/2026-12-08.json blobs.
# Keep the regression runnable offline in a shallow checkout after the site rolls forward.
RESTORED = """
43139048 43143305 43132438 43141762 43126165 43126959 43139028 43130438 43139027 43132433
43148127 43139267 43144258 43142641 43147569 43126176 43149339 43144270 43139330 43130582
43143174 43132266 43140804 43126513 43139272 43139269 43139033 43139271 43131701 43141279
43140459 43139268 43144675 43132945 43147725 43127616 43142850 43141900 43140393 43131935
43140991 43141303 43148743 43126512 43139160 43134443 43128946 43135217 43141229 43141221
43141260 43142518 42722557 43138974 43138973 43135280 43128418 43141244 43121095 43129532
43131700 43135089 43126907 43135926 43137794 43128701 43129995 43131936 42692875 43123494
43131763 43142632 43129046 43140157 43141270 43140033 43129327 43140405 43132201 43141228
43145343 43147331 43132470 43123595 43126511 43127587 43138780 43140101 43141214 43144342
43141454 43129287 43142961 43138759 43141236 43141223 43138337 43126509 43126508 43132376
43134979 43129160 43128627 43129042 43128600 43128915 43140954 43140883 43140474 43126507
43134554 43128677 43147834 43139114 43125900 43128986 43140104 43135508 43131798 43145389
43148009 43147720 43127619 43135355 43135937 43135474 43146115 43140911 43147334 43148742
43140689 43126978 43128695 43131797 43128557 43139211 43133368 43148741 43147694 43133378
43123905 43126101 43140590 43146793 43135709 43128485 43129725 43140131 43147590 43141252
43128166 43125696 43135291 43140560 43145073 43134603 43129374 43127459 43135532 43128744
43128426 43143090 43141311 43141218 43140889 43145348 43148844 43144742 43132290 43126426
43140610 43137856 43148829 43139026 43145412 43142962 43135925 43135421 43128531 43114253
43140909 43139291 43141881 43140963 43129032 43128746 43128408 43128848 43139768 43143091
43140915 43133396 43126238 43141099 43135502 43144759 43140734 43142751 43147041 43140989
43127656 43139958 43140785 43141275 43140961 43140903 43140897 43140092 43126263 43135199
43128686 43128455 43141239 43141226 43128718 43128732
""".split()
SECOND = """
43148127 43147569 43149339 43132266 43143174 43126513 43141279 43147725 43148743 43126512
43134443 43142518 43141260 43141244 43135926 43129995 43131936 43147331 43140101 43141454
43128627 43140474 43128677 43147834 43139114 43148009 43147720 43146115 43147334 43148742
43140689 43148741 43147694 43147590 43140560 43141252 43135532 43148844 43140610 43148829
43140909 43133396 43128408 43135502 43140734 43140897 43140092 43147041
""".split()


def paper(pmid, day=DAY):
    return {"pmid": pmid, "briefing_date": day, "title_zh": f"文献 {pmid}",
            "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"}


def home_html(payload):
    return (f"<script>\n{gate.DATA_START}\n    const SITE_DATA = {json.dumps(payload)};\n"
            f"    {gate.DATA_END}\n</script>")


def save(root, path, value):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")


def surfaces(root, ids, history=()):
    rows = [paper(pmid) for pmid in ids]
    full_window = [*history, *rows]
    radar = {"anchor_date": DAY, "window_days": 90, "count": len(full_window), "papers": full_window}
    funnel = {"final": len(rows)}
    save(root, DAILY, {"briefing_date": DAY, "funnel": funnel, "papers": rows})
    save(root, HOME, home_html({"briefing_date": DAY, "funnel": funnel, "papers": rows}))
    save(root, RADAR, radar)
    save(root, API, {"date": DAY, "count": len(rows), "papers": rows})
    headings = [f"## {i}. [{p['title_zh']}]({p['url']})" for i, p in enumerate(rows, 1)]
    save(root, MD, "\n".join([f"# 胸科雷达 · 每日文献（{DAY}）", "", *headings]))
    save(root, RSS, build_feed(radar))


@contextmanager
def backed_up(path, tmp):
    backup = tmp / "original"
    shutil.copyfile(path, backup)
    try:
        yield
    finally:
        shutil.copyfile(backup, path)


def passed(root, capsys, count, rss):
    assert gate.main(["--root", str(root), "--expect-day", DAY]) == 0
    assert capsys.readouterr().out.strip() == (
        f"【发布跨面对账通过】date={DAY} archive={count} home={count} radar_today={count} "
        f"api={count} md={count} rss={rss}")


def test_incident_replay_and_read_only(tmp_path, capsys, monkeypatch):
    def offline(*args, **kwargs):
        pytest.fail("the release gate attempted network access")

    monkeypatch.setattr(socket.socket, "connect", offline)
    old_day = "2026-12-07"
    history = [paper("1", old_day), paper("2", old_day)]
    save(tmp_path, f"data/archive/{old_day}.json", {"briefing_date": old_day, "papers": history})
    for ids in (RESTORED, SECOND):
        surfaces(tmp_path, ids, history)
        # A fully consistent 48-item release passes the static gate; old membership
        # is protected separately by the engine's same-day write guard.
        def snapshot():
            return {p.relative_to(tmp_path): (p.stat().st_mtime_ns, p.read_bytes())
                    for p in tmp_path.rglob("*") if p.is_file()}
        before = snapshot()
        passed(tmp_path, capsys, len(ids), 50)
        assert snapshot() == before


@pytest.mark.parametrize("path", SURFACES)
@pytest.mark.parametrize("same_size", [False, True], ids=["216-to-48", "equal-count"])
def test_one_surface_drift(tmp_path, capsys, path, same_size):
    candidate, changed = tmp_path / "candidate", tmp_path / "changed"
    actual = ["99999999", *RESTORED[1:]] if same_size else SECOND
    surfaces(candidate, RESTORED)
    surfaces(changed, actual)
    with backed_up(candidate / path, tmp_path):
        shutil.copyfile(changed / path, candidate / path)
        assert gate.verify(candidate) == 1
        name = "data/archive" if path == DAILY else path
        output, = [line for line in capsys.readouterr().out.splitlines() if f"surface={name} " in line]
        missing = sorted(set(RESTORED) - set(actual))
        assert f"expected=216 actual={len(actual)} missing={len(missing)} extra={int(same_size)} " in output
        assert f"sample_pmids={','.join(missing[:8])} " in output
    passed(candidate, capsys, 216, 50)


def test_short_feed_spans_dates_and_window(tmp_path, capsys):
    def earlier(n):
        return (date.fromisoformat(DAY) - timedelta(days=n)).isoformat()

    old = [paper("6", earlier(7)), paper("5", earlier(6)), paper("4", earlier(1))]
    surfaces(tmp_path, ["9", "8"], old)
    for row in [*old, paper("7", earlier(90))]:
        d = row["briefing_date"]
        save(tmp_path, f"data/archive/{d}.json", {"briefing_date": d, "papers": [row]})
    save(tmp_path, "data/archive/2026-12-09.json", {"briefing_date": "2026-12-09", "papers": []})
    links = ET.parse(tmp_path / RSS).findall("./channel/item/link")
    assert [link.text for link in links] == [paper(i)["url"] for i in ("9", "8", "4", "5")]
    passed(tmp_path, capsys, 2, 4)


def test_regular_mesh_and_legacy_row_day(tmp_path, capsys):
    surfaces(tmp_path, ["1", "2", "3"])
    save(tmp_path, DAILY, {"briefing_date": DAY, "papers": [paper("1")]})
    save(tmp_path, MESH, {"briefing_date": DAY, "papers": [paper("1"), paper("2")]})
    save(tmp_path, "data/archive/2026-12-07-home.json",
         {"briefing_date": "2026-12-07", "papers": [paper("3")]})
    passed(tmp_path, capsys, 3, 3)
    save(tmp_path, MESH, {"briefing_date": DAY, "papers": [paper("1"), paper("2"), paper("3")]})
    save(tmp_path, DAILY, {"briefing_date": DAY, "papers": []})
    passed(tmp_path, capsys, 3, 3)


@pytest.mark.parametrize("field", ["title", "link", "description", "pubDate", "category", "order", "count"])
def test_feed_drift(tmp_path, capsys, field):
    surfaces(tmp_path, RESTORED)
    path = tmp_path / RSS
    with backed_up(path, tmp_path):
        doc = ET.parse(path)
        channel = doc.find("channel")
        first, second = channel.findall("item")[:2]
        if field == "order":
            channel.remove(first)
            channel.insert(list(channel).index(second) + 1, first)
        elif field == "count":
            channel.remove(first)
        else:
            first.find(field).text = "changed"
        doc.write(path, encoding="utf-8")
        assert gate.verify(tmp_path) == 1
        assert (f"surface=feed.xml first_difference=1 expected_items=50 "
                f"actual_items={49 if field == 'count' else 50}") in capsys.readouterr().out
    passed(tmp_path, capsys, 216, 50)


@pytest.mark.parametrize("path", SURFACES)
@pytest.mark.parametrize("issue", ["empty", "duplicate", "invalid-pmid", "wrong-date"])
def test_bad_day_or_member(tmp_path, capsys, path, issue):
    surfaces(tmp_path, ["1", "2"])
    target = tmp_path / path
    text = target.read_text(encoding="utf-8")
    with backed_up(target, tmp_path):
        if path == MD:
            if issue == "duplicate":
                text = text.replace("/2/", "/1/")
            elif issue == "invalid-pmid":
                text = text.replace("/2/", "/xyz/")
            elif issue == "empty":
                text = text.splitlines()[0]
            else:
                text = text.replace(DAY, "2026-12-07")
        else:
            data = gate.site_data(text) if path == HOME else json.loads(text)
            if issue == "empty":
                data["papers"] = []
            elif issue == "wrong-date":
                data["papers"][0]["briefing_date"] = "2026-12-07" if path == DAILY else "2026-12-09"
            else:
                data["papers"][0]["pmid"] = "2" if issue == "duplicate" else ""
            text = home_html(data) if path == HOME else json.dumps(data)
        target.write_text(text, encoding="utf-8")
        assert gate.verify(tmp_path) == 1
        assert f"surface={'data/archive' if path == DAILY else path} " in capsys.readouterr().out


@pytest.mark.parametrize(("path", "key", "value"), [
    (RADAR, "count", 1), (API, "count", 2.0), (HOME, "final", 1),
    (RADAR, "anchor_date", ""), (API, "date", "2026-12-07"), (HOME, "briefing_date", ""),
    (DAILY, "briefing_date", "2026-12-07"),
])
def test_bad_metadata(tmp_path, capsys, path, key, value):
    surfaces(tmp_path, ["1", "2"])
    text = (tmp_path / path).read_text(encoding="utf-8")
    obj = gate.site_data(text) if path == HOME else json.loads(text)
    (obj["funnel"] if key == "final" else obj)[key] = value
    save(tmp_path, path, home_html(obj) if path == HOME else obj)
    assert gate.verify(tmp_path) == 1
    assert f"surface={'data/archive' if path == DAILY else path} " in capsys.readouterr().out


@pytest.mark.parametrize("damage", ["missing-end", "duplicate", "outside-script", "not-json", "wrong-name"])
def test_broken_injection(tmp_path, capsys, damage):
    surfaces(tmp_path, ["1"])
    text = (tmp_path / HOME).read_text(encoding="utf-8")
    replacements = {"missing-end": (gate.DATA_END, ""), "duplicate": ("</script>", "</script>" + text),
                    "outside-script": ("<script>", "<pre>"), "not-json": (" = {", " = {!"),
                    "wrong-name": ("const SITE_DATA", "const OTHER")}
    save(tmp_path, HOME, text.replace(*replacements[damage]))
    assert gate.verify(tmp_path) == 1
    assert "surface=index.html " in capsys.readouterr().out


def test_cross_date_duplicate_and_full_window_count(tmp_path, capsys):
    for pmid in ("1", "3"):
        surfaces(tmp_path, ["1", "2"], [paper(pmid, "2026-12-07")])
        if pmid == "3":
            data = json.loads((tmp_path / RADAR).read_bytes())
            data["count"] = 2
            save(tmp_path, RADAR, data)
        assert gate.verify(tmp_path) == 1
        assert "surface=data/radar_latest.json " in capsys.readouterr().out


def test_body_link_cannot_supply_a_missing_heading(tmp_path, capsys):
    surfaces(tmp_path, ["1", "2"])
    md = (tmp_path / MD).read_text(encoding="utf-8").replace("## 2. ", "See also ")
    save(tmp_path, MD, md + "\n~~~md\n## 2. [example](https://pubmed.ncbi.nlm.nih.gov/2/)\n~~~")
    assert gate.verify(tmp_path) == 1
    assert "missing=1 extra=0 sample_pmids=2 " in capsys.readouterr().out


def test_four_stale_projections(tmp_path, capsys):
    candidate, restored = tmp_path / "candidate", tmp_path / "restored"
    surfaces(candidate, SECOND)
    surfaces(restored, RESTORED)
    shutil.copyfile(restored / DAILY, candidate / DAILY)
    assert gate.verify(candidate) == 1
    output = capsys.readouterr().out
    for name in (HOME, RADAR, API, MD):
        assert f"surface={name} expected=216 actual=48 missing=168 extra=0 " in output


def test_two_pubmed_links_in_one_heading(tmp_path, capsys):
    surfaces(tmp_path, ["1"])
    md = (tmp_path / MD).read_text(encoding="utf-8").replace(
        "## 1. ", "## 1. [extra](https://pubmed.ncbi.nlm.nih.gov/2/) ")
    save(tmp_path, MD, md)
    assert gate.verify(tmp_path) == 1
    assert f"surface={MD} " in capsys.readouterr().out


@pytest.mark.parametrize("value", ["", "20261208", "2026-02-30", "2026-09-09"])
def test_invalid_window_row_date(tmp_path, capsys, value):
    surfaces(tmp_path, ["1"])
    radar = json.loads((tmp_path / RADAR).read_bytes())
    radar["papers"].append(paper("2", value))
    radar["count"] = 2
    save(tmp_path, RADAR, radar)
    assert gate.verify(tmp_path) == 1
    assert "surface=data/radar_latest.json " in capsys.readouterr().out


@pytest.mark.parametrize("path", [*SURFACES, RSS])
def test_file_missing_or_malformed(tmp_path, capsys, path):
    surfaces(tmp_path, ["1"])
    (tmp_path / path).unlink()
    for missing in (True, False):
        if not missing:
            save(tmp_path, path, "{")
        assert gate.verify(tmp_path) == 1
        assert f"surface={'data/archive' if path == DAILY else path} " in capsys.readouterr().out


@pytest.mark.parametrize(("argument", "code"), [
    (DAY, 0), ("2026-12-07", 1), ("20261208", 2), ("2026-02-30", 2),
])
def test_cli_exit_codes(tmp_path, argument, code):
    surfaces(tmp_path, ["1"])
    result = subprocess.run([sys.executable, "-B", str(ROOT / "tools/verify_daily_surfaces.py"),
                             "--root", str(tmp_path), "--expect-day", argument], capture_output=True)
    assert result.returncode == code, (result.stdout, result.stderr)


def test_bad_argument_returns_two():
    assert gate.main(["--expect-day", "12/08/2026"]) == 2
