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
