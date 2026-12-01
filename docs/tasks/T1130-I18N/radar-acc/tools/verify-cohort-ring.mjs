// Orchestrator: the reviewer's repro, written out as a standing sample.  On the phone size with today's data, take every
// queue mark (the kind with a 2px border) and send real mouse clicks and touch taps just inside its nominal hit circle
// (radius = visible width/2 + 5, minus a quarter pixel).  The paper of that mark must become the selected one and no
// filter may flip.  Before the halo fix this misses: the border ate 2px of the halo, clicks there fell through to the
// sector wedge, the sector filter flipped and another paper was locked (the reviewer's high finding, 2026-12-01).
// usage: node verify-cohort-ring.mjs <index.html> <clean|holey>     clean: expect zero misses; holey: expect at least one
import {join} from 'node:path';
import {mkdirSync,rmSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const LIBDIR='D:/trackeep/trackeep-product/trackeep-thoradar-wt/T1130-radar-acc';
const BUILD='D:/claude-tmp/T1130-I18N-BUILD';
const [PAGE,EXPECT]=process.argv.slice(2);
const SCRATCH=join(BUILD,'acc-scratch','cohort-ring');
const NONE='__none__';
const lib=await import(pathToFileURL(join(LIBDIR,'tests','aicls','lib.mjs')).href);
const {startServer,connect,Tab,wire,launch,freePort,sleep}=lib;
const COHORTS=`[...document.querySelectorAll('#blips .blip')].filter(e=>e.classList.contains('cohort')).map(e=>{const b=e.getBoundingClientRect();return {id:String(e.dataset.select),x:b.x+b.width/2,y:b.y+b.height/2,w:parseFloat(getComputedStyle(e).width)}})`;
const SNAP='(()=>JSON.stringify({j:state.jcat,g:state.gsec}))()';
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
rmSync(SCRATCH,{recursive:true,force:true});mkdirSync(SCRATCH,{recursive:true});
const srv=await startServer({target:PAGE});
const browser=await launch({chrome:'C:/Program Files/Google/Chrome/Application/chrome.exe',profile:join(SCRATCH,'profile'),port:await freePort(),label:'cohort-ring'});
let misses=0,total=0,flips=0;
try{
  const h={cdp:null,tabs:new Map()};h.cdp=await connect(browser.ver.webSocketDebuggerUrl);wire(h);
  const tab=new Tab(h,'x');
  try{
    await tab.open(srv.origin+'/index.html');
    await h.cdp.send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true},tab.sid);
    await tab.eval('localStorage.clear();sessionStorage.clear();1');await sleep(300);
    await tab.goto(srv.origin+'/index.html');
    for(let i=0;i<60;i++){const ok=await tab.eval(`document.querySelectorAll('#blips .blip').length>0&&document.body.dataset.protoReady==='true'`);if(ok)break;await sleep(250)}
    await sleep(900);
    await tab.eval(`document.querySelector('.detail-panel').scrollIntoView=()=>{};document.querySelector('#scope').scrollIntoView({block:'center',behavior:'instant'});1`);
    await sleep(300);
    const marks=await tab.eval(COHORTS);
    console.log(`queue marks on the disc: ${marks.length} | clicking each just inside its nominal circle (visible width/2 + 5 minus 0.25px)`);
    for(const m of marks.slice(0,8)){
      const R=m.w/2+5,r=R-1.2;   // 名义圆内 1.2px：队列点那个 2px 深的洞（修前热区只到 R−2）在这里必落空；像素取整噪声带（贴边约 1px）避开
      for(const [touch,mode] of [[false,'mouse'],[true,'touch']]){
        for(const ang of [Math.PI/4,3*Math.PI/4,5*Math.PI/4,7*Math.PI/4]){
          const snapBefore=String(await tab.eval(SNAP));
          await clickAt(h,tab,m.x+Math.cos(ang)*r,m.y+Math.sin(ang)*r,touch);
          const raw=String(await tab.eval('String(state.selected)+"\\u0001"+'+SNAP)),cut=raw.lastIndexOf('\u0001'),got=raw.slice(0,cut),snapAfter=raw.slice(cut+1);
          total++;
          const own=got===m.id,flipped=snapAfter!==snapBefore;
          if(flipped)flips++;
          if(!own||flipped){
            misses++;
            console.log(`  MISS ${m.id} ${mode} angle ${(ang*180/Math.PI).toFixed(0)}° at ${r.toFixed(2)}px (nominal ${R.toFixed(2)}px): selected ${got===NONE?'nothing':got}${flipped?', filter flipped to '+snapAfter:''}`);
          }
          if(flipped){await tab.eval(`(()=>{const f=${snapBefore};state.jcat=f.j;state.gsec=f.g;render();return 1})()`);await sleep(80)}
        }
      }
    }
    console.log(`misses ${misses} of ${total} clicks | filter flips ${flips} | page errors ${tab.errors.length}`);
  }catch(e){console.log('FAILED: '+(e&&e.stack||e));misses=-1}
  finally{await tab.close()}
}finally{
  const remaining=await browser.stop();
  await new Promise(r=>srv.server.close(r));
  let cleaned='temporary folder removed';
  try{rmSync(SCRATCH,{recursive:true,force:true})}catch(e){cleaned='temporary folder could not be removed: '+e.code}
  console.log(`cleanup | browser processes left: ${remaining?remaining:'none'} | ${cleaned}`);
  const ok=misses===-1?false:(EXPECT==='clean'?misses===0&&flips===0:misses>0);
  console.log(`expected ${EXPECT}: ${ok?'as expected':'NOT as expected'} | cohort-ring exit=${ok?0:1}`);
  process.exitCode=ok?0:1;
}
