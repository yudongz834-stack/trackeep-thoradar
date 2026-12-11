import { t } from './i18n.js';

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

let sessionApiKey = '';

function esc(v) {
  return String(v ?? '').replace(/[&<>'"]/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
  }[c]));
}

function readJson(key) {
  try {
    if (typeof localStorage === 'undefined') return null;
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch (_) {
    return null;
  }
}

function writeJson(key, value) {
  try {
    if (typeof localStorage === 'undefined') return false;
    localStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch (_) {
    return false;
  }
}

export function loadMyJournals(journalIds = {}) {
  const raw = readJson(STORAGE_KEYS.MY_JOURNALS);
  const out = { v: 1, picks: [], filterOn: false };
  if (!raw || typeof raw !== 'object' || raw.v !== 1) return out;
  const seen = new Set();
  const hasRegistry = journalIds && Object.keys(journalIds).length > 0;
  for (const v of (Array.isArray(raw.picks) ? raw.picks : [])) {
    const k = String(v || '').trim().toUpperCase();
    if (!k || seen.has(k)) continue;
    if (hasRegistry && !Object.prototype.hasOwnProperty.call(journalIds, k)) continue;
    seen.add(k);
    out.picks.push(k);
  }
  out.filterOn = raw.filterOn === true && out.picks.length > 0;
  return out;
}

export function loadCollections() {
  const raw = readJson(STORAGE_KEYS.COLLECTIONS);
  const out = { version: 1, collections: [], active: null };
  if (!raw || raw.version !== 1 || !Array.isArray(raw.collections)) return out;
  const seen = new Set();
  for (const c of raw.collections) {
    if (!c || typeof c !== 'object') continue;
    const id = typeof c.id === 'string' && /^c_[\w-]{1,64}$/.test(c.id) ? c.id : '';
    if (!id || seen.has(id)) continue;
    seen.add(id);
    const name = String(c.name || '').trim().slice(0, 60) || 'Untitled';
    const journals = Array.isArray(c.journals)
      ? c.journals.map(e => ({
          k: String(e?.k || '').toUpperCase().slice(0, 120),
          nlm: e?.nlm != null ? String(e.nlm).slice(0, 32) : null
        })).filter(e => e.k || e.nlm)
      : [];
    out.collections.push({ id, name, journals });
  }
  if (typeof raw.active === 'string' && out.collections.some(c => c.id === raw.active)) {
    out.active = raw.active;
  }
  return out;
}

export function loadExtJournals() {
  const raw = readJson(STORAGE_KEYS.JOURNALS_EXT);
  const out = { v: 1, journals: [] };
  if (!raw || raw.v !== 1 || !Array.isArray(raw.journals)) return out;
  for (const j of raw.journals) {
    if (!j || typeof j !== 'object') continue;
    const k = String(j.k || '').trim().toUpperCase().slice(0, 120);
    const nlm = String(j.nlm || '').trim();
    if (!k || !nlm) continue;
    out.journals.push({
      k, nlm,
      title: String(j.title || '').slice(0, 300),
      isoabbr: String(j.isoabbr || '').slice(0, 160),
      issn: String(j.issn || '').slice(0, 16),
      addedAt: Number(j.addedAt) || 0
    });
  }
  return out;
}

export function loadSectors() {
  let raw = readJson(STORAGE_KEYS.SECTORS_V2);
  let locked = false;
  if (raw && typeof raw === 'object' && Number(raw.version) > 2) {
    locked = true;
    return { version: 2, schemes: [], active: null, locked };
  }
  if (!raw || typeof raw !== 'object' || (raw.version !== 1 && raw.version !== 2)) {
    const v1 = readJson(STORAGE_KEYS.SECTORS_V1);
    raw = v1 && typeof v1 === 'object' ? v1 : { version: 2, schemes: [], active: null };
  }
  const out = { version: 2, schemes: [], active: null, locked };
  const list = Array.isArray(raw.schemes) ? raw.schemes : [];
  const seen = new Set();
  for (const s of list) {
    if (!s || typeof s !== 'object') continue;
    const id = typeof s.id === 'string' && /^s_[\w-]{1,64}$/.test(s.id) ? s.id : '';
    if (!id || seen.has(id)) continue;
    seen.add(id);
    out.schemes.push({
      id,
      name: String(s.name || '').trim().slice(0, 60) || 'Scheme',
      mode: s.mode === 'topic' ? 'topic' : 'journal',
      sectors: Array.isArray(s.sectors) ? s.sectors.slice(0, 10) : [],
      order: Array.isArray(s.order) ? s.order : []
    });
  }
  if (typeof raw.active === 'string' && out.schemes.some(s => s.id === raw.active)) {
    out.active = raw.active;
  }
  return out;
}

export function loadTopics() {
  const raw = readJson(STORAGE_KEYS.TOPICS);
  const out = { version: 1, topics: [] };
  if (!raw || raw.version !== 1 || !Array.isArray(raw.topics)) return out;
  for (const tp of raw.topics) {
    if (!tp || typeof tp !== 'object') continue;
    const id = typeof tp.id === 'string' && /^t_[\w-]{1,64}$/.test(tp.id) ? tp.id : '';
    const query = String(tp.query || '').trim().slice(0, 2000);
    if (!id || !query) continue;
    out.topics.push({
      id,
      name: String(tp.name || '').trim().slice(0, 60) || 'Topic',
      query,
      days: Number(tp.days) || 7,
      cap: Number(tp.cap) || 20,
      createdAt: Number(tp.createdAt) || Date.now(),
      lastRun: tp.lastRun || null
    });
  }
  return out;
}

export function loadAIConfig() {
  const raw = readJson(STORAGE_KEYS.AI);
  const out = {
    baseUrl: String(raw?.baseUrl || '').trim().replace(/\/+$/, '').slice(0, 300),
    apiKey: String(raw?.apiKey || '').trim().slice(0, 400),
    model: String(raw?.model || '').trim().slice(0, 120),
    sessionOnly: raw?.sessionOnly === true
  };
  if (out.sessionOnly) {
    if (out.apiKey) {
      out.apiKey = '';
      writeJson(STORAGE_KEYS.AI, out);
    }
    return { ...out, effectiveKey: sessionApiKey };
  }
  return { ...out, effectiveKey: out.apiKey };
}

export function saveAIConfig({ baseUrl, apiKey, model, sessionOnly }) {
  const clean = {
    baseUrl: String(baseUrl || '').trim().replace(/\/+$/, '').slice(0, 300),
    apiKey: sessionOnly ? '' : String(apiKey || '').trim().slice(0, 400),
    model: String(model || '').trim().slice(0, 120),
    sessionOnly: Boolean(sessionOnly)
  };
  sessionApiKey = sessionOnly ? String(apiKey || '').trim().slice(0, 400) : '';
  writeJson(STORAGE_KEYS.AI, clean);
  return { ...clean, effectiveKey: sessionOnly ? sessionApiKey : clean.apiKey };
}

export function getDeepReviewCached(pmid, lang = 'zh') {
  const key = lang === 'en' ? `${STORAGE_KEYS.DEEP_REVIEW}.en` : STORAGE_KEYS.DEEP_REVIEW;
  const raw = readJson(key);
  const hit = raw?.v === 1 && raw?.items?.[String(pmid || '')];
  return hit && typeof hit.text === 'string' ? hit.text : '';
}

export async function runDeepReview(paper, detail, lang = 'zh') {
  const pmid = String(paper?.pmid || paper?.id || '').replace(/\D/g, '');
  if (!pmid) throw new Error('Missing PMID');
  const cached = getDeepReviewCached(pmid, lang);
  if (cached) return cached;

  const cfg = loadAIConfig();
  if (!cfg.baseUrl || !cfg.effectiveKey || !cfg.model) {
    throw new Error(t('personal.aiMissing', null, lang));
  }

  const system = lang === 'en'
    ? 'Write a concise English clinical deep review using only the supplied title and abstract with four headings: [Question], [Design], [Main findings], [Conclusion].'
    : '仅根据提供的标题和摘要撰写中文临床深度解读，分【研究问题】【设计】【主要发现】【结论】四段，每段一至两句，不虚构未提及数据。';

  const endpoint = `${cfg.baseUrl}/v1/messages`;
  const resp = await fetch(endpoint, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'x-api-key': cfg.effectiveKey,
      'anthropic-version': '2023-06-01'
    },
    body: JSON.stringify({
      model: cfg.model,
      max_tokens: 1500,
      system,
      messages: [{
        role: 'user',
        content: JSON.stringify({
          pmid,
          title: paper.title_en || paper.title_zh || '',
          abstract: detail?.abstract_en || detail?.abstract_zh || ''
        })
      }]
    })
  });
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
  const data = await resp.json();
  const text = Array.isArray(data?.content)
    ? data.content.map(c => c?.text || '').join('\n').trim()
    : (data?.choices?.[0]?.message?.content || '').trim();
  if (!text) throw new Error('Empty AI response');

  const key = lang === 'en' ? `${STORAGE_KEYS.DEEP_REVIEW}.en` : STORAGE_KEYS.DEEP_REVIEW;
  const store = readJson(key) || { v: 1, items: {} };
  if (!store.items || typeof store.items !== 'object') store.items = {};
  store.v = 1;
  store.items[pmid] = { text: text.slice(0, 3000), at: Date.now() };
  writeJson(key, store);
  return text;
}

export function openPersonalModal(modalEl, context) {
  if (!modalEl) return;
  const { journalIds = {}, onChange, onClose } = context;
  let activeTab = 'shelf';
  let shelfSearch = '';

  const allJournals = Object.keys(journalIds).sort((a, b) => a.localeCompare(b));

  const render = () => {
    const lang = context.getLang ? context.getLang() : 'zh';
    const shelf = loadMyJournals(journalIds);
    const colls = loadCollections();
    const ext = loadExtJournals();
    const sectors = loadSectors();
    const topics = loadTopics();
    const ai = loadAIConfig();
    const poolView = readJson(STORAGE_KEYS.POOL_VIEW);
    const poolMix = poolView && typeof poolView.mix === 'boolean' ? poolView.mix : true;

    let bodyHtml = '';
    if (activeTab === 'shelf') {
      const q = shelfSearch.trim().toLowerCase();
      const filteredJ = q ? allJournals.filter(j => j.toLowerCase().includes(q)) : allJournals;
      const pickedSet = new Set(shelf.picks);
      const chips = filteredJ.slice(0, 180).map(j => {
        const checked = pickedSet.has(j);
        return `<label class="shelf-chip${checked ? ' active' : ''}">
          <input type="checkbox" data-shelf-pick="${esc(j)}" ${checked ? 'checked' : ''}>
          <span>${esc(j)}</span>
        </label>`;
      }).join('');
      bodyHtml = `
        <div class="psec-head">
          <label class="p-switch">
            <input type="checkbox" id="p-shelf-filter" ${shelf.filterOn ? 'checked' : ''}>
            <span>${esc(t('personal.shelfFilter', null, lang))} (${shelf.picks.length})</span>
          </label>
          <input type="search" id="p-shelf-search" class="p-input" value="${esc(shelfSearch)}" placeholder="${esc(t('personal.shelfSearch', null, lang))}">
        </div>
        <p class="p-hint">${esc(t('personal.shelfHint', null, lang))}</p>
        <div class="shelf-grid">${chips || `<p class="p-hint">—</p>`}</div>
        <div class="p-divider"></div>
        <div class="psec-head">
          <strong>${esc(t('personal.offpoolTitle', { n: ext.journals.length }, lang))}</strong>
          <label class="p-switch">
            <input type="checkbox" id="p-pool-mix" ${poolMix ? 'checked' : ''}>
            <span>${esc(t('personal.poolMix', null, lang))}</span>
          </label>
        </div>
        <p class="p-hint">${esc(t('personal.offpoolHint', null, lang))}</p>
      `;
    } else if (activeTab === 'collections') {
      const rows = colls.collections.map(c => {
        const isAct = colls.active === c.id;
        return `<div class="p-row">
          <div>
            <strong>${esc(c.name)}</strong>
            <small>${c.journals.length} journals</small>
          </div>
          <div class="p-row-actions">
            <button type="button" class="cap-btn${isAct ? ' active' : ''}" data-coll-activate="${esc(c.id)}">${esc(t(isAct ? 'personal.collActive' : 'personal.collActivate', null, lang))}</button>
            <button type="button" class="cap-btn subtle" data-coll-del="${esc(c.id)}">${esc(t('personal.collDelete', null, lang))}</button>
          </div>
        </div>`;
      }).join('');
      bodyHtml = `
        <div class="psec-head">
          <input type="text" id="p-coll-name" class="p-input" placeholder="${esc(t('personal.collNamePh', null, lang))}">
          <button type="button" class="cap-btn" id="p-coll-add">${esc(t('personal.collNew', null, lang))}</button>
        </div>
        <div class="p-row">
          <div><strong>${esc(t('personal.collScope', null, lang))}</strong></div>
          <button type="button" class="cap-btn${!colls.active ? ' active' : ''}" data-coll-activate="">${esc(t(!colls.active ? 'personal.collActive' : 'personal.collActivate', null, lang))}</button>
        </div>
        <div class="p-list">${rows || `<p class="p-hint">${esc(t('personal.collNone', null, lang))}</p>`}</div>
      `;
    } else if (activeTab === 'sectors') {
      const rows = sectors.schemes.map(s => {
        const isAct = sectors.active === s.id;
        return `<div class="p-row">
          <div><strong>${esc(s.name)}</strong> <small>(${s.mode} · ${s.sectors.length})</small></div>
          <button type="button" class="cap-btn${isAct ? ' active' : ''}" data-sector-activate="${esc(s.id)}">${esc(t(isAct ? 'personal.collActive' : 'personal.collActivate', null, lang))}</button>
        </div>`;
      }).join('');
      bodyHtml = `
        <p class="p-hint">${esc(t('personal.sectorHint', null, lang))}</p>
        <div class="psec-head">
          <input type="text" id="p-sector-name" class="p-input" placeholder="${esc(t('personal.sectorNamePh', null, lang))}">
          <input type="text" id="p-sector-words" class="p-input" placeholder="${esc(t('personal.sectorWordsPh', null, lang))}">
          <button type="button" class="cap-btn" id="p-sector-add" ${sectors.locked ? 'disabled' : ''}>${esc(t('personal.sectorNew', null, lang))}</button>
        </div>
        <div class="p-list">${rows}</div>
      `;
    } else if (activeTab === 'topics') {
      const rows = topics.topics.map(tp => `<div class="p-row">
        <div><strong>${esc(tp.name)}</strong><br><small>${esc(tp.query)}</small></div>
        <button type="button" class="cap-btn subtle" data-topic-del="${esc(tp.id)}">${esc(t('personal.collDelete', null, lang))}</button>
      </div>`).join('');
      bodyHtml = `
        <div class="psec-head">
          <input type="text" id="p-topic-name" class="p-input" placeholder="${esc(t('personal.topicNamePh', null, lang))}">
          <input type="text" id="p-topic-query" class="p-input" placeholder="${esc(t('personal.topicQueryPh', null, lang))}">
          <button type="button" class="cap-btn" id="p-topic-add">${esc(t('personal.topicNew', null, lang))}</button>
        </div>
        <div class="p-list">${rows || `<p class="p-hint">${esc(t('personal.topicNone', null, lang))}</p>`}</div>
      `;
    } else if (activeTab === 'ai') {
      bodyHtml = `
        <p class="p-hint">${esc(t('personal.aiHint', null, lang))}</p>
        <form class="p-form" id="p-ai-form">
          <label><span>${esc(t('personal.aiBase', null, lang))}</span><input type="url" id="p-ai-base" class="p-input" value="${esc(ai.baseUrl)}" placeholder="https://api.anthropic.com"></label>
          <label><span>${esc(t('personal.aiKey', null, lang))}</span><input type="password" id="p-ai-key" class="p-input" value="${esc(ai.effectiveKey)}" autocomplete="off"></label>
          <label><span>${esc(t('personal.aiModel', null, lang))}</span><input type="text" id="p-ai-model" class="p-input" value="${esc(ai.model)}" placeholder="claude-sonnet-4-5"></label>
          <label class="p-switch"><input type="checkbox" id="p-ai-session" ${ai.sessionOnly ? 'checked' : ''}><span>${esc(t('personal.aiSession', null, lang))}</span></label>
          <div class="p-form-actions">
            <button type="submit" class="action-btn primary">${esc(t('personal.aiSave', null, lang))}</button>
            <span id="p-ai-status" class="p-hint"></span>
          </div>
        </form>
      `;
    }

    modalEl.innerHTML = `<div class="personal-dialog">
      <div class="personal-head">
        <h2>${esc(t('personal.title', null, lang))}</h2>
        <button type="button" class="cap-btn" id="p-close">${esc(t('personal.close', null, lang))}</button>
      </div>
      <div class="personal-tabs" role="tablist">
        <button type="button" class="p-tab${activeTab === 'shelf' ? ' active' : ''}" data-ptab="shelf">${esc(t('personal.tabShelf', null, lang))}</button>
        <button type="button" class="p-tab${activeTab === 'collections' ? ' active' : ''}" data-ptab="collections">${esc(t('personal.tabColl', null, lang))}</button>
        <button type="button" class="p-tab${activeTab === 'sectors' ? ' active' : ''}" data-ptab="sectors">${esc(t('personal.tabSectors', null, lang))}</button>
        <button type="button" class="p-tab${activeTab === 'topics' ? ' active' : ''}" data-ptab="topics">${esc(t('personal.tabTopics', null, lang))}</button>
        <button type="button" class="p-tab${activeTab === 'ai' ? ' active' : ''}" data-ptab="ai">${esc(t('personal.tabAI', null, lang))}</button>
      </div>
      <div class="personal-body">${bodyHtml}</div>
    </div>`;
  };

  modalEl.onclick = e => {
    if (e.target === modalEl || e.target.id === 'p-close') {
      modalEl.hidden = true;
      modalEl.innerHTML = '';
      onClose?.();
      return;
    }
    const tab = e.target.closest('[data-ptab]');
    if (tab) {
      activeTab = tab.getAttribute('data-ptab');
      render();
      return;
    }
    const collAct = e.target.closest('[data-coll-activate]');
    if (collAct) {
      const colls = loadCollections();
      const id = collAct.getAttribute('data-coll-activate');
      colls.active = id && colls.active !== id ? id : null;
      writeJson(STORAGE_KEYS.COLLECTIONS, colls);
      render();
      onChange?.();
      return;
    }
    const collDel = e.target.closest('[data-coll-del]');
    if (collDel) {
      const colls = loadCollections();
      const id = collDel.getAttribute('data-coll-del');
      colls.collections = colls.collections.filter(c => c.id !== id);
      if (colls.active === id) colls.active = null;
      writeJson(STORAGE_KEYS.COLLECTIONS, colls);
      render();
      onChange?.();
      return;
    }
    if (e.target.id === 'p-coll-add') {
      const name = modalEl.querySelector('#p-coll-name')?.value.trim();
      if (!name) return;
      const shelf = loadMyJournals(journalIds);
      const colls = loadCollections();
      colls.collections.push({
        id: `c_${Date.now().toString(36)}`,
        name: name.slice(0, 60),
        journals: shelf.picks.map(k => ({ k, nlm: journalIds[k] || null }))
      });
      writeJson(STORAGE_KEYS.COLLECTIONS, colls);
      render();
      onChange?.();
      return;
    }
    if (e.target.id === 'p-sector-add') {
      const name = modalEl.querySelector('#p-sector-name')?.value.trim();
      const wordsRaw = modalEl.querySelector('#p-sector-words')?.value || '';
      if (!name) return;
      const sectors = loadSectors();
      if (sectors.locked) return;
      const words = wordsRaw.split(/[,，]/).map(s => s.trim()).filter(Boolean).slice(0, 20);
      const gid = `g_${Date.now().toString(36)}`;
      sectors.schemes.push({
        id: `s_${Date.now().toString(36)}`,
        name: name.slice(0, 60),
        mode: words.length ? 'topic' : 'journal',
        sectors: [{ id: gid, name: name.slice(0, 60), folded: false, journals: [], words: { include: words, exclude: [] } }],
        order: [gid]
      });
      writeJson(STORAGE_KEYS.SECTORS_V2, { version: 2, schemes: sectors.schemes, active: sectors.active });
      render();
      return;
    }
    const secAct = e.target.closest('[data-sector-activate]');
    if (secAct) {
      const sectors = loadSectors();
      if (sectors.locked) return;
      const id = secAct.getAttribute('data-sector-activate');
      sectors.active = sectors.active === id ? null : id;
      writeJson(STORAGE_KEYS.SECTORS_V2, { version: 2, schemes: sectors.schemes, active: sectors.active });
      render();
      return;
    }
    if (e.target.id === 'p-topic-add') {
      const name = modalEl.querySelector('#p-topic-name')?.value.trim() || 'Topic';
      const query = modalEl.querySelector('#p-topic-query')?.value.trim();
      if (!query) return;
      const topics = loadTopics();
      topics.topics.push({
        id: `t_${Date.now().toString(36)}`,
        name: name.slice(0, 60),
        query: query.slice(0, 2000),
        days: 7,
        cap: 20,
        createdAt: Date.now(),
        lastRun: null
      });
      writeJson(STORAGE_KEYS.TOPICS, topics);
      render();
      return;
    }
    const topDel = e.target.closest('[data-topic-del]');
    if (topDel) {
      const id = topDel.getAttribute('data-topic-del');
      const topics = loadTopics();
      topics.topics = topics.topics.filter(tp => tp.id !== id);
      writeJson(STORAGE_KEYS.TOPICS, topics);
      render();
    }
  };

  modalEl.onchange = e => {
    if (e.target.matches('[data-shelf-pick]')) {
      const k = e.target.getAttribute('data-shelf-pick');
      const shelf = loadMyJournals(journalIds);
      const idx = shelf.picks.indexOf(k);
      if (e.target.checked && idx < 0) shelf.picks.push(k);
      else if (!e.target.checked && idx >= 0) shelf.picks.splice(idx, 1);
      if (shelf.picks.length === 0) shelf.filterOn = false;
      writeJson(STORAGE_KEYS.MY_JOURNALS, shelf);
      render();
      onChange?.();
    } else if (e.target.id === 'p-shelf-filter') {
      const shelf = loadMyJournals(journalIds);
      shelf.filterOn = e.target.checked && shelf.picks.length > 0;
      writeJson(STORAGE_KEYS.MY_JOURNALS, shelf);
      render();
      onChange?.();
    } else if (e.target.id === 'p-pool-mix') {
      writeJson(STORAGE_KEYS.POOL_VIEW, { v: 1, mix: e.target.checked });
    }
  };

  modalEl.oninput = e => {
    if (e.target.id === 'p-shelf-search') {
      shelfSearch = e.target.value;
      const pos = e.target.selectionStart;
      render();
      const nextInput = modalEl.querySelector('#p-shelf-search');
      if (nextInput) {
        nextInput.focus();
        if (pos !== null) nextInput.setSelectionRange(pos, pos);
      }
    }
  };

  modalEl.onsubmit = e => {
    if (e.target.id === 'p-ai-form') {
      e.preventDefault();
      const lang = context.getLang ? context.getLang() : 'zh';
      saveAIConfig({
        baseUrl: modalEl.querySelector('#p-ai-base')?.value,
        apiKey: modalEl.querySelector('#p-ai-key')?.value,
        model: modalEl.querySelector('#p-ai-model')?.value,
        sessionOnly: modalEl.querySelector('#p-ai-session')?.checked
      });
      const st = modalEl.querySelector('#p-ai-status');
      if (st) st.textContent = t('personal.aiSaved', null, lang);
    }
  };

  modalEl.hidden = false;
  render();
}
