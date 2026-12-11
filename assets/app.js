import { CatalogEngine } from './catalog.js';
import { initLang, getLang, setLang, applyLocale, t, categoryLabel } from './i18n.js';
import { VirtualList, renderDetailPane, esc } from './reader.js';
import { mountRadarDrawer, renderRadarDrawer } from './radar.js';

const LS_VIEW = 'thoradar.view.v1';
const LS_MY_JOURNALS = 'thoradar.myjournals.v1';
const LS_COLLECTIONS = 'thoradar.collections.v1';
const LS_DEEP_REVIEW = 'thoradar.deepreview.v1';
const ALL_CATEGORIES = ['advanced', 'surgery', 'perioperative', 'esophageal', 'nodule', 'ai_digital', 'pulm'];
const ALL_STUDY_TYPES = ['rct', 'cohort', 'review', 'ai', 'nct', 'other'];
const ALL_TIERS = ['S', 'A', 'B', 'C', 'D'];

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

function readStorageJson(key) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch (_) {
    return null;
  }
}

function resolvePersonalFilter(journalIds = {}) {
  const keys = new Set();
  const badges = [];
  const shelf = readStorageJson(LS_MY_JOURNALS);
  if (shelf?.v === 1 && shelf.filterOn === true && Array.isArray(shelf.picks) && shelf.picks.length) {
    for (const p of shelf.picks) keys.add(String(p).trim().toUpperCase());
    badges.push(t('personal.activeShelfBadge', { n: shelf.picks.length }));
  }
  const colls = readStorageJson(LS_COLLECTIONS);
  if (colls?.version === 1 && colls.active && Array.isArray(colls.collections)) {
    const active = colls.collections.find(c => c.id === colls.active);
    if (active && Array.isArray(active.journals)) {
      const collKeys = new Set();
      for (const entry of active.journals) {
        const k = String(entry?.k || '').trim().toUpperCase();
        if (k) collKeys.add(k);
        else if (entry?.nlm) {
          for (const [jk, jnlm] of Object.entries(journalIds)) {
            if (jnlm === entry.nlm) collKeys.add(jk.toUpperCase());
          }
        }
      }
      if (keys.size > 0) {
        for (const k of Array.from(keys)) {
          if (!collKeys.has(k)) keys.delete(k);
        }
      } else {
        for (const k of collKeys) keys.add(k);
      }
      badges.push(t('personal.activeCollBadge', { name: active.name }));
    }
  }
  return {
    keys: keys.size > 0 ? keys : null,
    badgeText: badges.join(' · ')
  };
}

function getCachedDeepReview(paper, lang) {
  if (!paper) return '';
  const pmid = String(paper.pmid || paper.id || '').replace(/\D/g, '');
  if (!pmid) return '';
  const key = lang === 'en' ? `${LS_DEEP_REVIEW}.en` : LS_DEEP_REVIEW;
  const raw = readStorageJson(key);
  const hit = raw?.v === 1 && raw?.items?.[pmid];
  return hit && typeof hit.text === 'string' ? hit.text : '';
}

export function normalizeSavedDays(rawDays) {
  const n = Number(rawDays);
  if (!Number.isFinite(n) || n <= 1) return 1;
  if (n <= 7) return 7;
  if (n <= 30) return 30;
  return 90;
}

export function mergeViewState(existing, patch) {
  const base = existing && typeof existing === 'object' && !Array.isArray(existing) ? existing : {};
  return { ...base, ...patch, v: 1 };
}

function initApp() {
  const boot = readBootJson();
  const catalog = new CatalogEngine(boot);
  initLang();

  const state = {
    days: 1,
    search: '',
    curated: false,
    category: 'all',
    journal: 'all',
    studyType: 'all',
    tiers: new Set(ALL_TIERS),
    selectedId: null,
    read: new Set(),
    radarOpen: false,
    personalOpen: false,
    detailLoading: false,
    detailError: false,
    shardLoading: false,
    failedShards: []
  };

  // Restore view preferences (dark theme, tiers, days) while preserving any legacy fields in thoradar.view.v1
  const savedView = readStorageJson(LS_VIEW);
  let restoredDays = 1;
  if (savedView && savedView.v === 1) {
    if (savedView.dark === true) document.documentElement.classList.add('dark');
    if (Array.isArray(savedView.tiers)) {
      const valid = savedView.tiers.map(x => String(x).toUpperCase()).filter(x => ALL_TIERS.includes(x));
      if (valid.length > 0) state.tiers = new Set(valid);
    }
    restoredDays = normalizeSavedDays(savedView.days);
  }

  const persistView = () => {
    try {
      const merged = mergeViewState(readStorageJson(LS_VIEW), {
        tiers: Array.from(state.tiers).sort(),
        days: state.days,
        dark: document.documentElement.classList.contains('dark')
      });
      localStorage.setItem(LS_VIEW, JSON.stringify(merged));
    } catch (_) {}
  };

  // DOM references
  const dom = {
    scanDate: document.getElementById('scan-date'),
    scanTime: document.getElementById('scan-time'),
    windowTabs: document.getElementById('window-tabs'),
    searchInput: document.getElementById('search-input'),
    searchClear: document.getElementById('search-clear'),
    radarToggle: document.getElementById('radar-toggle'),
    personalToggle: document.getElementById('personal-toggle'),
    themeBtn: document.getElementById('theme-btn'),
    langBtn: document.getElementById('lang-btn'),
    capCurated: document.getElementById('cap-curated'),
    filterCategory: document.getElementById('filter-category'),
    filterJournal: document.getElementById('filter-journal'),
    filterStudyType: document.getElementById('filter-study-type'),
    tierGroup: document.getElementById('tier-group'),
    filterReset: document.getElementById('filter-reset'),
    shardStatus: document.getElementById('shard-status'),
    personalBadge: document.getElementById('personal-badge'),
    funnelInline: document.getElementById('funnel-inline'),
    resultCounter: document.getElementById('result-counter'),
    radarDrawer: document.getElementById('radar-drawer'),
    workbench: document.getElementById('workbench'),
    listWindowLabel: document.getElementById('list-window-label'),
    vlistViewport: document.getElementById('vlist-viewport'),
    vlistSpacer: document.getElementById('vlist-spacer'),
    vlistItems: document.getElementById('vlist-items'),
    vlistEmpty: document.getElementById('vlist-empty'),
    detailPane: document.getElementById('detail-pane'),
    detailBack: document.getElementById('detail-back'),
    detailScroll: document.getElementById('detail-scroll'),
    personalModal: document.getElementById('personal-modal'),
    toastRegion: document.getElementById('toast-region')
  };

  let currentResult = { items: [], windowItems: [], totalInWindow: 0, facets: {} };
  let personalMod = null;
  let toastTimer = 0;

  const showToast = msg => {
    if (!dom.toastRegion) return;
    dom.toastRegion.textContent = msg;
    dom.toastRegion.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { dom.toastRegion.hidden = true; }, 3200);
  };

  const vlist = new VirtualList({
    viewport: dom.vlistViewport,
    spacer: dom.vlistSpacer,
    itemsHost: dom.vlistItems,
    emptyEl: dom.vlistEmpty,
    onSelect: id => selectPaper(id, { openMobile: true })
  });

  const renderHeaderMeta = () => {
    const lang = getLang();
    dom.scanDate.textContent = catalog.anchorDate ? `${catalog.anchorDate} · ${t('scan.date', null, lang)}` : t('scan.nodata', null, lang);
    dom.scanTime.textContent = `${catalog.generatedAt ? catalog.generatedAt.slice(0, 16) : '—'} · ${t('scan.note', null, lang)}`;
    const f = catalog.funnel || {};
    if (f.final !== undefined) {
      dom.funnelInline.textContent = t('funnel.summary', {
        fetched: f.fetched ?? 0,
        matched: f.journal_matched ?? 0,
        final: f.final ?? 0,
        curated: f.curated ?? 0
      }, lang);
    }
    dom.langBtn.textContent = t('lang.btn', null, lang);
    dom.langBtn.title = t('lang.tip', null, lang);
    dom.themeBtn.setAttribute('aria-label', t(document.documentElement.classList.contains('dark') ? 'theme.light' : 'theme.dark', null, lang));
  };

  const renderFilterControls = facets => {
    const lang = getLang();

    // Curated pill
    const curCount = facets.curated || 0;
    dom.capCurated.textContent = `${t('filter.curated', null, lang)} (${curCount})`;
    dom.capCurated.classList.toggle('active', state.curated);
    dom.capCurated.setAttribute('aria-pressed', String(state.curated));

    // Category select
    const catCounts = facets.category || {};
    const catTotal = Object.values(catCounts).reduce((a, b) => a + b, 0);
    const catOpts = [`<option value="all">${esc(t('cat.all', null, lang))} (${catTotal})</option>`];
    for (const c of ALL_CATEGORIES) {
      const cnt = catCounts[c] || 0;
      if (cnt > 0 || state.category === c) {
        catOpts.push(`<option value="${esc(c)}">${esc(categoryLabel(c, '', lang))} (${cnt})</option>`);
      }
    }
    dom.filterCategory.innerHTML = catOpts.join('');
    dom.filterCategory.value = state.category;

    // Journal select
    const jCounts = facets.journal || {};
    const jEntries = Object.entries(jCounts).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    const jOpts = [`<option value="all">${esc(t('filter.all', null, lang))} (${jEntries.length})</option>`];
    for (const [jName, cnt] of jEntries.slice(0, 120)) {
      jOpts.push(`<option value="${esc(jName)}">${esc(jName)} (${cnt})</option>`);
    }
    if (state.journal !== 'all' && !jCounts[state.journal]) {
      jOpts.push(`<option value="${esc(state.journal)}">${esc(state.journal)} (0)</option>`);
    }
    dom.filterJournal.innerHTML = jOpts.join('');
    dom.filterJournal.value = state.journal;

    // Study type select
    const stCounts = facets.studyType || {};
    const stTotal = Object.keys(stCounts).filter(k => k !== 'nct').reduce((a, k) => a + stCounts[k], 0);
    const stOpts = [`<option value="all">${esc(t('type.all', null, lang))} (${stTotal})</option>`];
    for (const st of ALL_STUDY_TYPES) {
      const cnt = stCounts[st] || 0;
      if (cnt > 0 || state.studyType === st) {
        stOpts.push(`<option value="${esc(t(`type.${st}`, null, lang))} (${cnt})</option>`.replace(t(`type.${st}`, null, lang), t(`type.${st}`, null, lang)));
        // Clean option line:
        stOpts[stOpts.length - 1] = `<option value="${esc(st)}">${esc(t(`type.${st}`, null, lang))} (${cnt})</option>`;
      }
    }
    dom.filterStudyType.innerHTML = stOpts.join('');
    dom.filterStudyType.value = state.studyType;

    // Tiers
    const tierCounts = facets.tier || {};
    dom.tierGroup.querySelectorAll('.tier-btn').forEach(btn => {
      const tier = btn.dataset.tier;
      const active = state.tiers.has(tier);
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', String(active));
      btn.title = `${tier}: ${tierCounts[tier] || 0}`;
    });

    const hasAnyFilter = Boolean(
      state.search || state.curated || state.category !== 'all' ||
      state.journal !== 'all' || state.studyType !== 'all' || state.tiers.size !== ALL_TIERS.length
    );
    dom.filterReset.hidden = !hasAnyFilter;
    dom.searchClear.hidden = !state.search;
  };

  const renderShardBanner = () => {
    const lang = getLang();
    if (state.shardLoading) {
      dom.shardStatus.hidden = false;
      dom.shardStatus.className = 'shard-status loading';
      dom.shardStatus.textContent = t('shard.loading', { days: state.days }, lang);
    } else if (state.failedShards.length > 0) {
      dom.shardStatus.hidden = false;
      dom.shardStatus.className = 'shard-status error';
      dom.shardStatus.innerHTML = `${esc(t('shard.error', { shard: state.failedShards.join(', ') }, lang))} <button type="button" class="link-btn" id="retry-shards">${esc(t('shard.retry', null, lang))}</button>`;
    } else {
      dom.shardStatus.hidden = true;
      dom.shardStatus.textContent = '';
    }
  };

  const renderCurrentDetail = () => {
    const lang = getLang();
    const list = currentResult.items;
    const idx = list.findIndex(p => p.id === state.selectedId);
    const paper = idx >= 0 ? list[idx] : null;
    const detail = paper ? catalog.getCachedDetail(paper.id) : null;
    const deepText = paper ? getCachedDeepReview(paper, lang) : '';

    renderDetailPane(dom.detailScroll, {
      paper,
      detail,
      loading: state.detailLoading,
      error: state.detailError,
      index: idx >= 0 ? idx : 0,
      total: list.length,
      isRead: paper ? state.read.has(paper.id) : false,
      lang,
      deepReviewText: deepText
    });

    if (paper && detail) {
      catalog.prefetchNext(list, idx);
    }
  };

  const loadSelectedDetail = async paper => {
    if (!paper) return;
    const cached = catalog.getCachedDetail(paper.id);
    if (cached) {
      state.detailLoading = false;
      state.detailError = false;
      renderCurrentDetail();
      return;
    }
    state.detailLoading = true;
    state.detailError = false;
    renderCurrentDetail();
    try {
      await catalog.loadDetail(paper);
      if (state.selectedId === paper.id) {
        state.detailLoading = false;
        state.detailError = false;
        renderCurrentDetail();
      }
    } catch (_) {
      if (state.selectedId === paper.id) {
        state.detailLoading = false;
        state.detailError = true;
        renderCurrentDetail();
      }
    }
  };

  const selectPaper = (id, { openMobile = false, scrollIntoView = false } = {}) => {
    const list = currentResult.items;
    const idx = list.findIndex(p => p.id === id);
    if (idx < 0) return;
    state.selectedId = id;
    vlist.updateStates({ selectedId: id, readSet: state.read, lang: getLang() });
    if (scrollIntoView) vlist.scrollToIndex(idx);
    if (openMobile && window.innerWidth <= 920) {
      dom.workbench.classList.add('detail-open');
    }
    loadSelectedDetail(list[idx]);
  };

  const runQueryAndUpdate = ({ resetScroll = false } = {}) => {
    const lang = getLang();
    const personal = resolvePersonalFilter(catalog.journalIds);
    if (personal.badgeText) {
      dom.personalBadge.hidden = false;
      dom.personalBadge.textContent = personal.badgeText;
    } else {
      dom.personalBadge.hidden = true;
      dom.personalBadge.textContent = '';
    }

    currentResult = catalog.query({
      days: state.days,
      search: state.search,
      curated: state.curated,
      category: state.category,
      journal: state.journal,
      studyType: state.studyType,
      tiers: state.tiers,
      personalJournalKeys: personal.keys
    });

    const list = currentResult.items;
    if (!list.some(p => p.id === state.selectedId)) {
      state.selectedId = list[0]?.id || null;
    }

    vlist.lang = lang;
    vlist.selectedId = state.selectedId;
    vlist.readSet = state.read;
    vlist.setItems(list, { resetScroll });

    if (list.length === 0) {
      dom.vlistEmpty.innerHTML = `<p>${esc(t('list.empty', null, lang))}</p><button type="button" class="cap-btn" id="empty-reset-btn">${esc(t('list.emptyReset', null, lang))}</button>`;
    }

    dom.resultCounter.textContent = `${list.length} / ${currentResult.totalInWindow}`;
    dom.listWindowLabel.textContent = t('list.window', {
      days: state.days,
      shown: list.length,
      total: currentResult.totalInWindow
    }, lang);

    renderFilterControls(currentResult.facets);

    if (state.radarOpen) {
      renderRadarDrawer(dom.radarDrawer, {
        open: true,
        papers: currentResult.windowItems,
        anchorDate: catalog.anchorDate,
        activeCategory: state.category,
        lang
      });
    }

    const activePaper = list.find(p => p.id === state.selectedId);
    if (activePaper) loadSelectedDetail(activePaper);
    else renderCurrentDetail();
  };

  const switchWindow = async (days, { persist = true } = {}) => {
    const target = Number(days) || 1;
    state.days = target;
    dom.windowTabs.querySelectorAll('.win-btn').forEach(btn => {
      const act = Number(btn.dataset.days) === target;
      btn.classList.toggle('active', act);
      btn.setAttribute('aria-selected', String(act));
    });
    if (persist) persistView();
    runQueryAndUpdate({ resetScroll: true });

    state.shardLoading = true;
    renderShardBanner();
    const res = await catalog.ensureWindow(target);
    if (!res.stale) {
      state.shardLoading = false;
      state.failedShards = res.failed;
      renderShardBanner();
      runQueryAndUpdate({ resetScroll: false });
    }
  };

  // Radar drawer mount (lazy render when open)
  mountRadarDrawer(dom.radarDrawer, {
    onClose: () => {
      state.radarOpen = false;
      dom.radarToggle.setAttribute('aria-expanded', 'false');
      dom.radarToggle.classList.remove('active');
      renderRadarDrawer(dom.radarDrawer, { open: false });
    },
    onSelectCategory: cat => {
      state.category = state.category === cat ? 'all' : cat;
      runQueryAndUpdate({ resetScroll: true });
    }
  });

  // Topbar actions
  dom.windowTabs.addEventListener('click', e => {
    const btn = e.target.closest('.win-btn');
    if (btn) switchWindow(Number(btn.dataset.days));
  });

  dom.radarToggle.addEventListener('click', () => {
    state.radarOpen = !state.radarOpen;
    dom.radarToggle.setAttribute('aria-expanded', String(state.radarOpen));
    dom.radarToggle.classList.toggle('active', state.radarOpen);
    renderRadarDrawer(dom.radarDrawer, {
      open: state.radarOpen,
      papers: currentResult.windowItems,
      anchorDate: catalog.anchorDate,
      activeCategory: state.category,
      lang: getLang()
    });
  });

  const openPersonal = async () => {
    if (!personalMod) {
      personalMod = await import('./personal.js');
    }
    state.personalOpen = true;
    dom.personalToggle.setAttribute('aria-expanded', 'true');
    personalMod.openPersonalModal(dom.personalModal, {
      journalIds: catalog.journalIds,
      getLang,
      onChange: () => runQueryAndUpdate({ resetScroll: true }),
      onClose: () => {
        state.personalOpen = false;
        dom.personalToggle.setAttribute('aria-expanded', 'false');
      }
    });
  };

  dom.personalToggle.addEventListener('click', openPersonal);

  dom.themeBtn.addEventListener('click', () => {
    document.documentElement.classList.toggle('dark');
    persistView();
    renderHeaderMeta();
  });

  dom.langBtn.addEventListener('click', () => {
    const next = getLang() === 'zh' ? 'en' : 'zh';
    setLang(next);
    applyLocale(document, next);
    renderHeaderMeta();
    renderShardBanner();
    // Targeted update on visible virtual rows + filter counts + detail; preserves scroll position
    vlist.updateStates({ selectedId: state.selectedId, readSet: state.read, lang: next });
    renderFilterControls(currentResult.facets);
    dom.listWindowLabel.textContent = t('list.window', {
      days: state.days,
      shown: currentResult.items.length,
      total: currentResult.totalInWindow
    }, next);
    renderCurrentDetail();
    if (state.radarOpen) {
      renderRadarDrawer(dom.radarDrawer, {
        open: true,
        papers: currentResult.windowItems,
        anchorDate: catalog.anchorDate,
        activeCategory: state.category,
        lang: next
      });
    }
  });

  // Search input with IME composition guard + rAF coalescing
  let isComposing = false;
  let searchRaf = 0;
  const scheduleSearch = () => {
    if (searchRaf) return;
    searchRaf = requestAnimationFrame(() => {
      searchRaf = 0;
      const val = dom.searchInput.value;
      if (val !== state.search) {
        state.search = val;
        runQueryAndUpdate({ resetScroll: true });
      }
    });
  };
  dom.searchInput.addEventListener('compositionstart', () => { isComposing = true; });
  dom.searchInput.addEventListener('compositionend', () => { isComposing = false; scheduleSearch(); });
  dom.searchInput.addEventListener('input', () => { if (!isComposing) scheduleSearch(); });
  dom.searchClear.addEventListener('click', () => {
    dom.searchInput.value = '';
    state.search = '';
    runQueryAndUpdate({ resetScroll: true });
    dom.searchInput.focus();
  });

  // Filter controls
  dom.capCurated.addEventListener('click', () => {
    state.curated = !state.curated;
    runQueryAndUpdate({ resetScroll: true });
  });
  dom.filterCategory.addEventListener('change', () => {
    state.category = dom.filterCategory.value;
    runQueryAndUpdate({ resetScroll: true });
  });
  dom.filterJournal.addEventListener('change', () => {
    state.journal = dom.filterJournal.value;
    runQueryAndUpdate({ resetScroll: true });
  });
  dom.filterStudyType.addEventListener('change', () => {
    state.studyType = dom.filterStudyType.value;
    runQueryAndUpdate({ resetScroll: true });
  });
  dom.tierGroup.addEventListener('click', e => {
    const btn = e.target.closest('.tier-btn');
    if (!btn) return;
    const tier = btn.dataset.tier;
    if (state.tiers.has(tier) && state.tiers.size > 1) state.tiers.delete(tier);
    else if (!state.tiers.has(tier)) state.tiers.add(tier);
    persistView();
    runQueryAndUpdate({ resetScroll: true });
  });

  const resetAllFilters = () => {
    state.search = '';
    dom.searchInput.value = '';
    state.curated = false;
    state.category = 'all';
    state.journal = 'all';
    state.studyType = 'all';
    state.tiers = new Set(ALL_TIERS);
    persistView();
    runQueryAndUpdate({ resetScroll: true });
  };
  dom.filterReset.addEventListener('click', resetAllFilters);
  dom.vlistEmpty.addEventListener('click', e => {
    if (e.target.id === 'empty-reset-btn') resetAllFilters();
  });

  dom.shardStatus.addEventListener('click', async e => {
    if (e.target.id === 'retry-shards') {
      state.shardLoading = true;
      renderShardBanner();
      const res = await catalog.retryFailedShards();
      state.shardLoading = false;
      state.failedShards = res.failed;
      renderShardBanner();
      runQueryAndUpdate({ resetScroll: false });
    }
  });

  // Detail pane delegated interactions
  dom.detailBack.addEventListener('click', () => {
    dom.workbench.classList.remove('detail-open');
  });

  dom.detailScroll.addEventListener('click', async e => {
    if (e.target.closest('[data-mark-read]')) {
      if (!state.selectedId) return;
      if (state.read.has(state.selectedId)) state.read.delete(state.selectedId);
      else state.read.add(state.selectedId);
      vlist.updateStates({ selectedId: state.selectedId, readSet: state.read, lang: getLang() });
      renderCurrentDetail();
      return;
    }
    const navBtn = e.target.closest('[data-nav-step]');
    if (navBtn) {
      const step = Number(navBtn.dataset.navStep);
      const list = currentResult.items;
      const idx = list.findIndex(p => p.id === state.selectedId);
      const next = idx + step;
      if (next >= 0 && next < list.length) {
        selectPaper(list[next].id, { scrollIntoView: true });
      }
      return;
    }
    if (e.target.closest('[data-detail-retry]')) {
      const paper = currentResult.items.find(p => p.id === state.selectedId);
      if (paper) loadSelectedDetail(paper);
      return;
    }
    const deepBtn = e.target.closest('[data-deep-review]');
    if (deepBtn) {
      const paper = currentResult.items.find(p => p.id === state.selectedId);
      if (!paper) return;
      deepBtn.disabled = true;
      deepBtn.textContent = t('detail.deepRunning', null, getLang());
      try {
        if (!personalMod) personalMod = await import('./personal.js');
        const detail = catalog.getCachedDetail(paper.id);
        await personalMod.runDeepReview(paper, detail, getLang());
        renderCurrentDetail();
      } catch (err) {
        showToast(err?.message || 'AI error');
        renderCurrentDetail();
      }
    }
  });

  // Global keyboard navigation
  document.addEventListener('keydown', e => {
    const target = e.target;
    const inEditable = target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT');

    if (e.key === 'Escape') {
      if (state.personalOpen) {
        dom.personalModal.hidden = true;
        dom.personalModal.innerHTML = '';
        state.personalOpen = false;
        dom.personalToggle.setAttribute('aria-expanded', 'false');
        return;
      }
      if (state.radarOpen) {
        state.radarOpen = false;
        dom.radarToggle.setAttribute('aria-expanded', 'false');
        dom.radarToggle.classList.remove('active');
        renderRadarDrawer(dom.radarDrawer, { open: false });
        return;
      }
      if (dom.workbench.classList.contains('detail-open')) {
        dom.workbench.classList.remove('detail-open');
        return;
      }
      if (target === dom.searchInput) {
        if (dom.searchInput.value) {
          dom.searchInput.value = '';
          state.search = '';
          runQueryAndUpdate({ resetScroll: true });
        } else {
          dom.searchInput.blur();
        }
        return;
      }
      return;
    }

    if (inEditable) return;

    if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      dom.searchInput.focus();
      dom.searchInput.select();
      return;
    }

    if (e.key === 'ArrowDown' || e.key === 'j') {
      e.preventDefault();
      const list = currentResult.items;
      const idx = list.findIndex(p => p.id === state.selectedId);
      const next = Math.min(list.length - 1, idx < 0 ? 0 : idx + 1);
      if (list[next]) selectPaper(list[next].id, { scrollIntoView: true });
      return;
    }

    if (e.key === 'ArrowUp' || e.key === 'k') {
      e.preventDefault();
      const list = currentResult.items;
      const idx = list.findIndex(p => p.id === state.selectedId);
      const prev = Math.max(0, idx < 0 ? 0 : idx - 1);
      if (list[prev]) selectPaper(list[prev].id, { scrollIntoView: true });
      return;
    }

    if (e.key === 'Enter' && state.selectedId) {
      if (window.innerWidth <= 920) {
        dom.workbench.classList.add('detail-open');
      } else {
        dom.detailScroll.focus?.();
      }
    }
  });

  // Initial render (zero extra network requests when restoredDays===1 and #thoradar-boot has 1d papers)
  applyLocale(document, getLang());
  renderHeaderMeta();
  if (restoredDays > 1) {
    switchWindow(restoredDays, { persist: false });
  } else {
    runQueryAndUpdate({ resetScroll: true });
  }

  // Fallback for static preview without injected #thoradar-boot
  if (catalog.items.length === 0 && catalog.fetcher) {
    catalog.ensureWindow(1).then(() => {
      renderHeaderMeta();
      runQueryAndUpdate({ resetScroll: true });
    }).catch(() => {});
  }
}

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp, { once: true });
  } else {
    initApp();
  }
}
