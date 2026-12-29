"""December 14, 2026 Commander Bracket soft natural-language & pacing advisories.

These checks evaluate the "PLAYERS EXPECT" portion of the Dec 14, 2026 Commander Brackets
framework (setup-turn pacing, telegraphed vs. abrupt wins, extra-turn chaining, oppressive
lock pressure, and competitive consistency/velocity) without flipping hard ``bracket_legal``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel

from commander_sim.combo_models import ComboLine
from commander_sim.tagger import CardProfile

if TYPE_CHECKING:
    from commander_sim.simulator import BracketAudit

EXPECTED_SETUP_TURNS: dict[int, int] = {
    1: 9,
    2: 8,
    3: 7,
    4: 5,
    5: 0,
}

AdvisorySeverity = Literal["info", "caution", "mismatch"]
AdvisoryCategory = Literal[
    "pacing",
    "telegraphing",
    "extra_turns",
    "stax_pressure",
    "consistency",
    "readiness",
]


class BracketAdvisory(BaseModel):
    """Structured advisory warning derived from Dec 14, 2026 soft bracket expectations."""

    code: str
    severity: AdvisorySeverity
    category: AdvisoryCategory
    title: str
    detail: str
    suggested_bracket: int | None = None


def format_advisory_line(adv: BracketAdvisory) -> str:
    """Format a `BracketAdvisory` as a concise single-line text warning."""
    prefix = adv.severity.upper()
    sugg = f" (consider Bracket {adv.suggested_bracket})" if adv.suggested_bracket else ""
    return f"[{prefix}] {adv.title}: {adv.detail}{sugg}"


def _suggested_bracket_for_turn(turn: float | None, current_bracket: int) -> int | None:
    if turn is None:
        return min(5, current_bracket + 1)
    if turn <= 4:
        return 5
    if turn <= 6:
        return 4
    if turn <= 7:
        return 3
    if turn <= 8:
        return 2
    return None


def _evaluate_static_soft_rules(
    bracket: int,
    audit: BracketAudit,
    all_cards: list[CardProfile],
    combos: list[ComboLine] | None,
) -> list[BracketAdvisory]:
    """Evaluate card-composition soft expectations independent of simulation outcomes."""
    out: list[BracketAdvisory] = []
    combo_list = combos or []

    # 1. Intentional extra-turn chaining (B1-B3 allow 0-1, but chaining/looping violates intent)
    if bracket in (1, 2, 3) and audit.extra_turn_count == 1:
        has_inf_turns = any(
            any("infinite turns" in pr.lower() or "near-infinite turns" in pr.lower() for pr in (cl.produces or ()))
            for cl in combo_list
        )
        if has_inf_turns:
            out.append(
                BracketAdvisory(
                    code="extra_turn_infinite_loop",
                    severity="mismatch",
                    category="extra_turns",
                    title="Infinite Extra-Turn Loop",
                    detail=(
                        f"Deck includes a combo line that produces infinite/near-infinite turns, "
                        f"conflicting with Bracket {bracket}'s single-extra-turn expectation."
                    ),
                    suggested_bracket=4,
                )
            )
        else:
            recurs_or_copy = sum(
                1
                for c in all_cards
                if c.returns_inst_sorc_from_gy
                or c.copies_own_spells
                or c.grants_turn_gy_play
                or c.grants_turn_inst_sorc_flashback
                or (c.is_extra_turn and c.buyback_cost > 0)
            )
            if recurs_or_copy >= 2:
                out.append(
                    BracketAdvisory(
                        code="extra_turn_chaining_risk",
                        severity="caution",
                        category="extra_turns",
                        title="Extra-Turn Chaining Risk",
                        detail=(
                            f"Single extra-turn spell is paired with {recurs_or_copy} recursion/copy/replay "
                            f"effects, which can chain turns beyond Bracket {bracket} expectations."
                        ),
                        suggested_bracket=4 if bracket == 3 else bracket + 1,
                    )
                )

    # 2. Oppressive stax / hand-lock / cast-lock pressure
    max_hand_red = max((c.ast_opp_max_hand_reduction for c in all_cards), default=0)
    max_discard_each = max((c.ast_opp_discard_each for c in all_cards), default=0)
    has_even_lock = any(c.blocks_even_mv_spells for c in all_cards)
    has_cast_lock = any(c.opp_cast_restriction_stax for c in all_cards)
    has_rep_edict = any(c.ast_repeatable_edict for c in all_cards)

    if bracket in (1, 2):
        if max_hand_red >= 5 or max_discard_each >= 5 or has_even_lock or has_cast_lock or audit.stax_count >= 3:
            reasons: list[str] = []
            if max_hand_red >= 5 or max_discard_each >= 5:
                reasons.append("severe hand-size/discard lock")
            if has_even_lock or has_cast_lock:
                reasons.append("hard spell-casting restriction")
            if audit.stax_count >= 3:
                reasons.append(f"{audit.stax_count} stax pieces")
            out.append(
                BracketAdvisory(
                    code="stax_lock_pressure",
                    severity="mismatch",
                    category="stax_pressure",
                    title="High Resource/Lock Pressure",
                    detail=(
                        f"Contains {', '.join(reasons)}, which conflicts with Bracket {bracket}'s "
                        "expectation of low-pressure, proactive showcase gameplay."
                    ),
                    suggested_bracket=4 if (max_hand_red >= 7 or has_even_lock) else 3,
                )
            )
        elif audit.stax_count >= 2 or has_rep_edict:
            out.append(
                BracketAdvisory(
                    code="stax_moderate_pressure",
                    severity="caution",
                    category="stax_pressure",
                    title="Moderate Stax / Edict Pressure",
                    detail=(
                        f"Contains {audit.stax_count} stax piece(s)"
                        f"{' and repeatable edict effects' if has_rep_edict else ''}; "
                        f"confirm table comfort in Bracket {bracket} Rule 0."
                    ),
                    suggested_bracket=3,
                )
            )
    elif bracket == 3:
        if max_hand_red >= 7 or max_discard_each >= 7 or has_even_lock or audit.stax_count >= 4:
            reasons_b3: list[str] = []
            if max_hand_red >= 7 or max_discard_each >= 7:
                reasons_b3.append("full hand-wipe lock")
            if has_even_lock:
                reasons_b3.append("even-MV cast lock")
            if audit.stax_count >= 4:
                reasons_b3.append(f"{audit.stax_count} stax pieces")
            out.append(
                BracketAdvisory(
                    code="stax_heavy_b3",
                    severity="caution",
                    category="stax_pressure",
                    title="Heavy Lock Density for Clash",
                    detail=(
                        f"Contains {', '.join(reasons_b3)}, which can feel oppressive against "
                        "Bracket 3's splashy, board-forward game plans."
                    ),
                    suggested_bracket=4,
                )
            )

    # 3. Static telegraphing risks (3+-card infinite/win combos, Ad Nauseam, Polymorph haymakers)
    has_ad_naus = any(c.is_ad_nauseam for c in all_cards)
    has_3card_inf = any(
        len(cl.pieces) >= 3
        and any(
            any(k in pr.lower() for k in ("infinite", "near-infinite", "win the game"))
            for pr in (cl.produces or ())
        )
        for cl in combo_list
    )
    has_poly_cheat = "Polymorph / Cheat" in audit.detected_archetypes
    if bracket in (1, 2) and (has_3card_inf or has_ad_naus or has_poly_cheat):
        signals: list[str] = []
        if has_3card_inf:
            signals.append("3+-card infinite/win combo line(s)")
        if has_ad_naus:
            signals.append("Ad Nauseam burst draw")
        if has_poly_cheat:
            signals.append("Polymorph/haymaker cheat package")
        out.append(
            BracketAdvisory(
                code="telegraphing_burst_package",
                severity="caution",
                category="telegraphing",
                title="Non-Telegraphed Win Package",
                detail=(
                    f"Deck runs {', '.join(signals)}. Bracket {bracket} players expect incremental "
                    "win conditions telegraphed over several turns."
                ),
                suggested_bracket=4 if (has_ad_naus or has_3card_inf) else 3,
            )
        )

    # 4. Consistency / non-GC fast mana velocity
    if bracket == 1:
        if (
            audit.tutor_count >= 2
            or audit.fast_mana_count >= 2
            or audit.free_interaction_count >= 1
            or (audit.avg_nonland_cmc < 2.60 and audit.draw_engine_count + audit.ramp_count >= 18)
        ):
            out.append(
                BracketAdvisory(
                    code="consistency_b1_tuned",
                    severity="mismatch" if (audit.tutor_count >= 4 or audit.fast_mana_count >= 3) else "caution",
                    category="consistency",
                    title="Competitive Efficiency for Exhibition",
                    detail=(
                        f"{audit.tutor_count} tutor(s), {audit.fast_mana_count} fast-mana piece(s), "
                        f"{audit.free_interaction_count} free answer(s), Avg MV {audit.avg_nonland_cmc:.2f} "
                        "may outpace Bracket 1 flavor-first decks."
                    ),
                    suggested_bracket=2,
                )
            )
    elif bracket == 2:
        if (
            audit.tutor_count >= 4
            or audit.fast_mana_count >= 3
            or audit.free_interaction_count >= 2
            or audit.avg_nonland_cmc < 2.40
        ):
            out.append(
                BracketAdvisory(
                    code="consistency_b2_tuned",
                    severity="caution",
                    category="consistency",
                    title="High Consistency / Velocity for Battlecruiser",
                    detail=(
                        f"{audit.tutor_count} tutor(s), {audit.fast_mana_count} fast-mana piece(s), "
                        f"{audit.free_interaction_count} free answer(s), Avg MV {audit.avg_nonland_cmc:.2f} "
                        "looks tuned closer to Bracket 3 Clash."
                    ),
                    suggested_bracket=3,
                )
            )
    elif bracket == 3:
        if audit.fast_mana_count >= 5 or audit.tutor_count >= 6:
            out.append(
                BracketAdvisory(
                    code="consistency_b3_velocity",
                    severity="caution",
                    category="consistency",
                    title="High Tutor / Fast-Mana Velocity for Clash",
                    detail=(
                        f"{audit.tutor_count} tutor(s) and {audit.fast_mana_count} fast-mana piece(s) "
                        "(even without Permanent Fast Mana Game Changers) push consistency toward Bracket 4."
                    ),
                    suggested_bracket=4,
                )
            )

    return out


def evaluate_deck_advisories(
    bracket: int,
    audit: BracketAudit,
    all_cards: list[CardProfile],
    combos: list[ComboLine] | None = None,
    *,
    pct_win_before_setup_turns: float | None = None,
    total_win_rate_pct: float | None = None,
    median_win_turn: float | None = None,
    p25_win_turn: float | None = None,
    pct_abrupt_wins: float | None = None,
    pct_wincon_ready_by_t8: float | None = None,
    pct_win_before_loss_by_t6: float | None = None,
) -> list[BracketAdvisory]:
    """Evaluate Dec 14, 2026 soft natural-language & probabilistic pacing advisories for a deck."""
    out: list[BracketAdvisory] = []
    setup_turns = EXPECTED_SETUP_TURNS.get(bracket, 0)

    # Probabilistic early-win pacing check (when simulation telemetry is provided)
    if (
        setup_turns > 0
        and pct_win_before_setup_turns is not None
        and total_win_rate_pct is not None
    ):
        early_cap = setup_turns - 1
        if pct_win_before_setup_turns >= 25.0 or (
            median_win_turn is not None
            and median_win_turn < setup_turns
            and total_win_rate_pct >= 30.0
        ):
            sugg = _suggested_bracket_for_turn(p25_win_turn or median_win_turn, bracket)
            if sugg is not None and sugg <= bracket:
                sugg = min(5, bracket + 1)
            out.append(
                BracketAdvisory(
                    code="pacing_too_fast",
                    severity="mismatch",
                    category="pacing",
                    title=f"Faster Than Bracket {bracket} Setup Window (~{setup_turns} Turns)",
                    detail=(
                        f"Wins by Turn {early_cap} in {pct_win_before_setup_turns:.1f}% of simulated games"
                        f"{f' (median win T{median_win_turn:.0f})' if median_win_turn is not None else ''}"
                        f"{f', P25 win T{p25_win_turn:.0f}' if p25_win_turn is not None else ''}."
                    ),
                    suggested_bracket=sugg,
                )
            )
        elif pct_win_before_setup_turns >= 12.0:
            sugg = min(5, bracket + 1)
            out.append(
                BracketAdvisory(
                    code="pacing_borderline_fast",
                    severity="caution",
                    category="pacing",
                    title=f"Borderline Fast for Bracket {bracket} Setup Window (~{setup_turns} Turns)",
                    detail=(
                        f"High-roll wins close by Turn {early_cap} in {pct_win_before_setup_turns:.1f}% "
                        "of simulated games; mention expected speed in Rule 0."
                    ),
                    suggested_bracket=sugg,
                )
            )

    # Abrupt / non-telegraphed win-rate check from simulation outcomes
    if total_win_rate_pct is not None and pct_abrupt_wins is not None:
        if bracket in (1, 2) and total_win_rate_pct >= 15.0 and pct_abrupt_wins >= 40.0:
            sev: AdvisorySeverity = "mismatch" if pct_abrupt_wins >= 65.0 else "caution"
            out.append(
                BracketAdvisory(
                    code="telegraphing_abrupt_wins",
                    severity=sev,
                    category="telegraphing",
                    title=f"Abrupt Wins ({pct_abrupt_wins:.0f}% of Victories)",
                    detail=(
                        f"{pct_abrupt_wins:.0f}% of wins come from combos or sudden burst turns with "
                        f"little prior board presence. Bracket {bracket} favors telegraphed, incremental wins."
                    ),
                    suggested_bracket=4 if pct_abrupt_wins >= 65.0 else 3,
                )
            )
        elif bracket == 3 and total_win_rate_pct >= 20.0 and pct_abrupt_wins >= 55.0:
            sev_b3: AdvisorySeverity = "mismatch" if pct_abrupt_wins >= 75.0 else "caution"
            out.append(
                BracketAdvisory(
                    code="telegraphing_abrupt_b3",
                    severity=sev_b3,
                    category="telegraphing",
                    title=f"Low-Board Abrupt Win Share ({pct_abrupt_wins:.0f}%)",
                    detail=(
                        f"{pct_abrupt_wins:.0f}% of wins happen abruptly without building a prior board. "
                        "Dec 14 assigns abrupt zero-board wins to Bracket 4 rather than Bracket 3 Clash."
                    ),
                    suggested_bracket=4,
                )
            )

    # Static natural-language rules
    out.extend(_evaluate_static_soft_rules(bracket, audit, all_cards, combos))

    # Readiness / under-powered informational advisories for B4 & B5
    if (
        bracket == 4
        and pct_wincon_ready_by_t8 is not None
        and pct_wincon_ready_by_t8 < 20.0
        and audit.stack_interaction_count + audit.free_interaction_count + audit.stax_count < 4
    ):
        out.append(
            BracketAdvisory(
                code="readiness_underpowered_b4",
                severity="info",
                category="readiness",
                title="Light Disruption / Slow Clock for Bracket 4",
                detail=(
                    f"Win-con ready by T8 is {pct_wincon_ready_by_t8:.1f}% with limited cheap interaction; "
                    "this list may feel more comfortable in Bracket 3."
                ),
                suggested_bracket=3,
            )
        )
    elif (
        bracket >= 5
        and pct_win_before_loss_by_t6 is not None
        and pct_win_before_loss_by_t6 < 10.0
        and (audit.fast_mana_count < 4 or audit.stack_interaction_count + audit.free_interaction_count < 6)
    ):
        out.append(
            BracketAdvisory(
                code="readiness_underpowered_b5",
                severity="info",
                category="readiness",
                title="Below Typical cEDH Speed / Interaction Floor",
                detail=(
                    f"Live win before loss by T6 is {pct_win_before_loss_by_t6:.1f}% "
                    f"({audit.fast_mana_count} fast mana, {audit.stack_interaction_count} stack interaction)."
                ),
                suggested_bracket=4,
            )
        )

    return out


def evaluate_pod_seat_advisories(
    bracket: int,
    audit: BracketAudit,
    all_cards: list[CardProfile],
    combos: list[ComboLine] | None,
    *,
    wins: int,
    games: int,
    pct_win_before_setup_turns: float,
    early_wins: int,
    median_win_turn: float | None,
    p25_win_turn: float | None,
    pct_abrupt_wins: float,
) -> list[BracketAdvisory]:
    """Evaluate Dec 14 advisories for a single seat inside a 4-deck `simulate_pod` run."""
    out: list[BracketAdvisory] = []
    setup_turns = EXPECTED_SETUP_TURNS.get(bracket, 0)
    win_rate_pct = 100.0 * wins / max(1, games)

    if setup_turns > 0:
        early_cap = setup_turns - 1
        early_share_of_wins = early_wins / max(1, wins)
        if pct_win_before_setup_turns >= 15.0 or (
            pct_win_before_setup_turns >= 8.0 and early_share_of_wins >= 0.45
        ):
            sugg = _suggested_bracket_for_turn(p25_win_turn or median_win_turn, bracket)
            if sugg is not None and sugg <= bracket:
                sugg = min(5, bracket + 1)
            out.append(
                BracketAdvisory(
                    code="pod_pacing_too_fast",
                    severity="mismatch",
                    category="pacing",
                    title=f"Pod Wins Ahead of Bracket {bracket} Setup Window (~{setup_turns}T)",
                    detail=(
                        f"Closed games by Turn {early_cap} in {pct_win_before_setup_turns:.1f}% of pod games "
                        f"({early_wins}/{max(1, wins)} of its wins)."
                    ),
                    suggested_bracket=sugg,
                )
            )
        elif pct_win_before_setup_turns >= 6.0:
            out.append(
                BracketAdvisory(
                    code="pod_pacing_borderline",
                    severity="caution",
                    category="pacing",
                    title=f"Occasional Early Pod Wins (< T{setup_turns})",
                    detail=(
                        f"Won by Turn {early_cap} in {pct_win_before_setup_turns:.1f}% of pod games "
                        f"({win_rate_pct:.1f}% overall pod win rate)."
                    ),
                    suggested_bracket=min(5, bracket + 1),
                )
            )

    if bracket in (1, 2) and wins >= 3 and pct_abrupt_wins >= 40.0:
        out.append(
            BracketAdvisory(
                code="pod_telegraphing_abrupt",
                severity="mismatch" if pct_abrupt_wins >= 65.0 else "caution",
                category="telegraphing",
                title=f"Combo / Alt-Win Share ({pct_abrupt_wins:.0f}%)",
                detail=(
                    f"{pct_abrupt_wins:.0f}% of pod wins came from combo or alternate wins rather than "
                    f"telegraphed combat damage expected in Bracket {bracket}."
                ),
                suggested_bracket=4 if pct_abrupt_wins >= 65.0 else 3,
            )
        )
    elif bracket == 3 and wins >= 3 and pct_abrupt_wins >= 55.0:
        out.append(
            BracketAdvisory(
                code="pod_telegraphing_abrupt_b3",
                severity="mismatch" if pct_abrupt_wins >= 75.0 else "caution",
                category="telegraphing",
                title=f"High Non-Combat Win Share ({pct_abrupt_wins:.0f}%)",
                detail=(
                    f"{pct_abrupt_wins:.0f}% of pod wins came from abrupt combo/alt-win finishes "
                    "rather than Bracket 3 board conversion."
                ),
                suggested_bracket=4,
            )
        )

    out.extend(_evaluate_static_soft_rules(bracket, audit, all_cards, combos))
    return out


BRACKET_OVERVIEWS: dict[int, dict[str, str]] = {
    1: {
        "name": "Bracket 1 — Exhibition",
        "tagline": "Theme, flavor, and creativity come first",
        "overview": (
            "Relaxed, low-pressure games where flavor and novelty matter more than power. "
            "Players expect around 9 turns of setup before anyone loses, telegraphed board-based wins, "
            "and 0 Game Changers, 2-card combos, or Mass Land Denial."
        ),
    },
    2: {
        "name": "Bracket 2 — Battlecruiser",
        "tagline": "Proactive, social games where every deck shines",
        "overview": (
            "Low-pressure games designed so every deck gets to showcase its plan. "
            "Players expect around 8 turns of setup before losing, incremental wins telegraphed "
            "over several turns, and 0 Game Changers, 2-card combos, or Mass Land Denial."
        ),
    },
    3: {
        "name": "Bracket 3 — Clash",
        "tagline": "Dynamic, focused synergy with regular interaction",
        "overview": (
            "Splashy, consistent decks backed by regular disruption. Players expect around "
            "7 turns of setup before losing, wins that convert an established board in 1–2 turns, "
            "up to 3 non-fast-mana Game Changers, and 0 2-card combos or Mass Land Denial."
        ),
    },
    4: {
        "name": "Bracket 4 — High-Power",
        "tagline": "Explosive threats, incisive disruption, and abrupt finishes",
        "overview": (
            "Fast, high-powered Magic featuring potent threats, strong protection, and abrupt win "
            "conditions from little or no prior board. Players expect around 5 turns of setup before "
            "losing, up to 6 Game Changers (max 3 Permanent Fast Mana), and 0 Mass Land Denial."
        ),
    },
    5: {
        "name": "Bracket 5 — Unlimited (cEDH)",
        "tagline": "Competitive EDH with victory as the top priority",
        "overview": (
            "No Bracket card restrictions — decks are tuned to win or stop wins on any turn with "
            "fast mana, compact combos, tutors, and dense 0–1 mana stack interaction."
        ),
    },
}

CriterionStatus = Literal["pass", "caution", "fail", "info"]


class BracketCriterionResult(BaseModel):
    """Single player-facing Bracket expectation paired with concrete deck and simulation evidence."""

    id: Literal[
        "deck_restrictions",
        "setup_turns",
        "win_style",
        "table_pressure",
        "velocity_and_turns",
    ]
    criterion: str
    expectation: str
    status: CriterionStatus
    verdict_label: str
    evidence: str
    suggested_bracket: int | None = None


def _deck_restrictions_result(bracket: int, audit: BracketAudit) -> BracketCriterionResult:
    if bracket in (1, 2):
        expectation = (
            "100-card singleton in color identity; 0 Game Changers, 0 two-card combos, "
            "0 Mass Land Denial, and 0–1 extra-turn spells."
        )
    elif bracket == 3:
        expectation = (
            "100-card singleton in color identity; 0–3 Game Changers (0 Permanent Fast Mana), "
            "0 two-card combos, 0 Mass Land Denial, and 0–1 extra-turn spells."
        )
    elif bracket == 4:
        expectation = (
            "100-card singleton in color identity; 0–6 Game Changers (max 3 Permanent Fast Mana) "
            "and 0 Mass Land Denial."
        )
    else:
        expectation = "100-card singleton in color identity; no Game Changer, combo, extra-turn, or MLD caps."

    gc_txt = (
        f"{audit.game_changer_count} Game Changer{'s' if audit.game_changer_count != 1 else ''}"
        + (f" ({', '.join(audit.game_changers[:4])}{'…' if len(audit.game_changers) > 4 else ''})" if audit.game_changers else "")
    )
    pfm_txt = (
        f", {audit.permanent_fast_mana_gc_count} Permanent Fast Mana"
        + (f" ({', '.join(audit.permanent_fast_mana_gcs[:3])})" if audit.permanent_fast_mana_gcs else "")
        if bracket in (3, 4) or audit.permanent_fast_mana_gc_count > 0
        else ""
    )
    combo_txt = (
        f"{len(audit.two_card_combos)} two-card combo{'s' if len(audit.two_card_combos) != 1 else ''}"
        + (f" ({', '.join(audit.two_card_combos[:2])})" if audit.two_card_combos else "")
    )
    mld_txt = (
        f"{audit.mass_land_denial_count} Mass Land Denial"
        + (f" ({', '.join(audit.mass_land_denial_cards[:2])})" if audit.mass_land_denial_cards else "")
    )
    ci_txt = "color identity valid" if audit.color_identity_valid else "off-color card(s) found"
    sing_txt = "singleton valid" if audit.singleton_valid else "duplicate non-basic card(s) found"
    evidence = (
        f"{audit.total_cards} cards ({ci_txt}, {sing_txt}); {gc_txt}{pfm_txt}; "
        f"{combo_txt}; {audit.extra_turn_count} extra-turn spell{'s' if audit.extra_turn_count != 1 else ''}; "
        f"{mld_txt}."
    )
    passed = bool(audit.bracket_legal and audit.singleton_valid)
    sugg: int | None = None
    if not passed and audit.total_cards == 100 and audit.color_identity_valid and audit.singleton_valid:
        if audit.mass_land_denial_count > 0 or audit.game_changer_count > 6 or audit.permanent_fast_mana_gc_count > 3:
            sugg = 5
        elif (
            bracket <= 3
            and (
                audit.game_changer_count > 3
                or audit.permanent_fast_mana_gc_count > 0
                or len(audit.two_card_combos) > 0
                or audit.extra_turn_count >= 2
            )
        ):
            sugg = 4
        elif bracket <= 2 and audit.game_changer_count > 0:
            sugg = 3
    return BracketCriterionResult(
        id="deck_restrictions",
        criterion="Card & Combo Restrictions",
        expectation=expectation,
        status="pass" if passed else "fail",
        verdict_label="Fulfills" if passed else "Violates Limit",
        evidence=evidence,
        suggested_bracket=sugg,
    )


def _table_pressure_result(
    bracket: int,
    audit: BracketAudit,
    all_cards: list[CardProfile],
    *,
    mean_disruptions_by_t6: float | None = None,
    pct_survived_by_t4: float | None = None,
    pct_survived_by_t6: float | None = None,
    pod_counters_cast: float | None = None,
    pod_counterwars_won: float | None = None,
    pod_survival_pct: float | None = None,
) -> BracketCriterionResult:
    max_hand_red = max((c.ast_opp_max_hand_reduction for c in all_cards), default=0)
    max_discard_each = max((c.ast_opp_discard_each for c in all_cards), default=0)
    has_even_lock = any(c.blocks_even_mv_spells for c in all_cards)
    has_cast_lock = any(c.opp_cast_restriction_stax for c in all_cards)
    has_rep_edict = any(c.ast_repeatable_edict for c in all_cards)
    lock_names = [
        c.name
        for c in all_cards
        if c.ast_opp_max_hand_reduction >= 5
        or c.ast_opp_discard_each >= 5
        or c.blocks_even_mv_spells
        or c.opp_cast_restriction_stax
    ]

    if bracket in (1, 2):
        expectation = "Low-pressure, proactive games without hard hand locks, cast locks, or heavy stax (<=1 stax piece typical)."
        if max_hand_red >= 5 or max_discard_each >= 5 or has_even_lock or has_cast_lock or audit.stax_count >= 3:
            status: CriterionStatus = "fail"
            verdict = f"Exceeds Bracket {bracket}"
            sugg: int | None = 4 if (max_hand_red >= 7 or has_even_lock) else 3
        elif audit.stax_count >= 2 or has_rep_edict:
            status = "caution"
            verdict = "Rule 0 Heads-Up"
            sugg = 3
        else:
            status = "pass"
            verdict = "Fulfills"
            sugg = None
    elif bracket == 3:
        expectation = "Regular interaction and disruption without full hand-wipe locks, even-MV cast locks, or >=4 stax pieces."
        if max_hand_red >= 7 or max_discard_each >= 7 or has_even_lock or audit.stax_count >= 4:
            status = "caution"
            verdict = "Rule 0 Heads-Up"
            sugg = 4
        else:
            status = "pass"
            verdict = "Fulfills"
            sugg = None
    elif bracket == 4:
        expectation = "Incisive disruption and protection — aim for 5+ stack/free answers or stax pieces to answer Turn 3–5 threats."
        if audit.stack_interaction_count + audit.free_interaction_count + audit.stax_count < 5:
            status = "info"
            verdict = "Light Interaction"
            sugg = 3
        else:
            status = "pass"
            verdict = "Fulfills"
            sugg = None
    else:
        expectation = "Dense cheap/free stack interaction — aim for 8+ stack/free answers to stop Turn 2–3 win attempts."
        if audit.stack_interaction_count + audit.free_interaction_count < 8:
            status = "info"
            verdict = "Light Interaction"
            sugg = 4
        else:
            status = "pass"
            verdict = "Fulfills"
            sugg = None

    parts = [
        f"{audit.stack_interaction_count} stack answer{'s' if audit.stack_interaction_count != 1 else ''} "
        f"({audit.free_interaction_count} free), {audit.stax_count} stax piece{'s' if audit.stax_count != 1 else ''}"
    ]
    if lock_names:
        parts.append(f"hard lock card(s): {', '.join(lock_names[:3])}")
    elif has_rep_edict:
        parts.append("includes repeatable edict pressure")
    else:
        parts.append("no severe hand/cast locks detected")
    if pod_counters_cast is not None and pod_survival_pct is not None:
        parts.append(
            f"in pod games: {pod_counters_cast:.2f} counters cast & {pod_counterwars_won or 0.0:.2f} counterwars won/game, "
            f"{pod_survival_pct:.1f}% survival"
        )
    elif mean_disruptions_by_t6 is not None and pct_survived_by_t4 is not None:
        surv6 = f" / {pct_survived_by_t6:.1f}% T6" if pct_survived_by_t6 is not None else ""
        parts.append(
            f"in simulation: {mean_disruptions_by_t6:.2f} disruptions played by T6, "
            f"survived {pct_survived_by_t4:.1f}% T4{surv6}"
        )
    return BracketCriterionResult(
        id="table_pressure",
        criterion="Interaction, Disruption & Lock Pressure",
        expectation=expectation,
        status=status,
        verdict_label=verdict,
        evidence="; ".join(parts) + ".",
        suggested_bracket=sugg,
    )


def _velocity_and_turns_result(
    bracket: int,
    audit: BracketAudit,
    all_cards: list[CardProfile],
    combos: list[ComboLine] | None,
    *,
    mean_mana_t2: float | None = None,
    mean_mana_t4: float | None = None,
) -> BracketCriterionResult:
    combo_list = combos or []
    has_inf_turns = any(
        any("infinite turns" in pr.lower() or "near-infinite turns" in pr.lower() for pr in (cl.produces or ()))
        for cl in combo_list
    )
    recurs_or_copy = sum(
        1
        for c in all_cards
        if c.returns_inst_sorc_from_gy
        or c.copies_own_spells
        or c.grants_turn_gy_play
        or (c.is_extra_turn and c.buyback_cost > 0)
    )
    chain_risk = bracket in (1, 2, 3) and audit.extra_turn_count == 1 and recurs_or_copy >= 2
    inf_turn_risk = bracket in (1, 2, 3) and audit.extra_turn_count >= 1 and has_inf_turns

    if bracket == 1:
        expectation = "Flavor over speed: <2 tutors, <2 fast-mana pieces, 0 free answers, and no extra-turn loops."
        too_tuned = audit.tutor_count >= 4 or audit.fast_mana_count >= 3 or inf_turn_risk
        caution_tuned = (
            audit.tutor_count >= 2
            or audit.fast_mana_count >= 2
            or audit.free_interaction_count >= 1
            or (audit.avg_nonland_cmc < 2.60 and audit.draw_engine_count + audit.ramp_count >= 18)
            or chain_risk
        )
        status: CriterionStatus = "fail" if too_tuned else ("caution" if caution_tuned else "pass")
        verdict = "Exceeds Bracket 1" if too_tuned else ("Rule 0 Heads-Up" if caution_tuned else "Fulfills")
        sugg: int | None = 4 if inf_turn_risk else (2 if (too_tuned or caution_tuned) else None)
    elif bracket == 2:
        expectation = "Varied games: <4 tutors, <3 fast-mana pieces, <2 free answers, and no extra-turn chaining/loops."
        too_tuned = inf_turn_risk
        caution_tuned = (
            audit.tutor_count >= 4
            or audit.fast_mana_count >= 3
            or audit.free_interaction_count >= 2
            or audit.avg_nonland_cmc < 2.40
            or chain_risk
        )
        status = "fail" if too_tuned else ("caution" if caution_tuned else "pass")
        verdict = "Exceeds Bracket 2" if too_tuned else ("Rule 0 Heads-Up" if caution_tuned else "Fulfills")
        sugg = 4 if inf_turn_risk else (3 if caution_tuned else None)
    elif bracket == 3:
        expectation = "Consistent synergy without fast-mana velocity: <6 tutors, <5 fast-mana pieces, and no extra-turn chaining/loops."
        too_tuned = inf_turn_risk
        caution_tuned = audit.fast_mana_count >= 5 or audit.tutor_count >= 6 or chain_risk
        status = "fail" if too_tuned else ("caution" if caution_tuned else "pass")
        verdict = "Exceeds Bracket 3" if too_tuned else ("Rule 0 Heads-Up" if caution_tuned else "Fulfills")
        sugg = 4 if (too_tuned or caution_tuned) else None
    elif bracket == 4:
        expectation = "Explosive high-power curve: streamlined nonland MV (<=2.90 typical) with strong early mana."
        if audit.avg_nonland_cmc > 2.90:
            status = "info"
            verdict = "Heavy Curve"
            sugg = 3
        else:
            status = "pass"
            verdict = "Fulfills"
            sugg = None
    else:
        has_ad_naus = any(c.is_ad_nauseam for c in all_cards)
        mv_cap = 1.75 if has_ad_naus else 2.00
        expectation = f"cEDH velocity: >=6 fast-mana pieces and avg nonland MV <= {mv_cap:.2f}{' (Ad Nauseam)' if has_ad_naus else ''}."
        if audit.fast_mana_count < 6 or audit.avg_nonland_cmc > mv_cap:
            status = "info"
            verdict = "Below cEDH Floor"
            sugg = 4
        else:
            status = "pass"
            verdict = "Fulfills"
            sugg = None

    parts = [
        f"{audit.tutor_count} tutor{'s' if audit.tutor_count != 1 else ''}, "
        f"{audit.fast_mana_count} fast-mana piece{'s' if audit.fast_mana_count != 1 else ''} "
        f"({audit.ramp_count} total ramp), avg nonland MV {audit.avg_nonland_cmc:.2f}"
    ]
    if mean_mana_t2 is not None and mean_mana_t4 is not None:
        parts.append(f"avg mana T2 {mean_mana_t2:.2f} -> T4 {mean_mana_t4:.2f}")
    if inf_turn_risk:
        parts.append(f"{audit.extra_turn_count} extra-turn spell with an infinite-turn combo line")
    elif chain_risk:
        parts.append(
            f"{audit.extra_turn_count} extra-turn spell paired with {recurs_or_copy} recursion/copy effects"
        )
    else:
        parts.append(f"{audit.extra_turn_count} extra-turn spell{'s' if audit.extra_turn_count != 1 else ''}, no loop risk")

    return BracketCriterionResult(
        id="velocity_and_turns",
        criterion="Mana Velocity, Tutors & Extra-Turn Loops",
        expectation=expectation,
        status=status,
        verdict_label=verdict,
        evidence="; ".join(parts) + ".",
        suggested_bracket=sugg,
    )


def evaluate_bracket_criteria(
    bracket: int,
    audit: BracketAudit,
    all_cards: list[CardProfile],
    combos: list[ComboLine] | None = None,
    *,
    runs: int | None = None,
    turns: int | None = None,
    pct_win_before_setup_turns: float | None = None,
    total_win_rate_pct: float | None = None,
    median_win_turn: float | None = None,
    p25_win_turn: float | None = None,
    pct_abrupt_wins: float | None = None,
    mean_board_power_t6: float | None = None,
    mean_tokens_by_t6: float | None = None,
    mean_total_opp_life_t8: float | None = None,
    mean_mana_t2: float | None = None,
    mean_mana_t4: float | None = None,
    mean_disruptions_by_t6: float | None = None,
    pct_survived_by_t4: float | None = None,
    pct_survived_by_t6: float | None = None,
    pct_wincon_ready_by_t4: float | None = None,
    pct_wincon_ready_by_t6: float | None = None,
    pct_wincon_ready_by_t8: float | None = None,
    pct_win_before_loss_by_t6: float | None = None,
) -> list[BracketCriterionResult]:
    """Return the 5 player-facing Dec 14 Bracket criteria with explicit data-backed evidence."""
    combo_list = combos or []
    setup_turns = EXPECTED_SETUP_TURNS.get(bracket, 0)

    c_restrict = _deck_restrictions_result(bracket, audit)

    # 2. Setup Turns & Pacing
    if setup_turns > 0:
        early_cap = setup_turns - 1
        pacing_exp = (
            f"Around {setup_turns} turns of setup before losing "
            f"(simulated wins by Turn {early_cap} should stay < 12%; >= 25% exceeds Bracket {bracket})."
        )
        if runs is None or pct_win_before_setup_turns is None or total_win_rate_pct is None:
            c_pacing = BracketCriterionResult(
                id="setup_turns",
                criterion="Turn Pacing & Setup Window",
                expectation=pacing_exp,
                status="info",
                verdict_label="Not Simulated Yet",
                evidence=(
                    f"Run a simulation to measure win turns "
                    f"(static profile: {audit.fast_mana_count} fast-mana pieces, avg nonland MV {audit.avg_nonland_cmc:.2f})."
                ),
            )
        else:
            if pct_win_before_setup_turns >= 25.0 or (
                median_win_turn is not None and median_win_turn < setup_turns and total_win_rate_pct >= 30.0
            ):
                sugg_p = _suggested_bracket_for_turn(p25_win_turn or median_win_turn, bracket)
                if sugg_p is not None and sugg_p <= bracket:
                    sugg_p = min(5, bracket + 1)
                p_status: CriterionStatus = "fail"
                p_verdict = f"Exceeds Bracket {bracket}"
            elif pct_win_before_setup_turns >= 12.0:
                sugg_p = min(5, bracket + 1)
                p_status = "caution"
                p_verdict = "Fast High-Rolls"
            elif (
                bracket == 4
                and (pct_wincon_ready_by_t8 or 0.0) < 20.0
                and total_win_rate_pct < 15.0
            ):
                sugg_p = 3
                p_status = "info"
                p_verdict = "Below Bracket Pace"
            else:
                sugg_p = None
                p_status = "pass"
                p_verdict = "Fulfills"

            t_cap = turns or 8
            if total_win_rate_pct == 0.0:
                opp_life_note = (
                    f"; avg remaining opponent life at T8: {mean_total_opp_life_t8:.0f}/120"
                    if mean_total_opp_life_t8 is not None
                    else ""
                )
                p_ev = (
                    f"Won by Turn {early_cap} in 0.0% of {runs:,} games "
                    f"(0.0% closed within {t_cap} turns{opp_life_note})."
                )
            else:
                med_s = f"T{median_win_turn:.0f}" if median_win_turn is not None else "—"
                p25_s = f", fastest 25% by T{p25_win_turn:.0f}" if p25_win_turn is not None else ""
                p_ev = (
                    f"Won by Turn {early_cap} in {pct_win_before_setup_turns:.1f}% of {runs:,} games; "
                    f"overall {total_win_rate_pct:.1f}% won within {t_cap} turns (median {med_s}{p25_s})."
                )
            c_pacing = BracketCriterionResult(
                id="setup_turns",
                criterion="Turn Pacing & Setup Window",
                expectation=pacing_exp,
                status=p_status,
                verdict_label=p_verdict,
                evidence=p_ev,
                suggested_bracket=sugg_p,
            )
    else:
        b5_exp = "Games can end on any turn — decks aim to threaten or stop wins from Turn 2 onward."
        if runs is None:
            c_pacing = BracketCriterionResult(
                id="setup_turns",
                criterion="Turn Pacing & Setup Window",
                expectation=b5_exp,
                status="info",
                verdict_label="Not Simulated Yet",
                evidence=(
                    f"Run a simulation to measure win speed "
                    f"(static profile: {audit.fast_mana_count} fast-mana pieces, avg nonland MV {audit.avg_nonland_cmc:.2f})."
                ),
            )
        else:
            wbl6 = pct_win_before_loss_by_t6 or 0.0
            wc4 = pct_wincon_ready_by_t4 or 0.0
            wc6 = pct_wincon_ready_by_t6 or 0.0
            under = wbl6 < 10.0 and wc6 < 20.0
            med_s = f", median win T{median_win_turn:.0f}" if median_win_turn is not None else ""
            c_pacing = BracketCriterionResult(
                id="setup_turns",
                criterion="Turn Pacing & Setup Window",
                expectation=b5_exp,
                status="info" if under else "pass",
                verdict_label="Below cEDH Pace" if under else "Fulfills",
                evidence=(
                    f"Live win before loss by T6: {wbl6:.1f}%; win-con ready T4: {wc4:.1f}%, "
                    f"T6: {wc6:.1f}%{med_s}."
                ),
                suggested_bracket=4 if under else None,
            )

    # 3. Win Style (Telegraphed vs. Abrupt)
    has_ad_naus = any(c.is_ad_nauseam for c in all_cards)
    has_3card_inf = any(
        len(cl.pieces) >= 3
        and any(
            any(k in pr.lower() for k in ("infinite", "near-infinite", "win the game"))
            for pr in (cl.produces or ())
        )
        for cl in combo_list
    )
    has_poly_cheat = "Polymorph / Cheat" in audit.detected_archetypes
    burst_signals: list[str] = []
    if has_3card_inf:
        burst_signals.append("3+-card infinite/win combo(s)")
    if has_ad_naus:
        burst_signals.append("Ad Nauseam burst draw")
    if has_poly_cheat:
        burst_signals.append("Polymorph/haymaker cheat")

    if bracket in (1, 2):
        w_exp = "Incremental win conditions telegraphed over several turns via the board (not sudden combos or cheat bursts)."
        if total_win_rate_pct is not None and pct_abrupt_wins is not None and total_win_rate_pct >= 15.0 and pct_abrupt_wins >= 40.0:
            w_status: CriterionStatus = "fail" if pct_abrupt_wins >= 65.0 else "caution"
            w_verdict = f"Exceeds Bracket {bracket}" if pct_abrupt_wins >= 65.0 else "Rule 0 Heads-Up"
            w_sugg: int | None = 4 if pct_abrupt_wins >= 65.0 else 3
        elif burst_signals:
            w_status = "caution"
            w_verdict = "Rule 0 Heads-Up"
            w_sugg = 4 if (has_ad_naus or has_3card_inf) else 3
        else:
            w_status = "pass"
            w_verdict = "Fulfills"
            w_sugg = None
    elif bracket == 3:
        w_exp = "Archetypal win conditions that convert an established board into a win in 1–2 turns (zero-board abrupt wins belong in Bracket 4)."
        if total_win_rate_pct is not None and pct_abrupt_wins is not None and total_win_rate_pct >= 20.0 and pct_abrupt_wins >= 55.0:
            w_status = "fail" if pct_abrupt_wins >= 75.0 else "caution"
            w_verdict = "Exceeds Bracket 3" if pct_abrupt_wins >= 75.0 else "Rule 0 Heads-Up"
            w_sugg = 4
        else:
            w_status = "pass"
            w_verdict = "Fulfills"
            w_sugg = None
    else:
        w_exp = (
            "Abrupt win conditions from little or no prior board are expected in Bracket 4."
            if bracket == 4
            else "Compact, protected game-ending combos or decisive win conditions are expected in cEDH."
        )
        if (pct_wincon_ready_by_t8 is not None and pct_wincon_ready_by_t8 < 20.0) and bracket == 4:
            w_status = "info"
            w_verdict = "Slow Clock"
            w_sugg = 3
        else:
            w_status = "pass"
            w_verdict = "Fulfills"
            w_sugg = None

    w_parts: list[str] = []
    if total_win_rate_pct is not None and pct_abrupt_wins is not None and total_win_rate_pct >= 5.0:
        board_pct = max(0.0, 100.0 - pct_abrupt_wins)
        w_parts.append(f"{board_pct:.0f}% board-converted vs. {pct_abrupt_wins:.0f}% abrupt/combo wins")
    elif runs is not None:
        w_parts.append("too few completed wins in the turn window to compute an abrupt-vs-board split")
    if mean_board_power_t6 is not None:
        tok_s = f" ({mean_tokens_by_t6:.1f} tokens)" if mean_tokens_by_t6 is not None and mean_tokens_by_t6 > 0 else ""
        w_parts.append(f"avg T6 board power {mean_board_power_t6:.1f}{tok_s}")
    if burst_signals:
        w_parts.append(f"runs {', '.join(burst_signals)}")
    else:
        w_parts.append(f"{len(combo_list)} combo line{'s' if len(combo_list) != 1 else ''}, no Ad Nauseam/Polymorph burst")
    c_win_style = BracketCriterionResult(
        id="win_style",
        criterion="How the Deck Wins (Telegraphed vs. Abrupt)",
        expectation=w_exp,
        status=w_status,
        verdict_label=w_verdict,
        evidence="; ".join(w_parts) + ".",
        suggested_bracket=w_sugg,
    )

    c_pressure = _table_pressure_result(
        bracket,
        audit,
        all_cards,
        mean_disruptions_by_t6=mean_disruptions_by_t6,
        pct_survived_by_t4=pct_survived_by_t4,
        pct_survived_by_t6=pct_survived_by_t6,
    )
    c_velocity = _velocity_and_turns_result(
        bracket,
        audit,
        all_cards,
        combo_list,
        mean_mana_t2=mean_mana_t2,
        mean_mana_t4=mean_mana_t4,
    )

    return [c_restrict, c_pacing, c_win_style, c_pressure, c_velocity]


def evaluate_pod_seat_criteria(
    bracket: int,
    audit: BracketAudit,
    all_cards: list[CardProfile],
    combos: list[ComboLine] | None,
    *,
    wins: int,
    games: int,
    combo_wins: int,
    combat_wins: int,
    alt_wins: int,
    mean_damage_dealt: float,
    mean_counters_cast: float,
    mean_counterwars_won: float,
    survival_pct: float,
    pct_win_before_setup_turns: float,
    early_wins: int,
    median_win_turn: float | None,
    p25_win_turn: float | None,
    pct_abrupt_wins: float,
) -> list[BracketCriterionResult]:
    """Return the 5 player-facing Dec 14 Bracket criteria with 4-seat pod evidence."""
    combo_list = combos or []
    setup_turns = EXPECTED_SETUP_TURNS.get(bracket, 0)
    win_rate_pct = 100.0 * wins / max(1, games)

    c_restrict = _deck_restrictions_result(bracket, audit)

    if setup_turns > 0:
        early_cap = setup_turns - 1
        early_share = early_wins / max(1, wins)
        if pct_win_before_setup_turns >= 15.0 or (pct_win_before_setup_turns >= 8.0 and early_share >= 0.45):
            sugg_p = _suggested_bracket_for_turn(p25_win_turn or median_win_turn, bracket)
            if sugg_p is not None and sugg_p <= bracket:
                sugg_p = min(5, bracket + 1)
            p_status: CriterionStatus = "fail"
            p_verdict = f"Exceeds Bracket {bracket}"
        elif pct_win_before_setup_turns >= 6.0:
            sugg_p = min(5, bracket + 1)
            p_status = "caution"
            p_verdict = "Fast High-Rolls"
        else:
            sugg_p = None
            p_status = "pass"
            p_verdict = "Fulfills"
        med_s = f"T{median_win_turn:.0f}" if median_win_turn is not None else "—"
        c_pacing = BracketCriterionResult(
            id="setup_turns",
            criterion="Turn Pacing & Setup Window",
            expectation=f"Around {setup_turns} turns of setup before losing (few pod wins by Turn {early_cap}).",
            status=p_status,
            verdict_label=p_verdict,
            evidence=(
                f"Won by Turn {early_cap} in {pct_win_before_setup_turns:.1f}% of {games:,} pod games "
                f"({early_wins}/{max(1, wins)} wins); overall {win_rate_pct:.1f}% pod win rate (median {med_s})."
            ),
            suggested_bracket=sugg_p,
        )
    else:
        med_s = f"T{median_win_turn:.0f}" if median_win_turn is not None else "—"
        c_pacing = BracketCriterionResult(
            id="setup_turns",
            criterion="Turn Pacing & Setup Window",
            expectation="Games can end on any turn in Bracket 5 cEDH.",
            status="pass",
            verdict_label="Fulfills",
            evidence=f"Won {wins}/{games:,} pod games ({win_rate_pct:.1f}%), median win {med_s}.",
        )

    if bracket in (1, 2):
        w_exp = "Incremental, telegraphed combat/board wins rather than combo/alt wins."
        if wins >= 3 and pct_abrupt_wins >= 40.0:
            w_status: CriterionStatus = "fail" if pct_abrupt_wins >= 65.0 else "caution"
            w_verdict = f"Exceeds Bracket {bracket}" if pct_abrupt_wins >= 65.0 else "Rule 0 Heads-Up"
            w_sugg: int | None = 4 if pct_abrupt_wins >= 65.0 else 3
        else:
            w_status = "pass"
            w_verdict = "Fulfills"
            w_sugg = None
    elif bracket == 3:
        w_exp = "Board conversion in 1–2 turns rather than predominantly abrupt combo/alt wins."
        if wins >= 3 and pct_abrupt_wins >= 55.0:
            w_status = "fail" if pct_abrupt_wins >= 75.0 else "caution"
            w_verdict = "Exceeds Bracket 3" if pct_abrupt_wins >= 75.0 else "Rule 0 Heads-Up"
            w_sugg = 4
        else:
            w_status = "pass"
            w_verdict = "Fulfills"
            w_sugg = None
    else:
        w_exp = "Abrupt combos and compact finishers are expected."
        w_status = "pass"
        w_verdict = "Fulfills"
        w_sugg = None

    c_win_style = BracketCriterionResult(
        id="win_style",
        criterion="How the Deck Wins (Telegraphed vs. Abrupt)",
        expectation=w_exp,
        status=w_status,
        verdict_label=w_verdict,
        evidence=(
            f"{combat_wins} combat / {combo_wins} combo / {alt_wins} alt win(s) "
            f"({pct_abrupt_wins:.0f}% non-combat); avg {mean_damage_dealt:.1f} combat damage/game."
        ),
        suggested_bracket=w_sugg,
    )

    c_pressure = _table_pressure_result(
        bracket,
        audit,
        all_cards,
        pod_counters_cast=mean_counters_cast,
        pod_counterwars_won=mean_counterwars_won,
        pod_survival_pct=survival_pct,
    )
    c_velocity = _velocity_and_turns_result(bracket, audit, all_cards, combo_list)

    return [c_restrict, c_pacing, c_win_style, c_pressure, c_velocity]
