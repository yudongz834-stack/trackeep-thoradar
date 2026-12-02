"""Read matching sentences from explicitly labelled, already bilingual abstracts."""

import re


HEADINGS = {
    "aim": ("OBJECTIVE", "OBJECTIVES", "AIM", "AIMS", "PURPOSE", "RESEARCH QUESTION",
            "背景与目的", "研究目的", "目的", "研究问题", "BACKGROUND AND OBJECTIVE"),
    "background": ("BACKGROUND", "INTRODUCTION", "RATIONALE", "背景", "引言"),
    "design": ("METHODS", "METHOD", "MATERIALS AND METHODS", "PATIENTS AND METHODS",
               "STUDY DESIGN AND METHODS", "研究设计与方法", "材料与方法", "患者与方法", "方法"),
    "results": ("RESULTS", "FINDINGS", "MAIN RESULTS", "MEASUREMENTS AND MAIN RESULTS",
                "结果", "发现", "主要结果", "测量指标与主要结果"),
    "conclusion": ("CONCLUSIONS", "CONCLUSION", "INTERPRETATION", "CONCLUSIONS AND RELEVANCE",
                   "结论", "解释", "解读", "结论与意义", "结论与相关性"),
    "end": ("DISCUSSION", "FUNDING", "TRIAL REGISTRATION", "CLINICAL TRIAL REGISTRATION",
            "KEYWORDS", "讨论", "资助", "试验注册", "临床试验注册", "关键词"),
}
LABELS = {label: section for section, labels in HEADINGS.items() for label in labels}
HEADER = re.compile(r"(?<![A-Za-z])(" + "|".join(sorted(map(re.escape, LABELS), key=len, reverse=True))
                    + r")\s*[:：]")
SENTENCE_END = re.compile(r"(?<=[。！？])|(?<=[.!?])\s+")
ABBREVIATION = re.compile(r"\b(?:vs|et al|e\.g|i\.e|Fig|No|Dr)\.", re.I)
AIM = re.compile(r"\b(?:aim(?:ed|s)?|objectives?|purpose|we (?:assess|evaluat|examin|compar|investigat)|"
                 r"(?:study|trial) (?:assess|evaluat|compar|investigat))", re.I)
OUTCOME = re.compile(r"\b(?:improv\w*|reduc\w*|compar\w*|associated|increase\w*|decrease\w*|"
                     r"higher|lower|differ\w*|risk|survival|response|sensitivity|specificity|auc|"
                     r"primary (?:outcome|endpoint)|hazard ratio|odds ratio|correlat\w*)\b", re.I)


def sections(abstract):
    found = list(HEADER.finditer(abstract))
    out = {}
    for i, match in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(abstract)
        text = abstract[match.end():end].strip()
        # An unknown heading must not be mistaken for part of the preceding section.
        text = re.split(r"(?<=\.)\s+[A-Z][A-Z /-]{2,40}:|(?<=。)[\u4e00-\u9fff]{2,9}[：:]", text)[0]
        protected = ABBREVIATION.sub(lambda m: m[0].replace(".", "\x1f"), text)
        out[LABELS[match[1]]] = [s.replace("\x1f", ".").strip() for s in SENTENCE_END.split(protected) if s.strip()]
    return out


def numbers(sentence):
    return re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d)[,，](?=\d{3}\b)", "", sentence))


def paired_sections(english, chinese):
    """Only pair equally segmented, labelled sections with matching numerical anchors.

    Ambiguous sections remain in the ordinary translation queue.
    """
    en, zh = sections(english), sections(chinese)
    values = {}
    for field, label in (("pico_p", "aim"), ("pico_ic", "design"),
                         ("results", "results"), ("authors_conclusion", "conclusion")):
        if label == "aim" and not (en.get(label) and zh.get(label)):
            label = "background"
        left, right = en.get(label, []), zh.get(label, [])
        if not left or len(left) != len(right):
            continue
        index = 0
        if label == "background":
            index = next((i for i, line in enumerate(left) if AIM.search(line)), -1)
        elif label == "results":
            # Prefer the result tied to the authors' conclusion. Enrollment and baseline
            # characteristics often occupy the first sentence of the results paragraph.
            terms = set(re.findall(r"[a-z]{4,}", " ".join(en.get("conclusion", [])).lower()))
            terms -= {"this", "with", "from", "that", "were", "which", "study", "patients", "results"}
            candidates = [(len(terms.intersection(re.findall(r"[a-z]{4,}", line.lower()))), -i)
                          for i, line in enumerate(left) if OUTCOME.search(line)
                          and not re.search(r"\bat baseline\b|baseline characteristics", line, re.I)]
            index = -max(candidates)[1] if candidates else -1
        if index < 0:
            continue
        a, b = left[index], right[index]
        if (numbers(a) != numbers(b) or len(a.split()) < 5 or len(a.split()) > 95 or
                not re.search(r"[.!?]$", a) or not re.search(r"[。！？.!?]$", b)):
            continue
        values["en." + field], values["zh." + field] = a, b
    return values
