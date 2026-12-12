import { CatalogEngine, normalizeText } from './catalog.js';
import {
  initLang, getLang, setLang, t, STUDY_KINDS,
  formatPaperCount, formatDayLabel, categoryLabel
} from './i18n.js';
import {
  DIAL_CAPACITY, renderScope, renderInstrument, captureDialState, easeDial
} from './radar.js';
import {
  ROW_HEIGHT, esc, icon, iconBtn, renderDirectory, renderVisibleRows,
  revealSelectedRow, renderFolio, renderAbstractsSection, renderStarButton,
  updateReadingMargin, jumpToSection
} from './reader.js';
import {
  STORAGE_KEYS, readStorageJson, writeStorageJson,
  loadPersonalDirs, savePersonalDirs, compilePersonalDirs,
  loadMyJournals, saveMyJournals, loadExtJournals, saveExtJournals,
  loadAIConfig, saveAIConfig, testAIConnection,
  getDeepReviewEntry, getDeepReviewCached, runDeepReview,
  buildJournalSummary, renderJournalGrid, renderPreferencesView
} from './personal.js';

const ALL_TIERS = ['S', 'A', 'B', 'C', 'D'];

export function normalizeSavedDays(rawDays) {
  const n = Number(rawDays);
  if (!Number.isFinite(n) || n <= 1) return 1;
  if (n >= 90) return 90;
  return Math.round(n);
}

export function mergeViewState(existing, patch) {
  const base = existing && typeof existing === 'object' && !Array.isArray(existing) ? existing : {};
  return { ...base, ...patch, v: 1 };
}

function readBootJson() {
  const el = document.getElementById('thoradar-boot');
  if (!el) return {};
  try {
    const data = JSON.parse(el.textContent || '{}');
    return data && typeof data === 'object' ? data : {};
  } catch (_) {
    return {};
  }
}

function formatDateDot(isoStr) {
  return String(isoStr || '').replaceAll('-', '.');
}

function formatDateRange(anchorDate, days) {
  if (!anchorDate) return '—';
  const anchorMs = Date.parse(`${anchorDate}T00:00:00Z`);
  if (!Number.isFinite(anchorMs)) return formatDateDot(anchorDate);
  const end = formatDateDot(anchorDate);
  if (days <= 1) return end;
  const start = new Date(anchorMs - (days - 1) * 86400000).toISOString().slice(0, 10).replaceAll('-', '.');
  return `${start} — ${end}`;
}

function freshFilters() {
  return { curated: false, unread: false, saved: false, source: [], tier: [], kind: [] };
}

function initApp() {
  const boot = readBootJson();
  const catalog = new CatalogEngine(boot);
  initLang();

  const savedView = readStorageJson(STORAGE_KEYS.VIEW);
  const initialDark = savedView?.v === 1 && savedView.dark === true;
  const restoredDays = savedView?.v === 1 ? normalizeSavedDays(savedView.days) : 1;
  const initialRead = Array.isArray(savedView?.read) ? savedView.read.map(String) : [];
  const initialFavs = Array.isArray(savedView?.favs) ? savedView.favs.map(String) : [];
  const initialFilters = freshFilters();
  if (savedView?.v === 1 && Array.isArray(savedView.tiers)) {
    const validTiers = [...new Set(savedView.tiers.map(x => String(x).toUpperCase()).filter(x => ALL_TIERS.includes(x)))];
    if (validTiers.length > 0 && validTiers.length < ALL_TIERS.length) {
      initialFilters.tier = validTiers;
    }
  }

  const initialView = savedView?.v === 1 && (savedView.view === 0 || savedView.view === 1) ? savedView.view : 0;
  const initialCurrent = savedView?.v === 1 && typeof savedView.current === 'string' ? savedView.current : '';
  let pendingRestoreId = initialCurrent;

  const state = {
    view: initialView, // 0: Overview, 1: Reading, 2: Personal
    tab: 0,  // 0: My topics, 1: My journals, 2: Saved & settings
    jtab: 0, // 0: Official core (103), 1: Extension (105), 2: Custom
    days: restoredDays,
    query: '',
    mine: false,
    sortBy: 'score',
    filters: initialFilters,
    section: '',
    current: initialCurrent,
    absLang: getLang(),
    dark: initialDark,
    editIndex: -1,
    page: 0,
    journalSearch: '',
    journalTab: 'hot',
    readIds: new Set(initialRead),
    savedIds: new Set(initialFavs),
    dirs: loadPersonalDirs(),
    myJournals: loadMyJournals(catalog.journalCatalog),
    extJournals: loadExtJournals(),
    shardLoading: false,
    failedShards: [],
    detailLoading: false,
    detailError: false,
    deepReviewRunning: false,
    aiStatus: ''
  };

  let queryResult = { items: [], poolItems: [], baseItems: [], windowItems: [], totalInWindow: 0, facets: {}, dirCounts: {} };
  let groups = [];
  let sourcesIndex = [];
  let toastTimer = 0;
  let isComposing = false;
  const scrollPositions = new Map();
  const perspectives = new Map();

  const $ = s => document.querySelector(s);
  const $$ = s => Array.from(document.querySelectorAll(s));

  const applyTheme = () => {
    document.documentElement.dataset.theme = state.dark ? 'dark' : 'light';
    document.documentElement.classList.toggle('dark', state.dark);
  };
  applyTheme();

  const showToast = msg => {
    const el = $('#toast');
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 3000);
  };

  const persistView = () => {
    try {
      const merged = mergeViewState(readStorageJson(STORAGE_KEYS.VIEW), {
        dark: state.dark,
        days: state.days,
        view: state.view === 1 ? 1 : 0,
        current: state.current || '',
        tiers: state.filters.tier.length ? state.filters.tier.slice().sort() : ALL_TIERS.slice(),
        read: Array.from(state.readIds),
        favs: Array.from(state.savedIds)
      });
      if (!writeStorageJson(STORAGE_KEYS.VIEW, merged)) {
        showToast(t('toast.storageErr', null, getLang()));
      }
    } catch (_) {}
  };

  const buildAllowedJournalSet = () => {
    if (!state.mine || !state.myJournals.filterOn) return null;
    const set = new Set();
    const picked = new Set(state.myJournals.picks.map(normalizeText));
    for (const k of picked) set.add(k);
    for (const j of catalog.journalCatalog) {
      if (picked.has(normalizeText(j.abbr)) || picked.has(normalizeText(j.title))) {
        if (j.abbr) set.add(normalizeText(j.abbr));
        if (j.title) set.add(normalizeText(j.title));
      }
    }
    return set;
  };

  const recalc = () => {
    const lang = getLang();
    const compiledDirs = state.mine ? compilePersonalDirs(state.dirs) : null;
    const personalJournalKeys = buildAllowedJournalSet();

    queryResult = catalog.query({
      days: state.days,
      search: state.query,
      curated: state.filters.curated,
      unread: state.filters.unread,
      saved: state.filters.saved,
      readIds: state.readIds,
      savedIds: state.savedIds,
      category: !state.mine && state.section ? state.section : null,
      personalDirId: state.mine && state.section ? state.section : null,
      personalDirs: compiledDirs,
      personalJournalKeys,
      sources: state.filters.source,
      kinds: state.filters.kind,
      tiers: state.filters.tier.length ? new Set(state.filters.tier) : null,
      sortBy: state.sortBy
    });

    if (state.mine) {
      groups = (compiledDirs || []).map(d => ({
        id: d.id,
        name: d.name,
        count: queryResult.dirCounts[d.id] || 0
      }));
    } else {
      const dirs = catalog.getDirections();
      const catFacets = queryResult.facets.category || {};
      groups = dirs.map(d => ({
        id: d.id,
        name: categoryLabel(d.id, d.zh, lang, dirs),
        count: catFacets[d.id] || 0
      }));
    }

    if (state.section && !groups.some(g => g.id === state.section)) {
      state.section = '';
      // Re-query cleanly without invalid section
      queryResult = catalog.query({
        days: state.days,
        search: state.query,
        curated: state.filters.curated,
        unread: state.filters.unread,
        saved: state.filters.saved,
        readIds: state.readIds,
        savedIds: state.savedIds,
        personalDirs: compiledDirs,
        personalJournalKeys,
        sources: state.filters.source,
        kinds: state.filters.kind,
        tiers: state.filters.tier.length ? new Set(state.filters.tier) : null,
        sortBy: state.sortBy
      });
    }

    if (!queryResult.items.some(p => p.id === state.current)) {
      state.current = queryResult.items[0]?.id || '';
    }
  };

  const selectedPaper = () => queryResult.items.find(p => p.id === state.current) || null;

  const updateWindowControls = () => {
    const lang = getLang();
    const lbl = $('#day-label');
    const slider = $('#days');
    if (lbl) lbl.textContent = formatDayLabel(state.days, lang);
    if (slider) {
      slider.style.setProperty('--pct', `${((state.days - 1) / 89) * 100}%`);
      slider.value = String(state.days);
    }
    $$('[data-days]').forEach(b => b.classList.toggle('on', Number(b.dataset.days) === state.days));
  };

  const updateFilterBadge = () => {
    const lang = getLang();
    const btn = $('#filters');
    if (!btn) return;
    const n = Number(state.filters.curated)
      + Number(state.filters.unread)
      + Number(state.filters.saved)
      + Number(Boolean(state.section))
      + state.filters.source.length
      + state.filters.tier.length
      + state.filters.kind.length;
    btn.setAttribute('aria-label', t('filter.btn', null, lang) + (n ? ` · ${n}` : ''));
    const badge = btn.querySelector('i');
    if (badge) {
      badge.hidden = !n;
      badge.textContent = String(n);
    }
    btn.classList.toggle('on', n > 0);
  };

  const renderMasthead = () => {
    const lang = getLang();
    document.documentElement.lang = lang === 'en' ? 'en' : 'zh-CN';
    document.title = t('doc.title', null, lang);
    applyTheme();

    const anchorCount = catalog.items.filter(it => it.dayNum === catalog.anchorDay).length;
    const scanText = formatPaperCount(anchorCount, lang);
    const navItems = [t('nav.overview', null, lang), t('nav.reading', null, lang), t('nav.personal', null, lang)];

    const topEl = $('#top');
    if (!topEl) return;
    topEl.innerHTML = `<div class="identity">
      <div class="brand">
        <svg class="mark" viewBox="0 0 44 44" fill="none" stroke="currentColor" aria-hidden="true">
          <circle cx="22" cy="22" r="19" stroke-width="1.7"/>
          <circle cx="22" cy="22" r="12.5"/>
          <circle cx="22" cy="22" r="6.5" opacity=".65"/>
          <path d="M22 1v42M1 22h42" opacity=".65"/>
          <path d="M22 22V3a19 19 0 0 1 14 6Z" fill="currentColor" opacity=".18" stroke="none"/>
          <path d="m22 22 14-13" stroke-width="1.5"/>
          <g fill="currentColor"><circle cx="30.5" cy="14" r="2.7"/><circle cx="13.5" cy="28" r="1.65"/></g>
        </svg>
        <div class="bd">
          <span class="bd-ti">${esc(t('brand.name', null, lang))}</span>
          <span class="bd-sub">${esc(t('brand.sub', null, lang))}</span>
        </div>
      </div>
      <div class="date">
        <div>
          <b>${esc(formatDateDot(catalog.anchorDate) || t('scan.nodata', null, lang))}</b>
          <small><i class="live"></i>${esc(t('scan.prefix', null, lang))}${esc(scanText)}</small>
        </div>
      </div>
    </div>
    <nav class="nav" aria-label="${esc(t('nav.aria', null, lang))}">
      ${navItems.map((s, i) => `<button type="button" data-view="${i}" aria-pressed="${state.view === i}" class="${state.view === i ? 'on' : ''}"><span>0${i + 1}</span> ${esc(s)}</button>`).join('')}
    </nav>
    <div class="searchset">
      <label class="search">
        ${icon('search')}
        <input id="q" type="search" autocomplete="off" placeholder="${esc(t('search.ph', null, lang))}" aria-label="${esc(t('search.aria', null, lang))}" value="${esc(state.query)}">
        <kbd>/</kbd>
      </label>
      <button type="button" class="btn" id="filters" data-act="filters" aria-expanded="false" aria-controls="pop" aria-label="${esc(t('filter.btn', null, lang))}">${icon('filter')}${esc(t('filter.btn', null, lang))}<i hidden></i></button>
      <div class="pop panel" id="pop" role="dialog" aria-label="${esc(t('filter.title', null, lang))}" hidden></div>
    </div>
    <div class="window">
      <div class="spaced">
        <b id="day-label"></b>
        <div class="group">${[1, 7, 30, 90].map(n => `<button type="button" data-days="${n}" title="${esc(n === 1 ? t('window.dayOneTitle', null, lang) : t('window.daysTitle', { days: n }, lang))}">${n}</button>`).join('')}</div>
      </div>
      <input id="days" type="range" min="1" max="90" step="1" value="${state.days}" aria-labelledby="day-label">
    </div>
    <div class="tools">
      <button type="button" class="btn ${state.mine ? 'on' : ''}" id="lens" data-act="lens" title="${esc(state.mine ? t('lens.toOfficial', null, lang) : t('lens.toMine', null, lang))}">${icon('swap')}${esc(state.mine ? t('lens.mine', null, lang) : t('lens.official', null, lang))}</button>
      ${iconBtn(state.dark ? 'sun' : 'moon', 'theme', state.dark ? t('theme.light', null, lang) : t('theme.dark', null, lang))}
      <button type="button" class="icon" data-act="lang" title="${esc(t('lang.tip', null, lang))}">${esc(t('lang.btn', null, lang))}</button>
    </div>`;

    updateWindowControls();
    updateFilterBadge();
  };

  const buildSourcesIndex = () => {
    const map = new Map();
    const officialByKey = new Map();
    for (const j of catalog.journalCatalog) {
      if (j.pool !== 'official') continue;
      const id = normalizeText(j.abbr);
      if (!id) continue;
      officialByKey.set(id, j);
      if (j.title) officialByKey.set(normalizeText(j.title), j);
      if (!map.has(id)) {
        map.set(id, {
          id,
          name: j.abbr,
          full: j.title || j.abbr,
          count: 0,
          pool: 'official',
          aliases: new Set([id, normalizeText(j.title)].filter(Boolean))
        });
      }
    }
    const sourceFacet = queryResult.facets?.source || {};
    for (const p of queryResult.windowItems) {
      const id = normalizeText(p.journal_abbr) || normalizeText(p.journal_full);
      if (!id) continue;
      const existing = map.get(id);
      if (existing) {
        if (p.journal_full) existing.aliases.add(normalizeText(p.journal_full));
      } else {
        map.set(id, {
          id,
          name: p.journal_abbr || p.journal_full,
          full: p.journal_full || p.journal_abbr,
          count: 0,
          pool: 'extension',
          aliases: new Set([id, normalizeText(p.journal_full)].filter(Boolean))
        });
      }
    }
    for (const entry of map.values()) {
      entry.count = sourceFacet[entry.id] || 0;
    }
    for (const id of state.filters.source) {
      if (!map.has(id)) {
        const match = catalog.items.find(it => it.sourceKey === id)?.raw;
        map.set(id, {
          id,
          name: match?.journal_abbr || id,
          full: match?.journal_full || id,
          count: 0,
          pool: 'extension',
          aliases: new Set([id])
        });
      }
    }
    sourcesIndex = Array.from(map.values()).sort((a, b) => b.count - a.count || a.id.localeCompare(b.id));
  };

  const renderSourceRows = () => {
    const lang = getLang();
    const tabsEl = $('.index-tabs');
    const listEl = $('.source-list');
    if (!tabsEl || !listEl) return;

    const q = normalizeText(state.journalSearch);
    const activeInWindow = sourcesIndex.filter(j => j.count > 0);
    const corePool = sourcesIndex.filter(j => j.pool === 'official');
    const choices = q
      ? sourcesIndex.filter(j => Array.from(j.aliases).some(alias => alias.includes(q)))
      : (state.journalTab === 'selected'
        ? sourcesIndex.filter(j => state.filters.source.includes(j.id))
        : (state.journalTab === 'core'
          ? corePool
          : (state.journalTab === 'hot' ? activeInWindow.slice(0, 12) : activeInWindow)));

    const tabs = [
      ['hot', t('filter.tabHot', null, lang), null],
      ['core', t('filter.tabCore', null, lang), corePool.length],
      ['all', t('filter.tabAll', null, lang), activeInWindow.length],
      ['selected', t('filter.tabSelected', null, lang), state.filters.source.length]
    ];
    tabsEl.innerHTML = tabs.map(([id, name, n]) =>
      `<button type="button" data-index-tab="${id}" class="${!q && state.journalTab === id ? 'on' : ''}" aria-pressed="${!q && state.journalTab === id}">${esc(name)}${n == null ? '' : ` <b>${n}</b>`}</button>`
    ).join('');

    listEl.innerHTML = choices.map(j => {
      const on = state.filters.source.includes(j.id);
      return `<button type="button" class="source ${on ? 'on' : ''}" title="${esc(j.full)}" data-filter="source" data-value="${esc(j.id)}" aria-pressed="${on}">
        <i>${on ? icon('check') : ''}</i>
        <span>${esc(j.name)}</span>
        ${j.pool === 'official' ? `<span class="pool-tag core">${esc(t('pool.official', null, lang))}</span>` : ''}
        <span class="mono">${j.count}</span>
      </button>`;
    }).join('') || `<p>${esc(!q && state.journalTab === 'selected' ? t('filter.noSelected', null, lang) : t('filter.noMatchedJournal', null, lang))}</p>`;
  };

  const drawPop = () => {
    const popEl = $('#pop');
    if (!popEl) return;
    const lang = getLang();
    const sc = $('.source-list')?.scrollTop || 0;
    const y = $('.facets')?.scrollTop || 0;
    const dy = $('.dir-choices')?.scrollTop || 0;
    const focus = document.activeElement;
    const within = popEl.contains(focus);

    buildSourcesIndex();

    const quick = [
      ['curated', t('filter.curatedOnly', null, lang), 'seal'],
      ['unread', t('filter.unreadOnly', null, lang), 'book'],
      ['saved', t('filter.savedOnly', null, lang), 'star']
    ];

    const kindOpts = STUDY_KINDS.map(k => {
      const on = state.filters.kind.includes(k.id);
      return `<button type="button" class="facet ${on ? 'on' : ''}" data-filter="kind" data-value="${k.id}" aria-pressed="${on}">${esc(t(`kind.${k.id}`, null, lang))}</button>`;
    }).join('');

    const tierOpts = ALL_TIERS.map(tier => {
      const on = state.filters.tier.includes(tier);
      return `<button type="button" class="facet ${on ? 'on' : ''}" data-filter="tier" data-value="${tier}" aria-pressed="${on}">${tier}</button>`;
    }).join('');

    popEl.innerHTML = `<div class="pop-top spaced">
        <h3>${esc(t('filter.title', null, lang))}</h3>
        <div class="row">
          <button type="button" class="link" data-act="reset">${esc(t('filter.resetAll', null, lang))}</button>
          ${iconBtn('close', 'filters', t('filter.close', null, lang))}
        </div>
      </div>
      <div class="facets">
        <div>
          <h4>${esc(t('filter.status', null, lang))}</h4>
          <div class="row">${quick.map(([key, lbl, ico]) => `<button type="button" class="facet ${state.filters[key] ? 'on' : ''}" data-filter="${key}" aria-pressed="${state.filters[key]}">${icon(state.filters[key] ? 'check' : ico)}${esc(lbl)}</button>`).join('')}</div>
          <h4>${esc(state.mine ? t('filter.myTopics', null, lang) : t('filter.topic', null, lang))}</h4>
          <div class="dir-choices">${groups.map(g => `<button type="button" data-dir="${esc(g.id)}" class="${state.section === g.id ? 'on' : ''}" aria-pressed="${state.section === g.id}">${esc(g.name)}<span class="mono">${g.count}</span></button>`).join('') || `<button type="button" data-act="directions">${esc(t('filter.addTopic', null, lang))}</button>`}</div>
          <h4>${esc(t('filter.studyType', null, lang))}</h4>
          <div class="row">${kindOpts}</div>
          <h4>${esc(t('filter.tier', null, lang))}</h4>
          <div class="row tiers">${tierOpts}</div>
        </div>
        <div class="sources-index">
          <div class="spaced">
            <h4>${esc(t('filter.journals', null, lang))}</h4>
            <button type="button" class="link" data-act="clear-sources">${esc(t('filter.clear', null, lang))}</button>
          </div>
          <label class="search">
            ${icon('search')}
            <input type="search" id="source-q" placeholder="${esc(t('filter.journalPh', null, lang))}" aria-label="${esc(t('filter.journalAria', null, lang))}" autocomplete="off" value="${esc(state.journalSearch)}">
          </label>
          <div class="index-tabs"></div>
          <div class="source-list"></div>
        </div>
      </div>
      <div class="pop-bottom spaced">
        <span aria-live="polite">${esc(t('filter.matchedPrefix', null, lang))}<b>${queryResult.items.length}</b> ${esc(t('filter.matchedSuffix', null, lang))}</span>
        <button type="button" class="btn primary" data-act="filters">${esc(t('filter.done', null, lang))}</button>
      </div>`;

    renderSourceRows();
    const sl = $('.source-list'); if (sl) sl.scrollTop = sc;
    const fc = $('.facets'); if (fc) fc.scrollTop = y;
    const dc = $('.dir-choices'); if (dc) dc.scrollTop = dy;
    if (within && focus?.dataset) {
      const targetKey = JSON.stringify(focus.dataset);
      $$('#pop button').find(b => JSON.stringify(b.dataset) === targetKey)?.focus({ preventScroll: true });
    }
  };

  const togglePop = open => {
    const el = $('#pop');
    if (!el || open === !el.hidden) return;
    el.hidden = !open;
    $('#filters')?.setAttribute('aria-expanded', String(open));
    if (open) {
      if (state.view === 2) recalc();
      state.journalSearch = '';
      state.journalTab = 'hot';
      drawPop();
    } else {
      el.replaceChildren();
    }
  };

  const rememberScrollPosition = () => {
    const body = $('.paper-body');
    const sc = $('.paper-scroll');
    if (body && sc) {
      scrollPositions.set(`${body.closest('.desk') ? '1' : '0'}:${body.dataset.paper}`, sc.scrollTop);
    }
  };

  const preparePaperSurface = () => {
    const sc = $('.paper-scroll');
    if (!sc || !state.current) return;
    sc.scrollTop = scrollPositions.get(`${state.view}:${state.current}`) || 0;
    if (state.view === 1) {
      sc.onscroll = () => updateReadingMargin(document);
      updateReadingMargin(document);
    }
  };

  const initVirtualList = () => {
    const sc = $('.vlist');
    if (!sc) return;
    sc.onscroll = () => renderVisibleRows({
      list: queryResult.items,
      currentId: state.current,
      readIds: state.readIds,
      savedIds: state.savedIds,
      lang: getLang()
    });
    revealSelectedRow(queryResult.items, state.current);
    renderVisibleRows({
      list: queryResult.items,
      currentId: state.current,
      readIds: state.readIds,
      savedIds: state.savedIds,
      lang: getLang(),
      force: true
    });
  };

  const renderCurrentFolioOnly = () => {
    const folioEl = $('.folio');
    if (!folioEl) return;
    const lang = getLang();
    const paper = selectedPaper();
    const detail = paper ? catalog.getCachedDetail(paper.id) : null;
    const deepEntry = paper ? getDeepReviewEntry(paper.pmid || paper.id, lang) : null;
    const journalLimitZero = state.mine && state.myJournals.filterOn && state.myJournals.picks.length === 0;
    folioEl.outerHTML = renderFolio({
      desk: state.view === 1,
      paper,
      detail,
      list: queryResult.items,
      detailLoading: state.detailLoading,
      detailError: state.detailError,
      readIds: state.readIds,
      savedIds: state.savedIds,
      absLang: state.absLang,
      lang,
      filters: state.filters,
      mine: state.mine,
      hasDirs: state.dirs.length > 0,
      journalLimitZero,
      query: state.query,
      days: state.days,
      deepReviewText: deepEntry?.text || '',
      deepReviewModel: deepEntry?.model || '',
      deepReviewRunning: state.deepReviewRunning
    });
    preparePaperSurface();
  };

  const loadSelectedDetail = async (paper, { prefetch = true } = {}) => {
    if (!paper) return;
    const cached = catalog.getCachedDetail(paper.id);
    if (cached) {
      state.detailLoading = false;
      state.detailError = false;
      if (prefetch) {
        const idx = queryResult.items.findIndex(p => p.id === paper.id);
        if (idx >= 0) catalog.prefetchNext(queryResult.items, idx);
      }
      return;
    }
    state.detailLoading = true;
    state.detailError = false;
    renderCurrentFolioOnly();
    try {
      await catalog.loadDetail(paper);
      if (state.current === paper.id) {
        state.detailLoading = false;
        state.detailError = false;
        renderCurrentFolioOnly();
        if (prefetch) {
          const idx = queryResult.items.findIndex(p => p.id === paper.id);
          if (idx >= 0) catalog.prefetchNext(queryResult.items, idx);
        }
      }
    } catch (_) {
      if (state.current === paper.id) {
        state.detailLoading = false;
        state.detailError = true;
        renderCurrentFolioOnly();
      }
    }
  };

  const computeDirMatchCounts = () => {
    const compiled = compilePersonalDirs(state.dirs);
    const maxDay = catalog.anchorDay;
    const minDay = maxDay >= 0 ? maxDay - (state.days - 1) : -1;
    const counts = {};
    for (const d of compiled) counts[d.id] = 0;
    for (const it of catalog.items) {
      if (maxDay >= 0 && (it.dayNum < minDay || it.dayNum > maxDay)) continue;
      for (const d of compiled) {
        if (catalog.matchesPersonalDir(it, d)) counts[d.id]++;
      }
    }
    return counts;
  };

  const render = (redrawTop = true, { isBoot = false } = {}) => {
    const previousDial = state.view === 0 ? captureDialState(document) : null;
    rememberScrollPosition();
    recalc();
    const lang = getLang();

    if (redrawTop) renderMasthead();
    else updateFilterBadge();

    const appEl = $('#app');
    if (!appEl) return;

    const sectionName = groups.find(g => g.id === state.section)?.name || '';
    const paper = selectedPaper();
    const detail = paper ? catalog.getCachedDetail(paper.id) : null;
    const deepEntry = paper ? getDeepReviewEntry(paper.pmid || paper.id, lang) : null;
    const journalLimitZero = state.mine && state.myJournals.filterOn && state.myJournals.picks.length === 0;
    const journalLimitCount = state.mine && state.myJournals.filterOn ? state.myJournals.picks.length : null;

    if (state.view === 0) {
      const dirHtml = renderDirectory({
        desk: false,
        list: queryResult.items,
        pool: queryResult.poolItems,
        readIds: state.readIds,
        filters: state.filters,
        sortBy: state.sortBy,
        sectionName,
        mine: state.mine,
        hasDirs: state.dirs.length > 0,
        journalLimitZero,
        query: state.query,
        shardLoading: state.shardLoading,
        failedShards: state.failedShards,
        days: state.days,
        lang
      });
      const radarHtml = renderInstrument({
        groups,
        baseCount: queryResult.baseItems.length,
        shownCount: queryResult.items.length,
        section: state.section,
        mine: state.mine,
        journalLimitCount,
        page: state.page,
        dateRange: formatDateRange(catalog.anchorDate, state.days),
        lang,
        icon,
        iconBtn
      });
      const folioHtml = renderFolio({
        desk: false,
        paper,
        detail,
        list: queryResult.items,
        detailLoading: state.detailLoading,
        detailError: state.detailError,
        readIds: state.readIds,
        savedIds: state.savedIds,
        absLang: state.absLang,
        lang,
        filters: state.filters,
        mine: state.mine,
        hasDirs: state.dirs.length > 0,
        journalLimitZero,
        query: state.query,
        days: state.days,
        deepReviewText: deepEntry?.text || '',
        deepReviewModel: deepEntry?.model || '',
        deepReviewRunning: state.deepReviewRunning
      });
      appEl.innerHTML = `<div class="deck">${dirHtml}${radarHtml}${folioHtml}</div>`;
    } else if (state.view === 1) {
      const dirHtml = renderDirectory({
        desk: true,
        list: queryResult.items,
        pool: queryResult.poolItems,
        readIds: state.readIds,
        filters: state.filters,
        sortBy: state.sortBy,
        sectionName,
        mine: state.mine,
        hasDirs: state.dirs.length > 0,
        journalLimitZero,
        query: state.query,
        shardLoading: state.shardLoading,
        failedShards: state.failedShards,
        days: state.days,
        lang
      });
      const folioHtml = renderFolio({
        desk: true,
        paper,
        detail,
        list: queryResult.items,
        detailLoading: state.detailLoading,
        detailError: state.detailError,
        readIds: state.readIds,
        savedIds: state.savedIds,
        absLang: state.absLang,
        lang,
        filters: state.filters,
        mine: state.mine,
        hasDirs: state.dirs.length > 0,
        journalLimitZero,
        query: state.query,
        days: state.days,
        deepReviewText: deepEntry?.text || '',
        deepReviewModel: deepEntry?.model || '',
        deepReviewRunning: state.deepReviewRunning
      });
      appEl.innerHTML = `<div class="desk">${dirHtml}${folioHtml}</div>`;
    } else {
      appEl.innerHTML = renderPreferencesView({
        tab: state.tab,
        jtab: state.jtab,
        editIndex: state.editIndex,
        days: state.days,
        lang,
        dirs: state.dirs,
        dirMatchCounts: computeDirMatchCounts(),
        journalCatalog: catalog.journalCatalog,
        myJournals: state.myJournals,
        extJournals: state.extJournals,
        favIds: Array.from(state.savedIds),
        catalog,
        aiConfig: loadAIConfig(),
        aiStatus: state.aiStatus
      });
    }

    initVirtualList();
    preparePaperSurface();
    if (previousDial && state.view === 0) easeDial(previousDial, document);
    if (paper && state.view !== 2) {
      loadSelectedDetail(paper, { prefetch: !isBoot });
    }
  };

  const refresh = () => {
    if (state.view === 2) {
      state.view = 0;
      $$('[data-view]').forEach(b => {
        const active = Number(b.dataset.view) === 0;
        b.classList.toggle('on', active);
        b.setAttribute('aria-pressed', String(active));
      });
    }
    render(false);
    updateWindowControls();
    if ($('#pop') && !$('#pop').hidden) drawPop();
  };

  const changeDays = async (nextDays, { persist = true } = {}) => {
    const target = Math.max(1, Math.min(90, Math.round(Number(nextDays) || 1)));
    state.days = target;
    if (persist) persistView();
    updateWindowControls();
    refresh();

    const needed = catalog.loadedShards.size === 4
      ? []
      : (target <= 1 ? ['1d'] : target <= 7 ? ['1d', '7d'] : target <= 30 ? ['1d', '7d', '30d'] : ['1d', '7d', '30d', '90d'])
          .filter(s => !catalog.loadedShards.has(s));
    if (needed.length === 0) return;

    state.shardLoading = true;
    render(false);
    const res = await catalog.ensureWindow(target);
    if (!res.stale) {
      state.shardLoading = false;
      state.failedShards = res.failed;
      if (pendingRestoreId) {
        recalc();
        if (queryResult.items.some(p => p.id === pendingRestoreId)) {
          state.current = pendingRestoreId;
        }
        pendingRestoreId = '';
      }
      render(false);
      updateWindowControls();
      if ($('#pop') && !$('#pop').hidden) drawPop();
    }
  };

  const showPaper = id => {
    if (!queryResult.items.some(p => p.id === id)) return;
    rememberScrollPosition();
    state.current = id;
    pendingRestoreId = '';
    persistView();
    state.detailLoading = false;
    state.detailError = false;
    state.deepReviewRunning = false;

    renderCurrentFolioOnly();
    if (state.view === 0) {
      const oldTime = $('.beam')?.getAnimations?.()[0]?.currentTime;
      const stage = $('.stage');
      if (stage) {
        stage.innerHTML = renderScope({
          groups,
          baseCount: queryResult.baseItems.length,
          shownCount: queryResult.items.length,
          section: state.section,
          mine: state.mine,
          page: state.page,
          lang: getLang()
        });
        const anim = $('.beam')?.getAnimations?.()[0];
        if (anim && oldTime) anim.currentTime = oldTime;
      }
    }
    revealSelectedRow(queryResult.items, state.current);
    renderVisibleRows({
      list: queryResult.items,
      currentId: state.current,
      readIds: state.readIds,
      savedIds: state.savedIds,
      lang: getLang(),
      force: true
    });
    const paper = selectedPaper();
    if (paper) loadSelectedDetail(paper);
    if (window.innerWidth <= (state.view === 1 ? 805 : 610)) {
      $('.folio')?.scrollIntoView({ block: 'start' });
    }
  };

  const resetFilters = (all = false) => {
    state.query = '';
    state.section = '';
    state.filters = freshFilters();
    state.journalTab = 'hot';
    state.journalSearch = '';
    if (all) {
      state.days = 90;
      state.mine = false;
      state.page = 0;
    }
    persistView();
  };

  const readInDesk = async (id, expandAll = false) => {
    if (expandAll && !catalog.byId.has(String(id))) {
      await changeDays(90);
    }
    if (expandAll && !queryResult.items.some(p => p.id === id)) {
      resetFilters(true);
      await changeDays(90);
    }
    state.current = String(id);
    state.view = 1;
    render();
    if (window.innerWidth <= 805) $('.folio')?.scrollIntoView({ block: 'start' });
  };

  const switchLens = () => {
    perspectives.set(state.mine, {
      filters: state.filters,
      query: state.query,
      section: state.section,
      current: state.current,
      page: state.page
    });
    state.mine = !state.mine;
    const prev = perspectives.get(state.mine);
    state.filters = prev?.filters || freshFilters();
    state.query = prev?.query || '';
    state.section = prev?.section || '';
    state.page = prev?.page || 0;
    state.current = prev?.current || '';
    if (state.view === 2) state.view = 0;
    render();
  };

  const toggleRead = () => {
    if (!state.current) return;
    if (state.readIds.has(state.current)) state.readIds.delete(state.current);
    else state.readIds.add(state.current);
    persistView();
    render(false);
  };

  const advance = (delta, mark = false) => {
    const cur = selectedPaper();
    if (!cur) return;
    const idx = queryResult.items.indexOf(cur);
    const next = queryResult.items[idx + delta];
    if (mark) {
      state.readIds.add(state.current);
      persistView();
      if (next) state.current = next.id;
      else showToast(t('toast.lastPaper', null, getLang()));
      render(false);
    } else if (next) {
      showPaper(next.id);
    }
  };

  const selectDirection = id => {
    state.section = state.section === id ? '' : id;
    if (state.section) {
      const idx = groups.findIndex(g => g.id === state.section);
      state.page = Math.max(0, Math.floor(idx / DIAL_CAPACITY));
    }
    refresh();
  };

  const goMine = dirIndex => {
    state.mine = true;
    state.view = 0;
    state.page = dirIndex == null ? 0 : Math.floor(dirIndex / DIAL_CAPACITY);
    resetFilters();
    state.section = dirIndex == null ? '' : (state.dirs[dirIndex]?.id || '');
    state.current = '';
    render();
  };

  const toggleStar = id => {
    const sid = String(id);
    const wasSaved = state.savedIds.has(sid);
    if (wasSaved) state.savedIds.delete(sid);
    else state.savedIds.add(sid);
    persistView();
    if (state.view === 2 || state.filters.saved) {
      render(false);
      return;
    }
    const paper = catalog.byId.get(sid)?.raw || { id: sid };
    const lang = getLang();
    $$('[data-star]').filter(el => el.dataset.star === sid).forEach(el => {
      el.outerHTML = renderStarButton(paper, !wasSaved, lang);
    });
    showToast(wasSaved ? t('toast.starRemoved', null, lang) : t('toast.starAdded', null, lang));
  };

  const togglePool = (poolName, on) => {
    const keys = catalog.journalCatalog
      .filter(j => j.pool === poolName)
      .map(j => j.abbr.toUpperCase());
    const set = new Set(state.myJournals.picks.map(k => k.toUpperCase()));
    if (on) {
      for (const k of keys) set.add(k);
    } else {
      for (const k of keys) set.delete(k);
    }
    state.myJournals.picks = Array.from(set);
    saveMyJournals(state.myJournals);
    render(false);
  };

  const exportConfig = () => {
    const payload = {
      v: 3,
      lang: getLang(),
      dark: state.dark,
      days: state.days,
      read: Array.from(state.readIds),
      favs: Array.from(state.savedIds),
      dirs: state.dirs,
      myJournals: state.myJournals,
      extJournals: state.extJournals
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'thoradar-settings.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  };

  const importInput = $('#import');
  if (importInput) {
    importInput.onchange = async e => {
      const file = e.target.files?.[0];
      e.target.value = '';
      if (!file) return;
      const lang = getLang();
      try {
        if (file.size > 1000000) throw new Error('too large');
        const raw = JSON.parse(await file.text());
        if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw new Error('invalid');
        if (raw.v !== undefined && (!Number.isInteger(raw.v) || raw.v < 1 || raw.v > 3)) throw new Error('bad version');
        const recognized = ['dirs', 'myJournals', 'selected', 'extJournals', 'extra', 'read', 'favs', 'days', 'dark', 'lang'];
        if (!recognized.some(k => k in raw)) throw new Error('empty config');
        if (raw.dirs !== undefined && (!Array.isArray(raw.dirs) || !raw.dirs.every(d => d && typeof d === 'object' && typeof d.name === 'string' && typeof d.keys === 'string'))) {
          throw new Error('bad dirs');
        }
        if (raw.myJournals !== undefined && (!raw.myJournals || typeof raw.myJournals !== 'object' || !Array.isArray(raw.myJournals.picks))) {
          throw new Error('bad myJournals');
        }
        if (raw.read !== undefined && !Array.isArray(raw.read)) throw new Error('bad read');
        if (raw.favs !== undefined && !Array.isArray(raw.favs)) throw new Error('bad favs');
        if (!confirm(t('prefs.importConfirm', null, lang))) return;
        if (raw.lang === 'en' || raw.lang === 'zh') {
          setLang(raw.lang);
          state.absLang = raw.lang;
        }
        if (typeof raw.dark === 'boolean') state.dark = raw.dark;
        if (raw.days != null) state.days = normalizeSavedDays(raw.days);
        if (Array.isArray(raw.read)) state.readIds = new Set(raw.read.map(String));
        if (Array.isArray(raw.favs)) state.savedIds = new Set(raw.favs.map(String));
        if (Array.isArray(raw.dirs)) {
          state.dirs = raw.dirs
            .map((d, i) => ({ id: d.id || `t_imp_${i}`, name: d.name.trim().slice(0, 20), keys: d.keys.trim().slice(0, 500) }))
            .filter(d => d.name && d.keys);
          savePersonalDirs(state.dirs);
        }
        if (raw.myJournals && Array.isArray(raw.myJournals.picks)) {
          state.myJournals = {
            v: 1,
            picks: raw.myJournals.picks.map(k => String(k).trim().toUpperCase()).filter(Boolean),
            filterOn: Boolean(raw.myJournals.filterOn)
          };
          saveMyJournals(state.myJournals);
        } else if (Array.isArray(raw.selected)) {
          state.myJournals = {
            v: 1,
            picks: raw.selected.map(k => String(k).trim().toUpperCase()).filter(Boolean),
            filterOn: Boolean(raw.limit)
          };
          saveMyJournals(state.myJournals);
        }
        if (raw.extJournals && Array.isArray(raw.extJournals.journals)) {
          state.extJournals = { v: 1, journals: raw.extJournals.journals };
          saveExtJournals(state.extJournals.journals);
        } else if (Array.isArray(raw.extra)) {
          state.extJournals = { v: 1, journals: raw.extra.map(x => ({ k: String(x).toUpperCase(), title: String(x), nlm: '' })) };
          saveExtJournals(state.extJournals.journals);
        }
        persistView();
        perspectives.clear();
        state.editIndex = -1;
        state.page = 0;
        state.section = '';
        await changeDays(state.days);
        render();
        showToast(t('prefs.importOk', {
          dirs: state.dirs.length,
          picks: state.myJournals.picks.length,
          favs: state.savedIds.size
        }, getLang()));
      } catch (_) {
        showToast(t('prefs.importBad', null, lang));
      }
    };
  }

  const actions = {
    filters: () => {
      const el = $('#pop');
      const willOpen = el ? el.hidden : false;
      togglePop(willOpen);
      if (!willOpen) $('#filters')?.focus();
    },
    reset: () => {
      resetFilters();
      const qEl = $('#q');
      if (qEl) qEl.value = '';
      refresh();
    },
    'clear-sources': () => {
      state.filters.source = [];
      state.journalSearch = '';
      state.journalTab = 'hot';
      refresh();
    },
    'expand-90d': () => {
      changeDays(90);
    },
    'go-journals': () => {
      state.tab = 1;
      state.view = 2;
      render();
    },
    'clear-journal-limit': () => {
      state.myJournals.filterOn = false;
      saveMyJournals(state.myJournals);
      refresh();
    },
    'show-all': () => {
      resetFilters(true);
      changeDays(90);
      render();
    },
    lens: switchLens,
    'toggle-read': toggleRead,
    theme: () => {
      state.dark = !state.dark;
      applyTheme();
      persistView();
      renderMasthead();
    },
    lang: () => {
      const activeJump = $('.margin button.active')?.dataset?.jump || '';
      const next = getLang() === 'zh' ? 'en' : 'zh';
      setLang(next);
      if (state.absLang !== 'both') state.absLang = next;
      render();
      if (state.view === 1 && activeJump) {
        jumpToSection(activeJump, document);
      }
    },
    sort: () => {
      state.sortBy = state.sortBy === 'score' ? 'date' : 'score';
      state.current = '';
      refresh();
    },
    'page-up': () => {
      const sc = $('.vlist');
      if (sc) sc.scrollBy(0, -Math.max(1, Math.floor(sc.clientHeight / ROW_HEIGHT)) * ROW_HEIGHT);
    },
    'page-down': () => {
      const sc = $('.vlist');
      if (sc) sc.scrollBy(0, Math.max(1, Math.floor(sc.clientHeight / ROW_HEIGHT)) * ROW_HEIGHT);
    },
    'reset-dir': () => {
      if (state.section) selectDirection(state.section);
      else if (state.mine && !state.dirs.length) {
        state.tab = 0;
        state.view = 2;
        render();
      }
    },
    'prev-group': () => { state.page = Math.max(0, state.page - 1); state.section = ''; refresh(); },
    'next-group': () => { state.page++; state.section = ''; refresh(); },
    next: () => advance(1),
    prev: () => advance(-1),
    'read-next': () => advance(1, true),
    expand: () => readInDesk(state.current),
    directions: () => { state.view = 2; state.tab = 0; state.editIndex = -1; render(); },
    'my-radar': () => goMine(),
    'edit-dir': btn => {
      state.editIndex = Number(btn.dataset.index);
      render(false);
      $('#topic-form input')?.focus();
    },
    'new-dir': () => { state.editIndex = -1; render(false); },
    'delete-dir': btn => {
      if (!confirm(t('prefs.deleteConfirm', null, getLang()))) return;
      state.dirs.splice(Number(btn.dataset.index), 1);
      savePersonalDirs(state.dirs);
      perspectives.delete(true);
      state.editIndex = -1;
      if (state.mine) { state.page = 0; state.section = ''; }
      render(false);
    },
    'select-core': () => togglePool('official', true),
    'clear-core': () => togglePool('official', false),
    'select-ext': () => togglePool('extension', true),
    'clear-ext': () => togglePool('extension', false),
    'remove-custom-journal': btn => {
      const key = String(btn.dataset.key || '').toUpperCase();
      state.extJournals.journals = state.extJournals.journals.filter(j => j.k.toUpperCase() !== key);
      state.myJournals.picks = state.myJournals.picks.filter(k => k.toUpperCase() !== key);
      saveExtJournals(state.extJournals.journals);
      saveMyJournals(state.myJournals);
      render(false);
    },
    export: exportConfig,
    import: () => $('#import')?.click(),
    'retry-shards': async () => {
      state.shardLoading = true;
      render(false);
      const res = await catalog.retryFailedShards();
      state.shardLoading = false;
      state.failedShards = res.failed;
      render(false);
      if ($('#pop') && !$('#pop').hidden) drawPop();
    },
    'retry-detail': () => {
      const p = selectedPaper();
      if (p) loadSelectedDetail(p);
    },
    'deep-review': async () => {
      const p = selectedPaper();
      if (!p || p.paused === true) return;
      state.deepReviewRunning = true;
      renderCurrentFolioOnly();
      try {
        const det = catalog.getCachedDetail(p.id);
        await runDeepReview(p, det, getLang(), { force: false });
      } catch (err) {
        showToast(err?.message || 'AI error');
      } finally {
        state.deepReviewRunning = false;
        renderCurrentFolioOnly();
      }
    },
    'deep-review-regen': async () => {
      const p = selectedPaper();
      if (!p || p.paused === true) return;
      state.deepReviewRunning = true;
      renderCurrentFolioOnly();
      try {
        const det = catalog.getCachedDetail(p.id);
        await runDeepReview(p, det, getLang(), { force: true });
      } catch (err) {
        showToast(err?.message || 'AI error');
      } finally {
        state.deepReviewRunning = false;
        renderCurrentFolioOnly();
      }
    },
    'test-api': async () => {
      const form = $('#api-form');
      const statusEl = $('#api-status');
      if (!form || !statusEl) return;
      const fd = new FormData(form);
      const lang = getLang();
      state.aiStatus = t('prefs.apiTesting', null, lang);
      statusEl.textContent = state.aiStatus;
      const res = await testAIConnection({
        baseUrl: fd.get('url'),
        apiKey: fd.get('apiKey'),
        model: fd.get('model'),
        lang
      });
      state.aiStatus = res.message;
      statusEl.textContent = res.message;
    }
  };

  // Global delegated event handlers
  document.addEventListener('click', e => {
    if (!e.target.closest('.searchset')) togglePop(false);
    const b = e.target.closest('button,[data-dir]');
    if (!b || b.disabled) return;
    const a = b.dataset;

    if (a.act && actions[a.act]) {
      actions[a.act](b);
    } else if (a.view !== undefined) {
      const targetView = Number(a.view);
      if (state.view !== targetView) {
        state.view = targetView;
        if (targetView === 2) state.editIndex = -1;
        else persistView();
        render();
      }
    } else if (a.days !== undefined) {
      changeDays(Number(a.days));
    } else if (a.filter) {
      if (typeof state.filters[a.filter] === 'boolean') {
        state.filters[a.filter] = !state.filters[a.filter];
      } else {
        const arr = state.filters[a.filter];
        state.filters[a.filter] = arr.includes(a.value)
          ? arr.filter(k => k !== a.value)
          : [...arr, a.value];
      }
      if (a.filter === 'tier') persistView();
      refresh();
    } else if (a.indexTab) {
      state.journalTab = a.indexTab;
      state.journalSearch = '';
      const sq = $('#source-q');
      if (sq) sq.value = '';
      renderSourceRows();
      const sl = $('.source-list');
      if (sl) sl.scrollTop = 0;
      $(`[data-index-tab="${state.journalTab}"]`)?.focus({ preventScroll: true });
    } else if (a.jump) {
      jumpToSection(a.jump, document);
    } else if (a.star) {
      toggleStar(a.star);
    } else if (a.dir) {
      selectDirection(a.dir);
    } else if (a.id) {
      showPaper(a.id);
    } else if (a.abstract !== undefined) {
      state.absLang = ['zh', 'en', 'both'][Number(a.abstract)] || 'zh';
      $$('[data-abs-id]').forEach(el => {
        const p = catalog.byId.get(el.dataset.absId)?.raw;
        const d = p ? catalog.getCachedDetail(p.id) : null;
        if (p && d) el.outerHTML = renderAbstractsSection(p, d, state.absLang, getLang());
      });
      updateReadingMargin(document);
    } else if (a.folder !== undefined) {
      const f = Number(a.folder);
      if (f === 0) {
        state.filters.unread = false;
        state.filters.saved = false;
      } else {
        const key = f === 1 ? 'unread' : 'saved';
        state.filters[key] = !state.filters[key];
      }
      refresh();
    } else if (a.tab !== undefined) {
      state.tab = Number(a.tab);
      state.editIndex = -1;
      render(false);
    } else if (a.jtab !== undefined) {
      state.jtab = Number(a.jtab);
      render(false);
    } else if (a.topic !== undefined) {
      goMine(Number(a.topic));
    } else if (a.favorite) {
      readInDesk(a.favorite, true);
    }
  });

  document.addEventListener('compositionstart', e => {
    if (e.target?.id === 'q') isComposing = true;
  });
  document.addEventListener('compositionend', e => {
    if (e.target?.id === 'q') {
      isComposing = false;
      state.query = e.target.value;
      state.current = '';
      refresh();
    }
  });

  document.addEventListener('input', e => {
    const el = e.target;
    if (!el) return;
    if (el.id === 'q') {
      if (isComposing) return;
      state.query = el.value;
      state.current = '';
      refresh();
    } else if (el.id === 'days') {
      changeDays(Number(el.value));
    } else if (el.id === 'source-q') {
      state.journalSearch = el.value;
      renderSourceRows();
      const sl = $('.source-list');
      if (sl) sl.scrollTop = 0;
    } else if (el.id === 'journal-query') {
      const grid = $('.journals');
      if (grid) {
        grid.innerHTML = renderJournalGrid({
          journalCatalog: catalog.journalCatalog,
          myJournals: state.myJournals,
          extJournals: state.extJournals,
          jtab: state.jtab,
          query: el.value,
          lang: getLang()
        });
      }
    } else if (el.id === 'restrict') {
      state.myJournals.filterOn = el.checked;
      saveMyJournals(state.myJournals);
    } else if (el.dataset?.journal) {
      const key = el.dataset.journal.toUpperCase();
      if (el.checked) {
        if (!state.myJournals.picks.includes(key)) state.myJournals.picks.push(key);
      } else {
        state.myJournals.picks = state.myJournals.picks.filter(k => k.toUpperCase() !== key);
      }
      saveMyJournals(state.myJournals);
      const countEl = $('#journal-count');
      if (countEl) countEl.textContent = buildJournalSummary(catalog.journalCatalog, state.myJournals, state.extJournals, getLang());
    }
  });

  document.addEventListener('submit', e => {
    const form = e.target;
    if (!form) return;
    e.preventDefault();
    const fd = new FormData(form);
    const lang = getLang();

    if (form.id === 'topic-form') {
      const name = String(fd.get('name') || '').trim();
      const keys = String(fd.get('keys') || '').trim();
      if (!name || !keys.replace(/[,，、；;\s]/g, '')) {
        showToast(t('toast.fillTopic', null, lang));
        return;
      }
      const idx = state.editIndex === -1 ? state.dirs.length : state.editIndex;
      const existingId = state.dirs[idx]?.id || `t_${Date.now().toString(36)}`;
      state.dirs[idx] = { id: existingId, name, keys };
      state.editIndex = -1;
      savePersonalDirs(state.dirs);
      goMine(idx);
    } else if (form.id === 'add-journal') {
      const name = String(fd.get('journal') || '').trim();
      if (!name) return;
      const norm = normalizeText(name);
      const existingCatalog = catalog.journalCatalog.find(
        j => normalizeText(j.abbr) === norm || normalizeText(j.title) === norm
      );
      const existingExt = state.extJournals.journals.find(
        j => normalizeText(j.k) === norm || normalizeText(j.title) === norm
      );
      const key = existingCatalog
        ? existingCatalog.abbr.toUpperCase()
        : (existingExt ? existingExt.k.toUpperCase() : name.toUpperCase());

      if (!existingCatalog && !existingExt) {
        state.extJournals.journals.push({ k: key, title: name, nlm: '' });
        saveExtJournals(state.extJournals.journals);
      }
      if (!state.myJournals.picks.includes(key)) state.myJournals.picks.push(key);
      saveMyJournals(state.myJournals);
      render(false);
      showToast(existingCatalog || existingExt ? t('toast.journalExists', null, lang) : t('toast.journalAdded', null, lang));
    } else if (form.id === 'api-form') {
      saveAIConfig({
        baseUrl: fd.get('url'),
        apiKey: fd.get('apiKey'),
        model: fd.get('model'),
        sessionOnly: fd.get('sessionOnly') === 'on'
      });
      state.aiStatus = t('prefs.apiSaved', null, lang);
      const st = $('#api-status');
      if (st) st.textContent = state.aiStatus;
    }
  });

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      if ($('#pop') && !$('#pop').hidden) {
        togglePop(false);
        $('#filters')?.focus();
      }
      return;
    }
    if (/INPUT|TEXTAREA|SELECT/.test(e.target?.tagName || '') || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === '/') {
      e.preventDefault();
      togglePop(false);
      const q = $('#q');
      if (q) { q.focus(); q.select(); }
      return;
    }
    if ($('.folio') && $('#pop')?.hidden && (e.key === 'ArrowUp' || e.key === 'ArrowDown' || e.key === 'j' || e.key === 'k')) {
      e.preventDefault();
      advance(e.key === 'ArrowUp' || e.key === 'k' ? -1 : 1);
    }
  });

  const hintDir = (el, show) => {
    if (el.closest('.pop')) return;
    $$(`[data-dir="${el.dataset.dir}"]`).forEach(n => n.classList.toggle('hot', show));
  };
  for (const evName of ['pointerover', 'pointerout', 'focusin', 'focusout']) {
    document.addEventListener(evName, e => {
      const el = e.target?.closest?.('[data-dir]');
      if (el && !el.contains(e.relatedTarget)) {
        hintDir(el, evName === 'pointerover' || evName === 'focusin');
      }
    });
  }

  window.addEventListener('resize', () => {
    renderVisibleRows({
      list: queryResult.items,
      currentId: state.current,
      readIds: state.readIds,
      savedIds: state.savedIds,
      lang: getLang(),
      force: true
    });
    updateReadingMargin(document);
  });

  // Initial render (zero extra network calls when restoredDays === 1 and #thoradar-boot has 1d papers)
  render(true, { isBoot: true });
  if (state.days > 1) {
    changeDays(state.days, { persist: false });
  } else if (catalog.items.length === 0 && catalog.fetcher) {
    catalog.ensureWindow(1).then(() => render(true)).catch(() => {});
  }
}

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp, { once: true });
  } else {
    initApp();
  }
}
