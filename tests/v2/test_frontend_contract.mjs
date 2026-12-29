import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { performance } from 'node:perf_hooks';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

import { CatalogEngine, validBoot, validIndex, windowStatus } from '../../assets/catalog.js';
import { DICT, OFFICIAL_DIRECTIONS, getLang, setLang, t } from '../../assets/i18n.js';
import { aggregateTrends } from '../../assets/radar.js';
import {
  buildDetailModel, displayTitle, displayStudyBadge, isProtocolPaper, stripSectionPrefix,
  isPausedPaper, resolveStatusMeta, renderFolio,
  buildPaperBriefText, buildIssueReportText, isStaleReportPaper, summarizeReportPayload
} from '../../assets/reader.js';
import {
  STORAGE_KEYS,
  loadViewState, saveViewState,
  loadPersonalDirs, savePersonalDirs,
  loadMyJournals, saveMyJournals,
  loadExtJournals, saveExtJournals,
  persistPreferencesBatch, buildExportPayload, sanitizeIds,
  parseImport, requireJournalCatalog, renderPreferencesView
} from '../../assets/personal.js';
import { normalizeSavedDays, parsePmidHash } from '../../assets/app.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '..', '..');
const SAMPLE_DIR = process.env.THORADAR_SAMPLE_DIR
  ? path.resolve(REPO_ROOT, process.env.THORADAR_SAMPLE_DIR)
  : path.join(REPO_ROOT, 'data', 'v2');

function readJson(p) {
  return JSON.parse(fs.readFileSync(p, 'utf8'));
}

function makeSampleFetcher() {
  const calls = [];
  const fetcher = async relUrl => {
    calls.push(relUrl);
    const clean = relUrl.replace(/^\.\//, '').replace(/^data\/v2\//, '');
    return readJson(path.join(SAMPLE_DIR, clean));
  };
  return { fetcher, calls };
}

function makeMockStorage(initial = {}, { failSet = false } = {}) {
  const map = new Map(Object.entries(initial));
  return {
    map,
    getItem: k => (map.has(k) ? map.get(k) : null),
    setItem(k, v) {
      if (failSet) throw new Error('QuotaExceededError');
      map.set(k, String(v));
    },
    removeItem: k => map.delete(k)
  };
}

async function runTests() {
  // (a) HTML boot markers, importmap, dual ICP/MPS beian footer, no SW register, no Google Fonts
  const indexHtml = fs.readFileSync(path.join(REPO_ROOT, 'index.html'), 'utf8');
  const appCss = fs.readFileSync(path.join(REPO_ROOT, 'assets', 'app.css'), 'utf8');
  assert.ok(indexHtml.includes('<!--THORADAR_BOOT_START-->'), 'Missing THORADAR_BOOT_START marker');
  assert.ok(indexHtml.includes('<script id="thoradar-boot" type="application/json">'), 'Missing #thoradar-boot script tag');
  assert.ok(indexHtml.includes('<!--THORADAR_BOOT_END-->'), 'Missing THORADAR_BOOT_END marker');
  assert.ok(!/serviceWorker\.register/i.test(indexHtml), 'index.html must NOT call serviceWorker.register');
  assert.ok(!/fonts\.googleapis\.com|fonts\.gstatic\.com/i.test(indexHtml + appCss), 'Must NOT request external Google Fonts');
  assert.ok(indexHtml.includes('./assets/app.css'), 'index.html must load ./assets/app.css');
  assert.ok(indexHtml.includes('./assets/app.js'), 'index.html must load ./assets/app.js')
  assert.ok(indexHtml.includes('class="beian"'), 'Footer must carry the ICP record link (PI 2026-12-20 order: never drop it)')
  assert.ok(indexHtml.includes('粤ICP备2026184706号-1'), 'Footer must show the ICP number 粤ICP备2026184706号-1')
  assert.ok(indexHtml.includes('https://beian.miit.gov.cn/'), 'ICP link must point to https://beian.miit.gov.cn/')
  assert.ok(indexHtml.includes('粤公网安备44010402003973号'), 'Footer must show the public-security record number 粤公网安备44010402003973号')
  assert.ok(indexHtml.includes('https://beian.mps.gov.cn/#/query/webSearch?code=44010402003973'), 'Public-security link must point to its beian.mps.gov.cn query page')
  assert.ok(/<img[^>]+data:image\/png;base64,/.test(indexHtml), 'Public-security badge icon must be embedded (no external image dependency)');
  assert.equal(fs.existsSync(path.join(REPO_ROOT, 'sw.js')), false, 'Legacy sw.js must be deleted');
  assert.equal(fs.existsSync(path.join(REPO_ROOT, 'sw-retire.js')), true, 'sw-retire.js must exist');

  // Native importmap marker block & 5 ESM submodule version pins (must be in <head> before any import()/module)
  assert.ok(indexHtml.includes('<!--THORADAR_IMPORTMAP_START-->'), 'Missing THORADAR_IMPORTMAP_START marker');
  assert.ok(indexHtml.includes('<!--THORADAR_IMPORTMAP_END-->'), 'Missing THORADAR_IMPORTMAP_END marker');
  const headStart = indexHtml.indexOf('<head>');
  const headEnd = indexHtml.indexOf('</head>');
  const importMapStart = indexHtml.indexOf('<!--THORADAR_IMPORTMAP_START-->');
  const importMapEnd = indexHtml.indexOf('<!--THORADAR_IMPORTMAP_END-->');
  const firstDynamicImport = indexHtml.indexOf('import(');
  const firstModuleScript = indexHtml.indexOf('type="module"');
  const mainScriptIdx = indexHtml.indexOf('<script id="main-script" type="module"');
  assert.ok(importMapStart > headStart && importMapEnd < headEnd,
    'Importmap marker block must live inside <head>');
  assert.ok(firstDynamicImport > importMapEnd,
    'Importmap must strictly precede the first dynamic import() in index.html');
  assert.ok(firstModuleScript > importMapEnd && importMapEnd < mainScriptIdx,
    'Importmap must strictly precede the first type="module" script and #main-script');
  const importMapBlock = indexHtml.slice(importMapStart, importMapEnd);
  const importMapMatch = importMapBlock.match(/<script type="importmap">([\s\S]*?)<\/script>/);
  assert.ok(importMapMatch, 'Missing <script type="importmap"> inside THORADAR_IMPORTMAP markers');
  const importMap = JSON.parse(importMapMatch[1]);
  const appJsVer = indexHtml.match(/src="\.\/assets\/app\.js\?v=([^"]+)"/)?.[1];
  const appCssVer = indexHtml.match(/href="\.\/assets\/app\.css\?v=([^"]+)"/)?.[1];
  const embeddedBootMatch = indexHtml.match(/<script id="thoradar-boot" type="application\/json">([\s\S]*?)<\/script>/);
  const embeddedBoot = JSON.parse(embeddedBootMatch[1]);
  assert.ok(appJsVer && appJsVer === appCssVer && appJsVer === embeddedBoot.release_id,
    'index.html app.css, app.js and embedded boot release_id must match');
  const expectedSubmodules = [
    './assets/catalog.js',
    './assets/i18n.js',
    './assets/personal.js',
    './assets/radar.js',
    './assets/reader.js'
  ];
  assert.deepEqual(Object.keys(importMap.imports || {}).sort(), expectedSubmodules);
  for (const mod of expectedSubmodules) {
    assert.equal(importMap.imports[mod], `${mod}?v=${appJsVer}`, `Importmap mismatch for ${mod}`);
  }
  console.log('[PASS] a) index.html boot markers, importmap (5 modules), dual beian & SW retirement');

  // (b) Dead-code removal guardrails (no heavy locks, no curated UI/filter residue, no journal_meta/journal_ids)
  const sourcesByName = Object.fromEntries(
    ['app', 'catalog', 'i18n', 'personal', 'radar', 'reader'].map(n => [
      n, fs.readFileSync(path.join(REPO_ROOT, 'assets', `${n}.js`), 'utf8')
    ])
  );
  for (const forbidden of [
    'withReaderLock', 'openRevisions', 'navigator.locks', 'waitForVisibility',
    'missingRevisions', 'applyReaderChange', 'attemptChange', 'readerRevision',
    'mergeReaderState', 'commitStorage'
  ]) {
    assert.ok(!sourcesByName.personal.includes(forbidden), `personal.js must not contain ${forbidden}`);
  }
  for (const forbidden of ['withReaderLock', 'commitReaderView', 'mergeViewState']) {
    assert.ok(!sourcesByName.app.includes(forbidden), `app.js must not contain ${forbidden}`);
  }
  assert.ok(sourcesByName.app.includes("addEventListener('storage'"), 'app.js must listen to cross-tab storage events');
  for (const [mod, src] of Object.entries(sourcesByName)) {
    assert.ok(!/\bcurated\b|curatedOnly|仅看精选|list\.pick|detail\.curated/.test(src),
      `assets/${mod}.js must not contain legacy curated code or i18n keys`);
    assert.ok(!/\b(journal_meta|journal_ids|journalMeta|journalIds)\b/.test(src),
      `assets/${mod}.js must not reference legacy journal_meta/journal_ids`);
  }
  const allAssetsEntries = [
    ...Object.entries(sourcesByName).map(([mod, src]) => [`assets/${mod}.js`, src]),
    ['assets/app.css', appCss]
  ];
  for (const [assetName, src] of allAssetsEntries) {
    for (const forbidden of [
      'runDeepReview', 'testAIConnection', '#api-form', 'api-form', 'deep-review',
      'thoradar.ai.v1', 'thoradar.deepreview.v1', 'loadAIConfig', 'saveAIConfig',
      'validateApiBaseUrl', 'connectionTests', '.deep-box', '.deep-block', '#api-status', '#api-on-disk'
    ]) {
      assert.ok(!src.includes(forbidden), `${assetName} must not contain removed deep-review/BYOK residue: ${forbidden}`);
    }
  }
  console.log('[PASS] b) slim frontend guardrails: zero heavy locks, zero curated/BYOK deep-review residue, zero journal_meta/journal_ids');

  // (c) i18n strict key parity + 6 official directions verbatim match + 11 STORAGE_KEYS
  const zhKeys = new Set(Object.keys(DICT.zh));
  const enKeys = new Set(Object.keys(DICT.en));
  const missingInEn = [...zhKeys].filter(k => !enKeys.has(k));
  const missingInZh = [...enKeys].filter(k => !zhKeys.has(k));
  assert.deepEqual(missingInEn, [], `Keys missing in EN: ${missingInEn.join(', ')}`);
  assert.deepEqual(missingInZh, [], `Keys missing in ZH: ${missingInZh.join(', ')}`);
  assert.ok(zhKeys.size >= 100, `Expected rich i18n dictionary, got ${zhKeys.size} keys`);
  assert.equal(t('list.window', { days: 7, shown: 10, total: 20 }, 'en'), '7d · 10 / 20 papers');
  for (const k of zhKeys) {
    assert.ok(!/^(detail\.deep|prefs\.api|ai\.)/.test(k), `i18n must not contain removed BYOK/deep-review key: ${k}`);
  }
  assert.deepEqual(
    OFFICIAL_DIRECTIONS.map(d => d.id),
    ['nodule_early', 'lung_surg_periop', 'lung_advanced_sclc', 'esophageal', 'mediastinal_pleural', 'basic_translational']
  );

  const requiredLsKeys = [
    'thoradar.lang.v1', 'thoradar.collections.v1', 'thoradar.myjournals.v1',
    'thoradar.journals.ext.v1', 'thoradar.sectors.v2', 'thoradar.topics.v1',
    'thoradar.sectorcls.v1', 'thoradar.topicruns.v1',
    'thoradar.poolcache.v1', 'thoradar.poolview.v1', 'thoradar.view.v1'
  ];
  const personalVals = new Set(Object.values(STORAGE_KEYS));
  for (const k of requiredLsKeys) {
    assert.ok(personalVals.has(k), `Missing required localStorage key: ${k}`);
  }
  assert.equal(personalVals.has('thoradar.ai.v1'), false, 'STORAGE_KEYS must not contain thoradar.ai.v1');
  assert.equal(personalVals.has('thoradar.deepreview.v1'), false, 'STORAGE_KEYS must not contain thoradar.deepreview.v1');
  console.log(`[PASS] c) i18n strict key parity (${zhKeys.size} paired keys), 6 directions & 11 STORAGE_KEYS`);

  // (d) CatalogEngine boot (without journal_meta/journal_ids/curated), incremental shard load, race guard, retry & facets
  const rawBoot = readJson(path.join(SAMPLE_DIR, 'boot.json'));
  const boot = structuredClone(rawBoot);
  delete boot.journal_meta;
  delete boot.journal_ids;
  if (Array.isArray(boot.papers)) {
    for (const p of boot.papers) delete p.curated;
  }
  assert.equal(validBoot(boot), true, 'Slim boot without journal_meta/journal_ids/curated must pass validBoot');

  const isV3Sample = Array.isArray(boot.directions) && boot.directions.length === 6;
  const count1d = boot.manifest.index_shards['1d'].count;
  const count7d = boot.manifest.index_shards['7d'].count;
  const count30d = boot.manifest.index_shards['30d'].count;
  const count90d = boot.manifest.index_shards['90d'].count;
  const totalExpected = boot.manifest.total_papers;
  assert.equal(count1d + count7d + count30d + count90d, totalExpected);

  const { fetcher, calls } = makeSampleFetcher();
  const catalog = new CatalogEngine(boot, fetcher);

  if (isV3Sample) {
    assert.deepEqual(
      catalog.getDirections().map(d => d.id),
      ['nodule_early', 'lung_surg_periop', 'lung_advanced_sclc', 'esophageal', 'mediastinal_pleural', 'basic_translational']
    );
    assert.equal(catalog.journalCatalog.length, 208, 'v3 boot must expose 208 journal_catalog items');
    assert.equal(catalog.journalCatalog.filter(j => j.pool === 'official').length, 103, 'Official core pool must have 103 journals');
    assert.equal(catalog.journalCatalog.filter(j => j.pool === 'extension').length, 105, 'Extension pool must have 105 journals');
  }

  // Zero-request boot check
  assert.equal(catalog.items.length, count1d);
  if (count1d > 0) {
    assert.ok(boot.first_detail?.id, 'Non-empty 1d boot must carry first_detail');
    assert.ok(catalog.getCachedDetail(boot.first_detail.id), 'first_detail must be cached at boot');
    const firstDetailLoaded = await catalog.loadDetail(boot.papers[0]);
    assert.equal(firstDetailLoaded.id, boot.first_detail.id);
  }
  assert.equal(calls.length, 0, 'Boot 1d + first_detail should make 0 network calls');

  // Incremental shard fetch: 1 -> 7 only fetches 7d.json
  await catalog.ensureWindow(7);
  assert.deepEqual(calls, ['./data/v2/index/7d.json']);
  assert.equal(catalog.items.length, count1d + count7d);

  // Generation race guard, partial failure retry & windowStatus
  let resolveSlow;
  const slow7dPromise = new Promise(res => { resolveSlow = res; });
  const raceCatalog = new CatalogEngine(boot, async url => {
    if (url.includes('7d.json')) return slow7dPromise;
    if (url.includes('30d.json')) throw new Error('simulated 30d failure');
    return readJson(path.join(SAMPLE_DIR, url.replace(/^\.\/data\/v2\//, '')));
  });
  const p7 = raceCatalog.ensureWindow(7);
  const p90 = raceCatalog.ensureWindow(90);
  assert.deepEqual(windowStatus(90, raceCatalog.windowGeneration, raceCatalog.loadedShards),
    { shardLoading: true, failedShards: [] });
  resolveSlow(readJson(path.join(SAMPLE_DIR, 'index/7d.json')));
  const [res7, res90] = await Promise.all([p7, p90]);
  assert.equal(res7.stale, true, 'Older generation request must be marked stale');
  assert.equal(res90.stale, false, 'Latest generation request must not be stale');
  assert.equal(windowStatus(90, raceCatalog.windowGeneration, raceCatalog.loadedShards, res7), null);
  assert.deepEqual(res90.failed, ['30d'], 'Only failed 30d shard should be reported');
  assert.equal(raceCatalog.items.length, count1d + count7d + count90d, 'Already-loaded shards must not be discarded');

  const retriedUrls = [];
  const retryRes = await raceCatalog.retryFailedShards(async url => {
    retriedUrls.push(url);
    return readJson(path.join(SAMPLE_DIR, url.replace(/^\.\/data\/v2\//, '')));
  });
  assert.deepEqual(retriedUrls, ['./data/v2/index/30d.json'], 'Retry must fetch only failed shards');
  assert.equal(retryRes.failed.length, 0);
  assert.equal(raceCatalog.items.length, totalExpected);

  // Load remaining 30d & 90d on main catalog
  calls.length = 0;
  await catalog.ensureWindow(90);
  assert.deepEqual(calls.sort(), ['./data/v2/index/30d.json', './data/v2/index/90d.json']);
  assert.equal(catalog.items.length, totalExpected, `Merged 1d+7d+30d+90d must equal ${totalExpected}`);
  assert.equal(new Set(catalog.items.map(x => x.id)).size, totalExpected, 'Zero duplicate IDs');

  // Deterministic ordering & monotonic 1..90d window
  const all90 = catalog.query({ days: 90 });
  assert.equal(all90.items.length, totalExpected);
  for (let i = 1; i < all90.items.length; i++) {
    const prev = all90.items[i - 1];
    const curr = all90.items[i];
    if (prev.briefing_date !== curr.briefing_date) {
      assert.ok(prev.briefing_date > curr.briefing_date, 'briefing_date must be descending');
    } else if (prev.score_total !== curr.score_total) {
      assert.ok(prev.score_total > curr.score_total, 'score_total must be descending within date');
    } else {
      assert.ok(prev.id < curr.id, 'id must be ascending tie-breaker');
    }
  }
  let prevLen = 0;
  for (const d of [1, 2, 3, 5, 7, 14, 21, 30, 45, 60, 90]) {
    const qd = catalog.query({ days: d });
    assert.ok(qd.items.length >= prevLen, `days=${d} count must be monotonic`);
    prevLen = qd.items.length;
  }

  // Exclude-self facets & 6-direction exclusivity
  const dirs = catalog.getDirections();
  const primaryCat = dirs[0].id;
  const qPrimary = catalog.query({ days: 90, category: primaryCat });
  assert.equal(qPrimary.facets.category[primaryCat], qPrimary.items.length);
  assert.equal(Object.values(qPrimary.facets.category).reduce((a, b) => a + b, 0), totalExpected);
  assert.equal(Object.values(qPrimary.facets.tier).reduce((a, b) => a + b, 0), qPrimary.items.length);
  if (isV3Sample) {
    assert.equal(Object.keys(all90.facets.category).length, 6, 'v3 sample must contain exactly 6 official directions');
    assert.equal(all90.facets.category.pulm || 0, 0, 'v3 official sample must exclude non-oncologic pulm records');
  }

  // Filter combinations & exclude-self tier check
  const qTierS = catalog.query({ days: 90, tiers: new Set(['S']) });
  assert.equal(qTierS.facets.tier.S, qTierS.items.length);
  assert.ok((qTierS.facets.tier.A || 0) > 0, 'Exclude-self tier facet must preserve A count');

  const firstPmid = all90.items[0].pmid;
  const readSample = new Set([all90.items[0].id, all90.items[1].id]);
  const savedSample = new Set([all90.items[0].id]);
  const combos = [
    { days: 1 }, { days: 7 }, { days: 14 }, { days: 30 }, { days: 90 },
    { days: 90, studyType: 'rct' }, { days: 90, studyType: 'cohort' },
    { days: 90, studyType: 'review' }, { days: 90, studyType: 'basic' },
    { days: 90, studyType: 'nct' }, { days: 90, studyType: 'other' },
    { days: 90, kinds: ['rct', 'cohort'] },
    { days: 90, category: dirs[0].id, studyType: 'rct' },
    { days: 90, category: dirs[1].id, tiers: new Set(['A', 'B']) },
    { days: 90, category: dirs[2].id, search: 'lung' },
    { days: 90, category: dirs[3].id, search: 'cancer' },
    { days: 90, category: dirs[4 % dirs.length].id },
    { days: 90, category: dirs[5 % dirs.length].id, studyType: 'basic' },
    { days: 90, journal: 'J Thorac Oncol' },
    { days: 90, sources: ['j thorac oncol', 'lung cancer'] },
    { days: 90, search: firstPmid },
    { days: 90, search: 'NCT' },
    { days: 90, search: 'osimertinib' },
    { days: 90, search: '肺癌' },
    { days: 30, tiers: new Set(['S', 'A']), studyType: 'rct' },
    { days: 45, unread: true, readIds: readSample },
    { days: 90, saved: true, savedIds: savedSample },
    { days: 90, personalJournalKeys: new Set(['J THORAC ONCOL', 'LUNG CANCER']) },
    { days: 90, personalDirs: [{ id: 'd0', name: 'EGFR', terms: ['egfr'] }] },
    { days: 90, sortBy: 'score' },
    { days: 90, tiers: new Set([]) },
    { days: 90, search: 'zzzz_no_such_keyword_999' }
  ];
  for (const c of combos) {
    const r = catalog.query(c);
    assert.ok(r.items.length <= r.totalInWindow);
    const catFacetSum = Object.values(r.facets.category).reduce((a, b) => a + b, 0);
    if (!c.category && !c.personalDirs) assert.equal(catFacetSum, r.items.length);
  }
  assert.equal(catalog.query({ days: 90, search: firstPmid }).items[0].pmid, firstPmid);
  assert.equal(catalog.query({ days: 90, tiers: new Set([]) }).items.length, 0);
  assert.equal(catalog.query({ days: 90, saved: true, savedIds: savedSample }).items.length, 1);
  console.log(`[PASS] d) ${totalExpected} load, dedup, race guard, retry, 1-90d continuous & ${combos.length} filter assertions`);

  // (e) 90-day query performance benchmark (target p50 < 2.0 ms)
  const benchQueries = [
    { days: 90 },
    { days: 90, category: dirs[0].id, studyType: 'cohort' },
    { days: 90, search: 'nsclc', tiers: new Set(['S', 'A', 'B']) },
    { days: 90, search: 'immunotherapy', studyType: 'rct' },
    { days: 90, sources: ['j thorac oncol'], studyType: 'rct' }
  ];
  for (let w = 0; w < 30; w++) catalog.query(benchQueries[w % benchQueries.length]);
  const timings = [];
  for (let i = 0; i < 200; i++) {
    const t0 = performance.now();
    catalog.query(benchQueries[i % benchQueries.length]);
    timings.push(performance.now() - t0);
  }
  timings.sort((a, b) => a - b);
  const p50 = timings[Math.floor(timings.length * 0.5)];
  const p95 = timings[Math.floor(timings.length * 0.95)];
  console.log(`[BENCH] e) 90d ${totalExpected}-paper query: p50=${p50.toFixed(3)} ms, p95=${p95.toFixed(3)} ms`);
  assert.ok(p50 < 2.0, `Expected 90d p50 < 2.0 ms, got ${p50.toFixed(3)} ms`);

  // (f) Paused protection (live + synthetic), URL sanitization, empty-journal/deterministic-dir & empty-translation fallback
  const pausedPapers = all90.items.filter(p => p.paused === true);
  for (const pp of pausedPapers) {
    const det = await catalog.loadDetail(pp);
    assert.ok(det && det.paused === true, `Detail missing or unpaused for ${pp.id}`);
    for (const k of ['pico_p_zh', 'pico_ic_zh', 'results_zh', 'conclusion_zh', 'pico_p_en', 'pico_ic_en', 'results_en', 'conclusion_en']) {
      assert.equal(det[k], '', `Paused paper ${pp.id} must have empty ${k}`);
    }
    const tampered = { ...det, pico_p_zh: 'LEAK', results_en: 'LEAK' };
    assert.deepEqual(buildDetailModel(pp, tampered, 'zh').sections, []);
    assert.deepEqual(buildDetailModel(pp, tampered, 'en').sections, []);
  }
  const synPaused = {
    ...(all90.items[0] || { id: '999999', title_en: 'Synthetic', title_zh: '测试' }),
    paused: true,
    status_kind: 'retracted',
    status_note: '测试撤稿警示',
    status_note_en: 'Synthetic retraction notice'
  };
  const synTampered = {
    id: synPaused.id, paused: true,
    status: { kind: 'retracted', note: '测试撤稿警示', notice_pmid: '', notice_ref: '', impact_known: false },
    pico_p_zh: 'LEAK', pico_ic_zh: 'LEAK', results_zh: 'LEAK', conclusion_zh: 'LEAK',
    pico_p_en: 'LEAK', pico_ic_en: 'LEAK', results_en: 'LEAK', conclusion_en: 'LEAK'
  };
  assert.equal(isPausedPaper(synPaused, synTampered), true);
  assert.deepEqual(buildDetailModel(synPaused, synTampered, 'zh').sections, []);
  assert.deepEqual(buildDetailModel(synPaused, synTampered, 'en').sections, []);

  // Malformed source URL fallback
  const urlPaper = all90.items.find(p => /^NCT\d{8}$/.test(p.nct_id)) || all90.items[0];
  for (const badUrl of ['invalid:', 'https://', 'http://bad host/', 'https://bad%20host/', 'https://bad\thost/']) {
    const model = buildDetailModel(urlPaper, { url: badUrl, trial_url: badUrl });
    assert.equal(model.paperUrl, `https://pubmed.ncbi.nlm.nih.gov/${urlPaper.pmid}/`);
    if (urlPaper.nct_id) assert.equal(model.trialUrl, `https://clinicaltrials.gov/study/${urlPaper.nct_id}`);
    const html = renderFolio({ paper: { ...urlPaper, pmid: 'bad', nct_id: 'bad' }, detail: { url: badUrl } });
    assert.doesNotMatch(html, /href=""|>PubMed |>PMID |clinicaltrials\.gov/);
  }

  // Empty personal journals Set yields 0 & deterministic personal dir match independent of detailCache
  assert.equal(catalog.query({ days: 90, personalJournalKeys: new Set() }).items.length, 0);
  const testDir = [{ id: 'p_det', name: 'EGFR', terms: ['egfr'] }];
  const freshCat = new CatalogEngine(boot, fetcher);
  await freshCat.ensureWindow(90);
  const beforeDetailIds = freshCat.query({ days: 90, personalDirs: testDir, personalDirId: 'p_det' }).items.map(x => x.id);
  const probePaper = freshCat.items.find(x => !beforeDetailIds.includes(x.id))?.raw;
  if (probePaper) {
    freshCat.detailCache.set(probePaper.id, { id: probePaper.id, paused: false, results_en: 'egfr injected only' });
    const afterDetailIds = freshCat.query({ days: 90, personalDirs: testDir, personalDirId: 'p_det' }).items.map(x => x.id);
    assert.deepEqual(afterDetailIds, beforeDetailIds);
  }

  // Empty translation fallback
  const emptyZhPaper = { ...all90.items[0], title_zh: '', study_type_zh: '', zone_zh: '' };
  assert.equal(displayTitle(emptyZhPaper, 'zh'), emptyZhPaper.title_en);
  assert.equal(buildDetailModel(emptyZhPaper, { abstract_zh: '', abstract_en: 'EN abstract' }, 'zh').abstract, 'EN abstract');
  console.log(`[PASS] f) ${pausedPapers.length} live + 1 synthetic paused guard, URL sanitization & fallback safety`);

  // (g) Index/detail validation before cache write & cross-shard duplicate rejection
  const shards = ['1d', '7d', '30d', '90d'];
  const indexes = shards.map(k => readJson(path.join(SAMPLE_DIR, 'index', `${k}.json`)));
  assert.equal(validIndex(indexes[1], '7d', boot.manifest), true);
  assert.equal(validIndex({ ...indexes[1], range: '30d' }, '7d', boot.manifest), false);
  assert.equal(validIndex({ ...indexes[1], anchor_date: '2000-01-01' }, '7d', boot.manifest), false);
  assert.equal(validIndex({ ...indexes[1], papers: [...indexes[1].papers, null] }, '7d', boot.manifest), false);

  const valCat = new CatalogEngine(boot);
  const bad7d = await valCat.ensureWindow(7, async () => ({ ...indexes[1], anchor_date: '2000-01-01' }));
  assert.deepEqual(bad7d.failed, ['7d']);
  assert.equal(valCat.loadedShards.has('7d'), false, 'Invalid shard must not be marked loaded');
  const dupPaper = indexes[0].papers[0];
  if (dupPaper && indexes[1].papers.length > 0) {
    const dup7d = structuredClone(indexes[1]);
    dup7d.papers[0].id = dupPaper.id;
    const dupRes = await valCat.ensureWindow(7, async () => dup7d);
    assert.deepEqual(dupRes.failed, ['7d'], 'Cross-shard duplicate must be rejected');
    assert.equal(valCat.loadedShards.has('7d'), false);
  }
  const ok7d = await valCat.ensureWindow(7, async () => indexes[1]);
  assert.deepEqual(ok7d.failed, []);

  // Detail validation rejects invalid payloads without caching
  const targetPaper = all90.items.find(p => p.id !== boot.first_detail?.id) || all90.items[0];
  const dayData = await makeSampleFetcher().fetcher(boot.manifest.days[targetPaper.briefing_date].path);
  const detCat = new CatalogEngine(boot, makeSampleFetcher().fetcher);
  await detCat.ensureWindow(90);
  for (const badDet of [null, {}, { ...dayData, schema: '2' }, { ...dayData, date: '2000-01-01' }, { ...dayData, details: null }]) {
    await assert.rejects(detCat.loadDetail(targetPaper, async () => badDet), /detail/i);
    assert.equal(detCat.getCachedDetail(targetPaper.id), null);
  }
  const loadedDet = await detCat.loadDetail(targetPaper, async () => dayData);
  assert.equal(loadedDet.id, targetPaper.id);
  console.log('[PASS] g) index/detail validation before cache write & cross-shard duplicate guard');

  // (h) Trend radar aggregation & zero per-paper blips
  const radarAll = aggregateTrends(all90.items, { anchorDate: catalog.anchorDate, lang: 'zh', directions: dirs });
  assert.equal(radarAll.sectors.reduce((s, x) => s + x.count, 0), all90.items.length);
  assert.equal(radarAll.sectors.length, dirs.length);
  assert.ok(!('curatedCount' in radarAll.sectors[0]), 'Radar sectors must not emit curatedCount');
  assert.ok(!/blip|paper-dot|scatter/i.test(sourcesByName.radar), 'radar.js must have zero per-paper blip points');
  assert.ok(!/\.blip\b/i.test(appCss), 'app.css must have zero .blip styles');
  console.log(`[PASS] h) trend radar aggregation sum=${totalExpected} (${dirs.length} sectors) & zero blips`);

  // (i) Synchronous localStorage read/write, days clamping, import/export validation & API URL check
  assert.equal(normalizeSavedDays(undefined), 1);
  assert.equal(normalizeSavedDays(0), 1);
  assert.equal(normalizeSavedDays(14), 14);
  assert.equal(normalizeSavedDays(90), 90);
  assert.equal(normalizeSavedDays(180), 90);

  const mockStore = makeMockStorage({
    [STORAGE_KEYS.VIEW]: JSON.stringify({
      v: 1, jcat: '1', gsec: 's_custom', gsecFolded: ['s_custom'], jcatFolded: ['1'],
      tiers: ['S', 'A'], days: 14, dark: false
    })
  });
  assert.equal(saveViewState({ dark: true, days: 30, favs: ['1001'], read: ['1002'] }, mockStore), true);
  const savedView = loadViewState(mockStore);
  assert.equal(savedView.jcat, '1', 'saveViewState must preserve legacy view keys');
  assert.equal(savedView.gsec, 's_custom');
  assert.equal(savedView.dark, true);
  assert.equal(savedView.days, 30);
  assert.deepEqual(savedView.favs, ['1001']);
  assert.deepEqual(savedView.read, ['1002']);

  // Corrupt JSON & storage write failure safety
  const badStore = makeMockStorage({ [STORAGE_KEYS.VIEW]: '{corrupt-json' }, { failSet: true });
  assert.deepEqual(loadViewState(badStore), {});
  assert.equal(saveViewState({ dark: true }, badStore), false);

  // Personal dirs & journals sync round-trip
  const customDirs = [{ id: 't_custom', name: 'SBRT', keys: 'SBRT, SABR' }];
  assert.equal(savePersonalDirs(customDirs, mockStore), true);
  assert.deepEqual(loadPersonalDirs(mockStore), customDirs);
  assert.equal(saveMyJournals({ picks: ['LANCET', 'J THORAC ONCOL'], filterOn: true }, mockStore), true);
  assert.deepEqual(loadMyJournals(catalog.journalCatalog, mockStore), { v: 1, picks: ['LANCET', 'J THORAC ONCOL'], filterOn: true });
  const extList = [{ k: 'CUSTOM J', title: 'Custom Journal', nlm: '' }];
  assert.equal(saveExtJournals({ journals: extList }, mockStore), true);
  assert.deepEqual(loadExtJournals(mockStore), { v: 1, journals: extList });

  // parseImport & requireJournalCatalog
  const journal = catalog.journalCatalog[0];
  const title = `${journal.abbr} Reader`;
  const custom = { k: title.toUpperCase(), title, nlm: '' };
  const baseImport = {
    v: 3, favs: [all90.items[0].id], read: [], dark: false, days: 7, dirs: [],
    myJournals: { v: 1, picks: [journal.abbr, title], filterOn: true },
    extJournals: { v: 1, journals: [custom] }
  };
  const parse = patch => parseImport({ ...baseImport, ...patch }, catalog.journalCatalog);
  for (const field of ['favs', 'read', 'dirs', 'myJournals', 'extJournals', 'lang', 'days', 'dark', 'extra', 'selected']) {
    for (const bad of [null, {}, [null]]) assert.throws(() => parse({ [field]: bad }), field);
  }
  for (const bad of [null, title, 1, { title: '' }, { k: 1 }, { ...custom, nlm: false }]) {
    assert.throws(() => parse({ extJournals: { journals: [bad] } }), /journal/);
  }
  const unique = parse({
    myJournals: { picks: [journal.abbr, journal.abbr.toLowerCase(), title] },
    extJournals: { journals: [custom, custom, { title: journal.title }] }
  });
  assert.deepEqual(unique.myJournals.picks, [journal.abbr.toUpperCase(), custom.k]);
  assert.deepEqual(unique.extJournals.journals, [custom]);
  assert.equal(unique.skipped.length, 3);
  const legacyImport = { v: 1, selected: [title], extra: [title] };
  assert.throws(() => requireJournalCatalog(legacyImport, []), /catalog/);
  assert.deepEqual(parseImport(legacyImport, []).extJournals.journals, [custom]);
  const badPicks = parseImport({ dark: true, myJournals: { picks: ['Unknown'] }, extJournals: { v: 1, journals: [custom] } }, catalog.journalCatalog);
  assert.equal(badPicks.myJournals, undefined);
  assert.equal(badPicks.extJournals, undefined);
  assert.deepEqual(badPicks.unknown, ['Unknown']);
  const partial = parseImport({ extra: [] }, catalog.journalCatalog, [custom], unique.myJournals);
  assert.deepEqual(partial.myJournals.picks, [journal.abbr.toUpperCase()]);
  assert.deepEqual(partial.removed, [custom.k]);

  // sanitizeIds filters malformed/blank entries cleanly
  assert.deepEqual(sanitizeIds([123, ' 456 ', '', '  ', null, undefined, {}, [], NaN, 1.5, '456']), ['123', '456']);

  // buildExportPayload rejects corrupted/inaccessible storage and strips legacy readerRevision
  assert.throws(() => buildExportPayload(catalog.journalCatalog, normalizeSavedDays, 'zh', null), /storage/);
  const brokenExportStore = makeMockStorage({ [STORAGE_KEYS.VIEW]: '{bad-json' });
  assert.throws(() => buildExportPayload(catalog.journalCatalog, normalizeSavedDays, 'zh', brokenExportStore));
  const brokenMyStore = makeMockStorage({ [STORAGE_KEYS.MY_JOURNALS]: 'not-json' });
  assert.throws(() => buildExportPayload(catalog.journalCatalog, normalizeSavedDays, 'zh', brokenMyStore));
  const legacyExportStore = makeMockStorage({
    [STORAGE_KEYS.VIEW]: JSON.stringify({ v: 1, dark: true, days: 14, read: ['101', null, {}], favs: [' 202 '], readerRevision: 9 }),
    [STORAGE_KEYS.MY_JOURNALS]: JSON.stringify({ v: 1, picks: ['Lancet', 'J Thorac Oncol'], filterOn: true, readerRevision: 7 }),
    [STORAGE_KEYS.LANG]: 'en'
  });
  const exported = buildExportPayload(catalog.journalCatalog, normalizeSavedDays, 'zh', legacyExportStore);
  assert.equal(exported.lang, 'en');
  assert.equal(exported.dark, true);
  assert.equal(exported.days, 14);
  assert.deepEqual(exported.read, ['101']);
  assert.deepEqual(exported.favs, ['202']);
  assert.deepEqual(exported.myJournals, { v: 1, picks: ['LANCET', 'J THORAC ONCOL'], filterOn: true });
  assert.ok(!('readerRevision' in exported.myJournals), 'Exported myJournals must strip legacy readerRevision');

  // persistPreferencesBatch short-circuits, rolls back earlier keys on failure, and never mutates lang
  const initialLang = getLang();
  setLang('zh', false);
  for (let failAt = 0; failAt < 5; failAt++) {
    const pre = {
      [STORAGE_KEYS.TOPICS]: JSON.stringify({ version: 1, topics: [{ id: 'old', name: 'Old', keys: 'old' }] }),
      [STORAGE_KEYS.MY_JOURNALS]: JSON.stringify({ v: 1, picks: ['LANCET'], filterOn: false }),
      [STORAGE_KEYS.LANG]: 'zh'
    };
    const disk = new Map(Object.entries(pre));
    let writeCount = 0;
    const flakyStore = {
      getItem: k => (disk.has(k) ? disk.get(k) : null),
      removeItem: k => disk.delete(k),
      setItem(k, v) {
        if (writeCount++ === failAt) throw new Error('QuotaExceededError');
        disk.set(k, String(v));
      }
    };
    const batch = {
      dirs: [{ id: 'new', name: 'New', keys: 'new' }],
      extJournals: { v: 1, journals: [{ k: 'EXT', title: 'Ext', nlm: '' }] },
      myJournals: { v: 1, picks: ['EXT'], filterOn: true },
      view: { dark: true, days: 30 },
      lang: 'en'
    };
    assert.equal(persistPreferencesBatch(batch, flakyStore), false, `Batch must fail at write #${failAt}`);
    assert.deepEqual(Object.fromEntries(disk), pre, `All earlier writes must roll back at write #${failAt}`);
    assert.equal(getLang(), 'zh', 'In-memory lang must stay unchanged when batch fails');
  }
  setLang(initialLang, false);
  console.log('[PASS] i) sync localStorage read/write, export guard & batch rollback');

  // (j) Syntax check all assets/*.js + sw-retire.js
  const assetFiles = fs.readdirSync(path.join(REPO_ROOT, 'assets')).filter(f => f.endsWith('.js'));
  assert.ok(assetFiles.length >= 6);
  for (const f of assetFiles) {
    execFileSync(process.execPath, ['--check', path.join(REPO_ROOT, 'assets', f)], { stdio: 'pipe' });
  }
  execFileSync(process.execPath, ['--check', path.join(REPO_ROOT, 'sw-retire.js')], { stdio: 'pipe' });
  console.log(`[PASS] j) node --check passed for ${assetFiles.length} assets/*.js + sw-retire.js`);

  // (k) Deep-link #pmid=, reader copy/report strip, paused zero-leak brief, connect modal & brand hygiene
  assert.equal(parsePmidHash('#pmid=43241737'), '43241737');
  assert.equal(parsePmidHash('pmid=12345678'), '12345678');
  assert.equal(parsePmidHash('#PMID=987654'), '987654');
  for (const invalidHash of ['', '#', '#pmid=', '#pmid=abc', '#pmid=123abc', '#pmid=123&x=1', '#pmid=-1', '#id=12345', '43241737', null, undefined]) {
    assert.equal(parsePmidHash(invalidHash), null, `parsePmidHash must reject ${String(invalidHash)}`);
  }

  // Normal paper brief (ZH + EN)
  const sampleNormal = boot.papers[0] || all90.items.find(p => !p.paused);
  const sampleNormalDetail = sampleNormal.id === boot.first_detail?.id
    ? boot.first_detail
    : await catalog.loadDetail(sampleNormal);
  const briefZh = buildPaperBriefText(sampleNormal, sampleNormalDetail, 'zh');
  assert.ok(briefZh.includes('【Thoradar】'), 'ZH brief must start with 【Thoradar】');
  assert.ok(briefZh.includes(`https://thoradar.online/#pmid=${sampleNormal.pmid}`), 'ZH brief must include canonical #pmid link');
  assert.ok(briefZh.includes(`https://pubmed.ncbi.nlm.nih.gov/${sampleNormal.pmid}/`), 'ZH brief must include PubMed link');
  assert.ok(briefZh.includes('要点：'), 'Normal ZH brief with detail must include key point');
  const briefEn = buildPaperBriefText(sampleNormal, sampleNormalDetail, 'en');
  assert.ok(briefEn.includes('[Thoradar]'), 'EN brief must include [Thoradar]');
  assert.ok(briefEn.includes(`https://thoradar.online/#pmid=${sampleNormal.pmid}`), 'EN brief must include canonical #pmid link');
  assert.ok(briefEn.includes('Key point:'), 'Normal EN brief with detail must include key point');

  // Paused paper brief: STRICT zero leak even when detail contains tampered interpretation/abstract
  const pausedForBrief = {
    id: '88888888',
    pmid: '88888888',
    briefing_date: '2026-12-27',
    journal_abbr: 'Lung Cancer',
    tier: 'C',
    title_zh: '停读测试标题',
    title_en: 'Paused Test Title',
    paused: true,
    status_kind: 'retracted',
    status_note: '该文已撤稿，请核对撤稿声明',
    status_note_en: 'Retracted — check notice'
  };
  const tamperedBriefDetail = {
    id: '88888888',
    paused: true,
    notice_url: 'https://pubmed.ncbi.nlm.nih.gov/99999999/',
    status: { kind: 'retracted', note: '该文已撤稿，请核对撤稿声明', impact_known: false },
    pico_p_zh: 'LEAK_PICO_P',
    pico_ic_zh: 'LEAK_PICO_IC',
    results_zh: 'LEAK_RESULTS_ZH',
    conclusion_zh: 'LEAK_CONCLUSION_ZH',
    pico_p_en: 'LEAK_PICO_P_EN',
    results_en: 'LEAK_RESULTS_EN',
    conclusion_en: 'LEAK_CONCLUSION_EN',
    abstract_zh: 'LEAK_ABSTRACT_ZH',
    abstract_en: 'LEAK_ABSTRACT_EN'
  };
  for (const lang of ['zh', 'en']) {
    const pausedBrief = buildPaperBriefText(pausedForBrief, tamperedBriefDetail, lang);
    assert.ok(pausedBrief.includes('[Thoradar]'), `Paused brief (${lang}) must carry [Thoradar]`);
    assert.ok(pausedBrief.includes('https://pubmed.ncbi.nlm.nih.gov/88888888/'), `Paused brief (${lang}) must carry PubMed URL`);
    assert.ok(pausedBrief.includes('https://pubmed.ncbi.nlm.nih.gov/99999999/'), `Paused brief (${lang}) must carry notice URL`);
    assert.ok(!pausedBrief.includes('LEAK_'), `Paused brief (${lang}) MUST NOT leak any interpretation or abstract`);
    assert.ok(!pausedBrief.includes('要点：') && !pausedBrief.includes('Key point:'), `Paused brief (${lang}) must not emit takeaway line`);
  }

  // P0-2 regression: index retracted + detail ok must STILL be paused with zero leak & retracted status preserved
  const indexRetracted = {
    id: '77777777', pmid: '77777777', briefing_date: '2026-12-27',
    journal_abbr: 'Thorax', tier: 'B', title_zh: '索引撤稿测试', title_en: 'Index Retracted Test',
    paused: false, status_kind: 'retracted', status_note: '索引侧已标记撤稿'
  };
  const detailSaysOk = {
    id: '77777777', paused: false,
    status: { kind: 'ok', note: '', impact_known: true },
    pico_p_zh: 'LEAK_SHOULD_NOT_APPEAR', results_zh: 'LEAK_RESULTS', results_en: 'LEAK_RESULTS_EN'
  };
  assert.equal(isPausedPaper(indexRetracted, detailSaysOk), true, 'Index retracted must NOT be masked by detail ok');
  assert.equal(resolveStatusMeta(indexRetracted, detailSaysOk, 'zh').kind, 'retracted');
  assert.deepEqual(buildDetailModel(indexRetracted, detailSaysOk, 'zh').sections, []);
  const maskedAttemptBrief = buildPaperBriefText(indexRetracted, detailSaysOk, 'zh');
  assert.ok(maskedAttemptBrief.includes('已撤稿') && !maskedAttemptBrief.includes('LEAK_'));
  // Confirmed correction (detail confirms impact_known=true) must remain readable
  assert.equal(
    isPausedPaper(
      { id: '77777778', paused: false, status_kind: 'corrected' },
      { id: '77777778', paused: false, status: { kind: 'corrected', impact_known: true } }
    ),
    false,
    'Confirmed-impact correction should remain readable'
  );

  // P2 regression: English abbreviations (vs., et al., Fig.) must not prematurely truncate sentence
  const abbrPaper = {
    id: '66666666', pmid: '66666666', briefing_date: '2026-12-27',
    journal_abbr: 'J Clin Oncol', tier: 'A', title_en: 'Abbreviation Sentence Test', paused: false, status_kind: 'ok'
  };
  const abbrDetail = {
    id: '66666666', paused: false, status: { kind: 'ok', impact_known: true },
    results_en: 'Median OS was 16.0 months vs. 12.0 months (HR 0.77, P = 0.011; Smith et al. Fig. 2). Follow-up continues.'
  };
  const abbrBriefEn = buildPaperBriefText(abbrPaper, abbrDetail, 'en');
  assert.ok(abbrBriefEn.includes('vs. 12.0 months (HR 0.77, P = 0.011; Smith et al. Fig. 2).'),
    `English vs./et al./Fig. must not truncate takeaway early: ${abbrBriefEn}`);
  assert.ok(!abbrBriefEn.includes('Follow-up continues.'), 'Takeaway must still stop at first full sentence');

  // Issue report template (ZH + EN)
  const repZh = buildIssueReportText(sampleNormal, 'zh');
  assert.ok(repZh.startsWith(`[Thoradar 报错] PMID:${sampleNormal.pmid} | ${sampleNormal.journal_abbr} | ${sampleNormal.briefing_date} | `));
  const repEn = buildIssueReportText(sampleNormal, 'en');
  assert.ok(repEn.startsWith(`[Thoradar Report] PMID:${sampleNormal.pmid} | ${sampleNormal.journal_abbr} | ${sampleNormal.briefing_date} | `));

  // P0-1 regression: Weekly/Monthly report summarizer handles nested status.kind='unknown', status.stale=true, and prioritizes paused/degraded
  assert.equal(isStaleReportPaper({ status: { kind: 'unknown' } }), true);
  assert.equal(isStaleReportPaper({ status: { stale: true, kind: 'ok' } }), true);
  const syntheticReport = summarizeReportPayload({
    period: '周报（测试）',
    period_start: '2026-12-14',
    period_end: '2026-12-20',
    generated_at: '2026-12-21 00:15',
    count: 6,
    papers: [
      { id: 'pmid_101', pmid: '101', category: 'esophageal', score_total: 90, briefing_date: '2026-12-20', status: { kind: 'retracted', impact_known: false }, publish_state: 'degraded' },
      { id: 'pmid_102', pmid: '102', category: 'esophageal', score_total: 95, briefing_date: '2026-12-20', publish_state: 'degraded' },
      { id: 'pmid_105', pmid: '105', category: 'esophageal', score_total: 92, briefing_date: '2026-12-20', status: { kind: 'unknown' }, publish_state: 'full' },
      { id: 'pmid_106', pmid: '106', category: 'esophageal', score_total: 91, briefing_date: '2026-12-20', status: { stale: true, kind: 'ok' }, publish_state: 'full' },
      { id: 'pmid_103', pmid: '103', category: 'nodule_early', score_total: 70, briefing_date: '2026-12-19', status: { kind: 'ok', impact_known: true }, publish_state: 'full' },
      { id: 'pmid_104', pmid: '104', category: 'lung_advanced_sclc', score_total: 80, briefing_date: '2026-12-20', status: { kind: 'ok', impact_known: true }, publish_state: 'full' }
    ]
  });
  assert.equal(syntheticReport.pausedCount, 2, 'retracted + publish_state=degraded must be counted as paused');
  assert.equal(syntheticReport.staleCount, 2, 'nested status.kind=unknown + status.stale=true must be counted as stale');
  assert.deepEqual(syntheticReport.topPapers.map(p => p.pmid), ['104', '103']);

  // Reader folio carries copy-link / copy-brief / report-issue / mobile back-to-list buttons, results-first order, collapsed abstract & zero deep-review UI
  const sampleFolioHtml = renderFolio({ paper: sampleNormal, detail: sampleNormalDetail, list: [sampleNormal], lang: 'zh' });
  const samplePausedFolioHtml = renderFolio({ paper: pausedForBrief, detail: tamperedBriefDetail, list: [pausedForBrief], lang: 'zh' });
  assert.ok(sampleFolioHtml.includes('data-act="copy-link"'), 'Reader folio must render copy-link button');
  assert.ok(sampleFolioHtml.includes('data-act="copy-brief"'), 'Reader folio must render copy-brief button');
  assert.ok(sampleFolioHtml.includes('data-act="report-issue"'), 'Reader folio must render report-issue button');
  assert.ok(sampleFolioHtml.includes('data-act="back-to-list"'), 'Reader folio must render mobile back-to-list button');
  assert.ok(sampleFolioHtml.includes('class="sources-sep"'), 'Reader folio must render .sources-sep separator');
  assert.ok(!sampleFolioHtml.includes('deep-box') && !sampleFolioHtml.includes('deep-review'), 'Reader folio must NOT render deep-review UI');
  assert.ok(sampleFolioHtml.includes('<details class="abs-fold">'), 'Normal paper abstract must be collapsed by default');
  assert.ok(samplePausedFolioHtml.includes('<details class="abs-fold" open>'), 'Paused paper original abstract must auto-expand with notice');
  assert.ok(!samplePausedFolioHtml.includes('LEAK_PICO') && !samplePausedFolioHtml.includes('LEAK_RESULTS'), 'Paused paper folio must leak zero interpretation');
  // Results-first order & duplicate prefix stripping + study protocol badge
  const sampleModel = buildDetailModel(sampleNormal, sampleNormalDetail, 'zh');
  if (sampleModel.sections.length >= 2) {
    assert.equal(sampleModel.sections[0].key, 'results', 'Reader sections must place key results first');
    assert.ok(!/^(结果|研究问题|设计|作者结论)[：:]/.test(sampleModel.sections[0].text), 'Duplicate section prefix must be stripped');
  }
  assert.equal(stripSectionPrefix('研究问题：测试内容'), '测试内容');
  assert.equal(stripSectionPrefix('Results: 12 vs 8 months'), '12 vs 8 months');
  const protoPaper = { study_type_zh: '前瞻性单臂临床试验（研究方案）', study_type_en: 'Prospective trial protocol', title_zh: 'OSCA研究方案' };
  assert.equal(isProtocolPaper(protoPaper), true);
  assert.equal(displayStudyBadge(protoPaper, 'zh'), '研究方案');
  assert.equal(displayStudyBadge(protoPaper, 'en'), 'Protocol');
  // Streamlined mobile & desktop architecture guardrails
  assert.ok(!sourcesByName.app.includes('type="range"'), 'Masthead must not render 1-90 continuous range slider');
  assert.ok(sourcesByName.app.includes('pushState') && sourcesByName.app.includes('popstate'), 'Mobile reader must wire history pushState/popstate back navigation');
  assert.ok(sourcesByName.app.includes("connectTab: 'reports'"), 'Reports & RSS must be the default first tab in Reports & Subscribe modal');
  assert.ok(sourcesByName.app.indexOf("['reports', 'connect.tabReports']") < sourcesByName.app.indexOf("['connect', 'connect.tabConnect']"),
    'Reports & RSS tab must precede AI & Agent tab');
  assert.ok(appCss.includes('body.mobile-reading') && !appCss.includes('.deck .instrument{order:-1}'),
    'Mobile must switch cleanly between full-page stream and full-screen reader');
  assert.ok(/\.modal-tabs\{[^}]*overflow-y:hidden/.test(appCss), '.modal-tabs must hide stray vertical scrollbar');

  // Personal settings tab 3 renders saved + export/import only (zero #api-form)
  const prefsSettingsHtml = renderPreferencesView({ tab: 2, lang: 'zh', favIds: [], catalog });
  assert.ok(prefsSettingsHtml.includes('data-act="export"') && prefsSettingsHtml.includes('data-act="import"'),
    'Personal settings tab must keep export/import backup controls');
  assert.ok(!prefsSettingsHtml.includes('api-form') && !prefsSettingsHtml.includes('test-api'),
    'Personal settings tab must NOT render #api-form or test-api');

  // Subscribe & Connect (Agent-native 2-tab modal): unified llms.txt entry + 2 one-click Agent prompts + RSS + zero maintainer CLI noise
  assert.ok(indexHtml.includes('rel="alternate" type="text/markdown"') && indexHtml.includes('href="./llms.txt"'),
    'index.html head must advertise llms.txt via <link rel="alternate" type="text/markdown">');
  assert.ok(indexHtml.includes('rel="alternate" type="application/rss+xml"') && indexHtml.includes('href="./feed.xml"'),
    'index.html head must advertise feed.xml via <link rel="alternate" type="application/rss+xml">');
  assert.ok(DICT.zh['connect.pushPrompt'].includes('https://thoradar.online/llms.txt')
    && DICT.zh['connect.pushPrompt'].includes('8:00')
    && DICT.zh['connect.askPrompt'].includes('https://thoradar.online/llms.txt'),
    'ZH Agent prompts must point to unified https://thoradar.online/llms.txt entry');
  assert.ok(DICT.en['connect.pushPrompt'].includes('https://thoradar.online/llms.txt')
    && DICT.en['connect.pushPrompt'].includes('8:00 AM')
    && DICT.en['connect.askPrompt'].includes('https://thoradar.online/llms.txt'),
    'EN Agent prompts must point to unified https://thoradar.online/llms.txt entry');
  assert.ok(sourcesByName.app.includes("['connect', 'connect.tabConnect']")
    && sourcesByName.app.includes("['reports', 'connect.tabReports']")
    && !sourcesByName.app.includes('connect.tabAi')
    && !sourcesByName.app.includes('connect.tabPush'),
    'Connect modal must be consolidated into exactly 2 tabs (connect + reports)');
  assert.ok(sourcesByName.app.includes('/llms.txt') && sourcesByName.app.includes('/feed.xml')
    && sourcesByName.app.includes('class="push-guide"'),
    'Connect modal must expose llms.txt, feed.xml, and collapsible developer endpoints');
  assert.ok(!sourcesByName.app.includes('setup_push.py')
    && !sourcesByName.i18n.includes('setup_push.py')
    && !sourcesByName.i18n.includes('16 位授权码')
    && !sourcesByName.i18n.includes('飞书群加 RSS 机器人'),
    'Public frontend must stay free of maintainer CLI commands, SMTP auth-code tutorials, and retired Feishu RSS hints');

  // HTML + frontend entry points for Subscribe & Connect modal + zero 金雷达 / 胸科雷达 / ThorRadar brand residue
  assert.ok(indexHtml.includes('data-act="connect"'), 'index.html must contain data-act="connect" trigger');
  assert.ok(indexHtml.includes('id="connect-modal"'), 'index.html must contain #connect-modal dialog backdrop');
  assert.ok(sourcesByName.app.includes("iconBtn('rss', 'connect'"), 'Top bar must expose rss icon connect button');
  const frontendSurface = indexHtml + appCss + Object.values(sourcesByName).join('\n');
  assert.ok(!frontendSurface.includes('金雷达'), 'Frontend files must contain zero 金雷达 brand residue');
  assert.ok(!frontendSurface.includes('胸科雷达'), 'Frontend files must contain zero 胸科雷达 legacy brand residue');
  assert.ok(!/thorradar/i.test(frontendSurface), 'Frontend files must contain zero ThorRadar misspelling');
  console.log('[PASS] k) #pmid= parser, brief/report builders (P0 paused OR + stale order), connect modal & zero brand residue');
}

runTests().catch(err => {
  console.error(err);
  process.exit(1);
});
