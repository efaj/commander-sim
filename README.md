# commander-sim

Mechanics-aware Magic: The Gathering **Commander Monte Carlo Simulator**, **4-Seat Interactive Pod Simulator**, **Dec 14 Bracket 1–5 Auditor**, and **AI Optimization Prompt Builder** — running both as a reusable pure-Python package and 100% client-side in the browser via **Pyodide WebAssembly** at [commander.efaj.top](https://commander.efaj.top).

## Documentation — How It Works

Want to understand how the simulator decides mulligans, picks tutor targets, runs stack counterwars, or reads card Oracle text **without** reading Python code?

- **Read on GitHub:** [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) — plain-English guide with direct source-code line links for every claim.
- **Read on the web:** [commander.efaj.top/how-it-works](https://commander.efaj.top/how-it-works) — interactive browser guide with jump-to-section navigation.

## Features

- **Pure-Python engine (`commander_sim/`):** Zero network, DB, or native C dependencies beyond `pydantic`. Runs identically in CPython and Pyodide.
- **Brackets 1 / 2 / 3 / 4 / 5 simulation & auditing (Dec 14 update):** Mana/color screw rates, commander cast curve & disruption, engine online rates, pod survival, live win-before-loss rates, Game Changers & Permanent Fast Mana, Mass Land Denial, early 2-card combo detection, and a 5-criterion data-backed Bracket Scorecard.
- **4-Seat Interactive Pod simulator (`simulate_pod`):** Shared battlefield with 6-bucket mana matching (`W/U/B/R/G/C` + `ANY`), explicit LIFO stack counterwars, and 5 built-in IP-clean cEDH pillar presets (or custom pod decklists).
- **A/B deck comparison:** Multiset card diffs with signed metric deltas (`+` / `-`) and improved/regressed indicators.
- **One-click AI optimization prompts:** Exports a structured Markdown telemetry report + role-grouped 100-card decklist with strict Bracket rules and optional must-keep cards.
- **Browser-local web hub (`web/`):**
  - `/` — Instant-loading Commander Tools Hub (links to Simulator, How It Works, [Open Commander Dial](https://efaj.github.io/open-commander-dial/), and future tools).
  - `/simulator` — Lazy-loads Pyodide in a Web Worker with `IndexedDB` card/combo caching and `localStorage` autosave.
  - `/how-it-works` — Plain-English guide to how the card parser and simulator behave, with GitHub source links.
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
