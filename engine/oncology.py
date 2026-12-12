"""Shared, deterministic scope, primary endpoint and co-publication rules."""

import re
import unicodedata

from engine.i18n import status_pauses_interpretation


DIRECTIONS = [
    {"id": "nodule_early", "zh": "肺结节与早癌", "en": "Nodules & Early Cancer"},
    {"id": "lung_surg_periop", "zh": "肺癌外科与围术期", "en": "Surgery & Perioperative"},
    {"id": "lung_advanced_sclc", "zh": "晚期与小细胞肺癌", "en": "Advanced & SCLC"},
    {"id": "esophageal", "zh": "食管肿瘤", "en": "Esophageal Oncology"},
    {"id": "mediastinal_pleural", "zh": "纵隔与胸膜肿瘤", "en": "Mediastinal & Pleural"},
    {"id": "basic_translational", "zh": "基础与转化研究", "en": "Basic & Translational"},
]
CATEGORIES = {direction["id"]: direction["zh"] for direction in DIRECTIONS}
LEGACY = {
    "perioperative": "lung_surg_periop", "surgery": "lung_surg_periop",
    "advanced": "lung_advanced_sclc", "nodule": "nodule_early",
    "ai_digital": "basic_translational", "esophageal": "esophageal",
}


def _normalize(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text or "").casefold()))


def _texts(paper):
    title = paper.get("title_en") or paper.get("title") or paper.get("title_zh")
    abstract = paper.get("abstract_en") or paper.get("abstract") or paper.get("abstract_zh")
    return _normalize(title), _normalize(abstract)


_LUNG = re.compile(
    r"\b(?:nsclc|sclc|luad|lusc|adriatic|tracerx|lung rads)\b|"
    r"\b(?:lung|pulmonary|bronchogenic) (?:squamous cell |small cell |neuroendocrine |"
    r"non small cell |subsolid |ground glass )?(?:cancers?|adenocarcinomas?|carcinomas?|"
    r"neoplasms?|malignanc\w+|tumou?rs?|nodules?|carcinoids?)\b|"
    r"\b(?:cancer|adenocarcinoma|carcinoma|neoplasm) of (?:the )?lung\b|"
    r"\b(?:(?:ldct|low dose ct) screening|national lung screening trial|bronchial carcinoid)\b|肺癌|肺腺癌|肺鳞癌|肺结节|肺部肿瘤")
_ESOPHAGEAL = re.compile(
    r"\b(?:escc|oescc|esophagectomy|oesophagectomy)\b|"
    r"\b(?:o?esophag(?:us|eal)|(?:gastro ?o?esophageal|o?esophago ?gastric) junction|gej|egj)"
    r" (?:squamous cell |squamous |epithelial |superficial )?"
    r"(?:cancers?|carcinomas?|adenocarcinomas?|neoplas\w+|tumou?rs?|malignan\w+|dysplasia|lesions?)\b|"
    r"(?:cancer|carcinoma|adenocarcinoma) of (?:the )?o?esophagus|食管(?:癌|鳞癌|腺癌|肿瘤|切除)")
_MEDIASTINAL = re.compile(
    r"\b(?:thymoma\w*|thymic (?:epithelial |squamous cell )?(?:tumou?r\w*|carcinoma\w*|cancer\w*|neoplasm\w*)|"
    r"(?:mediastinal|pleural) (?:primary |germ cell )?(?:tumou?r\w*|neoplasm\w*|mass\w*|sarcoma\w*)|"
    r"primary mediastinal\b.*?lymphoma|(?:malignant )?pleural mesothelioma\w*|"
    r"mesothelioma of (?:the )?pleura|(?<!non )malignant pleural effusions?|mars 2)\b|"
    r"胸腺(?:瘤|癌|上皮肿瘤)|纵隔(?:原发|肿瘤)|胸膜间皮瘤|恶性胸[水腔]")
_RESECTION = re.compile(
    r"\b(?:segmentectom\w+|lobectom\w+|pneumonectom\w+|(?:lung|pulmonary) resections?|"
    r"(?:surgical )?resection of pulmonary metastases|(?:lung|pulmonary) metastasectomy)\b|肺(?:段|叶|癌)?切除")
_OTHER_SITE = re.compile(
    r"\b(?:peritoneal mesothelioma|mesothelioma of the peritoneum|breast cancer|"
    r"(?:breast|colorectal|gastric|pancreatic|ovarian|thyroid|prostate|liver|renal|colon|rectal) "
    r"(?:cancer|carcinoma|adenocarcinoma)|hepatocellular carcinoma|thyroidectomy|hepatectomy|"
    r"thyroid lobectomy|hepatic segmentectomy|cardiac surgery|aortic valve)\b|腹膜间皮瘤|乳腺癌")
_NON_TARGET = re.compile(
    r"\b(?:non malignant pleural effusion\w*|mimicking (?:a )?lung cancer|"
    r"(?:case finding|screening|treatment|diagnosis) for (?:copd|asthma)|"
    r"(?:copd|asthma) (?:screening|exacerbations?|management)|extraesophageal cancers?|"
    r"(?:breast cancer|osteosarcoma) lung (?:metastas\w*|colonization))\b")
_RESPIRATORY = re.compile(
    r"\b(?:copd|asthma|sleep|apnea|apnoea|ild|interstitial lung disease|pulmonary fibrosis|"
    r"pneumonia|pneumonitis|infections?|bronchiectasis|tuberculosis|pulmonary hypertension)\b")
_ABSTRACT_NOISE = re.compile(
    r"\b(?:exclusion criteria|exclusion criterion|excluded|cell line|tcga luad|tcga lusc)\b")
_DIRECT_CLINICAL = re.compile(
    r"\b(?:clinical (?:utility|validation|decision\w*)|guid(?:e|es|ing) (?:the )?(?:choice|treatment|"
    r"therapy|diagnosis|screening|surgery)|guidelines?|randomi[sz]ed|phase (?:iii|3)|"
    r"treatment selection|decision impact|prospective validation)\b|临床验证|指导(?:临床|治疗|诊疗)|指南")
_MECHANISM = re.compile(
    r"\b(?:tracerx|subclonal|clonal evolution|tumou?r evolution|evolution of lung cancer|"
    r"mechanism\w*|molecular (?:discovery|profiling|landscape|model\w*)|genomic landscape|"
    r"microenvironment|single cell|spatial transcriptomics|transcriptomic\w*|multi omics|"
    r"metabolic reprogramming|metabolic dependencies|acid cycle dependencies|signaling pathway\w*|"
    r"cell lines?|xenograft\w*|organoid\w*|"
    r"(?:mouse|murine|animal|preclinical|in vitro|in vivo) models?|preclinical|in vitro|"
    r"promotes?|suppresses|drives|mediates|induces|inhibits|regulates)\b|机制|小鼠|类器官|分子发现|克隆演化")
_SCLC = re.compile(r"\b(?:sclc|adriatic)\b|(?<!non )\bsmall cell lung (?:cancer|carcinoma)\b|(?<!非)小细胞肺癌")
_SURGERY = re.compile(
    r"\b(?:perioperative|preoperative|postoperative|operative|surgical|surgery|resected|resection\w*|"
    r"neoadjuvant|adjuvant|resectable|thoracoscopic|vats|mediastinal (?:lymph node |nodal )?staging|"
    r"fitness for (?:curative|radical))\b|手术|围术期|新辅助|肺段切除|纵隔分期")
_ADVANCED = re.compile(r"\b(?:advanced|metastatic|metastasis|metastases|recurrent|unresectable|stage iii\w*|stage iv\w*)\b|晚期|转移性")
_EARLY = re.compile(
    r"\b(?:nodules?|screening|early stage|early (?:lung|nsclc)|ldct|lung rads|ground glass|subsolid|stage (?:i[ab]?|1[ab]?))\b|结节|早癌|早期|筛查")


def _thoracic(text):
    return _LUNG.search(text) or _ESOPHAGEAL.search(text) or _MEDIASTINAL.search(text)


def is_official_thoracic_oncology(paper):
    """Pool selection applies at discovery. Old archives lack pool and retain eligible topics."""
    if paper.get("pool") == "extension":
        return False
    title, abstract = _texts(paper)
    if _NON_TARGET.search(title) and not (_RESECTION.search(title) and _LUNG.search(title)):
        return False
    if paper.get("category") == "pulm":
        # Some pulmonary records answer explicit cancer questions (e.g. IPF and
        # lung cancer guidance). Never rescue a background mention alone.
        return bool(_thoracic(title) and (
            _DIRECT_CLINICAL.search(title) or _SURGERY.search(title) or _RESECTION.search(title)
            or _MECHANISM.search(title) or re.search(
                r"\b(?:immunotherapy|immune checkpoint inhibitors?|immune related pneumonitis|"
                r"malignant pleural effusion\w*|lung cancer (?:staging|treatment|screening))\b|免疫相关肺炎", title)))
    if _thoracic(title):
        return True
    if re.search(r"\b(?:resection of pulmonary metastases|(?:lung|pulmonary) metastasectomy)\b", title):
        return True
    if _OTHER_SITE.search(title):
        return False
    if _RESECTION.search(title) and not _RESPIRATORY.search(title):
        return True
    # A broad guideline can name the organ only in a recommendation in the abstract.
    # A background exclusion or a generic assay in a cell line does not define a cohort.
    if _ABSTRACT_NOISE.search(abstract) or "pan cancer" in title or _RESPIRATORY.search(title):
        return bool(_thoracic(abstract) and re.search(
            r"\b(?:patients with|cohort of|in|for) (?:advanced |resectable )?(?:nsclc|sclc|lung cancer)\b|"
            r"\b(?:lung cancer|nsclc|sclc) (?:patients|cohort|subgroup|resection|treatment)\b", abstract)
            and not re.search(r"\b(?:excluded|exclusion)\b", abstract))
    return bool(_thoracic(abstract) or (_RESECTION.search(abstract) and not _OTHER_SITE.search(abstract)))


def map_to_six_directions(paper):
    """Resolve one primary direction. Use legacy labels only as secondary evidence."""
    title, abstract = _texts(paper)
    previous = paper.get("category", "")
    fallback = previous if previous in CATEGORIES else LEGACY.get(previous)
    text = title + " " + abstract
    if not _DIRECT_CLINICAL.search(title) and (
        _MECHANISM.search(title) or (not _thoracic(title) and _MECHANISM.search(abstract)
                                     and not _DIRECT_CLINICAL.search(abstract))
    ):
        return "basic_translational"
    focus = title if _thoracic(title) else text
    if _ESOPHAGEAL.search(focus):
        return "esophageal"
    if _MEDIASTINAL.search(focus):
        return "mediastinal_pleural"
    if _SCLC.search(focus):
        return "lung_advanced_sclc"
    if _RESECTION.search(title) or _SURGERY.search(title):
        return "lung_surg_periop"
    if _ADVANCED.search(title):
        return "lung_advanced_sclc"
    if _EARLY.search(title):
        return "nodule_early"
    if _SCLC.search(abstract):
        return "lung_advanced_sclc"
    if _SURGERY.search(abstract) or _RESECTION.search(abstract):
        return "lung_surg_periop"
    if _ADVANCED.search(abstract):
        return "lung_advanced_sclc"
    if _EARLY.search(abstract):
        return "nodule_early"
    if _LUNG.search(text) and fallback == "esophageal":
        fallback = None  # The old bucket also included mediastinal staging of lung cancer.
    return fallback or "lung_advanced_sclc"


def _guideline_key(paper):
    title = _normalize(paper.get("title_en") or paper.get("title"))
    title = title.replace("european respiratory society", "ers")
    title = title.replace("european society of thoracic surgeons", "ests")
    title = re.sub(r"\bers (?:ers )?(?:and )?ests(?: ests)?\b", "ers ests", title)
    if not re.search(r"\b(?:guidelines?|consensus statement)\b|指南", title):
        return None
    year = str(paper.get("pub_date") or paper.get("year") or paper.get("briefing_date") or "")[:4]
    society = _normalize(paper.get("guideline_organization") or paper.get("guideline_org"))
    if not society and "ers ests" in title:
        society = "ers ests"
    if not re.fullmatch(r"\d{4}", year) and not society:
        return None
    return title, year, society


def deduplicate_guidelines(papers):
    """Group different journals only. Keep stable identifiers and the strictest pause."""
    result, groups = [], {}
    for paper in papers:
        key = _guideline_key(paper)
        journal = paper.get("journal_abbr") or paper.get("iso_abbr") or paper.get("journal_full")
        if not key or not journal:
            result.append(paper)
            continue
        groups.setdefault(key, []).append((journal, len(result)))
        result.append(paper)
    for editions in groups.values():
        if len({journal for journal, _ in editions}) < 2:
            continue
        # Do not alert again if another journal publishes the guideline on a later day.
        by_date = sorted(editions, key=lambda item: (
            result[item[1]].get("briefing_date", ""), str(result[item[1]].get("pmid", "")), item[0]))
        ordered = [(journal, result[index]) for journal, index in by_date]
        sources = [dict(journal_abbr=journal, **{k: p.get(k, "") for k in ("pmid", "doi", "journal_full", "url")})
                   for journal, p in ordered]
        names = [f"{journal} (PMID {p['pmid']})" if p.get("pmid") else journal for journal, p in ordered]
        merged = dict(ordered[0][1], guideline_sources=sources, journal_full=" / ".join(names))
        paused = [p for _, p in ordered if status_pauses_interpretation(p.get("status") or {})]
        if paused:
            severity = {"retracted": 3, "concern": 2, "corrected": 1}
            notice = max(paused, key=lambda p: severity[p["status"]["kind"]])
            merged.update(status=notice["status"], curated=False, notice_url=notice.get("notice_url", ""))
        result[by_date[0][1]] = merged
        for _, index in by_date[1:]:
            result[index] = None
    return [p for p in result if p is not None]
