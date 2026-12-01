import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { readI18n } from '../../../../../tests/aicls/lib.mjs';

const [before, after] = process.argv.slice(2);
if (!before || !after) throw new Error('Usage: node check-source.mjs <before.html> <after.html>');
const originals = [before,after].map(path=>readFileSync(path));
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const sections = [
  ['SITE_DATA', '/*__THORADAR_DATA_START__*/', '/*__THORADAR_DATA_END__*/'],
  ['INJECTED_PAPERS', 'const INJECTED_PAPERS=', 'let PAPERS=INJECTED_PAPERS.slice();'],
  ['inWindow–windowPapers', 'function inWindow(p){', 'const windowPapers=()=>PAPERS.filter(inWindow);'],
];
for (const [name,start,end] of sections) {
  const [a,b] = originals.map(bytes=>{
    const from=bytes.indexOf(start), to=bytes.indexOf(end,from+start.length);
    if (from<0 || to<0) throw new Error('Missing section '+name);
    return bytes.subarray(from,to+Buffer.byteLength(end));
  });
  const equal=a.equals(b);
  console.log(JSON.stringify({name,equal,bytes:a.length,before:digest(a),after:digest(b)}));
  if (!equal) process.exitCode=1;
}
const dict=readI18n(originals[1].toString('utf8'));
const missing=dict ? [...new Set([...dict.zh.keys(),...dict.en.keys()])].filter(key=>!dict.zh.has(key)||!dict.en.has(key)) : null;
const copy=dict&&[dict.zh.get('scope.overflow'),dict.en.get('scope.overflow')];
const placeholdersMatch=copy?.every(text=>text&&text.split('{shown}').length===2&&text.split('{more}').length===2);
const literal=Boolean(dict?.literal.zh&&dict?.literal.en);
console.log(JSON.stringify({name:'i18n-static',literal,missing,copy,placeholdersMatch}));
if (!literal || !missing || missing.length || !placeholdersMatch) process.exitCode=1;
