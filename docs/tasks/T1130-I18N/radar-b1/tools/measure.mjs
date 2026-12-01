import { mkdtempSync, rmSync } from 'node:fs';
import { basename, join, resolve } from 'node:path';
import { connect, freePort, launch, startServer, Tab, wire } from '../../../../../tests/aicls/lib.mjs';

const [target, scratch, mode, subset] = process.argv.slice(2);
if (!target || !scratch || (mode && mode !== '--strict') || (subset && subset !== '--today-only')) {
  throw new Error('Usage: node measure.mjs <index.html> <scratch-dir> [--strict [--today-only]]');
}
const viewports = [[1440,900], [1024,768], [1440,714], [1440,660], [390,844], [320,740]];
const frames = 'new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))';
const print = (record, fields) => console.log(JSON.stringify({ record, ...fields }));
const handle = { tabs:new Map() };

function inspect() {
  const dial = document.querySelector('#scope');
  const bounds = dial.getBoundingClientRect();
  const midX = bounds.left + bounds.width / 2, midY = bounds.top + bounds.height / 2;
  const groups = [...document.querySelectorAll('#journal-sectors .journal-sector')];
  const wedge = 2 * Math.PI / groups.length;
  const scheme = activeScheme(), keys = scheme ? schemeKeyMap(scheme) : null;
  const assign = scheme ? p => sectorAssign(scheme, keys, p) : jcatOf;
  const inWindow = windowPapers(), byId = new Map(inWindow.map(p => [p.id,p]));
  const data = new Map(groups.map((element,index) => [element.dataset.jcat,{index,items:[],dots:[]} ]));
  for (const p of inWindow.filter(tierOk)) data.get(assign(p))?.items.push(p);
  const score = p => Number.isFinite(Number(p?.score_total)) ? Number(p.score_total) : -Infinity;
  const scale = matchMedia('(max-width:900px)').matches ? .75 : 1;
  const paperWidth = p => {
    const width = (5 + Math.round((Number.isFinite(score(p)) ? Math.max(0,Math.min(100,score(p))) : 0) / 100 * 4)) * scale;
    return p && designOf(p)==='cohort' ? Math.max(4,width) : width;
  };
  const round = n => Number.isFinite(n) ? Number(n.toFixed(5)) : null;
  const byButton = new Map([...document.querySelectorAll('#queue-list .queue-btn[data-select]')].map(el=>[el.dataset.select,el]));
  const queueRows = document.querySelectorAll('#queue-list .queue-btn[data-select]').length;
  const selectedList = new Set(filtered().map(p=>p.id));
  const blips = [...document.querySelectorAll('#blips .blip')];
  const dots = [], centerMisses = [], wrongSamples = [], sizes = new Set();
  let samples = 0, siblingSamples = 0, samplesOffscreen = 0, outside = 0, centerOutside = 0;
  let maxOuter = 0, beyond = 0, minClear = Infinity, overlapPairs = 0, pairsBelowTolerance = 0;
  let inverted = 0, widthMismatch = 0, insetMismatch = 0, unknown = 0;
  const thetaCos = Math.cos(wedge / 2), thetaSin = Math.sin(wedge / 2);
  for (const el of blips) {
    const rect = el.getBoundingClientRect();
    if (!rect.width) continue;
    const id = el.dataset.select, paper = byId.get(id);
    const group = data.get(paper && assign(paper));
    const x = (rect.left+rect.right)/2, y = (rect.top+rect.bottom)/2;
    const offsetX = x-midX, offsetY = y-midY;
    const width = parseFloat(getComputedStyle(el).width), halo = (width+10)/2;
    const radius = Math.hypot(offsetX,offsetY), dim = el.classList.contains('dim');
    const dot = {id,x,y,radius,halo,score:score(paper),group,dim,el, left:el.style.left,top:el.style.top};
    dots.push(dot);
    if (!group) unknown++;
    else {
      group.dots.push(dot);
      if (groups.length > 1) {
        const middle = -Math.PI/2 + (group.index+.5)*wedge;
        const u = offsetX*Math.cos(middle)+offsetY*Math.sin(middle);
        const v = -offsetX*Math.sin(middle)+offsetY*Math.cos(middle);
        const edge = u*thetaSin - Math.abs(v)*thetaCos;
        // The visible rectangle encloses the rotated square, triangle and circle.
        const support = Math.max(...[-1,1].flatMap(side=>[-1,1].map(direction=>{
          const normal = middle + side*(Math.PI/2-wedge/2);
          return rect.width/2*Math.abs(Math.cos(normal)) + rect.height/2*Math.abs(Math.sin(normal))
            + direction*v*thetaCos;
        })));
        if (edge < -.01) centerOutside++;
        if (u*thetaSin < support-.01) outside++;
      }
    }
    if (radius+halo > bounds.width*.44+.01) beyond++;
    maxOuter = Math.max(maxOuter,radius+halo);
    if (Math.abs(width-paperWidth(paper)) > .01) widthMismatch++;
    if (getComputedStyle(el,'::after').inset !== '-5px') insetMismatch++;
    sizes.add(width);
    const atCenter = document.elementFromPoint(x,y);
    const hit = atCenter?.closest('#blips .blip');
    if (!dim && hit !== el) centerMisses.push([id,hit?.dataset.select??null,atCenter?.id||atCenter?.localName||null]);
    for (const distance of [halo-.25,halo/2]) {
      for (let i=0;i<24;i++) {
        const angle = i*Math.PI/12, sx = x+distance*Math.cos(angle), sy = y+distance*Math.sin(angle);
        if (sx<0 || sx>=innerWidth || sy<0 || sy>=innerHeight) samplesOffscreen++;
        const other = document.elementFromPoint(sx,sy)?.closest('#blips .blip');
        samples++;
        if (other && other !== el) {
          siblingSamples++;
          if (wrongSamples.length < 8) wrongSamples.push([id,other.dataset.select,i,round(distance)]);
        }
      }
    }
  }
  let minPair = null;
  for (let i=0;i<dots.length;i++) for (let j=i+1;j<dots.length;j++) {
    const a = dots[i], b = dots[j];
    const clearance = Math.hypot(a.x-b.x,a.y-b.y)-a.halo-b.halo;
    if (clearance < minClear) { minClear = clearance; minPair = [a.id,b.id]; }
    if (clearance < 0) overlapPairs++;
    if (clearance < -.5) pairsBelowTolerance++;
    if (a.group===b.group && (a.score>b.score && a.radius>b.radius+.001 || b.score>a.score && b.radius>a.radius+.001)) inverted++;
  }
  let on = 0, off = 0, filteredOn = 0, filteredOff = 0;
  const omissions = [], badRank = [];
  const sectors = [...data].map(([cat,{items,dots}])=>{
    const size = Math.max(5*scale,...items.map(paperWidth));
    const spacing = items.length ? Math.max(...items.map(p=>paperWidth(p)+(designOf(p)==='cohort'?.125:2))) : size+2;
    const cap = typeof radarSlots==='function' ? radarSlots(bounds.width,groups.length,size,spacing).length : null;
    items.sort((a,b)=>score(b)-score(a)||a.id.localeCompare(b.id,'en'));
    const rendered = new Set(dots.map(p=>p.id));
    if (cap!==null && (dots.length!==Math.min(items.length,cap)||items.slice(0,cap).some(p=>!rendered.has(p.id)))) badRank.push(cat);
    const dropped = items.filter(p=>!rendered.has(p.id));
    on+=dots.length; off+=dropped.length;
    filteredOn+=dots.filter(p=>selectedList.has(p.id)).length;
    const visibleDrops = dropped.filter(p=>selectedList.has(p.id));
    filteredOff+=visibleDrops.length;
    omissions.push(...visibleDrops.map(p=>p.id));
    return [cat,cap,dots.length,dropped.length];
  });
  const cannotFocus = [];
  for (const id of omissions) {
    const btn = byButton.get(id);
    if (!btn || btn.disabled || btn.tabIndex<0) { cannotFocus.push(id); continue; }
    btn.focus({preventScroll:true});
    if (document.activeElement!==btn) cannotFocus.push(id);
  }
  if (omissions.length) document.activeElement.blur();
  const hint = document.querySelector('#scope-overflow');
  const hintVisible = Boolean(hint?.getClientRects().length);
  const queue = document.querySelector('.queue-panel'), dimensions = () => [dial.offsetWidth,dial.offsetHeight,queue.offsetWidth,queue.offsetHeight];
  const original = dimensions();
  if (hintVisible) hint.hidden = true;
  const hiddenDimensions = dimensions();
  if (hintVisible) hint.hidden = false;
  const overflow = document.documentElement.scrollWidth-innerWidth;
  const expectedCopy = !filteredOff ? '' : LANG==='zh' ? `盘上 ${filteredOn} 篇，列表另有 ${filteredOff} 篇。`
    : `${filteredOn} on radar, ${filteredOff} more in the list.`;
  return {
    observation:{ viewport:`${innerWidth}×${innerHeight}`, lang:LANG, date:ANCHOR, days:state.days,
      scope:bounds.width, eligible:on+off, on, off, sectors, unknown, widths:[...sizes].sort((a,b)=>a-b), widthMismatch, insetMismatch,
      minClear:round(minClear), minPair, overlapPairs, pairsBelowTolerance, samples, siblingSamples, samplesOffscreen, wrongSamples,
      centerMisses, outside, centerOutside, outerPercent:round(100*maxOuter/bounds.width), beyond, inverted, badRank,
      queue:{window:inWindow.length,rows:queueRows,missing:inWindow.filter(p=>!byButton.has(p.id)).map(p=>p.id),duplicates:queueRows-byButton.size,
        omissions:omissions.length,cannotFocus},
      hint:{visible:hintVisible,copy:hintVisible?hint.textContent:'',expectedCopy,overflow,original,hiddenDimensions},
    },
    coordinates:dots.map(({id,left,top})=>[id,`${left},${top}`]),
    omitted:omissions.length>1?[omissions[0],omissions.at(-1)]:omissions,
  };
}

function setScheme(count) {
  const groups = Array.from({length:count},(_,i)=>({id:`g_probe_${i}`,name:`Probe ${i+1}`,folded:false,
    journals:[],words:{include:[],exclude:[]}}));
  const known = [...new Set(windowPapers().map(paperJournalKey))].sort().filter(k=>resolveEntryKey({k}));
  known.forEach((k,i)=>groups[i%count].journals.push({k}));
  schemesStore.schemes = [{id:'probe-scheme',name:'Probe',mode:'journal',sectors:groups,order:groups.map(g=>g.id)}];
  schemesStore.active = 'probe-scheme';
  state.gsec = null;
  state.gsecFolded = new Set([UNGROUPED_ID]);
  render();
  return known.length;
}

const faults = [];
async function viewport(tab,[width,height]) {
  const mobile = width<=900;
  await handle.cdp.send('Emulation.setDeviceMetricsOverride',{width,height,mobile,deviceScaleFactor:1},tab.sid);
  await handle.cdp.send('Emulation.setTouchEmulationEnabled',{enabled:mobile},tab.sid);
  await tab.eval(frames);
}
async function days(tab,value) {
  await tab.eval(`(async()=>{const e=document.querySelector('#window-range');e.value=${value};e.dispatchEvent(new Event('input',{bubbles:true}));await rollingPromise;return state.days})()`);
}
async function sample(tab,label,prior=null) {
  await tab.waitFor(`(async()=>{
    const scope=document.querySelector('#scope'),small=matchMedia('(max-width:900px)').matches;
    if(small)window.scrollTo({top:0,behavior:'instant'});
    else scope.scrollIntoView({block:'center',behavior:'instant'});
    await ${frames};
    const rect=scope.getBoundingClientRect(),header=small?document.querySelector('.topbar').getBoundingClientRect().bottom:0;
    return rect.top+rect.height*.06>=header && rect.bottom-rect.height*.06<=innerHeight;
  })()`,3000,'radar unobscured by sticky header while sampling');
  const measured = await tab.eval(`(${inspect.toString()})()`);
  const row = measured.observation;
  const old = new Map(prior?.coordinates);
  const common = measured.coordinates.filter(([id])=>old.has(id));
  const resize = prior ? {common:common.length,moved:common.filter(([id,xy])=>xy!==old.get(id)).length} : undefined;
  print(label,{ ...row, resize, errors:tab.errors });
  const bad = [];
  if (row.pairsBelowTolerance || row.siblingSamples || row.samplesOffscreen || row.centerMisses.length) bad.push('S1');
  if (row.outside || row.beyond || row.unknown) bad.push('S2');
  if (label==='today' && row.date==='2026-12-01' && row.on!==55) bad.push('S3');
  if (row.inverted) bad.push('S4');
  if (row.badRank.length || row.queue.missing.length || row.queue.duplicates || row.queue.cannotFocus.length) bad.push('S5');
  if (row.hint.copy!==row.hint.expectedCopy || row.hint.overflow>.5 || String(row.hint.original)!==String(row.hint.hiddenDimensions)) bad.push('S6');
  if (prior && prior.observation.scope!==row.scope && resize.common && !resize.moved) bad.push('S7');
  if (tab.errors.length) bad.push('S12');
  if (row.widthMismatch || row.insetMismatch) bad.push('I5');
  if (bad.length) faults.push({label,viewport:row.viewport,lang:row.lang,bad});
  return measured;
}
async function queueActions(tab,scene,ids) {
  if (!ids.length) return;
  const queueButton = id => `document.querySelector('#queue-list [data-select="'+CSS.escape(${JSON.stringify(id)})+'"]')`;
  const click = await tab.eval(`${queueButton(ids[0])}.click();state.selected`);
  const last = ids.at(-1);
  if (click===last) await tab.eval(`Array.from(document.querySelectorAll('#queue-list .queue-btn')).find(b=>b.dataset.select!==${JSON.stringify(last)}).click();true`);
  const focus = await tab.eval(`${queueButton(last)}.focus({preventScroll:true});document.activeElement.dataset.select`);
  const key = {key:'Enter',code:'Enter',windowsVirtualKeyCode:13,nativeVirtualKeyCode:13};
  await handle.cdp.send('Input.dispatchKeyEvent',{type:'keyDown',text:'\r',...key},tab.sid);
  await handle.cdp.send('Input.dispatchKeyEvent',{type:'keyUp',...key},tab.sid);
  const enter = await tab.eval('state.selected');
  print('queue-actions',{ scene, viewport:await tab.eval('`${innerWidth}×${innerHeight}`'), wanted:ids, click, focus, enter });
  if (click!==ids[0] || focus!==last || enter!==last) faults.push({label:scene,bad:['S5 queue actions']});
}
async function pointAction(tab,touch) {
  const found = await tab.eval(`(()=>{const dot=document.querySelector('#blips [data-select="pmid_43110408"]');
    if(!dot)return null;const r=dot.getBoundingClientRect();return {id:dot.dataset.select,x:r.x+r.width/2,y:r.y+r.height/2,prior:state.selected};})()`);
  if (!found) return;
  const {id,x,y,prior} = found;
  if (touch) {
    await handle.cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y,radiusX:1,radiusY:1}]},tab.sid);
    await handle.cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]},tab.sid);
  } else {
    for (const type of ['mousePressed','mouseReleased']) await handle.cdp.send('Input.dispatchMouseEvent',{type,x,y,button:'left',clickCount:1},tab.sid);
  }
  await tab.eval(frames);
  const selected = await tab.eval('state.selected');
  print('point-action',{touch,wanted:id,prior,selected});
  if (selected!==id) faults.push({label:'point-action',bad:['I7 point action']});
}

const profile = mkdtempSync(join(resolve(scratch),'radar-probe-'));
const server = await startServer({target:resolve(target)});
let browser;
try {
  browser = await launch({chrome:'C:/Program Files/Google/Chrome/Application/chrome.exe',profile,port:await freePort(),label:'radar-b3'});
  handle.cdp = await connect(browser.ver.webSocketDebuggerUrl);
  wire(handle);
  print('input',{target:basename(target),browser:browser.ver.Browser,viewports});
  const url = `${server.origin}/index.html?sw=0`;
  for (const size of viewports) {
    const tab = new Tab(handle,'radar');
    tab.preScript = 'localStorage.clear();sessionStorage.clear();';
    await tab.open(url);
    try {
      await viewport(tab,size);
      await sample(tab,'today');
      if (size[0]===1024 || size[0]===390) await pointAction(tab,size[0]===390);
      await tab.eval("document.querySelector('#lang-btn').click();true");
      await sample(tab,'today-en');
      if (subset==='--today-only') continue;
      await tab.eval("document.querySelector('#lang-btn').click();true");
      await days(tab,7);
      const week = await sample(tab,'week');
      await queueActions(tab,'week',week.omitted);
      if (size[0]===390) {
        await tab.eval("document.querySelector('#lang-btn').click();true");
        await sample(tab,'week-en');
        await tab.eval("document.querySelector('#lang-btn').click();true");
      }
      for (const count of [16,1]) {
        await tab.eval(`(${setScheme.toString()})(${count})`);
        const custom = await sample(tab,`custom-${count}`);
        if (custom.observation.sectors.length!==count) faults.push({label:`custom-${count}`,bad:['S5 sector count']});
        await queueActions(tab,`custom-${count}`,custom.omitted);
      }
      if (size[0]===390) {
        await tab.eval('schemesStore.active=null;state.gsec=null;render();true');
        await days(tab,1);
        await sample(tab,'return-to-today');
      }
    } finally {
      await tab.close();
    }
  }
  const tab = new Tab(handle,'same-tab');
  tab.preScript = 'localStorage.clear();sessionStorage.clear();';
  await tab.open(url);
  try {
    let prior = null;
    for (const size of [...viewports,...viewports.slice(0,-1).reverse()]) {
      await viewport(tab,size);
      prior = await sample(tab,'resize',prior);
    }
    await tab.eval("document.querySelector('#scope').style.maxWidth='345px';true");
    prior = await sample(tab,'observer-only',prior);
    await tab.eval("document.querySelector('#scope').style.maxWidth='';true");
    await sample(tab,'observer-restored',prior);
  } finally {
    await tab.close();
  }
  print('summary',{faults,loopbackAICalls:server.ai.log.length});
  if (mode==='--strict' && (faults.length || server.ai.log.length)) process.exitCode=1;
} finally {
  handle.cdp?.close();
  if (browser && await browser.stop()) process.exitCode=2;
  await new Promise(done=>server.server.close(done));
  rmSync(profile,{recursive:true,force:true,maxRetries:3});
}
await new Promise(done=>process.stdout.write('',done));
process.exit(process.exitCode??0);
