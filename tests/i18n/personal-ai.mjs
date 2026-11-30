import { aiText, P } from '../aicls/lib.mjs';

const topicId = 't_audit';
const topicRun = '[data-topic-run="t_audit"]';
const topicView = '[data-topic-view="t_audit"]';
const topicZh = 'thoradar.topicruns.v1';
const deepZh = 'thoradar.deepreview.v1';
const keyFor = (key,lang) => key+(lang==='en'?'.en':'');
const legacy = '既有中文缓存深评。';
const reasons = {
  zh: ['研究问题符合主题。','研究问题偏离主题。'],
  en: ['The research question matches the topic.','The research question differs from the topic.']
};
const reviews = {
  zh: '【研究问题】\n这是隔离测试的中文深评。',
  en: '[Research question]\nThis is the English review in the isolated test.'
};

export function capturePrompts(server) {
  const prompts = [];
  server.prependListener('request',(req)=>{
    if (req.method!=='POST'||req.url!=='/v1/messages') return;
    let body='';
    req.on('data',data=>{body+=data});
    req.on('end',()=>{
      try {
        const {system}=JSON.parse(body);
        prompts.push(typeof system==='string'?system:'');
      } catch {
        prompts.push('');
      }
    });
  });
  return prompts;
}

export async function checkPersonalAI(tab, normal, legacyPaper, actions) {
  const {click,wait,scan,equal,select}=actions;
  const evidence={topic:[],deep:[],cachedReopenRequests:null};
  const sid = tab.sid;
  await tab.h.cdp.send('Page.removeScriptToEvaluateOnNewDocument',{identifier:tab.preScriptId},sid);
  tab.preScriptId=null;
  const oldRecord = {v:1,items:{[legacyPaper.pmid]:{text:legacy,at:Date.UTC(2026,0,3,9)}}};
  await tab.eval(`localStorage.setItem(${JSON.stringify(deepZh)},${JSON.stringify(JSON.stringify(oldRecord))})`);
  await tab.goto(tab.h.origin+'/index.html?audit=reload');
  async function setLang(lang) {
    if (await tab.eval('LANG')!==lang) await click('#lang-btn');
  }
  const reasonCopy = () => tab.eval('[...document.querySelectorAll("#topic-run-body .tr-why")].map(e=>e.textContent.trim())');
  const verdicts = () => tab.eval('[...document.querySelectorAll("#topic-run-body .tr-badge")].map(e=>e.classList[1])');
  const reviewCopy = () => tab.eval('(document.querySelector("#detail .deep-note")?.lastChild?.textContent || "").trim()');
  async function cache(key,lang,id,field) {
    const store = JSON.stringify(keyFor(key,lang));
    const roots = key===topicZh?'runs':'items';
    return tab.eval(`(JSON.parse(localStorage.getItem(${store})||"{}").${roots}?.[${JSON.stringify(id)}]?.${field}) ?? null`);
  }

  await setLang('zh');
  await select(legacyPaper);
  await scan('legacy Chinese review cache');
  equal('personal-cache','old deep text',await reviewCopy(),legacy);
  const unchanged = tab.h.ai.log.length;
  await setLang('en');
  await scan('legacy review cache while switched to English');
  equal('personal-cache','English view of old deep text',await reviewCopy(),'');
  equal('personal-cache','requests while reading a cached review',tab.h.ai.log.length,unchanged);

  const h = tab.h;
  h.ai.respond = rec => {
    const prompt = h.prompts.at(-1) || '';
    const lang = rec.kind==='deep' ? (/Write an English review/.test(prompt)?'en':'zh') :
      (/English reason/.test(prompt)?'en':'zh');
    if (rec.kind==='deep') return {...aiText(rec,reviews[lang]),delay:600};
    const pmids = [...String(rec.user).matchAll(/\bPMID (\d+)/g)].map(m=>m[1]);
    return aiText(rec,JSON.stringify(pmids.map((pmid,i)=>({pmid,related:i===0,why:reasons[lang][i%2]}))));
  };

  await tab.eval(P.view('personal'));
  await tab.eval(P.tab('topics'));
  for (const lang of ['zh','en']) {
    await setLang(lang);
    const before=h.ai.log.length;
    await click(topicRun);
    await wait('runState&&runState.running','personal topic running');
    if (lang==='zh') await setLang('en'); // Change the display while PubMed is returning the article batch.
    await wait('runState&&!runState.running','personal topic finished');
    if (lang==='zh') {
      await scan('Chinese topic finished while English is displayed');
      equal('personal-cache','Chinese reasoning hidden before English run',await reasonCopy(),[]);
    }
    await setLang(lang);
    await scan('personal topic output '+lang);
    equal('personal-language','topic reasons '+lang,await reasonCopy(),reasons[lang]);
    equal('personal-structure','topic verdicts '+lang,await verdicts(),['related','unrelated']);
    const prompt=h.prompts.at(-1)||'';
    equal('personal-prompt','topic prompt '+lang,lang==='en'?/English reason/.test(prompt):/中文理由/.test(prompt),true);
    equal('personal-request','topic calls '+lang,h.ai.log.length-before,1);
    evidence.topic.push({lang,calls:h.ai.log.length-before,verdicts:await verdicts(),reasonCount:(await reasonCopy()).length});
    const cached=await cache(topicZh,lang,topicId,'items');
    equal('personal-cache','persisted topic reasons '+lang,cached?.map(item=>item.why)||null,reasons[lang]);
    await click('#topic-close');
  }
  await click(topicView);
  await scan('archived English topic');
  equal('personal-cache','English topic archive',await reasonCopy(),reasons.en);
  await setLang('zh');
  await scan('archived Chinese topic switched from English');
  equal('personal-cache','Chinese topic archive',await reasonCopy(),reasons.zh);
  await click('#topic-close');

  await tab.eval(P.view('overview'));
  await select(normal);
  for (const lang of ['zh','en']) {
    await setLang(lang);
    const before=h.ai.log.length;
    await click('#deepreview-btn');
    await wait('deepRun&&deepRun.running','personal review running');
    if (lang==='en') await setLang('zh');
    await wait('!deepRun','personal review finished');
    if (lang==='en') {
      await scan('English review finished while Chinese is displayed');
      equal('personal-cache','Chinese text survives English completion',await reviewCopy(),reviews.zh);
    }
    await setLang(lang);
    await scan('personal review output '+lang);
    equal('personal-language','deep review '+lang,await reviewCopy(),reviews[lang]);
    const prompt=h.prompts.at(-1)||'';
    equal('personal-prompt','review prompt '+lang,lang==='en'?/Write an English review/.test(prompt):/中文深度解读/.test(prompt),true);
    equal('personal-request','review calls '+lang,h.ai.log.length-before,1);
    evidence.deep.push({lang,calls:h.ai.log.length-before,textLength:(await reviewCopy()).length});
    equal('personal-cache','persisted review '+lang,await cache(deepZh,lang,normal.pmid,'text'),reviews[lang]);
  }

  await tab.goto(tab.h.origin+'/index.html?audit=reload');
  await select(normal);
  const before=h.ai.log.length;
  for (const lang of ['en','zh']) {
    await setLang(lang);
    await scan('deep caches after reload '+lang);
    equal('personal-cache','review after reload '+lang,await reviewCopy(),reviews[lang]);
  }
  equal('personal-request','reload and display cached reviews',h.ai.log.length-before,0);
  await tab.eval(P.view('personal'));
  await tab.eval(P.tab('topics'));
  await click(topicView);
  for (const lang of ['zh','en']) {
    await setLang(lang);
    await scan('topic caches after reload '+lang);
    equal('personal-cache','topic after reload '+lang,await reasonCopy(),reasons[lang]);
  }
  await click('#topic-close');
  await click('[data-topic-delete="t_audit"]');
  for (const lang of ['zh','en']) equal('personal-cache','deleted topic cache '+lang,await cache(topicZh,lang,topicId,'items'),null);

  evidence.cachedReopenRequests=h.ai.log.length-before;
  return evidence;
}
