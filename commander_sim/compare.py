"""Shared bracket profile overrides, decklist formatting, and A/B comparison helpers."""

from __future__ import annotations

from collections import Counter
from typing import Any, Literal

from pydantic import BaseModel, Field

from commander_sim.simulator import BRACKET_PROFILES, BracketProfile, SimulationReport
from commander_sim.tagger import CardProfile


class SimProfileOverrides(BaseModel):
    """Optional `BracketProfile` overrides exposed cleanly under Advanced Pod Tuning."""

    cmdr_cast_disrupt_prob: float | None = Field(default=None, ge=0.0, le=1.0)
    cmdr_turn_cycle_removal_prob: float | None = Field(default=None, ge=0.0, le=1.0)
    opponent_speed: Literal["default", "goldfish", "slower", "faster"] = "default"


def resolve_bracket_profile(
    bracket: int,
    overrides: SimProfileOverrides | None = None,
) -> BracketProfile:
    """Clone base `BracketProfile` and apply optional user disruption / speed overrides."""
    base = BRACKET_PROFILES.get(bracket, BRACKET_PROFILES[3]).model_copy(deep=True)
    if overrides is None:
        return base

    if overrides.cmdr_cast_disrupt_prob is not None:
        base.cmdr_cast_disrupt_prob = float(overrides.cmdr_cast_disrupt_prob)
    if overrides.cmdr_turn_cycle_removal_prob is not None:
        base.cmdr_turn_cycle_removal_prob = float(overrides.cmdr_turn_cycle_removal_prob)

    speed = overrides.opponent_speed
    if speed == "goldfish":
        base.opp_win_prob_by_turn = {}
        base.danger_start_turn = 99
        base.opp_chip_life_loss_per_turn = 0
        base.hold_interaction_from_turn = 99
    elif speed == "slower":
        shifted = {
            min(24, turn + 1): round(min(0.95, prob * 0.85), 2)
            for turn, prob in base.opp_win_prob_by_turn.items()
        }
        base.opp_win_prob_by_turn = shifted
        if base.danger_start_turn < 99:
            base.danger_start_turn = min(24, base.danger_start_turn + 1)
    elif speed == "faster":
        if base.opp_win_prob_by_turn:
            shifted_fast: dict[int, float] = {}
            for turn, prob in base.opp_win_prob_by_turn.items():
                nt = max(2, turn - 1)
                shifted_fast[nt] = max(shifted_fast.get(nt, 0.0), round(min(0.95, prob * 1.15), 2))
            base.opp_win_prob_by_turn = dict(sorted(shifted_fast.items()))
            base.danger_start_turn = max(2, min(base.opp_win_prob_by_turn.keys()))
        else:
            base.opp_win_prob_by_turn = {4: 0.20, 5: 0.35, 6: 0.50, 7: 0.60, 8: 0.70}
            base.danger_start_turn = 4
            base.hold_interaction_from_turn = 4
    return base


def format_canonical_decklist(commanders: list[str], mainboard: list[str]) -> str:
    """Render commanders and mainboard counts as a clean copy-pasteable decklist."""
    sections: list[str] = []
    if commanders:
        sections.append("# Commander\n" + "\n".join(f"1x {name}" for name in commanders))
    if mainboard:
        counts = Counter(mainboard)
        lines = [
            f"{qty}x {name}"
            for name, qty in sorted(counts.items(), key=lambda kv: kv[0].casefold())
        ]
        sections.append("# Mainboard\n" + "\n".join(lines))
    return "\n\n".join(sections)


METRIC_COMPARE_SPEC: tuple[tuple[str, str, int], ...] = (
    ("pct_mana_screw_t4", "lower", 1),
    ("pct_color_screw_t4", "lower", 1),
    ("mean_mana_t2", "higher", 2),
    ("mean_mana_t4", "higher", 2),
    ("mean_mana_t6", "higher", 2),
    ("pct_commander_by_t3", "higher", 1),
    ("pct_commander_by_t4", "higher", 1),
    ("mean_commander_removals_by_t6", "lower", 2),
    ("pct_engine_online_t4", "higher", 1),
    ("pct_survived_by_t4", "higher", 1),
    ("pct_survived_by_t6", "higher", 1),
    ("pct_wincon_ready_by_t6", "higher", 1),
    ("pct_wincon_ready_by_t8", "higher", 1),
    ("pct_win_before_loss_by_t6", "higher", 1),
    ("pct_win_before_loss_by_t8", "higher", 1),
    ("total_win_rate_pct", "higher", 1),
    ("pct_win_before_setup_turns", "neutral", 1),
    ("mean_disruptions_by_t6", "higher", 2),
    ("mean_dead_cards_in_hand_t4", "lower", 2),
    ("mean_basic_fails_to_find", "lower", 3),
    ("audit.avg_nonland_cmc", "lower", 2),
    ("audit.land_total", "neutral", 0),
    ("audit.ramp_count", "neutral", 0),
    ("audit.stack_interaction_count", "neutral", 0),
    ("audit.draw_engine_count", "neutral", 0),
    ("audit.game_changer_count", "lower", 0),
    ("audit.permanent_fast_mana_gc_count", "lower", 0),
)


def _extract_metric_value(report: SimulationReport, path: str) -> float:
    if path == "audit.land_total":
        return float(report.audit.land_count + report.audit.mdfc_land_count)
    if path.startswith("audit."):
        attr = path.split(".", 1)[1]
        return float(getattr(report.audit, attr))
    return float(getattr(report, path))


def compute_card_diff(
    names_a: list[str],
    names_b: list[str],
) -> tuple[list[str], list[str], int, int]:
    """Compute multiset card swaps between two deck card name lists."""
    cnt_a = Counter(names_a)
    cnt_b = Counter(names_b)
    removed_cnt = cnt_a - cnt_b
    added_cnt = cnt_b - cnt_a
    unchanged_cnt = cnt_a & cnt_b

    removed = [
        f"{name} (x{removed_cnt[name]})" if removed_cnt[name] > 1 else name
        for name in sorted(removed_cnt, key=str.casefold)
    ]
    added = [
        f"{name} (x{added_cnt[name]})" if added_cnt[name] > 1 else name
        for name in sorted(added_cnt, key=str.casefold)
    ]
    unchanged_total = sum(unchanged_cnt.values())
    total_swaps = max(sum(removed_cnt.values()), sum(added_cnt.values()))
    return removed, added, unchanged_total, total_swaps


def compute_sim_comparison_from_names(
    names_a: list[str],
    report_a: SimulationReport,
    names_b: list[str],
    report_b: SimulationReport,
) -> dict[str, Any]:
    """Compute multiset card swaps and signed metric deltas from Deck A -> Deck B."""
    removed, added, unchanged_count, total_swaps = compute_card_diff(names_a, names_b)

    deltas: dict[str, dict[str, Any]] = {}
    for metric_key, direction, prec in METRIC_COMPARE_SPEC:
        va = _extract_metric_value(report_a, metric_key)
        vb = _extract_metric_value(report_b, metric_key)
        raw_delta = round(vb - va, prec if prec > 0 else 0)
        if prec == 0:
            raw_delta = int(raw_delta)
        improved: bool | None = None
        if raw_delta != 0 and direction in ("higher", "lower"):
            improved = (raw_delta > 0) if direction == "higher" else (raw_delta < 0)
        deltas[metric_key] = {
            "a": int(va) if prec == 0 else va,
            "b": int(vb) if prec == 0 else vb,
            "delta": raw_delta,
            "better": direction,
            "improved": improved,
        }

    return {
        "removed_from_a": removed,
        "added_in_b": added,
        "unchanged_count": unchanged_count,
        "total_swaps": total_swaps,
        "deltas": deltas,
    }


def extract_all_names(
    commander: CardProfile,
    partner_commander: CardProfile | None,
    mainboard: list[CardProfile],
) -> list[str]:
    """Return full list of card names (commanders + mainboard) for diffing."""
    names = [commander.name]
    if partner_commander is not None:
        names.append(partner_commander.name)
    names.extend(c.name for c in mainboard)
    return names
