import { CatalogEngine, normalizeText, parseDateParts, windowStatus, validBoot, ReleaseChanged } from './catalog.js';
import {
  initLang, getLang, setLang, t, STUDY_KINDS,
  formatPaperCount, formatDayLabel, categoryLabel
} from './i18n.js';
import {
  DIAL_CAPACITY, renderInstrument
} from './radar.js';
import {
  SITE_ORIGIN, esc, icon, iconBtn, renderStreamList,
  renderFolio, renderAbstractsSection, renderStarButton,
  updateReadingMargin, jumpToSection, displayTitle, isPausedPaper, extractPmid,
  canonicalPaperUrl, buildPaperBriefText, buildIssueReportText, summarizeReportPayload
} from './reader.js';
export { buildPaperBriefText, buildIssueReportText };
import {
  STORAGE_KEYS, loadViewState, saveViewState, persistPreferencesBatch, buildExportPayload, sanitizeIds,
  parseImport, requireJournalCatalog, hasJournalCatalog,
  loadPersonalDirs, compilePersonalDirs,
  loadMyJournals, loadExtJournals,
  buildJournalSummary, renderJournalGrid, renderPreferencesView
} from './personal.js';

const ALL_TIERS = ['S', 'A', 'B', 'C', 'D'];
const WINDOW_PRESETS = [1, 7, 30, 90];
const LIST_PAGE_SIZE = 60;

export function normalizeSavedDays(rawDays) {
  const n = Number(rawDays);
  if (!Number.isFinite(n) || n <= 1) return 1;
  if (n >= 90) return 90;
  return Math.round(n);
}

export function parsePmidHash(hash) {
  const raw = String(hash ?? '').trim();
  const m = /^#?pmid=(\d+)$/i.exec(raw);
  return m ? m[1] : null;
}

async function copyText(text) {
  const str = String(text ?? '');
  if (!str) return false;
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(str);
      return true;
    }
  } catch {
    // Fallback to textarea + execCommand when Clipboard API is blocked or unavailable.
  }
  try {
    if (typeof document === 'undefined') return false;
    const ta = document.createElement('textarea');
    ta.value = str;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.top = '-9999px';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    return Boolean(ok);
  } catch {
    return false;
  }
}

function readBootJson() {
  try {
    const data = JSON.parse(document.getElementById('thoradar-boot')?.textContent || '{}');
    if (validBoot(data)) return data;
  } catch {
    // Recover from published boot.json when inline script is unavailable.
  }
  return null;
}

async function recoverBoot() {
  const startup = document.getElementById('startup');
  if (startup) {
    startup.dataset.recovering = 'true';
    startup.querySelector('button').hidden = true;
    startup.querySelector('span').textContent = t('startup.loading');
    startup.hidden = false;
  }
  try {
    const response = await fetch('./data/v2/boot.json', { signal: AbortSignal.timeout(8000), cache: 'no-store' });
    if (response.ok) {
      const data = await response.json();
      if (validBoot(data)) return data;
    }
  } catch {
    // Fall through to manifest/index loader retry UI.
  }
  return {};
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
  return { unread: false, saved: false, source: [], tier: [], kind: [] };
}

export function paintStars(buttons, savedIds, papers, lang) {
  for (const el of buttons) {
    const key = el.dataset.star;
    const pressed = savedIds.has(key);
    if (el.getAttribute('aria-pressed') === String(pressed)) continue;
    const paper = papers.get(key)?.raw || { id: key };
    el.outerHTML = renderStarButton(paper, pressed, lang);
  }
}

function showStartupFailure() {
  const box = document.getElementById('startup');
  if (!box) return;
  delete box.dataset.recovering;
  box.dataset.failed = 'true';
  const button = box.querySelector('button');
  button.hidden = false;
  button.onclick = () => location.reload();
  box.querySelector('span').textContent = t('startup.failed');
  button.textContent = t('startup.reload');
  box.hidden = false;
}

function isMobileViewport() {
  return typeof window !== 'undefined' && window.innerWidth <= 805;
}

async function initApp() {
  try {
    initLang();
    await startApp();
  } catch (error) {
    console.error('Startup failed', error);
    showStartupFailure();
  }
}

async function startApp() {
  const boot = readBootJson() || await recoverBoot();
  const catalog = new CatalogEngine(boot);
  const journalsReady = hasJournalCatalog(catalog.journalCatalog);

  const savedView = loadViewState();
  const initialDark = savedView.v === 1 && savedView.dark === true;
  const restoredDays = savedView.v === 1 && savedView.days != null
    ? normalizeSavedDays(savedView.days)
    : 7;
  const initialRead = sanitizeIds(savedView.read);
  const initialFavs = sanitizeIds(savedView.favs);
  const initialFilters = freshFilters();
  if (savedView.v === 1 && Array.isArray(savedView.tiers)) {
    const validTiers = [...new Set(savedView.tiers.map(x => String(x).toUpperCase()).filter(x => ALL_TIERS.includes(x)))];
    if (validTiers.length > 0 && validTiers.length < ALL_TIERS.length) {
      initialFilters.tier = validTiers;
    }
  }

  const state = {
    days: restoredDays,
    query: '',
    sortBy: 'date',
    filters: initialFilters,
    section: '', // '' | 'cat:<id>' | 'topic:<id>'
    current: '',
    absLang: getLang(),
    dark: initialDark,
    listLimit: LIST_PAGE_SIZE,
    mobileDetail: false,
    mobileSearchOpen: false,
    windowMenuOpen: false,
    tab: 0,
    jtab: 0,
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
    releaseChanged: false,
    detailLoading: false,
    detailError: false,
    missingPmid: '',
    connectOpen: false,
    connectTab: 'reports',
    reportKind: 'weekly',
    settingsOpen: false,
    radarOpen: false
  };

  let queryResult = { items: [], poolItems: [], baseItems: [], windowItems: [], totalInWindow: 0, facets: {}, dirCounts: {} };
  let officialGroups = [];
  let topicGroups = [];
  let sourcesIndex = [];
  let toastTimer = 0;
  let isComposing = false;
  let pmidRouteSeq = 0;
  let openSequence = 0;
  let savedListScrollY = 0;
  let detailPushed = false;
  let modalTrigger = null;
  const reportsState = { status: 'idle', weekly: null, monthly: null, weeklyError: false, monthlyError: false };
  const scrollPositions = new Map();

  const $ = s => document.querySelector(s);
  const $$ = s => Array.from(document.querySelectorAll(s));

  const applyTheme = () => {
    document.documentElement.dataset.theme = state.dark ? 'dark' : 'light';
    document.documentElement.classList.toggle('dark', state.dark);
  };
  applyTheme();

  let failedOperation;
  const showToast = (msg, failure) => {
    failedOperation = failure;
    const el = $('#toast');
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 3000);
  };

  const viewSnapshot = () => ({
    dark: state.dark,
    days: state.days,
    view: 1,
    current: state.current || '',
    tiers: state.filters.tier.length ? state.filters.tier.slice().sort() : ALL_TIERS.slice(),
    read: Array.from(state.readIds),
    favs: Array.from(state.savedIds)
  });

  const clearFailure = operation => {
    if (failedOperation === operation) {
      failedOperation = undefined;
      const toast = $('#toast');
      if (toast) {
        toast.hidden = true;
        toast.textContent = '';
      }
    }
  };

  const persistView = (operation = 'view') => {
    const ok = saveViewState(viewSnapshot());
    if (!ok) showToast(t('toast.storageErr', null, getLang()), operation);
    else clearFailure(operation);
    return ok;
  };

  const savePreferences = (patch, operation = 'journals') => {
    if (operation === 'journals' && !journalsReady) {
      showToast(t('prefs.catalogPending'));
      return false;
    }
    if (!persistPreferencesBatch(patch)) {
      showToast(t('toast.storageErr', null, getLang()), operation);
      return false;
    }
    Object.assign(state, patch);
    clearFailure(operation);
    return true;
  };

  const buildAllowedJournalSet = () => {
    if (!state.myJournals.filterOn) return null;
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

  const recalc = (resetSelection = false) => {
    const lang = getLang();
    const compiledDirs = compilePersonalDirs(state.dirs);
    const personalJournalKeys = buildAllowedJournalSet();
    const isCat = state.section.startsWith('cat:');
    const isTopic = state.section.startsWith('topic:');
    const activeCat = isCat ? state.section.slice(4) : null;
    const activeTopicId = isTopic ? state.section.slice(6) : null;
    const activeTopic = activeTopicId ? compiledDirs.find(d => d.id === activeTopicId) || null : null;

    if (isTopic && !activeTopic) {
      state.section = '';
    }

    const baseOpts = {
      days: state.days,
      search: state.query,
      unread: state.filters.unread,
      saved: state.filters.saved,
      readIds: state.readIds,
      savedIds: state.savedIds,
      personalJournalKeys,
      sources: state.filters.source,
      kinds: state.filters.kind,
      tiers: state.filters.tier.length ? new Set(state.filters.tier) : null,
      sortBy: state.sortBy
    };

    const officialResult = catalog.query({
      ...baseOpts,
      category: activeCat
    });

    if (activeTopic) {
      queryResult = catalog.query({
        ...baseOpts,
        personalDirs: [activeTopic],
        personalDirId: activeTopic.id
      });
    } else {
      queryResult = officialResult;
    }

    const dirs = catalog.getDirections();
    const catFacets = officialResult.facets.category || {};
    officialGroups = dirs.map(d => ({
      id: d.id,
      name: categoryLabel(d.id, d.zh, lang, dirs),
      count: catFacets[d.id] || 0
    }));

    // Compute custom topic counts over officialResult.baseItems (same window & filters, excluding direction).
    const tCounts = Object.create(null);
    for (const d of compiledDirs) tCounts[d.id] = 0;
    for (const raw of officialResult.baseItems) {
      const compiled = catalog.byId.get(raw.id);
      if (!compiled) continue;
      for (const d of compiledDirs) {
        if (catalog.matchesPersonalDir(compiled, d)) tCounts[d.id]++;
      }
    }
    topicGroups = compiledDirs.map(d => ({
      id: d.id,
      name: d.name,
      count: tCounts[d.id] || 0
    }));

    if (isCat && !dirs.some(d => d.id === activeCat)) {
      state.section = '';
      queryResult = catalog.query(baseOpts);
    }

    if (resetSelection || !queryResult.items.some(p => p.id === state.current)) {
      state.current = queryResult.items[0]?.id || '';
    }
  };

  const selectedPaper = () => queryResult.items.find(p => p.id === state.current) || null;

  const activeFilterCount = () =>
    Number(state.filters.unread)
    + Number(state.filters.saved)
    + Number(Boolean(state.section))
    + state.filters.source.length
    + state.filters.tier.length
    + state.filters.kind.length
    + Number(state.myJournals.filterOn);

  const formatWindowChip = (days, lang) =>
    days === 1 ? t('window.today', null, lang) : formatDayLabel(days, lang);

  const syncPaperHash = (paper, push = false) => {
    const id = String(paper?.id || '').trim();
    if (!id || typeof history === 'undefined' || typeof location === 'undefined') return;
    const target = '#pmid=' + encodeURIComponent(id);
    if (location.hash === target) return;
    try {
      if (push) history.pushState({ thoradarDetail: id }, '', target);
      else history.replaceState(history.state, '', target);
    } catch {
      // Compatible with file:// and restricted origins.
    }
  };

  const clearPaperHash = () => {
    if (typeof history === 'undefined' || typeof location === 'undefined') return;
    if (!location.hash) return;
    try {
      history.replaceState(null, '', location.pathname + location.search);
    } catch {
      // Ignore under restricted origins.
    }
  };

  const renderRouteBanner = () => {
    const el = $('#route-banner');
    if (!el) return;
    const pmid = state.missingPmid;
    if (!pmid) {
      el.hidden = true;
      el.replaceChildren();
      return;
    }
    const lang = getLang();
    const pubmedUrl = `https://pubmed.ncbi.nlm.nih.gov/${encodeURIComponent(pmid)}/`;
    el.innerHTML = `<div class="route-banner-inner">
      <span>${esc(t('route.pmidMissing', { pmid }, lang))}</span>
      <a class="link" href="${esc(pubmedUrl)}" target="_blank" rel="noopener noreferrer">${esc(t('route.openPubmed', null, lang))} ${icon('out')}</a>
      ${iconBtn('close', 'close-banner', t('route.dismiss', null, lang))}
    </div>`;
    el.hidden = false;
  };

  const clearMissingPmid = () => {
    if (!state.missingPmid) return;
    state.missingPmid = '';
    renderRouteBanner();
  };

  const renderMasthead = () => {
    const lang = getLang();
    document.documentElement.lang = lang === 'en' ? 'en' : 'zh-CN';
    document.title = t('doc.title', null, lang);
    applyTheme();

    const anchorCount = catalog.items.filter(it => it.dayNum === catalog.anchorDay).length;
    const dateShort = String(catalog.anchorDate || '').slice(5).replace('-', '.');
    const filterN = activeFilterCount();
    const filterDetailN = state.filters.source.length + state.filters.tier.length + state.filters.kind.length;
    const searchOpen = state.mobileSearchOpen || Boolean(state.query);
    const topEl = $('#top');
    if (!topEl) return;

    const presetButtons = WINDOW_PRESETS.map(n => {
      const label = n === 1 ? t('window.today', null, lang) : t('window.daysShort', { days: n }, lang);
      return `<button type="button" data-days="${n}" class="${state.days === n ? 'on' : ''}" aria-pressed="${state.days === n}">${esc(label)}</button>`;
    }).join('');

    topEl.innerHTML = `<div class="top-row">
      <div class="brand-wrap">
        <button type="button" class="brand" data-act="brand-home" title="${esc(t('brand.name', null, lang))}">
          <svg class="mark" width="32" height="32" viewBox="0 0 44 44" fill="none" stroke="currentColor" aria-hidden="true">
            <circle cx="22" cy="22" r="19" stroke-width="1.8"/>
            <circle cx="22" cy="22" r="12.5"/>
            <circle cx="22" cy="22" r="6.5" opacity=".65"/>
            <path d="M22 1v42M1 22h42" opacity=".65"/>
            <path d="M22 22V3a19 19 0 0 1 14 6Z" fill="currentColor" opacity=".18" stroke="none"/>
            <path d="m22 22 14-13" stroke-width="1.6"/>
            <g fill="currentColor"><circle cx="30.5" cy="14" r="2.7"/><circle cx="13.5" cy="28" r="1.65"/></g>
          </svg>
          <span class="bd-ti">${esc(t('brand.name', null, lang))}</span>
        </button>
        <button type="button" class="today-pill ${state.days === 1 ? 'on' : ''}" data-days="${state.days === 1 ? 7 : 1}" title="${esc(formatDateDot(catalog.anchorDate))}">
          <i class="live"></i><span class="mono">${esc(dateShort || '—')}</span><span>·</span><span>${esc(t('list.todayPill', { n: anchorCount }, lang))}</span>
        </button>
      </div>

      <div class="desktop-controls">
        <div class="searchset">
          <label class="search">
            ${icon('search')}
            <input id="q" type="search" autocomplete="off" placeholder="${esc(t('search.ph', null, lang))}" aria-label="${esc(t('search.aria', null, lang))}" value="${esc(state.query)}">
            <kbd>/</kbd>
          </label>
          <button type="button" class="btn ${filterN ? 'on' : ''}" id="filters" data-act="filters" aria-expanded="false" aria-controls="pop" aria-label="${esc(t('filter.btn', null, lang))}">
            ${icon('filter')}<span>${esc(t('filter.btn', null, lang))}</span><i ${filterDetailN ? '' : 'hidden'}>${filterDetailN || ''}</i>
          </button>
        </div>
        <div class="window-pills" role="group" aria-label="${esc(t('window.aria', null, lang))}">
          ${presetButtons}
        </div>
      </div>

      <div class="tools">
        <button type="button" class="icon mobile-only ${searchOpen ? 'on' : ''}" data-act="toggle-search" aria-expanded="${searchOpen}" aria-label="${esc(t('nav.searchBtn', null, lang))}" title="${esc(t('nav.searchBtn', null, lang))}">${icon('search')}</button>
        <button type="button" class="btn desktop-only radar-btn" data-act="open-radar" title="${esc(t('nav.radarBtn', null, lang))}">${icon('radar')}<span>${esc(t('nav.radarBtn', null, lang))}</span></button>
        ${iconBtn('rss', 'connect', t('connect.openTip', null, lang))}
        <button type="button" class="icon desktop-only" data-act="lang" title="${esc(t('lang.tip', null, lang))}">${esc(t('lang.btn', null, lang))}</button>
        <button type="button" class="icon desktop-only" data-act="theme" title="${esc(state.dark ? t('theme.light', null, lang) : t('theme.dark', null, lang))}" aria-label="${esc(state.dark ? t('theme.light', null, lang) : t('theme.dark', null, lang))}">${icon(state.dark ? 'sun' : 'moon')}</button>
        ${iconBtn('settings', 'open-settings', t('nav.settingsBtn', null, lang))}
      </div>
    </div>

    <div class="mobile-bar">
      <div class="window-menu-wrap">
        <button type="button" class="pill-btn ${state.windowMenuOpen ? 'on' : ''}" data-act="toggle-window-menu" aria-expanded="${state.windowMenuOpen}">
          <span>${esc(formatWindowChip(state.days, lang))}</span>${icon('chevron')}
        </button>
        <div class="window-menu panel" ${state.windowMenuOpen ? '' : 'hidden'}>
          ${WINDOW_PRESETS.map(n => {
            const label = n === 1
              ? `${t('window.today', null, lang)} (${anchorCount})`
              : formatDayLabel(n, lang);
            return `<button type="button" data-days="${n}" class="${state.days === n ? 'on' : ''}">${esc(label)}</button>`;
          }).join('')}
        </div>
      </div>
      <button type="button" class="pill-btn ${state.filters.unread ? 'on' : ''}" data-filter="unread" aria-pressed="${state.filters.unread}">${esc(t('list.folderUnread', null, lang))}</button>
      <button type="button" class="pill-btn ${state.filters.saved ? 'on' : ''}" data-filter="saved" aria-pressed="${state.filters.saved}">${esc(t('list.folderSaved', null, lang))}</button>
      <button type="button" class="pill-btn ${filterDetailN || state.myJournals.filterOn ? 'on' : ''}" data-act="filters" aria-controls="pop">
        ${icon('filter')}<span>${esc(t('filter.btn', null, lang))}</span>${filterDetailN ? `<b class="mono">${filterDetailN}</b>` : ''}
      </button>
    </div>

    <div class="mobile-search-bar" ${searchOpen ? '' : 'hidden'}>
      <label class="search">
        ${icon('search')}
        <input id="q-mobile" type="search" autocomplete="off" placeholder="${esc(t('search.ph', null, lang))}" aria-label="${esc(t('search.aria', null, lang))}" value="${esc(state.query)}">
      </label>
      ${state.query ? `<button type="button" class="icon" data-act="clear-query" aria-label="${esc(t('search.clear', null, lang))}">${icon('close')}</button>` : ''}
    </div>
    <div class="pop panel" id="pop" role="dialog" aria-label="${esc(t('filter.title', null, lang))}" hidden></div>`;

    const footLink = $('.foot-link');
    if (footLink) footLink.textContent = t('connect.footBtn', null, lang);
    renderRouteBanner();
    if (state.connectOpen) renderConnectModal();
    if (state.settingsOpen) renderSettingsModal();
    if (state.radarOpen) renderRadarModal();
  };

  const renderDirStrip = () => {
    const lang = getLang();
    const totalBase = officialGroups.reduce((s, g) => s + g.count, 0);
    const officialChips = officialGroups.map(g => {
      const key = `cat:${g.id}`;
      const on = state.section === key;
      return `<button type="button" class="dir-chip ${on ? 'on' : ''}" data-section="${esc(key)}" aria-pressed="${on}"><span>${esc(g.name)}</span><b class="mono">${g.count}</b></button>`;
    }).join('');

    const customChips = topicGroups.map(g => {
      const key = `topic:${g.id}`;
      const on = state.section === key;
      return `<button type="button" class="dir-chip is-custom ${on ? 'on' : ''}" data-section="${esc(key)}" aria-pressed="${on}"><span>${esc(g.name)}</span><b class="mono">${g.count}</b></button>`;
    }).join('');

    return `<div class="dir-strip" role="navigation" aria-label="${esc(t('radar.title', null, lang))}">
      <div class="dir-strip-track">
        <button type="button" class="dir-chip ${!state.section ? 'on' : ''}" data-section="" aria-pressed="${!state.section}"><span>${esc(t('list.all', null, lang))}</span><b class="mono">${totalBase}</b></button>
        ${officialChips}
        ${customChips ? `<span class="dir-sep" aria-hidden="true"></span>${customChips}` : ''}
        <button type="button" class="dir-chip is-add" data-act="open-topics">${icon('add')}<span>${esc(t('dir.customAdd', null, lang))}</span></button>
      </div>
      <div class="dir-strip-quick desktop-only">
        <button type="button" class="pill-btn ${state.filters.unread ? 'on' : ''}" data-filter="unread" aria-pressed="${state.filters.unread}">${esc(t('list.folderUnread', null, lang))}</button>
        <button type="button" class="pill-btn ${state.filters.saved ? 'on' : ''}" data-filter="saved" aria-pressed="${state.filters.saved}">${esc(t('list.folderSaved', null, lang))}</button>
      </div>
    </div>`;
  };

  const isWithinCatalogWindow = paper => {
    const pmid = extractPmid(paper);
    if (!pmid) return false;
    if (catalog.byId.has(pmid)) return true;
    const parts = parseDateParts(paper?.briefing_date);
    if (!parts || catalog.anchorDay < 0) return true;
    const age = catalog.anchorDay - parts.dayNum;
    return age >= 0 && age < 90;
  };

  const fetchReportJson = async url => {
    const res = await fetch(url, { signal: AbortSignal.timeout(8000) });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    const summary = summarizeReportPayload(data);
    if (!summary) throw new Error('Invalid report payload');
    return summary;
  };

  const loadReports = async (force = false) => {
    if (!force && (reportsState.status === 'loading' || reportsState.status === 'loaded')) return;
    const needWeekly = !force || !reportsState.weekly || reportsState.weeklyError;
    const needMonthly = !force || !reportsState.monthly || reportsState.monthlyError;
    if (!needWeekly && !needMonthly) return;
    if (!reportsState.weekly && !reportsState.monthly) reportsState.status = 'loading';
    if (needWeekly) reportsState.weeklyError = false;
    if (needMonthly) reportsState.monthlyError = false;
    if (state.connectOpen && state.connectTab === 'reports') renderConnectModal();

    const [wRes, mRes] = await Promise.allSettled([
      needWeekly ? fetchReportJson('./api/v1/weekly.json') : Promise.resolve(reportsState.weekly),
      needMonthly ? fetchReportJson('./api/v1/monthly.json') : Promise.resolve(reportsState.monthly)
    ]);
    reportsState.weekly = wRes.status === 'fulfilled' ? wRes.value : null;
    reportsState.monthly = mRes.status === 'fulfilled' ? mRes.value : null;
    reportsState.weeklyError = wRes.status !== 'fulfilled';
    reportsState.monthlyError = mRes.status !== 'fulfilled';
    reportsState.status = (reportsState.weekly || reportsState.monthly) ? 'loaded' : 'error';
    if (!reportsState.weekly && reportsState.monthly) state.reportKind = 'monthly';
    else if (reportsState.weekly && !reportsState.monthly) state.reportKind = 'weekly';
    if (state.connectOpen && state.connectTab === 'reports') renderConnectModal();
  };

  const renderConnectModal = () => {
    const el = $('#connect-modal');
    if (!el || !state.connectOpen) return;
    const lang = getLang();
    const dirs = catalog.getDirections();
    const llmsUrl = `${SITE_ORIGIN}/llms.txt`;
    const feedUrl = `${SITE_ORIGIN}/feed.xml`;

    let bodyHtml = '';
    if (state.connectTab === 'reports') {
      const rssQuick = `<div class="rss-quick">
        <div class="push-row-head">
          <strong>${esc(t('connect.rssQuickTitle', null, lang))}</strong>
          <span class="muted">${esc(t('connect.protoRssHint', null, lang))}</span>
        </div>
        <div class="copy-box">
          <code class="mono">${esc(feedUrl)}</code>
          <button type="button" class="btn primary" data-act="copy-url" data-url="${esc(feedUrl)}">${icon('copy')}${esc(t('connect.copy', null, lang))}</button>
        </div>
      </div>`;

      let reportContent = '';
      if (reportsState.status === 'loading' || reportsState.status === 'idle') {
        reportContent = `<div class="note" role="status">${esc(t('connect.reportsLoading', null, lang))}</div>`;
      } else if (reportsState.status === 'error') {
        reportContent = `<div class="note" role="alert">${esc(t('connect.reportsFailed', null, lang))} <button type="button" class="link" data-act="retry-reports">${esc(t('connect.reportsRetry', null, lang))}</button></div>`;
      } else {
        const w = reportsState.weekly;
        const m = reportsState.monthly;
        const active = state.reportKind === 'monthly' ? (m || w) : (w || m);
        const activeKind = active === m ? 'monthly' : 'weekly';

        const switchHtml = `<div class="report-switch">
          ${[
            ['weekly', t('connect.weeklyLabel', null, lang), w, reportsState.weeklyError],
            ['monthly', t('connect.monthlyLabel', null, lang), m, reportsState.monthlyError]
          ].map(([kind, label, rep, failed]) => rep
            ? `<button type="button" class="report-card ${activeKind === kind ? 'on' : ''}" data-report-kind="${kind}">
                <span class="eyebrow">${esc(label)}</span>
                <b>${esc(rep.period || label)}</b>
                <small class="mono">${esc(formatPaperCount(rep.totalCount, lang))}</small>
              </button>`
            : `<div class="report-card is-error">
                <span class="eyebrow">${esc(label)}</span>
                <b>${esc(t('connect.reportUnavailable', null, lang))}</b>
                ${failed ? `<button type="button" class="link report-retry" data-act="retry-reports">${esc(t('connect.reportsRetry', null, lang))}</button>` : '<small class="mono">—</small>'}
              </div>`
          ).join('')}
        </div>`;

        if (active) {
          const metaLine = active.staleCount > 0
            ? t('connect.reportMetaStale', { total: active.totalCount, paused: active.pausedCount, stale: active.staleCount, at: active.generatedAt || '—' }, lang)
            : t('connect.reportMeta', { total: active.totalCount, paused: active.pausedCount, at: active.generatedAt || '—' }, lang);
          const rangeLine = active.periodStart && active.periodEnd
            ? t('connect.reportRange', { start: active.periodStart, end: active.periodEnd }, lang)
            : '';
          const dirEntries = Object.entries(active.dirCounts)
            .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));

          const topHtml = active.topPapers.length
            ? `<ol class="report-list">${active.topPapers.map(p => {
                const pmid = extractPmid(p);
                const title = displayTitle(p, lang);
                const tier = esc(p.tier || '');
                const inWin = isWithinCatalogWindow(p);
                const pubmedUrl = pmid ? `https://pubmed.ncbi.nlm.nih.gov/${encodeURIComponent(pmid)}/` : '';
                const titleNode = inWin && pmid
                  ? `<button type="button" class="report-item-title" data-open-pmid="${esc(pmid)}">${esc(title)}</button>`
                  : (pubmedUrl
                    ? `<a class="report-item-title" href="${esc(pubmedUrl)}" target="_blank" rel="noopener noreferrer" title="${esc(t('connect.reportOutOfWindow', null, lang))}">${esc(title)} ${icon('out')}</a>`
                    : `<span class="report-item-title">${esc(title)}</span>`);
                return `<li class="report-item">
                  <div class="report-item-meta">
                    ${tier ? `<span class="tier ${tier}">${tier}</span>` : ''}
                    <strong>${esc(p.journal_abbr || p.journal_full || '—')}</strong>
                    <span class="mono muted">${esc(p.briefing_date || '—')}</span>
                    <b class="mono">${esc(p.score_total ?? '—')}</b>
                  </div>
                  ${titleNode}
                </li>`;
              }).join('')}</ol>`
            : `<p class="muted">${esc(t('connect.reportEmpty', null, lang))}</p>`;

          reportContent = `${switchHtml}
            <div class="report-detail">
              <div class="report-meta">
                <span>${esc(metaLine)}</span>
                ${rangeLine ? `<span class="mono muted">${esc(rangeLine)}</span>` : ''}
              </div>
              <div class="report-dirs" aria-label="${esc(t('connect.reportDirsTitle', null, lang))}">
                ${dirEntries.map(([catId, cnt]) => `<span class="report-pill">${esc(categoryLabel(catId, '', lang, dirs))}<b class="mono">${cnt}</b></span>`).join('')}
              </div>
              <h4>${esc(t('connect.reportTopTitle', { n: active.topPapers.length }, lang))}</h4>
              ${topHtml}
            </div>`;
        } else {
          reportContent = switchHtml;
        }
      }

      bodyHtml = `<div class="connect-stack">
        ${rssQuick}
        ${reportContent}
        <section class="scope-notes">
          <h4>${esc(t('connect.scopeTitle', null, lang))}</h4>
          <ul>
            <li>${esc(t('connect.scopeLine1', null, lang))}</li>
            <li>${esc(t('connect.scopeLine2', null, lang))}</li>
            <li>${esc(t('connect.scopeLine3', null, lang))}</li>
          </ul>
        </section>
      </div>`;
    } else {
      const pushPrompt = t('connect.pushPrompt', null, lang);
      const askPrompt = t('connect.askPrompt', null, lang);
      const moreResources = [
        ['agent.md', 'connect.resAgent'],
        ['thoradar-skill/README.md', 'connect.resSkill'],
        ['api/v1/daily.json', 'connect.resDaily'],
        ['api/v1/recent-7d.json', 'connect.resRecent7d'],
        ['api/v1/weekly.json', 'connect.resWeekly'],
        ['api/v1/monthly.json', 'connect.resMonthly']
      ];
      bodyHtml = `<div class="connect-stack">
        <p class="connect-lead muted">${esc(t('connect.agentLead', null, lang))}</p>
        <div class="agent-cards">
          <div class="prompt-box">
            <div class="prompt-head">
              <strong>${esc(t('connect.cardPushTitle', null, lang))}</strong>
              <span class="muted">${esc(t('connect.cardPushSub', null, lang))}</span>
            </div>
            <p class="prompt-text">${esc(pushPrompt)}</p>
            <div class="prompt-actions">
              <button type="button" class="btn primary" data-act="copy-value" data-copy-value="${esc(pushPrompt)}">${icon('copy')}${esc(t('connect.copyPushPrompt', null, lang))}</button>
            </div>
          </div>
          <div class="prompt-box">
            <div class="prompt-head">
              <strong>${esc(t('connect.cardAskTitle', null, lang))}</strong>
              <span class="muted">${esc(t('connect.cardAskSub', null, lang))}</span>
            </div>
            <p class="prompt-text">${esc(askPrompt)}</p>
            <div class="prompt-actions">
              <button type="button" class="btn" data-act="copy-value" data-copy-value="${esc(askPrompt)}">${icon('copy')}${esc(t('connect.copyAskPrompt', null, lang))}</button>
            </div>
          </div>
        </div>
        <section class="connect-block">
          <h3>${esc(t('connect.protoTitle', null, lang))}</h3>
          <div class="push-list">
            <div class="push-row">
              <div class="push-row-head">
                <strong>${esc(t('connect.protoLlmsLabel', null, lang))}</strong>
                <span class="muted">${esc(t('connect.protoLlmsHint', null, lang))}</span>
              </div>
              <div class="copy-box">
                <code class="mono">${esc(llmsUrl)}</code>
                <div class="copy-acts">
                  <a class="btn" href="./llms.txt" target="_blank" rel="noopener noreferrer">${esc(t('connect.open', null, lang))}${icon('out')}</a>
                  <button type="button" class="btn" data-act="copy-url" data-url="${esc(llmsUrl)}">${icon('copy')}${esc(t('connect.copy', null, lang))}</button>
                </div>
              </div>
            </div>
            <div class="push-row">
              <div class="push-row-head">
                <strong>${esc(t('connect.protoRssLabel', null, lang))}</strong>
                <span class="muted">${esc(t('connect.protoRssHint', null, lang))}</span>
              </div>
              <div class="copy-box">
                <code class="mono">${esc(feedUrl)}</code>
                <button type="button" class="btn" data-act="copy-url" data-url="${esc(feedUrl)}">${icon('copy')}${esc(t('connect.copy', null, lang))}</button>
              </div>
            </div>
          </div>
          <details class="push-guide">
            <summary>${esc(t('connect.moreEndpoints', null, lang))}</summary>
            <div class="endpoint-list">
              ${moreResources.map(([rel, descKey]) => {
                const fullUrl = `${SITE_ORIGIN}/${rel}`;
                return `<div class="endpoint-row">
                  <div class="endpoint-main">
                    <code class="mono">${esc(rel)}</code>
                    <span class="muted">${esc(t(descKey, null, lang))}</span>
                  </div>
                  <div class="endpoint-acts">
                    <a class="link" href="./${esc(rel)}" target="_blank" rel="noopener noreferrer">${esc(t('connect.open', null, lang))}${icon('out')}</a>
                    <button type="button" class="link" data-act="copy-url" data-url="${esc(fullUrl)}">${esc(t('connect.copy', null, lang))}</button>
                  </div>
                </div>`;
              }).join('')}
            </div>
          </details>
        </section>
      </div>`;
    }

    el.innerHTML = `<div class="modal-card" role="document">
      <div class="modal-head">
        <h2 id="connect-title">${esc(t('connect.title', null, lang))}</h2>
        ${iconBtn('close', 'close-connect', t('connect.close', null, lang))}
      </div>
      <div class="modal-tabs" role="tablist">
        ${[
          ['reports', 'connect.tabReports'],
          ['connect', 'connect.tabConnect']
        ].map(([tabId, key]) => `<button type="button" role="tab" data-connect-tab="${tabId}" aria-selected="${state.connectTab === tabId}" class="${state.connectTab === tabId ? 'on' : ''}">${esc(t(key, null, lang))}</button>`).join('')}
      </div>
      <div class="modal-body">${bodyHtml}</div>
    </div>`;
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

  const renderSettingsModal = () => {
    const el = $('#settings-modal');
    if (!el || !state.settingsOpen) return;
    const lang = getLang();
    const contentHtml = renderPreferencesView({
      tab: state.tab,
      jtab: state.jtab,
      editIndex: state.editIndex,
      days: state.days,
      lang,
      dark: state.dark,
      modal: true,
      dirs: state.dirs,
      dirMatchCounts: computeDirMatchCounts(),
      journalCatalog: catalog.journalCatalog,
      myJournals: state.myJournals,
      extJournals: state.extJournals,
      favIds: Array.from(state.savedIds),
      catalog
    });
    el.innerHTML = `<div class="modal-card is-wide" role="document">
      <div class="modal-head">
        <h2 id="settings-title">${esc(t('settings.title', null, lang))}</h2>
        ${iconBtn('close', 'close-settings', t('settings.close', null, lang))}
      </div>
      <div class="modal-body">${contentHtml}</div>
    </div>`;
  };

  const renderRadarModal = () => {
    const el = $('#radar-modal');
    if (!el || !state.radarOpen) return;
    const lang = getLang();
    const activeCat = state.section.startsWith('cat:') ? state.section.slice(4) : '';
    const baseTotal = officialGroups.reduce((s, g) => s + g.count, 0);
    const shownCount = activeCat
      ? (officialGroups.find(g => g.id === activeCat)?.count || 0)
      : baseTotal;
    const radarHtml = renderInstrument({
      groups: officialGroups,
      baseCount: baseTotal,
      shownCount,
      section: activeCat,
      mine: false,
      journalLimitCount: state.myJournals.filterOn ? state.myJournals.picks.length : null,
      page: state.page,
      dateRange: formatDateRange(catalog.anchorDate, state.days),
      lang,
      icon,
      iconBtn
    });
    el.innerHTML = `<div class="modal-card is-radar" role="document">
      <div class="modal-head">
        <h2 id="radar-title">${esc(t('nav.radarBtn', null, lang))}</h2>
        ${iconBtn('close', 'close-radar', t('radar.modalClose', null, lang))}
      </div>
      <div class="modal-body radar-modal-body">${radarHtml}</div>
    </div>`;
  };

  const closeAllModals = () => {
    toggleConnectModal(false);
    toggleSettingsModal(false);
    toggleRadarModal(false);
    togglePop(false);
    state.windowMenuOpen = false;
  };

  const toggleConnectModal = (open, trigger = null) => {
    const el = $('#connect-modal');
    if (!el) return;
    if (open) {
      toggleSettingsModal(false);
      toggleRadarModal(false);
      togglePop(false);
      modalTrigger = trigger || document.activeElement;
      state.connectOpen = true;
      el.hidden = false;
      renderConnectModal();
      if (state.connectTab === 'reports') loadReports(false);
      el.querySelector('[data-act="close-connect"]')?.focus({ preventScroll: true });
    } else {
      if (!state.connectOpen && el.hidden) return;
      state.connectOpen = false;
      el.hidden = true;
      el.replaceChildren();
      if (modalTrigger?.isConnected) modalTrigger.focus({ preventScroll: true });
      modalTrigger = null;
    }
  };

  const toggleSettingsModal = (open, trigger = null) => {
    const el = $('#settings-modal');
    if (!el) return;
    if (open) {
      toggleConnectModal(false);
      toggleRadarModal(false);
      togglePop(false);
      modalTrigger = trigger || document.activeElement;
      state.settingsOpen = true;
      el.hidden = false;
      renderSettingsModal();
      el.querySelector('[data-act="close-settings"]')?.focus({ preventScroll: true });
    } else {
      if (!state.settingsOpen && el.hidden) return;
      state.settingsOpen = false;
      state.editIndex = -1;
      el.hidden = true;
      el.replaceChildren();
      if (modalTrigger?.isConnected) modalTrigger.focus({ preventScroll: true });
      modalTrigger = null;
    }
  };

  const toggleRadarModal = (open, trigger = null) => {
    const el = $('#radar-modal');
    if (!el) return;
    if (open) {
      toggleConnectModal(false);
      toggleSettingsModal(false);
      togglePop(false);
      modalTrigger = trigger || document.activeElement;
      state.radarOpen = true;
      el.hidden = false;
      renderRadarModal();
      el.querySelector('[data-act="close-radar"]')?.focus({ preventScroll: true });
    } else {
      if (!state.radarOpen && el.hidden) return;
      state.radarOpen = false;
      el.hidden = true;
      el.replaceChildren();
      if (modalTrigger?.isConnected) modalTrigger.focus({ preventScroll: true });
      modalTrigger = null;
    }
  };

  const buildSourcesIndex = () => {
    const map = new Map();
    for (const j of catalog.journalCatalog) {
      if (j.pool !== 'official') continue;
      const id = normalizeText(j.abbr);
      if (!id) continue;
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

    buildSourcesIndex();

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
          <h4>${esc(t('filter.studyType', null, lang))}</h4>
          <div class="row">${kindOpts}</div>
          <h4>${esc(t('filter.tier', null, lang))}</h4>
          <div class="row tiers">${tierOpts}</div>
          <h4>${esc(t('filter.topic', null, lang))}</h4>
          <div class="dir-choices">${officialGroups.map(g => {
            const key = `cat:${g.id}`;
            const on = state.section === key;
            return `<button type="button" data-section="${esc(key)}" class="${on ? 'on' : ''}" aria-pressed="${on}">${esc(g.name)}<span class="mono">${g.count}</span></button>`;
          }).join('')}</div>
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
  };

  const togglePop = open => {
    const el = $('#pop');
    if (!el || open === !el.hidden) return;
    el.hidden = !open;
    $('#filters')?.setAttribute('aria-expanded', String(open));
    if (open) {
      state.windowMenuOpen = false;
      const wm = $('.window-menu');
      if (wm) wm.hidden = true;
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
      scrollPositions.set(body.dataset.paper, sc.scrollTop);
    }
  };

  const preparePaperSurface = () => {
    const sc = $('.paper-scroll');
    if (!sc || !state.current) return;
    sc.scrollTop = scrollPositions.get(state.current) || 0;
    sc.onscroll = () => updateReadingMargin(document);
    updateReadingMargin(document);
  };

  const renderCurrentFolioOnly = () => {
    const folioEl = $('.folio');
    if (!folioEl) return;
    const lang = getLang();
    const paper = selectedPaper();
    const detail = paper ? catalog.getCachedDetail(paper.id) : null;
    const journalLimitZero = state.myJournals.filterOn && state.myJournals.picks.length === 0;
    folioEl.outerHTML = renderFolio({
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
      mine: false,
      hasDirs: true,
      journalLimitZero,
      query: state.query,
      days: state.days
    });
    preparePaperSurface();
  };

  const loadSelectedDetail = async (paper, { prefetch = true, retry = false } = {}) => {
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
      if (retry) await catalog.refreshManifest();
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
    } catch (error) {
      if (state.current === paper.id) {
        state.detailLoading = false;
        state.detailError = error instanceof ReleaseChanged ? 'changed' : true;
        renderCurrentFolioOnly();
      }
    }
  };

  const renderStreamColumnHtml = () => {
    const lang = getLang();
    const sortLabel = state.sortBy === 'score' ? t('list.sortScore', null, lang) : t('list.sortDate', null, lang);
    const journalLimitZero = state.myJournals.filterOn && state.myJournals.picks.length === 0;
    const limitChip = state.myJournals.filterOn
      ? `<button type="button" class="chip-dismiss" data-act="clear-journal-limit" title="${esc(t('radar.journalLimitClear', null, lang))}">${esc(t('radar.journalLimit', { n: state.myJournals.picks.length }, lang))} ×</button>`
      : '';
    const activeCount = activeFilterCount();
    const clearChip = activeCount > 0 || state.query
      ? `<button type="button" class="link stream-reset" data-act="reset">${esc(t('filter.resetAll', null, lang))}</button>`
      : '';
    const listHtml = renderStreamList({
      list: queryResult.items,
      currentId: state.current,
      readIds: state.readIds,
      savedIds: state.savedIds,
      anchorDate: catalog.anchorDate,
      days: state.days,
      sortBy: state.sortBy,
      limit: state.listLimit,
      filters: state.filters,
      journalLimitZero,
      query: state.query,
      shardLoading: state.shardLoading,
      failedShards: state.failedShards,
      releaseChanged: state.releaseChanged,
      lang
    });
    return `<aside class="stream-col" aria-label="${esc(t('list.aria', null, lang))}">
      <div class="stream-bar">
        <div class="row">
          <span class="stream-count mono">${esc(formatPaperCount(queryResult.items.length, lang))}</span>
          ${limitChip}
          ${clearChip}
        </div>
        <button type="button" class="sort row" data-act="sort" title="${esc(t('list.sortTip', null, lang))}">${esc(sortLabel)}${icon('sort')}</button>
      </div>
      <div class="stream-scroll">${listHtml}</div>
    </aside>`;
  };

  const render = (redrawTop = true, { isBoot = false, resetSelection = false, scrollListTop = false } = {}) => {
    if (!catalog.loadedShards.has('1d')) {
      $('#app').innerHTML = `<div class="shard-banner" role="status">${esc(t('startup.loading', null, getLang()))}</div>`;
      return;
    }
    const prevListScroll = $('.stream-scroll')?.scrollTop || 0;
    rememberScrollPosition();
    recalc(resetSelection);
    const lang = getLang();

    if (redrawTop) renderMasthead();
    document.body.classList.toggle('mobile-reading', Boolean(state.mobileDetail));

    const appEl = $('#app');
    if (!appEl) return;

    const paper = selectedPaper();
    const detail = paper ? catalog.getCachedDetail(paper.id) : null;
    const journalLimitZero = state.myJournals.filterOn && state.myJournals.picks.length === 0;

    const dirStripHtml = renderDirStrip();
    const streamHtml = renderStreamColumnHtml();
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
      mine: false,
      hasDirs: true,
      journalLimitZero,
      query: state.query,
      days: state.days
    });

    appEl.innerHTML = `${dirStripHtml}<div class="workspace">${streamHtml}${folioHtml}</div>`;

    const sc = $('.stream-scroll');
    if (sc) sc.scrollTop = scrollListTop ? 0 : prevListScroll;
    if (scrollListTop && isMobileViewport() && !state.mobileDetail) {
      window.scrollTo(0, 0);
    }

    preparePaperSurface();
    if (paper && (!isMobileViewport() || state.mobileDetail)) {
      loadSelectedDetail(paper, { prefetch: !isBoot });
    }
    if ($('#pop') && !$('#pop').hidden) drawPop();
    if (state.radarOpen) renderRadarModal();
  };

  const refresh = ({ resetSelection = true, scrollListTop = true, redrawTop = true } = {}) => {
    if (resetSelection) state.listLimit = LIST_PAGE_SIZE;
    render(redrawTop, { resetSelection, scrollListTop });
  };

  const closeMobileDetail = (clearHash = true) => {
    if (!state.mobileDetail) return;
    state.mobileDetail = false;
    document.body.classList.remove('mobile-reading');
    if (clearHash) clearPaperHash();
    requestAnimationFrame(() => {
      window.scrollTo(0, savedListScrollY);
    });
  };

  const changeDays = async (nextDays, { persist = true, retry = false, opening, fromPmidRoute = false, resetSelection = true } = {}) => {
    if (!fromPmidRoute) pmidRouteSeq++;
    const target = Math.max(1, Math.min(90, Math.round(Number(nextDays) || 1)));
    state.days = target;
    state.windowMenuOpen = false;
    if (resetSelection) state.listLimit = LIST_PAGE_SIZE;
    if (persist) persistView();
    const request = catalog.ensureWindow(target, catalog.fetcher, { retry });
    const status = receipt => windowStatus(state.days, catalog.windowGeneration, catalog.loadedShards, receipt);
    Object.assign(state, status());
    refresh({ resetSelection, scrollListTop: resetSelection, redrawTop: true });
    if (!state.shardLoading) return;

    const receipt = await request;
    const next = status(receipt);
    if (!next) return;
    state.releaseChanged = receipt.results.some(r => r.error instanceof ReleaseChanged);
    Object.assign(state, next);
    if (opening == null || opening === openSequence) {
      render(true, { resetSelection, scrollListTop: resetSelection });
    }
    if (state.settingsOpen) renderSettingsModal();
  };

  const openPaper = id => {
    if (!queryResult.items.some(p => p.id === id)) return;
    pmidRouteSeq++;
    rememberScrollPosition();
    const enteringMobileDetail = isMobileViewport() && !state.mobileDetail;
    if (enteringMobileDetail) {
      savedListScrollY = window.scrollY;
      state.mobileDetail = true;
      detailPushed = true;
    }
    state.current = id;
    clearMissingPmid();
    persistView();
    state.detailLoading = false;
    state.detailError = false;

    const paper = selectedPaper();
    if (paper) syncPaperHash(paper, enteringMobileDetail);

    document.body.classList.toggle('mobile-reading', Boolean(state.mobileDetail));
    renderCurrentFolioOnly();
    // Update selected highlight in list without blowing away scroll position
    $$('.stream-item').forEach(el => {
      const btn = el.querySelector('.stream-card');
      const on = btn?.dataset?.id === id;
      el.classList.toggle('sel', Boolean(on));
      btn?.setAttribute('aria-pressed', String(Boolean(on)));
    });
    if (state.mobileDetail) window.scrollTo(0, 0);
    if (paper) loadSelectedDetail(paper);
  };

  const findPaperByPmid = pmid => {
    const key = String(pmid || '').trim();
    if (!key) return null;
    const direct = catalog.byId.get(key);
    if (direct) return direct.raw;
    return catalog.items.find(it => extractPmid(it.raw) === key)?.raw || null;
  };

  const openPmidRoute = async (rawPmid, { fromBoot = false } = {}) => {
    const clean = /^\d+$/.test(String(rawPmid ?? '').trim())
      ? String(rawPmid).trim()
      : parsePmidHash(rawPmid);
    if (!clean) return;
    const seq = ++pmidRouteSeq;
    openSequence++;
    const prevDays = state.days;
    closeAllModals();

    if (!catalog.loadedShards.has('1d')) {
      const bootReceipt = await catalog.ensureWindow(1, catalog.fetcher);
      if (seq !== pmidRouteSeq) return;
      state.releaseChanged = bootReceipt.results.some(r => r.error instanceof ReleaseChanged);
      const bootStatus = windowStatus(1, catalog.windowGeneration, catalog.loadedShards, bootReceipt);
      if (bootStatus) Object.assign(state, bootStatus);
    }

    let hit = findPaperByPmid(clean);
    let searchedFullWindow = false;
    if (!hit) {
      searchedFullWindow = true;
      state.days = 90;
      const loadingStatus = windowStatus(90, catalog.windowGeneration, catalog.loadedShards);
      if (loadingStatus) Object.assign(state, loadingStatus);
      if (!fromBoot || catalog.loadedShards.has('1d')) render(true);
      const receipt = await catalog.ensureWindow(90, catalog.fetcher);
      if (seq !== pmidRouteSeq) return;
      state.releaseChanged = receipt.results.some(r => r.error instanceof ReleaseChanged);
      const nextStatus = windowStatus(90, catalog.windowGeneration, catalog.loadedShards, receipt);
      if (nextStatus) Object.assign(state, nextStatus);
      hit = findPaperByPmid(clean);
    }

    if (!hit) {
      const hasShardFailure = state.failedShards.length > 0 || !catalog.loadedShards.has('1d');
      state.days = prevDays;
      if (hasShardFailure) {
        clearMissingPmid();
        render(true);
      } else {
        state.missingPmid = clean;
        render(true);
        renderRouteBanner();
      }
      return;
    }

    clearMissingPmid();
    const compiled = catalog.byId.get(hit.id);
    if (compiled && catalog.anchorDay >= 0 && compiled.dayNum >= 0) {
      const ageDays = catalog.anchorDay - compiled.dayNum + 1;
      if (ageDays > state.days) state.days = Math.min(90, Math.max(state.days, ageDays));
    }
    const needed = searchedFullWindow
      ? null
      : windowStatus(state.days, catalog.windowGeneration, catalog.loadedShards);
    if (!fromBoot && needed?.shardLoading) {
      const receipt = await catalog.ensureWindow(state.days, catalog.fetcher);
      if (seq !== pmidRouteSeq) return;
      state.releaseChanged = receipt.results.some(r => r.error instanceof ReleaseChanged);
      const nextStatus = windowStatus(state.days, catalog.windowGeneration, catalog.loadedShards, receipt);
      if (nextStatus) Object.assign(state, nextStatus);
    }

    recalc();
    if (!queryResult.items.some(p => p.id === hit.id)) {
      state.query = '';
      state.section = '';
      state.filters = freshFilters();
      state.myJournals = { ...state.myJournals, filterOn: false };
    }

    state.current = hit.id;
    state.detailLoading = false;
    state.detailError = false;
    if (isMobileViewport()) {
      state.mobileDetail = true;
      detailPushed = false;
    }
    syncPaperHash(hit, false);
    render(true);
    if (state.mobileDetail) window.scrollTo(0, 0);
  };

  const resetFilters = (all = false) => {
    state.query = '';
    state.section = '';
    state.filters = freshFilters();
    state.journalTab = 'hot';
    state.journalSearch = '';
    state.listLimit = LIST_PAGE_SIZE;
    if (all) {
      state.days = 90;
      if (state.myJournals.filterOn) {
        savePreferences({ myJournals: { ...state.myJournals, filterOn: false } });
      }
    }
    persistView();
  };

  const openSavedPaper = async id => {
    pmidRouteSeq++;
    const sequence = ++openSequence;
    toggleSettingsModal(false);
    if (!catalog.byId.has(String(id))) {
      await changeDays(90, { opening: sequence, resetSelection: false });
      if (sequence !== openSequence) return;
    }
    recalc();
    if (!queryResult.items.some(p => p.id === id)) {
      resetFilters(true);
      await changeDays(90, { opening: sequence, resetSelection: false });
      if (sequence !== openSequence) return;
    }
    recalc();
    if (!queryResult.items.some(p => p.id === id)) {
      showToast(t('prefs.savedUnavailable', null, getLang()));
      return;
    }
    openPaper(String(id));
  };

  const toggleRead = () => {
    if (!state.current) return;
    const wasRead = state.readIds.has(state.current);
    if (wasRead) state.readIds.delete(state.current);
    else state.readIds.add(state.current);
    if (!persistView('read')) {
      if (wasRead) state.readIds.add(state.current);
      else state.readIds.delete(state.current);
      return;
    }
    render(false);
  };

  const advance = (delta, mark = false) => {
    const cur = selectedPaper();
    if (!cur) return;
    const idx = queryResult.items.indexOf(cur);
    const next = queryResult.items[idx + delta];
    if (mark) {
      const marked = state.current;
      const prevCurrent = state.current;
      const wasRead = state.readIds.has(marked);
      state.readIds.add(marked);
      if (next) state.current = next.id;
      if (!persistView('read')) {
        if (!wasRead) state.readIds.delete(marked);
        state.current = prevCurrent;
        return;
      }
      if (!next) {
        showToast(t('toast.lastPaper', null, getLang()));
      } else {
        clearMissingPmid();
        syncPaperHash(next, false);
      }
      render(false);
      if (next && state.mobileDetail) window.scrollTo(0, 0);
    } else if (next) {
      openPaper(next.id);
    }
  };

  const selectSection = key => {
    state.section = state.section === key ? '' : key;
    refresh({ resetSelection: true, scrollListTop: true, redrawTop: true });
  };

  const toggleStar = id => {
    const sid = String(id);
    const wasSaved = state.savedIds.has(sid);
    if (wasSaved) state.savedIds.delete(sid);
    else state.savedIds.add(sid);
    if (!persistView('favs')) {
      if (wasSaved) state.savedIds.add(sid);
      else state.savedIds.delete(sid);
      return;
    }
    const saved = state.savedIds.has(sid);
    if (state.filters.saved) {
      render(true, { resetSelection: false });
      if (state.settingsOpen) renderSettingsModal();
      return;
    }
    const lang = getLang();
    const stars = $$('[data-star]');
    const active = document.activeElement;
    const focused = stars.includes(active) ? active.parentElement : null;
    paintStars(stars, state.savedIds, catalog.byId, lang);
    if (focused) focused.querySelector('[data-star]')?.focus({ preventScroll: true });
    if (state.settingsOpen) renderSettingsModal();
    showToast(saved ? t('toast.starAdded', null, lang) : t('toast.starRemoved', null, lang));
  };

  const togglePool = (poolName, on) => {
    const picks = new Set(state.myJournals.picks);
    for (const j of catalog.journalCatalog.filter(j => j.pool === poolName)) {
      const key = j.abbr.toUpperCase();
      if (on) picks.add(key);
      else picks.delete(key);
    }
    if (savePreferences({ myJournals: { ...state.myJournals, picks: [...picks] } })) {
      renderSettingsModal();
      render(false, { resetSelection: true, scrollListTop: true });
    }
  };

  const exportConfig = () => {
    let payload;
    try {
      payload = buildExportPayload(catalog.journalCatalog, normalizeSavedDays, getLang());
    } catch {
      showToast(t('prefs.exportBad', null, getLang()));
      return;
    }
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
      let plan;
      try {
        if (file.size > 1000000) throw new Error('too large');
        const raw = JSON.parse(await file.text());
        requireJournalCatalog(raw, catalog.journalCatalog);
        plan = parseImport(raw, catalog.journalCatalog, loadExtJournals().journals,
          loadMyJournals(catalog.journalCatalog));
      } catch (err) {
        const key = err.message === 'catalog' ? 'prefs.catalogPending' :
          err.message === 'journal' ? 'prefs.importJournalBad' : 'prefs.importBad';
        showToast(t(key, null, lang));
        return;
      }
      if (!confirm(t('prefs.importConfirm', null, lang))) return;
      const { view, dirs, myJournals, extJournals, skipped, removed } = plan;
      if (!persistPreferencesBatch({ dirs, extJournals, myJournals, view, lang: plan.lang })) {
        showToast(t('toast.storageErr', null, getLang()), 'import');
        return;
      }
      clearFailure('import');
      if (plan.lang) state.absLang = setLang(plan.lang, false);
      if (dirs) state.dirs = dirs;
      if (myJournals) state.myJournals = myJournals;
      if (extJournals) state.extJournals = extJournals;
      if ('dark' in view) state.dark = view.dark;
      if (view.days) state.days = view.days;
      if (view.read) state.readIds = new Set(view.read);
      if (view.favs) state.savedIds = new Set(view.favs);
      state.editIndex = -1;
      state.section = '';
      await changeDays(state.days, { persist: false, resetSelection: true });
      render(true, { resetSelection: true, scrollListTop: true });
      if (state.settingsOpen) renderSettingsModal();
      if (plan.unknown) {
        const count = plan.unknown.length;
        const reason = count ? t('prefs.unknownJournals', { count, names: plan.unknown.slice(0, 5).join(', ') })
          : t('prefs.emptyPicks');
        const imported = plan.lang || dirs || Object.keys(view).length;
        showToast(reason + t('prefs.journalsKept') + (imported ? t('prefs.otherImported') : ''));
        return;
      }
      const receipt = t('prefs.importOk', {
        dirs: dirs?.length || 0, picks: removed ? 0 : myJournals?.picks.length || 0,
        favs: view.favs?.length || 0, read: view.read?.length || 0, extra: extJournals?.journals.length || 0
      }, getLang());
      showToast(receipt +
        (skipped.length ? t('prefs.importSkipped', { names: skipped.join(', ') }, getLang()) : '') +
        (removed ? t('prefs.importRemoved', { names: removed.join(', ') }, getLang()) : ''));
    };
  }

  const actions = {
    'brand-home': () => {
      if (state.mobileDetail) {
        if (detailPushed) { detailPushed = false; history.back(); }
        else closeMobileDetail();
      } else {
        window.scrollTo({ top: 0, behavior: 'smooth' });
      }
    },
    'toggle-search': () => {
      state.mobileSearchOpen = !state.mobileSearchOpen;
      renderMasthead();
      if (state.mobileSearchOpen) $('#q-mobile')?.focus();
    },
    'clear-query': () => {
      state.query = '';
      const q1 = $('#q'); if (q1) q1.value = '';
      const q2 = $('#q-mobile'); if (q2) q2.value = '';
      refresh({ resetSelection: true, scrollListTop: true, redrawTop: true });
    },
    'toggle-window-menu': () => {
      togglePop(false);
      state.windowMenuOpen = !state.windowMenuOpen;
      const wm = $('.window-menu');
      if (wm) wm.hidden = !state.windowMenuOpen;
      $('[data-act="toggle-window-menu"]')?.classList.toggle('on', state.windowMenuOpen);
      $('[data-act="toggle-window-menu"]')?.setAttribute('aria-expanded', String(state.windowMenuOpen));
    },
    filters: () => {
      const el = $('#pop');
      const willOpen = el ? el.hidden : false;
      togglePop(willOpen);
      if (!willOpen) $('#filters')?.focus();
    },
    reset: () => {
      resetFilters(false);
      refresh({ resetSelection: true, scrollListTop: true, redrawTop: true });
    },
    'clear-sources': () => {
      state.filters.source = [];
      state.journalSearch = '';
      state.journalTab = 'hot';
      refresh({ resetSelection: true, scrollListTop: true, redrawTop: true });
    },
    'expand-90d': () => changeDays(90),
    'go-journals': () => {
      state.tab = 1;
      toggleSettingsModal(true);
    },
    'clear-journal-limit': () => {
      if (savePreferences({ myJournals: { ...state.myJournals, filterOn: false } })) {
        refresh({ resetSelection: true, scrollListTop: true, redrawTop: true });
      }
    },
    'show-all': () => {
      resetFilters(true);
      changeDays(90);
    },
    'load-more': () => {
      state.listLimit += LIST_PAGE_SIZE;
      render(false, { resetSelection: false, scrollListTop: false });
    },
    'toggle-read': toggleRead,
    theme: () => {
      state.dark = !state.dark;
      applyTheme();
      persistView();
      renderMasthead();
    },
    lang: () => {
      const next = getLang() === 'en' ? 'zh' : 'en';
      try {
        setLang(next, true);
      } catch {
        showToast(t('toast.storageErr', null, getLang()), 'lang');
        return;
      }
      clearFailure('lang');
      if (state.absLang !== 'both') state.absLang = next;
      render(true);
    },
    sort: () => {
      state.sortBy = state.sortBy === 'score' ? 'date' : 'score';
      refresh({ resetSelection: true, scrollListTop: true, redrawTop: false });
    },
    'reset-dir': () => {
      state.section = '';
      toggleRadarModal(false);
      refresh({ resetSelection: true, scrollListTop: true, redrawTop: true });
    },
    'prev-group': () => { state.page = Math.max(0, state.page - 1); renderRadarModal(); },
    'next-group': () => { state.page++; renderRadarModal(); },
    next: () => advance(1),
    prev: () => advance(-1),
    'read-next': () => advance(1, true),
    'back-to-list': () => {
      if (detailPushed) {
        detailPushed = false;
        history.back();
      } else {
        closeMobileDetail(true);
      }
    },
    'open-settings': btn => toggleSettingsModal(true, btn),
    'close-settings': () => toggleSettingsModal(false),
    'open-topics': btn => { state.tab = 0; toggleSettingsModal(true, btn); },
    'open-radar': btn => toggleRadarModal(true, btn),
    'close-radar': () => toggleRadarModal(false),
    'edit-dir': btn => {
      state.editIndex = Number(btn.dataset.index);
      renderSettingsModal();
      $('#topic-form input')?.focus();
    },
    'new-dir': () => {
      state.editIndex = -1;
      renderSettingsModal();
    },
    'delete-dir': btn => {
      if (!confirm(t('prefs.deleteConfirm', null, getLang()))) return;
      const id = state.dirs[Number(btn.dataset.index)]?.id;
      if (!savePreferences({ dirs: state.dirs.filter(d => d.id !== id) }, 'topics')) return;
      state.editIndex = -1;
      if (state.section === `topic:${id}`) state.section = '';
      renderSettingsModal();
      render(false, { resetSelection: true, scrollListTop: true });
    },
    'select-core': () => togglePool('official', true),
    'clear-core': () => togglePool('official', false),
    'select-ext': () => togglePool('extension', true),
    'clear-ext': () => togglePool('extension', false),
    'remove-custom-journal': btn => {
      const key = String(btn.dataset.key || '').toUpperCase();
      if (!savePreferences({
        extJournals: { v: 1, journals: state.extJournals.journals.filter(j => j.k !== key) },
        myJournals: { ...state.myJournals, picks: state.myJournals.picks.filter(k => k !== key) }
      })) return;
      renderSettingsModal();
      render(false, { resetSelection: true, scrollListTop: true });
    },
    export: exportConfig,
    import: () => $('#import')?.click(),
    'retry-shards': () => {
      const failedMax = state.failedShards.includes('90d') ? 90
        : state.failedShards.includes('30d') ? 30
        : state.failedShards.includes('7d') ? 7
        : state.days;
      changeDays(Math.max(state.days, failedMax), { persist: false, retry: true, resetSelection: false });
    },
    'retry-detail': () => {
      const p = selectedPaper();
      if (p) loadSelectedDetail(p, { retry: true });
    },
    connect: btn => toggleConnectModal(true, btn),
    'close-connect': () => toggleConnectModal(false),
    'close-banner': clearMissingPmid,
    'retry-reports': () => loadReports(true),
    'copy-link': async () => {
      const p = selectedPaper();
      if (!p) return;
      const lang = getLang();
      const ok = await copyText(canonicalPaperUrl(p));
      showToast(t(ok ? 'toast.linkCopied' : 'toast.copyFailed', null, lang));
    },
    'copy-brief': async () => {
      const p = selectedPaper();
      if (!p) return;
      const lang = getLang();
      const targetId = p.id;
      const cached = catalog.getCachedDetail(targetId);
      if (cached) {
        const text = buildPaperBriefText(p, cached, lang);
        const ok = await copyText(text);
        const key = ok
          ? (isPausedPaper(p, cached) ? 'toast.briefPausedCopied' : 'toast.briefCopied')
          : 'toast.copyFailed';
        showToast(t(key, null, lang));
        return;
      }

      if (typeof ClipboardItem === 'function' && typeof navigator !== 'undefined' && typeof navigator.clipboard?.write === 'function') {
        let resolvedDetail = null;
        let switched = false;
        let writePromise = null;
        try {
          const blobPromise = catalog.loadDetail(p)
            .catch(() => null)
            .then(detail => {
              resolvedDetail = detail;
              if (state.current !== targetId) {
                switched = true;
                throw new Error('paper-switched');
              }
              return new Blob([buildPaperBriefText(p, detail, lang)], { type: 'text/plain' });
            });
          blobPromise.catch(() => {});
          const item = new ClipboardItem({ 'text/plain': blobPromise });
          writePromise = navigator.clipboard.write([item]);
        } catch {
          writePromise = null;
        }
        if (writePromise) {
          try {
            await writePromise;
            if (state.current !== targetId) return;
            const key = isPausedPaper(p, resolvedDetail)
              ? 'toast.briefPausedCopied'
              : (resolvedDetail ? 'toast.briefCopied' : 'toast.briefCitationCopied');
            showToast(t(key, null, lang));
          } catch {
            if (switched || state.current !== targetId) return;
            showToast(t('toast.copyFailed', null, lang));
          }
          return;
        }
      }

      const text = buildPaperBriefText(p, null, lang);
      const ok = await copyText(text);
      const key = ok
        ? (isPausedPaper(p, null) ? 'toast.briefPausedCopied' : 'toast.briefCitationCopied')
        : 'toast.copyFailed';
      showToast(t(key, null, lang));
    },
    'report-issue': async () => {
      const p = selectedPaper();
      if (!p) return;
      const lang = getLang();
      const ok = await copyText(buildIssueReportText(p, lang));
      showToast(t(ok ? 'toast.reportCopied' : 'toast.copyFailed', null, lang));
    },
    'copy-url': async btn => {
      const lang = getLang();
      const ok = await copyText(btn.dataset.url || '');
      showToast(t(ok ? 'toast.copied' : 'toast.copyFailed', null, lang));
    },
    'copy-value': async btn => {
      const lang = getLang();
      const ok = await copyText(btn.dataset.copyValue || '');
      showToast(t(ok ? 'toast.copied' : 'toast.copyFailed', null, lang));
    }
  };

  // Global delegated click handler
  document.addEventListener('click', e => {
    if (e.target?.id === 'connect-modal') { toggleConnectModal(false); return; }
    if (e.target?.id === 'settings-modal') { toggleSettingsModal(false); return; }
    if (e.target?.id === 'radar-modal') { toggleRadarModal(false); return; }

    if (!e.target.closest('#pop') && !e.target.closest('[data-act="filters"]')) togglePop(false);
    if (!e.target.closest('.window-menu-wrap') && state.windowMenuOpen) {
      state.windowMenuOpen = false;
      const wm = $('.window-menu'); if (wm) wm.hidden = true;
      $('[data-act="toggle-window-menu"]')?.classList.remove('on');
    }

    const b = e.target.closest('button,[data-dir]');
    if (!b || b.disabled) return;
    const a = b.dataset;

    if (!b.closest('#connect-modal') && !b.closest('#settings-modal') && !b.closest('#radar-modal')) {
      openSequence++;
      if (!a.openPmid && !['theme', 'lang', 'connect', 'close-connect', 'open-settings', 'close-settings', 'open-radar', 'close-radar', 'close-banner', 'copy-link', 'copy-brief', 'report-issue', 'copy-url', 'copy-value', 'back-to-list', 'toggle-search', 'toggle-window-menu', 'load-more'].includes(a.act)) {
        pmidRouteSeq++;
      }
    }

    if (a.act && actions[a.act]) {
      actions[a.act](b);
    } else if (a.setLang) {
      const next = a.setLang === 'en' ? 'en' : 'zh';
      if (getLang() !== next) {
        try { setLang(next, true); } catch { showToast(t('toast.storageErr', null, getLang()), 'lang'); return; }
        clearFailure('lang');
        if (state.absLang !== 'both') state.absLang = next;
        render(true);
      }
    } else if (a.setTheme) {
      const nextDark = a.setTheme === 'dark';
      if (state.dark !== nextDark) {
        state.dark = nextDark;
        applyTheme();
        persistView();
        renderMasthead();
      }
    } else if (a.connectTab) {
      state.connectTab = a.connectTab;
      renderConnectModal();
      if (state.connectTab === 'reports') loadReports(false);
    } else if (a.reportKind) {
      state.reportKind = a.reportKind;
      renderConnectModal();
    } else if (a.openPmid) {
      openPmidRoute(a.openPmid);
    } else if (a.days !== undefined) {
      changeDays(Number(a.days));
    } else if (a.section !== undefined) {
      if (a.section === '') {
        state.section = '';
        refresh({ resetSelection: true, scrollListTop: true, redrawTop: true });
      } else {
        selectSection(a.section);
      }
    } else if (a.dir) {
      const key = `cat:${a.dir}`;
      state.section = state.section === key ? '' : key;
      toggleRadarModal(false);
      refresh({ resetSelection: true, scrollListTop: true, redrawTop: true });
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
      refresh({ resetSelection: true, scrollListTop: true, redrawTop: true });
    } else if (a.indexTab) {
      state.journalTab = a.indexTab;
      state.journalSearch = '';
      const sq = $('#source-q'); if (sq) sq.value = '';
      renderSourceRows();
      const sl = $('.source-list'); if (sl) sl.scrollTop = 0;
    } else if (a.jump) {
      jumpToSection(a.jump, document);
    } else if (a.star) {
      toggleStar(a.star);
    } else if (a.id) {
      openPaper(a.id);
    } else if (a.abstract !== undefined) {
      state.absLang = ['zh', 'en', 'both'][Number(a.abstract)] || 'zh';
      $$('[data-abs-id]').forEach(el => {
        const p = catalog.byId.get(el.dataset.absId)?.raw;
        const d = p ? catalog.getCachedDetail(p.id) : null;
        if (p && d) el.outerHTML = renderAbstractsSection(p, d, state.absLang, getLang(), true);
      });
      updateReadingMargin(document);
    } else if (a.tab !== undefined) {
      state.tab = Number(a.tab);
      state.editIndex = -1;
      renderSettingsModal();
    } else if (a.jtab !== undefined) {
      state.jtab = Number(a.jtab);
      renderSettingsModal();
    } else if (a.topic !== undefined) {
      const d = state.dirs[Number(a.topic)];
      if (d) {
        state.section = `topic:${d.id}`;
        toggleSettingsModal(false);
        refresh({ resetSelection: true, scrollListTop: true, redrawTop: true });
      }
    } else if (a.favorite) {
      openSavedPaper(a.favorite);
    }
  });

  document.addEventListener('compositionstart', e => {
    if (e.target?.id === 'q' || e.target?.id === 'q-mobile') isComposing = true;
  });
  document.addEventListener('compositionend', e => {
    if (e.target?.id === 'q' || e.target?.id === 'q-mobile') {
      isComposing = false;
      pmidRouteSeq++;
      state.query = e.target.value;
      refresh({ resetSelection: true, scrollListTop: true, redrawTop: false });
    }
  });

  document.addEventListener('input', e => {
    const el = e.target;
    if (!el) return;
    if (el.id === 'q' || el.id === 'q-mobile') {
      if (isComposing) return;
      openSequence++;
      pmidRouteSeq++;
      state.query = el.value;
      const other = el.id === 'q' ? $('#q-mobile') : $('#q');
      if (other && other.value !== el.value) other.value = el.value;
      refresh({ resetSelection: true, scrollListTop: true, redrawTop: false });
    } else if (el.id === 'source-q') {
      state.journalSearch = el.value;
      renderSourceRows();
      const sl = $('.source-list'); if (sl) sl.scrollTop = 0;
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
      savePreferences({ myJournals: { ...state.myJournals, filterOn: el.checked } });
      el.checked = state.myJournals.filterOn;
      render(true, { resetSelection: true, scrollListTop: true });
    } else if (el.dataset?.journal) {
      const key = el.dataset.journal.toUpperCase();
      const picks = new Set(state.myJournals.picks);
      if (el.checked) picks.add(key);
      else picks.delete(key);
      savePreferences({ myJournals: { ...state.myJournals, picks: [...picks] } });
      el.checked = state.myJournals.picks.includes(key);
      const countEl = $('#journal-count');
      if (countEl) countEl.textContent = buildJournalSummary(catalog.journalCatalog, state.myJournals, state.extJournals, getLang());
      if (state.myJournals.filterOn) render(false, { resetSelection: true, scrollListTop: true });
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
      const id = state.dirs[state.editIndex]?.id || 't_' + (globalThis.crypto?.randomUUID?.() || Date.now().toString(36));
      const dirs = state.dirs.slice();
      const idx = dirs.findIndex(d => d.id === id);
      dirs[idx < 0 ? dirs.length : idx] = { id, name, keys };
      if (!savePreferences({ dirs }, 'topics')) return;
      state.editIndex = -1;
      state.section = `topic:${id}`;
      toggleSettingsModal(false);
      refresh({ resetSelection: true, scrollListTop: true, redrawTop: true });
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

      const patch = { myJournals: { ...state.myJournals, picks: [...new Set([...state.myJournals.picks, key])] } };
      if (!existingCatalog && !existingExt) {
        patch.extJournals = { v: 1, journals: [...state.extJournals.journals, { k: key, title: name, nlm: '' }] };
      }
      if (!savePreferences(patch)) return;
      renderSettingsModal();
      if (state.myJournals.filterOn) render(false, { resetSelection: true, scrollListTop: true });
      showToast(existingCatalog || existingExt ? t('toast.journalExists', null, lang) : t('toast.journalAdded', null, lang));
    }
  });

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      if (state.radarOpen) { toggleRadarModal(false); return; }
      if (state.settingsOpen) { toggleSettingsModal(false); return; }
      if (state.connectOpen) { toggleConnectModal(false); return; }
      if (state.windowMenuOpen) {
        state.windowMenuOpen = false;
        const wm = $('.window-menu'); if (wm) wm.hidden = true;
        return;
      }
      if ($('#pop') && !$('#pop').hidden) {
        togglePop(false);
        $('#filters')?.focus();
        return;
      }
      if (state.mobileDetail) {
        actions['back-to-list']();
      }
      return;
    }
    if (state.connectOpen || state.settingsOpen || state.radarOpen) return;
    if (/INPUT|TEXTAREA|SELECT/.test(e.target?.tagName || '') || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === '/') {
      e.preventDefault();
      togglePop(false);
      if (isMobileViewport()) {
        state.mobileSearchOpen = true;
        renderMasthead();
        const qm = $('#q-mobile');
        if (qm) { qm.focus(); qm.select(); }
      } else {
        const q = $('#q');
        if (q) { q.focus(); q.select(); }
      }
      return;
    }
    if (!isMobileViewport() && $('#pop')?.hidden && (e.key === 'ArrowUp' || e.key === 'ArrowDown' || e.key === 'j' || e.key === 'k')) {
      e.preventDefault();
      openSequence++;
      pmidRouteSeq++;
      advance(e.key === 'ArrowUp' || e.key === 'k' ? -1 : 1);
    }
  });

  const hintDir = (el, show) => {
    if (!el.closest('#radar-modal')) return;
    $$(`#radar-modal [data-dir="${el.dataset.dir}"]`).forEach(n => n.classList.toggle('hot', show));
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
    if (!isMobileViewport() && state.mobileDetail) {
      state.mobileDetail = false;
      document.body.classList.remove('mobile-reading');
    }
    updateReadingMargin(document);
  });

  window.addEventListener('popstate', () => {
    const pmid = parsePmidHash(typeof location !== 'undefined' ? location.hash : '');
    if (pmid) {
      openPmidRoute(pmid);
    } else if (state.mobileDetail) {
      detailPushed = false;
      closeMobileDetail(false);
    }
  });

  window.addEventListener('hashchange', () => {
    const pmid = parsePmidHash(typeof location !== 'undefined' ? location.hash : '');
    if (pmid) {
      if (state.current !== pmid || (isMobileViewport() && !state.mobileDetail)) {
        openPmidRoute(pmid);
      }
    } else if (state.mobileDetail) {
      detailPushed = false;
      closeMobileDetail(false);
    }
  });

  const SYNC_KEYS = new Set([
    STORAGE_KEYS.LANG,
    STORAGE_KEYS.VIEW,
    STORAGE_KEYS.TOPICS,
    STORAGE_KEYS.MY_JOURNALS,
    STORAGE_KEYS.JOURNALS_EXT
  ]);
  window.addEventListener('storage', e => {
    if (e.key !== null && !SYNC_KEYS.has(e.key)) return;
    const prevLang = getLang();
    const prevDark = state.dark;
    const prevDays = state.days;

    if (e.key === null || e.key === STORAGE_KEYS.LANG) {
      const nextLang = initLang();
      if (state.absLang !== 'both') state.absLang = nextLang;
    }
    let nextDays = state.days;
    if (e.key === null || e.key === STORAGE_KEYS.VIEW) {
      const v = loadViewState();
      state.dark = v.v === 1 && v.dark === true;
      nextDays = v.v === 1 && v.days != null ? normalizeSavedDays(v.days) : 7;
      state.readIds = new Set(sanitizeIds(v.read));
      state.savedIds = new Set(sanitizeIds(v.favs));
      const validTiers = v.v === 1 && Array.isArray(v.tiers)
        ? [...new Set(v.tiers.map(x => String(x).toUpperCase()).filter(x => ALL_TIERS.includes(x)))]
        : [];
      state.filters.tier = validTiers.length > 0 && validTiers.length < ALL_TIERS.length ? validTiers : [];
      applyTheme();
    }
    if (e.key === null || e.key === STORAGE_KEYS.TOPICS) {
      state.dirs = loadPersonalDirs();
      state.editIndex = -1;
    }
    if (e.key === null || e.key === STORAGE_KEYS.MY_JOURNALS) {
      state.myJournals = loadMyJournals(catalog.journalCatalog);
    }
    if (e.key === null || e.key === STORAGE_KEYS.JOURNALS_EXT) {
      state.extJournals = loadExtJournals();
    }

    const topChanged = getLang() !== prevLang || state.dark !== prevDark;
    if (nextDays !== prevDays) {
      changeDays(nextDays, { persist: false, resetSelection: true });
    } else {
      render(topChanged);
    }
    if (state.settingsOpen) renderSettingsModal();
  });

  // Initial render: instant paint from #thoradar-boot, then upgrade to 7d (or saved window) smoothly
  const initialPmid = parsePmidHash(typeof location !== 'undefined' ? location.hash : '');
  if (catalog.loadedShards.has('1d') && (!initialPmid || !findPaperByPmid(initialPmid))) {
    render(true, { isBoot: true, resetSelection: true });
  }
  if (initialPmid) {
    await openPmidRoute(initialPmid, { fromBoot: true });
  } else if (state.days > 1 || !catalog.loadedShards.has('1d')) {
    await changeDays(state.days, { persist: false, resetSelection: true });
  }
}

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp, { once: true });
  } else {
    initApp();
  }
}
