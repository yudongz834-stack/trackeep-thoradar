// Orchestrator: at the ring samples that the first diagnostic found stolen by an SVG path, read the whole hit stack
// (elementsFromPoint), then retest with two one-line interventions to see which one returns the click to the mark:
//   (a) the sector layer set to pointer-events:none
//   (b) the marks lifted to the top (z-index 9999)
// That separates "the halo is missing there" from "the halo is there but something stacks above it".
// usage: node diag-ring2.mjs <index.html> [width height mobile]
import {join} from 'node:path';
import {mkdirSync,rmSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const LIBDIR='D:/trackeep/trackeep-product/trackeep-thoradar-wt/T1130-radar-acc';
const BUILD='D:/claude-tmp/T1130-I18N-BUILD';
const [PAGE,W='390',H='844',MOBILE='1']=process.argv.slice(2);
const SCRATCH=join(BUILD,'acc-scratch','diag-ring2');
const lib=await import(pathToFileURL(join(LIBDIR,'tests','aicls','lib.mjs')).href);
const {startServer,connect,Tab,wire,launch,freePort,sleep}=lib;
const FIND=`(()=>{const scope=document.querySelector('#scope'),sr=scope.getBoundingClientRect(),S=sr.width,cx=sr.left+S/2,cy=sr.top+S/2;
  const els=[...document.querySelectorAll('#blips .blip')].filter(e=>parseFloat(getComputedStyle(e).opacity)>0),spots=[];
  for(const e of els){
    const b=e.getBoundingClientRect(),mx=b.x+b.width/2,my=b.y+b.height/2,w=parseFloat(getComputedStyle(e).width),R=(w+10)/2;
    for(const q of [R-1.2,R-0.4,R-2.8])if(q>0){
      for(let a=0;a<24;a++){const t=a/24*2*Math.PI,x=mx+q*Math.cos(t),y=my+q*Math.sin(t),hit=document.elementFromPoint(x,y);
        if(hit!==e)spots.push({id:String(e.dataset.select),cls:e.className,x:+x.toFixed(2),y:+y.toFixed(2),ring:q.toFixed(2),ang:(t*180/Math.PI).toFixed(0)})}}
  }
  return {disc:S,spots}})()`;
const STACK=`pts=>JSON.stringify(pts.map(p=>{const stack=document.elementsFromPoint(p.x,p.y).map(e=>e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+'.'+String(e.className.baseVal!==undefined?e.className.baseVal:e.className).slice(0,40));
  return {id:p.id,ring:p.ring,ang:p.ang,stack}}))`;
rmSync(SCRATCH,{recursive:true,force:true});mkdirSync(SCRATCH,{recursive:true});
const srv=await startServer({target:PAGE});
const browser=await launch({chrome:'C:/Program Files/Google/Chrome/Application/chrome.exe',profile:join(SCRATCH,'profile'),port:await freePort(),label:'diag-ring2'});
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
    const found=await tab.eval(FIND);
    console.log(`disc ${found.disc}px | stolen samples: ${found.spots.length}`);
    const sample=found.spots.slice(0,6);
    const stacks=JSON.parse(await tab.eval(`(${STACK})(${JSON.stringify(sample)})`));
    for(const s of stacks)console.log(`  ${s.id} ring ${s.ring}px ${s.ang}° -> stack: ${s.stack.join(' > ')}`);
    // intervention (a): the sector layer stops taking clicks
    await tab.eval(`(()=>{const s=document.createElement('style');s.id='diag-a';s.textContent='#journal-sectors .journal-sector{pointer-events:none!important}';document.head.appendChild(s);return 1})()`);
    const afterA=JSON.parse(await tab.eval(`(${STACK})(${JSON.stringify(sample)})`));
    console.log('after (a) sector layer pointer-events:none:');
    for(const s of afterA)console.log(`  ${s.id} -> topmost ${s.stack[0]}`);
    await tab.eval(`document.querySelector('#diag-a').remove();1`);
    // intervention (b): the marks lifted above everything in the disc
    await tab.eval(`(()=>{const s=document.createElement('style');s.id='diag-b';s.textContent='#blips .blip{z-index:9999!important}';document.head.appendChild(s);return 1})()`);
    const afterB=JSON.parse(await tab.eval(`(${STACK})(${JSON.stringify(sample)})`));
    console.log('after (b) marks z-index 9999:');
    for(const s of afterB)console.log(`  ${s.id} -> topmost ${s.stack[0]}`);
    await tab.eval(`document.querySelector('#diag-b').remove();1`);
    // the marks' stacking context: what does the browser say about #blips and #journal-sectors?
    const layers=await tab.eval(`(()=>{const q=s=>{const e=document.querySelector(s),c=getComputedStyle(e);return s+': position '+c.position+', z-index '+c.zIndex+', isolation '+c.isolation+', opacity '+c.opacity+', transform '+c.transform+', filter '+c.filter+', contain '+c.contain};
      return [q('#blips'),q('#journal-sectors'),q('#scope'),q('.scope-stage')].join(' | ')})()`);
    console.log('layers: '+layers);
    console.log('diag2 exit=0');
  }finally{await tab.close()}
}finally{
  const remaining=await browser.stop();
  await new Promise(r=>srv.server.close(r));
  try{rmSync(SCRATCH,{recursive:true,force:true});console.log('cleanup | temporary folder removed')}catch(e){console.log('cleanup | '+e.code)}
  console.log(`cleanup | browser processes left: ${remaining?remaining:'none'}`);
}
