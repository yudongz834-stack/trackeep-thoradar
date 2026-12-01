// Orchestrator: in the seven-day window (more papers than the disc can hold), switch the list filters on one by one and
// read, for each filter state, how many papers the list shows, how many of them are drawn on the disc as normal marks,
// how many dimmed marks of other papers take places on the disc, and how many listed papers have no mark.
// Read-only; one browser at a time (run wait-probe-free.py first); temporary folder removed at the end.
// usage: node filter-overflow.mjs <index.html> [days]
import {join} from 'node:path';
import {mkdirSync,rmSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const LIBDIR='D:/trackeep/trackeep-product/trackeep-thoradar-wt/T1130-radar-acc';
const BUILD='D:/claude-tmp/T1130-I18N-BUILD';
const [PAGE,DAYS]=process.argv.slice(2);
const SCRATCH=join(BUILD,'acc-scratch','filter');
const lib=await import(pathToFileURL(join(LIBDIR,'tests','aicls','lib.mjs')).href);
const {startServer,connect,Tab,wire,launch,freePort,sleep}=lib;
const FACTS=`(()=>{const es=[...document.querySelectorAll('#blips .blip')],hi=es.filter(e=>!e.classList.contains('dim')),dim=es.filter(e=>e.classList.contains('dim'));
  const cats=new Set([...document.querySelectorAll('#journal-sectors .journal-sector')].map(s=>s.dataset.jcat)),list=filtered().filter(p=>cats.has(jcatOf(p)));
  const on=new Set(hi.map(e=>String(e.dataset.select))),hint=document.querySelector('#scope-overflow');
  return {list:list.length,hi:hi.length,dim:dim.length,listNotOnDisc:list.filter(p=>!on.has(String(p.id))).length,hint:hint&&!hint.hidden?hint.textContent:''}})()`;
const RESET=`(()=>{state.journal=null;state.query='';state.quick='all';state.jcat=null;render();return 1})()`;
const setDays=days=>'(() => {const e=document.querySelector("#window-range");e.value='+days+';e.dispatchEvent(new Event("input",{bubbles:true}));return 1})()';
rmSync(SCRATCH,{recursive:true,force:true});mkdirSync(SCRATCH,{recursive:true});
const srv=await startServer({target:PAGE});
const browser=await launch({chrome:'C:/Program Files/Google/Chrome/Application/chrome.exe',profile:join(SCRATCH,'profile'),port:await freePort(),label:'filter-overflow'});
let failed=0;
try{
  const h={cdp:null,tabs:new Map()};h.cdp=await connect(browser.ver.webSocketDebuggerUrl);wire(h);
  const tab=new Tab(h,'x');
  try{
    await tab.open(srv.origin+'/index.html');
    await h.cdp.send('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false},tab.sid);
    await tab.eval('localStorage.clear();sessionStorage.clear();1');await sleep(300);
    await tab.goto(srv.origin+'/index.html');
    for(let i=0;i<60;i++){const ok=await tab.eval(`document.querySelectorAll('#blips .blip').length>0&&document.body.dataset.protoReady==='true'`);if(ok)break;await sleep(250)}
    await sleep(800);
    await tab.eval(setDays(DAYS||7));await sleep(2000);
    const base=await tab.eval(FACTS);
    console.log(`no filter | list ${base.list} | normal marks on the disc ${base.hi} | dim marks ${base.dim} | listed without a mark ${base.listNotOnDisc} | hint ${base.hint||'-'}`);
    const states=[];
    for(const kind of (await tab.eval(`[...document.querySelectorAll('#quick-filters button[data-quick]')].map(b=>b.dataset.quick)`))){
      if(kind==='all')continue;
      await tab.eval(`state.quick=${JSON.stringify(kind)};render();1`);await sleep(150);
      const f=await tab.eval(FACTS);await tab.eval(RESET);await sleep(150);
      states.push({what:'quick filter '+kind,...f});
    }
    const journals=await tab.eval(`[...new Set(windowPapers().map(journalName))]`);
    for(const name of journals){
      await tab.eval(`state.journal=${JSON.stringify(name)};render();1`);await sleep(120);
      const f=await tab.eval(FACTS);await tab.eval(RESET);await sleep(120);
      states.push({what:'journal '+(name.length>26?name.slice(0,24)+'…':name),...f});
    }
    const words=await tab.eval(`[...new Set(windowPapers().slice(0,80).map(p=>String(p.title_en||'')).join(' ').split(/[^A-Za-z]+/).filter(w=>w.length>6))].slice(0,60)`);
    for(const word of words){
      await tab.eval(`state.query=${JSON.stringify(word)};render();1`);await sleep(120);
      const f=await tab.eval(FACTS);await tab.eval(RESET);await sleep(120);
      if(f.list)states.push({what:'search '+word,...f});
    }
    await tab.eval(`(()=>{const b=document.querySelector('#journal-legend [data-journal]');return b?b.dataset.journal:null})()`);
    const hurt=states.filter(s=>s.listNotOnDisc>0&&s.dim>0);
    const total=states.reduce((n,s)=>n+(s.listNotOnDisc>0&&s.dim>0?s.listNotOnDisc:0),0);
    const empty=states.filter(s=>s.hi===0&&s.list>0&&s.dim>0);
    console.log(`filter states tried ${states.length} (${DAYS||7} day window) | states where a listed paper has no mark while dimmed marks of other papers sit on the disc: ${hurt.length} (papers concerned ${total}) | states where the disc shows no normal mark at all: ${empty.length}`);
    for(const s of [...empty,...hurt.filter(s=>!empty.includes(s))].slice(0,8))console.log(`     ${s.what}: list ${s.list} | normal marks ${s.hi} | dim marks ${s.dim} | listed without a mark ${s.listNotOnDisc} | hint ${s.hint||'-'}`);
    console.log(`page errors ${tab.errors.length}`);
    if(tab.errors.length)failed++;
  }catch(e){failed++;console.log('FAILED: '+(e&&e.stack||e))}
  finally{await tab.close()}
}finally{
  const remaining=await browser.stop();
  await new Promise(r=>srv.server.close(r));
  let cleaned='temporary folder removed';
  try{rmSync(SCRATCH,{recursive:true,force:true})}catch(e){cleaned='temporary folder could not be removed: '+e.code;failed++}
  console.log(`cleanup | browser processes left: ${remaining?remaining:'none'} | ${cleaned}`);
  console.log('filter exit='+(failed?1:0));
  process.exitCode=failed?1:0;
}
