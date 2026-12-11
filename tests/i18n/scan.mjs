// Executed in the page. Source values are removed from the individual nodes
// that display them so that adjacent interface copy remains subject to the scan.
export function collectVisibleCopy() {
  const rows = [];
  const papers = new Map([...PAPERS, ...poolPapersDerived()].map(p => [String(p.id), p]));
  const names = [
    ...collectionsStore.collections.map(c => c.name),
    ...schemesStore.schemes.flatMap(s => [s.name, ...s.sectors.map(g => g.name)]),
    ...topicsStore.topics.map(t => t.name)
  ];
  const queries = topicsStore.topics.flatMap(t => [t.query, t.query.length > 56 ? t.query.slice(0, 56) + '…' : t.query]);
  const topicRecords = runState?.archive && typeof topicArchive === 'function'
    ? topicArchive(runState.topicId).run?.items || [] : runState?.items || [];
  const poolRecords = poolView?.items || [];
  const extJournals = [...extStore.journals, ...extPick.candidates];
  const journals = [
    ...REGISTRY.flatMap(r => {
      const title = shelfMetaFor(r).title || '';
      return [r.k, title, title.split(' : ')[0], r.nlm];
    }),
    ...[...papers.values()].flatMap(p => [p.journal_abbr, p.journal_full]),
    ...extJournals.flatMap(j => [j.k, j.title, j.isoabbr]),
    ...topicRecords.map(r => r.journal),
    ...poolRecords.map(r => r.journal)
  ].filter(Boolean);
  const journalFragments = [...new Set(journals)].sort((a, b) => b.length - a.length);
  const normalize = s => String(s ?? '').replace(/\s+/g, ' ').trim();
  const strip = (value, sources, matchCase = true) => {
    let remaining = value;
    for (const source of sources) {
      const word = normalize(source);
      if (!word) continue;
      const find = start => matchCase ? remaining.indexOf(word,start) : remaining.toLowerCase().indexOf(word.toLowerCase(),start);
      let offset = find(0);
      while (offset !== -1) {
        const end = offset + word.length;
        if (!(/[a-z0-9]/i.test(word[0]) && /[a-z0-9]/i.test(remaining[offset - 1] || '')) &&
            !(/[a-z0-9]/i.test(word.at(-1)) && /[a-z0-9]/i.test(remaining[end] || ''))) {
          remaining = remaining.slice(0, offset) + ' '.repeat(word.length) + remaining.slice(end);
        }
        offset = find(end);
      }
    }
    return remaining.trim();
  };
  const matching = (el, selector) => el.matches(selector);
  function elPath(el) {
    const tags = [];
    for (let node = el; node !== document.body && node; node = node.parentElement) {
      const selection = node.getAttribute('data-select');
      if (node.id) { tags.unshift('#' + node.id); break; }
      let label = node.localName;
      if (node.classList.length) label += '.' + node.classList[0];
      if (selection) label += `[data-select="${selection}"]`;
      tags.unshift(label);
      if (tags.length === 5) break;
    }
    return tags.join(' > ') || 'body';
  }
  const described = document.querySelector('.blip[aria-describedby="proto-radar-tip"]');
  function content(el, raw, attribute = '') {
    const value = normalize(raw);
    if (!value) return;
    let remaining = value;
    const button = el.closest('[data-select]');
    const pid = button?.dataset.select || (el.closest('#detail') ? state.selected :
      el.closest('#proto-radar-tip') ? described?.dataset.select : '');
    const paper = papers.get(String(pid ?? ''));
    const title = matching(el, '.queue-text > strong, .detail-title, #proto-radar-tip > strong') ||
      Boolean(attribute && matching(el,'.queue-btn, .blip'));
    const abstract = matching(el, '.excerpt, .proto-extra-block:nth-child(2)');
    const commentary = matching(el, '.honesty-note:not(.deep-note), .proto-extra-block:first-child');
    const finding = matching(el, '.proto-finding-text, #proto-radar-tip > p');
    const design = matching(el, '.badges > .badge:nth-child(2), .proto-type, #proto-radar-tip > small');
    const prose = title || abstract || commentary || finding || design || matching(el, '.deep-note, #topic-run-body .tr-why');
    if (paper && (!paper.i18n || paper.pool_ext)) {
      let values = [];
      if (title) values = [paper.title_zh, paper.title_en];
      if (abstract) values = [paper.abstract_en, paper.results];
      if (commentary) values = [paper.authors_conclusion, paper.ai_note];
      if (design) values = [paper.study_type];
      if (finding) {
        values = [paper.authors_conclusion, paper.ai_note, paper.abstract_en, paper.results];
        if (values.some(field => normalize(field).startsWith(value))) remaining = '';
      }
      remaining = strip(remaining, values);
    }
    // A translated field the model wrote in the other language is shown as it was written (PI 2026-12-11: translations are
    // published as written and no longer checked), so only those field values are removed here; the interface copy beside them
    // is still scanned.
    if (paper && paper.i18n && !paper.pool_ext && typeof LANG === 'string') {
      const letters = text => [...text].filter(char => /\p{L}/u.test(char));
      const otherLanguage = value => typeof value === 'string' && /\p{L}/u.test(value) && (LANG === 'zh'
        ? !/\p{Script=Han}/u.test(value)
        : letters(value).filter(char => /\p{Script=Latin}/u.test(char)).length * 100 < 85 * letters(value).length);
      const local = paper.i18n[LANG] || {};
      const asWritten = ['title', 'abstract', 'pico_p', 'pico_ic', 'results', 'authors_conclusion']
        .map(field => local[field]).filter(otherLanguage);
      if (asWritten.length) remaining = strip(remaining, asWritten);
    }
    if (paper && el.closest('.original-title[open]') && matching(el, '.original-title > div')) {
      remaining = strip(remaining, [paper.title_en]);
    }
    if (matching(el, '.journal-name, .journal-meta, .queue-text > small, .proto-card-meta > span > b, .proto-tip-journal, ' +
      '#journal-selection, [data-journal], .shelf-journal, .shelf-journal-text b, .shelf-journal-text small, ' +
      '.coll-journal > span, #pool-title, .tr-meta, .ext-title, #ext-candidates [data-ext-pick] > :is(b,small), ' +
      '#ext-picker .coll-row-main > :is(b,small), #ext-candidates .badge, #ext-search')) {
      remaining = strip(remaining, journalFragments, false);
    }
    if (matching(el, '#coll-open, #journal-selection, [data-gsecfold], [data-gsec], .scope-label, #scheme-select option, ' +
      '#scope-subtitle, .coll-row-main > b, .coll-section-title, .coll-journal > .badge, #topic-run-title')) {
      remaining = strip(remaining, names);
    }
    if (matching(el, '#topic-list .coll-row-main > small[title], #topic-f-query')) remaining = strip(remaining, queries);
    if (matching(el, '[data-tw-del]') && !attribute) remaining = strip(remaining, [...(twDraft?.include || []), ...(twDraft?.exclude || [])]);
    // A publication-status notice that has no registered English wording is shown in its original words in both interfaces on
    // purpose (a retraction must be seen even before it can be translated), so only that sentence is removed here.
    if (paper && matching(el, '.notice-banner')) remaining = strip(remaining,[paper.status?.notice_ref,paper.status?.notice_pmid,paper.status?.note].filter(Boolean));
    if (matching(el, '.tr-meta')) remaining = strip(remaining,[...topicRecords,...poolRecords].map(r=>r.date));
    if (matching(el, '#topic-f-query')) remaining = remaining.replace(/\[Title\/Abstract\]|\b(?:AND|OR|NOT)\b/g,'');
    if (matching(el, '#ai-test-status')) remaining = strip(remaining, [aiStore.model]);
    // The reader's own AI service and NCBI answer in their own words. Those words are shown as they came (after masking) in the
    // places that report a failure or a connection test, so only text equal to what that service returned is removed here.
    if (typeof providerOriginals !== 'undefined' && providerOriginals.length &&
        matching(el, '#ai-test-status, #topic-run-body .tr-error, #topic-run-body .tr-why, #pool-body .tr-error, #ext-candidates .ai-hint, .deep-err, #scheme-editor .ai-hint, #scheme-editor .cls-progress')) {
      remaining = strip(remaining, providerOriginals);
    }
    if (matching(el, '#topic-run-body .tr-title, #pool-body .tr-title, #pool-body .pl-abs')) {
      const record = el.closest('#pool-body') ? poolRecords : topicRecords;
      remaining = strip(remaining, record.flatMap(r => [r.title, el.matches('.pl-abs') ? r.abstract : '']));
    }
    rows.push({ where: elPath(el), attribute, value, remaining, prose });
  }

  const shown = new Map();
  function visible(el) {
    if (!shown.has(el)) {
      const s = getComputedStyle(el);
      const closed = el.parentElement?.closest('details:not([open])');
      const summary = closed?.querySelector(':scope > summary');
      shown.set(el, (!closed || summary?.contains(el)) && !el.closest('[hidden]') && s.visibility === 'visible' && Number(s.opacity) !== 0 &&
        (el.getClientRects().length > 0 || (el.localName === 'option' && visible(el.closest('select')))));
    }
    return shown.get(el);
  }
  const range = document.createRange();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode, el = node.parentElement;
    if (!node.nodeValue.trim() || el.closest('script, style, template, noscript') || !visible(el)) continue;
    range.selectNode(node);
    if (el.localName === 'option' || range.getClientRects().length) content(el, node.nodeValue);
  }
  for (const el of document.body.querySelectorAll('*')) {
    if (!visible(el)) continue;
    for (const attribute of ['title','aria-label','placeholder','alt']) {
      if (el.hasAttribute(attribute)) content(el, el.getAttribute(attribute), attribute);
    }
    for (const pseudo of ['::before','::after']) {
      const value = getComputedStyle(el, pseudo).content;
      if (/^"[^"]+"$/.test(value)) content(el, value.slice(1, -1), pseudo);
    }
  }
  rows.push({ where: 'document.title', attribute: '', value: document.title, remaining: document.title, prose: false });
  return rows;
}

const han = /\p{Script=Han}/u;
const wide = /[。！？；：、，“”「」【】（）]/u;
const latin = /\p{Script=Latin}/u;
const idsAndTerms = /https?:\/\/[^\s，。；）／]+|\b10\.\d{4,9}\/[-._;()/:\w]+\b|\b(?:NCT\d+|v[1-9]\d*|Q[1-4])\b|\b(?:Thoradar|API|AI|PubMed|PMID|DOI|NLM|NCBI|NIH|RCT|JSON|JCR|CAS|IF|ISSN|e-ISSN|HTTP|CORS|Anthropic|ID|ESC|OK|esearch|efetch|esummary)\b/gi;

export function wrongLanguage(lang, row) {
  let text = row.remaining.replace(idsAndTerms, '');
  if (row.where === '#lang-btn' && /^(EN|ZH)$/.test(row.value)) return false;
  // Filing numbers are shown as issued in both interfaces (the second is the public-security filing).
  if (row.where.includes('.beian') && /^(?:粤ICP备\d+号-\d+|粤公网安备\d+号)$/.test(row.value)) return false;
  if (row.prose) return paperFieldWrongLanguage(lang, text);
  if (lang === 'en') return han.test(text) || wide.test(text);
  if (/tier-chip|shelf-tier|shelf-segment|\.journal-meta|\.proto-card-meta/.test(row.where)) text = text.replace(/\b[SABCD]\b/g, '');
  if (/\b([SAPCDB])\s*档/.test(text)) text = text.replace(/\b[SABCD]\s*档/g, '档');
  return latin.test(text);
}

// The language rule applied to paper text by the page scan and by the field-by-field census of the data files: Chinese text
// needs one Chinese character; English text needs Latin letters to make up 85% of its letters. Real Chinese titles and notes
// carry gene, drug and marker names and quoted phrases in their original spelling (measured on the real 90-day window: 29 of
// 1351 Chinese titles, 441 of 1351 notes), so "no English words inside Chinese" cannot be the test.
// The pipeline stopped checking translated fields against this rule on 2026-12-11 (PI: translations are published as written),
// so for translated fields it is accounting only; it still fails the gate for the English source fields.
export function paperFieldWrongLanguage(lang, text) {
  const letters = [...text].filter(char => /\p{L}/u.test(char));
  if (!letters.length) return false;
  const chinese = [...text].filter(char => han.test(char)).length;
  const latinLetters = [...text].filter(char => latin.test(char)).length;
  return lang === 'en' ? latinLetters * 100 < 85 * letters.length : !chinese;
}

// For the field-by-field census of the data files: the text must read as the language, and a text without one letter
// (digits and punctuation only) does not read as any language. The page scan keeps using the rule above, where a number in a
// cell is nothing to report.
export function paperFieldMatches(lang, text) {
  return /\p{L}/u.test(text) && !paperFieldWrongLanguage(lang, text);
}

// The English wordings the pipeline has for publication-status notices (thoradar_engine.py, I18N_STATUS_NOTE_EN; a test holds
// this table equal to it). A notice that is not in the table is carried over as it was written, in both interfaces, on purpose:
// a retraction must be seen even before there is an English wording for it.
export const STATUS_NOTE_EN = {
  "本文为撤稿/更正/关注声明类通知，不作为研究文献收录": "This is a retraction, correction, or expression-of-concern notice and is not indexed as a research article.",
  "原文已被撤稿（Retracted Publication）": "The original article has been retracted.",
  "原文存在更正启事；更正对结论的影响未明，解读暂停": "A correction has been issued. Its impact on the conclusions is unclear, so interpretation is paused.",
  "原文被发布关注声明（Expression of Concern），解读暂停": "An expression of concern has been issued for the original article, so interpretation is paused."
};
