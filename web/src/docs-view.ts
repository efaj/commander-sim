const GH = 'https://github.com/efaj/commander-sim/blob/main';

function srcBadge(label: string, pathAndLines: string): string {
  return `<a class="docs-source-link" href="${GH}/${pathAndLines}" target="_blank" rel="noopener noreferrer">${label}</a>`;
}

export function renderDocsView(container: HTMLElement): void {
  if (container.dataset.rendered === 'true') return;
  container.dataset.rendered = 'true';

  container.innerHTML = `
    <div class="docs-header">
      <div>
        <span class="eyebrow">Player Guide &amp; Source Evidence</span>
        <h1 id="docs-heading">How the Simulator &amp; Card Parser Work</h1>
        <p class="docs-lead">
          A plain-English guide to how <strong>commander-sim</strong> reads decklists, understands Magic cards without hardcoding names, plays out simulated games, and scores Bracket 1&ndash;5 expectations. Every section links straight to the source code on GitHub.
        </p>
      </div>
      <div class="sim-toolbar-row">
        <a class="btn btn-primary btn-sm" href="/simulator" data-spa-link>Open Simulator</a>
        <a class="btn btn-sm" href="${GH}/docs/HOW_IT_WORKS.md" target="_blank" rel="noopener noreferrer">Read Markdown on GitHub &#8599;</a>
      </div>
    </div>

    <div class="docs-layout">
      <nav class="docs-toc" aria-label="On this page">
        <div class="docs-toc-title">On this page</div>
        <ul>
          <li><a href="#docs-overview">Two Ways to Simulate</a></li>
          <li><a href="#docs-parser">Decklist &amp; Card Parser</a></li>
          <li><a href="#docs-mulligans">Mulligans &amp; Bottoming</a></li>
          <li><a href="#docs-turns-mana">Turns &amp; 6-Color Mana</a></li>
          <li><a href="#docs-tutors">How Tutors Choose</a></li>
          <li><a href="#docs-stack-politics">Stack, Stax &amp; Politics</a></li>
          <li><a href="#docs-winning">What Counts as Winning</a></li>
          <li><a href="#docs-brackets">Dec 14 Bracket Scorecard</a></li>
        </ul>
      </nav>

      <article class="docs-article">
        <section id="docs-overview" class="docs-section">
          <h2>Two Ways to Simulate</h2>
          <p>
            Everything runs <strong>100% locally in your browser</strong> via Pyodide WebAssembly using cached Scryfall card data and Commander Spellbook combos. Playing 250&ndash;2,000 shuffled games averages out lucky or unlucky draws.
          </p>
          <div class="table-wrapper" tabindex="0" role="region" aria-labelledby="docs-modes-caption">
            <table>
              <caption id="docs-modes-caption">Single-Deck Environment vs. 4-Seat Interactive Pod</caption>
              <thead>
                <tr>
                  <th scope="col">Feature</th>
                  <th scope="col">Single Deck / A&ndash;B Environment</th>
                  <th scope="col">4-Seat Interactive Pod</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th scope="row">Best for</th>
                  <td>Brackets 1&ndash;5 tuning, A/B swaps, deep role diagnostics &amp; AI prompts</td>
                  <td>Racing and fighting 3 real opposing decks (cEDH presets or custom lists)</td>
                </tr>
                <tr>
                  <th scope="row">Opponents</th>
                  <td>Calibrated bracket profile (<code>[40, 40, 40]</code> life, <code>[7, 7, 7]</code> hands)</td>
                  <td>3 full 100-card decks on the same shared battlefield</td>
                </tr>
                <tr>
                  <th scope="row">Mana &amp; Stack</th>
                  <td>Pip checks + alternative/free cost discounts</td>
                  <td>6-bucket mana pool (<code>W/U/B/R/G/C</code> + <code>ANY</code>) &amp; explicit LIFO stack counterwars</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="docs-source-links">
            ${srcBadge('Source: simulator.py (L73–205)', 'commander_sim/simulator.py#L73-L205')}
            ${srcBadge('Source: pod_simulator.py (L1256–1835)', 'commander_sim/pod_simulator.py#L1256-L1835')}
            ${srcBadge('Source: browser_entry.py (L141–358)', 'commander_sim/browser_entry.py#L141-L358')}
          </div>
        </section>

        <section id="docs-parser" class="docs-section">
          <h2>How the Decklist &amp; Card Parser Works</h2>
          <h3>1. Reading Your Decklist &amp; Archidekt Links</h3>
          <p>
            Accepts Moxfield, Archidekt, MTGO, Arena, bare lists, and Archidekt URLs. Set codes, collector numbers, foil tags, and <code>*CMDR*</code> markers are stripped; single-slash MDFCs (<code>A / B</code>) normalize to <code>A // B</code>; and <code># Maybeboard</code> / <code># Sideboard</code> / <code># Considering</code> sections are ignored. If no <code># Commander</code> header is present, the first legendary creature is selected automatically.
          </p>
          <h3>2. Zero Card-Name Hardcoding (Plus the Official 59 Game Changers)</h3>
          <p>
            The profiler inspects each card&rsquo;s <strong>actual Scryfall rules text, mana cost, type line, subtypes, power/toughness, keywords, and multi-face layout</strong> to build a <code>CardProfile</code>. The only intentional name/ID list is the official December 14, 2026 Game Changers catalog (59 cards, including 12 Permanent Fast Mana cards) used for Bracket legality.
          </p>
          <h3>3. Two-Layer Oracle Understanding</h3>
          <ul>
            <li><strong>Clause AST (<code>ability_ast.py</code>):</strong> Splits Oracle text by paragraph (stripping reminder text) to detect <em>triggers</em> (ETB, dies, attacks, upkeep, cast, static, activated), <em>effects</em> (damage/drain, counters, draw, pay-life-draw, hand-size locks, tokens, blink), <em>&ldquo;for each&hellip;&rdquo; scaling</em> (such as <em>Mana Drain</em> storing next-main colorless mana), and <em>replacement multipliers</em> (<em>Doubling Season</em>, <em>Panharmonicon</em>). Unrecognized paragraphs stay in <code>unparsed_paragraphs</code> instead of guessing.</li>
            <li><strong>Domain Tagger (<code>tagger.py</code> + <code>combo_models.py</code>):</strong> Captures land ETB tempo (fastlands, slowlands, checklands, surveil duals, <em>Gaea&rsquo;s Cradle</em>, <em>Cabal Coffers</em> + <em>Urborg, Tomb of Yawgmoth</em>), conditional Turn-1 mox checks (<em>Chrome Mox</em>, <em>Mox Diamond</em>, <em>Mox Opal</em>, <em>Mox Amber</em>), free/reduced costs (Delve, Convoke, Affinity, Buyback, Bargain, pitch spells), counterspell bounds, tutor destination zones, and Commander Spellbook combo lines.</li>
          </ul>
          <div class="docs-source-links">
            ${srcBadge('Source: parser.py (L8–252)', 'commander_sim/parser.py#L8-L252')}
            ${srcBadge('Source: game_changers.py (L12–126)', 'commander_sim/game_changers.py#L12-L126')}
            ${srcBadge('Source: ability_ast.py (L10–355)', 'commander_sim/ability_ast.py#L10-L355')}
            ${srcBadge('Source: tagger.py (L731–895)', 'commander_sim/tagger.py#L731-L895')}
            ${srcBadge('Source: tagger.py (L980–1065)', 'commander_sim/tagger.py#L980-L1065')}
            ${srcBadge('Source: tagger.py (L3110–3225)', 'commander_sim/tagger.py#L3110-L3225')}
            ${srcBadge('Source: combo_models.py (L12–143)', 'commander_sim/combo_models.py#L12-L143')}
          </div>
        </section>

        <section id="docs-mulligans" class="docs-section">
          <h2>Mulligans &amp; London Bottoming</h2>
          <p>
            Both modes use Commander&rsquo;s <strong>free first mulligan</strong> (<code>CR 103.5c</code>): draw 7, take one free 7, then London Mulligan to 6, 5 (and down to 4 in Bracket 5 single-deck mode).
          </p>
          <ul>
            <li><strong>Single-Deck Mode:</strong> Scales strictness by bracket &mdash; Brackets 1&ndash;3 keep for mana stability, Bracket 4 wants early acceleration/setup, and Bracket 5 aggressively mulligans slow hands lacking fast mana, tutors, engines, or free interaction.</li>
            <li><strong>4-Seat Pod Mode:</strong> Checks whether Turn-1 moxen are actually live, checks color fixing toward your commander, and rejects fresh 7s stuck with a <code>&gt;= 7 MV</code> Polymorph boss unless you also hold a tuck spell like <em>Brainstorm</em>.</li>
            <li><strong>London Bottoming:</strong> Always tucks <code>&gt;= 7 MV</code> boss creatures to the bottom first so they stay in your library for Polymorph/reanimation, followed by excess high-MV cards or extra lands.</li>
          </ul>
          <div class="docs-source-links">
            ${srcBadge('Source: simulator.py (L1514–1605)', 'commander_sim/simulator.py#L1514-L1605')}
            ${srcBadge('Source: pod_simulator.py (L1170–1253)', 'commander_sim/pod_simulator.py#L1170-L1253')}
          </div>
        </section>

        <section id="docs-turns-mana" class="docs-section">
          <h2>Turn Flow, Land Sequencing &amp; 6-Color Mana</h2>
          <p>
            Turns follow <strong>Untap &rarr; Upkeep &rarr; Draw &rarr; Main Phase &rarr; Combat &rarr; End Step / Cleanup</strong>. Fetchlands and surveil duals are sequenced around your curve, and <em>Urza&rsquo;s Saga</em> advances automatically (Chapter II Construct token when mana is spare, Chapter III 0/1-MV artifact tutor).
          </p>
          <p>
            In 4-seat pods, mana is tracked in 6 separate buckets (<strong>W, U, B, R, G, C, ANY</strong>) with an augmenting-path pip matcher so black or red rituals can <em>never</em> illegally pay blue, white, or colorless pips. Rituals also run a lookahead check so they only fire when unlocking a real play this turn.
          </p>
          <div class="docs-source-links">
            ${srcBadge('Source: simulator.py (L1208–1381)', 'commander_sim/simulator.py#L1208-L1381')}
            ${srcBadge('Source: simulator.py (L4393–4445)', 'commander_sim/simulator.py#L4393-L4445')}
            ${srcBadge('Source: pod_simulator.py (L230–424)', 'commander_sim/pod_simulator.py#L230-L424')}
          </div>
        </section>

        <section id="docs-tutors" class="docs-section">
          <h2>How Tutors Decide What to Fetch</h2>
          <h3>Single-Deck Priority Ladder</h3>
          <ol>
            <li><strong>1-card-away Spellbook combo win:</strong> Immediately completes a live winning combo line.</li>
            <li><strong>Pile tutors (<em>Intuition</em> / <em>Gifts Ungiven</em>):</strong> Assembles recursion/combo piles when available.</li>
            <li><strong>Polymorph state machine:</strong> Never tutors bosses to hand! Prioritizes missing boss combo piece &rarr; Polymorph spell &rarr; token fodder &rarr; fast mana &rarr; protection.</li>
            <li><strong>Specialized tutors:</strong> <em>Entomb</em> (graveyard targets), <em>Birthing Pod</em> / <em>Neoform</em> (curve chains), <em>Chord of Calling</em> / <em>Finale of Devastation</em> (X-to-battlefield), <em>Urza&rsquo;s Saga</em> (0/1-MV artifact), <em>Magda</em> / <em>Sisay</em>, and land tutors (<em>Cabal Coffers</em> + <em>Urborg</em>, <em>Gaea&rsquo;s Cradle</em>).</li>
            <li><strong>Bottleneck fallback:</strong> Whichever piece you currently lack (land, ramp, draw, or interaction).</li>
          </ol>
          <h3>4-Seat Pod Role Scorer</h3>
          <p>
            Pod hand tutors use a fast role-based scorer rather than scanning named Spellbook halves: <strong>bouncer kill outlet (10) &rarr; Polymorph with tokens (9) &rarr; tokens with Polymorph (8) &rarr; &le;1 MV fast mana under 4 mana (7) &rarr; draw engine (6) &rarr; free counter (5) &rarr; lowest MV playable</strong>.
          </p>
          <div class="docs-source-links">
            ${srcBadge('Source: simulator.py (L3255–3575)', 'commander_sim/simulator.py#L3255-L3575')}
            ${srcBadge('Source: simulator.py (L5821–5880)', 'commander_sim/simulator.py#L5821-L5880')}
            ${srcBadge('Source: simulator.py (L6273–6350)', 'commander_sim/simulator.py#L6273-L6350')}
            ${srcBadge('Source: pod_simulator.py (L1109–1168)', 'commander_sim/pod_simulator.py#L1109-L1168')}
          </div>
        </section>

        <section id="docs-stack-politics" class="docs-section">
          <h2>Stack Counterwars, Stax Locks &amp; Table Politics</h2>
          <ul>
            <li><strong>Explicit LIFO stack (4-seat pods):</strong> Spells leave hand, command zone, exile, or graveyard and sit on the stack while opponents pass priority, pitch cards, pay life, and fight multi-spell counterwars.</li>
            <li><strong>Shields, locks &amp; refunds:</strong> Models <em>Silence</em> turn shields, <em>Defense Grid</em> taxes, <em>Mana Drain</em> next-main colorless mana, <em>Void Winnower</em> printed even-MV locks (odd-MV free spells like <em>Fierce Guardianship</em> still get through), and instant removal/channel lands (like <em>Otawara, Soaring City</em>) against flipped bosses.</li>
            <li><strong>Hand sizes &amp; digging:</strong> Tracks opponent hands starting at <code>[7, 7, 7]</code> so discard stax like <em>Jin-Gitaxias, Core Augur</em> strips their answers. Creatures like <em>Griselbrand</em> pay 7 life to dig for counters when defending a win.</li>
            <li><strong>Political graveyard retrieval (single-deck):</strong> With commanders like <em>Tasigur, the Golden Fang</em>, when another opponent pushes for a win, a non-winning opponent willingly hands back a counterspell from your graveyard to help stop it.</li>
          </ul>
          <div class="docs-source-links">
            ${srcBadge('Source: pod_simulator.py (L479–627)', 'commander_sim/pod_simulator.py#L479-L627')}
            ${srcBadge('Source: pod_simulator.py (L740–895)', 'commander_sim/pod_simulator.py#L740-L895')}
            ${srcBadge('Source: simulator.py (L7580–7830)', 'commander_sim/simulator.py#L7580-L7830')}
          </div>
        </section>

        <section id="docs-winning" class="docs-section">
          <h2>What Counts as Winning</h2>
          <p>
            Making infinite mana or playing a big threat alone is <strong>not</strong> counted as a win. Your deck must reduce all three opponents from <strong><code>[40, 40, 40]</code> life to <code>[0, 0, 0]</code></strong> (or 21 commander damage each) via combat or a real kill outlet. Infinite mana and <em>Hullbreaker Horror</em> / <em>Tidespout Tyrant</em> bounce loops still require an outlet, and <em>Serra&rsquo;s Emissary</em> naming Creature grants real combat protection.
          </p>
          <div class="docs-source-links">
            ${srcBadge('Source: simulator.py (L4990–5435)', 'commander_sim/simulator.py#L4990-L5435')}
            ${srcBadge('Source: simulator.py (L7461–7505)', 'commander_sim/simulator.py#L7461-L7505')}
            ${srcBadge('Source: pod_simulator.py (L946–1090)', 'commander_sim/pod_simulator.py#L946-L1090')}
          </div>
        </section>

        <section id="docs-brackets" class="docs-section">
          <h2>Dec 14 Bracket 1&ndash;5 Scorecard</h2>
          <p>
            Hard &ldquo;Unless Agreed Upon&rdquo; rules (Game Changers, Permanent Fast Mana, Mass Land Denial, early 2-card combos) are graded separately from how fast and abruptly your deck actually plays across 5 data-backed criteria:
          </p>
          <ul>
            <li><strong>Card &amp; Combo Restrictions</strong> &mdash; hard legality caps and combo timing.</li>
            <li><strong>Turn Pacing &amp; Setup Window</strong> &mdash; wins before expected turns (<strong>B1: ~9</strong>, <strong>B2: ~8</strong>, <strong>B3: ~7</strong>, <strong>B4: ~5</strong>, <strong>B5: any</strong>).</li>
            <li><strong>Telegraphed vs. Abrupt Win Style</strong> &mdash; visible board buildup vs. out-of-nowhere wins.</li>
            <li><strong>Disruption &amp; Lock Pressure</strong> &mdash; counterspells, stax, and free interaction.</li>
            <li><strong>Mana Velocity, Tutors &amp; Extra-Turn Loops</strong> &mdash; fast mana, tutor density, and repeatable turns.</li>
          </ul>
          <div class="docs-source-links">
            ${srcBadge('Source: simulator.py (L597–1030)', 'commander_sim/simulator.py#L597-L1030')}
            ${srcBadge('Source: advisories.py (L20–35)', 'commander_sim/advisories.py#L20-L35')}
            ${srcBadge('Source: advisories.py (L519–1185)', 'commander_sim/advisories.py#L519-L1185')}
          </div>
        </section>
      </article>
    </div>
  `;
}
