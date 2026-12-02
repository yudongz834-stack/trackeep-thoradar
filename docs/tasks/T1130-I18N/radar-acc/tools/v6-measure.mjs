
import assert from 'node:assert/strict';
import { appendFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const evidence = resolve(process.argv[2]);
const { Tab, connect, freePort, launch, startServer, wire } = await import(
  pathToFileURL(join(evidence, 'clone/tests/aicls/lib.mjs')).href
);
const target = join(evidence, 'clone/index.html');
const sizes = [[1440, 900], [1024, 768], [390, 844], [1440, 714], [1440, 660], [320, 740]];
const logFile = join(evidence, 'measure.rows.jsonl');
writeFileSync(logFile, '');
const log = (section, value) => {
  const row = JSON.stringify({ section, ...value });
  appendFileSync(logFile, row + '\n');
  console.log(row);
};
const out = { counts: [], hints: [], capacity: [], timing: [], events: [] };

function snapshot() {
  const markers = [...document.querySelectorAll('#blips .blip')];
  const listed = [...document.querySelectorAll('#queue-list button[data-select]')].map(e => e.dataset.select);
  const onDisc = new Set(markers.map(e => e.dataset.select));
  const sectors = [...document.querySelectorAll('#journal-sectors [data-jcat]')];
  const activeSectors = new Set(sectors.map(e => e.dataset.jcat));
  const papers = new Map(windowPapers().map(p => [p.id, p]));
  const listedOnDisc = listed.filter(id => onDisc.has(id)).length;
  const needed = listed.filter(id => papers.has(id) && activeSectors.has(jcatOf(papers.get(id)))).length;
  const hint = document.querySelector('#scope-overflow');
  return {
    windowCount: papers.size, scopeWidth: document.querySelector('#scope').getBoundingClientRect().width,
    marks: markers.length, dim: markers.filter(e => e.classList.contains('dim')).length,
    bySector: Object.fromEntries(sectors.map(e => [
      e.dataset.jcat, markers.filter(m => jcatOf(papers.get(m.dataset.select)) === e.dataset.jcat).length,
    ])),
    listed: listed.length, listedOnDisc, listedNotOnDisc: listed.length - listedOnDisc,
    eligibleListed: needed, excludedListed: listed.length - needed,
    overflow: needed - listedOnDisc,
    hint: hint.textContent.trim(), visible: !hint.hidden && hint.getClientRects().length > 0,
    filter: { days: state.days, quick: state.quick, jcat: state.jcat },
  };
}

function synthetic(cat, n) {
  window.v6OriginalPapers ??= PAPERS;
  const paper = window.v6OriginalPapers.find(p => jcatOf(p) === cat) ?? window.v6OriginalPapers[0];
  PAPERS = Array.from({ length: n }, (_, i) => ({
    ...paper, id: 'v6-' + cat + '-' + i, pmid: String(98000000 + i), jcat: cat,
    score_total: i === 0 ? 100 : 73 - Math.round(i * 30 / n),
    title_en: 'Synthetic ' + i, title_zh: '', study_type: 'Editorial',
    nct_id: '', pool_ext: false, tier: 'A', briefing_date: SITE_DATA.briefing_date,
  }));
  state.selected = PAPERS[0].id;
  render();
  const largest = document.querySelector('#blips .blip[data-select="' + PAPERS[0].id + '"]');
  return {
    assigned: PAPERS.filter(p => jcatOf(p) === cat).length,
    total: document.querySelectorAll('#blips .blip').length,
    maxCssWidth: largest ? parseFloat(getComputedStyle(largest).width) : null,
    unscaledNine: largest?.style.getPropertyValue('--proto-size') === '9px',
  };
}

function benchmark() {
  const idList = [...document.querySelectorAll('#blips .blip:not(.dim)')].map(e => e.dataset.select);
  if (!idList.length) throw new Error('timing scene lacks points');
  const quant = ns => {
    ns.sort((a, b) => a - b);
    return { p50: ns[Math.floor(ns.length / 2)], p90: ns[Math.floor(ns.length * .9)], n: ns.length };
  };
  const samples = (fn) => {
    const times = [];
    for (let i = -5; i < 31; i++) {
      const start = performance.now();
      fn(i + 5);
      document.querySelector('#scope').getBoundingClientRect();
      if (i >= 0) times.push(performance.now() - start);
    }
    return quant(times);
  };
  return {
    radar: samples(() => {
      const { list, base, groups, assignOf } = radarLayout;
      renderScopeBlips(list, base, groups, assignOf);
    }),
    render: samples(() => render()),
    select: samples(i => selectPaper(idList[i % idList.length])),
  };
}

function markerPlan() {
  const kinds = ['rct', 'cohort', 'review', 'ai', 'pending'];
  const markers = [...document.querySelectorAll('#blips .blip:not(.dim)')].map(el => {
    const r = el.getBoundingClientRect();
    return {
      id: el.dataset.select, x: r.x + r.width / 2, y: r.y + r.height / 2,
      radius: parseFloat(getComputedStyle(el).width) / 2 + 5,
      kind: kinds.find(k => el.classList.contains('proto-kind-' + k)) ?? 'other',
      // The hit halo of a design with a 2px border is keyed off this class.
      cohortBorder: el.classList.contains('cohort'),
    };
  });
  for (const m of markers) {
    m.slack = Infinity;
    for (const n of markers) {
      if (n.id !== m.id) m.slack = Math.min(m.slack, Math.hypot(m.x - n.x, m.y - n.y) - m.radius - n.radius);
    }
  }
  const dense = [...markers].sort((a, b) => a.slack - b.slack || a.id.localeCompare(b.id));
  const sample = new Set(dense.slice(0, 8).map(m => m.id));
  for (const kind of [...kinds, 'other']) {
    for (const mark of dense.filter(m => m.kind === kind).slice(0, 2)) sample.add(mark.id);
  }
  for (const mark of dense.filter(m => m.cohortBorder).slice(0, 2)) sample.add(mark.id);
  return markers.map(m => ({ ...m, sample: sample.has(m.id) }));
}

function observe() {
  window.v6Selection = () => ({
    selected: state.selected,
    filter: JSON.stringify([
      state.days, state.quick, state.query, state.journal, state.jcat, state.gsec, [...state.tiers].sort(),
      [...state.jcatFolded].sort(), [...state.gsecFolded].sort(),
    ]),
  });
  window.v6Click = null;
  document.addEventListener('click', e => {
    window.v6Click = {
      trusted: e.isTrusted, pointer: e.pointerType, x: e.clientX, y: e.clientY,
      mark: e.target.closest('#blips .blip')?.dataset.select ?? null,
      sector: e.target.closest('#journal-sectors [data-jcat]')?.dataset.jcat ?? null,
    };
  }, true);
}

function stage({ id, dx, dy, mobile }) {
  if (mobile) document.querySelector('#scope').scrollIntoView({ block: 'center', behavior: 'instant' });
  const el = document.querySelector('#blips .blip[data-select="' + CSS.escape(id) + '"]');
  if (!el) throw new Error('planned point disappeared: ' + id);
  const r = el.getBoundingClientRect();
  const x = r.x + r.width / 2 + dx;
  const y = r.y + r.height / 2 + dy;
  const hits = document.elementsFromPoint(x, y)
    .filter(e => e.matches('#blips .blip')).map(e => e.dataset.select);
  window.v6Click = null;
  return { x, y, hits, before: window.v6Selection() };
}

function restoreUnfiltered() {
  state.quick = 'all';
  state.query = '';
  state.journal = state.jcat = state.gsec = null;
  state.tiers = new Set(TIERS);
  state.jcatFolded = new Set(JCAT_FOLDABLE);
  state.gsecFolded = new Set();
  render();
}

const expression = (fn, value) => '(' + fn.toString() + ')(' +
  (value === undefined ? '' : JSON.stringify(value)) + ')';
const srv = await startServer({ target });
const browser = await launch({
  chrome: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  profile: join(evidence, 'independent-chrome-' + Date.now()), port: await freePort(), label: 'v6-measure',
});
const h = { cdp: await connect(browser.ver.webSocketDebuggerUrl), tabs: new Map(), origin: srv.origin };
wire(h);
const tab = new Tab(h, 'independent');
const cdp = (method, params) => h.cdp.send(method, params, tab.sid);
const ev = (fn, value) => tab.eval(expression(fn, value));
const frames = () => tab.eval('new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(1))))');
const setSize = async ([width, height], deviceScaleFactor, touch = false) => {
  await cdp('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor, mobile: width < 900 });
  await cdp('Emulation.setTouchEmulationEnabled', { enabled: touch, maxTouchPoints: 1 });
  await frames();
  const actual = await tab.eval('({ width:innerWidth,height:innerHeight,dpr:devicePixelRatio })');
  assert.deepEqual(actual, { width, height, dpr: deviceScaleFactor });
};
const setWindow = async (days) => {
  await tab.eval('(()=>{const slider=document.querySelector("#window-range");slider.value=' + days +
    ';slider.dispatchEvent(new Event("input",{bubbles:true}));return 1})()');
  if (days > 1) await tab.eval('ensureRollingData().then(() => 1)');
  await frames();
};
async function inputs(pointer, x, y) {
  if (pointer === 'touch') {
    await cdp('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y, radiusX: 1, radiusY: 1 }] });
    await cdp('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  } else {
    await cdp('Input.dispatchMouseEvent', { type: 'mousePressed', x, y, button: 'left', clickCount: 1, pointerType: 'mouse' });
    await cdp('Input.dispatchMouseEvent', { type: 'mouseReleased', x, y, button: 'left', clickCount: 1, pointerType: 'mouse' });
  }
}

let failures = 0;
try {
  console.log(browser.ver.Browser);
  await tab.open(h.origin + '/index.html');
  for (const days of [1, 7]) {
    await setWindow(days);
    for (const size of sizes) {
      await setSize(size, 1);
      const row = { size, days, ...await ev(snapshot) };
      assert.equal(row.filter.days, days);
      assert.ok(row.scopeWidth > 0 && row.eligibleListed > 0 && row.marks > 0);
      out.counts.push(row);
      log('count', row);
    }
  }
  // Read the native note and independently reconcile it with rendered paper IDs at every size.
  for (const size of sizes) {
    await setSize(size, 1);
    for (const scenario of ['all', 'cohort', '11']) {
      await ev(restoreUnfiltered);
      if (scenario !== 'all') {
        const css = scenario === 'cohort' ? '[data-quick="cohort"]' : '#journal-sectors [data-jcat="11"]';
        await tab.eval('document.querySelector(' + JSON.stringify(css) + ').dispatchEvent(new MouseEvent("click",{bubbles:true}))');
      }
      const row = { size, scenario, ...await ev(snapshot) };
      const numbers = (row.hint.match(/\d+/g) ?? []).map(Number);
      row.ok = row.filter.days === 7 &&
        row.filter.quick === (scenario === 'cohort' ? 'cohort' : 'all') &&
        row.filter.jcat === (scenario === '11' ? '11' : null) &&
        row.visible === (row.overflow > 0) &&
        (row.visible ? JSON.stringify(numbers) === JSON.stringify([row.listedOnDisc, row.listedNotOnDisc]) : !row.hint);
      out.hints.push(row);
      log('hint', row);
      if (!row.ok) failures++;
    }
  }
  await ev(restoreUnfiltered);
  for (const size of [sizes[0], sizes[2]]) {
    await setSize(size, 1);
    for (const days of [1, 7]) {
      await setWindow(days);
      const row = { size, days, ...await ev(benchmark) };
      out.timing.push(row);
      log('timing', row);
    }
  }

  await setWindow(1);
  const cats = await tab.eval('[...document.querySelectorAll("#journal-sectors [data-jcat]")].map(e=>e.dataset.jcat)');
  for (const size of sizes) {
    await setSize(size, 1);
    for (const n of [18, 45]) {
      const marks = {};
      let maxCssWidth;
      for (const cat of cats) {
        const m = await tab.eval('(' + synthetic.toString() + ')(' + JSON.stringify(cat) + ',' + n + ')');
        assert.equal(m.assigned, n);
        assert.ok(m.unscaledNine);
        marks[cat] = m.total;
        maxCssWidth = m.maxCssWidth;
      }
      const row = { size, n, maxCssWidth, marks };
      out.capacity.push(row);
      log('capacity', row);
    }
  }
  await tab.eval('PAPERS=window.v6OriginalPapers;state.selected=null;render();1');
  await ev(observe);
  for (const size of [sizes[0], sizes[2]]) {
    for (const days of [1, 7]) {
      await setWindow(days);
      for (const dpr of [1, 3]) {
        for (const pointer of ['mouse', 'touch']) {
          await setSize(size, dpr, pointer === 'touch');
          const plan = await ev(markerPlan);
          assert.ok(plan.length && plan.filter(m => m.sample).length >= 8);
          const result = {
            size, days, dpr, pointer, points: plan.length, detailedPoints: plan.filter(m => m.sample).length,
            center: [0, 0], visible: [0, 0], ring: [0, 0], wrongPaper: 0, filterFlip: 0,
            overlapWrong: 0, noTrustedClick: 0, misses: [],
          };
          for (const m of plan) {
            const inward = m.kind === 'review' ? .6 : 0;
            const sample = [['center', 0, 0]];
            if (m.sample) {
              sample.push(['visible', -.8, inward], ['visible', .8, inward]);
              for (let i = 0; i < 8; i++) {
                const theta = i * Math.PI / 4;
                const r = m.radius - 1.5;
                sample.push(['ring', Math.cos(theta) * r, Math.sin(theta) * r]);
              }
            }
            for (const [field, dx, dy] of sample) {
              const p = await ev(stage, { id: m.id, dx, dy, mobile: size[0] < 900 });
              await inputs(pointer, p.x, p.y);
              const r = await tab.eval('(async()=>{if(!window.v6Click)await new Promise(r=>setTimeout(r,60));' +
                'return {after:window.v6Selection(),click:window.v6Click}})()');
              const chosenAnotherMark = r.click?.mark && r.click.mark !== m.id && r.click.mark === r.after.selected;
              const wrongOpens = r.after.selected !== m.id &&
                (Boolean(chosenAnotherMark) || r.after.selected !== p.before.selected);
              const filterFlips = p.before.filter !== r.after.filter;
              const trusted = r.click?.trusted && r.click.pointer === pointer;
              const ok = trusted && r.click.mark === m.id && r.after.selected === m.id && !filterFlips;
              result[field][1]++;
              if (ok) {
                result[field][0]++;
              } else {
                const miss = { field, wanted: m.id, kind: m.kind, dx, dy, ...p, ...r, wrongOpens, filterFlips };
                result.misses.push(miss);
                if (!trusted) result.noTrustedClick++;
                if (wrongOpens) result.wrongPaper++;
                if (filterFlips) result.filterFlip++;
                if (wrongOpens && p.hits.includes(m.id) && p.hits.includes(r.after.selected)) {
                  result.overlapWrong++;
                  log('overlapping-hit', { size, days, dpr, pointer, ...miss });
                }
                if (filterFlips) await ev(restoreUnfiltered);
              }
            }
          }
          out.events.push(result);
          log('events', { ...result, misses: result.misses.length });
          if (result.misses.length) {
            failures += result.misses.length;
            for (const miss of result.misses) log('miss', { size, days, dpr, pointer, ...miss });
          }
        }
      }
    }
  }
  out.jsErrors = tab.errors;
  assert.equal(srv.ai.log.length, 0);
  if (out.jsErrors.length) failures += out.jsErrors.length;
} finally {
  writeFileSync(join(evidence, 'measure.json'), JSON.stringify(out, null, 2) + '\n');
  if (tab.sid) await tab.close();
  h.cdp.close();
  const remaining = await browser.stop();
  await new Promise(r => srv.server.close(r));
  if (remaining) failures++;
}
process.exitCode = failures ? 1 : 0;


