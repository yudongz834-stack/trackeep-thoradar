// Orchestrator: who is stealing the ring samples?  For every clickable mark, take the just-inside-nominal ring points
// (R-1.2, R-0.4, and the older R-2.8) in 24 directions and report every sample whose hit target is not the mark itself:
// the mark's id, its distance from the disc centre, the sample's direction (towards the centre / sideways / outwards),
// and what the browser says is at that point.  Read-only; one browser; temporary folder removed at the end.
// usage: node diag-ring.mjs <index.html> [width height mobile]     default 390x844 phone
import {join} from 'node:path';
import {mkdirSync,rmSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const LIBDIR='D:/trackeep/trackeep-product/trackeep-thoradar-wt/T1130-radar-acc';
const BUILD='D:/claude-tmp/T1130-I18N-BUILD';
const [PAGE,W='390',H='844',MOBILE='1']=process.argv.slice(2);
const SCRATCH=join(BUILD,'acc-scratch','diag-ring');
const lib=await import(pathToFileURL(join(LIBDIR,'tests','aicls','lib.mjs')).href);
const {startServer,connect,Tab,wire,launch,freePort,sleep}=lib;
const LOOK=`(()=>{const scope=document.querySelector('#scope'),sr=scope.getBoundingClientRect(),S=sr.width,cx=sr.left+S/2,cy=sr.top+S/2;
  const els=[...document.querySelectorAll('#blips .blip')].filter(e=>parseFloat(getComputedStyle(e).opacity)>0),miss=[];
  for(const e of els){
    const b=e.getBoundingClientRect(),mx=b.x+b.width/2,my=b.y+b.height/2,w=parseFloat(getComputedStyle(e).width),R=(w+10)/2;
    const dx=mx-cx,dy=my-cy,d=Math.hypot(dx,dy),dirAng=Math.atan2(dy,dx);
    for(const q of [R-1.2,R-0.4,R-2.8])if(q>0){
      for(let a=0;a<24;a++){const t=a/24*2*Math.PI,hit=document.elementFromPoint(mx+q*Math.cos(t),my+q*Math.sin(t));
        if(hit!==e){const rel=((t-dirAng)*180/Math.PI+540)%360-180;   // direction of the sample relative to the mark's outward direction
          miss.push({id:String(e.dataset.select),cls:e.className,rPct:+(d/S*100).toFixed(1),ring:q.toFixed(2),rel:rel.toFixed(0),
            hit:hit?hit.tagName.toLowerCase()+(hit.id?'#'+hit.id:'')+' .'+String(hit.className).slice(0,50):'null'})}}}
  }
  return {disc:S,marks:els.length,miss}})()`;
rmSync(SCRATCH,{recursive:true,force:true});mkdirSync(SCRATCH,{recursive:true});
const srv=await startServer({target:PAGE});
const browser=await launch({chrome:'C:/Program Files/Google/Chrome/Application/chrome.exe',profile:join(SCRATCH,'profile'),port:await freePort(),label:'diag-ring'});
try{
  const h={cdp:null,tabs:new Map()};h.cdp=await connect(browser.ver.webSocketDebuggerUrl);wire(h);
  const tab=new Tab(h,'x');
  try{
    await tab.open(srv.origin+'/index.html');
    await h.cdp.send('Emulation.setDeviceMetricsOverride',{width:+W,height:+H,deviceScaleFactor:1,mobile:MOBILE==='1'},tab.sid);
    await tab.eval('localStorage.clear();sessionStorage.clear();1');await sleep(300);
    await tab.goto(srv.origin+'/index.html');
    for(let i=0;i<60;i++){const ok=await tab.eval(`document.querySelectorAll('#blips .blip').length>0&&document.body.dataset.protoReady==='true'`);if(ok)break;await sleep(250)}
    await sleep(900);
    await tab.eval(`document.querySelector('#scope').scrollIntoView({block:'center',behavior:'instant'});1`);await sleep(400);
    const r=await tab.eval(LOOK);
    console.log(`disc ${r.disc}px | marks ${r.marks} | samples that are not their own mark: ${r.miss.length}`);
    const byHit={};
    for(const m of r.miss){const k=m.hit.split(' ')[0]+' '+m.hit.split(' ').slice(1).join(' ');byHit[k]=(byHit[k]||0)+1}
    for(const [k,n] of Object.entries(byHit).sort((a,b)=>b[1]-a[1]))console.log(`  ${n}× hit ${k}`);
    for(const m of r.miss.slice(0,12))console.log(`  ${m.id} [${m.cls}] at ${m.rPct}% of disc | ring ${m.ring}px | ${m.rel}° from outward | hit ${m.hit}`);
    console.log('diag exit=0');
  }finally{await tab.close()}
}finally{
  const remaining=await browser.stop();
  await new Promise(r=>srv.server.close(r));
  try{rmSync(SCRATCH,{recursive:true,force:true});console.log('cleanup | temporary folder removed')}catch(e){console.log('cleanup | '+e.code)}
  console.log(`cleanup | browser processes left: ${remaining?remaining:'none'}`);
}
