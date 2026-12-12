import { parseDateParts } from './catalog.js';
import { t, categoryLabel, formatPaperCount } from './i18n.js';

export const DIAL_CAPACITY = 8;

const SECTOR_PALETTE = [
  '#B2604B',
  '#5D928A',
  '#6688AA',
  '#947A9C',
  '#879167',
  '#AE8757',
  '#6F939E',
  '#91839F'
];

function esc(v) {
  return String(v ?? '').replace(/[&<>'"]/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
  }[c]));
}

export function inkStyle(i) {
  return `--ink:var(--ink-${(i % DIAL_CAPACITY) + 1})`;
}

// Coordinates in a 600-unit dial, measured clockwise from north.
function polar(a, r) {
  return [300 + Math.sin(a * Math.PI / 180) * r, 300 - Math.cos(a * Math.PI / 180) * r];
}

function pt(a, r) {
  return polar(a, r).map(n => n.toFixed(2)).join(' ');
}

function place(a, r) {
  const [x, y] = polar(a, r);
  return `left:${x / 6}%;top:${y / 6}%`;
}

function arcPath(a, b, r) {
  return `M${pt(a, r)}A${r} ${r} 0 ${b - a > 180 ? 1 : 0} 1 ${pt(b, r)}`;
}

// Reserve space for two lines of Chinese or three of English above the figures.
function labelRadius(n, i) {
  if (n === 8) return [192, 190, 184, 190][i % 4];
  if (n === 7) return i === 2 || i === 5 ? 191 : 186;
  if (n === 6) return i % 3 ? 178 : 200;
  if (n === 5) return 179;
  if (n === 4) return 180;
  return n === 3 && i ? 181 : 200;
}

export function aggregateTrends(papers = [], options = {}) {
  const list = Array.isArray(papers) ? papers : [];
  const total = list.length;
  let anchorDay = options.anchorDate ? (parseDateParts(options.anchorDate)?.dayNum ?? -1) : -1;
  if (anchorDay < 0) {
    for (let i = 0; i < total; i++) {
      const d = parseDateParts(list[i]?.briefing_date)?.dayNum ?? -1;
      if (d > anchorDay) anchorDay = d;
    }
  }

  const directions = Array.isArray(options.directions) && options.directions.length > 0
    ? options.directions
    : null;
  const groups = new Map();
  if (directions) {
    for (const d of directions) {
      groups.set(d.id, {
        category: d.id,
        labelFallback: options.lang === 'en' ? (d.en || d.zh || d.id) : (d.zh || d.en || d.id),
        count: 0,
        curatedCount: 0,
        scoreSum: 0,
        scoreCount: 0,
        recent7d: 0,
        prior23d: 0
      });
    }
  }

  const classifier = typeof options.classifier === 'function' ? options.classifier : null;

  for (let i = 0; i < total; i++) {
    const p = list[i];
    if (!p) continue;
    const key = classifier ? String(classifier(p) || 'other') : String(p.category || 'other');
    let g = groups.get(key);
    if (!g) {
      g = {
        category: key,
        labelFallback: String(p.category_label || ''),
        count: 0,
        curatedCount: 0,
        scoreSum: 0,
        scoreCount: 0,
        recent7d: 0,
        prior23d: 0
      };
      groups.set(key, g);
    }
    g.count++;
    if (p.curated === true) g.curatedCount++;
    const sc = Number(p.score_total);
    if (Number.isFinite(sc)) {
      g.scoreSum += sc;
      g.scoreCount++;
    }
    if (anchorDay >= 0) {
      const pDay = parseDateParts(p.briefing_date)?.dayNum ?? -1;
      if (pDay >= 0) {
        const delta = anchorDay - pDay;
        if (delta >= 0 && delta < 7) g.recent7d++;
        else if (delta >= 7 && delta < 30) g.prior23d++;
      }
    }
  }

  const entries = directions
    ? Array.from(groups.values())
    : Array.from(groups.values()).sort((a, b) => b.count - a.count || (a.category < b.category ? -1 : a.category > b.category ? 1 : 0));

  const sectors = entries.map((g, idx) => {
    const recentRate = g.recent7d / 7;
    const priorRate = g.prior23d / 23;
    let momentum = 'flat';
    if (g.prior23d > 0) {
      if (recentRate > priorRate * 1.15) momentum = 'up';
      else if (recentRate < priorRate * 0.85) momentum = 'down';
    } else if (g.recent7d > 0) {
      momentum = 'up';
    }
    return {
      category: g.category,
      label: categoryLabel(g.category, g.labelFallback, options.lang, directions),
      color: SECTOR_PALETTE[idx % SECTOR_PALETTE.length],
      count: g.count,
      share: total > 0 ? g.count / total : 0,
      sharePct: total > 0 ? Math.round((g.count / total) * 1000) / 10 : 0,
      curatedCount: g.curatedCount,
      avgScore: g.scoreCount > 0 ? Math.round((g.scoreSum / g.scoreCount) * 10) / 10 : 0,
      recent7d: g.recent7d,
      momentum
    };
  });

  return { total, anchorDay, sectors };
}

export function renderScope({
  groups = [],
  baseCount = 0,
  shownCount = 0,
  section = '',
  mine = false,
  page = 0,
  lang = 'zh'
}) {
  const start = page * DIAL_CAPACITY;
  const visible = groups.slice(start, start + DIAL_CAPACITY);
  const n = visible.length || 1;
  const step = 360 / n;
  let sectors = '';
  let arcs = '';
  let labels = '';
  let axes = '';
  const peak = Math.max(1, ...groups.map(g => g.count || 0));

  visible.forEach((g, i) => {
    const a = step * i + (n === 4 ? 45 : 0);
    const lo = a - step / 2;
    const hi = a + step / 2;
    const amount = g.count || 0;
    const on = g.id === section;
    const faded = Boolean(section && !on);
    const ink = inkStyle(i);
    const state = on ? 'chosen' : (faded ? 'faded' : '');
    const portion = (amount / (baseCount || 1)) * 100;
    const wash = (0.035 + 0.085 * (amount / peak)).toFixed(3);
    const path = `M300 300 L${pt(lo, 276)} A276 276 0 ${n === 1 ? 1 : 0} 1 ${pt(hi - 0.01, 276)}Z`;
    sectors += `<path class="sector ${state}" style="${ink};--wash:${wash}" data-dir="${esc(g.id)}" d="${path}"/>`;
    axes += `M${pt(lo, 48)}L${pt(lo, 278)}`;
    const span = (step - 8) * (amount / peak);
    arcs += `<g class="degree ${state}" style="${ink}"><path class="degree-track" d="${arcPath(lo + 4, hi - 4, 270)}" opacity=".22" stroke-width="1.15"/>${amount ? `<path class="degree-value" data-arc="${esc(g.id)}" d="${arcPath(a - span / 2, a + span / 2, 270)}" stroke-width="${on ? 3.3 : 3}"/>` : ''}</g>`;
    labels += `<button type="button" class="legend-name ${state}" data-dir="${esc(g.id)}" aria-pressed="${on}" style="${place(a, labelRadius(n, i))};${ink}">
      <span>${esc(g.name)}</span><div><b>${portion.toFixed(1)}%</b><small>${esc(formatPaperCount(amount, lang))}</small></div></button>`;
  });

  const hubTxt = shownCount === 1 ? t('radar.hubUnitOne', null, lang) : t('radar.hubUnit', null, lang);
  const hubReset = t('radar.hubReset', null, lang);
  const hubTip = t('radar.hubResetTip', null, lang);

  return `<div class="scope${mine ? ' personal' : ''}${n > 6 ? ' compact' : ''}">
    <svg class="dial" viewBox="0 0 600 600" aria-hidden="true">
      <g>${sectors}</g>
      <g class="grid" pointer-events="none">
        <circle class="outer-ring" cx="300" cy="300" r="289" stroke-width=".8"/>
        ${[74, 145, 216].map(r => `<circle cx="300" cy="300" r="${r}" stroke-width=".65"/>`).join('')}
        <path d="${axes}" stroke-width=".65"/>
      </g>
      <g pointer-events="none">${arcs}</g>
    </svg>
    <div class="sweep-window"><div class="beam"></div></div>
    ${labels}
    <button type="button" class="hub" data-act="reset-dir" ${section ? 'data-reset' : ''} title="${esc(hubTip)}"><b class="${shownCount >= 1000 ? 'four' : ''}">${shownCount}</b><small data-label="${esc(hubReset)}">${esc(hubTxt)}</small></button>
  </div>`;
}

export function renderInstrument({
  groups = [],
  baseCount = 0,
  shownCount = 0,
  section = '',
  mine = false,
  journalLimitCount = null,
  page = 0,
  dateRange = '',
  lang = 'zh',
  icon,
  iconBtn
}) {
  const titleText = mine ? t('radar.myTitle', null, lang) : t('radar.title', null, lang);
  const limitChip = mine && journalLimitCount !== null
    ? `<button type="button" class="chip" data-act="clear-journal-limit" title="${esc(t('radar.journalLimitClear', null, lang))}">${esc(t('radar.journalLimit', { n: journalLimitCount }, lang))} ×</button>`
    : '';
  const pagerHtml = groups.length > DIAL_CAPACITY
    ? `<div class="pager">${iconBtn('prev', 'prev-group', '←', page === 0 ? 'disabled' : '')}${page + 1} / ${Math.ceil(groups.length / DIAL_CAPACITY)}${iconBtn('next', 'next-group', '→', (page + 1) * DIAL_CAPACITY >= groups.length ? 'disabled' : '')}</div>`
    : '';
  return `<section class="instrument" aria-label="${esc(titleText)}">
    <div class="scope-head">
      <h2>${esc(titleText)}</h2>
      ${limitChip}
      <div class="rule"></div>
      <span class="mono">${esc(dateRange)}</span>
      ${mine ? iconBtn('edit', 'directions', t('radar.manage', null, lang)) : ''}
    </div>
    <div class="stage">${renderScope({ groups, baseCount, shownCount, section, mine, page, lang })}</div>
    <div class="scope-foot">
      ${pagerHtml}
      <span class="row">${icon('arc')}${esc(t('radar.hintClick', null, lang))}</span>
      <i></i>
      <span class="row">${icon('target')}${esc(t('radar.hintCenter', null, lang))}</span>
    </div>
  </section>`;
}

export function captureDialState(root = typeof document !== 'undefined' ? document : null) {
  if (!root || !root.querySelector('.scope')) return null;
  const arcs = new Map();
  root.querySelectorAll('.degree-value').forEach(p => {
    arcs.set(p.dataset.arc, p.getAttribute('d'));
  });
  const washes = new Map();
  root.querySelectorAll('.sector').forEach(p => {
    washes.set(p.dataset.dir, getComputedStyle(p).fillOpacity);
  });
  return { arcs, washes };
}

export function easeDial(previous, root = typeof document !== 'undefined' ? document : null) {
  if (!previous || !root) return;
  if (typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  root.querySelectorAll('.degree-value').forEach(p => {
    const from = previous.arcs.get(p.dataset.arc);
    const to = p.getAttribute('d');
    if (from && to && from !== to && typeof p.animate === 'function') {
      p.animate({ d: [`path("${from}")`, `path("${to}")`] }, { duration: 260, easing: 'ease-out' });
    }
  });
  root.querySelectorAll('.sector').forEach(p => {
    const from = previous.washes.get(p.dataset.dir);
    const to = getComputedStyle(p).fillOpacity;
    if (from && to && from !== to && typeof p.animate === 'function') {
      p.animate({ fillOpacity: [from, to] }, { duration: 260, easing: 'ease-out' });
    }
  });
}
