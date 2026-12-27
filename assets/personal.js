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
const pageReviews = new Map();

const getStorage = storage => storage ?? (typeof localStorage !== 'undefined' ? localStorage : null);
const record = x => x !== null && typeof x === 'object' && !Array.isArray(x);
const name = x => typeof x === 'string' && x.trim().length > 0;
const validIds = ids => Array.isArray(ids) && ids.every(x => name(x) || Number.isSafeInteger(x));

export function sanitizeIds(ids) {
  if (!Array.isArray(ids)) return [];
  const seen = new Set();
  const out = [];
  for (const x of ids) {
    let s = '';
    if (typeof x === 'string') s = x.trim();
    else if (Number.isSafeInteger(x)) s = String(x);
    if (s && !seen.has(s)) {
      seen.add(s);
      out.push(s);
    }
  }
  return out;
}

export function readStorageJson(key, storage) {
  try {
    const store = getStorage(storage);
    if (!store) return null;
    const raw = store.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch (_) {
    return null;
  }
}

export function writeStorageJson(key, value, storage) {
  try {
    const store = getStorage(storage);
    if (!store) return false;
    store.setItem(key, JSON.stringify(value));
    return true;
  } catch (_) {
    return false;
  }
}

export function writeStorageBatch(entries, storage) {
  let store;
  const snapshots = [];
  try {
    store = getStorage(storage);
    if (!store) return false;
    for (const [key] of entries) {
      snapshots.push([key, store.getItem(key)]);
    }
  } catch (_) {
    return false;
  }
  const written = [];
  let ok = true;
  for (let i = 0; i < entries.length && ok; i++) {
    const [key, raw] = entries[i];
    try {
      store.setItem(key, raw);
      written.push(i);
    } catch (_) {
      ok = false;
    }
  }
  if (!ok) {
    for (let j = written.length - 1; j >= 0; j--) {
      const [key, prev] = snapshots[written[j]];
      try {
        if (prev === null) store.removeItem(key);
        else store.setItem(key, prev);
      } catch (_) {
        // best-effort rollback
      }
    }
    return false;
  }
  return true;
}

export function loadViewState(storage) {
  const raw = readStorageJson(STORAGE_KEYS.VIEW, storage);
  return record(raw) ? raw : {};
}

export function saveViewState(patch, storage) {
  return writeStorageJson(STORAGE_KEYS.VIEW, { ...loadViewState(storage), ...patch, v: 1 }, storage);
}

export function topicValue(dirs) {
  return { version: 1, topics: dirs.map(d => ({ ...d, query: d.keys })) };
}

export function persistPreferencesBatch(patch, storage) {
  const entries = [];
  if (patch.dirs) {
    entries.push([STORAGE_KEYS.TOPICS, JSON.stringify(topicValue(patch.dirs))]);
  }
  if (patch.extJournals) {
    entries.push([STORAGE_KEYS.JOURNALS_EXT, JSON.stringify({
      v: 1,
      journals: Array.isArray(patch.extJournals.journals) ? patch.extJournals.journals : []
    })]);
  }
  if (patch.myJournals) {
    entries.push([STORAGE_KEYS.MY_JOURNALS, JSON.stringify({
      v: 1,
      picks: Array.isArray(patch.myJournals.picks) ? patch.myJournals.picks : [],
      filterOn: patch.myJournals.filterOn === true
    })]);
  }
  if (patch.view && Object.keys(patch.view).length) {
    entries.push([STORAGE_KEYS.VIEW, JSON.stringify({ ...loadViewState(storage), ...patch.view, v: 1 })]);
  }
  if (patch.lang) {
    entries.push([STORAGE_KEYS.LANG, patch.lang === 'en' ? 'en' : 'zh']);
  }
  if (!entries.length) return true;
  return writeStorageBatch(entries, storage);
}

export function buildExportPayload(journalCatalog = [], normalizeDays = d => d || 1, fallbackLang = 'zh', storage) {
  const store = getStorage(storage);
  if (!store || typeof store.getItem !== 'function') throw new Error('storage unavailable');

  const parseExistingObject = key => {
    const raw = store.getItem(key);
    if (raw === null) return null;
    const parsed = JSON.parse(raw);
    if (!record(parsed)) throw new Error(`invalid ${key}`);
    return parsed;
  };

  const rawView = parseExistingObject(STORAGE_KEYS.VIEW);
  const rawMy = parseExistingObject(STORAGE_KEYS.MY_JOURNALS);
  parseExistingObject(STORAGE_KEYS.TOPICS);
  parseExistingObject(STORAGE_KEYS.JOURNALS_EXT);
  const rawLang = store.getItem(STORAGE_KEYS.LANG);

  const view = rawView || {};
  const myJournals = rawMy && rawMy.v === 1 && Array.isArray(rawMy.picks)
    ? loadMyJournals(journalCatalog, store)
    : undefined;

  return {
    v: 3,
    lang: rawLang === 'en' ? 'en' : (rawLang === 'zh' ? 'zh' : (fallbackLang === 'en' ? 'en' : 'zh')),
    dark: view.dark === true,
    days: normalizeDays(view.days),
    read: sanitizeIds(view.read),
    favs: sanitizeIds(view.favs),
    dirs: loadPersonalDirs(store),
    myJournals,
    extJournals: loadExtJournals(store)
  };
}

export function loadPersonalDirs(storage) {
  const raw = readStorageJson(STORAGE_KEYS.TOPICS, storage);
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

export function savePersonalDirs(dirs, storage) {
  return writeStorageJson(STORAGE_KEYS.TOPICS, topicValue(dirs), storage);
}

export function hasJournalCatalog(catalog) {
  return catalog.some(j => j.pool === 'official' && name(j.abbr));
}

export function requireJournalCatalog(raw, catalog) {
  if (record(raw) && !hasJournalCatalog(catalog) &&
      ['myJournals', 'extJournals', 'selected', 'extra'].some(key => key in raw)) {
    throw new Error('catalog');
  }
}

export function parseImport(raw, catalog = [], existing = [], current = null) {
  const fail = msg => { throw new Error(msg); };
  if (!record(raw) || ('v' in raw && ![1, 2, 3].includes(raw.v))) fail('invalid');
  const result = { view: {}, skipped: [] };

  for (const field of ['read', 'favs']) {
    if (!(field in raw)) continue;
    if (!validIds(raw[field])) fail('invalid');
    result.view[field] = [...new Set(raw[field].map(x => String(x).trim()))];
  }
  if ('lang' in raw) {
    if (!['zh', 'en'].includes(raw.lang)) fail('invalid');
    result.lang = raw.lang;
  }
  if ('dark' in raw) {
    if (typeof raw.dark !== 'boolean') fail('invalid');
    result.view.dark = raw.dark;
  }
  if ('days' in raw) {
    if (!Number.isInteger(raw.days) || raw.days < 1 || raw.days > 90) fail('invalid');
    result.view.days = raw.days;
  }
  if ('dirs' in raw) {
    if (!Array.isArray(raw.dirs)) fail('invalid');
    const ids = new Set();
    result.dirs = raw.dirs.map((d, i) => {
      if (!record(d) || !name(d.name) || !name(d.keys) || !d.keys.replace(/[,，、；;\s]/g, '') ||
          ('id' in d && !name(d.id) && !Number.isSafeInteger(d.id))) fail('invalid');
      const id = String(d.id ?? 't_imp_' + i);
      if (ids.has(id)) fail('invalid');
      ids.add(id);
      return { id, name: d.name.trim().slice(0, 20), keys: d.keys.trim().slice(0, 500) };
    });
  }

  const names = xs => Array.isArray(xs) && xs.every(name);
  const versioned = x => record(x) && (!('v' in x) || x.v === 1);
  const my = raw.myJournals;
  const ext = raw.extJournals;
  if (('selected' in raw && !names(raw.selected)) || ('limit' in raw && typeof raw.limit !== 'boolean') ||
      ('extra' in raw && !names(raw.extra)) ||
      ('myJournals' in raw && (!versioned(my) || !names(my.picks) ||
        ('filterOn' in my && typeof my.filterOn !== 'boolean'))) ||
      ('extJournals' in raw && (!versioned(ext) || !Array.isArray(ext.journals)))) fail('journal');

  const aliases = new Map();
  const register = (key, title) => {
    aliases.set(normalizeText(key), key);
    aliases.set(normalizeText(title), key);
  };
  for (const j of catalog) register(j.abbr.toUpperCase(), j.title || j.abbr);

  const extras = ext?.journals ?? raw.extra?.map(title => ({ title }));
  if (extras) {
    const journals = [];
    for (const j of extras) {
      if (!record(j) || (!name(j.k) && !name(j.title)) || ('k' in j && typeof j.k !== 'string') ||
          ('title' in j && !name(j.title)) || ('nlm' in j && typeof j.nlm !== 'string')) fail('journal');
      const k = (name(j.k) ? j.k : j.title).trim().toUpperCase().slice(0, 120);
      const title = (j.title || j.k).trim().slice(0, 160);
      const match = aliases.get(normalizeText(k)) || aliases.get(normalizeText(title));
      if (match) {
        result.skipped.push(normalizeText(k) === normalizeText(title) ? title : `${title} (${k})`);
        if (!aliases.has(normalizeText(k))) aliases.set(normalizeText(k), match);
        continue;
      }
      register(k, title);
      journals.push({ k, title, nlm: (j.nlm || '').trim() });
    }
    result.extJournals = { v: 1, journals };
  }

  const selected = my?.picks ?? raw.selected;
  if (selected) {
    const local = new Map();
    for (const j of existing) {
      local.set(normalizeText(j.k), j);
      local.set(normalizeText(j.title), j);
    }
    const resolve = p => aliases.get(normalizeText(p)) || local.get(normalizeText(p))?.k;
    const lists = [my?.picks, raw.selected].filter(Array.isArray);
    const unknown = new Map();
    for (const p of lists.flat()) {
      if (!resolve(p)) unknown.set(normalizeText(p), p);
    }
    if (lists.some(list => !list.length) || unknown.size) {
      return { ...result, extJournals: undefined, skipped: [], unknown: [...unknown.values()] };
    }
    const picks = new Set();
    for (const p of selected) {
      const k = resolve(p);
      if (picks.has(k)) result.skipped.push(p);
      else picks.add(k);
    }
    if (extras) {
      for (const j of existing) {
        if (picks.has(j.k) && !aliases.has(normalizeText(j.k))) result.extJournals.journals.push(j);
      }
    }
    result.myJournals = { v: 1, picks: [...picks], filterOn: (my ? my.filterOn : raw.limit) === true };
  } else if (extras && current) {
    const oldKeys = new Set(existing.map(j => j.k));
    const removed = current.picks.filter(p => oldKeys.has(p) && !aliases.has(normalizeText(p)));
    if (removed.length) {
      result.removed = removed;
      result.myJournals = { ...current, picks: current.picks.filter(p => !removed.includes(p)) };
    }
  }

  if (!result.lang && !result.dirs && !result.myJournals && !result.extJournals && !Object.keys(result.view).length) {
    fail('invalid');
  }
  return result;
}

export function compilePersonalDirs(dirs) {
  return (Array.isArray(dirs) ? dirs : []).map((d, i) => ({
    id: d.id || `d${i}`,
    name: d.name,
    keys: d.keys,
    terms: normalizeText(d.keys).split(/[,，、；;\n]+/).map(x => x.trim()).filter(Boolean)
  }));
}

export function loadMyJournals(catalogEntries = [], storage) {
  const raw = readStorageJson(STORAGE_KEYS.MY_JOURNALS, storage);
  const officialKeys = catalogEntries.filter(j => j.pool === 'official').map(j => j.abbr.toUpperCase());
  if (!record(raw) || raw.v !== 1 || !Array.isArray(raw.picks)) {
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

export function saveMyJournals(myJournals, storage) {
  return writeStorageJson(STORAGE_KEYS.MY_JOURNALS, {
    v: 1,
    picks: Array.isArray(myJournals?.picks) ? myJournals.picks : [],
    filterOn: myJournals?.filterOn === true
  }, storage);
}

export function loadExtJournals(storage) {
  const raw = readStorageJson(STORAGE_KEYS.JOURNALS_EXT, storage);
  if (!record(raw) || raw.v !== 1 || !Array.isArray(raw.journals)) {
    return { v: 1, journals: [] };
  }
  const seen = new Set();
  const list = [];
  for (const j of raw.journals) {
    if (typeof j === 'string') {
      const label = j.trim().slice(0, 120);
      const k = label.toUpperCase();
      if (k && !seen.has(k)) {
        seen.add(k);
        list.push({ k, title: label, nlm: '' });
      }
    } else if (record(j)) {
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

export function saveExtJournals(extJournals, storage) {
  return writeStorageJson(STORAGE_KEYS.JOURNALS_EXT, {
    v: 1,
    journals: Array.isArray(extJournals?.journals) ? extJournals.journals : []
  }, storage);
}

export function loadAIConfig(storage) {
  const raw = readStorageJson(STORAGE_KEYS.AI, storage);
  const out = {
    baseUrl: String(raw?.baseUrl || '').trim().replace(/\/+$/, '').slice(0, 300),
    apiKey: String(raw?.apiKey || '').trim().slice(0, 400),
    model: String(raw?.model || '').trim().slice(0, 120),
    sessionOnly: !raw?.apiKey || raw?.sessionOnly === true
  };
  out.onDisk = Boolean(out.apiKey);
  if (out.sessionOnly) return { ...out, apiKey: '', effectiveKey: sessionApiKey };
  return { ...out, effectiveKey: out.apiKey };
}

export function saveAIConfig({ baseUrl, apiKey, model, sessionOnly = true }, storage) {
  const cleanKey = String(apiKey || '').trim().slice(0, 400);
  const clean = {
    baseUrl: String(baseUrl || '').trim().replace(/\/+$/, '').slice(0, 300),
    apiKey: sessionOnly ? '' : cleanKey,
    model: String(model || '').trim().slice(0, 120),
    sessionOnly: Boolean(sessionOnly)
  };
  if (!writeStorageJson(STORAGE_KEYS.AI, clean, storage)) return false;
  sessionApiKey = sessionOnly ? cleanKey : '';
  return { ...clean, effectiveKey: sessionOnly ? sessionApiKey : clean.apiKey };
}

export function getDeepReviewEntry(pmid, lang = 'zh') {
  const id = String(pmid || '').replace(/\D/g, '');
  if (!id) return null;
  const live = pageReviews.get(lang + ':' + id);
  if (live) return live;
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

export function validateApiBaseUrl(rawUrl) {
  const input = String(rawUrl || '').trim();
  // URL parsers can strip tabs and line breaks or encode spaces before exposing the host.
  const authority = input.match(/^[^:]+:[/\\]*([^/\\?#]*)/)?.[1] || '';
  if (/\s/.test(decodeURIComponent(authority))) throw new Error('invalid_url');
  const url = new URL(input);
  const isLocal = url.protocol === 'http:' && (url.hostname === 'localhost' || url.hostname === '127.0.0.1');
  if ((url.protocol !== 'https:' && !isLocal) || url.username || url.password || url.search || url.hash) {
    throw new Error('invalid_url');
  }
  return url;
}

export function acceptConnection(request, latest) {
  return request === latest;
}

export function sameConnection(a, b) {
  const base = x => String(x.baseUrl || '').trim().replace(/\/+$/, '');
  return base(a) === base(b) && a.model === b.model && a.apiKey === b.apiKey;
}

class ModelError extends Error {
  constructor(key, vars = null) {
    super(key);
    this.key = key;
    this.vars = vars;
  }
}

export function modelMessage(error, lang) {
  return t(error instanceof ModelError ? error.key : 'prefs.apiNetErr', error?.vars, lang);
}

async function requestJson(url, init, timeout) {
  const signal = globalThis.AbortSignal?.timeout?.(timeout);
  let response, body;
  try {
    response = await fetch(url, { ...init, signal });
    if (response.ok) body = await response.text();
  } catch {
    throw new ModelError('prefs.apiNetErr');
  }
  if (!response.ok) {
    if ([401, 403].includes(response.status)) throw new ModelError('prefs.apiAuthReq');
    throw new ModelError('prefs.apiServerErr', { status: response.status });
  }
  if (!body.trim()) throw new ModelError('prefs.apiEmpty');
  try {
    return JSON.parse(body);
  } catch {
    throw new ModelError('prefs.apiBadShape');
  }
}

export async function testAIConnection({ baseUrl, apiKey = '', model = '' }) {
  let url;
  try {
    url = validateApiBaseUrl(baseUrl);
  } catch {
    throw new ModelError('prefs.apiUrlInvalid');
  }
  url.pathname = `${url.pathname.replace(/\/+$/, '')}/models`;
  const headers = {};
  if (apiKey && String(apiKey).trim()) headers.Authorization = `Bearer ${String(apiKey).trim()}`;
  const obj = await requestJson(url, {
    method: 'GET', headers, credentials: 'omit', referrerPolicy: 'no-referrer'
  }, 6500);
  const list = obj?.data ?? obj?.models;
  if (!Array.isArray(list) || !list.every(m => name(m?.id) || name(m?.name))) throw new ModelError('prefs.apiBadShape');
  if (!list.length) throw new ModelError('prefs.apiEmpty');
  const wanted = String(model || '').trim();
  return wanted && !list.some(m => (m.id || m.name) === wanted) ? 'prefs.apiModelMissing' : 'prefs.apiOk';
}

export async function runDeepReview(paper, detail, lang = 'zh', { force = false } = {}) {
  const pmid = String(paper?.pmid || paper?.id || '').replace(/\D/g, '');
  if (!pmid) throw new ModelError('prefs.apiBadShape');
  const cached = !force && getDeepReviewEntry(pmid, lang);
  if (cached) return { ...cached, cached: true };

  const cfg = loadAIConfig();
  if (!cfg.baseUrl || !cfg.effectiveKey || !cfg.model) throw new ModelError('prefs.apiMissing');
  let url;
  try {
    url = validateApiBaseUrl(cfg.baseUrl);
  } catch {
    throw new ModelError('prefs.apiUrlInvalid');
  }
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

  const data = await requestJson(endpoint, { method: 'POST', headers, body: JSON.stringify(payload) }, 60000);
  let text;
  if (Array.isArray(data?.content)) {
    if (!data.content.every(c => typeof c?.text === 'string')) throw new ModelError('prefs.apiBadShape');
    text = data.content.map(c => c.text).join('\n');
  } else {
    if (Array.isArray(data?.choices) && !data.choices.length) throw new ModelError('prefs.apiEmpty');
    text = data?.choices?.[0]?.message?.content;
  }
  if (typeof text !== 'string') throw new ModelError('prefs.apiBadShape');
  if (!text.trim()) throw new ModelError('prefs.apiEmpty');

  const key = lang === 'en' ? `${STORAGE_KEYS.DEEP_REVIEW}.en` : STORAGE_KEYS.DEEP_REVIEW;
  const store = readStorageJson(key) || { v: 1, items: {} };
  if (!record(store.items)) store.items = {};
  store.v = 1;
  const entry = { text, model: cfg.model, at: Date.now() };
  const marker = t('detail.truncated', null, lang);
  const excerpt = text.length > 3000 ? text.slice(0, 3000 - marker.length).replace(/[\uD800-\uDBFF]$/, '') + marker : text;
  store.items[pmid] = { ...entry, text: excerpt };
  pageReviews.set(lang + ':' + pmid, entry);
  return { ...entry, cached: writeStorageJson(key, store) };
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
    <input type="checkbox" data-journal="${esc(r.key)}" ${r.custom ? `aria-label="${esc(r.name)}"` : ''} ${picked.has(r.key) ? 'checked' : ''}>
    <span>${esc(r.name)}${r.abbr && r.abbr !== r.name ? `<small>${esc(r.abbr)}${r.nlm ? ` · NLM ${esc(r.nlm)}` : ''}</small>` : ''}</span>
    ${r.tier ? `<b class="tier ${esc(r.tier)}">${esc(r.tier)}</b>` : ''}
    ${r.custom ? `<button type="button" class="icon" data-act="remove-custom-journal" data-key="${esc(r.key)}" title="${esc(t('prefs.delete', null, lang))}" aria-label="${esc(t('prefs.delete', null, lang))} ${esc(r.name)}">${icon('close')}</button>` : ''}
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
          <button type="button" class="label" data-favorite="${esc(id)}"><div class="red mono">PMID ${esc(id)}</div><span>${esc(t('prefs.openSaved', null, lang))}</span></button>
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
            <p class="note">${esc(t('prefs.apiStorageWarning', null, lang))}</p>
            <p id="api-on-disk" class="note" ${ai.onDisk ? '' : 'hidden'}>${esc(t('prefs.apiOnDisk', null, lang))}</p>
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
