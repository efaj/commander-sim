# How `commander-sim` Works — A Plain-English Guide

This guide explains how **commander-sim** reads your Magic: The Gathering Commander decklist, understands what each card actually does, plays out hundreds or thousands of simulated games, and scores your deck against the December 14, 2026 Bracket 1–5 expectations.

You do **not** need to be a programmer to read this guide. Every section explains the behavior in everyday Magic terms first, followed by direct **Source** links to the exact lines of code on GitHub if you want to verify a detail or dig deeper.

> **Quick summary:** Everything runs **locally inside your own browser** (via Pyodide WebAssembly) using cached Scryfall card data and Commander Spellbook combo data. No accounts, no stored decklists, and zero server-side game compute.

---

## Table of Contents

- [Big-Picture Overview: Two Ways to Simulate](#big-picture-overview-two-ways-to-simulate)
- [Part 1: How the Decklist & Card Parser Works](#part-1-how-the-decklist--card-parser-works)
  - [Reading Your Decklist & Archidekt Links](#reading-your-decklist--archidekt-links)
  - [Zero Card-Name Hardcoding (Plus the Official 59 Game Changers)](#zero-card-name-hardcoding-plus-the-official-59-game-changers)
  - [Layer 1: Reading Oracle Text Paragraph by Paragraph (The Clause AST)](#layer-1-reading-oracle-text-paragraph-by-paragraph-the-clause-ast)
  - [Layer 2: Mana Physics, Alternative Costs, Tutors & Combos](#layer-2-mana-physics-alternative-costs-tutors--combos)
  - [Honest Boundaries: What the Parser Simplifies](#honest-boundaries-what-the-parser-simplifies)
- [Part 2: How a Simulated Game Behaves](#part-2-how-a-simulated-game-behaves)
  - [Mulligans & London Bottoming](#mulligans--london-bottoming)
  - [Turn Flow, Land Sequencing & 6-Color Mana Matching](#turn-flow-land-sequencing--6-color-mana-matching)
  - [How Tutors Decide What to Fetch](#how-tutors-decide-what-to-fetch)
  - [Stack Counterwars, Stax Locks & Table Politics](#stack-counterwars-stax-locks--table-politics)
  - [What Counts as Winning](#what-counts-as-winning)
- [Part 3: How the Dec 14 Bracket 1–5 Scorecard Works](#part-3-how-the-dec-14-bracket-15-scorecard-works)

---

## Big-Picture Overview: Two Ways to Simulate

A single goldfish game can fool you—you might draw *Sol Ring* twice in a row or flood out once. A **Monte Carlo simulator** plays your deck **250 to 2,000 times** with different shuffles, measures how often key events actually happen (casting your commander, hitting land drops, answering win attempts, winning before setup turns), and averages out the luck.

The simulator supports two modes:

| Feature | Single Deck / A–B Environment (`simulate_deck`) | 4-Seat Interactive Pod (`simulate_pod`) |
| --- | --- | --- |
| **Best for** | Tuning Brackets 1–5, comparing Deck A vs. Deck B, deep card-role diagnostics, AI prompt export | Testing how your deck actually races and fights 3 real opposing decks (including cEDH pillar presets or custom pod lists) |
| **Opponents** | Statistical 3-opponent pod profile tuned per bracket (`BRACKET_PROFILES`) with `[40, 40, 40]` life and `[7, 7, 7]` hand sizes | 3 full 100-card decks shuffled up on the same shared battlefield |
| **Turn order** | You always play against the bracket's threat curve | Randomized 4-player seating every game |
| **Mana & stack** | Color-pip checks + fast-mana/alternative-cost discounts | Full 6-bucket mana pool (`W/U/B/R/G/C` + `ANY`) with augmenting-path pip matching and an explicit **LIFO stack** for counterwars |
| **Combos** | Full Commander Spellbook multi-card line execution + outlet kill verification | Active combo/bouncer-loop detection + resource checks |

**Sources:**
- [Single-deck bracket profiles — `commander_sim/simulator.py` (lines 73–205)](https://github.com/efaj/commander-sim/blob/main/commander_sim/simulator.py#L73-L205)
- [4-seat shared-battlefield pod simulator — `commander_sim/pod_simulator.py` (lines 1256–1835)](https://github.com/efaj/commander-sim/blob/main/commander_sim/pod_simulator.py#L1256-L1835)
- [Browser Web Worker bridge — `commander_sim/browser_entry.py` (lines 141–358)](https://github.com/efaj/commander-sim/blob/main/commander_sim/browser_entry.py#L141-L358)

---

## Part 1: How the Decklist & Card Parser Works

### Reading Your Decklist & Archidekt Links

Before a game can start, the simulator turns whatever you paste into clean card names separated into **Commanders** and **Mainboard**:

1. **Flexible text formats:** Handles Moxfield, Archidekt, MTGO, Arena, and bare lists. It strips set codes, collector numbers, foil markers, and tags like `*CMDR*` or `!Commander`.
2. **Double-faced cards (MDFCs):** Normalizes single-slash names (`A / B`) into Scryfall's double-slash format (`A // B`) so both front and back faces are looked up properly.
3. **Section headers & ignored boards:** Recognizes `# Commander`, `# Mainboard`, and functional category headers (like `Ramp`, `Draw`, `Interaction`). Cards under `# Maybeboard`, `# Sideboard`, or `# Considering` are automatically ignored.
4. **Automatic Commander inference:** If you paste a list without a `# Commander` header, the browser bridge picks the first legendary creature (or planeswalker that says "can be your commander").
5. **Archidekt URLs, Scryfall & Spellbook:** When you paste an Archidekt URL, the web app loads it via the CORS-only proxy, skips excluded categories, batches card lookups through Scryfall (with a fuzzy fallback for typos), and caches both Scryfall cards and Commander Spellbook combo data in your browser's `IndexedDB`.

**Sources:**
- [Name cleanup & MDFC normalization — `commander_sim/parser.py` (lines 8–63)](https://github.com/efaj/commander-sim/blob/main/commander_sim/parser.py#L8-L63)
- [Section headers & `parse_decklist` — `commander_sim/parser.py` (lines 66–252)](https://github.com/efaj/commander-sim/blob/main/commander_sim/parser.py#L66-L252)
- [Automatic Commander inference — `commander_sim/browser_entry.py` (lines 42–96)](https://github.com/efaj/commander-sim/blob/main/commander_sim/browser_entry.py#L42-L96)
- [Archidekt import — `web/src/data-sources.ts` (lines 10–89)](https://github.com/efaj/commander-sim/blob/main/web/src/data-sources.ts#L10-L89)
- [Scryfall batching & Spellbook caching — `web/src/data-sources.ts` (lines 139–283)](https://github.com/efaj/commander-sim/blob/main/web/src/data-sources.ts#L139-L283)

### Zero Card-Name Hardcoding (Plus the Official 59 Game Changers)

The card profiler reads each card's **actual Scryfall rules text, mana cost, type line, subtypes, power/toughness, keywords, and multi-face layout** to build a `CardProfile`. It does **not** rely on a giant handwritten dictionary of card names—so brand-new cards, reprints, and obscure commanders are understood automatically.

The **one** intentional name/ID list in the codebase is the official **December 14, 2026 Game Changers** catalog (`59` cards across 5 categories, including the `12` **Permanent Fast Mana** cards), used strictly for Bracket 1–5 legality checks.

**Sources:**
- [`CardProfile` schema — `commander_sim/tagger.py` (lines 136–684)](https://github.com/efaj/commander-sim/blob/main/commander_sim/tagger.py#L136-L684)
- [Official Dec 14 Game Changers catalog — `commander_sim/game_changers.py` (lines 12–126)](https://github.com/efaj/commander-sim/blob/main/commander_sim/game_changers.py#L12-L126)

### Layer 1: Reading Oracle Text Paragraph by Paragraph (The Clause AST)

The first analysis pass (`ability_ast.py`) strips reminder text in parentheses and breaks a card's Oracle text into individual **paragraphs** (so two separate abilities on the same card don't bleed into each other). For each paragraph it extracts:

- **Trigger / Timing:** `etb` (enters the battlefield), `dies`, `attacks`, `upkeep`, `cast`, `sacrifice`, `combat_begin`, `end_step`, `next_main_phase`, `life_loss`, `static`, or `activated`.
- **Effect:** What actually happens—for example `damage_each_opp`, `drain_each_opp`, `counter_spell`, `draw`, `pay_life_draw`, `extra_phase`, `cast_from_top`, `cost_reduction`, `opp_hand_size_mod`, `opp_discard`, `opp_draw_limit`, `create_tokens`, `plus_counters`, `blink_flicker`, or `mana_or_treasure`.
- **Dynamic Scaling (`QuantityExpr` / `PerRef`):** Recognizes quantities like *"for each creature you control"*, *"for each artifact"*, *"for each card in your graveyard"*, or *"equal to the countered spell's mana value"* (like *Mana Drain* refunding colorless mana on your next main phase).
- **Replacement Multipliers (`ReplacementModifiers`):** Spots static doublers and triplers such as *Doubling Season* (tokens and `+1/+1` counters), *Panharmonicon* (ETB triggers), and draw or damage multipliers.

**Sources:**
- [Trigger, effect & scaling definitions — `commander_sim/ability_ast.py` (lines 10–228)](https://github.com/efaj/commander-sim/blob/main/commander_sim/ability_ast.py#L10-L228)
- [`QuantityExpr`, `Clause`, `ReplacementModifiers`, `ParsedOracleAST` — `commander_sim/ability_ast.py` (lines 230–268)](https://github.com/efaj/commander-sim/blob/main/commander_sim/ability_ast.py#L230-L268)
- [Clause parser entry point — `commander_sim/ability_ast.py` (lines 279–355)](https://github.com/efaj/commander-sim/blob/main/commander_sim/ability_ast.py#L279-L355)
- [Paragraph clause patterns — `commander_sim/ability_ast.py` (lines 356–1035)](https://github.com/efaj/commander-sim/blob/main/commander_sim/ability_ast.py#L356-L1035)

### Layer 2: Mana Physics, Alternative Costs, Tutors & Combos

The second pass (`tagger.py`) layers Commander-specific rules and tempo physics on top of the AST:

| Category | What the parser detects | In-universe examples |
| --- | --- | --- |
| **Lands & Tempo** | Untapped vs. tapped ETB conditions: fastlands, slowlands, checklands, surveil duals, MDFC lands, scaling lands | *Gaea's Cradle*, *Cabal Coffers* + *Urborg, Tomb of Yawgmoth* |
| **Fast Mana & Mox Prerequisites** | Net-positive rocks, rituals, dorks, and real Turn-1 conditions (nonland pitch, land pitch, Metalcraft `>= 3` artifacts, legendary check) | *Sol Ring*, *Chrome Mox*, *Mox Diamond*, *Mox Opal*, *Mox Amber* |
| **Alternative & Free Costs** | Commander-free spells, pitch + life costs, traps, Phyrexian mana, Delve, Convoke, Improvise, Affinity, Buyback, Bargain | *Fierce Guardianship*, *Force of Will*, *Mental Misstep*, *Mindbreak Trap*, *Beseech the Mirror*, *Capsize* |
| **Stack Interaction** | Any-spell vs. noncreature counterspells, MV caps, soft taxes, and spell-shielding effects | *Force of Negation*, *Silence* |
| **Tutors & Cheats** | Target card types, MV limits, destination zones (`hand`, `top`, `graveyard`, `battlefield`), and Polymorph effects | *Demonic Tutor*, *Entomb*, *Chord of Calling*, *Birthing Pod*, *Urza's Saga* |
| **Combo Lines** | External Commander Spellbook lines parsed into exact required cards, zones, and extra mana needed | *Underworld Breach* + *Lion's Eye Diamond* + *Brain Freeze* |

**Sources:**
- [Multi-face merging & land tempo — `commander_sim/tagger.py` (lines 731–895)](https://github.com/efaj/commander-sim/blob/main/commander_sim/tagger.py#L731-L895)
- [Mox prerequisites & Bargain — `commander_sim/tagger.py` (lines 980–1065)](https://github.com/efaj/commander-sim/blob/main/commander_sim/tagger.py#L980-L1065)
- [Alternative/free costs & counterspell bounds — `commander_sim/tagger.py` (lines 1100–1140)](https://github.com/efaj/commander-sim/blob/main/commander_sim/tagger.py#L1100-L1140), [lines 2210–2548](https://github.com/efaj/commander-sim/blob/main/commander_sim/tagger.py#L2210-L2548)
- [Polymorph & creature cheats — `commander_sim/tagger.py` (lines 1875–1940)](https://github.com/efaj/commander-sim/blob/main/commander_sim/tagger.py#L1875-L1940)
- [Scaling utility lands — `commander_sim/tagger.py` (lines 2890–2935)](https://github.com/efaj/commander-sim/blob/main/commander_sim/tagger.py#L2890-L2935)
- [Tutor target types & destination zones — `commander_sim/tagger.py` (lines 3110–3225)](https://github.com/efaj/commander-sim/blob/main/commander_sim/tagger.py#L3110-L3225)
- [Spellbook combo parser — `commander_sim/combo_models.py` (lines 12–143)](https://github.com/efaj/commander-sim/blob/main/commander_sim/combo_models.py#L12-L143)

### Honest Boundaries: What the Parser Simplifies

Not every wild edge-case Magic card can be reduced to a fast simulation flag. Paragraphs the AST cannot confidently classify are saved in `unparsed_paragraphs` instead of silently guessing wrong. In practice, the simulator shines at **consistency, speed, mana development, tutor conversion, stack protection, and combo assembly**, while abstracting away hyper-specific board puzzles (like *Gifts Ungiven* mind games beyond standard piles, or multi-step combat math involving dozens of unique triggered keywords).

**Source:** [`ParsedOracleAST.unparsed_paragraphs` — `commander_sim/ability_ast.py` (lines 262–268)](https://github.com/efaj/commander-sim/blob/main/commander_sim/ability_ast.py#L262-L268)

---

## Part 2: How a Simulated Game Behaves

### Mulligans & London Bottoming

Both modes follow Commander's **free first mulligan** (`CR 103.5c`): draw `7`, take one free `7`, then London Mulligan to `6`, `5` (and down to `4` in Bracket 5 single-deck mode), putting extra cards on the bottom of your library.

- **Single-Deck Mode (`simulate_deck`)** checks how many active Turn-1 mana sources you have (`early_sources`) and scales strictness by bracket:
  - **Brackets 1–3 (mana stability):** Keeps most playable hands with 2+ lands / early mana without over-mulliganing.
  - **Bracket 4 (early action):** Prefers hands that both hit mana *and* have early acceleration, draw, or setup.
  - **Bracket 5 (cEDH gas/protection):** Aggressively mulligans slow hands that lack fast mana, tutors, engines, or free interaction.
- **4-Seat Pod Mode (`simulate_pod`)** additionally checks:
  - Whether Turn-1 conditional moxen are actually live (*Chrome Mox* has a nonland card to pitch, *Mox Diamond* has an extra land, *Mox Opal* can see artifacts, *Mox Amber* sees a cheap legend).
  - Color fixing toward your commander's color identity.
  - **Polymorph discipline:** On a fresh `7`, refuses hands stuck with a `>= 7 MV` boss creature unless you also hold a tuck spell (like *Brainstorm*) to put it back on top of your library.
- **London Bottoming:** When keeping `6`, `5`, or `4`, both modes automatically put **`>= 7 MV` boss creatures on the bottom first** (so they stay in your library for Polymorph/reanimation instead of rotting in your hand), followed by excess high-MV cards or extra lands.

**Sources:**
- [Single-deck London Mulligan — `commander_sim/simulator.py` (lines 1514–1605)](https://github.com/efaj/commander-sim/blob/main/commander_sim/simulator.py#L1514-L1605)
- [4-seat pod London Mulligan — `commander_sim/pod_simulator.py` (lines 1170–1253)](https://github.com/efaj/commander-sim/blob/main/commander_sim/pod_simulator.py#L1170-L1253)

### Turn Flow, Land Sequencing & 6-Color Mana Matching

Every turn follows the natural Commander rhythm: **Untap → Upkeep → Draw → Main Phase → Combat → End Step / Cleanup**.

- **Smart land drops:** Scores lands so fetchlands grab what you need, surveil duals come down on low-urgency early turns to smooth draws, and untapped sources are prioritized when you need mana on curve.
- **Sagas & upkeep engines:** *Urza's Saga* advances chapters automatically, creating a Construct token on Chapter II when mana is left over and tutoring a `0` or `1` MV artifact on Chapter III.
- **6-color mana pool (4-seat pod):** Tracks **`W`, `U`, `B`, `R`, `G`, `C` (colorless), and `ANY`** mana separately, using an augmenting-path matcher to verify every colored pip can actually be paid. Black or red rituals can **never** illegally pay blue, white, or colorless pips.
- **Ritual lookahead:** In 4-seat pods, rituals only fire when spending them unlocks a real play this turn instead of wasting cards for floating mana that empties at phase end.

**Sources:**
- [Land scoring & dynamic cast costs — `commander_sim/simulator.py` (lines 1208–1381)](https://github.com/efaj/commander-sim/blob/main/commander_sim/simulator.py#L1208-L1381)
- [*Urza's Saga* Chapters II & III — `commander_sim/simulator.py` (lines 4393–4445)](https://github.com/efaj/commander-sim/blob/main/commander_sim/simulator.py#L4393-L4445), [lines 7084–7096](https://github.com/efaj/commander-sim/blob/main/commander_sim/simulator.py#L7084-L7096)
- [6-bucket mana pool & augmenting-path pip matcher — `commander_sim/pod_simulator.py` (lines 73–86)](https://github.com/efaj/commander-sim/blob/main/commander_sim/pod_simulator.py#L73-L86), [lines 230–424](https://github.com/efaj/commander-sim/blob/main/commander_sim/pod_simulator.py#L230-L424)

### How Tutors Decide What to Fetch

Tutors never pick a random card—they walk down a deliberate priority ladder based on what your hand and board are missing right now:

#### In Single-Deck Mode (`simulate_deck`)
1. **1-card-away Spellbook combo win:** If tutoring one card completes a known combo you can win with, grab it immediately.
2. **Pile tutors (*Intuition* / *Gifts Ungiven*):** Assembles graveyard/recursion combo piles when available.
3. **Polymorph decks:** Uses a dedicated **state machine**—it never tutors a `>= 7 MV` boss to hand! Instead it fetches: missing boss combo piece → missing Polymorph spell → missing token fodder → fast mana → stack protection.
4. **Graveyard tutors (*Entomb*):** Picks reanimation/recursion targets that matter in the graveyard.
5. **Specialized tutors:**
   - **Sacrifice chains (*Birthing Pod*, *Neoform*, *Eldritch Evolution*):** Finds the best higher-MV creature on curve.
   - **X-to-battlefield tutors (*Chord of Calling*, *Finale of Devastation*):** Searches directly onto the board for untappers, bosses, or engines.
   - ***Urza's Saga* Chapter III:** Grabs the highest-impact `0` or `1` MV artifact (like *Sol Ring*, *Mana Vault*, or a Mox).
   - **Repeatable & Transmute tutors (*Magda, Brazen Outlaw*, *Sisay, Weatherlight Captain*):** Fetches artifacts or legends that accelerate the current board.
   - **Land tutors:** Pairs *Cabal Coffers* with *Urborg, Tomb of Yawgmoth*, or fetches *Gaea's Cradle* when creatures are wide.
6. **General fallback:** Grabs whichever bottleneck you currently lack—land drop, fast mana, draw engine, or interaction.

#### In 4-Seat Pod Mode (`simulate_pod`)
Pod hand tutors use a fast role-based scorer (`_resolve_pod_tutor`) rather than scanning named Spellbook combo halves:
1. Bouncer kill outlet (score `10`)
2. Polymorph spell when tokens are already on board (`9`)
3. Token fodder when Polymorph is already in hand (`8`)
4. `<= 1 MV` fast mana when under 4 mana (`7`)
5. Draw engine (`6`)
6. Free counterspell (`5`)
7. Lowest mana value playable card

**Sources:**
- [Pile tutors (`_resolve_pile_tutor`) — `commander_sim/simulator.py` (lines 3255–3318)](https://github.com/efaj/commander-sim/blob/main/commander_sim/simulator.py#L3255-L3318)
- [Main single-deck tutor ladder (`_resolve_tutor`) — `commander_sim/simulator.py` (lines 3319–3575)](https://github.com/efaj/commander-sim/blob/main/commander_sim/simulator.py#L3319-L3575)
- [Sacrifice-chain tutors (*Pod* / *Neoform*) — `commander_sim/simulator.py` (lines 5821–5880)](https://github.com/efaj/commander-sim/blob/main/commander_sim/simulator.py#L5821-L5880)
- [`{X}` creature-to-battlefield tutors — `commander_sim/simulator.py` (lines 6273–6350)](https://github.com/efaj/commander-sim/blob/main/commander_sim/simulator.py#L6273-L6350)
- [Repeatable activated tutors & Transmute — `commander_sim/simulator.py` (lines 6638–6748)](https://github.com/efaj/commander-sim/blob/main/commander_sim/simulator.py#L6638-L6748)
- [4-seat pod tutor scorer (`_resolve_pod_tutor`) — `commander_sim/pod_simulator.py` (lines 1109–1168)](https://github.com/efaj/commander-sim/blob/main/commander_sim/pod_simulator.py#L1109-L1168)

### Stack Counterwars, Stax Locks & Table Politics

- **Explicit LIFO stack (4-seat pods):** Spells leave your hand, command zone, exile, or graveyard and sit on the stack while opponents pass priority. Players can pitch cards, pay life, fire free counterspells, and fight multi-spell counterwars before a threat resolves.
- **Pre-combo shields & refunds:** Models *Silence*-style turn shields, *Defense Grid* off-turn taxes, and *Mana Drain* storing colorless mana for your next main phase.
- **Locks & instant disruption:** *Void Winnower* checks **printed** mana value (so `1 MV` and odd-MV free spells like *Fierce Guardianship* still get through). Opponents can spend instant-speed spot removal or channel lands (like *Otawara, Soaring City*) on freshly cheated bosses.
- **Hand-size depletion & pay-life digging:** Both modes track opponents' hand sizes starting at `[7, 7, 7]`. Under discard stax like *Jin-Gitaxias, Core Augur*, opponents actually run out of cards in hand to interact with. Conversely, creatures like *Griselbrand* can pay 7 life to dig for counters when defending a win.
- **Political graveyard retrieval (`simulate_deck`):** When your commander has a graveyard-return ability like *Tasigur, the Golden Fang* and another opponent tries to win, the simulator models real table politics: a non-winning opponent willingly hands back a counterspell from your graveyard to help stop the win attempt.

**Sources:**
- [Pay-life digging, LIFO stack & counterwars — `commander_sim/pod_simulator.py` (lines 479–627)](https://github.com/efaj/commander-sim/blob/main/commander_sim/pod_simulator.py#L479-L627), [lines 740–895](https://github.com/efaj/commander-sim/blob/main/commander_sim/pod_simulator.py#L740-L895)
- [3-opponent turn cycle, hand sizes & *Tasigur* politics — `commander_sim/simulator.py` (lines 7580–7830)](https://github.com/efaj/commander-sim/blob/main/commander_sim/simulator.py#L7580-L7830)

### What Counts as Winning

Just casting a scary monster or making infinite mana does **not** automatically count as a win. To win a simulated game, your deck must actually reduce all three opponents from **`[40, 40, 40]` life to `[0, 0, 0]`** (or hit 21 commander damage per opponent) via combat or a real outlet:

- Infinite mana or *Hullbreaker Horror* / *Tidespout Tyrant* bounce loops must still connect with a kill outlet (damage, lifeloss, mill, or lethal combat).
- *Serra's Emissary* naming Creature grants real combat protection so attackers swing through cleanly and block without taking creature damage.
- Drawing from an empty library is tracked as a loss if you deck out before finishing the table.

**Sources:**
- [Spellbook combo & `[0, 0, 0]` outlet verification — `commander_sim/simulator.py` (lines 4990–5435)](https://github.com/efaj/commander-sim/blob/main/commander_sim/simulator.py#L4990-L5435)
- [Combat damage & `_is_win_ready_now` — `commander_sim/simulator.py` (lines 7461–7505)](https://github.com/efaj/commander-sim/blob/main/commander_sim/simulator.py#L7461-L7505)
- [4-seat combo & bouncer-loop kill check — `commander_sim/pod_simulator.py` (lines 946–1090)](https://github.com/efaj/commander-sim/blob/main/commander_sim/pod_simulator.py#L946-L1090)

---

## Part 3: How the Dec 14 Bracket 1–5 Scorecard Works

The simulator separates **hard deckbuilding rules** ("Unless Agreed Upon") from **how the deck actually plays** using the December 14, 2026 Commander Brackets framework. Every report grades your deck on **5 criteria**, backed by concrete numbers from your simulation run:

| Criterion | What it checks |
| --- | --- |
| **1. Card & Combo Restrictions** | Hard Game Changers cap, Permanent Fast Mana count, Mass Land Denial, and early 2-card combos |
| **2. Turn Pacing & Setup Window** | How often your deck wins *before* the bracket's expected setup turns (**B1: ~9**, **B2: ~8**, **B3: ~7**, **B4: ~5**, **B5: no limit**) |
| **3. Telegraphed vs. Abrupt Win Style** | Share of wins that come out of nowhere vs. building a visible board state opponents can see coming |
| **4. Disruption & Lock Pressure** | Counterspell density, stax/hand-lock pressure, and free interaction relative to the bracket |
| **5. Mana Velocity, Tutors & Extra-Turn Loops** | Fast mana speed, tutor count, and repeatable extra-turn chaining |

**Sources:**
- [Hard deck legality audit (`audit_deck`) — `commander_sim/simulator.py` (lines 597–1030)](https://github.com/efaj/commander-sim/blob/main/commander_sim/simulator.py#L597-L1030)
- [Setup-turn windows & 5-criterion scorecard — `commander_sim/advisories.py` (lines 20–35)](https://github.com/efaj/commander-sim/blob/main/commander_sim/advisories.py#L20-L35), [lines 519–1185](https://github.com/efaj/commander-sim/blob/main/commander_sim/advisories.py#L519-L1185)
