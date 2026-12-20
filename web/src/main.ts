import { clearAllCaches, loadSavedPrefs, savePrefs } from './cache';
import {
  extractArchidektDeckId,
  fetchArchidektParsed,
  fetchSpellbookVariants,
  resolveCardListOrThrow,
  resolveScryfallCards,
} from './data-sources';
import { initResponsiveNavbar } from './navbar';
import { COMMANDER_TOOLS } from './tools';
import type {
  ParsedDeckInput,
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

function normalizePath(pathname: string): '/' | '/simulator' {
  const cleaned = pathname.replace(/\/+$/, '') || '/';
  return cleaned === '/simulator' ? '/simulator' : '/';
}

function applyRoute(pathname: string): void {
  const route = normalizePath(pathname);
  const isSim = route === '/simulator';
  byId<HTMLElement>('view-hub').hidden = isSim;
  byId<HTMLElement>('view-simulator').hidden = !isSim;
  document.title = isSim
    ? 'Commander Deck Simulator — commander.efaj.top'
    : 'Commander Tools Hub — commander.efaj.top';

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
  if (window.location.pathname !== href) {
    window.history.pushState({}, '', href);
  }
  applyRoute(href);
  const menu = document.getElementById('site-menu');
  if (menu && typeof menu.hidePopover === 'function') {
    try {
      if (menu.matches(':popover-open')) menu.hidePopover();
    } catch {
      // Ignore if not currently a popover.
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
  msg: { type: 'init' } | { type: 'parse'; text: string } | { type: 'simulate'; payloadJson: string },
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

function syncCompareVisibility(): void {
  const enabled = byId<HTMLInputElement>('sim-enable-b').checked;
  byId<HTMLElement>('sim-source-b-card').hidden = !enabled;
  byId<HTMLElement>('sim-sources-grid').classList.toggle('has-b', enabled);
}

function persistPrefs(): void {
  savePrefs({
    deckA: byId<HTMLTextAreaElement>('sim-source-a').value,
    deckB: byId<HTMLTextAreaElement>('sim-source-b').value,
    enableB: byId<HTMLInputElement>('sim-enable-b').checked,
    bracket: byId<HTMLSelectElement>('sim-bracket').value,
    runs: byId<HTMLSelectElement>('sim-runs').value,
    goal: byId<HTMLSelectElement>('sim-goal').value,
    mustKeep: byId<HTMLTextAreaElement>('sim-must-keep').value,
    constraints: byId<HTMLInputElement>('sim-constraints').value,
    oppSpeed: byId<HTMLSelectElement>('sim-opp-speed').value,
    cmdrDisrupt: byId<HTMLInputElement>('sim-cmdr-disrupt').value,
    seed: byId<HTMLInputElement>('sim-seed').value,
  });
}

function restorePrefs(): void {
  const p = loadSavedPrefs();
  if (p.deckA) byId<HTMLTextAreaElement>('sim-source-a').value = p.deckA;
  if (p.deckB) byId<HTMLTextAreaElement>('sim-source-b').value = p.deckB;
  if (typeof p.enableB === 'boolean') byId<HTMLInputElement>('sim-enable-b').checked = p.enableB;
  if (p.bracket) byId<HTMLSelectElement>('sim-bracket').value = p.bracket;
  if (p.runs) byId<HTMLSelectElement>('sim-runs').value = p.runs;
  if (p.goal) byId<HTMLSelectElement>('sim-goal').value = p.goal;
  if (p.mustKeep) byId<HTMLTextAreaElement>('sim-must-keep').value = p.mustKeep;
  if (p.constraints) byId<HTMLInputElement>('sim-constraints').value = p.constraints;
  if (p.oppSpeed) byId<HTMLSelectElement>('sim-opp-speed').value = p.oppSpeed;
  if (p.cmdrDisrupt) byId<HTMLInputElement>('sim-cmdr-disrupt').value = p.cmdrDisrupt;
  if (p.seed) byId<HTMLInputElement>('sim-seed').value = p.seed;
  syncCompareVisibility();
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

function renderResults(payload: SimResultPayload): void {
  lastResult = payload;
  byId<HTMLElement>('sim-results-panel').hidden = false;

  const deckA = payload.deck_a;
  const deckB = payload.deck_b;
  const comp = payload.comparison;
  const primary = deckB ?? deckA;
  const rep = primary.report;
  const audit = rep.audit;
  const bracketLegal = audit.bracket_legal ?? audit.bracket_3_legal;
  const pfmCount = audit.permanent_fast_mana_gc_count ?? 0;

  const chips = [
    `<span class="sim-chip">${escapeHtml(payload.bracket_label)} &middot; ${payload.runs.toLocaleString()} games</span>`,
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

  const rawA = byId<HTMLTextAreaElement>('sim-source-a').value.trim();
  if (!rawA) {
    setStatus('Paste a Commander decklist or Archidekt URL for Deck A first.', 'error');
    return;
  }
  const enableB = byId<HTMLInputElement>('sim-enable-b').checked;
  const rawB = byId<HTMLTextAreaElement>('sim-source-b').value.trim();

  const bracket = Number.parseInt(byId<HTMLSelectElement>('sim-bracket').value, 10) || 3;
  const runs = Number.parseInt(byId<HTMLSelectElement>('sim-runs').value, 10) || 1000;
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
      turns: 8,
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

  for (const id of [
    'sim-source-a',
    'sim-source-b',
    'sim-bracket',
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
  restorePrefs();
  wireEvents();
  initResponsiveNavbar();
  applyRoute(window.location.pathname);
}

boot();
