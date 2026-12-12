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
  assert.ok(indexHtml.includes('./assets/app.js'), 'index.html must load ./assets/app.js');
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
}

runTests().catch(err => {
  console.error(err);
  process.exit(1);
});
