"""Mechanics-aware Commander Monte Carlo simulator & Bracket 2/3/4/5 auditor."""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass
import random
from typing import Any

from pydantic import BaseModel, Field

from commander_sim.advisories import (
    BRACKET_OVERVIEWS,
    EXPECTED_SETUP_TURNS,
    BracketAdvisory,
    BracketCriterionResult,
    evaluate_bracket_criteria,
    evaluate_deck_advisories,
    format_advisory_line,
)
from commander_sim.combo_models import ComboLine
from commander_sim.tagger import CardProfile, allowed_color_identity

_EMPTY_COST_REDUCTIONS: dict[str, int] = {
    "all": 0,
    "instant_sorcery": 0,
    "creature": 0,
    "artifact": 0,
    "enchantment": 0,
}

_OUTLAW_SUBTYPES = frozenset({"assassin", "mercenary", "pirate", "rogue", "warlock"})

_COMBO_PAIRS: tuple[tuple[str, str, str], ...] = (
    ("thoracle", "library_exile", "Thoracle + Consultation/Pact"),
    ("citadel", "divining_top", "Bolas's Citadel + Sensei's Divining Top"),
    ("magecraft_drain", "chain_of_smog", "Magecraft Drain + Chain of Smog"),
    ("underworld_breach", "breach_fuel", "Underworld Breach + LED/Brain Freeze"),
    ("dramatic_reversal", "isochron_scepter", "Isochron Scepter + Dramatic Reversal"),
    ("heliod_lifegain", "walking_ballista", "Heliod + Walking Ballista"),
    ("exquisite_blood", "sanguine_bond", "Exquisite Blood + Sanguine Bond"),
    ("thopter_foundry", "sword_of_the_meek", "Thopter Foundry + Sword of the Meek"),
    ("thopter_foundry", "time_sieve", "Thopter Foundry + Time Sieve"),
    ("kci_or_ashnods", "deathmantle_loop", "KCI / Ashnod's Altar + Nim Deathmantle"),
    ("kci_or_ashnods", "eldrazi_displacer", "KCI / Ashnod's Altar + Eldrazi Displacer"),
)


class BracketProfile(BaseModel):
    """Environment & metagame preset for Bracket 2, 3, 4, and 5 simulations."""

    bracket: int
    label: str
    enforce_b3_limits: bool = True
    danger_start_turn: int = 99
    opp_win_prob_by_turn: dict[int, float] = Field(default_factory=dict)
    opp_noncreature_win_share: float = 0.50
    table_assist_prob: float = 1.0
    unprotected_haymaker_removal_prob: float = 0.0
    protected_haymaker_removal_prob: float = 0.0
    cmdr_cast_disrupt_prob: float = 0.0
    cmdr_stack_counter_share: float = 0.50
    cmdr_turn_cycle_removal_prob: float = 0.0
    pw_crackback_prob: float = 0.40
    hold_interaction_from_turn: int = 99
    parasitic_draw_per_turn: int = 1
    parasitic_treasure_per_turn: int = 1
    opp_chip_life_loss_per_turn: int = 0
    strict_mulligan_level: int = 0
    max_recommended_avg_mv: float = 3.6


BRACKET_PROFILES: dict[int, BracketProfile] = {
    1: BracketProfile(
        bracket=1,
        label="Bracket 1 (Exhibition)",
        enforce_b3_limits=True,
        danger_start_turn=9,
        opp_win_prob_by_turn={9: 0.10, 10: 0.22},
        opp_noncreature_win_share=0.15,
        table_assist_prob=0.90,
        unprotected_haymaker_removal_prob=0.03,
        protected_haymaker_removal_prob=0.0,
        cmdr_cast_disrupt_prob=0.05,
        cmdr_stack_counter_share=0.15,
        cmdr_turn_cycle_removal_prob=0.03,
        pw_crackback_prob=0.25,
        hold_interaction_from_turn=99,
        parasitic_draw_per_turn=0,
        parasitic_treasure_per_turn=0,
        opp_chip_life_loss_per_turn=0,
        strict_mulligan_level=0,
        max_recommended_avg_mv=4.3,
    ),
    2: BracketProfile(
        bracket=2,
        label="Bracket 2 (Battlecruiser)",
        enforce_b3_limits=True,
        danger_start_turn=7,
        opp_win_prob_by_turn={7: 0.10, 8: 0.25},
        opp_noncreature_win_share=0.25,
        table_assist_prob=0.85,
        unprotected_haymaker_removal_prob=0.05,
        protected_haymaker_removal_prob=0.0,
        cmdr_cast_disrupt_prob=0.08,
        cmdr_stack_counter_share=0.20,
        cmdr_turn_cycle_removal_prob=0.05,
        pw_crackback_prob=0.35,
        hold_interaction_from_turn=99,
        parasitic_draw_per_turn=0,
        parasitic_treasure_per_turn=0,
        opp_chip_life_loss_per_turn=0,
        strict_mulligan_level=0,
        max_recommended_avg_mv=4.0,
    ),
    3: BracketProfile(
        bracket=3,
        label="Bracket 3 (Clash)",
        enforce_b3_limits=True,
        danger_start_turn=5,
        opp_win_prob_by_turn={5: 0.08, 6: 0.24, 7: 0.48, 8: 0.70},
        opp_noncreature_win_share=0.35,
        table_assist_prob=0.65,
        unprotected_haymaker_removal_prob=0.22,
        protected_haymaker_removal_prob=0.05,
        cmdr_cast_disrupt_prob=0.24,
        cmdr_stack_counter_share=0.35,
        cmdr_turn_cycle_removal_prob=0.15,
        pw_crackback_prob=0.45,
        hold_interaction_from_turn=5,
        parasitic_draw_per_turn=1,
        parasitic_treasure_per_turn=1,
        opp_chip_life_loss_per_turn=1,
        strict_mulligan_level=0,
        max_recommended_avg_mv=3.6,
    ),
    4: BracketProfile(
        bracket=4,
        label="Bracket 4 (High-Power)",
        enforce_b3_limits=False,
        danger_start_turn=3,
        opp_win_prob_by_turn={3: 0.15, 4: 0.40, 5: 0.55, 6: 0.65, 7: 0.70, 8: 0.75},
        opp_noncreature_win_share=0.50,
        table_assist_prob=0.35,
        unprotected_haymaker_removal_prob=0.50,
        protected_haymaker_removal_prob=0.12,
        cmdr_cast_disrupt_prob=0.50,
        cmdr_stack_counter_share=0.60,
        cmdr_turn_cycle_removal_prob=0.22,
        pw_crackback_prob=0.55,
        hold_interaction_from_turn=3,
        parasitic_draw_per_turn=2,
        parasitic_treasure_per_turn=2,
        opp_chip_life_loss_per_turn=2,
        strict_mulligan_level=1,
        max_recommended_avg_mv=2.9,
    ),
    5: BracketProfile(
        bracket=5,
        label="Bracket 5 (Unlimited)",
        enforce_b3_limits=False,
        danger_start_turn=2,
        opp_win_prob_by_turn={2: 0.30, 3: 0.55, 4: 0.72, 5: 0.80, 6: 0.85, 7: 0.90, 8: 0.90},
        opp_noncreature_win_share=0.82,
        table_assist_prob=0.42,
        unprotected_haymaker_removal_prob=0.65,
        protected_haymaker_removal_prob=0.18,
        cmdr_cast_disrupt_prob=0.65,
        cmdr_stack_counter_share=0.78,
        cmdr_turn_cycle_removal_prob=0.25,
        pw_crackback_prob=0.50,
        hold_interaction_from_turn=2,
        parasitic_draw_per_turn=3,
        parasitic_treasure_per_turn=2,
        opp_chip_life_loss_per_turn=1,
        strict_mulligan_level=2,
        max_recommended_avg_mv=2.0,
    ),
}

DEFAULT_TURNS_BY_BRACKET: dict[int, int] = {
    1: 16,
    2: 15,
    3: 12,
    4: 10,
    5: 8,
}


def default_turns_for_bracket(bracket: int) -> int:
    """Return the default simulation turn horizon for a Commander bracket."""
    return DEFAULT_TURNS_BY_BRACKET.get(bracket, 12)


def _opp_win_prob_for_turn(prof: BracketProfile, turn: int) -> float:
    """Return opponent win-attempt probability for `turn`, preserving T1..T8 verbatim."""
    if not prof.opp_win_prob_by_turn:
        return 0.0
    if turn in prof.opp_win_prob_by_turn:
        return prof.opp_win_prob_by_turn[turn]
    last_t = max(prof.opp_win_prob_by_turn)
    if turn > last_t:
        return min(0.85, prof.opp_win_prob_by_turn[last_t] + 0.06 * (turn - last_t))
    return 0.0


class BracketAudit(BaseModel):
    """Static + structural audit against Commander Bracket 2/3/4/5 rules and deck ratios."""

    total_cards: int
    target_bracket: int = 3
    bracket_3_legal: bool
    bracket_legal: bool = True
    game_changer_count: int
    game_changers: list[str] = Field(default_factory=list)
    permanent_fast_mana_gc_count: int = 0
    permanent_fast_mana_gcs: list[str] = Field(default_factory=list)
    game_changer_categories: dict[str, list[str]] = Field(default_factory=dict)
    land_count: int
    mdfc_land_count: int
    basic_land_count: int
    basic_only_ramp_slots: int
    basic_ramp_total_pull: int
    fetchland_count: int
    surveil_land_count: int
    delve_card_count: int
    delve_total_generic_pips: int
    instant_or_flash_count: int = 0
    ramp_count: int = 0
    fast_mana_count: int = 0
    stack_interaction_count: int = 0
    free_interaction_count: int = 0
    stax_count: int = 0
    avg_nonland_cmc: float = 0.0
    two_card_combos: list[str] = Field(default_factory=list)
    draw_engine_count: int = 0
    early_artifact_enabler_count: int = 0
    early_convoke_enabler_count: int = 0
    color_identity_valid: bool = True
    singleton_valid: bool = True
    mass_land_denial_count: int = 0
    mass_land_denial_cards: list[str] = Field(default_factory=list)
    extra_turn_count: int = 0
    tutor_count: int = 0
    detected_archetypes: list[str] = Field(default_factory=list)
    creature_mv_histogram: dict[int, int] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    advisories: list[BracketAdvisory] = Field(default_factory=list)
    advisory_warnings: list[str] = Field(default_factory=list)
    bracket_overview: str = ""
    criteria_report: list[BracketCriterionResult] = Field(default_factory=list)


class SimulationReport(BaseModel):
    """Aggregated Monte Carlo performance metrics for a Commander deck."""

    commander_name: str
    bracket: int = 3
    runs: int
    turns: int
    audit: BracketAudit
    mean_mana_t2: float
    mean_mana_t3: float
    mean_mana_t4: float
    mean_mana_t6: float
    pct_mana_screw_t4: float
    pct_color_screw_t4: float = 0.0
    pct_commander_by_t2: float = 0.0
    pct_commander_by_t3: float = 0.0
    pct_commander_by_t4: float = 0.0
    median_commander_turn: float = 9.0
    pct_tasigur_by_t2: float
    pct_tasigur_by_t3: float
    pct_tasigur_by_t4: float
    median_tasigur_turn: float
    mean_gy_t3: float
    pct_engine_online_t4: float
    mean_commander_events_by_t6: float = 0.0
    mean_commander_removals_by_t6: float = 0.0
    mean_tasigur_activations_by_t6: float
    mean_tokens_by_t6: float = 0.0
    mean_treasures_created_by_t6: float = 0.0
    mean_cards_seen_by_t6: float = 0.0
    mean_commander_damage_by_t6: float = 0.0
    mean_board_power_t6: float = 0.0
    pct_wincon_ready_by_t4: float = 0.0
    pct_wincon_ready_by_t6: float
    pct_wincon_ready_by_t8: float = 0.0
    pct_wincon_ready_by_t10: float = 0.0
    pct_survived_by_t4: float = 100.0
    pct_survived_by_t6: float = 100.0
    pct_win_before_loss_by_t6: float = 0.0
    pct_win_before_loss_by_t8: float = 0.0
    pct_win_before_loss_by_t10: float = 0.0
    mean_total_opp_life_t6: float = 120.0
    mean_total_opp_life_t8: float = 120.0
    mean_opponents_eliminated_t6: float = 0.0
    mean_opponents_eliminated_t8: float = 0.0
    pct_self_loss: float = 0.0
    mean_disruptions_by_t6: float = 0.0
    mean_life_t6: float = 40.0
    mean_basic_fails_to_find: float
    mean_dead_cards_in_hand_t4: float
    expected_setup_turns: int = 7
    win_turn_histogram: dict[int, float] = Field(default_factory=dict)
    total_win_rate_pct: float = 0.0
    pct_win_before_setup_turns: float = 0.0
    median_win_turn: float | None = None
    p25_win_turn: float | None = None
    pct_abrupt_wins: float = 0.0
    advisories: list[BracketAdvisory] = Field(default_factory=list)
    advisory_warnings: list[str] = Field(default_factory=list)
    bracket_overview: str = ""
    criteria_report: list[BracketCriterionResult] = Field(default_factory=list)


class _SimCard:
    """Fast per-simulation slotted card wrapper using pointer identity equality."""

    __slots__ = (
        *CardProfile.model_fields.keys(),
        "_base",
        "name_cf",
        "tok_subs_frozen",
        "is_artifact",
        "is_enchantment",
        "is_pw_type",
        "is_outlaw",
        "is_historic",
        "is_stax_any",
        "has_combo_tags",
        "is_static_mid_play",
        "mid_play_sort_tier",
    )

    def __init__(self, card: CardProfile) -> None:
        self._base = card
        for fname in CardProfile.model_fields:
            setattr(self, fname, getattr(card, fname))
        self.name_cf = card.name.strip().casefold()
        self.tok_subs_frozen = frozenset(card.effective_token_subtypes)
        ct = card.card_types
        self.is_artifact = "Artifact" in ct
        self.is_enchantment = "Enchantment" in ct
        self.is_pw_type = "Planeswalker" in ct
        self.is_outlaw = bool(card.is_changeling or (card.subtypes & _OUTLAW_SUBTYPES))
        self.is_historic = self.is_artifact or ("saga" in card.subtypes) or card.is_legendary
        self.is_stax_any = bool(
            card.is_stax_piece or card.hand_lock_stax or card.opp_cast_restriction_stax
        )
        self.has_combo_tags = bool(card.combo_tags)
        self.is_static_mid_play = bool(
            card.untap_multiplier > 1
            or card.nonland_mana_bonus > 0
            or (card.tap_creature_for_mana and not card.is_land)
            or card.spawns_artifact_tokens_on_opp_cast
            or card.storm_mana_on_cast > 0
            or card.etb_untaps_lands > 0
            or card.untaps_power_lands
            or card.bonus_treasure_amount > 0
            or card.clone_scope != "none"
            or card.flicker_on_noncreature_cast
            or card.surveil_on_noncreature_cast > 0
            or card.grants_turn_gy_play
            or card.casts_from_opp_gy
            or card.is_pile_tutor
            or card.repeatable_bf_tutor_cost > 0
            or card.activated_look_top_creature_cost > 0
            or card.sac_treasures_bf_tutor_cost > 0
            or card.untaps_artifact_with_two_artifacts
            or card.copies_creature_abilities
            or card.exiles_gy_for_abilities
            or card.is_changeling
            or ("dwarf" in card.subtypes and card.cmc <= 2)
            or card.draw_engine
            or card.is_boss_creature
            or card.is_boss_planeswalker
            or card.has_x_tokens
            or card.topdeck_swap_cost > 0
            or card.creates_tokens_on_cast > 0
            or card.token_spell_cost_reduction
            or card.has_delve
            or card.grants_affinity_artifacts_scope != "none"
            or card.grants_improvise_nonartifact
            or card.has_cascade
            or card.discover_limit > 0
            or card.has_convoke
            or card.has_improvise
            or card.has_undaunted
            or card.extra_land_drops > 0
            or card.can_play_lands_from_gy
            or card.landfall_draw
            or card.landfall_tokens
            or card.landfall_mana_or_treasure
            or card.recurring_treasures > 0
            or card.creates_treasures_on_cast > 0
            or card.impulse_draw > 0
            or card.recurring_impulse > 0
            or card.etb_draw > 0
            or card.etb_loot > 0
            or card.etb_ramp > 0
            or card.etb_multiplier > 1
            or card.flicker_per_turn > 0
            or card.voltron_buff > 0
            or card.counter_growth_per_turn > 0
            or card.is_skullclamp
            or card.is_mana_altar > 0
            or card.dies_drain > 0
            or card.dies_draw
            or card.tasigur_cost_reducer > 0
            or card.lord_power_bonus > 0
            or card.opp_board_debuff > 0
            or card.is_anthem_finisher
            or card.grants_creatures_tap_mana
            or card.storm_spell_burn_each_opp
            or card.spawns_x_mv_token_on_noncreature
            or card.grants_turn_inst_sorc_flashback
            or card.creates_temp_copy_token
            or card.mass_team_copy_until_eot
            or card.attack_charge_mana_per_attacker
            or card.mobilize_tokens > 0
            or card.combat_tokens > 0
            or card.scales_tokens_per_attacking_subtype != ""
            or card.prevents_token_sacrifice
            or card.upkeep_tokens > 0
            or card.spawns_tokens_on_spell
            or card.is_dork
            or card.land_mana_doubler_scope != "none"
            or card.upkeep_land_to_hand_type != ""
            or card.growing_mana_per_turn > 0
            or card.is_stax_piece
            or card.hand_lock_stax
            or card.auto_counter_per_turn
            or card.copies_own_spells
            or card.opp_cast_restriction_stax
            or card.sac_creature_tutor_cost_life > 0
            or card.is_ad_nauseam
            or card.grants_protection_or_silence
            or card.is_x_creature_tutor_to_bf
            or card.tutor_to_gy
            or card.has_free_discard_outlet
            or card.is_looter_engine
            or card.etb_self_mill > 0
            or card.combat_self_mill > 0
            or card.recurring_self_mill > 0
            or card.grants_gy_permanent_retrace
            or card.mill_puts_lands_to_bf
            or card.mill_creature_token > 0
            or card.ast_etb_ping > 0
            or card.ast_dies_drain > 0
            or card.ast_sac_outlet_value > 0
            or card.ast_blink_value > 0
            or card.ast_voltron_buff > 0
            or card.ast_token_multiplier > 1
            or card.ast_counter_multiplier > 1
            or card.ast_counter_additive > 0
            or card.ast_etb_multiplier > 1
            or card.ast_dies_multiplier > 1
            or card.activated_pay_life_draw_count > 0
            or card.extra_beginning_phase
            or card.ast_extra_upkeep
            or card.ast_extra_combat
            or card.ast_activated_extra_combat_cost > 0
            or card.ast_draw_multiplier > 1
            or card.ast_damage_multiplier > 1
            or card.ast_cast_trigger_multiplier > 1
            or card.ast_artifact_etb_ping > 0
            or card.ast_spell_cast_ping > 0
            or card.ast_topdeck_scope != "none"
            or card.ast_pillowfort
            or card.ast_repeatable_edict
            or card.ast_board_protection
            or card.ast_opp_max_hand_reduction > 0
            or card.ast_opp_discard_each > 0
            or card.ast_opp_extra_draw_lock
            or card.creature_untap_multiplier > 1
            or card.equipped_each_combat_untap
            or card.grants_activated_ability_haste
            or card.tap_untap_creature_cost >= 0
            or card.activated_populate_cost > 0
            or card.activated_x_life_token_cost > 0
            or card.combat_populate > 0
            or card.spell_populates > 0
            or card.has_x_populate
            or card.doubles_tokens_on_cast
            or card.populates_on_noncreature_cast
            or card.each_upkeep_tokens > 0
            or card.lifegain_on_creature_etb
            or card.end_step_lifegain_token_power > 0
            or card.end_step_copy_created_if_ascend
            or card.draw_greatest_power
            or card.draw_per_creature
            or card.mill_land_token_once_per_turn
            or card.mill_drain_card_types
            or card.mill_nonland_counters
            or card.gy_creature_ping
            or card.etb_gy_land_to_bf
            or card.attack_gy_land_to_bf
            or card.etb_or_attack_hand_land_drop
            or card.tokens_tap_for_mana
            or card.leave_gy_tokens > 0
            or card.leave_gy_investigate
            or card.leave_gy_counters
            or (card.has_x_cost and card.is_creature and card.draw_engine and not card.is_wincon)
            or (card.rock_net_mana > 0 and card.cmc <= 4)
            or (card.draw_burst >= 2 and not card.is_interaction)
            or (
                card.tutor_target != "none"
                and card.sac_creature_tutor_cost_life == 0
                and not card.has_flash_or_instant
            )
        )
        if (
            card.is_ad_nauseam
            or card.is_pile_tutor
            or card.grants_turn_gy_play
            or card.nonland_mana_bonus > 0
            or card.untap_multiplier > 1
            or card.creature_untap_multiplier > 1
            or card.ast_token_multiplier > 1
            or card.land_mana_doubler_scope != "none"
            or (card.is_polymorph_spell and card.activated_polymorph_cost == 0)
        ):
            self.mid_play_sort_tier = 0
        elif (
            card.draw_engine
            or card.clone_scope != "none"
            or card.spawns_artifact_tokens_on_opp_cast
            or card.storm_mana_on_cast > 0
            or card.flicker_on_noncreature_cast
            or card.untaps_artifact_with_two_artifacts
            or card.is_stax_piece
            or card.extra_land_drops > 0
            or card.recurring_treasures > 0
            or card.upkeep_land_to_hand_type != ""
            or card.creates_tokens_on_cast > 0
            or card.activated_polymorph_cost > 0
            or card.mill_puts_lands_to_bf
            or card.tokens_tap_for_mana
            or card.leave_gy_tokens > 0
            or card.mill_creature_token > 0
            or card.etb_gy_land_to_bf
            or card.attack_gy_land_to_bf
            or card.etb_or_attack_hand_land_drop
        ):
            self.mid_play_sort_tier = 1
        elif card.lord_power_bonus > 0 or card.draw_burst >= 2 or card.has_cascade or card.has_x_tokens:
            self.mid_play_sort_tier = 2
        else:
            self.mid_play_sort_tier = 3

    def __getattr__(self, item: str) -> Any:
        return getattr(self._base, item)


@dataclass(slots=True)
class _CompiledComboPiece:
    name_cf: str
    zones: frozenset[str]
    must_be_commander: bool


@dataclass(slots=True)
class _CompiledCombo:
    pieces: tuple[_CompiledComboPiece, ...]
    named_keys: frozenset[str]
    extra_required_cards: int
    extra_mana_needed: int
    produces: tuple[str, ...] = ()


def _compile_combos(combos: list[ComboLine] | None) -> list[_CompiledCombo] | None:
    if combos is None:
        return None
    compiled: list[_CompiledCombo] = []
    for cl in combos:
        pieces = tuple(
            _CompiledComboPiece(
                name_cf=p.card_name.strip().casefold(),
                zones=frozenset(p.zones),
                must_be_commander=p.must_be_commander,
            )
            for p in cl.pieces
        )
        compiled.append(
            _CompiledCombo(
                pieces=pieces,
                named_keys=frozenset(p.name_cf for p in pieces),
                extra_required_cards=cl.extra_required_cards,
                extra_mana_needed=cl.extra_mana_needed,
                produces=tuple(p.lower() for p in (cl.produces or ())),
            )
        )
    return compiled


def audit_deck(
    commander: CardProfile,
    mainboard: list[CardProfile],
    *,
    partner_commander: CardProfile | None = None,
    bracket: int = 3,
    combos: list[ComboLine] | None = None,
    profile: BracketProfile | None = None,
) -> BracketAudit:
    """Inspect structural deck counts, Scryfall Game Changers, MLD, CI, singleton, combos, and archetypes."""
    prof = profile if profile is not None else BRACKET_PROFILES.get(bracket, BRACKET_PROFILES[3])
    cmdrs = [commander] + ([partner_commander] if partner_commander else [])
    all_cards = [*cmdrs, *mainboard]
    total_cards = len(all_cards)
    gc_cards_list = [c for c in all_cards if c.game_changer]
    gcs = sorted(c.name for c in gc_cards_list)
    pfm_gcs = sorted(
        c.name for c in gc_cards_list if c.game_changer_category == "Permanent Fast Mana"
    )
    gc_cats_raw: dict[str, list[str]] = {}
    for c in gc_cards_list:
        cat = c.game_changer_category or "Other"
        gc_cats_raw.setdefault(cat, []).append(c.name)
    gc_cats = {k: sorted(gc_cats_raw[k]) for k in sorted(gc_cats_raw)}
    mld_cards = sorted(c.name for c in all_cards if c.is_mass_land_denial)
    extra_turn_count = sum(1 for c in all_cards if c.is_extra_turn)
    tutor_count = sum(1 for c in mainboard if c.tutor_target != "none")

    lands = [c for c in mainboard if c.is_land]
    mdfc_lands = [c for c in mainboard if c.is_mdfc_land]
    basics = [c for c in lands if c.is_basic]
    fetches = [c for c in lands if c.is_fetchland]
    surveils = [c for c in lands if c.surveil_land]
    basic_ramps = [c for c in mainboard if c.land_ramp_count > 0 and c.land_ramp_basic_only]
    delves = [c for c in all_cards if c.has_delve]
    instant_or_flash_count = sum(1 for c in mainboard if c.has_flash_or_instant)
    ramp_count = sum(1 for c in mainboard if c.is_ramp_piece)
    fast_mana_count = sum(
        1
        for c in mainboard
        if (
            (
                c.cmc <= 1
                and (
                    c.rock_net_mana > 0
                    or c.rock_burst_mana > 0
                    or c.ritual_net_mana > 0
                    or (c.tap_creature_for_mana and not c.is_land)
                )
            )
            or c.is_spirit_guide
            or (c.is_land and c.land_mana_amount >= 2 and c.etb_tapped == "untapped" and not c.requires_five_lands)
        )
    )
    stack_interaction_count = sum(
        1
        for c in mainboard
        if c.interaction_kind in ("any_counter", "noncreature_counter", "redirect_or_veil")
        or (c.grants_protection_or_silence and c.is_instant_or_sorcery)
    )
    free_interaction_count = sum(1 for c in mainboard if c.is_free_interaction)
    stax_count = sum(
        1
        for c in all_cards
        if c.is_stax_piece or c.hand_lock_stax or c.opp_cast_restriction_stax
    )
    nonlands = [c for c in mainboard if not c.is_land and not c.is_mdfc_land]
    avg_nonland_cmc = round(sum(c.cmc for c in nonlands) / max(1, len(nonlands)), 2)

    two_card_combos: list[str] = []
    early_b3_combos: list[str] = []
    if combos is not None:
        for cl in combos:
            if len(cl.pieces) <= 2 and cl.extra_required_cards == 0:
                two_card_combos.append(cl.label)
                if cl.is_early_two_card:
                    early_b3_combos.append(cl.label)
    else:
        all_combo_tags: dict[str, list[CardProfile]] = {}
        for c in all_cards:
            for ct in c.combo_tags:
                all_combo_tags.setdefault(ct, []).append(c)
        has_multi_token_etb = any(c.creates_tokens_on_cast >= 2 for c in all_cards)
        for tag_a, tag_b, _label in _COMBO_PAIRS:
            if tag_a == "kci_or_ashnods" and not has_multi_token_etb:
                continue
            if tag_a in all_combo_tags and tag_b in all_combo_tags:
                ca = min(all_combo_tags[tag_a], key=lambda x: x.cmc)
                cb = min(all_combo_tags[tag_b], key=lambda x: x.cmc)
                if ca.name != cb.name:
                    desc = f"{ca.name} + {cb.name}"
                    two_card_combos.append(desc)
                    if ca.cmc + cb.cmc <= 6:
                        early_b3_combos.append(desc)

    draw_engine_count = sum(1 for c in mainboard if c.draw_engine)

    mv_hist: dict[int, int] = {}
    for c in mainboard:
        if c.is_creature:
            mv = int(c.cmc)
            mv_hist[mv] = mv_hist.get(mv, 0) + 1
    mv_hist = dict(sorted(mv_hist.items()))

    warnings: list[str] = []
    if total_cards != 100:
        warnings.append(f"Deck has {total_cards} cards (Commander requires exactly 100).")
    if prof.bracket in (1, 2) and prof.enforce_b3_limits:
        b_label = f"Bracket {prof.bracket}"
        if gcs:
            warnings.append(
                f"Contains {len(gcs)} Game Changer(s) ({', '.join(gcs)}); {b_label} allows 0."
            )
        if mld_cards:
            warnings.append(
                f"Contains Mass Land Denial ({', '.join(mld_cards)}); disallowed in {b_label}."
            )
        if extra_turn_count >= 2:
            warnings.append(
                f"Contains {extra_turn_count} extra-turn spells; {b_label} allows 0-1 extra-turn spells."
            )
        if two_card_combos:
            warnings.append(
                f"Contains 2-card infinite combo ({', '.join(two_card_combos)}); disallowed in {b_label}."
            )
    elif prof.bracket == 3 and prof.enforce_b3_limits:
        if len(gcs) > 3:
            warnings.append(
                f"Contains {len(gcs)} Game Changers ({', '.join(gcs)}); Bracket 3 allows at most 3."
            )
        if pfm_gcs:
            warnings.append(
                f"Contains Permanent Fast Mana Game Changer(s) ({', '.join(pfm_gcs)}); disallowed in Bracket 3."
            )
        if mld_cards:
            warnings.append(
                f"Contains Mass Land Denial ({', '.join(mld_cards)}); disallowed in Bracket 3."
            )
        if extra_turn_count >= 2:
            warnings.append(
                f"Contains {extra_turn_count} extra-turn spells; Bracket 3 allows 0-1 extra-turn spells."
            )
        if early_b3_combos:
            warnings.append(
                f"Contains cheap 2-card infinite combo ({', '.join(early_b3_combos)}); disallowed in Bracket 3."
            )
        late_combos = [c for c in two_card_combos if c not in early_b3_combos]
        if late_combos:
            warnings.append(
                f"Contains 2-card infinite combo ({', '.join(late_combos)}); disallowed in Bracket 3."
            )
    elif prof.bracket == 4:
        if len(gcs) > 6:
            warnings.append(
                f"Contains {len(gcs)} Game Changers ({', '.join(gcs)}); Bracket 4 allows at most 6."
            )
        if len(pfm_gcs) > 3:
            warnings.append(
                f"Contains {len(pfm_gcs)} Permanent Fast Mana Game Changers ({', '.join(pfm_gcs)}); Bracket 4 allows at most 3."
            )
        if mld_cards:
            warnings.append(
                f"Contains Mass Land Denial ({', '.join(mld_cards)}); disallowed in Bracket 4."
            )
        if stack_interaction_count + free_interaction_count + stax_count < 5:
            warnings.append(
                f"Low stack/free interaction + stax ({stack_interaction_count} stack, {free_interaction_count} free, {stax_count} stax) for Bracket 4 Turn 3-5 combo threats."
            )
        if commander.cmc >= 5 and fast_mana_count < 3:
            warnings.append(
                f"High-MV commander ({commander.name}, MV {commander.cmc:.0f}) with only {fast_mana_count} fast-mana pieces (<=1 MV burst/rocks/Ancient Tomb) for Bracket 4 speed."
            )
        if avg_nonland_cmc > prof.max_recommended_avg_mv:
            warnings.append(
                f"High average nonland mana value ({avg_nonland_cmc:.2f} > {prof.max_recommended_avg_mv:.2f}) risks falling behind Bracket 4 tempo."
            )
    elif prof.bracket >= 5:
        has_ad_naus = any(c.is_ad_nauseam for c in all_cards)
        mv_cap = 1.75 if has_ad_naus else prof.max_recommended_avg_mv
        if avg_nonland_cmc > mv_cap:
            warnings.append(
                f"Average nonland mana value ({avg_nonland_cmc:.2f}) exceeds Bracket 5 cEDH target ({mv_cap:.2f}{' with Ad Nauseam' if has_ad_naus else ''})."
            )
        if stack_interaction_count + free_interaction_count < 8:
            warnings.append(
                f"Low stack/free interaction ({stack_interaction_count} stack, {free_interaction_count} free); Bracket 5 cEDH requires dense 0-1 MV stack answers for Turn 2-3 pushes."
            )
        if fast_mana_count < 6:
            warnings.append(
                f"Low fast mana density ({fast_mana_count} pieces < 6); Bracket 5 cEDH expects Moxen/Vault/Petal/Rituals/Ancient Tomb."
            )
        slow_wipes = [c.name for c in mainboard if c.interaction_kind == "board_wipe" and not c.has_flash_or_instant and c.cmc >= 4]
        if slow_wipes:
            warnings.append(
                f"Slow >=4 MV sorcery board wipes ({', '.join(slow_wipes[:3])}) are dead against Bracket 5 stack/Thoracle/Breach wins."
            )

    color_identity_valid = True
    allowed_ci = allowed_color_identity(cmdrs)
    if allowed_ci is not None:
        off_color = sorted(
            {
                c.name
                for c in mainboard
                if c.has_explicit_ci and not (c.color_identity <= allowed_ci)
            }
        )
        if off_color:
            color_identity_valid = False
            warnings.append(f"Off-color cards outside commander color identity: {', '.join(off_color)}.")

    singleton_valid = True
    name_counts: Counter[str] = Counter(
        c.name for c in all_cards if not c.is_basic and not c.allows_multiples
    )
    accidental_dups = sorted(f"{nm} x{cnt}" for nm, cnt in name_counts.items() if 2 <= cnt <= 4)
    if accidental_dups:
        singleton_valid = False
        warnings.append(f"Non-basic duplicate cards found: {', '.join(accidental_dups)}.")

    if any(c.requires_five_lands for c in mainboard) and len(lands) + len(mdfc_lands) < 37:
        warnings.append(
            "Temple of the False God is online inconsistently in decks running fewer than 37 lands."
        )

    basic_pull = sum(c.land_ramp_count for c in basic_ramps)
    if basic_ramps and len(basics) < max(basic_pull, 4):
        warnings.append(
            f"Basic-land depletion risk: {len(basic_ramps)} basic-only ramp spells try to fetch up to "
            f"{basic_pull} basics (+{len(fetches)} fetchlands), but deck only runs {len(basics)} basic lands."
        )
    if len(fetches) >= 6 and len(surveils) == 0:
        warnings.append(
            f"{len(fetches)} fetchlands but 0 typed Surveil duals (e.g. Hedge Maze/Undercity Sewers) for Delve fuel."
        )
    # Check Pod/Evolution chain gaps around MV 4..7 if Birthing Pod or Neoform present
    if any(c.pod_tutor_delta > 0 for c in mainboard):
        if 7 not in mv_hist:
            warnings.append("Pod/Neoform/Eldritch present without a MV 7 finisher to sacrifice Tasigur (MV 6) into.")
        if 4 not in mv_hist and any(c.name == "Birthing Pod" for c in mainboard):
            warnings.append("Birthing Pod chain gap at MV 4 (no 4-drop creature to climb into 5 -> 6 -> 7).")

    # Enabler-density & mana-curve audits for Affinity, Improvise, and Convoke
    early_artifact_enablers = sum(
        1
        for c in mainboard
        if ("Artifact" in c.card_types and (c.is_land or c.cmc <= 2))
        or c.is_construct_saga
        or ((c.creates_treasures_on_cast > 0 or c.recurring_treasures > 0 or c.landfall_mana_or_treasure) and c.cmc <= 3)
    )
    total_artifact_sources = sum(
        1
        for c in mainboard
        if "Artifact" in c.card_types
        or c.creates_treasures_on_cast > 0
        or c.recurring_treasures > 0
        or c.landfall_mana_or_treasure
    )
    early_convoke_enablers = sum(
        1
        for c in all_cards
        if (c.is_creature and c.cmc <= 2)
        or (
            (
                c.spawns_tokens_on_opp_cast
                or c.spawns_tokens_on_spell
                or c.upkeep_tokens > 0
                or c.landfall_tokens
                or c.creates_tokens_on_cast > 0
                or c.is_construct_saga
            )
            and c.cmc <= 4
        )
    )

    art_aff_users = [
        c.name
        for c in all_cards
        if "artifacts" in c.affinity_types
        or c.has_improvise
        or c.grants_affinity_artifacts_scope != "none"
        or c.grants_improvise_nonartifact
    ]
    if art_aff_users and early_artifact_enablers < 8:
        warnings.append(
            f"Low early artifact density for Affinity/Improvise ({', '.join(art_aff_users[:3])}): "
            f"only {early_artifact_enablers} early artifact/Treasure enablers (<=2 MV or artifact lands) "
            f"vs {total_artifact_sources} total artifact sources; expensive artifacts won't discount before T5-T6."
        )

    checked_aff: set[str] = set()
    for c in all_cards:
        for aff_t in c.affinity_types:
            if aff_t == "artifacts" or aff_t in checked_aff:
                continue
            checked_aff.add(aff_t)
            if aff_t.startswith("basic:"):
                sub = aff_t.split(":", 1)[1]
                cnt = sum(1 for lnd in lands if sub in lnd.basic_types) + len(fetches)
                if cnt < 8:
                    warnings.append(
                        f"Low {sub} land count ({cnt} typed + fetch) for Affinity for {sub}s ({c.name})."
                    )
            elif aff_t == "enchantments":
                cnt = sum(1 for x in all_cards if "Enchantment" in x.card_types and x.cmc <= 3)
                if cnt < 8:
                    warnings.append(
                        f"Low early enchantment density ({cnt} <=3 MV) for Affinity for Enchantments ({c.name})."
                    )
            elif aff_t == "equipment":
                cnt = sum(1 for x in all_cards if "equipment" in x.subtypes and x.cmc <= 3)
                if cnt < 6:
                    warnings.append(
                        f"Low early Equipment density ({cnt} <=3 MV) for Affinity for Equipment ({c.name})."
                    )
            elif aff_t.startswith("subtype:"):
                sub_s = aff_t.split(":", 1)[1]
                cnt = sum(
                    1
                    for x in all_cards
                    if x.is_changeling or sub_s in x.subtypes or sub_s in x.spawned_token_subtypes
                )
                if cnt < 6:
                    warnings.append(
                        f"Low matching '{sub_s}' permanent/token count ({cnt}) for Affinity ({c.name})."
                    )

    convoke_users = [c.name for c in all_cards if c.has_convoke]
    if convoke_users and early_convoke_enablers < 8:
        warnings.append(
            f"Low early body/token density for Convoke ({', '.join(convoke_users[:3])}): "
            f"only {early_convoke_enablers} cheap creatures (<=2 MV) or early token makers (<=4 MV); "
            "high-curve creatures won't discount Convoke spells early."
        )

    polymorph_users = [c for c in all_cards if c.pw_polymorph_cost > 0 or c.is_polymorph_spell]
    if polymorph_users:
        poly_pw = any(c.polymorph_allows_planeswalker for c in polymorph_users)
        poly_art = any(c.polymorph_allows_artifact for c in mainboard)
        small_flip_creatures = [
            c.name for c in mainboard if c.is_creature and not c.is_boss_creature and c.cmc < 6
        ]
        small_flip_pws = [
            c.name
            for c in mainboard
            if poly_pw and c.is_planeswalker and not c.is_boss_planeswalker and c.cmc < 6
        ]
        small_flip_arts = [
            c.name
            for c in mainboard
            if poly_art
            and "Artifact" in c.card_types
            and not c.is_land
            and not c.is_wincon
            and c.cmc < 6
        ]
        if small_flip_creatures or small_flip_pws:
            whiff_list = (small_flip_creatures + small_flip_pws)[:4]
            warnings.append(
                f"Polymorph dilution: {len(small_flip_creatures) + len(small_flip_pws)} non-boss "
                f"creature/planeswalker card(s) ({', '.join(whiff_list)}) spoil guaranteed Polymorph hits."
            )
        if small_flip_arts:
            warnings.append(
                f"Artifact-Polymorph dilution (Indomitable Creativity): {len(small_flip_arts)} cheap artifacts "
                f"({', '.join(small_flip_arts[:4])}) can be flipped instead of haymakers."
            )
        cheap_token_fodder = sum(
            1
            for c in mainboard
            if c.cmc <= 3
            and (
                c.creates_tokens_on_cast > 0
                or c.spawns_tokens_on_spell
                or c.upkeep_tokens > 0
                or c.pw_plus_tokens > 0
                or c.is_construct_saga
            )
        )
        if cheap_token_fodder < 8:
            warnings.append(
                f"Low cheap noncreature token fodder ({cheap_token_fodder} <=3 MV token makers) to feed Polymorph/Jace on curve."
            )

    # Archetype detection
    archetypes: list[str] = []
    if any(c.spawns_tokens_on_opp_cast for c in cmdrs) or instant_or_flash_count >= 24:
        archetypes.append("Flash/Instant Tempo")
    if len(delves) > 0 or sum(1 for c in all_cards if c.self_mill > 0 or c.recurring_self_mill > 0 or c.is_reanimate) >= 4:
        archetypes.append("Graveyard/Delve")
    if sum(1 for c in all_cards if c.landfall_draw or c.landfall_tokens or c.landfall_mana_or_treasure or c.extra_land_drops > 0 or c.can_play_lands_from_gy) >= 3:
        archetypes.append("Landfall")
    if sum(1 for c in all_cards if c.spawns_tokens_on_opp_cast or c.spawns_tokens_on_spell or c.upkeep_tokens > 0 or c.landfall_tokens or c.creates_tokens_on_cast > 0 or c.combat_tokens > 0 or c.lord_power_bonus > 0 or c.is_anthem_finisher) >= 5:
        archetypes.append("Tokens/Go-Wide")
    if polymorph_users:
        archetypes.append("Polymorph / Cheat")
    inst_sorc_cnt = sum(1 for c in mainboard if c.is_instant_or_sorcery)
    has_spellslinger_payoff = any(
        c.spawns_tokens_on_spell
        or c.cast_draw_scope in ("instant_sorcery", "noncreature")
        or c.cost_reducer_scope == "instant_sorcery"
        or c.token_spell_cost_reduction
        for c in all_cards
    )
    if (inst_sorc_cnt >= 24 and has_spellslinger_payoff) or inst_sorc_cnt >= 32:
        archetypes.append("Spellslinger")
    if (
        sum(
            1
            for c in all_cards
            if c.is_cabal_coffers
            or c.basic_scaling_land_cost > 0
            or c.is_nykthos_land
            or c.land_mana_doubler_scope != "none"
            or c.turn_land_doubler_type != ""
            or c.is_devotion_drain
            or (c.has_x_cost and c.is_wincon)
        )
        >= 3
    ):
        archetypes.append("Big Mana / Devotion")
    if sum(1 for c in mainboard if "Enchantment" in c.card_types) >= 12 or any(c.cast_draw_scope == "enchantment" or c.is_sanctum_land for c in all_cards):
        archetypes.append("Enchantress")
    if sum(1 for c in all_cards if c.has_affinity_artifacts or c.has_improvise or c.cast_draw_scope == "artifact" or c.creates_treasures_on_cast > 0 or c.recurring_treasures > 0) >= 5:
        archetypes.append("Artifacts/Treasure")
    if sum(1 for c in all_cards if c.dies_drain > 0 or c.ast_dies_drain > 0 or c.ast_sac_outlet_value > 0 or c.dies_draw or c.is_mana_altar > 0 or c.is_skullclamp or c.sac_spell_draw > 0) >= 3:
        archetypes.append("Aristocrats/Sacrifice")
    if sum(1 for c in all_cards if c.flicker_per_turn > 0 or c.ast_blink_value > 0 or c.etb_multiplier > 1 or c.ast_etb_multiplier > 1 or c.etb_draw > 0 or c.etb_ramp > 0) >= 4:
        archetypes.append("Blink/ETB")
    if sum(1 for c in all_cards if c.voltron_buff > 0 or c.ast_voltron_buff > 0 or c.counter_growth_per_turn > 0) >= 4:
        archetypes.append("Voltron/Counters")
    if sum(1 for c in all_cards if c.has_cascade or c.discover_limit > 0) >= 2:
        archetypes.append("Cascade/Discover")

    if two_card_combos:
        archetypes.append("Combo")

    b3_legal = (
        total_cards == 100
        and len(gcs) <= 3
        and len(pfm_gcs) == 0
        and len(mld_cards) == 0
        and len(two_card_combos) == 0
        and extra_turn_count <= 1
        and color_identity_valid
    )
    if prof.bracket in (1, 2):
        b_legal = (
            total_cards == 100
            and len(gcs) == 0
            and len(mld_cards) == 0
            and len(two_card_combos) == 0
            and extra_turn_count <= 1
            and color_identity_valid
        )
    elif prof.bracket == 3:
        b_legal = b3_legal
    elif prof.bracket == 4:
        b_legal = (
            total_cards == 100
            and len(gcs) <= 6
            and len(pfm_gcs) <= 3
            and len(mld_cards) == 0
            and color_identity_valid
        )
    else:
        b_legal = total_cards == 100 and color_identity_valid

    audit_obj = BracketAudit(
        total_cards=total_cards,
        target_bracket=prof.bracket,
        bracket_3_legal=b3_legal,
        bracket_legal=b_legal,
        game_changer_count=len(gcs),
        game_changers=gcs,
        permanent_fast_mana_gc_count=len(pfm_gcs),
        permanent_fast_mana_gcs=pfm_gcs,
        game_changer_categories=gc_cats,
        land_count=len(lands),
        mdfc_land_count=len(mdfc_lands),
        basic_land_count=len(basics),
        basic_only_ramp_slots=len(basic_ramps),
        basic_ramp_total_pull=basic_pull,
        fetchland_count=len(fetches),
        surveil_land_count=len(surveils),
        delve_card_count=len(delves),
        delve_total_generic_pips=sum(c.generic_mana for c in delves),
        instant_or_flash_count=instant_or_flash_count,
        ramp_count=ramp_count,
        fast_mana_count=fast_mana_count,
        stack_interaction_count=stack_interaction_count,
        free_interaction_count=free_interaction_count,
        stax_count=stax_count,
        avg_nonland_cmc=avg_nonland_cmc,
        two_card_combos=two_card_combos,
        draw_engine_count=draw_engine_count,
        early_artifact_enabler_count=early_artifact_enablers,
        early_convoke_enabler_count=early_convoke_enablers,
        color_identity_valid=color_identity_valid,
        singleton_valid=singleton_valid,
        mass_land_denial_count=len(mld_cards),
        mass_land_denial_cards=mld_cards,
        extra_turn_count=extra_turn_count,
        tutor_count=tutor_count,
        detected_archetypes=archetypes,
        creature_mv_histogram=mv_hist,
        warnings=warnings,
    )
    static_advisories = evaluate_deck_advisories(prof.bracket, audit_obj, all_cards, combos)
    audit_obj.advisories = static_advisories
    audit_obj.advisory_warnings = [format_advisory_line(a) for a in static_advisories]
    audit_obj.bracket_overview = BRACKET_OVERVIEWS.get(prof.bracket, BRACKET_OVERVIEWS[3])["overview"]
    audit_obj.criteria_report = evaluate_bracket_criteria(prof.bracket, audit_obj, all_cards, combos)
    return audit_obj


def _land_enters_tapped(
    land: CardProfile,
    lands_before: list[CardProfile],
    hand_before: list[CardProfile],
) -> bool:
    """Evaluate whether a land enters tapped given current battlefield and hand state."""
    mode = land.etb_tapped
    if mode == "always":
        return True
    if mode in ("conditional_early_tap", "slowland"):
        return len(lands_before) < 2
    if mode == "fastland":
        return len(lands_before) >= 3
    if mode == "checkland":
        return not any(lnd.basic_types for lnd in lands_before)
    if mode == "revealland":
        return not any(c is not land and c.is_land and c.basic_types for c in hand_before)
    if mode == "three_other_islands":
        return sum(1 for lnd in lands_before if "Island" in lnd.basic_types) < 3
    return False


def _land_mana_yield(
    land: CardProfile,
    *,
    lands_in_play: list[CardProfile],
    battlefield: list[CardProfile],
    commander_on_board_count: int,
    tokens_count: int,
    active_commanders: tuple[CardProfile, ...] | list[CardProfile] = (),
    dominant_color: str = "B",
    turn_land_doublers: tuple[str, ...] | list[str] = (),
) -> int:
    """Compute mana output of a single land given current board context."""
    urborg_on = any(c.is_urborg for c in lands_in_play)
    yavimaya_on = any(c.is_yavimaya for c in lands_in_play)
    if land.is_cabal_coffers:
        swamps = len(lands_in_play) if urborg_on else sum(1 for c in lands_in_play if "Swamp" in c.basic_types)
        base = max(1 if urborg_on else 0, swamps - 2) if (swamps >= 3 or urborg_on) else 0
    elif land.basic_scaling_land_cost > 0:
        b_cnt = sum(1 for c in lands_in_play if c.is_basic and land.basic_scaling_land_type in c.basic_types)
        base = max(1, b_cnt - land.basic_scaling_land_cost)
    elif land.is_signet_filter_land and len(lands_in_play) <= 1:
        base = 0
    elif land.requires_five_lands:
        base = 2 if len(lands_in_play) >= 5 else 0
    elif land.is_cradle_land:
        bodies = sum(1 for p in battlefield if p.is_creature) + commander_on_board_count + tokens_count
        base = max(0, bodies)
    elif land.is_sanctum_land:
        enchs = sum(1 for p in battlefield if "Enchantment" in p.card_types) + sum(
            1 for lnd in lands_in_play if "Enchantment" in lnd.card_types
        )
        base = max(0, enchs)
    elif land.is_nykthos_land:
        pips_by_col: Counter[str] = Counter()
        for perm in [*battlefield, *active_commanders]:
            for col, cnt in perm.pip_counts.items():
                if col in ("W", "U", "B", "R", "G"):
                    pips_by_col[col] += cnt
        top_dev = max(pips_by_col.values(), default=0)
        base = max(1, top_dev - 2) if top_dev >= 3 else 1
    else:
        base = land.land_mana_amount

    if base <= 0:
        return 0

    bonus = 0
    for perm in [*battlefield, *active_commanders]:
        sc = perm.land_mana_doubler_scope
        if sc == "none":
            continue
        if sc == "all":
            bonus += 1
        elif sc == "chosen_color":
            if (
                dominant_color in land.produced_mana
                or (urborg_on and dominant_color == "B")
                or (yavimaya_on and dominant_color == "G")
            ):
                bonus += 1
        elif sc == "imprint_land":
            if land.is_basic:
                bonus += 1
        elif sc in land.basic_types or (sc == "Swamp" and urborg_on) or (sc == "Forest" and yavimaya_on):
            bonus += 1

    for td in turn_land_doublers:
        if td in land.basic_types or (td == "Swamp" and urborg_on) or (td == "Forest" and yavimaya_on):
            bonus += 1

    return base + bonus


def _land_score_for_play(
    land: CardProfile,
    *,
    need_untapped_now: bool,
    lands_before: list[CardProfile],
    hand_before: list[CardProfile],
    has_fetchable_surveil: bool,
) -> tuple[int, int]:
    """Score candidate land drops cleanly so untapped/fetches play right on curve."""
    is_tapped = _land_enters_tapped(land, lands_before, hand_before)
    dead_filter = land.is_signet_filter_land and len(lands_before) == 0
    dead_temple = land.requires_five_lands and len(lands_before) < 4
    dead_bounce = land.is_bounceland and len(lands_before) == 0
    dead_coffers = (
        land.is_cabal_coffers
        and not any(c.is_urborg for c in lands_before)
        and sum(1 for c in lands_before if "Swamp" in c.basic_types) < 3
    )
    unusable_now = dead_filter or dead_temple or dead_bounce or dead_coffers
    if need_untapped_now:
        if land.is_fetchland:
            return (4, 1)
        if not land.is_mdfc_land and not is_tapped and not unusable_now:
            return (3, land.land_mana_amount if not land.is_cabal_coffers else 0)
        if land.is_mdfc_land and not is_tapped:
            return (2, 0)
        return (1, 0)
    # T1–T2 fetch into end-step Surveil dual if safe, else save untapped duals
    if land.is_fetchland and has_fetchable_surveil:
        return (4, 1)
    if land.is_fetchland:
        return (3, 1)
    if not is_tapped and not unusable_now and not land.is_mdfc_land:
        return (2, land.land_mana_amount)
    return (1, 0)


def _compute_convoke_plan(
    card: CardProfile,
    generic_needed: int,
    convoke_total: int,
    convoke_colors: Counter[str],
) -> tuple[int, dict[str, int], int, Counter[str]]:
    """Compute remaining mana, unpaid colored pips, bodies tapped, and color-matched taps for Convoke."""
    bodies_left = max(0, convoke_total)
    colored_tapped: Counter[str] = Counter()
    unpaid_pips: dict[str, int] = {}

    for col, needed in card.pip_counts.items():
        if col in ("W", "U", "B", "R", "G"):
            avail_col = max(0, convoke_colors.get(col, 0))
            tap_col = min(needed, avail_col, bodies_left)
            if tap_col > 0:
                colored_tapped[col] += tap_col
                bodies_left -= tap_col
            if needed - tap_col > 0:
                unpaid_pips[col] = needed - tap_col
        elif col == "C" and needed > 0:
            unpaid_pips["C"] = needed

    gen_tap = min(generic_needed, bodies_left)
    rem_generic = generic_needed - gen_tap
    total_tapped = sum(colored_tapped.values()) + gen_tap
    remaining_cost = rem_generic + sum(unpaid_pips.values())
    return remaining_cost, unpaid_pips, total_tapped, colored_tapped


def _effective_cast_cost(
    card: CardProfile,
    gy_fuel: int,
    *,
    commander_casts: int = 0,
    commander_on_board: bool = False,
    opp_turn_discount: int = 0,
    cost_reductions: dict[str, int] | None = None,
    artifact_count: int = 0,
    affinity_discount: int | None = None,
    improvise_free_artifacts: int = 0,
    granted_improvise: bool = False,
    untapped_bodies: int = 0,
    convoke_colors: Counter[str] | None = None,
    can_pitch_free: bool = False,
    use_cmdr_cheat: bool = False,
    override_base_cost: int | None = None,
    include_buyback: bool = False,
) -> int:
    if use_cmdr_cheat and card.is_commander and card.cmdr_cheat_cost > 0:
        return card.cmdr_cheat_cost
    if (card.free_with_commander and commander_on_board) or (card.alt_free_pitch and can_pitch_free):
        return 0
    bb_gen = (
        max(0, card.buyback_cost - card.buyback_colored_pips)
        if (include_buyback and card.buyback_cost > 0)
        else 0
    )
    bb_pips = card.buyback_colored_pips if (include_buyback and card.buyback_cost > 0) else 0
    if card.has_x_cost:
        if card.is_creature and card.draw_engine and not card.is_wincon:
            return card.colored_pips
        x_target = card.x_counter_min_x if card.x_counter_min_x > 0 else 5
        inst_red = (
            opp_turn_discount
            + (cost_reductions or {}).get("all", 0)
            + ((cost_reductions or {}).get("instant_sorcery", 0) if card.is_instant_or_sorcery else 0)
        )
        total_generic = card.generic_mana + x_target + bb_gen
        return max(0, total_generic - inst_red) + card.colored_pips + bb_pips

    if override_base_cost is not None:
        generic_needed = max(0, override_base_cost - card.colored_pips) + bb_gen
    else:
        generic_needed = card.generic_mana + (2 * commander_casts if card.is_commander else 0) + bb_gen

    if opp_turn_discount > 0:
        generic_needed = max(0, generic_needed - opp_turn_discount)
    if cost_reductions:
        generic_needed = max(0, generic_needed - cost_reductions.get("all", 0))
        if card.is_instant_or_sorcery:
            generic_needed = max(0, generic_needed - cost_reductions.get("instant_sorcery", 0))
        for typ, key in (("Creature", "creature"), ("Artifact", "artifact"), ("Enchantment", "enchantment")):
            if typ in card.card_types:
                generic_needed = max(0, generic_needed - cost_reductions.get(key, 0))
    if card.has_undaunted:
        generic_needed = max(0, generic_needed - 3)

    aff_red = affinity_discount if affinity_discount is not None else (artifact_count if card.has_affinity_artifacts else 0)
    if aff_red > 0:
        generic_needed = max(0, generic_needed - aff_red)

    if card.has_improvise or (granted_improvise and "Artifact" not in card.card_types):
        imp_red = improvise_free_artifacts
        generic_needed = max(0, generic_needed - imp_red)

    if card.has_convoke:
        if convoke_colors is not None:
            rem_cost, _, _, _ = _compute_convoke_plan(card, generic_needed, untapped_bodies, convoke_colors)
            return rem_cost
        convoke_used = min(generic_needed, untapped_bodies)
        generic_needed -= convoke_used
        remaining_bodies = untapped_bodies - convoke_used
        pips_paid = min(card.colored_pips, remaining_bodies)
        return generic_needed + (card.colored_pips - pips_paid)

    delve_used = min(generic_needed, gy_fuel) if card.has_delve else 0
    return (generic_needed - delve_used) + card.colored_pips + bb_pips


def _can_pay_pips(
    card: CardProfile,
    color_sources: Counter[str],
    *,
    treasure_count: int = 0,
    commander_on_board: bool = False,
    allow_pitch: bool = False,
    convoke_total: int = 0,
    convoke_colors: Counter[str] | None = None,
) -> bool:
    if (card.free_with_commander and commander_on_board) or (card.alt_free_pitch and allow_pitch):
        return True
    if card.has_convoke:
        _, unpaid, _, _ = _compute_convoke_plan(
            card, card.generic_mana, convoke_total, convoke_colors or Counter()
        )
        shortfall = sum(
            max(0, need - color_sources[col])
            for col, need in unpaid.items()
            if col in ("W", "U", "B", "R", "G")
        )
        return shortfall <= treasure_count
    shortfall = 0
    for col, needed in card.pip_counts.items():
        if col in ("W", "U", "B", "R", "G"):
            shortfall += max(0, needed - color_sources[col])
    return shortfall <= treasure_count


def simulate_deck(
    commander: CardProfile,
    mainboard: list[CardProfile],
    *,
    partner_commander: CardProfile | None = None,
    runs: int = 2000,
    turns: int = 8,
    seed: int = 42,
    bracket: int = 3,
    combos: list[ComboLine] | None = None,
    profile: BracketProfile | None = None,
    skip_audit: bool = False,
) -> SimulationReport:
    """Monte Carlo simulation across Commander Brackets 2, 3, 4, and 5."""
    prof = profile if profile is not None else BRACKET_PROFILES.get(bracket, BRACKET_PROFILES[3])
    cmdrs_raw = [commander] + ([partner_commander] if partner_commander else [])
    if skip_audit:
        audit = BracketAudit(
            total_cards=len(cmdrs_raw) + len(mainboard),
            target_bracket=prof.bracket,
            bracket_3_legal=True,
            bracket_legal=True,
            game_changer_count=0,
            land_count=0,
            mdfc_land_count=0,
            basic_land_count=0,
            basic_only_ramp_slots=0,
            basic_ramp_total_pull=0,
            fetchland_count=0,
            surveil_land_count=0,
            delve_card_count=0,
            delve_total_generic_pips=0,
        )
    else:
        audit = audit_deck(
            commander,
            mainboard,
            partner_commander=partner_commander,
            bracket=prof.bracket,
            combos=combos,
            profile=prof,
        )
    compiled_combos = _compile_combos(combos)
    combo_card_names: set[str] = (
        {p.name_cf for c in compiled_combos for p in c.pieces}
        if compiled_combos is not None
        else set()
    )
    _sim_cache: dict[int, _SimCard] = {}
    cmdrs = [_sim_cache.setdefault(id(cm), _SimCard(cm)) for cm in cmdrs_raw]
    sim_mainboard = [_sim_cache.setdefault(id(c), _SimCard(c)) for c in mainboard]
    all_sim_cards = [*cmdrs, *sim_mainboard]
    has_spirit_guide_in_deck = any(c.is_spirit_guide for c in all_sim_cards)
    has_cost_reducer_in_deck = any(
        c.cost_reducer_amount > 0 or c.token_spell_cost_reduction for c in all_sim_cards
    )
    has_aff_granter_in_deck = any(
        c.grants_affinity_artifacts_scope != "none" for c in all_sim_cards
    )
    has_improvise_granter_in_deck = any(
        c.grants_improvise_nonartifact for c in all_sim_cards
    )
    has_convoke_in_deck = any(c.has_convoke for c in all_sim_cards)
    has_zero_cmdr_synergy = any(
        c.free_with_commander
        or c.tap_creature_for_mana
        or c.ritual_requires_creature_sac
        or c.spell_requires_creature_sac
        or c.is_polymorph_spell
        for c in all_sim_cards
    )
    is_poly_deck = any(
        c.is_polymorph_spell or c.pw_polymorph_cost > 0
        for c in all_sim_cards
    )
    ci_union: set[str] = set()
    for cm in cmdrs:
        ci_union.update(cm.color_identity)
    pip_totals: Counter[str] = Counter()
    for card in sim_mainboard:
        for col, cnt in card.pip_counts.items():
            if col in ("W", "U", "B", "R", "G"):
                pip_totals[col] += cnt
    if len(ci_union) == 1:
        dominant_color = next(iter(ci_union))
    elif pip_totals:
        dominant_color = max(pip_totals.items(), key=lambda kv: (kv[1], kv[0]))[0]
    else:
        dominant_color = "B"
    rng = random.Random(seed)
    lib_rng = random.Random(seed ^ 0x9E3779B9)

    mana_by_turn: dict[int, list[int]] = {t: [] for t in range(1, turns + 1)}
    commander_turns: list[int] = []
    gy_at_t3: list[int] = []
    engine_online_t4 = 0
    wincon_ready_t4 = 0
    wincon_ready_t6 = 0
    wincon_ready_t8 = 0
    wincon_ready_t10 = 0
    survived_by_t4 = 0
    survived_by_t6 = 0
    win_before_loss_t6 = 0
    win_before_loss_t8 = 0
    win_before_loss_t10 = 0
    self_losses = 0
    total_opp_life_t6_all: list[int] = []
    total_opp_life_t8_all: list[int] = []
    opps_elim_t6_all: list[int] = []
    opps_elim_t8_all: list[int] = []
    disruptions_t6_all: list[int] = []
    life_t6_all: list[int] = []
    mana_screw_t4 = 0
    color_screw_t4 = 0
    dead_cards_t4: list[int] = []
    commander_events_t6_all: list[int] = []
    commander_removals_t6_all: list[int] = []
    tokens_t6_all: list[int] = []
    treasures_t6_all: list[int] = []
    cards_seen_t6_all: list[int] = []
    cmdr_dmg_t6_all: list[int] = []
    board_power_t6_all: list[int] = []
    basic_fails_total = 0
    win_turns_all: list[int] = []
    abrupt_win_count = 0

    for _run in range(runs):
        deck = list(sim_mainboard)
        rng.shuffle(deck)

        # Bracket-aware London Mulligan
        hand: list[Any] = []
        library: deque[Any]
        lib_start_idx = 0
        max_mulls = 4 if prof.strict_mulligan_level >= 2 else 3
        for mulls in range(max_mulls + 1):
            seven = deck[:7]
            seven_low_arts = sum(1 for c in seven if "Artifact" in c.card_types and not c.is_land and c.cmc <= 1)
            early_sources = sum(
                1
                for c in seven
                if c.is_land
                or c.is_mdfc_land
                or c.is_spirit_guide
                or (
                    c.cmc <= 1
                    and (
                        c.is_dork
                        or (c.rock_net_mana > 0 and (not c.mox_requires_legendary or any(cm.cmc <= 2 for cm in cmdrs)) and (not c.mox_metalcraft or seven_low_arts >= 3))
                        or c.rock_burst_mana > 0
                        or c.artifact_ramp_count > 0
                        or c.ritual_net_mana > 0
                    )
                )
            )
            if prof.strict_mulligan_level == 0:
                keep_ok = 2 <= early_sources <= 5
            elif prof.strict_mulligan_level == 1:
                has_early_action = any(
                    (c.cmc <= 2 and not c.is_land and not c.is_mdfc_land)
                    or c.is_free_interaction
                    or (c.draw_engine and c.cmc <= 3)
                    for c in seven
                )
                keep_ok = (2 <= early_sources <= 5) and has_early_action
            else:
                has_cedh_gas = any(
                    c.rock_burst_mana > 0
                    or (c.rock_net_mana > 0 and c.cmc <= 1)
                    or c.ritual_net_mana > 0
                    or (c.is_parasitic_draw and c.cmc <= 3)
                    or (c.tutor_target != "none" and c.cmc <= 2)
                    or bool(c.combo_tags)
                    for c in seven
                )
                has_protection = any(
                    c.is_free_interaction
                    or c.interaction_kind in ("any_counter", "noncreature_counter")
                    or c.is_stax_piece
                    for c in seven
                )
                keep_ok = (2 <= early_sources <= 4) and (has_cedh_gas or (mulls >= 2 and has_protection))

            if keep_ok or mulls == max_mulls:
                if mulls <= 1:
                    hand = list(seven)
                    lib_start_idx = 7
                else:
                    min_keep = 4 if prof.strict_mulligan_level >= 2 else 5
                    keep_n = max(min_keep, 8 - mulls)
                    kept = sorted(
                        seven,
                        key=lambda c: (
                            1 if (c.is_creature and c.cmc >= 7) else 0,
                            0
                            if (
                                c.is_land
                                or c.is_mdfc_land
                                or c.cmc <= 2
                                or c.has_delve
                                or c.is_free_interaction
                                or bool(c.combo_tags)
                            )
                            else 1,
                            c.cmc,
                        ),
                    )
                    to_keep = kept[:keep_n]
                    bottom = kept[keep_n:]
                    hand = to_keep
                    library = deque(deck[7:] + bottom)
                    lib_start_idx = -1
                break
            rng.shuffle(deck)

        if lib_start_idx >= 0:
            library = deque(deck[lib_start_idx:])

        graveyard: list[Any] = []
        battlefield: list[Any] = []
        lands_in_play: list[Any] = []
        impulse_zone: list[tuple[Any, int]] = []
        adventure_exile: list[Any] = []
        tapped_mana_this_turn: int = 0
        tapped_treasures_this_turn: int = 0
        improvise_non_mana_used: int = 0
        convoke_tapped_total: int = 0
        convoke_tapped_by_color: Counter[str] = Counter()
        summoning_sick: set[int] = set()
        cmdr_casts = [0] * len(cmdrs)
        cmdr_on_board = [False] * len(cmdrs)
        cmdr_transformed = [False] * len(cmdrs)
        cmdr_loyalty = [cm.starting_loyalty for cm in cmdrs]
        cmdr_pw_activated_turn = [-1] * len(cmdrs)
        cmdr_entered_turn = [-1] * len(cmdrs)
        growing_mana_counters = 0
        turn_doublers_active: list[str] = []
        commander_cast_turn: int | None = None
        commander_events_by_t6 = 0
        commander_removals_by_t6 = 0
        silence_active_this_turn = False
        tokens_count = 0
        summoning_sick_tokens = 0
        mobilize_tokens_this_turn = 0
        attack_charge_mana_this_turn = 0
        opp_hands: list[int] = [7, 7, 7]
        opp_life: list[int] = [40, 40, 40]
        opp_cmdr_dmg: list[int] = [0, 0, 0]
        opp_blockers: list[int] = [0, 0, 0]
        opp_flying_blockers: list[int] = [0, 0, 0]
        opp_tapped_new_blockers: list[int] = [0, 0, 0]
        bounce_lock_active = False
        wiped_opp_board_this_turn = False
        team_trample_this_turn = False
        spells_cast_this_turn = 0
        self_loss_run = False
        alt_win_fulfilled = False
        pending_next_main_colorless = 0
        pending_next_main_any = 0
        floating_pool: Counter[str] = Counter()
        auto_counter_used_turn: dict[int, int] = {}
        copy_spell_used_turn: dict[int, int] = {}
        token_entries: list[tuple[frozenset[str], frozenset[str]]] = []
        treasure_count = 0
        total_treasures_created = 0
        cards_seen = len(hand)
        cards_seen_at_t6 = len(hand)
        treasures_at_t6 = 0
        commander_damage_dealt = 0
        cmdr_dmg_at_t6 = 0
        counter_bonus = 0
        bonus_board_power = 0
        cumulative_drain = 0
        tokens_at_t6 = 0
        board_power_at_t6 = 0
        wincon_achieved_t4 = False
        wincon_achieved_t6 = False
        wincon_achieved_t8 = False
        wincon_achieved_t10 = False
        total_opp_life_at_t6 = 120
        total_opp_life_at_t8 = 120
        opps_elim_at_t6 = 0
        opps_elim_at_t8 = 0
        combo_assembled = False
        won_turn: int | None = None
        won_abrupt = False
        prev_turn_board_power = 0
        prev_turn_opp_life = 120
        died_turn: int | None = None
        disruptions_used = 0
        disruptions_at_t6 = 0
        life_total = 40
        life_at_t6 = 40
        life_gained_this_turn = 0
        max_token_power = 1
        tokens_created_this_turn = 0
        token_enter_draw_used_turn = -1
        each_upkeep_last_turn: dict[int, int] = {}
        clue_tokens = 0
        food_clue_tokens = 0
        ring_counters: dict[int, int] = {}  # noqa: F841
        etb_turn_shield_until = -1  # noqa: F841
        turn_gy_play_active = False  # noqa: F841
        turn_inst_sorc_flashback_active = False
        inst_sorc_cast_this_turn = 0
        eot_extra_token_reducers = 0
        eot_extra_cast_treasures = 0
        eot_extra_cast_draws = 0
        eot_bonus_board_power = 0
        class_levels: dict[int, int] = {}
        rebound_exile: list[Any] = []
        postcombat_draw_used_turn = -1  # noqa: F841
        tapped_dwarf_ids_this_turn: set[int] = set()
        engine_t4_ok = False
        mana_left = 0
        saga_entered_turn: dict[int, int] = {}
        saga_construct_used_turn: dict[int, int] = {}
        rack_used_turn: dict[int, int] = {}
        poly_art_used_turn: dict[int, int] = {}
        crawling_used_turn: dict[tuple[int, str], int] = {}

        def _shuffle_library() -> None:
            nonlocal library
            lib_list = list(library)
            lib_rng.shuffle(lib_list)
            library = deque(lib_list)

        def _lib_pop_at(idx: int) -> Any:
            val = library[idx]
            del library[idx]
            return val

        def _delveable_count() -> int:
            return len(graveyard)

        def _consume_delve(n: int) -> None:
            removed_batch: list[Any] = []
            for _ in range(min(n, len(graveyard))):
                best_idx = min(
                    range(len(graveyard)),
                    key=lambda idx: (
                        4
                        if (
                            graveyard[idx].name_cf in combo_card_names
                            or graveyard[idx].has_combo_tags
                            or (graveyard[idx].is_reanimate and graveyard[idx].has_graveyard_cast)
                        )
                        else (
                            3
                            if (graveyard[idx].is_boss_creature or graveyard[idx].untap_multiplier > 1)
                            else (
                                2
                                if (
                                    graveyard[idx].is_interaction
                                    or graveyard[idx].is_wincon
                                    or graveyard[idx].tutor_target != "none"
                                )
                                else (1 if (graveyard[idx].is_recursion or graveyard[idx].draw_engine) else 0)
                            )
                        ),
                        idx,
                    ),
                )
                removed_batch.append(graveyard.pop(best_idx))
            if removed_batch:
                _on_cards_leave_gy(removed_batch)

        def _mill(count: int) -> None:
            nonlocal cards_seen, cumulative_drain, life_total, tapped_mana_this_turn, bonus_board_power
            milled_batch: list[Any] = []
            for _ in range(min(count, len(library))):
                milled_batch.append(library.popleft())
            if not milled_batch:
                return
            cards_seen += len(milled_batch)
            has_land_to_bf = any(b.mill_puts_lands_to_bf for b in battlefield)
            milled_creatures = sum(1 for c in milled_batch if c.is_creature)
            milled_lands = sum(1 for c in milled_batch if c.is_land)
            milled_nonlands = sum(1 for c in milled_batch if not c.is_land)
            milled_types = {ct for c in milled_batch for ct in c.card_types}
            left_gy_from_mill: list[Any] = []
            returned_creats: list[Any] = []
            triggered_shuffle = False

            for mc in milled_batch:
                if has_land_to_bf and mc.is_land:
                    lands_in_play.append(mc)
                    tapped_mana_this_turn += mc.land_mana_amount
                    _trigger_landfall()
                    left_gy_from_mill.append(mc)
                elif mc.etb_when_milled:
                    battlefield.append(mc)
                    summoning_sick.add(id(mc))
                    _resolve_etb(mc)
                    returned_creats.append(mc)
                    left_gy_from_mill.append(mc)
                elif mc.drain_when_milled > 0:
                    amt = mc.drain_when_milled
                    cumulative_drain += amt
                    life_total += amt
                    _trigger_lifegain(amt)
                    left_gy_from_mill.append(mc)
                else:
                    graveyard.append(mc)
                    if mc.shuffles_gy_when_milled:
                        triggered_shuffle = True

            if triggered_shuffle and graveyard:
                library.extend(graveyard)
                graveyard.clear()
                _shuffle_library()

            for perm in list(battlefield):
                if perm.mill_creature_token > 0 and milled_creatures > 0:
                    if not perm.mill_trigger_once_per_turn or crawling_used_turn.get((id(perm), "mc"), 0) < turn:
                        crawling_used_turn[(id(perm), "mc")] = turn
                        _add_tokens(perm.mill_creature_token, perm.spawned_token_colors, perm.tok_subs_frozen)
                if perm.mill_land_token_once_per_turn and milled_lands > 0:
                    if crawling_used_turn.get((id(perm), "ml"), 0) < turn:
                        crawling_used_turn[(id(perm), "ml")] = turn
                        _add_tokens(1, perm.spawned_token_colors, perm.tok_subs_frozen)
                if perm.mill_drain_card_types and milled_types:
                    cumulative_drain += len(milled_types)
                if perm.mill_nonland_counters and milled_nonlands > 0:
                    bonus_board_power += 1
                if perm.gy_creature_ping and milled_creatures > 0:
                    cumulative_drain += milled_creatures

            if returned_creats:
                _on_gy_creature_returns()
            if left_gy_from_mill:
                _on_cards_leave_gy(left_gy_from_mill)

        def _deal_each_opp_damage(amt: int) -> None:
            if amt <= 0:
                return
            for oi in range(3):
                if opp_life[oi] > 0:
                    opp_life[oi] = max(0, opp_life[oi] - amt)
                    if opp_life[oi] == 0:
                        opp_hands[oi] = 0
                        opp_blockers[oi] = 0
                        opp_flying_blockers[oi] = 0

        def _deal_single_opp_damage(oi: int, amt: int, *, is_cmdr: bool = False) -> None:
            nonlocal commander_damage_dealt
            if amt <= 0 or opp_life[oi] <= 0:
                return
            opp_life[oi] = max(0, opp_life[oi] - amt)
            if is_cmdr:
                opp_cmdr_dmg[oi] += amt
                commander_damage_dealt += amt
            if opp_life[oi] == 0 or opp_cmdr_dmg[oi] >= 21:
                opp_life[oi] = 0
                opp_hands[oi] = 0
                opp_blockers[oi] = 0
                opp_flying_blockers[oi] = 0

        def _draw(
            count: int,
            *,
            is_natural_draw_step: bool = False,
            mandatory: bool | None = None,
        ) -> None:
            nonlocal cards_seen, died_turn, self_loss_run
            if count <= 0:
                return
            is_mand = is_natural_draw_step if mandatory is None else mandatory
            eff_count = count
            if not is_natural_draw_step:
                d_mult = max([p.ast_draw_multiplier for p in _active_permanents()] or [1])
                eff_count = min(14, count * min(3, d_mult))
            if is_mand and eff_count > len(library):
                while library:
                    hand.append(library.popleft())
                    cards_seen += 1
                if died_turn is None and won_turn is None:
                    died_turn = turn
                    self_loss_run = True
                return
            for _ in range(min(eff_count, len(library))):
                hand.append(library.popleft())
                cards_seen += 1

        def _spendable_treasures() -> int:
            return max(0, treasure_count - tapped_treasures_this_turn)

        def _spendable_spirit_guides() -> int:
            if not has_spirit_guide_in_deck:
                return 0
            return sum(1 for c in hand if c.is_spirit_guide)

        def _add_tokens(
            n: int,
            colors: set[str] | frozenset[str] = frozenset(),
            subtypes: set[str] | frozenset[str] = frozenset(),
            *,
            summoning_sick_new: bool = True,
            power: int = 1,
        ) -> None:
            nonlocal tokens_count, summoning_sick_tokens, cumulative_drain, bonus_board_power, max_token_power, tokens_created_this_turn, life_total, token_enter_draw_used_turn
            if n <= 0:
                return
            t_mult = 1
            for perm_m in _active_permanents():
                if perm_m.ast_token_multiplier > 1:
                    t_mult = min(8, t_mult * perm_m.ast_token_multiplier)
            eff_n = n * t_mult
            room = max(0, 200 - tokens_count)
            eff_n = min(eff_n, room)
            if eff_n <= 0:
                return
            eff_p = max(1, power)
            cset = frozenset(colors)
            sset = frozenset(subtypes)
            for _ in range(eff_n):
                token_entries.append((cset, sset))
            tokens_count += eff_n
            if eff_p > 1:
                bonus_board_power += (eff_p - 1) * eff_n
            max_token_power = max(max_token_power, eff_p)
            tokens_created_this_turn += eff_n
            if summoning_sick_new:
                summoning_sick_tokens += eff_n
            etb_ping = sum(p.ast_etb_ping for p in _active_permanents() if p.ast_etb_ping > 0)
            dmg_mult = min(3, max([p.ast_damage_multiplier for p in _active_permanents()] or [1]))
            if etb_ping > 0:
                dmg = etb_ping * eff_n * dmg_mult
                cumulative_drain += dmg
                _deal_each_opp_damage(dmg)
            if "artifact_token" in sset:
                art_ping = sum(p.ast_artifact_etb_ping for p in _active_permanents() if p.ast_artifact_etb_ping > 0)
                if art_ping > 0:
                    dmg_a = art_ping * eff_n * dmg_mult
                    cumulative_drain += dmg_a
                    _deal_each_opp_damage(dmg_a)
            if any(p.lifegain_on_creature_etb for p in _active_permanents()):
                lg_amt = eff_p * eff_n
                life_total += lg_amt
                _trigger_lifegain(lg_amt)
            if token_enter_draw_used_turn < turn and any(p.token_enter_once_per_turn_draw for p in _active_permanents()):
                token_enter_draw_used_turn = turn
                _draw(1)

        def _populate(count: int) -> None:
            if tokens_count > 0 and count > 0:
                pop_p = max(1, max_token_power)
                cset, sset = token_entries[-1] if token_entries else (frozenset(), frozenset())
                _add_tokens(count, cset, sset, power=pop_p)

        def _remove_tokens(n: int) -> None:
            nonlocal tokens_count
            for _ in range(min(n, tokens_count)):
                tokens_count -= 1
                if token_entries:
                    token_entries.pop(0)

        def _spend_mana(
            cost: int,
            *,
            via_improvise: bool = False,
            colored_shortfall: int = 0,
        ) -> None:
            nonlocal mana_left, treasure_count, tapped_treasures_this_turn
            if cost <= mana_left:
                rem_fl = cost
                for _fc in ("C", "W", "U", "B", "R", "G", "ANY"):
                    if rem_fl <= 0:
                        break
                    _hv = floating_pool.get(_fc, 0)
                    if _hv > 0:
                        _u = min(rem_fl, _hv)
                        floating_pool[_fc] -= _u
                        if floating_pool[_fc] == 0:
                            del floating_pool[_fc]
                        rem_fl -= _u
                mana_left -= cost
                return
            deficit = cost - mana_left
            floating_pool.clear()
            mana_left = 0
            if via_improvise:
                # Pay only required off-color pips by sacrificing Treasures; tap remaining for generic Improvise!
                sac_needed = min(deficit, max(0, colored_shortfall))
                tap_needed = min(deficit - sac_needed, _spendable_treasures() - sac_needed)
                treasure_count = max(0, treasure_count - sac_needed)
                tapped_treasures_this_turn += max(0, tap_needed)
                rem_def = deficit - sac_needed - max(0, tap_needed)
            else:
                tr_used = min(deficit, treasure_count)
                treasure_count = max(0, treasure_count - tr_used)
                rem_def = deficit - tr_used
            while rem_def > 0:
                sg = next((c for c in hand if c.is_spirit_guide), None)
                if sg is None:
                    break
                hand.remove(sg)
                rem_def -= 1

        def _active_permanents() -> list[Any]:
            return [*battlefield, *[cmdrs[i] for i, on in enumerate(cmdr_on_board) if on]]

        def _nonland_mana_bonus_total() -> int:
            return sum(p.nonland_mana_bonus for p in battlefield) + sum(
                cmdrs[i].nonland_mana_bonus for i, on in enumerate(cmdr_on_board) if on
            )

        def _gain_treasures(base_n: int) -> None:
            nonlocal treasure_count, total_treasures_created, cumulative_drain
            if base_n <= 0:
                return
            bonus_tr = sum(p.bonus_treasure_amount for p in _active_permanents())
            gained = base_n + bonus_tr
            treasure_count += gained
            total_treasures_created += gained
            art_ping = sum(p.ast_artifact_etb_ping for p in _active_permanents() if p.ast_artifact_etb_ping > 0)
            if art_ping > 0:
                dmg_mult = min(3, max([p.ast_damage_multiplier for p in _active_permanents()] or [1]))
                cumulative_drain += art_ping * gained * dmg_mult

        def _matches_subtype(card_obj: Any, sub: str) -> bool:
            return sub == "any" or card_obj.is_changeling or (sub in card_obj.subtypes)

        def _trigger_tap_subtype_treasures(tapped_creats: list[Any]) -> None:
            sub_sources = [p.tap_subtype_treasure for p in _active_permanents() if p.tap_subtype_treasure != ""]
            if not sub_sources or not tapped_creats:
                return
            for cr in tapped_creats:
                cid = id(cr)
                if cid in tapped_dwarf_ids_this_turn:
                    continue
                matched_any = False
                for sub_t in sub_sources:
                    if _matches_subtype(cr, sub_t):
                        _gain_treasures(1)
                        matched_any = True
                if matched_any:
                    tapped_dwarf_ids_this_turn.add(cid)

        def _has_legendary_creature_or_pw() -> bool:
            return any(cmdr_on_board) or any(
                b.is_legendary and (b.is_creature or b.is_planeswalker) for b in battlefield
            )

        def _artifact_count() -> int:
            return (
                sum(1 for p in battlefield if "Artifact" in p.card_types)
                + sum(1 for lnd in lands_in_play if "Artifact" in lnd.card_types)
                + sum(
                    1
                    for i, cm in enumerate(cmdrs)
                    if cmdr_on_board[i] and "Artifact" in cm.card_types
                )
                + sum(1 for _, ts in token_entries if "artifact_token" in ts)
                + treasure_count
                + clue_tokens
                + food_clue_tokens
            )

        def _improvise_free_count() -> int:
            non_mana_arts = sum(
                1
                for p in battlefield
                if p.is_artifact
                and p.rock_net_mana == 0
                and (not p.is_dork or id(p) in summoning_sick)
            ) + sum(
                1
                for i, cm in enumerate(cmdrs)
                if cmdr_on_board[i] and cm.is_artifact and not cm.is_dork
            )
            return max(0, non_mana_arts - improvise_non_mana_used)

        def _granted_improvise_active() -> bool:
            if not has_improvise_granter_in_deck:
                return False
            return any(b.grants_improvise_nonartifact for b in battlefield) or any(
                cm.grants_improvise_nonartifact
                for i, cm in enumerate(cmdrs)
                if cmdr_on_board[i]
            )

        def _effective_affinity_types(card: Any) -> list[str]:
            if not card.affinity_types and not has_aff_granter_in_deck:
                return []
            types_out = list(card.affinity_types)
            if "artifacts" not in types_out and has_aff_granter_in_deck:
                scopes = [b.grants_affinity_artifacts_scope for b in battlefield] + [
                    cm.grants_affinity_artifacts_scope
                    for i, cm in enumerate(cmdrs)
                    if cmdr_on_board[i]
                ]
                for sc in scopes:
                    if (
                        sc == "all"
                        or (sc == "artifact_creature" and card.is_artifact and card.is_creature)
                        or (sc == "creature_planeswalker" and (card.is_creature or card.is_pw_type))
                    ):
                        types_out.append("artifacts")
                        break
            return types_out

        def _affinity_discount_for(card: Any) -> int:
            aff_list = _effective_affinity_types(card)
            if not aff_list:
                return 0
            active_cmdrs = [cm for i, cm in enumerate(cmdrs) if cmdr_on_board[i]]
            total = 0
            for tgt in aff_list:
                if tgt == "artifacts":
                    total += _artifact_count()
                elif tgt == "enchantments":
                    total += (
                        sum(1 for p in battlefield if p.is_enchantment)
                        + sum(1 for lnd in lands_in_play if lnd.is_enchantment)
                        + sum(1 for cm in active_cmdrs if cm.is_enchantment)
                    )
                elif tgt == "creatures":
                    total += (
                        sum(1 for p in battlefield if p.is_creature)
                        + sum(1 for cm in active_cmdrs if cm.is_creature)
                        + tokens_count
                    )
                elif tgt == "tokens":
                    total += tokens_count + treasure_count
                elif tgt == "equipment":
                    total += sum(1 for p in battlefield if "equipment" in p.subtypes)
                elif tgt == "planeswalkers":
                    total += sum(1 for p in battlefield if p.is_pw_type) + sum(
                        1 for cm in active_cmdrs if cm.is_pw_type
                    )
                elif tgt == "historic":
                    total += (
                        sum(1 for p in battlefield if p.is_historic)
                        + sum(1 for lnd in lands_in_play if lnd.is_historic)
                        + sum(1 for cm in active_cmdrs if cm.is_legendary or cm.is_artifact)
                        + treasure_count
                    )
                elif tgt == "outlaws":
                    total += (
                        sum(1 for p in battlefield if p.is_outlaw)
                        + sum(1 for cm in active_cmdrs if cm.is_outlaw)
                        + sum(1 for _, ts in token_entries if ts & _OUTLAW_SUBTYPES)
                    )
                elif tgt.startswith("basic:"):
                    b_sub = tgt.split(":", 1)[1]
                    total += sum(1 for lnd in lands_in_play if b_sub in lnd.basic_types)
                elif tgt.startswith("subtype:"):
                    sub_s = tgt.split(":", 1)[1]
                    total += (
                        sum(1 for p in battlefield if sub_s in p.subtypes)
                        + sum(1 for lnd in lands_in_play if sub_s in lnd.subtypes)
                        + sum(1 for cm in active_cmdrs if sub_s in cm.subtypes)
                        + sum(1 for _, ts in token_entries if sub_s in ts)
                    )
            return total

        def _convoke_state() -> tuple[int, Counter[str]]:
            # Summoning-sick creatures CAN convoke; active non-sick mana dorks already tapped for mana!
            conv_creats = [
                p
                for p in battlefield
                if p.is_creature and not (p.is_dork and id(p) not in summoning_sick)
            ] + [cm for i, cm in enumerate(cmdrs) if cmdr_on_board[i] and cm.is_creature]
            raw_total = len(conv_creats) + tokens_count
            rem_total = max(0, raw_total - convoke_tapped_total)
            raw_colors: Counter[str] = Counter()
            for cr in conv_creats:
                for col in cr.card_colors:
                    raw_colors[col] += 1
            for t_cols, _ in token_entries:
                for col in t_cols:
                    raw_colors[col] += 1
            rem_colors: Counter[str] = Counter()
            for col in ("W", "U", "B", "R", "G"):
                rem_colors[col] = min(
                    rem_total,
                    max(0, raw_colors[col] - convoke_tapped_by_color[col]),
                )
            return rem_total, rem_colors

        def _cost_reductions_map() -> dict[str, int]:
            if not has_cost_reducer_in_deck:
                return _EMPTY_COST_REDUCTIONS
            reds: dict[str, int] | None = None
            for perm in battlefield:
                if perm.cost_reducer_amount > 0 or perm.token_spell_cost_reduction:
                    if reds is None:
                        reds = {
                            "all": 0,
                            "instant_sorcery": 0,
                            "creature": 0,
                            "artifact": 0,
                            "enchantment": 0,
                        }
                    if perm.cost_reducer_amount > 0 and perm.cost_reducer_scope in reds:
                        reds[perm.cost_reducer_scope] += perm.cost_reducer_amount
                    if perm.token_spell_cost_reduction:
                        reds["instant_sorcery"] += tokens_count
            if eot_extra_token_reducers > 0:
                if reds is None:
                    reds = {
                        "all": 0,
                        "instant_sorcery": 0,
                        "creature": 0,
                        "artifact": 0,
                        "enchantment": 0,
                    }
                reds["instant_sorcery"] += eot_extra_token_reducers * tokens_count
            for idx, cm in enumerate(cmdrs):
                on_or_em = cmdr_on_board[idx] or cm.has_eminence
                if on_or_em and cm.cost_reducer_amount > 0 and cm.cost_reducer_scope in (
                    "all", "instant_sorcery", "creature", "artifact", "enchantment"
                ):
                    if reds is None:
                        reds = {
                            "all": 0,
                            "instant_sorcery": 0,
                            "creature": 0,
                            "artifact": 0,
                            "enchantment": 0,
                        }
                    reds[cm.cost_reducer_scope] += cm.cost_reducer_amount
                if cmdr_on_board[idx] and cm.token_spell_cost_reduction:
                    if reds is None:
                        reds = {
                            "all": 0,
                            "instant_sorcery": 0,
                            "creature": 0,
                            "artifact": 0,
                            "enchantment": 0,
                        }
                    reds["instant_sorcery"] += tokens_count
            return reds if reds is not None else _EMPTY_COST_REDUCTIONS

        def _card_cost_and_payable(
            card: Any,
            color_sources: Counter[str],
            *,
            commander_casts: int = 0,
            opp_turn_discount: int = 0,
            allow_pitch: bool = False,
            use_cmdr_cheat: bool = False,
            override_base_cost: int | None = None,
            include_buyback: bool = False,
        ) -> tuple[int, bool]:
            any_cmdr_on = any(cmdr_on_board)
            if card.has_convoke and has_convoke_in_deck:
                conv_total, conv_cols = _convoke_state()
            else:
                conv_total, conv_cols = 0, None
            check_imp = card.has_improvise or (not card.is_artifact and has_improvise_granter_in_deck)
            granted_imp = _granted_improvise_active() if check_imp else False
            imp_free = _improvise_free_count() if (card.has_improvise or (granted_imp and not card.is_artifact)) else 0
            eff_cost = _effective_cast_cost(
                card,
                len(graveyard) if card.has_delve else 0,
                commander_casts=commander_casts,
                commander_on_board=any_cmdr_on,
                opp_turn_discount=opp_turn_discount,
                cost_reductions=_cost_reductions_map(),
                affinity_discount=_affinity_discount_for(card),
                improvise_free_artifacts=imp_free,
                granted_improvise=granted_imp,
                untapped_bodies=conv_total,
                convoke_colors=conv_cols,
                can_pitch_free=allow_pitch,
                use_cmdr_cheat=use_cmdr_cheat,
                override_base_cost=override_base_cost,
                include_buyback=include_buyback,
            )
            can_pips = _can_pay_pips(
                card,
                color_sources,
                treasure_count=_spendable_treasures() + _spendable_spirit_guides(),
                commander_on_board=any_cmdr_on,
                allow_pitch=allow_pitch,
                convoke_total=conv_total,
                convoke_colors=conv_cols,
            )
            if can_pips and floating_pool:
                fl_total = sum(floating_pool.values())
                if fl_total > 0:
                    board_avail = max(0, mana_left - fl_total)
                    usable_fl = 0
                    leftover_spec_fl = 0
                    total_card_pips = 0
                    for _col in ("W", "U", "B", "R", "G", "C"):
                        _need = card.pip_counts.get(_col, 0)
                        total_card_pips += _need
                        _have = floating_pool.get(_col, 0)
                        _m = min(_have, _need)
                        usable_fl += _m
                        leftover_spec_fl += _have - _m
                    gen_of_cost = max(0, eff_cost - total_card_pips)
                    eff_usable = (
                        board_avail
                        + usable_fl
                        + min(leftover_spec_fl, gen_of_cost)
                        + floating_pool.get("ANY", 0)
                        + _spendable_treasures()
                        + _spendable_spirit_guides()
                    )
                    if eff_cost > eff_usable:
                        can_pips = False
            return eff_cost, can_pips

        def _pay_for_card(
            card: Any,
            color_sources: Counter[str],
            *,
            commander_casts: int = 0,
            opp_turn_discount: int = 0,
            allow_pitch: bool = False,
            use_cmdr_cheat: bool = False,
            override_base_cost: int | None = None,
        ) -> None:
            nonlocal improvise_non_mana_used, convoke_tapped_total
            any_cmdr_on = any(cmdr_on_board)
            if use_cmdr_cheat and card.is_commander and card.cmdr_cheat_cost > 0:
                _spend_mana(card.cmdr_cheat_cost)
                return
            if (card.free_with_commander and any_cmdr_on) or (card.alt_free_pitch and allow_pitch):
                return

            reds = _cost_reductions_map()
            aff_red = _affinity_discount_for(card)
            via_imp = card.has_improvise or (not card.is_artifact and _granted_improvise_active())
            imp_free = _improvise_free_count() if via_imp else 0
            if card.has_convoke:
                conv_total, conv_cols = _convoke_state()
            else:
                conv_total, conv_cols = 0, None

            eff_cost = _effective_cast_cost(
                card,
                len(graveyard) if card.has_delve else 0,
                commander_casts=commander_casts,
                commander_on_board=any_cmdr_on,
                opp_turn_discount=opp_turn_discount,
                cost_reductions=reds,
                affinity_discount=aff_red,
                improvise_free_artifacts=imp_free,
                granted_improvise=via_imp and not card.has_improvise,
                untapped_bodies=conv_total,
                convoke_colors=conv_cols,
                can_pitch_free=allow_pitch,
                use_cmdr_cheat=use_cmdr_cheat,
                override_base_cost=override_base_cost,
            )

            base_gen = (
                max(0, override_base_cost - card.colored_pips)
                if override_base_cost is not None
                else card.generic_mana + (2 * commander_casts if card.is_commander else 0)
            )
            red_amt = opp_turn_discount + aff_red + (3 if card.has_undaunted else 0)
            if reds:
                red_amt += reds["all"] + (reds["instant_sorcery"] if card.is_instant_or_sorcery else 0)
                if card.is_creature:
                    red_amt += reds["creature"]
                if card.is_artifact:
                    red_amt += reds["artifact"]
                if card.is_enchantment:
                    red_amt += reds["enchantment"]
            gen_after_red = max(0, base_gen - red_amt)
            if via_imp:
                imp_used = min(gen_after_red, imp_free)
                improvise_non_mana_used += imp_used
                gen_after_red -= imp_used

            if card.has_convoke and conv_cols is not None:
                _, unpaid, tapped_bodies, tapped_cols = _compute_convoke_plan(
                    card, gen_after_red, conv_total, conv_cols
                )
                convoke_tapped_total += tapped_bodies
                for col, cnt in tapped_cols.items():
                    convoke_tapped_by_color[col] += cnt
                shortfall = sum(
                    max(0, need - color_sources[col])
                    for col, need in unpaid.items()
                    if col in ("W", "U", "B", "R", "G")
                )
            else:
                if card.has_delve and not use_cmdr_cheat:
                    _consume_delve(min(gen_after_red, len(graveyard)))
                shortfall = sum(
                    max(0, need - color_sources[col])
                    for col, need in card.pip_counts.items()
                    if col in ("W", "U", "B", "R", "G")
                )

            _spend_mana(eff_cost, via_improvise=via_imp, colored_shortfall=shortfall)

        def _on_creature_dies(is_token: bool) -> None:
            nonlocal cumulative_drain
            d_mult = max([b.ast_dies_multiplier for b in _active_permanents()] or [1])
            for perm in battlefield:
                total_drain = perm.dies_drain + perm.ast_dies_drain
                if total_drain > 0:
                    cumulative_drain += total_drain * d_mult
                if perm.dies_draw:
                    _draw(d_mult)
            for i, cm in enumerate(cmdrs):
                if cmdr_on_board[i]:
                    total_drain = cm.dies_drain + cm.ast_dies_drain
                    if total_drain > 0:
                        cumulative_drain += total_drain * d_mult
                    if cm.dies_draw:
                        _draw(d_mult)

        def _on_cards_leave_gy(removed: list[Any]) -> None:
            nonlocal bonus_board_power, clue_tokens, cumulative_drain
            if not removed:
                return
            had_creat = any(c.is_creature for c in removed)
            n_creats = sum(1 for c in removed if c.is_creature)
            for perm in list(battlefield):
                if perm.leave_gy_tokens > 0 and (not perm.leave_gy_creature_only or had_creat):
                    _add_tokens(perm.leave_gy_tokens, perm.spawned_token_colors, perm.tok_subs_frozen)
                if perm.leave_gy_investigate and (not perm.leave_gy_creature_only or had_creat):
                    clue_tokens += 1
                if perm.leave_gy_counters and (not perm.leave_gy_creature_only or had_creat):
                    bonus_board_power += max(1, tokens_count) if perm.leave_gy_tokens > 0 else 1
                if perm.gy_creature_leave_ping and n_creats > 0:
                    cumulative_drain += n_creats

        def _on_gy_creature_returns() -> None:
            amalgams = [g for g in graveyard if g.gy_return_on_gy_creature]
            if not amalgams:
                return
            for am in amalgams:
                graveyard.remove(am)
                battlefield.append(am)
                summoning_sick.add(id(am))
                _resolve_etb(am)
            _on_cards_leave_gy(amalgams)

        def _trigger_lifegain(amount: int) -> None:
            nonlocal life_gained_this_turn
            if amount <= 0:
                return
            life_gained_this_turn += amount
            ghouls = [
                g
                for g in graveyard
                if g.gy_return_on_lifegain > 0 and life_gained_this_turn >= g.gy_return_on_lifegain
            ]
            if ghouls:
                for gh in ghouls:
                    graveyard.remove(gh)
                    battlefield.append(gh)
                    summoning_sick.add(id(gh))
                    _resolve_etb(gh)
                _on_gy_creature_returns()
                _on_cards_leave_gy(ghouls)

        def _return_gy_land_to_bf() -> None:
            nonlocal tapped_mana_this_turn
            gy_lnds = [g for g in graveyard if g.is_land]
            if not gy_lnds:
                return
            chosen = max(
                gy_lnds,
                key=lambda g: (0 if g.is_fetchland else 1, g.land_mana_amount, len(g.produced_mana)),
            )
            graveyard.remove(chosen)
            lands_in_play.append(chosen)
            tapped_mana_this_turn += chosen.land_mana_amount
            _trigger_landfall()
            _on_cards_leave_gy([chosen])

        def _trigger_landfall() -> None:
            nonlocal treasure_count, total_treasures_created
            sources = list(battlefield) + [cm for i, cm in enumerate(cmdrs) if cmdr_on_board[i]]
            for src in sources:
                if src.landfall_draw:
                    _draw(1)
                if src.landfall_tokens:
                    _add_tokens(1, src.spawned_token_colors, src.tok_subs_frozen)
                if src.landfall_mana_or_treasure:
                    treasure_count += 1
                    total_treasures_created += 1
            bg_cands = [g for g in graveyard if g.gy_return_on_landfall]
            if bg_cands:
                for bg in bg_cands:
                    graveyard.remove(bg)
                    battlefield.append(bg)
                    summoning_sick.add(id(bg))
                    _resolve_etb(bg)
                _on_gy_creature_returns()
                _on_cards_leave_gy(bg_cands)

        def _pull_land_from_library(
            *, basic_only: bool, want_surveil: bool = False, prefer_tapped: bool = True
        ) -> Any | None:
            candidates = [
                (i, c)
                for i, c in enumerate(library)
                if c.is_land
                and (not basic_only or c.is_basic)
                and (not want_surveil or c.surveil_land)
                and not c.is_fetchland
            ]
            if not candidates and not basic_only:
                candidates = [
                    (i, c)
                    for i, c in enumerate(library)
                    if c.is_land and bool(c.basic_types)
                ]
            if not candidates:
                return None
            if want_surveil:
                chosen_idx = candidates[0][0]
            else:
                chosen_idx = min(
                    candidates,
                    key=lambda ic: (
                        0 if (prefer_tapped and ic[1].etb_tapped != "always") else 1,
                        0 if ic[1].basic_types else 1,
                    ),
                )[0]
            return _lib_pop_at(chosen_idx)

        def _creature_tap_mana_count() -> int:
            has_tap_grant = any(
                b.grants_creatures_tap_mana and (b.class_level2_cost == 0 or class_levels.get(id(b), 1) >= 2)
                for b in battlefield
            ) or any(
                cmdr_on_board[i] and cmdrs[i].grants_creatures_tap_mana
                for i in range(len(cmdrs))
            )
            if not has_tap_grant:
                if any(b.tokens_tap_for_mana for b in battlefield) or any(
                    cmdr_on_board[i] and cmdrs[i].tokens_tap_for_mana for i in range(len(cmdrs))
                ):
                    return max(0, tokens_count - summoning_sick_tokens)
                return 0
            non_dork_creats = sum(
                1
                for p in battlefield
                if p.is_creature and not p.is_dork and id(p) not in summoning_sick
            )
            ready_cmdrs = sum(
                1
                for i, on in enumerate(cmdr_on_board)
                if on and cmdrs[i].is_creature and not cmdrs[i].is_dork and cmdr_entered_turn[i] < turn
            )
            ready_tokens = max(0, tokens_count - summoning_sick_tokens)
            return non_dork_creats + ready_cmdrs + ready_tokens

        def _color_sources_for_turn() -> Counter[str]:
            sources: Counter[str] = Counter()
            urborg_on = any(c.is_urborg for c in lands_in_play)
            yavimaya_on = any(c.is_yavimaya for c in lands_in_play)
            has_swamp = any("Swamp" in c.basic_types for c in lands_in_play) or urborg_on
            for lnd in lands_in_play:
                if lnd.is_cabal_coffers:
                    swamp_cnt = (
                        len(lands_in_play)
                        if urborg_on
                        else sum(1 for c in lands_in_play if "Swamp" in c.basic_types)
                    )
                    if swamp_cnt >= 3 or urborg_on:
                        sources["B"] += max(1 if urborg_on else 0, swamp_cnt - 2)
                    continue
                if lnd.is_signet_filter_land and len(lands_in_play) <= 1:
                    continue
                if lnd.requires_five_lands and len(lands_in_play) < 5:
                    continue
                if lnd.requires_swamp_for_color and not has_swamp:
                    sources["C"] += 1
                    continue
                for col in lnd.produced_mana:
                    sources[col] += 1
                if urborg_on and "B" not in lnd.produced_mana:
                    sources["B"] += 1
                if yavimaya_on and "G" not in lnd.produced_mana:
                    sources["G"] += 1

            has_any_body = (
                tokens_count > 0
                or any(p.is_creature for p in battlefield)
                or any(on and cmdrs[i].is_creature for i, on in enumerate(cmdr_on_board))
            )
            for d in battlefield:
                if d.is_dork and id(d) not in summoning_sick:
                    for col in d.produced_mana:
                        sources[col] += 1
            for i, cm in enumerate(cmdrs):
                if cmdr_on_board[i] and cm.is_dork and cmdr_entered_turn[i] < turn:
                    for col in cm.produced_mana:
                        sources[col] += 1
            for perm in battlefield:
                if (
                    (
                        perm.rock_net_mana > 0
                        and (not perm.mox_metalcraft or _artifact_count() >= 3)
                        and (not perm.mox_requires_legendary or _has_legendary_creature_or_pw())
                    )
                    or perm.is_land_aura
                    or (perm.tap_creature_for_mana and has_any_body)
                    or (perm.tap_two_artifacts_for_mana and (food_clue_tokens + clue_tokens) >= 2)
                ):
                    for col in perm.produced_mana:
                        sources[col] += 1
            for lnd in lands_in_play:
                if lnd.tap_creature_for_mana and has_any_body:
                    for col in ("W", "U", "B", "R", "G"):
                        sources[col] += 1
            any_col_swarm = _creature_tap_mana_count() + attack_charge_mana_this_turn
            if any_col_swarm > 0:
                for col in ("W", "U", "B", "R", "G"):
                    sources[col] += any_col_swarm
            if has_spirit_guide_in_deck:
                for sg in hand:
                    if sg.is_spirit_guide:
                        for col in sg.produced_mana:
                            sources[col] += 1
            return sources

        def _available_mana_for_turn() -> int:
            nonlocal tapped_mana_this_turn
            cmdr_count_on = sum(1 for on in cmdr_on_board if on)
            active_cmdrs = [cm for i, cm in enumerate(cmdrs) if cmdr_on_board[i]]
            land_yields = [
                _land_mana_yield(
                    lnd,
                    lands_in_play=lands_in_play,
                    battlefield=battlefield,
                    commander_on_board_count=cmdr_count_on,
                    tokens_count=tokens_count,
                    active_commanders=active_cmdrs,
                    dominant_color=dominant_color,
                    turn_land_doublers=turn_doublers_active,
                )
                for lnd in lands_in_play
            ]
            land_mana = max(0, sum(land_yields) - tapped_mana_this_turn)
            extra = 0
            nl_bonus = _nonland_mana_bonus_total()
            colors_on_board: set[str] = set()
            for perm in battlefield:
                colors_on_board.update(c for c in ("W", "U", "B", "R", "G") if c in perm.pip_counts)
            for idx, cm in enumerate(cmdrs):
                if cmdr_on_board[idx]:
                    colors_on_board.update(c for c in ("W", "U", "B", "R", "G") if c in cm.pip_counts)

            active_dorks = [d for d in battlefield if d.is_dork and id(d) not in summoning_sick] + [
                cm
                for i, cm in enumerate(cmdrs)
                if cmdr_on_board[i] and cm.is_dork and cmdr_entered_turn[i] < turn
            ]
            for d in active_dorks:
                if d.is_bloom_tender:
                    extra += max(1, len(colors_on_board)) + nl_bonus
                elif d.is_deathrite:
                    has_gy_land = any(g.is_land for g in graveyard) or turn >= 2
                    extra += (1 + nl_bonus) if has_gy_land else 0
                else:
                    extra += d.dork_mana + nl_bonus
            if active_dorks:
                for p in battlefield:
                    if p.copies_creature_abilities and id(p) not in summoning_sick and not p.is_dork:
                        extra += 1 + nl_bonus
            swarm_taps = _creature_tap_mana_count()
            extra += swarm_taps * (1 + nl_bonus)
            for rock in battlefield:
                if (
                    rock.rock_net_mana > 0
                    and (not rock.mox_metalcraft or _artifact_count() >= 3)
                    and (not rock.mox_requires_legendary or _has_legendary_creature_or_pw())
                ):
                    extra += rock.rock_net_mana + nl_bonus
            tap_enablers = sum(1 for p in battlefield if p.tap_creature_for_mana and not p.is_land)
            if tap_enablers > 0 and swarm_taps == 0:
                tap_fodder = (
                    sum(1 for p in battlefield if p.is_creature and not (p.is_dork and id(p) not in summoning_sick))
                    + sum(1 for i, cm in enumerate(cmdrs) if cmdr_on_board[i] and cm.is_creature and not (cm.is_dork and cmdr_entered_turn[i] < turn))
                    + tokens_count
                )
                extra += min(tap_enablers, tap_fodder) * (1 + nl_bonus)
            if any(p.tap_two_artifacts_for_mana for p in [*battlefield, *active_cmdrs]):
                extra += ((food_clue_tokens + clue_tokens) // 2) * (1 + nl_bonus)
            if land_yields and any(p.untaps_power_lands for p in [*battlefield, *active_cmdrs]):
                max_ly = max(land_yields)
                if max_ly >= 3:
                    extra += max_ly - 2
            for aura in battlefield:
                if aura.is_land_aura and lands_in_play:
                    extra += 1
            extra += growing_mana_counters
            return land_mana + extra

        def _play_land_drop(chosen_land: CardProfile, *, from_gy: bool = False) -> None:
            nonlocal tapped_mana_this_turn, life_total
            tapped_on_entry = _land_enters_tapped(chosen_land, lands_in_play, hand)
            if from_gy:
                graveyard.remove(chosen_land)
                _on_cards_leave_gy([chosen_land])
            else:
                hand.remove(chosen_land)

            if chosen_land.is_fetchland:
                life_total -= 1
                graveyard.append(chosen_land)
                has_surveil_in_lib = any(c.surveil_land for c in library)
                has_untapped_target = any(
                    c.is_land
                    and not c.surveil_land
                    and not c.is_fetchland
                    and c.etb_tapped != "always"
                    and bool(c.basic_types)
                    for c in library
                )
                proj_untapped_mana = _available_mana_for_turn() + 1
                proj_gy = len(graveyard) + 1
                can_cast_cmdr_untapped = (
                    not cmdr_on_board[0]
                    and proj_untapped_mana >= _effective_cast_cost(cmdrs[0], proj_gy, commander_casts=cmdr_casts[0])
                )
                need_t1_mana = turn == 1 and any(
                    c.cmc == 1 and not c.is_land and not c.is_mdfc_land for c in hand
                )
                need_turn_mana = turn >= 2 and (
                    can_cast_cmdr_untapped
                    or any(
                        not c.is_land
                        and not c.has_x_cost
                        and c.cmc <= proj_untapped_mana
                        and _effective_cast_cost(c, proj_gy) == proj_untapped_mana
                        for c in hand
                    )
                )
                use_surveil = has_surveil_in_lib and not (
                    has_untapped_target and (need_t1_mana or need_turn_mana)
                )
                fetched = _pull_land_from_library(basic_only=False, want_surveil=use_surveil)
                _shuffle_library()
                if fetched is not None:
                    was_tapped = fetched.etb_tapped == "always" or _land_enters_tapped(
                        fetched, lands_in_play, hand
                    )
                    lands_in_play.append(fetched)
                    if was_tapped:
                        tapped_mana_this_turn += 1
                    _trigger_landfall()
                    if fetched.surveil_land:
                        _mill(1)
                    if fetched.etb_gy_spell_to_top and not was_tapped:
                        gy_spells = [
                            g
                            for g in graveyard
                            if g.is_instant_or_sorcery
                            and (g.is_interaction or g.tutor_target != "none" or g.draw_burst >= 2 or g.is_reanimate)
                        ]
                        if gy_spells:
                            top_sp = max(
                                gy_spells,
                                key=lambda g: (
                                    2 if g.tutor_target != "none" else (1 if g.is_interaction else 0),
                                    -g.cmc,
                                ),
                            )
                            graveyard.remove(top_sp)
                            _on_cards_leave_gy([top_sp])
                            library.appendleft(top_sp)
            else:
                if chosen_land.is_bounceland and lands_in_play:
                    ret_idx = next(
                        (i for i, lnd in enumerate(lands_in_play) if not lnd.is_bounceland),
                        0,
                    )
                    bounced = lands_in_play.pop(ret_idx)
                    hand.append(bounced)
                lands_in_play.append(chosen_land)
                if chosen_land.is_construct_saga or chosen_land.saga_artifact_tutor:
                    saga_entered_turn[id(chosen_land)] = turn
                if tapped_on_entry:
                    tapped_mana_this_turn += chosen_land.land_mana_amount
                _trigger_landfall()
                if chosen_land.surveil_land:
                    _mill(1)
                if chosen_land.etb_gy_spell_to_top and not tapped_on_entry:
                    gy_spells = [
                        g
                        for g in graveyard
                        if g.is_instant_or_sorcery
                        and (g.is_interaction or g.tutor_target != "none" or g.draw_burst >= 2 or g.is_reanimate)
                    ]
                    if gy_spells:
                        top_sp = max(
                            gy_spells,
                            key=lambda g: (
                                2 if g.tutor_target != "none" else (1 if g.is_interaction else 0),
                                -g.cmc,
                            ),
                        )
                        graveyard.remove(top_sp)
                        _on_cards_leave_gy([top_sp])
                        library.appendleft(top_sp)

        def _tuck_hand_cards_to_top(max_tuck: int, *, exact_count: bool = False) -> int:
            if max_tuck <= 0 or not hand:
                return 0
            avail_est = mana_left + _spendable_treasures() + _spendable_spirit_guides()
            can_poly_this_turn = (
                tokens_count > 0
                or any(
                    c.creates_tokens_on_cast > 0 and c.cmc <= avail_est
                    for c in hand
                )
            ) and (
                any(
                    c.is_polymorph_spell and c.cmc <= avail_est
                    for c in hand
                )
                or any(
                    cm.pw_polymorph_cost > 0
                    and cmdr_on_board[i]
                    and cmdr_loyalty[i] >= cm.pw_polymorph_cost
                    and cmdr_pw_activated_turn[i] < turn
                    for i, cm in enumerate(cmdrs)
                )
                or any(
                    perm.activated_polymorph_cost > 0
                    and poly_art_used_turn.get(id(perm), 0) < turn
                    and perm.activated_polymorph_cost <= avail_est
                    for perm in battlefield
                )
            )

            def _is_boss(c: CardProfile) -> bool:
                return c.is_boss_creature or c.is_boss_planeswalker

            if exact_count:
                # Brainstorm-style: must put back min(max_tuck, len(hand)) cards
                seen_lands = 0
                scored: list[tuple[tuple[int, float, int], CardProfile]] = []
                for idx, c in enumerate(hand):
                    is_excess_land = False
                    if c.is_land or c.is_mdfc_land:
                        seen_lands += 1
                        is_excess_land = seen_lands > (0 if len(lands_in_play) >= 5 else 1)
                    if _is_boss(c) and (is_poly_deck or c.cmc > avail_est + 2):
                        prio = 5
                    elif is_excess_land:
                        prio = 4
                    elif c.cmc >= 4 and not c.is_polymorph_spell and not c.is_free_interaction and not c.draw_engine:
                        prio = 3
                    elif c.is_land or c.is_mdfc_land:
                        prio = 2
                    elif c.is_polymorph_spell or c.is_free_interaction or c.tutor_target != "none" or c.draw_engine:
                        prio = 0
                    else:
                        prio = 1
                    scored.append(((prio, c.cmc, idx), c))
                scored.sort(key=lambda item: item[0], reverse=True)
                tucked = [c for _, c in scored[: min(max_tuck, len(hand))]]
                for c in tucked:
                    hand.remove(c)
            else:
                # Scroll Rack-style: selectively swap stranded bosses, excess lands, and clunky/redundant cards
                tucked = []
                # 1. Stranded bosses
                for c in list(hand):
                    if _is_boss(c) and (is_poly_deck or c.cmc > avail_est + 2):
                        tucked.append(c)
                # 2. Excess lands beyond 1 (or all lands if >= 5 lands in play)
                keep_lands = 0 if len(lands_in_play) >= 5 else 1
                kept_l = 0
                for c in list(hand):
                    if c in tucked:
                        continue
                    if c.is_land or c.is_mdfc_land:
                        kept_l += 1
                        if kept_l > keep_lands:
                            tucked.append(c)
                # 3. Uncastable >=4 MV non-essential cards
                for c in list(hand):
                    if c in tucked:
                        continue
                    if (
                        c.cmc >= 4
                        and c.cmc > avail_est
                        and not c.is_polymorph_spell
                        and not c.is_free_interaction
                        and not c.draw_engine
                    ):
                        tucked.append(c)
                # 4. If lacking polymorph/tutor and still digging, swap up to 2 low-impact fillers
                have_poly_or_tutor = any(
                    c.is_polymorph_spell or c.tutor_target != "none"
                    for c in hand
                    if c not in tucked
                )
                if not have_poly_or_tutor:
                    need_fodder = is_poly_deck and tokens_count == 0
                    kept_fodder = False
                    for c in list(hand):
                        if c in tucked or len(tucked) >= max_tuck:
                            continue
                        is_fodder = c.creates_tokens_on_cast > 0 or c.upkeep_tokens > 0
                        if need_fodder and is_fodder and not kept_fodder:
                            kept_fodder = True
                            continue
                        if (
                            not c.is_land
                            and not c.is_mdfc_land
                            and not c.is_free_interaction
                            and not c.draw_engine
                            and c.rock_net_mana == 0
                            and c.rock_burst_mana == 0
                        ):
                            tucked.append(c)
                tucked = tucked[: min(max_tuck, len(library), len(hand))]
                if not tucked:
                    return 0
                for c in tucked:
                    hand.remove(c)
                _draw(len(tucked))

            bosses = [c for c in tucked if _is_boss(c)]
            others = [c for c in tucked if not _is_boss(c)]
            top_slice = (bosses + others) if can_poly_this_turn else (others + bosses)
            library.extendleft(reversed(top_slice))
            return len(tucked)

        def _activate_scroll_rack(rack: CardProfile) -> bool:
            if not library or not hand:
                return False
            if mana_left + _spendable_treasures() < rack.topdeck_swap_cost:
                return False
            swapped = _tuck_hand_cards_to_top(4, exact_count=False)
            if swapped <= 0:
                return False
            _spend_mana(rack.topdeck_swap_cost)
            rack_used_turn[id(rack)] = turn
            return True

        def _has_stack_or_board_protection(perm: CardProfile | None = None) -> bool:
            return bool(
                silence_active_this_turn
                or (perm is not None and perm.has_intrinsic_self_protection)
                or any(
                    b is not perm and (b.grants_protection_or_silence or b.ast_board_protection)
                    for b in battlefield
                )
                or any(
                    c.grants_protection_or_silence
                    or (
                        c.interaction_kind
                        in ("any_counter", "noncreature_counter", "redirect_or_veil")
                        and (
                            c.is_free_interaction
                            or mana_left + _spendable_treasures() >= int(c.cmc)
                        )
                    )
                    for c in hand
                )
            )

        def _opp_hand_ratio() -> float:
            return min(1.15, sum(opp_hands) / 21.0)

        def _spend_opp_cards(n: int = 1, *, each_opp: bool = False) -> None:
            if n <= 0:
                return
            if each_opp:
                for oi in range(3):
                    opp_hands[oi] = max(0, opp_hands[oi] - n)
                return
            for _ in range(n):
                best_i = max(range(3), key=lambda oi: opp_hands[oi])
                if opp_hands[best_i] <= 0:
                    break
                opp_hands[best_i] -= 1

        def _maybe_remove_haymaker(perm: CardProfile) -> bool:
            if prof.unprotected_haymaker_removal_prob <= 0 or perm.cmc < 4:
                return False
            if not (
                perm.game_changer
                or perm.is_wincon
                or perm.is_boss_creature
                or perm.is_boss_planeswalker
            ):
                return False
            has_prot = _has_stack_or_board_protection(perm)
            p_rem = (
                prof.protected_haymaker_removal_prob
                if has_prot
                else prof.unprotected_haymaker_removal_prob
            ) * _opp_hand_ratio()
            if perm in battlefield and rng.random() < p_rem:
                _spend_opp_cards(1)
                battlefield.remove(perm)
                graveyard.append(perm)
                summoning_sick.discard(id(perm))
                return True
            return False

        def _execute_polymorph(
            hits_count: int,
            *,
            allow_artifact: bool = False,
            allow_pw: bool = False,
            sacrifice_fodder: bool = True,
            is_single_target: bool = False,
        ) -> bool:
            nonlocal tokens_count, cards_seen
            if sacrifice_fodder:
                if (
                    is_single_target
                    and not allow_artifact
                    and tokens_count == 1
                    and prof.unprotected_haymaker_removal_prob > 0
                    and not _has_stack_or_board_protection()
                    and rng.random() < (prof.unprotected_haymaker_removal_prob * 0.5 * _opp_hand_ratio())
                ):
                    _spend_opp_cards(1)
                    _remove_tokens(1)
                    _on_creature_dies(is_token=True)
                    return False
                if tokens_count > 0:
                    _remove_tokens(1)
                elif allow_artifact:
                    cheap_art = next(
                        (
                            p
                            for p in battlefield
                            if p.is_artifact and not p.is_wincon and not p.is_stax_piece and p.cmc <= 2
                        ),
                        None,
                    )
                    if cheap_art is None:
                        return False
                    battlefield.remove(cheap_art)
                    graveyard.append(cheap_art)
                else:
                    return False

            def _is_poly_hit(cand: Any) -> bool:
                return bool(
                    cand.is_creature
                    or (allow_pw and cand.is_planeswalker)
                    or (allow_artifact and cand.is_artifact and not cand.is_land)
                )

            revealed_bottom: list[Any] = []
            hits: list[Any] = []
            while library and len(hits) < hits_count:
                top_c = library.popleft()
                cards_seen += 1
                if _is_poly_hit(top_c):
                    hits.append(top_c)
                else:
                    revealed_bottom.append(top_c)
            if revealed_bottom:
                library.extend(revealed_bottom)
            for hit in hits:
                battlefield.append(hit)
                if hit.is_creature:
                    summoning_sick.add(id(hit))
                _resolve_etb(hit)
                _maybe_remove_haymaker(hit)
            return bool(hits)

        def _activate_pw_commander(idx: int) -> bool:
            nonlocal commander_events_by_t6
            cm = cmdrs[idx]
            if not cmdr_on_board[idx] or not cm.is_planeswalker or cmdr_pw_activated_turn[idx] >= turn:
                return False

            def _has_poly_target() -> bool:
                return any(
                    c.is_creature or (cm.polymorph_allows_planeswalker and c.is_planeswalker)
                    for c in library
                )

            # Use -N Polymorph immediately when tokens/fodder and library hits are available!
            if (
                cm.pw_polymorph_cost > 0
                and cmdr_loyalty[idx] >= cm.pw_polymorph_cost
                and tokens_count > 0
                and _has_poly_target()
            ):
                cmdr_loyalty[idx] -= cm.pw_polymorph_cost
                cmdr_pw_activated_turn[idx] = turn
                commander_events_by_t6 += 1
                _execute_polymorph(1, allow_artifact=False, allow_pw=cm.polymorph_allows_planeswalker)
                if cmdr_loyalty[idx] <= 0:
                    cmdr_on_board[idx] = False
                return True

            if cm.pw_plus_draw > 0 or cm.pw_plus_tokens > 0:
                cmdr_loyalty[idx] += max(1, cm.pw_plus_loyalty)
                cmdr_pw_activated_turn[idx] = turn
                commander_events_by_t6 += 1
                if cm.pw_plus_draw > 0:
                    _draw(cm.pw_plus_draw)
                    if cm.pw_tucks_from_hand and hand:
                        # Prefer tucking stranded Polymorph bombs back into library!
                        boss_in_hand = [
                            c for c in hand if c.is_boss_creature or c.is_boss_planeswalker
                        ]
                        if boss_in_hand:
                            tuck = boss_in_hand[0]
                        else:
                            extra_lands = [c for c in hand if c.is_land]
                            if len(extra_lands) >= 2:
                                tuck = extra_lands[-1]
                            else:
                                tuck = max(
                                    hand,
                                    key=lambda c: (0 if c.is_interaction else 1, c.cmc),
                                )
                        hand.remove(tuck)
                        library.append(tuck)
                if cm.pw_plus_tokens > 0:
                    _add_tokens(cm.pw_plus_tokens, cm.spawned_token_colors, cm.tok_subs_frozen)
                return True
            return False

        def _resolve_etb(perm: Any) -> None:
            nonlocal basic_fails_total, cumulative_drain, tapped_mana_this_turn, life_total, mana_left, postcombat_draw_used_turn
            mult = max([max(b.etb_multiplier, b.ast_etb_multiplier) for b in _active_permanents()] or [1])
            if perm.is_creature:
                ping_sum = sum(
                    b.ast_etb_ping for b in _active_permanents() if b.ast_etb_ping > 0 and b is not perm
                )
                if ping_sum > 0:
                    cumulative_drain += ping_sum * mult
                if any(b.lifegain_on_creature_etb for b in _active_permanents() if b is not perm):
                    lg_c = max(1, perm.power) * mult
                    life_total += lg_c
                    _trigger_lifegain(lg_c)
            if perm.ast_blink_value > 0 and perm.flicker_per_turn == 0:
                blink_cands = [
                    p
                    for p in battlefield
                    if p is not perm
                    and (p.etb_draw > 0 or p.etb_ramp > 0 or p.creates_treasures_on_cast > 0 or p.ast_etb_ping > 0)
                ]
                if blink_cands:
                    b_best = max(blink_cands, key=lambda p: (p.etb_draw, p.etb_ramp, p.creates_treasures_on_cast, p.ast_etb_ping))
                    _resolve_etb(b_best)
            if perm.etb_untaps_lands > 0 and lands_in_play:
                ly_sorted = sorted(
                    (
                        _land_mana_yield(
                            lnd,
                            lands_in_play=lands_in_play,
                            battlefield=battlefield,
                            commander_on_board_count=sum(1 for on in cmdr_on_board if on),
                            tokens_count=tokens_count,
                            active_commanders=[cm for i, cm in enumerate(cmdrs) if cmdr_on_board[i]],
                            dominant_color=dominant_color,
                            turn_land_doublers=turn_doublers_active,
                        )
                        for lnd in lands_in_play
                    ),
                    reverse=True,
                )
                mana_left += sum(ly_sorted[: perm.etb_untaps_lands]) * mult
            if perm.combat_draw_per_opponent and attackers > 0 and postcombat_draw_used_turn < turn and life_total > 6:
                n_opp_hit = min(3, attackers)
                life_total -= n_opp_hit
                _draw(n_opp_hit)
                postcombat_draw_used_turn = turn
            if perm.creates_tokens_on_cast > 0 and not perm.is_instant_or_sorcery and not perm.has_x_cost:
                _add_tokens(
                    perm.creates_tokens_on_cast * mult,
                    perm.spawned_token_colors,
                    perm.tok_subs_frozen,
                    power=perm.spawned_token_power,
                )
            if perm.etb_or_attack_lifegain > 0:
                gain = perm.etb_or_attack_lifegain * mult
                life_total += gain
                _trigger_lifegain(gain)
            if (
                perm.activated_pay_life_draw_cost > 0
                and perm.activated_pay_life_draw_count > 0
                and perm.activated_pay_life_draw_mana == 0
            ):
                for _ in range(2):
                    if life_total > perm.activated_pay_life_draw_cost + 7 and len(hand) < 12:
                        life_total -= perm.activated_pay_life_draw_cost
                        _draw(perm.activated_pay_life_draw_count)
                    else:
                        break
            if perm.land_mana_doubler_scope == "imprint_land":
                imp_idx = next((i for i, lnd in enumerate(lands_in_play) if lnd.is_basic), None)
                if imp_idx is not None:
                    lands_in_play.pop(imp_idx)
                    tapped_mana_this_turn = max(0, tapped_mana_this_turn - 1)
            if perm.is_devotion_drain and perm.devotion_drain_color:
                dev = sum(
                    p.pip_counts.get(perm.devotion_drain_color, 0)
                    for p in battlefield
                ) + sum(
                    cm.pip_counts.get(perm.devotion_drain_color, 0)
                    for i, cm in enumerate(cmdrs)
                    if cmdr_on_board[i]
                )
                cumulative_drain += dev * mult
            if perm.etb_draw > 0:
                _draw(perm.etb_draw * mult)
            if perm.etb_loot > 0:
                _draw(perm.etb_loot * mult)
                for _ in range(min(perm.etb_loot * mult, len(hand))):
                    if not hand:
                        break
                    disc_c = max(
                        hand,
                        key=lambda c: (
                            3 if (c.is_land and sum(1 for x in hand if x.is_land) >= 2) else 0,
                            2 if (c.cmc >= 5 and not c.is_wincon and not c.has_x_cost) else 0,
                            c.cmc,
                        ),
                    )
                    hand.remove(disc_c)
                    graveyard.append(disc_c)
            if perm.class_level2_cost > 0 or perm.class_level3_cost > 0:
                class_levels.setdefault(id(perm), 1)
            if perm.etb_self_mill > 0:
                _mill(perm.etb_self_mill * mult)
            if perm.etb_gy_land_to_bf:
                for _ in range(mult):
                    _return_gy_land_to_bf()
            if perm.etb_or_attack_hand_land_drop:
                for _ in range(mult):
                    hand_lnds = [c for c in hand if c.is_land and not c.is_mdfc_land]
                    if not hand_lnds:
                        break
                    chosen_hl = max(
                        hand_lnds,
                        key=lambda c: _land_score_for_play(
                            c,
                            need_untapped_now=(mana_left > 0),
                            lands_before=lands_in_play,
                            hand_before=hand,
                            has_fetchable_surveil=any(x.surveil_land for x in library),
                        ),
                    )
                    prev_avail = _available_mana_for_turn()
                    _play_land_drop(chosen_hl, from_gy=False)
                    new_avail = _available_mana_for_turn()
                    if mana_left > 0 and new_avail > prev_avail:
                        mana_left += new_avail - prev_avail
            if (
                not perm.is_instant_or_sorcery
                and perm.tutor_target != "none"
                and perm.activated_tutor_cost == 0
                and perm.sac_creature_tutor_cost_life == 0
                and perm.repeatable_bf_tutor_cost == 0
                and perm.sac_treasures_bf_tutor_cost == 0
                and perm.transmute_cost == 0
            ):
                for _ in range(mult):
                    _resolve_tutor(perm)
            if perm.etb_ramp > 0:
                for _ in range(perm.etb_ramp * mult):
                    got = _pull_land_from_library(basic_only=False, prefer_tapped=True)
                    if got is None:
                        basic_fails_total += 1
                    else:
                        lands_in_play.append(got)
                        _trigger_landfall()

        def _resolve_pile_tutor(card: CardProfile) -> None:
            nonlocal cards_seen
            if not library:
                return
            pile_n = 4 if "gifts" in card.name.lower() or card.cmc >= 4 else 3
            # Build a complementary pile skipping roles already accessible in BF/hand/GY
            accessible_pool = [*battlefield, *hand, *graveyard]
            picked: list[Any] = []
            role_preds = [
                lambda c: "underworld_breach" in c.combo_tags,
                lambda c: c.is_reanimate and c.has_graveyard_cast,
                lambda c: (
                    ("breach_fuel" in c.combo_tags or (c.rock_burst_mana > 0 and c.cmc == 0))
                    and c.is_artifact
                ),
                lambda c: "breach_fuel" in c.combo_tags and c.is_instant_or_sorcery,
            ]
            for pred in role_preds:
                if len(picked) >= pile_n:
                    break
                if any(pred(x) for x in accessible_pool):
                    continue
                match_idx = next((i for i, c in enumerate(library) if pred(c)), None)
                if match_idx is not None:
                    picked.append(_lib_pop_at(match_idx))
            for pred in role_preds:
                if len(picked) >= pile_n:
                    break
                match_idx = next((i for i, c in enumerate(library) if pred(c)), None)
                if match_idx is not None:
                    picked.append(_lib_pop_at(match_idx))
            if len(picked) < pile_n and library:
                rest = sorted(
                    enumerate(library),
                    key=lambda ic: (
                        3 if (ic[1].name_cf in combo_card_names or bool(ic[1].combo_tags)) else (
                            2 if (ic[1].has_graveyard_cast or ic[1].is_recursion or ic[1].tutor_target != "none") else (
                                1 if ic[1].draw_engine else 0
                            )
                        ),
                        -ic[1].cmc,
                    ),
                    reverse=True,
                )
                extra_idxs = sorted([idx for idx, _ in rest[: min(pile_n - len(picked), len(library))]], reverse=True)
                for idx in extra_idxs:
                    picked.append(_lib_pop_at(idx))
            _shuffle_library()
            if not picked:
                return
            to_hand = max(
                picked,
                key=lambda c: (
                    2 if (c.is_reanimate and c.has_graveyard_cast) else (
                        1 if ("underworld_breach" in c.combo_tags or c.name_cf in combo_card_names) else 0
                    ),
                    -c.cmc,
                ),
            )
            picked.remove(to_hand)
            hand.append(to_hand)
            graveyard.extend(picked)
            cards_seen += 1 + len(picked)

        def _resolve_tutor(card: CardProfile, *, exact_cmc: int | None = None) -> None:
            nonlocal cards_seen
            if card.is_pile_tutor and exact_cmc is None:
                _resolve_pile_tutor(card)
                return
            tgt = card.tutor_target if exact_cmc is None else "any"
            max_mv = card.tutor_max_cmc if exact_cmc is None else exact_cmc
            matches = [
                (i, c)
                for i, c in enumerate(library)
                if c.cmc <= max_mv
                and (exact_cmc is None or int(c.cmc) == exact_cmc)
                and (
                    tgt == "any"
                    or (tgt == "creature" and c.is_creature)
                    or (tgt == "artifact" and "Artifact" in c.card_types)
                    or (tgt == "enchantment" and "Enchantment" in c.card_types)
                    or (
                        tgt == "artifact_enchantment"
                        and ("Artifact" in c.card_types or "Enchantment" in c.card_types)
                    )
                    or (tgt == "instant_sorcery" and c.is_instant_or_sorcery)
                    or (tgt == "land" and c.is_land)
                )
            ]
            if not matches:
                return
            need_land = len(lands_in_play) < 3
            swamp_count = sum(1 for lnd in lands_in_play if "Swamp" in lnd.basic_types)
            have_coffers = any(lnd.is_cabal_coffers for lnd in lands_in_play + hand)
            have_urborg = any(lnd.is_urborg for lnd in lands_in_play + hand)
            owned_combo_tags: set[str] = set()
            for x in [*battlefield, *hand, *[cm for i, cm in enumerate(cmdrs) if cmdr_on_board[i]]]:
                owned_combo_tags.update(x.combo_tags)
            wanted_combo_names: set[str] = set()
            two_away_combo_names: set[str] = set()
            wanted_combo_tags: set[str] = set()
            if combos is not None:
                avail_names = {
                    x.name.strip().casefold()
                    for x in [*battlefield, *hand, *cmdrs]
                }
                gy_names = {g.name.strip().casefold() for g in graveyard}
                has_breach_access = (
                    "underworld_breach" in owned_combo_tags
                    or any("underworld_breach" in g.combo_tags for g in graveyard)
                )
                for cl in combos:
                    missing_pieces = []
                    for piece in cl.pieces:
                        pk = piece.card_name.strip().casefold()
                        in_gy_ok = (
                            (("G" in piece.zones) and (pk in gy_names))
                            or (has_breach_access and (pk in gy_names) and len(graveyard) >= 4)
                        )
                        if pk not in avail_names and not in_gy_ok:
                            missing_pieces.append(pk)
                    if len(missing_pieces) == 1:
                        wanted_combo_names.add(missing_pieces[0])
                    elif len(missing_pieces) == 2 and len(cl.pieces) >= 3:
                        two_away_combo_names.update(missing_pieces)
            else:
                for ta, tb, _lbl in _COMBO_PAIRS:
                    if ta in owned_combo_tags and tb not in owned_combo_tags:
                        wanted_combo_tags.add(tb)
                    if tb in owned_combo_tags and ta not in owned_combo_tags:
                        wanted_combo_tags.add(ta)

            if card.tutor_to_gy:
                gy_cands = [
                    (i, c)
                    for i, c in matches
                    if not card.tutor_nonlegendary_only or not c.is_legendary
                ]
                if not gy_cands:
                    return
                have_reanimate = any(x.is_reanimate for x in hand)
                best_i, best_card = max(
                    gy_cands,
                    key=lambda ic: (
                        3 if (have_reanimate and (ic[1].is_boss_creature or ic[1].untap_multiplier > 1)) else 0,
                        2 if (ic[1].is_boss_creature or ic[1].untap_multiplier > 1) else 0,
                        1 if (ic[1].is_dredge > 0 or ic[1].has_graveyard_cast or ic[1].draw_engine) else 0,
                        ic[1].cmc,
                    ),
                )
                _lib_pop_at(best_i)
                _shuffle_library()
                graveyard.append(best_card)
                cards_seen += 1
                return

            if tgt == "land":
                best_i, best_card = max(
                    matches,
                    key=lambda ic: (
                        3
                        if (
                            (ic[1].is_cabal_coffers and not have_coffers and (swamp_count >= 3 or have_urborg))
                            or (ic[1].is_urborg and not have_urborg and have_coffers)
                        )
                        else (
                            2
                            if (
                                ic[1].is_nykthos_land
                                or ic[1].is_cradle_land
                                or ic[1].is_sanctum_land
                                or (ic[1].basic_scaling_land_cost > 0 and sum(1 for lnd in lands_in_play if lnd.is_basic) >= 4)
                                or ic[1].is_cabal_coffers
                                or ic[1].is_urborg
                            )
                            else (1 if ic[1].land_mana_amount >= 2 else 0)
                        ),
                        0 if ic[1].etb_tapped == "untapped" else -1,
                    ),
                )
            elif is_poly_deck:
                have_engine = any(x.draw_engine for x in battlefield + hand)
                have_poly = any(x.is_polymorph_spell for x in hand + battlefield) or any(
                    cm.pw_polymorph_cost > 0 and cmdr_on_board[i]
                    for i, cm in enumerate(cmdrs)
                )
                have_fodder = tokens_count > 0 or any(
                    x.creates_tokens_on_cast > 0
                    or x.spawns_tokens_on_spell
                    or x.upkeep_tokens > 0
                    or x.has_x_tokens
                    or x.is_construct_saga
                    for x in hand + battlefield
                )
                have_boss_in_lib = any(c.is_boss_creature or c.is_boss_planeswalker for c in library)
                avail_now = mana_left + _spendable_treasures() + _spendable_spirit_guides()

                def _poly_tutor_score(ic: tuple[int, CardProfile]) -> tuple[int, int, int, int, float]:
                    c = ic[1]
                    is_boss_c = c.is_boss_creature or c.is_boss_planeswalker
                    if is_boss_c:
                        return (-1, 0, 0, 0, -c.cmc)
                    eff_mv = max(0.0, c.cmc - (3.0 if c.has_undaunted else 0.0)) + c.activated_polymorph_cost
                    is_fast_m = (c.cmc <= 1 and (c.rock_net_mana > 0 or c.rock_burst_mana > 0)) or c.is_spirit_guide
                    is_fodder_c = c.cmc <= 3 and (
                        c.creates_tokens_on_cast > 0
                        or c.upkeep_tokens > 0
                        or c.spawns_tokens_on_spell
                        or c.is_construct_saga
                    )
                    # Combo completion for an already-polymorphed boss on board (e.g. Hullbreaker + Sol Ring)
                    combo_help = (
                        1
                        if (
                            c.name.strip().casefold() in wanted_combo_names
                            or bool(c.combo_tags & wanted_combo_tags)
                        )
                        else 0
                    )
                    if not have_poly and have_boss_in_lib:
                        role_p = (
                            4
                            if c.is_polymorph_spell
                            else (
                                3
                                if (c.tutor_target in ("any", "instant_sorcery") and c is not card)
                                else (2 if ((c.draw_engine and c.cmc <= 3) or is_fast_m) else 0)
                            )
                        )
                    elif have_poly and not have_fodder:
                        role_p = (
                            4
                            if is_fodder_c
                            else (2 if ((c.draw_engine and c.cmc <= 3) or is_fast_m) else 0)
                        )
                    else:
                        role_p = (
                            3
                            if ((need_land or avail_now < 4) and is_fast_m)
                            else (
                                2
                                if (
                                    (c.draw_engine and not have_engine and c.cmc <= 4)
                                    or c.grants_protection_or_silence
                                    or c.is_free_interaction
                                    or c.is_polymorph_spell
                                )
                                else (1 if (is_fast_m or is_fodder_c) else 0)
                            )
                        )
                    poly_bonus = (
                        min(c.polymorph_hits_count, max(1, tokens_count))
                        if c.is_polymorph_spell
                        else 0
                    )
                    prot_bonus = 1 if (c.grants_protection_or_silence or c.is_free_interaction) else 0
                    return (combo_help, role_p, poly_bonus, prot_bonus, -eff_mv)

                best_i, best_card = max(matches, key=_poly_tutor_score)
            else:
                have_engine = any(x.draw_engine for x in _active_permanents() + hand)
                have_extra_tutor = any(x is not card and x.tutor_target == "any" for x in hand)
                have_breach_fuel_owned = "breach_fuel" in owned_combo_tags or any(
                    "breach_fuel" in g.combo_tags for g in graveyard
                )
                can_cast_naus_now = (
                    mana_left + _spendable_treasures() + _spendable_spirit_guides()
                ) >= 5
                best_i, best_card = max(
                    matches,
                    key=lambda ic: (
                        4
                        if (
                            ic[1].name.strip().casefold() in wanted_combo_names
                            or bool(ic[1].combo_tags & wanted_combo_tags)
                        )
                        else 0,
                        3
                        if (
                            ic[1].is_pile_tutor
                            or (ic[1].is_ad_nauseam and life_total >= 18 and can_cast_naus_now)
                            or (
                                ic[1].name.strip().casefold() in two_away_combo_names
                                and not (have_breach_fuel_owned and ic[1].cmc == 0 and "breach_fuel" in ic[1].combo_tags)
                            )
                        )
                        else 0,
                        2
                        if (
                            (have_engine or have_extra_tutor)
                            and (
                                ic[1].name.strip().casefold() in combo_card_names
                                or bool(ic[1].combo_tags)
                                or ic[1].is_ad_nauseam
                            )
                            and not (have_breach_fuel_owned and ic[1].cmc == 0 and "breach_fuel" in ic[1].combo_tags)
                        )
                        else 0,
                        1 if (need_land and (ic[1].is_land or ic[1].rock_net_mana > 0 or ic[1].is_dork)) else 0,
                        1 if (ic[1].untap_multiplier > 1 or (ic[1].draw_engine and not have_engine) or ic[1].land_mana_doubler_scope != "none" or ic[1].nonland_mana_bonus > 0 or ic[1].is_ad_nauseam) else 0,
                        1 if (ic[1].is_wincon or ic[1].name.strip().casefold() in combo_card_names or bool(ic[1].combo_tags)) else 0,
                        -ic[1].cmc,
                    ),
                )
            _lib_pop_at(best_i)
            _shuffle_library()
            if card.tutor_to_top:
                library.appendleft(best_card)
            else:
                hand.append(best_card)
                cards_seen += 1

        def _on_spell_cast(card: Any, *, is_inst_sorc: bool, effective_mv: int | None = None) -> None:
            nonlocal treasure_count, total_treasures_created, cards_seen, mana_left, cumulative_drain, spells_cast_this_turn, inst_sorc_cast_this_turn, life_total
            spells_cast_this_turn += 1
            if is_inst_sorc:
                inst_sorc_cast_this_turn += 1
            eff_mv_val = max(0, effective_mv if effective_mv is not None else int(card.cmc))
            sources = list(battlefield) + [
                cm for idx, cm in enumerate(cmdrs) if cmdr_on_board[idx] or cm.has_eminence
            ]
            cast_mult = max([s.ast_cast_trigger_multiplier for s in sources] or [1])
            dmg_mult = min(3, max([s.ast_damage_multiplier for s in sources] or [1]))
            if is_inst_sorc and eot_extra_cast_treasures > 0:
                _gain_treasures(eot_extra_cast_treasures)
            if is_inst_sorc and eot_extra_cast_draws > 0:
                _draw(eot_extra_cast_draws)
            for src in sources:
                if src.storm_mana_on_cast > 0 and (src in battlefield or any(cmdr_on_board[i] and cmdrs[i] is src for i in range(len(cmdrs)))):
                    mana_left += src.storm_mana_on_cast
                if src.surveil_on_noncreature_cast > 0 and not card.is_creature:
                    _mill(src.surveil_on_noncreature_cast)
                if src.ast_spell_cast_ping > 0 and (
                    is_inst_sorc or (src.ast_spell_cast_ping_noncreature and not card.is_creature)
                ):
                    p_dmg = src.ast_spell_cast_ping * cast_mult * dmg_mult
                    cumulative_drain += p_dmg
                    _deal_each_opp_damage(p_dmg)
                if (
                    is_inst_sorc
                    and src.storm_spell_burn_each_opp
                    and (src.class_level3_cost == 0 or class_levels.get(id(src), 1) >= 3)
                ):
                    sb_dmg = inst_sorc_cast_this_turn * cast_mult * dmg_mult
                    cumulative_drain += sb_dmg
                    _deal_each_opp_damage(sb_dmg)
                if src.is_storm_lifegain_reservoir and (
                    src in battlefield or any(cmdr_on_board[i] and cmdrs[i] is src for i in range(len(cmdrs)))
                ):
                    life_total += spells_cast_this_turn
                    _trigger_lifegain(spells_cast_this_turn)
                    while life_total > 50 and any(hp > 0 for hp in opp_life):
                        target_oi = max((oi for oi in range(3) if opp_life[oi] > 0), key=lambda oi: opp_life[oi])
                        life_total -= 50
                        _deal_single_opp_damage(target_oi, 50)
                        cumulative_drain += 50
                if (
                    src.has_extort
                    and mana_left >= 1
                    and any(hp > 0 for hp in opp_life)
                    and (src in battlefield or any(cmdr_on_board[i] and cmdrs[i] is src for i in range(len(cmdrs))))
                ):
                    alive_cnt = sum(1 for hp in opp_life if hp > 0)
                    mana_left -= 1
                    _deal_each_opp_damage(1)
                    cumulative_drain += 1
                    life_total += alive_cnt
                    _trigger_lifegain(alive_cnt)
                if src.flicker_on_noncreature_cast and not card.is_creature:
                    rock_tgts = [
                        p
                        for p in battlefield
                        if p is not src and (p.rock_net_mana > 0 or p.rock_burst_mana > 0 or p.etb_draw > 0)
                    ]
                    if rock_tgts:
                        best_rk = max(
                            rock_tgts,
                            key=lambda p: (p.rock_burst_mana, p.rock_net_mana, p.etb_draw),
                        )
                        if best_rk.rock_burst_mana > 0:
                            mana_left += best_rk.rock_burst_mana + _nonland_mana_bonus_total()
                        elif best_rk.rock_net_mana > 0:
                            mana_left += best_rk.rock_net_mana + _nonland_mana_bonus_total()
                        if best_rk.etb_draw > 0:
                            _draw(best_rk.etb_draw)
                if src.spawns_x_mv_token_on_noncreature and not card.is_creature:
                    _add_tokens(
                        1,
                        src.spawned_token_colors,
                        src.tok_subs_frozen,
                        power=max(1, eff_mv_val),
                    )
                elif src.spawns_tokens_on_spell:
                    _add_tokens(1, src.spawned_token_colors, src.tok_subs_frozen, power=src.spawned_token_power)
                if src.populates_on_noncreature_cast and not card.is_creature:
                    _populate(1)
                scope = src.cast_draw_scope
                if scope != "none":
                    if (
                        (scope == "creature" and card.is_creature)
                        or (scope == "enchantment" and card.is_enchantment)
                        or (scope == "artifact" and card.is_artifact)
                        or (scope == "instant_sorcery" and is_inst_sorc)
                        or (scope == "noncreature" and not card.is_creature)
                    ):
                        _draw(1)
            if card.creates_treasures_on_cast > 0:
                _gain_treasures(card.creates_treasures_on_cast)

            if (card.has_cascade or card.discover_limit > 0) and library:
                cap = card.discover_limit if card.discover_limit > 0 else max(0, int(card.cmc) - 1)
                hit_idx = next(
                    (
                        i
                        for i, c in enumerate(library)
                        if not c.is_land and not c.has_x_cost and c.cmc <= cap
                    ),
                    None,
                )
                if hit_idx is not None:
                    cascaded = _lib_pop_at(hit_idx)
                    cards_seen += 1
                    _resolve_cast(cascaded, zone_source="cascade")

        def _consume_spell_copy(card: Any) -> int:
            copies = 0
            for src in [
                *battlefield,
                *[cm for i, cm in enumerate(cmdrs) if cmdr_on_board[i]],
            ]:
                if src.copies_own_spells and copy_spell_used_turn.get(id(src), 0) < turn:
                    copy_spell_used_turn[id(src)] = turn
                    copies += 1
            return copies

        def _resolve_ad_nauseam_and_wheels(card: Any, *, copies: int = 0) -> None:
            nonlocal life_total, cards_seen
            if card.is_ad_nauseam:
                while library and life_total > 7:
                    flipped = library.popleft()
                    hand.append(flipped)
                    cards_seen += 1
                    life_total -= int(flipped.cmc)
            if card.wheel_mode == "discard":
                discarded_cnt = len(hand)
                graveyard.extend(hand)
                hand.clear()
                _draw(max(card.draw_burst, discarded_cnt))
                has_opp_draw_lock = any(p.ast_opp_extra_draw_lock for p in _active_permanents())
                if has_opp_draw_lock:
                    w_draw = 1
                elif card.draw_burst == 7:
                    w_draw = 7
                else:
                    w_draw = min(7, max(discarded_cnt, max(opp_hands, default=0)))
                opp_hands[:] = [w_draw, w_draw, w_draw]
            elif card.wheel_mode == "shuffle":
                library.extend(hand)
                hand.clear()
                if card.wheel_shuffles_gy:
                    library.extend(graveyard)
                    graveyard.clear()
                _shuffle_library()
                _draw(max(1, card.draw_burst))
                has_opp_draw_lock = any(p.ast_opp_extra_draw_lock for p in _active_permanents())
                w_draw = 1 if has_opp_draw_lock else 7
                opp_hands[:] = [w_draw, w_draw, w_draw]
            elif card.draws_commander_cmc:
                n_cmd = max(1, max(int(cm.cmc) for cm in cmdrs))
                life_total -= n_cmd * (1 + copies)
                _draw(n_cmd * (1 + copies))
            elif card.draw_burst and not card.sac_spell_draw:
                if card.tucks_hand_to_top > 0:
                    _draw((card.draw_burst * (1 + copies)) + card.tucks_hand_to_top)
                    _tuck_hand_cards_to_top(card.tucks_hand_to_top, exact_count=True)
                else:
                    _draw(card.draw_burst * (1 + copies))

        def _apply_clone_entry(clone_card: Any) -> Any:
            sc = clone_card.clone_scope
            if sc == "none":
                return clone_card
            if sc == "land":
                if lands_in_play:
                    best_land = max(
                        lands_in_play,
                        key=lambda lnd: (
                            1
                            if (
                                lnd.is_cradle_land
                                or lnd.is_sanctum_land
                                or lnd.is_nykthos_land
                                or lnd.is_cabal_coffers
                            )
                            else 0,
                            lnd.land_mana_amount,
                            1 if lnd.etb_gy_spell_to_top else 0,
                            len(lnd.produced_mana),
                        ),
                    )
                    upd_land: dict[str, Any] = {
                        "is_land": True,
                        "etb_tapped": best_land.etb_tapped,
                        "land_mana_amount": best_land.land_mana_amount,
                        "produced_mana": set(best_land.produced_mana),
                        "basic_types": set(best_land.basic_types),
                        "is_cradle_land": best_land.is_cradle_land,
                        "is_sanctum_land": best_land.is_sanctum_land,
                        "is_nykthos_land": best_land.is_nykthos_land,
                        "is_cabal_coffers": best_land.is_cabal_coffers,
                        "is_urborg": best_land.is_urborg,
                        "is_yavimaya": best_land.is_yavimaya,
                        "etb_gy_spell_to_top": best_land.etb_gy_spell_to_top,
                        "is_construct_saga": best_land.is_construct_saga,
                        "saga_artifact_tutor": best_land.saga_artifact_tutor,
                        "makes_uncounterable": best_land.makes_uncounterable,
                        "uncounterable_creatures_only": best_land.uncounterable_creatures_only,
                        "card_types": set(best_land.card_types)
                        | ({"Enchantment"} if clone_card.is_enchantment else set()),
                    }
                    if (
                        prof.bracket >= 4
                        and best_land.land_mana_amount < 2
                        and not (
                            best_land.is_cradle_land
                            or best_land.is_sanctum_land
                            or best_land.is_nykthos_land
                            or best_land.is_cabal_coffers
                            or best_land.etb_gy_spell_to_top
                        )
                    ):
                        upd_land["land_mana_amount"] = 2
                        upd_land["etb_tapped"] = "untapped"
                    return _SimCard(clone_card._base.model_copy(update=upd_land))
                return _SimCard(
                    clone_card._base.model_copy(
                        update={
                            "is_land": True,
                            "etb_tapped": "untapped",
                            "land_mana_amount": 2 if prof.bracket >= 4 else 1,
                            "produced_mana": set(clone_card.color_identity) or {"U"},
                        }
                    )
                )
            candidates = [
                p
                for p in _active_permanents()
                if p is not clone_card
                and (
                    sc == "any_nonland"
                    or (sc == "creature" and p.is_creature)
                    or (sc == "artifact" and p.is_artifact)
                    or (sc == "enchantment" and p.is_enchantment)
                    or (sc == "artifact_enchantment" and (p.is_artifact or p.is_enchantment))
                    or (sc == "artifact_creature" and (p.is_artifact or p.is_creature))
                )
            ]
            best_src = None
            if candidates:
                best_src = max(
                    candidates,
                    key=lambda p: (
                        4 if (p.is_parasitic_draw or p.untap_multiplier > 1 or p.nonland_mana_bonus > 0) else (
                            3 if (p.is_parasitic_treasure or p.growing_tap_draw or p.draw_engine) else (
                                2 if (p.rock_net_mana >= 2 or p.recurring_treasures > 0 or p.etb_draw > 0) else (
                                    1 if (p.rock_net_mana > 0 or p.is_dork) else 0
                                )
                            )
                        ),
                        p.cmc,
                    ),
                )
                if not (
                    best_src.draw_engine
                    or best_src.is_parasitic_treasure
                    or best_src.untap_multiplier > 1
                    or best_src.nonland_mana_bonus > 0
                    or best_src.rock_net_mana > 0
                    or best_src.recurring_treasures > 0
                    or best_src.etb_draw > 0
                ):
                    best_src = None

            if best_src is not None:
                upd = {
                    k: getattr(best_src._base, k)
                    for k in (
                        "draw_engine",
                        "is_parasitic_draw",
                        "is_parasitic_treasure",
                        "recurring_treasures",
                        "untap_multiplier",
                        "nonland_mana_bonus",
                        "rock_net_mana",
                        "is_dork",
                        "dork_mana",
                        "etb_draw",
                        "combat_draw_engine",
                        "combat_draw_per_opponent",
                        "spawns_artifact_tokens_on_opp_cast",
                        "tap_two_artifacts_for_mana",
                    )
                }
                return _SimCard(clone_card._base.model_copy(update=upd))

            if prof.bracket >= 4:
                # In B4/B5 pods, opposing boards reliably present Rhystic/Tithe/Sentinel/Bowmasters/dorks
                if sc in ("any_nonland", "enchantment", "artifact_enchantment"):
                    return _SimCard(
                        clone_card._base.model_copy(
                            update={"draw_engine": True, "is_parasitic_draw": True}
                        )
                    )
                if sc in ("creature", "artifact_creature"):
                    return _SimCard(
                        clone_card._base.model_copy(
                            update={"draw_engine": True, "recurring_treasures": 1}
                        )
                    )
                if sc == "artifact":
                    return _SimCard(
                        clone_card._base.model_copy(
                            update={"rock_net_mana": 2}
                        )
                    )
            return clone_card

        def _resolve_cast(card: Any, *, zone_source: str = "hand") -> None:
            nonlocal mana_left, cards_seen, tokens_count, basic_fails_total, commander_events_by_t6, life_total, etb_turn_shield_until, turn_gy_play_active, turn_inst_sorc_flashback_active, summoning_sick_tokens, eot_extra_token_reducers, eot_extra_cast_treasures, eot_extra_cast_draws, eot_bonus_board_power
            if zone_source == "adventure":
                _on_spell_cast(card, is_inst_sorc=True)
                if card.adventure_draw > 0:
                    _draw(card.adventure_draw)
                adventure_exile.append(card)
                return

            if card.mox_pitch_type == "nonland":
                pitch_cands = [
                    x
                    for x in hand
                    if not x.is_land and not x.is_mdfc_land and not x.is_artifact
                ]
                if pitch_cands:
                    pitched = max(pitch_cands, key=lambda x: (0 if x.combo_tags else 1, x.cmc))
                    hand.remove(pitched)
            elif card.mox_pitch_type == "land":
                land_cands = [x for x in hand if x.is_land]
                if land_cands:
                    dl = land_cands[0]
                    hand.remove(dl)
                    graveyard.append(dl)

            sac_ritual_cmc = 0
            if card.ritual_requires_creature_sac:
                if card.ritual_scales_sac_cmc:
                    sac_cands_all: list[tuple[float, Any, int | None]] = [
                        (p.cmc, p, None) for p in battlefield if p.is_creature
                    ]
                    for ci, on in enumerate(cmdr_on_board):
                        if on and cmdrs[ci].is_creature:
                            sac_cands_all.append((cmdrs[ci].cmc, cmdrs[ci], ci))
                    if sac_cands_all:
                        _, vic, c_idx = max(sac_cands_all, key=lambda item: item[0])
                        sac_ritual_cmc = int(vic.cmc)
                        if c_idx is not None:
                            cmdr_on_board[c_idx] = False
                        else:
                            battlefield.remove(vic)
                            graveyard.append(vic)
                            _on_creature_dies(is_token=False)
                elif tokens_count > 0:
                    _remove_tokens(1)
                    _on_creature_dies(is_token=True)
                else:
                    sac_cr = [p for p in battlefield if p.is_creature]
                    if sac_cr:
                        vic = min(sac_cr, key=lambda p: (p.power, p.cmc))
                        battlefield.remove(vic)
                        graveyard.append(vic)
                        _on_creature_dies(is_token=False)
            elif card.spell_requires_creature_sac:
                if tokens_count > 0:
                    _remove_tokens(1)
                    _on_creature_dies(is_token=True)
                else:
                    sac_cr = [p for p in battlefield if p.is_creature]
                    if sac_cr:
                        vic = min(
                            sac_cr,
                            key=lambda p: (
                                1 if (p.untap_multiplier > 1 or p.is_boss_creature or p.draw_engine or p.tasigur_cost_reducer > 0) else 0,
                                p.power,
                                p.cmc,
                            ),
                        )
                        battlefield.remove(vic)
                        graveyard.append(vic)
                        _on_creature_dies(is_token=False)
                    else:
                        for ci, on in enumerate(cmdr_on_board):
                            if on and cmdrs[ci].is_creature:
                                cmdr_on_board[ci] = False
                                break

            life_total -= card.life_cost_on_cast
            _on_spell_cast(card, is_inst_sorc=card.is_instant_or_sorcery)
            if card.ritual_net_mana > 0:
                if card.ritual_scales_sac_cmc and sac_ritual_cmc > 0:
                    rit_gross = sac_ritual_cmc
                else:
                    thresh = card.ritual_threshold_bonus if len(graveyard) >= 7 else 0
                    rit_gross = int(card.cmc) + card.ritual_net_mana + thresh
                mana_left += rit_gross
                floating_pool[card.ritual_mana_color] += rit_gross
            if card.ast_ritual_per != "none":
                if card.ast_ritual_per == "creatures_you_control":
                    r_cnt = (
                        sum(1 for p in battlefield if p.is_creature)
                        + sum(1 for i, on in enumerate(cmdr_on_board) if on and cmdrs[i].is_creature)
                        + tokens_count
                    )
                elif card.ast_ritual_per == "tokens":
                    r_cnt = tokens_count
                elif card.ast_ritual_per == "artifacts":
                    r_cnt = _artifact_count()
                elif card.ast_ritual_per == "lands":
                    r_cnt = len(lands_in_play)
                else:
                    r_cnt = len(graveyard)
                r_gross = r_cnt * max(1, card.ast_ritual_base)
                if r_gross > 0:
                    mana_left += r_gross
                    floating_pool[card.ritual_mana_color or "R"] += r_gross
            if card.untaps_all_lands and lands_in_play:
                u_yield = sum(
                    _land_mana_yield(
                        lnd,
                        lands_in_play=lands_in_play,
                        battlefield=battlefield,
                        commander_on_board_count=sum(1 for on in cmdr_on_board if on),
                        tokens_count=tokens_count,
                        active_commanders=[cm for i, cm in enumerate(cmdrs) if cmdr_on_board[i]],
                        dominant_color=dominant_color,
                        turn_land_doublers=turn_doublers_active,
                    )
                    for lnd in lands_in_play
                )
                mana_left += u_yield
            if card.turn_land_doubler_type != "":
                turn_doublers_active.append(card.turn_land_doubler_type)
                urborg_on = any(c.is_urborg for c in lands_in_play)
                yavimaya_on = any(c.is_yavimaya for c in lands_in_play)
                matching = sum(
                    1
                    for lnd in lands_in_play
                    if card.turn_land_doubler_type in lnd.basic_types
                    or (card.turn_land_doubler_type == "Swamp" and urborg_on)
                    or (card.turn_land_doubler_type == "Forest" and yavimaya_on)
                )
                mana_left += min(mana_left, matching)
            if card.self_mill:
                _mill(card.self_mill)
            skip_wheel_for_flashback = False
            if card.grants_turn_inst_sorc_flashback:
                if card.modal_both_with_commander:
                    if any(cmdr_on_board):
                        turn_inst_sorc_flashback_active = True
                    elif len(hand) >= 4 and sum(1 for g in graveyard if g.is_instant_or_sorcery) >= 3:
                        turn_inst_sorc_flashback_active = True
                        skip_wheel_for_flashback = True
                else:
                    turn_inst_sorc_flashback_active = True
            copy_draw = 0
            if not skip_wheel_for_flashback:
                if card.draws_commander_cmc or (card.wheel_mode == "none" and not card.sac_spell_draw and card.draw_burst >= 2):
                    copy_draw = _consume_spell_copy(card)
                _resolve_ad_nauseam_and_wheels(card, copies=copy_draw)
            if card.sac_spell_draw > 0:
                if tokens_count > 0:
                    _remove_tokens(1)
                    _on_creature_dies(is_token=True)
                    _draw(card.sac_spell_draw)
                else:
                    sac_cands = [p for p in battlefield if p.is_creature]
                    if sac_cands:
                        victim = min(sac_cands, key=lambda p: (p.power, p.cmc))
                        battlefield.remove(victim)
                        graveyard.append(victim)
                        _on_creature_dies(is_token=False)
                        _draw(card.sac_spell_draw)
            if card.impulse_draw > 0:
                for _ in range(min(card.impulse_draw, len(library))):
                    imp = library.popleft()
                    impulse_zone.append((imp, turn + 1))
                    cards_seen += 1
            if card.untaps_lands:
                mana_left += min(card.untaps_lands, len(lands_in_play))
            if (
                card.is_instant_or_sorcery
                and card.tutor_target != "none"
                and card.activated_tutor_cost == 0
                and card.sac_creature_tutor_cost_life == 0
            ):
                copy_n = _consume_spell_copy(card)
                for _ in range(1 + copy_n):
                    _resolve_tutor(card)
            if card.is_polymorph_spell and card.activated_polymorph_cost == 0:
                copy_n = _consume_spell_copy(card)
                _execute_polymorph(
                    card.polymorph_hits_count * (1 + copy_n),
                    allow_artifact=card.polymorph_allows_artifact,
                    allow_pw=card.polymorph_allows_planeswalker,
                    is_single_target=card.is_single_target_polymorph,
                )
            elif card.has_x_tokens or (card.is_instant_or_sorcery and card.creates_tokens_on_cast > 0):
                n_toks = 5 if card.has_x_tokens else card.creates_tokens_on_cast
                _add_tokens(n_toks, card.spawned_token_colors, card.tok_subs_frozen, power=card.spawned_token_power)
            if card.grants_team_haste_until_eot:
                summoning_sick_tokens = 0
                summoning_sick.clear()
            if card.spell_populates > 0:
                if card.has_x_populate:
                    x_pop = max(1, mana_left // 2) if mana_left >= 2 else 1
                    _spend_mana(x_pop * 2)
                    _populate(x_pop)
                else:
                    _populate(card.spell_populates)
            if card.doubles_tokens_on_cast and tokens_count > 0:
                _add_tokens(min(tokens_count, 12), power=max(1, max_token_power))
            if card.draw_greatest_power:
                g_pow = max(
                    [p.power for p in _active_permanents() if p.is_creature]
                    + ([max_token_power] if tokens_count > 0 else [])
                    + [0]
                )
                if g_pow > 0:
                    _draw(min(8, g_pow))
            if card.draw_per_creature:
                c_cnt = (
                    sum(1 for p in battlefield if p.is_creature)
                    + sum(1 for i, on in enumerate(cmdr_on_board) if on and cmdrs[i].is_creature)
                    + tokens_count
                )
                if c_cnt > 0:
                    _draw(min(8, c_cnt))
            if card.is_interaction and any(cmdr_on_board):
                for i, cm in enumerate(cmdrs):
                    if cmdr_on_board[i] and not cmdr_transformed[i] and cm.transforms_on_board:
                        cmdr_transformed[i] = True
                        commander_events_by_t6 += 1
            if card.land_ramp_count > 0:
                if card.land_ramp_sacrifices_land and lands_in_play:
                    sac = lands_in_play.pop(0)
                    graveyard.append(sac)
                for _ in range(card.land_ramp_count):
                    got = _pull_land_from_library(
                        basic_only=card.land_ramp_basic_only,
                        prefer_tapped=not card.land_ramp_untapped,
                    )
                    if got is None:
                        basic_fails_total += 1
                    else:
                        lands_in_play.append(got)
                        _trigger_landfall()
                        if card.land_ramp_untapped and got.etb_tapped != "always":
                            mana_left += 1

            if card.grants_turn_gy_play:
                turn_gy_play_active = True
            if card.casts_from_opp_gy and prof.bracket >= 4 and turn >= 3:
                mana_left += 2
                _draw(2)
            if card.mass_team_copy_until_eot:
                n_creats = sum(1 for p in battlefield if p.is_creature) + sum(
                    1 for i, on in enumerate(cmdr_on_board) if on and cmdrs[i].is_creature
                )
                total_bodies = n_creats + tokens_count
                if total_bodies >= 2:
                    all_creats = [p for p in battlefield if p.is_creature] + [
                        cmdrs[i] for i, on in enumerate(cmdr_on_board) if on and cmdrs[i].is_creature
                    ]
                    if all_creats:
                        has_spells_left = any(
                            c.is_instant_or_sorcery for c in hand
                        ) or (
                            (turn_gy_play_active or turn_inst_sorc_flashback_active)
                            and any(g.is_instant_or_sorcery for g in graveyard)
                        )
                        best_mt = max(
                            all_creats,
                            key=lambda p: (
                                5 if (has_spells_left and p.token_spell_cost_reduction) else 0,
                                4 if (p.recurring_treasures > 0 and p.spawns_tokens_on_spell) else 0,
                                3 if p.cast_draw_scope in ("instant_sorcery", "noncreature") else 0,
                                p.power,
                            ),
                        )
                        other_cnt = max(0, total_bodies - 1)
                        if best_mt.token_spell_cost_reduction:
                            eot_extra_token_reducers = min(20, eot_extra_token_reducers + other_cnt)
                        if best_mt.recurring_treasures > 0 and best_mt.spawns_tokens_on_spell:
                            eot_extra_cast_treasures = min(20, eot_extra_cast_treasures + other_cnt)
                        if best_mt.cast_draw_scope in ("instant_sorcery", "noncreature"):
                            eot_extra_cast_draws = min(10, eot_extra_cast_draws + other_cnt)
                        ready_toks = max(0, tokens_count - summoning_sick_tokens)
                        eot_bonus_board_power += ready_toks * max(0, best_mt.power - 1)
                        for p_b in battlefield:
                            if p_b is not best_mt and p_b.is_creature and id(p_b) not in summoning_sick:
                                eot_bonus_board_power += max(0, best_mt.power - p_b.power)
            if card.creates_temp_copy_token:
                copy_pool = [
                    p
                    for p in _active_permanents()
                    if (p.is_creature or p.is_artifact)
                    and (card.copy_token_nonlegendary or not p.is_legendary)
                ]
                best_cp = max(
                    copy_pool,
                    key=lambda p: (
                        5 if p.token_spell_cost_reduction else 0,
                        4 if (p.is_boss_creature or p.cast_draw_scope in ("instant_sorcery", "noncreature")) else 0,
                        3 if (p.recurring_treasures > 0 and p.spawns_tokens_on_spell) else 0,
                        p.etb_draw,
                        p.power,
                        p.cmc,
                    ),
                    default=None,
                )
                if best_cp is not None:
                    n_copies = 1
                    if card.copy_token_kicker_cost > 0 and zone_source == "hand":
                        reds_k = _cost_reductions_map()
                        k_red = max(0, reds_k["all"] + reds_k["instant_sorcery"] - card.generic_mana)
                        eff_kick = max(0, card.copy_token_kicker_cost - k_red)
                        if mana_left + _spendable_treasures() >= eff_kick:
                            if eff_kick > 0:
                                _spend_mana(eff_kick)
                            n_copies = card.copy_token_kicker_count
                    if card.copy_token_nonlegendary or best_cp.is_creature:
                        for _ in range(n_copies):
                            cp_inst = _SimCard(
                                best_cp._base.model_copy(update={"is_legendary": False})
                            )
                            battlefield.append(cp_inst)
                            if cp_inst.etb_draw > 0:
                                _draw(cp_inst.etb_draw)
                    else:
                        c_subs = frozenset(best_cp.subtypes) | (frozenset({"dwarf"}) if best_cp.is_changeling else frozenset())
                        _add_tokens(n_copies, best_cp.card_colors, c_subs, power=max(1, best_cp.power), summoning_sick_new=False)
                        if best_cp.etb_draw > 0:
                            _draw(best_cp.etb_draw * n_copies)

            if card.is_reanimate:
                n_rean = 2 if (zone_source == "graveyard" and card.reanimate_copies_from_gy) else 1
                for _ in range(n_rean):
                    gy_targets = [
                        g
                        for g in graveyard
                        if (
                            g.is_creature
                            or (card.reanimate_allows_noncreature and not g.is_land and not g.is_instant_or_sorcery)
                        )
                        and g.cmc <= card.reanimate_max_cmc
                        and (not card.reanimate_nonlegendary_only or not g.is_legendary)
                        and (not card.reanimate_lose_mv_life or life_total > int(g.cmc))
                    ]
                    if not gy_targets:
                        break
                    target = max(
                        gy_targets,
                        key=lambda g: (
                            4 if ("underworld_breach" in g.combo_tags or g.name_cf in combo_card_names) else (
                                3 if g.is_boss_creature else (
                                    2 if (g.untap_multiplier > 1 or g.is_parasitic_draw or g.is_parasitic_treasure or g.nonland_mana_bonus > 0) else (
                                        1 if g.draw_engine else 0
                                    )
                                )
                            ),
                            g.cmc,
                        ),
                    )
                    if card.reanimate_lose_mv_life:
                        life_total -= int(target.cmc)
                    graveyard.remove(target)
                    _on_cards_leave_gy([target])
                    placed_t = _apply_clone_entry(target) if target.clone_scope != "none" else target
                    battlefield.append(placed_t)
                    if placed_t.is_creature or placed_t.crew_power > 0:
                        summoning_sick.add(id(placed_t))
                    _resolve_etb(placed_t)
                    if placed_t.is_creature:
                        _on_gy_creature_returns()
                    _maybe_remove_haymaker(placed_t)
                if zone_source not in ("graveyard", "yawg_will"):
                    graveyard.append(card)
            elif card.is_dredge > 0 and card.is_instant_or_sorcery:
                gy_lands = [g for g in graveyard if g.is_land][:3]
                for gl in gy_lands:
                    graveyard.remove(gl)
                    hand.append(gl)
                _on_cards_leave_gy(gy_lands)
                if zone_source not in ("graveyard", "yawg_will"):
                    graveyard.append(card)
            elif card.is_instant_or_sorcery:
                bought_back = False
                if card.buyback_cost > 0 and zone_source == "hand":
                    c_src_bb = _color_sources_for_turn()
                    base_c, _ = _card_cost_and_payable(card, c_src_bb)
                    bb_c, bb_ok = _card_cost_and_payable(card, c_src_bb, include_buyback=True)
                    extra_bb = max(0, bb_c - base_c)
                    avail_bb = mana_left + _spendable_treasures() + _spendable_spirit_guides()
                    if bb_ok and extra_bb <= avail_bb:
                        if extra_bb > 0:
                            _spend_mana(extra_bb)
                        hand.append(card)
                        bought_back = True
                if not bought_back and zone_source not in ("graveyard", "yawg_will", "flashback_exile"):
                    if card.has_rebound and zone_source == "hand":
                        rebound_exile.append(card)
                    else:
                        graveyard.append(card)
            elif card.rock_burst_mana > 0 and card.cmc == 0:
                mana_left += card.rock_burst_mana + _nonland_mana_bonus_total()
                if zone_source != "yawg_will":
                    graveyard.append(card)
            elif card.clone_scope == "land":
                placed_land = _apply_clone_entry(card)
                lands_in_play.append(placed_land)
                if placed_land.is_construct_saga or placed_land.saga_artifact_tutor:
                    saga_entered_turn[id(placed_land)] = turn
                _trigger_landfall()
                if placed_land.etb_tapped != "always" and zone_source != "cascade":
                    mana_left += max(1, placed_land.land_mana_amount)
                if placed_land.etb_gy_spell_to_top and placed_land.etb_tapped != "always":
                    gy_spells = [
                        g
                        for g in graveyard
                        if g.is_instant_or_sorcery
                        and (g.is_interaction or g.tutor_target != "none" or g.draw_burst >= 2 or g.is_reanimate)
                    ]
                    if gy_spells:
                        top_sp = max(
                            gy_spells,
                            key=lambda g: (
                                2 if g.tutor_target != "none" else (1 if g.is_interaction else 0),
                                -g.cmc,
                            ),
                        )
                        graveyard.remove(top_sp)
                        _on_cards_leave_gy([top_sp])
                        library.appendleft(top_sp)
            else:
                placed = _apply_clone_entry(card) if card.clone_scope != "none" else card
                battlefield.append(placed)
                if placed.etb_turn_protection and zone_source == "hand":
                    etb_turn_shield_until = turn
                if placed.growing_tap_draw:
                    ring_counters[id(placed)] = 1
                    _draw(1)
                if placed.is_creature or placed.crew_power > 0:
                    summoning_sick.add(id(placed))
                elif placed.rock_burst_mana > 0 and zone_source != "cascade":
                    burst_amt = placed.rock_burst_mana + _nonland_mana_bonus_total()
                    mana_left += burst_amt
                    floating_pool[placed.burst_mana_color] += burst_amt
                elif (
                    placed.rock_net_mana > 0
                    and (not placed.mox_metalcraft or _artifact_count() >= 3)
                    and (not placed.mox_requires_legendary or _has_legendary_creature_or_pw())
                    and zone_source != "cascade"
                ):
                    mana_left += placed.rock_net_mana + _nonland_mana_bonus_total()
                elif placed.is_land_aura and lands_in_play and zone_source != "cascade":
                    mana_left += 1
                _resolve_etb(placed)
                if zone_source == "graveyard" and placed.is_creature:
                    _on_gy_creature_returns()
                if placed.sac_unless_escaped and zone_source != "graveyard":
                    if placed in battlefield:
                        battlefield.remove(placed)
                        summoning_sick.discard(id(placed))
                        graveyard.append(placed)
                else:
                    _maybe_remove_haymaker(placed)

        for turn in range(1, turns + 1):
            tapped_mana_this_turn = 0
            tapped_treasures_this_turn = 0
            improvise_non_mana_used = 0
            convoke_tapped_total = 0
            convoke_tapped_by_color.clear()
            turn_doublers_active = []
            summoning_sick.clear()
            summoning_sick_tokens = 0
            mobilize_tokens_this_turn = 0
            attack_charge_mana_this_turn = 0
            silence_active_this_turn = False
            turn_gy_play_active = False
            turn_inst_sorc_flashback_active = False
            inst_sorc_cast_this_turn = 0
            eot_extra_token_reducers = 0
            eot_extra_cast_treasures = 0
            eot_extra_cast_draws = 0
            eot_bonus_board_power = 0
            escaped_non_fuel_ids: set[int] = set()
            breach_actions_this_turn = 0
            tapped_dwarf_ids_this_turn.clear()
            life_gained_this_turn = 0
            tokens_created_this_turn = 0
            impulse_zone = [(c, exp) for c, exp in impulse_zone if exp >= turn]
            max_opp_debuff = max([b.opp_board_debuff for b in battlefield] or [0])
            life_total -= max(0, prof.opp_chip_life_loss_per_turn - max_opp_debuff)
            for lnd in lands_in_play:
                life_total -= lnd.life_cost_per_turn
            dredged_turn = False
            if graveyard and (
                len(lands_in_play) < 4
                or any(h.has_delve for h in hand)
                or any(b.grants_gy_permanent_retrace for b in battlefield)
            ):
                dredge_c = next((g for g in graveyard if g.is_dredge > 0), None)
                if dredge_c is not None and len(library) >= dredge_c.is_dredge:
                    graveyard.remove(dredge_c)
                    hand.append(dredge_c)
                    _on_cards_leave_gy([dredge_c])
                    _mill(dredge_c.is_dredge)
                    dredged_turn = True
            if not dredged_turn:
                _draw(1)
            if rebound_exile:
                due_rebound = list(rebound_exile)
                rebound_exile.clear()
                for rb_card in due_rebound:
                    _resolve_cast(rb_card, zone_source="rebound")

            saga_burst_mana = 0
            saga_construct_spent = 0
            for saga_lnd in list(lands_in_play):
                ent_t = saga_entered_turn.get(id(saga_lnd))
                if ent_t is None:
                    continue
                if (turn - ent_t) >= 2:
                    if saga_lnd.is_construct_saga:
                        avail_other = _available_mana_for_turn() - 1
                        if avail_other + _spendable_treasures() >= 2 and (
                            (is_poly_deck and tokens_count == 0) or avail_other >= 5
                        ):
                            saga_construct_spent += 2
                            _add_tokens(1, frozenset(), frozenset({"construct", "artifact_token"}))
                    lands_in_play.remove(saga_lnd)
                    graveyard.append(saga_lnd)
                    saga_entered_turn.pop(id(saga_lnd), None)
                    if saga_lnd.saga_artifact_tutor:
                        art_cands = [
                            (i, c)
                            for i, c in enumerate(library)
                            if "Artifact" in c.card_types
                            and not c.is_land
                            and not c.has_x_cost
                            and c.cmc <= 1
                            and c.colored_pips == 0
                        ]
                        if art_cands:
                            best_i, best_art = max(
                                art_cands,
                                key=lambda ic: (
                                    5
                                    if ic[1].rock_net_mana >= 2
                                    else (
                                        4
                                        if ic[1].rock_burst_mana >= 3
                                        else (
                                            3
                                            if (ic[1].mox_metalcraft and _artifact_count() >= 2)
                                            else (
                                                2
                                                if ic[1].rock_burst_mana >= 1
                                                else (
                                                    1
                                                    if (
                                                        ic[1].rock_net_mana >= 1
                                                        and ic[1].mox_pitch_type == "none"
                                                    )
                                                    else 0
                                                )
                                            )
                                        )
                                    ),
                                    1 if (ic[1].topdeck_swap_cost > 0 or ic[1].is_skullclamp) else 0,
                                    -ic[1].cmc,
                                ),
                            )
                            _lib_pop_at(best_i)
                            _shuffle_library()
                            cards_seen += 1
                            if best_art.rock_burst_mana > 0 and best_art.cmc == 0:
                                graveyard.append(best_art)
                                saga_burst_mana += best_art.rock_burst_mana
                            else:
                                battlefield.append(best_art)
                                if best_art.rock_burst_mana > 0:
                                    saga_burst_mana += best_art.rock_burst_mana
                                _resolve_etb(best_art)

            for perm in _active_permanents():
                is_ripples = perm.recurring_self_mill > 0 and perm.life_cost_per_turn == 3
                if not is_ripples:
                    life_total -= perm.life_cost_per_turn
                if perm.recurring_self_mill > 0:
                    _mill(perm.recurring_self_mill)
                if perm.upkeep_tokens > 0:
                    _add_tokens(
                        perm.upkeep_tokens,
                        perm.spawned_token_colors,
                        perm.spawned_token_subtypes,
                        power=perm.spawned_token_power,
                    )
                if perm.each_upkeep_tokens > 0:
                    prev_t = each_upkeep_last_turn.get(id(perm), turn - 1)
                    each_upkeep_last_turn[id(perm)] = turn
                    n_each = 4 if turn > prev_t else 1
                    _add_tokens(
                        n_each * perm.each_upkeep_tokens,
                        perm.spawned_token_colors,
                        perm.spawned_token_subtypes,
                        power=perm.spawned_token_power,
                    )
                if perm.spawns_artifact_tokens_on_opp_cast and prof.bracket >= 4:
                    food_clue_tokens += 2 if prof.bracket >= 5 else 1
                if perm.recurring_treasures > 0 and perm.tap_subtype_treasure == "":
                    tr_gain = (
                        prof.parasitic_treasure_per_turn
                        if perm.is_parasitic_treasure
                        else perm.recurring_treasures
                    )
                    _gain_treasures(tr_gain)
                if perm.counter_growth_per_turn > 0:
                    c_mult = max([b.ast_counter_multiplier for b in _active_permanents()] or [1])
                    c_add = sum(b.ast_counter_additive for b in _active_permanents())
                    counter_bonus += perm.counter_growth_per_turn * c_mult + c_add
                if perm.growing_mana_per_turn > 0:
                    growing_mana_counters += perm.growing_mana_per_turn
                if perm.upkeep_land_to_hand_type != "":
                    land_idx = next(
                        (
                            i
                            for i, c in enumerate(library)
                            if c.is_land
                            and (perm.upkeep_land_to_hand_type == "any" or perm.upkeep_land_to_hand_type in c.basic_types)
                        ),
                        None,
                    )
                    if land_idx is not None:
                        hand.append(_lib_pop_at(land_idx))
                        cards_seen += 1
                if perm.ast_topdeck_scope != "none" and library:
                    top_c = library[0]
                    sc_t = perm.ast_topdeck_scope
                    if (
                        sc_t == "any"
                        or (sc_t == "land" and top_c.is_land)
                        or (sc_t == "creature" and top_c.is_creature)
                        or (sc_t == "artifact" and (top_c.is_artifact or not top_c.card_colors))
                        or (sc_t == "instant_sorcery" and top_c.is_instant_or_sorcery)
                    ):
                        hand.append(library.popleft())
                        cards_seen += 1
                if perm.recurring_impulse > 0 and library:
                    imp = library.popleft()
                    impulse_zone.append((imp, turn + 1))
                    cards_seen += 1
                if perm.growing_tap_draw:
                    cnt = ring_counters.get(id(perm), 0) + 1
                    ring_counters[id(perm)] = cnt
                    _draw(cnt)
                elif perm.is_looter_engine and turn >= 2:
                    _draw(1)
                    if hand:
                        has_rean_h = any(x.is_reanimate for x in hand)
                        disc = max(
                            hand,
                            key=lambda c: (
                                4 if (has_rean_h and (c.is_boss_creature or c.untap_multiplier > 1)) else 0,
                                3 if (c.is_land and sum(1 for x in hand if x.is_land) >= 3) else 0,
                                2 if (c.cmc >= 5 and not c.has_delve and not c.is_free_interaction) else 0,
                                c.cmc,
                            ),
                        )
                        hand.remove(disc)
                        graveyard.append(disc)
                elif perm.activated_pay_life_draw_cost > 0 and perm.activated_pay_life_draw_count > 0:
                    if perm.activated_pay_life_draw_mana == 0:
                        if life_total > perm.activated_pay_life_draw_cost + 10 and len(hand) < 8:
                            life_total -= perm.activated_pay_life_draw_cost
                            _draw(perm.activated_pay_life_draw_count)
                    elif (
                        life_total > perm.activated_pay_life_draw_cost + 10
                        and len(hand) < 7
                        and _available_mana_for_turn() >= perm.activated_pay_life_draw_mana + 2
                    ):
                        tapped_mana_this_turn += perm.activated_pay_life_draw_mana
                        life_total -= perm.activated_pay_life_draw_cost
                        _draw(perm.activated_pay_life_draw_count)
                elif (
                    perm.draw_engine
                    and not perm.is_planeswalker
                    and perm.end_step_draw == 0
                    and not perm.pay_life_end_step_draw
                    and not perm.combat_draw_engine
                    and not perm.flash_draw_engine
                    and not perm.tap_draw_if_token_created
                    and not perm.token_enter_once_per_turn_draw
                    and perm.cast_draw_scope == "none"
                ):
                    if perm.is_parasitic_draw:
                        _draw(prof.parasitic_draw_per_turn)
                    elif perm.is_topdeck_engine:
                        if life_total > 8:
                            life_total -= 3
                            _draw(2)
                    elif is_ripples:
                        if life_total > 6 and graveyard and _available_mana_for_turn() >= 2:
                            life_total -= 3
                            tapped_mana_this_turn += 1
                            top_gy = graveyard.pop()
                            hand.append(top_gy)
                    else:
                        _draw(1)

            for idx, cm in enumerate(cmdrs):
                if not cmdr_on_board[idx] and cm.has_eminence and cm.upkeep_tokens > 0:
                    _add_tokens(cm.upkeep_tokens, cm.spawned_token_colors, cm.spawned_token_subtypes)
                if cmdr_on_board[idx] and not cmdr_transformed[idx] and cm.transforms_on_board:
                    cmdr_transformed[idx] = True
                    commander_events_by_t6 += 1

            if any(cmdr_on_board):
                for idx, cm in enumerate(cmdrs):
                    if cmdr_on_board[idx] and cm.power > 0:
                        eff_pow = max(cm.power, cm.transform_power) if cmdr_transformed[idx] else cm.power
                        cmdr_pow = (
                            eff_pow
                            + counter_bonus
                            + sum(b.voltron_buff + b.ast_voltron_buff for b in _active_permanents())
                            + sum(b.lord_power_bonus for b in battlefield)
                        )
                        commander_damage_dealt += max(1, cmdr_pow)

            decl_creats = [
                perm
                for perm in battlefield
                if perm.is_creature and id(perm) not in summoning_sick
            ]
            decl_cmdrs = [
                (i, cmdrs[i])
                for i, on in enumerate(cmdr_on_board)
                if on and cmdrs[i].is_creature and cmdr_entered_turn[i] < turn
            ]
            decl_tokens = list(token_entries)
            avail_crew_power = (
                sum(max(1, p.power) for p in decl_creats)
                + sum(max(1, cm.power) for _, cm in decl_cmdrs)
                + len(decl_tokens)
            )
            decl_vehicles = [
                perm
                for perm in battlefield
                if not perm.is_creature
                and perm.crew_power > 0
                and avail_crew_power >= perm.crew_power
                and id(perm) not in summoning_sick
            ]
            attackers = len(decl_creats) + len(decl_cmdrs) + len(decl_tokens) + len(decl_vehicles)

            def _count_matching_attackers(sub: str) -> int:
                return (
                    sum(1 for p in decl_creats if _matches_subtype(p, sub))
                    + sum(1 for _, cm in decl_cmdrs if _matches_subtype(cm, sub))
                    + sum(1 for _, ts in decl_tokens if sub == "any" or sub in ts)
                )

            if attackers > 0:
                _trigger_tap_subtype_treasures([*decl_creats, *[cm for _, cm in decl_cmdrs]])
                for perm in battlefield:
                    if perm.scales_tokens_per_attacking_subtype != "":
                        n_match = _count_matching_attackers(perm.scales_tokens_per_attacking_subtype)
                        if n_match > 0:
                            _add_tokens(n_match, perm.spawned_token_colors, perm.tok_subs_frozen)
                for idx, cm in enumerate(cmdrs):
                    if cmdr_on_board[idx] and cm.scales_tokens_per_attacking_subtype != "":
                        n_match = _count_matching_attackers(cm.scales_tokens_per_attacking_subtype)
                        if n_match > 0:
                            _add_tokens(n_match, cm.spawned_token_colors, cm.tok_subs_frozen)
                            commander_events_by_t6 += 1

                for perm in decl_creats:
                    if perm.mobilize_tokens > 0:
                        _add_tokens(perm.mobilize_tokens, perm.spawned_token_colors, perm.tok_subs_frozen)
                        mobilize_tokens_this_turn += perm.mobilize_tokens
                for idx, cm in decl_cmdrs:
                    if cm.mobilize_tokens > 0:
                        _add_tokens(cm.mobilize_tokens, cm.spawned_token_colors, cm.tok_subs_frozen)
                        mobilize_tokens_this_turn += cm.mobilize_tokens
                        commander_events_by_t6 += 1

                for src in _active_permanents():
                    if src.combat_draw_per_opponent and life_total > 6:
                        n_opp_hit = min(3, attackers)
                        life_total -= n_opp_hit
                        _draw(n_opp_hit)
                        postcombat_draw_used_turn = turn

                for perm in list(battlefield):
                    if perm.attack_charge_mana_per_attacker:
                        attack_charge_mana_this_turn += attackers
                    if perm.crew_power > 0:
                        if perm not in decl_vehicles:
                            continue
                    elif not perm.is_creature or id(perm) in summoning_sick:
                        continue
                    if perm.combat_draw_engine and not perm.combat_draw_per_opponent:
                        _draw(1 if (perm.combat_self_mill > 0 or perm.etb_or_attack_lifegain > 0) else min(2, attackers))
                    if perm.combat_self_mill > 0:
                        _mill(perm.combat_self_mill)
                        if perm.grants_gy_permanent_retrace:
                            gy_lnd = next((g for g in reversed(graveyard) if g.is_land), None)
                            if gy_lnd is not None:
                                graveyard.remove(gy_lnd)
                                hand.append(gy_lnd)
                                _on_cards_leave_gy([gy_lnd])
                    if perm.attack_gy_land_to_bf:
                        _return_gy_land_to_bf()
                    if perm.etb_or_attack_lifegain > 0:
                        life_total += perm.etb_or_attack_lifegain
                        _trigger_lifegain(perm.etb_or_attack_lifegain)
                    if perm.has_lifelink and perm.is_creature and perm.power > 0 and id(perm) not in summoning_sick:
                        life_total += perm.power
                        _trigger_lifegain(perm.power)
                    if perm.etb_or_attack_hand_land_drop:
                        hand_lnds = [c for c in hand if c.is_land and not c.is_mdfc_land]
                        if hand_lnds:
                            chosen_hl = max(
                                hand_lnds,
                                key=lambda c: _land_score_for_play(
                                    c,
                                    need_untapped_now=False,
                                    lands_before=lands_in_play,
                                    hand_before=hand,
                                    has_fetchable_surveil=any(x.surveil_land for x in library),
                                ),
                            )
                            _play_land_drop(chosen_hl, from_gy=False)
                    if perm.combat_tokens > 0:
                        _add_tokens(
                            perm.combat_tokens,
                            perm.spawned_token_colors,
                            perm.tok_subs_frozen,
                            power=perm.spawned_token_power,
                        )
                    if perm.combat_populate > 0:
                        _populate(perm.combat_populate)
                for idx, cm in enumerate(cmdrs):
                    if cmdr_on_board[idx] and cmdr_entered_turn[idx] < turn:
                        if cm.combat_draw_engine and not cm.combat_draw_per_opponent:
                            _draw(min(2, attackers))
                            commander_events_by_t6 += 1
                        if cm.combat_casts_gy_artifact:
                            gy_arts = [g for g in graveyard if g.is_artifact and not g.is_land and g.cmc <= 2]
                            if gy_arts:
                                best_ga = max(gy_arts, key=lambda g: (g.rock_burst_mana, g.rock_net_mana, -g.cmc))
                                graveyard.remove(best_ga)
                                _on_cards_leave_gy([best_ga])
                                hand.append(best_ga)
                                commander_events_by_t6 += 1
                        if cm.combat_tokens > 0:
                            _add_tokens(
                                cm.combat_tokens,
                                cm.spawned_token_colors,
                                cm.tok_subs_frozen,
                                power=cm.spawned_token_power,
                            )
                            commander_events_by_t6 += 1
                        if cm.combat_populate > 0:
                            _populate(cm.combat_populate)
                            commander_events_by_t6 += 1
                        if cm.attack_charge_mana_per_attacker:
                            attack_charge_mana_this_turn += attackers

            if any(p.tap_creature_for_mana for p in [*battlefield, *lands_in_play]):
                sick_tappers = [p for p in battlefield if p.is_creature and id(p) in summoning_sick] + [
                    cmdrs[i] for i, on in enumerate(cmdr_on_board) if on and cmdrs[i].is_creature and cmdr_entered_turn[i] == turn
                ]
                if sick_tappers:
                    _trigger_tap_subtype_treasures(sick_tappers[:2])
            active_dork_tappers = [d for d in battlefield if d.is_dork and id(d) not in summoning_sick] + [
                cmdrs[i] for i, on in enumerate(cmdr_on_board) if on and cmdrs[i].is_dork and cmdr_entered_turn[i] < turn
            ]
            if active_dork_tappers:
                _trigger_tap_subtype_treasures(active_dork_tappers)

            has_surveil_in_lib = any(c.surveil_land for c in library)
            max_land_drops = 1 + sum(b.extra_land_drops for b in battlefield) + sum(
                cm.extra_land_drops for i, cm in enumerate(cmdrs) if cmdr_on_board[i]
            )
            can_gy_land = any(b.can_play_lands_from_gy for b in battlefield)
            for _drop in range(max_land_drops):
                hand_lands = [(c, False) for c in hand if c.is_land or c.is_mdfc_land]
                gy_lands = [(c, True) for c in graveyard if can_gy_land and c.is_land]
                all_land_cands = hand_lands + gy_lands
                if not all_land_cands:
                    break
                chosen_land, from_gy = max(
                    all_land_cands,
                    key=lambda item: _land_score_for_play(
                        item[0],
                        need_untapped_now=(turn >= 2),
                        lands_before=lands_in_play,
                        hand_before=hand,
                        has_fetchable_surveil=has_surveil_in_lib,
                    ),
                )
                _play_land_drop(chosen_land, from_gy=from_gy)

            mana_left = _available_mana_for_turn() + attack_charge_mana_this_turn
            floating_pool.clear()
            if saga_construct_spent > 0:
                _spend_mana(saga_construct_spent)
            mana_left += saga_burst_mana + pending_next_main_colorless + pending_next_main_any
            if saga_burst_mana + pending_next_main_colorless > 0:
                floating_pool["C"] += saga_burst_mana + pending_next_main_colorless
            if pending_next_main_any > 0:
                floating_pool["ANY"] += pending_next_main_any
            pending_next_main_colorless = 0
            pending_next_main_any = 0
            mana_by_turn[turn].append(mana_left)
            flash_tempo_mode = (
                any(cm.spawns_tokens_on_opp_cast for cm in cmdrs)
                or any(b.flash_draw_engine or b.grants_flash for b in battlefield)
            )

            for art_ramp in [b for b in battlefield if b.artifact_ramp_count > 0]:
                if mana_left + _spendable_treasures() >= art_ramp.artifact_ramp_cost and (
                    not any(cmdr_on_board) or turn <= 3 or mana_left >= art_ramp.artifact_ramp_cost + 2
                ):
                    _spend_mana(art_ramp.artifact_ramp_cost)
                    battlefield.remove(art_ramp)
                    graveyard.append(art_ramp)
                    for _ in range(art_ramp.artifact_ramp_count):
                        got = _pull_land_from_library(basic_only=True, prefer_tapped=True)
                        if got is None:
                            basic_fails_total += 1
                        else:
                            lands_in_play.append(got)
                            _trigger_landfall()

            for act_tut in [b for b in battlefield if b.activated_tutor_cost > 0]:
                if mana_left + _spendable_treasures() >= act_tut.activated_tutor_cost and (
                    not any(cmdr_on_board) or turn <= 4 or mana_left >= act_tut.activated_tutor_cost + 2
                ):
                    _spend_mana(act_tut.activated_tutor_cost)
                    battlefield.remove(act_tut)
                    graveyard.append(act_tut)
                    _resolve_tutor(act_tut)

            for sac_land in [lnd for lnd in lands_in_play if lnd.land_sac_ramp_count > 0]:
                has_power_target = any(
                    c.is_cabal_coffers
                    or c.basic_scaling_land_cost > 0
                    or c.is_nykthos_land
                    or c.is_cradle_land
                    or c.is_sanctum_land
                    or c.land_mana_amount >= 2
                    or c.is_urborg
                    for c in library
                )
                should_crack = (
                    not sac_land.land_sac_ramp_basic_only and has_power_target
                ) or sac_land.land_sac_ramp_basic_only
                if should_crack and mana_left + _spendable_treasures() >= sac_land.land_sac_ramp_cost + 1:
                    _spend_mana(sac_land.land_sac_ramp_cost + 1)
                    lands_in_play.remove(sac_land)
                    graveyard.append(sac_land)
                    for _ in range(sac_land.land_sac_ramp_count):
                        if not sac_land.land_sac_ramp_basic_only:
                            swamp_cnt = sum(1 for lnd in lands_in_play if "Swamp" in lnd.basic_types)
                            have_coffers = any(lnd.is_cabal_coffers for lnd in lands_in_play + hand)
                            have_urborg = any(lnd.is_urborg for lnd in lands_in_play + hand)
                            cand_idx = max(
                                (i for i, c in enumerate(library) if c.is_land and not c.is_fetchland),
                                key=lambda i: (
                                    3
                                    if (
                                        (library[i].is_cabal_coffers and not have_coffers and (swamp_cnt >= 3 or have_urborg))
                                        or (library[i].is_urborg and not have_urborg and have_coffers)
                                    )
                                    else (
                                        2
                                        if (
                                            library[i].is_nykthos_land
                                            or library[i].is_cradle_land
                                            or library[i].is_sanctum_land
                                            or library[i].is_cabal_coffers
                                            or library[i].is_urborg
                                        )
                                        else (1 if library[i].land_mana_amount >= 2 else 0)
                                    )
                                ),
                                default=None,
                            )
                            got = _lib_pop_at(cand_idx) if cand_idx is not None else None
                        else:
                            got = _pull_land_from_library(basic_only=True, prefer_tapped=True)
                        if got is None:
                            basic_fails_total += 1
                        else:
                            lands_in_play.append(got)
                            tapped_mana_this_turn += _land_mana_yield(
                                got,
                                lands_in_play=lands_in_play,
                                battlefield=battlefield,
                                commander_on_board_count=sum(1 for on in cmdr_on_board if on),
                                tokens_count=tokens_count,
                                active_commanders=[cm for i, cm in enumerate(cmdrs) if cmdr_on_board[i]],
                                dominant_color=dominant_color,
                                turn_land_doublers=turn_doublers_active,
                            )
                            _trigger_landfall()

            if any(b.is_skullclamp for b in battlefield):
                clamps = 0
                while tokens_count > 0 and mana_left + _spendable_treasures() >= 1 and clamps < 2:
                    _spend_mana(1)
                    _remove_tokens(1)
                    _on_creature_dies(is_token=True)
                    _draw(2)
                    clamps += 1

            made_progress = True
            while made_progress:
                made_progress = False
                color_sources = _color_sources_for_turn()
                hold_flash_for_opp_turns = cmdr_on_board[0] and flash_tempo_mode
                raw_spendable = mana_left + _spendable_treasures() + _spendable_spirit_guides()

                reserve_mana = 0
                has_drain_counter = any(
                    c.ast_counter_next_main_mana_mode != "none" and 1 <= c.cmc <= 2
                    for c in hand
                )
                if (
                    has_drain_counter
                    and turn >= (2 if prof.bracket >= 4 else 3)
                    and raw_spendable >= 2
                    and (
                        any(not cmdr_on_board[i] and cmdrs[i].cmc >= 4 for i in range(len(cmdrs)))
                        or any(c.cmc >= 4 for c in hand)
                    )
                ):
                    reserve_mana = 2
                elif turn >= prof.hold_interaction_from_turn and not any(c.is_free_interaction for c in hand):
                    paid_inst_inter = [
                        int(c.cmc)
                        for c in hand
                        if c.is_interaction
                        and c.has_flash_or_instant
                        and c.interaction_kind != "board_wipe"
                        and 1 <= c.cmc <= 2
                    ]
                    if paid_inst_inter and (
                        prof.bracket >= 5
                        or any(cmdr_on_board)
                        or any(b.draw_engine or b.is_stax_piece for b in battlefield)
                    ):
                        reserve_mana = min(paid_inst_inter)

                spendable_total = raw_spendable

                def _can_pitch_mox(cand: CardProfile) -> bool:
                    if cand.mox_pitch_type == "none":
                        return True
                    if cand.mox_pitch_type == "nonland":
                        return any(
                            x is not cand and not x.is_land and not x.is_mdfc_land and "Artifact" not in x.card_types
                            for x in hand
                        )
                    return sum(1 for x in hand if x.is_land) >= (2 if not lands_in_play else 1)

                def _is_castable_now(
                    cand: CardProfile,
                    *,
                    commander_casts: int = 0,
                    use_cmdr_cheat: bool = False,
                    respect_reserve: bool = False,
                ) -> bool:
                    if cand.is_spirit_guide:
                        return False
                    if not _can_pitch_mox(cand):
                        return False
                    if cand.ritual_requires_creature_sac or cand.spell_requires_creature_sac:
                        has_any_creat = (
                            tokens_count > 0
                            or any(p.is_creature for p in battlefield)
                            or (
                                cand.spell_requires_creature_sac
                                and any(on and cmdrs[ci].is_creature for ci, on in enumerate(cmdr_on_board))
                            )
                        )
                        if not has_any_creat:
                            return False
                        if cand.ritual_scales_sac_cmc:
                            max_sac_mv = max(
                                [int(p.cmc) for p in battlefield if p.is_creature]
                                + [int(cmdrs[ci].cmc) for ci, on in enumerate(cmdr_on_board) if on and cmdrs[ci].is_creature],
                                default=0,
                            )
                            has_big_payoff = any(
                                x is not cand
                                and (
                                    x.cmc >= 4
                                    or x.is_boss_creature
                                    or x.untap_multiplier > 1
                                    or (x.is_reanimate and any(g.is_boss_creature for g in graveyard))
                                )
                                for x in hand
                            )
                            if max_sac_mv < 3 or not has_big_payoff:
                                return False
                    c_eff, c_pips = _card_cost_and_payable(
                        cand,
                        color_sources,
                        commander_casts=commander_casts,
                        use_cmdr_cheat=use_cmdr_cheat,
                    )
                    budget = max(0, spendable_total - reserve_mana) if respect_reserve else spendable_total
                    return c_pips and c_eff <= budget

                # Attempt immediate combo assembly (dynamic Spellbook lines if provided, else _COMBO_PAIRS fallback)
                if not combo_assembled:
                    assembled_this_step = False
                    if compiled_combos is not None:
                        bf_names = {p.name_cf for p in battlefield}
                        bf_names.update(
                            cm.name_cf
                            for i, cm in enumerate(cmdrs)
                            if cmdr_on_board[i]
                        )
                        gy_by_name: dict[str, Any] = {}
                        for gc in graveyard:
                            gy_by_name.setdefault(gc.name_cf, gc)
                        gy_names = set(gy_by_name)
                        hand_by_name: dict[str, Any] = {}
                        for hc in hand:
                            hand_by_name.setdefault(hc.name_cf, hc)
                        cmdr_by_name = {cm.name_cf: i for i, cm in enumerate(cmdrs)}
                        breach_on_bf_or_hand = any(
                            "underworld_breach" in p.combo_tags for p in [*battlefield, *hand]
                        ) or turn_gy_play_active

                        for cl in compiled_combos:
                            to_cast: list[tuple[Any, int | None, str]] = []
                            possible = True
                            total_cost = cl.extra_mana_needed
                            escapes_needed = 0
                            combo_has_breach = breach_on_bf_or_hand and (
                                turn_gy_play_active
                                or any(
                                    (pk in bf_names or pk in hand_by_name)
                                    and (
                                        (pk in hand_by_name and "underworld_breach" in hand_by_name[pk].combo_tags)
                                        or any(p.name_cf == pk and "underworld_breach" in p.combo_tags for p in battlefield)
                                    )
                                    for pk in cl.named_keys
                                )
                            )
                            combo_has_gy_exiler = any(
                                (pk in bf_names and any(p.name_cf == pk and p.exiles_gy_for_abilities for p in battlefield))
                                or (pk in hand_by_name and hand_by_name[pk].exiles_gy_for_abilities)
                                for pk in cl.named_keys
                            )
                            for piece in cl.pieces:
                                pk = piece.name_cf
                                c_idx = cmdr_by_name.get(pk)
                                if c_idx is not None:
                                    if cmdr_on_board[c_idx] and "B" in piece.zones:
                                        continue
                                    if not cmdr_on_board[c_idx] and "C" in piece.zones:
                                        continue
                                    if piece.must_be_commander and "B" not in piece.zones:
                                        possible = False
                                        break
                                    cm_obj = cmdrs[c_idx]
                                    c_cost, c_ok = _card_cost_and_payable(
                                        cm_obj,
                                        color_sources,
                                        commander_casts=cmdr_casts[c_idx],
                                    )
                                    if not c_ok:
                                        possible = False
                                        break
                                    total_cost += c_cost
                                    to_cast.append((cm_obj, c_idx, "cmdr"))
                                else:
                                    if pk in bf_names and "B" in piece.zones:
                                        continue
                                    if pk in gy_names and (
                                        "G" in piece.zones
                                        or ("E" in piece.zones and combo_has_gy_exiler)
                                    ):
                                        continue
                                    hcard = hand_by_name.get(pk)
                                    if hcard is not None:
                                        if "H" in piece.zones and "B" not in piece.zones and len(cl.pieces) > 1:
                                            continue
                                        c_cost, c_ok = _card_cost_and_payable(hcard, color_sources)
                                        if not c_ok:
                                            possible = False
                                            break
                                        total_cost += c_cost
                                        to_cast.append((hcard, None, "hand"))
                                    elif combo_has_breach and pk in gy_by_name:
                                        gcard = gy_by_name[pk]
                                        c_cost, c_ok = _card_cost_and_payable(gcard, color_sources)
                                        if not c_ok:
                                            possible = False
                                            break
                                        total_cost += c_cost
                                        if not turn_gy_play_active:
                                            escapes_needed += 1
                                        to_cast.append((gcard, None, "gy_escape"))
                                    else:
                                        possible = False
                                        break

                            if possible and escapes_needed > 0:
                                non_combo_gy = sum(1 for g in graveyard if g.name_cf not in cl.named_keys)
                                combo_fuels_gy = combo_has_breach and any(
                                    any(
                                        p.name_cf == pk
                                        and (
                                            ("breach_fuel" in p.combo_tags and (p.is_instant_or_sorcery or p.is_artifact))
                                            or p.self_mill >= 3
                                        )
                                        for p in [*battlefield, *hand, *graveyard]
                                    )
                                    for pk in cl.named_keys
                                )
                                min_gy_req = 3 if combo_fuels_gy else (3 * escapes_needed)
                                if non_combo_gy < min_gy_req:
                                    possible = False

                            breach_led_bonus = 0
                            if possible and combo_has_breach:
                                has_led_in_combo = any(
                                    any(
                                        p.name_cf == pk
                                        and "breach_fuel" in p.combo_tags
                                        and p.is_artifact
                                        and p.cmc == 0
                                        and p.rock_burst_mana == 0
                                        for p in [*battlefield, *hand, *graveyard]
                                    )
                                    for pk in cl.named_keys
                                )
                                if has_led_in_combo and (len(graveyard) + len(hand)) >= 4:
                                    breach_led_bonus = 3

                            if possible and cl.extra_required_cards > 0:
                                named_keys = cl.named_keys
                                bf_extra = sum(
                                    1
                                    for perm in battlefield
                                    if perm.name_cf not in named_keys
                                    and perm.cmc <= 1
                                    and not perm.is_land
                                    and not perm.is_instant_or_sorcery
                                )
                                need_extra = cl.extra_required_cards - bf_extra
                                if need_extra > 0:
                                    extra_cands: list[tuple[int, Any]] = []
                                    for hc in hand:
                                        if (
                                            hc.name_cf not in named_keys
                                            and hc.cmc <= 1
                                            and not hc.is_land
                                            and not hc.is_instant_or_sorcery
                                        ):
                                            ecost, eok = _card_cost_and_payable(hc, color_sources)
                                            if eok:
                                                extra_cands.append((ecost, hc))
                                    extra_cands.sort(key=lambda pair: (pair[0], pair[1].cmc))
                                    if len(extra_cands) < need_extra:
                                        possible = False
                                    else:
                                        for ecost, ehc in extra_cands[:need_extra]:
                                            total_cost += ecost
                                            to_cast.append((ehc, None, "hand"))

                            if possible and total_cost <= (raw_spendable + breach_led_bonus):
                                saved_mana_left = mana_left
                                saved_treasures = treasure_count
                                used_led_bonus = breach_led_bonus > 0 and total_cost > raw_spendable
                                if used_led_bonus:
                                    mana_left += breach_led_bonus
                                    treasure_count += 2  # LED colored mana covers escape pips for Brain Freeze
                                all_ok = True
                                for cast_card, c_idx, z_mode in to_cast:
                                    color_sources = _color_sources_for_turn()
                                    avail_now = mana_left + _spendable_treasures() + _spendable_spirit_guides()
                                    if c_idx is not None:
                                        cc_cost, cc_ok = _card_cost_and_payable(
                                            cast_card,
                                            color_sources,
                                            commander_casts=cmdr_casts[c_idx],
                                        )
                                        if not cc_ok or cc_cost > avail_now:
                                            all_ok = False
                                            break
                                        _pay_for_card(
                                            cast_card,
                                            color_sources,
                                            commander_casts=cmdr_casts[c_idx],
                                        )
                                        cmdr_casts[c_idx] += 1
                                        cmdr_on_board[c_idx] = True
                                        cmdr_entered_turn[c_idx] = turn
                                        cmdr_loyalty[c_idx] = cast_card.starting_loyalty
                                        if c_idx == 0 and commander_cast_turn is None:
                                            commander_cast_turn = turn
                                        _on_spell_cast(cast_card, is_inst_sorc=False)
                                        _resolve_etb(cast_card)
                                    elif z_mode == "gy_escape":
                                        if cast_card not in graveyard:
                                            all_ok = False
                                            break
                                        gc_cost, gc_ok = _card_cost_and_payable(cast_card, color_sources)
                                        if not gc_ok or gc_cost > avail_now:
                                            all_ok = False
                                            break
                                        _pay_for_card(cast_card, color_sources)
                                        graveyard.remove(cast_card)
                                        if not turn_gy_play_active:
                                            _consume_delve(3)
                                        _on_cards_leave_gy([cast_card])
                                        _resolve_cast(cast_card, zone_source="graveyard")
                                    else:
                                        if cast_card not in hand:
                                            all_ok = False
                                            break
                                        hc_cost, hc_ok = _card_cost_and_payable(cast_card, color_sources)
                                        if not hc_ok or hc_cost > avail_now:
                                            all_ok = False
                                            break
                                        _pay_for_card(cast_card, color_sources)
                                        hand.remove(cast_card)
                                        _resolve_cast(cast_card, zone_source="hand")
                                if all_ok and cl.extra_mana_needed > 0:
                                    avail_after = mana_left + _spendable_treasures() + _spendable_spirit_guides()
                                    if cl.extra_mana_needed <= avail_after:
                                        _spend_mana(cl.extra_mana_needed)
                                    else:
                                        all_ok = False
                                if all_ok:
                                    combo_assembled = True
                                    assembled_this_step = True
                                    break
                                elif used_led_bonus:
                                    mana_left = saved_mana_left
                                    treasure_count = saved_treasures
                    else:
                        board_tags: set[str] = set()
                        for perm in [*battlefield, *[cm for i, cm in enumerate(cmdrs) if cmdr_on_board[i]]]:
                            board_tags.update(perm.combo_tags)
                        for ta, tb, _lbl in _COMBO_PAIRS:
                            if ta in board_tags and tb in board_tags:
                                combo_assembled = True
                                break
                            if ta in board_tags or tb in board_tags:
                                need_t = tb if ta in board_tags else ta
                                partner_cands = [c for c in hand if need_t in c.combo_tags and _is_castable_now(c)]
                                if partner_cands:
                                    pc = partner_cands[0]
                                    _pay_for_card(pc, color_sources)
                                    hand.remove(pc)
                                    _resolve_cast(pc, zone_source="hand")
                                    combo_assembled = True
                                    assembled_this_step = True
                                    break
                            else:
                                ca_list = [c for c in hand if ta in c.combo_tags]
                                cb_list = [c for c in hand if tb in c.combo_tags]
                                if ca_list and cb_list:
                                    ca, cb = ca_list[0], cb_list[0]
                                    if ca is not cb:
                                        cost_a, ok_a = _card_cost_and_payable(ca, color_sources)
                                        cost_b, ok_b = _card_cost_and_payable(cb, color_sources)
                                        if ok_a and ok_b and (cost_a + cost_b) <= raw_spendable:
                                            _pay_for_card(ca, color_sources)
                                            hand.remove(ca)
                                            _resolve_cast(ca, zone_source="hand")
                                            color_sources = _color_sources_for_turn()
                                            if cb in hand and _card_cost_and_payable(cb, color_sources)[1]:
                                                _pay_for_card(cb, color_sources)
                                                hand.remove(cb)
                                                _resolve_cast(cb, zone_source="hand")
                                                combo_assembled = True
                                                assembled_this_step = True
                                                break
                    if assembled_this_step:
                        made_progress = True
                        # Resource-aware combo conversion: check whether assembled loop actually kills [40, 40, 40] -> [0, 0, 0]
                        all_bf_cmdrs = [*battlefield, *[cm for i, cm in enumerate(cmdrs) if cmdr_on_board[i]]]
                        all_known = [*all_bf_cmdrs, *hand]
                        has_bouncer = any(p.bounces_perm_on_spell_cast for p in all_bf_cmdrs)
                        art_cnt_now = _artifact_count()
                        has_leg_now = _has_legendary_creature_or_pw()

                        def _active_rock_out_sim(p: CardProfile) -> int:
                            if (p.mox_requires_legendary and not has_leg_now) or (p.mox_metalcraft and art_cnt_now < 3):
                                return 0
                            return max(p.rock_net_mana, p.rock_burst_mana)

                        bounceables_sim = [
                            p for p in all_known
                            if not p.is_land and not p.is_instant_or_sorcery and not p.bounces_perm_on_spell_cast
                        ]
                        can_bounce_storm_sim = False
                        can_bounce_mana_sim = False
                        for _bi in range(len(bounceables_sim)):
                            _ba = bounceables_sim[_bi]
                            _oa = _active_rock_out_sim(_ba)
                            for _bj in range(_bi + 1, len(bounceables_sim)):
                                _bb = bounceables_sim[_bj]
                                _net = _oa + _active_rock_out_sim(_bb) - int(_ba.cmc) - int(_bb.cmc)
                                if _net >= 0:
                                    can_bounce_storm_sim = True
                                    if _net >= 1:
                                        can_bounce_mana_sim = True
                                        break
                            if can_bounce_mana_sim:
                                break

                        combo_prods: set[str] = set()
                        if compiled_combos is not None:
                            for cl_c in compiled_combos:
                                if all(
                                    any(
                                        p.name_cf == pc.name_cf
                                        and (not p.mox_requires_legendary or has_leg_now)
                                        and (not p.mox_metalcraft or art_cnt_now >= 3)
                                        for p in all_bf_cmdrs
                                    )
                                    for pc in cl_c.pieces
                                    if "B" in pc.zones
                                ):
                                    uses_bnc_c = any(
                                        any(p.name_cf == pc.name_cf and p.bounces_perm_on_spell_cast for p in all_bf_cmdrs)
                                        for pc in cl_c.pieces
                                    )
                                    if uses_bnc_c and not can_bounce_storm_sim:
                                        continue
                                    combo_prods.update(cl_c.produces)
                        direct_win = any(
                            any(k in pr for k in ("win the game", "damage", "lifeloss", "lose life"))
                            or ("mill" in pr and "self-mill" not in pr)
                            for pr in combo_prods
                        )
                        if not direct_win and compiled_combos is None:
                            b_tags = {t for p in all_bf_cmdrs for t in p.combo_tags}
                            if ("thoracle" in b_tags and "library_exile" in b_tags) or (
                                "magecraft_drain" in b_tags and "chain_of_smog" in b_tags
                            ) or ("heliod_lifegain" in b_tags and "walking_ballista" in b_tags) or (
                                "exquisite_blood" in b_tags and "sanguine_bond" in b_tags
                            ):
                                direct_win = True
                        if direct_win:
                            opp_life[:] = [0, 0, 0]
                            opp_hands[:] = [0, 0, 0]
                            opp_blockers[:] = [0, 0, 0]
                            opp_flying_blockers[:] = [0, 0, 0]
                        else:
                            inf_turns = any("infinite turns" in pr or "near-infinite turns" in pr for pr in combo_prods)
                            inf_colorless = any("infinite colorless mana" in pr or "near-infinite colorless mana" in pr for pr in combo_prods) or (has_bouncer and can_bounce_mana_sim)
                            inf_colored = any(
                                (
                                    "infinite colored mana" in pr
                                    or "near-infinite colored mana" in pr
                                    or (
                                        "mana" in pr
                                        and "infinite" in pr
                                        and "colorless" not in pr
                                    )
                                )
                                for pr in combo_prods
                            )
                            inf_storm = any("storm count" in pr for pr in combo_prods) or (has_bouncer and can_bounce_storm_sim)
                            inf_draw = any("infinite card draw" in pr for pr in combo_prods)
                            inf_all_draw = any("infinite card draw for all players" in pr for pr in combo_prods)
                            inf_tokens = any("infinite creature tokens" in pr for pr in combo_prods)
                            inf_etb = any("infinite creature etb" in pr or "infinite artifact etb" in pr or "infinite death triggers" in pr for pr in combo_prods)
                            painless_colored_rock = any(
                                p.is_artifact and not p.is_land and p.colored_mana_self_damage == 0
                                and _active_rock_out_sim(p) > 0 and bool(p.produced_mana) and any(c in ("W", "U", "B", "R", "G") for c in p.produced_mana)
                                for p in all_known
                            )
                            pain_colored_rock = any(
                                p.is_artifact and not p.is_land and p.colored_mana_self_damage > 0
                                and _active_rock_out_sim(p) > 0 and bool(p.produced_mana)
                                for p in all_known
                            )
                            if inf_colorless and has_bouncer and can_bounce_mana_sim and painless_colored_rock:
                                inf_colored = True
                            has_kinnan_flip = any(p.activated_look_top_creature_cost > 0 for p in all_bf_cmdrs) and (inf_colorless or inf_colored)
                            if has_kinnan_flip and any(
                                p.activated_sink_cost > 0 or p.bounces_perm_on_spell_cast
                                for p in [*all_bf_cmdrs, *library]
                            ):
                                inf_draw = True
                            if inf_turns:
                                # Extra turns kill if board power / drain can finish within library size
                                if len(library) >= 3:
                                    opp_life[:] = [0, 0, 0]
                            elif inf_all_draw and any(p.opp_draw_ping_damage > 0 for p in [*all_known, *library]):
                                opp_life[:] = [0, 0, 0]
                                opp_hands[:] = [0, 0, 0]
                                opp_blockers[:] = [0, 0, 0]
                                opp_flying_blockers[:] = [0, 0, 0]
                            elif inf_tokens:
                                if any(p.grants_team_haste_until_eot or p.tokens_have_haste for p in all_known):
                                    opp_life[:] = [0, 0, 0]
                                else:
                                    _add_tokens(60, power=1)
                            else:
                                immediate_outlet = (
                                    (inf_storm and any(p.is_storm_lifegain_reservoir for p in all_known))
                                    or (inf_storm and any(p.is_perm_etb_opp_mill for p in all_known))
                                    or (has_bouncer and inf_colorless and any(p.is_tap_opp_mill_artifact for p in all_known))
                                    or (inf_storm and any(p.is_storm_opp_mill for p in all_known))
                                    or (inf_storm and (inf_colored or pain_colored_rock) and any(p.has_extort for p in all_known))
                                    or (inf_storm and any(p.ast_spell_cast_ping > 0 for p in all_known))
                                    or (inf_etb and any(p.ast_etb_ping > 0 or p.ast_artifact_etb_ping > 0 or p.dies_drain > 0 or p.ast_dies_drain > 0 for p in all_known))
                                )
                                full_lib_access = inf_draw or (
                                    any(p.activated_sink_cost > 0 for p in all_bf_cmdrs) and (inf_colorless or inf_colored)
                                ) or (
                                    has_bouncer and inf_colored and any(p.pw_plus_draw > 0 or p.etb_draw > 0 for p in all_bf_cmdrs)
                                )
                                if immediate_outlet:
                                    opp_life[:] = [0, 0, 0]
                                    opp_hands[:] = [0, 0, 0]
                                    opp_blockers[:] = [0, 0, 0]
                                    opp_flying_blockers[:] = [0, 0, 0]
                                elif full_lib_access:
                                    lib_and_gy = [*all_known, *library, *graveyard]
                                    has_deck_outlet = (
                                        any(p.is_storm_lifegain_reservoir for p in lib_and_gy)
                                        or any(p.is_perm_etb_opp_mill for p in lib_and_gy)
                                        or (has_bouncer and any(p.is_tap_opp_mill_artifact for p in lib_and_gy))
                                        or any(p.is_storm_opp_mill for p in lib_and_gy)
                                        or (inf_colored and any(p.is_x_target_draw_shuffle for p in lib_and_gy))
                                        or (has_bouncer and inf_colored and any(p.returns_inst_sorc_from_gy for p in lib_and_gy) and any(p.steals_opp_library_card for p in lib_and_gy))
                                        or ((inf_colored or pain_colored_rock) and any(p.has_extort for p in lib_and_gy))
                                        or any(p.ast_spell_cast_ping > 0 for p in lib_and_gy)
                                        or (inf_colored and any(p.x_damage_each_opp_mult > 0 or p.is_x_team_overrun for p in lib_and_gy))
                                        or (
                                            has_bouncer
                                            and inf_colored
                                            and any(p.returns_inst_sorc_from_gy for p in lib_and_gy)
                                            and any(p.tokens_have_haste or p.grants_team_haste_until_eot for p in lib_and_gy)
                                        )
                                    )
                                    if has_deck_outlet:
                                        opp_life[:] = [0, 0, 0]
                                        opp_hands[:] = [0, 0, 0]
                                        opp_blockers[:] = [0, 0, 0]
                                        opp_flying_blockers[:] = [0, 0, 0]
                                    elif has_bouncer:
                                        bounce_lock_active = True
                                        opp_blockers[:] = [0, 0, 0]
                                        opp_flying_blockers[:] = [0, 0, 0]
                                elif has_bouncer:
                                    bounce_lock_active = True
                                    opp_blockers[:] = [0, 0, 0]
                                    opp_flying_blockers[:] = [0, 0, 0]
                        continue

                def _hold_burst_rock(card: CardProfile) -> bool:
                    if card.rock_burst_mana <= 0:
                        return False
                    proj_mana = raw_spendable - int(card.cmc) + card.rock_burst_mana
                    has_big_followup = any(
                        x is not card
                        and not x.is_land
                        and (
                            x.cmc >= 3
                            or x.tutor_target != "none"
                            or bool(x.combo_tags)
                            or x.is_ad_nauseam
                        )
                        and x.cmc <= proj_mana
                        for x in hand
                    ) or (not cmdr_on_board[0] and proj_mana >= int(cmdrs[0].cmc))
                    return not has_big_followup

                def _hold_turn_doubler(card: CardProfile) -> bool:
                    if card.turn_land_doubler_type == "":
                        return False
                    urborg_on = any(c.is_urborg for c in lands_in_play)
                    yavimaya_on = any(c.is_yavimaya for c in lands_in_play)
                    matching = sum(
                        1
                        for lnd in lands_in_play
                        if card.turn_land_doubler_type in lnd.basic_types
                        or (card.turn_land_doubler_type == "Swamp" and urborg_on)
                        or (card.turn_land_doubler_type == "Forest" and yavimaya_on)
                    )
                    return matching < 4 or mana_left < 3

                def _is_high_threat_commander(cm: CardProfile) -> bool:
                    return bool(
                        cm.cmc >= 5
                        or cm.name.strip().casefold() in combo_card_names
                        or bool(cm.combo_tags)
                        or cm.pw_polymorph_cost > 0
                        or cm.token_spell_cost_reduction
                        or cm.is_stax_piece
                        or (cm.transforms_on_board and cm.has_backface_wincon)
                        or cm.nonland_mana_bonus > 0
                        or cm.repeatable_bf_tutor_cost > 0
                        or cm.sac_treasures_bf_tutor_cost > 0
                    )

                def _is_proactive_low_mv_commander(cm: CardProfile) -> bool:
                    return cm.cmc <= 3 and (
                        _is_high_threat_commander(cm)
                        or cm.combat_tokens > 0
                        or cm.scales_tokens_per_attacking_subtype != ""
                        or cm.combat_draw_engine
                        or cm.draw_engine
                        or cm.upkeep_tokens > 0
                        or cm.spawns_tokens_on_opp_cast
                        or cm.lord_power_bonus > 0
                        or cm.activated_sink_cost > 0
                        or cm.combat_casts_gy_artifact
                        or (cm.cmc == 0 and has_zero_cmdr_synergy)
                    )

                def _cmdr_threat_mult(cm: CardProfile) -> float:
                    if _is_high_threat_commander(cm):
                        return 1.0
                    return 0.12 if cm.cmc <= 2 else 0.45

                def _try_defend_commander(
                    cm: CardProfile,
                    *,
                    on_stack: bool,
                    cur_colors: Counter[str],
                ) -> bool:
                    nonlocal disruptions_used, life_total, silence_active_this_turn
                    if silence_active_this_turn or any(
                        b.grants_protection_or_silence and not b.grants_creature_shroud_hexproof
                        for b in battlefield
                    ):
                        return True
                    sac_sil = next((b for b in battlefield if b.sac_for_silence), None)
                    if sac_sil is not None:
                        battlefield.remove(sac_sil)
                        summoning_sick.discard(id(sac_sil))
                        graveyard.append(sac_sil)
                        _on_creature_dies(is_token=False)
                        silence_active_this_turn = True
                        disruptions_used += 1
                        return True
                    avail_now = mana_left + _spendable_treasures() + _spendable_spirit_guides()
                    if on_stack:
                        if cm.is_legendary and any(
                            b.uncounterable_legendary_only and id(b) not in summoning_sick
                            for b in battlefield
                        ):
                            return True
                        if cm.is_creature and any(
                            lnd.makes_uncounterable and lnd.uncounterable_creatures_only
                            for lnd in lands_in_play
                        ):
                            return True
                        if (
                            any(
                                lnd.makes_uncounterable and not lnd.uncounterable_creatures_only
                                for lnd in lands_in_play
                            )
                            and avail_now >= 1
                            and (cur_colors["U"] > 0 or _spendable_treasures() > 0)
                        ):
                            _spend_mana(1)
                            return True
                    elif cm.is_creature and any(
                        b.grants_creature_shroud_hexproof for b in battlefield
                    ):
                        return True

                    if not _is_high_threat_commander(cm) and cm.cmc <= 3:
                        return False

                    opp_disc = sum(b.opp_turn_cost_reduction for b in battlefield)
                    prot_cands: list[tuple[bool, int, CardProfile]] = []
                    for hc in hand:
                        if on_stack:
                            valid = hc.interaction_kind in (
                                "any_counter",
                                "noncreature_counter",
                                "redirect_or_veil",
                            ) or (hc.grants_protection_or_silence and hc.is_instant_or_sorcery)
                        else:
                            valid = hc.interaction_kind in (
                                "any_counter",
                                "noncreature_counter",
                                "redirect_or_veil",
                            ) or (hc.grants_protection_or_silence and hc.has_flash_or_instant)
                        if not valid:
                            continue
                        pcost, pok = _card_cost_and_payable(
                            hc,
                            cur_colors,
                            opp_turn_discount=opp_disc if not on_stack else 0,
                            allow_pitch=(turn >= 2),
                        )
                        if pok and pcost <= avail_now:
                            can_bb = False
                            eff_p = pcost
                            if hc.buyback_cost > 0:
                                bbc, bbok = _card_cost_and_payable(
                                    hc,
                                    cur_colors,
                                    opp_turn_discount=opp_disc if not on_stack else 0,
                                    allow_pitch=(turn >= 2),
                                    include_buyback=True,
                                )
                                if bbok and bbc <= avail_now:
                                    can_bb = True
                                    eff_p = bbc
                            prot_cands.append((can_bb, eff_p, hc))
                    if not prot_cands:
                        return False
                    prot_cands.sort(
                        key=lambda item: (
                            0 if item[0] else 1,
                            0 if item[2].is_free_interaction else 1,
                            item[1],
                            item[2].cmc,
                        )
                    )
                    best_bb, best_cost, best_prot = prot_cands[0]
                    if best_cost > 0:
                        _spend_mana(best_cost)
                    life_total -= best_prot.life_cost_on_cast
                    if not best_bb:
                        hand.remove(best_prot)
                        graveyard.append(best_prot)
                    disruptions_used += 1
                    return rng.random() >= prof.protected_haymaker_removal_prob

                def _is_fast_mana_positive(c: CardProfile) -> bool:
                    return (
                        c.rock_net_mana >= 2
                        or c.rock_burst_mana >= 2
                        or c.ritual_net_mana > 0
                        or (c.rock_net_mana > 0 and c.cmc == 0)
                    )

                def _is_setup_ramp(c: CardProfile) -> bool:
                    return (
                        c.is_dork
                        or (c.tap_creature_for_mana and not c.is_land)
                        or c.is_land_aura
                        or c.rock_net_mana > 0
                        or c.rock_burst_mana > 0
                        or c.land_ramp_count > 0
                        or c.artifact_ramp_count > 0
                        or c.tasigur_cost_reducer > 0
                        or (c.recurring_treasures > 0 and c.cmc == 1)
                        or c.clone_scope == "land"
                    )

                def _leaves_mana_and_pips_for_cmdr(
                    cand: CardProfile,
                    cm: CardProfile,
                    c_idx: int,
                    *,
                    use_cheat: bool,
                ) -> bool:
                    c_eff, _ = _card_cost_and_payable(cand, color_sources)
                    refund = 0
                    if cand.rock_burst_mana > 0:
                        refund = cand.rock_burst_mana
                    elif cand.rock_net_mana > 0 and (
                        (not cand.mox_metalcraft or _artifact_count() + 1 >= 3)
                        and (not cand.mox_requires_legendary or _has_legendary_creature_or_pw())
                    ):
                        refund = cand.rock_net_mana
                    elif cand.is_land_aura and lands_in_play:
                        refund = 1
                    elif cand.land_ramp_count > 0 and cand.land_ramp_untapped:
                        refund = cand.land_ramp_count
                    elif cand.ritual_net_mana > 0:
                        refund = int(cand.cmc) + cand.ritual_net_mana
                    cmdr_eff, _ = _card_cost_and_payable(
                        cm,
                        color_sources,
                        commander_casts=cmdr_casts[c_idx],
                        use_cmdr_cheat=use_cheat,
                    )
                    if cmdr_eff > (spendable_total - c_eff + refund):
                        return False
                    shortfall = 0
                    for col in ("W", "U", "B", "R", "G"):
                        need = cand.pip_counts.get(col, 0) + cm.pip_counts.get(col, 0)
                        extra_col = 1 if (refund > 0 and col in cand.produced_mana) else 0
                        shortfall += max(0, need - (color_sources[col] + extra_col))
                    return shortfall <= _spendable_treasures()

                proactive_cmdr_target: tuple[int, CardProfile, bool] | None = None
                for c_idx, cm in sorted(enumerate(cmdrs), key=lambda ic: (ic[1].cmc, ic[0])):
                    if cmdr_on_board[c_idx]:
                        continue
                    if cmdr_casts[c_idx] > 0 and cm.cmc <= 3 and not _is_high_threat_commander(cm):
                        continue
                    delve_cheap = (
                        cm.has_delve
                        and _card_cost_and_payable(
                            cm, color_sources, commander_casts=cmdr_casts[c_idx]
                        )[0]
                        <= 2
                    )
                    if not (_is_proactive_low_mv_commander(cm) or delve_cheap):
                        continue
                    if not _is_high_threat_commander(cm) and any(
                        c.is_ad_nauseam and _is_castable_now(c, respect_reserve=False)
                        for c in hand
                    ):
                        continue
                    use_c = cm.cmdr_cheat_cost > 0 and attackers > 0
                    if _is_castable_now(
                        cm,
                        commander_casts=cmdr_casts[c_idx],
                        use_cmdr_cheat=use_c,
                        respect_reserve=False,
                    ):
                        proactive_cmdr_target = (c_idx, cm, use_c)
                        break

                def _breach_ready_after(cost_spent: int) -> bool:
                    has_led_acc = any(
                        "breach_fuel" in x.combo_tags and x.is_artifact and x.cmc == 0 and x.rock_burst_mana == 0
                        for x in [*battlefield, *hand, *graveyard]
                    )
                    has_petal_acc = any(
                        x.rock_burst_mana > 0 and x.cmc == 0
                        for x in [*battlefield, *hand, *graveyard]
                    )
                    fast_b = (3 if has_led_acc else 0) + (1 if has_petal_acc else 0)
                    gy_pool = len(graveyard) + (len(hand) if has_led_acc else 0)
                    has_payoff = any(
                        (
                            ("breach_fuel" in x.combo_tags and x.is_instant_or_sorcery)
                            or x.tutor_target != "none"
                            or x.wheel_mode != "none"
                            or x.name_cf in combo_card_names
                        )
                        and "underworld_breach" not in x.combo_tags
                        for x in [*hand, *graveyard]
                    )
                    return (spendable_total - cost_spent + fast_b) >= 2 and gy_pool >= 4 and has_payoff

                low_plays = [
                    c
                    for c in hand
                    if not c.is_land
                    and not c.has_x_cost
                    and c.cmc <= 2
                    and _is_castable_now(
                        c,
                        respect_reserve=(
                            reserve_mana > 0
                            and c.rock_net_mana == 0
                            and c.rock_burst_mana == 0
                            and c.ritual_net_mana == 0
                            and not c.is_stax_piece
                            and not c.is_parasitic_draw
                        ),
                    )
                    and not c.is_interaction
                    and not c.is_reanimate
                    and not c.is_polymorph_spell
                    and not ("underworld_breach" in c.combo_tags and not _breach_ready_after(int(c.cmc)))
                    and not (
                        "breach_fuel" in c.combo_tags
                        and c.is_instant_or_sorcery
                        and not any("underworld_breach" in x.combo_tags for x in [*battlefield, *hand])
                    )
                    and not (
                        c.etb_when_milled
                        and not c.draw_engine
                        and not c.is_dork
                        and c.power <= 1
                        and turn <= 3
                    )
                    and not _hold_burst_rock(c)
                    and not _hold_turn_doubler(c)
                    and not (hold_flash_for_opp_turns and c.has_flash_or_instant)
                    and (
                        proactive_cmdr_target is None
                        or _is_fast_mana_positive(c)
                        or (
                            _is_setup_ramp(c)
                            and _leaves_mana_and_pips_for_cmdr(
                                c,
                                proactive_cmdr_target[1],
                                proactive_cmdr_target[0],
                                use_cheat=proactive_cmdr_target[2],
                            )
                        )
                    )
                ]
                def _low_play_sort_key(c: CardProfile) -> tuple[int, float]:
                    if _is_fast_mana_positive(c):
                        return (0, c.cmc)
                    if turn == 1 and c.cmc <= 1 and (
                        c.is_dork or c.is_land_aura or c.recurring_treasures > 0
                    ):
                        return (1, c.cmc)
                    if c.tutor_target != "none" and c.tutor_to_top:
                        return (2 if turn == 1 else 1, c.cmc)
                    if (
                        c.is_parasitic_draw
                        or c.is_stax_piece
                        or c.cantrip
                        or c.is_dork
                        or c.is_land_aura
                        or c.artifact_ramp_count > 0
                        or c.sac_spell_draw > 0
                        or c.creates_tokens_on_cast > 0
                        or (c.recurring_treasures > 0 and c.cmc <= 2)
                        or c.grants_creatures_tap_mana
                        or c.tokens_tap_for_mana
                        or c.leave_gy_tokens > 0
                        or c.mill_drain_card_types
                    ):
                        return (3 if turn == 1 else 2, c.cmc)
                    if (
                        c.rock_net_mana > 0
                        or c.rock_burst_mana > 0
                        or c.land_ramp_count > 0
                        or c.tasigur_cost_reducer > 0
                        or c.tutor_target != "none"
                    ):
                        return (4 if turn == 1 else 3, c.cmc)
                    return (5 if turn == 1 else 4, c.cmc)

                low_plays.sort(key=_low_play_sort_key)
                if low_plays:
                    card = low_plays[0]
                    _pay_for_card(card, color_sources)
                    hand.remove(card)
                    _resolve_cast(card, zone_source="hand")
                    made_progress = True
                    continue

                pod_casters = [
                    c
                    for c in hand
                    if c.pod_tutor_delta > 0
                    and spendable_total >= int(c.cmc) + (1 if c.is_repeatable_pod else 0)
                    and _can_pay_pips(
                        c,
                        color_sources,
                        treasure_count=_spendable_treasures(),
                        commander_on_board=any(cmdr_on_board),
                    )
                    and not c.is_land
                ]
                def _pod_matches(sac_mv: int, pod_c: CardProfile) -> list[Any]:
                    target_mv = sac_mv + pod_c.pod_tutor_delta
                    out = [
                        c
                        for c in library
                        if c.is_creature
                        and (
                            int(c.cmc) == target_mv
                            if pod_c.pod_exact_mv
                            else (sac_mv < int(c.cmc) <= target_mv)
                        )
                        and (
                            c.is_boss_creature
                            or c.untap_multiplier > 1
                            or c.is_wincon
                            or c.tasigur_cost_reducer > 0
                            or c.draw_engine
                        )
                    ]
                    out.sort(
                        key=lambda c: (
                            4 if c.is_boss_creature else (3 if c.untap_multiplier > 1 else (2 if c.tasigur_cost_reducer > 0 else 1)),
                            1 if c.has_intrinsic_self_protection else 0,
                            c.cmc,
                        ),
                        reverse=True,
                    )
                    return out

                pod_executed = False
                for pod in pod_casters:
                    pod_cost = int(pod.cmc) + (1 if pod.is_repeatable_pod else 0)
                    if spendable_total < pod_cost or life_total <= pod.life_cost_on_cast:
                        continue
                    if cmdr_on_board[0]:
                        c_matches = _pod_matches(int(cmdrs[0].cmc), pod)
                        if c_matches:
                            boss = c_matches[0]
                            _spend_mana(pod_cost)
                            life_total -= pod.life_cost_on_cast
                            hand.remove(pod)
                            if pod.is_instant_or_sorcery:
                                graveyard.append(pod)
                            else:
                                battlefield.append(pod)
                            cmdr_on_board[0] = False
                            library.remove(boss)
                            battlefield.append(boss)
                            summoning_sick.add(id(boss))
                            _resolve_etb(boss)
                            _maybe_remove_haymaker(boss)
                            pod_executed = True
                            break
                    sac_cands_pod = sorted(
                        (
                            p
                            for p in battlefield
                            if p.is_creature and not p.is_boss_creature and p.untap_multiplier <= 1
                        ),
                        key=lambda p: (-p.cmc, 1 if p.draw_engine else 0),
                    )
                    for sac_p in sac_cands_pod:
                        p_matches = _pod_matches(int(sac_p.cmc), pod)
                        if not p_matches:
                            continue
                        hit_p = p_matches[0]
                        if (
                            hit_p.untap_multiplier > 1
                            or hit_p.is_boss_creature
                            or (not sac_p.draw_engine and (hit_p.draw_engine or hit_p.tasigur_cost_reducer > 0))
                        ):
                            _spend_mana(pod_cost)
                            life_total -= pod.life_cost_on_cast
                            hand.remove(pod)
                            if pod.is_instant_or_sorcery:
                                graveyard.append(pod)
                            else:
                                battlefield.append(pod)
                            battlefield.remove(sac_p)
                            graveyard.append(sac_p)
                            _on_creature_dies(is_token=False)
                            if hit_p not in library:
                                ref_matches = _pod_matches(int(sac_p.cmc), pod)
                                hit_p = ref_matches[0] if ref_matches else None
                            if hit_p is not None:
                                library.remove(hit_p)
                                battlefield.append(hit_p)
                                summoning_sick.add(id(hit_p))
                                _resolve_etb(hit_p)
                                _maybe_remove_haymaker(hit_p)
                            pod_executed = True
                            break
                    if pod_executed:
                        break
                if pod_executed:
                    made_progress = True
                    continue

                casted_a_cmdr = False
                for idx, cm in sorted(enumerate(cmdrs), key=lambda ic: (ic[1].cmc, ic[0])):
                    if cmdr_on_board[idx]:
                        continue
                    if cmdr_casts[idx] > 0 and cm.cmc <= 3 and not _is_high_threat_commander(cm):
                        continue
                    if not _is_high_threat_commander(cm) and any(
                        c.is_ad_nauseam and _is_castable_now(c, respect_reserve=False)
                        for c in hand
                    ):
                        continue
                    use_cheat = cm.cmdr_cheat_cost > 0 and attackers > 0
                    want_backup_hold = (
                        prof.bracket >= 4
                        and cm.cmc >= 4
                        and cmdr_casts[idx] == 0
                        and turn < 5
                        and (
                            any(lnd.makes_uncounterable for lnd in lands_in_play)
                            or any(
                                (c.interaction_kind in ("any_counter", "noncreature_counter") or (c.grants_protection_or_silence and c.is_instant_or_sorcery))
                                and c.cmc == 1
                                for c in hand
                            )
                        )
                    )
                    cmdr_eff_cost, cmdr_pips = _card_cost_and_payable(
                        cm,
                        color_sources,
                        commander_casts=cmdr_casts[idx],
                        use_cmdr_cheat=use_cheat,
                    )
                    if (
                        want_backup_hold
                        and cmdr_pips
                        and cmdr_eff_cost <= spendable_total
                        and spendable_total < cmdr_eff_cost + 1
                    ):
                        continue
                    if _is_castable_now(
                        cm,
                        commander_casts=cmdr_casts[idx],
                        use_cmdr_cheat=use_cheat,
                        respect_reserve=(reserve_mana > 0 and cm.cmc >= 4 and not cm.draw_engine),
                    ):
                        # Proactively cast Silence / Grand Abolisher / Voice of Victory before a key commander when affordable
                        if (
                            not silence_active_this_turn
                            and prof.bracket >= 4
                            and turn >= 2
                            and (_is_high_threat_commander(cm) or _is_proactive_low_mv_commander(cm))
                        ):
                            sil = next(
                                (
                                    c
                                    for c in hand
                                    if c.grants_protection_or_silence
                                    and not c.grants_creature_shroud_hexproof
                                    and (c.is_instant_or_sorcery or c.is_creature)
                                    and not c.is_interaction
                                    and c.cmc <= 2
                                ),
                                None,
                            )
                            if sil is not None:
                                s_cost, s_ok = _card_cost_and_payable(sil, color_sources)
                                avail_now = mana_left + _spendable_treasures() + _spendable_spirit_guides()
                                comb_shortfall = sum(
                                    max(0, sil.pip_counts.get(col, 0) + cm.pip_counts.get(col, 0) - color_sources[col])
                                    for col in ("W", "U", "B", "R", "G")
                                )
                                if (
                                    s_ok
                                    and (cmdr_eff_cost + s_cost) <= avail_now
                                    and comb_shortfall <= (_spendable_treasures() + _spendable_spirit_guides())
                                ):
                                    _pay_for_card(sil, color_sources)
                                    hand.remove(sil)
                                    if sil.is_instant_or_sorcery:
                                        graveyard.append(sil)
                                    else:
                                        battlefield.append(sil)
                                        summoning_sick.add(id(sil))
                                        _on_spell_cast(sil, is_inst_sorc=False)
                                        _resolve_etb(sil)
                                    silence_active_this_turn = True
                                    color_sources = _color_sources_for_turn()

                        _pay_for_card(
                            cm,
                            color_sources,
                            commander_casts=cmdr_casts[idx],
                            use_cmdr_cheat=use_cheat,
                        )
                        if not use_cheat:
                            cmdr_casts[idx] += 1

                        p_cast_disrupt = prof.cmdr_cast_disrupt_prob * _cmdr_threat_mult(cm) * _opp_hand_ratio()
                        disrupt_roll = rng.random() < p_cast_disrupt
                        if disrupt_roll:
                            _spend_opp_cards(1)
                        is_stack_counter = disrupt_roll and (rng.random() < prof.cmdr_stack_counter_share)
                        if is_stack_counter and not _try_defend_commander(
                            cm, on_stack=True, cur_colors=color_sources
                        ):
                            cmdr_on_board[idx] = False
                            commander_removals_by_t6 += 1
                            made_progress = True
                            casted_a_cmdr = True
                            break

                        cmdr_on_board[idx] = True
                        cmdr_entered_turn[idx] = turn
                        cmdr_loyalty[idx] = cm.starting_loyalty
                        if idx == 0 and commander_cast_turn is None:
                            commander_cast_turn = turn
                        _on_spell_cast(cm, is_inst_sorc=False)
                        _resolve_etb(cm)
                        if cm.is_planeswalker:
                            _activate_pw_commander(idx)
                        if (
                            disrupt_roll
                            and not is_stack_counter
                            and cmdr_on_board[idx]
                            and not _try_defend_commander(cm, on_stack=False, cur_colors=color_sources)
                        ):
                            cmdr_on_board[idx] = False
                            commander_removals_by_t6 += 1
                        made_progress = True
                        casted_a_cmdr = True
                        break
                if casted_a_cmdr:
                    continue

                activated_pw = False
                for idx in range(len(cmdrs)):
                    if _activate_pw_commander(idx):
                        activated_pw = True
                if activated_pw:
                    made_progress = True
                    continue

                # Stranded bosses in hand get swapped immediately via Scroll Rack before Polymorph/Jace lines
                if any(c.is_boss_creature or c.is_boss_planeswalker for c in hand):
                    racked_boss = False
                    for rack in battlefield:
                        if rack.topdeck_swap_cost > 0 and rack_used_turn.get(id(rack), 0) < turn:
                            if _activate_scroll_rack(rack):
                                racked_boss = True
                                break
                    if racked_boss:
                        made_progress = True
                        continue

                # Chapter II Urza's Saga Construct token when Polymorph/Jace needs fodder immediately
                if (
                    is_poly_deck
                    and tokens_count == 0
                    and (
                        any(c.is_polymorph_spell for c in hand)
                        or any(
                            cm.pw_polymorph_cost > 0
                            and cmdr_on_board[i]
                            and cmdr_loyalty[i] >= cm.pw_polymorph_cost
                            for i, cm in enumerate(cmdrs)
                        )
                    )
                ):
                    saga_ch2 = next(
                        (
                            lnd
                            for lnd in lands_in_play
                            if lnd.is_construct_saga
                            and saga_entered_turn.get(id(lnd), turn) + 1 == turn
                            and saga_construct_used_turn.get(id(lnd), 0) < turn
                        ),
                        None,
                    )
                    if saga_ch2 is not None and mana_left + _spendable_treasures() >= 3:
                        _spend_mana(3)
                        _add_tokens(1, frozenset(), frozenset({"construct", "artifact_token"}))
                        saga_construct_used_turn[id(saga_ch2)] = turn
                        made_progress = True
                        continue

                # Activated Polymorph artifacts on battlefield (e.g. Proteus Staff)
                activated_poly_art = False
                if tokens_count > 0 and any(c.is_creature for c in library):
                    for perm in battlefield:
                        if (
                            perm.activated_polymorph_cost > 0
                            and poly_art_used_turn.get(id(perm), 0) < turn
                            and mana_left + _spendable_treasures() >= perm.activated_polymorph_cost
                        ):
                            _spend_mana(perm.activated_polymorph_cost)
                            poly_art_used_turn[id(perm)] = turn
                            _execute_polymorph(
                                perm.polymorph_hits_count,
                                allow_artifact=perm.polymorph_allows_artifact,
                                allow_pw=perm.polymorph_allows_planeswalker,
                            )
                            activated_poly_art = True
                            break
                if activated_poly_art:
                    made_progress = True
                    continue

                def _poly_has_fodder(cand: CardProfile) -> bool:
                    if cand.activated_polymorph_cost > 0:
                        return True
                    return cand.is_polymorph_spell and (
                        tokens_count > 0
                        or (
                            cand.polymorph_allows_artifact
                            and any(
                                "Artifact" in p.card_types and not p.is_wincon and p.cmc <= 2
                                for p in battlefield
                            )
                        )
                    )

                def _wheel_worth_casting(cand: CardProfile) -> bool:
                    if cand.wheel_mode == "none":
                        return True
                    if len(hand) <= 4 or any(x.is_boss_creature or x.is_boss_planeswalker for x in hand):
                        return True
                    return not any(
                        x is not cand
                        and (x.is_polymorph_spell or x.draw_engine or x.tutor_target != "none")
                        for x in hand
                    )

                # Free discard outlet (e.g. Psychic Frog) enables Reanimator / Delve setups
                if any(b.has_free_discard_outlet for b in battlefield) and hand:
                    if any(c.is_reanimate for c in hand):
                        boss_h = next(
                            (c for c in hand if c.is_boss_creature or c.untap_multiplier > 1),
                            None,
                        )
                        if boss_h is not None:
                            hand.remove(boss_h)
                            graveyard.append(boss_h)
                            made_progress = True
                            continue

                def _has_reanimate_target(rean_card: CardProfile, *, from_gy: bool = False) -> bool:
                    rcost = rean_card.gy_cast_cost if from_gy else int(rean_card.cmc)
                    return any(
                        (
                            g.is_creature
                            or (rean_card.reanimate_allows_noncreature and not g.is_land and not g.is_instant_or_sorcery)
                        )
                        and g.cmc <= rean_card.reanimate_max_cmc
                        and (not rean_card.reanimate_nonlegendary_only or not g.is_legendary)
                        and (not rean_card.reanimate_lose_mv_life or life_total > int(g.cmc))
                        and (
                            ("underworld_breach" in g.combo_tags and _breach_ready_after(rcost))
                            or (
                                "underworld_breach" not in g.combo_tags
                                and (
                                    g.name_cf in combo_card_names
                                    or g.is_boss_creature
                                    or g.untap_multiplier > 1
                                    or g.cmc >= 3
                                    or g.draw_engine
                                    or g.is_parasitic_treasure
                                    or g.nonland_mana_bonus > 0
                                    or g.tasigur_cost_reducer > 0
                                    or g.is_bloom_tender
                                )
                            )
                        )
                        for g in graveyard
                    )

                any_cmdr_on_mid = any(cmdr_on_board)
                mid_plays = [
                    c
                    for c in hand
                    if not c.is_land
                    and not (
                        c.has_x_cost
                        and not c.has_x_populate
                        and not (c.is_creature and c.draw_engine and not c.is_wincon)
                    )
                    and not c.is_x_creature_tutor_to_bf
                    and not (c.ast_ritual_per != "none" or c.untaps_all_lands)
                    and not (
                        c.grants_turn_inst_sorc_flashback
                        and sum(1 for g in graveyard if g.is_instant_or_sorcery and not g.is_interaction) < 2
                        and not (c.modal_both_with_commander and c.wheel_mode != "none")
                    )
                    and not (
                        c.mass_team_copy_until_eot
                        and (
                            (
                                sum(1 for p in battlefield if p.is_creature)
                                + sum(1 for i, on in enumerate(cmdr_on_board) if on and cmdrs[i].is_creature)
                                + tokens_count
                            )
                            < 4
                        )
                    )
                    and not (
                        c.creates_temp_copy_token
                        and not any(
                            (p.is_creature or p.is_artifact) and (c.copy_token_nonlegendary or not p.is_legendary)
                            for p in _active_permanents()
                        )
                    )
                    and not (hold_flash_for_opp_turns and c.has_flash_or_instant and not c.is_ad_nauseam)
                    and _wheel_worth_casting(c)
                    and (
                        c.is_static_mid_play
                        or _poly_has_fodder(c)
                        or bool(_effective_affinity_types(c))
                        or (c.is_devotion_drain and any_cmdr_on_mid)
                        or (c.is_reanimate and _has_reanimate_target(c))
                        or (c.is_dredge > 0 and any(g.is_land for g in graveyard))
                    )
                    and _is_castable_now(
                        c,
                        respect_reserve=(
                            reserve_mana > 0
                            and not c.is_ad_nauseam
                            and not c.is_stax_any
                            and not c.auto_counter_per_turn
                            and not c.has_combo_tags
                        ),
                    )
                ]
                mid_plays.sort(key=lambda c: (c.mid_play_sort_tier, c.cmc))
                if mid_plays:
                    card = mid_plays[0]
                    _pay_for_card(card, color_sources)
                    hand.remove(card)
                    _resolve_cast(card, zone_source="hand")
                    made_progress = True
                    continue

                # X-cost creature battlefield tutors (Chord of Calling / Finale of Devastation / GSZ)
                x_tut_acted = False
                for xtut in [
                    c
                    for c in hand
                    if c.is_x_creature_tutor_to_bf
                    and not (hold_flash_for_opp_turns and c.has_flash_or_instant and turn <= 2)
                ]:
                    conv_tot, conv_cols = _convoke_state() if xtut.has_convoke else (0, Counter())
                    if xtut.has_convoke:
                        rem_pips, unpaid_pips, tapped_pips, tapped_cols = _compute_convoke_plan(
                            xtut, 0, conv_tot, conv_cols
                        )
                        shortfall = sum(
                            max(0, need - color_sources[col])
                            for col, need in unpaid_pips.items()
                            if col in ("W", "U", "B", "R", "G")
                        )
                        pips_ok = shortfall <= (_spendable_treasures() + _spendable_spirit_guides())
                        leftover_bodies = max(0, conv_tot - tapped_pips)
                    else:
                        rem_pips = xtut.colored_pips
                        tapped_pips = 0
                        tapped_cols = Counter()
                        pips_ok = _can_pay_pips(
                            xtut,
                            color_sources,
                            treasure_count=_spendable_treasures() + _spendable_spirit_guides(),
                            commander_on_board=any(cmdr_on_board),
                        )
                        leftover_bodies = 0
                    budget_xt = max(0, spendable_total - (reserve_mana if not xtut.has_flash_or_instant else 0))
                    if not pips_ok or rem_pips > budget_xt:
                        continue
                    max_x = (budget_xt - rem_pips) + leftover_bodies
                    pool_xt: list[tuple[str, Any]] = [("lib", x) for x in library]
                    if xtut.x_tutor_can_from_gy:
                        pool_xt.extend(("gy", x) for x in graveyard)
                    xt_cands = [
                        (zn, c)
                        for zn, c in pool_xt
                        if c.is_creature
                        and c.cmc <= max_x
                        and (not xtut.x_tutor_green_only or "G" in c.card_colors)
                        and (
                            c.untap_multiplier > 1
                            or c.is_boss_creature
                            or c.tasigur_cost_reducer > 0
                            or (c.draw_engine and c.cmc >= 2)
                            or c.name_cf in combo_card_names
                        )
                    ]
                    if xt_cands:
                        xt_src, xt_hit = max(
                            xt_cands,
                            key=lambda zc: (
                                4 if zc[1].untap_multiplier > 1 else (3 if zc[1].is_boss_creature else (2 if zc[1].tasigur_cost_reducer > 0 else 1)),
                                zc[1].cmc,
                            ),
                        )
                        x_needed = int(xt_hit.cmc)
                        bodies_for_x = min(x_needed, leftover_bodies)
                        mana_for_xt = rem_pips + (x_needed - bodies_for_x)
                        if xtut.has_convoke:
                            convoke_tapped_total += tapped_pips + bodies_for_x
                            for col, cnt in tapped_cols.items():
                                convoke_tapped_by_color[col] += cnt
                        _spend_mana(mana_for_xt)
                        hand.remove(xtut)
                        graveyard.append(xtut)
                        _on_spell_cast(xtut, is_inst_sorc=True)
                        if xt_src == "lib":
                            library.remove(xt_hit)
                            _shuffle_library()
                        else:
                            graveyard.remove(xt_hit)
                        battlefield.append(xt_hit)
                        summoning_sick.add(id(xt_hit))
                        _resolve_etb(xt_hit)
                        _maybe_remove_haymaker(xt_hit)
                        x_tut_acted = True
                        break
                if x_tut_acted:
                    made_progress = True
                    continue

                adv_creats = [c for c in adventure_exile if _is_castable_now(c)]
                if adv_creats:
                    ac = adv_creats[0]
                    _pay_for_card(ac, color_sources)
                    adventure_exile.remove(ac)
                    _resolve_cast(ac, zone_source="hand")
                    made_progress = True
                    continue

                imp_cands = [
                    (c, exp)
                    for c, exp in impulse_zone
                    if not c.is_land
                    and not c.has_x_cost
                    and not c.is_interaction
                    and (not c.is_polymorph_spell or _poly_has_fodder(c))
                    and _wheel_worth_casting(c)
                    and _is_castable_now(c)
                ]
                if imp_cands:
                    imp_c, imp_exp = imp_cands[0]
                    _pay_for_card(imp_c, color_sources)
                    impulse_zone.remove((imp_c, imp_exp))
                    _resolve_cast(imp_c, zone_source="impulse")
                    made_progress = True
                    continue

                adv_halves = [
                    c
                    for c in hand
                    if c.has_adventure
                    and not hold_flash_for_opp_turns
                    and c.adventure_cmc <= spendable_total
                ]
                if adv_halves:
                    ah = adv_halves[0]
                    _spend_mana(ah.adventure_cmc)
                    hand.remove(ah)
                    _resolve_cast(ah, zone_source="adventure")
                    made_progress = True
                    continue

                # Underworld Breach active: crack LED / 0-MV burst rock on board and escape GY spells!
                breach_active_on_bf = (
                    not combo_assembled
                    and breach_actions_this_turn < 12
                    and any("underworld_breach" in b.combo_tags for b in battlefield)
                )
                if breach_active_on_bf:
                    led_bf = next(
                        (
                            b
                            for b in battlefield
                            if "breach_fuel" in b.combo_tags and b.is_artifact and b.cmc == 0 and b.rock_burst_mana == 0
                        ),
                        None,
                    )
                    if led_bf is not None:
                        battlefield.remove(led_bf)
                        if not turn_gy_play_active:
                            graveyard.extend(hand)
                            graveyard.append(led_bf)
                        hand.clear()
                        mana_left += 3 + _nonland_mana_bonus_total()
                        treasure_count += 1
                        breach_actions_this_turn += 1
                        made_progress = True
                        continue

                    petal_bf = next(
                        (
                            b
                            for b in battlefield
                            if b.rock_burst_mana > 0 and b.is_artifact and b.cmc == 0
                        ),
                        None,
                    )
                    if petal_bf is not None:
                        battlefield.remove(petal_bf)
                        if not turn_gy_play_active:
                            graveyard.append(petal_bf)
                        mana_left += petal_bf.rock_burst_mana + _nonland_mana_bonus_total()
                        breach_actions_this_turn += 1
                        made_progress = True
                        continue

                    esc_cands = [
                        g
                        for g in graveyard
                        if not g.is_land
                        and not g.is_interaction
                        and "underworld_breach" not in g.combo_tags
                        and id(g) not in escaped_non_fuel_ids
                        and len(graveyard) - 1 >= 3
                        and (
                            ("breach_fuel" in g.combo_tags and (g.is_artifact or g.is_instant_or_sorcery))
                            or g.rock_burst_mana > 0
                            or g.ritual_net_mana > 0
                            or g.tutor_target != "none"
                            or g.wheel_mode != "none"
                        )
                        and _is_castable_now(g, respect_reserve=False)
                    ]
                    if esc_cands:
                        esc_cands.sort(
                            key=lambda g: (
                                0 if ("breach_fuel" in g.combo_tags and g.is_artifact) else (
                                    1 if (_is_fast_mana_positive(g) or g.rock_burst_mana > 0) else (
                                        2 if g.tutor_target != "none" else 3
                                    )
                                ),
                                g.cmc,
                            )
                        )
                        esc_c = esc_cands[0]
                        if "breach_fuel" not in esc_c.combo_tags and esc_c.rock_burst_mana == 0:
                            escaped_non_fuel_ids.add(id(esc_c))
                        _pay_for_card(esc_c, color_sources)
                        graveyard.remove(esc_c)
                        _consume_delve(3)
                        _on_cards_leave_gy([esc_c])
                        breach_actions_this_turn += 1
                        _resolve_cast(esc_c, zone_source="yawg_will" if turn_gy_play_active else "hand")
                        made_progress = True
                        continue

                gy_casts = [
                    g
                    for g in graveyard
                    if g.has_graveyard_cast
                    and not g.is_interaction
                    and (not g.is_polymorph_spell or _poly_has_fodder(g))
                    and (not g.is_reanimate or _has_reanimate_target(g, from_gy=True))
                    and len(graveyard) - 1 >= g.gy_exile_cards_cost
                    and (
                        g.flashback_sac_creatures == 0
                        or (
                            (
                                tokens_count
                                + sum(
                                    1
                                    for p in battlefield
                                    if p.is_creature and not p.is_boss_creature and p.untap_multiplier <= 1 and not p.draw_engine
                                )
                                >= g.flashback_sac_creatures
                            )
                            and any(
                                x.is_creature and (x.is_boss_creature or x.untap_multiplier > 1) and x.cmc <= g.reanimate_max_cmc
                                for x in graveyard
                            )
                        )
                    )
                    and (
                        g.flashback_sac_creatures > 0
                        or (
                            _card_cost_and_payable(g, color_sources, override_base_cost=g.gy_cast_cost)[1]
                            and _card_cost_and_payable(g, color_sources, override_base_cost=g.gy_cast_cost)[0] <= spendable_total
                        )
                    )
                ]
                if gy_casts:
                    gc_card = gy_casts[0]
                    if gc_card.flashback_sac_creatures > 0:
                        sac_needed = gc_card.flashback_sac_creatures
                        tok_sac = min(sac_needed, tokens_count)
                        if tok_sac > 0:
                            _remove_tokens(tok_sac)
                            summoning_sick_tokens = max(0, summoning_sick_tokens - tok_sac)
                            for _ in range(tok_sac):
                                _on_creature_dies(is_token=True)
                            sac_needed -= tok_sac
                        if sac_needed > 0:
                            fodder_creats = sorted(
                                (
                                    p
                                    for p in battlefield
                                    if p.is_creature and not p.is_boss_creature and p.untap_multiplier <= 1 and not p.draw_engine
                                ),
                                key=lambda p: (p.power, p.cmc),
                            )
                            for victim in fodder_creats[:sac_needed]:
                                battlefield.remove(victim)
                                graveyard.append(victim)
                                _on_creature_dies(is_token=False)
                    else:
                        _pay_for_card(gc_card, color_sources, override_base_cost=gc_card.gy_cast_cost)
                    graveyard.remove(gc_card)
                    if gc_card.gy_exile_cards_cost > 0:
                        _consume_delve(gc_card.gy_exile_cards_cost)
                    _on_cards_leave_gy([gc_card])
                    _resolve_cast(gc_card, zone_source="graveyard")
                    made_progress = True
                    continue

                # Retrace nonland permanents from graveyard when Six-style retrace granter is active
                if any(b.grants_gy_permanent_retrace for b in battlefield):
                    hand_lands_ret = [c for c in hand if c.is_land]
                    if hand_lands_ret and (len(lands_in_play) >= 4 or len(hand_lands_ret) >= 2):
                        ret_cands = [
                            g
                            for g in graveyard
                            if not g.is_land
                            and not g.is_instant_or_sorcery
                            and not g.has_x_cost
                            and (
                                g.untap_multiplier > 1
                                or g.draw_engine
                                or g.is_boss_creature
                                or g.tasigur_cost_reducer > 0
                                or g.rock_net_mana > 0
                                or g.is_dork
                            )
                            and _is_castable_now(g, respect_reserve=(reserve_mana > 0))
                        ]
                        if ret_cands:
                            ret_c = max(
                                ret_cands,
                                key=lambda g: (
                                    3 if g.untap_multiplier > 1 else (2 if (g.draw_engine or g.is_boss_creature) else 1),
                                    g.cmc,
                                ),
                            )
                            pitch_lnd = hand_lands_ret[-1]
                            hand.remove(pitch_lnd)
                            graveyard.append(pitch_lnd)
                            _pay_for_card(ret_c, color_sources)
                            graveyard.remove(ret_c)
                            _on_cards_leave_gy([ret_c])
                            _resolve_cast(ret_c, zone_source="graveyard")
                            made_progress = True
                            continue

                # Landcycling (Troll of Khazad-dum / Lorien Revealed) when needing a land or reanimation fuel
                lc_cands = [
                    c
                    for c in hand
                    if c.landcycling_cost > 0
                    and spendable_total >= c.landcycling_cost
                    and (
                        len(lands_in_play) < 3
                        or (c.is_creature and any(r.is_reanimate for r in hand))
                        or (c.cmc >= 5 and spendable_total < int(c.cmc))
                    )
                ]
                if lc_cands:
                    lc = lc_cands[0]
                    _spend_mana(lc.landcycling_cost)
                    hand.remove(lc)
                    graveyard.append(lc)
                    if lc.landcycling_type == "basic":
                        got_lc = _pull_land_from_library(basic_only=True, prefer_tapped=False)
                    else:
                        idx_lc = next(
                            (
                                i
                                for i, lib_c in enumerate(library)
                                if lib_c.is_land and lc.landcycling_type in lib_c.basic_types
                            ),
                            None,
                        )
                        got_lc = _lib_pop_at(idx_lc) if idx_lc is not None else None
                    _shuffle_library()
                    if got_lc is not None:
                        hand.append(got_lc)
                        cards_seen += 1
                    made_progress = True
                    continue

                # Spend spare {1} to Scroll Rack excess lands / clunky cards into fresh topdeck cards
                racked_filter = False
                for rack in battlefield:
                    if rack.topdeck_swap_cost > 0 and rack_used_turn.get(id(rack), 0) < turn:
                        if _activate_scroll_rack(rack):
                            racked_filter = True
                            break
                if racked_filter:
                    made_progress = True
                    continue

                # Sacrifice Treasures battlefield tutor (e.g. Magda, Brazen Outlaw: Sacrifice five Treasures)
                sac_tr_acted = False
                for st_src in _active_permanents():
                    if st_src.sac_treasures_bf_tutor_cost > 0 and treasure_count >= st_src.sac_treasures_bf_tutor_cost:
                        st_cands = [
                            (i, c)
                            for i, c in enumerate(library)
                            if (c.is_artifact or "dragon" in c.subtypes or c.is_changeling)
                            and not c.is_land
                        ]
                        if st_cands:
                            bf_now = {p.name_cf for p in _active_permanents()}
                            best_si, best_sc = max(
                                st_cands,
                                key=lambda ic: (
                                    5 if (ic[1].untaps_artifact_with_two_artifacts and any(p.is_artifact and (p.is_changeling or "dwarf" in p.subtypes) for p in battlefield)) else (
                                        4 if (ic[1].untaps_artifact_with_two_artifacts or (ic[1].is_artifact and (ic[1].is_changeling or "dwarf" in ic[1].subtypes) and any(p.untaps_artifact_with_two_artifacts for p in battlefield))) else (
                                            3 if (ic[1].name_cf in combo_card_names and ic[1].name_cf not in bf_now) else (
                                                2 if (ic[1].is_wincon or ic[1].is_boss_creature or ic[1].is_stax_piece) else 1
                                            )
                                        )
                                    ),
                                    ic[1].cmc,
                                ),
                            )
                            treasure_count -= st_src.sac_treasures_bf_tutor_cost
                            _lib_pop_at(best_si)
                            _shuffle_library()
                            cards_seen += 1
                            placed_st = _apply_clone_entry(best_sc) if best_sc.clone_scope != "none" else best_sc
                            battlefield.append(placed_st)
                            if placed_st.is_creature:
                                summoning_sick.add(id(placed_st))
                            _resolve_etb(placed_st)
                            commander_events_by_t6 += 1
                            sac_tr_acted = True
                            break
                if sac_tr_acted:
                    made_progress = True
                    continue

                # Repeatable mana-activated battlefield tutor (e.g. Sisay, Weatherlight Captain)
                rep_tut_acted = False
                for rt_src in _active_permanents():
                    if rt_src.repeatable_bf_tutor_cost > 0 and spendable_total >= rt_src.repeatable_bf_tutor_cost:
                        if rt_src.repeatable_bf_tutor_legendary:
                            other_leg_cols: set[str] = set()
                            for p in _active_permanents():
                                if p is not rt_src and p.is_legendary:
                                    other_leg_cols.update(p.card_colors)
                            max_leg_mv = max(1, rt_src.power + len(other_leg_cols) - 1)
                            rt_cands = [
                                (i, c)
                                for i, c in enumerate(library)
                                if c.is_legendary and not c.is_instant_or_sorcery and c.cmc <= max_leg_mv
                            ]
                        else:
                            rt_cands = [
                                (i, c)
                                for i, c in enumerate(library)
                                if c.is_creature and c.cmc <= 6
                            ]
                        if rt_cands:
                            bf_now = {p.name_cf for p in _active_permanents()}
                            best_ri, best_rc = max(
                                rt_cands,
                                key=lambda ic: (
                                    4 if (ic[1].name_cf in combo_card_names and ic[1].name_cf not in bf_now and (ic[1].is_dork or ic[1].is_cradle_land or ic[1].nonland_mana_bonus > 0)) else (
                                        3 if (ic[1].name_cf in combo_card_names and ic[1].name_cf not in bf_now) else (
                                            2 if (ic[1].nonland_mana_bonus > 0 or ic[1].is_bloom_tender or ic[1].is_cradle_land or ic[1].draw_engine) else 1
                                        )
                                    ),
                                    len(ic[1].card_colors),
                                    ic[1].cmc,
                                ),
                            )
                            _spend_mana(rt_src.repeatable_bf_tutor_cost)
                            _lib_pop_at(best_ri)
                            _shuffle_library()
                            cards_seen += 1
                            if best_rc.is_land:
                                lands_in_play.append(best_rc)
                                _trigger_landfall()
                            else:
                                battlefield.append(best_rc)
                                if best_rc.is_creature:
                                    summoning_sick.add(id(best_rc))
                                _resolve_etb(best_rc)
                            commander_events_by_t6 += 1
                            rep_tut_acted = True
                            break
                if rep_tut_acted:
                    made_progress = True
                    continue

                # Transmute from hand (e.g. Drift of Phantasms / Dizzy Spell / Muddle the Mixture)
                tm_cands = [
                    c
                    for c in hand
                    if c.transmute_cost > 0
                    and spendable_total >= c.transmute_cost
                    and any(int(lib_c.cmc) == int(c.cmc) and (lib_c.name_cf in combo_card_names or lib_c.draw_engine or lib_c.tutor_target != "none") for lib_c in library)
                ]
                if tm_cands:
                    tm_c = tm_cands[0]
                    _spend_mana(tm_c.transmute_cost)
                    hand.remove(tm_c)
                    graveyard.append(tm_c)
                    _resolve_tutor(tm_c, exact_cmc=int(tm_c.cmc))
                    made_progress = True
                    continue

                # Yawgmoth's Will / Past in Flames turn-graveyard replay
                if (turn_gy_play_active or turn_inst_sorc_flashback_active) and graveyard:
                    yw_cands = [
                        g
                        for g in graveyard
                        if not g.is_land
                        and not g.is_interaction
                        and not g.grants_turn_gy_play
                        and not g.grants_turn_inst_sorc_flashback
                        and not g.has_x_cost
                        and (turn_gy_play_active or g.is_instant_or_sorcery)
                        and _is_castable_now(g, respect_reserve=False)
                    ]
                    if yw_cands:
                        yw_cands.sort(key=lambda g: (0 if _is_fast_mana_positive(g) else (1 if g.tutor_target != "none" else 2), g.cmc))
                        yw_c = yw_cands[0]
                        _pay_for_card(yw_c, color_sources)
                        graveyard.remove(yw_c)
                        _on_cards_leave_gy([yw_c])
                        _resolve_cast(yw_c, zone_source="yawg_will" if turn_gy_play_active else "flashback_exile")
                        made_progress = True
                        continue

                # Dynamic {X}-spell / board-scaled ritual / mass land untap / class level-up helper
                def _compute_x_cast_plan(
                    x_card: Any,
                    budget: int,
                ) -> tuple[bool, int, int, int]:
                    """Return (ok, max_x, eff_x_mult, eff_gen_minus_red_base)."""
                    if x_card.is_legendary_sorcery and not _has_legendary_creature_or_pw():
                        return False, 0, 1, 0
                    use_surge = x_card.has_x_surge and spells_cast_this_turn >= 1
                    x_mult = max(1, x_card.surge_x_multiplier if use_surge else x_card.x_cost_multiplier)
                    base_gen = x_card.surge_generic_mana if use_surge else x_card.generic_mana
                    c_pips = x_card.surge_colored_pips if use_surge else x_card.colored_pips
                    if not _can_pay_pips(
                        x_card,
                        color_sources,
                        treasure_count=_spendable_treasures() + _spendable_spirit_guides(),
                        commander_on_board=any(cmdr_on_board),
                    ):
                        return False, 0, x_mult, 0
                    if budget < c_pips:
                        return False, 0, x_mult, 0
                    reds_x = _cost_reductions_map()
                    gen_red = (
                        reds_x["all"]
                        + (reds_x["instant_sorcery"] if x_card.is_instant_or_sorcery else 0)
                        + _affinity_discount_for(x_card)
                        + (len(graveyard) if x_card.has_delve else 0)
                    )
                    max_x = (budget - c_pips + gen_red - base_gen) // x_mult
                    return (max_x >= 1), max(0, max_x), x_mult, (base_gen - gen_red)

                # 1. Dynamic board-scaled rituals & mass land untappers
                has_mana_sink = (
                    any(not cmdr_on_board[i] for i in range(len(cmdrs)))
                    or any(c.has_x_cost or c.cmc >= 4 or c.draw_burst >= 2 or c.grants_turn_inst_sorc_flashback or c.copy_token_kicker_cost > 0 for c in hand)
                    or any(
                        (p.class_level2_cost > 0 and class_levels.get(id(p), 1) < 2)
                        or (p.class_level3_cost > 0 and class_levels.get(id(p), 1) == 2)
                        for p in battlefield
                    )
                    or (turn_inst_sorc_flashback_active and any(g.is_instant_or_sorcery for g in graveyard))
                )
                if has_mana_sink:
                    dyn_pool = list(hand) + (
                        [g for g in graveyard if g.is_instant_or_sorcery and not g.is_interaction]
                        if (turn_gy_play_active or turn_inst_sorc_flashback_active)
                        else []
                    )
                    dyn_rit_acted = False
                    for dc in dyn_pool:
                        if dc.ast_ritual_per == "none" and not dc.untaps_all_lands:
                            continue
                        if not _is_castable_now(dc, respect_reserve=False):
                            continue
                        if dc.ast_ritual_per != "none":
                            if dc.ast_ritual_per == "creatures_you_control":
                                dc_cnt = (
                                    sum(1 for p in battlefield if p.is_creature)
                                    + sum(1 for i, on in enumerate(cmdr_on_board) if on and cmdrs[i].is_creature)
                                    + tokens_count
                                )
                            elif dc.ast_ritual_per == "tokens":
                                dc_cnt = tokens_count
                            elif dc.ast_ritual_per == "artifacts":
                                dc_cnt = _artifact_count()
                            elif dc.ast_ritual_per == "lands":
                                dc_cnt = len(lands_in_play)
                            else:
                                dc_cnt = len(graveyard)
                            y_mana = dc_cnt * max(1, dc.ast_ritual_base)
                        else:
                            y_mana = sum(
                                _land_mana_yield(
                                    lnd,
                                    lands_in_play=lands_in_play,
                                    battlefield=battlefield,
                                    commander_on_board_count=sum(1 for on in cmdr_on_board if on),
                                    tokens_count=tokens_count,
                                    active_commanders=[cm for i, cm in enumerate(cmdrs) if cmdr_on_board[i]],
                                    dominant_color=dominant_color,
                                    turn_land_doublers=turn_doublers_active,
                                )
                                for lnd in lands_in_play
                            )
                        dc_eff, _ = _card_cost_and_payable(dc, color_sources)
                        if y_mana >= dc_eff + 2:
                            from_hand = dc in hand
                            _pay_for_card(dc, color_sources)
                            if from_hand:
                                hand.remove(dc)
                                _resolve_cast(dc, zone_source="hand")
                            else:
                                graveyard.remove(dc)
                                _on_cards_leave_gy([dc])
                                _resolve_cast(dc, zone_source="yawg_will" if turn_gy_play_active else "flashback_exile")
                            dyn_rit_acted = True
                            break
                    if dyn_rit_acted:
                        made_progress = True
                        continue

                # 2. Class level-ups (Level 2 creature tap-mana, Level 3 storm burn)
                class_upgraded = False
                for cp in battlefield:
                    cur_lv = class_levels.get(id(cp), 1)
                    if cur_lv == 1 and cp.class_level2_cost > 0 and spendable_total >= cp.class_level2_cost:
                        n_bodies = sum(1 for p in battlefield if p.is_creature) + tokens_count
                        if n_bodies >= 2 or spendable_total >= cp.class_level2_cost + 2:
                            _spend_mana(cp.class_level2_cost)
                            class_levels[id(cp)] = 2
                            class_upgraded = True
                            break
                    elif cur_lv == 2 and cp.class_level3_cost > 0 and spendable_total >= cp.class_level3_cost:
                        if any(c.is_instant_or_sorcery for c in hand) or turn >= 5:
                            _spend_mana(cp.class_level3_cost)
                            class_levels[id(cp)] = 3
                            class_upgraded = True
                            break
                if class_upgraded:
                    made_progress = True
                    continue

                # 3. Non-infinite {X} burn finishers (from hand or GY flashback)
                x_burn_pool = [
                    (c, "hand") for c in hand if c.x_damage_each_opp_mult > 0 and c.has_x_cost
                ]
                if turn_gy_play_active or turn_inst_sorc_flashback_active:
                    x_burn_pool.extend(
                        (g, "yawg_will" if turn_gy_play_active else "flashback_exile")
                        for g in graveyard
                        if g.x_damage_each_opp_mult > 0 and g.has_x_cost and g.is_instant_or_sorcery
                    )
                x_burn_fired = False
                alive_ois = [oi for oi in range(3) if opp_life[oi] > 0]
                if x_burn_pool and alive_ois:
                    dmg_mult_xb = min(3, max([p.ast_damage_multiplier for p in _active_permanents()] or [1]))
                    avail_copies_xb = sum(1 for s in _active_permanents() if s.copies_own_spells and copy_spell_used_turn.get(id(s), 0) < turn)
                    for xb, xb_src in x_burn_pool:
                        xb_ok, xb_max_x, xb_mult, xb_base_adj = _compute_x_cast_plan(xb, spendable_total)
                        if not xb_ok or xb_max_x < 1:
                            continue
                        per_hit = xb_max_x * xb.x_damage_each_opp_mult * dmg_mult_xb
                        tgts_per_res = min(3, xb_max_x) if xb.x_targets_up_to_x else xb.x_damage_max_opponents
                        sim_hp = list(opp_life)
                        for _ in range(1 + avail_copies_xb):
                            hit_ois = sorted((oi for oi in range(3) if sim_hp[oi] > 0), key=lambda oi: -sim_hp[oi])[:tgts_per_res]
                            for oi in hit_ois:
                                sim_hp[oi] = max(0, sim_hp[oi] - per_hit)
                        is_lethal_now = all(hp <= 0 for hp in sim_hp)
                        max_alive_hp = max(opp_life[oi] for oi in alive_ois)
                        should_fire = (
                            is_lethal_now
                            or (turn >= 6 and (per_hit >= max_alive_hp or per_hit >= 15))
                            or (turn == turns and per_hit >= 8)
                        )
                        if not should_fire:
                            continue
                        xb_pips = xb.surge_colored_pips if (xb.has_x_surge and spells_cast_this_turn >= 1) else xb.colored_pips
                        xb_cost = xb_pips + max(0, xb_base_adj + xb_mult * xb_max_x)
                        xb_stack_mv = xb_pips + max(0, (xb.surge_generic_mana if (xb.has_x_surge and spells_cast_this_turn >= 1) else xb.generic_mana) + xb_mult * xb_max_x)
                        _spend_mana(xb_cost)
                        if xb_src == "hand":
                            hand.remove(xb)
                        else:
                            graveyard.remove(xb)
                            _on_cards_leave_gy([xb])
                        _on_spell_cast(xb, is_inst_sorc=xb.is_instant_or_sorcery, effective_mv=xb_stack_mv)
                        n_res = 1 + _consume_spell_copy(xb)
                        for _ in range(n_res):
                            hit_ois = sorted((oi for oi in range(3) if opp_life[oi] > 0), key=lambda oi: -opp_life[oi])[:tgts_per_res]
                            for oi in hit_ois:
                                _deal_single_opp_damage(oi, per_hit)
                        if xb_src != "flashback_exile" and xb_src != "yawg_will":
                            graveyard.append(xb)
                        if won_turn is None and died_turn is None and life_total > 0 and all(hp <= 0 for hp in opp_life):
                            won_turn = turn
                            won_abrupt = bool(prev_turn_board_power < 12 and prev_turn_opp_life > 75)
                        x_burn_fired = True
                        break
                if x_burn_fired:
                    made_progress = True
                    continue

                # 4. Dynamic {X} team overrun
                x_ovr_cands = [c for c in hand if c.is_x_team_overrun and c.has_x_cost]
                if x_ovr_cands:
                    ready_atks = (
                        sum(1 for p in battlefield if p.is_creature and id(p) not in summoning_sick)
                        + max(0, tokens_count - summoning_sick_tokens)
                        + sum(1 for i, on in enumerate(cmdr_on_board) if on and cmdrs[i].is_creature and cmdr_entered_turn[i] < turn)
                    )
                    if ready_atks >= 3:
                        xo = x_ovr_cands[0]
                        xo_ok, xo_x, xo_mult, xo_adj = _compute_x_cast_plan(xo, spendable_total)
                        if xo_ok and xo_x >= 4:
                            xo_cost = xo.colored_pips + max(0, xo_adj + xo_mult * xo_x)
                            _spend_mana(xo_cost)
                            hand.remove(xo)
                            _on_spell_cast(xo, is_inst_sorc=xo.is_instant_or_sorcery, effective_mv=xo.colored_pips + xo.generic_mana + xo_mult * xo_x)
                            eot_bonus_board_power += ready_atks * xo_x
                            team_trample_this_turn = True
                            graveyard.append(xo)
                            made_progress = True
                            continue

                # 5. Dynamic {X} token spells (scales X with Magnus-style token cost reduction)
                x_tok_pool = [(c, "hand") for c in hand if c.has_x_tokens]
                if turn_gy_play_active or turn_inst_sorc_flashback_active:
                    x_tok_pool.extend(
                        (g, "yawg_will" if turn_gy_play_active else "flashback_exile")
                        for g in graveyard
                        if g.has_x_tokens and g.is_instant_or_sorcery
                    )
                if x_tok_pool:
                    has_tok_red = any(p.token_spell_cost_reduction for p in _active_permanents())
                    follow_reserve = (
                        2
                        if (has_tok_red and any(c.x_damage_each_opp_mult > 0 or c.has_x_draw or c.grants_turn_inst_sorc_flashback for c in hand))
                        else 0
                    )
                    xt_budget = max(0, spendable_total - follow_reserve)
                    xt_fired = False
                    for xtc, xtc_src in x_tok_pool:
                        xt_ok, xt_max_x, xt_mult, xt_adj = _compute_x_cast_plan(xtc, xt_budget)
                        min_x_tok = 2 if turn <= 3 else 3
                        if not xt_ok or xt_max_x < min_x_tok:
                            continue
                        chosen_xt = min(xt_max_x, 40)
                        xt_cost = xtc.colored_pips + max(0, xt_adj + xt_mult * chosen_xt)
                        xt_mv = xtc.colored_pips + xtc.generic_mana + xt_mult * chosen_xt
                        _spend_mana(xt_cost)
                        if xtc_src == "hand":
                            hand.remove(xtc)
                        else:
                            graveyard.remove(xtc)
                            _on_cards_leave_gy([xtc])
                        _on_spell_cast(xtc, is_inst_sorc=xtc.is_instant_or_sorcery, effective_mv=xt_mv)
                        n_xt_res = 1 + _consume_spell_copy(xtc)
                        _add_tokens(
                            chosen_xt * n_xt_res,
                            xtc.spawned_token_colors,
                            xtc.tok_subs_frozen,
                            power=xtc.spawned_token_power,
                        )
                        if xtc.grants_team_haste_until_eot or xtc.tokens_have_haste:
                            summoning_sick_tokens = 0
                            if xtc.grants_team_haste_until_eot:
                                summoning_sick.clear()
                        if xtc_src == "hand":
                            graveyard.append(xtc)
                        xt_fired = True
                        break
                    if xt_fired:
                        made_progress = True
                        continue

                # 6. Dynamic {X} draw spells
                x_drw_pool = [(c, "hand") for c in hand if c.has_x_draw]
                if turn_gy_play_active or turn_inst_sorc_flashback_active:
                    x_drw_pool.extend(
                        (g, "yawg_will" if turn_gy_play_active else "flashback_exile")
                        for g in graveyard
                        if g.has_x_draw and g.is_instant_or_sorcery
                    )
                if x_drw_pool and len(library) > 6:
                    xd_budget = max(0, spendable_total - reserve_mana)
                    xd_fired = False
                    for xdc, xdc_src in x_drw_pool:
                        xd_ok, xd_max_x, xd_mult, xd_adj = _compute_x_cast_plan(xdc, xd_budget)
                        min_x_drw = 2 if len(hand) <= 3 else 3
                        if not xd_ok or xd_max_x < min_x_drw:
                            continue
                        chosen_xd = min(xd_max_x, 12, max(0, len(library) - 5))
                        if chosen_xd < min_x_drw:
                            continue
                        xd_cost = xdc.colored_pips + max(0, xd_adj + xd_mult * chosen_xd)
                        xd_mv = xdc.colored_pips + xdc.generic_mana + xd_mult * chosen_xd
                        _spend_mana(xd_cost)
                        if xdc_src == "hand":
                            hand.remove(xdc)
                        else:
                            graveyard.remove(xdc)
                            _on_cards_leave_gy([xdc])
                        _on_spell_cast(xdc, is_inst_sorc=xdc.is_instant_or_sorcery, effective_mv=xd_mv)
                        n_xd_res = 1 + _consume_spell_copy(xdc)
                        _draw(chosen_xd * n_xd_res)
                        for _ in range(min(xdc.x_draw_discards, len(hand))):
                            disc_xd = max(
                                hand,
                                key=lambda c: (
                                    3 if (c.is_land and sum(1 for x in hand if x.is_land) >= 3) else 0,
                                    1 if (c.cmc >= 6 and not c.has_x_cost and not c.is_wincon) else 0,
                                    c.cmc,
                                ),
                            )
                            hand.remove(disc_xd)
                            graveyard.append(disc_xd)
                        if chosen_xd >= 10 and xdc.x_ten_untaps_lands > 0:
                            mana_left += min(xdc.x_ten_untaps_lands, len(lands_in_play))
                        if xdc_src == "hand":
                            graveyard.append(xdc)
                        xd_fired = True
                        break
                    if xd_fired:
                        made_progress = True
                        continue

            if clue_tokens > 0 and mana_left + _spendable_treasures() >= 2:
                _spend_mana(2)
                clue_tokens -= 1
                _draw(1)

            # Spend leftover mana at end of main phase on Chapter II Urza's Saga Construct
            for saga_lnd in lands_in_play:
                if (
                    saga_lnd.is_construct_saga
                    and saga_entered_turn.get(id(saga_lnd), turn) + 1 == turn
                    and saga_construct_used_turn.get(id(saga_lnd), 0) < turn
                    and mana_left >= 3
                ):
                    _spend_mana(3)
                    _add_tokens(1, frozenset(), frozenset({"construct", "artifact_token"}))
                    saga_construct_used_turn[id(saga_lnd)] = turn

            flickers = sum(b.flicker_per_turn for b in battlefield) + sum(
                cm.flicker_per_turn for idx, cm in enumerate(cmdrs) if cmdr_on_board[idx]
            ) + sum(
                1 for b in _active_permanents() if b.flicker_per_turn == 0 and b.ast_blink_value > 0
            )
            if flickers > 0:
                etb_targets = [
                    p
                    for p in battlefield
                    if p.etb_draw > 0 or p.etb_ramp > 0 or p.creates_treasures_on_cast > 0 or p.ast_etb_ping > 0
                ]
                if etb_targets:
                    best_etb = max(etb_targets, key=lambda p: (p.etb_draw, p.etb_ramp, p.creates_treasures_on_cast, p.ast_etb_ping))
                    for _ in range(flickers):
                        _resolve_etb(best_etb)

            # Aristocrats free sac-outlet policy: sac 1 disposable token/turn when drain/draw engine is online
            if (
                tokens_count >= 2
                and any(b.ast_sac_outlet_value > 0 for b in _active_permanents())
                and any(
                    b.dies_drain > 0 or b.ast_dies_drain > 0 or b.dies_draw
                    for b in _active_permanents()
                )
            ):
                _remove_tokens(1)
                summoning_sick_tokens = max(0, summoning_sick_tokens - 1)
                _on_creature_dies(is_token=True)

            if cmdr_on_board[0] and any(b.is_repeatable_pod for b in battlefield) and any(c.is_boss_creature for c in library):
                if mana_left >= 2:
                    mana_left -= 2
                    cmdr_on_board[0] = False
                    boss = next(c for c in library if c.is_boss_creature)
                    library.remove(boss)
                    battlefield.append(boss)
                    summoning_sick.add(id(boss))
                    _resolve_etb(boss)
                    _maybe_remove_haymaker(boss)

            if turn <= 6 and (any(cmdr_on_board) or any(b.activated_look_top_creature_cost > 0 for b in battlefield)):
                untaps = max([b.untap_multiplier for b in _active_permanents()] or [1])
                total_cycle_mana = mana_left + _spendable_treasures() + ((untaps - 1) * _available_mana_for_turn())
                opp_discount = sum(b.opp_turn_cost_reduction for b in _active_permanents())
                color_sources = _color_sources_for_turn()

                for sp_src in _active_permanents():
                    if sp_src.activated_look_top_creature_cost > 0 and total_cycle_mana >= sp_src.activated_look_top_creature_cost:
                        sp_cost = max(
                            1,
                            sp_src.activated_look_top_creature_cost - sum(b.tasigur_cost_reducer for b in _active_permanents()),
                        )
                        while total_cycle_mana >= sp_cost and library:
                            total_cycle_mana -= sp_cost
                            commander_events_by_t6 += 1
                            top_slice_k = [library.popleft() for _ in range(min(sp_src.activated_look_top_count, len(library)))]
                            cards_seen += len(top_slice_k)
                            valid_hits = [
                                c
                                for c in top_slice_k
                                if c.is_creature and "human" not in c.subtypes and not c.is_changeling
                            ]
                            if valid_hits:
                                best_kh = max(
                                    valid_hits,
                                    key=lambda c: (
                                        4 if (c.is_boss_creature or c.name_cf in combo_card_names) else (
                                            3 if (c.untap_multiplier > 1 or c.draw_engine) else 1
                                        ),
                                        c.cmc,
                                    ),
                                )
                                top_slice_k.remove(best_kh)
                                placed_kh = _apply_clone_entry(best_kh) if best_kh.clone_scope != "none" else best_kh
                                battlefield.append(placed_kh)
                                summoning_sick.add(id(placed_kh))
                                _resolve_etb(placed_kh)
                                _maybe_remove_haymaker(placed_kh)
                            if top_slice_k:
                                library.extend(top_slice_k)

                if flash_tempo_mode:
                    flash_cands: list[tuple[int, Any]] = []
                    for c in hand:
                        if c.has_flash_or_instant and (
                            not c.has_x_cost
                            or (c.is_creature and c.draw_engine and not c.is_wincon)
                        ):
                            fc_cost_0, fc_ok_0 = _card_cost_and_payable(
                                c,
                                color_sources,
                                opp_turn_discount=opp_discount,
                                allow_pitch=(turn >= 3),
                            )
                            if fc_ok_0:
                                flash_cands.append((fc_cost_0, c))
                    flash_cands.sort(
                        key=lambda pair: (
                            0
                            if (pair[1].free_with_commander or (pair[1].alt_free_pitch and turn >= 3))
                            else (1 if (pair[1].cantrip or pair[1].draw_burst > 0 or pair[1].flash_draw_engine or pair[1].combat_draw_engine) else 2),
                            pair[0],
                        )
                    )
                    casts_this_cycle = 0
                    for _, fc in flash_cands:
                        if casts_this_cycle >= 3:
                            break
                        if fc not in hand:
                            continue
                        fc_cost, fc_ok = _card_cost_and_payable(
                            fc,
                            color_sources,
                            opp_turn_discount=opp_discount,
                            allow_pitch=(turn >= 3),
                        )
                        if fc_ok and fc_cost <= total_cycle_mana:
                            if fc.has_delve:
                                _consume_delve(min(fc.generic_mana, _delveable_count()))
                            total_cycle_mana -= fc_cost
                            hand.remove(fc)
                            casts_this_cycle += 1
                            commander_events_by_t6 += 1
                            for i, cm in enumerate(cmdrs):
                                if cmdr_on_board[i] and cm.spawns_tokens_on_opp_cast:
                                    _add_tokens(1, cm.spawned_token_colors, cm.spawned_token_subtypes)
                            _on_spell_cast(fc, is_inst_sorc=fc.is_instant_or_sorcery)
                            _resolve_ad_nauseam_and_wheels(fc, copies=0)
                            if fc.untaps_lands:
                                total_cycle_mana += min(fc.untaps_lands, len(lands_in_play))
                            if fc.self_mill:
                                _mill(fc.self_mill)
                            if fc.is_interaction and any(cmdr_on_board):
                                for i, cm in enumerate(cmdrs):
                                    if cmdr_on_board[i] and not cmdr_transformed[i] and cm.transforms_on_board:
                                        cmdr_transformed[i] = True
                                        commander_events_by_t6 += 1
                            for perm in battlefield:
                                if perm.flash_draw_engine:
                                    _draw(1)
                            if fc.has_adventure:
                                adventure_exile.append(fc)
                            elif fc.is_instant_or_sorcery:
                                graveyard.append(fc)
                            else:
                                battlefield.append(fc)
                                _resolve_etb(fc)
                                if not _maybe_remove_haymaker(fc):
                                    if fc.end_step_draw > 0:
                                        _draw(fc.end_step_draw)
                            color_sources = _color_sources_for_turn()

                for idx, cm in enumerate(cmdrs):
                    if cmdr_on_board[idx] and cm.activated_sink_cost > 0:
                        act_cost = max(
                            1,
                            cm.activated_sink_cost - sum(b.tasigur_cost_reducer for b in battlefield),
                        )
                        if any(c.is_interaction for c in hand) and total_cycle_mana >= 2:
                            spendable = max(0, total_cycle_mana - 2)
                        else:
                            spendable = total_cycle_mana
                        acts = spendable // act_cost
                        commander_events_by_t6 += acts
                        if acts > 0:
                            n_acts = min(acts, 3)
                            if cm.sink_returns_gy_nonland:
                                for _ in range(n_acts):
                                    _mill(2)
                                    nonland_gy = [g for g in graveyard if not g.is_land]
                                    if nonland_gy:
                                        # Opponent returns the lowest-threat nonland card from your graveyard
                                        ret_c = min(
                                            nonland_gy,
                                            key=lambda g: (
                                                3
                                                if (g.is_wincon or g.tutor_target != "none" or g.untap_multiplier > 1)
                                                else (
                                                    2
                                                    if (g.is_interaction or g.draw_engine or g.is_reanimate)
                                                    else (1 if g.is_ramp_piece else 0)
                                                ),
                                                g.cmc,
                                            ),
                                        )
                                        graveyard.remove(ret_c)
                                        hand.append(ret_c)
                                        cards_seen += 1
                                        _on_cards_leave_gy([ret_c])
                            elif cm.sink_draws_or_ramps:
                                for _ in range(n_acts):
                                    if not library:
                                        break
                                    top_th = library.popleft()
                                    cards_seen += 1
                                    if top_th.is_land:
                                        lands_in_play.append(top_th)
                                        _trigger_landfall()
                                    else:
                                        hand.append(top_th)
                            else:
                                _mill(2 * n_acts)

            # Populate, Idol-style token draw, and off-turn creature/permanent untappers (all turns)
            for xl_src in battlefield:
                if (
                    xl_src.activated_x_life_token_cost > 0
                    and id(xl_src) not in summoning_sick
                    and mana_left + _spendable_treasures() >= xl_src.activated_x_life_token_cost
                    and life_total > 18
                    and max_token_power < 6
                ):
                    _spend_mana(xl_src.activated_x_life_token_cost)
                    life_total -= 6
                    _add_tokens(1, xl_src.spawned_token_colors, xl_src.tok_subs_frozen, power=6)

            for td_src in _active_permanents():
                if td_src.tap_draw_if_token_created and tokens_created_this_turn > 0 and id(td_src) not in summoning_sick:
                    _draw(1)

            pop_sources: list[tuple[Any, bool]] = []
            for idx, cm in enumerate(cmdrs):
                if cmdr_on_board[idx] and cm.activated_populate_cost > 0:
                    pop_sources.append((cm, cmdr_entered_turn[idx] >= turn))
            for p in battlefield:
                if p.activated_populate_cost > 0:
                    pop_sources.append((p, id(p) in summoning_sick))

            if pop_sources and tokens_count > 0:
                has_ab_haste = any(b.grants_activated_ability_haste for b in _active_permanents())
                has_combat_untap = any(b.equipped_each_combat_untap for b in _active_permanents())
                perm_untaps = max([b.untap_multiplier for b in _active_permanents()] or [1])
                creat_untaps = max([perm_untaps, *[b.creature_untap_multiplier for b in _active_permanents()]])
                single_untaps = sum(
                    1
                    for b in battlefield
                    if b.tap_untap_creature_cost >= 0
                    and id(b) not in summoning_sick
                )
                extra_untap_cost = min(
                    [b.tap_untap_creature_cost for b in battlefield if b.tap_untap_creature_cost >= 0 and id(b) not in summoning_sick]
                    or [0]
                )
                used_single_untaps = 0
                # 1. Main-phase activations on our own turn (commander populates first)
                for p_src, is_sick in pop_sources:
                    ready_now = (not p_src.activated_populate_taps) or (not is_sick) or has_ab_haste
                    rem_untaps = max(0, single_untaps - used_single_untaps)
                    own_taps = (3 if not p_src.activated_populate_taps else ((1 if ready_now else 0) + (rem_untaps if ready_now else 0)))
                    for act_i in range(own_taps):
                        needs_untapper = p_src.activated_populate_taps and act_i > 0
                        step_cost = p_src.activated_populate_cost + (extra_untap_cost if needs_untapper else 0)
                        if mana_left + _spendable_treasures() >= step_cost:
                            _spend_mana(step_cost)
                            if needs_untapper:
                                used_single_untaps += 1
                            _populate(1)
                            if p_src.is_commander and turn <= 6:
                                commander_events_by_t6 += 1
                # 2. Off-turn cycle activations across 3 opponent turns
                opp_mana = mana_left + _spendable_treasures()
                if perm_untaps > 1:
                    opp_mana += (perm_untaps - 1) * _available_mana_for_turn()
                elif creat_untaps > 1:
                    nl_b = _nonland_mana_bonus_total()
                    cols_now = {
                        c
                        for perm in _active_permanents()
                        for c in ("W", "U", "B", "R", "G")
                        if c in perm.pip_counts
                    }
                    d_m = sum(
                        (max(1, len(cols_now)) if d.is_bloom_tender else d.dork_mana) + nl_b
                        for d in battlefield
                        if d.is_dork and id(d) not in summoning_sick
                    ) + sum(
                        (max(1, len(cols_now)) if cmdrs[i].is_bloom_tender else cmdrs[i].dork_mana) + nl_b
                        for i, on in enumerate(cmdr_on_board)
                        if on and cmdrs[i].is_dork and cmdr_entered_turn[i] < turn
                    ) + _creature_tap_mana_count() * (1 + nl_b)
                    opp_mana += (creat_untaps - 1) * d_m
                for p_src, is_sick in pop_sources:
                    base_opp_slots = 3 if (
                        not p_src.activated_populate_taps
                        or perm_untaps >= 4
                        or creat_untaps >= 4
                        or has_combat_untap
                    ) else 0
                    # Single-target untappers (Magewright's Stone / Elixir / Seal) add extra activations
                    # on opponent turns (and untap every opponent turn under Seedborn Muse).
                    bonus_opp_slots = (
                        3 * single_untaps
                        if (p_src.activated_populate_taps and perm_untaps >= 4)
                        else (max(0, single_untaps - used_single_untaps) if p_src.activated_populate_taps else 0)
                    )
                    total_opp_slots = base_opp_slots + bonus_opp_slots
                    for opp_i in range(total_opp_slots):
                        needs_untapper = opp_i >= base_opp_slots
                        step_cost = p_src.activated_populate_cost + (extra_untap_cost if needs_untapper else 0)
                        if opp_mana >= step_cost:
                            opp_mana -= step_cost
                            if needs_untapper and perm_untaps < 4:
                                used_single_untaps += 1
                            _populate(1)
                            if p_src.is_commander and turn <= 6:
                                commander_events_by_t6 += 1
                            if opp_i < 3 and any(b.token_enter_once_per_turn_draw for b in _active_permanents()):
                                _draw(1)
                            if opp_i < 3:
                                for lg_perm in _active_permanents():
                                    if lg_perm.end_step_lifegain_token_power > 0 and lg_perm.end_step_lifegain_token_each and life_gained_this_turn > 0:
                                        _add_tokens(
                                            1,
                                            lg_perm.spawned_token_colors,
                                            lg_perm.tok_subs_frozen,
                                            power=lg_perm.end_step_lifegain_token_power,
                                        )

            def _current_board_power() -> int:
                tot_b = (
                    sum(1 for b in battlefield if b.is_creature)
                    + sum(1 for on in cmdr_on_board if on)
                    + tokens_count
                )
                veh_pow = sum(v.power for v in decl_vehicles)
                b_pow = (
                    sum(b.power + counter_bonus for b in battlefield if b.is_creature)
                    + sum(
                        (max(cm.power, cm.transform_power) if cmdr_transformed[i] else cm.power)
                        + counter_bonus
                        + sum(b.voltron_buff + b.ast_voltron_buff for b in _active_permanents())
                        for i, cm in enumerate(cmdrs)
                        if cmdr_on_board[i]
                    )
                    + tokens_count
                    + bonus_board_power
                    + eot_bonus_board_power
                    + veh_pow
                    + sum(
                        max(0, _artifact_count() - 1)
                        for _, ts in token_entries
                        if "construct" in ts
                    )
                )
                l_bon = tot_b * sum(b.lord_power_bonus for b in battlefield)
                a_bon = (
                    tot_b * max(2, tot_b - 1)
                    if any(b.is_anthem_finisher for b in battlefield)
                    else 0
                )
                raw_total = b_pow + l_bon + a_bon
                has_ready_attacker = (
                    any(b.is_creature and id(b) not in summoning_sick for b in battlefield)
                    or (tokens_count - summoning_sick_tokens) > 0
                    or any(
                        cmdr_on_board[i] and cmdrs[i].is_creature and id(cmdrs[i]) not in summoning_sick
                        for i in range(len(cmdrs))
                    )
                )
                if has_ready_attacker:
                    dmg_mult = min(3, max([p.ast_damage_multiplier for p in _active_permanents()] or [1]))
                    if dmg_mult > 1:
                        return raw_total * dmg_mult
                return raw_total

            def _is_win_ready_now(b_pow: int) -> bool:
                # Strict actual victory: all opponents eliminated or alt-win fulfilled while alive
                if life_total <= 0 or died_turn is not None:
                    return False
                return all(hp <= 0 for hp in opp_life) or alt_win_fulfilled

            now_bp = _current_board_power()
            # Apply real combat board penetration against alive opponents' life totals
            if died_turn is None and won_turn is None and now_bp > 0 and any(hp > 0 for hp in opp_life):
                unblockable_team = (
                    bounce_lock_active
                    or wiped_opp_board_this_turn
                    or any(p.grants_team_unblockable for p in _active_permanents())
                )
                half_block = any(p.halves_opp_blockers for p in _active_permanents())
                team_trample = team_trample_this_turn or any(p.is_anthem_finisher for p in _active_permanents())
                eff_atk_dmg = 0
                if unblockable_team:
                    eff_atk_dmg = now_bp
                else:
                    total_blockers = sum(
                        (opp_blockers[oi] + opp_flying_blockers[oi]) // (2 if half_block else 1)
                        for oi in range(3)
                        if opp_life[oi] > 0
                    )
                    if team_trample:
                        eff_atk_dmg = max(0, now_bp - total_blockers * 2)
                    else:
                        eff_atk_dmg = max(0, now_bp - total_blockers * 3)
                rem_dmg = eff_atk_dmg
                for oi in sorted((i for i in range(3) if opp_life[i] > 0), key=lambda i: opp_life[i]):
                    if rem_dmg <= 0:
                        break
                    hit = min(opp_life[oi], rem_dmg)
                    _deal_single_opp_damage(oi, hit)
                    rem_dmg -= hit
            if won_turn is None and died_turn is None and life_total > 0 and _is_win_ready_now(now_bp):
                won_turn = turn
                won_abrupt = bool(
                    combo_assembled
                    or alt_win_fulfilled
                    or (prev_turn_board_power < 12 and prev_turn_opp_life > 75)
                )
            prev_turn_board_power = now_bp
            prev_turn_opp_life = sum(opp_life)

            # End of turn triggers (only if surviving on battlefield), Breach sacrifice & Mobilize end-step sacrifice
            for perm in list(battlefield):
                if "underworld_breach" in perm.combo_tags:
                    battlefield.remove(perm)
                    graveyard.append(perm)
                    continue
                if perm.end_step_draw > 0:
                    _draw(perm.end_step_draw, mandatory=perm.has_mandatory_end_step_draw)
                if perm.end_step_lifegain_token_power > 0 and life_gained_this_turn > 0:
                    _add_tokens(
                        1,
                        perm.spawned_token_colors,
                        perm.tok_subs_frozen,
                        power=perm.end_step_lifegain_token_power,
                    )
                if perm.end_step_copy_created_if_ascend and life_gained_this_turn > 0:
                    _add_tokens(1, perm.spawned_token_colors, perm.tok_subs_frozen, power=1)
                    perm_cnt = len(lands_in_play) + len(battlefield) + sum(1 for on in cmdr_on_board if on) + tokens_count
                    if perm_cnt >= 10 and tokens_created_this_turn > 1:
                        _add_tokens(min(4, tokens_created_this_turn - 1), power=max(1, max_token_power))
                if perm.pay_life_end_step_draw and life_total > 12 and len(hand) < 7:
                    n_necro = min(5, 7 - len(hand), life_total - 10)
                    if n_necro > 0:
                        life_total -= n_necro
                        _draw(n_necro)
                if perm.extra_beginning_phase:
                    _draw(1)
                    for up in battlefield:
                        if up.upkeep_tokens > 0:
                            _add_tokens(
                                up.upkeep_tokens,
                                up.spawned_token_colors,
                                up.tok_subs_frozen,
                                power=up.spawned_token_power,
                            )
                        if up.each_upkeep_tokens > 0:
                            _add_tokens(
                                up.each_upkeep_tokens,
                                up.spawned_token_colors,
                                up.tok_subs_frozen,
                                power=up.spawned_token_power,
                            )
                    mana_left = max(mana_left, _available_mana_for_turn())
            for i, cm in enumerate(cmdrs):
                if cmdr_on_board[i]:
                    if cm.end_step_draw > 0:
                        _draw(cm.end_step_draw, mandatory=cm.has_mandatory_end_step_draw)
                    if cm.pay_life_end_step_draw and life_total > 12 and len(hand) < 7:
                        n_necro = min(5, 7 - len(hand), life_total - 10)
                        if n_necro > 0:
                            life_total -= n_necro
                            _draw(n_necro)

            if mobilize_tokens_this_turn > 0:
                has_sac_shield = any(b.prevents_token_sacrifice for b in battlefield) or any(
                    cmdr_on_board[i] and cmdrs[i].prevents_token_sacrifice for i in range(len(cmdrs))
                )
                if not has_sac_shield:
                    sac_n = min(mobilize_tokens_this_turn, tokens_count)
                    _remove_tokens(sac_n)
                    summoning_sick_tokens = max(0, summoning_sick_tokens - sac_n)
                    for _ in range(sac_n):
                        _on_creature_dies(is_token=True)

            # First-principles 3-opponent turn cycle: draw step, proactive play, cleanup discard
            opp_max_hand = max(
                0,
                7 - sum(p.ast_opp_max_hand_reduction for p in _active_permanents()),
            )
            has_opp_draw_lock = any(p.ast_opp_extra_draw_lock for p in _active_permanents())
            has_end_step_hand_wipe = any(
                p.ast_opp_discard_each >= 7 and p.ast_opp_discard_trigger == "end_step"
                for p in _active_permanents()
            )
            has_opp_enter_tapped = any(p.opponents_creatures_enter_tapped for p in _active_permanents())
            alive_opps = [i for i in range(3) if opp_life[i] > 0]
            cycle_table_cards_sum = 0
            cycle_max_single_hand = 0
            blocker_cap = 2 if prof.bracket >= 5 else (3 if prof.bracket == 4 else 4)
            for opp_i in alive_opps:
                if opp_tapped_new_blockers[opp_i] > 0:
                    opp_blockers[opp_i] = min(blocker_cap, opp_blockers[opp_i] + opp_tapped_new_blockers[opp_i])
                    opp_tapped_new_blockers[opp_i] = 0
                if bounce_lock_active:
                    opp_blockers[opp_i] = 0
                    opp_flying_blockers[opp_i] = 0
                elif turn >= 2 and opp_blockers[opp_i] < blocker_cap and rng.random() < (0.55 if prof.bracket <= 3 else 0.40):
                    if has_opp_enter_tapped:
                        opp_tapped_new_blockers[opp_i] += 1
                    else:
                        opp_blockers[opp_i] += 1
                if turn >= 3 and not bounce_lock_active and opp_life[opp_i] > 1:
                    attrition = 1 if prof.bracket <= 3 else 2
                    opp_life[opp_i] = max(1, opp_life[opp_i] - attrition)
                was_empty = opp_hands[opp_i] == 0
                opp_hands[opp_i] = min(9, opp_hands[opp_i] + 1)
                if (
                    not was_empty
                    and prof.bracket >= 4
                    and turn >= 3
                    and not has_opp_draw_lock
                    and opp_hands[opp_i] < 7
                ):
                    opp_hands[opp_i] += 1
                if not was_empty and opp_hands[opp_i] >= 2:
                    opp_hands[opp_i] -= 1
                cycle_table_cards_sum += sum(opp_hands)
                if opp_hands[opp_i] > cycle_max_single_hand:
                    cycle_max_single_hand = opp_hands[opp_i]
                if has_end_step_hand_wipe:
                    opp_hands[opp_i] = 0
                elif opp_hands[opp_i] > opp_max_hand:
                    opp_hands[opp_i] = opp_max_hand
            cycle_hand_ratio = min(1.15, (cycle_table_cards_sum / 3.0) / 21.0)
            wiped_opp_board_this_turn = False
            team_trample_this_turn = False
            spells_cast_this_turn = 0

            # Bracket 4/5 opponent win-attempt pressure during opponent turn cycle
            if (
                died_turn is None
                and won_turn is None
                and alive_opps
            ):
                base_opp_win_p = _opp_win_prob_for_turn(prof, turn)
                if base_opp_win_p <= 0.0:
                    eff_opp_win_prob = 0.0
                else:
                    eff_opp_win_prob = base_opp_win_p * cycle_hand_ratio * (len(alive_opps) / 3.0)
                if bounce_lock_active:
                    eff_opp_win_prob *= 0.15
                if cycle_max_single_hand <= 1:
                    eff_opp_win_prob *= 0.25
                if any(b.opp_cast_restriction_stax for b in battlefield) or any(
                    cmdr_on_board[i] and cmdrs[i].opp_cast_restriction_stax for i in range(len(cmdrs))
                ):
                    eff_opp_win_prob *= 0.55

                if life_total <= 0:
                    died_turn = turn
                elif etb_turn_shield_until == turn:
                    pass
                elif rng.random() < eff_opp_win_prob:
                    _spend_opp_cards(1)
                    is_noncreature_push = rng.random() < prof.opp_noncreature_win_share
                    stopped = False
                    if is_noncreature_push:
                        sac_sil_opp = next((b for b in battlefield if b.sac_for_silence), None)
                        if sac_sil_opp is not None:
                            battlefield.remove(sac_sil_opp)
                            summoning_sick.discard(id(sac_sil_opp))
                            graveyard.append(sac_sil_opp)
                            _on_creature_dies(is_token=False)
                            stopped = True
                            disruptions_used += 1
                    if is_noncreature_push and not stopped:
                        auto_src = next(
                            (
                                src
                                for src in [
                                    *battlefield,
                                    *[cmdrs[i] for i in range(len(cmdrs)) if cmdr_on_board[i]],
                                ]
                                if src.auto_counter_per_turn and auto_counter_used_turn.get(id(src), 0) < turn
                            ),
                            None,
                        )
                        if auto_src is not None:
                            auto_counter_used_turn[id(auto_src)] = turn
                            unbaited_prob = (
                                0.35 if prof.bracket >= 5 else (0.50 if prof.bracket == 4 else 0.75)
                            )
                            if rng.random() < unbaited_prob:
                                stopped = True
                                disruptions_used += 1
                    if not stopped and any(b.is_stax_piece for b in _active_permanents()) and rng.random() < 0.55:
                        stopped = True
                        disruptions_used += 1
                    elif not stopped:
                        opp_disc = sum(b.opp_turn_cost_reduction for b in _active_permanents())
                        c_sources = _color_sources_for_turn()
                        has_perm_untap = any(b.untap_multiplier > 1 for b in _active_permanents())
                        untap_react_cap = _available_mana_for_turn() if has_perm_untap else 0
                        avail_react = (
                            max(mana_left, untap_react_cap)
                            + _spendable_treasures()
                            + _spendable_spirit_guides()
                        )

                        def _valid_push_answer(cand: Any) -> bool:
                            if is_noncreature_push:
                                return cand.interaction_kind in (
                                    "any_counter",
                                    "noncreature_counter",
                                    "redirect_or_veil",
                                ) or (
                                    cand.grants_protection_or_silence and cand.is_instant_or_sorcery
                                )
                            return (
                                cand.interaction_kind in ("any_counter", "spot_removal")
                                and cand.has_flash_or_instant
                            )

                        def _spend_react_cost(cost: int) -> None:
                            if cost <= 0:
                                return
                            if has_perm_untap:
                                excess = max(0, cost - untap_react_cap)
                                if excess > 0:
                                    _spend_mana(excess)
                            else:
                                _spend_mana(cost)

                        ans_cands: list[tuple[bool, int, Any]] = []
                        for hc in hand:
                            if not _valid_push_answer(hc):
                                continue
                            acost, aok = _card_cost_and_payable(
                                hc,
                                c_sources,
                                opp_turn_discount=opp_disc,
                                allow_pitch=(turn >= 2),
                            )
                            if aok and acost <= avail_react:
                                can_bb = False
                                eff_a = acost
                                if hc.buyback_cost > 0:
                                    bbc, bbok = _card_cost_and_payable(
                                        hc,
                                        c_sources,
                                        opp_turn_discount=opp_disc,
                                        allow_pitch=(turn >= 2),
                                        include_buyback=True,
                                    )
                                    if bbok and bbc <= avail_react:
                                        can_bb = True
                                        eff_a = bbc
                                ans_cands.append((can_bb, eff_a, hc))
                        if ans_cands:
                            ans_cands.sort(
                                key=lambda item: (
                                    0 if item[0] else 1,
                                    0 if (
                                        (item[2].ast_counter_next_main_mana_mode != "none" or item[2].ast_counter_treasures_per_mv)
                                        and item[1] <= mana_left
                                    ) else 1,
                                    0 if (item[1] > 0 and item[1] <= mana_left) else 1,
                                    0 if item[2].is_free_interaction else 1,
                                    item[1],
                                    item[2].cmc,
                                )
                            )
                            best_bb, best_cost, best_ans = ans_cands[0]
                            if best_cost > 0:
                                _spend_react_cost(best_cost)
                            elif best_ans.alt_free_pitch and "pay 4 life" in (best_ans.name.lower() if False else "") or best_ans.name == "Snuff Out":
                                life_total -= 4
                            life_total -= best_ans.life_cost_on_cast
                            if not best_bb:
                                hand.remove(best_ans)
                                graveyard.append(best_ans)
                            est_mv = 3 if prof.bracket >= 5 else 4
                            if best_ans.ast_counter_next_main_mana_mode == "colorless":
                                pending_next_main_colorless += est_mv
                            elif best_ans.ast_counter_next_main_mana_mode == "any":
                                pending_next_main_any += est_mv
                            if best_ans.ast_counter_treasures_per_mv:
                                treasure_count += est_mv
                                total_treasures_created += est_mv
                            if best_ans.ast_counter_tokens_per_mv:
                                _add_tokens(est_mv, frozenset(), frozenset({"thopter", "artifact_token"}))
                            disruptions_used += 1
                            stopped = True
                        else:
                            # Political graveyard retrieval heuristic: in a 4-player pod, a non-winning
                            # opponent will return a graveyard counter/instant answer to stop an active win push.
                            gy_sink = next(
                                (
                                    p
                                    for p in _active_permanents()
                                    if p.activated_sink_cost > 0 and p.sink_returns_gy_nonland
                                ),
                                None,
                            )
                            if gy_sink is not None and graveyard:
                                act_cost = max(
                                    1,
                                    gy_sink.activated_sink_cost - sum(b.tasigur_cost_reducer for b in battlefield),
                                )
                                sink_colors_ok = (
                                    True
                                    if not gy_sink.color_identity
                                    else sum(c_sources[col] for col in gy_sink.color_identity) >= min(2, act_cost)
                                )
                                if sink_colors_ok and act_cost <= avail_react:
                                    gy_cands: list[tuple[int, Any]] = []
                                    for gc in graveyard:
                                        if gc.is_land or not _valid_push_answer(gc):
                                            continue
                                        gcost, gok = _card_cost_and_payable(
                                            gc,
                                            c_sources,
                                            opp_turn_discount=opp_disc,
                                            allow_pitch=(turn >= 2),
                                        )
                                        if gok and (act_cost + gcost) <= avail_react:
                                            gy_cands.append((gcost, gc))
                                    if gy_cands:
                                        gy_cands.sort(
                                            key=lambda pair: (
                                                0 if pair[1].is_free_interaction else 1,
                                                pair[0],
                                                pair[1].cmc,
                                            )
                                        )
                                        best_gcost, best_gans = gy_cands[0]
                                        _spend_react_cost(act_cost + best_gcost)
                                        life_total -= best_gans.life_cost_on_cast
                                        _mill(2)
                                        _on_cards_leave_gy([best_gans])
                                        disruptions_used += 1
                                        if gy_sink.is_commander and turn <= 6:
                                            commander_events_by_t6 += 1
                                        stopped = True
                    if not stopped and rng.random() >= prof.table_assist_prob:
                        died_turn = turn

            # Between-turn opponent spot removal & Planeswalker combat crackback against active commanders
            if died_turn is None and won_turn is None:
                has_strong_blocker = any(b.is_boss_creature or b.has_evasion for b in battlefield)
                has_any_blocker = has_strong_blocker or tokens_count > 0 or any(b.is_creature for b in battlefield)
                c_sources_attr = _color_sources_for_turn()
                for idx, cm in enumerate(cmdrs):
                    if not cmdr_on_board[idx]:
                        continue
                    if cm.is_planeswalker:
                        p_crack = prof.pw_crackback_prob
                        if cm.has_pw_combat_tax:
                            p_crack *= 0.50
                        if any(b.opp_board_debuff >= 2 for b in battlefield):
                            p_crack *= 0.50
                        if has_strong_blocker:
                            p_crack *= 0.35
                        elif tokens_count >= 2:
                            p_crack *= 0.70
                        if rng.random() < p_crack:
                            cmdr_loyalty[idx] -= 1 if has_any_blocker else 2
                            if cmdr_loyalty[idx] <= 0:
                                cmdr_on_board[idx] = False
                                commander_removals_by_t6 += 1
                                continue
                    high_threat_c = (
                        cm.cmc >= 5
                        or cm.name.strip().casefold() in combo_card_names
                        or bool(cm.combo_tags)
                        or cm.pw_polymorph_cost > 0
                        or cm.token_spell_cost_reduction
                        or cm.is_stax_piece
                        or (cm.transforms_on_board and cm.has_backface_wincon)
                        or cm.nonland_mana_bonus > 0
                        or cm.repeatable_bf_tutor_cost > 0
                        or cm.sac_treasures_bf_tutor_cost > 0
                    )
                    p_cycle = (
                        prof.cmdr_turn_cycle_removal_prob
                        * (1.0 if high_threat_c else (0.12 if cm.cmc <= 2 else 0.45))
                        * cycle_hand_ratio
                    )
                    if rng.random() < p_cycle:
                        _spend_opp_cards(1)
                        # Defend against post-resolution turn-cycle removal (Fierce/Swat/Counters/Greaves)
                        defended = cm.is_creature and any(
                            b.grants_creature_shroud_hexproof for b in battlefield
                        )
                        if not defended and (high_threat_c or cm.cmc > 3):
                            opp_disc = sum(b.opp_turn_cost_reduction for b in battlefield)
                            avail_attr = mana_left + _spendable_treasures() + _spendable_spirit_guides()
                            cands: list[tuple[bool, int, Any]] = []
                            for hc in hand:
                                if hc.interaction_kind in (
                                    "any_counter",
                                    "noncreature_counter",
                                    "redirect_or_veil",
                                ) or (hc.grants_protection_or_silence and hc.has_flash_or_instant):
                                    acost, aok = _card_cost_and_payable(
                                        hc,
                                        c_sources_attr,
                                        opp_turn_discount=opp_disc,
                                        allow_pitch=(turn >= 2),
                                    )
                                    if aok and acost <= avail_attr:
                                        can_bb = False
                                        eff_a = acost
                                        if hc.buyback_cost > 0:
                                            bbc, bbok = _card_cost_and_payable(
                                                hc,
                                                c_sources_attr,
                                                opp_turn_discount=opp_disc,
                                                allow_pitch=(turn >= 2),
                                                include_buyback=True,
                                            )
                                            if bbok and bbc <= avail_attr:
                                                can_bb = True
                                                eff_a = bbc
                                        cands.append((can_bb, eff_a, hc))
                            if cands:
                                cands.sort(
                                    key=lambda item: (
                                        0 if item[0] else 1,
                                        0 if item[2].is_free_interaction else 1,
                                        item[1],
                                        item[2].cmc,
                                    )
                                )
                                bbb, bc, bh = cands[0]
                                if bc > 0:
                                    _spend_mana(bc)
                                life_total -= bh.life_cost_on_cast
                                if not bbb:
                                    hand.remove(bh)
                                    graveyard.append(bh)
                                disruptions_used += 1
                                defended = rng.random() >= prof.protected_haymaker_removal_prob
                        if not defended:
                            cmdr_on_board[idx] = False
                            commander_removals_by_t6 += 1

            if turn == 3:
                gy_at_t3.append(len(graveyard))
            if turn == 4:
                if _is_win_ready_now(_current_board_power()):
                    wincon_achieved_t4 = True
                has_engine = any(cmdr_on_board) or any(
                    b.draw_engine or b.untap_multiplier > 1 or b.extra_land_drops > 0 or b.recurring_treasures > 0 or b.is_stax_piece
                    for b in battlefield
                )
                has_inter = (
                    any(c.is_interaction or c.has_flash_or_instant for c in hand)
                    or any(g.is_interaction for g in graveyard)
                )
                if has_engine and (has_inter or any(cmdr_on_board)):
                    engine_t4_ok = True
                curr_mana = _available_mana_for_turn() + _spendable_treasures() + _spendable_spirit_guides()
                if curr_mana < 3:
                    mana_screw_t4 += 1
                curr_colors = _color_sources_for_turn()
                if (
                    curr_mana >= int(cmdrs[0].cmc)
                    and not cmdr_on_board[0]
                    and not _can_pay_pips(
                        cmdrs[0],
                        curr_colors,
                        treasure_count=_spendable_treasures() + _spendable_spirit_guides(),
                    )
                ):
                    color_screw_t4 += 1
                dead = sum(
                    1
                    for c in hand
                    if not c.is_land
                    and not c.is_mdfc_land
                    and not c.is_spirit_guide
                    and _card_cost_and_payable(c, curr_colors)[0] > curr_mana + 2
                )
                dead_cards_t4.append(dead)
            if turn == 6:
                tokens_at_t6 = tokens_count
                treasures_at_t6 = total_treasures_created
                cards_seen_at_t6 = cards_seen
                cmdr_dmg_at_t6 = commander_damage_dealt
                disruptions_at_t6 = disruptions_used
                life_at_t6 = max(0, life_total)
                board_power_at_t6 = _current_board_power()
                total_opp_life_at_t6 = sum(opp_life)
                opps_elim_at_t6 = sum(1 for hp in opp_life if hp <= 0)
                if _is_win_ready_now(board_power_at_t6):
                    wincon_achieved_t6 = True
            if turn == min(8, turns):
                board_power_at_t8 = _current_board_power()
                total_opp_life_at_t8 = sum(opp_life)
                opps_elim_at_t8 = sum(1 for hp in opp_life if hp <= 0)
                if (
                    wincon_achieved_t6
                    or (won_turn is not None and won_turn <= 8)
                    or _is_win_ready_now(board_power_at_t8)
                ):
                    wincon_achieved_t8 = True
            if turn == min(10, turns):
                if (
                    wincon_achieved_t8
                    or (won_turn is not None and won_turn <= 10)
                    or _is_win_ready_now(_current_board_power())
                ):
                    wincon_achieved_t10 = True

        commander_turns.append(commander_cast_turn if commander_cast_turn is not None else turns + 1)
        if engine_t4_ok:
            engine_online_t4 += 1
        if wincon_achieved_t4:
            wincon_ready_t4 += 1
        if wincon_achieved_t6:
            wincon_ready_t6 += 1
        if wincon_achieved_t8:
            wincon_ready_t8 += 1
        if wincon_achieved_t10:
            wincon_ready_t10 += 1
        if self_loss_run:
            self_losses += 1
        total_opp_life_t6_all.append(total_opp_life_at_t6)
        total_opp_life_t8_all.append(total_opp_life_at_t8)
        opps_elim_t6_all.append(opps_elim_at_t6)
        opps_elim_t8_all.append(opps_elim_at_t8)
        if died_turn is None or died_turn > 4:
            survived_by_t4 += 1
        if died_turn is None or died_turn > 6:
            survived_by_t6 += 1
        if wincon_achieved_t6 and (died_turn is None or died_turn > 6 or (won_turn is not None and won_turn <= died_turn)):
            win_before_loss_t6 += 1
        end_turn = min(8, turns)
        if wincon_achieved_t8 and (died_turn is None or died_turn > end_turn or (won_turn is not None and won_turn <= died_turn)):
            win_before_loss_t8 += 1
        end_turn_10 = min(10, turns)
        if wincon_achieved_t10 and (died_turn is None or died_turn > end_turn_10 or (won_turn is not None and won_turn <= died_turn)):
            win_before_loss_t10 += 1
        disruptions_t6_all.append(disruptions_at_t6)
        life_t6_all.append(life_at_t6)
        commander_events_t6_all.append(commander_events_by_t6)
        commander_removals_t6_all.append(commander_removals_by_t6)
        tokens_t6_all.append(tokens_at_t6)
        treasures_t6_all.append(treasures_at_t6)
        cards_seen_t6_all.append(cards_seen_at_t6)
        cmdr_dmg_t6_all.append(cmdr_dmg_at_t6)
        board_power_t6_all.append(board_power_at_t6)
        if won_turn is not None:
            win_turns_all.append(won_turn)
            if won_abrupt:
                abrupt_win_count += 1

    sorted_cmdr = sorted(commander_turns)
    mid = sorted_cmdr[len(sorted_cmdr) // 2]

    def _mean(vals: list[int]) -> float:
        return round(sum(vals) / max(1, len(vals)), 2)

    pct_cmdr_t2 = round(100.0 * sum(1 for t in commander_turns if t <= 2) / runs, 1)
    pct_cmdr_t3 = round(100.0 * sum(1 for t in commander_turns if t <= 3) / runs, 1)
    pct_cmdr_t4 = round(100.0 * sum(1 for t in commander_turns if t <= 4) / runs, 1)
    mean_events_t6 = _mean(commander_events_t6_all)

    setup_turns = EXPECTED_SETUP_TURNS.get(prof.bracket, 0)
    win_turn_counts: Counter[int] = Counter(win_turns_all)
    win_turn_histogram = {
        t: round(100.0 * win_turn_counts[t] / runs, 1) for t in range(1, turns + 1)
    }
    total_win_rate_pct = round(100.0 * len(win_turns_all) / runs, 1)
    pct_win_before_setup = (
        round(100.0 * sum(1 for t in win_turns_all if t < setup_turns) / runs, 1)
        if setup_turns > 0
        else 0.0
    )
    sorted_wins = sorted(win_turns_all)
    median_win_turn: float | None = (
        float(sorted_wins[len(sorted_wins) // 2]) if sorted_wins else None
    )
    p25_win_turn: float | None = None
    cum_wins = 0
    for t_key in range(1, turns + 1):
        cum_wins += win_turn_counts[t_key]
        if (100.0 * cum_wins / runs) >= 25.0:
            p25_win_turn = float(t_key)
            break
    pct_abrupt_wins = (
        round(100.0 * abrupt_win_count / len(win_turns_all), 1)
        if len(win_turns_all) >= 5
        else 0.0
    )
    pct_wincon_t8 = round(100.0 * wincon_ready_t8 / runs, 1)
    pct_wbl_t6 = round(100.0 * win_before_loss_t6 / runs, 1)
    overview_text = BRACKET_OVERVIEWS.get(prof.bracket, BRACKET_OVERVIEWS[3])["overview"]
    advisories: list[BracketAdvisory] = []
    advisory_warnings: list[str] = []
    criteria_report: list[BracketCriterionResult] = []
    if not skip_audit:
        all_raw_cards = [*cmdrs_raw, *mainboard]
        advisories = evaluate_deck_advisories(
            prof.bracket,
            audit,
            all_raw_cards,
            combos,
            pct_win_before_setup_turns=pct_win_before_setup,
            total_win_rate_pct=total_win_rate_pct,
            median_win_turn=median_win_turn,
            p25_win_turn=p25_win_turn,
            pct_abrupt_wins=pct_abrupt_wins,
            pct_wincon_ready_by_t8=pct_wincon_t8,
            pct_win_before_loss_by_t6=pct_wbl_t6,
        )
        advisory_warnings = [format_advisory_line(a) for a in advisories]
        criteria_report = evaluate_bracket_criteria(
            prof.bracket,
            audit,
            all_raw_cards,
            combos,
            runs=runs,
            turns=turns,
            pct_win_before_setup_turns=pct_win_before_setup,
            total_win_rate_pct=total_win_rate_pct,
            median_win_turn=median_win_turn,
            p25_win_turn=p25_win_turn,
            pct_abrupt_wins=pct_abrupt_wins,
            mean_board_power_t6=_mean(board_power_t6_all),
            mean_tokens_by_t6=_mean(tokens_t6_all),
            mean_total_opp_life_t8=_mean(total_opp_life_t8_all),
            mean_mana_t2=_mean(mana_by_turn[2]),
            mean_mana_t4=_mean(mana_by_turn[4]),
            mean_disruptions_by_t6=_mean(disruptions_t6_all),
            pct_survived_by_t4=round(100.0 * survived_by_t4 / runs, 1),
            pct_survived_by_t6=round(100.0 * survived_by_t6 / runs, 1),
            pct_wincon_ready_by_t4=round(100.0 * wincon_ready_t4 / runs, 1),
            pct_wincon_ready_by_t6=round(100.0 * wincon_ready_t6 / runs, 1),
            pct_wincon_ready_by_t8=pct_wincon_t8,
            pct_win_before_loss_by_t6=pct_wbl_t6,
        )
        audit.advisories = advisories
        audit.advisory_warnings = advisory_warnings
        audit.bracket_overview = overview_text
        audit.criteria_report = criteria_report

    return SimulationReport(
        commander_name=" // ".join(c.name for c in cmdrs),
        bracket=prof.bracket,
        runs=runs,
        turns=turns,
        audit=audit,
        mean_mana_t2=_mean(mana_by_turn[2]),
        mean_mana_t3=_mean(mana_by_turn[3]),
        mean_mana_t4=_mean(mana_by_turn[4]),
        mean_mana_t6=_mean(mana_by_turn[min(6, turns)]),
        pct_mana_screw_t4=round(100.0 * mana_screw_t4 / runs, 1),
        pct_color_screw_t4=round(100.0 * color_screw_t4 / runs, 1),
        pct_commander_by_t2=pct_cmdr_t2,
        pct_commander_by_t3=pct_cmdr_t3,
        pct_commander_by_t4=pct_cmdr_t4,
        median_commander_turn=float(mid),
        pct_tasigur_by_t2=pct_cmdr_t2,
        pct_tasigur_by_t3=pct_cmdr_t3,
        pct_tasigur_by_t4=pct_cmdr_t4,
        median_tasigur_turn=float(mid),
        mean_gy_t3=_mean(gy_at_t3),
        pct_engine_online_t4=round(100.0 * engine_online_t4 / runs, 1),
        mean_commander_events_by_t6=mean_events_t6,
        mean_commander_removals_by_t6=_mean(commander_removals_t6_all),
        mean_tasigur_activations_by_t6=mean_events_t6,
        mean_tokens_by_t6=_mean(tokens_t6_all),
        mean_treasures_created_by_t6=_mean(treasures_t6_all),
        mean_cards_seen_by_t6=_mean(cards_seen_t6_all),
        mean_commander_damage_by_t6=_mean(cmdr_dmg_t6_all),
        mean_board_power_t6=_mean(board_power_t6_all),
        pct_wincon_ready_by_t4=round(100.0 * wincon_ready_t4 / runs, 1),
        pct_wincon_ready_by_t6=round(100.0 * wincon_ready_t6 / runs, 1),
        pct_wincon_ready_by_t8=round(100.0 * wincon_ready_t8 / runs, 1),
        pct_wincon_ready_by_t10=round(100.0 * wincon_ready_t10 / runs, 1),
        pct_survived_by_t4=round(100.0 * survived_by_t4 / runs, 1),
        pct_survived_by_t6=round(100.0 * survived_by_t6 / runs, 1),
        pct_win_before_loss_by_t6=round(100.0 * win_before_loss_t6 / runs, 1),
        pct_win_before_loss_by_t8=round(100.0 * win_before_loss_t8 / runs, 1),
        pct_win_before_loss_by_t10=round(100.0 * win_before_loss_t10 / runs, 1),
        mean_total_opp_life_t6=_mean(total_opp_life_t6_all),
        mean_total_opp_life_t8=_mean(total_opp_life_t8_all),
        mean_opponents_eliminated_t6=_mean(opps_elim_t6_all),
        mean_opponents_eliminated_t8=_mean(opps_elim_t8_all),
        pct_self_loss=round(100.0 * self_losses / runs, 1),
        mean_disruptions_by_t6=_mean(disruptions_t6_all),
        mean_life_t6=_mean(life_t6_all),
        mean_basic_fails_to_find=round(basic_fails_total / runs, 3),
        mean_dead_cards_in_hand_t4=_mean(dead_cards_t4),
        expected_setup_turns=setup_turns,
        win_turn_histogram=win_turn_histogram,
        total_win_rate_pct=total_win_rate_pct,
        pct_win_before_setup_turns=pct_win_before_setup,
        median_win_turn=median_win_turn,
        p25_win_turn=p25_win_turn,
        pct_abrupt_wins=pct_abrupt_wins,
        advisories=advisories,
        advisory_warnings=advisory_warnings,
        bracket_overview=overview_text,
        criteria_report=criteria_report,
    )


def summarize_card_roles(mainboard: list[CardProfile]) -> dict[str, int]:
    """Return high-level mechanic category counts for reporting."""
    counts: Counter[str] = Counter()
    for c in mainboard:
        if c.is_land:
            counts["lands"] += 1
        elif c.is_mdfc_land:
            counts["mdfc_lands"] += 1
        if c.is_fetchland:
            counts["fetchlands"] += 1
        if c.is_ramp_piece:
            counts["ramp_pieces"] += 1
        if c.interaction_kind in ("any_counter", "noncreature_counter", "redirect_or_veil"):
            counts["stack_interaction"] += 1
        if c.is_free_interaction:
            counts["free_interaction"] += 1
        if c.is_stax_piece:
            counts["stax_pieces"] += 1
        if c.self_mill > 0 or c.recurring_self_mill > 0 or c.cantrip:
            counts["gy_fuel_and_cantrips"] += 1
        if c.has_flash_or_instant:
            counts["instant_or_flash"] += 1
        if c.is_interaction:
            counts["interaction"] += 1
        if c.draw_engine:
            counts["draw_engines"] += 1
        if c.is_wincon:
            counts["wincons"] += 1
        if c.pod_tutor_delta > 0:
            counts["pod_tutors"] += 1
        if c.tutor_target != "none":
            counts["tutors"] += 1
    return dict(counts)
