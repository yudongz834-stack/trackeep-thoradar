// T1130-I18N（D37，PI 2026-12-01 16:44:12「行」）：雷达图摆点的验收检查。由 ux_probe.mjs 的 F12 调用，发布前跟其余各节一起跑。
// 判据全部在页面上直接量，不信页面自报的数：
//   I1 任意两个点的可点圆不重叠——可点圆＝以点心为圆心、直径＝样式宽度＋10 像素的圆（透明热区四周各外扩 5 像素）。
//      除算距离外还直接取样：紧贴可见图形外侧一圈、以及离名义圆边 2.8 像素以内的一圈，落点必须是这个点自己；
//      名义圆外 3 像素的一圈，落点必须不再是它（热区没有被放大）。
//      落点检查只对能点的点做：开着筛选时被筛掉的文献是淡显点，样式本来就点不到；它们只参加距离、扇形、盘这几项。
//      为什么留 2.8 像素：浏览器对这种热区的实际命中范围比样式写的圆略大——2026-12-01 实测（三种窗口、五种宽度、四个亚像素位置、
//      72 个方向）：圆点最大超出 1.4 像素，旋转 45° 的方点最大超出 2.35 像素，带边框的队列点反而小 0.6–2.1 像素。
//      两个名义圆相切时，最外这 2 像素多的透明部分会重叠，谁在上面谁得到点击；可见的点本身离名义圆边至少 3.1 像素，不受影响。
//      另一条（2026-12-01 复核查出、已修）：队列点带 2px 边框，伪元素热区从内框起算，名义圆内曾有一圈 2px 空洞——点到空洞会穿透到扇区、
//      把筛选打开并跳到别的文章。页面已把热区补回（.blip.proto-blip.cohort::after{inset:-7px}）；这里在名义圆内再取两圈（R−1.2、R−0.4）守着。
//   I2 可见点不出自己的扇形，也不出盘；可点圆外缘不超过盘宽的 44%（扇区标题在 45.5%）。
//   I3 先算后摆：上图的是本扇区按分数从高到低排在前面的那些；没上图的在左边列表里有一行、是一枚按钮（键盘到得了）。
//      开着筛选时列表里的文献优先（列表里的多过位置数时取分数高的），余下的位置给其余文献里分数高的（淡显）；放上去的仍只按分数定半径。
//   I4 同一扇区内分数高的点不比分数低的点离圆心更远（副标题「距心＝相对评分」）。
// 另查：容量下限（官方 8 个扇区、一个扇区 18 篇：四种大窗口全部上图，矮屏与小手机每扇区至少 14 个）、盘宽变化后重摆（含切到阅读视图、个性化视图再切回来：盘宽 0↔有，回来后点都在）、
//       放不下时的提示（两种语言）、检测器自检（五处改坏各要被检出，证明这一节不是哑的）。随机数据用固定种子，每回跑出来一样。

const HALO=5;             // 透明热区四周各外扩的像素（index.html：.blip.proto-blip::after{inset:-5px}）
const EDGE_MAX=44;        // 可点圆外缘的上限（盘宽的百分比）
const TOL_PX=0.25;        // 距离容差（像素）：坐标按百分比保留两位小数带来的误差远小于它
const TOL_DEG=0.3;        // 角度容差（度）
const TOL_PCT=0.06;       // 半径容差（盘宽的百分比）
const FUZZ=2.8;           // 离名义圆边这么远以内，落点必须仍是这个点自己（见文件头的实测）
const OUTER=3.0;          // 离名义圆边这么远以外，落点必须不再是这个点
const CAPACITY_FLOOR=18;  // 官方 8 个扇区时每个扇区至少放得下的点数（2026-12-01 最大的扇区 18 篇、最大的点 8 像素，PI 已被告知各档窗口都放得下）
const SMALL_FLOOR=14;     // 矮屏（1440×660，盘 331.5px）与小手机（320×740，盘 300px）上每扇区的下限：盘小、最大的点又宽时放不下 18 个，其余进列表
const HINT='#scope-overflow';   // 「放不下」提示的元素：没有放不下的文献时不显示
const SIZES=[[1440,900,false,'桌面'],[1024,768,false,'窄桌面'],[390,844,true,'手机'],[1440,714,false,'验收档'],[1440,660,false,'矮屏'],[320,740,true,'小手机']];
const BAD=['centreNotOwn','overlapPairs','ringOther','ringNotOwn','haloBigger','outside','beyondEdge','outsideDisc','monoBad','topkBad','listMissing','overflowNoButton','listedMissed','hintCount','fixtureShape'];

// ---------- 页面侧：量一遍（一段在页面里跑的函数；参数随调用传入） ----------
function measurePage(opt){
  const HALO=opt.halo,TOL_PX=opt.tolPx,TOL_DEG=opt.tolDeg,EDGE_MAX=opt.edgeMax,TOL_PCT=opt.tolPct,FUZZ=opt.fuzz,OUTER=opt.outer,angles=opt.angles;
  const scope=document.querySelector('#scope');scope.scrollIntoView({block:'center'});
  const sr=scope.getBoundingClientRect(),S=sr.width,cx=sr.left+S/2,cy=sr.top+S/2;
  const sectors=[...document.querySelectorAll('#journal-sectors .journal-sector')],width=360/Math.max(sectors.length,1);
  const scheme=activeScheme(),keyMap=scheme?schemeKeyMap(scheme):null,assign=scheme?p=>sectorAssign(scheme,keyMap,p):jcatOf;
  const groups=new Map(sectors.map((svg,i)=>[svg.dataset.jcat,{i,cat:svg.dataset.jcat,marks:[]}]));
  const win=windowPapers(),members=win.filter(p=>tierOk(p)&&groups.has(assign(p))),byId=new Map(win.map(p=>[String(p.id),p]));
  const els=[...document.querySelectorAll('#blips .blip')].filter(e=>parseFloat(getComputedStyle(e).opacity)>0);
  const onDisc=new Set(els.map(e=>String(e.dataset.select)));
  const out={scopePx:+S.toFixed(1),sectors:sectors.length,marks:els.length,members:members.length,window:win.length,ex:{},perSector:[],
    centreNotOwn:0,overlapPairs:0,minSlack:null,ringOther:0,ringNotOwn:0,haloBigger:0,outside:0,beyondEdge:0,outsideDisc:0,monoBad:0,topkBad:0,
    listMissing:0,overflow:0,overflowNoButton:0,listed:0,listedOnDisc:0,dim:0,listedMissed:0,queueRows:0,hintCount:0};
  const note=(k,v)=>{if(!out.ex[k])out.ex[k]=[];if(out.ex[k].length<3)out.ex[k].push(v)};
  const marks=[];
  for(const e of els){
    const id=String(e.dataset.select),p=byId.get(id),r=e.getBoundingClientRect(),w=parseFloat(getComputedStyle(e).width),R=(w+2*HALO)/2;
    const mx=r.x+r.width/2,my=r.y+r.height/2,dx=mx-cx,dy=my-cy,d=Math.hypot(dx,dy)||1e-6;
    const g=p?groups.get(String(assign(p))):null,sec=g?g.i:-1,deg=Math.atan2(dy,dx)*180/Math.PI;
    const off=sec>=0?((deg-(-90+(sec+.5)*width)+540)%360)-180:0;
    const square=e.classList.contains('rct')||e.classList.contains('proto-kind-ai');
    const rho=square?w*Math.SQRT1_2:w/2;   // 可见图形离点心最远处：旋转 45° 的方点取半条对角线
    const m={e,id,sec,mx,my,w,R,rPct:d/S*100};
    marks.push(m);if(g)g.marks.push(m);
    if(d+rho>S/2+0.5){out.outsideDisc++;note('outsideDisc',id)}
    if(m.rPct+R/S*100>EDGE_MAX+0.05){out.beyondEdge++;note('beyondEdge',id+'@'+m.rPct.toFixed(1)+'%')}   // 容差 0.05 个百分点（盘宽 300 像素时 0.15 像素）——比要抓的回归还大的容差会放过回归（2026-12-01 复核查出：0.3 的容差放过 .44→.443 的改动）
    if(sectors.length>1&&Math.abs(off)+Math.asin(Math.min(1,rho/d))*180/Math.PI>width/2+TOL_DEG){out.outside++;note('outside',id+' off='+off.toFixed(1)+'°')}
    // 落点检查只对能点的点做：被筛掉的文献是淡显点，样式本来就是点不到的（.blip.dim{pointer-events:none}），它们只参加距离、扇形、盘这几项
    if(e.classList.contains('dim'))continue;
    if(document.elementFromPoint(mx,my)!==e){out.centreNotOwn++;note('centreNotOwn',id)}
    const inner=w/2+0.4;                 // 紧贴可见图形内侧的一圈（圆点与旋转方点都盖得住）
    // 名义圆内再取一圈（R−1.5）：2026-12-01 复核查出，队列点的热区被 2px 边框吃掉一圈，空洞正落在「近边界」这一段——固定方向若跳过这段就漏。
    // 不取 R−0.4 以内的圈：实测命中边界在像素格上摇摆约 1 像素（旋转方点更明显），太贴边的圈会红在噪声带上；队列点那个 2px 深的洞由 R−1.5 抓。
    const rings=[...new Set([inner,R-1.5,R-FUZZ].filter(q=>q>inner+0.2))];
    for(let a=0;a<angles;a++){const t=a/angles*2*Math.PI,ct=Math.cos(t),st=Math.sin(t);
      for(const q of rings){const hit=document.elementFromPoint(mx+q*ct,my+q*st);if(hit!==e){out.ringNotOwn++;if(hit&&hit.classList&&hit.classList.contains('blip')){out.ringOther++;note('ringOther',id)}else note('ringNotOwn',id+'@'+q.toFixed(1))}}
      if(document.elementFromPoint(mx+(R+OUTER)*ct,my+(R+OUTER)*st)===e){out.haloBigger++;note('haloBigger',id)}}
  }
  for(let i=0;i<marks.length;i++)for(let j=i+1;j<marks.length;j++){const a=marks[i],b=marks[j],s=Math.hypot(a.mx-b.mx,a.my-b.my)-(a.w+b.w)/2-2*HALO;
    if(out.minSlack===null||s<out.minSlack)out.minSlack=+s.toFixed(2);
    if(s<-TOL_PX){out.overlapPairs++;note('overlapPairs',a.id+'×'+b.id+' '+s.toFixed(2)+'px')}}
  const score=x=>Number(x.s)||0;
  const inListPapers=filtered(),listed=new Set(inListPapers.filter(p=>tierOk(p)&&groups.has(assign(p))).map(p=>String(p.id)));   // 当前列表里、在上盘扇区里的文献（与页面传给雷达的 list 同一个算式）
  // 列表行数按页面上真实的行数（#queue-list 里带选择柄的元素，按文献编号去重）：筛选结果数不等于行数——列表还能混排池外缓存（2026-12-02 交叉审核席查出）
  out.queueRows=new Set([...document.querySelectorAll('#queue-list [data-select]')].map(e=>String(e.dataset.select))).size;
  const shapes={rct:0,ai:0,review:0,cohort:0,pending:0};
  for(const e of els){for(const k of Object.keys(shapes))if(e.classList.contains('proto-kind-'+k)){shapes[k]++;break}}
  out.shapes=shapes;   // 场景自证：合成文献的研究类型必须真映射到形状（2026-12-02 交叉审核席查出英文全称被全认成默认圆点）
  out.listed=listed.size;out.dim=els.filter(e=>e.classList.contains('dim')).length;
  for(const g of groups.values()){
    const ms=members.filter(p=>assign(p)===g.cat).map(p=>({id:String(p.id),s:p.score_total}))
      .sort((a,b)=>score(b)-score(a)||(a.id<b.id?-1:a.id>b.id?1:0));
    const rank=new Map(ms.map((m,i)=>[m.id,i]));
    g.marks.sort((a,b)=>(rank.get(a.id)??1e9)-(rank.get(b.id)??1e9));
    for(let i=1;i<g.marks.length;i++)if(g.marks[i-1].rPct>g.marks[i].rPct+TOL_PCT){out.monoBad++;note('monoBad',g.cat+': '+g.marks[i-1].id+' 比 '+g.marks[i].id+' 分高却更远')}
    // 该上图的是：列表里的文献（列表里的多过位置数时取分数高的）＋余下的位置给其余文献里分数高的
    const k=g.marks.length,wanted=ms.filter(m=>listed.has(m.id)),rest=ms.filter(m=>!listed.has(m.id));
    const expect=new Set([...wanted.slice(0,k),...rest.slice(0,Math.max(0,k-wanted.length))].map(m=>m.id));
    if(g.marks.some(m=>!expect.has(m.id))){out.topkBad++;note('topkBad',g.cat)}
    const onList=g.marks.filter(m=>listed.has(m.id)).length,dimHere=g.marks.filter(m=>m.e.classList.contains('dim')).length;
    out.listedOnDisc+=onList;
    if(onList<wanted.length&&dimHere>0){out.listedMissed++;note('listedMissed',g.cat+': 列表里 '+wanted.length+' 篇、上图 '+onList+' 篇，淡显点 '+dimHere+' 个')}   // 列表里的文献没上图，位置却被淡显点占着
    out.perSector.push({cat:g.cat,members:ms.length,marks:g.marks.length,listed:wanted.length});
  }
  const rows=new Map();
  for(const el of document.querySelectorAll('[data-select]')){if(el.closest('#blips'))continue;const k=String(el.dataset.select);if(!rows.has(k))rows.set(k,[]);rows.get(k).push(el)}
  const inList=new Set(inListPapers.map(p=>String(p.id)));   // 当前列表里的全部文献（含不上盘的扇区）；开着筛选时被筛掉的文献本来就不在列表里
  for(const p of win){if(inList.has(String(p.id))&&!rows.has(String(p.id))){out.listMissing++;note('listMissing',String(p.id))}}
  for(const p of members){const id=String(p.id);   // 该上盘（在列表里、在盘上的扇区里）却没有分到位置的＝放不下；被筛掉的文献本来就不在列表里，不算
    if(onDisc.has(id)||!listed.has(id))continue;
    out.overflow++;
    if(!(rows.get(id)||[]).some(el=>el.matches('button,a,[tabindex]')&&el.getBoundingClientRect().width>0)){out.overflowNoButton++;note('overflowNoButton',id)}}
  const hint=opt.hint?document.querySelector(opt.hint):null,hr=hint?hint.getBoundingClientRect():null;
  out.hint={present:!!hint,visible:Boolean(hint&&hr.width>0&&hr.height>0&&!hint.hidden&&getComputedStyle(hint).visibility!=='hidden'&&getComputedStyle(hint).display!=='none'),
    text:hint?(hint.textContent||'').replace(/\s+/g,' ').trim().slice(0,140):null};
  // 提示里的两个数必须与列表对账：「盘上」＝列表里已上图的篇数，「列表另有」＝列表总行数减它（2026-12-01 复核查出：只数可上盘的会比列表行数少）
  if(out.hint.visible){const nums=(out.hint.text.match(/\d+/g)||[]).map(Number),want=[out.listedOnDisc,Math.max(0,out.queueRows-out.listedOnDisc)];
    if(nums.length!==2||nums[0]!==want[0]||nums[1]!==want[1]){out.hintCount++;note('hintCount','提示「'+out.hint.text+'」应写 '+want[0]+' 与 '+want[1]+'（列表 '+out.queueRows+' 行，整句恰好这两个数）')}}   // 整句恰好两个数：多一个尾随数字也算不符（2026-12-02 交叉审核席的验算样本）
  out.lang=String(document.documentElement.lang||'');
  return out;
}

// ---------- 页面侧：摆场景（三段在页面里跑的函数） ----------
function setPapersPage(spec){   // 把页面里的文献整体换成合成的：字段照抄一篇真文献，只改编号、分类、期刊、分数、研究类型
  const KINDS={rct:'随机对照试验 Randomized controlled trial',cohort:'队列研究 Cohort study',review:'系统综述 Systematic review',ai:'机器学习 Machine learning',pending:'Editorial'};   // 页面按中文关键词认研究类型（protoStudyKind）：写英文全称会被全认成默认圆点——2026-12-02 交叉审核席查出，合成场景里方点与三角一直没被真测过
  if(!window.__probeBase){const w=windowPapers();window.__probeBase=w[0]||PAPERS[0]}
  const base=window.__probeBase;
  PAPERS=spec.map((o,i)=>Object.assign({},base,{id:'synth_'+String(i).padStart(5,'0'),pmid:String(99000000+i),title_en:'Synthetic paper '+i,title_zh:'',abstract_en:'',abstract_zh:'',
    score_total:o.s,score_source:'llm',tier:'A',jcat:o.c||'',journal_abbr:o.j||base.journal_abbr,journal_full:o.j||base.journal_full,study_type:KINDS[o.t]||KINDS.pending,
    jsub:[],nct_id:'',briefing_date:SITE_DATA.briefing_date,pub_date:SITE_DATA.briefing_date,status:{kind:'ok'},pool_ext:false,ai_note:'',authors_conclusion:''}));
  state.selected=PAPERS[0]?PAPERS[0].id:null;state.days=1;state.quick='all';state.query='';state.jcat=null;state.gsec=null;state.journal=null;state.tiers=new Set(TIERS);
  render();return PAPERS.length;
}
function officialPage(){schemesStore.active=null;state.gsec=null;state.gsecFolded=new Set();state.jcatFolded=new Set(JCAT_FOLDABLE);render();return document.querySelectorAll('#journal-sectors .journal-sector').length}
function schemePage(n){   // 自定义方案：n 个扇区，各挂一本官方名册里的期刊（合成文献按期刊归扇区）
  const keys=Object.keys(JOURNAL_IDS);if(keys.length<n)throw new Error('官方名册里的期刊只有 '+keys.length+' 本，不够 '+n+' 个扇区');
  const use=keys.slice(0,n),sectors=use.map((k,i)=>({id:'probe_'+i,name:'Probe '+i,folded:false,journals:[{k,nlm:String(JOURNAL_IDS[k])}],words:{include:[],exclude:[]}}));
  schemesStore.schemes=[{id:'probe',name:'Probe',mode:'journal',sectors,order:sectors.map(s=>s.id)}];schemesStore.active='probe';
  state.gsec=null;state.gsecFolded=new Set();state.jcat=null;render();return document.querySelectorAll('#journal-sectors .journal-sector').length;
}

// ---------- 探针侧 ----------
const rnd=seed=>{let a=seed>>>0;return()=>{a=(a+0x6D2B79F5)>>>0;let t=a;t=Math.imul(t^(t>>>15),t|1);t^=t+Math.imul(t^(t>>>7),t|61);return((t^(t>>>14))>>>0)/4294967296}};
const call0=(fn,arg)=>'('+fn.toString()+')('+(arg===undefined?'':JSON.stringify(arg))+')';
const badOf=m=>BAD.filter(k=>m[k]>0).map(k=>k+'='+m[k]);
const sameBad=(a,b)=>BAD.every(k=>a[k]===b[k]);
const line=m=>`盘 ${m.scopePx}px｜扇区 ${m.sectors}｜应上盘 ${m.members}、点 ${m.marks}｜点心距离减两半径之和最小 ${m.minSlack===null?'—':m.minSlack}px｜中心不是自己 ${m.centreNotOwn}｜可点圆重叠 ${m.overlapPairs} 对｜圆内两圈落到别的点 ${m.ringOther}、落到别的元素 ${m.ringNotOwn}｜圆外 ${OUTER}px 仍是自己 ${m.haloBigger}｜出扇形 ${m.outside}｜出盘 ${m.outsideDisc}｜过 ${EDGE_MAX}% 线 ${m.beyondEdge}｜半径与分数不同向 ${m.monoBad}｜上图的不是该上的 ${m.topkBad}｜列表缺行 ${m.listMissing}｜没上图 ${m.overflow}（其中列表里不是按钮 ${m.overflowNoButton}）｜列表里的文献被淡显点挤掉 ${m.listedMissed}｜提示 ${m.hint.present?(m.hint.visible?'显示「'+m.hint.text+'」':'不显示'):'页面上没有这个元素'}`;

export async function radarChecks({h,path,fresh,size,sleep,P,JUDGE,sec,check,note,L,save,HAN}){
  const measure=(tab,angles=24)=>tab.eval(call0(measurePage,{halo:HALO,tolPx:TOL_PX,tolDeg:TOL_DEG,edgeMax:EDGE_MAX,tolPct:TOL_PCT,fuzz:FUZZ,outer:OUTER,angles,hint:HINT}));
  const at=async(tab,w,hh,mobile)=>{await size(h,tab,w,hh,mobile);await sleep(500)};
  const t=await fresh(h,path);await t.eval(P.view('overview'));await sleep(300);
  const real=[],floor=[],overflowRows=[],random=[],self=[],wide=[],trips=[],filterRows=[];
  // 切视图：阅读视图与个性化视图里雷达不显示（盘宽 0），切回概览要重摆——回来后点数相同、不变量照旧成立；
  // 并且雷达不显示的视图里不能露出一个空盘（显示着却一个点也没有）。
  for(const [w,hh,mobile,name] of [[1440,900,false,'桌面'],[390,844,true,'手机']]){
    await at(t,w,hh,mobile);const before=await measure(t),views=[];
    for(const view of ['reading','personal']){
      await t.eval(P.view(view));await sleep(600);
      views.push(await t.eval(`(()=>{const s=document.querySelector('#scope');return {view:${JSON.stringify(view)},now:document.body.dataset.protoView,shown:!!s&&s.getBoundingClientRect().width>0,marks:document.querySelectorAll('#blips .blip').length}})()`));
    }
    await t.eval(P.view('overview'));await sleep(700);const after=await measure(t);
    trips.push({name,w,hh,mobile,before,views,after});
    console.log(`  [切视图·${name} ${w}×${hh}] 切走前点 ${before.marks} → ${views.map(v=>`${v.view}（盘${v.shown?'显示':'不显示'}，点 ${v.marks}）`).join('、')} → 切回概览点 ${after.marks}｜${badOf(after).length?'问题：'+badOf(after).join('、'):'不变量都成立'}`);
  }
  // ① 今天的数据：六档窗口各量一遍，再整体来第二遍（盘的像素宽度变了六次＝重摆）
  for(const round of [1,2])for(const [w,hh,mobile,name] of SIZES){
    await at(t,w,hh,mobile);const m=await measure(t);real.push({round,name,w,hh,mobile,...m});
    console.log(`  [今天的数据·第 ${round} 遍·${name} ${w}×${hh}] ${line(m)}`);
  }
  // ② 容量下限（官方方案、一个扇区 18 篇、另两个扇区 2 篇与 1 篇）与放不下（同一块 60 篇）
  //    容量下限场景里最大的点是 8 像素的非队列点（今天上盘文献最高 73 分）——容量取决于扇区里最大的那枚点，这是偏保守的取法；
  //    另量一组「同扇区里有一枚 9 像素点」的情形，只报数不判定。
  const spread=(n,hi,lo,types)=>Array.from({length:n},(_,i)=>({s:Math.round(hi-(hi-lo)*i/Math.max(1,n-1)),t:types[i%types.length]}));
  const floorSpec=[...spread(CAPACITY_FLOOR,73,40,['rct','review','ai','pending','pending']).map(o=>({c:'11',...o})),{c:'1',s:70,t:'pending'},{c:'1',s:60,t:'cohort'},{c:'2',s:50,t:'pending'}];
  const wideSpec=[...floorSpec.slice(0,CAPACITY_FLOOR).map((o,i)=>i?o:{...o,s:95,t:'rct'}),...floorSpec.slice(CAPACITY_FLOOR)];
  const overSpec=[...spread(60,99,10,['rct','cohort','pending']).map(o=>({c:'11',...o})),{c:'2',s:70,t:'rct'},{c:'2',s:45,t:'cohort'}];
  //    放不下＋筛选：同一批文献，分数最低的 12 篇换成另一本期刊（筛它时这 12 篇要全部上图，让出位置的是其余文献里分数最低的）；
  //    分数最高的 40 篇换成另一本期刊（它比位置数多，上图的是其中分数高的，其余进列表并提示）。2026-12-01 主控按代码查出：位置原先只按分数分，
  //    筛选出来的低分文献会上不了图，位置被淡显的别的文献占着；已改成列表里的文献优先，这里直接验。
  const lowJournal='Probe Low',highJournal='Probe High';
  const lowSpec=overSpec.map((o,i)=>i>=48&&i<60?{...o,j:lowJournal}:o),highSpec=overSpec.map((o,i)=>i<40?{...o,j:highJournal}:o);
  for(const [w,hh,mobile,name] of SIZES){
    await at(t,w,hh,mobile);
    await t.eval(call0(officialPage));await t.eval(call0(setPapersPage,floorSpec));await sleep(200);
    const f=await measure(t);
    if(!f.shapes.rct||!f.shapes.review||!f.shapes.ai){f.fixtureShape=1;console.log(`  [场景自证] 容量下限场景的形状没造对：${JSON.stringify(f.shapes)}——合成文献的研究类型没映射到方点/三角`)}
    floor.push({name,w,hh,mobile,...f});console.log(`  [容量下限·${name} ${w}×${hh}] ${line(f)}`);
    await t.eval(call0(setPapersPage,wideSpec));await sleep(200);
    const w0=await measure(t);wide.push({name,w,hh,mobile,...w0});console.log(`  [容量·同扇区有一枚 9 像素点·${name} ${w}×${hh}] 点 ${w0.marks}/${w0.members}、每扇区最多 ${Math.max(...w0.perSector.map(s=>s.marks))}、没上图 ${w0.overflow}、提示「${w0.hint.text}」｜${badOf(w0).length?'问题：'+badOf(w0).join('、'):'不变量都成立'}`);
    await t.eval(call0(setPapersPage,overSpec));await sleep(200);
    const o=await measure(t);overflowRows.push({name,w,hh,mobile,lang:'zh',...o});console.log(`  [放不下·${name} ${w}×${hh}·中文] ${line(o)}`);
    if(w===390||(w===1440&&hh===900)){
      await t.eval(P.click('#lang-btn'));await sleep(500);const e=await measure(t);overflowRows.push({name,w,hh,mobile,lang:'en',...e});console.log(`  [放不下·${name} ${w}×${hh}·英文] ${line(e)}`);
      await t.eval(P.click('#lang-btn'));await sleep(400);
    }
    for(const [what,spec,journal,kind] of [['筛分数最低的 12 篇',lowSpec,lowJournal,'low'],['筛分数最高的 40 篇',highSpec,highJournal,'high']]){
      await t.eval(call0(setPapersPage,spec));await t.eval(call0(officialPage));
      await t.eval(`state.journal=${JSON.stringify(journal)};render();1`);await sleep(250);
      const r=await measure(t);filterRows.push({what,kind,name,w,hh,mobile,...r});
      console.log(`  [放不下＋筛选·${what}·${name} ${w}×${hh}] ${line(r)}｜淡显点 ${r.dim}`);
    }
    await t.eval(`state.journal=null;1`);
  }
  //    检测器自检⑥：在「放不下＋筛选」的状态里删掉一个列表里文献的点（它的位置仍被淡显点占着）——「列表里的文献被淡显点挤掉」要抓到
  await at(t,1440,900,false);
  await t.eval(call0(setPapersPage,lowSpec));await t.eval(call0(officialPage));await t.eval(`state.journal=${JSON.stringify(lowJournal)};render();1`);await sleep(250);
  {
    const before=await measure(t);
    const did=await t.eval(`(()=>{const e=[...document.querySelectorAll('#blips .blip')].find(x=>!x.classList.contains('dim'));if(!e)return '';const id=e.dataset.select;e.remove();return id})()`);   // 盘上一个能点的点也没有（被审的页面本来就坏了）时无从删起
    const d=did?await measure(t):before;await t.eval('render();1');await sleep(250);const again=await measure(t);
    const ok=did?d.listedMissed>before.listedMissed:before.listedMissed>0,restored=sameBad(again,before),one={what:'放不下＋筛选时删掉一个列表里文献的点',detected:ok,detail:'列表里的文献被淡显点挤掉 '+d.listedMissed+'（改坏前 '+before.listedMissed+'）'+(did?'':'；盘上一个能点的点也没有'),did,restored,before,after:d,again};
    self.push(one);
    console.log(`  [检测器自检] ${one.what}（${did}）→ ${one.detail} → ${ok?'检出了':'没检出 ✗'}｜恢复后 ${restored?'各项计数与改坏前相同':'与改坏前不同'}`);
  }
  await t.eval(`state.journal=null;render();1`);
  // ③ 随机与极端数据（固定种子）：1–20 个扇区、每扇区 0–60 篇、分数 0–100；五档窗口
  const random_=rnd(20261201),pick=a=>a[Math.floor(random_()*a.length)];
  const randomSizes=[[1440,660,false,'矮屏'],[1024,768,false,'窄桌面'],[390,844,true,'手机'],[320,740,true,'小手机'],[1440,900,false,'桌面']];
  let configN=0,swapDone=false;
  for(const [w,hh,mobile,name] of randomSizes){
    await at(t,w,hh,mobile);
    for(let k=0;k<10;k++){
      configN++;const n=configN<=8?[1,2,3,8,10,12,16,20][configN-1]:pick([1,2,3,5,8,10,12,16,20]);
      const all=configN%7===0?'high':configN%7===3?'low':'mix';
      const spec=[],types=['rct','cohort','review','ai','pending'];
      for(let s=0;s<n;s++){const count=configN<=8?(s===0?pick([0,1,7,25,40]):pick([0,3,12,30])):pick([0,1,2,5,9,14,20,27,35,45,60]);
        for(let i=0;i<count;i++)spec.push({s:all==='high'?100:all==='low'?0:Math.floor(random_()*101),t:pick(types),sector:s})}
      const keys=await t.eval('Object.keys(JOURNAL_IDS).slice(0,'+n+')');for(const o of spec)o.j=keys[o.sector];
      const plain=spec.map(({sector,...o})=>o);
      const papers=await t.eval(call0(setPapersPage,plain));
      const sectors=await t.eval(call0(schemePage,n));
      await sleep(150);const m=await measure(t,12);random.push({name,w,hh,n,configN,all,papers,sectorsExpected:n,...m});
      if(!swapDone&&m.overflow>0){   // 检测器自检⑤：把盘上一个点换成同扇区一篇没上图的低分文献——「上图的必须是分数靠前的」要抓到
        swapDone=true;const swapped=await t.eval(`(()=>{const ms=[...document.querySelectorAll('#blips .blip')];const first=ms[0];const on=new Set(ms.map(e=>String(e.dataset.select)));
          const other=windowPapers().find(p=>!on.has(String(p.id))&&tierOk(p));first.dataset.select=String(other.id);return [String(first.dataset.select)]})()`);
        const d=await measure(t,12);await t.eval(call0(setPapersPage,plain));await sleep(150);const again=await measure(t,12);
        self.push({what:'把盘上一个点换成没上图的低分文献',detected:d.topkBad>0,topkBad:d.topkBad,swapped,restored:sameBad(again,m),before:m,after:d,again});
      }
    }
    const rows=random.filter(r=>r.w===w&&r.hh===hh);
    console.log(`  [随机数据·${name} ${w}×${hh}] ${rows.length} 组｜组内最大点数 ${Math.max(...rows.map(r=>r.marks))}｜有没上图的 ${rows.filter(r=>r.overflow>0).length} 组｜出问题的 ${rows.filter(r=>badOf(r).length).length} 组｜扇区数对不上 ${rows.filter(r=>r.sectors!==r.sectorsExpected).length} 组`);
  }
  // ④ 检测器自检①–④：回到今天的数据（1440×900），逐处改坏，每处都要被检出，恢复后各项计数与改坏前相同
  await t.goto(`${h.origin}${path}`);await at(t,1440,900,false);let clean=await measure(t);
  const breakIt=[
    ['两个点叠到同一处',`(()=>{const es=[...document.querySelectorAll('#blips .blip')];const a=es[0],b=es[1];b.style.left=a.style.left;b.style.top=a.style.top;b.style.zIndex=100;return [a.dataset.select,b.dataset.select]})()`,(m,before)=>['centreNotOwn','overlapPairs','ringOther'].some(k=>m[k]>before[k]),(m,before)=>'中心不是自己 '+m.centreNotOwn+'（改坏前 '+before.centreNotOwn+'）、可点圆重叠 '+m.overlapPairs+' 对（改坏前 '+before.overlapPairs+'）、圆内落点落到别的点 '+m.ringOther+'（改坏前 '+before.ringOther+'）',()=>t.eval('render();1')],
    ['一个点挪到扇区边线外 1.5°',`(()=>{const secs=[...document.querySelectorAll('#journal-sectors .journal-sector')],w=360/secs.length;const scheme=activeScheme(),km=scheme?schemeKeyMap(scheme):null,assign=scheme?p=>sectorAssign(scheme,km,p):jcatOf;
      const e=[...document.querySelectorAll('#blips .blip')].find(x=>!x.classList.contains('proto-kind-rct')&&!x.classList.contains('proto-kind-ai'))||document.querySelector('#blips .blip');const p=PAPERS.find(q=>String(q.id)===String(e.dataset.select));
      const i=secs.findIndex(s=>s.dataset.jcat===String(assign(p))),l=parseFloat(e.style.left)-50,tp=parseFloat(e.style.top)-50,r=Math.hypot(l,tp),a=(-90+(i+1)*w+1.5)*Math.PI/180;
      e.style.left=(50+Math.cos(a)*r).toFixed(2)+'%';e.style.top=(50+Math.sin(a)*r).toFixed(2)+'%';return e.dataset.select})()`,(m,before)=>m.outside>before.outside,(m,before)=>'出扇形 '+m.outside+'（改坏前 '+before.outside+'）',()=>t.eval('render();1')],
    ['热区从 5 像素放大到 9 像素',`(()=>{const s=document.createElement('style');s.id='probe-halo';s.textContent='.blip.proto-blip::after{inset:-9px!important}';document.head.appendChild(s);return 1})()`,(m,before)=>m.haloBigger>before.haloBigger,(m,before)=>'圆外 '+OUTER+'px 仍是自己 '+m.haloBigger+'（改坏前 '+before.haloBigger+'）',()=>t.eval(`(()=>{const s=document.querySelector('#probe-halo');if(s)s.remove();return 1})()`)],
    ['列表里删掉一行',`(()=>{const b=document.querySelector('#queue-list [data-select]');const id=b.dataset.select;b.remove();return id})()`,(m,before)=>m.listMissing>before.listMissing,(m,before)=>'列表缺行 '+m.listMissing+'（改坏前 '+before.listMissing+'）',()=>t.eval('render();1')],
    ['一个点挪过 44% 线',`(()=>{const e=document.querySelector('#blips .blip');const box=document.querySelector('#scope').getBoundingClientRect().width,R=(parseFloat(getComputedStyle(e).width)+10)/2;
      const l=parseFloat(e.style.left)-50,tp=parseFloat(e.style.top)-50,ang=Math.atan2(tp,l),rPct=44.2-R/box*100;
      e.style.left=(50+Math.cos(ang)*rPct).toFixed(2)+'%';e.style.top=(50+Math.sin(ang)*rPct).toFixed(2)+'%';return e.dataset.select})()`,(m,before)=>m.beyondEdge>before.beyondEdge,(m,before)=>'过 44% 线 '+m.beyondEdge+'（改坏前 '+before.beyondEdge+'）',()=>t.eval('render();1')],
  ];
  for(const [what,doIt,detected,describe,undo] of breakIt){
    const before=await measure(t);const did=await t.eval(doIt);const m=await measure(t);await undo();await sleep(250);const again=await measure(t);
    const ok=detected(m,before),restored=sameBad(again,before);
    self.push({what,detected:ok,detail:describe(m,before),did,restored,before,after:m,again});
    console.log(`  [检测器自检] ${what}（${did}）→ ${describe(m,before)} → ${ok?'检出了':'没检出 ✗'}｜恢复后 ${restored?'各项计数与改坏前相同':'与改坏前不同：'+BAD.filter(k=>again[k]!==before[k]).map(k=>k+' '+before[k]+'→'+again[k]).join('、')}`);
  }
  const errors=t.errors.length;
  save('f12-radar.json',{real,floor,wide,overflow:overflowRows,filter:filterRows,random,self,clean,trips});
  if(JUDGE){
    const failing=rows=>rows.filter(r=>badOf(r).length||(r.overflow>0)!==r.hint.visible);
    const why=r=>badOf(r).join('、')||(r.overflow>0?'放不下却没显示提示':'放得下却显示了提示');
    const first=real.filter(r=>r.round===1);
    sec('F12a','F12a 今天的数据·六档窗口：任意两点的可点圆不重叠、可见点不出扇形不出盘不过 44% 线、上图的是分数靠前的、半径与分数同向、列表不缺行、提示只在放不下时显示');
    check(first.length===SIZES.length&&failing(first).length===0,`出问题的窗口：${failing(first).map(r=>`${r.name}（${why(r)}）`).join('；')||'无'}`);
    note(first.map(r=>`${r.name}：盘 ${r.scopePx}px、应上盘 ${r.members}、点 ${r.marks}、最小余量 ${r.minSlack===null?'—':r.minSlack}px、没上图 ${r.overflow}`).join('｜'));L.end();
    sec('F12b',`F12b 容量下限：官方方案、一个扇区 ${CAPACITY_FLOOR} 篇（最大的点 8 像素）——四种大窗口全部上图；矮屏与小手机每扇区至少 ${SMALL_FLOOR} 个上图、其余进列表并提示；不变量都成立`);
    const needOf=f=>(f.w===1440&&f.hh===660)||f.w===320?SMALL_FLOOR:CAPACITY_FLOOR;
    const okFloor=f=>{const big=f.perSector.find(s=>s.cat==='11');if(!big||badOf(f).length||(f.overflow>0)!==f.hint.visible)return false;
      if(needOf(f)===CAPACITY_FLOOR)return f.marks===f.members&&!f.hint.visible;
      return big.marks>=Math.min(big.members,SMALL_FLOOR)&&f.overflow===f.members-f.marks};
    check(floor.length===SIZES.length&&floor.every(okFloor),`没做到的窗口：${floor.filter(f=>!okFloor(f)).map(f=>`${f.name}（点 ${f.marks}/应上盘 ${f.members}，18 篇那块上图 ${(f.perSector.find(s=>s.cat==='11')||{}).marks} 个，下限 ${needOf(f)}${badOf(f).length?'，'+badOf(f).join('、'):''}）`).join('；')||'无'}`);
    note(floor.map(f=>`${f.name}：盘 ${f.scopePx}px、点 ${f.marks}/${f.members}、18 篇那块上图 ${(f.perSector.find(s=>s.cat==='11')||{}).marks} 个（下限 ${needOf(f)}）、最小余量 ${f.minSlack}px`).join('｜')+`｜只报数不判定：同扇区里有一枚 9 像素的点时，一个扇区 ${CAPACITY_FLOOR} 篇能上图 ${wide.map(f=>`${f.name} ${f.marks}/${f.members}`).join('、')}`);L.end();
    const ov=overflowRows.filter(r=>String(r.lang).startsWith('zh')),ovEn=overflowRows.filter(r=>String(r.lang)==='en');
    const fl=filterRows.filter(r=>r.kind==='low'),fh=filterRows.filter(r=>r.kind==='high');
    const lowOk=r=>r.listed===12&&r.listedOnDisc===12&&r.topkBad===0&&r.listedMissed===0&&!badOf(r).length&&r.overflow===0&&!r.hint.visible&&r.dim===r.marks-12;
    const highOk=r=>{const k=r.marks-2;return r.listed===40&&r.listedOnDisc===k&&r.overflow===40-k&&!badOf(r).length&&r.hint.visible&&String(r.hint.text).includes(String(k))&&String(r.hint.text).includes(String(40-k))};
    sec('F12c','F12c 放不下时：上图的是该上的、没上图的都在列表里且是按钮、提示显示且数字对得上（中英文），其余不变量照旧成立；开着筛选时列表里的文献优先上图，余下的位置给其余文献里分数高的（淡显）');
    check(ov.length===SIZES.length&&ov.every(o=>o.overflow>0&&o.topkBad===0&&o.listMissing===0&&o.overflowNoButton===0&&!badOf(o).length),`出问题的窗口：${ov.filter(o=>!(o.overflow>0&&!badOf(o).length)).map(o=>`${o.name}（没上图 ${o.overflow}；${badOf(o).join('、')||'无'}）`).join('；')||'无'}`);
    check(ov.every(o=>o.hint.present&&o.hint.visible&&String(o.hint.text).includes(String(o.marks))&&String(o.hint.text).includes(String(o.overflow))),`提示应显示并写明盘上几篇、列表另有几篇：${ov.map(o=>`${o.name}「${o.hint.text}」（盘上 ${o.marks}、另有 ${o.overflow}）`).join('；')}`);
    check(ovEn.length===2&&ovEn.every(o=>o.lang==='en'&&o.hint.visible&&!HAN.test(o.hint.text)&&String(o.hint.text).includes(String(o.marks))&&String(o.hint.text).includes(String(o.overflow))),`英文界面的提示：${ovEn.map(o=>`${o.name} lang=${o.lang}「${o.hint.text}」`).join('；')||'没有量到'}`);
    check(fl.length===SIZES.length&&fl.every(lowOk),`筛选出来的文献没有全部上图（位置被淡显的别的文献占着）：${fl.filter(r=>!lowOk(r)).map(r=>`${r.name}（列表里 ${r.listed} 篇、上图 ${r.listedOnDisc} 篇、点 ${r.marks}、淡显点 ${r.dim}${r.hint.visible?'；提示「'+r.hint.text+'」不该显示':''}；${badOf(r).join('、')||'无'}）`).join('；')||'无'}`);
    check(fh.length===SIZES.length&&fh.every(highOk),`筛选出来的文献多过位置数时：${fh.filter(r=>!highOk(r)).map(r=>`${r.name}（列表里 ${r.listed} 篇、上图 ${r.listedOnDisc} 篇、没上图 ${r.overflow}、淡显点 ${r.dim}、提示「${r.hint.text}」；${badOf(r).join('、')||'无'}）`).join('；')||'无'}`);
    note(ov.map(o=>`${o.name}：点 ${o.marks}/${o.members}、没上图 ${o.overflow}、提示「${o.hint.text}」`).join('｜')+`｜英文（390 与 1440×900）：${ovEn.map(o=>`「${o.hint.text}」`).join('；')}`
      +`｜筛分数最低的 12 篇：${fl.map(r=>`${r.name} 12 篇全部上图、淡显 ${r.dim} 个`).join('、')}｜筛分数最高的 40 篇：${fh.map(r=>`${r.name} 上图 ${r.listedOnDisc}、另有 ${r.overflow}`).join('、')}`);L.end();
    const badRandom=random.filter(r=>badOf(r).length||r.sectors!==r.sectorsExpected);
    sec('F12d','F12d 随机与极端数据（固定种子）：1–20 个扇区、每扇区 0–60 篇、分数全高／全低／混合，五档窗口，不变量全部成立');
    check(random.length===50&&badRandom.length===0,`出问题的 ${badRandom.length} 组（共 ${random.length} 组）：${badRandom.slice(0,4).map(r=>`第 ${r.configN} 组 ${r.name} ${r.n} 扇区（${badOf(r).join('、')||'扇区数 '+r.sectors+'≠'+r.sectorsExpected}）`).join('；')}${badRandom.length>4?'…':''||'无'}`);
    note(`${random.length} 组｜扇区数 ${[...new Set(random.map(r=>r.n))].sort((a,b)=>a-b).join('/')}｜单组最多 ${Math.max(...random.map(r=>r.marks))} 个点｜有没上图的 ${random.filter(r=>r.overflow>0).length} 组｜全组最小余量 ${Math.min(...random.map(r=>r.minSlack??99))}px｜场景自检：扇区数对不上的 ${random.filter(r=>r.sectors!==r.sectorsExpected).length} 组`);L.end();
    const second=real.filter(r=>r.round===2);
    const tripBad=tr=>badOf(tr.after).length||(tr.after.overflow>0)!==tr.after.hint.visible||tr.after.marks!==tr.before.marks
      ||tr.views.some(v=>v.now!==v.view||(v.shown&&v.marks!==tr.before.marks));
    sec('F12e','F12e 盘的像素宽度变了之后重摆：六档窗口来回切一遍的第二遍与第一遍一样成立、点数相同；切到阅读视图、个性化视图再切回概览（盘宽 0↔有）之后同样成立、点数相同，雷达不显示的视图里不露出空盘');
    check(second.length===SIZES.length&&failing(second).length===0&&second.every((r,i)=>r.marks===first[i].marks),`第二遍出问题的窗口：${second.filter((r,i)=>badOf(r).length||r.marks!==first[i].marks).map(r=>`${r.name}（${badOf(r).join('、')||'点数 '+r.marks+'≠第一遍'}）`).join('；')||'无'}`);
    check(trips.length===2&&trips.every(tr=>!tripBad(tr)),`切视图出问题的：${trips.filter(tr=>tripBad(tr)).map(tr=>`${tr.name}（切走前点 ${tr.before.marks}，切回后点 ${tr.after.marks}${badOf(tr.after).length?'，'+badOf(tr.after).join('、'):''}；${tr.views.map(v=>`${v.view}：盘${v.shown?'显示':'不显示'}、点 ${v.marks}`).join('、')}）`).join('；')||'无'}`);
    note(`切视图：${trips.map(tr=>`${tr.name} 切走前点 ${tr.before.marks}→${tr.views.map(v=>`${v.view} 盘${v.shown?'显示':'不显示'}`).join('、')}→切回后点 ${tr.after.marks}、最小余量 ${tr.after.minSlack}px`).join('｜')}`);L.end();
    sec('F12f','F12f 检测器自检：七处改坏各被检出，恢复后各项计数与改坏前相同');
    check(self.length===7&&self.every(s=>s.detected&&s.restored),`没检出或没恢复的：${self.filter(s=>!s.detected||!s.restored).map(s=>s.what).join('、')||'无'}（实际做了 ${self.length} 处）`);
    note(self.map(s=>`${s.what}→${s.detected?'检出':'没检出'}（${s.detail||'换成 '+s.swapped+' 后「不是分数靠前」'+s.topkBad}），${s.restored?'恢复后各项计数与改坏前相同':'恢复后与改坏前不同'}`).join('｜'));L.end();
    sec('F12g','F12g 摆点检查流页面零运行期异常');check(errors===0,`页面运行期异常 ${errors} 条：${t.errors.slice(0,2).join(' | ').slice(0,300)}`);L.end();
  }
  await t.close();
}
