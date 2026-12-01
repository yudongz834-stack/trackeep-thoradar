// Orchestrator: the cross-review's oracle-static.mjs, adapted to the fixed check.  What changed: (a) the guard now expects
// the new denominator source (the real rows on the page, taken from #queue-list), and (b) the fed queueRows count is the
// real row count, which is what the fixed probe measures.  The verdict stays theirs: the detector must accept exactly the
// copy that matches the real rows and flag anything else.  Run from the acceptance worktree.
// usage: node oracle-static2.mjs
import {readFileSync} from 'node:fs';
const probe=readFileSync('tests/ux/ux_radar.mjs','utf8');
const start=probe.indexOf('  const hint=opt.hint?'), end=probe.indexOf('  out.lang=',start);
const chunk=probe.slice(start,end);
if(!probe.includes('const inListPapers=filtered()')||!probe.includes('out.queueRows=new Set('))throw Error('oracle denominator source not recognised');
const oracle=new Function('count','shown','text','hidden',[
  'const notes=[];const note=(...args)=>notes.push(args);',
  'const out={queueRows:count,listedOnDisc:shown,hintCount:0};',
  'const el={textContent:text,hidden,getBoundingClientRect:()=>({width:100,height:10})};',
  'const opt={hint:"#scope-overflow"},document={querySelector:()=>el},getComputedStyle=()=>({visibility:"visible",display:"block"});',
  chunk,'return {out,notes};',
].join('\n'));
let bad=0;
for (const [caseName,shown,displayed,hidden,realRows] of [
  ['normal',122,'122 on radar, 168 more in the list.',false,290],
  ['third-number',122,'122 on radar, 168 more in the list. 999',false,290],
  ['duplicate-row',122,'122 on radar, 168 more in the list.',false,291],
  ['pool-local',122,'122 on radar, 169 more in the list.',false,291],
]) {
  const {out,notes}=oracle(realRows,shown,displayed,hidden);   // the fixed probe feeds the real rows as the denominator
  const actualCopy=shown+' on radar, '+(realRows-shown)+' more in the list.';
  const realMatch=actualCopy===displayed;
  const ok=realMatch?(out.hintCount===0):(out.hintCount>0);
  if(!ok)bad++;
  console.log(JSON.stringify({caseName,realRows,expectedCopy:actualCopy,displayed,realMatch,detector:out.hintCount,verdict:ok?'detector agrees with the rows':'MISMATCH',notes}));
}
console.log('cases where the detector disagrees with the real rows:',bad);
console.log('oracle exit='+(bad?1:0));
process.exitCode=bad?1:0;
