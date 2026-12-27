"""Offline scope and direction replays. Titles and abstracts are short test fixtures."""

from collections import Counter
from copy import deepcopy

import pytest

import thoradar_engine as eng
from engine import publication, review
from engine.collection import Collector
from tools import subscribe_build, verify_daily_surfaces
from test_paper_i18n import DAY, archived_paper, no_network, read_json, source_article, status, workspace


def test_v5_registry_and_limited_queries(monkeypatch):
    cfg = read_json(eng.JOURNALS_FILE)
    official = eng.official_journals(cfg)
    catalog = eng.journal_catalog_entries(cfg)
    assert len(official) == 103 and all(j["pool"] == "official" for j in official)
    assert len(catalog) == 208
    assert Counter(j["pool"] for j in catalog) == {"official": 103, "extension": 105}
    assert all(j.keys() == {"id", "abbr", "title", "tier", "nlm_id", "pool", "category", "if_val"}
               for j in catalog)
    for key in ("nlm_id", "id", "abbr"):
        assert len({j[key].strip() for j in catalog if j[key].strip()}) == 208
    assert len([j for j in catalog if j["tier"] == "S" and str(j["category"]) == "9"]) == 7
    assert all(j["title"] for j in catalog)
    names = {"Interdiscip Cardiovasc Thorac Surg", "Interact Cardiovasc Thorac Surg"}
    matcher = eng.JournalMatcher(cfg)
    for name in names:
        assert matcher.match(iso_abbr=name)["journal_abbr"] == "Interdiscip Cardiovasc Thorac Surg"
    assert next(j for j in catalog if j["abbr"] == "Interdiscip Cardiovasc Thorac Surg")["nlm_id"] == "9918540787006676"
    assert matcher.match(nlm_id="101158399") == matcher.match(nlm_id="9918540787006676")
    collector = Collector()
    queries = []
    monkeypatch.setattr(collector, "esearch_pmids", lambda days, query: queries.append(query) or [])
    groups, _ = collector.fetch_journal_toc(cfg["journals"], 3, ckpt={}, today_iso=DAY, suspended={})
    assert sorted(len(group.journals) for group in groups) == [3, 50, 50]
    terms = [term for query in queries for term in query[1:-1].split(" OR ")]
    assert sorted(terms) == sorted(f'"{j["iso_abbr"]}"[ta]' for j in official)
    assert all(f'"{name}"[ta]' in terms for name in ("Cell", "Science", "Chest"))


@pytest.mark.parametrize("title,abstract,direction", [
    ("Screening for Lung Cancer: CHEST Guideline and Expert Panel Report", "", "nodule_early"),
    ("Obstructive sleep apnea in COPD", "Lung cancer was an exclusion criterion.", None),
    ("Robotic combined segmentectomy for early NSCLC", "", "lung_surg_periop"),
    ("Durvalumab after Chemoradiotherapy in Limited-Stage Small-Cell Lung Cancer (ADRIATIC)",
     "", "lung_advanced_sclc"),
    ("Endoscopic submucosal dissection for superficial gastrointestinal lesions: ESGE guideline",
     "ESGE recommends endoscopic resection for superficial esophageal squamous cell carcinoma.",
     "esophageal"),
    ("Extended pleurectomy versus chemotherapy for pleural mesothelioma (MARS 2)",
     "", "mediastinal_pleural"),
    ("The evolution of lung cancer and impact of subclonal selection in TRACERx",
     "", "basic_translational"),
    ("Breast cancer creates a lung pre-metastatic niche", "", None),
    ("Primary peritoneal mesothelioma: a case report", "Unlike pleural mesothelioma.", None),
    ("Guideline for lung cancer in patients with pulmonary fibrosis", "", "lung_advanced_sclc"),
    ("Lung cancer resection risk in patients with COPD", "", "lung_surg_periop"),
    ("Immune-related pneumonitis in advanced NSCLC", "", "lung_advanced_sclc"),
    ("Mediastinal lymph node staging for lung cancer", "", "lung_surg_periop"),
    ("Visceral pleural invasion in resected NSCLC", "", "lung_surg_periop"),
    ("Management of malignant pleural effusion in lung cancer", "", "mediastinal_pleural"),
    ("Treatment of thymic carcinoma", "", "mediastinal_pleural"),
    ("Clinical validation of a molecular model to guide lung cancer screening",
     "Tumor evolution and mechanisms of resistance were assessed.", "nodule_early"),
    ("Molecular mechanisms of resistance in oesophageal cancer", "", "basic_translational"),
    ("Pan-cancer analysis of metabolism", "We used a lung cancer cell line.", None),
    ("EGFR expression in breast cancer with lung metastases", "", None),
    ("Treatment of benign pleural effusion", "", None),
    ("Implantable catheter for non-malignant pleural effusions", "", None),
    ("Risk of pneumonia mimicking lung cancer", "", None),
    ("COPD screening as an add-on to lung cancer screening", "", None),
    ("Pulmonary tumor microenvironment in breast cancer lung colonization", "", None),
    ("Treatment of thymic squamous cell carcinoma", "", "mediastinal_pleural"),
    ("Stereotactic radiotherapy for stage I NSCLC", "Patients were ineligible for surgery.", "nodule_early"),
    ("Molecular model validated to guide treatment selection in advanced NSCLC", "", "lung_advanced_sclc"),
    ("Trial of antibiotics for community acquired pneumonia", "", None),
    ("Asthma exacerbation and pulmonary fibrosis", "", None),
    ("Stage I NSCLC screening with low-dose CT", "", "nodule_early"),
])
def test_scope_replay(title, abstract, direction):
    paper = dict(title_en=title, abstract_en=abstract, _match={"tier": "A"})
    before = deepcopy(paper)
    assert eng.is_official_thoracic_oncology(paper) is (direction is not None)
    assert eng.thoracic_scope_gate(paper) is (direction is not None)
    if direction:
        assert eng.map_to_six_directions(paper) == direction
        assert review.heuristic_score(paper, None)["llm"]["category"] == direction
    assert paper == before
    assert bool(eng.heuristic_prescreen([paper])) is (direction is not None)


def test_real_legacy_pulm_exception_and_negative_controls():
    records = eng.read_daily_archives(eng.DATA_DIR / "archive", strict=True)
    source = {p["pmid"]: p for record in records.values() for p in record["papers"]}
    guideline = source["43057869"]
    assert guideline["category"] == "pulm"
    assert eng.is_official_thoracic_oncology(guideline)
    assert eng.map_to_six_directions(guideline) == "lung_surg_periop"
    for pmid in ("42985238", "43064320", "43120958", "42996954"):
        assert not eng.is_official_thoracic_oncology(source[pmid])


def test_official_scope_survives_backstop_and_model_outage(workspace):
    cfg = read_json(eng.JOURNALS_FILE)
    extension = next(j for j in cfg["journals"] if j["pool"] == "extension")
    rejected = source_article("100", iso_abbr=extension["iso_abbr"])
    accepted = source_article("101", iso_abbr="Chest", doi=rejected["doi"])
    noise = source_article("102", iso_abbr="Chest", title_en="COPD and sleep apnea",
                           abstract_en="Sleep patterns in COPD.")
    workspace.articles = [rejected, accepted, noise]
    workspace.set_llm(type("Offline", (), {"available": False, "http_requests": 0, "cost_usd": 0})())
    assert workspace.run_daily("--mesh-backstop", "7") == 0
    assert [row["pmid"] for row in workspace.home()["papers"]] == ["101"]
    assert not eng.is_official_thoracic_oncology(dict(noise, tier="S", abstract_en="A randomized trial in COPD"))


def guidelines():
    return [
        archived_paper("41232938", DAY, pub_date="2025-11", journal_abbr="Eur Respir J",
                       title_en="ERS/ESTS guideline on fitness for curative treatment of lung cancer."),
        archived_paper("41229359", DAY, pub_date="2025", journal_abbr="Eur J Cardiothorac Surg",
                       title_en="ERS–ESTS Guideline on fitness for curative treatment of lung cancer"),
    ]


def test_guideline_sources_are_retained_without_merging_updates():
    pair = guidelines()
    before = deepcopy(pair)
    merged = eng.deduplicate_guidelines(pair)
    assert len(merged) == 1
    assert {s["pmid"] for s in merged[0]["guideline_sources"]} == {"41232938", "41229359"}
    assert pair == before
    assert eng.deduplicate_guidelines(reversed(pair)) == merged
    full = pair[0]["title_en"].replace("ERS/ESTS", "European Respiratory Society and European Society of Thoracic Surgeons")
    assert eng.deduplicate_guidelines([dict(pair[0], title_en=full), pair[1]]) == merged
    for change in ({"pub_date": "2026"}, {"title_en": pair[1]["title_en"] + " follow-up"},
                   {"title_en": pair[1]["title_en"].replace("ERS–ESTS", "ESMO")}):
        assert len(eng.deduplicate_guidelines([pair[0], dict(pair[1], **change)])) == 2
    assert len(eng.deduplicate_guidelines([dict(p, title_en="Lung cancer trial") for p in pair])) == 2


def test_later_guideline_edition_does_not_trigger_a_second_briefing(workspace):
    first, second = guidelines()
    earlier = "2026-11-29"
    workspace.cold(earlier, [dict(first, briefing_date=earlier)])
    workspace.articles = [source_article(second["pmid"], pub_date=second["pub_date"],
                                         title_en=second["title_en"], iso_abbr=second["journal_abbr"])]
    assert workspace.run_daily() == 0
    boot = workspace.home()
    assert boot["manifest"]["total_papers"] == 1 and boot["papers"] == []
    weekly = read_json(workspace.data / "v2/index/7d.json")["papers"]
    assert weekly[0]["pmid"] == first["pmid"]
    assert second["pmid"] in weekly[0]["journal_full"]
    assert not (workspace.data / f"daily_briefing_{DAY}.md").exists()
    root = workspace.data.parent
    assert subscribe_build.main(["--root", str(root)]) == 0
    assert read_json(root / "api/v1/daily.json")["count"] == 0
    assert verify_daily_surfaces.verify(root, require_html=True)["total_papers"] == 1


def test_filtered_release_daily_api_and_guideline_pause(workspace):
    pair = guidelines()
    pair[0]["status"] = status("concern")
    papers = pair + [archived_paper("77", DAY, category="pulm", curated=True),
                     archived_paper("78", DAY, category="nodule", title_en="Limited-stage SCLC")]
    archive = workspace.cold(DAY, papers)
    original = archive.read_bytes()
    assert eng.main(["--regenerate-i18n"]) == 0
    assert archive.read_bytes() == original
    boot = workspace.home()
    assert len(boot["journal_catalog"]) == 208
    assert "journal_meta" not in boot and "journal_ids" not in boot
    assert [d["id"] for d in boot["directions"]] == list(review.CATEGORIES)
    assert boot["manifest"]["total_papers"] == boot["funnel"]["final"] == 2
    assert "curated" not in boot["funnel"]
    assert all(len(row) == 28 and "curated" not in row for row in boot["papers"])
    row = next(r for r in boot["papers"] if r["pmid"] != "78")
    assert row["paused"] and all(p["journal_abbr"] in row["journal_full"] for p in pair)
    assert next(r for r in boot["papers"] if r["pmid"] == "78")["category"] == "lung_advanced_sclc"
    root = workspace.data.parent
    detail = read_json(root / boot["manifest"]["days"][DAY]["path"])["details"][row["id"]]
    assert [detail[k] for k in publication.DETAIL_SECTIONS] == [""] * 8
    assert subscribe_build.main(["--root", str(root)]) == 0
    assert verify_daily_surfaces.verify(root, require_html=True)["total_papers"] == 2
    assert read_json(root / "api/v1/daily.json")["count"] == 2
    assert (root / "feed.xml").read_text(encoding="utf-8").count("<item>") == 2
