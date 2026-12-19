import { OFFICIAL_DIRECTIONS } from './i18n.js';

const DAY_MS = 86400000;
const SHARD_ORDER = ['1d', '7d', '30d', '90d'];
const TIER_BITS = { S: 1, A: 2, B: 4, C: 8, D: 16 };
const ALL_TIER_MASK = 31;
const V3_ONLY_DIR_SET = new Set(['nodule_early', 'lung_surg_periop', 'lung_advanced_sclc', 'mediastinal_pleural', 'basic_translational']);
const LEGACY_ONLY_DIR_SET = new Set(['advanced', 'surgery', 'perioperative', 'nodule', 'ai_digital', 'pulm']);

export function normalizeText(x) {
  return String(x || '').normalize('NFKC').toLowerCase().trim();
}

export function parseDateParts(isoStr) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(isoStr || ''));
  if (!m) return null;
  const y = Number(m[1]);
  const mo = Number(m[2]);
  const d = Number(m[3]);
  const ms = Date.UTC(y, mo - 1, d);
  const dt = new Date(ms);
  if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d) return null;
  return {
    dayNum: Math.floor(ms / DAY_MS),
    dateInt: y * 10000 + mo * 100 + d
  };
}

export function classifyStudyDesign(paper) {
  const s = `${paper?.study_type_zh || ''} ${paper?.study_type_en || ''} ${paper?.study_type || ''}`;
  if (/综述|荟萃|系统评价|系统回顾|指南|专家共识|meta.?(分析|analysis)|(?<!retrospective |chart )\b(reviews?|guidelines?|consensus)\b/i.test(s)) return 'review';
  if (/观察性二次分析|事后观察性|目标试验模拟|target trial emulation/i.test(s)) return 'cohort';
  if (/(?<![非伴]|孟德尔)随机(?=.{0,18}(试验|对照|临床|分配|平行组|[ⅠⅡⅢIV23]期))|(?<!non[ -]?)\brandomi[sz]ed\b.{0,40}\btrial\b|(?<!非|non[ -]?|\d项|simulated open-label )\bRCT\b/i.test(s)) return 'rct';
  if (/病例报告|case report/i.test(s)) return 'other';
  if (/临床前|机制研究|机制实验|细胞实验|体外|动物实验|小鼠|异种移植|基础研究|类器官|pre[- ]?clinical|mechanistic|in vitro|in vivo|xenograft|murine|mouse model|basic research/i.test(s)) return 'basic';
  if (/队列|回顾性|观察性|病例对照|横断面|真实世界|病例系列|登记研究|cohort|retrospective|observational|case.control|cross.sectional|real.world|registry.based|case series/i.test(s)) return 'cohort';
  return 'other';
}

function compileRecord(raw) {
  const parts = parseDateParts(raw.briefing_date);
  const abbr = String(raw.journal_abbr || '').trim();
  const full = String(raw.journal_full || '').trim();
  const journal = abbr || full;
  const sourceKey = normalizeText(abbr) || normalizeText(full);
  const journalKeys = [];
  if (abbr) journalKeys.push(normalizeText(abbr));
  if (full && normalizeText(full) !== sourceKey) journalKeys.push(normalizeText(full));
  const tier = String(raw.tier || '').toUpperCase();
  const scoreRaw = Number(raw.score_total);
  return {
    id: String(raw.id || ''),
    raw,
    searchHay: normalizeText([
      raw.title_zh || '',
      raw.title_en || '',
      abbr,
      full,
      raw.pmid || '',
      raw.nct_id || '',
      raw.category_label || ''
    ].join(' ')),
    matchHay: normalizeText([
      raw.title_zh || '',
      raw.title_en || '',
      raw.nct_id || '',
      abbr,
      full,
      raw.study_type_zh || '',
      raw.study_type_en || ''
    ].join(' ')),
    dayNum: parts ? parts.dayNum : -1,
    dateInt: parts ? parts.dateInt : 0,
    score: Number.isFinite(scoreRaw) ? scoreRaw : -Infinity,
    cat: String(raw.category || 'other'),
    jcat: String(raw.jcat ?? '').trim() || 'pending',
    tier,
    tierBit: TIER_BITS[tier] || 32,
    studyType: classifyStudyDesign(raw),
    hasNct: Boolean(raw.nct_id),
    journal,
    journalKey: journal.toUpperCase(),
    sourceKey,
    journalKeys,
    curated: raw.curated === true,
    paused: raw.paused === true
  };
}

function compareCompiled(a, b) {
  if (b.dateInt !== a.dateInt) return b.dateInt - a.dateInt;
  if (b.score !== a.score) return b.score - a.score;
  return a.id < b.id ? -1 : (a.id > b.id ? 1 : 0);
}

function compareByScore(a, b) {
  const sa = Number.isFinite(Number(a.score_total)) ? Number(a.score_total) : -Infinity;
  const sb = Number.isFinite(Number(b.score_total)) ? Number(b.score_total) : -Infinity;
  if (sb !== sa) return sb - sa;
  if (a.briefing_date !== b.briefing_date) return a.briefing_date < b.briefing_date ? 1 : -1;
  return a.id < b.id ? -1 : (a.id > b.id ? 1 : 0);
}

export function requiredShardsForDays(days) {
  if (days <= 1) return ['1d'];
  if (days <= 7) return ['1d', '7d'];
  if (days <= 30) return ['1d', '7d', '30d'];
  return ['1d', '7d', '30d', '90d'];
}

// A completed request may warm the cache, but only its own selection can update the UI.
export function windowStatus(days, generation, loaded, receipt = null) {
  if (receipt && receipt.generation !== generation) return null;
  const missing = requiredShardsForDays(days).filter(key => !loaded.has(key));
  return { shardLoading: !receipt && missing.length > 0, failedShards: receipt ? missing : [] };
}

export function validIndex(data, name, manifest) {
  const anchor = parseDateParts(manifest?.anchor_date);
  const count = manifest?.index_shards?.[name]?.count;
  if (!anchor || data?.schema !== 2 || data.range !== name || data.anchor_date !== manifest.anchor_date ||
      !Array.isArray(data.papers) || data.papers.length !== count) return false;
  const ids = new Set();
  return data.papers.every(p => {
    if (typeof p?.id !== 'string' || !p.id.trim() || ids.has(p.id)) return false;
    ids.add(p.id);
    const date = typeof p.briefing_date === 'string' && parseDateParts(p.briefing_date);
    if (!date) return false;
    const age = anchor.dayNum - date.dayNum;
    return age >= 0 && age < 90 && requiredShardsForDays(age + 1).at(-1) === name;
  });
}

export function validBoot(boot) {
  const m = boot?.manifest;
  return m?.schema === 2 && m.days && typeof m.days === 'object' && !Array.isArray(m.days) &&
    typeof m.release_id === 'string' && !!m.release_id && boot.release_id === m.release_id &&
    validIndex({ schema: boot.schema, range: '1d', anchor_date: boot.briefing_date, papers: boot.papers }, '1d', m) &&
    (!boot.papers.length || boot.first_detail?.id === boot.papers[0].id) &&
    Array.isArray(boot.journal_catalog) && boot.journal_catalog.length > 0 &&
    boot.journal_catalog.every(j => typeof j?.abbr === 'string' && j.abbr.trim()) &&
    Array.isArray(boot.directions) && boot.directions.length > 0 &&
    boot.directions.every(d => typeof d?.id === 'string' && d.id.trim());
}

export class ReleaseChanged extends Error {}

function normalizeJournalCatalog(boot) {
  if (Array.isArray(boot.journal_catalog) && boot.journal_catalog.length > 0) {
    return boot.journal_catalog.map(j => ({
      id: String(j.id || ''),
      abbr: String(j.abbr || j.title || '').trim(),
      title: String(j.title || j.abbr || '').trim(),
      tier: String(j.tier || '').toUpperCase(),
      nlm_id: String(j.nlm_id || ''),
      pool: j.pool === 'extension' ? 'extension' : 'official',
      category: String(j.category || ''),
      if_val: j.if_val ?? null,
      key: normalizeText(j.abbr || j.title || j.id)
    })).filter(j => j.abbr);
  }
  const ids = boot.journal_ids || {};
  return Object.keys(ids).map(abbr => ({
    id: normalizeText(abbr).replace(/[^a-z0-9]+/g, '-'),
    abbr,
    title: abbr,
    tier: '',
    nlm_id: String(ids[abbr] || ''),
    pool: 'official',
    category: String((boot.journal_meta || {})[abbr] || ''),
    if_val: null,
    key: normalizeText(abbr)
  }));
}

export class CatalogEngine {
  constructor(boot = {}, fetcher = null) {
    this.fetcher = fetcher || (typeof fetch === 'function' ? ((u, options) => fetch(u, options).then(r => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    })) : null);
    this.manifest = boot.manifest || null;
    this.releaseChanged = false;
    this.pendingManifest = null;
    this.releaseId = boot.release_id || this.manifest?.release_id || '';
    this.generatedAt = boot.generated_at || this.manifest?.generated_at || '';
    this.funnel = boot.funnel || {};
    this.journalMeta = boot.journal_meta || {};
    this.journalIds = boot.journal_ids || {};
    this.directions = Array.isArray(boot.directions) && boot.directions.length > 0
      ? boot.directions.map(d => ({
          id: String(d.id),
          zh: String(d.zh || d.id),
          en: String(d.en || d.zh || d.id)
        }))
      : null;
    this.journalCatalog = normalizeJournalCatalog(boot);
    this.journalPoolByKey = new Map();
    for (const j of this.journalCatalog) {
      if (j.abbr) this.journalPoolByKey.set(normalizeText(j.abbr), j);
      if (j.title) this.journalPoolByKey.set(normalizeText(j.title), j);
    }

    this.anchorDate = this.manifest?.anchor_date || boot.briefing_date || '';
    this.anchorDay = parseDateParts(this.anchorDate)?.dayNum ?? -1;

    this.byId = new Map();
    this.items = [];
    this.loadedShards = new Set();
    this.failedShards = new Set();
    this.pendingShards = new Map();
    this.windowGeneration = 0;
    this.activeWindowDays = 1;

    this.detailCache = new Map();
    this.loadedDayShards = new Set();
    this.pendingDayFetches = new Map();

    if (validIndex({ schema: boot.schema, range: '1d', anchor_date: boot.briefing_date,
      papers: boot.papers }, '1d', this.manifest)) {
      this.ingestRecords(boot.papers, '1d');
    }
    if (this.loadedShards.has('1d') && boot.first_detail?.id && boot.first_detail.id === boot.papers[0]?.id) {
      this.detailCache.set(String(boot.first_detail.id), boot.first_detail);
    }
  }

  getDirections() {
    if (this.directions && this.directions.length > 0) return this.directions;
    const seen = new Set();
    let hasV3Only = false;
    let hasLegacyOnly = false;
    for (let i = 0; i < this.items.length; i++) {
      const c = this.items[i].cat;
      seen.add(c);
      if (V3_ONLY_DIR_SET.has(c)) hasV3Only = true;
      if (LEGACY_ONLY_DIR_SET.has(c)) hasLegacyOnly = true;
    }
    if (hasV3Only || !hasLegacyOnly || seen.size === 0) return OFFICIAL_DIRECTIONS;
    const legacy = [
      { id: 'advanced', zh: '局晚期与晚期靶向/免疫', en: 'Advanced Targeted / IO' },
      { id: 'surgery', zh: '微创与无管化胸外科', en: 'Minimally Invasive Surgery' },
      { id: 'perioperative', zh: '围术期与新辅助治疗', en: 'Perioperative / Neoadjuvant' },
      { id: 'esophageal', zh: '食管肿瘤', en: 'Esophageal Oncology' },
      { id: 'nodule', zh: '肺结节与早筛管理', en: 'Pulmonary Nodules / Screening' },
      { id: 'ai_digital', zh: '胸外科 AI 与三维重建', en: 'Thoracic AI & 3D' },
      { id: 'pulm', zh: '非肿瘤呼吸病', en: 'Non-oncologic Pulmonary' }
    ].filter(d => seen.has(d.id));
    return legacy.length > 0 ? legacy : OFFICIAL_DIRECTIONS;
  }

  getJournalPool(paperOrName) {
    if (!paperOrName) return null;
    if (typeof paperOrName === 'string') {
      return this.journalPoolByKey.get(normalizeText(paperOrName))?.pool || null;
    }
    const abbrKey = normalizeText(paperOrName.journal_abbr);
    const fullKey = normalizeText(paperOrName.journal_full);
    return this.journalPoolByKey.get(abbrKey)?.pool || this.journalPoolByKey.get(fullKey)?.pool || null;
  }

  ingestRecords(papers, shardName = null) {
    let added = 0;
    for (let i = 0; i < papers.length; i++) {
      const p = papers[i];
      if (!p || !p.id) continue;
      const id = String(p.id);
      if (!this.byId.has(id)) {
        const compiled = compileRecord(p);
        this.byId.set(id, compiled);
        if (compiled.dayNum > this.anchorDay) {
          this.anchorDay = compiled.dayNum;
          this.anchorDate = p.briefing_date;
        }
        added++;
      }
    }
    if (shardName) {
      this.loadedShards.add(shardName);
      this.failedShards.delete(shardName);
    }
    if (added > 0 || this.items.length !== this.byId.size) {
      this.items = Array.from(this.byId.values()).sort(compareCompiled);
    }
    return added;
  }

  async refreshManifest(fetcher = this.fetcher) {
    if (this.pendingManifest) return this.pendingManifest;
    this.pendingManifest = this._fetchManifest(fetcher).finally(() => { this.pendingManifest = null; });
    return this.pendingManifest;
  }

  async _fetchManifest(fetcher) {
    const data = await fetcher('./data/v2/manifest.json', { signal: AbortSignal.timeout(8000), cache: 'no-store' });
    if (data?.schema !== 2 || !parseDateParts(data.anchor_date) || !data.index_shards || !data.days ||
        typeof data.release_id !== 'string' || !data.release_id) {
      throw new Error('Invalid index manifest');
    }
    // Never attach a different publication to records or pending requests from this page.
    if (this.releaseId && (data.release_id !== this.releaseId || data.anchor_date !== this.anchorDate)) {
      this.releaseChanged = true;
      throw new ReleaseChanged();
    }
    this.releaseChanged = false;
    this.releaseId = data.release_id;
    this.generatedAt = data.generated_at;
    this.manifest = data;
    this.anchorDate = data.anchor_date;
    this.anchorDay = parseDateParts(data.anchor_date).dayNum;
    return this.manifest;
  }

  async _loadShard(shardName, fetcher) {
    if (this.loadedShards.has(shardName)) return { shard: shardName, ok: true, cached: true };
    if (this.pendingShards.has(shardName)) return this.pendingShards.get(shardName);
    const meta = this.manifest?.index_shards?.[shardName];
    if (typeof meta?.path !== 'string' || !meta.path) {
      this.failedShards.add(shardName);
      return { shard: shardName, ok: false, error: new Error(`Missing shard path: ${shardName}`) };
    }
    const url = meta.path.startsWith('./') || meta.path.startsWith('/') ? meta.path : `./${meta.path}`;
    const p = Promise.resolve()
      .then(() => fetcher(url, { signal: AbortSignal.timeout(8000) }))
      .then(data => {
        if (this.releaseChanged) throw new ReleaseChanged();
        if (!validIndex(data, shardName, this.manifest) || data.papers.some(p => this.byId.has(p.id))) {
          throw new Error(`Invalid index: ${shardName}`);
        }
        this.ingestRecords(data.papers, shardName);
        return { shard: shardName, ok: true, count: data.papers.length };
      })
      .catch(err => {
        this.failedShards.add(shardName);
        return { shard: shardName, ok: false, error: err };
      })
      .finally(() => {
        this.pendingShards.delete(shardName);
      });
    this.pendingShards.set(shardName, p);
    return p;
  }

  async ensureWindow(days, fetcher = this.fetcher, { retry = false } = {}) {
    const targetDays = Math.max(1, Math.min(90, Math.round(Number(days) || 1)));
    const gen = ++this.windowGeneration;
    this.activeWindowDays = targetDays;
    const needed = requiredShardsForDays(targetDays).filter(s => !this.loadedShards.has(s));
    if (needed.length === 0) {
      return { generation: gen, stale: false, results: [], failed: [] };
    }
    if (retry || !this.manifest || this.pendingManifest || this.releaseChanged) {
      try {
        await this.refreshManifest(fetcher);
      } catch (error) {
        const results = needed.map(shard => ({ shard, ok: false, error }));
        return { generation: gen, stale: gen !== this.windowGeneration, results, failed: needed };
      }
    }
    const results = await Promise.all(needed.map(s => this._loadShard(s, fetcher)));
    const failed = results.filter(r => !r.ok).map(r => r.shard);
    return {
      generation: gen,
      stale: gen !== this.windowGeneration,
      results,
      failed
    };
  }

  async retryFailedShards(fetcher = this.fetcher) {
    const toRetry = SHARD_ORDER.filter(s => this.failedShards.has(s));
    if (toRetry.length === 0) return { results: [], failed: [] };
    const gen = this.windowGeneration;
    const results = await Promise.all(toRetry.map(s => this._loadShard(s, fetcher)));
    return {
      generation: gen,
      stale: gen !== this.windowGeneration,
      results,
      failed: results.filter(r => !r.ok).map(r => r.shard)
    };
  }

  matchesPersonalDir(compiled, dir) {
    if (!dir || !Array.isArray(dir.terms) || dir.terms.length === 0) return false;
    const hay = compiled.matchHay;
    for (let i = 0; i < dir.terms.length; i++) {
      const term = dir.terms[i];
      if (!term) continue;
      if (/^[a-z0-9]{1,5}$/.test(term)) {
        const re = new RegExp(`(?<![a-z0-9])${term}(?![a-z0-9])`);
        if (re.test(hay)) return true;
      } else if (hay.includes(term)) {
        return true;
      }
    }
    return false;
  }

  query(filters = {}) {
    const days = Math.max(1, Math.min(90, Math.round(Number(filters.days || this.activeWindowDays || 1))));
    const maxDay = this.anchorDay;
    const minDay = maxDay >= 0 ? maxDay - (days - 1) : -1;

    const q = typeof filters.search === 'string' ? normalizeText(filters.search) : '';
    const hasQuery = q.length > 0;
    const wantCurated = filters.curated === true;
    const wantUnread = filters.unread === true;
    const wantSaved = filters.saved === true;
    const readIds = filters.readIds instanceof Set ? filters.readIds : null;
    const savedIds = filters.savedIds instanceof Set ? filters.savedIds : null;

    const wantCat = filters.category && filters.category !== 'all' ? filters.category : null;
    const wantJournal = filters.journal && filters.journal !== 'all' ? filters.journal : null;
    const wantSources = Array.isArray(filters.sources) && filters.sources.length > 0
      ? new Set(filters.sources.map(normalizeText))
      : (filters.sources instanceof Set && filters.sources.size > 0 ? filters.sources : null);

    const wantStudyType = filters.studyType && filters.studyType !== 'all' ? filters.studyType : null;
    const wantKinds = Array.isArray(filters.kinds) && filters.kinds.length > 0
      ? new Set(filters.kinds)
      : (filters.kinds instanceof Set && filters.kinds.size > 0 ? filters.kinds : null);

    const wantJcat = filters.jcat && filters.jcat !== 'all' ? filters.jcat : null;

    let personalJournalSet = null;
    if (filters.personalJournalKeys instanceof Set) {
      personalJournalSet = new Set();
      for (const k of filters.personalJournalKeys) {
        const nk = normalizeText(k);
        if (nk) personalJournalSet.add(nk);
      }
    }
    const personalDirs = Array.isArray(filters.personalDirs) ? filters.personalDirs : null;
    const wantPersonalDirId = filters.personalDirId || null;
    const activePersonalDir = personalDirs && wantPersonalDirId
      ? personalDirs.find(d => d.id === wantPersonalDirId) || null
      : null;

    let wantTierMask = 0;
    if (filters.tiers instanceof Set) {
      if (filters.tiers.size === 0) {
        wantTierMask = -1;
      } else {
        for (const t of filters.tiers) wantTierMask |= (TIER_BITS[String(t).toUpperCase()] || 0);
        if (wantTierMask === ALL_TIER_MASK) wantTierMask = 0;
      }
    } else if (Array.isArray(filters.tiers) && filters.tiers.length > 0) {
      for (const t of filters.tiers) wantTierMask |= (TIER_BITS[String(t).toUpperCase()] || 0);
      if (wantTierMask === ALL_TIER_MASK) wantTierMask = 0;
    }

    const items = this.items;
    const len = items.length;
    const matched = [];
    const poolItems = [];
    const baseItems = [];
    const windowItems = [];
    const facets = {
      curated: 0,
      unread: 0,
      saved: 0,
      category: Object.create(null),
      journal: Object.create(null),
      source: Object.create(null),
      studyType: Object.create(null),
      tier: Object.create(null),
      jcat: Object.create(null)
    };
    const dirCounts = Object.create(null);
    if (personalDirs) {
      for (let d = 0; d < personalDirs.length; d++) dirCounts[personalDirs[d].id] = 0;
    }

    let totalInWindow = 0;

    for (let i = 0; i < len; i++) {
      const it = items[i];
      if (maxDay >= 0 && (it.dayNum < minDay || it.dayNum > maxDay)) continue;

      if (personalJournalSet) {
        let jHit = false;
        for (let k = 0; k < it.journalKeys.length; k++) {
          if (personalJournalSet.has(it.journalKeys[k])) { jHit = true; break; }
        }
        if (!jHit) continue;
      }

      let matchedDirIds = null;
      if (personalDirs) {
        if (personalDirs.length === 0) continue;
        for (let d = 0; d < personalDirs.length; d++) {
          if (this.matchesPersonalDir(it, personalDirs[d])) {
            if (!matchedDirIds) matchedDirIds = [];
            matchedDirIds.push(personalDirs[d].id);
          }
        }
        if (!matchedDirIds) continue;
      }

      totalInWindow++;
      windowItems.push(it.raw);

      let miss = 0;
      if (hasQuery && !it.searchHay.includes(q)) miss |= 1;
      if (wantCurated && !it.curated) miss |= 2;
      if (personalDirs) {
        if (activePersonalDir && (!matchedDirIds || !matchedDirIds.includes(activePersonalDir.id))) miss |= 4;
      } else if (wantCat && it.cat !== wantCat) {
        miss |= 4;
      }
      if (wantJournal && it.journal !== wantJournal) miss |= 8;
      else if (wantSources && !wantSources.has(it.sourceKey)) miss |= 8;

      if (wantStudyType) {
        const ok = wantStudyType === 'nct' ? it.hasNct : it.studyType === wantStudyType;
        if (!ok) miss |= 16;
      } else if (wantKinds && !wantKinds.has(it.studyType)) {
        miss |= 16;
      }

      if (wantTierMask !== 0 && (wantTierMask === -1 || (it.tierBit & wantTierMask) === 0)) miss |= 32;
      if (wantJcat && it.jcat !== wantJcat) miss |= 64;

      const isRead = readIds ? readIds.has(it.id) : false;
      const isSaved = savedIds ? savedIds.has(it.id) : false;
      if (wantUnread && isRead) miss |= 128;
      if (wantSaved && !isSaved) miss |= 256;

      // Pool without unread/saved (used for Reading view progress denominator)
      if ((miss & ~(128 | 256)) === 0) {
        poolItems.push(it.raw);
      }

      // Base without direction/category filter (used for radar total & percentages)
      if ((miss & ~4) === 0) {
        baseItems.push(it.raw);
        if (personalDirs && matchedDirIds) {
          for (let d = 0; d < matchedDirIds.length; d++) {
            dirCounts[matchedDirIds[d]] = (dirCounts[matchedDirIds[d]] || 0) + 1;
          }
        }
      }

      if (miss === 0) {
        matched.push(it.raw);
      }

      // Exclude-self ("扣自身") facet counts
      if ((miss & 1) === 0) {
        if ((miss & ~2) === 0 && it.curated) facets.curated++;
        if ((miss & ~128) === 0 && !isRead) facets.unread++;
        if ((miss & ~256) === 0 && isSaved) facets.saved++;
        if ((miss & ~4) === 0) {
          facets.category[it.cat] = (facets.category[it.cat] || 0) + 1;
        }
        if ((miss & ~8) === 0) {
          facets.journal[it.journal] = (facets.journal[it.journal] || 0) + 1;
          facets.source[it.sourceKey] = (facets.source[it.sourceKey] || 0) + 1;
        }
        if ((miss & ~16) === 0) {
          facets.studyType[it.studyType] = (facets.studyType[it.studyType] || 0) + 1;
          if (it.hasNct) facets.studyType.nct = (facets.studyType.nct || 0) + 1;
        }
        if ((miss & ~32) === 0) facets.tier[it.tier] = (facets.tier[it.tier] || 0) + 1;
        if ((miss & ~64) === 0) facets.jcat[it.jcat] = (facets.jcat[it.jcat] || 0) + 1;
      }
    }

    if (filters.sortBy === 'score') {
      matched.sort(compareByScore);
      poolItems.sort(compareByScore);
      baseItems.sort(compareByScore);
    }

    return {
      items: matched,
      poolItems,
      baseItems,
      windowItems,
      totalInWindow,
      facets,
      dirCounts
    };
  }

  getCachedDetail(id) {
    return this.detailCache.get(String(id)) || null;
  }

  async loadDetail(paper, fetcher = this.fetcher) {
    if (!paper || !paper.id) return null;
    const id = String(paper.id);
    if (this.detailCache.has(id)) return this.detailCache.get(id);

    if (this.pendingManifest) await this.pendingManifest;
    if (this.releaseChanged) throw new ReleaseChanged();
    const date = String(paper.briefing_date || '');
    const dayMeta = this.manifest?.days?.[date];
    if (typeof dayMeta?.path !== 'string' || !dayMeta.path || !fetcher) throw new Error('Missing detail path');

    if (!this.pendingDayFetches.has(date)) {
      const url = dayMeta.path.startsWith('./') || dayMeta.path.startsWith('/') ? dayMeta.path : `./${dayMeta.path}`;
      const req = Promise.resolve()
        .then(() => fetcher(url, { signal: AbortSignal.timeout(8000) }))
        .then(data => {
          if (this.releaseChanged) throw new ReleaseChanged();
          const details = data?.details;
          if (data?.schema !== 2 || data.date !== date || !details || typeof details !== 'object' || Array.isArray(details)) {
            throw new Error('Invalid detail shard');
          }
          for (const [key, detail] of Object.entries(details)) {
            if (detail?.id === key && this.byId.get(key)?.raw.briefing_date === date) {
              this.detailCache.set(key, detail);
            }
          }
          this.loadedDayShards.add(date);
        })
        .finally(() => {
          this.pendingDayFetches.delete(date);
        });
      this.pendingDayFetches.set(date, req);
    }
    // A shared day request can succeed for one reader and miss a different paper.
    await this.pendingDayFetches.get(date);
    if (!this.detailCache.has(id)) throw new Error('Missing or mismatched detail');
    return this.detailCache.get(id);
  }

  prefetchNext(items, currentIndex, fetcher = this.fetcher) {
    if (!Array.isArray(items) || currentIndex < 0) return;
    const targets = [];
    if (currentIndex + 1 < items.length) targets.push(items[currentIndex + 1]);
    if (currentIndex - 1 >= 0) targets.push(items[currentIndex - 1]);
    for (const target of targets) {
      if (!target || !target.id || this.detailCache.has(String(target.id))) continue;
      const date = String(target.briefing_date || '');
      if (!date || this.loadedDayShards.has(date) || this.pendingDayFetches.has(date)) continue;
      const run = () => { this.loadDetail(target, fetcher).catch(() => {}); };
      if (typeof requestIdleCallback === 'function') {
        requestIdleCallback(run, { timeout: 1200 });
      } else {
        setTimeout(run, 80);
      }
    }
  }
}
