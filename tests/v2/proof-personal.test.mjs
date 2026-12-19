import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import {
  mergeReaderState, parseView, commitStorage, acceptConnection, sameConnection, withReaderLock, STORAGE_KEYS
} from '../../assets/personal.js';

import { t } from '../../assets/i18n.js';
import { connectionTests, commitReaderView, paintStars } from '../../assets/app.js';

const read = path => readFileSync(new URL('../../' + path, import.meta.url));
const mutation = process.argv.find(arg => arg.startsWith('--mutate='))?.slice(9);
const boot = JSON.parse(read('data/v2/boot.json'));
const [a, b] = boot.papers.map(p => String(p.id));
const journals = boot.journal_catalog.map(j => j.abbr.toUpperCase());
const hashes = Object.fromEntries(['personal', 'app'].map(file =>
  [file, createHash('sha256').update(read('assets/' + file + '.js')).digest('hex')]));
console.log('proof v2 sha256', hashes, 'mutation', mutation || 'none');

// Even a test-name filter that skips everything must fail this proof command.
const complete = new Set();
process.once('beforeExit', () => {
  if (complete.size !== 2) {
    console.error('INCOMPLETE PROOF: expected FA1 and FA9, completed', [...complete]);
    process.exitCode = 1;
  }
});

test('FA1 all two-tab histories through depth four', { timeout: 30000 }, async () => {
  const fields = { favs: 'S1', read: 'S2', topics: 'S3', picks: 'S4', journals: 'S5', dark: 'S7' };
  const actions = ['starA', 'starB', 'removeA', 'removeB', 'read', 'topic', 'pick', 'journal', 'theme', 'reload', 'deny'];
  const initial = { favs: [], read: [], topics: [], picks: [], journals: [], dark: false };
  const seen = new Set();
  const reached = new Set();
  let edges = 0, depth = 0;
  const report = () => console.log('FA1', {
    fields, S6: 'malformed preserved', liveness: ['L1 add', 'L2 remove/last', 'L3 failure/retry'],
    initial: [initial, 'malformed favs'], actions, tabs: 2, states: seen.size, edges, depth,
    reached: [...reached], assumptions: 'ordered synchronous lock callbacks; no crash or uncooperative writers'
  });
  try {
    const damaged = { ...initial, favs: { items: [a] } };
    const parsed = parseView(JSON.stringify(damaged));
    const stored = mutation === 'empty' ? { ...parsed.value, favs: [] } : parsed.value;
    assert.ok(parsed.damaged, 'S6 needs backup');
    assert.deepEqual(mergeReaderState(stored, initial, { ...initial, dark: true }).favs,
      damaged.favs, 'S6 malformed -> theme');
    assert.ok(parseView('{').damaged && parseView('null').damaged && !parseView(null).damaged);
    const start = { disk: initial, pages: [initial, initial], trace: [] };
    let level = [start];
    seen.add(JSON.stringify([start.disk, start.pages]));
    for (depth = 1; depth <= 4; depth++) {
      const next = [];
      for (const { disk, pages, trace } of level) {
        for (const tab of [0, 1]) for (const action of actions) {
          edges++;
          const path = [...trace, tab + ':' + action];
          const before = pages[tab];
          let after = { ...before };
          const expected = { ...disk };
          const id = tab ? b : a;
          const append = (field, value) => {
            after[field] = [...before[field], value];
            expected[field] = [...disk[field], value];
          };
          if (action === 'reload') after = disk;
          if (action === 'theme' || action === 'deny') {
            after.dark = !before.dark;
            if (action === 'theme') expected.dark = after.dark;
          }
          if (action.startsWith('star') || action.startsWith('remove')) {
            const item = action.endsWith('A') ? a : b;
            const add = action.startsWith('star');
            // An already satisfied operation in this page emits no change.
            if (before.favs.includes(item) !== add) {
              after.favs = add ? [...before.favs, item] : before.favs.filter(x => x !== item);
              const want = new Set(disk.favs);
              if (add) want.add(item);
              else want.delete(item);
              expected.favs = [...want];
            }
          }
          if (action === 'read' && !before.read.includes(id)) append('read', id);
          if (action === 'topic' && !before.topics.some(t => t.id === id)) append('topics', { id, name: journals[tab], keys: id });
          if (action === 'pick' && !before.picks.includes(journals[tab])) append('picks', journals[tab]);
          if (action === 'journal' && !before.journals.some(j => j.k === id)) append('journals', { k: id, title: id });
          let actual = disk;
          if (action !== 'reload') {
            const value = mutation === 'whole' ? after : mutation === 'noop' ? disk :
              mergeReaderState(disk, before, after);
            if (action === 'deny') {
              const storage = { getItem: () => null, setItem() { throw new Error('full'); } };
              assert.throws(() => commitStorage([['view', JSON.stringify(value)]], storage), /full/, 'L3');
              after = before;
              reached.add('deny');
            } else actual = value;
          }
          const op = path.join(' ');
          if (expected.favs.length > disk.favs.length && !actual.favs.length) assert.fail('L1 add ' + op);
          if (expected.favs.length < disk.favs.length) {
            assert.deepEqual(actual.favs, expected.favs, 'L2 remove ' + op);
            reached.add('remove');
            if (trace.includes((1 - tab) + ':star' + action.at(-1))) reached.add('opposite');
          }
          for (const [field, code] of Object.entries(fields)) {
            if (actual[field] !== expected[field]) assert.deepEqual(actual[field], expected[field], code + ' ' + op);
            if (actual[field]?.length) reached.add(code);
          }
          if (trace.at(-1) === tab + ':deny' && actual.dark !== disk.dark) reached.add('retry');
          const updated = pages.slice();
          updated[tab] = after;
          seen.add(JSON.stringify([actual, updated]));
          if (depth < 4) next.push({ disk: actual, pages: updated, trace: path });
        }
      }
      level = next;
    }
    depth--;
    assert.equal(edges, 22 + 22 ** 2 + 22 ** 3 + 22 ** 4);
    assert.ok(seen.size > 1 && depth === 4);
    for (const key of ['S1', 'S2', 'S3', 'S4', 'S5', 'remove', 'opposite', 'deny', 'retry']) {
      assert.ok(reached.has(key), 'unreachable ' + key);
    }
    for (const n of [3, 5]) {
      const picks = journals.slice(0, n);
      assert.equal(new Set(picks).size, n, 'independent picks');
      for (let i = 0; i < n; i++) {
        const prior = picks.filter((_, k) => k !== i);
        const result = mergeReaderState({ picks: prior }, { picks: [] }, { picks: [picks[i]] });
        assert.deepEqual(result.picks, [...prior, picks[i]], 'S4 preserve ' + n + ' picks, last=' + i);
      }
      console.log('S4 distinct journals, each added last', n);
    }
    await proveCommits();
    complete.add('FA1');
  } finally { report(); }
});

test('FA9 all starts and all success/failure return orders', { timeout: 30000 }, async () => {
  const states = new Set(), orders = new Set(), reached = new Set();
  let edges = 0, histories = 0, depth = 0;
  function* schedules(n, started = 0, pending = [], trace = []) {
    if (trace.length === 2 * n) yield trace;
    if (started < n) yield* schedules(n, started + 1, [...pending, started], [...trace, ['start', started]]);
    for (const id of pending) for (const result of ['ok', 'error']) {
      yield* schedules(n, started, pending.filter(i => i !== id), [...trace, [result, id]]);
    }
  }
  try {
    const cfg = { baseUrl: 'https://model.test', model: journals[0] };
    assert.ok(sameConnection(cfg, { ...cfg }), 'R2 duplicate');
    assert.ok(!sameConnection(cfg, { ...cfg, model: journals[1] }), 'R2 changed');
    // One physical request for a pending duplicate. Distinct URL, model or
    // key, plus a retry after a failure, must each open their own request.
    const requests = [];
    const panel = [];
    const group = connectionTests(() => {
      const request = Promise.withResolvers();
      requests.push(request);
      return request.promise;
    }, text => panel.push(text));
    const duplicate = [group.run(cfg), group.run({ ...cfg, baseUrl: cfg.baseUrl + '/' })];
    assert.equal(requests.length, 1, 'R2 duplicate');
    requests[0].reject(new Error('offline'));
    await Promise.all(duplicate);
    const retry = group.run(cfg);
    assert.equal(requests.length, 2, 'R2 retry');
    const url = group.run({ ...cfg, baseUrl: 'https://other.test' });
    assert.equal(requests.length, 3, 'R2 url');
    const model = group.run({ ...cfg, model: journals[1] });
    assert.equal(requests.length, 4, 'R2 model');
    const key = group.run({ ...cfg, apiKey: Symbol() });
    assert.equal(requests.length, 5, 'R2 key');
    group.invalidate();
    const count = panel.length;
    for (const req of requests.slice(1)) req.resolve('ok');
    await Promise.all([retry, url, model, key]);
    const afterInvalidation = panel.length;
    for (const n of [2, 3]) for (const trace of schedules(n)) {
      histories++;
      const tasks = [], physical = [];
      let status = '';
      const controller = connectionTests(() => {
        const task = Promise.withResolvers();
        physical.push(task);
        return task.promise;
      }, text => { status = text; });
      let latest = -1, visible = '', expected = '';
      const order = [];
      for (const [type, id] of trace) {
        edges++;
        if (type === 'start') {
          latest = id;
          visible = expected = 'waiting';
          const task = Promise.withResolvers();
          task.page = controller.run({ ...cfg, baseUrl: 'https://model' + id + '.test' });
          assert.equal(physical.length, id + 1, 'R2 url');
          assert.ok(status.includes('model' + id + '.test'), 'R3 waiting after remount');
          tasks.push(task);
          task.done = task.promise.then(result => {
            if (mutation === 'late' || (mutation !== 'reject' && acceptConnection(id, latest))) visible = result;
          });
        } else {
          order.push(id);
          const previous = status;
          if (type === 'ok') physical[id].resolve(type + id);
          else physical[id].reject(new Error('offline'));
          await tasks[id].page;
          if (id !== latest) assert.equal(status, previous, 'R1 page ' + JSON.stringify(trace));
          else {
            assert.ok(status.includes('model' + id + '.test'), 'R3 matching address');
            assert.ok(status.endsWith(type === 'ok' ? type + id : t('prefs.apiNetErr')), 'R3 page result');
          }
          tasks[id].resolve(type + id);
          await tasks[id].done;
          if (id === latest) {
            expected = type + id;
            reached.add(type);
          } else {
            reached.add('stale');
            if (type === 'ok' && expected.startsWith('error')) reached.add('late-success');
          }
          assert.equal(visible, expected, (id === latest ? 'R3' : 'R1') + ' ' + JSON.stringify(trace));
        }
        states.add(JSON.stringify([latest, visible, order]));
      }
      orders.add(order.join());
      depth = Math.max(depth, trace.length);
    }
    assert.equal(afterInvalidation, count, 'R1 saved configuration invalidates pending results');
    reached.add('retry+invalidate');
    assert.equal(orders.size, 2 + 6);
    assert.equal(histories, 3 * 4 + 15 * 8);
    assert.equal(edges, 12 * 4 + 120 * 6);
    assert.ok(states.size > 1 && depth === 6);
    for (const key of ['stale', 'late-success', 'ok', 'error']) assert.ok(reached.has(key), 'unreachable ' + key);
    complete.add('FA9');
  } finally {
    console.log('FA9 R1 latest R2 coalesce R3 finish', {
      initial: 'idle', actions: ['start', 'ok', 'error'], histories, orders: orders.size,
      states: states.size, edges, depth, reached: [...reached], assumptions: '2 or 3 starts, one settlement per request; DOM tested separately'
    });
  }
});

// Virtual milliseconds. One remote favorite is already committed at revision 2.
// This renderer sees revision 1 until the storage event. Same-time delivery goes first.
async function proveQuietWindow(install) {
  const view = STORAGE_KEYS.VIEW;
  let paths = 0, edges = 0, depth = 0;
  const states = new Set();
  for (const locked of [true, false]) for (const delay of [3500, 3999, 4000, 4001, 6000, 8001]) {
    let now = 0, notify, done = false;
    let visible = { readerRevision: 1, favs: [] };
    const jobs = [], writes = [], trace = [];
    function at(t, run) {
      const job = { t, run };
      jobs.push(job);
      return job;
    }
    install('setTimeout', (run, ms) => at(now + ms, run));
    install('clearTimeout', job => { job.cancelled = true; });
    install('window', {
      addEventListener(type, fn) { assert.equal(type, 'storage'); notify = fn; },
      removeEventListener() { notify = null; }
    });
    install('navigator', locked ? { locks: { request: (_, grant) => grant() } } : {});
    install('localStorage', {
      getItem: key => key === view ? JSON.stringify(visible) : null,
      setItem(key, raw) {
        assert.equal(key, view);
        writes.push({ at: now, ids: JSON.parse(raw).favs });
      }
    });
    install('indexedDB', { open() {
      const open = { result: { close() {}, transaction() {
        const tx = { objectStore: () => ({
          get() {
            const req = { result: { [view]: 2 } };
            queueMicrotask(() => { req.onsuccess(); tx.oncomplete(); });
            return req;
          },
          put() {}
        }) };
        return tx;
      } } };
      queueMicrotask(() => open.onsuccess());
      return open;
    } });
    at(2800, () => { visible.dark = true; });
    at(delay, () => {
      visible = { readerRevision: 2, favs: [a] };
      notify?.({ key: view });
    });
    const state = { readIds: new Set(), savedIds: new Set() };
    const saving = withReaderLock(commit => {
      commitReaderView(state, { before: {}, next: {}, field: 'favs', id: b },
        JSON.parse(localStorage.getItem(view)), [], commit);
    }).finally(() => { done = true; });
    for (let step = 0; step < 6; step++) {
      await new Promise(resolve => setImmediate(resolve));
      states.add(JSON.stringify([locked, now, visible, done]));
      if (done) break;
      jobs.sort((x, y) => x.t - y.t);
      const job = jobs.find(x => !x.cancelled);
      assert.ok(job, 'FH4 pending save without event');
      now = job.t;
      trace.push(now);
      job.cancelled = true;
      job.run();
    }
    assert.ok(done, 'FH4 stalled after second window');
    await saving;
    console.log('FH4', JSON.stringify({ locked, delay, trace, writes }));
    assert.deepEqual(writes, [{ at: Math.min(delay, 8000), ids: delay <= 8000 ? [a, b] : [b] }],
      'FH4 changed raw must restart quiet window, delay=' + delay);
    paths++;
    depth = Math.max(depth, trace.length);
    edges += trace.length;
  }
  assert.equal(paths, 12);
  console.log('FH4 v1 revision 1→2; raw@2800, notify, timeout; microtasks for IO, not browser latency',
    { paths, states: states.size, edges, depth });
}

// Faults at each IO boundary of the production lock/transaction/commit path.
// No sleep drives this model: an explicit notification changes the observed version.
async function proveCommits() {
  const modes = ['ok', 'deny-first', 'deny-view', 'rollback', 'post', 'abort'];
  const view = STORAGE_KEYS.VIEW;
  const backup = view + '.backup';
  const states = new Set(), reached = new Set();
  let histories = 0, edges = 0, depth = 0;
  const saved = new Map();
  const warnings = [];
  function install(key, value) {
    if (!saved.has(key)) saved.set(key, Object.getOwnPropertyDescriptor(globalThis, key));
    Object.defineProperty(globalThis, key, { configurable: true, value });
  }
  try {
    await proveQuietWindow(install);
    install('console', { ...console, warn: message => warnings.push(message) });
    for (const locked of [true, false]) for (const late of [true, false])
      for (const first of modes) for (const second of modes) {
        histories++;
        const trace = [];
        const note = event => { trace.push(event); reached.add(event); edges++; };
        const state = { readIds: new Set(), savedIds: new Set([b]) };
        let expected = [b], versions = { [view]: 1 }, stale = late;
        const disk = new Map([[view, JSON.stringify({ favs: [b], readerRevision: 1 })], [backup, 'old']]);
        const button = {
          dataset: { star: a }, outerHTML: 'aria-pressed="false"',
          getAttribute() { return /aria-pressed="(true|false)"/.exec(this.outerHTML)?.[1]; }
        };
        let mode;
        const path = code => code + ' ' + JSON.stringify({ locked, late, first, second, trace });
        install('localStorage', {
          getItem(key) {
            note('read');
            if (stale && key === view) return null;
            return disk.get(key) ?? null;
          },
          setItem(key, value) {
            const undo = value === 'old';
            note(undo ? 'undo' : 'write');
            assert.ok(!stale, path('C4 stale write'));
            if ((mode === 'deny-first' && key === backup) ||
                (mode === 'deny-view' && key === view) || (mode === 'rollback' && (key === view || undo))) {
              throw new Error('denied');
            }
            disk.set(key, value);
          }
        });
        install('navigator', locked ? { locks: { request: async (name, grant) => {
          assert.equal(name, 'thoradar.reader');
          note('grant');
          return grant();
        } } } : {});
        install('window', {
          addEventListener(name, deliver) {
            assert.equal(name, 'storage');
            assert.ok(stale, path('C4 unexpected wait'));
            note('wait');
            queueMicrotask(() => { note('notify'); stale = false; deliver(); });
          },
          removeEventListener() {}
        });
        install('indexedDB', { open() {
          const open = { result: {
            close() {},
            transaction(store, kind) {
              assert.equal(kind, 'readwrite');
              note(locked ? 'transaction' : 'no-lock');
              let staged;
              const tx = { objectStore: () => ({
                get() {
                  const req = { result: versions };
                  queueMicrotask(() => {
                    req.onsuccess();
                    if (mode === 'abort' && staged) {
                      note('abort');
                      tx.onabort();
                    } else {
                      if (staged) versions = staged;
                      tx.oncomplete();
                    }
                  });
                  return req;
                },
                put(next) { staged = next; }
              }) };
              return tx;
            }
          } };
          queueMicrotask(() => open.onsuccess());
          return open;
        } });
        for (mode of [first, second]) {
          const before = new Map(disk);
          let failure;
          try {
            await withReaderLock(commit => {
              assert.ok(!stale, path('C4 stale merge'));
              note('merge');
              const data = JSON.parse(localStorage.getItem(view));
              commitReaderView(state, { before: {}, next: {}, field: 'favs', id: a },
                data, [[backup, 'new']], commit);
              if (mode === 'post') {
                note('post');
                throw new Error('after commit');
              }
            });
          } catch (error) {
            if (error instanceof assert.AssertionError) throw error;
            failure = error;
          }
          note('receipt');
          const ok = ['ok', 'post', 'abort'].includes(mode);
          if (ok) {
            expected = expected.includes(a) ? [b] : [b, a];
            assert.deepEqual(JSON.parse(disk.get(view)).favs, expected, path('C1 commit'));
            assert.equal(disk.get(backup), 'new', path('C1 backup'));
            assert.equal(failure, undefined, path('C3 committed'));
            if (['deny-first', 'deny-view', 'rollback'].includes(first)) reached.add('retry');
          } else {
            assert.ok(failure, path('C2 rejection'));
            if (mode === 'rollback' && before.get(backup) === 'old') {
              assert.ok(failure instanceof AggregateError, path('C2 rollback incomplete'));
              assert.equal(disk.get(backup), 'new', path('C2 divergence'));
              assert.equal(disk.get(view), before.get(view), path('C2 view unchanged'));
              reached.add('incomplete');
            } else {
              assert.deepEqual(disk, before, path('C2 restored'));
            }
          }
          note('redraw');
          assert.deepEqual([...state.savedIds], expected, path('C5 last acknowledged'));
          if (!failure) paintStars([button], state.savedIds, new Map(), 'zh');
          assert.equal(button.getAttribute('aria-pressed'), String(expected.includes(a)), path('C5 painted star'));
          states.add(JSON.stringify([locked, late, mode, [...disk], versions, expected, !!failure]));
        }
        if (late) assert.ok(trace.indexOf('notify') < trace.indexOf('merge') && trace.includes('wait'), path('C4 ordering'));
        assert.equal(trace.includes('grant'), locked);
        depth = Math.max(depth, trace.length);
      }
    assert.equal(histories, 144);
    assert.equal(warnings.length, 96, 'C3 every late error logged');
    assert.ok(warnings.every(text => text === 'Reader data saved, follow-up failed'));
    for (const event of ['grant', 'no-lock', 'wait', 'notify', 'read', 'merge', 'write', 'undo',
      'post', 'abort', 'receipt', 'redraw', 'retry', 'incomplete']) assert.ok(reached.has(event), 'missing ' + event);
    console.log('C1-C5 initial one star, two toggles, modes', modes, {
      histories, edges, warnings: warnings.length, states: states.size, depth, reached: [...reached],
      assumptions: 'serialized readwrite callbacks, one delayed event, no crash. DOM/real IDB tested in Chrome'
    });
  } finally {
    for (const [key, descriptor] of saved) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor);
      else delete globalThis[key];
    }
  }
}
