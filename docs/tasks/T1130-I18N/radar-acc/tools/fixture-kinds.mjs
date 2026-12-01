// Cross-review seat V5 wrote this checker (2026-12-02): every label in the check's KINDS map must be classified by
// the page's protoStudyKind() into that same kind, so a synthetic sample cannot end up all-round while the check
// stays green.  Run from the worktree root (it reads index.html and tests/ux/ux_radar.mjs).
// usage: node fixture-kinds.mjs
import {readFileSync} from 'node:fs';
const page=readFileSync('index.html','utf8');
const probe=readFileSync('tests/ux/ux_radar.mjs','utf8');
const a=page.indexOf('function protoStudyKind('),b=page.indexOf('const designOf=',a);
const classifier=new Function(page.slice(a,b)+';return protoStudyKind')();
const labelSource=/const KINDS=(\{[^\n]+\});/.exec(probe)[1];
const labels=new Function('return '+labelSource)();
for(const [expected,label] of Object.entries(labels)){
  const actual=classifier({study_type:label});
  console.log(JSON.stringify({expected,label,actual,match:actual===expected}));
  if(actual!==expected)process.exitCode=1;
}
