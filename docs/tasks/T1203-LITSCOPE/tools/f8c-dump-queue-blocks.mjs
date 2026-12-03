// one-off diagnostic (2026-12-03): dump the exact strings F8a('queue') and F8c(blocks) compare, from both trees,
// so the remaining first-diff can be read directly instead of guessed. Same harness and seeds as tests/ux/ux_probe.mjs.
import {sleep,startServer,connect,wire,launch,freePort,P,Tab} from 'file:///D:/trackeep/trackeep-product/trackeep-thoradar-wt/T1203-litscope/tests/aicls/lib.mjs';
import {writeFileSync,mkdirSync} from 'node:fs';

const CAND='D:/claude-tmp/T1203-LITSCOPE/f8c-evidence/sample-b-broken.html';
const BASE='D:/claude-tmp/T1203-LITSCOPE/f8c-evidence/sample-a-swept.html';
const OUT='D:/claude-tmp/T1203-LITSCOPE/f8c-evidence';
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe';
const SEED_COLL={version:1,collections:[{id:'c_test1',name:'probe collection',journals:[{k:'ANN TRANSL MED',nlm:'101617978'},{k:'CHEST',nlm:'0231335'}]}],active:'c_test1'};
const SEED_SECT={version:2,schemes:[{id:'s_test1',name:'probe scheme',mode:'journal',sectors:[{id:'g_test1',name:'probe sector',folded:false,journals:[{k:'ANN TRANSL MED',nlm:'101617978'}],words:{include:[],exclude:[]}}],order:['g_test1']}],active:null};
const LS=(k,v)=>`localStorage.setItem(${JSON.stringify(k)},${JSON.stringify(JSON.stringify(v))})`;
const SEEDS=`${LS('thoradar.collections.v1',SEED_COLL)};${LS('thoradar.sectors.v2',SEED_SECT)};localStorage.setItem('thoradar.poolview.v1','{"v":1,"mix":false}')`;
const Q=`(()=>{const q=s=>{const el=document.querySelector(s);if(!el)return null;const c=el.cloneNode(true);c.querySelectorAll('#cls-progress,#deep-box,.deep-note,.deep-err,.ai-session,[data-i18n="ai.title"],#pool-mix-control,.proto-reading-more-item').forEach(n=>{const x=n.nextSibling;if(x&&x.nodeType===3&&!x.nodeValue.trim())x.remove();n.remove()});return c.innerHTML};return JSON.stringify({queue:q('#queue-list'),detail:q('#detail')})})()`;
const BLOCKS=`(()=>{const inner=document.querySelector('#detail .detail-inner');if(!inner)return null;const out={};for(const el of inner.children){let k=(el.className||el.tagName).toString().split(' ')[0],html=el.innerHTML;if(k==='meta-fold'){k='meta-grid';html=el.querySelector('.meta-grid').innerHTML}if(k==='detail-journal'){const jm=el.querySelector('.journal-meta');const clone=el.cloneNode(true);const j2=clone.querySelector('.journal-meta');j2.innerHTML=j2.innerHTML.replace(/\\s·\\sIF [^<]*$/,'');html=clone.innerHTML}
    if(k==='interpretation'){const clone=el.cloneNode(true);const db=clone.querySelector('#deep-box');if(db)db.remove();const pb=clone.querySelector('.interpretation-paused');if(pb){const body=pb.getAttribute('title')||[...pb.childNodes].filter(n=>n.nodeType===3).map(n=>n.nodeValue).join('').replace(/\\s+/g,' ').trim();const st=pb.querySelector('strong');pb.outerHTML='PAUSED['+(st?st.textContent:'')+'|'+body+']'}html=clone.innerHTML}
    out[k]=html}return JSON.stringify(Object.keys(out).sort().map(k=>k+'='+out[k]))})()`;

const srv=await startServer({target:CAND,baseline:BASE});
const port=await freePort();
const profile=OUT+'/profile';
const browser=await launch({chrome:CHROME,profile,port,label:'dump'});
const h={cdp:null,tabs:new Map(),origin:srv.origin};
h.cdp=await connect(browser.ver.webSocketDebuggerUrl);wire(h);
try{
  for(const [tag,p] of [['baseline','/baseline.html'],['swept','/index.html']]){
    const t=new Tab(h,'x');await t.open(`${h.origin}/index.html`);
    await h.cdp.send('Emulation.setDeviceMetricsOverride',{width:1440,height:714,deviceScaleFactor:1,mobile:false},t.sid);await sleep(350);
    await t.eval('localStorage.clear();sessionStorage.clear();1');await sleep(450);await t.eval(`localStorage.clear();sessionStorage.clear();${SEEDS}`);
    await t.goto(`${h.origin}${p}`);await sleep(450);
    const qOv=await t.eval(Q),blocksOv=await t.eval(BLOCKS);
    await t.eval(P.view('reading'));await sleep(450);
    const qRd=await t.eval(Q);
    const parse=s=>{try{return JSON.parse(String(s))}catch{return {queue:String(s),detail:''}}};
    const o=parse(qOv),r=parse(qRd);
    writeFileSync(`${OUT}/queue-${tag}-ov.txt`,String(o.queue));
    writeFileSync(`${OUT}/queue-${tag}-rd.txt`,String(r.queue));
    writeFileSync(`${OUT}/detail-${tag}-ov.txt`,String(o.detail));
    writeFileSync(`${OUT}/blocks-${tag}-ov.txt`,String(blocksOv));
    console.log(tag,'queueOv',String(o.queue).length,'queueRd',String(r.queue).length,'detailOv',String(o.detail).length,'blocksOv',String(blocksOv).length);
    await t.close();
  }
}finally{await browser.stop();await new Promise(r=>{if(srv.server.closeAllConnections)srv.server.closeAllConnections();srv.server.close(r)});console.log('closed')}
