import { readFileSync, writeFileSync } from 'node:fs';
import { resolve, relative, isAbsolute } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';
import { gitRead } from '../aicls/lib.mjs';
import { parseOfficialData, splitOfficialData } from '../smooth/official-data.mjs';

export function readPage(html) {
  return parseOfficialData(splitOfficialData(html).block);
}

export function fixtureFor(html, bilingual = true) {
  const base = readPage(html);
  const today = base.briefing_date;
  const yesterday = new Date(Date.parse(today) - 86400000).toISOString().slice(0, 10);
  function paper(n, overrides = {}) {
    const id = String(88000100 + n);
    const record = {
      id: 'pmid_' + id, pmid: id, doi: '10.9999/thoradar.' + n, nct_id: 'NCT09990000',
      title_en: `Original report about thoracic research ${n}`,
      title_zh: `旧版胸科研究题名 ${n}`,
      abstract_en: `The abstract describes a thoracic study ${n}. The sample received routine follow-up.`,
      results: `既有结果字段 ${n}`, authors_conclusion: `旧版作者结论 ${n}。不要与译文字段混用。`,
      ai_note: `旧版站方解读 ${n}。`, study_type: '旧版队列研究',
      journal_abbr: 'J Thorac Oncol', journal_full: 'Journal of Thoracic Oncology', jcat: 1,
      pub_date: today, briefing_date: today, tier: 'S', tier_scheme: 'v4',
      category: 'advanced', category_label: '旧版胸部肿瘤分类', score_total: 100 - n,
      score_source: 'llm', zone: 'JCR Q1 · 1区', jsub: ['综述', '数字'],
      status: { kind: 'ok' }, publish_state: 'full', ...overrides
    };
    if (!bilingual) return record;
    const zh = { title: `胸科研究中文题名 ${n}`, abstract: `中文摘要 ${n}。研究报告常规随访结果。`, study_type: '双语队列研究' };
    const en = { study_type: 'Bilingual observational cohort' };
    if (record.zone === 'PubMed 收录期刊') {
      zh.zone = record.zone;
      en.zone = 'PubMed-indexed journal';
    } else {
      zh.zone = 'JCR Q1 · 1区';
      en.zone = 'JCR Q1 · CAS Zone 1';
    }
    zh.score_source = record.score_source === 'llm' ? '模型评分' : '规则评分';
    en.score_source = record.score_source === 'llm' ? 'AI-scored' : 'Rule-based';
    // 副标同夜里的程序：记录上有几条，译文里才有几条；记录上没有，译文里也不该有
    if (record.jsub.length) {
      zh.jsub = record.jsub;
      en.jsub = record.jsub.map(x => x === '综述' ? 'Review' : 'Digital');
    }
    if (record.status.kind !== 'ok') {
      zh.status_note = '状态说明见出版方通告。';
      en.status_note = 'The publisher issued a status notice.';
    }
    if (record.publish_state === 'full' && (record.status.kind === 'ok' || record.status.impact_known)) {
      zh.authors_conclusion = `双语作者结论 ${n}。作者补充了研究限制。`;
      en.authors_conclusion = `The authors report a bilingual conclusion ${n}. The limitations are discussed separately.`;
      zh.ai_note = `双语站方解读 ${n}。`;
      en.ai_note = `This is the bilingual interpretation ${n}.`;
    }
    record.i18n = { zh, en };
    return record;
  }
  const corrected = { kind: 'corrected', impact_known: false, note: '原文存在更正启事；更正对结论的影响未明，解读暂停', notice_ref: '88000999' };
  const papers = [
    paper(1), paper(2, { score_source: 'heuristic', zone: 'PubMed 收录期刊' }),
    paper(3, { publish_state: 'degraded' }),
    paper(4, { status: corrected }),
    // 发布前检查按夜里的程序同一条规则核对每一篇该有哪些字段，所以夹具里不能有「记录带着某个字段、译文里却缺着」的文献
    // （那样的记录夜里的程序不会放出来）。这一篇改成真实窗口里最常见的形状：没有副标、解读暂停。
    paper(5, { publish_state: 'degraded', jsub: [] }),
    paper(6, { status: { ...corrected, impact_known: true } }),
    paper(7, { status: { kind: 'retracted', note: '原文已撤稿' } }),
    paper(8, { status: { kind: 'concern', note: '原文被发布关注声明' } })
  ];
  const data = { ...base, papers };
  return { data, archive: { papers: [...papers, paper(9, { briefing_date: yesterday, pub_date: yesterday })] } };
}

export function withPageData(html, data) {
  const { before, after } = splitOfficialData(html);
  return before + '/*__THORADAR_DATA_START__*/\nconst SITE_DATA = ' +
    JSON.stringify(data).replaceAll('<', '\\u003c') + ';\n/*__THORADAR_DATA_END__*/' + after;
}

function tempDirectory(path) {
  const dir = resolve(path);
  const rel = relative(tmpdir(), dir);
  if (!rel || rel.startsWith('..') || isAbsolute(rel)) throw new Error('Use a subdirectory of the system temporary directory.');
  return dir;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [directory, version, ...extra] = process.argv.slice(2);
  if (!directory || extra.length || (version !== undefined && version !== '--legacy')) {
    throw new Error('Usage: node tests/i18n/fixtures.mjs <existing temp directory> [--legacy]');
  }
  const output = tempDirectory(directory);
  const old = gitRead(['show', '1285d91:index.html']);
  const candidate = readFileSync('index.html','utf8');
  const { data, archive } = fixtureFor(old, version !== '--legacy');
  for (const [name, content] of [
    ['base.html', withPageData(old, data)],
    ['candidate.html', withPageData(candidate, data)],
    ['archive.json', JSON.stringify(archive)]
  ]) writeFileSync(resolve(output, name), content, { flag: 'wx' });
  console.log(`FIXTURE ${data.papers.length} embedded / ${archive.papers.length} archive · ${version ? 'legacy' : 'bilingual'} · ${output}`);
}
