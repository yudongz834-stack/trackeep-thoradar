const DAY_MS = 86400000;
const SHARD_ORDER = ['1d', '7d', '30d', '90d'];
const TIER_BITS = { S: 1, A: 2, B: 4, C: 8, D: 16 };
const ALL_TIER_MASK = 31;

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
  const s = `${paper?.study_type_zh || ''} ${paper?.study_type_en || ''} ${paper?.study_type || ''}`.toLowerCase();
  if (/综述|荟萃|meta-?analysis|systematic review|guideline|consensus|指南|共识/.test(s)) return 'review';
  if (/\brct\b|随机对照|randomized controlled|randomised controlled|randomized clinical trial/.test(s)) return 'rct';
  if (/深度学习|机器学习|人工智能|神经网络|convolutional|deep learning|machine learning|random forest|\bcnn\b|\bllm\b|\bai\b/.test(s)) return 'ai';
  if (/队列|cohort|回顾|前瞻|病例|诊断|观察|交叉|registry|observational|retrospective|prospective|case-control/.test(s)) return 'cohort';
  return 'other';
}

function compileRecord(raw) {
  const parts = parseDateParts(raw.briefing_date);
  const journal = String(raw.journal_abbr || raw.journal_full || '');
  const tier = String(raw.tier || '').toUpperCase();
  const scoreRaw = Number(raw.score_total);
  return {
    id: String(raw.id || ''),
    raw,
    searchHay: [
      raw.title_en || '',
      raw.title_zh || '',
      raw.journal_abbr || '',
      raw.journal_full || '',
      raw.pmid || '',
      raw.nct_id || '',
      raw.category_label || ''
    ].join(' ').toLowerCase(),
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
    curated: raw.curated === true
  };
}

function compareCompiled(a, b) {
  if (b.dateInt !== a.dateInt) return b.dateInt - a.dateInt;
  if (b.score !== a.score) return b.score - a.score;
  return a.id < b.id ? -1 : (a.id > b.id ? 1 : 0);
}

export function requiredShardsForDays(days) {
  if (days <= 1) return ['1d'];
  if (days <= 7) return ['1d', '7d'];
  if (days <= 30) return ['1d', '7d', '30d'];
  return ['1d', '7d', '30d', '90d'];
}

export class CatalogEngine {
  constructor(boot = {}, fetcher = null) {
    this.fetcher = fetcher || (typeof fetch === 'function' ? (u => fetch(u).then(r => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    })) : null);
    this.manifest = boot.manifest || null;
    this.releaseId = boot.release_id || this.manifest?.release_id || '';
    this.generatedAt = boot.generated_at || this.manifest?.generated_at || '';
    this.funnel = boot.funnel || {};
    this.journalMeta = boot.journal_meta || {};
    this.journalIds = boot.journal_ids || {};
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

    if (Array.isArray(boot.papers) && boot.papers.length > 0) {
      this.ingestRecords(boot.papers, '1d');
    }
    if (boot.first_detail && boot.first_detail.id) {
      this.detailCache.set(String(boot.first_detail.id), boot.first_detail);
    }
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

  async fetchManifestIfMissing(fetcher = this.fetcher) {
    if (this.manifest || !fetcher) return this.manifest;
    const data = await fetcher('./data/v2/manifest.json');
    this.manifest = data;
    if (data.anchor_date) {
      this.anchorDate = data.anchor_date;
      this.anchorDay = parseDateParts(data.anchor_date)?.dayNum ?? this.anchorDay;
    }
    return this.manifest;
  }

  async _loadShard(shardName, fetcher) {
    if (this.loadedShards.has(shardName)) return { shard: shardName, ok: true, cached: true };
    if (this.pendingShards.has(shardName)) return this.pendingShards.get(shardName);
    const meta = this.manifest?.index_shards?.[shardName];
    if (!meta || !meta.path) {
      this.failedShards.add(shardName);
      return { shard: shardName, ok: false, error: new Error(`Missing shard path: ${shardName}`) };
    }
    const url = meta.path.startsWith('./') || meta.path.startsWith('/') ? meta.path : `./${meta.path}`;
    const p = Promise.resolve()
      .then(() => fetcher(url))
      .then(data => {
        const arr = Array.isArray(data?.papers) ? data.papers : [];
        this.ingestRecords(arr, shardName);
        return { shard: shardName, ok: true, count: arr.length };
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

  async ensureWindow(days, fetcher = this.fetcher) {
    const targetDays = Number(days) || 1;
    const gen = ++this.windowGeneration;
    this.activeWindowDays = targetDays;
    const needed = requiredShardsForDays(targetDays).filter(s => !this.loadedShards.has(s));
    if (needed.length === 0) {
      return { generation: gen, stale: false, results: [], failed: [] };
    }
    if (!this.manifest) await this.fetchManifestIfMissing(fetcher);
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

  query(filters = {}) {
    const days = Number(filters.days || this.activeWindowDays || 1);
    const maxDay = this.anchorDay;
    const minDay = maxDay >= 0 ? maxDay - (days - 1) : -1;

    const q = typeof filters.search === 'string' ? filters.search.trim().toLowerCase() : '';
    const hasQuery = q.length > 0;
    const wantCurated = filters.curated === true;
    const wantCat = filters.category && filters.category !== 'all' ? filters.category : null;
    const wantJournal = filters.journal && filters.journal !== 'all' ? filters.journal : null;
    const wantStudyType = filters.studyType && filters.studyType !== 'all' ? filters.studyType : null;
    const wantJcat = filters.jcat && filters.jcat !== 'all' ? filters.jcat : null;
    const personalKeys = filters.personalJournalKeys instanceof Set && filters.personalJournalKeys.size > 0
      ? filters.personalJournalKeys
      : null;

    let wantTierMask = 0;
    if (filters.tiers instanceof Set) {
      if (filters.tiers.size === 0) {
        wantTierMask = -1; // match nothing
      } else {
        for (const t of filters.tiers) wantTierMask |= (TIER_BITS[String(t).toUpperCase()] || 0);
        if (wantTierMask === ALL_TIER_MASK) wantTierMask = 0; // all 5 selected -> fast skip
      }
    }

    const items = this.items;
    const len = items.length;
    const matched = [];
    const windowItems = [];
    const facets = {
      curated: 0,
      category: Object.create(null),
      journal: Object.create(null),
      studyType: Object.create(null),
      tier: Object.create(null),
      jcat: Object.create(null)
    };
    let totalInWindow = 0;

    for (let i = 0; i < len; i++) {
      const it = items[i];
      if (maxDay >= 0 && (it.dayNum < minDay || it.dayNum > maxDay)) continue;
      if (personalKeys && !personalKeys.has(it.journalKey)) continue;

      totalInWindow++;
      windowItems.push(it.raw);

      let miss = 0;
      if (hasQuery && !it.searchHay.includes(q)) miss |= 1;
      if (wantCurated && !it.curated) miss |= 2;
      if (wantCat && it.cat !== wantCat) miss |= 4;
      if (wantJournal && it.journal !== wantJournal) miss |= 8;
      if (wantStudyType) {
        const ok = wantStudyType === 'nct' ? it.hasNct : it.studyType === wantStudyType;
        if (!ok) miss |= 16;
      }
      if (wantTierMask !== 0 && (wantTierMask === -1 || (it.tierBit & wantTierMask) === 0)) miss |= 32;
      if (wantJcat && it.jcat !== wantJcat) miss |= 64;

      if (miss === 0) {
        matched.push(it.raw);
      }

      if ((miss & 1) === 0) {
        if ((miss & ~2) === 0 && it.curated) facets.curated++;
        if ((miss & ~4) === 0) facets.category[it.cat] = (facets.category[it.cat] || 0) + 1;
        if ((miss & ~8) === 0) facets.journal[it.journal] = (facets.journal[it.journal] || 0) + 1;
        if ((miss & ~16) === 0) {
          facets.studyType[it.studyType] = (facets.studyType[it.studyType] || 0) + 1;
          if (it.hasNct) facets.studyType.nct = (facets.studyType.nct || 0) + 1;
        }
        if ((miss & ~32) === 0) facets.tier[it.tier] = (facets.tier[it.tier] || 0) + 1;
        if ((miss & ~64) === 0) facets.jcat[it.jcat] = (facets.jcat[it.jcat] || 0) + 1;
      }
    }

    return {
      items: matched,
      windowItems,
      totalInWindow,
      facets
    };
  }

  getCachedDetail(id) {
    return this.detailCache.get(String(id)) || null;
  }

  async loadDetail(paper, fetcher = this.fetcher) {
    if (!paper || !paper.id) return null;
    const id = String(paper.id);
    if (this.detailCache.has(id)) return this.detailCache.get(id);

    const date = String(paper.briefing_date || '');
    const dayMeta = this.manifest?.days?.[date];
    if (!dayMeta || !dayMeta.path || !fetcher) return null;

    if (!this.pendingDayFetches.has(date)) {
      const url = dayMeta.path.startsWith('./') || dayMeta.path.startsWith('/') ? dayMeta.path : `./${dayMeta.path}`;
      const req = Promise.resolve()
        .then(() => fetcher(url))
        .then(data => {
          const details = data?.details || {};
          for (const key of Object.keys(details)) {
            this.detailCache.set(String(key), details[key]);
          }
          this.loadedDayShards.add(date);
          return this.detailCache.get(id) || null;
        })
        .finally(() => {
          this.pendingDayFetches.delete(date);
        });
      this.pendingDayFetches.set(date, req);
    } else {
      await this.pendingDayFetches.get(date);
      return this.detailCache.get(id) || null;
    }

    return this.pendingDayFetches.get(date);
  }

  prefetchNext(items, currentIndex, fetcher = this.fetcher) {
    if (!Array.isArray(items) || currentIndex < 0 || currentIndex + 1 >= items.length) return;
    const next = items[currentIndex + 1];
    if (!next || !next.id || this.detailCache.has(String(next.id))) return;
    const date = String(next.briefing_date || '');
    if (!date || this.loadedDayShards.has(date) || this.pendingDayFetches.has(date)) return;
    const run = () => { this.loadDetail(next, fetcher).catch(() => {}); };
    if (typeof requestIdleCallback === 'function') {
      requestIdleCallback(run, { timeout: 1200 });
    } else {
      setTimeout(run, 80);
    }
  }
}
