import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { performance } from 'node:perf_hooks';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

import { CatalogEngine } from '../../assets/catalog.js';
import { DICT, t } from '../../assets/i18n.js';
import { aggregateTrends } from '../../assets/radar.js';
import { buildDetailModel, displayTitle, isPausedPaper } from '../../assets/reader.js';
import { STORAGE_KEYS } from '../../assets/personal.js';
import { mergeViewState, normalizeSavedDays } from '../../assets/app.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '..', '..');
const SAMPLE_DIR = process.env.THORADAR_SAMPLE_DIR || path.join(REPO_ROOT, 'data', 'v2');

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
  // (a) HTML boot markers, no serviceWorker.register, sw.js deleted, sw-retire.js present
  const indexHtml = fs.readFileSync(path.join(REPO_ROOT, 'index.html'), 'utf8');
  assert.ok(indexHtml.includes('<!--THORADAR_BOOT_START-->'), 'Missing THORADAR_BOOT_START marker');
  assert.ok(indexHtml.includes('<script id="thoradar-boot" type="application/json">'), 'Missing #thoradar-boot script tag');
  assert.ok(indexHtml.includes('<!--THORADAR_BOOT_END-->'), 'Missing THORADAR_BOOT_END marker');
  assert.ok(!/serviceWorker\.register/i.test(indexHtml), 'index.html must NOT call serviceWorker.register');
  assert.ok(indexHtml.includes('./assets/app.css'), 'index.html must load ./assets/app.css');
  assert.ok(indexHtml.includes('./assets/app.js'), 'index.html must load ./assets/app.js');
  assert.equal(fs.existsSync(path.join(REPO_ROOT, 'sw.js')), false, 'Legacy sw.js must be deleted');
  assert.equal(fs.existsSync(path.join(REPO_ROOT, 'sw-retire.js')), true, 'sw-retire.js must exist');
  console.log('[PASS] a) index.html boot markers & SW retirement');

  // (b) i18n strict key parity
  const zhKeys = new Set(Object.keys(DICT.zh));
  const enKeys = new Set(Object.keys(DICT.en));
  const missingInEn = [...zhKeys].filter(k => !enKeys.has(k));
  const missingInZh = [...enKeys].filter(k => !zhKeys.has(k));
  assert.deepEqual(missingInEn, [], `Keys missing in EN: ${missingInEn.join(', ')}`);
  assert.deepEqual(missingInZh, [], `Keys missing in ZH: ${missingInZh.join(', ')}`);
  assert.ok(zhKeys.size >= 80, `Expected rich i18n dictionary, got ${zhKeys.size} keys`);
  assert.equal(t('list.window', { days: 7, shown: 10, total: 20 }, 'en'), '7d · 10 / 20 papers');
  console.log(`[PASS] b) i18n strict key parity (${zhKeys.size} paired keys)`);

  // Check CONTRACT §3 localStorage key constants are preserved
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

  // (c) Full 2705 load (1d + 7d + 30d + 90d), deduplication, generation guard, retry, 30+ filter/facet assertions
  const boot = readJson(path.join(SAMPLE_DIR, 'boot.json'));
  const { fetcher, calls } = makeSampleFetcher();
  const catalog = new CatalogEngine(boot, fetcher);

  // Zero-request boot check: 1d already loaded + first_detail cached
  assert.equal(catalog.items.length, boot.manifest.index_shards['1d'].count);
  assert.ok(catalog.getCachedDetail(boot.first_detail.id), 'first_detail must be cached at boot');
  const firstDetailLoaded = await catalog.loadDetail(boot.papers[0]);
  assert.equal(firstDetailLoaded.id, boot.first_detail.id);
  assert.equal(calls.length, 0, 'Boot 1d + first_detail should make 0 network calls');

  // Incremental shard fetch: 1 -> 7 only fetches 7d.json
  await catalog.ensureWindow(7);
  assert.deepEqual(calls, ['./data/v2/index/7d.json']);
  assert.equal(catalog.items.length, 64 + 346);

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
  const p90 = raceCatalog.ensureWindow(90); // newer generation!
  resolveSlow(readJson(path.join(SAMPLE_DIR, 'index/7d.json')));
  const [res7, res90] = await Promise.all([p7, p90]);
  assert.equal(res7.stale, true, 'Older generation request must be marked stale');
  assert.equal(res90.stale, false, 'Latest generation request must not be stale');
  assert.deepEqual(res90.failed, ['30d'], 'Only failed 30d shard should be reported');
  assert.equal(raceCatalog.items.length, 64 + 346 + 1213, 'Already-loaded shards must not be discarded');

  // Retry only failed 30d shard
  const retriedUrls = [];
  const retryRes = await raceCatalog.retryFailedShards(async url => {
    retriedUrls.push(url);
    return readJson(path.join(SAMPLE_DIR, url.replace(/^\.\/data\/v2\//, '')));
  });
  assert.deepEqual(retriedUrls, ['./data/v2/index/30d.json'], 'Retry must fetch only failed shards');
  assert.equal(retryRes.failed.length, 0);
  assert.equal(raceCatalog.items.length, 2705);

  // Load remaining 30d & 90d on main catalog
  calls.length = 0;
  await catalog.ensureWindow(90);
  assert.deepEqual(calls.sort(), ['./data/v2/index/30d.json', './data/v2/index/90d.json']);
  assert.equal(catalog.items.length, 2705, 'Merged 1d+7d+30d+90d must equal 2705');
  assert.equal(new Set(catalog.items.map(x => x.id)).size, 2705, 'Zero duplicate IDs');

  // Deterministic ordering check: briefing_date desc -> score_total desc -> id asc
  const all90 = catalog.query({ days: 90 });
  assert.equal(all90.items.length, 2705);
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

  // 30+ filter, search, date window, exclude-self facet assertions
  const q1d = catalog.query({ days: 1 });
  const q7d = catalog.query({ days: 7 });
  const q30d = catalog.query({ days: 30 });
  assert.equal(q1d.items.length, 64);
  assert.equal(q7d.items.length, 64 + 346);
  assert.equal(q30d.items.length, 64 + 346 + 1082);

  // Exclude-self ("扣自身") facet semantics verification
  const qCatPulm = catalog.query({ days: 90, category: 'pulm' });
  assert.equal(qCatPulm.items.length, 1121);
  // Even with category='pulm' active, facets.category MUST still contain counts for ALL other categories!
  assert.equal(qCatPulm.facets.category.pulm, 1121);
  assert.equal(qCatPulm.facets.category.advanced, 655);
  assert.equal(qCatPulm.facets.category.perioperative, 323);
  assert.equal(qCatPulm.facets.category.surgery, 167);
  assert.equal(qCatPulm.facets.category.esophageal, 164);
  assert.equal(qCatPulm.facets.category.nodule, 140);
  assert.equal(qCatPulm.facets.category.ai_digital, 135);

  const tierSum = Object.values(qCatPulm.facets.tier).reduce((a, b) => a + b, 0);
  assert.equal(tierSum, 1121, 'Tier facet counts under category=pulm must sum to 1121');

  // Filter with tier subset + exclude-self check on tier facet
  const qTierS = catalog.query({ days: 90, tiers: new Set(['S']) });
  assert.equal(qTierS.items.length, 32);
  assert.equal(qTierS.facets.tier.S, 32);
  assert.equal(qTierS.facets.tier.A, 313, 'Exclude-self tier facet must preserve A count');

  // Run 30+ diverse combinations and verify subset/facet consistency
  const combos = [
    { days: 1, curated: true },
    { days: 7, curated: true },
    { days: 30, curated: true },
    { days: 90, curated: true },
    { days: 90, studyType: 'rct' },
    { days: 90, studyType: 'cohort' },
    { days: 90, studyType: 'review' },
    { days: 90, studyType: 'ai' },
    { days: 90, studyType: 'nct' },
    { days: 90, studyType: 'other' },
    { days: 90, category: 'advanced', studyType: 'rct' },
    { days: 90, category: 'surgery', tiers: new Set(['A', 'B']) },
    { days: 90, category: 'perioperative', curated: true },
    { days: 90, category: 'esophageal', search: 'cancer' },
    { days: 90, category: 'nodule', search: 'ct' },
    { days: 90, category: 'ai_digital', studyType: 'ai' },
    { days: 90, journal: 'J Thorac Oncol' },
    { days: 90, journal: 'Chest', tiers: new Set(['B']) },
    { days: 90, search: '43166926' },
    { days: 90, search: 'NCT' },
    { days: 90, search: 'osimertinib' },
    { days: 90, search: '肺癌' },
    { days: 90, search: '非小细胞肺癌', curated: true },
    { days: 30, tiers: new Set(['S', 'A']), studyType: 'rct' },
    { days: 30, jcat: '11', search: 'asthma' },
    { days: 7, tiers: new Set(['A', 'B', 'C']) },
    { days: 90, personalJournalKeys: new Set(['J THORAC ONCOL', 'CHEST']) },
    { days: 90, personalJournalKeys: new Set(['LANCET']), tiers: new Set(['S']) },
    { days: 90, tiers: new Set([]) }, // empty tier selection -> 0 results
    { days: 90, search: 'zzzz_no_such_keyword_999' }
  ];
  assert.ok(combos.length >= 30, 'Must run at least 30 filter combinations');
  for (const c of combos) {
    const r = catalog.query(c);
    assert.ok(r.items.length <= r.totalInWindow);
    const catFacetSum = Object.values(r.facets.category).reduce((a, b) => a + b, 0);
    if (!c.category) assert.equal(catFacetSum, r.items.length);
  }
  assert.equal(catalog.query({ days: 90, search: '43166926' }).items[0].pmid, '43166926');
  assert.equal(catalog.query({ days: 90, tiers: new Set([]) }).items.length, 0);
  console.log(`[PASS] c) 2705 load, dedup, generation race, retry, deterministic sort & ${combos.length} filter/facet assertions`);

  // (d) 90-day 2705-paper query performance benchmark (target p50 < 2 ms)
  const benchQueries = [
    { days: 90 },
    { days: 90, category: 'pulm', studyType: 'cohort' },
    { days: 90, search: 'nsclc', tiers: new Set(['S', 'A', 'B']) },
    { days: 90, search: 'immunotherapy', curated: true },
    { days: 90, journal: 'J Thorac Oncol', studyType: 'rct' }
  ];
  // Warmup JIT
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
  console.log(`[BENCH] d) 90d 2705-paper single-pass query: p50=${p50.toFixed(3)} ms, p95=${p95.toFixed(3)} ms`);
  assert.ok(p50 < 2.0, `Expected 90d p50 < 2.0 ms, got ${p50.toFixed(3)} ms`);

  // (e) Paused papers (6 papers with paused === true) & empty-translation safety
  const pausedPapers = all90.items.filter(p => p.paused === true);
  assert.equal(pausedPapers.length, 6, 'Sample-v2 must have 6 paused papers');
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

    // Tamper defense: even if detail had non-empty interpretation fields, buildDetailModel MUST withhold them
    const tampered = { ...det, pico_p_zh: 'SHOULD NOT RENDER', results_en: 'SHOULD NOT RENDER' };
    const modelZh = buildDetailModel(pp, tampered, 'zh');
    const modelEn = buildDetailModel(pp, tampered, 'en');
    assert.equal(modelZh.paused, true);
    assert.deepEqual(modelZh.sections, [], 'Paused paper must render zero interpretation sections (zh)');
    assert.deepEqual(modelEn.sections, [], 'Paused paper must render zero interpretation sections (en)');
    assert.ok(modelZh.status.note.length > 0, 'Paused paper must expose status note (zh)');
    assert.ok(modelEn.status.note.length > 0, 'Paused paper must expose status note (en)');
  }

  // Empty translation fallback safety
  const emptyZhPaper = { ...all90.items[0], title_zh: '', study_type_zh: '', zone_zh: '' };
  assert.equal(displayTitle(emptyZhPaper, 'zh'), emptyZhPaper.title_en);
  const emptyZhModel = buildDetailModel(emptyZhPaper, { abstract_zh: '', abstract_en: 'EN abstract' }, 'zh');
  assert.equal(emptyZhModel.title, emptyZhPaper.title_en);
  assert.equal(emptyZhModel.abstract, 'EN abstract');
  console.log('[PASS] e) 6 paused papers safety + empty-translation fallback');

  // (f) Trend radar aggregation validation
  const radarAll = aggregateTrends(all90.items, { anchorDate: catalog.anchorDate, lang: 'zh' });
  const radarSum = radarAll.sectors.reduce((s, x) => s + x.count, 0);
  assert.equal(radarSum, all90.items.length, 'Radar sector counts must sum to filtered paper count');
  assert.equal(radarAll.sectors.length, 7, 'Sample-v2 has 7 categories');
  const radarSub = aggregateTrends(qCatPulm.items, { anchorDate: catalog.anchorDate, lang: 'en' });
  assert.equal(radarSub.sectors.reduce((s, x) => s + x.count, 0), qCatPulm.items.length);
  const radarSrc = fs.readFileSync(path.join(REPO_ROOT, 'assets/radar.js'), 'utf8');
  assert.ok(!/blip|paper-dot|scatter/i.test(radarSrc), 'radar.js must have zero per-paper blip points');
  console.log('[PASS] f) Trend radar aggregation sum=2705 & zero per-paper blips');

  // (g) Syntax check all assets/*.js
  const assetFiles = fs.readdirSync(path.join(REPO_ROOT, 'assets')).filter(f => f.endsWith('.js'));
  assert.ok(assetFiles.length >= 6);
  for (const f of assetFiles) {
    execFileSync(process.execPath, ['--check', path.join(REPO_ROOT, 'assets', f)], { stdio: 'pipe' });
  }
  execFileSync(process.execPath, ['--check', path.join(REPO_ROOT, 'sw-retire.js')], { stdio: 'pipe' });
  console.log(`[PASS] g) node --check passed for ${assetFiles.length} assets/*.js + sw-retire.js`);

  // (h) Legacy thoradar.view.v1 compatibility: restore days & preserve legacy fields on persist
  assert.equal(normalizeSavedDays(undefined), 1);
  assert.equal(normalizeSavedDays(1), 1);
  assert.equal(normalizeSavedDays(7), 7);
  assert.equal(normalizeSavedDays(14), 30);
  assert.equal(normalizeSavedDays(90), 90);
  const legacyView = { v: 1, jcat: '1', gsec: 's_custom', gsecFolded: ['s_custom'], jcatFolded: ['1'], tiers: ['S', 'A'], days: 7, dark: false };
  const mergedView = mergeViewState(legacyView, { dark: true, days: 7, tiers: ['A', 'S'] });
  assert.equal(mergedView.jcat, '1');
  assert.equal(mergedView.gsec, 's_custom');
  assert.deepEqual(mergedView.gsecFolded, ['s_custom']);
  assert.deepEqual(mergedView.jcatFolded, ['1']);
  assert.equal(mergedView.dark, true);
  assert.equal(mergedView.days, 7);
  console.log('[PASS] h) legacy thoradar.view.v1 days restore + non-destructive merge');
}

runTests().catch(err => {
  console.error(err);
  process.exit(1);
});
