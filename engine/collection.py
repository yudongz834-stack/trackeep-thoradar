"""PubMed discovery and record parsing. Europe PMC remains the fallback."""

import http.client
import json
import os
import re
from typing import Any, Dict
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from threading import Lock

from engine.common import log
from engine.transport import TokenBucket, retry_delay, retryable

JOURNALS_PER_QUERY = 50
SEARCH_PAGE = 500
FETCH_BATCH = 200
MESH_BACKSTOP_TERMS = (
    "Lung Neoplasms", "Esophageal Neoplasms", "Mesothelioma",
    "Thymus Neoplasms", "Mediastinal Neoplasms", "Thoracic Surgical Procedures",
)


def official_journals(cfg):
    return [j for j in cfg["journals"] if j.get("pool") == "official"]


def journal_catalog_entries(cfg):
    """Keep journal IDs distinct from NLM identifiers and use the current scoring tier."""
    return [
        dict(id=j["id"], abbr=j["iso_abbr"], title=j.get("title") or j["name"],
             tier=j["tier_new"], nlm_id=j["nlm_id"], pool=j["pool"],
             category=j["category"], if_val=j.get("if_2025") or None)
        for j in cfg["journals"]
    ]


def journal_query(names):
    terms = (f'"{name.replace(chr(34), "")}"[ta]' for name in names)
    return "(" + " OR ".join(terms) + ")"


class CollectionError(RuntimeError):
    pass


@dataclass(frozen=True)
class JournalGroup:
    days: int
    journals: tuple[str, ...]
    pmids: tuple[str, ...] | None


def toc_window(last_iso, today_iso, base_days=3):
    try:
        elapsed = (date.fromisoformat(today_iso) - date.fromisoformat(last_iso)).days
    except ValueError:
        return max(base_days, 10) if last_iso else base_days
    return max(base_days, elapsed + 2)


class Collector:
    EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

    def __init__(self):
        self.api_key = os.environ.get("NCBI_API_KEY", "").strip()
        rate = float(os.environ.get("NCBI_KEY_RPS", "8.5")) if self.api_key else 1 / 3.1
        self.bucket = TokenBucket(rate)
        self._lock = Lock()
        self.requests = self.cache_hits = 0
        self._fetched = {}

    def _get(self, endpoint, params):
        params = dict(params, db="pubmed")
        if self.api_key:
            params["api_key"] = self.api_key
        encoded = urllib.parse.urlencode(params).encode("ascii")
        request = urllib.request.Request(f"{self.EUTILS}/{endpoint}.fcgi", data=encoded,
                                         headers={"User-Agent": "ThorRadar/4.0"})
        for attempt in range(3):
            self.bucket.acquire()
            with self._lock:
                self.requests += 1
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    return response.read()
            except (OSError, http.client.HTTPException) as exc:
                # 读到半截（IncompleteRead）不是 OSError：按链路抖动重试；重试耗尽转 CollectionError，
                # 由调用方按「这一批失败」处理，不让整个日报崩掉。
                if attempt == 2 or not retryable(exc):
                    raise CollectionError(f"PubMed {endpoint}: {type(exc).__name__}") from None
                time.sleep(retry_delay(exc, attempt))

    def esearch_pmids(self, days_back, retmax=SEARCH_PAGE, *, query, hard_cap=10000):
        page_size = min(retmax, hard_cap)
        base = dict(term=query, datetype="crdt", reldate=days_back, retmode="json", sort="date")
        ids = []
        while True:
            params = dict(base, retstart=len(ids), retmax=page_size if not ids else min(page_size, total - len(ids)))
            result = json.loads(self._get("esearch", params))["esearchresult"]
            batch = result["idlist"]
            if not ids:
                count = int(result["count"])
                if count > hard_cap:
                    raise CollectionError(f"ESearch returned {count} records above limit {hard_cap}")
                total = count
            if not batch and len(ids) < total:
                raise CollectionError("ESearch pagination ended before Count")
            ids.extend(batch)
            if len(ids) >= total:
                if len(ids) != len(set(ids)) or len(ids) != total:
                    raise CollectionError("ESearch pages disagree with Count or contain duplicates")
                return ids

    def fetch_journal_toc(self, journals, days_back, *, ckpt, today_iso, suspended, workers=6):
        by_window = defaultdict(list)
        skipped = 0
        saturday = date.fromisoformat(today_iso).weekday() == 5
        for journal in journals:
            if journal.get("pool") != "official":
                continue
            name = (journal.get("iso_abbr") or journal.get("title") or journal.get("name") or "").strip()
            if not name:
                continue
            if name in suspended and not saturday:
                skipped += 1
                continue
            by_window[toc_window(ckpt.get(name, ""), today_iso, days_back)].append(name)
        groups = [(days, tuple(names[i:i + JOURNALS_PER_QUERY]))
                  for days, names in sorted(by_window.items())
                  for i in range(0, len(names), JOURNALS_PER_QUERY)]

        def discover(group):
            days, names = group
            query = journal_query(names)
            try:
                return JournalGroup(days, names, tuple(self.esearch_pmids(days, query=query)))
            except (CollectionError, ValueError, KeyError, TypeError) as exc:
                log(f"目录检索失败 窗口={days} 期刊数={len(names)}（{type(exc).__name__}）")
                return JournalGroup(days, names, None)

        with ThreadPoolExecutor(max_workers=workers) as executor:
            return list(executor.map(discover, groups)), skipped

    def efetch_articles(self, pmids):
        pmids = list(dict.fromkeys(pmids))
        missing = [pmid for pmid in pmids if pmid not in self._fetched]
        self.cache_hits += len(pmids) - len(missing)
        for start in range(0, len(missing), FETCH_BATCH):
            batch = missing[start:start + FETCH_BATCH]
            try:
                body = self._get("efetch", {"id": ",".join(batch), "retmode": "xml"})
                root = ET.fromstring(body)
            except (CollectionError, ET.ParseError) as exc:
                log(f"EFetch 批失败 篇数={len(batch)}（{type(exc).__name__}）")
                continue
            batch_ids = set(batch)
            for elem in root.findall(".//PubmedArticle"):
                article = self._parse_article(elem)
                if article["pmid"] in batch_ids:
                    self._fetched[article["pmid"]] = article
        return [self._fetched[pmid] for pmid in pmids if pmid in self._fetched]


    @staticmethod
    def _parse_article(article_elem: ET.Element) -> Dict[str, Any]:
        pmid = article_elem.findtext(".//MedlineCitation/PMID", default="")
        title_el = article_elem.find(".//Article/ArticleTitle")
        title = "".join(title_el.itertext()).strip() if title_el is not None else ""

        p_issn = e_issn = ""
        for issn_el in article_elem.findall(".//Article/Journal/ISSN"):
            if issn_el.attrib.get("IssnType") == "Electronic":
                e_issn = (issn_el.text or "").strip()
            else:
                p_issn = (issn_el.text or "").strip()
        issn_linking = article_elem.findtext(".//MedlineCitation/MedlineJournalInfo/ISSNLinking", default="")
        nlm_id = article_elem.findtext(".//MedlineCitation/MedlineJournalInfo/NlmUniqueID", default="")
        iso_abbr = article_elem.findtext(".//Article/Journal/ISOAbbreviation", default="")
        journal_title = article_elem.findtext(".//Article/Journal/Title", default="")

        abstract_parts = []
        for ab in article_elem.findall(".//Article/Abstract/AbstractText"):
            label = ab.attrib.get("Label", "")
            txt = "".join(ab.itertext()).strip()
            if txt:
                abstract_parts.append(f"{label}: {txt}" if label else txt)
        abstract = " ".join(abstract_parts)

        affs = ["".join(a.itertext()).strip()
                for a in article_elem.findall(".//AffiliationInfo/Affiliation")]
        authors = []
        for au in article_elem.findall(".//AuthorList/Author")[:8]:
            last = au.findtext("LastName", "")
            init = au.findtext("Initials", "")
            if last:
                authors.append(f"{last} {init}".strip())
        author_str = ", ".join(authors) + (" et al." if len(authors) >= 8 else "")

        year = article_elem.findtext(".//Article/Journal/JournalIssue/PubDate/Year", default="")
        month = article_elem.findtext(".//Article/Journal/JournalIssue/PubDate/Month", default="")
        day = article_elem.findtext(".//Article/Journal/JournalIssue/PubDate/Day", default="")
        pub_date = "-".join(x for x in (year, month, day) if x) or year
        entrez_date = ""
        for status_name in ("entrez", "pubmed", "medline"):
            node = article_elem.find(f".//PubmedData/History/PubMedPubDate[@PubStatus='{status_name}']")
            if node is not None:
                ey = (node.findtext("Year", default="") or "").strip()
                em = (node.findtext("Month", default="") or "").strip()
                ed = (node.findtext("Day", default="") or "").strip()
                if ey.isdigit() and em.isdigit() and ed.isdigit():
                    try:
                        entrez_date = date(int(ey), int(em), int(ed)).isoformat()
                        break
                    except ValueError:
                        pass
        doi = ""
        for aid in article_elem.findall(".//ArticleIdList/ArticleId"):
            if aid.attrib.get("IdType") == "doi":
                doi = (aid.text or "").strip()
        pmcid = ""
        for aid in article_elem.findall(".//ArticleIdList/ArticleId"):
            if aid.attrib.get("IdType") == "pmc":
                pmcid = (aid.text or "").strip()
        nct = ""
        for acc in article_elem.findall(".//DataBankList/DataBank/AccessionNumberList/AccessionNumber"):
            m = re.match(r"NCT\d{8}$", (acc.text or "").strip())
            if m:
                nct = m.group(0)
                break
        if not nct:
            m = re.search(r"NCT\d{8}", abstract)
            nct = m.group(0) if m else ""

        return {
            "languages": [node.text for node in article_elem.findall('.//Article/Language') if node.text],
            "pmid": pmid, "title_en": title, "p_issn": p_issn, "e_issn": e_issn,
            "issn_linking": issn_linking, "nlm_id": nlm_id, "iso_abbr": iso_abbr,
            "journal_title": journal_title, "abstract_en": abstract,
            "authors": author_str or "（作者信息缺失）",
            "affiliations": " ; ".join(affs)[:300],
            "pub_date": pub_date, "entrez_date": entrez_date, "doi": doi, "pmcid": pmcid, "nct_id": nct,
            "status": Collector.parse_status(article_elem),
        }

    # ---- 出版状态识别（撤稿/更正/关注声明；依据真实 NLM 结构，不假定 withdrawn 字段）----

    # PublicationType 标记本文自身身份
    PT_RETRACTED = "retracted publication"       # 本文已被撤稿
    PT_RETRACTION_NOTICE = "retraction of publication"  # 本文是撤稿通知
    PT_ERRATUM_NOTICE = "published erratum"      # 本文是更正启事
    PT_CORRECTED_REPUB = "corrected and republished article"
    # CommentsCorrections RefType 标记本文与通知的关联（本文为原始文章时）
    REF_RETRACTED_IN = "retractedin"             # 本文被某撤稿通知撤稿
    REF_ERRATUM_IN = "erratumin"                 # 本文有更正启事
    REF_EOC_IN = "expressionofconcernin"         # 本文被发关注声明

    @classmethod
    def parse_status(cls, article_elem: ET.Element) -> Dict[str, Any]:
        """
        返回 {kind, notice_pmid, notice_ref, impact_known, note}。
        kind ∈ ok / retracted / corrected / concern / notice（本文自身是通知类，不进精选流）。
        更正的影响是否可知：我们只有通知关联而读不到更正内容时，impact_known=False → 暂停解读。
        """
        pts = {(pt.text or "").strip().lower()
               for pt in article_elem.findall(".//MedlineCitation/Article/PublicationTypeList/PublicationType")}
        refs = []
        for cc in article_elem.findall(".//MedlineCitation/CommentsCorrectionsList/CommentsCorrections"):
            refs.append(((cc.attrib.get("RefType") or "").strip().lower(),
                         (cc.findtext("PMID") or "").strip(),
                         (cc.findtext("RefSource") or "").strip()[:160]))
        is_notice = (cls.PT_RETRACTION_NOTICE in pts or cls.PT_ERRATUM_NOTICE in pts
                     or any(r[0] in ("retractionof", "erratumfor", "expressionofconcernfor") for r in refs))
        if is_notice:
            return {"kind": "notice", "notice_pmid": "", "notice_ref": "", "impact_known": True,
                    "note": "本文为撤稿/更正/关注声明类通知，不作为研究文献收录"}
        if cls.PT_RETRACTED in pts or any(r[0] == cls.REF_RETRACTED_IN for r in refs):
            r = next((x for x in refs if x[0] == cls.REF_RETRACTED_IN), ("", "", ""))
            return {"kind": "retracted", "notice_pmid": r[1], "notice_ref": r[2],
                    "impact_known": True, "note": "原文已被撤稿（Retracted Publication）"}
        if cls.PT_CORRECTED_REPUB in pts or any(r[0] == cls.REF_ERRATUM_IN for r in refs):
            r = next((x for x in refs if x[0] == cls.REF_ERRATUM_IN), ("", "", ""))
            return {"kind": "corrected", "notice_pmid": r[1], "notice_ref": r[2],
                    "impact_known": False, "note": "原文存在更正启事；更正对结论的影响未明，解读暂停"}
        if any(r[0] == cls.REF_EOC_IN for r in refs):
            r = next((x for x in refs if x[0] == cls.REF_EOC_IN), ("", "", ""))
            return {"kind": "concern", "notice_pmid": r[1], "notice_ref": r[2],
                    "impact_known": False, "note": "原文被发布关注声明（Expression of Concern），解读暂停"}
        return {"kind": "ok", "notice_pmid": "", "notice_ref": "", "impact_known": True, "note": ""}
