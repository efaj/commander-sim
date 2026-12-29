"""Mechanics-aware MTG Commander Monte Carlo simulator & Bracket 2-5 auditor."""

from commander_sim.advisories import (
    EXPECTED_SETUP_TURNS,
    BracketAdvisory,
    evaluate_deck_advisories,
    evaluate_pod_seat_advisories,
    format_advisory_line,
)
from commander_sim.cedh_presets import (
    CEDH_PILLAR_PRESETS,
    CEDH_POD_LINEUPS,
    CedhPresetDeck,
)
from commander_sim.combo_models import (
    ComboLine,
    ComboPiece,
    canonical_deck_hash,
    filter_combos_for_deck,
    parse_spellbook_included,
)
from commander_sim.compare import (
    METRIC_COMPARE_SPEC,
    SimProfileOverrides,
    compute_card_diff,
    compute_sim_comparison_from_names,
    extract_all_names,
    format_canonical_decklist,
    resolve_bracket_profile,
)
from commander_sim.parser import DeckParseError, ParsedDeck, parse_decklist
from commander_sim.pod_simulator import (
    PodDeckInput,
    PodSeatReport,
    PodSimulationReport,
    simulate_pod,
)
from commander_sim.prompt_export import OptimizationGoal, build_agent_optimization_prompt
from commander_sim.simulator import (
    BRACKET_PROFILES,
    BracketAudit,
    BracketProfile,
    SimulationReport,
    audit_deck,
    simulate_deck,
)
from commander_sim.tagger import CardProfile, allowed_color_identity, profile_card

__all__ = [
    "BRACKET_PROFILES",
    "BracketAdvisory",
    "BracketAudit",
    "BracketProfile",
    "CEDH_PILLAR_PRESETS",
    "CEDH_POD_LINEUPS",
    "CardProfile",
    "CedhPresetDeck",
    "ComboLine",
    "ComboPiece",
    "DeckParseError",
    "EXPECTED_SETUP_TURNS",
    "METRIC_COMPARE_SPEC",
    "OptimizationGoal",
    "ParsedDeck",
    "PodDeckInput",
    "PodSeatReport",
    "PodSimulationReport",
    "SimProfileOverrides",
    "SimulationReport",
    "allowed_color_identity",
    "audit_deck",
    "build_agent_optimization_prompt",
    "canonical_deck_hash",
    "compute_card_diff",
    "compute_sim_comparison_from_names",
    "evaluate_deck_advisories",
    "evaluate_pod_seat_advisories",
    "extract_all_names",
    "filter_combos_for_deck",
    "format_advisory_line",
    "format_canonical_decklist",
    "parse_decklist",
    "parse_spellbook_included",
    "profile_card",
    "resolve_bracket_profile",
    "simulate_deck",
    "simulate_pod",
]
