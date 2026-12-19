# 本机运行，不在发布闸里。E:/Python/python.exe -B tests/site/personal.py [FA1 ...]
"""Chrome only. Real site files and exported settings, no server or live endpoints."""
import hashlib
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = 'https://site.test/'
BOOT = json.loads((ROOT / 'data/v2/boot.json').read_text(encoding='utf-8'))
JOURNAL = BOOT['journal_catalog'][0]
CUSTOM = JOURNAL['abbr'] + ' Reader'
VIEW = 'thoradar.view.v1'
AI = 'thoradar.ai.v1'
errors = []
failures = []


def check(ok, label, actual=''):
    print(case, 'PASS' if ok else 'FAIL', label, actual, flush=True)
    if not ok:
        failures.append((case, label))


def lock_count(p):
    return p.evaluate("""async () => {
      if (!navigator.locks) return 0;
      const {held, pending} = await navigator.locks.query();
      return [...held, ...pending].filter(l => l.name === 'thoradar.reader').length;
    }""")


def settled(p):
    # Wait on the resolved number. A Promise returned to a polling predicate can itself be truthy.
    deadline = time.monotonic() + 5
    while lock_count(p):
        if time.monotonic() >= deadline:
            raise TimeoutError('reader lock still held or queued')
        p.wait_for_timeout(10)


def click(p, selector, i=0):
    p.locator(selector).nth(i).click()
    settled(p)


def prefs(p, tab=2):
    click(p, '[data-view="2"]')
    click(p, f'[data-tab="{tab}"]')


def get(p, key=VIEW):
    return p.evaluate('k => JSON.parse(localStorage.getItem(k))', key)


def snapshot(p):
    return p.evaluate('() => ({...localStorage})')


def toast(p):
    return p.locator('#toast').inner_text()


def fresh(p):
    p.reload()
    p.wait_for_selector('.item [data-star]')


def exported(p):
    prefs(p)
    with p.expect_download() as download:
        p.locator('[data-act=export]').click()
    return json.loads(download.value.path().read_bytes())


def ingest(p, obj):
    p.eval_on_selector('#toast', "e => {e.hidden=true; e.textContent=''}")
    p.set_input_files('#import', {'name': 'reader.json', 'mimeType': 'application/json',
                                  'buffer': json.dumps(obj).encode()})
    p.wait_for_selector('#toast:not([hidden])')
    return toast(p)


def deny(p, key='*'):
    p.evaluate("""key => {
      window.originalSet ??= Storage.prototype.setItem;
      Storage.prototype.setItem = function(k, v) {
        if (key === '*' || key === k) throw new DOMException('full','QuotaExceededError');
        return window.originalSet.call(this,k,v);
      }
    }""", key)


def add_dir(p, name):
    prefs(p, 0)
    p.fill('#topic-form [name=name]', name)
    p.fill('#topic-form [name=keys]', name)
    click(p, '#topic-form button[type=submit]')


def custom(p, name):
    prefs(p, 1)
    click(p, '[data-jtab="2"]')
    p.fill('#add-journal input', name)
    click(p, '#add-journal button')


def open_page(ctx):
    p = ctx.new_page()
    p.on('pageerror', lambda exc: errors.append(exc.name))
    p.on('dialog', lambda d: d.accept() if accept else d.dismiss())
    p.goto(ORIGIN)
    p.wait_for_selector('.item [data-star]')
    return p


def expect_stars(p, ids):
    # A remote tab may receive its storage event just after the writer releases the lock.
    deadline = time.monotonic() + 1
    while True:
        actual = get(p)['favs']
        if set(actual) == set(ids) or time.monotonic() >= deadline:
            return actual
        p.wait_for_timeout(15)


def fa1(p):
    q = open_page(p.context)
    ids = p.locator('.item [data-star]').evaluate_all('els => els.slice(0,2).map(e=>e.dataset.star)')
    assert len(set(ids)) == 2
    click(p, '.item [data-star]')
    click(q, '[data-act=theme]')
    check(get(q)['favs'] == ids[:1], 'theme preserves star', get(q)['favs'])
    click(q, '.item [data-star]', 1)
    fresh(p)
    check(set(get(p)['favs']) == set(ids) and p.locator('.item .star.active').count() == 2,
          'two stars after reload', get(p)['favs'])
    click(p, '.item [data-star]')
    click(q, '[data-act=theme]')
    fresh(p)
    check(get(p)['favs'] == ids[1:], 'remove survives theme', get(p)['favs'])
    click(q, '.item [data-star]', 1)
    actual = expect_stars(p, [])
    check(ids[1] not in actual, 'opposite actions, last removal', actual)
    for i, page in enumerate((p, q)):
        click(page, '.entry[data-id]', i)
        click(page, '[data-act=toggle-read]')
    fresh(p)
    check(set(get(p)['read']) == set(ids), 'both read', get(p)['read'])
    for i, page in enumerate((p, q)):
        add_dir(page, CUSTOM + str(i))
        prefs(page, 1)
        click(page, '[data-journal]', i)
        custom(page, CUSTOM + str(i))
    fresh(p)
    out = exported(p)
    keys = {CUSTOM.upper() + str(i) for i in range(2)}
    check(keys <= {d['name'].upper() for d in out['dirs']}, 'both topics', len(out['dirs']))
    picks = set(out['myJournals']['picks'])
    check(keys <= picks and not picks.intersection(j['abbr'].upper() for j in BOOT['journal_catalog'][:2]),
          'both picks and deselections', len(picks))
    check(keys == {j['k'] for j in out['extJournals']['journals']}, 'both custom', len(out['extJournals']['journals']))
    bad = p.evaluate("""([k,ids]) => {const v=JSON.parse(localStorage[k]);v.favs={items:ids};
        return localStorage[k]=JSON.stringify(v)}""", [VIEW, ids])
    fresh(p)
    settled(p)
    note = toast(p)
    click(p, '[data-act=theme]')
    copies = [k for k, v in snapshot(p).items() if k != VIEW and v == bad]
    check(get(p)['favs'] == {'items': ids} and copies and '恢复' in note, 'bad favorites kept + backup', (copies, note))
    prefs(p)
    check('已导入' in ingest(p, {**out, 'favs': ids}) and get(p)['favs'] == ids, 'repair by import')
    fresh(p)
    fresh(q)
    for i in range(3):
        # Hold the actual write lock, queue two real clicks, release, then check both commits.
        p.evaluate("""() => new Promise(ready => {
          navigator.locks.request('thoradar.reader', () => new Promise(done => {
            window.release = done; ready();
          }));
        })""")
        for idx, page in enumerate((p, q)):
            page.locator(f'.item [data-star="{ids[idx]}"]').click()
        count = p.evaluate('async () => (await navigator.locks.query()).pending.length')
        p.evaluate('() => window.release()')
        settled(p)
        wanted = ids if i % 2 else []
        actual = [expect_stars(page, wanted) for page in (p, q)]
        check(count == 2 and all(set(values) == set(wanted) for values in actual),
              'two pending writes round ' + str(i), (count, actual))
    fresh(p)
    fresh(q)
    click(p, '.item [data-star]')
    fresh(q)
    click(q, '.item [data-star]')
    check(ids[0] not in expect_stars(p, []), 'other tab cancels same article')
    click(q, '.item [data-star]')
    fresh(p)
    check(get(p)['favs'] == ids[:1], 'other tab restores same article')

    # Model a renderer that still sees the previous localStorage value at lock grant.
    q.evaluate("""k => {
      const get = Storage.prototype.getItem, set = Storage.prototype.setItem;
      const stale = localStorage.getItem(k);
      window.writes = 0;
      Storage.prototype.getItem = function(key) {
        return key === k ? stale : get.call(this, key);
      };
      Storage.prototype.setItem = function(key, value) {
        if (key === k) window.writes++;
        set.call(this, key, value);
      };
      window.deliver = () => {
        Storage.prototype.getItem = get;
        window.dispatchEvent(new StorageEvent('storage', {key:k}));
      };
    }""", VIEW)
    click(p, '.item [data-star]', 1)
    q.eval_on_selector('[data-act=theme]', 'e=>e.click()')
    q.wait_for_timeout(60)
    early = q.evaluate('() => window.writes')
    q.evaluate('() => window.deliver()')
    settled(q)
    check(early == 0 and q.evaluate('() => window.writes') == 1 and set(get(q)['favs']) == set(ids),
          'stale renderer waits for storage event', (early, get(q)['favs']))


def fa2(p):
    global accept
    add_dir(p, CUSTOM)
    orig = exported(p)
    assert len(orig['dirs']) == 4
    before = snapshot(p)
    empty = {**orig, 'dirs': []}
    result = ingest(p, {**empty, 'extJournals': {'journals': [None]}})
    check('无法导入' in result and snapshot(p) == before, 'rejected unchanged', (result, len(get(p, 'thoradar.topics.v1')['topics'])))
    fresh(p)
    check(len(exported(p)['dirs']) == 4, 'four after reload')
    accept = False
    p.set_input_files('#import', {'name': 'cancel.json', 'mimeType': 'application/json',
                                  'buffer': json.dumps(empty).encode()})
    p.wait_for_timeout(120)
    accept = True
    check(snapshot(p) == before, 'cancel unchanged')
    for key in ('thoradar.myjournals.v1', VIEW, 'thoradar.lang.v1'):
        deny(p, key)
        result = ingest(p, {**empty, 'lang': 'en', 'dark': True, 'myJournals': {'picks': [JOURNAL['abbr']]}})
        check('没有保存' in result and snapshot(p) == before, 'rollback ' + key, result)
    deny(p, '')
    check('已导入' in ingest(p, empty) and get(p, 'thoradar.topics.v1')['topics'] == [], 'retry succeeds')


def fa3(p):
    custom(p, CUSTOM)
    orig = exported(p)
    before = snapshot(p)
    for item in (CUSTOM, 42, None, {}, {'k': 1}, {'title': ' '}, {'k': CUSTOM, 'nlm': 3}):
        result = ingest(p, {**orig, 'extJournals': {'v': 1, 'journals': [item]}})
        check('无法导入' in result and '期刊' in result and snapshot(p) == before,
              'invalid journal ' + str(item), result)
    prefs(p, 1)
    prefs(p)
    check('已导入' in ingest(p, orig), 'new export roundtrip')
    old = {'v': 1, 'selected': orig['myJournals']['picks'], 'limit': True, 'extra': [CUSTOM]}
    check('已导入' in ingest(p, old) and get(p, 'thoradar.myjournals.v1')['filterOn'], 'legacy selected + extra')


def fa4(p):
    cfg = exported(p)
    deny(p)

    def rejected(label, status='#toast'):
        p.wait_for_timeout(90)
        msg = p.locator(status).inner_text()
        check('没有保存' in msg and '已保存' not in msg and '已导入' not in msg, label, msg)
        p.eval_on_selector('#toast', "e=>{e.hidden=true;e.textContent=''}")

    setup_form(p)
    click(p, '#api-form [type=submit]')
    rejected('api', '#api-status')
    ingest(p, cfg)
    rejected('import')
    click(p, '[data-view="0"]')
    for selector in ('.item [data-star]', '[data-act=toggle-read]', '[data-act=theme]', '[data-act=lang]'):
        click(p, selector)
        rejected(selector)
    fresh(p)
    deny(p)
    add_dir(p, CUSTOM)
    rejected('topic')
    prefs(p, 1)
    for selector in ('[data-journal]', '#restrict', '[data-act=clear-core]'):
        click(p, selector)
        rejected(selector)
    custom(p, CUSTOM)
    rejected('custom')
    deny(p, '')
    custom(p, CUSTOM)
    msg = toast(p)
    added = get(p, 'thoradar.journals.ext.v1')
    check('已' in msg and added and added['journals'][0]['title'] == CUSTOM, 'retry custom', msg)
    deny(p)
    click(p, '[data-act=remove-custom-journal]')
    rejected('remove custom')


def fa6(p):
    custom(p, CUSTOM)
    orig = exported(p)
    before = snapshot(p)
    for field, value in (('extJournals', []), ('days', 'bad'), ('lang', 'fr'), ('dark', 1),
                         ('read', [None]), ('favs', [{}]), ('selected', 2), ('extra', [None])):
        msg = ingest(p, {**orig, field: value})
        check('无法导入' in msg and snapshot(p) == before, 'invalid ' + field, msg)
    msg = ingest(p, {'dark': True})
    check('0 个方向' in msg and '0 本期刊' in msg and '0 条收藏' in msg, 'partial counts', msg)


def fa7(p):
    custom(p, CUSTOM)
    orig = exported(p)
    entry = orig['extJournals']['journals'][0]
    obj = {**orig, 'myJournals': {'picks': [JOURNAL['abbr'], JOURNAL['abbr'].upper(), CUSTOM]},
           'extJournals': {'journals': [entry, entry, {'k': JOURNAL['abbr'], 'title': 'Mixed'}]}}
    msg = ingest(p, obj)
    check('2 本期刊' in msg and JOURNAL['abbr'].upper() in msg.upper() and CUSTOM in msg,
          'unique count + named omissions', msg)

    def summary():
        prefs(p, 1)
        click(p, '[data-jtab="2"]')
        return p.locator('#journal-count').inner_text(), p.locator('[data-journal]').count()

    first = summary()
    fresh(p)
    after = summary()
    check(first == after and first[1] == 1, 'summary stable', (first, after))
    obj['myJournals']['picks'][-1] = CUSTOM + ' Missing'
    obj['extJournals']['journals'] = obj['extJournals']['journals'][-1:] * 2
    before = journal_bytes(p)
    msg = ingest(p, obj)
    check('1 本期刊无法识别' in msg and 'Missing' in msg and '未导入期刊设置' in msg
          and journal_bytes(p) == before and summary() == after, 'unmatched named, journals unchanged', msg)


def fa8(p):
    paper = json.loads((ROOT / 'data/v2/index/7d.json').read_text(encoding='utf-8'))['papers'][0]
    pid = paper['id']
    click(p, '[data-days="7"]')
    p.fill('#q', paper['title_en'][:50])
    click(p, f'.item [data-star="{pid}"]')
    click(p, '[data-days="1"]')
    fresh(p)
    prefs(p)
    target = f'button[data-favorite="{pid}"]'
    check(p.locator(target).count() == 1, 'old row opens', p.locator(target).count())
    if p.locator(target).count():
        click(p, target)
        p.wait_for_selector(f'.desk [data-paper="{pid}"]')
        check(get(p)['days'] >= 7, 'expanded to correct paper', get(p)['days'])


def setup_form(p):
    p.fill('#api-form [name=url]', 'https://model.test/v1')
    p.fill('#api-form [name=model]', 'reader')
    # Disposable browser-only marker. No login, request headers or key values are read by the probe.
    p.eval_on_selector('#api-form [name=apiKey]', 'e=>e.value=crypto.randomUUID()')


def configure(p):
    prefs(p)
    setup_form(p)
    click(p, '#api-form [type=submit]')
    click(p, '[data-view="1"]')
    p.wait_for_selector('[data-act=deep-review]')


def reply(p, body, code=200, i=0):
    deadline = time.monotonic() + 3
    while len(pending) <= i and time.monotonic() < deadline:
        p.wait_for_timeout(15)
    r = pending.pop(i)
    if body is None:
        r.abort()
    else:
        r.fulfill(status=code, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'},
                  body=body if isinstance(body, str) else json.dumps(body))
    p.wait_for_timeout(120)


def review(text):
    return {'choices': [{'message': {'content': text}}]}


def fa5(p):
    configure(p)
    deny(p, 'thoradar.deepreview.v1')
    click(p, '[data-act=deep-review]')
    reply(p, review(CUSTOM))
    msg = toast(p)
    check(CUSTOM in p.locator('.deep-box').inner_text() and '这次的结果没有存下来，关掉页面后需要重新生成' in msg,
          'full text + cache warning', (p.locator('.deep-box').inner_text()[:50], msg))
    if p.locator('[data-act=deep-review-regen]').count():
        deny(p, '')
        click(p, '[data-act=deep-review-regen]')
        reply(p, review(CUSTOM + ' again'))
        check(p.locator('#toast').is_hidden() or '这次的结果没有存下来' not in toast(p),
              'cache retry clears failure', toast(p))
        check('again' in p.locator('.deep-box').inner_text() and get(p, 'thoradar.deepreview.v1'), 'regenerate saved')


def fa9(p):
    prefs(p)
    setup_form(p)
    click(p, '[data-act=test-api]')
    p.fill('#api-form [name=url]', 'https://other.test/v1')
    click(p, '[data-act=test-api]')
    reply(p, {}, 503, 1)
    latest = p.inner_text('#api-status')
    reply(p, {'data': [{'id': 'reader'}]})
    check('503' in latest and p.inner_text('#api-status') == latest, 'ignore late success', p.inner_text('#api-status'))
    for _ in range(2):
        click(p, '[data-act=test-api]')
    p.wait_for_timeout(150)
    check(len(pending) == 1, 'single in-flight request', len(pending))
    while pending:
        reply(p, {'data': [{'id': 'reader'}]})
    check('成功' in p.inner_text('#api-status'), 'successful retry')


def fa10(p):
    prefs(p)
    setup_form(p)
    click(p, '[data-act=test-api]')
    click(p, '[data-view="0"]')
    prefs(p)
    reply(p, {'data': [{'id': 'reader'}]})
    check('成功' in p.inner_text('#api-status'), 'status after remount', p.inner_text('#api-status'))


def fa11(p):
    configure(p)
    text = '文' * 3000 + 'END'
    click(p, '[data-act=deep-review]')
    reply(p, review(text))
    result = p.inner_text('.deep-block p')
    check(result == text, 'full first display', len(result))
    fresh(p)
    click(p, '[data-view="1"]')
    result = p.inner_text('.deep-block p')
    check(result == text or '已截断' in result, 'cache complete or marked', (len(result), result[-6:]))


def fa12(p):
    prefs(p)
    setup_form(p)
    session = '#api-form [name=sessionOnly]'
    check(p.is_checked(session) and '第三方脚本' in p.inner_text('#api-form'), 'session default + warning', p.is_checked(session))
    click(p, '#api-form [type=submit]')
    stored = '() => Boolean(JSON.parse(localStorage["thoradar.ai.v1"])?.apiKey)'
    check(not p.evaluate(stored), 'no key on disk by default')
    p.uncheck(session)
    click(p, '#api-form [type=submit]')
    fresh(p)
    prefs(p)
    check(p.evaluate(stored) and '已存' in p.inner_text('#api-form'), 'existing disk warning')
    click(p, '[data-act=lang]')
    check(p.evaluate(stored) and 'third-party' in p.inner_text('#api-form'), 'English warning')


def fa13(p):
    custom(p, CUSTOM)
    checkbox = p.locator('.journals [data-journal]')
    remove = p.locator('[data-act=remove-custom-journal]')
    check(p.get_by_role('checkbox', name=CUSTOM, exact=True).count() == 1 and
          CUSTOM in remove.aria_snapshot() and '删除' in remove.aria_snapshot(),
          'accessible names', (checkbox.aria_snapshot(), remove.aria_snapshot()))


def fa14(p):
    configure(p)
    for lang, terms in [('zh', ['网络', '格式', '空']), ('en', ['network', 'format', 'empty'])]:
        if lang == 'en':
            click(p, '[data-act=lang]')
        for mode in ('deep-review', 'test-api'):
            if mode == 'test-api':
                prefs(p)
            for term, body in zip(terms, [None, '{', review('') if mode == 'deep-review' else {'data': []}]):
                click(p, f'[data-act={mode}]')
                reply(p, body)
                msg = toast(p) if mode == 'deep-review' else p.inner_text('#api-status')
                check(term in msg.lower() and ('重试' if lang == 'zh' else 'retry') in msg.lower(),
                      f'{lang} {mode} {term}', msg)
        click(p, '[data-view="1"]')
    # Shorten only the clock. Both real fetch calls must attach their own timeout.
    p.evaluate("""() => {
      const original = AbortSignal.timeout.bind(AbortSignal);
      AbortSignal.timeout = () => original(100);
    }""")
    for mode in ('deep-review', 'test-api'):
        if mode == 'test-api':
            prefs(p)
        click(p, f'[data-act={mode}]')
        p.wait_for_timeout(300)
        msg = toast(p) if mode == 'deep-review' else p.inner_text('#api-status')
        check('timeout' in msg.lower() and 'retry' in msg.lower(), mode + ' timeout', msg)
        while pending:
            pending.pop().abort()


PICKS = 'thoradar.myjournals.v1'
EXTRA = 'thoradar.journals.ext.v1'
TOPICS = 'thoradar.topics.v1'
STAR = '.item [data-star]'


def journal_bytes(p):
    disk = snapshot(p)
    return (disk.get(PICKS), disk.get(EXTRA))


def revision_snapshot(p):
    return p.evaluate("""() => new Promise((resolve, reject) => {
      const db = indexedDB.open('thoradar.reader');
      db.onerror = () => reject(db.error);
      db.onsuccess = () => {
        const tx = db.result.transaction('versions');
        const req = tx.objectStore('versions').get('latest');
        tx.oncomplete = () => { db.result.close(); resolve(JSON.stringify(req.result)); };
        tx.onabort = () => reject(tx.error);
      };
    })""")


def change_catalog(p, rows):
    marker = '<script id="thoradar-boot" type="application/json">'
    head, rest = (ROOT / 'index.html').read_text(encoding='utf8').split(marker)
    raw, tail = rest.split('</script>', 1)
    boot = json.loads(raw)
    boot['journal_catalog'] = rows
    html = head + marker + json.dumps(boot).replace('<', r'\u003c') + '</script>' + tail
    p.route(ORIGIN, lambda r: r.fulfill(body=html, content_type='text/html; charset=utf-8'))


PACKAGE = ORIGIN + 'data/v2/boot.json'
CATALOG_HINT = '期刊名册未加载。请刷新页面，等名册恢复后再试。'
OFFICIAL = [j for j in BOOT['journal_catalog'] if j['pool'] == 'official']


def fh1(p):
    prefs(p, 1)
    click(p, '[data-journal]', -1)
    old = get(p, PICKS)['picks']
    assert len(old) == len(OFFICIAL) - 1
    backup = exported(p)
    wanted = [j['abbr'].upper() for j in OFFICIAL[1:]]
    assert len(wanted) == len(old) and wanted != old
    ids = [row['id'] for row in BOOT['papers']]
    if len(ids) < 2:
        print('今天没验到两篇不同的收藏和已读样本')
    backup.update(myJournals={'v': 1, 'picks': wanted, 'filterOn': True},
                  extJournals={'v': 1, 'journals': [{'title': CUSTOM}]},
                  dirs=[{'name': CUSTOM[:20], 'keys': CUSTOM}], lang='en', days=7,
                  dark=True, favs=ids[:1], read=ids[-1:])
    change_catalog(p, OFFICIAL[1:2])
    fresh(p)
    prefs(p, 1)
    assert p.locator('[data-journal]').count() == 1
    before = journal_bytes(p)
    msg = ingest(p, backup)
    view = get(p)
    check(journal_bytes(p) == before, 'FH1 both journal keys byte identical',
          (len(old), len(get(p, PICKS)['picks']), msg))
    check(str(len(wanted)-1) in msg and all(x in msg for x in wanted[1:6]) and
          wanted[6] not in msg and 'Journal settings were not imported' in msg and
          'Other settings imported' in msg, 'FH1 unknown count and five examples', msg)
    check(view['favs'] == ids[:1] and view['read'] == ids[-1:] and view['days'] == 7 and view['dark']
          and snapshot(p)['thoradar.lang.v1'] == 'en'
          and get(p, 'thoradar.topics.v1')['topics'][0]['keys'] == CUSTOM, 'FH1 other sections')
    fresh(p)
    check(journal_bytes(p) == before, 'FH1 reload preserves original', len(get(p, PICKS)['picks']))
    p.unroute(ORIGIN)
    fresh(p)
    msg = ingest(p, backup)
    fresh(p)
    check(get(p, PICKS)['picks'] == wanted and get(p, PICKS)['filterOn'] and
          get(p, EXTRA)['journals'][0]['title'] == CUSTOM, 'FH1 same file retry', msg)


def fh_empty(p):
    custom(p, CUSTOM)
    prefs(p, 1)
    click(p, '#restrict')
    before = journal_bytes(p)
    for legacy in (False, True):
        for picks in ([], [JOURNAL['abbr'], CUSTOM + ' Unknown']):
            obj = ({'selected': picks, 'limit': False, 'extra': []} if legacy else
                   {'myJournals': {'picks': picks, 'filterOn': False}, 'extJournals': {'journals': []}})
            msg = ingest(p, {**obj, 'dark': not bool((get(p) or {}).get('dark'))})
            reason = '选刊名单为空' if not picks else '1 本期刊无法识别'
            check(journal_bytes(p) == before and reason in msg and '未导入期刊设置' in msg
                  and '其余已导入' in msg, f'FH2 keep empty/unknown legacy={legacy}', msg)
            if journal_bytes(p) != before:
                # Exercise each case against the same valid reader selection.
                ingest(p, {'myJournals': json.loads(before[0]), 'extJournals': json.loads(before[1])})
                before = journal_bytes(p)
    name = JOURNAL['abbr']
    msg = ingest(p, {'selected': [name, name.lower(), name], 'limit': True})
    check(get(p, PICKS)['picks'] == [name.upper()] and '重复' in msg and name in msg,
          'FH1 duplicates still import', msg)


def fh_missing(p):
    prefs(p, 1)
    click(p, '[data-journal]', -1)
    backup = exported(p)
    wanted = backup['myJournals']['picks']
    backup['dark'] = True
    for fault in ('404', 'invalid', 'hold'):
        held, hits = [], []

        def unavailable(r):
            hits.append(fault)
            if fault == 'hold':
                held.append(r)
            elif fault == 'invalid':
                r.fulfill(json={**BOOT, 'journal_catalog': []})
            else:
                r.fulfill(status=404, body='missing')

        change_catalog(p, [])
        p.route(PACKAGE, unavailable)
        p.reload()
        p.wait_for_selector('.item [data-star]', timeout=12500)
        prefs(p, 1)
        assert hits == [fault] and p.locator('[data-journal]').count() == 0
        prefs(p)
        before = snapshot(p), revision_snapshot(p)
        msg = ingest(p, backup)
        settled(p)
        same = (snapshot(p), revision_snapshot(p)) == before
        check(same, 'FH4 absent catalog rejects before writing ' + fault,
              (msg, len(get(p, PICKS)['picks']), same))
        check(msg == CATALOG_HINT, 'FH3 recovery hint ' + fault, msg)
        for route in held:
            route.abort()
        p.unroute(PACKAGE)
        # Leave the embedded catalog broken. Only the restored package can recover it.
        fresh(p)
        prefs(p, 1)
        assert p.locator('[data-journal]').count() == len(OFFICIAL)
        msg = ingest(p, backup)
        check('已导入' in msg and get(p, PICKS)['picks'] == wanted and get(p)['dark'] == backup['dark'],
              'FH4 reload same file ' + fault, (len(wanted), msg))
        p.unroute(ORIGIN)
        backup['dark'] = not backup['dark']


def fh2(p):
    change_catalog(p, [])
    p.route(PACKAGE, lambda r: r.fulfill(status=404, body='missing'))
    fresh(p)
    click(p, '.item [data-star]')
    backup = exported(p)
    check(not {'myJournals', 'selected', 'catalogUnavailable'}.intersection(backup)
          and backup['favs'] == get(p)['favs'] and backup['extJournals']['journals'] == [],
          'FH2 export without default picks or catalog flag', list(backup))
    prefs(p, 1)
    for control in ('#restrict', '[data-act=select-core]', '[data-act=clear-core]'):
        click(p, control)
        check(journal_bytes(p) == (None, None) and toast(p) == CATALOG_HINT,
              'FH2 no defaults ' + control, toast(p))
    custom(p, CUSTOM)
    check(journal_bytes(p) == (None, None) and toast(p) == CATALOG_HINT, 'FH2 no custom write', toast(p))
    p.unroute(PACKAGE)
    p.unroute(ORIGIN)
    fresh(p)
    # A clean destination, then a second destination with an extra selected journal.
    p.evaluate('keys => keys.forEach(k=>localStorage.removeItem(k))', [PICKS, EXTRA])
    fresh(p)
    msg = ingest(p, backup)
    prefs(p, 1)
    count = p.locator('[data-journal]:checked').count()
    check(get(p, PICKS) is None and count == len(OFFICIAL), 'FH2 defaults survive reimport', (count, msg))
    custom(p, CUSTOM)
    wanted = [key for key in get(p, PICKS)['picks'] if key != CUSTOM.upper()]
    for incoming in ([], [{'title': CUSTOM + ' File'}]):
        if incoming:
            custom(p, CUSTOM)
        assert CUSTOM.upper() in get(p, PICKS)['picks']
        backup['extJournals']['journals'] = incoming
        msg = ingest(p, backup)
        check(get(p, PICKS)['picks'] == wanted and CUSTOM.upper() in msg.upper() and
              [j['title'] for j in get(p, EXTRA)['journals']] == [j['title'] for j in incoming],
              'FH2 replace custom list and remove orphan', (incoming, msg))


def fh_extension(p):
    custom(p, CUSTOM)
    change_catalog(p, [j for j in BOOT['journal_catalog'] if j['pool'] == 'extension'])
    p.evaluate("localStorage.setItem('thoradar.lang.v1', 'en')")
    fresh(p)
    before = journal_bytes(p)
    msg = ingest(p, {'selected': [CUSTOM]})
    check(msg == 'The journal catalog is unavailable. Refresh the page and try again once it loads.',
          'FH3 English refresh hint', msg)
    prefs(p, 1)
    click(p, '[data-jtab="1"]')
    for selector in ('[data-journal]', '[data-act=clear-ext]', '[data-act=select-ext]'):
        click(p, selector)
        check(journal_bytes(p) == before and toast(p) == msg, 'FH2 extension ' + selector, toast(p))
    click(p, '[data-jtab="2"]')
    for selector in ('[data-journal]', '[data-act=remove-custom-journal]'):
        click(p, selector)
        check(journal_bytes(p) == before and toast(p) == msg, 'FH2 custom ' + selector, toast(p))
    backup = exported(p)
    # The stored record carries this browser's own revision number; a backup does not.
    stored = {k: v for k, v in get(p, EXTRA).items() if k != 'readerRevision'}
    check(backup.get('myJournals') == get(p, PICKS) and backup['extJournals'] == stored
          and 'catalogUnavailable' not in backup, 'FH2 extension only exports both stored records')


def fi_exports(p):
    for bad in ('{broken', '{"v":2,"picks":[]}', '{"v":1,"picks":{}}'):
        p.evaluate('([k,v]) => localStorage.setItem(k,v)', [PICKS, bad])
        check('myJournals' not in exported(p) and snapshot(p)[PICKS] == bad, 'unreadable picks omitted', bad)
    p.evaluate('k => localStorage.removeItem(k)', PICKS)
    total = len(OFFICIAL)
    for size, saved in [(total, None), (total // 2, None), (1, None), (0, total - 1), (total, 0)]:
        if saved is not None:
            prefs(p, 1)
            click(p, '[data-journal]' if saved else '[data-act=clear-core]', -1)
        stored = get(p, PICKS)
        assert (stored is None if saved is None else len(stored['picks']) == saved)
        if size != total:
            change_catalog(p, OFFICIAL[:size])
            if not size:
                p.route(PACKAGE, lambda r: r.fulfill(status=404, body='missing'))
            fresh(p)
        prefs(p, 1)
        assert p.locator('[data-journal]').count() == size
        backup = exported(p)
        check('catalogUnavailable' not in backup and
              ('myJournals' not in backup if stored is None else backup.get('myJournals') == stored),
              'stored picks only', (size, saved, len(backup.get('myJournals', {}).get('picks', [])), list(backup)))
        p.unroute(PACKAGE)
        p.unroute(ORIGIN)
        fresh(p)
        # Import on a separate, complete catalog so the source cannot mask a missing selection.
        ctx = browser.new_context(locale='zh-CN', service_workers='block')
        try:
            ctx.route('**/*', route)
            q = open_page(ctx)
            if saved == 0:
                custom(q, CUSTOM)
            before = journal_bytes(q)
            msg = ingest(q, backup)
            fresh(q)
            prefs(q, 1)
            count = q.locator('[data-journal]:checked').count()
            if saved == 0:
                ok = journal_bytes(q) == before and '选刊名单为空' in msg and '未导入期刊设置' in msg
            elif saved is None:
                ok = get(q, PICKS) is None and count == total and '已导入' in msg
            else:
                ok = count == saved and (get(q, PICKS) or {}).get('picks') == stored['picks']
            check(ok, 'normal catalog reimport', (size, saved, count, msg))
        finally:
            ctx.close()


def fi_empty(p):
    custom(p, CUSTOM)
    # A legacy writer left the list intact but dropped its local revision.
    p.evaluate("""k => {
      const data = JSON.parse(localStorage.getItem(k));
      delete data.readerRevision;
      localStorage.setItem(k, JSON.stringify(data));
    }""", EXTRA)
    before = revision_snapshot(p)
    assert json.loads(before)[EXTRA] > 0 and 'readerRevision' not in get(p, EXTRA)
    disk = snapshot(p)
    msg = ingest(p, {'myJournals': {'v': 1, 'picks': []}})
    settled(p)
    after = revision_snapshot(p)
    check('选刊名单为空' in msg and '未导入期刊设置' in msg and snapshot(p) == disk, 'no local writes', msg)
    check(before == after, 'empty import preserves latest', (before, after))


def fi_wrap(p):
    p.set_viewport_size({'width': 390, 'height': 844})
    name = 'W' * 120
    msg = ingest(p, {'myJournals': {'picks': [name]}})
    widths = p.locator('#toast').evaluate('el => [el.scrollWidth, el.clientWidth]')
    check(name in msg and '1 本期刊无法识别' in msg and 0 < widths[0] <= widths[1],
          'long journal wraps', widths)


def ox1(p):
    # Earlier versions of the site stored the custom list in other shapes. The page still reads them,
    # so the backup has to carry what the page shows; then the page can read the backup as well.
    one, two = CUSTOM.upper(), (CUSTOM + ' Two').upper()
    old = {'v': 1, 'journals': [
        {'k': one, 'nlm': '10123456789', 'title': '', 'isoabbr': '', 'issn': '1234-5678', 'addedAt': 1732700000000},
        {'k': two, 'nlm': '0099887766', 'title': CUSTOM + ' Two', 'isoabbr': '', 'issn': '', 'addedAt': 1732700000000}]}
    picks = [JOURNAL['abbr'].upper(), one]
    p.evaluate('([k,v]) => localStorage.setItem(k, JSON.stringify(v))', [EXTRA, old])
    p.evaluate('([k,v]) => localStorage.setItem(k, JSON.stringify(v))', [PICKS, {'v': 1, 'picks': picks, 'filterOn': False}])
    fresh(p)
    prefs(p, 1)
    click(p, '[data-jtab="2"]')
    shown = p.locator('[data-act=remove-custom-journal]').evaluate_all(
        'els => els.map(e => [e.dataset.key, e.getAttribute("aria-label")])')
    check(dict(shown) == {one: '删除 ' + one, two: '删除 ' + CUSTOM + ' Two'},
          'OX1 page shows both journals stored in the old shape', shown)
    backup = exported(p)
    check(backup.get('extJournals') == {'v': 1, 'journals': [
        {'k': one, 'title': one, 'nlm': '10123456789'}, {'k': two, 'title': CUSTOM + ' Two', 'nlm': '0099887766'}]},
        'OX1 old-shape custom list is exported as the page shows it', backup.get('extJournals'))
    # A clean browser must be able to read that backup.
    ctx = browser.new_context(locale='zh-CN', service_workers='block')
    try:
        ctx.route('**/*', route)
        q = open_page(ctx)
        msg = ingest(q, backup)
        fresh(q)
        prefs(q, 1)
        stored = get(q, EXTRA)
        check('已导入' in msg and stored['journals'] == backup['extJournals']['journals']
              and sorted((get(q, PICKS) or {}).get('picks', [])) == sorted(picks),
              'OX1 that backup imports into a clean browser', (msg, stored))
    finally:
        ctx.close()


def fd1(p):
    prefs(p, 1)
    click(p, '[data-journal]', 5)
    backup = exported(p)
    wanted = backup['myJournals']['picks']
    assert len(wanted) == sum(j['pool'] == 'official' for j in BOOT['journal_catalog']) - 1
    tag = '<script id="thoradar-boot" type="application/json">'
    html = (ROOT / 'index.html').read_text(encoding='utf8')
    start, rest = html.split(tag)
    body, end = rest.split('</script>', 1)
    for fault in ('schema', 'malformed', 'empty'):
        boot = json.loads(body)
        if fault == 'schema':
            boot['manifest']['schema'] = 1
        if fault == 'empty':
            boot['journal_catalog'] = [{**JOURNAL, 'abbr': '', 'title': ''}]
        changed = '{' if fault == 'malformed' else json.dumps(boot).replace('<', r'\u003c')
        p.route(ORIGIN, lambda r: r.fulfill(body=start + tag + changed + '</script>' + end,
                                           content_type='text/html; charset=utf-8'))
        fresh(p)
        prefs(p, 1)
        available = p.locator('[data-journal]').count()
        prefs(p)
        before = snapshot(p)
        msg = ingest(p, backup)
        ok = ('已导入' in msg if available else
              msg == CATALOG_HINT and snapshot(p) == before)
        p.unroute(ORIGIN)
        fresh(p)
        prefs(p, 1)
        n = p.locator('[data-journal]:checked').count()
        check(ok and '未找到' not in msg and n == len(wanted) and get(p, PICKS)['picks'] == wanted,
              'healthy reload ' + fault, (available, msg[:68], len(wanted), n))
        if n != len(wanted):
            prefs(p)
            ingest(p, backup)


def counts(data):
    return [len(v) for v in (data['favs'], data['read'], data['dirs'],
                             data['myJournals']['picks'], data['extJournals']['journals'])]


def fd2(p):
    q = open_page(p.context)
    click(p, STAR)
    click(p, '[data-act=toggle-read]')
    add_dir(p, CUSTOM)
    custom(p, CUSTOM)
    expected = exported(p)
    assert counts(expected) == [1, 1, 4, len(get(p, PICKS)['picks']), 1]
    plain = exported(q)
    check(counts(plain) == counts(expected), 'immediate export', counts(plain))
    hold_reader(p)
    with q.expect_download() as download:
        q.locator('[data-act=export]').click()
        queued = lock_count(q)
        p.evaluate('release()')
    held = json.loads(download.value.path().read_bytes())
    check(queued == 2 and counts(held) == counts(expected), 'export pending on reader lock', queued)
    click(q, '[data-act=theme]')
    stale = exported(q)
    fields = ('favs', 'read', 'dirs', 'myJournals', 'extJournals')
    check(all(stale[k] == expected[k] for k in fields), 'locked stale export', (counts(expected), counts(stale)))
    ctx = browser.new_context(locale='zh-CN', service_workers='block')
    try:
        ctx.route('**/*', route)
        clean = open_page(ctx)
        prefs(clean)
        msg = ingest(clean, stale)
        fresh(clean)
        copy = exported(clean)
        check('已导入' in msg and all(copy[k] == expected[k] for k in fields),
              'clean import refresh export', counts(copy))
    finally:
        ctx.close()
    fresh(q)
    click(q, STAR)
    check(get(q)['favs'] == [], 'other page removed')
    fresh(p)
    click(p, STAR)
    out = exported(q)
    check(out['favs'] == expected['favs'], 'other page restored', out['favs'])
    click(p, STAR)
    out = exported(q)
    check(out['favs'] == [], 'other page removed again', out['favs'])


def fd3(p):
    add_dir(p, CUSTOM)
    backup = exported(p)
    for mode in ('noSubtle', 'rejectDigest'):
        if mode == 'rejectDigest':
            prefs(p)
            assert '已导入' in ingest(p, backup)
        assert len(get(p, TOPICS)['topics']) == 4
        fresh(p)
        prefs(p)
        p.wait_for_timeout(650)  # Exercise the old post-write digest, past its 500 ms lease.
        p.evaluate("""mode => {
          if (mode === 'noSubtle') Object.defineProperty(crypto,'subtle',{value:undefined});
          else crypto.subtle.digest=()=>Promise.reject(new Error('unavailable'));
        }""", mode)
        msg = ingest(p, {'dirs': []})
        prefs(p, 0)
        visible = p.locator('[data-topic]').count()
        fresh(p)
        check('已导入' in msg and visible == 0 and get(p, TOPICS)['topics'] == [],
              mode, (msg, visible, len(get(p, TOPICS)['topics'])))


    # The browser acknowledges the write, then rejects the enclosing lock promise.
    prefs(p)
    p.evaluate('''() => {
      const lock=navigator.locks.request.bind(navigator.locks);
      navigator.locks.request=async (...args)=>{await lock(...args);throw new Error('late')};
    }''')
    msg = ingest(p, backup)
    prefs(p, 0)
    n = p.locator('[data-topic]').count()
    check('已导入' in msg and n == len(get(p, TOPICS)['topics']) == 4, 'late rejection', (msg, n))


def fd4(p):
    q, r = open_page(p.context), open_page(p.context)
    ids = p.locator(STAR).evaluate_all('es => es.slice(0,5).map(e=>e.dataset.star)')
    assert len(set(ids)) == 5
    click(p, STAR)
    click(q, STAR, 1)
    q.close()
    r.wait_for_timeout(35)
    click(r, STAR, 2)
    got = get(r)['favs']
    check(set(got) == set(ids[:3]) and '没有保存' not in toast(r), 'close writer +35ms', (got, toast(r)))
    # Hold back only this renderer's view. Keep observing every write until delivery.
    r.evaluate("""k => {
        const get=Storage.prototype.getItem, set=Storage.prototype.setItem, old=localStorage.getItem(k);
        Storage.prototype.getItem=function(key){return key===k ? old : get.call(this,key)};
        window.trace=[];
        Storage.prototype.setItem=function(key,value){
          if(key===k) trace.push([Math.round(performance.now()-start),JSON.parse(value).favs]);
          return set.call(this,key,value);
        };
        window.deliver=()=>{
          Storage.prototype.getItem=get;
          window.delivered=true;
          dispatchEvent(new StorageEvent('storage',{key:k}));
        };
    }""", VIEW)
    click(p, STAR, 3)
    expected = set(got + ids[3:])
    r.wait_for_timeout(650)
    r.evaluate("""s => {window.start=performance.now();setTimeout(deliver,1600);
                         document.querySelectorAll(s)[4].click()}""", STAR)
    r.wait_for_function('window.delivered')
    settled(r)
    trace = r.evaluate('trace')
    actual = get(r)['favs']
    check(len(trace) == 1 and trace[0][0] <= 2000 and set(trace[0][1]) == set(actual) == expected,
          '650ms stale read +1600ms notification', (trace, sorted(expected), actual))


    # Repeat concurrent changes with and without the optional Web Locks API.
    for locked in (True, False):
        pages = [p, r, open_page(p.context)]
        for page in pages:
            fresh(page)
            if not locked:
                page.evaluate("Object.defineProperty(navigator, 'locks', {value:undefined})")
        wanted = set(actual)
        for turn in range(4):
            if locked:
                hold_reader(p)
            for i, page in enumerate(pages):
                page.eval_on_selector(f'.item [data-star="{ids[i]}"]', 'e=>e.click()')
                wanted.symmetric_difference_update([ids[i]])
            if locked:
                n = lock_count(p)
                p.evaluate('release()')
                settled(p)
                assert n == 4
            results = [expect_stars(page, wanted) for page in pages]
            check(all(set(v) == wanted for v in results), f'three pages locks={locked} turn={turn}', results[0])
        pages.pop().close()


def fd5(p):
    hold_reader(p)
    p.evaluate('setTimeout(release,500)')
    start = time.monotonic()
    settled(p)
    left = lock_count(p)
    check(left == 0, 'held until release', (round((time.monotonic() - start)*1000), left))


def hold_reader(p):
    p.evaluate("""() => new Promise(ready => {
      navigator.locks.request('thoradar.reader', () => new Promise(done => {
        window.release = done; ready();
      }));
    })""")


def fd6(p):
    for mode, want in [('both', False), ('first', True), ('second', True), ('success', False), ('read', False)]:
        if mode != 'both':
            prefs(p)
            assert '已导入' in ingest(p, {'favs': [], 'read': []})
            fresh(p)
        click(p, '[data-act=theme]')
        p.evaluate("""([k,mode,s])=>{
          const set=Storage.prototype.setItem;
          window.attempts=0;
          Storage.prototype.setItem=function(key,value) {
            if(key===k) {
              attempts++;
              if(mode==='both' || (attempts===1 && ['first','read'].includes(mode)) ||
                 (mode==='second' && attempts===2)) throw new DOMException('denied');
            }
            return set.call(this,key,value);
          };
          const click=sel=>document.querySelector(sel).click();
          if(mode==='read'){click('[data-act=toggle-read]');click('[data-act=theme]')}
          else {click(s);click(s)}
        }""", [VIEW, mode, STAR])
        settled(p)
        sel = '[data-act=toggle-read]' if mode == 'read' else STAR
        disk = bool(get(p)['read' if mode == 'read' else 'favs'])
        pressed = p.locator(sel).first.get_attribute('aria-pressed') == 'true'
        n = p.evaluate('attempts')
        fresh(p)
        after = p.locator(sel).first.get_attribute('aria-pressed') == 'true'
        check(n == 2 and pressed == disk == after == want, mode + ' attempts/UI/disk/reload', (n, pressed, disk, after))


    # Reload before the mark-and-advance transaction even gets its turn.
    q = open_page(p.context)
    first, second = p.locator(STAR).evaluate_all('es => es.slice(0,2).map(e=>e.dataset.star)')
    hold_reader(q)
    p.locator('[data-act=read-next]').click()
    assert p.locator('.paper-body').get_attribute('data-paper') == second
    assert lock_count(q) >= 2
    p.reload()
    q.evaluate('release()')
    p.wait_for_selector(STAR)
    settled(p)
    restored = p.locator('.paper-body').get_attribute('data-paper')
    check(restored == second and first in get(p)['read'], 'reload pending advance', (first, second, restored, get(p)['read']))


def fd7(p):
    custom(p, CUSTOM)
    backup = exported(p)
    wanted = [k for k in backup['myJournals']['picks'] if k != CUSTOM.upper()]
    empty = {'extJournals': {'v': 1, 'journals': []}}
    before = snapshot(p)
    deny(p, PICKS)
    msg = ingest(p, empty)
    check('没有保存' in msg and snapshot(p) == before, 'both journal keys rollback', msg)
    deny(p, '')
    msg = ingest(p, empty)
    first = exported(p)
    stored = {key: get(p, key)['readerRevision'] for key in (PICKS, EXTRA)}
    ingest(p, first)
    fresh(p)
    second = exported(p)
    # Each reimport advances both local revisions. All other exported fields must be identical.
    # The picks record is exported as stored. The custom list is exported as the page reads it, without the revision.
    expected = dict(first)
    expected['myJournals'] = {**first['myJournals'], 'readerRevision': stored[PICKS] + 1}
    check(CUSTOM.upper() in msg.upper() and first['myJournals']['picks'] == wanted and
          expected == second and not second['extJournals']['journals'] and
          get(p, EXTRA)['readerRevision'] == stored[EXTRA] + 1,
          'orphan removed once', (msg, counts(first), counts(second)))


def fd8(p):
    prefs(p)
    setup_form(p)
    click(p, '#api-form [type=submit]')
    for before in (True, False):
        p.fill('#api-form [name=url]', 'https://other.test/v1')
        click(p, '[data-act=test-api]')
        if before:
            reply(p, {}, 503)
        click(p, '[data-view="0"]')
        prefs(p)
        if not before:
            reply(p, {}, 503)
        url, msg = p.input_value('#api-form [name=url]'), p.inner_text('#api-status')
        check('model.test' in url and ('503' not in msg or 'other.test/v1' in msg) and '正在测试' not in msg,
              'unsaved url settled before remount ' + str(before), (url, msg))


def fd9(p):
    prefs(p, 0)
    deny(p, TOPICS)
    click(p, '[data-act=delete-dir]')
    first = toast(p)
    deny(p, '')
    click(p, '[data-act=delete-dir]')
    check('没有保存' in first and len(get(p, TOPICS)['topics']) == 2 and
          (p.locator('#toast').is_hidden() or '没有保存' not in toast(p)), 'retry clears failure', toast(p))
    hold_reader(p)
    p.evaluate("""() => {const btn=document.querySelector('[data-act=lang]');btn.click();btn.click()}""")
    queued = lock_count(p)
    p.evaluate('release()')
    settled(p)
    lang = p.evaluate("localStorage.getItem('thoradar.lang.v1')")
    check(queued == 3 and lang == 'zh' and p.locator('html').get_attribute('lang').startswith('zh'),
          'two language clicks', (queued, lang, p.locator('html').get_attribute('lang')))


def fd10(p):
    out = exported(p)
    d = out['dirs'][0]
    msg = ingest(p, {'dirs': [{**d, 'id': 0}]})
    check('已导入' in msg and exported(p)['dirs'][0]['id'] == '0', 'safe numeric id', msg)
    msg = ingest(p, {'extJournals': {'journals': [{'k': ' ', 'title': CUSTOM}]}})
    check('已导入' in msg and get(p, EXTRA)['journals'][0]['k'] == CUSTOM.upper(), 'title only', msg)
    before = snapshot(p)
    for ids in ([1, '1'], [1.5], [2**53]):
        msg = ingest(p, {'dirs': [{**d, 'id': i} for i in ids]})
        check('无法导入' in msg and snapshot(p) == before, 'lossy/duplicate id ' + str(ids), msg)


def ff1(p):
    # The published form writes the same topic list, without readerRevision.
    add_dir(p, 'First')
    fresh(p)
    ids = p.locator(STAR).evaluate_all('es => es.slice(0,2).map(e=>e.dataset.star)')
    p.evaluate("""k => {
      const data = JSON.parse(localStorage.getItem(k));
      if (!data.readerRevision) throw Error('missing baseline revision');
      delete data.readerRevision;
      data.topics.push({...data.topics[0], id:'old', name:'Legacy'});
      localStorage.setItem(k, JSON.stringify(data));
    }""", TOPICS)
    for i, limit in enumerate((5000, 500)):
        start = time.monotonic()
        click(p, STAR, i)
        elapsed = round((time.monotonic() - start) * 1000)
        favs = get(p)['favs']
        check(favs == ids[:i + 1] and toast(p) == '已加入收藏' and elapsed < limit,
              f'legacy topic then star {i + 1}', (elapsed, toast(p), favs))
    fresh(p)
    add_dir(p, 'Second')
    names = [row['name'] for row in get(p, TOPICS)['topics']]
    check(names[-3:] == ['First', 'Legacy', 'Second'] and get(p)['favs'] == ids,
          'both edits after reload', (names, get(p)['favs']))


def ff2(p):
    for i, fault in enumerate(('clear', 'picks', 'lang')):
        if i:
            # Each fault starts with healthy data even if a previous save was rejected.
            p.evaluate("""() => new Promise((resolve, reject) => {
              localStorage.clear();
              const req = indexedDB.deleteDatabase('thoradar.reader');
              req.onsuccess = () => resolve();
              req.onerror = () => reject(req.error);
            })""")
            fresh(p)
        if fault == 'clear':
            click(p, STAR, 3)
            assert get(p)['readerRevision']
            p.evaluate('localStorage.clear()')
        elif fault == 'picks':
            prefs(p, 1)
            click(p, '[data-journal]')
            assert get(p, PICKS)['readerRevision']
            p.evaluate("k => localStorage.setItem(k,'{broken')", PICKS)
        else:
            click(p, '[data-act=lang]')
            assert snapshot(p)['thoradar.lang.v1'] == 'en'
            p.evaluate("localStorage.removeItem('thoradar.lang.v1')")
        fresh(p)
        sid = p.locator(STAR).nth(i).get_attribute('data-star')
        click(p, STAR, i)
        favs = (get(p) or {}).get('favs', [])
        check(sid in favs and toast(p) == '已加入收藏', fault + ' star', (favs, toast(p)))
        click(p, '.entry[data-id]', i)
        click(p, '[data-act=toggle-read]')
        read = (get(p) or {}).get('read', [])
        check(sid in read, fault + ' read', (sid, read, toast(p)))
        if fault == 'picks':
            check(snapshot(p)[PICKS] == '{broken', 'leave unrelated bytes alone')
            prefs(p, 1)
            key = p.locator('[data-journal]').nth(1).get_attribute('data-journal').upper()
            click(p, '[data-journal]', 1)
            official = {j['abbr'].upper() for j in BOOT['journal_catalog'] if j['pool'] == 'official'}
            raw = snapshot(p)[PICKS]
            check(raw != '{broken' and set(get(p, PICKS)['picks']) == official - {key},
                  'repair from defaults on next journal edit', key)
            fresh(p)


def ff3(p):
    # Fail real IndexedDB requests and transactions on either side of commitStorage.
    for fault in ('access', 'open', 'request', 'transaction', 'get', 'abort', 'put', 'late abort'):
        fresh(p)
        p.evaluate("""fault => {
          window.hits = 0;
          const fail = () => { hits++; throw new DOMException('denied','SecurityError'); };
          if (fault === 'access') Object.defineProperty(window,'indexedDB',{get:fail});
          if (fault === 'open') IDBFactory.prototype.open = fail;
          if (fault === 'request') IDBFactory.prototype.open = () => {
            hits++;
            const request = {error:new DOMException('denied')};
            queueMicrotask(() => request.onerror());
            return request;
          };
          if (fault === 'transaction') IDBDatabase.prototype.transaction = fail;
          if (fault === 'get' || fault === 'put') IDBObjectStore.prototype[fault] = fail;
          if (fault.endsWith('abort')) {
            const method = fault === 'abort' ? 'get' : 'put';
            const original = IDBObjectStore.prototype[method];
            IDBObjectStore.prototype[method] = function(...args) {
              const request = original.apply(this, args);
              hits++;
              this.transaction.abort();
              return request;
            };
          }
        }""", fault)
        sid = p.locator(STAR).first.get_attribute('data-star')
        want = sid not in (get(p) or {}).get('favs', [])
        click(p, STAR)
        got = sid in (get(p) or {}).get('favs', [])
        hits = p.evaluate('hits')
        check(hits == 1 and got == want and toast(p) == ('已加入收藏' if want else '已取消收藏'),
              fault, (hits, got, toast(p)))
    fresh(p)
    p.evaluate("() => { IDBFactory.prototype.open = () => { throw new DOMException('denied'); }; }")
    before = snapshot(p)
    deny(p, VIEW)
    click(p, STAR)
    check(snapshot(p) == before and '没有保存' in toast(p), 'disk denied', toast(p))
    deny(p, '')
    click(p, STAR)
    check(snapshot(p) != before and '没有保存' not in toast(p), 'same page retry', toast(p))


def route(r):
    url = urlsplit(r.request.url)
    if url.hostname == 'site.test':
        f = (ROOT / (url.path.lstrip('/') or 'index.html')).resolve()
        if f.is_relative_to(ROOT) and f.is_file():
            r.fulfill(path=f)
        else:
            r.fulfill(status=404, body='not found')
    elif url.hostname in ('model.test', 'other.test'):
        if r.request.method == 'OPTIONS':
            r.fulfill(status=204, headers={'Access-Control-Allow-Origin': '*',
                                          'Access-Control-Allow-Methods': 'GET, POST',
                                          'Access-Control-Allow-Headers': 'authorization, content-type'})
        else:
            pending.append(r)
    else:
        r.abort()


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    tests = {f'FA{i}': globals()[f'fa{i}'] for i in range(1, 15)}
    tests.update({f'FD{i}': globals()[f'fd{i}'] for i in range(1, 11)})
    tests.update({'FF1': ff1, 'FF2': ff2, 'FF3': ff3})
    tests.update({'FH1': fh1, 'FH2': fh2, 'FH3': fh_extension, 'FH4': fh_missing, 'FHempty': fh_empty})
    tests.update({'FI2': fi_exports, 'FI3': fi_empty, 'FI4': fi_wrap})
    tests.update({'OX1': ox1})
    for f in sorted((ROOT / 'assets').glob('*.js')):
        print(f.name, hashlib.sha256(f.read_bytes()).hexdigest())
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=True)
        print('headless chrome', browser.version)
        try:
            for case in (sys.argv[1:] or tests):
                ctx = browser.new_context(locale='zh-CN', viewport={'width': 1366, 'height': 900},
                                          service_workers='block')
                ctx.set_default_timeout(4500)
                accept, pending = True, []
                errors.clear()
                ctx.route('**/*', route)
                try:
                    tests[case](open_page(ctx))
                except Exception as exc:
                    import traceback
                    check(False, type(exc).__name__, traceback.extract_tb(exc.__traceback__)[1].lineno)
                finally:
                    check(not errors and not pending, 'page errors / pending', (errors, len(pending)))
                    ctx.close()
        finally:
            browser.close()
    print('failures', failures)
    sys.exit(int(bool(failures)))
