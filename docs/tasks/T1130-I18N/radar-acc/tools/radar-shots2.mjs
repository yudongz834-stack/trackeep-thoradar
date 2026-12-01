// Orchestrator: take full-window pictures of the radar panel before (the page as it was at 7b2cf8e, the layout in use
// until now) and after (the candidate), with today's data and with the seven-day window, at three window sizes.  Full-window
// captures only: the page reports where the radar sits inside the window, and radar-crop2.py cuts the pictures out and
// builds the side-by-side page.  One browser at a time (run wait-probe-free.py first); a private temporary profile folder,
// removed at the end.  Nothing is drawn on the page; every number in the side-by-side page comes from the facts written here.
// usage: node radar-shots2.mjs <before.html> <after.html>
import {join} from 'node:path';
import {mkdirSync,rmSync,writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const LIBDIR='D:/trackeep/trackeep-product/trackeep-thoradar-wt/T1130-radar-acc';
const BUILD='D:/claude-tmp/T1130-I18N-BUILD';
const RAW=join(BUILD,'accept','int','radar-shots2-raw'),SCRATCH=join(BUILD,'acc-scratch','shots2');
const [BEFORE,AFTER]=process.argv.slice(2);
const PAGES={before:BEFORE,after:AFTER};
const DSF=3;
const SIZES=[[1440,900,false,'computer'],[1024,768,false,'narrow computer'],[390,844,true,'phone']];
const WINDOWS=[[1,'today'],[7,'seven days']];
const lib=await import(pathToFileURL(join(LIBDIR,'tests','aicls','lib.mjs')).href);
const {startServer,connect,Tab,wire,launch,freePort,sleep}=lib;
const GEOM=`(()=>{const q=s=>document.querySelector(s),r=e=>{const b=e.getBoundingClientRect();return {x:+b.x.toFixed(2),y:+b.y.toFixed(2),w:+b.width.toFixed(2),h:+b.height.toFixed(2)}};
  const panel=q('.scope-panel'),scope=q('#scope'),hint=q('#scope-overflow'),hr=hint&&!hint.hidden?hint.getBoundingClientRect():null;
  const es=[...document.querySelectorAll('#blips .blip')].filter(e=>e.getBoundingClientRect().width);
  const covered=[];for(const e of es){const b=e.getBoundingClientRect();if(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2)!==e)covered.push(String(e.dataset.select))}
  const win=windowPapers(),stage=scope.parentElement;
  let under=null;if(hr&&hr.width>0){const t=document.elementFromPoint(hr.x+hr.width/2,hr.y+hr.height/2);under=t?t.tagName.toLowerCase()+(t.id?'#'+t.id:'')+' .'+String(t.className).slice(0,30):null}
  return {vw:innerWidth,vh:innerHeight,sx:scrollX,sy:scrollY,lang:document.documentElement.lang,date:SITE_DATA.briefing_date,days:state.days,window:win.length,view:document.body.dataset.protoView,
    panel:panel?r(panel):null,scope:r(scope),stage:r(stage),dots:es.length,covered,listRows:document.querySelectorAll('#queue-list > li').length,
    hint:hint?{hidden:hint.hidden,text:(hint.textContent||'').replace(/\\s+/g,' ').trim(),rect:hr?{x:+hr.x.toFixed(2),y:+hr.y.toFixed(2),w:+hr.width.toFixed(2),h:+hr.height.toFixed(2)}:null,font:getComputedStyle(hint).fontSize,under}:null}})()`;
const setDays=days=>'(() => {const e=document.querySelector("#window-range");e.value='+days+';e.dispatchEvent(new Event("input",{bubbles:true}));return 1})()';
rmSync(RAW,{recursive:true,force:true});rmSync(SCRATCH,{recursive:true,force:true});
mkdirSync(RAW,{recursive:true});mkdirSync(SCRATCH,{recursive:true});
const browser=await launch({chrome:'C:/Program Files/Google/Chrome/Application/chrome.exe',profile:join(SCRATCH,'profile'),port:await freePort(),label:'radar-shots2'});
const servers=[];let failed=0;
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
try{
  const h={cdp:null,tabs:new Map()};h.cdp=await connect(browser.ver.webSocketDebuggerUrl);wire(h);
  for(const [page,file] of Object.entries(PAGES)){
    const srv=await startServer({target:file});servers.push(srv);
    for(const [days,window] of WINDOWS)for(const [w,hh,mobile,size] of SIZES){
      const tab=new Tab(h,'shot');
      try{
        await tab.open(srv.origin+'/index.html');
        await h.cdp.send('Emulation.setDeviceMetricsOverride',{width:w,height:hh,deviceScaleFactor:DSF,mobile},tab.sid);
        await tab.eval('localStorage.clear();sessionStorage.clear();1');await sleep(300);
        await tab.goto(srv.origin+'/index.html');
        for(let i=0;i<60;i++){const ok=await tab.eval(`document.querySelectorAll('#blips .blip').length>0&&document.body.dataset.protoReady==='true'`);if(ok)break;await sleep(250)}
        await sleep(1200);
        if(days!==1){await tab.eval(setDays(days));await sleep(2000)}
        await tab.eval(`document.querySelector('#scope').scrollIntoView({block:'center',behavior:'instant'});1`);await sleep(600);
        const a=await tab.eval(GEOM);
        const shot=await h.cdp.send('Page.captureScreenshot',{format:'png'},tab.sid);
        const b=await tab.eval(GEOM);
        const still=same([a.sx,a.sy,a.scope,a.panel],[b.sx,b.sy,b.scope,b.panel]);
        const s=a.scope;
        const inside=s.x>=0&&s.y>=0&&s.x+s.w<=a.vw+.5&&s.y+s.h<=a.vh+.5;
        const panelInside=!!a.panel&&a.panel.x>=0&&a.panel.y>=0&&a.panel.x+a.panel.w<=a.vw+.5&&a.panel.y+a.panel.h<=a.vh+.5;
        const name=`${page}-${size}-${window}`;
        writeFileSync(join(RAW,name+'.png'),Buffer.from(shot.data,'base64'));
        writeFileSync(join(RAW,name+'.json'),JSON.stringify({page,size,window,days,w,hh,mobile,dsf:DSF,still,inside,panelInside,geom:a,errors:tab.errors.length},null,1));
        console.log(`${page} | ${size} ${w}x${hh}${mobile?' (phone emulation)':''} | ${window} (${a.days} day${a.days>1?'s':''}) | data ${a.date} | papers in the window ${a.window}, dots on the disc ${a.dots}, centre covered by another element ${a.covered.length} | hint ${a.hint?(a.hint.hidden?'hidden':'shown "'+a.hint.text+'" '+a.hint.rect.w+'x'+a.hint.rect.h+'px, '+a.hint.font+', over: '+a.hint.under):'absent'} | disc ${s.w}x${s.h} at ${s.x},${s.y}; panel ${a.panel?Math.round(a.panel.w)+'x'+Math.round(a.panel.h)+' at '+Math.round(a.panel.x)+','+Math.round(a.panel.y):'-'} | disc inside window ${inside}, panel inside window ${panelInside}, unmoved during capture ${still} | page errors ${tab.errors.length}`);
        if(!still||!inside)failed++;
      }catch(e){failed++;console.log(`${page} ${size} ${window} FAILED: ${e.message}`)}
      finally{await tab.close()}
    }
  }
}catch(e){failed++;console.log('FAILED: '+(e&&e.stack||e))}
finally{
  const remaining=await browser.stop();
  await Promise.all(servers.map(s=>new Promise(r=>s.server.close(r))));
  let cleaned='temporary folder removed';
  try{rmSync(SCRATCH,{recursive:true,force:true})}catch(e){cleaned='temporary folder could not be removed: '+e.code;failed++}
  console.log(`cleanup | browser processes left: ${remaining?remaining:'none'} | ${cleaned}`);
  console.log('shots exit='+ (failed?1:0));
  process.exitCode=failed?1:0;
}
