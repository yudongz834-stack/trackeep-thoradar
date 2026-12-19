import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { performance } from 'node:perf_hooks';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

import { CatalogEngine } from '../../assets/catalog.js';
import { DICT, OFFICIAL_DIRECTIONS, t } from '../../assets/i18n.js';
import { aggregateTrends } from '../../assets/radar.js';
import { buildDetailModel, displayTitle, isPausedPaper } from '../../assets/reader.js';
import { STORAGE_KEYS } from '../../assets/personal.js';
import { mergeViewState, normalizeSavedDays } from '../../assets/app.js';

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
    const target = path.join(SAMPLE_DIR, clean);
    return readJson(target);
  };
  return { fetcher, calls };
}

async function runTests() {
  // (a) HTML boot markers, no serviceWorker.register, no Google Fonts, sw.js absent, sw-retire.js present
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
  console.log('[PASS] a) index.html boot markers, no Google Fonts & SW retirement');

  // (b) i18n strict key parity + 6 official directions verbatim match
  const zhKeys = new Set(Object.keys(DICT.zh));
  const enKeys = new Set(Object.keys(DICT.en));
  const missingInEn = [...zhKeys].filter(k => !enKeys.has(k));
  const missingInZh = [...enKeys].filter(k => !zhKeys.has(k));
  assert.deepEqual(missingInEn, [], `Keys missing in EN: ${missingInEn.join(', ')}`);
  assert.deepEqual(missingInZh, [], `Keys missing in ZH: ${missingInZh.join(', ')}`);
  assert.ok(zhKeys.size >= 100, `Expected rich i18n dictionary, got ${zhKeys.size} keys`);
  assert.equal(t('list.window', { days: 7, shown: 10, total: 20 }, 'en'), '7d · 10 / 20 papers');
  assert.deepEqual(
    OFFICIAL_DIRECTIONS.map(d => d.id),
    ['nodule_early', 'lung_surg_periop', 'lung_advanced_sclc', 'esophageal', 'mediastinal_pleural', 'basic_translational']
  );
  console.log(`[PASS] b) i18n strict key parity (${zhKeys.size} paired keys) & 6 official directions`);

  // Check CONTRACT §5 localStorage key constants are preserved
  const requiredLsKeys = [
    'thoradar.lang.v1', 'thoradar.collections.v1', 'thoradar.myjournals.v1',
    'thoradar.journals.ext.v1', 'thoradar.sectors.v2', 'thoradar.topics.v1',
    'thoradar.sectorcls.v1', 'thoradar.topicruns.v1', 'thoradar.ai.v1',
    'thoradar.deepreview.v1', 'thoradar.poolcache.v1', 'thoradar.poolview.v1', 'thoradar.view.v1'
  ];
  const personalVals = new Set(Object.values(STORAGE_KEYS));
  for (const k of requiredLsKeys) {
    assert.ok(personalVals.has(k), `Missing required localStorage key: ${k}`);
  }

  // (c) Incremental shard load, deduplication, generation race guard, partial retry, 1-90 continuous query & exclude-self facets
  const boot = readJson(path.join(SAMPLE_DIR, 'boot.json'));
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
    assert.equal(catalog.getDirections().length, 6, 'v3 boot must expose 6 official directions');
    assert.equal(catalog.journalCatalog.length, 208, 'v3 boot must expose 208 journal_catalog items');
    assert.equal(catalog.journalCatalog.filter(j => j.pool === 'official').length, 103, 'Official core pool must have 103 journals');
    assert.equal(catalog.journalCatalog.filter(j => j.pool === 'extension').length, 105, 'Extension pool must have 105 journals');
  }

  // Zero-request boot check: 1d already loaded + first_detail cached when 1d is non-empty
  assert.equal(catalog.items.length, count1d);
  if (count1d > 0) {
    assert.ok(boot.first_detail && boot.first_detail.id, 'Non-empty 1d boot must carry first_detail');
    assert.ok(catalog.getCachedDetail(boot.first_detail.id), 'first_detail must be cached at boot');
    const firstDetailLoaded = await catalog.loadDetail(boot.papers[0]);
    assert.equal(firstDetailLoaded.id, boot.first_detail.id);
  } else {
    assert.deepEqual(boot.first_detail || {}, {}, 'Empty 1d boot must carry empty first_detail');
  }
  assert.equal(calls.length, 0, 'Boot 1d + first_detail should make 0 network calls');

  // Incremental shard fetch: 1 -> 7 only fetches 7d.json
  await catalog.ensureWindow(7);
  assert.deepEqual(calls, ['./data/v2/index/7d.json']);
  assert.equal(catalog.items.length, count1d + count7d);

  // Generation counter race test & partial failure retry test
  let resolveSlow;
  const slow7dPromise = new Promise(res => { resolveSlow = res; });
  const raceCatalog = new CatalogEngine(boot, async url => {
    if (url.includes('7d.json')) {
      return slow7dPromise;
    }
    if (url.includes('30d.json')) {
      throw new Error('simulated 30d failure');
    }
    return readJson(path.join(SAMPLE_DIR, url.replace(/^\.\/data\/v2\//, '')));
  });
  const p7 = raceCatalog.ensureWindow(7);
  const p90 = raceCatalog.ensureWindow(90); // newer generation
  resolveSlow(readJson(path.join(SAMPLE_DIR, 'index/7d.json')));
  const [res7, res90] = await Promise.all([p7, p90]);
  assert.equal(res7.stale, true, 'Older generation request must be marked stale');
  assert.equal(res90.stale, false, 'Latest generation request must not be stale');
  assert.deepEqual(res90.failed, ['30d'], 'Only failed 30d shard should be reported');
  assert.equal(raceCatalog.items.length, count1d + count7d + count90d, 'Already-loaded shards must not be discarded');

  // Retry only failed 30d shard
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

  // Deterministic ordering check: briefing_date desc -> score_total desc -> id asc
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

  // Continuous 1..90 day monotonic window check
  const sampleDays = [1, 2, 3, 5, 7, 14, 21, 30, 45, 60, 90];
  let prevLen = 0;
  for (const d of sampleDays) {
    const qd = catalog.query({ days: d });
    assert.ok(qd.items.length >= prevLen, `days=${d} count (${qd.items.length}) must be >= previous (${prevLen})`);
    prevLen = qd.items.length;
  }
  assert.equal(catalog.query({ days: 1 }).items.length, count1d);
  assert.equal(catalog.query({ days: 7 }).items.length, count1d + count7d);
  assert.equal(catalog.query({ days: 30 }).items.length, count1d + count7d + count30d);

  // Exclude-self ("扣自身") facet semantics verification
  const dirs = catalog.getDirections();
  const primaryCat = dirs[0].id;
  const qPrimary = catalog.query({ days: 90, category: primaryCat });
  assert.equal(qPrimary.facets.category[primaryCat], qPrimary.items.length);
  const allCatSum = Object.values(qPrimary.facets.category).reduce((a, b) => a + b, 0);
  assert.equal(allCatSum, totalExpected, 'Exclude-self category facets must still sum to full window count');
  const tierSumPrimary = Object.values(qPrimary.facets.tier).reduce((a, b) => a + b, 0);
  assert.equal(tierSumPrimary, qPrimary.items.length, 'Tier facets under active category must sum to category count');

  if (isV3Sample) {
    assert.equal(Object.keys(all90.facets.category).length, 6, 'v3 sample must contain exactly 6 official directions');
    assert.equal(all90.facets.category.pulm || 0, 0, 'v3 official sample must exclude non-oncologic pulm records');
  }

  // Tier subset + exclude-self check on tier facet
  const qTierS = catalog.query({ days: 90, tiers: new Set(['S']) });
  assert.equal(qTierS.facets.tier.S, qTierS.items.length);
  assert.ok((qTierS.facets.tier.A || 0) > 0, 'Exclude-self tier facet must preserve A count');

  // 30+ filter combinations
  const firstPmid = all90.items[0].pmid;
  const readSample = new Set([all90.items[0].id, all90.items[1].id]);
  const savedSample = new Set([all90.items[0].id]);
  const combos = [
    { days: 1, curated: true },
    { days: 7, curated: true },
    { days: 14, curated: true },
    { days: 30, curated: true },
    { days: 90, curated: true },
    { days: 90, studyType: 'rct' },
    { days: 90, studyType: 'cohort' },
    { days: 90, studyType: 'review' },
    { days: 90, studyType: 'basic' },
    { days: 90, studyType: 'nct' },
    { days: 90, studyType: 'other' },
    { days: 90, kinds: ['rct', 'cohort'] },
    { days: 90, category: dirs[0].id, studyType: 'rct' },
    { days: 90, category: dirs[1].id, tiers: new Set(['A', 'B']) },
    { days: 90, category: dirs[2].id, curated: true },
    { days: 90, category: dirs[3].id, search: 'cancer' },
    { days: 90, category: dirs[4 % dirs.length].id },
    { days: 90, category: dirs[5 % dirs.length].id, studyType: 'basic' },
    { days: 90, journal: 'J Thorac Oncol' },
    { days: 90, sources: ['j thorac oncol', 'lung cancer'] },
    { days: 90, search: firstPmid },
    { days: 90, search: 'NCT' },
    { days: 90, search: 'osimertinib' },
    { days: 90, search: '肺癌' },
    { days: 90, search: '非小细胞肺癌', curated: true },
    { days: 30, tiers: new Set(['S', 'A']), studyType: 'rct' },
    { days: 45, unread: true, readIds: readSample },
    { days: 90, saved: true, savedIds: savedSample },
    { days: 90, personalJournalKeys: new Set(['J THORAC ONCOL', 'LUNG CANCER']) },
    { days: 90, personalDirs: [{ id: 'd0', name: 'EGFR', terms: ['egfr'] }] },
    { days: 90, sortBy: 'score' },
    { days: 90, tiers: new Set([]) },
    { days: 90, search: 'zzzz_no_such_keyword_999' }
  ];
  assert.ok(combos.length >= 30, 'Must run at least 30 filter combinations');
  for (const c of combos) {
    const r = catalog.query(c);
    assert.ok(r.items.length <= r.totalInWindow);
    const catFacetSum = Object.values(r.facets.category).reduce((a, b) => a + b, 0);
    if (!c.category && !c.personalDirs) assert.equal(catFacetSum, r.items.length);
  }
  assert.equal(catalog.query({ days: 90, search: firstPmid }).items[0].pmid, firstPmid);
  assert.equal(catalog.query({ days: 90, tiers: new Set([]) }).items.length, 0);
  assert.equal(catalog.query({ days: 90, saved: true, savedIds: savedSample }).items.length, 1);
  console.log(`[PASS] c) ${totalExpected} load, dedup, race guard, retry, 1-90d continuous & ${combos.length} filter/facet assertions`);

  // (d) 90-day query performance benchmark (target p50 < 2 ms)
  const benchQueries = [
    { days: 90 },
    { days: 90, category: dirs[0].id, studyType: 'cohort' },
    { days: 90, search: 'nsclc', tiers: new Set(['S', 'A', 'B']) },
    { days: 90, search: 'immunotherapy', curated: true },
    { days: 90, sources: ['j thorac oncol'], studyType: 'rct' }
  ];
  for (let w = 0; w < 30; w++) catalog.query(benchQueries[w % benchQueries.length]);
  const timings = [];
  for (let i = 0; i < 200; i++) {
    const q = benchQueries[i % benchQueries.length];
    const t0 = performance.now();
    catalog.query(q);
    timings.push(performance.now() - t0);
  }
  timings.sort((a, b) => a - b);
  const p50 = timings[Math.floor(timings.length * 0.5)];
  const p95 = timings[Math.floor(timings.length * 0.95)];
  console.log(`[BENCH] d) 90d ${totalExpected}-paper single-pass query: p50=${p50.toFixed(3)} ms, p95=${p95.toFixed(3)} ms`);
  assert.ok(p50 < 2.0, `Expected 90d p50 < 2.0 ms, got ${p50.toFixed(3)} ms`);

  // (e) Paused papers safety (dynamic count for live rolling window + synthetic guard) & empty-translation safety
  const pausedPapers = all90.items.filter(p => p.paused === true);
  for (const pp of pausedPapers) {
    const det = await catalog.loadDetail(pp);
    assert.ok(det, `Detail missing for paused paper ${pp.id}`);
    assert.equal(det.paused, true);
    assert.equal(det.pico_p_zh, '');
    assert.equal(det.pico_ic_zh, '');
    assert.equal(det.results_zh, '');
    assert.equal(det.conclusion_zh, '');
    assert.equal(det.pico_p_en, '');
    assert.equal(det.pico_ic_en, '');
    assert.equal(det.results_en, '');
    assert.equal(det.conclusion_en, '');
    assert.equal(isPausedPaper(pp, det), true);

    const tampered = { ...det, pico_p_zh: 'SHOULD NOT RENDER', results_en: 'SHOULD NOT RENDER' };
    const modelZh = buildDetailModel(pp, tampered, 'zh');
    const modelEn = buildDetailModel(pp, tampered, 'en');
    assert.equal(modelZh.paused, true);
    assert.deepEqual(modelZh.sections, [], 'Paused paper must render zero interpretation sections (zh)');
    assert.deepEqual(modelEn.sections, [], 'Paused paper must render zero interpretation sections (en)');
    assert.ok(modelZh.status.note.length > 0, 'Paused paper must expose status note (zh)');
    assert.ok(modelEn.status.note.length > 0, 'Paused paper must expose status note (en)');
  }
  // Always verify paused-guard on a synthetic paused paper even if live rolling window has 0 paused records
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
  assert.deepEqual(buildDetailModel(synPaused, synTampered, 'zh').sections, [], 'Synthetic paused guard must strip zh sections');
  assert.deepEqual(buildDetailModel(synPaused, synTampered, 'en').sections, [], 'Synthetic paused guard must strip en sections');

  // Empty-selected personal journals restriction (B-4) & deterministic personal dir match independent of detailCache (B-5)
  const emptyPersonalJournals = catalog.query({ days: 90, personalJournalKeys: new Set() });
  assert.equal(emptyPersonalJournals.items.length, 0, 'Explicit empty personalJournalKeys Set must yield 0 items');
  const testDir = [{ id: 'p_det', name: 'EGFR', terms: ['egfr'] }];
  const freshCat = new CatalogEngine(boot, fetcher);
  await freshCat.ensureWindow(90);
  const beforeDetailIds = freshCat.query({ days: 90, personalDirs: testDir, personalDirId: 'p_det' }).items.map(x => x.id);
  const probePaper = freshCat.items.find(x => !beforeDetailIds.includes(x.id))?.raw;
  if (probePaper) {
    freshCat.detailCache.set(probePaper.id, { id: probePaper.id, paused: false, results_en: 'egfr injected detail only', conclusion_en: 'egfr' });
    const afterDetailIds = freshCat.query({ days: 90, personalDirs: testDir, personalDirId: 'p_det' }).items.map(x => x.id);
    assert.deepEqual(afterDetailIds, beforeDetailIds, 'Personal direction matching must be deterministic and independent of detailCache');
  }

  // Empty translation fallback safety
  const emptyZhPaper = { ...all90.items[0], title_zh: '', study_type_zh: '', zone_zh: '' };
  assert.equal(displayTitle(emptyZhPaper, 'zh'), emptyZhPaper.title_en);
  const emptyZhModel = buildDetailModel(emptyZhPaper, { abstract_zh: '', abstract_en: 'EN abstract' }, 'zh');
  assert.equal(emptyZhModel.title, emptyZhPaper.title_en);
  assert.equal(emptyZhModel.abstract, 'EN abstract');
  console.log(`[PASS] e) ${pausedPapers.length} live + 1 synthetic paused safety, empty-journal/deterministic-dir & empty-translation fallback`);

  // (f) Trend radar aggregation validation & zero per-paper blips
  const radarAll = aggregateTrends(all90.items, { anchorDate: catalog.anchorDate, lang: 'zh', directions: dirs });
  const radarSum = radarAll.sectors.reduce((s, x) => s + x.count, 0);
  assert.equal(radarSum, all90.items.length, 'Radar sector counts must sum to filtered paper count');
  assert.equal(radarAll.sectors.length, dirs.length, `Expected ${dirs.length} radar sectors`);
  const radarSub = aggregateTrends(qPrimary.items, { anchorDate: catalog.anchorDate, lang: 'en', directions: dirs });
  assert.equal(radarSub.sectors.reduce((s, x) => s + x.count, 0), qPrimary.items.length);
  const radarSrc = fs.readFileSync(path.join(REPO_ROOT, 'assets/radar.js'), 'utf8');
  assert.ok(!/blip|paper-dot|scatter/i.test(radarSrc), 'radar.js must have zero per-paper blip points');
  assert.ok(!/\.blip\b/i.test(appCss), 'app.css must have zero .blip styles');
  console.log(`[PASS] f) Trend radar aggregation sum=${totalExpected} (${dirs.length} sectors) & zero per-paper blips`);

  // (g) Syntax check all assets/*.js + sw-retire.js
  const assetFiles = fs.readdirSync(path.join(REPO_ROOT, 'assets')).filter(f => f.endsWith('.js'));
  assert.ok(assetFiles.length >= 6);
  for (const f of assetFiles) {
    execFileSync(process.execPath, ['--check', path.join(REPO_ROOT, 'assets', f)], { stdio: 'pipe' });
  }
  execFileSync(process.execPath, ['--check', path.join(REPO_ROOT, 'sw-retire.js')], { stdio: 'pipe' });
  console.log(`[PASS] g) node --check passed for ${assetFiles.length} assets/*.js + sw-retire.js`);

  // (h) Legacy thoradar.view.v1 compatibility: continuous 1-90 days restore & non-destructive merge
  assert.equal(normalizeSavedDays(undefined), 1);
  assert.equal(normalizeSavedDays(0), 1);
  assert.equal(normalizeSavedDays(1), 1);
  assert.equal(normalizeSavedDays(7), 7);
  assert.equal(normalizeSavedDays(14), 14);
  assert.equal(normalizeSavedDays(45), 45);
  assert.equal(normalizeSavedDays(90), 90);
  assert.equal(normalizeSavedDays(180), 90);
  const legacyView = { v: 1, jcat: '1', gsec: 's_custom', gsecFolded: ['s_custom'], jcatFolded: ['1'], tiers: ['S', 'A'], days: 14, dark: false };
  const mergedView = mergeViewState(legacyView, { dark: true, days: 14, tiers: ['A', 'S'] });
  assert.equal(mergedView.jcat, '1');
  assert.equal(mergedView.gsec, 's_custom');
  assert.deepEqual(mergedView.gsecFolded, ['s_custom']);
  assert.deepEqual(mergedView.jcatFolded, ['1']);
  assert.equal(mergedView.dark, true);
  assert.equal(mergedView.days, 14);
  console.log('[PASS] h) legacy thoradar.view.v1 continuous days restore + non-destructive merge');
  // Reader preferences: exercise the same validation, normalization and rollback as the UI.
  const { parseImport, commitStorage } = await import('../../assets/personal.js');
  const journal = catalog.journalCatalog[0];
  const title = journal.abbr + ' Reader';
  const custom = { k: title.toUpperCase(), title, nlm: '' };
  const base = {
    v: 3, favs: [all90.items[0].id], read: [], dark: false, days: 7, dirs: [],
    myJournals: { v: 1, picks: [journal.abbr, title], filterOn: true },
    extJournals: { v: 1, journals: [custom] }
  };
  const parse = patch => parseImport({ ...base, ...patch }, catalog.journalCatalog);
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
  const legacy = { v: 1, selected: [title], extra: [title] };
  const { requireJournalCatalog } = await import('../../assets/personal.js');
  assert.throws(() => requireJournalCatalog(legacy, []), /catalog/);
  assert.deepEqual(parseImport(legacy, []).extJournals.journals, [custom]);
  const dir = { name: title, keys: journal.abbr };
  assert.equal(parse({ dirs: [{ ...dir, id: 0 }] }).dirs[0].id, '0');
  assert.throws(() => parse({ dirs: [1, '1'].map(id => ({ ...dir, id })) }), /invalid/);
  for (const key of [undefined, '', ' ']) {
    const entry = key === undefined ? { title } : { title, k: key };
    assert.deepEqual(parse({ extJournals: { journals: [entry] } }).extJournals.journals, [custom]);
  }
  const partial = parseImport({ extra: [] }, catalog.journalCatalog, [custom], unique.myJournals);
  assert.deepEqual(partial.myJournals.picks, [journal.abbr.toUpperCase()]);
  assert.deepEqual(partial.removed, [custom.k]);
  for (let fail = 0; fail < 4; fail++) {
    const prev = [['one', '  raw  '], ['three', '3']];
    const disk = new Map(prev);
    let writes = 0;
    const storage = {
      getItem: k => disk.get(k) ?? null, removeItem: k => disk.delete(k),
      setItem(k, v) { if (writes++ === fail) throw new Error('full'); disk.set(k, v); }
    };
    const entries = ['one', 'two', 'three', 'four'].map(k => [k, 'new']);
    assert.throws(() => commitStorage(entries, storage), /full/);
    assert.deepEqual([...disk], prev);
    commitStorage(entries, storage);
    assert.deepEqual(disk, new Map(entries));
  }
  console.log('[PASS] reader imports: shapes, legacy, dedup and rollback at every write');
  execFileSync(process.execPath, ['--test', path.join(__dirname, 'proof-personal.test.mjs')], { stdio: 'inherit' });
}

runTests().catch(err => {
  console.error(err);
  process.exit(1);
});

// FB2/FB11: also run these with the existing release command, without a browser.
import nodeTest from 'node:test';
import { createHash } from 'node:crypto';
import * as production from '../../assets/catalog.js';
import { renderFolio } from '../../assets/reader.js';

const live = readJson(path.join(SAMPLE_DIR, 'boot.json'));
const shards = ['1d', '7d', '30d', '90d'];
const indexes = shards.map(k => readJson(path.join(SAMPLE_DIR, 'index', k + '.json')));
const sources = ['catalog', 'app', 'reader'].map(n =>
  fs.readFileSync(path.join(REPO_ROOT, 'assets', n + '.js'), 'utf8'));
console.log('FB2 v1 SHA256 catalog/app/reader', sources.map(s => createHash('sha256').update(s).digest('hex')));

// Register the independent inventory before any cases so losing the last case fails the command.
const completed = [];
const required = [
  ['FB2 B-01/B-02 index and detail validation before cache writes', 88 + 8 * indexes.filter(x => x.papers.length).length],
  ['FB2 four windows: exact order and filter parity against raw files', 80],
  ['FB11 malformed addresses fall back to publication and trial ids, or disappear', 10],
  ['FB2 A-01/A-02 all 2..3 range changes, each order and failure subset', 16320],
  ['FB2 A-L production shared promises: all shard completions, retry and cached switch', 48],
  ['FE1 shared manifest refresh before retry or range switch', 4],
  ['FE3 reject cross-shard duplicates and recover', 6],
  ['FB2 B-01 invalid index does not mutate cache or prevent retry', 5],
  ['FH1 FH2 keep journal settings together across import formats', 14],
  ['FH8 reject raw and encoded host whitespace before URL normalization', 23],
];
// With plain 'node file.mjs', an after-hook failure alone can still return 0.
// Check actual completions outside the test runner, including a truncated registry.
process.once('exit', () => {
  console.log('Completed groups and coverage', completed);
  assert.deepEqual(completed, required, 'FE3 incomplete release coverage');
});

function test(name, body) {
  nodeTest(name, async () => {
    const count = await body();
    completed.push([name, count]);
  });
}

test('FB2 B-01/B-02 index and detail validation before cache writes', async () => {
  let good = 0, bad = 0, days = 0;
  try {
    for (const [i, data] of indexes.entries()) {
      const name = shards[i];
      const manifest = live.manifest;
      const meta = manifest.index_shards[name];
      const check = (row, ok, reason, count = meta.count) => {
        const m = { ...manifest, index_shards: { [name]: { ...meta, count } } };
        assert.equal(production.validIndex(row, name, m), ok, 'B-01 ' + name + ' ' + reason);
        if (ok) good++; else bad++;
      };
      check(data, true, 'valid');
      for (const field of ['schema', 'range', 'anchor_date', 'papers']) {
        const partial = { ...data };
        delete partial[field];
        for (const value of [partial, { ...data, [field]: null }, { ...data, [field]: {} }]) {
          check(value, false, field);
        }
      }
      check(null, false, 'no data');
      check({ ...data, range: shards[(i + 1) % 4] }, false, 'wrong range');
      check({ ...data, anchor_date: '2000-01-01' }, false, 'wrong anchor');
      check(data, false, 'wrong count', data.papers.length + 1);
      check(data, false, 'count type', String(data.papers.length));
      check({ ...data, papers: [] }, true, 'legitimate zero', 0);
      const first = data.papers[0];
      if (!first) continue;
      check({ ...data, papers: [first] }, true, 'one', 1);
      check({ ...data, papers: [first, first] }, false, 'duplicate', 2);
      for (const item of [null, {}, { ...first, id: 1 }, { ...first, id: '' },
        { ...first, briefing_date: 'invalid' }, { ...first, briefing_date: '2000-01-01' }]) {
        check({ ...data, papers: [item] }, false, 'record', 1);
      }
    }
    const paper = indexes.flatMap(x => x.papers).find(x => x.id !== live.first_detail.id);
    const day = await makeSampleFetcher().fetcher(live.manifest.days[paper.briefing_date].path);
    const row = day.details[paper.id];
    const cases = [null, {}, { ...day, schema: '2' }, { ...day, date: '2000-01-01' },
      ...[null, [], {}, 'bad', ...[null, {}, { ...row, id: 1 }, live.first_detail].map(
        detail => ({ ...day.details, [paper.id]: detail }))].map(details => ({ ...day, details }))];
    const cat = new CatalogEngine(live);
    await cat.ensureWindow(90, makeSampleFetcher().fetcher);
    for (const value of cases) {
      await assert.rejects(cat.loadDetail(paper, async () => value), /detail/i, 'B-02 invalid day');
      assert.equal(cat.getCachedDetail(paper.id), null, 'B-02 invalid detail cached');
      days++;
    }
    assert.deepEqual(await cat.loadDetail(paper, async () => day), row, 'B-02 retry');
    assert.ok(good >= 8 && bad >= 68 && days === cases.length, 'B-L incomplete');
    return good + bad + days;
  } finally {
    console.log('B v1 initial=real-v2 events=field/type/range/date/count/id/zero/one/retry',
      { good, bad, days, depth: 1, edges: good + bad + days }, 'not semantic content verification');
  }
});

test('FB2 four windows: exact order and filter parity against raw files', async () => {
  const cat = new CatalogEngine(live, makeSampleFetcher().fetcher);
  let comparisons = 0;
  const ids = rows => rows.map(p => p.id);
  for (const [i, days] of [1, 7, 30, 90].entries()) {
    assert.deepEqual((await cat.ensureWindow(days)).failed, []);
    const all = indexes.slice(0, i + 1).flatMap(x => x.papers);
    const checks = [{}, { curated: true }, { search: 'cancer' }, { tiers: new Set(['S', 'A']) },
      ...(live.directions || OFFICIAL_DIRECTIONS).map(d => ({ category: d.id }))];
    for (const sortBy of ['score', 'date']) {
      all.sort((a, b) => {
        const date = b.briefing_date.localeCompare(a.briefing_date);
        const score = b.score_total - a.score_total;
        return (sortBy === 'score' ? score || date : date || score) || a.id.localeCompare(b.id);
      });
      for (const q of checks) {
        const expected = all.filter(p => (!q.category || p.category === q.category)
          && (!q.curated || p.curated) && (!q.tiers || q.tiers.has(p.tier))
          && (!q.search || [p.title_en, p.title_zh, p.journal_abbr, p.journal_full, p.category_label]
            .some(v => String(v).normalize('NFKC').toLowerCase().includes(q.search))));
        assert.deepEqual(ids(cat.query({ ...q, days, sortBy }).items), ids(expected));
        comparisons++;
      }
    }
    console.log('FB2 parity', days, all.length, 'orders/filters', 2 * checks.length);
  }
  return comparisons;
});

test('FB11 malformed addresses fall back to publication and trial ids, or disappear', () => {
  const paper = indexes.flatMap(d => d.papers).find(p => /^NCT\d{8}$/.test(p.nct_id)) || live.papers[0];
  let urls = 0;
  for (const invalid of ['invalid:', 'https://', 'http://bad host/', '', 'https://bad%20host/',
    'https://bad\thost/', 'https://bad\\host/', 'http://a..b/', 'http://-bad.host/', 'http://bad|host/']) {
    const model = buildDetailModel(paper, { url: invalid, trial_url: invalid });
    assert.equal(model.paperUrl, 'https://pubmed.ncbi.nlm.nih.gov/' + paper.pmid + '/');
    if (paper.nct_id) assert.equal(model.trialUrl, 'https://clinicaltrials.gov/study/' + paper.nct_id);
    const html = renderFolio({ paper: { ...paper, pmid: 'bad', nct_id: 'bad' }, detail: { url: invalid } });
    assert.doesNotMatch(html, /href=""|>PubMed |>PMID |clinicaltrials\.gov/);
    urls++;
  }
  assert.equal(buildDetailModel(paper, { url: 'https://example.org/a b' }).paperUrl, 'https://example.org/a b');
  return urls;
});

test('FB2 A-01/A-02 all 2..3 range changes, each order and failure subset', () => {
  // Boundary = selection or completion of one ensureWindow call (including retry).
  // Independent oracle: current selection owns its initial status until its own receipt.
  const counts = { states: 0, edges: 0, depth: 0, paths: 0, cached: 0, stale: 0, failed: 0, success: 0, retry: 0 };
  const buckets = [[1, []], [7, ['7d']], [30, ['7d', '30d']], [90, ['7d', '30d', '90d']]];
  function explore(limit, trace, generation, days, loaded, pending, status) {
    counts.states++;
    counts.depth = Math.max(trace.length, counts.depth);
    if (!pending.length && generation === limit) {
      counts.paths++;
      return;
    }
    if (generation < limit) {
      for (const [target, names] of buckets) {
        const step = [...trace, 'select ' + target];
        const missing = names.filter(k => !loaded.has(k));
        const next = production.windowStatus(target, generation + 1, loaded);
        counts.edges++;
        assert.deepEqual(next, { shardLoading: !!missing.length, failedShards: [] }, 'A-02 ' + step);
        if (!missing.length) counts.cached++;
        if (target === days && status.failedShards.length) counts.retry++;
        const queue = [...pending, { generation: generation + 1, missing }];
        explore(limit, step, generation + 1, target, loaded, queue, next);
      }
    }
    for (const req of pending) {
      const missing = req.missing.filter(k => !loaded.has(k));
      for (let mask = 0; mask < (1 << missing.length); mask++) {
        const failed = missing.filter((_, i) => mask & (1 << i));
        const step = [...trace, 'reply ' + req.generation + ' failed=' + failed.join('/')];
        const cache = new Set([...loaded, ...missing.filter(k => !failed.includes(k))]);
        const next = production.windowStatus(days, generation, cache, { generation: req.generation, failed });
        counts.edges++;
        if (generation !== req.generation) {
          counts.stale++;
          assert.equal(next, null, 'A-01 ' + step);
        } else {
          counts[failed.length ? 'failed' : 'success']++;
          assert.deepEqual(next, { shardLoading: false, failedShards: failed }, 'A-02 ' + step);
        }
        explore(limit, step, generation, days, cache, pending.filter(x => x !== req), next ?? status);
      }
    }
  }
  try {
    for (const n of [2, 3]) explore(n, [], 0, 1, new Set(['1d']), [], { failedShards: [] });
    assert.equal(counts.depth, 6);
    assert.equal(counts.states, counts.edges + 2); // one root per switch bound
    assert.equal(counts.paths, 16320, 'incomplete range/receipt exploration');
    assert.ok(Object.values(counts).every(n => n > 0), 'A-L unreachable');
    return counts.paths;
  } finally {
    console.log('A v1 initial=1d events=select(1,7,30,90)/receipt(any subset) finite, no unbounded retries', counts);
  }
});

test('FB2 A-L production shared promises: all shard completions, retry and cached switch', async () => {
  const orders = [[1,2,3], [1,3,2], [2,1,3], [2,3,1], [3,1,2], [3,2,1]];
  let paths = 0;
  for (const order of orders) {
    for (let mask = 0; mask < 8; mask++) {
      const releases = {};
      const cat = new CatalogEngine(live, url => new Promise((resolve, reject) => {
        const i = shards.indexOf(path.basename(url, '.json'));
        assert.ok(!releases[i], 'concurrent fetch must be shared');
        releases[i] = () => mask & (1 << (i-1)) ? reject(new Error('offline')) : resolve(indexes[i]);
      }));
      const results = [7, 90, 30].map(days => cat.ensureWindow(days));
      await Promise.resolve();
      for (const i of order) {
        releases[i]();
        await new Promise(resolve => setImmediate(resolve));
      }
      const replies = await Promise.all(results);
      assert.deepEqual(replies.map(r => r.stale), [true, true, false]);
      const failed = ['7d', '30d'].filter((_, i) => mask & (1 << i));
      assert.deepEqual(replies[2].failed, failed);
      assert.deepEqual(production.windowStatus(30, cat.windowGeneration, cat.loadedShards, replies[2]),
        { shardLoading: false, failedShards: failed });
      if (failed.length) {
        const retry = cat.ensureWindow(30, makeSampleFetcher().fetcher);
        await cat.ensureWindow(1);
        assert.equal((await retry).stale, true);
        assert.ok(cat.loadedShards.has('30d') && cat.loadedShards.has('7d'));
      }
      paths++;
    }
  }
  assert.equal(paths, 48);
  console.log('A-L shared 7/90/30, 3! x 2^3 completions, cached 1 during retry', paths);
  return paths;
});

test('FE1 shared manifest refresh before retry or range switch', async () => {
  let checked = 0;
  for (const fault of ['changed', 'invalid', 'offline', 'same']) {
    const calls = [];
    let resolve, reject;
    const pending = new Promise((ok, fail) => { resolve = ok; reject = fail; });
    const cat = new CatalogEngine(live, (url, options) => {
      calls.push(url);
      assert.ok(options.signal instanceof AbortSignal);
      if (url.endsWith('/manifest.json')) return pending;
      return makeSampleFetcher().fetcher(url);
    });
    const retry = cat.ensureWindow(7, cat.fetcher, { retry: true });
    const current = cat.ensureWindow(30);
    assert.deepEqual(calls, ['./data/v2/manifest.json']);
    if (fault === 'offline') reject(new Error('offline'));
    else if (fault === 'changed') resolve({ ...live.manifest, release_id: 'different' });
    else if (fault === 'invalid') resolve({ ...live.manifest, anchor_date: 'not-a-date' });
    else resolve(live.manifest);
    const [a, b] = await Promise.all([retry, current]);
    assert.ok(a.stale && !b.stale);
    assert.deepEqual(b.failed, fault === 'same' ? [] : ['7d', '30d']);
    assert.equal(calls.length, fault === 'same' ? 3 : 1);
    assert.equal(cat.releaseId, live.release_id);
    if (fault !== 'same') {
      assert.equal(cat.items.length, live.papers.length);
      assert.deepEqual((await cat.ensureWindow(30, makeSampleFetcher().fetcher, { retry: true })).failed, []);
    }
    checked++;
  }
  return checked;
});

test('FE3 reject cross-shard duplicates and recover', async () => {
  const windows = [1, 7, 30, 90];
  let checked = 0;
  for (let i = 0; i < shards.length; i++) {
    for (let j = i + 1; j < shards.length; j++) {
      // Keep all six pairs exercisable even on a day with an empty shard.
      const sample = structuredClone(live);
      const records = indexes.flatMap(x => x.papers);
      const fixture = k => {
        if (indexes[k].papers.length) return indexes[k];
        const date = new Date(sample.briefing_date);
        date.setUTCDate(date.getUTCDate() - (windows[k - 1] || 0));
        const row = { ...records[0], id: 'fixture-' + k, briefing_date: date.toISOString().slice(0, 10) };
        sample.manifest.index_shards[shards[k]].count = 1;
        return { ...indexes[k], papers: [row] };
      };
      const data = shards.map((_, k) => fixture(k));
      sample.papers = data[0].papers;
      const cat = new CatalogEngine(sample, async url => data[shards.indexOf(path.basename(url, '.json'))]);
      assert.deepEqual((await cat.ensureWindow(windows[j - 1])).failed, []);
      const prior = cat.items.map(x => x.id);
      const corrupt = structuredClone(data[j]);
      const duplicate = data[i].papers[1] || data[i].papers[0];
      (corrupt.papers[1] || corrupt.papers[0]).id = duplicate.id;
      const result = await cat.ensureWindow(windows[j], async () => corrupt);
      assert.deepEqual(result.failed, [shards[j]], 'FE3 cross-shard duplicate ' + shards[i] + '/' + shards[j]);
      assert.deepEqual(cat.items.map(x => x.id), prior, 'FE3 partial write');
      assert.ok(!cat.loadedShards.has(shards[j]));
      assert.deepEqual((await cat.ensureWindow(windows[j])).failed, []);
      assert.equal(cat.items.length, prior.length + data[j].papers.length);
      checked++;
    }
  }
  return checked;
});

test('FB2 B-01 invalid index does not mutate cache or prevent retry', async () => {
  const cat = new CatalogEngine(live);
  const valid = indexes[1];
  let attempts = 0;
  const prior = cat.items.map(p => p.id);
  for (const value of [{ ...valid, papers: undefined }, indexes[2],
    { ...valid, anchor_date: '2000-01-01' }, { ...valid, papers: [...valid.papers, null] }]) {
    const response = await cat.ensureWindow(7, async () => value);
    assert.deepEqual(response.failed, ['7d'], 'B-01 invalid response reported as complete');
    assert.deepEqual(cat.items.map(p => p.id), prior, 'B-01 partial write');
    assert.ok(!cat.loadedShards.has('7d'));
    attempts++;
  }
  const response = await cat.ensureWindow(7, async () => valid);
  assert.deepEqual(response.failed, [], 'B-L valid retry unreachable');
  assert.equal(cat.items.length, prior.length + valid.papers.length);
  return attempts + 1;
});

test('FH1 FH2 keep journal settings together across import formats', async () => {
  const { parseImport } = await import('../../assets/personal.js');
  const [j] = live.journal_catalog;
  const local = { k: 'LOCAL', title: j.abbr + ' Reader', nlm: '' };
  const added = { k: 'ADDED', title: j.abbr + ' Added', nlm: '' };
  const extras = { v: 1, journals: [added] };
  const parse = patch => parseImport({ ...patch, dark: true }, [j], [local]);
  let count = 0;
  for (const picks of [[], [j.abbr, 'Unknown'], ['Unknown', 'unknown']]) {
    for (const fields of [{ selected: picks }, { myJournals: { picks } },
      { selected: picks, myJournals: { picks: [j.abbr] } }]) {
      const plan = parse({ ...fields, extJournals: extras });
      assert.equal(plan.myJournals, undefined, 'FH1 partial picks must not replace selection');
      assert.equal(plan.extJournals, undefined, 'FH1 custom list must also be preserved');
      assert.deepEqual(plan.view, { dark: true });
      assert.equal(plan.unknown.length, picks.length ? 1 : 0);
      count++;
    }
  }
  const valid = parse({ selected: [local.title, added.k, j.title, j.abbr], extJournals: extras });
  assert.deepEqual(valid.myJournals.picks, [local.k, added.k, j.abbr.toUpperCase()]);
  assert.deepEqual(valid.extJournals.journals, [added, local]);
  assert.deepEqual(valid.skipped, [j.abbr]);
  const current = { v: 1, picks: [j.abbr.toUpperCase(), local.k], filterOn: true };
  for (const fields of [{}, { catalogUnavailable: true }]) {
    for (const journals of [[], [added]]) {
      const file = { dark: true, ...fields, extJournals: { v: 1, journals } };
      const plan = parseImport(file, [j], [local], current);
      assert.deepEqual(plan.extJournals, file.extJournals, 'FI2 extras replace the local list even with an old flag');
      assert.deepEqual(plan.removed, [local.k]);
      assert.deepEqual(plan.myJournals, { ...current, picks: [j.abbr.toUpperCase()] });
      count++;
    }
  }
  return count + 1;
});

test('FH8 reject raw and encoded host whitespace before URL normalization', async () => {
  const { validateApiBaseUrl } = await import('../../assets/personal.js');
  const valid = [
    ['  https://model.test  ', 'https://model.test/'],
    ['https://model.test/v1/', 'https://model.test/v1/'],
    ['https://model.test/space path', 'https://model.test/space%20path'],
    ['HTTPS://MODEL.TEST', 'https://model.test/'],
    ['http://localhost', 'http://localhost/'],
    ['http://127.0.0.1:8080/v1/', 'http://127.0.0.1:8080/v1/']
  ];
  for (const [raw, href] of valid) assert.equal(validateApiBaseUrl(raw).href, href);
  const rejected = ['http://model.test', 'https://bad|host/', 'https://[xyz]/', 'not an address',
    'https://model.test?q=1', 'https://model.test#section', 'https://name@model.test',
    ...[' ', '%20', '\t', '\n', '\r', '%09', '%0A', '%0d', '\u00a0', '%C2%A0'].map(x => 'https://bad' + x + 'host/')];
  for (const raw of rejected) assert.throws(() => validateApiBaseUrl(raw), 'FH8 accepted ' + JSON.stringify(raw));
  return valid.length + rejected.length;
});
