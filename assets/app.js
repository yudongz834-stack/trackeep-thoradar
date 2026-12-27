import { CatalogEngine, normalizeText, parseDateParts, windowStatus, validBoot, ReleaseChanged } from './catalog.js';
import {
  initLang, getLang, setLang, t, STUDY_KINDS,
  formatPaperCount, formatDayLabel, categoryLabel
} from './i18n.js';
import {
  DIAL_CAPACITY, renderScope, renderInstrument, captureDialState, easeDial
} from './radar.js';
import {
  ROW_HEIGHT, SITE_ORIGIN, esc, icon, iconBtn, renderDirectory, renderShardBanner, renderVisibleRows,
  revealSelectedRow, renderFolio, renderAbstractsSection, renderStarButton,
  updateReadingMargin, jumpToSection, displayTitle, isPausedPaper, extractPmid,
  canonicalPaperUrl, buildPaperBriefText, buildIssueReportText, summarizeReportPayload
} from './reader.js';
export { buildPaperBriefText, buildIssueReportText };
import {
  STORAGE_KEYS, loadViewState, saveViewState, persistPreferencesBatch, buildExportPayload, sanitizeIds,
  parseImport, requireJournalCatalog, hasJournalCatalog, validateApiBaseUrl,
  loadPersonalDirs, compilePersonalDirs,
  loadMyJournals, loadExtJournals,
  loadAIConfig, saveAIConfig, testAIConnection,
  getDeepReviewEntry, runDeepReview, acceptConnection, sameConnection, modelMessage,
  buildJournalSummary, renderJournalGrid, renderPreferencesView
} from './personal.js';

const ALL_TIERS = ['S', 'A', 'B', 'C', 'D'];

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
    // A truncated inline script can still be recovered from the published copy.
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
    // Fall through to the manifest and index loader, which has its own retry UI.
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

// Coalesce equal pending requests, but only let the latest invocation update the panel.
export function connectionTests(request, display) {
  let latestTest = 0;
  const inFlight = new Set();
  return {
    invalidate() { latestTest++; },
    async run(config) {
      const id = ++latestTest;
      let address = '';
      try {
        address = validateApiBaseUrl(config.baseUrl).href.replace(/\/+$/, '');
      } catch {
        // The request returns the translated validation error. Never echo unsafe input.
      }
      const setApiStatus = message => display(address ?
        t('prefs.testAddress', { url: address, message }, getLang()) : message);
      setApiStatus(t('prefs.apiTesting', null, getLang()));
      let task = [...inFlight].find(item => sameConnection(item.config, config));
      if (!task) {
        task = { config, result: request(config) };
        inFlight.add(task);
      }
      let message;
      try {
        message = t(await task.result, null, getLang());
      } catch (err) {
        message = modelMessage(err, getLang());
      } finally {
        inFlight.delete(task);
      }
      if (acceptConnection(id, latestTest)) setApiStatus(message);
    }
  };
}

function showStartupFailure() {
  const box = document.getElementById('startup');
  // The first render removes the box; what is on screen after that is left as it is.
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

async function initApp() {
  try {
    initLang();
    await startApp();
  } catch (error) {
    // While the page is still starting, a crash must leave the reader a way to reload.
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
  const restoredDays = savedView.v === 1 ? normalizeSavedDays(savedView.days) : 1;
  const initialRead = sanitizeIds(savedView.read);
  const initialFavs = sanitizeIds(savedView.favs);
  const initialFilters = freshFilters();
  if (savedView.v === 1 && Array.isArray(savedView.tiers)) {
    const validTiers = [...new Set(savedView.tiers.map(x => String(x).toUpperCase()).filter(x => ALL_TIERS.includes(x)))];
    if (validTiers.length > 0 && validTiers.length < ALL_TIERS.length) {
      initialFilters.tier = validTiers;
    }
  }

  const initialView = savedView.v === 1 && (savedView.view === 0 || savedView.view === 1) ? savedView.view : 0;
  const initialCurrent = savedView.v === 1 && typeof savedView.current === 'string' ? savedView.current : '';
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
    aiStatus: '',
    missingPmid: '',
    connectOpen: false,
    connectTab: 'push',
    reportKind: 'weekly'
  };

  let queryResult = { items: [], poolItems: [], baseItems: [], windowItems: [], totalInWindow: 0, facets: {}, dirCounts: {} };
  let groups = [];
  let sourcesIndex = [];
  let toastTimer = 0;
  let isComposing = false;
  let pmidRouteSeq = 0;
  let connectTrigger = null;
  const reportsState = { status: 'idle', weekly: null, monthly: null, weeklyError: false, monthlyError: false };
  const scrollPositions = new Map();
  const perspectives = new Map();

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
    view: state.view === 1 ? 1 : 0,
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

    const maxPage = Math.max(0, Math.ceil(groups.length / DIAL_CAPACITY) - 1);
    if (state.page > maxPage) state.page = maxPage;

    if (state.section && !groups.some(g => g.id === state.section)) {
      state.section = '';
      // Re-query cleanly without invalid section
      queryResult = catalog.query({
        days: state.days,
        search: state.query,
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
    const n = Number(state.filters.unread)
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
        <svg class="mark" width="43" height="43" viewBox="0 0 44 44" fill="none" stroke="currentColor" aria-hidden="true">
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
      ${iconBtn('rss', 'connect', t('connect.openTip', null, lang))}
    </div>`;

    const footLink = $('.foot-link');
    if (footLink) footLink.textContent = t('connect.footBtn', null, lang);
    updateWindowControls();
    updateFilterBadge();
    renderRouteBanner();
    if (state.connectOpen) renderConnectModal();
  };

  const syncPaperHash = paper => {
    const id = String(paper?.id || '').trim();
    if (!id || typeof history === 'undefined' || typeof location === 'undefined') return;
    const target = '#pmid=' + encodeURIComponent(id);
    if (location.hash === target) return;
    try {
      history.replaceState(null, '', target);
    } catch {
      // Compatible with file:// and restricted history origins.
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
    const feedUrl = `${SITE_ORIGIN}/feed.xml`;

    let bodyHtml = '';
    if (state.connectTab === 'push') {
      bodyHtml = `<div class="connect-stack">
        <section class="connect-block">
          <h3>${esc(t('connect.feishuTitle', null, lang))}</h3>
          <ol class="connect-steps">
            <li>${esc(t('connect.feishuStep1', null, lang))}</li>
            <li>${esc(t('connect.feishuStep2', null, lang))}</li>
            <li>${esc(t('connect.feishuStep3', null, lang))}</li>
          </ol>
          <div class="copy-box">
            <code class="mono">${esc(feedUrl)}</code>
            <button type="button" class="btn" data-act="copy-url" data-url="${esc(feedUrl)}">${icon('copy')}${esc(t('connect.copy', null, lang))}</button>
          </div>
        </section>
        <section class="connect-block">
          <h3>${esc(t('connect.emailTitle', null, lang))}</h3>
          <ol class="connect-steps">
            <li>${esc(t('connect.emailStep1', null, lang))}</li>
            <li>${esc(t('connect.emailStep2', null, lang))}</li>
          </ol>
        </section>
        <section class="connect-block connect-quiet">
          <h3>${esc(t('connect.wechatTitle', null, lang))}</h3>
          <p>${esc(t('connect.wechatBody', null, lang))}</p>
        </section>
      </div>`;
    } else if (state.connectTab === 'ai') {
      const resources = [
        ['llms.txt', 'connect.resLlms'],
        ['agent.md', 'connect.resAgent'],
        ['thoradar-skill/README.md', 'connect.resSkill'],
        ['api/v1/daily.json', 'connect.resDaily'],
        ['api/v1/recent-7d.json', 'connect.resRecent7d'],
        ['api/v1/weekly.json', 'connect.resWeekly'],
        ['api/v1/monthly.json', 'connect.resMonthly']
      ];
      bodyHtml = `<div class="connect-stack">
        <p class="muted">${esc(t('connect.aiIntro', null, lang))}</p>
        <div class="prompt-box">
          <p class="prompt-text">${esc(t('connect.aiPrompt', null, lang))}</p>
          <div class="prompt-actions">
            <button type="button" class="btn primary" data-act="copy-prompt">${icon('copy')}${esc(t('connect.copyPrompt', null, lang))}</button>
          </div>
        </div>
        <section class="connect-block">
          <h3>${esc(t('connect.aiResourcesTitle', null, lang))}</h3>
          <div class="endpoint-list">
            ${resources.map(([rel, descKey]) => {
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
        </section>
      </div>`;
    } else {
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
    }

    el.innerHTML = `<div class="modal-card" role="document">
      <div class="modal-head">
        <h2 id="connect-title">${esc(t('connect.title', null, lang))}</h2>
        ${iconBtn('close', 'close-connect', t('connect.close', null, lang))}
      </div>
      <div class="modal-tabs" role="tablist">
        ${[
          ['push', 'connect.tabPush'],
          ['ai', 'connect.tabAi'],
          ['reports', 'connect.tabReports']
        ].map(([tabId, key]) => `<button type="button" role="tab" data-connect-tab="${tabId}" aria-selected="${state.connectTab === tabId}" class="${state.connectTab === tabId ? 'on' : ''}">${esc(t(key, null, lang))}</button>`).join('')}
      </div>
      <div class="modal-body">${bodyHtml}</div>
    </div>`;
  };

  const toggleConnectModal = (open, trigger = null) => {
    const el = $('#connect-modal');
    if (!el) return;
    if (open) {
      connectTrigger = trigger || document.activeElement;
      togglePop(false);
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
      if (connectTrigger?.isConnected) {
        connectTrigger.focus({ preventScroll: true });
      }
      connectTrigger = null;
    }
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

  const initVirtualList = directoryTop => {
    const sc = $('.vlist');
    if (!sc) return;
    sc.onscroll = () => renderVisibleRows({
      list: queryResult.items,
      currentId: state.current,
      readIds: state.readIds,
      savedIds: state.savedIds,
      lang: getLang()
    });
    if (directoryTop == null) revealSelectedRow(queryResult.items, state.current);
    else sc.scrollTop = directoryTop;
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

  const render = (redrawTop = true, { isBoot = false, directoryTop } = {}) => {
    if (!catalog.loadedShards.has('1d')) {
      $('#app').innerHTML = renderShardBanner({ ...state, lang: getLang() });
      return;
    }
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
        releaseChanged: state.releaseChanged,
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
        releaseChanged: state.releaseChanged,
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

    initVirtualList(directoryTop);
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

  let openSequence = 0;
  const changeDays = async (nextDays, { persist = true, retry = false, opening, fromPmidRoute = false } = {}) => {
    if (!fromPmidRoute) pmidRouteSeq++;
    const target = Math.max(1, Math.min(90, Math.round(Number(nextDays) || 1)));
    state.days = target;
    if (persist) persistView();
    const bootMissing = !catalog.loadedShards.has('1d');
    // Even a cache hit supersedes older in-flight selections.
    const request = catalog.ensureWindow(target, catalog.fetcher, { retry });
    const status = receipt => windowStatus(state.days, catalog.windowGeneration, catalog.loadedShards, receipt);
    Object.assign(state, status());
    refresh();
    if (!state.shardLoading) {
      pendingRestoreId = '';
      return;
    }

    const receipt = await request;
    const next = status(receipt);
    if (!next) return;
    state.releaseChanged = receipt.results.some(r => r.error instanceof ReleaseChanged);
    Object.assign(state, next);
    if (pendingRestoreId && !state.failedShards.length) {
      recalc();
      if (queryResult.items.some(p => p.id === pendingRestoreId)) state.current = pendingRestoreId;
      pendingRestoreId = '';
    }
    if (state.view === 2 && state.tab === 0) {
      // Do not replace the live form while the reader is composing a topic.
      const counts = computeDirMatchCounts();
      $$('.pref-row .num').forEach((el, i) => {
        if (state.dirs[i]) el.textContent = counts[state.dirs[i].id] ?? 0;
      });
    } else if (state.view !== 2 || opening == null || opening === openSequence) {
      // A superseded favorite must not rebuild the journal or model form under the reader.
      render(bootMissing);
    }
    updateWindowControls();
    if ($('#pop') && !$('#pop').hidden) drawPop();
  };

  const revealMobileFolio = () => {
    if (window.innerWidth <= (state.view === 1 ? 805 : 610)) {
      $('.folio')?.scrollIntoView({ block: 'start' });
    }
  };

  const showPaper = id => {
    if (!queryResult.items.some(p => p.id === id)) return;
    pmidRouteSeq++;
    rememberScrollPosition();
    state.current = id;
    pendingRestoreId = '';
    clearMissingPmid();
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
    if (paper) {
      syncPaperHash(paper);
      loadSelectedDetail(paper);
    }
    revealMobileFolio();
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
    toggleConnectModal(false);
    togglePop(false);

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
      updateWindowControls();
      const loadingStatus = windowStatus(90, catalog.windowGeneration, catalog.loadedShards);
      if (loadingStatus) Object.assign(state, loadingStatus);
      if (!fromBoot || catalog.loadedShards.has('1d')) render(false);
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
      updateWindowControls();
      if (hasShardFailure) {
        // Keep shard failure/retry banner visible; never falsely claim the PMID is absent.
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

    // Always surface the target in the official full catalog without overwriting persisted user prefs.
    state.mine = false;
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
      state.journalTab = 'hot';
      state.journalSearch = '';
      state.page = 0;
    }

    state.current = hit.id;
    pendingRestoreId = '';
    state.view = 1;
    state.detailLoading = false;
    state.detailError = false;
    state.deepReviewRunning = false;
    syncPaperHash(hit);
    render(true);
    if (window.innerWidth <= 805) $('.folio')?.scrollIntoView({ block: 'start' });
    if (fromBoot && !searchedFullWindow && needed?.shardLoading) {
      pendingRestoreId = hit.id;
      await changeDays(state.days, { persist: false, fromPmidRoute: true });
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
    pmidRouteSeq++;
    const sequence = ++openSequence;
    if (expandAll && !catalog.byId.has(String(id))) {
      await changeDays(90, { opening: sequence });
      if (sequence !== openSequence) return;
    }
    if (expandAll && !queryResult.items.some(p => p.id === id)) {
      resetFilters(true);
      await changeDays(90, { opening: sequence });
      if (sequence !== openSequence) return;
    }
    if (expandAll && !queryResult.items.some(p => p.id === id)) {
      state.view = 2;
      render(false);
      showToast(t('prefs.savedUnavailable', null, getLang()));
      return;
    }
    clearMissingPmid();
    state.current = String(id);
    pendingRestoreId = '';
    state.view = 1;
    persistView();
    const targetPaper = catalog.byId.get(state.current)?.raw;
    if (targetPaper) syncPaperHash(targetPaper);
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
      if (next) {
        state.current = next.id;
        pendingRestoreId = '';
      }
      if (!persistView('read')) {
        if (!wasRead) state.readIds.delete(marked);
        state.current = prevCurrent;
        return;
      }
      if (!next) showToast(t('toast.lastPaper', null, getLang()));
      else {
        clearMissingPmid();
        syncPaperHash(next);
      }
      render(false);
      if (next) revealMobileFolio();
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
    const missing = windowStatus(state.days, catalog.windowGeneration, catalog.loadedShards)?.shardLoading;
    render();
    if (missing) changeDays(state.days, { persist: false });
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
    if (state.view === 2 || state.filters.saved) {
      render(false);
      return;
    }
    const lang = getLang();
    const stars = $$('[data-star]');
    const active = document.activeElement;
    // Repainting swaps the button node for a new one, so keep keyboard focus on the same star.
    const focused = stars.includes(active) ? active.parentElement : null;
    paintStars(stars, state.savedIds, catalog.byId, lang);
    if (focused) focused.querySelector('[data-star]')?.focus({ preventScroll: true });
    showToast(saved ? t('toast.starAdded', null, lang) : t('toast.starRemoved', null, lang));
  };

  const togglePool = (poolName, on) => {
    const picks = new Set(state.myJournals.picks);
    for (const j of catalog.journalCatalog.filter(j => j.pool === poolName)) {
      const key = j.abbr.toUpperCase();
      if (on) picks.add(key);
      else picks.delete(key);
    }
    if (savePreferences({ myJournals: { ...state.myJournals, picks: [...picks] } })) render(false);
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
      perspectives.clear();
      state.editIndex = -1;
      state.page = 0;
      state.section = '';
      await changeDays(state.days, { persist: false });
      render();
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

  const setApiStatus = message => {
    state.aiStatus = message;
    const node = $('#api-status');
    if (node) node.textContent = message;
  };
  const connections = connectionTests(testAIConnection, setApiStatus);
  const review = async force => {
    const p = selectedPaper();
    if (!p || p.paused === true) return;
    const operation = 'review:' + p.id;
    state.deepReviewRunning = true;
    renderCurrentFolioOnly();
    try {
      const result = await runDeepReview(p, catalog.getCachedDetail(p.id), getLang(), { force });
      if (result.cached) clearFailure(operation);
      else showToast(t('detail.cacheFailed', null, getLang()), operation);
    } catch (err) {
      showToast(modelMessage(err, getLang()), operation);
    } finally {
      state.deepReviewRunning = false;
      renderCurrentFolioOnly();
    }
  };

  const focusFormTitle = () => {
    const title = $('.form-title h3');
    title.tabIndex = -1;
    title.focus();
  };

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
      if (savePreferences({ myJournals: { ...state.myJournals, filterOn: false } })) refresh();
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
      const next = getLang() === 'en' ? 'zh' : 'en';
      try {
        setLang(next, true);
      } catch {
        showToast(t('toast.storageErr', null, getLang()), 'lang');
        return;
      }
      clearFailure('lang');
      if (state.absLang !== 'both') state.absLang = next;
      render(true, { directoryTop: $('.vlist')?.scrollTop });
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
      const keyboard = btn.matches(':focus-visible');
      state.editIndex = Number(btn.dataset.index);
      render(false);
      if (keyboard) focusFormTitle();
      else $('#topic-form input')?.focus();
    },
    'new-dir': btn => {
      const keyboard = btn.matches(':focus-visible');
      const edited = state.editIndex;
      state.editIndex = -1;
      render(false);
      if (keyboard) focusFormTitle();
      else $(`[data-act="edit-dir"][data-index="${edited}"]`)?.focus();
    },
    'delete-dir': btn => {
      if (!confirm(t('prefs.deleteConfirm', null, getLang()))) return;
      const id = state.dirs[Number(btn.dataset.index)]?.id;
      if (!savePreferences({ dirs: state.dirs.filter(d => d.id !== id) }, 'topics')) return;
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
      if (!savePreferences({
        extJournals: { v: 1, journals: state.extJournals.journals.filter(j => j.k !== key) },
        myJournals: { ...state.myJournals, picks: state.myJournals.picks.filter(k => k !== key) }
      })) return;
      render(false);
    },
    export: exportConfig,
    import: () => $('#import')?.click(),
    'retry-shards': () => {
      const failedMax = state.failedShards.includes('90d') ? 90
        : state.failedShards.includes('30d') ? 30
        : state.failedShards.includes('7d') ? 7
        : state.days;
      changeDays(Math.max(state.days, failedMax), { persist: false, retry: true });
    },
    'retry-detail': () => {
      const p = selectedPaper();
      if (p) loadSelectedDetail(p, { retry: true });
    },
    'deep-review': () => review(false),
    'deep-review-regen': () => review(true),
    'test-api': async () => {
      const form = $('#api-form');
      if (!form) return;
      const fd = new FormData(form);
      const config = { baseUrl: fd.get('url'), apiKey: fd.get('apiKey'), model: fd.get('model') };
      await connections.run(config);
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

      // Synchronous gesture fallback when ClipboardItem(Promise) is unsupported.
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
    'copy-prompt': async () => {
      const lang = getLang();
      const ok = await copyText(t('connect.aiPrompt', null, lang));
      showToast(t(ok ? 'toast.copied' : 'toast.copyFailed', null, lang));
    }
  };

  // Global delegated event handlers
  document.addEventListener('click', e => {
    if (e.target?.id === 'connect-modal') {
      toggleConnectModal(false);
      return;
    }
    if (!e.target.closest('.searchset')) togglePop(false);
    const b = e.target.closest('button,[data-dir]');
    if (!b || b.disabled) return;
    const a = b.dataset;
    // A newer command owns the screen even if an earlier favorite or #pmid route is still loading.
    if (!b.closest('#connect-modal')) {
      openSequence++;
      if (!a.openPmid && !['theme', 'lang', 'connect', 'close-connect', 'close-banner', 'copy-link', 'copy-brief', 'report-issue', 'copy-url', 'copy-prompt'].includes(a.act)) {
        pmidRouteSeq++;
      }
    }

    if (a.act && actions[a.act]) {
      actions[a.act](b);
    } else if (a.connectTab) {
      state.connectTab = a.connectTab;
      renderConnectModal();
      if (e.detail === 0) $(`[data-connect-tab="${state.connectTab}"]`)?.focus({ preventScroll: true });
      if (state.connectTab === 'reports') loadReports(false);
    } else if (a.reportKind) {
      state.reportKind = a.reportKind;
      renderConnectModal();
      if (e.detail === 0) $(`[data-report-kind="${state.reportKind}"]`)?.focus({ preventScroll: true });
    } else if (a.openPmid) {
      openPmidRoute(a.openPmid);
    } else if (a.view !== undefined) {
      const targetView = Number(a.view);
      if (state.view !== targetView) {
        state.view = targetView;
        if (targetView === 2) {
          state.editIndex = -1;
          render();
        } else {
          persistView();
          const missing = windowStatus(state.days, catalog.windowGeneration, catalog.loadedShards)?.shardLoading;
          render();
          if (missing) changeDays(state.days, { persist: false });
        }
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
      if (e.detail === 0) $$('.legend-name').find(el => el.dataset.dir === a.dir)?.focus();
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
    if (e.detail === 0 && !b.isConnected) {
      const key = ['view', 'tab', 'jtab'].find(k => a[k] !== undefined);
      if (key) $(`[data-${key}="${a[key]}"]`)?.focus();
    }
  });

  document.addEventListener('compositionstart', e => {
    if (e.target?.id === 'q') isComposing = true;
  });
  document.addEventListener('compositionend', e => {
    if (e.target?.id === 'q') {
      isComposing = false;
      pmidRouteSeq++;
      state.query = e.target.value;
      state.current = '';
      refresh();
    }
  });

  document.addEventListener('input', e => {
    const el = e.target;
    if (!el) return;
    if (el.id === 'q' || el.id === 'days') {
      openSequence++;
      pmidRouteSeq++;
    }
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
      savePreferences({ myJournals: { ...state.myJournals, filterOn: el.checked } });
      el.checked = state.myJournals.filterOn;
    } else if (el.dataset?.journal) {
      const key = el.dataset.journal.toUpperCase();
      const picks = new Set(state.myJournals.picks);
      if (el.checked) picks.add(key);
      else picks.delete(key);
      savePreferences({ myJournals: { ...state.myJournals, picks: [...picks] } });
      el.checked = state.myJournals.picks.includes(key);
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
      const id = state.dirs[state.editIndex]?.id || 't_' + (globalThis.crypto?.randomUUID?.() || Date.now().toString(36));
      const dirs = state.dirs.slice();
      const idx = dirs.findIndex(d => d.id === id);
      dirs[idx < 0 ? dirs.length : idx] = { id, name, keys };
      if (!savePreferences({ dirs }, 'topics')) return;
      state.editIndex = -1;
      goMine(state.dirs.findIndex(d => d.id === id));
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
      render(false);
      showToast(existingCatalog || existingExt ? t('toast.journalExists', null, lang) : t('toast.journalAdded', null, lang));
    } else if (form.id === 'api-form') {
      const saved = saveAIConfig({
        baseUrl: fd.get('url'),
        apiKey: fd.get('apiKey'),
        model: fd.get('model'),
        sessionOnly: fd.get('sessionOnly') === 'on'
      });
      connections.invalidate();
      if (saved) form.querySelector('#api-on-disk').hidden = !saved.apiKey;
      setApiStatus(t(saved ? 'prefs.apiSaved' : 'toast.storageErr', null, lang));
    }
  });

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      if (state.connectOpen) {
        toggleConnectModal(false);
        return;
      }
      if ($('#pop') && !$('#pop').hidden) {
        togglePop(false);
        $('#filters')?.focus();
      }
      return;
    }
    if (state.connectOpen) {
      if (e.key === 'Tab') {
        const modal = $('#connect-modal');
        const focusables = modal ? Array.from(modal.querySelectorAll(
          'a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'
        )).filter(el => el.offsetParent !== null) : [];
        if (focusables.length) {
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          const active = document.activeElement;
          if (!modal.contains(active) || (e.shiftKey && active === first)) {
            e.preventDefault();
            last.focus();
          } else if (!e.shiftKey && active === last) {
            e.preventDefault();
            first.focus();
          }
        } else {
          e.preventDefault();
        }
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
      openSequence++;
      pmidRouteSeq++;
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

  const restorePopIfOpen = wasOpen => {
    if (!wasOpen) return;
    const el = $('#pop');
    if (!el) return;
    el.hidden = false;
    $('#filters')?.setAttribute('aria-expanded', 'true');
    drawPop();
  };

  const ensurePersonalWindowShards = () => {
    const status = windowStatus(state.days, catalog.windowGeneration, catalog.loadedShards);
    if (!status?.shardLoading) return;
    Object.assign(state, status);
    catalog.ensureWindow(state.days, catalog.fetcher).then(receipt => {
      const next = windowStatus(state.days, catalog.windowGeneration, catalog.loadedShards, receipt);
      if (!next) return;
      state.releaseChanged = receipt.results.some(r => r.error instanceof ReleaseChanged);
      Object.assign(state, next);
      if (state.view === 2 && state.tab === 0) {
        const counts = computeDirMatchCounts();
        $$('.pref-row .num').forEach((el, i) => {
          if (state.dirs[i]) el.textContent = counts[state.dirs[i].id] ?? 0;
        });
      } else if (state.view !== 2) {
        render(false);
      }
      updateWindowControls();
      if ($('#pop') && !$('#pop').hidden) drawPop();
    });
  };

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
    const popWasOpen = Boolean($('#pop') && !$('#pop').hidden);

    if (e.key === null || e.key === STORAGE_KEYS.LANG) {
      const nextLang = initLang();
      if (state.absLang !== 'both') state.absLang = nextLang;
    }
    let nextDays = state.days;
    if (e.key === null || e.key === STORAGE_KEYS.VIEW) {
      const v = loadViewState();
      state.dark = v.v === 1 && v.dark === true;
      nextDays = v.v === 1 ? normalizeSavedDays(v.days) : 1;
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
      perspectives.delete(true);
    }
    if (e.key === null || e.key === STORAGE_KEYS.MY_JOURNALS) {
      state.myJournals = loadMyJournals(catalog.journalCatalog);
    }
    if (e.key === null || e.key === STORAGE_KEYS.JOURNALS_EXT) {
      state.extJournals = loadExtJournals();
    }

    const topChanged = getLang() !== prevLang || state.dark !== prevDark;
    const daysChanged = nextDays !== prevDays;
    const onlyViewKey = e.key === STORAGE_KEYS.VIEW;
    const editingPersonalForm = state.view === 2 &&
      Boolean(document.activeElement?.closest?.('#topic-form, #add-journal, #api-form'));

    if (state.view === 2) {
      state.days = nextDays;
      if (onlyViewKey && editingPersonalForm) {
        if (topChanged) {
          renderMasthead();
          restorePopIfOpen(popWasOpen);
        } else if (daysChanged) {
          updateWindowControls();
          if (popWasOpen) drawPop();
        }
        if (daysChanged && state.tab === 0) {
          const counts = computeDirMatchCounts();
          $$('.pref-row .num').forEach((el, i) => {
            if (state.dirs[i]) el.textContent = counts[state.dirs[i].id] ?? 0;
          });
        }
      } else {
        render(topChanged);
        if (topChanged) restorePopIfOpen(popWasOpen);
        else {
          if (daysChanged) updateWindowControls();
          if (popWasOpen) drawPop();
        }
      }
      if (daysChanged) ensurePersonalWindowShards();
      return;
    }

    if (daysChanged) {
      if (topChanged) {
        renderMasthead();
        restorePopIfOpen(popWasOpen);
      }
      changeDays(nextDays, { persist: false });
    } else {
      render(topChanged, { directoryTop: $('.vlist')?.scrollTop });
      if (topChanged) restorePopIfOpen(popWasOpen);
      else if (popWasOpen) drawPop();
    }
  });

  window.addEventListener('hashchange', () => {
    const pmid = parsePmidHash(typeof location !== 'undefined' ? location.hash : '');
    if (pmid) openPmidRoute(pmid);
  });

  // Initial render (zero extra network calls when restoredDays === 1 and #thoradar-boot has 1d papers)
  const initialPmid = parsePmidHash(typeof location !== 'undefined' ? location.hash : '');
  if (catalog.loadedShards.has('1d') && (!initialPmid || !findPaperByPmid(initialPmid))) {
    render(true, { isBoot: true });
  }
  if (initialPmid) {
    await openPmidRoute(initialPmid, { fromBoot: true });
  } else if (state.days > 1 || !catalog.loadedShards.has('1d')) {
    await changeDays(state.days, { persist: false });
  }
}

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp, { once: true });
  } else {
    initApp();
  }
}
