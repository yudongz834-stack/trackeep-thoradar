import assert from 'node:assert/strict';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { ROOT, Tab, connect, freePort, launch, startServer, wire } from '../../../../tests/aicls/lib.mjs';

const server = await startServer({target: process.argv[2] || join(ROOT, 'index.html')});
const browser = await launch({chrome: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  profile: join(tmpdir(), 'r3-detail-profile'), port: await freePort(), label: 'r3-detail'});
try {
  const h = {cdp: await connect(browser.ver.webSocketDebuggerUrl), tabs: new Map(), origin: server.origin};
  wire(h);
  const tab = new Tab(h, 'detail');
  await tab.open(server.origin + '/index.html');
  for (const lang of ['zh', 'en']) {
    const rows = await tab.eval(`(() => {
      setLang('${lang}');
      const keys=['pico_p','pico_ic','results','authors_conclusion'];
      const p=structuredClone(PAPERS[0]);
      state.selected=p.id;
      for(const lang of ['zh','en'])
        for(const k of keys)p.i18n[lang][k]='PRIVATE_SECTION_'+lang+'_'+k;
      const rows=[];
      for(const [pid,kind,impact,originalState] of [
        ['78','concern',false,'degraded'], ['820','corrected',false,'full'],
        ['821','corrected',null,'full'], ['822','retracted',true,'full'],
        ['resumed','ok',true,'degraded'], ['known','corrected',true,'full'],
        ['unknown','new-status',false,'full']
      ]) {
        p.publish_state=originalState;
        p.status={kind,impact_known:impact};
        renderDetail([p]);
        const card=document.querySelector('#detail');
        rows.push({pid,count:card.querySelectorAll('[data-section]').length,
          private:card.textContent.includes('PRIVATE_SECTION'),
          paused:!!card.querySelector('.interpretation-paused:not(#deep-box)'),
          button:card.querySelector('#deepreview-btn').textContent,
          tooltip:card.querySelector('#deep-box').title});
      }
      return rows;
    })()`);
    for (const row of rows) {
      const visible=['resumed','known','unknown'].includes(row.pid);
      assert.equal(row.count, visible ? 4 : 0);
      assert.equal(row.private, visible);
      assert.equal(row.paused, !visible);
      assert.equal(row.button, lang === 'zh' ? '生成阅读笔记' : 'Generate reading notes');
      assert.equal(row.tooltip, lang === 'zh' ? '笔记仅保存在此浏览器。' : 'Notes are saved only in this browser.');
    }
    console.log(lang, JSON.stringify(rows.map(r => [r.pid,r.count,r.private,r.paused])),
      JSON.stringify({button:rows[0].button, tooltip:rows[0].tooltip}));
    const labels = await tab.eval(`[document.querySelector('#deep-box strong').textContent,
      t('deep.label'), t('deep.empty')]`);
    assert.deepEqual(labels, lang === 'zh'
      ? ['深评 · 默认关闭','个人阅读笔记','未收到笔记正文。']
      : ['Deep review · off by default','Personal reading notes','No note text was returned.']);
    console.log(lang, 'heading / saved note / empty response', JSON.stringify(labels));
  }
  assert.deepEqual(tab.errors, []);
  await tab.close();
} finally {
  const survivors = await browser.stop();
  await new Promise(resolve => server.server.close(resolve));
  assert.equal(survivors, 0);
}
