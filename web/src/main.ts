import { clearAllCaches, loadSavedPrefs, savePrefs } from './cache';
import { CEDH_PRESETS, CEDH_PRESET_BY_ID, POD_LINEUPS } from './cedh-presets';
import {
  extractArchidektDeckId,
  fetchArchidektParsed,
  fetchSpellbookVariants,
  resolveCardListOrThrow,
  resolveScryfallCards,
} from './data-sources';
import { renderDocsView } from './docs-view';
import { initResponsiveNavbar } from './navbar';
import { COMMANDER_TOOLS } from './tools';
import { DEFAULT_TURNS_BY_BRACKET } from './types';
import type {
  BracketCriterionResult,
  ParsedDeckInput,
  PodResultPayload,
  SimMetricDelta,
  SimResultPayload,
  SimulationReport,
} from './types';

function byId<T extends HTMLElement>(id: string): T {
  const el = document.getElementById(id);
  if (!el) throw new Error(`Missing required element #${id}`);
  return el as T;
}

function escapeHtml(raw: string): string {
  return raw
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

let toastTimer: number | null = null;
function showToast(msg: string, isError = false): void {
  const toast = byId<HTMLElement>('toast');
  toast.textContent = msg;
  toast.classList.toggle('is-error', isError);
  toast.hidden = false;
  if (toastTimer !== null) window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => {
    toast.hidden = true;
  }, 3800);
}

/* ------------------------------------------------------------------ */
/* Navigation & Client-Side Routing                                   */
/* ------------------------------------------------------------------ */
function renderNavbar(): void {
  const menu = byId<HTMLElement>('site-menu');
  const footerLinks = byId<HTMLElement>('footer-links');

  const navItems: Array<{ label: string; href: string; external: boolean }> = [
    { label: 'Hub', href: '/', external: false },
    ...COMMANDER_TOOLS.map((t) => ({
      label: t.navLabel,
      href: t.href,
      external: t.external,
    })),
  ];

  menu.innerHTML = navItems
    .map((item) => {
      if (item.external) {
        return `<li><a href="${escapeHtml(item.href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.label)} <span class="ext-glyph" aria-hidden="true">&#8599;</span></a></li>`;
      }
      return `<li><a href="${escapeHtml(item.href)}" data-spa-link>${escapeHtml(item.label)}</a></li>`;
    })
    .join('');

  footerLinks.innerHTML = [
    `<a href="https://github.com/efaj/commander-sim" target="_blank" rel="noopener noreferrer">Source on GitHub</a>`,
    ...COMMANDER_TOOLS.filter((t) => t.external).map(
      (t) => `<a href="${escapeHtml(t.href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(t.title)}</a>`,
    ),
  ].join('');
}

function renderHubCards(): void {
  const grid = byId<HTMLElement>('tools-grid');
  grid.innerHTML = COMMANDER_TOOLS.map((tool) => {
    const linkAttrs = tool.external
      ? `href="${escapeHtml(tool.href)}" target="_blank" rel="noopener noreferrer"`
      : `href="${escapeHtml(tool.href)}" data-spa-link`;
    const glyph = tool.external ? ' <span aria-hidden="true">&#8599;</span>' : '';
    const highlights = tool.highlights.map((h) => `<li>${escapeHtml(h)}</li>`).join('');
    return `
      <article class="tool-card">
        <div><span class="sim-chip">${escapeHtml(tool.badge)}</span></div>
        <h2>${escapeHtml(tool.title)}</h2>
        <p>${escapeHtml(tool.description)}</p>
        <ul class="tool-highlights">${highlights}</ul>
        <div class="tool-card-footer">
          <a class="btn ${tool.external ? '' : 'btn-primary'}" ${linkAttrs}>${escapeHtml(tool.ctaLabel)}${glyph}</a>
        </div>
      </article>
    `;
  }).join('');
}

function normalizePath(pathname: string): '/' | '/simulator' | '/how-it-works' {
  const cleaned = pathname.replace(/\/+$/, '') || '/';
  if (cleaned === '/simulator') return '/simulator';
  if (cleaned === '/how-it-works') return '/how-it-works';
  return '/';
}

function applyRoute(pathname: string): void {
  const route = normalizePath(pathname);
  const isSim = route === '/simulator';
  const isDocs = route === '/how-it-works';
  byId<HTMLElement>('view-hub').hidden = isSim || isDocs;
  byId<HTMLElement>('view-simulator').hidden = !isSim;
  byId<HTMLElement>('view-docs').hidden = !isDocs;
  if (isDocs) {
    renderDocsView(byId<HTMLElement>('docs-content'));
    document.title = 'How the Simulator & Parser Work — commander.efaj.top';
  } else if (isSim) {
    document.title = 'Commander Deck Simulator — commander.efaj.top';
  } else {
    document.title = 'Commander Tools Hub — commander.efaj.top';
  }

  const links = document.querySelectorAll<HTMLAnchorElement>('#site-menu a[data-spa-link]');
  for (const a of links) {
    const href = normalizePath(a.getAttribute('href') || '/');
    if (href === route) {
      a.setAttribute('aria-current', 'page');
    } else {
      a.removeAttribute('aria-current');
    }
  }
}

function navigate(href: string): void {
  const url = new URL(href, window.location.origin);
  const target = `${url.pathname}${url.hash}`;
  if (window.location.pathname !== url.pathname || window.location.hash !== url.hash) {
    window.history.pushState({}, '', target);
  }
  applyRoute(url.pathname);
  const menu = document.getElementById('site-menu');
  if (menu && typeof menu.hidePopover === 'function') {
    try {
      if (menu.matches(':popover-open')) menu.hidePopover();
    } catch {
      // Ignore if not currently a popover.
    }
  }
  if (url.hash) {
    const el = document.getElementById(url.hash.slice(1));
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
      return;
    }
  }
  window.scrollTo({ top: 0, behavior: 'auto' });
}

/* ------------------------------------------------------------------ */
/* Pyodide Web Worker Manager                                         */
/* ------------------------------------------------------------------ */
let worker: Worker | null = null;
let workerSeq = 1;
const workerPending = new Map<
  number,
  { resolve: (data: unknown) => void; reject: (err: Error) => void }
>();
let activeAbort: AbortController | null = null;
let lastResult: SimResultPayload | null = null;
let isTurnsCustom = false;

function defaultTurnsForBracket(bracket: number): number {
  return DEFAULT_TURNS_BY_BRACKET[bracket] ?? 12;
}

function syncTurnsHint(): void {
  const bracket = Number.parseInt(byId<HTMLSelectElement>('sim-bracket').value, 10) || 3;
  const def = defaultTurnsForBracket(bracket);
  const input = byId<HTMLInputElement>('sim-turns');
  const val = Number.parseInt(input.value, 10);
  const hint = byId<HTMLElement>('sim-turns-hint');
  if (!isTurnsCustom || val === def) {
    hint.textContent = `Bracket ${bracket} default: ${def} turns (4\u201324)`;
  } else {
    hint.textContent = `Custom override (Bracket ${bracket} default: ${def} turns)`;
  }
}

function resetWorker(): void {
  if (worker) {
    worker.terminate();
    worker = null;
  }
  for (const [, p] of workerPending) {
    p.reject(new DOMException('Simulation cancelled.', 'AbortError'));
  }
  workerPending.clear();
}

function ensureWorker(): Worker {
  if (worker) return worker;
  worker = new Worker(new URL('./sim-worker.ts', import.meta.url), { type: 'module' });
  worker.addEventListener('message', (event: MessageEvent) => {
    const msg = event.data as
      | { type: 'status'; message: string }
      | { id: number; type: 'result'; data: unknown }
      | { id: number; type: 'error'; error: string };
    if (msg.type === 'status') {
      setStatus(msg.message, 'running');
      return;
    }
    const entry = workerPending.get(msg.id);
    if (!entry) return;
    workerPending.delete(msg.id);
    if (msg.type === 'error') {
      entry.reject(new Error(msg.error));
    } else {
      entry.resolve(msg.data);
    }
  });
  worker.addEventListener('error', (event) => {
    const err = new Error(event.message || 'Web Worker crashed.');
    for (const [, p] of workerPending) p.reject(err);
    workerPending.clear();
    worker = null;
  });
  return worker;
}

function callWorker<T>(
  msg:
    | { type: 'init' }
    | { type: 'parse'; text: string }
    | { type: 'simulate'; payloadJson: string }
    | { type: 'simulate_pod'; payloadJson: string },
): Promise<T> {
  const w = ensureWorker();
  const id = workerSeq++;
  return new Promise<T>((resolve, reject) => {
    workerPending.set(id, {
      resolve: (data) => resolve(data as T),
      reject,
    });
    w.postMessage({ id, ...msg });
  });
}

/* ------------------------------------------------------------------ */
/* Simulator UI Helpers                                               */
/* ------------------------------------------------------------------ */
function setStatus(text: string, mode: 'idle' | 'running' | 'error'): void {
  const strip = byId<HTMLElement>('sim-status-strip');
  const textEl = byId<HTMLElement>('sim-status-text');
  const prog = byId<HTMLProgressElement>('sim-progress');
  const cancelBtn = byId<HTMLButtonElement>('cancel-sim-btn');
  const runBtn = byId<HTMLButtonElement>('run-sim-btn');

  if (mode === 'idle') {
    strip.hidden = true;
    strip.classList.remove('is-error');
    runBtn.disabled = false;
    return;
  }

  strip.hidden = false;
  strip.classList.toggle('is-error', mode === 'error');
  textEl.textContent = text;
  prog.hidden = mode === 'error';
  cancelBtn.hidden = mode === 'error';
  runBtn.disabled = mode === 'running';
}

function getSimMode(): 'single' | 'pod' {
  const checked = document.querySelector<HTMLInputElement>('input[name="sim_mode"]:checked');
  return checked?.value === 'pod' ? 'pod' : 'single';
}

function setSimMode(mode: 'single' | 'pod'): void {
  const radio = document.querySelector<HTMLInputElement>(`input[name="sim_mode"][value="${mode}"]`);
  if (radio) radio.checked = true;
  syncModeVisibility();
}

function syncModeVisibility(): void {
  const isPod = getSimMode() === 'pod';
  byId<HTMLElement>('sim-pod-opponents-card').hidden = !isPod;
  byId<HTMLButtonElement>('sim-copy-prompt-btn').hidden = isPod;
  byId<HTMLElement>('sim-prompt-preview-details').hidden = isPod;
  const btn = byId<HTMLButtonElement>('run-sim-btn');
  btn.textContent = isPod ? 'Run 4-Seat Pod Simulation' : 'Run Simulation';
  for (const seat of [2, 3, 4] as const) {
    const sel = byId<HTMLSelectElement>(`sim-pod-seat-${seat}-select`);
    const ta = byId<HTMLTextAreaElement>(`sim-pod-seat-${seat}-text`);
    ta.hidden = sel.value !== 'custom';
  }
}

function populatePodSelects(): void {
  const seat1Sel = byId<HTMLSelectElement>('sim-seat1-preset');
  seat1Sel.innerHTML =
    '<option value="">Load cEDH Preset\u2026</option>' +
    CEDH_PRESETS.map(
      (p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.shortLabel)} — ${escapeHtml(p.archetype)}</option>`,
    ).join('');

  const defaults: Record<2 | 3 | 4, string> = { 2: 'blue_farm', 3: 'kinnan', 4: 'tivit' };
  for (const seat of [2, 3, 4] as const) {
    const sel = byId<HTMLSelectElement>(`sim-pod-seat-${seat}-select`);
    sel.innerHTML =
      CEDH_PRESETS.map(
        (p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)}</option>`,
      ).join('') + '<option value="custom">Custom Decklist / Archidekt URL</option>';
    sel.value = defaults[seat];
  }
}

function syncCompareVisibility(): void {
  const enabled = byId<HTMLInputElement>('sim-enable-b').checked;
  byId<HTMLElement>('sim-source-b-card').hidden = !enabled;
  byId<HTMLElement>('sim-sources-grid').classList.toggle('has-b', enabled);
}

function persistPrefs(): void {
  savePrefs({
    mode: getSimMode(),
    deckA: byId<HTMLTextAreaElement>('sim-source-a').value,
    deckB: byId<HTMLTextAreaElement>('sim-source-b').value,
    enableB: byId<HTMLInputElement>('sim-enable-b').checked,
    bracket: byId<HTMLSelectElement>('sim-bracket').value,
    runs: byId<HTMLSelectElement>('sim-runs').value,
    turns: byId<HTMLInputElement>('sim-turns').value,
    turnsCustom: isTurnsCustom,
    goal: byId<HTMLSelectElement>('sim-goal').value,
    mustKeep: byId<HTMLTextAreaElement>('sim-must-keep').value,
    constraints: byId<HTMLInputElement>('sim-constraints').value,
    oppSpeed: byId<HTMLSelectElement>('sim-opp-speed').value,
    cmdrDisrupt: byId<HTMLInputElement>('sim-cmdr-disrupt').value,
    seed: byId<HTMLInputElement>('sim-seed').value,
    podSeat2Preset: byId<HTMLSelectElement>('sim-pod-seat-2-select').value,
    podSeat3Preset: byId<HTMLSelectElement>('sim-pod-seat-3-select').value,
    podSeat4Preset: byId<HTMLSelectElement>('sim-pod-seat-4-select').value,
    podSeat2Text: byId<HTMLTextAreaElement>('sim-pod-seat-2-text').value,
    podSeat3Text: byId<HTMLTextAreaElement>('sim-pod-seat-3-text').value,
    podSeat4Text: byId<HTMLTextAreaElement>('sim-pod-seat-4-text').value,
  });
}

function restorePrefs(): void {
  const p = loadSavedPrefs();
  if (p.deckA) byId<HTMLTextAreaElement>('sim-source-a').value = p.deckA;
  if (p.deckB) byId<HTMLTextAreaElement>('sim-source-b').value = p.deckB;
  if (typeof p.enableB === 'boolean') byId<HTMLInputElement>('sim-enable-b').checked = p.enableB;
  if (p.bracket) byId<HTMLSelectElement>('sim-bracket').value = p.bracket;
  if (p.runs) byId<HTMLSelectElement>('sim-runs').value = p.runs;
  const bVal = Number.parseInt(byId<HTMLSelectElement>('sim-bracket').value, 10) || 3;
  const defTurns = defaultTurnsForBracket(bVal);
  if (p.turnsCustom && p.turns && Number.isFinite(Number.parseInt(p.turns, 10))) {
    byId<HTMLInputElement>('sim-turns').value = p.turns;
    isTurnsCustom = Number.parseInt(p.turns, 10) !== defTurns;
  } else {
    byId<HTMLInputElement>('sim-turns').value = String(defTurns);
    isTurnsCustom = false;
  }
  syncTurnsHint();
  if (p.goal) byId<HTMLSelectElement>('sim-goal').value = p.goal;
  if (p.mustKeep) byId<HTMLTextAreaElement>('sim-must-keep').value = p.mustKeep;
  if (p.constraints) byId<HTMLInputElement>('sim-constraints').value = p.constraints;
  if (p.oppSpeed) byId<HTMLSelectElement>('sim-opp-speed').value = p.oppSpeed;
  if (p.cmdrDisrupt) byId<HTMLInputElement>('sim-cmdr-disrupt').value = p.cmdrDisrupt;
  if (p.seed) byId<HTMLInputElement>('sim-seed').value = p.seed;
  if (p.podSeat2Preset) byId<HTMLSelectElement>('sim-pod-seat-2-select').value = p.podSeat2Preset;
  if (p.podSeat3Preset) byId<HTMLSelectElement>('sim-pod-seat-3-select').value = p.podSeat3Preset;
  if (p.podSeat4Preset) byId<HTMLSelectElement>('sim-pod-seat-4-select').value = p.podSeat4Preset;
  if (p.podSeat2Text) byId<HTMLTextAreaElement>('sim-pod-seat-2-text').value = p.podSeat2Text;
  if (p.podSeat3Text) byId<HTMLTextAreaElement>('sim-pod-seat-3-text').value = p.podSeat3Text;
  if (p.podSeat4Text) byId<HTMLTextAreaElement>('sim-pod-seat-4-text').value = p.podSeat4Text;
  if (p.mode === 'pod') setSimMode('pod');
  syncCompareVisibility();
  syncModeVisibility();
}

function formatVal(val: number, suffix = '', prec = 1): string {
  if (!Number.isFinite(val)) return '—';
  return `${prec === 0 ? Math.round(val).toString() : val.toFixed(prec)}${suffix}`;
}

function renderDelta(d: SimMetricDelta | undefined, suffix = '', prec = 1): string {
  if (!d) return '';
  if (d.delta === 0) return '<span class="sim-delta is-neutral">0</span>';
  const sign = d.delta > 0 ? '+' : '';
  const numStr = prec === 0 ? String(Math.round(d.delta)) : d.delta.toFixed(prec);
  const cls = d.improved === true ? 'is-good' : d.improved === false ? 'is-bad' : 'is-neutral';
  return `<span class="sim-delta ${cls}">${sign}${numStr}${suffix}</span>`;
}

function readMetric(r: SimulationReport, path: string): number {
  if (path === 'audit.land_total') return r.audit.land_count + r.audit.mdfc_land_count;
  if (path.startsWith('audit.')) {
    return Number((r.audit as unknown as Record<string, unknown>)[path.slice(6)] ?? 0);
  }
  return Number((r as unknown as Record<string, unknown>)[path] ?? 0);
}

function summarizeCriteriaBadge(criteria: BracketCriterionResult[], bracket: number): {
  html: string;
  stateClass: string;
} {
  if (criteria.length === 0) {
    return { html: '', stateClass: '' };
  }
  const passCount = criteria.filter((c) => c.status === 'pass').length;
  const failCount = criteria.filter((c) => c.status === 'fail').length;
  const cautionCount = criteria.filter((c) => c.status === 'caution').length;
  if (failCount > 0) {
    return {
      html: `<span class="sim-chip sim-chip-fail">${passCount}/${criteria.length} Met &middot; ${failCount} Exceed${failCount === 1 ? 's' : ''} Bracket ${bracket}</span>`,
      stateClass: 'is-has-fail',
    };
  }
  if (cautionCount > 0) {
    return {
      html: `<span class="sim-chip sim-chip-warn">${passCount}/${criteria.length} Met &middot; ${cautionCount} Rule 0 Heads-Up</span>`,
      stateClass: 'is-has-caution',
    };
  }
  return {
    html: `<span class="sim-chip sim-chip-pass">${passCount}/${criteria.length} Bracket ${bracket} Expectations Met</span>`,
    stateClass: 'is-all-pass',
  };
}

function renderCriteriaList(criteria: BracketCriterionResult[], compact = false): string {
  if (criteria.length === 0) {
    return '<span class="muted small">Run a simulation to evaluate each Bracket expectation with your deck&rsquo;s data.</span>';
  }
  return `<ul class="sim-criteria-list${compact ? ' is-compact' : ''}">${criteria
    .map((cr) => {
      const icon =
        cr.status === 'pass'
          ? '\u2713'
          : cr.status === 'fail'
            ? '\u26a0\ufe0f'
            : cr.status === 'caution'
              ? '\u25b2'
              : '\u2139\ufe0f';
      const chipCls =
        cr.status === 'pass'
          ? 'sim-chip-pass'
          : cr.status === 'fail'
            ? 'sim-chip-fail'
            : cr.status === 'caution'
              ? 'sim-chip-warn'
              : '';
      const sugg = cr.suggested_bracket
        ? ` <span class="sim-chip">Consider Bracket ${cr.suggested_bracket}</span>`
        : '';
      const expHtml = compact
        ? ''
        : `<div class="sim-criterion-expectation"><strong>Expectation:</strong> ${escapeHtml(cr.expectation)}</div>`;
      return `<li class="sim-criterion-card is-${escapeHtml(cr.status)}">
        <div class="sim-criterion-head">
          <strong>${escapeHtml(cr.criterion)}</strong>
          <span class="sim-chip-list">
            <span class="sim-chip ${chipCls}"><span aria-hidden="true">${icon}</span> ${escapeHtml(cr.verdict_label)}</span>
            ${sugg}
          </span>
        </div>
        ${expHtml}
        <div class="sim-criterion-evidence"><strong>Your data:</strong> ${escapeHtml(cr.evidence)}</div>
      </li>`;
    })
    .join('')}</ul>`;
}

function renderResults(payload: SimResultPayload): void {
  lastResult = payload;
  byId<HTMLElement>('sim-results-panel').hidden = false;
  byId<HTMLElement>('sim-pod-results-wrap').hidden = true;
  byId<HTMLElement>('sim-metrics-table-wrap').hidden = false;
  byId<HTMLElement>('sim-audit-details').hidden = false;
  byId<HTMLButtonElement>('sim-copy-prompt-btn').hidden = false;
  byId<HTMLElement>('sim-prompt-preview-details').hidden = false;

  const deckA = payload.deck_a;
  const deckB = payload.deck_b;
  const comp = payload.comparison;
  const primary = deckB ?? deckA;
  const rep = primary.report;
  const audit = rep.audit;
  const bracketLegal = audit.bracket_legal ?? audit.bracket_3_legal;
  const pfmCount = audit.permanent_fast_mana_gc_count ?? 0;

  const chips = [
    `<span class="sim-chip">${escapeHtml(payload.bracket_label)} &middot; ${payload.runs.toLocaleString()} games &middot; ${payload.turns}T horizon</span>`,
    bracketLegal
      ? `<span class="sim-chip sim-chip-pass">Bracket ${rep.bracket} Legal</span>`
      : `<span class="sim-chip sim-chip-fail">Bracket ${rep.bracket} Ineligible</span>`,
    `<span class="sim-chip ${audit.game_changer_count > (rep.bracket <= 2 ? 0 : rep.bracket === 3 ? 3 : rep.bracket === 4 ? 6 : 99) || (rep.bracket === 3 && pfmCount > 0) || (rep.bracket === 4 && pfmCount > 3) ? 'sim-chip-warn' : ''}">${audit.game_changer_count} Game Changer${audit.game_changer_count === 1 ? '' : 's'}${pfmCount > 0 ? ` (${pfmCount} Fast Mana)` : ''}</span>`,
  ];
  if (deckB && comp) {
    chips.push(
      `<span class="sim-chip">A vs B &middot; ${comp.total_swaps} swap${comp.total_swaps === 1 ? '' : 's'}</span>`,
    );
  }
  if (payload.locked_cards_applied.length > 0) {
    chips.push(`<span class="sim-chip">${payload.locked_cards_applied.length} Must-Keep</span>`);
  }
  byId<HTMLElement>('sim-results-badges').innerHTML = chips.join('');

  const kpis = [
    {
      label: 'Mana Screw (T4)',
      key: 'pct_mana_screw_t4',
      suffix: '%',
      prec: 1,
      sub: `${audit.land_count}L + ${audit.mdfc_land_count} MDFC`,
    },
    {
      label: 'Color Screw (T4)',
      key: 'pct_color_screw_t4',
      suffix: '%',
      prec: 1,
      sub: `Mana T4: ${formatVal(rep.mean_mana_t4, '', 2)}`,
    },
    {
      label: 'Commander Out T4',
      key: 'pct_commander_by_t4',
      suffix: '%',
      prec: 1,
      sub: `T3: ${formatVal(rep.pct_commander_by_t3, '%', 1)} · Med T${formatVal(rep.median_commander_turn, '', 0)}`,
    },
    {
      label: 'Engine + Inter T4',
      key: 'pct_engine_online_t4',
      suffix: '%',
      prec: 1,
      sub: `${audit.draw_engine_count} draw · ${audit.stack_interaction_count} stack`,
    },
    {
      label: 'Pod Survival (T4)',
      key: 'pct_survived_by_t4',
      suffix: '%',
      prec: 1,
      sub: `T6: ${formatVal(rep.pct_survived_by_t6 ?? rep.pct_survived_by_t4, '%', 1)} · Disrupts T6: ${formatVal(rep.mean_disruptions_by_t6, '', 2)}`,
    },
    {
      label: 'Win-Con Ready T6',
      key: 'pct_wincon_ready_by_t6',
      suffix: '%',
      prec: 1,
      sub: `Live T6: ${formatVal(rep.pct_win_before_loss_by_t6, '%', 1)} · T8: ${formatVal(rep.pct_wincon_ready_by_t8 ?? rep.pct_wincon_ready_by_t6, '%', 1)}`,
    },
    {
      label: 'Simulated Win Rate',
      key: 'total_win_rate_pct',
      suffix: '%',
      prec: 1,
      sub: `Within ${payload.turns}T · Med ${rep.median_win_turn != null ? `T${Math.round(rep.median_win_turn)}` : '—'}`,
    },
    {
      label: 'Avg Nonland MV',
      key: 'audit.avg_nonland_cmc',
      suffix: '',
      prec: 2,
      sub: `Dead Hand T4: ${formatVal(rep.mean_dead_cards_in_hand_t4, '', 2)}`,
    },
  ];

  byId<HTMLElement>('sim-kpi-grid').innerHTML = kpis
    .map((kpi) => {
      const val = readMetric(rep, kpi.key);
      const dHtml = comp ? renderDelta(comp.deltas[kpi.key], kpi.suffix, kpi.prec) : '';
      return `
        <div class="sim-kpi-card">
          <div class="sim-kpi-label">${escapeHtml(kpi.label)}</div>
          <div class="sim-kpi-value-row">
            <span class="sim-kpi-value">${escapeHtml(formatVal(val, kpi.suffix, kpi.prec))}</span>
            ${dHtml}
          </div>
          <div class="sim-kpi-sub">${escapeHtml(kpi.sub)}</div>
        </div>
      `;
    })
    .join('');

  const advBox = byId<HTMLElement>('sim-advisory-box');
  const criteria = rep.criteria_report ?? audit.criteria_report ?? [];
  const overviewText = rep.bracket_overview || audit.bracket_overview || '';
  const setupTurns = rep.expected_setup_turns ?? 0;
  const histEntries = Object.entries(rep.win_turn_histogram ?? {}).filter(([, pct]) => pct > 0);
  const summary = summarizeCriteriaBadge(criteria, rep.bracket);
  advBox.hidden = false;
  advBox.className = `sim-advisory-box ${summary.stateClass}`.trim();
  const pacingBadge =
    setupTurns > 0
      ? `<span class="sim-chip ${(rep.pct_win_before_setup_turns ?? 0) >= 25 ? 'sim-chip-fail' : (rep.pct_win_before_setup_turns ?? 0) >= 12 ? 'sim-chip-warn' : 'sim-chip-pass'}">Early Win &lt; T${setupTurns}: ${formatVal(rep.pct_win_before_setup_turns ?? 0, '%', 1)}</span>`
      : `<span class="sim-chip">B5: Games can end on any turn</span>`;
  const histHtml = histEntries.length
    ? `<div class="sim-turn-bars"><span class="muted small">Win Turn Distribution:</span>${histEntries
        .map(
          ([t, pct]) =>
            `<span class="sim-turn-pill ${setupTurns > 0 && Number(t) < setupTurns ? 'is-early' : ''}">T${escapeHtml(t)}: ${formatVal(pct, '%', 1)}</span>`,
        )
        .join('')}</div>`
    : `<div class="sim-turn-bars"><span class="muted small">Win Turn Distribution: 0.0% of ${payload.runs.toLocaleString()} games ended within ${payload.turns} turns.</span></div>`;
  advBox.innerHTML = `
    <div class="sim-advisory-head">
      <strong>Bracket ${rep.bracket} Fit &amp; Pregame Expectations${deckB ? ' (Deck B &mdash; Candidate)' : ''}</strong>
      <div class="sim-chip-list">${summary.html}${pacingBadge}</div>
    </div>
    ${overviewText ? `<p class="sim-bracket-overview">${escapeHtml(overviewText)}</p>` : ''}
    ${histHtml}
    ${renderCriteriaList(criteria, false)}
  `;

  const diffBox = byId<HTMLElement>('sim-diff-box');
  if (deckB && comp) {
    diffBox.hidden = false;
    const remChips = comp.removed_from_a.length
      ? comp.removed_from_a.map((c) => `<span class="sim-chip sim-chip-fail">- ${escapeHtml(c)}</span>`).join('')
      : '<span class="muted small">None removed</span>';
    const addChips = comp.added_in_b.length
      ? comp.added_in_b.map((c) => `<span class="sim-chip sim-chip-pass">+ ${escapeHtml(c)}</span>`).join('')
      : '<span class="muted small">None added</span>';
    diffBox.innerHTML = `
      <div><strong>A &rarr; B Card Swaps (${comp.total_swaps} changed, ${comp.unchanged_count} unchanged)</strong></div>
      <div class="sim-diff-columns">
        <div><div class="muted small">Cut from Deck A</div><div class="sim-chip-list">${remChips}</div></div>
        <div><div class="muted small">Added in Deck B</div><div class="sim-chip-list">${addChips}</div></div>
      </div>
    `;
  } else {
    diffBox.hidden = true;
    diffBox.innerHTML = '';
  }

  const rows: Array<{ label: string; key: string; suffix: string; prec: number }> = [
    { label: 'Lands + MDFCs', key: 'audit.land_total', suffix: '', prec: 0 },
    { label: 'Avg Nonland MV', key: 'audit.avg_nonland_cmc', suffix: '', prec: 2 },
    { label: 'Ramp / Acceleration Slots', key: 'audit.ramp_count', suffix: '', prec: 0 },
    { label: 'Stack Interaction Slots', key: 'audit.stack_interaction_count', suffix: '', prec: 0 },
    { label: 'Draw Engine Slots', key: 'audit.draw_engine_count', suffix: '', prec: 0 },
    { label: 'Mana T2', key: 'mean_mana_t2', suffix: '', prec: 2 },
    { label: 'Mana T4', key: 'mean_mana_t4', suffix: '', prec: 2 },
    { label: 'Mana T6', key: 'mean_mana_t6', suffix: '', prec: 2 },
    { label: 'Mana Screw T4', key: 'pct_mana_screw_t4', suffix: '%', prec: 1 },
    { label: 'Color Screw T4', key: 'pct_color_screw_t4', suffix: '%', prec: 1 },
    { label: 'Commander Out by T3', key: 'pct_commander_by_t3', suffix: '%', prec: 1 },
    { label: 'Commander Out by T4', key: 'pct_commander_by_t4', suffix: '%', prec: 1 },
    { label: 'Commander Countered / Removed by T6', key: 'mean_commander_removals_by_t6', suffix: '', prec: 2 },
    { label: 'Engine + Interaction Online T4', key: 'pct_engine_online_t4', suffix: '%', prec: 1 },
    { label: 'Pod Survival by T4', key: 'pct_survived_by_t4', suffix: '%', prec: 1 },
    { label: 'Pod Survival by T6', key: 'pct_survived_by_t6', suffix: '%', prec: 1 },
    { label: 'Win-Con Ready T6', key: 'pct_wincon_ready_by_t6', suffix: '%', prec: 1 },
    { label: 'Win-Con Ready T8', key: 'pct_wincon_ready_by_t8', suffix: '%', prec: 1 },
    { label: 'Live Win Before Loss T6', key: 'pct_win_before_loss_by_t6', suffix: '%', prec: 1 },
    { label: 'Live Win Before Loss T8', key: 'pct_win_before_loss_by_t8', suffix: '%', prec: 1 },
    { label: 'Simulated Win Rate', key: 'total_win_rate_pct', suffix: '%', prec: 1 },
    { label: 'Disruptions Played by T6', key: 'mean_disruptions_by_t6', suffix: '', prec: 2 },
    { label: 'Dead Clunky Cards T4', key: 'mean_dead_cards_in_hand_t4', suffix: '', prec: 2 },
    { label: 'Basic-Ramp Fail-to-Find / Game', key: 'mean_basic_fails_to_find', suffix: '', prec: 3 },
    { label: 'Game Changers', key: 'audit.game_changer_count', suffix: '', prec: 0 },
    { label: 'Permanent Fast Mana GCs', key: 'audit.permanent_fast_mana_gc_count', suffix: '', prec: 0 },
  ];

  const cls = deckB ? 'sim-table compare-deck' : 'sim-table single-deck';
  const head = deckB
    ? '<tr><th scope="col">Metric</th><th scope="col">Deck A (Baseline)</th><th scope="col">Deck B (Candidate)</th><th scope="col">Delta (A &rarr; B)</th></tr>'
    : '<tr><th scope="col">Metric</th><th scope="col">Simulated Value</th></tr>';
  const body = rows
    .map((row) => {
      const va = readMetric(deckA.report, row.key);
      if (deckB && comp) {
        const vb = readMetric(deckB.report, row.key);
        return `<tr><th scope="row">${escapeHtml(row.label)}</th><td>${escapeHtml(formatVal(va, row.suffix, row.prec))}</td><td>${escapeHtml(formatVal(vb, row.suffix, row.prec))}</td><td>${renderDelta(comp.deltas[row.key], row.suffix, row.prec)}</td></tr>`;
      }
      return `<tr><th scope="row">${escapeHtml(row.label)}</th><td>${escapeHtml(formatVal(va, row.suffix, row.prec))}</td></tr>`;
    })
    .join('');

  byId<HTMLElement>('sim-metrics-table-wrap').innerHTML = `
    <table class="${cls}">
      <caption id="sim-table-caption">Full Simulation &amp; Bracket Audit Telemetry</caption>
      <thead>${head}</thead>
      <tbody>${body}</tbody>
    </table>
  `;

  const gcHtml = audit.game_changers.length
    ? audit.game_changers.map((g) => `<span class="sim-chip sim-chip-warn">${escapeHtml(g)}</span>`).join('')
    : '<span class="muted small">None</span>';
  const comboHtml = primary.combos.length
    ? primary.combos
        .map(
          (c) =>
            `<span class="sim-chip ${c.is_early_two_card ? 'sim-chip-fail' : ''}">${escapeHtml(c.label)}${c.is_early_two_card ? ' [Early 2-Card]' : ''}</span>`,
        )
        .join('')
    : audit.two_card_combos.length
      ? audit.two_card_combos.map((lbl) => `<span class="sim-chip">${escapeHtml(lbl)}</span>`).join('')
      : '<span class="muted small">No combos detected (Spellbook unavailable or none found)</span>';
  const archHtml = audit.detected_archetypes.length
    ? audit.detected_archetypes.map((ar) => `<span class="sim-chip">${escapeHtml(ar)}</span>`).join('')
    : '<span class="muted small">General / Midrange</span>';
  const warnHtml = audit.warnings.length
    ? `<ul class="sim-warnings-list">${audit.warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join('')}</ul>`
    : '<span class="muted small">No structural or legality warnings.</span>';

  byId<HTMLElement>('sim-audit-details').innerHTML = `
    <div><strong>Archetypes:</strong> <span class="sim-chip-list">${archHtml}</span></div>
    <div><strong>Game Changers (${audit.game_changer_count}):</strong> <span class="sim-chip-list">${gcHtml}</span></div>
    <div><strong>Spellbook Combos:</strong> <span class="sim-chip-list">${comboHtml}</span></div>
    <div><strong>Audit Warnings:</strong> ${warnHtml}</div>
  `;

  byId<HTMLTextAreaElement>('sim-prompt-preview').value = payload.agent_prompt_markdown;
}

function renderPodResults(payload: PodResultPayload): void {
  lastResult = null;
  byId<HTMLElement>('sim-results-panel').hidden = false;
  byId<HTMLElement>('sim-metrics-table-wrap').hidden = true;
  byId<HTMLElement>('sim-audit-details').hidden = true;
  byId<HTMLElement>('sim-diff-box').hidden = true;
  byId<HTMLElement>('sim-advisory-box').hidden = true;
  byId<HTMLButtonElement>('sim-copy-prompt-btn').hidden = true;
  byId<HTMLElement>('sim-prompt-preview-details').hidden = true;

  const pod = payload.pod_b ?? payload.pod_a;
  const s1 = pod.seats[0];
  byId<HTMLElement>('sim-results-badges').innerHTML = [
    `<span class="sim-chip">4-Seat Pod &middot; ${escapeHtml(payload.bracket_label)}</span>`,
    `<span class="sim-chip">${payload.games.toLocaleString()} games &middot; ${payload.max_turns}T cap</span>`,
    `<span class="sim-chip">Median Length: T${formatVal(pod.median_game_length, '', 0)}</span>`,
    `<span class="sim-chip">Draws: ${pod.draws}</span>`,
  ].join('');

  byId<HTMLElement>('sim-kpi-grid').innerHTML = [
    { label: 'Seat 1 Win Rate', val: formatVal(s1.win_rate_pct, '%', 1), sub: `${s1.wins}/${payload.games} wins` },
    { label: 'Seat 1 Median Win', val: s1.median_win_turn !== null ? `T${formatVal(s1.median_win_turn, '', 0)}` : '—', sub: `Combo ${s1.combo_wins} · Combat ${s1.combat_wins}` },
    { label: 'Seat 1 Survival', val: formatVal(s1.survival_pct, '%', 1), sub: `Self losses: ${s1.self_losses}` },
    { label: 'Counterwars Won', val: formatVal(s1.mean_counterwars_won, '', 2), sub: `Counters cast: ${formatVal(s1.mean_counters_cast, '', 2)}` },
    { label: 'Mana Drained / Game', val: formatVal(s1.mean_mana_drained, '', 2), sub: `Cards drawn: ${formatVal(s1.mean_cards_drawn, '', 1)}` },
  ]
    .map(
      (k) => `
      <div class="sim-kpi-card">
        <div class="sim-kpi-label">${escapeHtml(k.label)}</div>
        <div class="sim-kpi-value-row"><span class="sim-kpi-value">${escapeHtml(k.val)}</span></div>
        <div class="sim-kpi-sub">${escapeHtml(k.sub)}</div>
      </div>`,
    )
    .join('');

  const comp = payload.seat_1_comparison;
  const compBanner = comp
    ? `<div class="sim-diff-box">
        <div><strong>Seat 1 A &rarr; B Pod Delta (${comp.total_swaps} swap${comp.total_swaps === 1 ? '' : 's'}, same opponents &amp; RNG seed):</strong>
          Win Rate ${comp.win_rate_delta >= 0 ? '+' : ''}${comp.win_rate_delta.toFixed(1)}% &middot;
          Survival ${comp.survival_delta >= 0 ? '+' : ''}${comp.survival_delta.toFixed(1)}% &middot;
          Counterwars ${comp.counterwars_won_delta >= 0 ? '+' : ''}${comp.counterwars_won_delta.toFixed(2)}
        </div>
        <div class="sim-diff-columns">
          <div><div class="muted small">Cut from Deck A</div><div class="sim-chip-list">${comp.removed_from_a.map((c) => `<span class="sim-chip sim-chip-fail">- ${escapeHtml(c)}</span>`).join('') || '<span class="muted small">None</span>'}</div></div>
          <div><div class="muted small">Added in Deck B</div><div class="sim-chip-list">${comp.added_in_b.map((c) => `<span class="sim-chip sim-chip-pass">+ ${escapeHtml(c)}</span>`).join('') || '<span class="muted small">None</span>'}</div></div>
        </div>
      </div>`
    : '';

  const rowsHtml = pod.seats
    .map((seat, idx) => {
      const legal = seat.audit ? (seat.audit.bracket_legal ?? seat.audit.bracket_3_legal) : true;
      return `<tr>
        <th scope="row">Seat ${idx + 1}: ${escapeHtml(seat.name)}</th>
        <td>${formatVal(seat.win_rate_pct, '%', 1)} (${seat.wins})</td>
        <td>${seat.median_win_turn !== null ? `T${formatVal(seat.median_win_turn, '', 0)}` : '—'}</td>
        <td>${seat.combo_wins} / ${seat.combat_wins} / ${seat.alt_wins}</td>
        <td>${formatVal(seat.survival_pct, '%', 1)}</td>
        <td>${formatVal(seat.mean_counters_cast, '', 2)} / ${formatVal(seat.mean_counterwars_won, '', 2)}</td>
        <td>${legal ? '<span class="sim-chip sim-chip-pass">Legal</span>' : '<span class="sim-chip sim-chip-fail">Violation</span>'}</td>
      </tr>`;
    })
    .join('');

  const cardsHtml = pod.seats
    .map((seat, idx) => {
      const criteria = seat.criteria_report ?? [];
      const summary = summarizeCriteriaBadge(criteria, payload.bracket);
      return `<article class="sim-pod-seat-card">
        <div class="sim-advisory-head">
          <strong>Seat ${idx + 1}: ${escapeHtml(seat.name)}</strong>
          ${summary.html}
        </div>
        <div class="muted small">Win Rate ${formatVal(seat.win_rate_pct, '%', 1)} &middot; Early Win ${(seat.expected_setup_turns ?? 0) > 0 ? `&lt;T${seat.expected_setup_turns}: ${formatVal(seat.pct_win_before_setup_turns ?? 0, '%', 1)}` : 'N/A (B5)'}</div>
        ${renderCriteriaList(criteria, true)}
      </article>`;
    })
    .join('');

  const overviewBanner = pod.bracket_overview
    ? `<p class="sim-bracket-overview" style="margin-block-end:0.75rem;"><strong>Bracket ${payload.bracket} Expectations:</strong> ${escapeHtml(pod.bracket_overview)}</p>`
    : '';
  const wrap = byId<HTMLElement>('sim-pod-results-wrap');
  wrap.hidden = false;
  wrap.innerHTML = `
    ${overviewBanner}
    ${compBanner}
    <div class="table-wrapper" tabindex="0" role="region" aria-labelledby="sim-pod-table-caption">
      <table class="sim-table">
        <caption id="sim-pod-table-caption">4-Seat Interactive Pod Results</caption>
        <thead>
          <tr>
            <th scope="col">Seat / Deck</th>
            <th scope="col">Win Rate</th>
            <th scope="col">Med Win</th>
            <th scope="col">Combo / Combat / Alt</th>
            <th scope="col">Survival</th>
            <th scope="col">Counters / Wars Won</th>
            <th scope="col">B${payload.bracket} Legal</th>
          </tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    </div>
    <div class="sim-pod-cards">${cardsHtml}</div>
  `;
}

async function resolveDeckInput(
  rawText: string,
  label: string,
  signal: AbortSignal,
): Promise<{ parsed: ParsedDeckInput; deckName: string }> {
  const archId = extractArchidektDeckId(rawText);
  if (archId) {
    setStatus(`Fetching Archidekt deck #${archId}...`, 'running');
    return fetchArchidektParsed(archId, signal);
  }
  const parsed = await callWorker<ParsedDeckInput>({ type: 'parse', text: rawText });
  return { parsed, deckName: label };
}

function parseMustKeepCards(raw: string): string[] {
  return Array.from(
    new Set(
      raw
        .split(/[\n,;]+/)
        .map((s) => s.trim())
        .filter(Boolean),
    ),
  );
}

async function handleRunSimulation(event: SubmitEvent): Promise<void> {
  event.preventDefault();
  persistPrefs();

  const mode = getSimMode();
  const rawA = byId<HTMLTextAreaElement>('sim-source-a').value.trim();
  if (!rawA) {
    setStatus('Paste a Commander decklist or Archidekt URL for Seat 1 / Deck A first.', 'error');
    return;
  }
  const enableB = byId<HTMLInputElement>('sim-enable-b').checked;
  const rawB = byId<HTMLTextAreaElement>('sim-source-b').value.trim();

  const bracket = Number.parseInt(byId<HTMLSelectElement>('sim-bracket').value, 10) || 3;
  const runs = Number.parseInt(byId<HTMLSelectElement>('sim-runs').value, 10) || 1000;
  const turnsInput = byId<HTMLInputElement>('sim-turns');
  const parsedTurns = Number.parseInt(turnsInput.value, 10);
  if (!Number.isInteger(parsedTurns) || parsedTurns < 4 || parsedTurns > 24) {
    turnsInput.setCustomValidity('Enter a turn limit between 4 and 24.');
    turnsInput.reportValidity();
    turnsInput.focus();
    return;
  }
  turnsInput.setCustomValidity('');
  const turns = parsedTurns;
  const goal = byId<HTMLSelectElement>('sim-goal').value;
  const mustKeep = parseMustKeepCards(byId<HTMLTextAreaElement>('sim-must-keep').value);
  const constraints = byId<HTMLInputElement>('sim-constraints').value.trim();
  const oppSpeed = byId<HTMLSelectElement>('sim-opp-speed').value;
  const seedRaw = Number.parseInt(byId<HTMLInputElement>('sim-seed').value, 10);
  const seed = Number.isFinite(seedRaw) ? seedRaw : 42;
  const rawDisrupt = byId<HTMLInputElement>('sim-cmdr-disrupt').value.trim();
  const cmdrDisrupt =
    rawDisrupt !== '' && Number.isFinite(Number.parseFloat(rawDisrupt))
      ? Math.max(0, Math.min(1, Number.parseFloat(rawDisrupt) / 100))
      : null;

  activeAbort?.abort();
  activeAbort = new AbortController();
  const { signal } = activeAbort;

  setStatus('Initializing browser Python simulator...', 'running');
  try {
    // Initialize Pyodide worker upfront so parsing & simulation stay exact.
    await callWorker({ type: 'init' });
    if (signal.aborted) throw new DOMException('Aborted', 'AbortError');

    const resolvedA = await resolveDeckInput(rawA, 'Deck A', signal);
    const resolvedB = enableB && rawB ? await resolveDeckInput(rawB, 'Deck B', signal) : null;

    if (mode === 'pod') {
      const oppSeats: Array<{
        presetId: string;
        parsed: ParsedDeckInput;
        deckName: string;
        isPreset: boolean;
      }> = [];
      for (const seat of [2, 3, 4] as const) {
        const selVal = byId<HTMLSelectElement>(`sim-pod-seat-${seat}-select`).value;
        if (selVal !== 'custom' && CEDH_PRESET_BY_ID[selVal]) {
          const preset = CEDH_PRESET_BY_ID[selVal];
          oppSeats.push({
            presetId: preset.id,
            parsed: { commanders: preset.commanders, mainboard: preset.mainboard, explicit_commander: true },
            deckName: preset.name,
            isPreset: true,
          });
        } else {
          const rawOpp = byId<HTMLTextAreaElement>(`sim-pod-seat-${seat}-text`).value.trim();
          if (!rawOpp) {
            throw new Error(`Seat ${seat} is set to Custom — paste a decklist or Archidekt URL, or pick a cEDH preset.`);
          }
          const resolvedOpp = await resolveDeckInput(rawOpp, `Seat ${seat}`, signal);
          oppSeats.push({ presetId: '', parsed: resolvedOpp.parsed, deckName: resolvedOpp.deckName, isPreset: false });
        }
      }

      const allPodNames = [
        ...resolvedA.parsed.commanders,
        ...resolvedA.parsed.mainboard,
        ...(resolvedB ? [...resolvedB.parsed.commanders, ...resolvedB.parsed.mainboard] : []),
        ...oppSeats.flatMap((o) => [...o.parsed.commanders, ...o.parsed.mainboard]),
      ];
      const podCardMap = await resolveScryfallCards(
        allPodNames,
        (msg) => setStatus(msg, 'running'),
        signal,
      );

      setStatus('Checking Commander Spellbook combos for custom pod seats...', 'running');
      const [varA, varB, ...varOpps] = await Promise.all([
        fetchSpellbookVariants(resolvedA.parsed.commanders, resolvedA.parsed.mainboard, signal),
        resolvedB
          ? fetchSpellbookVariants(resolvedB.parsed.commanders, resolvedB.parsed.mainboard, signal)
          : Promise.resolve([]),
        ...oppSeats.map((o) =>
          o.isPreset
            ? Promise.resolve([])
            : fetchSpellbookVariants(o.parsed.commanders, o.parsed.mainboard, signal),
        ),
      ]);

      const podGames = Math.min(1000, runs);
      const podPayloadJson = JSON.stringify({
        bracket,
        runs: podGames,
        turns,
        seed,
        seats: [
          {
            label: 'Seat 1',
            deck_name: resolvedA.deckName,
            explicit_commander: resolvedA.parsed.explicit_commander,
            commanders: resolveCardListOrThrow(resolvedA.parsed.commanders, podCardMap),
            mainboard: resolveCardListOrThrow(resolvedA.parsed.mainboard, podCardMap),
            spellbook_included: varA,
          },
          ...oppSeats.map((o, idx) => ({
            label: `Seat ${idx + 2}`,
            deck_name: o.deckName,
            preset_id: o.presetId,
            explicit_commander: o.parsed.explicit_commander,
            commanders: resolveCardListOrThrow(o.parsed.commanders, podCardMap),
            mainboard: resolveCardListOrThrow(o.parsed.mainboard, podCardMap),
            spellbook_included: varOpps[idx],
          })),
        ],
        seat_1_deck_b: resolvedB
          ? {
              label: 'Seat 1 (Deck B)',
              deck_name: resolvedB.deckName,
              explicit_commander: resolvedB.parsed.explicit_commander,
              commanders: resolveCardListOrThrow(resolvedB.parsed.commanders, podCardMap),
              mainboard: resolveCardListOrThrow(resolvedB.parsed.mainboard, podCardMap),
              spellbook_included: varB,
            }
          : null,
      });

      setStatus(`Simulating ${podGames.toLocaleString()} 4-seat pod games (Bracket ${bracket})...`, 'running');
      const podResult = await callWorker<PodResultPayload>({ type: 'simulate_pod', payloadJson: podPayloadJson });
      if (signal.aborted) throw new DOMException('Aborted', 'AbortError');
      setStatus('', 'idle');
      renderPodResults(podResult);
      showToast(`Completed ${podGames.toLocaleString()} 4-seat pod games locally.`);
      byId<HTMLElement>('sim-results-panel').scrollIntoView({ behavior: 'smooth', block: 'start' });
      return;
    }

    const allNames = [
      ...resolvedA.parsed.commanders,
      ...resolvedA.parsed.mainboard,
      ...(resolvedB ? [...resolvedB.parsed.commanders, ...resolvedB.parsed.mainboard] : []),
    ];
    const cardMap = await resolveScryfallCards(
      allNames,
      (msg) => setStatus(msg, 'running'),
      signal,
    );

    setStatus('Checking Commander Spellbook combos...', 'running');
    const [variantsA, variantsB] = await Promise.all([
      fetchSpellbookVariants(resolvedA.parsed.commanders, resolvedA.parsed.mainboard, signal),
      resolvedB
        ? fetchSpellbookVariants(resolvedB.parsed.commanders, resolvedB.parsed.mainboard, signal)
        : Promise.resolve([]),
    ]);

    const payloadJson = JSON.stringify({
      bracket,
      runs,
      turns,
      seed,
      optimization_goal: goal,
      constraints_note: constraints,
      must_keep_cards: mustKeep,
      profile_overrides: {
        opponent_speed: oppSpeed,
        cmdr_cast_disrupt_prob: cmdrDisrupt,
      },
      deck_a: {
        label: 'Deck A',
        deck_name: resolvedA.deckName,
        explicit_commander: resolvedA.parsed.explicit_commander,
        commanders: resolveCardListOrThrow(resolvedA.parsed.commanders, cardMap),
        mainboard: resolveCardListOrThrow(resolvedA.parsed.mainboard, cardMap),
        spellbook_included: variantsA,
      },
      deck_b: resolvedB
        ? {
            label: 'Deck B',
            deck_name: resolvedB.deckName,
            explicit_commander: resolvedB.parsed.explicit_commander,
            commanders: resolveCardListOrThrow(resolvedB.parsed.commanders, cardMap),
            mainboard: resolveCardListOrThrow(resolvedB.parsed.mainboard, cardMap),
            spellbook_included: variantsB,
          }
        : null,
    });

    setStatus(`Simulating ${runs.toLocaleString()} games in browser (Bracket ${bracket})...`, 'running');
    const result = await callWorker<SimResultPayload>({ type: 'simulate', payloadJson });
    if (signal.aborted) throw new DOMException('Aborted', 'AbortError');
    setStatus('', 'idle');
    renderResults(result);
    showToast(`Completed ${runs.toLocaleString()} games locally.`);
    byId<HTMLElement>('sim-results-panel').scrollIntoView({ behavior: 'smooth', block: 'start' });
  } catch (err) {
    if ((err as DOMException)?.name === 'AbortError') {
      setStatus('Simulation cancelled.', 'idle');
      return;
    }
    setStatus((err as Error).message || 'Simulation failed.', 'error');
  } finally {
    activeAbort = null;
  }
}

function wireEvents(): void {
  document.addEventListener('click', (event) => {
    const target = event.target as Element | null;
    const link = target?.closest<HTMLAnchorElement>('a[data-spa-link]');
    if (!link) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) {
      return;
    }
    event.preventDefault();
    navigate(link.getAttribute('href') || '/');
  });

  window.addEventListener('popstate', () => applyRoute(window.location.pathname));

  const enableB = byId<HTMLInputElement>('sim-enable-b');
  enableB.addEventListener('change', () => {
    syncCompareVisibility();
    persistPrefs();
  });

  for (const radio of document.querySelectorAll<HTMLInputElement>('input[name="sim_mode"]')) {
    radio.addEventListener('change', () => {
      syncModeVisibility();
      persistPrefs();
    });
  }

  byId<HTMLSelectElement>('sim-seat1-preset').addEventListener('change', (ev) => {
    const id = (ev.target as HTMLSelectElement).value;
    const preset = CEDH_PRESET_BY_ID[id];
    if (preset) {
      byId<HTMLTextAreaElement>('sim-source-a').value = preset.decklistText;
      persistPrefs();
      showToast(`Loaded ${preset.name} into Seat 1.`);
    }
  });

  for (const seat of [2, 3, 4] as const) {
    byId<HTMLSelectElement>(`sim-pod-seat-${seat}-select`).addEventListener('change', () => {
      syncModeVisibility();
      persistPrefs();
    });
    byId<HTMLTextAreaElement>(`sim-pod-seat-${seat}-text`).addEventListener('change', persistPrefs);
  }

  for (const btn of document.querySelectorAll<HTMLButtonElement>('[data-pod-lineup]')) {
    btn.addEventListener('click', () => {
      const lineupKey = btn.dataset.podLineup || '';
      if (lineupKey === 'custom') {
        for (const seat of [2, 3, 4] as const) {
          byId<HTMLSelectElement>(`sim-pod-seat-${seat}-select`).value = 'custom';
        }
      } else {
        const ids = POD_LINEUPS[lineupKey];
        if (!ids) return;
        ids.forEach((pid, i) => {
          byId<HTMLSelectElement>(`sim-pod-seat-${i + 2}-select`).value = pid;
        });
      }
      syncModeVisibility();
      persistPrefs();
    });
  }

  byId<HTMLSelectElement>('sim-bracket').addEventListener('change', () => {
    const bVal = Number.parseInt(byId<HTMLSelectElement>('sim-bracket').value, 10) || 3;
    if (!isTurnsCustom) {
      byId<HTMLInputElement>('sim-turns').value = String(defaultTurnsForBracket(bVal));
    }
    syncTurnsHint();
    persistPrefs();
  });

  const turnsEl = byId<HTMLInputElement>('sim-turns');
  turnsEl.addEventListener('input', () => {
    turnsEl.setCustomValidity('');
    const bVal = Number.parseInt(byId<HTMLSelectElement>('sim-bracket').value, 10) || 3;
    const def = defaultTurnsForBracket(bVal);
    isTurnsCustom = turnsEl.value.trim() !== '' && Number.parseInt(turnsEl.value, 10) !== def;
    syncTurnsHint();
  });
  turnsEl.addEventListener('blur', () => {
    const bVal = Number.parseInt(byId<HTMLSelectElement>('sim-bracket').value, 10) || 3;
    const def = defaultTurnsForBracket(bVal);
    if (turnsEl.value.trim() === '') {
      turnsEl.value = String(def);
      turnsEl.setCustomValidity('');
      isTurnsCustom = false;
    } else {
      const v = Number.parseInt(turnsEl.value, 10);
      if (!Number.isInteger(v) || v < 4 || v > 24) {
        turnsEl.setCustomValidity('Enter a turn limit between 4 and 24.');
      } else {
        turnsEl.setCustomValidity('');
        isTurnsCustom = v !== def;
      }
    }
    syncTurnsHint();
    persistPrefs();
  });

  for (const id of [
    'sim-source-a',
    'sim-source-b',
    'sim-runs',
    'sim-goal',
    'sim-must-keep',
    'sim-constraints',
    'sim-opp-speed',
    'sim-cmdr-disrupt',
    'sim-seed',
  ]) {
    byId<HTMLElement>(id).addEventListener('change', persistPrefs);
  }

  byId<HTMLButtonElement>('sim-seed-b-btn').addEventListener('click', () => {
    const source = lastResult?.deck_a?.decklist_text || byId<HTMLTextAreaElement>('sim-source-a').value;
    const tb = byId<HTMLTextAreaElement>('sim-source-b');
    tb.value = source;
    persistPrefs();
    tb.focus();
  });

  byId<HTMLButtonElement>('sim-clear-b-btn').addEventListener('click', () => {
    byId<HTMLTextAreaElement>('sim-source-b').value = '';
    persistPrefs();
  });

  byId<HTMLButtonElement>('cancel-sim-btn').addEventListener('click', () => {
    activeAbort?.abort();
    resetWorker();
    setStatus('', 'idle');
    showToast('Simulation cancelled.');
  });

  byId<HTMLButtonElement>('sim-clear-cache-btn').addEventListener('click', async () => {
    await clearAllCaches();
    showToast('Cleared cached Scryfall and Spellbook entries.');
  });

  byId<HTMLFormElement>('sim-form').addEventListener('submit', (e) => {
    void handleRunSimulation(e);
  });

  byId<HTMLButtonElement>('sim-copy-prompt-btn').addEventListener('click', async () => {
    const text =
      lastResult?.agent_prompt_markdown ?? byId<HTMLTextAreaElement>('sim-prompt-preview').value;
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      showToast('Copied AI optimization prompt to clipboard.');
    } catch {
      byId<HTMLDetailsElement>('sim-prompt-preview-details').open = true;
      byId<HTMLTextAreaElement>('sim-prompt-preview').select();
      showToast('Select and copy the prompt from the preview box below.');
    }
  });

  byId<HTMLButtonElement>('sim-test-b-btn').addEventListener('click', () => {
    enableB.checked = true;
    syncCompareVisibility();
    const ta = byId<HTMLTextAreaElement>('sim-source-b');
    if (!ta.value.trim()) {
      ta.value = lastResult?.deck_a?.decklist_text || byId<HTMLTextAreaElement>('sim-source-a').value;
    }
    persistPrefs();
    ta.scrollIntoView({ behavior: 'smooth', block: 'center' });
    ta.focus();
  });
}

function boot(): void {
  renderNavbar();
  renderHubCards();
  populatePodSelects();
  restorePrefs();
  wireEvents();
  initResponsiveNavbar();
  applyRoute(window.location.pathname);
}

boot();
