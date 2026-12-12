import { t } from './i18n.js';
import { normalizeText } from './catalog.js';
import { inkStyle } from './radar.js';
import { esc, icon, iconBtn, renderStarButton, renderSwitcher, renderWarningCard, displayTitle } from './reader.js';

export const STORAGE_KEYS = {
  LANG: 'thoradar.lang.v1',
  VIEW: 'thoradar.view.v1',
  COLLECTIONS: 'thoradar.collections.v1',
  MY_JOURNALS: 'thoradar.myjournals.v1',
  JOURNALS_EXT: 'thoradar.journals.ext.v1',
  SECTORS_V1: 'thoradar.sectors.v1',
  SECTORS_V2: 'thoradar.sectors.v2',
  SECTOR_CLS: 'thoradar.sectorcls.v1',
  TOPICS: 'thoradar.topics.v1',
  TOPIC_RUNS: 'thoradar.topicruns.v1',
  AI: 'thoradar.ai.v1',
  DEEP_REVIEW: 'thoradar.deepreview.v1',
  POOL_CACHE: 'thoradar.poolcache.v1',
  POOL_VIEW: 'thoradar.poolview.v1'
};

const DEFAULT_DIRS = [
  { id: 't_egfr', name: 'EGFR', keys: 'EGFR, 表皮生长因子受体' },
  { id: 't_io', name: '免疫治疗', keys: '免疫治疗, immunotherapy, PD-1, PD-L1' },
  { id: 't_screen', name: '肺癌筛查', keys: '筛查, screening, LDCT' }
];

let sessionApiKey = '';

export function readStorageJson(key) {
  try {
    if (typeof localStorage === 'undefined') return null;
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch (_) {
    return null;
  }
}

export function writeStorageJson(key, value) {
  try {
    if (typeof localStorage === 'undefined') return false;
    localStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch (_) {
    return false;
  }
}

export function loadPersonalDirs() {
  const raw = readStorageJson(STORAGE_KEYS.TOPICS);
  if (raw && raw.version === 1 && Array.isArray(raw.topics)) {
    return raw.topics
      .filter(tp => tp && typeof tp === 'object')
      .map((tp, idx) => ({
        id: String(tp.id || `t_${idx}`),
        name: String(tp.name || '').trim().slice(0, 20),
        keys: String(tp.keys ?? tp.query ?? '').trim().slice(0, 500)
      }))
      .filter(tp => tp.name && tp.keys);
  }
  return DEFAULT_DIRS.map(d => ({ ...d }));
}

export function savePersonalDirs(dirs) {
  const clean = (Array.isArray(dirs) ? dirs : []).map((d, i) => ({
    id: String(d.id || `t_${Date.now().toString(36)}_${i}`),
    name: String(d.name || '').trim().slice(0, 20),
    keys: String(d.keys || '').trim().slice(0, 500),
    query: String(d.keys || '').trim().slice(0, 500)
  })).filter(d => d.name && d.keys);
  return writeStorageJson(STORAGE_KEYS.TOPICS, { version: 1, topics: clean });
}

export function compilePersonalDirs(dirs) {
  return (Array.isArray(dirs) ? dirs : []).map((d, i) => ({
    id: d.id || `d${i}`,
    name: d.name,
    keys: d.keys,
    terms: normalizeText(d.keys).split(/[,，、；;\n]+/).map(x => x.trim()).filter(Boolean)
  }));
}

export function loadMyJournals(catalogEntries = []) {
  const raw = readStorageJson(STORAGE_KEYS.MY_JOURNALS);
  const officialKeys = catalogEntries.filter(j => j.pool === 'official').map(j => j.abbr.toUpperCase());
  if (!raw || typeof raw !== 'object' || raw.v !== 1 || !Array.isArray(raw.picks)) {
    return { v: 1, picks: officialKeys, filterOn: false };
  }
  const seen = new Set();
  const picks = [];
  for (const p of raw.picks) {
    const k = String(p || '').trim().toUpperCase();
    if (k && !seen.has(k)) {
      seen.add(k);
      picks.push(k);
    }
  }
  return { v: 1, picks, filterOn: raw.filterOn === true };
}

export function saveMyJournals(state) {
  return writeStorageJson(STORAGE_KEYS.MY_JOURNALS, {
    v: 1,
    picks: Array.from(new Set((state.picks || []).map(x => String(x || '').trim().toUpperCase()).filter(Boolean))),
    filterOn: Boolean(state.filterOn)
  });
}

export function loadExtJournals() {
  const raw = readStorageJson(STORAGE_KEYS.JOURNALS_EXT);
  if (!raw || raw.v !== 1 || !Array.isArray(raw.journals)) {
    return { v: 1, journals: [] };
  }
  const seen = new Set();
  const list = [];
  for (const j of raw.journals) {
    if (typeof j === 'string') {
      const name = j.trim().slice(0, 120);
      const k = name.toUpperCase();
      if (k && !seen.has(k)) {
        seen.add(k);
        list.push({ k, title: name, nlm: '' });
      }
    } else if (j && typeof j === 'object') {
      const k = String(j.k || j.title || '').trim().toUpperCase().slice(0, 120);
      const title = String(j.title || j.k || '').trim().slice(0, 160);
      if (k && !seen.has(k)) {
        seen.add(k);
        list.push({ k, title, nlm: String(j.nlm || '').trim() });
      }
    }
  }
  return { v: 1, journals: list };
}

export function saveExtJournals(journals) {
  return writeStorageJson(STORAGE_KEYS.JOURNALS_EXT, {
    v: 1,
    journals: (Array.isArray(journals) ? journals : []).map(j => ({
      k: String(j.k || j.title || '').trim().toUpperCase().slice(0, 120),
      title: String(j.title || j.k || '').trim().slice(0, 160),
      nlm: String(j.nlm || '').trim()
    })).filter(j => j.k)
  });
}

export function loadAIConfig() {
  const raw = readStorageJson(STORAGE_KEYS.AI);
  const out = {
    baseUrl: String(raw?.baseUrl || '').trim().replace(/\/+$/, '').slice(0, 300),
    apiKey: String(raw?.apiKey || '').trim().slice(0, 400),
    model: String(raw?.model || '').trim().slice(0, 120),
    sessionOnly: raw?.sessionOnly === true
  };
  if (out.sessionOnly) {
    if (out.apiKey) {
      out.apiKey = '';
      writeStorageJson(STORAGE_KEYS.AI, out);
    }
    return { ...out, effectiveKey: sessionApiKey };
  }
  return { ...out, effectiveKey: out.apiKey };
}

export function saveAIConfig({ baseUrl, apiKey, model, sessionOnly }) {
  const cleanKey = String(apiKey || '').trim().slice(0, 400);
  const clean = {
    baseUrl: String(baseUrl || '').trim().replace(/\/+$/, '').slice(0, 300),
    apiKey: sessionOnly ? '' : cleanKey,
    model: String(model || '').trim().slice(0, 120),
    sessionOnly: Boolean(sessionOnly)
  };
  sessionApiKey = sessionOnly ? cleanKey : '';
  writeStorageJson(STORAGE_KEYS.AI, clean);
  return { ...clean, effectiveKey: sessionOnly ? sessionApiKey : clean.apiKey };
}

export function getDeepReviewEntry(pmid, lang = 'zh') {
  const id = String(pmid || '').replace(/\D/g, '');
  if (!id) return null;
  const key = lang === 'en' ? `${STORAGE_KEYS.DEEP_REVIEW}.en` : STORAGE_KEYS.DEEP_REVIEW;
  const raw = readStorageJson(key);
  const hit = raw?.v === 1 && raw?.items?.[id];
  return hit && typeof hit.text === 'string' && hit.text
    ? { text: hit.text, model: String(hit.model || ''), at: Number(hit.at || 0) }
    : null;
}

export function getDeepReviewCached(pmid, lang = 'zh') {
  return getDeepReviewEntry(pmid, lang)?.text || '';
}

function validateApiBaseUrl(rawUrl) {
  const url = new URL(String(rawUrl || '').trim());
  const isLocal = url.protocol === 'http:' && (url.hostname === 'localhost' || url.hostname === '127.0.0.1');
  if ((url.protocol !== 'https:' && !isLocal) || url.username || url.password || url.search || url.hash) {
    throw new Error('invalid_url');
  }
  return url;
}

export async function testAIConnection({ baseUrl, apiKey = '', model = '', lang = 'zh' }) {
  let url;
  try {
    url = validateApiBaseUrl(baseUrl);
  } catch (_) {
    return { ok: false, message: t('prefs.apiUrlInvalid', null, lang) };
  }
  url.pathname = `${url.pathname.replace(/\/+$/, '')}/models`;
  const headers = {};
  if (apiKey && String(apiKey).trim()) {
    headers.Authorization = `Bearer ${String(apiKey).trim()}`;
  }
  try {
    const r = await fetch(url, {
      method: 'GET',
      headers,
      credentials: 'omit',
      referrerPolicy: 'no-referrer',
      signal: typeof AbortSignal !== 'undefined' && AbortSignal.timeout ? AbortSignal.timeout(6500) : undefined
    });
    if (!r.ok) {
      if (r.status === 401 || r.status === 403) {
        return { ok: false, message: t('prefs.apiAuthReq', null, lang) };
      }
      if (r.status >= 500) {
        return { ok: false, message: t('prefs.apiServerErr', { status: r.status }, lang) };
      }
      return { ok: false, message: `HTTP ${r.status}` };
    }
    const obj = await r.json();
    const list = Array.isArray(obj?.data) ? obj.data : (Array.isArray(obj?.models) ? obj.models : null);
    if (!list) {
      return { ok: false, message: t('prefs.apiBadShape', null, lang) };
    }
    const wanted = String(model || '').trim();
    if (wanted && !list.some(m => (m.id || m.name) === wanted)) {
      return { ok: true, message: t('prefs.apiModelMissing', null, lang) };
    }
    return { ok: true, message: t('prefs.apiOk', null, lang) };
  } catch (_) {
    return { ok: false, message: t('prefs.apiNetErr', null, lang) };
  }
}

export async function runDeepReview(paper, detail, lang = 'zh', { force = false } = {}) {
  const pmid = String(paper?.pmid || paper?.id || '').replace(/\D/g, '');
  if (!pmid) throw new Error('Missing PMID');
  const cached = !force ? getDeepReviewCached(pmid, lang) : '';
  if (cached) return cached;

  const cfg = loadAIConfig();
  if (!cfg.baseUrl || !cfg.effectiveKey || !cfg.model) {
    throw new Error(t('prefs.apiMissing', null, lang));
  }
  const url = validateApiBaseUrl(cfg.baseUrl);
  const system = lang === 'en'
    ? 'Write a concise English clinical deep review using only the supplied title and abstract with four headings: [Question], [Design], [Main findings], [Conclusion].'
    : '仅根据提供的标题和摘要撰写中文临床深度解读，分【研究问题】【设计】【主要发现】【结论】四段，每段一至两句，不虚构未提及数据。';

  const userContent = JSON.stringify({
    pmid,
    title: paper.title_en || paper.title_zh || '',
    abstract: detail?.abstract_en || detail?.abstract_zh || ''
  });

  const isAnthropic = /anthropic\.com$/i.test(url.hostname);
  const endpoint = isAnthropic
    ? `${url.origin}${url.pathname.replace(/\/+$/, '')}/v1/messages`
    : `${url.origin}${url.pathname.replace(/\/+$/, '')}/chat/completions`;

  const headers = isAnthropic
    ? {
        'Content-Type': 'application/json',
        'x-api-key': cfg.effectiveKey,
        'anthropic-version': '2023-06-01'
      }
    : {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${cfg.effectiveKey}`
      };

  const payload = isAnthropic
    ? {
        model: cfg.model,
        max_tokens: 1200,
        system,
        messages: [{ role: 'user', content: userContent }]
      }
    : {
        model: cfg.model,
        max_tokens: 1200,
        messages: [
          { role: 'system', content: system },
          { role: 'user', content: userContent }
        ]
      };

  const resp = await fetch(endpoint, { method: 'POST', headers, body: JSON.stringify(payload) });
  if (!resp.ok) {
    if (resp.status >= 500) throw new Error(t('prefs.apiServerErr', { status: resp.status }, lang));
    throw new Error(`HTTP ${resp.status}`);
  }
  const data = await resp.json();
  const text = Array.isArray(data?.content)
    ? data.content.map(c => c?.text || '').join('\n').trim()
    : (data?.choices?.[0]?.message?.content || '').trim();
  if (!text) throw new Error('Empty AI response');

  const key = lang === 'en' ? `${STORAGE_KEYS.DEEP_REVIEW}.en` : STORAGE_KEYS.DEEP_REVIEW;
  const store = readStorageJson(key) || { v: 1, items: {} };
  if (!store.items || typeof store.items !== 'object') store.items = {};
  store.v = 1;
  store.items[pmid] = { text: text.slice(0, 3000), model: cfg.model, at: Date.now() };
  writeStorageJson(key, store);
  return text;
}

export function buildJournalSummary(journalCatalog, myJournals, extJournals, lang = 'zh') {
  const picked = new Set((myJournals?.picks || []).map(k => k.toUpperCase()));
  const corePool = journalCatalog.filter(j => j.pool === 'official');
  const extPool = journalCatalog.filter(j => j.pool === 'extension');
  const coreSel = corePool.filter(j => picked.has(j.abbr.toUpperCase())).length;
  const extSel = extPool.filter(j => picked.has(j.abbr.toUpperCase())).length;
  const customSel = (extJournals?.journals || []).filter(j => picked.has(j.k.toUpperCase())).length;
  return t('prefs.journalSummary', {
    core: coreSel,
    coreTotal: corePool.length,
    ext: extSel,
    extTotal: extPool.length,
    custom: customSel
  }, lang);
}

export function renderJournalGrid({ journalCatalog, myJournals, extJournals, jtab = 0, query = '', lang = 'zh' }) {
  const picked = new Set((myJournals?.picks || []).map(k => k.toUpperCase()));
  const q = normalizeText(query);
  let rows = [];
  if (jtab === 0) {
    rows = journalCatalog.filter(j => j.pool === 'official').map(j => ({
      key: j.abbr.toUpperCase(),
      name: j.title || j.abbr,
      abbr: j.abbr,
      tier: j.tier || '',
      nlm: j.nlm_id || '',
      custom: false
    }));
  } else if (jtab === 1) {
    rows = journalCatalog.filter(j => j.pool === 'extension').map(j => ({
      key: j.abbr.toUpperCase(),
      name: j.title || j.abbr,
      abbr: j.abbr,
      tier: j.tier || '',
      nlm: j.nlm_id || '',
      custom: false
    }));
  } else {
    rows = (extJournals?.journals || []).map(j => ({
      key: j.k.toUpperCase(),
      name: j.title || j.k,
      abbr: j.k,
      tier: '',
      nlm: j.nlm || '',
      custom: true
    }));
  }

  const filtered = q
    ? rows.filter(r => normalizeText(`${r.abbr} ${r.name} ${r.nlm}`).includes(q))
    : rows;

  if (!filtered.length) {
    return `<p>${esc(t('prefs.noMatchedJournals', null, lang))}</p>`;
  }

  return filtered.map(r => `<label>
    <input type="checkbox" data-journal="${esc(r.key)}" ${picked.has(r.key) ? 'checked' : ''}>
    <span>${esc(r.name)}${r.abbr && r.abbr !== r.name ? `<small>${esc(r.abbr)}${r.nlm ? ` · NLM ${esc(r.nlm)}` : ''}</small>` : ''}</span>
    ${r.tier ? `<b class="tier ${esc(r.tier)}">${esc(r.tier)}</b>` : ''}
    ${r.custom ? `<button type="button" class="icon" data-act="remove-custom-journal" data-key="${esc(r.key)}" title="${esc(t('prefs.delete', null, lang))}" aria-label="${esc(t('prefs.delete', null, lang))}">${icon('close')}</button>` : ''}
  </label>`).join('');
}

export function renderPreferencesView({
  tab = 0,
  jtab = 0,
  editIndex = -1,
  days = 1,
  lang = 'zh',
  dirs = [],
  dirMatchCounts = {},
  journalCatalog = [],
  myJournals = { picks: [], filterOn: false },
  extJournals = { journals: [] },
  favIds = [],
  catalog = null,
  aiConfig = null,
  aiStatus = ''
}) {
  const ai = aiConfig || loadAIConfig();
  let paneHtml = '';

  if (tab === 0) {
    const editing = dirs[editIndex] || null;
    paneHtml = `<div class="personal-grid">
      <section class="panel prefs-pane">
        <div class="intro spaced">
          <div>
            <h2>${esc(t('prefs.dirsTitle', null, lang))}</h2>
            <p>${esc(t('prefs.dirsDesc', null, lang))}</p>
          </div>
          <button type="button" class="btn" data-act="my-radar">${esc(t('prefs.myRadar', null, lang))} →</button>
        </div>
        ${dirs.map((d, i) => `<div class="pref-row">
          <i class="swatch" style="${inkStyle(i)}"></i>
          <button type="button" class="label" data-topic="${i}">
            <b>${esc(d.name)}</b>
            <span>${esc(d.keys)}</span>
          </button>
          <span class="num">${dirMatchCounts[d.id] ?? 0}</span>
          ${iconBtn('edit', 'edit-dir', t('prefs.edit', null, lang), `data-index="${i}"`)}
          ${iconBtn('close', 'delete-dir', t('prefs.delete', null, lang), `data-index="${i}"`)}
        </div>`).join('')}
        <p class="note">${esc(t('prefs.dirsNote', { days }, lang))}</p>
      </section>
      <section class="panel prefs-pane">
        <div class="form-title spaced">
          <h3>${esc(editing ? t('prefs.editDir', null, lang) : t('prefs.newDir', null, lang))}</h3>
          ${editing ? `<button type="button" class="link" data-act="new-dir">${esc(t('prefs.cancelEdit', null, lang))}</button>` : ''}
        </div>
        <form id="topic-form">
          <label>${esc(t('prefs.dirName', null, lang))}
            <input name="name" class="field" required maxlength="20" value="${esc(editing?.name || '')}" placeholder="${esc(t('prefs.dirNamePh', null, lang))}">
          </label>
          <label>${esc(t('prefs.dirKeys', null, lang))}
            <input name="keys" class="field" required maxlength="300" value="${esc(editing?.keys || '')}" placeholder="${esc(t('prefs.dirKeysPh', null, lang))}">
          </label>
          <p>${esc(t('prefs.dirHint', null, lang))}</p>
          <button type="submit" class="btn accent">${esc(editing ? t('prefs.saveDir', null, lang) : t('prefs.createDir', null, lang))} →</button>
        </form>
      </section>
    </div>`;
  } else if (tab === 1) {
    const coreCount = journalCatalog.filter(j => j.pool === 'official').length;
    const extCount = journalCatalog.filter(j => j.pool === 'extension').length;
    const customCount = (extJournals?.journals || []).length;
    const summaryText = buildJournalSummary(journalCatalog, myJournals, extJournals, lang);

    const poolControls = jtab === 2
      ? `<form class="add-journal" id="add-journal">
          <input class="field" placeholder="${esc(t('prefs.addJournalPh', null, lang))}" name="journal" maxlength="120" required>
          <button type="submit" class="btn accent">${icon('add')}${esc(t('prefs.addJournalBtn', null, lang))}</button>
        </form>`
      : (jtab === 0
        ? `<div class="row"><button type="button" class="link" data-act="select-core">${esc(t('prefs.selectCore', null, lang))}</button> · <button type="button" class="link" data-act="clear-core">${esc(t('prefs.clearCore', null, lang))}</button></div>`
        : `<div class="row"><button type="button" class="link" data-act="select-ext">${esc(t('prefs.selectExt', null, lang))}</button> · <button type="button" class="link" data-act="clear-ext">${esc(t('prefs.clearExt', null, lang))}</button></div>`);

    paneHtml = `<section class="panel prefs-pane">
      <div class="intro spaced">
        <div>
          <h2>${esc(t('prefs.journalsTitle', null, lang))}</h2>
          <p>${esc(t('prefs.journalsDesc', null, lang))}</p>
        </div>
        <button type="button" class="btn" data-act="my-radar">${esc(t('prefs.myRadar', null, lang))} →</button>
      </div>
      <div class="spaced">
        <label class="inline-check"><input id="restrict" type="checkbox" ${myJournals.filterOn ? 'checked' : ''}> <span>${esc(t('prefs.restrictLabel', null, lang))}</span></label>
        <strong class="red mono" id="journal-count">${esc(summaryText)}</strong>
      </div>
      <div class="note">${esc(t('prefs.journalNotice', { coreTotal: coreCount, extTotal: extCount }, lang))}</div>
      <div class="tools-row spaced">
        ${renderSwitcher([
          t('prefs.poolCoreTab', { n: coreCount }, lang),
          t('prefs.poolExtTab', { n: extCount }, lang),
          t('prefs.poolCustomTab', { n: customCount }, lang)
        ], jtab, 'jtab')}
        <input id="journal-query" class="field" type="search" placeholder="${esc(t('prefs.journalSearchPh', null, lang))}">
      </div>
      ${poolControls}
      <div class="journals">${renderJournalGrid({ journalCatalog, myJournals, extJournals, jtab, lang })}</div>
    </section>`;
  } else {
    const savedRows = favIds.slice().reverse().map(id => {
      const rec = catalog?.byId?.get(String(id))?.raw;
      if (!rec) {
        return `<div class="pref-row">
          <div class="label"><div class="red mono">PMID ${esc(id)}</div><span>${esc(t('prefs.savedDesc', null, lang))}</span></div>
          ${renderStarButton({ id }, true, lang)}
        </div>`;
      }
      return `<div class="pref-row">
        <button type="button" class="label" data-favorite="${esc(rec.id)}">
          <div class="red">${esc(rec.journal_abbr)} · <time class="mono">${esc(rec.briefing_date)}</time></div>
          <b>${esc(displayTitle(rec, lang))}</b>
          ${rec.paused === true ? renderWarningCard(rec, catalog?.getCachedDetail(rec.id), lang) : ''}
        </button>
        ${renderStarButton(rec, true, lang)}
      </div>`;
    }).join('');

    paneHtml = `<div class="personal-grid">
      <section class="panel prefs-pane">
        <h2>${esc(t('prefs.savedTitle', null, lang))} · <span class="mono">${favIds.length}</span></h2>
        <div class="intro"><p>${esc(t('prefs.savedDesc', null, lang))}</p></div>
        ${savedRows || `<div class="empty">${esc(t('prefs.savedEmpty', null, lang))}</div>`}
      </section>
      <div>
        <section class="panel prefs-pane">
          <h3>${esc(t('prefs.configTitle', null, lang))}</h3>
          <p class="note">${esc(t('prefs.configNote', null, lang))}</p>
          <div class="row">
            <button type="button" class="btn" data-act="export">${esc(t('prefs.export', null, lang))}</button>
            <button type="button" class="btn" data-act="import">${esc(t('prefs.import', null, lang))}</button>
          </div>
        </section>
        <section class="panel prefs-pane">
          <div class="form-title">
            <h3>${esc(t('prefs.apiTitle', null, lang))}</h3>
            <p>${esc(t('prefs.apiDesc', null, lang))}</p>
          </div>
          <form id="api-form" autocomplete="off">
            <label>${esc(t('prefs.apiBase', null, lang))}
              <input class="field" required type="url" name="url" value="${esc(ai.baseUrl)}" placeholder="https://api.openai.com/v1">
            </label>
            <label>${esc(t('prefs.apiKey', null, lang))}
              <input class="field" type="password" name="apiKey" value="${esc(ai.effectiveKey)}" autocomplete="off" placeholder="${esc(t('prefs.apiKeyPh', null, lang))}">
            </label>
            <label>${esc(t('prefs.apiModel', null, lang))}
              <input class="field" name="model" maxlength="100" value="${esc(ai.model)}" placeholder="${esc(t('prefs.apiModelPh', null, lang))}">
            </label>
            <label class="inline-check">
              <input type="checkbox" name="sessionOnly" ${ai.sessionOnly ? 'checked' : ''}>
              <span>${esc(t('prefs.apiSession', null, lang))}</span>
            </label>
            <div class="row">
              <button type="submit" class="btn accent">${esc(t('prefs.apiSave', null, lang))}</button>
              <button type="button" class="btn" data-act="test-api">${esc(t('prefs.apiTest', null, lang))}</button>
            </div>
            <p id="api-status" role="status">${esc(aiStatus)}</p>
          </form>
        </section>
      </div>
    </div>`;
  }

  return `<div class="preferences">
    <div class="prefs-tabs">
      ${renderSwitcher([
        t('prefs.tabDirs', null, lang),
        t('prefs.tabJournals', null, lang),
        t('prefs.tabSettings', null, lang)
      ], tab, 'tab')}
    </div>
    <div class="prefs-scroll">
      <div class="prefs">
        ${paneHtml}
        <footer class="fsig">trackeep · thoradar</footer>
      </div>
    </div>
  </div>`;
}
