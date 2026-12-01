// Orchestrator: click radar marks with real mouse clicks (and real touch taps on the phone size) and read which paper the
// page then shows as selected.  Run on the page as it was (7b2cf8e) and on the candidate, with today's data and with the
// seven-day window, at three window sizes.  A point is "own" when the paper of that mark is selected afterwards,
// "other" when another paper is selected, "none" when nothing was selected.
// Points per mark: the centre, and points inside the visible shape (ring).  With the seven-day window every mark is
// clicked at the centre only; on the old page (256 marks, heavy and slow) every n-th mark is taken so that 40 are clicked.
// Read-only for the repository.  One browser at a time; run wait-probe-free.py first.  The only page behaviour switched
// off: on the phone size the page scrolls to the detail panel after a pick, which would move the disc under the next
// click; that scroll is stubbed.  Second version, 2026-12-01 19:25: the first version was stopped after 54 minutes
// (nine round trips per point made the seven-day scenes take more than an hour); its four finished scenes are in
// accept/int/click-sweep-1.txt.
// usage: node real-click-sweep.mjs <before.html> <after.html> [scenes to skip, comma separated: before-today]
import {join} from 'node:path';
import {mkdirSync,rmSync,writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const LIBDIR='D:/trackeep/trackeep-product/trackeep-thoradar-wt/T1130-radar-acc';
const BUILD='D:/claude-tmp/T1130-I18N-BUILD';
const SCRATCH=join(BUILD,'acc-scratch','clicks');
const [BEFORE,AFTER,SKIP='']=process.argv.slice(2);
const PAGES={before:BEFORE,after:AFTER};
const NONE='__none__';
// [width, height, mobile, name, ring points with the mouse, ring points by touch (phone only), days, switch views first, group]
const SCENES=[
  [1440,900,false,'computer',8,0,1,false,'today'],[1024,768,false,'narrow computer',4,0,1,false,'today'],[390,844,true,'phone',4,4,1,false,'today'],
  [1440,900,false,'computer',0,0,7,false,'week'],[390,844,true,'phone',0,0,7,false,'week'],[1440,900,false,'computer after switching views',0,0,1,true,'trip']];
const WEEK_SAMPLE=40;
const skip=new Set(SKIP.split(',').filter(Boolean));
const SNAP='(()=>JSON.stringify({j:state.jcat,g:state.gsec,t:state.tiers instanceof Set?[...state.tiers].sort():state.tiers,n:state.journal,q:state.quick,d:state.days}))()';
const setDays=days=>'(() => {const e=document.querySelector("#window-range");e.value='+days+';e.dispatchEvent(new Event("input",{bubbles:true}));return 1})()';
const MEASURE=id=>`(()=>{const e=document.querySelector('#blips .blip[data-select="${id}"]');if(!e)return null;
  const b=e.getBoundingClientRect();if(b.width<=0||b.x<0||b.y<0||b.x+b.width>innerWidth+.5||b.y+b.height>innerHeight+.5)return {offscreen:true};
  return {x:b.x+b.width/2,y:b.y+b.height/2,w:b.width}})()`;
const READ='String(state.selected)+"\\u0001"+'+SNAP;
const FACTS=`(()=>{const win=windowPapers();const onDisc=new Set([...document.querySelectorAll('#blips .blip')].map(e=>String(e.dataset.select)));
  const hint=document.querySelector('#scope-overflow');
  return {days:state.days,date:SITE_DATA.briefing_date,window:win.length,disc:onDisc.size,notOnDisc:win.filter(p=>!onDisc.has(String(p.id))).length,
    hint:hint?(hint.hidden?'hidden':'shown: '+hint.textContent):'absent',dim:[...document.querySelectorAll('#blips .blip.dim')].length}})()`;
const INVIEW=`(()=>{const s=document.querySelector('#scope'),p=document.querySelector('.scope-panel');return {view:document.body.dataset.protoView,scopeWidth:+s.getBoundingClientRect().width.toFixed(1),panelDisplay:getComputedStyle(p).display,marks:document.querySelectorAll('#blips .blip').length}})()`;
const ring=(x,y,w,n)=>{const radius=Math.min(w/2-0.75,0.35*w),out=[];
  for(let i=0;i<n;i++){const a=2*Math.PI*i/n;out.push([x+Math.cos(a)*radius,y+Math.sin(a)*radius,a.toFixed(2)])}return out};
const lib=await import(pathToFileURL(join(LIBDIR,'tests','aicls','lib.mjs')).href);
const {startServer,connect,Tab,wire,launch,freePort,sleep}=lib;
async function clickAt(h,tab,x,y,touch){
  if(touch){
    await tab.eval(`state.selected=${JSON.stringify(NONE)};1`);
    await h.cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y,id:1,radiusX:1,radiusY:1,force:1}]},tab.sid);
    await sleep(30);
    await h.cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]},tab.sid);
  }else{
    await h.cdp.send('Input.dispatchMouseEvent',{type:'mouseMoved',x,y},tab.sid);
    await tab.eval(`state.selected=${JSON.stringify(NONE)};1`);
    await h.cdp.send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1},tab.sid);
    await h.cdp.send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1},tab.sid);
  }
  await sleep(12);
}
async function switchView(h,tab,view){await tab.eval(`document.querySelector('.proto-view-btn[data-proto-view="${view}"]').click();1`);await sleep(700)}
rmSync(SCRATCH,{recursive:true,force:true});mkdirSync(SCRATCH,{recursive:true});
const browser=await launch({chrome:'C:/Program Files/Google/Chrome/Application/chrome.exe',profile:join(SCRATCH,'profile'),port:await freePort(),label:'clicks'});
const rows=[];let failed=0;
const started=Date.now();
try{
  const h={cdp:null,tabs:new Map()};h.cdp=await connect(browser.ver.webSocketDebuggerUrl);wire(h);
  for(const [page,file] of Object.entries(PAGES)){
    if(skip.has(page))continue;
    const srv=await startServer({target:file});
    try{
      for(const [w,hh,mobile,name,nMouse,nTouch,days,trip,group] of SCENES){
        if(skip.has(page+'-'+group))continue;
        const t0=Date.now();
        const tab=new Tab(h,'x');
        try{
          await tab.open(srv.origin+'/index.html');
          await h.cdp.send('Emulation.setDeviceMetricsOverride',{width:w,height:hh,deviceScaleFactor:1,mobile},tab.sid);
          await tab.eval('localStorage.clear();sessionStorage.clear();1');await sleep(300);
          await tab.goto(srv.origin+'/index.html');
          for(let i=0;i<60;i++){const ok=await tab.eval(`document.querySelectorAll('#blips .blip').length>0&&document.body.dataset.protoReady==='true'`);if(ok)break;await sleep(250)}
          await sleep(800);
          if(days!==1){await tab.eval(setDays(days));await sleep(1800)}
          await tab.eval(`document.querySelector('.detail-panel').scrollIntoView=()=>{};document.querySelector('#scope').scrollIntoView({block:'center',behavior:'instant'});1`);
          await sleep(400);
          const facts=await tab.eval(FACTS),snap=await tab.eval(SNAP);
          if(trip){
            facts.views=[Object.assign({at:'before switching'},await tab.eval(INVIEW))];
            for(const view of ['reading','personal']){await switchView(h,tab,view);facts.views.push(await tab.eval(INVIEW))}
            await switchView(h,tab,'overview');await sleep(500);
            facts.views.push(Object.assign({at:'back in the overview'},await tab.eval(INVIEW)));
            console.log(`${page} | views in turn (disc width / panel display / marks in the page): `+facts.views.map(v=>`${v.at||v.view}: ${v.scopeWidth}px / ${v.panelDisplay} / ${v.marks}`).join(' | '));
            if(facts.views.at(-1).marks!==facts.views[0].marks)failed++;
          }
          let ids=await tab.eval(`[...document.querySelectorAll('#blips .blip')].map(e=>String(e.dataset.select))`);
          facts.marksOnDisc=ids.length;
          if(group==='week'&&page==='before'){const step=Math.ceil(ids.length/WEEK_SAMPLE);ids=ids.filter((_,i)=>i%step===0);facts.sampled=ids.length}
          for(const touch of [false,true]){
            if(touch&&!nTouch)continue;
            const res={own:0,other:[],none:[],offscreen:[],filter:[]};
            for(const id of ids){
              const c=await tab.eval(MEASURE(id));
              if(!c||c.offscreen){res.offscreen.push(id);continue}
              for(const [x,y,angle] of [[c.x,c.y,'centre'],...ring(c.x,c.y,c.w,touch?nTouch:nMouse)]){
                await clickAt(h,tab,x,y,touch);
                const raw=String(await tab.eval(READ)),cut=raw.lastIndexOf('\u0001'),got=raw.slice(0,cut),stateNow=raw.slice(cut+1);
                if(got===id)res.own++;
                else if(got===NONE)res.none.push(`${id} ${angle==='centre'?'centre':'ring '+angle+' rad'}`);
                else res.other.push(`${id} ${angle==='centre'?'centre':'ring '+angle+' rad'} -> ${got}`);
                if(stateNow!==snap){
                  res.filter.push(id);
                  await tab.eval(`(()=>{const f=${snap};state.jcat=f.j;state.gsec=f.g;state.tiers=new Set(f.t);state.journal=f.n;state.quick=f.q;state.days=f.d;render();return 1})()`);
                  await sleep(60);
                }
              }
            }
            const n=res.own+res.other.length+res.none.length;
            rows.push({page,name,mobile,touch,days,trip:!!trip,group,marksOnDisc:facts.marksOnDisc,clicked:ids.length,points:n,...res,facts,errors:tab.errors.length});
            console.log(`${page} | ${name} ${w}x${hh}${mobile?' (phone emulation)':''} | ${days===1?'today':'seven days'} | ${touch?'touch taps':'mouse clicks'} | marks on the disc ${facts.marksOnDisc}${facts.sampled?', clicked every n-th (40 marks)':''} | points ${n} | own ${res.own}, opened another paper ${res.other.length}, nothing selected ${res.none.length}${res.offscreen.length?', mark off the screen '+res.offscreen.length:''}${res.filter.length?', a filter was toggled '+res.filter.length+' times':''} | dim marks ${facts.dim} | window papers ${facts.window}, not on the disc ${facts.notOnDisc} | hint ${facts.hint} | page errors ${tab.errors.length} | ${((Date.now()-t0)/1000).toFixed(0)}s`);
            for(const bad of [...res.other,...res.none].slice(0,8))console.log('     '+bad);
            if(res.other.length||res.none.length||res.offscreen.length||res.filter.length||tab.errors.length)failed++;
          }
        }catch(e){failed++;console.log(`${page} ${name} ${days}d FAILED: ${e.message}`)}
        finally{await tab.close()}
      }
    }finally{await new Promise(r=>srv.server.close(r))}
  }
}catch(e){failed++;console.log('FAILED: '+(e&&e.stack||e))}
finally{
  writeFileSync(join(BUILD,'accept','int','click-sweep-2.json'),JSON.stringify(rows,null,1));
  const remaining=await browser.stop();
  let cleaned='temporary folder removed';
  try{rmSync(SCRATCH,{recursive:true,force:true})}catch(e){cleaned='temporary folder could not be removed: '+e.code;failed++}
  console.log(`cleanup | browser processes left: ${remaining?remaining:'none'} | ${cleaned} | ${((Date.now()-started)/60000).toFixed(1)} minutes`);
  console.log(`scenes with something to explain: ${failed} of ${rows.length}`);
  console.log('sweep exit='+(failed?1:0));
  process.exitCode=failed?1:0;
}
