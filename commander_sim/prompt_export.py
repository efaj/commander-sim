"""Deterministic Markdown AI Optimization Prompt builder from Commander simulation telemetry."""

from __future__ import annotations

from collections import OrderedDict
from typing import Literal

from commander_sim.combo_models import ComboLine
from commander_sim.simulator import SimulationReport
from commander_sim.tagger import CardProfile

OptimizationGoal = Literal[
    "b1_exhibition",
    "b2_battlecruiser",
    "b3_strict",
    "b3_anti_meta",
    "b4_peak",
    "mana_and_curve",
]

ROLE_SECTION_ORDER: tuple[str, ...] = (
    "Commander",
    "Fast Mana & Ramp",
    "Card Advantage / Draw",
    "Stack & Instant Interaction",
    "Removal & Wipes",
    "Tutors",
    "Synergy & Wincons",
    "Lands & MDFCs",
)

GOAL_METADATA: dict[str, dict[str, str]] = {
    "b1_exhibition": {
        "title": "Bracket 1 Exhibition (Theme, Flavor & Rule-of-Cool)",
        "objective": (
            "Preserve maximum flavor, novelty, and around 9 turns of setup while smoothing mana "
            "drops inside Commander Bracket 1 (Exhibition)."
        ),
        "constraints": (
            "- **Strict Bracket 1 Legality (Dec 14):** **0** Game Changers, **0** Mass Land Denial (MLD) cards, "
            "**0** 2-card infinite combos (any mana value), and **0-1** intentional extra-turn spells.\n"
            "- Maintain exact **100-card** singleton legality within the commander's color identity."
        ),
    },
    "b2_battlecruiser": {
        "title": "Bracket 2 Battlecruiser Optimization (Consistent Curve & Telegraphable Finishers)",
        "objective": (
            "Smooth early land drops, ramp, and draw engines for Turn 7-9 Battlecruiser gameplay "
            "while staying 100% legal inside Commander Bracket 2 (Battlecruiser)."
        ),
        "constraints": (
            "- **Strict Bracket 2 Legality (Dec 14):** **0** Game Changers, **0** Mass Land Denial (MLD) cards, "
            "**0** 2-card infinite combos (any mana value), and **0-1** intentional extra-turn spells.\n"
            "- Maintain exact **100-card** singleton legality within the commander's color identity."
        ),
    },
    "b3_strict": {
        "title": "Bracket 3 Strict Optimization (Consistency, Tempo & Resilience)",
        "objective": (
            "Maximize mana stability, on-curve commander/engine deployment, and Turn 6-8 closing power "
            "while staying 100% legal inside Commander Bracket 3 (Clash)."
        ),
        "constraints": (
            "- **Strict Bracket 3 Legality (Dec 14):** Maximum **3** Game Changers with **0** from Permanent Fast Mana, "
            "**0** Mass Land Denial (MLD) cards, **0** 2-card infinite combos (any MV), and **0-1** extra-turn spells.\n"
            "- Maintain exact **100-card** singleton legality (except Basic Lands / Relentless-style multiples) within the commander's color identity."
        ),
    },
    "b3_anti_meta": {
        "title": "Bracket 3 Anti-Meta Tuning (Survive & Outlast Bracket 4/5 Turbo Pods)",
        "objective": (
            "Keep the deck strictly **Bracket 3 legal**, while tuning interaction, stax/hate pieces, and curve "
            "so it disrupts and survives Turn 3-5 Bracket 4/5 win attempts and wins the grind."
        ),
        "constraints": (
            "- **Strict Bracket 3 Legality (Dec 14):** Maximum **3** Game Changers (**0** Permanent Fast Mana), **0** MLD, **0** 2-card combos, **0-1** extra-turn spells.\n"
            "- **Anti-Meta Priority:** Favor `0-1 MV` / free stack interaction, instant-speed removal, graveyard/artifact hate, and resilient value engines over tapped/sorcery-speed filler (`>= 4 MV`)."
        ),
    },
    "b4_peak": {
        "title": "Bracket 4 Peak Optimization (Speed, Protection & Live T6 Win Rate)",
        "objective": (
            "Optimize for High-Power Bracket 4: compress average nonland MV (`<= 2.90`), accelerate early mana & "
            "tutors, stack free protection, and maximize **Win Before Loss by T6 / T8** even under Bracket 4/5 interaction."
        ),
        "constraints": (
            "- **Bracket 4 Rules (Dec 14):** Maximum **6** Game Changers (**<= 3** from Permanent Fast Mana), **0** Mass Land Denial; compact 2-card combos and extra turns are allowed.\n"
            "- Maintain exact **100-card** singleton legality and strict Commander color identity."
        ),
    },
    "mana_and_curve": {
        "title": "Mana Base, Land/MDFC Count & Curve Smoothing",
        "objective": (
            "Eliminate T4 mana screw (`<= 10%`), color screw (`<= 3%`), basic-ramp fail-to-find depletions, "
            "Excessive ETB-tapped drag, and dead high-MV cards stranded on Turn 4 without breaking core theme or bracket legality."
        ),
        "constraints": (
            "- Preserve the deck's current Commander Bracket legality, core archetype, and primary win conditions.\n"
            "- Maintain exact **100-card** singleton legality and strict Commander color identity."
        ),
    },
}


def _is_ramp_profile(c: CardProfile) -> bool:
    return c.is_ramp_piece


def _is_draw_profile(c: CardProfile) -> bool:
    return bool(
        c.draw_engine
        or c.combat_draw_engine
        or c.flash_draw_engine
        or c.is_topdeck_engine
        or c.cantrip
        or c.draw_burst >= 2
        or c.has_x_draw
        or c.impulse_draw > 0
        or c.recurring_impulse > 0
        or c.is_skullclamp
        or c.etb_draw >= 2
        or c.wheel_mode != "none"
        or c.is_ad_nauseam
        or c.is_parasitic_draw
    )


def _classify_card_role_for_prompt(c: CardProfile) -> str:
    """Assign a card deterministically to one primary simulator role bucket."""
    if c.is_commander:
        return "Commander"
    if c.is_land or c.is_mdfc_land:
        return "Lands & MDFCs"
    if _is_ramp_profile(c):
        return "Fast Mana & Ramp"
    if (
        c.interaction_kind in ("any_counter", "noncreature_counter", "redirect_or_veil")
        or c.is_free_interaction
        or (c.grants_protection_or_silence and c.is_instant_or_sorcery)
    ):
        return "Stack & Instant Interaction"
    if c.interaction_kind in ("spot_removal", "board_wipe") or c.is_stax_piece:
        return "Removal & Wipes"
    if c.tutor_target != "none" or c.pod_tutor_delta > 0:
        return "Tutors"
    if _is_draw_profile(c):
        return "Card Advantage / Draw"
    return "Synergy & Wincons"


def _card_tags_for_prompt(c: CardProfile, locked_fold: set[str]) -> list[str]:
    tags: list[str] = []
    if c.name.strip().casefold() in locked_fold:
        tags.append("LOCKED — DO NOT CUT")
    if c.game_changer:
        tags.append("Game Changer")
    if c.is_mass_land_denial:
        tags.append("Mass Land Denial")
    if c.is_mdfc_land:
        tags.append("MDFC Land")
    elif c.is_land:
        if c.is_basic:
            tags.append("Basic")
        if c.is_fetchland:
            tags.append("Fetch")
        if c.surveil_land:
            tags.append("Surveil")
        if c.etb_tapped == "always":
            tags.append("Enters Tapped")
    if c.is_free_interaction or c.free_with_commander:
        tags.append("Free Interaction")
    if c.grants_protection_or_silence or c.grants_creature_shroud_hexproof or c.makes_uncounterable:
        tags.append("Protection")
    if c.is_wincon or c.is_boss_creature or c.is_boss_planeswalker:
        tags.append("Wincon/Finisher")
    if c.has_delve:
        tags.append("Delve")
    if c.combo_tags:
        tags.append("Combo Piece")
    return tags


def _diagnose_bottlenecks(
    commander: CardProfile,
    mainboard: list[CardProfile],
    report: SimulationReport,
    combos: list[ComboLine] | None,
    goal: str,
) -> list[str]:
    """Identify actionable telemetry & structural bottlenecks from simulation results."""
    a = report.audit
    findings: list[str] = []

    if a.total_cards != 100:
        findings.append(f"Deck size is {a.total_cards} cards instead of exactly 100.")
    if not a.color_identity_valid or not a.singleton_valid:
        findings.append("Legality error flagged (color identity or duplicate non-basic cards).")

    if report.bracket == 2 or goal == "b2_battlecruiser":
        if a.game_changer_count > 0:
            findings.append(
                f"**Bracket 2 violation (Game Changers):** {a.game_changer_count}/0 ({', '.join(a.game_changers)}). Cut all Game Changers for Battlecruiser."
            )
        if a.mass_land_denial_count > 0:
            findings.append(
                f"**Bracket 2 violation (Mass Land Denial):** Contains {', '.join(a.mass_land_denial_cards)}."
            )
        if a.two_card_combos:
            findings.append(
                f"**Bracket 2 violation (2-Card Combo):** Detected {', '.join(a.two_card_combos)}."
            )
        if a.extra_turn_count >= 2:
            findings.append(
                f"**Bracket 2 violation (Extra Turns):** Contains {a.extra_turn_count} extra-turn spells (0-1 allowed)."
            )
    elif goal in ("b3_strict", "b3_anti_meta") or report.bracket <= 3:
        if a.game_changer_count > 3:
            findings.append(
                f"**Bracket 3 violation (Game Changers):** {a.game_changer_count}/3 ({', '.join(a.game_changers)}). Cut down to <= 3."
            )
        if a.permanent_fast_mana_gc_count > 0:
            findings.append(
                f"**Bracket 3 violation (Permanent Fast Mana):** {a.permanent_fast_mana_gc_count} ({', '.join(a.permanent_fast_mana_gcs)}). Cut all Permanent Fast Mana Game Changers."
            )
        if a.mass_land_denial_count > 0:
            findings.append(
                f"**Bracket 3 violation (Mass Land Denial):** Contains {', '.join(a.mass_land_denial_cards)}."
            )
        if a.extra_turn_count >= 2:
            findings.append(
                f"**Bracket 3 violation (Extra Turns):** Contains {a.extra_turn_count} extra-turn spells (0-1 allowed)."
            )
        early_combos = [cl.label for cl in (combos or []) if cl.is_early_two_card]
        if not early_combos and not a.bracket_3_legal and any("combo" in w.lower() for w in a.warnings):
            findings.append(
                f"**Bracket 3 violation (Early 2-Card Combo):** Detected {', '.join(a.two_card_combos)}."
            )
        elif early_combos:
            findings.append(
                f"**Bracket 3 violation (Early 2-Card Combo):** Detected {', '.join(early_combos)}."
            )
    elif report.bracket == 4:
        if a.game_changer_count > 6:
            findings.append(
                f"**Bracket 4 violation (Game Changers):** {a.game_changer_count}/6 ({', '.join(a.game_changers)}). Cut down to <= 6."
            )
        if a.permanent_fast_mana_gc_count > 3:
            findings.append(
                f"**Bracket 4 violation (Permanent Fast Mana):** {a.permanent_fast_mana_gc_count}/3 ({', '.join(a.permanent_fast_mana_gcs)}). Cut down to <= 3 Permanent Fast Mana GCs."
            )
        if a.mass_land_denial_count > 0:
            findings.append(
                f"**Bracket 4 violation (Mass Land Denial):** Contains {', '.join(a.mass_land_denial_cards)}."
            )

    mana_screw_cap = 8.0 if report.bracket >= 4 else 10.0
    if report.pct_mana_screw_t4 > mana_screw_cap:
        total_lands = a.land_count + a.mdfc_land_count
        findings.append(
            f"**High T4 Mana Screw ({report.pct_mana_screw_t4:.1f}% > {mana_screw_cap:.0f}%):** "
            f"Only {a.land_count} lands + {a.mdfc_land_count} MDFCs ({total_lands} total) and {a.ramp_count} ramp pieces."
        )
    if report.pct_color_screw_t4 > 4.0:
        findings.append(
            f"**Color Screw T4 ({report.pct_color_screw_t4:.1f}% > 4.0%):** Add untapped dual/fetch fixing or trim double-pip off-curve costs."
        )
    if report.mean_basic_fails_to_find >= 0.05:
        findings.append(
            f"**Basic-Ramp Fail-to-Find ({report.mean_basic_fails_to_find:.2f}/game):** "
            f"{a.basic_only_ramp_slots} basic-only ramp spells vs. {a.basic_land_count} basic lands."
        )

    mv_target = 2.00 if report.bracket >= 5 else (2.90 if report.bracket == 4 or goal == "b4_peak" else 3.40)
    if a.avg_nonland_cmc > mv_target:
        findings.append(
            f"**Heavy Curve (Avg Nonland MV {a.avg_nonland_cmc:.2f} > {mv_target:.2f}):** Trim top-heavy sorcery-speed cards for 1-2 MV efficiency."
        )
    if report.mean_dead_cards_in_hand_t4 >= 0.75:
        findings.append(
            f"**Hand Clunkiness ({report.mean_dead_cards_in_hand_t4:.2f} uncastable nonlands in hand at T4):** Lower top-end MV or boost early mana."
        )

    if commander.cmc <= 4 and report.pct_commander_by_t4 < 78.0:
        findings.append(
            f"**Slow Commander Deployment ({report.pct_commander_by_t4:.1f}% by T4, median T{report.median_commander_turn:.0f}):** Improve 1-2 MV ramp/fixing."
        )
    elif commander.cmc >= 5 and report.pct_commander_by_t4 < 58.0:
        findings.append(
            f"**Slow High-MV Commander ({report.pct_commander_by_t4:.1f}% by T4, median T{report.median_commander_turn:.0f}):** Needs faster acceleration."
        )

    prot_cnt = sum(
        1
        for c in mainboard
        if c.grants_protection_or_silence
        or c.grants_creature_shroud_hexproof
        or c.makes_uncounterable
        or c.is_free_interaction
        or c.interaction_kind in ("any_counter", "noncreature_counter", "redirect_or_veil")
    )
    if report.mean_commander_removals_by_t6 >= 0.60 and prot_cnt < 10:
        findings.append(
            f"**Commander Attrition ({report.mean_commander_removals_by_t6:.2f} removals/counters by T6):** "
            f"Only {prot_cnt} stack/protection pieces shielding {commander.name}."
        )

    if report.pct_engine_online_t4 < 55.0:
        findings.append(
            f"**Slow Midgame Setup (Engine + Interaction Online T4: {report.pct_engine_online_t4:.1f}% < 55%):** "
            f"Increase early draw engines ({a.draw_engine_count}) or cheap interaction ({a.stack_interaction_count} stack)."
        )

    if (goal == "b3_anti_meta" or report.bracket >= 4) and report.pct_survived_by_t4 < 75.0:
        findings.append(
            f"**Vulnerable to Fast Pods (Pod Survival T4: {report.pct_survived_by_t4:.1f}%):** "
            f"Currently {a.stack_interaction_count} stack, {a.free_interaction_count} free interaction, {a.stax_count} stax; add 0-1 MV disruption."
        )
    elif goal == "b3_anti_meta" and a.stack_interaction_count + a.free_interaction_count < 8:
        findings.append(
            f"**Light Stack Interaction for Anti-Meta ({a.stack_interaction_count} stack, {a.free_interaction_count} free):** "
            "Aim for >= 8-12 cheap/free stack answers + graveyard/artifact disruption within Bracket 3 rules."
        )

    if report.pct_wincon_ready_by_t6 < 35.0:
        findings.append(
            f"**Low Closing Speed (Win-Con Ready T6: {report.pct_wincon_ready_by_t6:.1f}%):** Clarify finishers, tutors, or evasion damage."
        )
    if report.bracket >= 4 and report.pct_win_before_loss_by_t6 < 25.0:
        findings.append(
            f"**Low Live T6 Win Rate ({report.pct_win_before_loss_by_t6:.1f}%):** Too slow or unprotected against Bracket {report.bracket} pressure."
        )

    seen_low = {f.lower() for f in findings}
    for w in a.warnings:
        w_clean = w.strip()
        if w_clean and not any(w_clean[:32].lower() in s for s in seen_low):
            findings.append(w_clean)
            seen_low.add(w_clean.lower())

    return findings


def build_agent_optimization_prompt(
    commander: CardProfile,
    mainboard: list[CardProfile],
    report: SimulationReport,
    *,
    partner_commander: CardProfile | None = None,
    combos: list[ComboLine] | None = None,
    optimization_goal: str = "b3_strict",
    constraints_note: str = "",
    locked_cards: set[str] | list[str] | None = None,
    deck_name: str = "",
    baseline_report: SimulationReport | None = None,
    diff_added: list[str] | None = None,
    diff_removed: list[str] | None = None,
) -> str:
    """Build a structured, copy-pasteable AI optimization prompt grounded in Monte Carlo telemetry."""
    goal_key = optimization_goal if optimization_goal in GOAL_METADATA else "b3_strict"
    goal_cfg = GOAL_METADATA[goal_key]
    a = report.audit
    cmdrs = [commander] + ([partner_commander] if partner_commander else [])
    all_cards = [*cmdrs, *mainboard]

    locked_fold = {str(n).strip().casefold() for n in (locked_cards or []) if str(n).strip()}
    locked_present = sorted({c.name for c in all_cards if c.name.strip().casefold() in locked_fold})

    lines: list[str] = []
    lines.append("# Commander Deck Optimization Brief (Monte Carlo Telemetry + Structural Audit)")
    lines.append("")
    lines.append(
        "You are an expert competitive & high-synergy MTG Commander deckbuilder. "
        "Analyze the Monte Carlo simulation metrics, diagnosed bottlenecks, and role-grouped 100-card list below, "
        "then propose surgical, high-impact card swaps."
    )
    lines.append("")
    lines.append("## Optimization Goal & Hard Constraints")
    if deck_name.strip():
        lines.append(f"- **Deck:** {deck_name.strip()}")
    lines.append(f"- **Commander:** {report.commander_name}")
    lines.append(f"- **Target Goal:** {goal_cfg['title']}")
    lines.append(f"- **Objective:** {goal_cfg['objective']}")
    lines.append(goal_cfg["constraints"])
    if locked_present:
        lines.append(
            f"- **Locked Must-Keep Cards (DO NOT CUT any of these {len(locked_present)} card(s)):** "
            f"{', '.join(locked_present)}"
        )
    elif locked_fold:
        locked_names = sorted({str(n).strip() for n in (locked_cards or []) if str(n).strip()})
        lines.append(f"- **Locked Must-Keep Cards (DO NOT CUT):** {', '.join(locked_names)}")
    if constraints_note.strip():
        lines.append(f"- **Additional User Notes / Constraints:** {constraints_note.strip()}")

    lines.append("")
    lines.append(
        f"## Simulated Telemetry (Bracket {report.bracket}, {report.runs:,} Monte Carlo Games, {report.turns} Turns)"
    )

    if baseline_report is not None:
        b = baseline_report
        lines.append(
            "_Evaluating **Candidate Deck B** against **Baseline Deck A** below._"
        )
        lines.append("")
        lines.append("| Metric | Deck B (Candidate) | Deck A (Baseline) | Delta (B - A) |")
        lines.append("| --- | --- | --- | --- |")

        def _delta_row(label: str, vb: float, va: float, suffix: str = "", prec: int = 1) -> str:
            d = vb - va
            sign = "+" if d > 0 else ""
            if prec == 0:
                return f"| {label} | {vb:.0f}{suffix} | {va:.0f}{suffix} | {sign}{d:.0f}{suffix} |"
            if prec == 2:
                return f"| {label} | {vb:.2f}{suffix} | {va:.2f}{suffix} | {sign}{d:.2f}{suffix} |"
            return f"| {label} | {vb:.1f}{suffix} | {va:.1f}{suffix} | {sign}{d:.1f}{suffix} |"

        lines.append(f"| Card Count / B3 Legal | {a.total_cards} / {'YES' if a.bracket_3_legal else 'NO'} | {b.audit.total_cards} / {'YES' if b.audit.bracket_3_legal else 'NO'} | - |")
        lines.append(_delta_row("Lands + MDFCs", float(a.land_count + a.mdfc_land_count), float(b.audit.land_count + b.audit.mdfc_land_count), "", 0))
        lines.append(_delta_row("Avg Nonland MV", a.avg_nonland_cmc, b.audit.avg_nonland_cmc, "", 2))
        lines.append(_delta_row("Mana Screw T4", report.pct_mana_screw_t4, b.pct_mana_screw_t4, "%"))
        lines.append(_delta_row("Color Screw T4", report.pct_color_screw_t4, b.pct_color_screw_t4, "%"))
        lines.append(_delta_row("Commander Out by T3", report.pct_commander_by_t3, b.pct_commander_by_t3, "%"))
        lines.append(_delta_row("Commander Out by T4", report.pct_commander_by_t4, b.pct_commander_by_t4, "%"))
        lines.append(_delta_row("Cmdr Removals by T6", report.mean_commander_removals_by_t6, b.mean_commander_removals_by_t6, "", 2))
        lines.append(_delta_row("Engine + Interaction T4", report.pct_engine_online_t4, b.pct_engine_online_t4, "%"))
        lines.append(_delta_row("Survived Pod Pushes T4", report.pct_survived_by_t4, b.pct_survived_by_t4, "%"))
        lines.append(_delta_row("Survived Pod Pushes T6", report.pct_survived_by_t6, b.pct_survived_by_t6, "%"))
        lines.append(_delta_row("Win-Con Ready T6", report.pct_wincon_ready_by_t6, b.pct_wincon_ready_by_t6, "%"))
        lines.append(_delta_row("Win-Con Ready T8", report.pct_wincon_ready_by_t8, b.pct_wincon_ready_by_t8, "%"))
        lines.append(_delta_row("Live Win Before Loss T6", report.pct_win_before_loss_by_t6, b.pct_win_before_loss_by_t6, "%"))
        lines.append(_delta_row("Live Win Before Loss T8", report.pct_win_before_loss_by_t8, b.pct_win_before_loss_by_t8, "%"))
        lines.append(_delta_row("Dead Clunky Cards T4", report.mean_dead_cards_in_hand_t4, b.mean_dead_cards_in_hand_t4, "", 2))
        if diff_removed or diff_added:
            lines.append("")
            lines.append(
                f"- **Swaps Tested So Far (A -> B):** Cut {', '.join(diff_removed or ['(none)'])} -> "
                f"Added {', '.join(diff_added or ['(none)'])}"
            )
    else:
        lines.append("| Metric | Value | Notes |")
        lines.append("| --- | --- | --- |")
        lines.append(
            f"| Total Cards / Bracket 3 Legal | {a.total_cards} / **{'YES' if a.bracket_3_legal else 'NO'}** | "
            f"CI Valid: {a.color_identity_valid}, Singleton: {a.singleton_valid} |"
        )
        lines.append(
            f"| Lands + MDFCs | **{a.land_count} lands + {a.mdfc_land_count} MDFCs = {a.land_count + a.mdfc_land_count}** | "
            f"{a.basic_land_count} basics, {a.fetchland_count} fetches, {a.surveil_land_count} surveil |"
        )
        lines.append(
            f"| Curve & Acceleration | Avg Nonland MV **{a.avg_nonland_cmc:.2f}** | "
            f"{a.ramp_count} ramp ({a.fast_mana_count} fast mana), {a.tutor_count} tutors |"
        )
        lines.append(
            f"| Interaction & Engines | {a.draw_engine_count} draw engines | "
            f"{a.stack_interaction_count} stack ({a.free_interaction_count} free), {a.stax_count} stax |"
        )
        lines.append(
            f"| Mana T2 / T3 / T4 / T6 | {report.mean_mana_t2:.2f} / {report.mean_mana_t3:.2f} / {report.mean_mana_t4:.2f} / {report.mean_mana_t6:.2f} | "
            f"Basic-Ramp Fails: {report.mean_basic_fails_to_find:.2f}/game |"
        )
        lines.append(
            f"| Mana Screw T4 / Color Screw T4 | **{report.pct_mana_screw_t4:.1f}%** / **{report.pct_color_screw_t4:.1f}%** | "
            f"Dead Cards Hand T4: {report.mean_dead_cards_in_hand_t4:.2f} |"
        )
        lines.append(
            f"| Commander Out T3 / T4 | **{report.pct_commander_by_t3:.1f}%** / **{report.pct_commander_by_t4:.1f}%** | "
            f"Median T{report.median_commander_turn:.0f}; Removed/Countered by T6: {report.mean_commander_removals_by_t6:.2f} |"
        )
        lines.append(
            f"| Engine + Interaction Online T4 | **{report.pct_engine_online_t4:.1f}%** | "
            f"Survived Pod T4 / T6: **{report.pct_survived_by_t4:.1f}% / {report.pct_survived_by_t6:.1f}%**, Disrupts T6: {report.mean_disruptions_by_t6:.2f} |"
        )
        lines.append(
            f"| Win-Con Ready T6 / Live Win T6 | **{report.pct_wincon_ready_by_t6:.1f}%** / **{report.pct_win_before_loss_by_t6:.1f}%** | "
            f"Win-Con T8 / Live T8: **{report.pct_wincon_ready_by_t8:.1f}% / {report.pct_win_before_loss_by_t8:.1f}%**, Board T6: {report.mean_board_power_t6:.1f} |"
        )

    if report.expected_setup_turns > 0:
        lines.append(
            f"| Dec 14 Setup-Turn Pacing (~{report.expected_setup_turns}T) | "
            f"Early Win < T{report.expected_setup_turns}: **{report.pct_win_before_setup_turns:.1f}%** | "
            f"Median Win: {f'T{report.median_win_turn:.0f}' if report.median_win_turn is not None else '—'}, "
            f"Abrupt Wins: {report.pct_abrupt_wins:.0f}% |"
        )
    lines.append("")
    lines.append(
        f"- **Detected Archetypes:** {', '.join(a.detected_archetypes) if a.detected_archetypes else '(General Value / Midrange)'}"
    )
    lines.append(
        f"- **Game Changers ({a.game_changer_count}, {a.permanent_fast_mana_gc_count} Permanent Fast Mana):** {', '.join(a.game_changers) if a.game_changers else 'None'}"
    )
    if combos:
        combo_strs = [
            f"{cl.label}{' [EARLY 2-CARD B3 FLAG]' if cl.is_early_two_card else ''}"
            for cl in combos[:12]
        ]
        lines.append(f"- **Commander Spellbook Combos ({len(combos)}):** {'; '.join(combo_strs)}")
    elif a.two_card_combos:
        lines.append(f"- **Detected 2-Card Combos ({len(a.two_card_combos)}):** {'; '.join(a.two_card_combos)}")
    else:
        lines.append("- **Detected Combos:** None")

    bottlenecks = _diagnose_bottlenecks(commander, mainboard, report, combos, goal_key)
    lines.append("")
    lines.append("## Auto-Diagnosed Bottlenecks & Warnings")
    if bottlenecks:
        for item in bottlenecks:
            lines.append(f"- {item}")
    else:
        lines.append("- No major structural or curve bottlenecks triggered; focus on marginal card-quality upgrades.")

    if report.criteria_report:
        lines.append("")
        lines.append(f"## Bracket {report.bracket} Expectations & Data Fit Scorecard (Dec 14)")
        if report.bracket_overview:
            lines.append(report.bracket_overview)
            lines.append("")
        for cr in report.criteria_report:
            lines.append(
                f"- **[{cr.verdict_label.upper()}] {cr.criterion}:** {cr.evidence} "
                f"_(Expectation: {cr.expectation})_"
            )
    elif report.advisory_warnings:
        lines.append("")
        lines.append("## Dec 14 Soft Guidance & Pacing Advisories (Not Hard Deckbuilding Bans)")
        for adv_line in report.advisory_warnings:
            lines.append(f"- {adv_line}")

    # Group full 100-card decklist deterministically by simulator role
    grouped: OrderedDict[str, list[CardProfile]] = OrderedDict(
        (sec, []) for sec in ROLE_SECTION_ORDER
    )
    for card in all_cards:
        grouped[_classify_card_role_for_prompt(card)].append(card)

    lines.append("")
    lines.append(f"## Current Decklist Grouped by Simulator Role ({len(all_cards)} Cards Total)")
    for sec in ROLE_SECTION_ORDER:
        items = grouped[sec]
        if not items:
            continue
        collapsed: OrderedDict[str, tuple[int, CardProfile]] = OrderedDict()
        for c in sorted(items, key=lambda x: (x.cmc, x.name)):
            key = c.name
            if key in collapsed:
                cnt, rep_card = collapsed[key]
                collapsed[key] = (cnt + 1, rep_card)
            else:
                collapsed[key] = (1, c)
        lines.append(f"### {sec} ({len(items)})")
        for cnt, card_prof in collapsed.values():
            tags = _card_tags_for_prompt(card_prof, locked_fold)
            tag_str = f" [{' | '.join(tags)}]" if tags else ""
            mv_str = f"MV {int(card_prof.cmc) if float(card_prof.cmc).is_integer() else card_prof.cmc}"
            lines.append(f"- {cnt}x {card_prof.name} ({mv_str}){tag_str}")

    lines.append("")
    lines.append("## Strict Response Contract")
    lines.append(
        "Please respond with ALL three sections in order:\n"
        "1. **Prioritized `OUT -> IN` Swaps:** Group recommendations into numbered swaps (`OUT: <Card> -> IN: <Card>`), "
        "explicitly tying each swap to one of the Telemetry Bottlenecks or Warnings above (and never cutting any `[LOCKED — DO NOT CUT]` card).\n"
        "2. **Legality & Ratio Verification:** Explicitly state the final exact card count (`100`), "
        "Land + MDFC total, Average Nonland MV trend, Singleton & Color Identity compliance, and target Bracket compliance (including Game Changers count `<= 3` and `0` MLD/early 2-card combos if Bracket 3).\n"
        "3. **Copy-Pasteable Full 100-Card Decklist Block:** Output a single clean fenced ```` ```text ```` block formatted as `# Commander` followed by `# Mainboard` using `1x Card Name` per line (or `Nx` for Basics), with NO commentary or tags inside the block so I can paste it straight into `emmagicks` **Compare (Deck B)**."
    )
    return "\n".join(lines) + "\n"
