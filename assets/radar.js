import { parseDateParts } from './catalog.js';
import { t, categoryLabel } from './i18n.js';

const SECTOR_PALETTE = [
  '#C95D3A',
  '#2E6F95',
  '#3A7D5C',
  '#8B6399',
  '#B88428',
  '#5A6B8C',
  '#A64B58',
  '#6E7872'
];

function esc(v) {
  return String(v ?? '').replace(/[&<>'"]/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
  }[c]));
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

  const groups = new Map();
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

  const sectors = Array.from(groups.values())
    .sort((a, b) => b.count - a.count || (a.category < b.category ? -1 : a.category > b.category ? 1 : 0))
    .map((g, idx) => {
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
        label: categoryLabel(g.category, g.labelFallback, options.lang),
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

function polarSectorPath(cx, cy, rInner, rOuter, startAngle, endAngle) {
  const x1 = cx + rOuter * Math.cos(startAngle);
  const y1 = cy + rOuter * Math.sin(startAngle);
  const x2 = cx + rOuter * Math.cos(endAngle);
  const y2 = cy + rOuter * Math.sin(endAngle);
  const x3 = cx + rInner * Math.cos(endAngle);
  const y3 = cy + rInner * Math.sin(endAngle);
  const x4 = cx + rInner * Math.cos(startAngle);
  const y4 = cy + rInner * Math.sin(startAngle);
  const largeArc = endAngle - startAngle > Math.PI ? 1 : 0;
  return [
    `M ${x1.toFixed(1)} ${y1.toFixed(1)}`,
    `A ${rOuter.toFixed(1)} ${rOuter.toFixed(1)} 0 ${largeArc} 1 ${x2.toFixed(1)} ${y2.toFixed(1)}`,
    `L ${x3.toFixed(1)} ${y3.toFixed(1)}`,
    `A ${rInner.toFixed(1)} ${rInner.toFixed(1)} 0 ${largeArc} 0 ${x4.toFixed(1)} ${y4.toFixed(1)}`,
    'Z'
  ].join(' ');
}

function buildRadarSvg(summary, activeCategory) {
  const { total, sectors } = summary;
  const cx = 120;
  const cy = 120;
  const rInner = 34;
  const rMax = 104;
  const maxShare = sectors.reduce((m, s) => Math.max(m, s.share), 0) || 1;
  const n = sectors.length || 1;
  const gap = n > 1 ? 0.045 : 0;
  const step = (Math.PI * 2) / n;

  const rings = [0.33, 0.66, 1].map(f => {
    const r = rInner + (rMax - rInner) * f;
    return `<circle cx="${cx}" cy="${cy}" r="${r.toFixed(1)}" class="radar-ring"></circle>`;
  }).join('');

  const wedges = sectors.map((sec, idx) => {
    const a0 = -Math.PI / 2 + idx * step + gap / 2;
    const a1 = -Math.PI / 2 + (idx + 1) * step - gap / 2;
    const ratio = Math.sqrt(sec.share / maxShare);
    const rOut = rInner + 16 + (rMax - rInner - 16) * ratio;
    const selected = activeCategory === sec.category;
    const dimmed = activeCategory && activeCategory !== 'all' && !selected;
    return `<path d="${polarSectorPath(cx, cy, rInner, rOut, a0, a1)}" fill="${sec.color}" class="radar-wedge${selected ? ' selected' : ''}${dimmed ? ' dimmed' : ''}" data-radar-cat="${esc(sec.category)}" tabindex="0" role="button" aria-label="${esc(sec.label)} ${sec.count}"><title>${esc(sec.label)}: ${sec.count} (${sec.sharePct}%)</title></path>`;
  }).join('');

  return `<svg class="radar-svg" viewBox="0 0 240 240" role="img" aria-label="${esc(t('radar.title'))}">
    ${rings}
    ${wedges}
    <circle cx="${cx}" cy="${cy}" r="${rInner - 2}" class="radar-hub"></circle>
    <text x="${cx}" y="${cy - 2}" text-anchor="middle" class="radar-hub-num">${total}</text>
    <text x="${cx}" y="${cy + 13}" text-anchor="middle" class="radar-hub-sub">${esc(t('radar.papersUnit'))}</text>
  </svg>`;
}

export function mountRadarDrawer(container, handlers = {}) {
  if (!container) return () => {};
  const onClick = event => {
    const closeBtn = event.target.closest('[data-radar-close]');
    if (closeBtn) {
      handlers.onClose?.();
      return;
    }
    const clearBtn = event.target.closest('[data-radar-clear]');
    if (clearBtn) {
      handlers.onSelectCategory?.('all');
      return;
    }
    const catEl = event.target.closest('[data-radar-cat]');
    if (catEl) {
      handlers.onSelectCategory?.(catEl.getAttribute('data-radar-cat'));
    }
  };
  const onKeyDown = event => {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    const catEl = event.target.closest('[data-radar-cat]');
    if (!catEl) return;
    event.preventDefault();
    handlers.onSelectCategory?.(catEl.getAttribute('data-radar-cat'));
  };
  container.addEventListener('click', onClick);
  container.addEventListener('keydown', onKeyDown);
  return () => {
    container.removeEventListener('click', onClick);
    container.removeEventListener('keydown', onKeyDown);
  };
}

export function renderRadarDrawer(container, { open, papers, anchorDate, activeCategory, lang }) {
  if (!container) return;
  if (!open) {
    container.hidden = true;
    if (container.innerHTML) container.innerHTML = '';
    return;
  }
  container.hidden = false;
  const summary = aggregateTrends(papers, { anchorDate, lang });
  const hasFilter = Boolean(activeCategory && activeCategory !== 'all');

  if (summary.total === 0) {
    container.innerHTML = `<div class="radar-shell">
      <div class="radar-head">
        <div><h2>${esc(t('radar.title'))}</h2><p>${esc(t('radar.subtitle'))}</p></div>
        <button type="button" class="cap-btn" data-radar-close>${esc(t('radar.close'))}</button>
      </div>
      <p class="radar-empty">${esc(t('radar.empty'))}</p>
    </div>`;
    return;
  }

  const maxCount = summary.sectors[0]?.count || 1;
  const rows = summary.sectors.map(sec => {
    const active = activeCategory === sec.category;
    const widthPct = Math.max(4, Math.round((sec.count / maxCount) * 100));
    const arrow = sec.momentum === 'up' ? '↑' : (sec.momentum === 'down' ? '↓' : '→');
    return `<button type="button" class="radar-row${active ? ' active' : ''}" data-radar-cat="${esc(sec.category)}" aria-pressed="${active}">
      <span class="radar-swatch" style="background:${sec.color}"></span>
      <span class="radar-row-main">
        <span class="radar-row-top">
          <strong>${esc(sec.label)}</strong>
          <em>${sec.count} ${esc(t('radar.papersUnit'))} · ${sec.sharePct}%</em>
        </span>
        <span class="radar-bar-track"><i style="width:${widthPct}%;background:${sec.color}"></i></span>
        <span class="radar-row-meta">
          <span>${esc(t('radar.avgScore', { n: sec.avgScore }))}</span>
          <span>${esc(t('radar.curatedCount', { n: sec.curatedCount }))}</span>
          <span class="momentum-${sec.momentum}">${esc(t('radar.recent7d', { n: sec.recent7d }))} ${arrow}</span>
        </span>
      </span>
    </button>`;
  }).join('');

  container.innerHTML = `<div class="radar-shell">
    <div class="radar-head">
      <div>
        <h2>${esc(t('radar.title'))}</h2>
        <p>${esc(t('radar.subtitle'))}</p>
      </div>
      <div class="radar-head-actions">
        <span class="radar-total-pill">${esc(t('radar.total', { n: summary.total }))}</span>
        ${hasFilter ? `<button type="button" class="cap-btn" data-radar-clear>${esc(t('radar.clearFilter'))}</button>` : ''}
        <button type="button" class="cap-btn" data-radar-close>${esc(t('radar.close'))}</button>
      </div>
    </div>
    <div class="radar-body">
      <div class="radar-polar">${buildRadarSvg(summary, activeCategory)}</div>
      <div class="radar-bars">${rows}</div>
    </div>
  </div>`;
}
