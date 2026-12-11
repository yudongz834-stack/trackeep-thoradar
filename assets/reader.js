import { t, categoryLabel, jcatLabel } from './i18n.js';

export const ROW_HEIGHT = 88;
const OVERSCAN = 4;

export function esc(v) {
  return String(v ?? '').replace(/[&<>'"]/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
  }[c]));
}

export function safeHttpsUrl(value) {
  const s = String(value || '').trim();
  return /^https?:\/\//i.test(s) ? s : '';
}

export function displayTitle(paper, lang = 'zh') {
  if (!paper) return '—';
  const zh = typeof paper.title_zh === 'string' ? paper.title_zh.trim() : '';
  const en = typeof paper.title_en === 'string' ? paper.title_en.trim() : '';
  if (lang === 'en') return en || zh || '—';
  return zh || en || '—';
}

export function isPausedPaper(paper, detail = null) {
  if (paper?.paused === true || detail?.paused === true) return true;
  const kind = detail?.status?.kind || paper?.status_kind || 'ok';
  if (kind === 'retracted' || kind === 'concern') return true;
  if (kind === 'corrected') {
    const known = detail?.status ? detail.status.impact_known === true : false;
    return !known;
  }
  return false;
}

export function resolveStatusMeta(paper, detail = null, lang = 'zh') {
  const kind = detail?.status?.kind || paper?.status_kind || 'ok';
  const paused = isPausedPaper(paper, detail);
  let labelKey = 'status.ok';
  if (kind === 'retracted') labelKey = 'status.retracted';
  else if (kind === 'concern') labelKey = 'status.concern';
  else if (kind === 'corrected') labelKey = paused ? 'status.corrected' : 'status.correctedOk';

  const noteZh = detail?.status?.note || paper?.status_note || '';
  const noteEn = paper?.status_note_en || '';
  const note = lang === 'en' ? (noteEn || noteZh) : (noteZh || noteEn);
  return {
    kind,
    paused,
    label: t(labelKey, null, lang),
    note,
    noticeUrl: safeHttpsUrl(detail?.notice_url || '')
  };
}

export function buildDetailModel(paper, detail = null, lang = 'zh') {
  if (!paper) return null;
  const status = resolveStatusMeta(paper, detail, lang);
  const title = displayTitle(paper, lang);
  const titleEn = typeof paper.title_en === 'string' ? paper.title_en.trim() : '';
  const originalTitle = lang === 'zh' && titleEn && titleEn !== title ? titleEn : '';

  const absZh = typeof detail?.abstract_zh === 'string' ? detail.abstract_zh.trim() : '';
  const absEn = typeof detail?.abstract_en === 'string' ? detail.abstract_en.trim() : '';
  const abstract = lang === 'en' ? (absEn || absZh) : (absZh || absEn);

  const sections = [];
  if (!status.paused && detail) {
    const suffix = lang === 'en' ? '_en' : '_zh';
    const defs = [
      ['pico_p', 'detail.picoP'],
      ['pico_ic', 'detail.picoIc'],
      ['results', 'detail.results'],
      ['conclusion', 'detail.conclusion']
    ];
    for (const [base, key] of defs) {
      const val = typeof detail[base + suffix] === 'string' ? detail[base + suffix].trim() : '';
      if (val) {
        sections.push({ key: base, label: t(key, null, lang), text: val });
      }
    }
  }

  const doi = typeof detail?.doi === 'string' ? detail.doi.trim() : '';
  const studyType = lang === 'en'
    ? (paper.study_type_en || paper.study_type_zh || '')
    : (paper.study_type_zh || paper.study_type_en || '');
  const zone = lang === 'en'
    ? (paper.zone_en || paper.zone_zh || '')
    : (paper.zone_zh || paper.zone_en || '');

  return {
    id: paper.id,
    pmid: paper.pmid || '',
    paused: status.paused,
    status,
    title,
    originalTitle,
    abstract,
    sections,
    studyType,
    zone,
    paperUrl: safeHttpsUrl(detail?.url || (paper.pmid ? `https://pubmed.ncbi.nlm.nih.gov/${paper.pmid}/` : '')),
    doiUrl: doi ? `https://doi.org/${encodeURIComponent(doi)}` : '',
    trialUrl: safeHttpsUrl(detail?.trial_url || (paper.nct_id ? `https://clinicaltrials.gov/study/${encodeURIComponent(paper.nct_id)}` : '')),
    authors: detail?.authors || '',
    affiliation: detail?.affiliation_highlight || ''
  };
}

export class VirtualList {
  constructor({ viewport, spacer, itemsHost, emptyEl, onSelect }) {
    this.viewport = viewport;
    this.spacer = spacer;
    this.itemsHost = itemsHost;
    this.emptyEl = emptyEl;
    this.onSelect = onSelect;
    this.items = [];
    this.selectedId = null;
    this.readSet = new Set();
    this.lang = 'zh';
    this.pool = [];
    this.lastStart = -1;
    this.lastEnd = -1;
    this._raf = 0;

    this._onScroll = () => {
      if (this._raf) return;
      this._raf = requestAnimationFrame(() => {
        this._raf = 0;
        this._renderWindow(false);
      });
    };
    this._onClick = event => {
      const row = event.target.closest('.vrow');
      if (!row) return;
      const id = row.dataset.id;
      if (id) this.onSelect?.(id);
    };
    this.viewport.addEventListener('scroll', this._onScroll, { passive: true });
    this.itemsHost.addEventListener('click', this._onClick);
  }

  _ensurePool(size) {
    while (this.pool.length < size) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'vrow';
      btn.setAttribute('role', 'option');
      btn.innerHTML = `
        <span class="vrow-rank"></span>
        <span class="vrow-main">
          <strong class="vrow-title"></strong>
          <span class="vrow-meta">
            <span class="vrow-journal"></span>
            <span class="vrow-date"></span>
            <span class="vrow-badges"></span>
          </span>
        </span>
        <span class="vrow-side">
          <b class="vrow-score"></b>
          <em class="vrow-tier"></em>
        </span>
      `;
      this.pool.push({
        el: btn,
        rankEl: btn.querySelector('.vrow-rank'),
        titleEl: btn.querySelector('.vrow-title'),
        journalEl: btn.querySelector('.vrow-journal'),
        dateEl: btn.querySelector('.vrow-date'),
        badgesEl: btn.querySelector('.vrow-badges'),
        scoreEl: btn.querySelector('.vrow-score'),
        tierEl: btn.querySelector('.vrow-tier')
      });
      this.itemsHost.appendChild(btn);
    }
    while (this.pool.length > size) {
      const removed = this.pool.pop();
      removed.el.remove();
    }
  }

  _bindRow(slot, paper, index) {
    const el = slot.el;
    const isSel = paper.id === this.selectedId;
    const isRead = this.readSet.has(paper.id);
    const isPaused = paper.paused === true;

    el.dataset.id = paper.id;
    el.dataset.index = String(index);
    el.setAttribute('aria-selected', isSel ? 'true' : 'false');
    el.classList.toggle('selected', isSel);
    el.classList.toggle('read', isRead);
    el.classList.toggle('paused', isPaused);

    slot.rankEl.textContent = String(index + 1).padStart(2, '0');
    slot.titleEl.textContent = displayTitle(paper, this.lang);
    slot.journalEl.textContent = paper.journal_abbr || paper.journal_full || '—';
    slot.dateEl.textContent = paper.briefing_date || '—';
    slot.scoreEl.textContent = Number.isFinite(Number(paper.score_total)) ? String(paper.score_total) : '—';
    slot.tierEl.textContent = paper.tier || '—';
    slot.tierEl.dataset.tier = String(paper.tier || '').toUpperCase();

    let badges = '';
    if (isPaused) badges += `<span class="vbadge warn">${esc(t('list.pausedBadge', null, this.lang))}</span>`;
    if (paper.curated) badges += `<span class="vbadge curated">${esc(t('list.curatedBadge', null, this.lang))}</span>`;
    if (paper.nct_id) badges += `<span class="vbadge nct">${esc(paper.nct_id)}</span>`;
    if (slot.badgesEl._lastHtml !== badges) {
      slot.badgesEl.innerHTML = badges;
      slot.badgesEl._lastHtml = badges;
    }
  }

  _renderWindow(forceBind = false) {
    const total = this.items.length;
    if (total === 0) {
      this.spacer.style.height = '0px';
      this.itemsHost.style.transform = 'translateY(0px)';
      this._ensurePool(0);
      this.emptyEl.hidden = false;
      this.lastStart = -1;
      this.lastEnd = -1;
      return;
    }
    this.emptyEl.hidden = true;
    this.spacer.style.height = `${total * ROW_HEIGHT}px`;

    const viewH = this.viewport.clientHeight || 600;
    const scrollTop = this.viewport.scrollTop || 0;
    const visibleCount = Math.max(1, Math.ceil(viewH / ROW_HEIGHT));
    const start = Math.max(0, Math.floor(scrollTop / ROW_HEIGHT) - OVERSCAN);
    const end = Math.min(total, start + visibleCount + OVERSCAN * 2);
    const count = end - start;

    if (!forceBind && start === this.lastStart && end === this.lastEnd) return;
    this.lastStart = start;
    this.lastEnd = end;
    this.itemsHost.style.transform = `translateY(${start * ROW_HEIGHT}px)`;
    this._ensurePool(count);

    for (let i = 0; i < count; i++) {
      this._bindRow(this.pool[i], this.items[start + i], start + i);
    }
  }

  setItems(items, { resetScroll = false } = {}) {
    this.items = Array.isArray(items) ? items : [];
    if (resetScroll) this.viewport.scrollTop = 0;
    this._renderWindow(true);
  }

  updateStates({ selectedId, readSet, lang }) {
    if (selectedId !== undefined) this.selectedId = selectedId;
    if (readSet !== undefined) this.readSet = readSet;
    if (lang !== undefined) this.lang = lang;
    // Targeted DOM update on currently mounted rows only; preserves scrollTop.
    for (let i = 0; i < this.pool.length; i++) {
      const slot = this.pool[i];
      const idx = Number(slot.el.dataset.index);
      if (Number.isInteger(idx) && idx >= 0 && idx < this.items.length) {
        this._bindRow(slot, this.items[idx], idx);
      }
    }
  }

  scrollToIndex(index) {
    if (index < 0 || index >= this.items.length) return;
    const top = index * ROW_HEIGHT;
    const bottom = top + ROW_HEIGHT;
    const viewTop = this.viewport.scrollTop;
    const viewH = this.viewport.clientHeight || 600;
    if (top < viewTop) {
      this.viewport.scrollTop = top;
    } else if (bottom > viewTop + viewH) {
      this.viewport.scrollTop = bottom - viewH;
    }
    this._renderWindow(false);
  }

  destroy() {
    if (this._raf) cancelAnimationFrame(this._raf);
    this.viewport.removeEventListener('scroll', this._onScroll);
    this.itemsHost.removeEventListener('click', this._onClick);
  }
}

export function renderDetailPane(container, {
  paper,
  detail,
  loading = false,
  error = false,
  index = 0,
  total = 0,
  isRead = false,
  lang = 'zh',
  deepReviewText = ''
}) {
  if (!container) return;
  if (!paper) {
    container.innerHTML = `<div class="detail-empty">${esc(t('detail.empty', null, lang))}</div>`;
    return;
  }

  const m = buildDetailModel(paper, detail, lang);
  const statusCls = m.status.kind === 'retracted'
    ? 'danger'
    : (m.status.kind === 'concern' || m.paused ? 'warn' : (m.status.kind === 'corrected' ? 'info' : 'ok'));

  const scoreVal = Number(paper.score_total);
  const scorePct = Number.isFinite(scoreVal) ? Math.max(0, Math.min(100, scoreVal)) : 0;

  let bodyMarkup = '';
  if (loading && !detail) {
    bodyMarkup = `<div class="detail-loading">${esc(t('detail.loading', null, lang))}</div>`;
  } else if (error && !detail) {
    bodyMarkup = `<div class="detail-error"><p>${esc(t('detail.loadFail', null, lang))}</p><button type="button" class="cap-btn" data-detail-retry>${esc(t('detail.retry', null, lang))}</button></div>`;
  } else {
    const absText = m.abstract || t('detail.abstractEmpty', null, lang);
    const interpHtml = m.paused
      ? `<div class="paused-card" role="alert">
          <strong>${esc(t('detail.pausedTitle', null, lang))}</strong>
          <p>${esc(m.status.note || t('detail.pausedBody', null, lang))}</p>
          ${m.status.noticeUrl ? `<a class="action-btn" href="${esc(m.status.noticeUrl)}" target="_blank" rel="noopener">${esc(t('detail.noticeLink', null, lang))}</a>` : ''}
        </div>`
      : m.sections.map(sec => `
          <section class="interp-block" data-section="${esc(sec.key)}">
            <h3>${esc(sec.label)}</h3>
            <p>${esc(sec.text)}</p>
          </section>`).join('');

    const deepHtml = deepReviewText
      ? `<section class="interp-block deep-review-block"><h3>${esc(t('detail.deepLabel', null, lang))}</h3><p>${esc(deepReviewText)}</p></section>`
      : `<div class="deep-trigger-row"><button type="button" class="cap-btn" data-deep-review>${esc(t('detail.deepBtn', null, lang))}</button></div>`;

    bodyMarkup = `
      <div class="detail-interp">
        ${interpHtml}
      </div>
      ${deepHtml}
      <section class="detail-abstract">
        <h3>${esc(t('detail.abstract', null, lang))}</h3>
        <p>${esc(absText)}</p>
      </section>
    `;
  }

  container.innerHTML = `<div class="detail-card${m.paused ? ' is-paused' : ''}">
    <div class="detail-top">
      <span class="detail-pos">#${String(index + 1).padStart(2, '0')} / ${total}</span>
      <span class="status-pill ${statusCls}">${esc(m.status.label)}</span>
    </div>

    ${m.status.note && !m.paused ? `<div class="notice-inline">${esc(m.status.note)}${m.status.noticeUrl ? ` <a href="${esc(m.status.noticeUrl)}" target="_blank" rel="noopener">${esc(t('detail.noticeLink', null, lang))}</a>` : ''}</div>` : ''}

    <div class="detail-journal-row">
      <div>
        <div class="detail-journal-name">${esc(paper.journal_full || paper.journal_abbr || '—')}</div>
        <div class="detail-journal-sub">${esc(paper.journal_abbr || '—')} · ${esc(paper.pub_date || paper.briefing_date || '—')} · Tier ${esc(paper.tier || '—')} · IF ${esc(paper.if_val ?? '—')}${m.zone ? ` · ${esc(m.zone)}` : ''}</div>
      </div>
      <div class="score-badge">
        <b>${esc(Number.isFinite(scoreVal) ? scoreVal : '—')}</b>
        <small>${esc(t('detail.score', null, lang))}</small>
        <i class="score-bar"><span style="width:${scorePct}%"></span></i>
      </div>
    </div>

    <h1 class="detail-title">${esc(m.title)}</h1>
    ${m.originalTitle ? `<details class="orig-title"><summary>${esc(t('detail.originalTitle', null, lang))}</summary><p>${esc(m.originalTitle)}</p></details>` : ''}

    <div class="detail-badges">
      <span class="dbadge accent">${esc(categoryLabel(paper.category, paper.category_label, lang))}</span>
      ${m.studyType ? `<span class="dbadge">${esc(m.studyType)}</span>` : ''}
      ${paper.curated ? `<span class="dbadge curated">${esc(t('list.curatedBadge', null, lang))}</span>` : ''}
      ${paper.nct_id ? `<span class="dbadge">${esc(paper.nct_id)}</span>` : ''}
      ${m.paused ? `<span class="dbadge warn">${esc(t('list.pausedBadge', null, lang))}</span>` : ''}
    </div>

    ${bodyMarkup}

    <div class="detail-actions">
      ${m.paperUrl ? `<a class="action-btn primary" href="${esc(m.paperUrl)}" target="_blank" rel="noopener">${esc(t('detail.openPubmed', null, lang))}</a>` : ''}
      ${m.doiUrl ? `<a class="action-btn" href="${esc(m.doiUrl)}" target="_blank" rel="noopener">${esc(t('detail.openDoi', null, lang))}</a>` : ''}
      ${m.trialUrl && paper.nct_id ? `<a class="action-btn" href="${esc(m.trialUrl)}" target="_blank" rel="noopener">${esc(t('detail.openTrial', { nct: paper.nct_id }, lang))}</a>` : ''}
      <button type="button" class="action-btn${isRead ? ' marked' : ''}" data-mark-read>${esc(t(isRead ? 'detail.markedRead' : 'detail.markRead', null, lang))}</button>
    </div>

    <details class="detail-meta-fold">
      <summary>${esc(t('detail.metaTitle', null, lang))}</summary>
      <div class="meta-grid">
        <div><small>PMID</small><b>${esc(paper.pmid || '—')}</b></div>
        <div><small>${esc(t('detail.briefDate', null, lang))}</small><b>${esc(paper.briefing_date || '—')}</b></div>
        <div><small>${esc(t('detail.pubDate', null, lang))}</small><b>${esc(paper.pub_date || '—')}</b></div>
        <div><small>${esc(t('detail.tier', null, lang))}</small><b>${esc(paper.tier || '—')}${paper.tier_scheme ? ` (${esc(paper.tier_scheme)})` : ''}</b></div>
        <div><small>${esc(t('detail.ifVal', null, lang))}</small><b>${esc(paper.if_val ?? '—')}</b></div>
        <div><small>${esc(t('detail.jcat', null, lang))}</small><b>${esc(jcatLabel(paper.jcat, lang))}</b></div>
        <div><small>${esc(t('detail.curated', null, lang))}</small><b>${esc(t(paper.curated ? 'detail.yes' : 'detail.no', null, lang))}</b></div>
        ${m.authors ? `<div class="meta-wide"><small>${esc(t('detail.authors', null, lang))}</small><b>${esc(m.authors)}</b></div>` : ''}
        ${m.affiliation ? `<div class="meta-wide"><small>${esc(t('detail.affil', null, lang))}</small><b>${esc(m.affiliation)}</b></div>` : ''}
      </div>
    </details>

    <div class="detail-nav">
      <button type="button" class="nav-btn" data-nav-step="-1" ${index <= 0 ? 'disabled' : ''}>${esc(t('detail.prev', null, lang))}</button>
      <span>${index + 1} / ${total}</span>
      <button type="button" class="nav-btn" data-nav-step="1" ${index >= total - 1 ? 'disabled' : ''}>${esc(t('detail.next', null, lang))}</button>
    </div>
  </div>`;
}
