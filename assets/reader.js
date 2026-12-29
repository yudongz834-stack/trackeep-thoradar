import { t } from './i18n.js';
import { classifyStudyDesign } from './catalog.js';

export const ROW_HEIGHT = 106;

export const ICON_PATHS = {
  star: '<path d="m12 2 3 6.5 7 1-5 5 1 7-6-3.4-6 3.4 1-7-5-5 7-1Z"/>',
  alert: '<path d="m12 3 10 18H2Z M12 9v5m0 3v.2"/>',
  search: '<circle cx="10.5" cy="10.5" r="7"/><path d="m16 16 5 5"/>',
  filter: '<path d="M3 6h6m4 0h8M3 12h11m4 0h3M3 18h3m4 0h11"/><circle cx="11" cy="6" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="8" cy="18" r="2"/>',
  swap: '<path d="M3 8h17l-4-4M21 16H4l4 4"/>',
  moon: '<path d="M20.8 14A9 9 0 0 1 10 3.2 9.1 9.1 0 1 0 20.8 14Z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
  list: '<path d="M8 5h13M8 12h13M8 19h13M3 5h.5M3 12h.5M3 19h.5" stroke-width="2.2"/>',
  book: '<path d="M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14"/>',
  sort: '<path d="M3 5h12M3 10h9M3 15h5M18 8v12l-4-4m4 4 4-4"/>',
  up: '<path d="M12 20V4m-6 6 6-6 6 6"/>',
  down: '<path d="M12 4v16m-6-6 6 6 6-6"/>',
  prev: '<path d="m14 6-6 6 6 6"/>',
  next: '<path d="m10 6 6 6-6 6"/>',
  expand: '<path d="M14 4h6v6M4 14v6h6M20 4l-6 6M4 20l6-6"/>',
  out: '<path d="M10 5H4v15h15v-6M14 4h6v6m0-6-9 9"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
  check: '<path d="m4 12 5 5L20 6"/>',
  add: '<path d="M12 4v16M4 12h16"/>',
  edit: '<path d="m4 16-1 5 5-1L21 7l-4-4L4 16Zm10-10 4 4"/>',
  target: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/><path d="M12 1v3M1 12h3m16 0h3M12 20v3"/>',
  arc: '<path d="M3 17A9 9 0 0 1 21 17M7 17a5 5 0 0 1 10 0" stroke-width="2.4"/>',
  rss: '<circle cx="6" cy="18" r="1.5" fill="currentColor" stroke="none"/><path d="M5 11a8 8 0 0 1 8 8M5 5a14 14 0 0 1 14 14"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.1 0l2.8-2.8a5 5 0 0 0-7.1-7.1L11 4.9M14 11a5 5 0 0 0-7.1 0L4.1 13.8a5 5 0 0 0 7.1 7.1L13 19.1"/>',
  copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  flag: '<path d="M5 21V4m0 0h11l-2 4 2 4H5"/>',
  back: '<path d="M19 12H5m6-6-6 6 6 6"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.08a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.08a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z"/>',
  radar: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5" opacity=".55"/><path d="M12 12V3m0 9 6-5"/>',
  chevron: '<path d="m6 9 6 6 6-6"/>'
};

export function esc(v) {
  return String(v ?? '').replace(/[&<>'"]/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
  }[c]));
}

export function icon(k) {
  return `<svg class="ico" width="17" height="17" viewBox="0 0 24 24" aria-hidden="true">${ICON_PATHS[k] || ''}</svg>`;
}

export function iconBtn(k, action, title, other = '') {
  return `<button type="button" class="icon" data-act="${esc(action)}" title="${esc(title)}" aria-label="${esc(title)}" ${other}>${icon(k)}</button>`;
}

export function safeHttpsUrl(value) {
  const s = String(value || '').trim();
  return /^https?:\/\//i.test(s) ? s : '';
}

export function displayTitle(paper, lang = 'zh') {
  if (!paper) return '—';
  const zh = typeof paper.title_zh === 'string' ? paper.title_zh.trim() : '';
  const en = typeof paper.title_en === 'string' ? paper.title_en.trim() : '';
  if (lang === 'en') return en || zh || '—';
  return zh || en || '—';
}

export function isProtocolPaper(paper) {
  const s = `${paper?.study_type_zh || ''} ${paper?.study_type_en || ''} ${paper?.title_zh || ''} ${paper?.title_en || ''}`;
  return /研究方案|试验方案|\bprotocol\b/i.test(s);
}

export function displayStudyBadge(paper, lang = 'zh') {
  if (!paper) return '';
  if (isProtocolPaper(paper)) return t('kind.badge.protocol', null, lang);
  const kindId = classifyStudyDesign(paper);
  if (kindId !== 'other') return t(`kind.badge.${kindId}`, null, lang);
  const raw = `${paper.study_type_zh || ''} ${paper.study_type_en || ''}`;
  if (/病例报告|case report/i.test(raw)) return t('kind.badge.case', null, lang);
  if (/诊断|准确性|diagnostic|accuracy/i.test(raw)) return t('kind.badge.diagnostic', null, lang);
  if (/临床试验|临床研究|[ⅠⅡⅢIV123]期|phase\s*[123i]|clinical\s*(trial|study)/i.test(raw)) {
    return t('kind.badge.trial', null, lang);
  }
  return '';
}

export function stripSectionPrefix(text) {
  return String(text || '')
    .trim()
    .replace(/^(?:研究问题|研究对象|研究设计|设计|干预与对照|干预对照|关键结果|主要结果|结果|作者结论|结论|Research question|Population|Study design|Design|Intervention(?:\s*(?:and|&)\s*comparison)?|Key findings?|Main results?|Results?|Authors['’]?\s*conclusions?|Conclusions?)[：:]\s*/i, '');
}

function evaluateStatusSide(record, peerStatus = null) {
  if (!record || typeof record !== 'object') {
    return { paused: false, kind: '', noteZh: '', noteEn: '' };
  }
  const statusObj = record.status && typeof record.status === 'object' ? record.status : null;
  const kind = String(statusObj?.kind || record.status_kind || '').trim();
  const noteZh = String(statusObj?.note || record.status_note || '').trim();
  const noteEn = String(record.status_note_en || '').trim();

  let paused = record.paused === true || record.publish_state === 'degraded';
  if (kind === 'retracted' || kind === 'concern') {
    paused = true;
  } else if (kind === 'corrected') {
    if (statusObj) {
      if (statusObj.impact_known !== true) paused = true;
    } else if (peerStatus?.kind === 'corrected') {
      if (peerStatus.impact_known !== true) paused = true;
    } else {
      paused = true;
    }
  }
  return { paused, kind, noteZh, noteEn };
}

export function isPausedPaper(paper, detail = null) {
  const detailStatus = detail?.status && typeof detail.status === 'object' ? detail.status : null;
  const paperStatus = paper?.status && typeof paper.status === 'object' ? paper.status : null;
  const paperSide = evaluateStatusSide(paper, detailStatus);
  const detailSide = evaluateStatusSide(detail, paperStatus);
  return paperSide.paused || detailSide.paused;
}

export function resolveStatusMeta(paper, detail = null, lang = 'zh') {
  const detailStatus = detail?.status && typeof detail.status === 'object' ? detail.status : null;
  const paperStatus = paper?.status && typeof paper.status === 'object' ? paper.status : null;
  const paperSide = evaluateStatusSide(paper, detailStatus);
  const detailSide = evaluateStatusSide(detail, paperStatus);
  const paused = paperSide.paused || detailSide.paused;

  let kind = 'ok';
  let noteZh = '';
  let noteEn = '';
  if (paused) {
    if (paperSide.paused && !detailSide.paused) {
      kind = paperSide.kind || 'ok';
      noteZh = paperSide.noteZh || detailSide.noteZh;
      noteEn = paperSide.noteEn || detailSide.noteEn;
    } else if (detailSide.paused && !paperSide.paused) {
      kind = detailSide.kind || 'ok';
      noteZh = detailSide.noteZh || paperSide.noteZh;
      noteEn = detailSide.noteEn || paperSide.noteEn;
    } else {
      const rank = k => (k === 'retracted' ? 3 : k === 'concern' ? 2 : k === 'corrected' ? 1 : 0);
      const preferPaper = rank(paperSide.kind) > rank(detailSide.kind);
      kind = (preferPaper ? paperSide.kind : detailSide.kind) || paperSide.kind || detailSide.kind || 'ok';
      noteZh = (preferPaper ? (paperSide.noteZh || detailSide.noteZh) : (detailSide.noteZh || paperSide.noteZh));
      noteEn = (preferPaper ? (paperSide.noteEn || detailSide.noteEn) : (detailSide.noteEn || paperSide.noteEn));
    }
  } else {
    kind = detailSide.kind || paperSide.kind || 'ok';
    noteZh = detailSide.noteZh || paperSide.noteZh;
    noteEn = paperSide.noteEn || detailSide.noteEn;
  }

  let labelKey = 'status.ok';
  if (kind === 'retracted') labelKey = 'status.retracted';
  else if (kind === 'concern') labelKey = 'status.concern';
  else if (kind === 'corrected') labelKey = paused ? 'status.corrected' : 'status.correctedOk';
  else if (paused) labelKey = 'list.pausedAlert';

  const note = lang === 'en' ? (noteEn || noteZh) : (noteZh || noteEn);
  return {
    kind,
    paused,
    label: t(labelKey, null, lang),
    note,
    noticeUrl: safeHttpsUrl(detail?.notice_url || paper?.notice_url || '')
  };
}

export const SITE_ORIGIN = 'https://thoradar.online';

export function extractPmid(paper) {
  const rawPmid = String(paper?.pmid ?? '').trim();
  if (/^\d+$/.test(rawPmid)) return rawPmid;
  const rawId = String(paper?.id ?? '').trim().replace(/^pmid_/i, '');
  if (/^\d+$/.test(rawId)) return rawId;
  return '';
}

export function canonicalPaperUrl(paper) {
  const id = extractPmid(paper) || String(paper?.id ?? '').trim();
  return id ? `${SITE_ORIGIN}/#pmid=${encodeURIComponent(id)}` : `${SITE_ORIGIN}/`;
}

function firstTakeawaySentence(text, maxLen = 220) {
  const cleaned = String(text || '')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/^(?:关键结果|结果|作者结论|结论|Key findings|Results|Authors['’]?\s*conclusions?|Conclusions?)[：:]\s*/i, '');
  if (!cleaned) return '';

  // Split only at CJK sentence endings or ASCII .!? not inside decimals or common abbreviations.
  const sentences = [];
  const endRe = /[。！？]|(?<!\b(?:vs|al|Fig|No|Dr|St|Mr|Ms|Prof|etc|e\.g|i\.e))[.!?](?=\s|$)/gi;
  let start = 0;
  let m;
  while ((m = endRe.exec(cleaned)) !== null) {
    const end = m.index + m[0].length;
    const part = cleaned.slice(start, end).trim();
    if (part) sentences.push(part);
    start = end;
    if (sentences.length >= 2) break;
  }
  if (sentences.length < 2 && start < cleaned.length) {
    const tail = cleaned.slice(start).trim();
    if (tail) sentences.push(tail);
  }

  let out = sentences[0] || cleaned;
  // If the first sentence is a very brief sample-size lead-in (e.g. "共570例患者接受治疗。"), attach sentence 2 when it fits.
  if (out.length < 24 && sentences[1] && out.length + sentences[1].length + 1 <= maxLen) {
    const joiner = /[\u4e00-\u9fff。！？]$/.test(out) ? '' : ' ';
    out = `${out}${joiner}${sentences[1]}`;
  }
  if (out.length > maxLen) {
    out = `${out.slice(0, maxLen - 1).trimEnd()}…`;
  }
  return out;
}

export function buildPaperBriefText(paper, detail = null, lang = 'zh') {
  if (!paper) return '';
  const m = buildDetailModel(paper, detail, lang);
  const pmid = extractPmid(paper) || String(paper.id || '').trim();
  const pubmedUrl = m.paperUrl || (/^\d+$/.test(pmid) ? `https://pubmed.ncbi.nlm.nih.gov/${pmid}/` : '');

  if (m.paused) {
    const note = m.status.note || t('detail.pausedFallback', null, lang);
    const lines = [
      `[Thoradar] ${m.title}`,
      lang === 'en'
        ? `Publication alert (paused): ${m.status.label}${note ? ` — ${note}` : ''}`
        : `停读警示：${m.status.label}${note ? ` — ${note}` : ''}`
    ];
    if (pubmedUrl) lines.push(lang === 'en' ? `PubMed: ${pubmedUrl}` : `原文：${pubmedUrl}`);
    if (m.status.noticeUrl) lines.push(lang === 'en' ? `Notice: ${m.status.noticeUrl}` : `通知：${m.status.noticeUrl}`);
    return lines.join('\n');
  }

  const journal = String(paper.journal_abbr || paper.journal_full || '—').trim();
  const tier = String(paper.tier || '').trim().toUpperCase();
  const dateStr = String(paper.briefing_date || paper.pub_date || '—').trim();
  const rawTakeaway = m.sections.find(s => s.key === 'results')?.text
    || m.sections.find(s => s.key === 'conclusion')?.text
    || '';
  const takeaway = firstTakeawaySentence(rawTakeaway);
  const shareUrl = canonicalPaperUrl(paper);

  if (lang === 'en') {
    const lines = [
      `[Thoradar] ${m.title}`,
      `Journal: ${journal}${tier ? ` (Tier ${tier})` : ''} | Scanned: ${dateStr}${pmid ? ` | PMID ${pmid}` : ''}`
    ];
    if (takeaway) lines.push(`Key point: ${takeaway}`);
    lines.push(`Read: ${shareUrl}`);
    if (pubmedUrl) lines.push(`PubMed: ${pubmedUrl}`);
    return lines.join('\n');
  }

  const lines = [
    `【Thoradar】${m.title}`,
    `期刊：${journal}${tier ? `（${tier} 档）` : ''}｜收录日：${dateStr}${pmid ? `｜PMID ${pmid}` : ''}`
  ];
  if (takeaway) lines.push(`要点：${takeaway}`);
  lines.push(`精读：${shareUrl}`);
  if (pubmedUrl) lines.push(`原文：${pubmedUrl}`);
  return lines.join('\n');
}

export function buildIssueReportText(paper, lang = 'zh') {
  const pmid = extractPmid(paper) || String(paper?.id || 'unknown').trim();
  const journal = String(paper?.journal_abbr || paper?.journal_full || '—').trim();
  const dateStr = String(paper?.briefing_date || paper?.pub_date || '—').trim();
  if (lang === 'en') {
    return `[Thoradar Report] PMID:${pmid} | ${journal} | ${dateStr} | Issue (translation/category/retraction): `;
  }
  return `[Thoradar 报错] PMID:${pmid} | ${journal} | ${dateStr} | 问题（错译/错分类/撤稿漏标）：`;
}

export function isStaleReportPaper(paper) {
  return paper?.status_stale === true
    || paper?.status_kind === 'unknown'
    || paper?.status?.stale === true
    || paper?.status?.kind === 'unknown';
}

export function summarizeReportPayload(payload) {
  if (!payload || typeof payload !== 'object' || !Array.isArray(payload.papers)) return null;
  const papers = payload.papers.filter(p => p && typeof p === 'object');
  const dirCounts = Object.create(null);
  let pausedCount = 0;
  let staleCount = 0;
  const eligible = [];

  for (const p of papers) {
    const cat = String(p.category || 'other');
    dirCounts[cat] = (dirCounts[cat] || 0) + 1;
    if (isPausedPaper(p)) {
      pausedCount++;
      continue;
    }
    const hasStatusField = p.paused === false
      || (p.status && typeof p.status.kind === 'string' && p.status.kind.trim() !== '')
      || (typeof p.status_kind === 'string' && p.status_kind.trim() !== '');
    if (isStaleReportPaper(p) || !hasStatusField) {
      staleCount++;
      continue;
    }
    eligible.push(p);
  }

  eligible.sort((a, b) => {
    const sa = Number.isFinite(Number(a.score_total)) ? Number(a.score_total) : -Infinity;
    const sb = Number.isFinite(Number(b.score_total)) ? Number(b.score_total) : -Infinity;
    if (sb !== sa) return sb - sa;
    const da = String(a.briefing_date || '');
    const db = String(b.briefing_date || '');
    if (da !== db) return da < db ? 1 : -1;
    const pa = extractPmid(a) || String(a.id || '');
    const pb = extractPmid(b) || String(b.id || '');
    return pa < pb ? -1 : (pa > pb ? 1 : 0);
  });

  const countNum = Number(payload.count);
  return {
    period: String(payload.period || ''),
    periodStart: String(payload.period_start || ''),
    periodEnd: String(payload.period_end || ''),
    generatedAt: String(payload.generated_at || ''),
    totalCount: Number.isFinite(countNum) ? countNum : papers.length,
    pausedCount,
    staleCount,
    dirCounts,
    topPapers: eligible.slice(0, 10)
  };
}

function sourceUrl(value, fallback) {
  const url = safeHttpsUrl(value);
  // Check the raw authority too: some browsers accept (or strip) spaces and tabs.
  const authority = /^https?:\/\/([^/?#]*)/i.exec(url)?.[1];
  if (!authority || /[\s\x00-\x1f\x7f\\%@]/.test(authority) || !URL.canParse(url)) return fallback;
  const host = new URL(url).hostname;
  if (host.startsWith('[')) return url; // IPv6 was validated by the URL parser.
  const labels = host.replace(/\.$/, '').split('.');
  return host.length <= 254 && labels.every(label => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(label))
    ? url : fallback;
}

export function buildDetailModel(paper, detail = null, lang = 'zh') {
  if (!paper) return null;
  const status = resolveStatusMeta(paper, detail, lang);
  const title = displayTitle(paper, lang);
  const titleEn = typeof paper.title_en === 'string' ? paper.title_en.trim() : '';
  const originalTitle = lang === 'zh' && titleEn && titleEn !== title ? titleEn : '';

  const absZh = typeof detail?.abstract_zh === 'string' ? detail.abstract_zh.trim() : '';
  const absEn = typeof detail?.abstract_en === 'string' ? detail.abstract_en.trim() : '';
  const abstract = lang === 'en' ? (absEn || absZh) : (absZh || absEn);

  const sections = [];
  if (!status.paused && detail) {
    const suffix = lang === 'en' ? '_en' : '_zh';
    const altSuffix = lang === 'en' ? '_zh' : '_en';
    const defs = [
      ['results', 'detail.results'],
      ['conclusion', 'detail.conclusion'],
      ['pico_p', 'detail.picoP'],
      ['pico_ic', 'detail.picoIc']
    ];
    for (const [base, key] of defs) {
      const rawVal = (typeof detail[base + suffix] === 'string' && detail[base + suffix].trim())
        || (typeof detail[base + altSuffix] === 'string' && detail[base + altSuffix].trim())
        || '';
      const val = stripSectionPrefix(rawVal);
      if (val) {
        sections.push({ key: base, label: t(key, null, lang), text: val });
      }
    }
  }

  const doi = typeof detail?.doi === 'string' ? detail.doi.trim() : '';
  const studyType = lang === 'en'
    ? (paper.study_type_en || paper.study_type_zh || '')
    : (paper.study_type_zh || paper.study_type_en || '');
  const zone = lang === 'en'
    ? (paper.zone_en || paper.zone_zh || '')
    : (paper.zone_zh || paper.zone_en || '');

  return {
    id: paper.id,
    pmid: paper.pmid || '',
    paused: status.paused,
    status,
    title,
    originalTitle,
    abstract,
    abstractZh: absZh,
    abstractEn: absEn,
    sections,
    studyType,
    zone,
    paperUrl: sourceUrl(detail?.url, /^[1-9]\d*$/.test(paper.pmid) ? `https://pubmed.ncbi.nlm.nih.gov/${paper.pmid}/` : ''),
    doiUrl: doi ? `https://doi.org/${encodeURIComponent(doi)}` : '',
    trialUrl: sourceUrl(detail?.trial_url, /^NCT\d{8}$/.test(paper.nct_id) ? `https://clinicaltrials.gov/study/${paper.nct_id}` : ''),
    authors: detail?.authors || '',
    affiliation: detail?.affiliation_highlight || ''
  };
}

export function renderStarButton(paper, isSaved, lang = 'zh') {
  const txt = isSaved ? t('detail.starRemove', null, lang) : t('detail.starAdd', null, lang);
  return `<button type="button" class="icon star ${isSaved ? 'active' : ''}" data-star="${esc(paper.id)}" aria-pressed="${isSaved}" aria-label="${esc(txt)}" title="${esc(txt)}">${isSaved ? '★' : '☆'}</button>`;
}

export function renderSwitcher(items, activeIndex, dataName) {
  return `<div class="seg">${items.map((s, i) => `<button type="button" data-${dataName}="${i}" class="${i === activeIndex ? 'on' : ''}" aria-pressed="${i === activeIndex}">${esc(s)}</button>`).join('')}</div>`;
}

export function renderEmptyState({ filters, mine, hasDirs, journalLimitZero = false, query = '', days = 90, lang = 'zh' }) {
  const msg = journalLimitZero
    ? t('list.emptyNoJournals', null, lang)
    : (filters?.saved
      ? t('list.emptySaved', null, lang)
      : (mine && !hasDirs ? t('list.emptyMine', null, lang) : t('list.emptyMatch', null, lang)));
  const hasQueryExpand = Boolean(String(query || '').trim()) && days < 90;
  return `<div class="empty">${icon('search')}<span>${esc(msg)}</span>
    <div class="row" style="justify-content:center;flex-wrap:wrap">
      ${journalLimitZero
        ? `<button type="button" class="btn accent" data-act="go-journals">${esc(t('list.setupJournals', null, lang))}</button><button type="button" class="btn" data-act="clear-journal-limit">${esc(t('list.disableJournalLimit', null, lang))}</button>`
        : `${hasQueryExpand ? `<button type="button" class="btn accent" data-act="expand-90d">${esc(t('list.expand90d', null, lang))}</button>` : ''}<button type="button" class="btn" data-act="show-all">${esc(t('list.showAll', null, lang))}</button>`
      }
    </div>
    ${mine && !journalLimitZero ? `<button type="button" class="link" data-view="2">${esc(t('list.setupTopics', null, lang))}</button>` : ''}
  </div>`;
}

export function renderWarningCard(paper, detail = null, lang = 'zh') {
  const st = resolveStatusMeta(paper, detail, lang);
  const note = st.note || t('detail.pausedFallback', null, lang);
  const link = st.noticeUrl
    ? ` <a href="${esc(st.noticeUrl)}" target="_blank" rel="noopener noreferrer">${esc(t('detail.notice', null, lang))} ${icon('out')}</a>`
    : '';
  return `<div class="warning" role="alert"><b>${icon('alert')}${esc(t('detail.pausedTitle', null, lang))}</b>${esc(note)}${link}</div>`;
}

export function renderShardBanner({ shardLoading, failedShards, releaseChanged, days, lang }) {
  if (shardLoading) {
    return `<div class="shard-banner" role="status"><span>${esc(t('shard.loading', { days }, lang))}</span></div>`;
  }
  if (!failedShards.length) return '';
  return `<div class="shard-banner error" role="alert"><span>${esc(t(releaseChanged ? 'shard.changed' : 'shard.error', { shard: failedShards.join(', ') }, lang))}</span><button type="button" class="link" data-act="retry-shards">${esc(t('shard.retry', null, lang))}</button></div>`;
}

export function renderDirectory({
  desk = false,
  list = [],
  pool = [],
  readIds = new Set(),
  filters = {},
  sortBy = 'score',
  sectionName = '',
  mine = false,
  hasDirs = true,
  journalLimitZero = false,
  query = '',
  shardLoading = false,
  failedShards = [],
  releaseChanged = false,
  days = 1,
  lang = 'zh'
}) {
  const nread = pool.filter(p => readIds.has(p.id)).length;
  const sortLabel = sortBy === 'score' ? t('list.sortScore', null, lang) : t('list.sortDate', null, lang);
  const sectionBtn = sectionName
    ? `<button type="button" class="spaced current-dir" data-act="reset-dir">${esc(sectionName)} ${icon('close')}</button>`
    : '';

  const shardBanner = renderShardBanner({ shardLoading, failedShards, releaseChanged, days, lang });

  const folderHtml = desk
    ? `<div class="progress">
        <div class="seg">
          ${[
            [!filters.unread && !filters.saved, t('list.folderAll', null, lang)],
            [Boolean(filters.unread), t('list.folderUnread', null, lang)],
            [Boolean(filters.saved), t('list.folderSaved', null, lang)]
          ].map(([on, name], i) => `<button type="button" data-folder="${i}" class="${on ? 'on' : ''}" aria-pressed="${on}">${esc(name)}</button>`).join('')}
        </div>
        <div class="spaced"><span>${esc(t('list.readProgress', null, lang))}</span><span class="mono">${nread} / ${pool.length}</span></div>
        <div class="progress-track"><div style="width:${(nread * 100) / (pool.length || 1)}%"></div></div>
      </div>`
    : '';

  return `<aside class="rail${desk ? '' : ' panel'}">
    <div class="head spaced">
      <h2 class="row heading">${icon('list')}${esc(t('list.title', null, lang))}<span class="chip">${list.length}</span></h2>
      <button type="button" class="sort row" data-act="sort" title="${esc(t('list.sortTip', null, lang))}">${esc(sortLabel)}${icon('sort')}</button>
    </div>
    ${sectionBtn}
    ${shardBanner}
    ${folderHtml}
    <div class="vlist" tabindex="0" aria-label="${esc(t('list.aria', null, lang))}">
      ${list.length ? `<div class="track" style="height:${list.length * ROW_HEIGHT + 16}px"></div>` : renderEmptyState({ filters, mine, hasDirs, journalLimitZero, query, days, lang })}
    </div>
    ${list.length ? `<div class="rail-foot spaced"><span id="position" class="mono"></span><div class="group">${iconBtn('up', 'page-up', t('list.pageUp', null, lang))}${iconBtn('down', 'page-down', t('list.pageDown', null, lang))}</div></div>` : ''}
  </aside>`;
}

export function renderDirectoryItem(p, i, { currentId, readIds, savedIds, lang = 'zh' }) {
  const isRead = readIds.has(p.id);
  const isSel = p.id === currentId;
  const isSaved = savedIds.has(p.id);
  const kindId = classifyStudyDesign(p);
  const kindLabel = t(`kind.short.${kindId}`, null, lang);
  const titleText = displayTitle(p, lang);
  const dateShort = String(p.briefing_date || '').slice(5).replace('-', '.');
  const tier = esc(p.tier || '');
  return `<div class="item ${isRead ? 'seen' : ''} ${isSel ? 'sel' : ''}" style="top:${i * ROW_HEIGHT + 8}px">
    <button type="button" class="entry" data-id="${esc(p.id)}" title="${esc(titleText)}" aria-pressed="${isSel}">
      <span class="issue"><span class="tier ${tier}">${tier}</span><strong>${esc(p.journal_abbr || p.journal_full || '—')}</strong></span>
      <span class="shorttitle">${esc(titleText)}</span>
      <span class="itemfoot">
        <span class="mono" title="${esc(t('list.scanDate', null, lang))}">${esc(dateShort)}</span>·
        <span class="mini ${p.paused ? 'alert' : ''}">${esc(p.paused ? t('list.pausedAlert', null, lang) : kindLabel)}</span>
        ${isRead ? icon('check') : ''}
        <b>${esc(p.score_total ?? '—')}</b>
      </span>
    </button>
    ${renderStarButton(p, isSaved, lang)}
  </div>`;
}

export function renderVisibleRows({
  list = [],
  currentId = '',
  readIds = new Set(),
  savedIds = new Set(),
  lang = 'zh',
  force = false,
  root = typeof document !== 'undefined' ? document : null
}) {
  if (!root) return;
  const sc = root.querySelector('.vlist');
  const track = root.querySelector('.track');
  if (!sc || !track) return;
  const top = sc.scrollTop - 8;
  const first = Math.max(0, Math.floor(top / ROW_HEIGHT));
  const last = Math.min(list.length, Math.ceil((top + (sc.clientHeight || 640)) / ROW_HEIGHT));
  const start = Math.max(first - 2, 0);
  const end = Math.min(last + 2, list.length);
  const bounds = `${start}/${end}`;
  const firstFull = Math.max(0, Math.ceil(top / ROW_HEIGHT));
  if (force || track.dataset.bounds !== bounds) {
    const rows = (from, to) => list.slice(from, to)
      .map((p, idx) => renderDirectoryItem(p, from + idx, { currentId, readIds, savedIds, lang }))
      .join('');
    const [prevStart, prevEnd] = (track.dataset.bounds || '0/0').split('/').map(Number);
    // Mount replacements before retiring the old range, even across a large scroll jump.
    const active = root.activeElement;
    const old = Array.from(track.children);
    const replace = force || start >= prevEnd || end <= prevStart;
    const retiring = old.filter((_, i) => replace || prevStart + i < start || prevStart + i >= end);
    if (replace) {
      track.insertAdjacentHTML('beforeend', rows(start, end));
    } else {
      if (start < prevStart) track.insertAdjacentHTML('afterbegin', rows(start, prevStart));
      if (end > prevEnd) track.insertAdjacentHTML('beforeend', rows(prevEnd, end));
    }
    if (retiring.some(row => row.contains(active))) {
      const selector = active.matches('[data-star]') ? '[data-star]' : '.entry';
      const mounted = Array.from(track.children).filter(row => !retiring.includes(row));
      const oldIndex = prevStart + old.indexOf(active.closest('.item'));
      // Keep the same visible slot on a jump, or the nearest full row on a gradual scroll.
      const slot = oldIndex - Number(track.dataset.firstFull || 0);
      const high = Math.min(end - 1, Math.floor((top + sc.clientHeight) / ROW_HEIGHT) - 1);
      const target = Math.max(firstFull, Math.min(firstFull + slot, high));
      mounted[target - start]?.querySelector(selector)?.focus({ preventScroll: true });
    }
    for (const row of retiring) row.remove();
    track.dataset.bounds = bounds;
  }
  track.dataset.firstFull = firstFull;
  const pos = root.querySelector('#position');
  // Count the first row whose upper half has not scrolled out of view.
  const legible = Math.max(0, Math.ceil(top / ROW_HEIGHT - 0.5));
  if (pos) pos.textContent = `${Math.min(legible + 1, list.length)} – ${Math.max(last, Math.min(1, list.length))} / ${list.length}`;
}

export function revealSelectedRow(list, currentId, root = typeof document !== 'undefined' ? document : null) {
  if (!root || !currentId) return;
  const sc = root.querySelector('.vlist');
  if (!sc) return;
  const idx = list.findIndex(p => p.id === currentId);
  if (idx < 0) return;
  const y = idx * ROW_HEIGHT + 8;
  if (y < sc.scrollTop || y + ROW_HEIGHT > sc.scrollTop + sc.clientHeight) {
    sc.scrollTop = Math.max(0, y - sc.clientHeight / 2 + ROW_HEIGHT / 2);
  }
}

function renderMarkReadButton(isRead, desk, lang) {
  const txt = isRead ? t('detail.markUnread', null, lang) : t('detail.markRead', null, lang);
  const label = desk ? (isRead ? t('detail.read', null, lang) : txt) : '';
  return `<button type="button" class="read-mark ${desk ? 'btn' : 'icon'}" data-act="toggle-read" title="${esc(txt)}" aria-label="${esc(txt)}" aria-pressed="${isRead}">${icon('check')}${esc(label)}</button>`;
}

export function renderStreamCard(p, { currentId, readIds, savedIds, lang = 'zh' }) {
  const isRead = readIds.has(p.id);
  const isSel = p.id === currentId;
  const isSaved = savedIds.has(p.id);
  const badge = p.paused ? t('list.pausedAlert', null, lang) : displayStudyBadge(p, lang);
  const titleText = displayTitle(p, lang);
  const dateShort = String(p.briefing_date || '').slice(5).replace('-', '.');
  const tier = esc(p.tier || '');
  const isProto = !p.paused && isProtocolPaper(p);
  return `<div class="stream-item ${isRead ? 'seen' : ''} ${isSel ? 'sel' : ''}">
    <button type="button" class="stream-card" data-id="${esc(p.id)}" aria-pressed="${isSel}">
      <span class="card-meta">
        ${tier ? `<span class="tier ${tier}">${tier}</span>` : ''}
        <strong class="card-journal">${esc(p.journal_abbr || p.journal_full || '—')}</strong>
        <span class="mono card-date">${esc(dateShort)}</span>
        ${badge ? `<span class="card-kind ${p.paused ? 'is-alert' : (isProto ? 'is-proto' : '')}">${esc(badge)}</span>` : ''}
        ${isRead ? `<span class="card-read" aria-hidden="true">${icon('check')}</span>` : ''}
      </span>
      <span class="card-title">${esc(titleText)}</span>
    </button>
    ${renderStarButton(p, isSaved, lang)}
  </div>`;
}

export function renderStreamList({
  list = [],
  currentId = '',
  readIds = new Set(),
  savedIds = new Set(),
  anchorDate = '',
  days = 7,
  sortBy = 'date',
  limit = 60,
  filters = {},
  journalLimitZero = false,
  query = '',
  shardLoading = false,
  failedShards = [],
  releaseChanged = false,
  lang = 'zh'
}) {
  const shardBanner = renderShardBanner({ shardLoading, failedShards, releaseChanged, days, lang });
  if (!list.length) {
    return `${shardBanner}${renderEmptyState({ filters, mine: false, hasDirs: true, journalLimitZero, query, days, lang })}`;
  }

  const visible = list.slice(0, limit);
  const remaining = Math.max(0, list.length - visible.length);
  const showDateGroups = sortBy === 'date' && days > 1 && Boolean(anchorDate);
  let html = shardBanner;

  if (showDateGroups) {
    const todayTotal = list.filter(p => p.briefing_date === anchorDate).length;
    const earlierTotal = list.length - todayTotal;
    const todayShown = visible.filter(p => p.briefing_date === anchorDate);
    const earlierShown = visible.filter(p => p.briefing_date !== anchorDate);
    if (todayShown.length) {
      html += `<div class="stream-group-head"><span>${esc(t('list.todayGroup', { n: todayTotal }, lang))}</span><span class="mono muted">${esc(String(anchorDate).replaceAll('-', '.'))}</span></div>`;
      html += todayShown.map(p => renderStreamCard(p, { currentId, readIds, savedIds, lang })).join('');
    }
    if (earlierShown.length) {
      html += `<div class="stream-group-head"><span>${esc(t('list.earlierGroup', { days: Math.max(1, days - 1), n: earlierTotal }, lang))}</span></div>`;
      html += earlierShown.map(p => renderStreamCard(p, { currentId, readIds, savedIds, lang })).join('');
    }
  } else {
    html += visible.map(p => renderStreamCard(p, { currentId, readIds, savedIds, lang })).join('');
  }

  if (remaining > 0) {
    html += `<div class="stream-more"><button type="button" class="btn" data-act="load-more">${esc(t('list.loadMore', { n: remaining }, lang))}</button></div>`;
  }
  return html;
}

export function renderAbstractsSection(paper, detail, absLang = 'zh', lang = 'zh', forceOpen = false) {
  if (!detail || (!detail.abstract_zh && !detail.abstract_en)) return '';
  const paused = isPausedPaper(paper, detail);
  const openAttr = (forceOpen || paused) ? ' open' : '';
  const both = absLang === 'both';
  const langs = both ? ['zh', 'en'] : [absLang];
  const pausedLine = paused
    ? `<div class="warning" style="padding:8px 12px;margin:10px 0 4px;font-size:12px" role="note">${esc(t('detail.pausedAbsReminder', null, lang))}</div>`
    : '';
  return `<section class="abs" data-abs-id="${esc(paper.id)}">
    <details class="abs-fold"${openAttr}>
      <summary class="abs-summary">
        <span class="abs-summary-title">${esc(t('detail.absToggle', null, lang))}</span>
        <span class="muted abs-summary-hint">${esc(t('detail.absExpandHint', null, lang))}</span>
      </summary>
      <div class="abs-body">
        <div class="abs-bar">
          ${renderSwitcher([t('detail.absZh', null, lang), t('detail.absEn', null, lang), t('detail.absBoth', null, lang)], ['zh', 'en', 'both'].indexOf(absLang), 'abstract')}
        </div>
        ${pausedLine}
        <div class="${both ? 'parallel' : ''}">
          ${langs.map(l => `<section lang="${l}">${both ? `<h4 class="eyebrow">${l === 'zh' ? '中文' : 'English'}</h4>` : ''}<p>${esc(detail[`abstract_${l}`] || t('detail.absUnavailable', null, lang))}</p></section>`).join('')}
        </div>
      </div>
    </details>
  </section>`;
}

export function renderFolio({
  desk = true,
  paper = null,
  detail = null,
  list = [],
  detailLoading = false,
  detailError = false,
  readIds = new Set(),
  savedIds = new Set(),
  absLang = 'zh',
  lang = 'zh',
  filters = {},
  mine = false,
  hasDirs = true,
  journalLimitZero = false,
  query = '',
  days = 7
}) {
  const idx = paper ? list.findIndex(p => p.id === paper.id) : -1;
  const isRead = paper ? readIds.has(paper.id) : false;
  const isSaved = paper ? savedIds.has(paper.id) : false;
  const emptyHtml = renderEmptyState({ filters, mine, hasDirs, journalLimitZero, query, days, lang });

  let bodyHtml = '';
  let m = null;
  if (paper) {
    m = buildDetailModel(paper, detail, lang);
    const studyBadge = displayStudyBadge(paper, lang);
    const isProto = !m.paused && isProtocolPaper(paper);
    const tier = esc(paper.tier || '');
    const showLinks = Boolean(detail) || (!detailError && !detailLoading);
    const pmidLink = showLinks && m.paperUrl && paper.pmid
      ? ` · <a href="${esc(m.paperUrl)}" target="_blank" rel="noopener noreferrer">PMID ${esc(paper.pmid)}${icon('out')}</a>` : '';
    const ifText = paper.if_val != null && paper.if_val !== '' ? ` · IF ${esc(paper.if_val)}` : '';
    const scoreText = paper.score_total != null ? ` · ${esc(t('detail.score', null, lang))} ${esc(paper.score_total)}` : '';

    const citationHtml = `<div class="citation">
      <div class="citation-top row">
        <div class="citation-journal">
          <div class="jname" title="${esc(paper.journal_full || paper.journal_abbr)}">${tier ? `<span class="tier ${tier}">${tier}</span>` : ''}${esc(paper.journal_abbr || paper.journal_full || '—')}</div>
          <div class="metadata">
            <span>${esc(paper.pub_date || paper.briefing_date || '—')}</span>${ifText ? `<span class="mono">${ifText}</span>` : ''}${pmidLink ? `<span class="mono">${pmidLink}</span>` : ''}${scoreText ? `<span class="mono muted">${scoreText}</span>` : ''}
          </div>
        </div>
        <div class="head-actions group">
          ${renderStarButton(paper, isSaved, lang)}
          ${renderMarkReadButton(isRead, true, lang)}
        </div>
      </div>
    </div>`;

    const tagsParts = [];
    if (studyBadge) tagsParts.push(`<span class="badge ${isProto ? 'is-proto' : ''}" title="${esc(m.studyType)}">${esc(studyBadge)}</span>`);
    if (showLinks && paper.nct_id && m.trialUrl) {
      tagsParts.push(`<a href="${esc(m.trialUrl)}" target="_blank" rel="noopener noreferrer" class="badge mono">${esc(paper.nct_id)}${icon('out')}</a>`);
    }
    const tagsHtml = tagsParts.length ? `<div class="tags">${tagsParts.join('')}</div>` : '';
    const authorsHtml = m.authors ? `<p class="byline">${esc(m.authors)}</p>` : '';

    let interpHtml = '';
    if (m.paused) {
      interpHtml = renderWarningCard(paper, detail, lang);
    } else if (detailLoading && !detail) {
      interpHtml = `<div class="note" role="status">${esc(t('detail.loading', null, lang))}</div>`;
    } else if (!detail && !detailError) {
      interpHtml = `<div class="note">${esc(t('detail.citationOnly', null, lang))}</div>`;
    } else if (detail) {
      const protoBanner = isProto
        ? `<div class="proto-notice">${esc(t('detail.protocolNoResults', null, lang))}</div>`
        : '';
      const blocks = [
        ['results', 'detail.results'],
        ['conclusion', 'detail.conclusion'],
        ['pico_p', 'detail.picoP'],
        ['pico_ic', 'detail.picoIc']
      ];
      interpHtml = `<div class="interpretation">${protoBanner}${blocks.map(([key, i18nKey]) => {
        const sec = m.sections.find(s => s.key === key);
        if (!sec) return '';
        return `<section class="${key}"><h3>${esc(t(i18nKey, null, lang))}</h3><p>${esc(sec.text)}</p></section>`;
      }).join('')}</div>`;
    }

    if (detailError && !detail) {
      interpHtml += `<div class="note" role="alert">${esc(t(detailError === 'changed' ? 'shard.changed' : 'detail.loadFail', null, lang))} <button type="button" class="link" data-act="retry-detail">${esc(t('detail.retry', null, lang))}</button></div>`;
    }

    const externalSources = [
      showLinks && m.paperUrl ? `<a href="${esc(m.paperUrl)}" target="_blank" rel="noopener noreferrer">PubMed ${icon('out')}</a>` : '',
      m.doiUrl ? `<a href="${esc(m.doiUrl)}" target="_blank" rel="noopener noreferrer">DOI ${icon('out')}</a>` : '',
      m.status.noticeUrl ? `<a href="${esc(m.status.noticeUrl)}" target="_blank" rel="noopener noreferrer">${esc(t('detail.notice', null, lang))} ${icon('out')}</a>` : ''
    ].filter(Boolean);

    const sourcesHtml = `<div class="sources">
      ${externalSources.join('')}
      ${externalSources.length ? '<span class="sources-sep" aria-hidden="true"></span>' : ''}
      <button type="button" class="source-act" data-act="copy-link">${icon('link')}${esc(t('detail.copyLink', null, lang))}</button>
      <button type="button" class="source-act" data-act="copy-brief">${icon('copy')}${esc(t('detail.copyBrief', null, lang))}</button>
      <button type="button" class="source-act muted-act" data-act="report-issue">${icon('flag')}${esc(t('detail.reportIssue', null, lang))}</button>
    </div>`;

    const isLast = idx >= list.length - 1;
    const nextLabel = isLast
      ? (isRead ? t('detail.read', null, lang) : t('detail.markRead', null, lang))
      : (isRead ? t('detail.nextArrow', null, lang) : t('detail.readAndNext', null, lang));

    const footNavHtml = `<div class="foot-nav">
      <button type="button" class="btn" data-act="prev" ${idx <= 0 ? 'disabled' : ''}>${esc(t('detail.prevArrow', null, lang))}</button>
      <button type="button" class="btn accent" data-act="read-next" ${isRead && isLast ? 'disabled' : ''}>${esc(nextLabel)}</button>
    </div>`;

    const absForceOpen = m.paused || m.sections.length === 0;
    bodyHtml = `<div class="paper-body" data-paper="${esc(paper.id)}">
      ${citationHtml}
      <h1 class="article-title">${esc(m.title)}</h1>
      ${tagsHtml}
      ${authorsHtml}
      ${interpHtml}
      ${renderAbstractsSection(paper, detail, absLang, lang, absForceOpen)}
      ${sourcesHtml}
      ${footNavHtml}
    </div>`;
  }

  let marginHtml = '';
  if (paper && m) {
    const anchors = [['citation', t('detail.tocCitation', null, lang)]];
    if (m.paused) anchors.push(['warning', t('detail.tocWarning', null, lang)]);
    else if (detail) {
      if (m.sections.some(s => s.key === 'results')) anchors.push(['results', t('detail.results', null, lang)]);
      if (m.sections.some(s => s.key === 'conclusion')) anchors.push(['conclusion', t('detail.conclusionShort', null, lang)]);
      if (m.sections.some(s => s.key === 'pico_p')) anchors.push(['pico_p', t('detail.picoP', null, lang)]);
      if (m.sections.some(s => s.key === 'pico_ic')) anchors.push(['pico_ic', t('detail.picoIcShort', null, lang)]);
    }
    if (detail && (detail.abstract_zh || detail.abstract_en)) anchors.push(['abs', t('detail.tocAbstract', null, lang)]);
    anchors.push(['sources', t('detail.tocSources', null, lang)]);

    marginHtml = `<aside class="margin">
      <span class="counter"><b>${String(idx + 1).padStart(2, '0')}</b> / ${list.length}</span>
      <div class="paper-progress"><i></i></div>
      ${anchors.map(([cls, lbl]) => `<button type="button" data-jump="${cls}">${esc(lbl)}</button>`).join('')}
      <div class="rule"></div>
      <div class="group">
        ${iconBtn('prev', 'prev', t('detail.prev', null, lang), idx <= 0 ? 'disabled' : '')}
        ${iconBtn('next', 'next', t('detail.next', null, lang), idx >= list.length - 1 ? 'disabled' : '')}
      </div>
    </aside>`;
  }

  const backBtn = `<button type="button" class="mobile-back-list" data-act="back-to-list" title="${esc(t('detail.backToListTip', null, lang))}" aria-label="${esc(t('detail.backToListTip', null, lang))}">${icon('back')}<span>${esc(t('detail.back', null, lang))}</span></button>`;
  const mobileBar = paper
    ? `<div class="reader-bar">
        <div class="row">${backBtn}<span class="mono muted">${String(idx + 1).padStart(2, '0')} / ${list.length}</span></div>
        <div class="group">${renderStarButton(paper, isSaved, lang)}${renderMarkReadButton(isRead, false, lang)}</div>
      </div>`
    : `<div class="reader-bar"><div class="row">${backBtn}</div></div>`;

  return `<article class="folio">${mobileBar}<div class="paper-scroll" tabindex="0">${paper ? `<div class="sheet">${bodyHtml}${marginHtml}</div>` : emptyHtml}</div></article>`;
}

export function updateReadingMargin(root = typeof document !== 'undefined' ? document : null) {
  if (!root) return;
  const sc = root.querySelector('.workspace .paper-scroll, .desk .paper-scroll');
  const meter = root.querySelector('.paper-progress i');
  if (!sc || !meter) return;
  const extent = sc.scrollHeight - sc.clientHeight;
  meter.style.width = `${extent > 0 ? Math.min(100, (sc.scrollTop / extent) * 100) : 100}%`;
  const marks = Array.from(root.querySelectorAll('[data-jump]'));
  if (!marks.length) return;
  const top = sc.getBoundingClientRect().top + 54;
  let active = marks[0];
  for (const b of marks) {
    const target = root.querySelector(`.paper-body .${b.dataset.jump}`);
    if (target && target.getBoundingClientRect().top <= top) active = b;
  }
  if (extent > 0 && sc.scrollTop >= extent - 1) active = marks[marks.length - 1];
  for (const b of marks) b.classList.toggle('active', b === active);
}

export function jumpToSection(key, root = typeof document !== 'undefined' ? document : null) {
  if (!root) return;
  const sc = root.querySelector('.paper-scroll');
  const el = root.querySelector(`.paper-body .${key}`);
  if (!sc || !el) return;
  sc.scrollTop = key === 'citation'
    ? 0
    : sc.scrollTop + el.getBoundingClientRect().top - sc.getBoundingClientRect().top - 26;
}
