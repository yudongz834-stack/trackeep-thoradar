// Orchestrator: how long does one pick take on the page, with today's data and with the seven-day window?  Times the page's
// own render() and selectPaper() by script clock, then times real mouse clicks wall-clock (dispatch to read-back).
// Read-only; one browser at a time; temporary folder removed at the end.
// usage: node click-cost.mjs <index.html>
import {join} from 'node:path';
import {mkdirSync,rmSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const LIBDIR='D:/trackeep/trackeep-product/trackeep-thoradar-wt/T1130-radar-acc';
const BUILD='D:/claude-tmp/T1130-I18N-BUILD';
const PAGE=process.argv[2];
const SCRATCH=join(BUILD,'acc-scratch','cost');
const lib=await import(pathToFileURL(join(LIBDIR,'tests','aicls','lib.mjs')).href);
const {startServer,connect,Tab,wire,launch,freePort,sleep}=lib;
const TIME=`(()=>{const out={papers:windowPapers().length,marks:document.querySelectorAll('#blips .blip').length},id=windowPapers()[0].id;
  for(const k of ['render','select','filtered','personalFiltered','renderOnly','layout']){const a=performance.now();
    if(k==='render'||k==='renderOnly')render();else if(k==='select')selectPaper(id);else if(k==='filtered')filtered();else if(k==='personalFiltered')personalFiltered();else document.body.offsetHeight;
    out[k]=+(performance.now()-a).toFixed(1)}
  const a=performance.now();document.querySelector('#scope').getBoundingClientRect();out.scopeRect=+(performance.now()-a).toFixed(1);return out})()`;
const setDays=days=>'(() => {const e=document.querySelector("#window-range");e.value='+days+';e.dispatchEvent(new Event("input",{bubbles:true}));return 1})()';
rmSync(join(BUILD,'acc-scratch','clicks'),{recursive:true,force:true});
rmSync(SCRATCH,{recursive:true,force:true});mkdirSync(SCRATCH,{recursive:true});
const srv=await startServer({target:PAGE});
const browser=await launch({chrome:'C:/Program Files/Google/Chrome/Application/chrome.exe',profile:join(SCRATCH,'profile'),port:await freePort(),label:'click-cost'});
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
    for(const days of [1,7]){
      if(days!==1){await tab.eval(setDays(days));await sleep(2500)}
      const script=await tab.eval(TIME);
      console.log(`script clock (ms), ${days} day(s): `+Object.entries(script).map(([k,v])=>k+' '+v).join(' | '));
      await tab.eval(`document.querySelector('#scope').scrollIntoView({block:'center',behavior:'instant'});1`);await sleep(400);
      const ids=await tab.eval(`[...document.querySelectorAll('#blips .blip')].slice(0,8).map(e=>String(e.dataset.select))`),costs=[];
      for(const id of ids){
        const c=await tab.eval(`(()=>{const e=document.querySelector('#blips .blip[data-select="${id}"]');const b=e.getBoundingClientRect();return {x:b.x+b.width/2,y:b.y+b.height/2}})()`);
        const t0=Date.now();
        await h.cdp.send('Input.dispatchMouseEvent',{type:'mouseMoved',x:c.x,y:c.y},tab.sid);
        const t1=Date.now();
        await tab.eval('state.selected="__none__";1');
        const t1b=Date.now();
        await h.cdp.send('Input.dispatchMouseEvent',{type:'mousePressed',x:c.x,y:c.y,button:'left',clickCount:1},tab.sid);
        const t2=Date.now();
        await h.cdp.send('Input.dispatchMouseEvent',{type:'mouseReleased',x:c.x,y:c.y,button:'left',clickCount:1},tab.sid);
        const t3=Date.now();
        const got=await tab.eval('String(state.selected)');
        const t4=Date.now();
        costs.push({id,own:got===id,move:t1-t0,down:t2-t1b,up:t3-t2,read:t4-t3});
      }
      console.log(`real click wall-clock (ms), ${days} day(s): `+costs.map(c=>`${c.id.replace('pmid_','')}:${c.own?'own':'NOT OWN'} move ${c.move} / down ${c.down} / up ${c.up} / read ${c.read}`).join(' ; '));
    }
    console.log(`loopback ai calls logged by the test server: ${srv.ai.log.length} | page errors ${tab.errors.length}`);
  }catch(e){failed++;console.log('FAILED: '+(e&&e.stack||e))}
  finally{await tab.close()}
}finally{
  const remaining=await browser.stop();
  await new Promise(r=>srv.server.close(r));
  let cleaned='temporary folder removed';
  try{rmSync(SCRATCH,{recursive:true,force:true})}catch(e){cleaned='temporary folder could not be removed: '+e.code;failed++}
  console.log(`cleanup | browser processes left: ${remaining?remaining:'none'} | ${cleaned}`);
  console.log('cost exit='+(failed?1:0));
  process.exitCode=failed?1:0;
}
