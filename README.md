# commander-sim

Mechanics-aware Magic: The Gathering **Commander Monte Carlo Simulator**, **Bracket 2–5 Auditor**, and **AI Optimization Prompt Builder** — running both as a reusable pure-Python package and 100% client-side in the browser via **Pyodide WebAssembly** at [commander.efaj.top](https://commander.efaj.top).

## Features

- **Pure-Python engine (`commander_sim/`):** Zero network, DB, or native C dependencies beyond `pydantic`. Runs identically in CPython and Pyodide.
- **Brackets 2 / 3 / 4 / 5 simulation & auditing:** Mana/color screw rates, commander cast curve & disruption, engine online rates, pod survival, live win-before-loss rates, Game Changers, Mass Land Denial, and early 2-card combo detection.
- **A/B deck comparison:** Multiset card diffs with signed metric deltas (`+` / `-`) and improved/regressed indicators.
- **One-click AI optimization prompts:** Exports a structured Markdown telemetry report + role-grouped 100-card decklist with strict Bracket rules and optional must-keep cards.
- **Browser-local web hub (`web/`):**
  - `/` — Instant-loading Commander Tools Hub (links to Simulator, [Open Commander Dial](https://efaj.github.io/open-commander-dial/), and future tools).
  - `/simulator` — Lazy-loads Pyodide in a Web Worker with `IndexedDB` card/combo caching and `localStorage` autosave.
- **Minimal CORS-only Cloudflare Pages Functions (`functions/`):**
  - `GET /api/proxy/archidekt/:id` (strict numeric ID, Origin allowlist, 15m edge cache)
  - `POST /api/proxy/spellbook` (validated deck JSON, Origin allowlist, 24h edge cache)

## Local Development

### Python package
```bash
uv sync
uv run ruff check commander_sim tests
uv run pytest -v
```

### Web app
```bash
npm --prefix web install
npm --prefix web run build
npm --prefix web run dev
```

## License

MIT — see [LICENSE](LICENSE).
