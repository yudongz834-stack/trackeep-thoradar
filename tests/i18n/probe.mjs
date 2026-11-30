#!/usr/bin/env node
import { execFileSync } from 'node:child_process';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { isAbsolute, join, relative, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { ROOT, Tab, P, EUTILS, FAKE_KEY_A, aiText, connect, eutilsOK, freePort, launch, startServer, wire, readI18n } from '../aicls/lib.mjs';
import { collectVisibleCopy, wrongLanguage, paperFieldMatches, STATUS_NOTE_EN } from './scan.mjs';
import { fixtureFor, readPage, withPageData } from './fixtures.mjs';
import { capturePrompts, checkPersonalAI } from './personal-ai.mjs';

const result = { scenes: [], hits: [], missingI18n: [], personalAI: null, blockedRequests: [], cleanup: null, error: null };
const start = Date.now();
const seen = new Map();
const chromeDefault = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const archiveUrl = '/data/radar_latest.json';
const day = 86400000;
let output;
let scene = 'startup';
let locale = 'zh';

function options(args) {
  const resultPath = args.shift();
  if (!resultPath || resultPath.startsWith('--')) throw new Error('Provide an output JSON path.');
  const path = resolve(resultPath);
  const rel = relative(ROOT, path);
  if (!rel.startsWith('..') && !isAbsolute(rel)) throw new Error('Place the result JSON outside the repository.');
  output = path;
  const opts = { target: join(ROOT,'index.html'), archive: join(ROOT,archiveUrl.slice(1)), chrome: chromeDefault, allow: false };
  const seenFlags = new Set();
  while (args.length) {
    const flag = args.shift();
    if (seenFlags.has(flag)) throw new Error('Duplicate option ' + flag);
    seenFlags.add(flag);
    if (flag === '--allow-missing-i18n') { opts.allow = true; continue; }
    const key = flag.slice(2);
    if (!flag.startsWith('--') || !['target','archive','chrome'].includes(key) || !args[0] || args[0].startsWith('--')) {
      throw new Error('Invalid option ' + flag);
    }
    opts[key] = resolve(args.shift());
  }
  return opts;
}

class ScenarioFailure extends Error {}
function hit(check, where, actual, expected) {
  const code = JSON.stringify([locale,check,where,actual,expected]);
  if (seen.has(code)) {
    const observations = seen.get(code).scenes;
    if (!observations.includes(scene)) observations.push(scene);
    return;
  }
  const item = { lang: locale, check, where, actual, expected, scenes: [scene] };
  result.hits.push(item);
  seen.set(code,item);
}
function equal(check, where, actual, expected) {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) hit(check,where,actual,expected);
}
function requireScene(ok, message) {
  if (!ok) throw new ScenarioFailure(message);
}
const norm = s => String(s ?? '').replace(/\s+/g,' ').trim();
const paused = p => p.publish_state==='degraded'||['retracted','concern'].includes(p.status?.kind)||
  (p.status?.kind==='corrected'&&p.status.impact_known!==true);
const correctedUnknown = p => p.status?.kind==='corrected'&&p.status.impact_known!==true;

class AuditTab extends Tab {
  async goto(url) {
    await this.h.cdp.send('Fetch.enable',{patterns:[{urlPattern:'*',requestStage:'Request'}]},this.sid);
    return super.goto(url);
  }
  async paused(p) {
    const url = new URL(p.request.url);
    if (url.href.startsWith(EUTILS)) return super.paused(p);
    if (url.origin === this.h.origin) {
      if (url.pathname === archiveUrl) {
        this.archiveRequests++;
        return this.reply(p,this.archiveFault?503:200,this.archiveFault?'{}':this.h.archive);
      }
      if (['/index.html','/favicon.ico','/v1/messages'].includes(url.pathname)) {
        return this.h.cdp.send('Fetch.continueRequest',{requestId:p.requestId},this.sid);
      }
    }
    result.blockedRequests.push({scene, url:url.origin + url.pathname});
    await this.h.cdp.send('Fetch.failRequest',{requestId:p.requestId,errorReason:'BlockedByClient'},this.sid);
  }
  reply(p,status,data) {
    return this.h.cdp.send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:status,
      responseHeaders:[{name:'Content-Type',value:'application/json; charset=utf-8'},{name:'Access-Control-Allow-Origin',value:'*'}],
      body:Buffer.from(data).toString('base64')},this.sid);
  }
}

function seeds(lang,data,origin) {
  const at = Date.UTC(2026,0,3,9);
  const fresh = Date.now();
  const key = 'thoradar.';
  const journal = {k:'J THORAC ONCOL',nlm:data.journal_ids?.['J THORAC ONCOL'] || '101274235'};
  const entry = {k:'AUDIT PRIVATE JOURNAL',nlm:'99991010',title:'私藏 Audit Journal',isoabbr:'Audit Private J',issn:'1234-5678',addedAt:at};
  return {
    [key+'lang.v1']:lang,
    [key+'collections.v1']:{version:1,collections:[{id:'c_audit',name:'自选 Audit collection',journals:[journal]}],active:null},
    [key+'sectors.v2']:{version:2,schemes:[{id:'s_audit',name:'私用 Audit scheme',mode:'journal',
      sectors:[{id:'g_audit',name:'个人 Audit sector',journals:[journal],words:{include:['lung cancer','肺癌'],exclude:['organ donation']},folded:false}],order:['g_audit']}],active:null},
    [key+'topics.v1']:{version:1,topics:[{id:'t_audit',name:'自选 Audit topic',query:'lung cancer AND 生物标志物',days:1,cap:5,
      createdAt:at,lastRun:{at,ran:2,related:1}}]},
    [key+'topicruns.v1']:{v:1,runs:{t_audit:{at,ran:2,items:[
      {pmid:'80000311',title:'An on-demand topic result',journal:'Audit Topic Journal',date:'2026',verdict:'related',why:'既有中文筛选理由。'},
      {pmid:'80000312',title:'Another on-demand topic result',journal:'Audit Topic Journal',date:'2026',verdict:'unrelated',why:'既有不相关理由。'}
    ]}}},
    [key+'ai.v1']:{baseUrl:origin,apiKey:FAKE_KEY_A,model:'audit-model',sessionOnly:false},
    [key+'journals.ext.v1']:{v:1,journals:[entry]},
    [key+'poolcache.v1']:{v:1,byNlm:{[entry.nlm]:{at:fresh,until:fresh+day,total:1,pmids:['80000411'],
      items:[{pmid:'80000411',title:'池外 Mixed Original Title',journal:entry.title,date:data.briefing_date,day:data.briefing_date,
        abstract:'An original off-pool abstract with bilingual 自加内容.'}]}}},
    [key+'poolview.v1']:{v:1,mix:false}
  };
}

async function runScenes(tab,data,merged,openedAs) {
  const query = (selector, body) => tab.eval(`(()=>{const el=document.querySelector(${JSON.stringify(selector)});return el?(${body}):null})()`);
  // Real abstracts contain line breaks and double spaces, so what the page shows is compared after collapsing whitespace, like the expectation.
  const value = selector => query(selector,'el.textContent.replace(/\\s+/g," ").trim()');
  const attr = (selector, attribute) => query(selector,`el.getAttribute(${JSON.stringify(attribute)})`);
  const act = async (expr, label=expr) => requireScene(await tab.eval(expr)==='ok','Control not found: '+label);
  const click = selector => act(P.click(selector),selector);
  const type = (selector,text) => act(P.type(selector,text),selector);
  const view = mode => act(P.view(mode),mode);
  const personal = mode => act(P.tab(mode),mode);
  const wait = async (expr,label) => {
    try { await tab.waitFor(expr,12000,label); }
    catch { throw new ScenarioFailure('Page did not reach '+label); }
  };
  let dialogIndex = 0;
  const scan = async name => {
    scene = name;
    locale = await tab.eval('LANG');
    const rows = await tab.eval('('+collectVisibleCopy.toString()+')()');
    for (const entry of tab.dialogs.slice(dialogIndex)) rows.push({where:'dialog:'+entry.type,attribute:'',value:entry.message,remaining:entry.message,prose:false});
    dialogIndex = tab.dialogs.length;
    for (const row of rows) if (wrongLanguage(locale,row)) {
      hit('other-language',row.where+(row.attribute?' @'+row.attribute:''),row.value.slice(0,400),'Copy in '+locale);
    }
    result.scenes.push({name,lang:locale,texts:rows.filter(r=>!r.attribute).length,attributes:rows.filter(r=>r.attribute).length});
  };
  const flip = async name => {
    const from = await tab.eval('LANG');
    await click('#lang-btn');
    await scan(name+' · switch from '+from);
    equal('language-switch','html.lang',await tab.eval('document.documentElement.lang'),from==='zh'?'en':'zh-CN');
  };
  const both = async name => {
    await scan(name);
    await flip(name);
    await click('#lang-btn');
    locale=await tab.eval('LANG');
  };
  const lex = (zh,en) => locale==='zh'?zh:en;
  const sel = (p, prefix='') => `${prefix}[data-select=${JSON.stringify(p.id)}]`;
  const select = p => click(sel(p,'#queue-list .queue-btn'));
  const typePmid = async pmid => { await type('#search',pmid); await tab.eval('document.getElementById("search").blur()'); };
  const setDays = days => type('#window-range',String(days));
  const toggleMeta = async () => {
    const open = await query('#detail .meta-grid','el.closest("details").open');
    if (open===false) await click('#detail .meta-fold:has(.meta-grid) summary');
    return open!==null;
  };

  async function checkPaper(p) {
    const local = p.i18n?.[locale];
    const title = locale==='zh' ? p.i18n ? local?.title : p.title_zh || p.title_en : p.title_en;
    const cat = await tab.eval(`categoryOf(${JSON.stringify(p.category)}).label`);
    equal('paper-title','.detail-title',await value('#detail .detail-title'),norm(title)||'—');
    equal('category','#detail .badge.accent',await value('#detail .badge.accent'),cat);
    equal('pause-detail','#detail .interpretation > .interpretation-paused:not(.deep-paused)',Boolean(await query('#detail .interpretation > .interpretation-paused:not(.deep-paused)','true')),paused(p));
    equal('deep-entry','#detail #deepreview-btn',Boolean(await query('#detail #deepreview-btn','true')),true);
    if (paused(p)) {
      equal('pause-detail','#detail .honesty-note (publisher interpretation)',await tab.eval('document.querySelectorAll("#detail .honesty-note:not(.deep-note)").length'),0);
    }
    if (!p.i18n) return;
    const abstract = locale==='en'?p.abstract_en:local?.abstract;
    if (abstract) equal('paper-abstract','.excerpt',await value('#detail .excerpt'),norm(abstract));
    equal('study-type','#detail .badges > .badge:nth-child(2)',await value('#detail .badges > .badge:nth-child(2)'),norm(local?.study_type)||'—');
    const scoreboard = await value('#detail .score-box small');
    if (!scoreboard?.endsWith(' · '+(local?.score_source||'—'))) hit('score-source','.score-box small',scoreboard,local?.score_source||'—');
    const journal = await value('#detail .journal-meta');
    if (!journal?.endsWith(' · '+(local?.zone||'—'))) hit('zone','.journal-meta',journal,local?.zone||'—');
    equal('zone','#detail .meta-cell:nth-child(4) b',await value('#detail .meta-cell:nth-child(4) b'),local?.zone||'—');
    equal('score-source','#detail .meta-cell:nth-child(10) b',await value('#detail .meta-cell:nth-child(10) b'),local?.score_source||'—');
    const subs = await tab.eval('[...document.querySelectorAll("#detail .journal-meta .badge")].map(el=>el.textContent.trim())');
    equal('journal-subtitle','#detail .journal-meta .badge',subs,local?.jsub||[]);
    const expectedNote = local?.status_note;
    if (expectedNote && !(await value('#detail .notice-banner'))?.includes(expectedNote)) {
      hit('status-note','.notice-banner',await value('#detail .notice-banner'),expectedNote);
    }
    if (!paused(p)) {
      const prose = (await value('#detail .interpretation')) || '';
      for (const field of ['authors_conclusion','ai_note']) {
        if (local?.[field] && !norm(prose).includes(norm(local[field]))) hit(field,'.interpretation',prose.slice(0,250),local[field]);
        const legacy = norm(p[field]);
        if (!local?.[field] && legacy && norm(prose).includes(legacy)) hit('missing-field:'+field,'.interpretation',legacy,'No fallback');
      }
    }
  }
  async function checkReading(p) {
    const card = sel(p,'#queue-list .proto-article');
    equal('read-card',card,Boolean(await query(card,'true')),true);
    const expectedTitle = locale==='zh'?(p.i18n?p.i18n.zh?.title:p.title_zh||p.title_en):p.title_en;
    equal('paper-title',card+' .queue-text strong',await value(card+' .queue-text strong'),norm(expectedTitle)||'—');
    equal('original-title',card+' .proto-title-en',await value(card+' .proto-title-en'),'');
    equal('score-label',card+' .proto-score-number small',await value(card+' .proto-score-number small'),lex('评分','Score'));
    const category = await tab.eval(`categoryOf(${JSON.stringify(p.category)}).label`);
    const meta = await value(card+' .proto-card-meta');
    if (!meta?.includes(category)) hit('category',card+' .proto-card-meta',meta,category);
    const finding = await value(card+' .proto-finding');
    const extra = await value(card+' .proto-card-extra');
    const interpretation = await value(card+' .proto-card-extra .proto-extra-block:first-child');
    // The reading card keeps the five grouped design labels, as before the change: a per-paper description up to 60 characters long
    // wrapped the top row of 10 of 12 real cards. The paper's own study description is shown in the detail.
    if (p.i18n) {
      const chip = await value(card+' .proto-type');
      const grouped = await tab.eval("['rct','cohort','review','ai','pending'].map(k=>t('type.'+k))");
      if (!grouped.includes(chip)) hit('study-type',card+' .proto-type',chip,'One of the grouped labels: '+grouped.join(' | '));
    }
    if (paused(p)) {
      for (const [where,copy] of [['.proto-finding',finding],['.proto-card-extra .proto-extra-block:first-child',interpretation]]) {
        const marker = await tab.eval('t("interp.paused.t")');
        if (!copy?.includes(marker) || [p.authors_conclusion,p.ai_note].some(raw=>raw && copy?.includes(raw.split('。')[0]))) {
          hit('pause-reading',card+' '+where,copy?.slice(0,220),marker);
        }
      }
    } else if (p.i18n) {
      const localized = p.i18n[locale];
      const abstract = locale==='zh'?localized?.abstract:p.abstract_en;
      if (abstract && !norm(extra).includes(norm(abstract))) hit('paper-abstract',card+' .proto-card-extra',extra?.slice(0,250),abstract);
      if (localized?.ai_note && !norm(extra).includes(norm(localized.ai_note))) hit('ai_note',card+' .proto-card-extra',extra?.slice(0,250),localized.ai_note);
      if (!localized?.ai_note && p.ai_note && norm(interpretation).includes(norm(p.ai_note))) hit('missing-field:ai_note',card+' .proto-card-extra',p.ai_note,'No fallback');
      const snippet = norm(await value(card+' .proto-finding-text'));
      const source = norm(localized?.authors_conclusion || localized?.ai_note || abstract);
      if (source && (!snippet || !source.startsWith(snippet))) hit('finding',card+' .proto-finding-text',snippet,'Opening of '+source.slice(0,180));
    }
  }
  async function radar(p,name) {
    const selector = sel(p,'#blips .blip');
    const reached = await query(selector,'(el.dispatchEvent(new Event("mouseenter")),true)');
    if (!reached) return false;
    await scan(name);
    const title = locale==='zh'?(p.i18n?p.i18n.zh?.title:p.title_zh||p.title_en):p.title_en;
    equal('paper-title',selector+' @aria-label',await attr(selector,'aria-label'),norm(title)||'—');
    equal('paper-title','#proto-radar-tip strong',await value('#proto-radar-tip strong'),norm(title)||'—');
    if (p.i18n) {
      const tip = await value('#proto-radar-tip small');
      const grouped = await tab.eval("['rct','cohort','review','ai','pending'].map(k=>t('type.'+k))");
      if (!grouped.some(label => tip.startsWith(label+' · '))) hit('study-type','#proto-radar-tip small',tip,'A grouped design label: '+grouped.join(' | '));
    }
    if (paused(p)) equal('pause-radar','#proto-radar-tip p',await value('#proto-radar-tip p'),await tab.eval('t("interp.paused.t")'));
    await flip(name);
    const switched=locale==='zh'?(p.i18n?p.i18n.zh?.title:p.title_zh||p.title_en):p.title_en;
    equal('radar-switch','#proto-radar-tip strong',await value('#proto-radar-tip strong'),norm(switched)||'—');
    await click('#lang-btn');
    locale=await tab.eval('LANG');
    await query(selector,'(el.dispatchEvent(new Event("mouseleave")),true)');
    return true;
  }

  const normal = data.papers.find(p=>p.status?.kind==='ok'&&!paused(p)&&p.authors_conclusion)||data.papers.find(p=>!paused(p));
  const downgraded = data.papers.find(p=>p.publish_state==='degraded');
  requireScene(normal && downgraded,'Embedded records must cover a normal and a degraded paper');
  await wait('document.querySelectorAll("#queue-list .queue-btn").length > 0','overview queue');
  await scan('overview');
  equal('theme-label','#theme-btn @aria-label',await attr('#theme-btn','aria-label'),lex('切换深色模式','Switch to dark mode'));
  await click('#theme-btn');
  await scan('dark theme');
  equal('theme-label','#theme-btn @aria-label',await attr('#theme-btn','aria-label'),lex('切换浅色模式','Switch to light mode'));
  await flip('dark theme');
  equal('theme-label','#theme-btn @aria-label',await attr('#theme-btn','aria-label'),lex('切换浅色模式','Switch to light mode'));
  await click('#lang-btn');
  await click('#theme-btn');
  await click('.filters-toggle');
  await scan('filters');
  equal('singular','#window-value',await value('#window-value'),lex('1 天','1 day'));
  await both('filters open');
  await click('.jl-fold summary');
  await both('journal legend open');
  await click('.jl-fold summary');

  for (const [name,paper] of [['normal',normal],['degraded',downgraded],...data.papers.filter(p=>p.i18n && (
    p.status?.kind==='corrected'||p.status?.kind==='retracted'||p.status?.kind==='concern'||!p.i18n.zh?.study_type||p.score_source==='heuristic'
    )).map(p=>[p.pmid,p])]) {
    scene = 'detail '+name;
    await select(paper);
    requireScene(await toggleMeta(),'Detail metadata fold missing');
    await scan(scene);
    await checkPaper(paper);
    await flip('detail '+name);
    equal('fold-state','.meta-grid details open',await query('#detail .meta-grid','el.closest("details").open'),true);
    await checkPaper(paper);
    await click('#lang-btn');
    if (await tab.eval('LANG==="zh"')&&paper.title_en&&paper.title_zh&&paper.title_en!==paper.title_zh) {
      const folded = await query('.original-title','el.open');
      equal('original-title','.original-title initial state',folded,false);
      if (folded===false) {
        await click('.original-title summary');
        await scan('original title opened');
        equal('original-title','.original-title > div',await value('.original-title > div'),norm(paper.title_en));
        await click('.original-title summary');
      }
    }
  }
  requireScene(await radar(normal,'radar normal')||await radar(data.papers.find(p=>awaitableRadar(p, data))||normal,'radar alternative'),
    'No plottable paper for radar');
  if (!await radar(downgraded,'radar degraded')) {
    const visible = await tab.eval('[...document.querySelectorAll("#blips [data-select]")].map(el=>el.dataset.select)');
    const fallback = data.papers.find(p=>paused(p)&&visible.includes(p.id));
    requireScene(fallback && await radar(fallback,'radar degraded'), 'No paused paper plotted');
  }

  await view('reading');
  await scan('reading');
  for (const [name,paper] of [['normal',normal],['degraded',downgraded],...data.papers.filter(p=>p.i18n&&(p.status?.kind==='corrected'||!p.i18n.zh?.study_type)).map(p=>[p.status?.kind==='corrected'?'corrected':'missing field',p])]) {
    await typePmid(paper.pmid);
    await click('[data-proto-density="immersive"]');
    await scan('reading '+name);
    await checkReading(paper);
    await flip('reading '+name);
    await checkReading(paper);
    await click('#lang-btn');
  }
  await typePmid('');
  await view('overview');

  await typePmid('8888888888888888');
  await both('empty search');
  await typePmid('');
  tab.archiveFault = true;
  await setDays(7);
  await wait('document.querySelector(".topbar #window-hint:not([hidden])")','archive failure notice');
  await both('archive failure');
  tab.archiveFault = false;
  const corrected = merged.filter(correctedUnknown)
    .sort((a,b)=>b.briefing_date.localeCompare(a.briefing_date));
  const archiveOnly = merged.find(p=>!data.papers.some(x=>x.pmid===p.pmid));
  const windowDepth = p => Math.round((Date.parse(data.briefing_date)-Date.parse(p.briefing_date))/day)+1;
  const days = Math.min(90,Math.max(2,...corrected.map(windowDepth),archiveOnly?windowDepth(archiveOnly):2));
  await setDays(days);
  await wait('!document.querySelector("#rolling-skeleton:not([hidden])") && document.querySelector("#window-hint").hidden','archive loaded');
  requireScene(tab.archiveRequests>=2,'Window did not request and retry the archive');
  await both('multi-day archive');
  for (const paper of corrected.slice(0,4)) {
    await typePmid(paper.pmid);
    await select(paper);
    await toggleMeta();
    await scan('archive corrected '+paper.pmid);
    await checkPaper(paper);
    await view('reading');
    await scan('archive corrected reading '+paper.pmid);
    await checkReading(paper);
    await view('overview');
    await radar(paper,'archive corrected radar '+paper.pmid);
  }
  await typePmid('');
  await setDays(1);
  await act(P.check('#pool-mix-toggle',true),'pool mix checkbox');
  await scan('off-pool mixed overview');
  equal('off-pool','#queue-list .pool-ext-item',Boolean(await query('#queue-list .pool-ext-item','true')),true);
  await view('reading');await scan('off-pool mixed reading');
  equal('off-pool','.pool-ext-item .proto-title-en',await query('.pool-ext-item .proto-title-en','[el.textContent,el.offsetHeight]'),['',0]);
  await view('overview');

  await view('personal');
  await both('personal collections');
  await click('#coll-list [data-coll-edit]');
  await both('collection editor');
  await personal('shelf');
  await both('journal bookshelf');
  await personal('sectors');
  await both('personal sectors');
  await click('#scheme-list [data-scheme-edit]');
  await click('#scheme-editor [data-sector-select]');
  await both('sector editor with topic terms');
  await click('#scheme-editor [data-ext-toggle]');
  await both('off-pool picker');
  await click('#scheme-editor [data-ext-records]');
  await both('off-pool records');
  tab.network = 'offline';
  await click('#pool-refresh');
  await wait('document.querySelector("#pool-body .tr-error")','off-pool error');
  await both('off-pool failure');
  await click('#pool-close');

  await personal('topics');
  await both('AI settings');
  await click('#topic-list [data-topic-view]');
  await scan('archived topic results');
  const reasons=()=>tab.eval('[...document.querySelectorAll("#topic-run-body .tr-why")].map(el=>el.textContent.trim())');
  const expected=lang=>lang==='zh'?['既有中文筛选理由。','既有不相关理由。']:[];
  equal('topic-cache','#topic-run-body .tr-why',await reasons(),expected(locale));
  await flip('archived topic results');
  equal('topic-cache','#topic-run-body .tr-why',await reasons(),expected(locale));
  await click('#lang-btn');
  await click('#topic-close');
  await click('#topic-list [data-topic-new]');
  await click('#topic-editor [data-topic-save]');
  await both('topic editor error');
  await type('#topic-f-days','1');
  equal('singular','#topic-f-days unit',norm(await query('#topic-f-days-out','el.parentElement.textContent')).endsWith(lex('1 天','1 day')),true);
  await tab.eval('document.activeElement.blur()');
  await click('#topic-editor [data-topic-cancel]');
  await click('#topic-list [data-topic-run]');
  await wait('document.querySelector("#topic-run-body .tr-error a") && !runState.running','topic transport error');
  await both('topic transport error');
  await click('#topic-close');

  tab.network = 'ok';
  tab.h.ai.respond = ()=>({status:400,delay:0});
  await click('#ai-test');
  await wait('document.querySelector("#ai-test-status").classList.contains("bad")','synthetic AI HTTP error');
  await both('AI HTTP error');
  // The reader's own service answers in its own words. Those words must reach the reader in both languages; a generic sentence in their place
  // would hide the most common cause (a rejected key), so the reader could not fix the settings.
  tab.h.ai.respond = ()=>({status:401,text:'Incorrect API key provided',delay:0});
  await click('#ai-test');
  await wait('document.querySelector("#ai-test-status").classList.contains("bad")','AI HTTP error with the service\'s own words');
  await both('AI HTTP error with the service\'s own words');
  const providerStatus = await value('#ai-test-status');
  if (!providerStatus.includes('Incorrect API key provided')) hit('provider-detail','#ai-test-status',providerStatus,"The service's own words");
  tab.h.ai.respond = rec=>aiText(rec,'OK');
  await click('#ai-test');
  await wait('document.querySelector("#ai-test-status").classList.contains("ok")','AI connection status');
  await both('AI connection status');

  await tab.h.cdp.send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true},tab.sid);
  await both('narrow personal drawer');
  await view('overview');
  await both('narrow overview');
  await view('reading');
  await both('narrow reading');
  if (openedAs==='zh') {
    await tab.h.cdp.send('Emulation.clearDeviceMetricsOverride',{},tab.sid);
    const legacyPaper=data.papers.find(p=>p.pmid!==normal.pmid)||normal;
    result.personalAI=await checkPersonalAI(tab,normal,legacyPaper,{click,wait,scan,equal,value,select});
  }
}
function awaitableRadar(p,data) {
  const number=String((data.journal_meta||{})[String(p.journal_abbr||'').toUpperCase()]||'');
  return ['1','11','2','4','3','5','10','9'].includes(number);
}

// Chrome that did not open its DevTools port in time: launch() throws without a handle, but the browser processes are already
// up, and this process then waits on them forever (measured on a loaded machine: still alive twenty minutes after reporting
// the failure). Stop exactly the processes whose command line carries this run's profile folder, then report.
async function launchBrowser(opts) {
  try { return await launch(opts); }
  catch (error) {
    const tag = opts.profile.replace(/\//g, '\\').replace(/[[\]*?]/g, ch => '`' + ch);
    const powershell = command => { try { return execFileSync('pwsh', ['-NoProfile', '-Command', command], {encoding: 'utf8'}); } catch { return null; } };
    // null, not an empty list, when the query itself failed (no pwsh on this machine, or the query errored): "could not look" is not "none left"
    const pids = command => { const out = powershell(command); return out === null ? null : out.split(/\r?\n/).map(s => s.trim()).filter(Boolean); };
    const listed = () => pids(`Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^(chrome|msedge)' -and $_.CommandLine -like '*${tag}*' } | Select-Object -ExpandProperty ProcessId`);
    const show = found => found === null ? '未能列出（进程查询失败）' : (found.join(',') || '无');
    const started = listed(), found = started || [];
    for (const pid of found) powershell(`Stop-Process -Id ${pid} -Force -ErrorAction SilentlyContinue`);
    await new Promise(resolve => setTimeout(resolve, 1500));
    console.log(`     cleanup | 浏览器没有在时限内起来 | 带 profile 标记的进程：${show(started)} | 结束后残留=${show(listed())}`);
    throw error;
  }
}

let scratch, browser, cdp, server;
try {
  const opts = options(process.argv.slice(2));
  const [html,archive] = await Promise.all([readFile(opts.target,'utf8'),readFile(opts.archive,'utf8')]);
  const data = readPage(html);
  const parsed = JSON.parse(archive);
  const papers = Array.isArray(parsed)?parsed:parsed.papers;
  if (!Array.isArray(papers)) throw new Error('Archive papers must be an array.');
  const id = p=>String(p.pmid||p.id||'');
  const oldest = new Date(Date.parse(data.briefing_date)-89*day).toISOString().slice(0,10);
  const archived = papers.filter(p=>p&&id(p)&&p.briefing_date>=oldest&&p.briefing_date<=data.briefing_date);
  const merged = new Map(archived.map(p=>[id(p),p]));
  for (const p of data.papers) if (id(p)) merged.set(id(p),p);
  const missing = list=>list.filter(p=>!p.i18n||typeof p.i18n!=='object'||Array.isArray(p.i18n)).map(id);
  // the two published files are read separately: the home page's copy of a paper must not stand in for the archive's copy
  result.missingI18n = [...new Set([...missing(data.papers),...missing(archived)])].sort();
  // The pipeline's release rule (thoradar_engine.py, prepare_bilingual_outputs and paper_i18n_parts), restated for the two files
  // that are published, for every paper and not only the ones the browsing sample opens:
  //   • the English originals that the English interface shows as they are (title_en, abstract_en) must be there and read as English;
  //   • every translation the pipeline asks for must be there: zh.title and zh.abstract always, and both languages for each
  //     other field the record carries (the interpretation fields only while the record shows the interpretation);
  //   • a field that is there must have its shape (one non-empty text; a list of them for jsub) and read as its own language;
  //   • one deliberate exception: a publication-status notice with no registered English wording is carried over as it was
  //     written, so that a retraction is seen even before it can be translated. For a notice that is registered, the English
  //     column carrying the original means the wording is missing, and that is reported like any other wrong language.
  const badFields = [];
  const text = value=>typeof value==='string' && value.trim() ? value : '';
  const pauses = status=>['retracted','concern'].includes(status?.kind) || (status?.kind==='corrected' && !status.impact_known);
  const subTags = p=>(Array.isArray(p.jsub)?p.jsub:[]).filter(text);
  const required = p=>{
    const keys = [['zh','title'],['zh','abstract']];
    if (text(p.study_type)) keys.push(['zh','study_type'],['en','study_type']);
    if (p.publish_state==='full' && !pauses(p.status)) for (const name of ['authors_conclusion','ai_note']) if (text(p[name])) keys.push(['zh',name],['en',name]);
    if (text(p.zone)) keys.push(['zh','zone'],['en','zone']);
    if (text(p.score_source)) keys.push(['zh','score_source'],['en','score_source']);
    if (p.status?.kind && p.status.kind!=='ok' && text(p.status.note)) keys.push(['zh','status_note'],['en','status_note']);
    if (subTags(p).length) keys.push(['zh','jsub'],['en','jsub']);
    return keys;
  };
  const census = list => { for (const p of list) {
    const fields = p?.i18n;
    if (!fields || typeof fields!=='object' || Array.isArray(fields)) continue;   // counted above as missing
    for (const key of ['title_en','abstract_en']) if (!paperFieldMatches('en',text(p[key]))) badFields.push(`${id(p)} ${key}`);
    for (const [lang,name] of required(p)) if (typeof fields[lang]?.[name]==='undefined') badFields.push(`${id(p)} ${lang}.${name} missing`);
    for (const lang of ['zh','en']) for (const [name, value] of Object.entries(fields[lang] || {})) {
      const texts = name==='jsub' ? value : [value];
      if (!Array.isArray(texts) || !texts.length || texts.some(t=>typeof t!=='string' || !t.trim()) ||
          (name==='jsub' && texts.length!==subTags(p).length)) {
        badFields.push(`${id(p)} ${lang}.${name}`);   // not one non-empty text, or not one entry per sub-tag of the record
        continue;
      }
      if (name==='status_note') {
        const note = text(p.status?.note);
        // shown as it was written: the original in the Chinese column, and in the English column only when there is no wording for it
        if (texts.length===1 && texts[0]===note && (lang==='zh' || !Object.hasOwn(STATUS_NOTE_EN,note))) continue;
      }
      // the Chinese zone label of a journal without a CAS zone is legitimately Latin-only ("JCR Q1"), as the page shows it
      if (!(lang==='zh' && name==='zone') && texts.some(t=>!paperFieldMatches(lang,t))) badFields.push(`${id(p)} ${lang}.${name}`);
    }
  } };
  census(data.papers);
  census(archived);
  result.badFields = [...new Set(badFields)].sort();
  result.inputs = {...opts, embedded:data.papers.length, officialWindow:merged.size};
  const dictionary = readI18n(html);
  locale = 'static';
  if (!dictionary || !dictionary.literal.zh || !dictionary.literal.en) hit('dictionary','I18N',dictionary?.literal,'Two tables of unique literal strings');
  else for (const lang of ['zh','en']) for (const key of dictionary[lang].keys()) {
    if (!dictionary[lang==='zh'?'en':'zh'].has(key)) hit('dictionary',lang,key,'Key in both languages');
  }

  scratch = await mkdtemp(join(tmpdir(),'thoradar-i18n-'));
  const current = new Set(data.papers.map(id));
  const past = [...merged.values()].filter(p=>!current.has(id(p)));
  // Keep the official census above separate from synthetic coverage for a
  // release with few or no papers of a needed state.
  const mock = fixtureFor(html).data.papers;
  const added = [];
  const add = (record,reason) => {
    let pmid=Number(record.pmid);
    while (merged.has(String(pmid))||added.some(p=>p.pmid===String(pmid))) pmid++;
    const paper={...record,pmid:String(pmid),id:'pmid_'+pmid};
    (result.inputs.auxiliaryPapers ||= []).push({pmid:paper.pmid,reason});
    return paper;
  };
  if (!data.papers.some(p=>!paused(p))) added.push(add(mock[0],'normal detail'));
  if (!data.papers.some(p=>p.publish_state==='degraded'&&awaitableRadar(p,data))) {
    added.push(add(mock[2],'paused detail and radar'));
  }
  const sample = [...past.slice(0,4),...past.filter(p=>p.status?.kind==='corrected').slice(0,8)];
  if (![...data.papers,...sample].some(correctedUnknown)) {
    const briefing_date=new Date(Date.parse(data.briefing_date)-day).toISOString().slice(0,10);
    sample.push(add({...mock[3],briefing_date},'unknown correction in archive'));
  }
  const sceneData={...data,papers:[...data.papers,...added]};
  let target=opts.target;
  if (added.length) {
    target=join(scratch,'scene-page.html');
    await writeFile(target,withPageData(html,sceneData),{flag:'wx'});
  }
  server = await startServer({target});
  browser = await launchBrowser({chrome:opts.chrome,profile:join(scratch,'profile'),port:await freePort(),label:'i18n'});
  cdp = await connect(browser.ver.webSocketDebuggerUrl);
  const h = {cdp,tabs:new Map(),origin:server.origin,archive:JSON.stringify({papers:sample}),ai:server.ai,prompts:capturePrompts(server.server)};
  wire(h);
  for (const lang of ['zh','en']) {
    locale = lang;
    scene = 'open '+lang;
    const tab = new AuditTab(h,'i18n-'+lang);
    tab.archiveRequests = 0;
    tab.network = 'ok';
    tab.preScript = 'localStorage.clear();'+Object.entries(seeds(lang,data,h.origin)).map(([k,v])=>
      `localStorage.setItem(${JSON.stringify(k)},${JSON.stringify(typeof v==='string'?v:JSON.stringify(v))});`).join('\n')+
       '\nlocalStorage.removeItem("thoradar.view.v1");localStorage.removeItem("thoradar.eutils.lastdone.v1");';
    tab.responder = async (p,rec,t) => {
      if (t.network==='offline') {
        await h.cdp.send('Fetch.failRequest',{requestId:p.requestId,errorReason:'InternetDisconnected'},t.sid);
        rec.code = 'offline';
      } else await eutilsOK(p,rec,t);
    };
    try {
      await tab.open(h.origin+'/index.html?audit=1');
      equal('direct-language','html.lang',await tab.eval('document.documentElement.lang'),lang==='zh'?'zh-CN':'en');
      await runScenes(tab,sceneData,[...sceneData.papers,...new Map(sample.map(p=>[id(p),p])).values()],lang);
    } catch (error) {
      if (!(error instanceof ScenarioFailure)) throw error;
      hit('scene',scene,error.message,'Scenario reached');
    } finally {
      for (const error of tab.errors) hit('page-error',scene,error,'No page exception');
      await tab.close();
    }
  }
} catch (error) {
  result.error = error.stack || String(error);
} finally {
  try {
    if (cdp) cdp.close();
    if (browser) result.cleanup = { residual:await browser.stop() };
    if (server) await new Promise(resolveClose=>server.server.close(resolveClose));
    if (scratch) await rm(scratch,{recursive:true,force:true,maxRetries:3});
    if (result.cleanup?.residual) throw new Error('Isolated browser processes remain.');
  } catch (error) { result.error ||= error.stack || String(error); }
  const counts = Object.fromEntries(['zh','en','static'].map(lang=>[lang,result.hits.filter(r=>r.lang===lang).length]));
  const missingFailed = result.missingI18n.length>0&&!result.inputs?.allow;
  for (const row of (result.badFields || []).slice(0, 60)) console.log(`BADFIELD ${row}`);
  if ((result.badFields || []).length) console.log(`BADFIELD ... ${result.badFields.length} fields in total`);
  result.summary = {hits:counts, scenes:result.scenes.length, missingI18n:result.missingI18n.length,badFields:(result.badFields || []).length,missingFailed,elapsedMs:Date.now()-start};
  for (const row of result.hits) console.log(`FAIL ${row.lang} ${row.check} ${row.where} ${JSON.stringify(row.actual)} → ${JSON.stringify(row.expected)} [${row.scenes.join(', ')}]`);
  if (result.personalAI) console.log('PERSONAL AI '+JSON.stringify(result.personalAI));
  if (result.inputs?.auxiliaryPapers) console.log('AUXILIARY '+JSON.stringify(result.inputs.auxiliaryPapers));
  console.log('COVERAGE '+JSON.stringify(Object.fromEntries(['zh','en'].map(lang=>[lang,result.scenes.filter(s=>s.lang===lang).length]))));
  if (result.error) console.error('HARNESS '+result.error);
  console.log('SUMMARY '+JSON.stringify(result.summary));
  if (output) {
    try { await writeFile(output,JSON.stringify(result,null,2)+'\n',{flag:'wx'}); }
    catch (error) { console.error('OUTPUT '+error.message);result.error ||= error.message; }
  }
  process.exitCode = result.error?2: result.hits.length||missingFailed||(result.badFields || []).length?1:0;
  // A release must never wait on a leftover handle: once the report is written and the verdict is set, flush and exit with it.
  await new Promise(resolve => process.stdout.write('', resolve));
  process.exit(process.exitCode);
}
