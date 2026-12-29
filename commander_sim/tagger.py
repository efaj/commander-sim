"""Deterministic Scryfall-backed card mechanics profiler for Commander simulation."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from commander_sim.ability_ast import parse_oracle_clauses
from commander_sim.game_changers import GameChangerCategory, lookup_game_changer_category

BASIC_LAND_TYPES = ("Plains", "Island", "Swamp", "Mountain", "Forest")
MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")
WORD_NUMBERS: dict[str, int] = {
    "a": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
}
_BASIC_TYPE_TO_MANA = {
    "Plains": "W",
    "Island": "U",
    "Swamp": "B",
    "Mountain": "R",
    "Forest": "G",
}

_PLURAL_SUBTYPE_IRREGULAR = {
    "elves": "elf",
    "dwarves": "dwarf",
    "wolves": "wolf",
    "faeries": "faerie",
    "allies": "ally",
    "harpies": "harpy",
    "zombies": "zombie",
    "goblins": "goblin",
    "soldiers": "soldier",
    "knights": "knight",
    "wizards": "wizard",
    "citizens": "citizen",
    "slivers": "sliver",
    "daleks": "dalek",
    "equipment": "equipment",
    "food": "food",
    "clues": "clue",
    "treasures": "treasure",
    "humans": "human",
    "angels": "angel",
    "demons": "demon",
    "dragons": "dragon",
    "merfolk": "merfolk",
    "mice": "mouse",
    "fungi": "fungus",
}

_WORD_TO_COLOR = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}


def _singularize_subtype(word: str) -> str:
    low = word.strip().lower()
    if low in _PLURAL_SUBTYPE_IRREGULAR:
        return _PLURAL_SUBTYPE_IRREGULAR[low]
    if low.endswith("ies") and len(low) > 4:
        return low[:-3] + "y"
    if low.endswith(("ches", "shes", "sses", "xes", "zes")) and len(low) > 4:
        return low[:-2]
    if low.endswith("s") and not low.endswith("ss") and len(low) > 3:
        return low[:-1]
    return low


def _extract_spawned_token_traits(oracle_low: str) -> tuple[set[str], set[str]]:
    """Extract colors and subtypes of creature tokens created by a card."""
    colors: set[str] = set()
    subtypes: set[str] = set()
    if "create" not in oracle_low or "token" not in oracle_low:
        return colors, subtypes
    for m in re.finditer(r"create\s+[^\n.]*?creature tokens?", oracle_low):
        phrase = m.group(0)
        for cname, ccode in _WORD_TO_COLOR.items():
            if re.search(rf"\b{cname}\b", phrase):
                colors.add(ccode)
        sub_m = re.search(
            r"(?:(?:\d+|x)/(?:\d+|x)|colorless|white|blue|black|red|green|and)\s+([a-z\-\s]+?)\s+creature tokens?",
            phrase,
        )
        if sub_m:
            for tok in sub_m.group(1).split():
                if tok not in _WORD_TO_COLOR and tok not in ("and", "artifact", "enchantment", "legendary", "a", "an"):
                    subtypes.add(_singularize_subtype(tok))
    return colors, subtypes


def _parse_word_or_int(token: str) -> int:
    low = token.strip().lower()
    if low.isdigit():
        return int(low)
    return WORD_NUMBERS.get(low, 0)


def _extract_produced_mana(text_low: str) -> set[str]:
    """Infer mana colors produced from Scryfall oracle text `Add ...` clauses."""
    found: set[str] = set()
    if (
        "one mana of any color" in text_low
        or "mana of any color in your commander" in text_low
        or "mana of any color that a land" in text_low
        or "of the chosen color" in text_low
        or "mana of any type" in text_low
    ):
        found.update(("W", "U", "B", "R", "G"))
    for match in re.finditer(r"\badd\b([^\n.]+)", text_low):
        clause = match.group(1)
        for sym in MANA_SYMBOL_RE.findall(clause):
            up = sym.upper()
            if up in ("W", "U", "B", "R", "G", "C"):
                found.add(up)
            elif "/" in up:
                for part in up.split("/"):
                    if part in ("W", "U", "B", "R", "G"):
                        found.add(part)
    return found


class CardProfile(BaseModel):
    """Structured mechanical profile derived deterministically from Scryfall JSON."""

    name: str
    cmc: float
    power: int = 0
    generic_mana: int = 0
    colored_pips: int = 0
    pip_counts: dict[str, int] = Field(default_factory=dict)
    has_x_cost: bool = False
    is_commander: bool = False
    game_changer: bool = False
    game_changer_category: GameChangerCategory | None = None

    # Type & speed flags
    is_land: bool = False
    is_mdfc_land: bool = False
    is_basic: bool = False
    is_creature: bool = False
    is_instant_or_sorcery: bool = False
    is_spell_fuel: bool = False  # Instant/sorcery that naturally goes to GY after cast
    has_flash_or_instant: bool = False
    has_evasion: bool = False
    free_with_commander: bool = False
    grants_flash: bool = False
    opp_turn_cost_reduction: int = 0

    # Land subtypes & tempo
    basic_types: set[str] = Field(default_factory=set)
    produced_mana: set[str] = Field(default_factory=set)
    is_fetchland: bool = False
    surveil_land: bool = False
    basic_scaling_land_type: str = ""
    basic_scaling_land_cost: int = 0
    land_sac_ramp_cost: int = 0
    land_sac_ramp_count: int = 0
    land_sac_ramp_basic_only: bool = True
    etb_tapped: Literal[
        "untapped",
        "conditional_early_tap",
        "slowland",
        "fastland",
        "checkland",
        "revealland",
        "three_other_islands",
        "always",
    ] = "untapped"
    requires_swamp_for_color: bool = False
    is_filter_land: bool = False
    is_signet_filter_land: bool = False
    is_cabal_coffers: bool = False
    is_urborg: bool = False
    is_yavimaya: bool = False

    # Ramp properties
    is_dork: bool = False
    is_bloom_tender: bool = False
    is_deathrite: bool = False
    is_arbor_elf: bool = False
    dork_mana: int = 1
    nonland_mana_bonus: int = 0
    tap_creature_for_mana: bool = False
    spawns_artifact_tokens_on_opp_cast: bool = False
    tap_two_artifacts_for_mana: bool = False
    storm_mana_on_cast: int = 0
    etb_untaps_lands: int = 0
    untaps_power_lands: bool = False
    bonus_treasure_amount: int = 0
    is_land_aura: bool = False
    rock_net_mana: int = 0  # Extra mana produced per tap (Sol Ring = 2)
    rock_burst_mana: int = 0  # One-shot / non-untapping burst mana (Mana Vault, Grim Monolith, Lotus Petal)
    rock_mv: int = 99
    mox_pitch_type: Literal["none", "nonland", "land"] = "none"
    mox_metalcraft: bool = False
    mox_requires_legendary: bool = False
    off_turn_spell_tax: int = 0
    activated_wishclaw_tutor: bool = False
    discards_random_on_cast: bool = False
    has_bargain_free_cast_4: bool = False
    is_spirit_guide: bool = False
    ritual_requires_creature_sac: bool = False
    ritual_scales_sac_cmc: bool = False
    ritual_threshold_bonus: int = 0
    spell_requires_creature_sac: bool = False
    artifact_ramp_cost: int = 0
    artifact_ramp_count: int = 0
    land_ramp_count: int = 0
    land_ramp_untapped: bool = False
    land_ramp_sacrifices_land: bool = False
    land_ramp_basic_only: bool = False

    # Delve, GY velocity, Card Draw & Tutors
    has_delve: bool = False
    self_mill: int = 0
    etb_self_mill: int = 0
    recurring_self_mill: int = 0
    combat_self_mill: int = 0
    is_dredge: int = 0
    grants_gy_permanent_retrace: bool = False
    has_free_discard_outlet: bool = False
    is_looter_engine: bool = False
    etb_when_milled: bool = False
    drain_when_milled: int = 0
    shuffles_gy_when_milled: bool = False
    gy_return_on_landfall: bool = False
    gy_return_on_gy_creature: bool = False
    gy_return_on_lifegain: int = 0
    flashback_sac_creatures: int = 0
    gy_exile_cards_cost: int = 0
    sac_unless_escaped: bool = False
    etb_or_attack_hand_land_drop: bool = False
    etb_or_attack_lifegain: int = 0
    crew_power: int = 0
    mill_puts_lands_to_bf: bool = False
    mill_creature_token: int = 0
    mill_trigger_once_per_turn: bool = False
    mill_land_token_once_per_turn: bool = False
    mill_drain_card_types: bool = False
    mill_nonland_counters: bool = False
    gy_creature_ping: bool = False
    gy_creature_leave_ping: bool = False
    etb_gy_land_to_bf: bool = False
    attack_gy_land_to_bf: bool = False
    tokens_tap_for_mana: bool = False
    leave_gy_tokens: int = 0
    leave_gy_creature_only: bool = False
    leave_gy_investigate: bool = False
    leave_gy_counters: bool = False
    landcycling_cost: int = 0
    landcycling_type: str = ""
    draw_burst: int = 0
    tucks_hand_to_top: int = 0
    wheel_mode: Literal["none", "discard", "shuffle"] = "none"
    wheel_shuffles_gy: bool = False
    topdeck_swap_cost: int = 0
    untaps_lands: int = 0
    draw_engine: bool = False
    draw_greatest_power: bool = False
    draw_per_creature: bool = False
    tap_draw_if_token_created: bool = False
    token_enter_once_per_turn_draw: bool = False
    end_step_draw: int = 0
    combat_draw_engine: bool = False
    combat_draw_per_opponent: bool = False
    growing_tap_draw: bool = False
    etb_turn_protection: bool = False
    pay_life_end_step_draw: bool = False
    activated_pay_life_draw_cost: int = 0
    activated_pay_life_draw_count: int = 0
    activated_pay_life_draw_mana: int = 0
    has_lifelink: bool = False
    extra_beginning_phase: bool = False
    surveil_on_noncreature_cast: int = 0
    grants_turn_gy_play: bool = False
    casts_from_opp_gy: bool = False
    combat_casts_gy_artifact: bool = False
    flash_draw_engine: bool = False
    cantrip: bool = False

    # Synergy, Control & Win Cons
    tasigur_cost_reducer: int = 0
    activated_sink_cost: int = 0
    sink_returns_gy_nonland: bool = False
    sink_draws_or_ramps: bool = False
    activated_look_top_creature_cost: int = 0
    activated_look_top_count: int = 0
    repeatable_bf_tutor_cost: int = 0
    repeatable_bf_tutor_legendary: bool = False
    is_changeling: bool = False
    tap_subtype_treasure: str = ""
    sac_treasures_bf_tutor_cost: int = 0
    untaps_artifact_with_two_artifacts: bool = False
    spawns_tokens_on_opp_cast: bool = False
    spawns_tokens_on_spell: bool = False
    creates_tokens_on_cast: int = 0
    has_x_tokens: bool = False
    combat_tokens: int = 0
    mobilize_tokens: int = 0
    prevents_token_sacrifice: bool = False
    scales_tokens_per_attacking_subtype: str = ""
    spawned_token_is_artifact: bool = False
    spawned_token_power: int = 1
    upkeep_tokens: int = 0
    each_upkeep_tokens: int = 0
    combat_populate: int = 0
    activated_populate_cost: int = 0
    activated_populate_taps: bool = False
    activated_x_life_token_cost: int = 0
    spell_populates: int = 0
    has_x_populate: bool = False
    doubles_tokens_on_cast: bool = False
    populates_on_noncreature_cast: bool = False
    lifegain_on_creature_etb: bool = False
    end_step_lifegain_token_power: int = 0
    end_step_lifegain_token_each: bool = False
    end_step_copy_created_if_ascend: bool = False
    lord_power_bonus: int = 0
    opp_board_debuff: int = 0
    is_anthem_finisher: bool = False
    grants_creatures_tap_mana: bool = False
    attack_charge_mana_per_attacker: bool = False
    drain_on_event: int = 0
    untap_multiplier: int = 1  # Seedborn Muse = 4 untaps per cycle
    creature_untap_multiplier: int = 1
    equipped_each_combat_untap: bool = False
    grants_activated_ability_haste: bool = False
    tap_untap_creature_cost: int = -1
    pod_tutor_delta: int = 0  # Neoform=1, Eldritch=2, Birthing Pod=1
    pod_exact_mv: bool = False
    is_repeatable_pod: bool = False
    is_planeswalker: bool = False
    starting_loyalty: int = 0
    pw_plus_loyalty: int = 0
    pw_plus_draw: int = 0
    pw_tucks_from_hand: bool = False
    pw_plus_tokens: int = 0
    pw_polymorph_cost: int = 0
    is_boss_planeswalker: bool = False
    is_polymorph_spell: bool = False
    is_single_target_polymorph: bool = False
    activated_polymorph_cost: int = 0
    polymorph_hits_count: int = 1
    polymorph_allows_artifact: bool = False
    polymorph_allows_planeswalker: bool = False
    is_reanimate: bool = False
    reanimate_lose_mv_life: bool = False
    reanimate_max_cmc: int = 99
    reanimate_nonlegendary_only: bool = False
    reanimate_allows_noncreature: bool = False
    reanimate_copies_from_gy: bool = False
    is_recursion: bool = False
    clone_scope: Literal[
        "none",
        "any_nonland",
        "land",
        "creature",
        "artifact",
        "enchantment",
        "artifact_enchantment",
        "artifact_creature",
    ] = "none"
    creates_temp_copy_token: bool = False
    flicker_on_noncreature_cast: bool = False
    exiles_gy_for_abilities: bool = False
    copies_creature_abilities: bool = False
    sac_for_silence: bool = False
    is_interaction: bool = False
    interaction_kind: Literal[
        "none",
        "any_counter",
        "noncreature_counter",
        "redirect_or_veil",
        "spot_removal",
        "board_wipe",
    ] = "none"
    is_free_interaction: bool = False
    buyback_cost: int = 0
    buyback_colored_pips: int = 0
    x_counter_min_x: int = 0
    grants_protection_or_silence: bool = False
    grants_creature_shroud_hexproof: bool = False
    makes_uncounterable: bool = False
    uncounterable_creatures_only: bool = False
    uncounterable_legendary_only: bool = False
    has_pw_combat_tax: bool = False
    is_stax_piece: bool = False
    hand_lock_stax: bool = False
    auto_counter_per_turn: bool = False
    copies_own_spells: bool = False
    opp_cast_restriction_stax: bool = False
    blocks_even_mv_spells: bool = False
    has_chosen_type_protection: bool = False
    has_intrinsic_self_protection: bool = False
    free_pitch_requires_card: bool = False
    free_pitch_off_turn_only: bool = False
    free_trap_zero_cost: bool = False
    phyrexian_free_life_cost: int = 0
    channel_bounce_creature_cost: int = 0
    channel_destroy_art_ench_cost: int = 0
    is_bounce_removal: bool = False
    is_exile_removal: bool = False
    is_creature_theft_etb: bool = False
    tucks_from_hand_to_top: int = 0
    is_wheel_draw: bool = False
    exile_heals_power: bool = False
    is_burden_draw_ring: bool = False
    is_parasitic_draw: bool = False
    is_parasitic_treasure: bool = False
    is_ad_nauseam: bool = False
    life_cost_on_cast: int = 0
    life_cost_per_turn: int = 0
    combo_tags: set[str] = Field(default_factory=set)
    is_wincon: bool = False
    is_boss_creature: bool = False

    # Metadata & legality
    color_identity: set[str] = Field(default_factory=set)
    has_explicit_ci: bool = False
    card_colors: set[str] = Field(default_factory=set)
    card_types: set[str] = Field(default_factory=set)
    subtypes: set[str] = Field(default_factory=set)
    is_legendary: bool = False
    has_vigilance: bool = False
    allows_multiples: bool = False
    is_mass_land_denial: bool = False
    is_extra_turn: bool = False
    has_partner_or_background: bool = False
    has_eminence: bool = False
    cmdr_cheat_cost: int = 0

    # Generic Hybrid Clause AST derived fields (non-overlapping with legacy fields)
    ast_etb_ping: int = 0
    ast_dies_drain: int = 0
    ast_sac_outlet_value: int = 0
    ast_blink_value: int = 0
    ast_voltron_buff: int = 0
    ast_token_multiplier: int = 1
    ast_counter_multiplier: int = 1
    ast_counter_additive: int = 0
    ast_etb_multiplier: int = 1
    ast_dies_multiplier: int = 1
    ast_extra_upkeep: bool = False
    ast_extra_combat: bool = False
    ast_activated_extra_combat_cost: int = 0
    ast_draw_multiplier: int = 1
    ast_damage_multiplier: int = 1
    ast_cast_trigger_multiplier: int = 1
    ast_artifact_etb_ping: int = 0
    ast_spell_cast_ping: int = 0
    ast_spell_cast_ping_noncreature: bool = False
    ast_topdeck_scope: Literal[
        "none", "any", "creature", "artifact", "instant_sorcery", "land"
    ] = "none"
    ast_pillowfort: bool = False
    ast_repeatable_edict: bool = False
    ast_board_protection: bool = False
    ast_opp_max_hand_reduction: int = 0
    ast_opp_discard_each: int = 0
    ast_opp_discard_target: int = 0
    ast_opp_discard_trigger: str = ""
    ast_opp_extra_draw_lock: bool = False
    ast_clause_count: int = 0
    ast_unparsed_clauses: list[str] = Field(default_factory=list)

    # First-principles lethal / combat penetration / combo conversion tags
    has_haste: bool = False
    has_trample: bool = False
    tokens_have_haste: bool = False
    grants_team_haste_until_eot: bool = False
    is_x_team_overrun: bool = False
    has_extort: bool = False
    opponents_creatures_enter_tapped: bool = False
    is_storm_lifegain_reservoir: bool = False
    bounces_perm_on_spell_cast: bool = False
    returns_inst_sorc_from_gy: bool = False
    returns_inst_sorc_from_gy_extra_cost: int = 0
    colored_mana_self_damage: int = 0
    grants_team_unblockable: bool = False
    halves_opp_blockers: bool = False
    has_mandatory_end_step_draw: bool = False
    x_damage_each_opp_mult: int = 0
    x_cost_multiplier: int = 1
    x_targets_up_to_x: bool = False
    x_damage_max_opponents: int = 3
    has_x_surge: bool = False
    surge_x_multiplier: int = 1
    surge_generic_mana: int = 0
    surge_colored_pips: int = 0
    is_legendary_sorcery: bool = False
    has_x_draw: bool = False
    x_draw_discards: int = 0
    x_ten_untaps_lands: int = 0
    spawns_x_mv_token_on_noncreature: bool = False
    ast_ritual_per: Literal[
        "none", "creatures_you_control", "tokens", "artifacts", "lands", "graveyard_cards"
    ] = "none"
    ast_ritual_base: int = 0
    untaps_all_lands: bool = False
    mass_team_copy_until_eot: bool = False
    copy_token_nonlegendary: bool = False
    copy_token_kicker_cost: int = 0
    copy_token_kicker_count: int = 1
    has_rebound: bool = False
    grants_turn_inst_sorc_flashback: bool = False
    modal_both_with_commander: bool = False
    etb_loot: int = 0
    class_level2_cost: int = 0
    storm_spell_burn_each_opp: bool = False
    class_level3_cost: int = 0
    ast_counter_next_main_mana_mode: Literal["none", "colorless", "any"] = "none"
    ast_counter_treasures_per_mv: bool = False
    ast_counter_tokens_per_mv: bool = False
    counter_max_target_cmc: int = 99
    counter_soft_tax: int = 0
    opp_draw_ping_damage: int = 0
    cant_be_countered: bool = False
    is_storm_opp_mill: bool = False
    is_perm_etb_opp_mill: bool = False
    is_tap_opp_mill_artifact: bool = False
    sac_return_gy_card_cost: int = 0
    is_x_target_draw_shuffle: bool = False
    steals_opp_library_card: bool = False
    casts_opp_graveyards: bool = False

    # Cost reductions & alternative casts
    has_convoke: bool = False
    has_affinity_artifacts: bool = False
    affinity_types: list[str] = Field(default_factory=list)
    grants_affinity_artifacts_scope: Literal[
        "none", "all", "artifact_creature", "creature_planeswalker"
    ] = "none"
    has_improvise: bool = False
    grants_improvise_nonartifact: bool = False
    has_undaunted: bool = False
    spawned_token_colors: set[str] = Field(default_factory=set)
    spawned_token_subtypes: set[str] = Field(default_factory=set)
    alt_free_pitch: bool = False
    cost_reducer_amount: int = 0
    cost_reducer_scope: Literal[
        "none", "all", "instant_sorcery", "artifact", "enchantment", "creature"
    ] = "none"
    token_spell_cost_reduction: bool = False
    has_adventure: bool = False
    adventure_cmc: int = 0
    adventure_draw: int = 0
    has_graveyard_cast: bool = False
    gy_cast_cost: int = 0
    has_cascade: bool = False
    discover_limit: int = 0

    # Fast mana, treasures & special lands
    ritual_net_mana: int = 0
    ritual_mana_color: str = "C"
    burst_mana_color: str = "C"
    counter_grants_target_treasures: int = 0
    counter_grants_target_bird: bool = False
    counter_exiles_target: bool = False
    creates_treasures_on_cast: int = 0
    recurring_treasures: int = 0
    land_mana_doubler_scope: Literal[
        "none",
        "all",
        "chosen_color",
        "imprint_land",
        "Plains",
        "Island",
        "Swamp",
        "Mountain",
        "Forest",
    ] = "none"
    turn_land_doubler_type: str = ""
    upkeep_land_to_hand_type: str = ""
    growing_mana_per_turn: int = 0
    land_mana_amount: int = 1
    is_bounceland: bool = False
    requires_five_lands: bool = False
    is_cradle_land: bool = False
    is_sanctum_land: bool = False
    is_nykthos_land: bool = False
    is_construct_saga: bool = False
    saga_artifact_tutor: bool = False
    etb_gy_spell_to_top: bool = False
    gy_copy_permanent_cost: int = 0

    # Synergy engines (Landfall, Impulse, Cast-Draw, Blink, Aristocrats, Tutors, Voltron)
    extra_land_drops: int = 0
    can_play_lands_from_gy: bool = False
    landfall_draw: bool = False
    landfall_mana_or_treasure: bool = False
    landfall_tokens: bool = False
    impulse_draw: int = 0
    recurring_impulse: int = 0
    cast_draw_scope: Literal[
        "none", "creature", "enchantment", "artifact", "instant_sorcery", "noncreature"
    ] = "none"
    etb_draw: int = 0
    etb_ramp: int = 0
    etb_multiplier: int = 1
    flicker_per_turn: int = 0
    is_skullclamp: bool = False
    is_mana_altar: int = 0
    sac_spell_draw: int = 0
    dies_drain: int = 0
    dies_draw: bool = False
    tutor_target: Literal[
        "none",
        "any",
        "creature",
        "artifact",
        "enchantment",
        "artifact_enchantment",
        "instant_sorcery",
        "land",
    ] = "none"
    tutor_to_top: bool = False
    tutor_to_gy: bool = False
    tutor_nonlegendary_only: bool = False
    is_pile_tutor: bool = False
    tutor_max_cmc: int = 99
    transmute_cost: int = 0
    is_x_creature_tutor_to_bf: bool = False
    x_tutor_green_only: bool = False
    x_tutor_can_from_gy: bool = False
    activated_tutor_cost: int = 0
    sac_creature_tutor_cost_life: int = 0
    draws_commander_cmc: bool = False
    is_devotion_drain: bool = False
    devotion_drain_color: str = ""
    is_topdeck_engine: bool = False
    transform_power: int = 0
    transforms_on_board: bool = False
    has_backface_wincon: bool = False
    voltron_buff: int = 0
    counter_growth_per_turn: int = 0

    @property
    def is_ramp_piece(self) -> bool:
        """Whether this card accelerates mana development or land drops."""
        return bool(
            self.is_dork
            or self.nonland_mana_bonus > 0
            or (self.tap_creature_for_mana and not self.is_land)
            or self.spawns_artifact_tokens_on_opp_cast
            or self.storm_mana_on_cast > 0
            or self.etb_untaps_lands >= 2
            or self.rock_net_mana > 0
            or self.rock_burst_mana > 0
            or self.is_spirit_guide
            or self.land_ramp_count > 0
            or self.artifact_ramp_count > 0
            or (self.land_sac_ramp_count > 0 and self.land_sac_ramp_basic_only)
            or self.etb_ramp > 0
            or self.is_land_aura
            or self.ritual_net_mana > 0
            or self.ast_ritual_per != "none"
            or self.untaps_all_lands
            or self.land_mana_doubler_scope != "none"
            or self.turn_land_doubler_type != ""
            or self.growing_mana_per_turn > 0
            or self.upkeep_land_to_hand_type != ""
            or self.saga_artifact_tutor
            or self.clone_scope == "land"
        )

    @property
    def effective_token_subtypes(self) -> set[str]:
        """Return token subtypes enriched with `artifact_token` when this card spawns artifact tokens."""
        return self.spawned_token_subtypes | ({"artifact_token"} if self.spawned_token_is_artifact else set())


def allowed_color_identity(commanders: list[CardProfile]) -> set[str] | None:
    """Return the shared commander color identity union, or `None` if any lacks explicit CI."""
    if not commanders or not all(c.has_explicit_ci for c in commanders):
        return None
    allowed: set[str] = set()
    for cm in commanders:
        allowed.update(cm.color_identity)
    return allowed


def parse_mana_cost(mana_cost: str) -> tuple[int, int, dict[str, int], bool]:
    """Return `(generic_mana, colored_pips, pip_counts, has_x)` from Scryfall `mana_cost`."""
    generic = 0
    colored = 0
    pips: dict[str, int] = {}
    has_x = False
    for sym in MANA_SYMBOL_RE.findall(mana_cost or ""):
        up = sym.upper()
        if up == "X":
            has_x = True
        elif up.isdigit():
            generic += int(up)
        elif "/" in up and "P" not in up and not up.startswith("2/"):
            colored += 1
            primary = up.split("/")[0]
            pips[primary] = pips.get(primary, 0) + 1
        elif "/" in up and "P" in up:
            # Phyrexian mana can usually be paid with 2 life instead of mana
            continue
        elif up in ("W", "U", "B", "R", "G", "C"):
            colored += 1
            pips[up] = pips.get(up, 0) + 1
    return generic, colored, pips, has_x


def _derive_add_color(p_mana: set[str] | frozenset[str], low_txt: str) -> str:
    """Derive a single floating-mana bucket ('W'|'U'|'B'|'R'|'G'|'C'|'ANY') for rituals/burst rocks."""
    if "any color" in low_txt or len(set(p_mana) - {"C"}) > 1:
        return "ANY"
    colored = [c for c in ("W", "U", "B", "R", "G") if c in p_mana]
    if len(colored) == 1:
        return colored[0]
    return "C"


def profile_card(card: dict[str, Any], *, is_commander: bool = False) -> CardProfile:
    """Build a deterministic `CardProfile` from a Scryfall card dictionary."""
    name = card.get("name", "")
    faces = card.get("card_faces") or []
    front = faces[0] if faces else card
    back = faces[1] if len(faces) >= 2 else None

    front_type = front.get("type_line") or card.get("type_line") or ""
    front_oracle = front.get("oracle_text") or card.get("oracle_text") or ""
    mana_cost = front.get("mana_cost") or card.get("mana_cost") or ""
    cmc = float(card.get("cmc") or 0.0)
    raw_power = str(front.get("power") or card.get("power") or "0").strip()
    power = (
        int(raw_power)
        if raw_power.isdigit()
        else (3 if raw_power == "*" and "number of card types" in front_oracle.lower() else 0)
    )
    keywords = {str(k).lower() for k in (card.get("keywords") or [])} | {
        str(k).lower() for k in (front.get("keywords") or [])
    }
    produced = {str(m).upper() for m in (card.get("produced_mana") or [])}
    game_changer_category = lookup_game_changer_category(
        name, oracle_id=card.get("oracle_id")
    )
    game_changer = game_changer_category is not None

    generic, colored, pip_counts, has_x = parse_mana_cost(mana_cost)
    is_land = "Land" in front_type
    if "Room" in front_type and front.get("mana_cost"):
        cmc = float(generic + colored)
    back_type = back.get("type_line", "") if back else ""
    back_oracle = back.get("oracle_text", "") if back else ""
    is_mdfc_land = (not is_land) and bool(back and "Land" in back_type)
    is_basic = is_land and ("Basic" in front_type)
    is_creature = "Creature" in front_type
    is_planeswalker = "Planeswalker" in front_type
    raw_loyalty = str(front.get("loyalty") or card.get("loyalty") or "0").strip()
    starting_loyalty = int(raw_loyalty) if raw_loyalty.isdigit() else 0
    is_instant_or_sorcery = "Instant" in front_type or "Sorcery" in front_type
    basic_types = {bt for bt in BASIC_LAND_TYPES if bt in front_type}
    for bt in basic_types:
        produced.add(_BASIC_TYPE_TO_MANA[bt])

    oracle_low = front_oracle.lower()
    no_reminder_oracle = re.sub(r"\([^)]*\)", "", oracle_low)
    back_oracle_low = back_oracle.lower()
    land_oracle_low = back_oracle_low if is_mdfc_land else oracle_low
    adv_instant = bool(back and ("Instant" in back_type or "flash" in back_oracle_low))
    has_flash_or_instant = (not is_land) and (
        "Instant" in front_type or "flash" in keywords or adv_instant
    )
    has_evasion = (
        any(
            k in keywords
            for k in ("flying", "menace", "shadow", "horsemanship", "fear", "skulk")
        )
        or "can't be blocked" in oracle_low
    )
    free_with_commander = (
        "if you control a commander, you may cast this spell without paying its mana cost"
        in oracle_low
    )
    grants_flash = "as though they had flash" in oracle_low
    opp_turn_cost_reduction = (
        1
        if (
            ("during each opponent's turn" in oracle_low or "during an opponent's turn" in oracle_low)
            and "cost {1} less" in oracle_low
        )
        else 0
    )

    if is_land or is_mdfc_land or is_creature or "Artifact" in front_type:
        produced |= _extract_produced_mana(oracle_low)
        if back and "Land" in back_type:
            produced |= _extract_produced_mana(back_oracle_low)

    is_fetchland = (
        is_land
        and "saga" not in front_type.lower()
        and "search your library for a" in oracle_low
        and any(
            w in oracle_low
            for w in ("land", "plains", "island", "swamp", "mountain", "forest", "gate", "desert", "cave", "locus")
        )
        and "sacrifice" in oracle_low
        and cmc == 0
        and not bool(re.search(r"\{\d+\}\s*,\s*\{t\}[^\n:]*sacrifice", oracle_low))
    )
    land_sac_ramp_cost = 0
    land_sac_ramp_count = 0
    land_sac_ramp_basic_only = True
    land_sac_m = (
        re.search(
            r"\{(\d+)\}\s*,\s*\{t\}[^\n:]*sacrifice[^:\n]*:\s*search your library for ([^\n.]+onto the battlefield[^\n.]*)",
            oracle_low,
        )
        if is_land
        else None
    )
    if land_sac_m:
        land_sac_ramp_cost = int(land_sac_m.group(1))
        land_sac_clause = land_sac_m.group(2)
        land_sac_ramp_basic_only = "basic" in land_sac_clause
        land_sac_ramp_count = (
            2 if ("two " in land_sac_clause or "up to two" in land_sac_clause) else 1
        )

    basic_scaling_land_type = ""
    basic_scaling_land_cost = 0
    bs_m = (
        re.search(
            r"\{(\d+)\}\s*,\s*\{t\}:\s*add\s*\{[wubrg]\}\s*for each basic (plains|island|swamp|mountain|forest) you control",
            oracle_low,
        )
        if is_land
        else None
    )
    if bs_m:
        basic_scaling_land_cost = int(bs_m.group(1))
        basic_scaling_land_type = bs_m.group(2).capitalize()

    surveil_land = is_land and "surveil 1" in oracle_low
    is_cabal_coffers = name == "Cabal Coffers"
    is_urborg = name.startswith("Urborg, Tomb of Yawgmoth")
    is_yavimaya = name.startswith("Yavimaya, Cradle of Growth")
    is_signet_filter_land = is_land and bool(
        re.search(r"\{1\}\s*,\s*\{t\}:\s*add\s*\{[wubrg]\}\{[wubrg]\}", oracle_low)
    )
    is_filter_land = is_land and (
        is_signet_filter_land
        or bool(re.search(r"\{[wubrg]/[wubrg]\}\s*,\s*\{t\}:\s*add", oracle_low))
    )
    requires_swamp_for_color = is_land and "activate only if you control a swamp" in land_oracle_low

    # Etb tapped logic across land or MDFC land back face
    etb_tapped: Literal[
        "untapped",
        "conditional_early_tap",
        "slowland",
        "fastland",
        "checkland",
        "revealland",
        "three_other_islands",
        "always",
    ] = "untapped"
    if is_land or is_mdfc_land:
        if "you may pay" in land_oracle_low and "life" in land_oracle_low:
            etb_tapped = "untapped"
        elif "two or more opponents" in land_oracle_low:
            etb_tapped = "untapped"
        elif "two or more other lands" in land_oracle_low:
            etb_tapped = "slowland"
        elif "two or fewer other lands" in land_oracle_low:
            etb_tapped = "fastland"
        elif "you may reveal a" in land_oracle_low or "you may reveal an" in land_oracle_low:
            etb_tapped = "revealland"
        elif "enters tapped unless you control three or more other islands" in land_oracle_low:
            etb_tapped = "three_other_islands"
        elif (
            "enters tapped unless you control a" in land_oracle_low
            or "enters tapped unless you control an" in land_oracle_low
        ):
            etb_tapped = "checkland"
        elif "enters tapped unless" in land_oracle_low or "tapped unless you control" in land_oracle_low:
            etb_tapped = "conditional_early_tap"
        elif "enters tapped" in land_oracle_low or "enters the battlefield tapped" in land_oracle_low:
            etb_tapped = "always"

    # Mana dorks & land auras
    is_bloom_tender = is_creature and (
        "for each color among permanents you control, add one mana of that color"
        in no_reminder_oracle
    )
    is_deathrite = name == "Deathrite Shaman"
    is_arbor_elf = name == "Arbor Elf"
    untaps_other_perm_dork = is_creature and bool(
        re.search(
            r"\{t\}\s*:\s*untap (?:another )?target (?:permanent|artifact|land)",
            no_reminder_oracle,
        )
    )
    if untaps_other_perm_dork or is_bloom_tender:
        produced.update(("W", "U", "B", "R", "G"))
    is_dork = is_creature and (
        "{t}: add" in oracle_low
        or is_bloom_tender
        or is_arbor_elf
        or is_deathrite
        or untaps_other_perm_dork
    )
    dork_mana = 3 if is_bloom_tender else 1
    nonland_mana_bonus = (
        1
        if (
            not is_instant_or_sorcery
            and not is_land
            and "whenever you tap a nonland permanent for mana, add one mana" in no_reminder_oracle
        )
        else 0
    )
    tap_creature_for_mana = (not is_instant_or_sorcery) and bool(
        re.search(
            r"tap an untapped (?:legendary )?(?:creature|permanent) you control:\s*(?:add |untap target basic land)",
            no_reminder_oracle,
        )
    )
    if tap_creature_for_mana:
        produced |= _extract_produced_mana(oracle_low)
        if "untap target basic land" in no_reminder_oracle:
            produced.update(("W", "U", "B", "R", "G"))
    storm_mana_on_cast = (
        1
        if (
            not is_instant_or_sorcery
            and not is_land
            and bool(re.search(r"whenever you cast a spell,\s*add\s*\{[wubrgc]\}", no_reminder_oracle))
        )
        else 0
    )
    etb_untaps_lands = 0
    if not is_instant_or_sorcery and not is_land:
        etb_ul_m = re.search(
            r"\bwhen\b[^\n.]*\benters,\s*untap up to (one|two|three|four|five|\d+) lands?\b",
            no_reminder_oracle,
        )
        if etb_ul_m:
            etb_untaps_lands = _parse_word_or_int(etb_ul_m.group(1))
    untaps_power_lands = (not is_instant_or_sorcery and not is_land) and (
        "untap x target lands" in no_reminder_oracle
        or "return a land you control to its owner's hand: untap target land" in no_reminder_oracle
    )
    bonus_treasure_amount = (
        1
        if (
            not is_instant_or_sorcery
            and not is_land
            and "create one or more treasure tokens, instead create those tokens plus an additional treasure token"
            in no_reminder_oracle
        )
        else 0
    )
    is_land_aura = (
        "Enchant" in front_type
        and ("enchant forest" in oracle_low or "enchant land" in oracle_low)
        and "adds an additional" in oracle_low
    )

    # Mana rocks & artifact land ramp (e.g. Wayfarer's Bauble / Burnished Hart)
    rock_net_mana = 0
    rock_burst_mana = 0
    rock_mv = 99
    mox_pitch_type: Literal["none", "nonland", "land"] = "none"
    mox_metalcraft = False
    mox_requires_legendary = False
    off_turn_tax_m = re.search(
        r"each spell costs \{(\d+)\} more to cast except during its controller's turn",
        oracle_low,
    )
    off_turn_spell_tax = int(off_turn_tax_m.group(1)) if (not is_instant_or_sorcery and not is_land and off_turn_tax_m) else 0
    activated_wishclaw_tutor = (
        not is_instant_or_sorcery
        and not is_land
        and "an opponent gains control of this artifact" in oracle_low
        and "search your library for a card" in oracle_low
    )
    discards_random_on_cast = is_instant_or_sorcery and "discard a card at random" in oracle_low
    has_bargain_free_cast_4 = (
        is_instant_or_sorcery
        and "bargain" in oracle_low
        and "mana value is 4 or less" in oracle_low
    )
    _ctr_tr_m = re.search(r"its controller creates (\w+) treasure token", oracle_low)
    counter_grants_target_treasures = (
        {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3}.get(_ctr_tr_m.group(1), 0)
        if _ctr_tr_m
        else 0
    )
    counter_grants_target_bird = "its controller creates a 2/2 blue bird" in oracle_low
    counter_exiles_target = (
        "exile target spell" in oracle_low
        or "exile any number of target spells" in oracle_low
        or "if that spell is countered this way, exile it" in oracle_low
    )
    if "Artifact" in front_type and not is_creature:
        if "doesn't untap during your untap step" in oracle_low and "{t}: add" in oracle_low:
            add_m = re.search(r"\{t\}:\s*add([^\n.]*)", oracle_low)
            rhs = add_m.group(1) if add_m else ""
            pips_out = len(re.findall(r"\{[wubrgc]\}", rhs.split(" or ")[0].split(",")[0]))
            rock_burst_mana = max(1, pips_out)
            rock_mv = int(cmc)
        elif (
            "discard your hand" not in oracle_low
            and bool(re.search(r"sacrifice[^:\n]*:\s*add([^\n.]*)", oracle_low))
        ):
            sac_add_m = re.search(r"sacrifice[^:\n]*:\s*add([^\n.]*)", oracle_low)
            rhs = sac_add_m.group(1) if sac_add_m else ""
            pips_out = len(re.findall(r"\{[wubrgc]\}", rhs.split(" or ")[0].split(",")[0]))
            gross = max(1, pips_out) if ("one mana" in rhs or pips_out > 0) else 0
            if gross > int(cmc):
                rock_burst_mana = gross
                rock_mv = int(cmc)
        elif "{t}: add" in oracle_low:
            rock_mv = int(cmc)
            if cmc == 0 and "imprint" in oracle_low and "exile a nonartifact, nonland card from your hand" in oracle_low:
                mox_pitch_type = "nonland"
            elif cmc == 0 and "discard a land card" in oracle_low:
                mox_pitch_type = "land"
            elif cmc == 0 and ("three or more artifacts" in oracle_low or "metalcraft" in oracle_low):
                mox_metalcraft = True
            elif cmc == 0 and "among legendary creatures and planeswalkers you control" in oracle_low:
                mox_requires_legendary = True
            signet_m = re.search(r"\{(\d+)\}\s*,\s*\{t\}:\s*add([^\n.]*)", oracle_low)
            if signet_m:
                act_cost = int(signet_m.group(1))
                rhs = signet_m.group(2)
            else:
                add_m = re.search(r"\{t\}:\s*add([^\n.]*)", oracle_low)
                act_cost = 0
                rhs = add_m.group(1) if add_m else ""
            first_opt = rhs.split(" or ")[0].split(",")[0]
            pips_out = len(re.findall(r"\{[wubrgc]\}", first_opt))
            gross = max(1, pips_out)
            rock_net_mana = max(1, gross - act_cost)

    is_spirit_guide = (
        not is_land
        and "exile" in oracle_low
        and "from your hand: add {" in oracle_low
    )
    if is_spirit_guide:
        produced |= _extract_produced_mana(oracle_low)

    artifact_ramp_cost = 0
    artifact_ramp_count = 0
    if (
        "Artifact" in front_type
        and "sacrifice" in oracle_low
        and "search your library for" in oracle_low
        and "basic land" in oracle_low
        and "onto the battlefield" in oracle_low
    ):
        cost_m = re.search(r"\{(\d+)\}[^:\n]*sacrifice", oracle_low)
        artifact_ramp_cost = int(cost_m.group(1)) if cost_m else 2
        artifact_ramp_count = 2 if ("two basic" in oracle_low or "up to two" in oracle_low) else 1

    # Sorcery/instant land ramp
    land_ramp_count = 0
    land_ramp_untapped = False
    land_ramp_sac = False
    land_ramp_basic_only = False
    if (
        is_instant_or_sorcery
        and "search your library for" in no_reminder_oracle
        and "onto the battlefield" in no_reminder_oracle
        and (
            "land" in no_reminder_oracle
            or any(bt.lower() in no_reminder_oracle for bt in BASIC_LAND_TYPES)
        )
    ):
        land_ramp_sac = "sacrifice a land" in no_reminder_oracle
        land_ramp_basic_only = "basic land" in no_reminder_oracle
        land_ramp_untapped = "onto the battlefield tapped" not in no_reminder_oracle
        if "three" in no_reminder_oracle or "up to three basic" in no_reminder_oracle:
            land_ramp_count = 3
        elif "two" in no_reminder_oracle or "up to two" in no_reminder_oracle:
            land_ramp_count = 2
        else:
            land_ramp_count = 1

    has_delve = "delve" in keywords or bool(re.search(r"\bdelve\b", no_reminder_oracle))

    lc_m = re.search(
        r"\b(plains|island|swamp|mountain|forest|basic land)cycling\s*\{(\d+)\}",
        no_reminder_oracle,
    )
    landcycling_type = ("basic" if lc_m.group(1) == "basic land" else lc_m.group(1).capitalize()) if lc_m else ""
    landcycling_cost = int(lc_m.group(2)) if lc_m else 0

    dredge_m = re.search(r"\bdredge\s+(\d+)\b", no_reminder_oracle)
    is_dredge = int(dredge_m.group(1)) if dredge_m else 0
    grants_gy_permanent_retrace = (
        not is_land
        and not is_instant_or_sorcery
        and "nonland permanent cards in your graveyard have retrace" in no_reminder_oracle
    )
    has_free_discard_outlet = (
        not is_land
        and not is_instant_or_sorcery
        and bool(re.search(r"^discard a card\s*:", no_reminder_oracle, flags=re.MULTILINE))
    )
    is_looter_engine = (
        not is_land
        and not is_instant_or_sorcery
        and "connive" in no_reminder_oracle
        and ("whenever" in no_reminder_oracle or "at the beginning of" in no_reminder_oracle)
    )

    self_mill = 0
    etb_self_mill = 0
    recurring_self_mill = 0
    combat_self_mill = 0
    draw_burst = 0
    tucks_hand_to_top = 0
    wheel_mode: Literal["none", "discard", "shuffle"] = "none"
    wheel_shuffles_gy = False
    topdeck_swap_cost = 0
    draws_commander_cmc = False
    untaps_lands = 0
    draw_greatest_power = is_instant_or_sorcery and (
        "draw cards equal to the greatest power among" in no_reminder_oracle
    )
    draw_per_creature = is_instant_or_sorcery and (
        "draw a card for each creature you control" in no_reminder_oracle
    )
    if is_instant_or_sorcery:
        mill_m = re.search(r"\bmills?\s+(a|one|two|three|four|five|six|seven|\d+)\s+card", no_reminder_oracle)
        if mill_m:
            base_mill = _parse_word_or_int(mill_m.group(1))
            self_mill = max(self_mill, base_mill * (3 if "storm" in keywords else 1))
        surv_m = re.search(r"\bsurveil\s+(\d+)\b", no_reminder_oracle)
        if surv_m:
            self_mill = max(self_mill, int(surv_m.group(1)))
        rev_m = re.search(r"reveal the top (three|four|five|\d+) cards", no_reminder_oracle)
        if rev_m and ("graveyard" in no_reminder_oracle or "into your hand" in no_reminder_oracle):
            rev_n = _parse_word_or_int(rev_m.group(1))
            if "into your hand" in no_reminder_oracle and "into one pile" not in no_reminder_oracle:
                self_mill = max(self_mill, max(1, rev_n - 1))
                draw_burst = max(draw_burst, 1)
            elif "graveyard" in no_reminder_oracle:
                self_mill = max(self_mill, max(1, rev_n - 2))
        if "draw two cards, then discard two" in no_reminder_oracle:
            self_mill = max(self_mill, 2)

        if not draw_greatest_power and not draw_per_creature:
            draw_m = re.search(r"\bdraws?\s+(a|one|two|three|four|five|six|seven|\d+)\s+card", no_reminder_oracle)
            if draw_m:
                draw_burst = max(draw_burst, _parse_word_or_int(draw_m.group(1)))
            if draw_burst == 3 and "put two" in no_reminder_oracle and "on top of your library" in no_reminder_oracle:
                draw_burst = 1  # Brainstorm net cards drawn
                tucks_hand_to_top = 2
            elif (
                "put two of them into your hand" in no_reminder_oracle
                or "put one pile into your hand" in no_reminder_oracle
                or "into one pile and the rest into another" in no_reminder_oracle
            ):
                draw_burst = max(draw_burst, 2)
            elif "draws cards equal to the greatest" in no_reminder_oracle:
                draw_burst = max(draw_burst, 5)
            elif "each other player discards a card" in no_reminder_oracle and "draw a card for each card discarded" in no_reminder_oracle:
                draw_burst = max(draw_burst, 3)
            elif "draw x cards" in no_reminder_oracle and "mana value of a commander" in no_reminder_oracle:
                draws_commander_cmc = True
                draw_burst = max(draw_burst, 4)

        if "draw" in no_reminder_oracle:
            if (
                "discards their hand" in no_reminder_oracle
                or "discards all the cards in their hand" in no_reminder_oracle
                or "discard your hand" in no_reminder_oracle
            ):
                wheel_mode = "discard"
            elif (
                "shuffles their hand and graveyard into their library" in no_reminder_oracle
                or "shuffle your hand and graveyard into your library" in no_reminder_oracle
            ):
                wheel_mode = "shuffle"
                wheel_shuffles_gy = True
            elif (
                "shuffles their hand into their library" in no_reminder_oracle
                or "shuffle your hand into your library" in no_reminder_oracle
            ):
                wheel_mode = "shuffle"

        untap_m = re.search(r"\buntap\s+up\s+to\s+(one|two|three|four|five|\d+)\s+lands?\b", no_reminder_oracle)
        if untap_m:
            untaps_lands = _parse_word_or_int(untap_m.group(1))
        elif "untap target permanent, then" in no_reminder_oracle and "untap another target permanent" in no_reminder_oracle:
            untaps_lands = 2
    elif not is_land:
        swap_m = re.search(
            r"\{(\d+)\}\s*,\s*\{t\}:\s*exile any number of cards from your hand[^\n.]*\.\s*put that many cards from the top of your library into your hand",
            no_reminder_oracle,
        )
        if swap_m:
            topdeck_swap_cost = int(swap_m.group(1))
        for line in no_reminder_oracle.splitlines():
            sline = line.strip()
            if "mill" not in sline:
                continue
            mill_amt = 0
            rec_mill_m = re.search(r"\bmills?\s+(a|one|two|three|four|five|\d+)\s+card", sline)
            if rec_mill_m:
                mill_amt = _parse_word_or_int(rec_mill_m.group(1))
            elif "mill cards equal to" in sline:
                mill_amt = 2
            elif "mill that many" in sline:
                mill_amt = max(2, power)
            elif "mill three" in sline or "may mill three" in sline:
                mill_amt = 3
            if mill_amt > 0:
                if "enters" in sline and "attacks" in sline:
                    etb_self_mill = max(etb_self_mill, mill_amt)
                    combat_self_mill = max(combat_self_mill, mill_amt)
                elif "enters" in sline:
                    etb_self_mill = max(etb_self_mill, mill_amt)
                elif "attacks" in sline or "combat damage to a player" in sline:
                    combat_self_mill = max(combat_self_mill, mill_amt)
                elif "at the beginning of" in sline or "whenever" in sline:
                    recurring_self_mill = max(recurring_self_mill, mill_amt)

    cantrip = (
        is_instant_or_sorcery
        and cmc <= 2
        and draw_burst == 1
        and "counter target" not in no_reminder_oracle
        and "destroy target" not in no_reminder_oracle
    )

    combat_draw_per_opponent = (not is_instant_or_sorcery and not is_land) and (
        "number of opponents that were dealt combat damage this turn" in no_reminder_oracle
        and "draw x cards" in no_reminder_oracle
    )
    combat_draw_engine = (not is_instant_or_sorcery and not is_land) and (
        combat_draw_per_opponent
        or (
            ("combat damage to a player" in no_reminder_oracle or "combat damage to an opponent" in no_reminder_oracle)
            and (
                "draw a card" in no_reminder_oracle
                or "card from among them into your hand" in no_reminder_oracle
            )
        )
        or (
            "enters or attacks" in no_reminder_oracle
            and "draw a card" in no_reminder_oracle
        )
    )
    growing_tap_draw = (not is_instant_or_sorcery and not is_land) and bool(
        re.search(
            r"\{t\}:\s*put a [a-z]+ counter on [^\n.]*draw a card for each [a-z]+ counter",
            no_reminder_oracle,
        )
    )
    etb_turn_protection = (not is_instant_or_sorcery and not is_land) and (
        "protection from everything until your next turn" in no_reminder_oracle
    )
    pay_life_end_step_draw = (not is_instant_or_sorcery and not is_land) and (
        (
            "pay 1 life: exile the top card" in no_reminder_oracle
            and "into your hand at the beginning of your next end step" in no_reminder_oracle
        )
        or (
            "at the beginning of your end step, you may pay any amount of life" in no_reminder_oracle
            and "draw that many cards" in no_reminder_oracle
        )
    )
    has_lifelink = (not is_land and not is_instant_or_sorcery) and (
        "lifelink" in keywords or "lifelink" in no_reminder_oracle
    )
    snc_m = (
        re.search(r"whenever you cast a noncreature spell,\s*surveil\s+(\d+)", no_reminder_oracle)
        if (not is_instant_or_sorcery and not is_land)
        else None
    )
    surveil_on_noncreature_cast = int(snc_m.group(1)) if snc_m else 0
    grants_turn_gy_play = (
        is_instant_or_sorcery
        and "until end of turn, you may play lands and cast spells from your graveyard" in no_reminder_oracle
    )
    casts_from_opp_gy = (
        is_instant_or_sorcery
        and "exile all opponents' graveyards" in no_reminder_oracle
        and "cast spells from among those cards" in no_reminder_oracle
    )
    combat_casts_gy_artifact = (
        is_creature
        and "deals combat damage to a player" in no_reminder_oracle
        and "target artifact card in your graveyard" in no_reminder_oracle
        and "cast that card" in no_reminder_oracle
    )
    flash_draw_engine = (not is_instant_or_sorcery and not is_land) and (
        ("during an opponent's turn" in no_reminder_oracle or "during each opponent's turn" in no_reminder_oracle)
        and ("draw a card" in no_reminder_oracle or "into your hand" in no_reminder_oracle)
    )
    is_topdeck_engine = (
        not is_instant_or_sorcery
        and not is_land
        and "play lands and cast spells from the top of your library" in no_reminder_oracle
    )
    end_step_draw = 0
    if not is_instant_or_sorcery and not is_land:
        end_draw_m = re.search(
            r"at the beginning of your end step,\s*draw (a|one|two|three|four|five|six|seven|\d+) cards?",
            no_reminder_oracle,
        )
        if end_draw_m:
            end_step_draw = _parse_word_or_int(end_draw_m.group(1))

    def _has_triggered_line_draw(text: str) -> bool:
        merged = re.sub(r"\n\s*•", " •", text)
        for dline in merged.splitlines():
            ds = dline.strip()
            if ("whenever" not in ds and "at the beginning of" not in ds) or "enters or attacks" in ds:
                continue
            if "if you would draw a card" in ds:
                continue
            if "attacks," in ds and "land card from among them into your hand" in ds:
                continue
            if any(
                phrase in ds
                for phrase in (
                    "draw a card",
                    "draws a card",
                    "draw cards",
                    "into your hand",
                    "buy information",
                    "draw two additional",
                )
            ):
                return True
        return False

    tap_draw_if_token_created = (not is_instant_or_sorcery and not is_land) and (
        "{t}: draw a card. activate only if you created a token this turn" in no_reminder_oracle
    )
    token_enter_once_per_turn_draw = (not is_instant_or_sorcery and not is_land) and (
        "at the beginning of each end step, if you created a token this turn, draw a card" in no_reminder_oracle
        or "whenever one or more tokens you control enter, draw a card" in no_reminder_oracle
    )
    draw_engine = (not is_instant_or_sorcery and not is_land) and (
        combat_draw_engine
        or growing_tap_draw
        or pay_life_end_step_draw
        or flash_draw_engine
        or is_topdeck_engine
        or is_looter_engine
        or tap_draw_if_token_created
        or token_enter_once_per_turn_draw
        or end_step_draw > 0
        or _has_triggered_line_draw(no_reminder_oracle)
    )

    activated_sink_cost = 0
    sink_returns_gy_nonland = False
    sink_draws_or_ramps = False
    activated_look_top_creature_cost = 0
    activated_look_top_count = 0
    repeatable_bf_tutor_cost = 0
    repeatable_bf_tutor_legendary = False
    if not is_land and not is_instant_or_sorcery:
        for ab_match in re.finditer(r"^((?:\{[^}tT]+\})+)\s*:\s*([^\n]+)", front_oracle, flags=re.MULTILINE):
            cost_str, eff_str = ab_match.group(1), ab_match.group(2).lower()
            g_sink, c_sink, _, _ = parse_mana_cost(cost_str)
            tot_ab = g_sink + c_sink
            if tot_ab <= 0:
                continue
            look_m = re.search(
                r"look at the top (three|four|five|six|seven|\d+) cards of your library[^\n]*creature card from among them onto the battlefield",
                eff_str,
            )
            if look_m:
                activated_look_top_creature_cost = tot_ab
                activated_look_top_count = _parse_word_or_int(look_m.group(1))
                continue
            if "search your library" in eff_str and "onto the battlefield" in eff_str:
                repeatable_bf_tutor_cost = tot_ab
                repeatable_bf_tutor_legendary = "legendary" in eff_str
                continue
            if any(kw in eff_str for kw in ("draw", "mill", "into your hand", "create")):
                activated_sink_cost = tot_ab
                sink_returns_gy_nonland = (
                    "mill" in eff_str
                    and "from your graveyard to your hand" in eff_str
                )
                sink_draws_or_ramps = (
                    not sink_returns_gy_nonland
                    and ("draw" in eff_str or "onto the battlefield" in eff_str)
                )
                break

    is_changeling = "changeling" in keywords or "this card is every creature type" in no_reminder_oracle
    tap_subtype_treasure = ""
    sac_treasures_bf_tutor_cost = 0
    untaps_artifact_with_two_artifacts = False
    if not is_land and not is_instant_or_sorcery:
        tap_sub_m = re.search(
            r"whenever a ([a-z]+) you control becomes tapped, create a treasure token",
            no_reminder_oracle,
        )
        if tap_sub_m:
            tap_subtype_treasure = _singularize_subtype(tap_sub_m.group(1))
        sac_tr_m = re.search(
            r"sacrifice (three|four|five|six|\d+) treasures:\s*search your library for [^\n.]+onto the battlefield",
            no_reminder_oracle,
        )
        if sac_tr_m:
            sac_treasures_bf_tutor_cost = _parse_word_or_int(sac_tr_m.group(1))
        untaps_artifact_with_two_artifacts = (
            "tap two untapped artifacts you control: untap target artifact" in no_reminder_oracle
        )

    token_oracle = (
        re.split(r"\n(?:\{[^}]+\})+:\s*level\s*2", oracle_low, maxsplit=1)[0]
        if "Class" in front_type
        else oracle_low
    )
    spawns_tokens_on_opp_cast = (
        "whenever you cast" in token_oracle
        and "opponent's turn" in token_oracle
        and "create" in token_oracle
        and "token" in token_oracle
    )
    spawns_tokens_on_spell = (
        "whenever you cast" in token_oracle
        and "opponent's turn" not in token_oracle
        and "create" in token_oracle
        and "token" in token_oracle
    )
    grants_opp_token = any(
        p in token_oracle
        for p in (
            "its controller creates",
            "that creature's controller creates",
            "target opponent creates",
            "each opponent creates",
            "an opponent creates",
            "defending player creates",
        )
    )
    spawned_token_is_artifact = "artifact creature token" in token_oracle and not grants_opp_token
    spawned_token_power = 1
    if "creature token" in token_oracle and not grants_opp_token:
        for p_m in re.finditer(
            r"\bcreates?\s+(?:a|an|one|two|three|four|five|six|seven|x|\d+)\s+(?:tapped\s+)?(\d+)/(\d+)\b",
            no_reminder_oracle,
        ):
            spawned_token_power = max(spawned_token_power, int(p_m.group(1)))

    activated_populate_cost = 0
    activated_populate_taps = False
    activated_x_life_token_cost = 0
    combat_populate = 0
    populates_on_noncreature_cast = False
    lifegain_on_creature_etb = False
    end_step_lifegain_token_power = 0
    end_step_lifegain_token_each = False
    end_step_copy_created_if_ascend = False
    if not is_instant_or_sorcery and not is_land:
        pop_ab_m = re.search(
            r"^((?:\{[^}tT]+\})+)(?:,\s*(\{[tT]\}))?[^:\n]*:\s*[^\n.]*\bpopulate\b",
            no_reminder_oracle,
            flags=re.MULTILINE,
        )
        if pop_ab_m:
            g_pop, c_pop, _, _ = parse_mana_cost(pop_ab_m.group(1))
            activated_populate_cost = max(1, g_pop + c_pop)
            activated_populate_taps = bool(pop_ab_m.group(2))
        if "pay any amount of life" in no_reminder_oracle:
            xlife_m = re.search(
                r"^((?:\{[^}tT]+\})+),\s*\{[tT]\}\s*:\s*create an x/x\b",
                no_reminder_oracle,
                flags=re.MULTILINE,
            )
            if xlife_m:
                g_xl, c_xl, _, _ = parse_mana_cost(xlife_m.group(1))
                activated_x_life_token_cost = max(1, g_xl + c_xl)
        if (
            ("at the beginning of combat on your turn" in no_reminder_oracle and "populate" in no_reminder_oracle)
            or (
                "whenever" in no_reminder_oracle
                and "attacks" in no_reminder_oracle
                and "create a token that's a copy of" in no_reminder_oracle
                and "token you control" in no_reminder_oracle
            )
        ):
            combat_populate = 1
        populates_on_noncreature_cast = "whenever you cast a noncreature spell, populate" in no_reminder_oracle
        lifegain_on_creature_etb = bool(
            re.search(
                r"whenever (?:a|another) creature (?:you control enters|enters the battlefield under your control), you gain life",
                no_reminder_oracle,
            )
        )
        lg_tok_m = re.search(
            r"at the beginning of (each|your) end step, if you gained (?:\d+ or more )?life this turn, create (?:a|an) (\d+)/(\d+)",
            no_reminder_oracle,
        )
        if lg_tok_m:
            end_step_lifegain_token_each = lg_tok_m.group(1) == "each"
            end_step_lifegain_token_power = int(lg_tok_m.group(2))
            spawned_token_power = max(spawned_token_power, end_step_lifegain_token_power)
        end_step_copy_created_if_ascend = (
            "at the beginning of your end step, if you gained life this turn, create a 1/1" in no_reminder_oracle
            and "create a token that's a copy" in no_reminder_oracle
        )

    spell_populates = 0
    has_x_populate = False
    doubles_tokens_on_cast = False
    if is_instant_or_sorcery:
        if re.search(r"\bpopulate\b", no_reminder_oracle):
            has_x_populate = "populate x times" in no_reminder_oracle
            spell_populates = 1
        doubles_tokens_on_cast = "for each token you control, create a token that's a copy" in no_reminder_oracle
    creates_tokens_on_cast = 0
    has_x_tokens = False
    if "creature token" in token_oracle and "create" in token_oracle and not grants_opp_token and spell_populates == 0:
        if has_x and re.search(r"\bcreates?\s+(?:twice\s+)?x\b", token_oracle):
            has_x_tokens = True
            creates_tokens_on_cast = 3
        else:
            is_immediate_token_card = is_instant_or_sorcery or (
                not is_land
                and not is_planeswalker
                and (
                    (
                        not spawns_tokens_on_spell
                        and not spawns_tokens_on_opp_cast
                        and re.search(r"\bwhen\s+[^\n.]+\s+enters\b", token_oracle) is not None
                    )
                    or "when this class enters, create" in token_oracle
                )
            )
            if is_immediate_token_card:
                if (
                    "for each of those cards" in token_oracle
                    or "for each card put into your graveyard this way" in token_oracle
                ):
                    creates_tokens_on_cast = 2
                else:
                    cnt_sum = 0
                    for tok_m in re.finditer(
                        r"\b(?:creates?|and)\s+(a|an|one|two|three|four|five|six|seven|\d+)\s+[^\n.;]*?\bcreature tokens?",
                        token_oracle,
                    ):
                        cnt_sum += _parse_word_or_int(tok_m.group(1))
                    creates_tokens_on_cast = cnt_sum or 1
    mobilize_tokens = 0
    if not is_instant_or_sorcery and not is_land:
        mob_m = re.search(r"\bmobilize\s+(\d+)\b", oracle_low)
        if mob_m:
            mobilize_tokens = int(mob_m.group(1))

    prevents_token_sacrifice = (not is_instant_or_sorcery and not is_land) and bool(
        re.search(r"tokens you control have [\"']this token can't be sacrificed", oracle_low)
    )

    scales_tokens_per_attacking_subtype = ""
    if not is_instant_or_sorcery and not is_land and not grants_opp_token:
        scale_m = re.search(
            r"whenever (?:a|another)(?: nontoken)? ([a-z]+) (?:you control )?attacks,.*create a .* creature token",
            no_reminder_oracle,
        )
        if scale_m:
            raw_sub = scale_m.group(1).strip().lower()
            scales_tokens_per_attacking_subtype = "any" if raw_sub == "creature" else raw_sub

    combat_tokens = 0
    if not is_instant_or_sorcery and not is_land and not grants_opp_token:
        if (
            "deals combat damage to a player" in no_reminder_oracle
            and "create" in no_reminder_oracle
            and "creature token" in no_reminder_oracle
        ):
            combat_tokens = 1
        elif scales_tokens_per_attacking_subtype == "":
            atk_tok_m = re.search(
                r"whenever\s+[^\n.]*?\battacks?\b[^\n.]*?,\s*[^\n.]*?\bcreate\b[^\n.]*?\bcreature tokens?",
                no_reminder_oracle,
            )
            if atk_tok_m:
                clause = atk_tok_m.group(0)
                if "for each opponent" in clause:
                    combat_tokens = 3
                else:
                    cnt_m = re.search(
                        r"\bcreate\s+(a|an|one|two|three|four|five|six|seven|\d+)\b",
                        clause,
                    )
                    combat_tokens = _parse_word_or_int(cnt_m.group(1)) if cnt_m else 1
                    combat_tokens = max(1, combat_tokens)

    grants_creatures_tap_mana = (not is_instant_or_sorcery and not is_land) and bool(
        re.search(r'creatures you control have ["\']\{t\}: add ', oracle_low)
    )
    if grants_creatures_tap_mana:
        produced |= _extract_produced_mana(oracle_low)

    attack_charge_mana_per_attacker = (not is_instant_or_sorcery and not is_land) and (
        "whenever a creature you control attacks, put a charge counter" in oracle_low
        and "remove a charge counter" in oracle_low
        and "add one mana" in oracle_low
    )
    if attack_charge_mana_per_attacker:
        produced |= _extract_produced_mana(oracle_low)

    upkeep_tokens = (
        1
        if (
            (
                "at the beginning of your upkeep" in oracle_low
                or "at the beginning of your precombat main phase" in oracle_low
                or "at the beginning of your first main phase" in oracle_low
            )
            and ("create a " in oracle_low or "hire a mercenary" in oracle_low)
            and "token" in oracle_low
        )
        else 0
    )
    each_upkeep_tokens = (
        1
        if (
            not is_instant_or_sorcery
            and not is_land
            and "at the beginning of each upkeep" in no_reminder_oracle
            and "create a " in no_reminder_oracle
            and "creature token" in no_reminder_oracle
            and not grants_opp_token
        )
        else 0
    )
    lord_power_bonus = 0
    if not is_instant_or_sorcery and not is_land:
        for line in no_reminder_oracle.splitlines():
            sline = line.strip()
            if (
                sline.startswith(("when ", "whenever ", "at the beginning "))
                or "until end of turn" in sline
                or "equipped creature" in sline
                or "enchanted creature" in sline
            ):
                continue
            lord_m = re.search(
                r"(?:other\s+)?(?:[a-z]+\s+){0,2}creatures(?:\s+you\s+control)?(?:\s+with\s+flying|\s+of\s+the\s+chosen\s+(?:type|color))?(?:\s+you\s+control)?\s+get\s+\+(\d+)/\+\d+",
                sline,
            )
            if lord_m:
                lord_power_bonus = max(lord_power_bonus, int(lord_m.group(1)))

    opp_board_debuff = 0
    if not is_instant_or_sorcery and not is_land:
        deb_m = re.search(r"creatures your opponents control get -(\d+)/-\d+", oracle_low)
        if deb_m:
            opp_board_debuff = int(deb_m.group(1))
    is_anthem_finisher = (not is_land and "counter target" not in oracle_low) and any(
        p in oracle_low
        for p in (
            "shares at least one creature type",
            "for each other creature",
            "fellowship counter",
            "+1/+1 for each creature",
            "flying and indestructible",
            "create x 1/1",
            "become 4/4",
            "loses the game",
            "you win the game",
        )
    )
    drain_on_event = (
        2
        if ("whenever" in oracle_low and "loses 2 life" in oracle_low)
        else (1 if ("whenever" in oracle_low and "each opponent loses 1 life" in oracle_low) else 0)
    )

    tasigur_cost_reducer = (
        2 if "activated abilities of creatures you control cost {2} less" in oracle_low else 0
    )
    untap_multiplier = (
        4
        if "untap all permanents you control during each other player's untap step" in oracle_low
        else 1
    )
    creature_untap_multiplier = (
        4
        if (
            not is_instant_or_sorcery
            and not is_land
            and "untap all creatures you control during each other player's untap step" in no_reminder_oracle
        )
        else 1
    )
    equipped_each_combat_untap = (not is_instant_or_sorcery and not is_land) and (
        "at the beginning of each combat, untap equipped creature" in no_reminder_oracle
    )
    grants_activated_ability_haste = (not is_instant_or_sorcery and not is_land) and (
        "activate abilities of creatures you control as though those creatures had haste" in no_reminder_oracle
    )
    tap_untap_creature_cost = -1
    if not is_instant_or_sorcery and not is_land:
        untap_ab_m = re.search(
            r"^(?:(\{[^}tT]+\}),\s*)?\{[tT]\}\s*:\s*untap target (?:legendary\s+)?creature\b",
            no_reminder_oracle,
            flags=re.MULTILINE,
        )
        if untap_ab_m:
            if untap_ab_m.group(1):
                g_u, c_u, _, _ = parse_mana_cost(untap_ab_m.group(1))
                tap_untap_creature_cost = g_u + c_u
            else:
                tap_untap_creature_cost = 0

    pod_tutor_delta = 0
    pod_exact_mv = False
    is_repeatable_pod = False
    if "sacrifice a creature" in no_reminder_oracle and "search your library for a creature card with mana value" in no_reminder_oracle:
        if "equal to" in no_reminder_oracle:
            pod_tutor_delta = 2 if "2 plus" in no_reminder_oracle else 1
            pod_exact_mv = True
            is_repeatable_pod = "{t}" in no_reminder_oracle and not is_instant_or_sorcery
        elif "x or less, where x is" in no_reminder_oracle:
            pod_tutor_delta = 2 if "2 plus" in no_reminder_oracle else 1
            pod_exact_mv = False

    is_reanimate = (
        (is_instant_or_sorcery or "Aura" in front_type)
        and (
            "from a graveyard to the battlefield" in no_reminder_oracle
            or "from a graveyard onto the battlefield" in no_reminder_oracle
            or "from your graveyard to the battlefield" in no_reminder_oracle
            or "from your graveyard onto the battlefield" in no_reminder_oracle
            or (
                "enchant creature card in a graveyard" in no_reminder_oracle
                and ("to the battlefield" in no_reminder_oracle or "onto the battlefield" in no_reminder_oracle)
            )
        )
    ) or (
        "from your graveyard onto the battlefield" in no_reminder_oracle and cmc <= 3
    )
    reanimate_lose_mv_life = is_reanimate and (
        "lose life equal to" in no_reminder_oracle and "mana value" in no_reminder_oracle
    )
    reanimate_nonlegendary_only = is_reanimate and "nonlegendary creature" in no_reminder_oracle
    reanimate_allows_noncreature = is_reanimate and (
        "target permanent card" in no_reminder_oracle
        or "nonland permanent card" in no_reminder_oracle
    )
    reanimate_copies_from_gy = is_reanimate and (
        "if this spell was cast from a graveyard, you may copy this spell" in no_reminder_oracle
    )
    reanimate_max_cmc = 99
    if is_reanimate:
        rmv_m = re.search(r"mana value (\d+) or less", no_reminder_oracle)
        if rmv_m:
            reanimate_max_cmc = int(rmv_m.group(1))
    is_recursion = (
        is_reanimate
        or ("return target card" in no_reminder_oracle and "from your graveyard to your hand" in no_reminder_oracle)
        or "you may play lands and cast permanent spells from your graveyard" in no_reminder_oracle
        or "returns the artifact card to the battlefield" in no_reminder_oracle
        or ("at the beginning of your upkeep, put target creature card from a graveyard onto the battlefield" in no_reminder_oracle)
    )

    clone_scope: Literal[
        "none",
        "any_nonland",
        "land",
        "creature",
        "artifact",
        "enchantment",
        "artifact_enchantment",
        "artifact_creature",
    ] = "none"
    if not is_land and not is_instant_or_sorcery:
        copy_m = re.search(
            r"(?:enters? as a copy of|becomes a copy of) ([^\n.]+)",
            no_reminder_oracle,
        )
        if copy_m:
            c_rhs = copy_m.group(1)
            c_target = c_rhs.split("except", 1)[0]
            if "nonland permanent" in c_target or ("artifact" in c_target and "creature" in c_target and "enchantment" in c_target):
                clone_scope = "any_nonland"
            elif "land" in c_target and "nonland" not in c_target:
                clone_scope = "land"
            elif "artifact" in c_target and "enchantment" in c_target:
                clone_scope = "artifact_enchantment"
            elif "artifact" in c_target and "creature" in c_target:
                clone_scope = "artifact_creature"
            elif "enchantment" in c_target:
                clone_scope = "enchantment"
            elif "artifact" in c_target:
                clone_scope = "artifact"
            elif "creature" in c_target:
                clone_scope = "creature"
        elif "enchant enchantment" in no_reminder_oracle and "you control enchanted enchantment" in no_reminder_oracle:
            clone_scope = "enchantment"

    creates_temp_copy_token = is_instant_or_sorcery and bool(
        re.search(
            r"create a token that's a copy of (?:another )?target (?:artifact or )?creature",
            no_reminder_oracle,
        )
    )
    flicker_on_noncreature_cast = (
        not is_instant_or_sorcery
        and not is_land
        and "whenever you cast a noncreature spell, exile up to one target nonland permanent you control, then return that card to the battlefield"
        in no_reminder_oracle
    )
    exiles_gy_for_abilities = (
        not is_instant_or_sorcery
        and not is_land
        and "exile" in no_reminder_oracle
        and "from a graveyard" in no_reminder_oracle
        and "activated abilities of all creature cards exiled" in no_reminder_oracle
    )
    copies_creature_abilities = (
        not is_instant_or_sorcery
        and not is_land
        and "has all activated abilities of creatures you control" in no_reminder_oracle
    )
    sac_for_silence = (
        not is_instant_or_sorcery
        and not is_land
        and bool(
            re.search(
                r"sacrifice [^\n:]+:\s*your opponents can't cast (?:noncreature )?spells this turn",
                no_reminder_oracle,
            )
        )
    )

    is_boss_creature = (
        is_creature
        and not is_commander
        and (
            cmc >= 7
            or (
                cmc >= 6
                and (
                    "can't be countered" in oracle_low
                    or "each upkeep" in oracle_low
                    or "whenever an opponent" in oracle_low
                    or "deals 1 damage to any target" in oracle_low
                )
            )
        )
    )
    is_boss_planeswalker = is_planeswalker and not is_commander and cmc >= 6

    pw_plus_loyalty = 0
    pw_plus_draw = 0
    pw_tucks_from_hand = False
    pw_plus_tokens = 0
    pw_polymorph_cost = 0
    is_polymorph_spell = False
    is_single_target_polymorph = False
    activated_polymorph_cost = 0
    polymorph_hits_count = 1
    polymorph_allows_artifact = False
    polymorph_allows_planeswalker = False

    if is_planeswalker:
        norm_pw = oracle_low.replace("\u2212", "-")
        for pw_m in re.finditer(r"^([+\-]?\d+):\s*([^\n]+)", norm_pw, flags=re.MULTILINE):
            delta = int(pw_m.group(1))
            eff = pw_m.group(2)
            if delta >= 0:
                d_cnt = 0
                dm = re.search(r"\bdraws?\s+(a|one|two|three|\d+)\s+card", eff)
                if dm:
                    d_cnt = _parse_word_or_int(dm.group(1))
                if d_cnt > pw_plus_draw:
                    pw_plus_draw = d_cnt
                    pw_plus_loyalty = delta
                    if "put a card from your hand on the bottom of your library" in eff:
                        pw_tucks_from_hand = True
                if "create" in eff and "creature token" in eff and "opponent" not in eff:
                    tok_cnt = 2 if "two " in eff else 1
                    if tok_cnt > pw_plus_tokens:
                        pw_plus_tokens = tok_cnt
                        if pw_plus_draw == 0:
                            pw_plus_loyalty = delta
            else:
                if (
                    "exile" in eff
                    and "reveal cards from the top of your library until" in eff
                    and "onto the battlefield" in eff
                    and ("creature" in eff or "planeswalker" in eff)
                ):
                    pw_polymorph_cost = abs(delta)
                    if "planeswalker" in eff:
                        polymorph_allows_planeswalker = True
        if pw_plus_draw > 0:
            draw_engine = True

    if (
        not is_land
        and not is_planeswalker
        and re.search(
            r"reveals? cards from the top of (?:your|their) library until (?:you|they) reveal",
            oracle_low,
        )
        and "onto the battlefield" in oracle_low
        and ("creature" in oracle_low or "planeswalker" in oracle_low or "shares a card type" in oracle_low)
    ):
        is_polymorph_spell = True
        polymorph_allows_artifact = "artifact or creature" in oracle_low
        polymorph_allows_planeswalker = "planeswalker" in oracle_low
        if not is_instant_or_sorcery:
            act_poly_m = re.search(
                r"^((?:\{[^}tT]+\})+)\s*,\s*\{t\}\s*:",
                front_oracle,
                flags=re.MULTILINE | re.IGNORECASE,
            )
            if act_poly_m:
                g_p, c_p, _, _ = parse_mana_cost(act_poly_m.group(1))
                activated_polymorph_cost = g_p + c_p
        if "two target" in oracle_low:
            polymorph_hits_count = 2
        elif "that many creature cards" in oracle_low:
            polymorph_hits_count = 3
        is_single_target_polymorph = (
            activated_polymorph_cost == 0
            and polymorph_hits_count == 1
            and not has_x
            and ("target creature" in oracle_low or "target permanent" in oracle_low)
        )
    is_devotion_drain = False
    devotion_drain_color = ""
    m_dev = re.search(
        r"each opponent loses x life, where x is your devotion to (white|blue|black|red|green)",
        oracle_low,
    )
    if m_dev:
        is_devotion_drain = True
        devotion_drain_color = _WORD_TO_COLOR[m_dev.group(1)]

    transform_power = 0
    transforms_on_board = False
    has_backface_wincon = False
    if (
        back is not None
        and not is_mdfc_land
        and not adv_instant
        and (card.get("layout") in ("transform", "modal_dfc", "meld") or "transform" in oracle_low)
    ):
        raw_bpow = str(back.get("power") or "0").strip()
        transform_power = int(raw_bpow) if raw_bpow.isdigit() else 0
        transforms_on_board = "transform" in oracle_low
        has_backface_wincon = (
            "you win the game" in back_oracle_low or "loses the game" in back_oracle_low
        )

    is_wincon = (
        is_boss_creature
        or is_boss_planeswalker
        or is_anthem_finisher
        or is_devotion_drain
        or has_x_tokens
        or (is_topdeck_engine and "loses 10 life" in oracle_low)
        or "deals 50 damage to any target" in oracle_low
        or ("each opponent sacrifices three creatures" in no_reminder_oracle and cmc >= 7)
        or (not is_commander and (has_backface_wincon or transform_power >= 7))
        or (
            has_x
            and (
                "loses x life" in oracle_low
                or "top x cards" in oracle_low
                or "repeat the following process x times" in oracle_low
                or "twice x life" in oracle_low
                or "x damage to each" in oracle_low
                or "five times x damage" in oracle_low
            )
        )
    )

    combined_spell_oracle = oracle_low + (f"\n{back_oracle_low}" if adv_instant else "")
    inter_oracle = re.sub(r"exile target [a-z\s]+ you control", "", combined_spell_oracle)
    inter_oracle = re.sub(
        r"return target [^\n.]+? from (?:a|your) graveyard (?:to|onto) (?:your hand|the battlefield)",
        "",
        inter_oracle,
    )
    is_redirect_or_veil = (not is_land) and (
        "change the target of target spell" in inter_oracle
        or "you may choose new targets for target" in inter_oracle
        or ("spells you control can't be countered" in inter_oracle and has_flash_or_instant)
    )
    is_mindbreak_or_blast = (not is_land) and (
        "exile any number of target spells" in inter_oracle
        or "counter target blue spell" in inter_oracle
        or "counter target red spell" in inter_oracle
    )
    is_exchange_drake = is_creature and (
        "exchange control of this creature and" in inter_oracle
        and "creature an opponent controls" in inter_oracle
    )
    is_damage_wipe = (not is_land) and (
        "deals 13 damage to each creature" in inter_oracle
        or "deals 1 damage to each creature without flying" in inter_oracle
    )
    is_interaction = (
        not is_land and not is_wincon and not is_polymorph_spell and not is_reanimate
    ) and (
        is_redirect_or_veil
        or is_mindbreak_or_blast
        or is_exchange_drake
        or is_damage_wipe
        or any(
            kw in inter_oracle
            for kw in (
                "counter target",
                "counter it unless its controller pays",
                "destroy target",
                "destroy all",
                "destroy each",
                "exile target",
                "return target",
                "all creatures get -",
                "target creature gets -",
                "target player sacrifices a creature",
                "each opponent sacrifices a creature",
                "return all nonland permanents",
                "each attacking creature",
            )
        )
    )

    interaction_kind: Literal[
        "none",
        "any_counter",
        "noncreature_counter",
        "redirect_or_veil",
        "spot_removal",
        "board_wipe",
    ] = "none"
    if is_interaction:
        if is_redirect_or_veil:
            interaction_kind = "redirect_or_veil"
        elif (
            "counter target noncreature" in inter_oracle
            or "counter target instant" in inter_oracle
            or "counter target sorcery" in inter_oracle
            or "counter target spell with mana value 1" in inter_oracle
            or "counter target blue spell" in inter_oracle
            or "counter target red spell" in inter_oracle
            or ("counter target" in inter_oracle and "unless its controller pays {1}" in inter_oracle)
        ):
            interaction_kind = "noncreature_counter"
        elif (
            "counter target" in inter_oracle
            or "counter it unless its controller pays" in inter_oracle
            or "exile any number of target spells" in inter_oracle
        ):
            if "counter target creature spell" in inter_oracle and "counter target spell" not in inter_oracle:
                interaction_kind = "spot_removal"
            else:
                interaction_kind = "any_counter"
        elif is_damage_wipe or any(
            w in inter_oracle
            for w in ("destroy all", "destroy each", "all creatures get -", "return all nonland permanents", "each attacking creature")
        ):
            interaction_kind = "board_wipe"
        else:
            interaction_kind = "spot_removal"

    buyback_cost = 0
    buyback_colored_pips = 0
    if is_instant_or_sorcery:
        bb_m = re.search(r"\bbuyback\s+((?:\{[^}]+\})+)", no_reminder_oracle)
        if bb_m:
            g_bb, c_bb, _, _ = parse_mana_cost(bb_m.group(1))
            buyback_cost = g_bb + c_bb
            buyback_colored_pips = c_bb

    x_counter_min_x = 0
    if has_x and interaction_kind in ("any_counter", "noncreature_counter"):
        if "counter target spell with mana value x" in inter_oracle:
            x_counter_min_x = 3
        elif "unless its controller pays {x}" in inter_oracle:
            x_counter_min_x = 2
        else:
            x_counter_min_x = 3

    grants_creature_shroud_hexproof = (not is_land and not is_instant_or_sorcery) and (
        (
            "equipped creature" in oracle_low
            and any(k in oracle_low for k in ("shroud", "hexproof", "indestructible", "protection from"))
        )
        or "change a target of target spell or ability to this creature" in no_reminder_oracle
    )
    uncounterable_legendary_only = (
        not is_land
        and not is_instant_or_sorcery
        and "legendary spell, and that spell can't be countered" in no_reminder_oracle
    )
    makes_uncounterable = (
        "the next spell you cast this turn can't be countered" in oracle_low
        or ("creature spell" in oracle_low and "can't be countered" in oracle_low)
    )
    uncounterable_creatures_only = makes_uncounterable and (
        "the next spell you cast this turn can't be countered" not in oracle_low
    )
    has_pw_combat_tax = is_planeswalker and (
        "creatures they control can't attack" in oracle_low
        and ("may pay" in oracle_low or "unless" in oracle_low)
    )

    grants_protection_or_silence = (not is_land) and (
        is_redirect_or_veil
        or bool(
            re.search(
                r"your opponents can't cast spells(?:\.| or | during your turn| this turn)",
                oracle_low,
            )
        )
        or "target player can't cast spells this turn" in oracle_low
        or "opponents can't cast spells during your turn" in oracle_low
        or "spells you control have split second" in no_reminder_oracle
        or "each spell costs {3} more to cast except during its controller's turn" in oracle_low
        or grants_creature_shroud_hexproof
        or (
            has_flash_or_instant
            and any(
                k in oracle_low
                for k in (
                    "gains hexproof",
                    "gain hexproof",
                    "gains indestructible",
                    "gain indestructible",
                    "phases out",
                    "when this creature dies, return it to the battlefield",
                    "when that creature dies this turn, return",
                )
            )
        )
    )

    is_stax_piece = (not is_instant_or_sorcery and not is_land) and any(
        p in oracle_low
        for p in (
            "you control that player while they're searching",
            "you control your opponents while they're searching",
            "your opponents can't cast spells from anywhere other than their hands",
            "each player can't cast more than one",
            "activated abilities of artifacts can't be activated",
            "creature cards in graveyards and libraries can't enter",
            "noncreature spells cost {1} more to cast",
            "noncreature spells cost {2} more to cast",
            "spells your opponents cast cost {2} more to cast",
            "if no mana was spent to cast it, counter that spell",
            "whenever an opponent draws a card except the first one",
            "each opponent can't draw more than one card each turn",
            "if a card or token would be put into an opponent's graveyard from anywhere, exile it instead",
        )
    )

    hand_lock_stax = False
    auto_counter_per_turn = (not is_instant_or_sorcery and not is_land) and (
        "whenever an opponent casts" in oracle_low
        and "counter that spell" in oracle_low
    )
    copies_own_spells = (not is_instant_or_sorcery and not is_land) and (
        "whenever you cast" in oracle_low
        and ("copy that spell" in oracle_low or "copy it" in oracle_low)
    )
    blocks_even_mv_spells = (not is_instant_or_sorcery and not is_land) and (
        "can't cast spells with even mana values" in oracle_low
    )
    has_chosen_type_protection = (not is_instant_or_sorcery and not is_land) and (
        "protection from the chosen card type" in oracle_low
    )
    opp_cast_restriction_stax = blocks_even_mv_spells
    ward_cost = 0
    ward_mana_m = re.search(r"\bward\s*((?:\{[^}]+\})+)", oracle_low)
    if ward_mana_m:
        g_w, c_w, _, _ = parse_mana_cost(ward_mana_m.group(1))
        ward_cost = g_w + c_w
    ward_alt = bool(
        re.search(r"\bward\s*[—\-]\s*(?:pay\s+\d+\s+life|discard|sacrifice)", oracle_low)
    )
    self_blink_prot = bool(
        re.search(r"discard\b[^:\n]*:\s*exile\b[^\n]*\breturn it to the battlefield", oracle_low)
    )
    has_intrinsic_self_protection = (not is_instant_or_sorcery and not is_land) and (
        has_chosen_type_protection
        or "can't be targeted" in oracle_low
        or "hexproof" in keywords
        or "shroud" in keywords
        or self_blink_prot
        or ward_cost >= 3
        or ward_alt
    )
    free_with_commander = (
        "if you control a commander, you may cast this spell without paying its mana cost"
        in no_reminder_oracle
    )
    free_pitch_requires_card = (
        "exile a " in no_reminder_oracle
        and " card from your hand rather than pay" in no_reminder_oracle
    )
    free_pitch_off_turn_only = (
        free_pitch_requires_card and "if it's not your turn" in no_reminder_oracle
    )
    free_trap_zero_cost = (
        "if an opponent cast three or more spells this turn, you may pay {0}"
        in no_reminder_oracle
    )
    phyr_syms = re.findall(r"\{[wubrg]/p\}", (mana_cost or "").lower())
    phyrexian_free_life_cost = (
        2 * len(phyr_syms)
        if phyr_syms and len(phyr_syms) == len(re.findall(r"\{[^}]+\}", mana_cost or ""))
        else 0
    )
    channel_bounce_creature_cost = 0
    channel_destroy_art_ench_cost = 0
    m_ch_b = re.search(
        r"channel\s*[—\-]\s*((?:\{[^}]+\})+)\s*,\s*discard[^:]*:\s*return target[^\n.]*creature[^\n.]*to its owner's hand",
        no_reminder_oracle,
    )
    if m_ch_b:
        g_cb, c_cb, _, _ = parse_mana_cost(m_ch_b.group(1))
        channel_bounce_creature_cost = g_cb + c_cb
    m_ch_d = re.search(
        r"channel\s*[—\-]\s*((?:\{[^}]+\})+)\s*,\s*discard[^:]*:\s*destroy target[^\n.]*(?:artifact|enchantment)",
        no_reminder_oracle,
    )
    if m_ch_d:
        g_cd, c_cd, _, _ = parse_mana_cost(m_ch_d.group(1))
        channel_destroy_art_ench_cost = g_cd + c_cd
    is_bounce_removal = (
        interaction_kind == "spot_removal"
        and "return target" in no_reminder_oracle
        and "to its owner's hand" in no_reminder_oracle
    )
    is_exile_removal = (
        interaction_kind == "spot_removal"
        and "exile target" in no_reminder_oracle
    )
    is_creature_theft_etb = (
        is_creature
        and "exchange control of this creature and" in no_reminder_oracle
    )
    tucks_from_hand_to_top = (
        2
        if "draw three cards, then put two cards from your hand on top of your library"
        in no_reminder_oracle
        else 0
    )
    is_wheel_draw = (
        "each player discards their hand, then draws" in no_reminder_oracle
    )
    exile_heals_power = (
        is_exile_removal and "gains life equal to its power" in no_reminder_oracle
    )
    is_burden_draw_ring = (
        ("artifact" in front_type.lower())
        and "burden counter" in no_reminder_oracle
        and "{t}:" in no_reminder_oracle
    )

    is_parasitic_draw = (not is_instant_or_sorcery and not is_land) and (
        (
            "whenever an opponent casts" in oracle_low
            and ("draw a card" in oracle_low or "may draw" in oracle_low)
        )
        or ("whenever an opponent searches" in oracle_low and "draw a card" in oracle_low)
    )
    if is_parasitic_draw:
        draw_engine = True

    is_parasitic_treasure = (not is_instant_or_sorcery and not is_land) and (
        "treasure token" in oracle_low
        and (
            "whenever an opponent draws" in oracle_low
            or "whenever an opponent casts" in oracle_low
            or "whenever a player casts their second spell" in oracle_low
        )
    )
    spawns_artifact_tokens_on_opp_cast = (
        not is_instant_or_sorcery
        and not is_land
        and not is_parasitic_treasure
        and "whenever an opponent casts" in no_reminder_oracle
        and ("food token" in no_reminder_oracle or "clue token" in no_reminder_oracle)
    )
    tap_two_artifacts_for_mana = (
        not is_instant_or_sorcery
        and not is_land
        and bool(
            re.search(
                r"tap two untapped (?:foods|clues|artifacts) you control:\s*add one mana",
                no_reminder_oracle,
            )
        )
    )
    if tap_two_artifacts_for_mana:
        produced |= _extract_produced_mana(oracle_low)

    is_ad_nauseam = (
        "reveal the top card of your library and put that card into your hand" in oracle_low
        and "lose life equal to its mana value" in oracle_low
        and "repeat this process any number of times" in oracle_low
    )

    phyrexian_pips = sum(
        1 for sym in MANA_SYMBOL_RE.findall(mana_cost or "") if "/" in sym.upper() and "P" in sym.upper()
    )
    life_cost_on_cast = 2 * phyrexian_pips
    if is_instant_or_sorcery and not is_ad_nauseam:
        lose_m = re.search(r"you lose (\d+|one|two|three|four) life", oracle_low)
        if lose_m:
            life_cost_on_cast += _parse_word_or_int(lose_m.group(1))
        elif "pay x life" in oracle_low and ("all creatures get -x/-x" in oracle_low):
            life_cost_on_cast += 4

    life_cost_per_turn = 0
    if is_land and ("deals 2 damage to you" in oracle_low or "pay 2 life" in oracle_low and "{t}: add" in oracle_low):
        if "enters" not in oracle_low:
            life_cost_per_turn = 2
    elif not is_instant_or_sorcery and not is_land:
        if "buy information" in oracle_low or "sell contraband" in oracle_low or "pay {1} and 3 life" in no_reminder_oracle:
            life_cost_per_turn = 3
        elif "at the beginning of" in oracle_low and ("you lose 1 life" in oracle_low or "lose 1 life" in oracle_low):
            life_cost_per_turn = 1

    combo_tags: set[str] = set()
    _combo_phrase_groups: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("library_exile", ("name a card", "exile", "reveal cards from the top of your library")),
        ("library_exile", ("exile the top card of your library", "same name")),
        ("divining_top", ("{t}: draw a card, then put", "on top of its owner's library")),
        ("magecraft_drain", ("whenever you cast or copy an instant or sorcery", "loses", "life")),
        ("chain_of_smog", ("target player discards two cards", "may copy this spell")),
        ("underworld_breach", ("each nonland card in your graveyard has escape",)),
        ("breach_fuel", ("discard your hand", "add three mana")),
        ("heliod_lifegain", ("whenever you gain life, put a +1/+1 counter", "lifelink")),
        ("walking_ballista", ("remove a +1/+1 counter", "deals 1 damage to any target")),
        ("exquisite_blood", ("whenever an opponent loses life, you gain that much life",)),
        ("sanguine_bond", ("whenever you gain life, target opponent loses that much life",)),
        ("sanguine_bond", ("whenever you gain life, each opponent loses", "that much life")),
        ("thopter_foundry", ("sacrifice a nontoken artifact: create a 1/1 blue thopter",)),
        ("thopter_foundry", ("sacrifice an artifact: create a 1/1 blue thopter",)),
        ("sword_of_the_meek", ("whenever a 1/1 creature", "return this", "from your graveyard to the battlefield")),
        ("time_sieve", ("sacrifice five artifacts: take an extra turn",)),
        ("kci_or_ashnods", ("sacrifice an artifact: add {c}{c}",)),
        ("kci_or_ashnods", ("sacrifice a creature: add {c}{c}",)),
        ("deathmantle_loop", ("whenever a nontoken creature is put into your graveyard from the battlefield, you may pay {4}",)),
        ("eldrazi_displacer", ("{2}{c}: exile another target creature", "return it to the battlefield")),
    )
    for tag, phrases in _combo_phrase_groups:
        if all(p in oracle_low for p in phrases):
            combo_tags.add(tag)
    if "greater than or equal to the number of cards in your library" in oracle_low and "you win the game" in oracle_low:
        combo_tags.add("thoracle")
    if is_topdeck_engine:
        combo_tags.add("citadel")
    if "storm" in keywords and "mills three cards" in oracle_low:
        combo_tags.add("breach_fuel")
    if "sacrifice an artifact: target player mills three cards" in no_reminder_oracle:
        combo_tags.add("breach_fuel")
    if "untap all nonland permanents you control" in oracle_low and is_instant_or_sorcery and cmc <= 2:
        combo_tags.add("dramatic_reversal")
    if "imprint" in oracle_low and "instant card with mana value 2 or less" in oracle_low:
        combo_tags.add("isochron_scepter")

    # Metadata & legality
    raw_ci = card.get("color_identity")
    has_explicit_ci = raw_ci is not None
    color_identity = {
        str(x).upper()
        for x in (raw_ci or [])
        if str(x).upper() in ("W", "U", "B", "R", "G")
    }
    card_types = {
        t
        for t in ("Creature", "Artifact", "Enchantment", "Instant", "Sorcery", "Planeswalker", "Land", "Battle")
        if t in front_type
    }
    allows_multiples = (
        "a deck can have any number of cards named" in oracle_low
        or "a deck can have up to" in oracle_low
    )
    is_mass_land_denial = any(
        p in oracle_low
        for p in (
            "destroy all lands",
            "destroy all nonbasic lands",
            "nonbasic lands are mountains",
            "lands don't untap during their controllers' untap steps",
            "players can't untap more than one land",
            "players can't untap more than two permanents during their untap steps",
            "players skip their untap steps",
        )
    )
    is_extra_turn = (
        "extra turn after this" in oracle_low
        or "extra turns after this" in oracle_low
    )
    has_partner_or_background = (
        "partner" in keywords
        or "friends forever" in keywords
        or "doctor's companion" in keywords
        or "choose a background" in oracle_low
        or "Background" in front_type
    )
    has_eminence = "eminence" in keywords or (
        "is in the command zone or on the battlefield" in oracle_low
    )
    cmdr_cheat_cost = 0
    cheat_m = re.search(
        r"(?:commander ninjutsu\s*((?:\{[^}]+\})+)|((?:\{[^}tT\n]+\})+)\s*:\s*put [^\n]+ onto the battlefield from the command zone)",
        front_oracle,
        flags=re.IGNORECASE,
    )
    if cheat_m:
        c_str = cheat_m.group(1) or cheat_m.group(2) or ""
        g_ch, c_ch, _, _ = parse_mana_cost(c_str)
        cmdr_cheat_cost = g_ch + c_ch

    raw_colors = card.get("colors") if card.get("colors") is not None else front.get("colors")
    if raw_colors is not None:
        card_colors = {
            str(x).upper()
            for x in raw_colors
            if str(x).upper() in ("W", "U", "B", "R", "G")
        }
    else:
        card_colors = {c for c in pip_counts if c in ("W", "U", "B", "R", "G")}

    is_legendary = "Legendary" in front_type
    subtypes: set[str] = set()
    if "—" in front_type:
        rhs = front_type.split("—", 1)[1]
        for tok in rhs.replace("//", " ").split():
            cleaned_tok = tok.strip().lower()
            if cleaned_tok:
                subtypes.add(cleaned_tok)

    has_vigilance = "vigilance" in keywords or bool(re.search(r"\bvigilance\b", oracle_low))
    spawned_token_colors, spawned_token_subtypes = _extract_spawned_token_traits(oracle_low)
    if mobilize_tokens > 0:
        if not spawned_token_subtypes:
            spawned_token_subtypes.add("warrior")
        if not spawned_token_colors:
            spawned_token_colors.add("R")

    # Cost reductions & alternative casts
    has_convoke = "convoke" in keywords or bool(re.search(r"\bconvoke\b", oracle_low))
    has_improvise = "improvise" in keywords or bool(re.search(r"\bimprovise\b", oracle_low))
    grants_improvise_nonartifact = "nonartifact spells you cast have improvise" in oracle_low

    grants_affinity_artifacts_scope: Literal[
        "none", "all", "artifact_creature", "creature_planeswalker"
    ] = "none"
    if "artifact creature spells you cast have affinity for artifacts" in oracle_low:
        grants_affinity_artifacts_scope = "artifact_creature"
    elif "creature and planeswalker spells you cast have affinity for artifacts" in oracle_low:
        grants_affinity_artifacts_scope = "creature_planeswalker"
    elif "spells you cast have affinity for artifacts" in oracle_low:
        grants_affinity_artifacts_scope = "all"

    self_aff_text = re.sub(
        r"[^\n.;]*\bhave affinity for [a-z][a-z\s\-]*", "", oracle_low
    )
    affinity_types: list[str] = []
    _aff_map = {
        "artifacts": "artifacts",
        "artifact": "artifacts",
        "enchantments": "enchantments",
        "creatures": "creatures",
        "tokens": "tokens",
        "equipment": "equipment",
        "planeswalkers": "planeswalkers",
        "historic": "historic",
        "historic permanents": "historic",
        "outlaws": "outlaws",
        "plains": "basic:Plains",
        "islands": "basic:Island",
        "swamps": "basic:Swamp",
        "mountains": "basic:Mountain",
        "forests": "basic:Forest",
    }
    for aff_m in re.finditer(
        r"\baffinity for ([a-z][a-z\s\-]*?)(?=\s*(?:\(|;|\.|\n|,|$))",
        self_aff_text,
    ):
        raw_target = " ".join(aff_m.group(1).strip().split())
        if not raw_target:
            continue
        mapped = _aff_map.get(raw_target)
        if mapped is None:
            mapped = f"subtype:{_singularize_subtype(raw_target)}"
        if mapped not in affinity_types:
            affinity_types.append(mapped)

    if (
        not affinity_types
        and "affinity" in keywords
        and not oracle_low.strip()
        and grants_affinity_artifacts_scope == "none"
    ):
        affinity_types.append("artifacts")

    has_affinity_artifacts = "artifacts" in affinity_types
    has_undaunted = "undaunted" in keywords or bool(re.search(r"\bundaunted\b", oracle_low))
    _PITCH_COLORS = ("blue", "white", "black", "red", "green")
    alt_free_pitch = (
        any(
            f"exile a {col} card from your hand rather than pay" in oracle_low
            or f"sacrifice a nontoken {col} creature rather than pay" in oracle_low
            for col in _PITCH_COLORS
        )
        or "if you control a swamp, you may pay 4 life rather than pay" in oracle_low
        or "three or more spells this turn, you may pay {0} rather than pay" in oracle_low
    )
    is_free_interaction = is_interaction and (
        free_with_commander
        or alt_free_pitch
        or (generic == 0 and colored == 0)
        or "without paying its mana cost" in no_reminder_oracle
    )
    cost_reducer_amount = 0
    cost_reducer_scope: Literal[
        "none", "all", "instant_sorcery", "artifact", "enchantment", "creature"
    ] = "none"
    token_spell_cost_reduction = (
        not is_instant_or_sorcery
        and not is_land
        and "for each creature token you control" in oracle_low
        and ("cost {1} less" in oracle_low or "costs {1} less" in oracle_low)
    )
    if not is_instant_or_sorcery and not is_land and not token_spell_cost_reduction:
        red_m = re.search(
            r"(?:(instant and sorcery|instant or sorcery|artifact|enchantment|creature|noncreature|white|blue|black|red|green|\w+)\s+)?spells you cast cost \{(\d+)\} less",
            oracle_low,
        )
        if red_m:
            raw_scope = (red_m.group(1) or "").strip()
            cost_reducer_amount = int(red_m.group(2))
            if raw_scope in ("instant and sorcery", "instant or sorcery"):
                cost_reducer_scope = "instant_sorcery"
            elif raw_scope in ("artifact", "enchantment", "creature"):
                cost_reducer_scope = raw_scope  # type: ignore[assignment]
            else:
                cost_reducer_scope = "all"

    has_adventure = bool(back and "Adventure" in back_type)
    adventure_cmc = 0
    adventure_draw = 0
    if has_adventure and back:
        g_adv, c_adv, _, _ = parse_mana_cost(back.get("mana_cost") or "")
        adventure_cmc = g_adv + c_adv
        if "draw two" in back_oracle_low:
            adventure_draw = 2
        elif "draw a card" in back_oracle_low:
            adventure_draw = 1

    gy_kw = ("flashback", "jump-start", "escape", "unearth", "retrace", "disturb", "harmonize")
    self_gy_oracle = re.sub(
        r"[^\n.;]*\bin your graveyard\s+(?:has|have)\b[^\n.;]*",
        "",
        no_reminder_oracle,
    )
    self_gy_oracle = re.sub(
        r"the escape cost is equal to[^\n.;]*",
        "",
        self_gy_oracle,
    )
    has_graveyard_cast = any(k in keywords for k in gy_kw) or bool(
        re.search(r"\b(?:flashback|jump-start|escape|unearth|retrace|disturb|harmonize)\b", self_gy_oracle)
    )
    gy_cast_cost = 0
    flashback_sac_creatures = 0
    if has_graveyard_cast:
        sac_fb_m = re.search(
            r"flashback[—\-]sacrifice (a|one|two|three|four|\d+) creatures?",
            no_reminder_oracle,
        )
        if sac_fb_m:
            flashback_sac_creatures = _parse_word_or_int(sac_fb_m.group(1))
            gy_cast_cost = 0
        else:
            gy_m = re.search(
                r"\b(?:flashback|escape|unearth|disturb|harmonize)\s*[—\-]?\s*((?:\{[^}]+\})+)",
                front_oracle,
                flags=re.IGNORECASE,
            )
            if gy_m:
                g_gy, c_gy, _, _ = parse_mana_cost(gy_m.group(1))
                gy_cast_cost = g_gy + c_gy
            else:
                gy_cast_cost = max(1, int(cmc))

    gy_exile_cards_cost = 0
    exile_gy_m = re.search(
        r"exile (a|one|two|three|four|five|six|seven|\d+) other cards? from your graveyard",
        no_reminder_oracle,
    )
    if exile_gy_m:
        gy_exile_cards_cost = _parse_word_or_int(exile_gy_m.group(1))
    sac_unless_escaped = (
        not is_instant_or_sorcery
        and not is_land
        and "sacrifice" in no_reminder_oracle
        and "unless it escaped" in no_reminder_oracle
    )

    etb_when_milled = (
        not is_land
        and "is put into your graveyard from your library, you may put it onto the battlefield"
        in no_reminder_oracle
    )
    drain_when_milled = 0
    dwm_m = re.search(
        r"is put into your graveyard from your library, you may exile it\. if you do, [^\n.]* deals (\d+) damage to each opponent",
        no_reminder_oracle,
    )
    if dwm_m:
        drain_when_milled = int(dwm_m.group(1))
    shuffles_gy_when_milled = (
        "is put into your graveyard from your library, shuffle your graveyard into your library"
        in no_reminder_oracle
    )
    gy_return_on_landfall = (
        is_creature
        and ("whenever a land you control enters" in no_reminder_oracle or "landfall" in oracle_low)
        and "return" in no_reminder_oracle
        and "from your graveyard to the battlefield" in no_reminder_oracle
    )
    gy_return_on_gy_creature = (
        is_creature
        and "entered from your graveyard or you cast it from your graveyard" in no_reminder_oracle
        and "from your graveyard to the battlefield" in no_reminder_oracle
    )
    gy_return_on_lifegain = 0
    lgr_m = re.search(
        r"gained (\d+) or more life this turn, return [^\n.]* from your graveyard to the battlefield",
        no_reminder_oracle,
    )
    if is_creature and lgr_m:
        gy_return_on_lifegain = int(lgr_m.group(1))

    etb_or_attack_hand_land_drop = (
        not is_instant_or_sorcery
        and not is_land
        and "enters or attacks" in no_reminder_oracle
        and "put a land card from your hand onto the battlefield" in no_reminder_oracle
    )
    etb_or_attack_lifegain = 0
    if not is_instant_or_sorcery and not is_land and "enters or attacks" in no_reminder_oracle:
        lg_m = re.search(r"\bgain (\d+) life\b", no_reminder_oracle)
        if lg_m:
            etb_or_attack_lifegain = int(lg_m.group(1))

    crew_m = re.search(r"\bcrew\s+(\d+)\b", oracle_low)
    crew_power = int(crew_m.group(1)) if (not is_instant_or_sorcery and not is_land and crew_m) else 0
    mill_puts_lands_to_bf = (
        not is_instant_or_sorcery
        and not is_land
        and "whenever one or more land cards are put into your graveyard from your library, put them onto the battlefield"
        in no_reminder_oracle
    )
    mill_creature_token = 0
    mill_trigger_once_per_turn = False
    if not is_instant_or_sorcery and not is_land:
        for mline in no_reminder_oracle.splitlines():
            ms = mline.strip()
            if (
                (
                    "mills one or more creature cards" in ms
                    or "one or more creature cards are put into your graveyard from your library" in ms
                    or "one or more creature cards are put into your graveyard from anywhere" in ms
                )
                and "create" in ms
                and "creature token" in ms
            ):
                mill_creature_token = 1
                if "only once each turn" in ms or "for the first time each turn" in ms:
                    mill_trigger_once_per_turn = True
    mill_land_token_once_per_turn = (
        not is_instant_or_sorcery
        and not is_land
        and "one or more land cards are put into your graveyard" in no_reminder_oracle
        and "create" in no_reminder_oracle
        and "creature token" in no_reminder_oracle
    )
    mill_drain_card_types = (
        not is_instant_or_sorcery
        and not is_land
        and "cards are put into your graveyard from your library, each opponent loses 1 life for each card type"
        in no_reminder_oracle
    )
    mill_nonland_counters = (
        not is_instant_or_sorcery
        and not is_land
        and "whenever one or more nonland cards are milled" in no_reminder_oracle
        and "+1/+1 counter" in no_reminder_oracle
    )
    gy_creature_ping = (
        not is_instant_or_sorcery
        and not is_land
        and (
            "creature card is put into a graveyard from anywhere" in no_reminder_oracle
            or "creature card is put into a graveyard from a library" in no_reminder_oracle
            or "creature card is put into your graveyard from your library" in no_reminder_oracle
        )
        and (
            "deals 1 damage to each opponent" in no_reminder_oracle
            or "each opponent loses 1 life" in no_reminder_oracle
        )
    )
    gy_creature_leave_ping = gy_creature_ping and ("creature card leaves your graveyard" in no_reminder_oracle)
    etb_gy_land_to_bf = False
    attack_gy_land_to_bf = False
    if not is_instant_or_sorcery and not is_land:
        for gline in no_reminder_oracle.splitlines():
            gs = gline.strip()
            if "return a land card from your graveyard to the battlefield" in gs:
                if "enters" in gs:
                    etb_gy_land_to_bf = True
                if "attacks" in gs:
                    attack_gy_land_to_bf = True

    tokens_tap_for_mana = (not is_instant_or_sorcery and not is_land) and bool(
        re.search(r'creature tokens you control have ["\']\{t\}: add ', oracle_low)
    )
    if tokens_tap_for_mana:
        produced |= _extract_produced_mana(oracle_low)

    leave_gy_tokens = 0
    leave_gy_creature_only = False
    leave_gy_investigate = False
    leave_gy_counters = False
    if not is_instant_or_sorcery and not is_land:
        lg_tok_m = re.search(
            r"whenever one or more (creature )?cards leave your graveyard,([^\n]+)",
            no_reminder_oracle,
        )
        if lg_tok_m:
            leave_gy_creature_only = bool(lg_tok_m.group(1))
            lg_rhs = lg_tok_m.group(2)
            if "create" in lg_rhs and "creature token" in lg_rhs:
                leave_gy_tokens = 1
            if "investigate" in lg_rhs:
                leave_gy_investigate = True
            if "put a +1/+1 counter" in lg_rhs:
                leave_gy_counters = True

    disc_m = re.search(r"\bdiscover\s+(\d+)\b", oracle_low)
    discover_limit = int(disc_m.group(1)) if disc_m else 0
    has_cascade = "cascade" in keywords or bool(re.search(r"\bcascade\b", oracle_low)) or discover_limit > 0

    # Rituals & treasures & special lands
    ritual_net_mana = 0
    ritual_requires_creature_sac = False
    ritual_scales_sac_cmc = False
    ritual_threshold_bonus = 0
    if is_instant_or_sorcery and "{t}" not in oracle_low and "add " in no_reminder_oracle:
        ritual_requires_creature_sac = (
            "as an additional cost to cast this spell, sacrifice a creature" in no_reminder_oracle
        )
        rit_gross = 0
        rit_matches = re.findall(r"\badd\s+((?:\{[wubrgc]\})+)", no_reminder_oracle)
        if (
            "for each tapped land your opponents control" in no_reminder_oracle
            or "for each card in target opponent's hand" in no_reminder_oracle
        ):
            rit_gross = 5
        elif rit_matches:
            rit_gross = len(MANA_SYMBOL_RE.findall(rit_matches[0]))
            if "threshold" in no_reminder_oracle and len(rit_matches) >= 2:
                thresh_gross = len(MANA_SYMBOL_RE.findall(rit_matches[1]))
                ritual_threshold_bonus = max(0, thresh_gross - rit_gross)
        elif ritual_requires_creature_sac and ("mana value" in no_reminder_oracle or "converted mana cost" in no_reminder_oracle):
            ritual_scales_sac_cmc = True
            rit_gross = 4
        if rit_gross > int(cmc):
            ritual_net_mana = rit_gross - int(cmc)

    landfall_trigger = (
        "landfall" in oracle_low
        or "whenever a land you control enters" in oracle_low
        or "whenever a land enters the battlefield under your control" in oracle_low
    )
    creates_treasures_on_cast = 0
    recurring_treasures = 0
    if "treasure token" in oracle_low and "its controller creates" not in oracle_low:
        if is_instant_or_sorcery:
            if "create" in oracle_low:
                creates_treasures_on_cast = (
                    2
                    if ("two treasure" in oracle_low or "a number of treasure" in oracle_low)
                    else 1
                )
        elif not is_land and not landfall_trigger:
            if "whenever" in oracle_low or "at the beginning of" in oracle_low:
                recurring_treasures = 1
            elif re.search(r"when [^\n]+ enters", oracle_low):
                creates_treasures_on_cast = 2 if "two treasure" in oracle_low else 1
    if is_parasitic_treasure:
        recurring_treasures = max(1, recurring_treasures)

    land_mana_doubler_scope: Literal[
        "none",
        "all",
        "chosen_color",
        "imprint_land",
        "Plains",
        "Island",
        "Swamp",
        "Mountain",
        "Forest",
    ] = "none"
    if not is_instant_or_sorcery and not is_land:
        if (
            "imprint" in oracle_low
            and "exile target land you control" in oracle_low
            and "tapped for mana" in oracle_low
        ):
            land_mana_doubler_scope = "imprint_land"
        elif "choose a color" in oracle_low and (
            "whenever a land's ability causes you to add" in oracle_low
            or "whenever a basic land is tapped for mana of the chosen color" in oracle_low
        ):
            land_mana_doubler_scope = "chosen_color"
        else:
            m_sub = re.search(
                r"whenever (?:(?:you tap|a player taps) (?:a|an) (plains|island|swamp|mountain|forest)|(?:a|an) (plains|island|swamp|mountain|forest) is tapped) for mana,\s*(?:that player\s+|its controller\s+)?adds?(?: an additional)?",
                oracle_low,
            )
            if m_sub:
                land_mana_doubler_scope = (m_sub.group(1) or m_sub.group(2)).capitalize()  # type: ignore[assignment]
            elif re.search(
                r"whenever (?:you tap|a player taps) a land for mana,\s*(?:that player\s+)?adds?(?: one mana| an additional)|if you tap a permanent for mana, it produces twice as much",
                oracle_low,
            ):
                land_mana_doubler_scope = "all"

    turn_land_doubler_type = ""
    if is_instant_or_sorcery:
        m_td = re.search(
            r"until end of turn, whenever a player taps (?:a|an) (plains|island|swamp|mountain|forest) for mana",
            oracle_low,
        )
        if m_td:
            turn_land_doubler_type = m_td.group(1).capitalize()

    upkeep_land_to_hand_type = ""
    if "Planeswalker" in front_type:
        m_pw = re.search(
            r"\+\d+:\s*search your library for (?:up to one |a |an )?(plains|island|swamp|mountain|forest|basic land|land) card[^\n.]*into your hand",
            oracle_low,
        )
        if m_pw:
            tok_pw = m_pw.group(1).capitalize()
            upkeep_land_to_hand_type = tok_pw if tok_pw in BASIC_LAND_TYPES else "any"

    growing_mana_per_turn = (
        1
        if (
            not is_instant_or_sorcery
            and not is_land
            and "charge counter" in oracle_low
            and "main phase, add" in oracle_low
            and "for each charge counter" in oracle_low
        )
        else 0
    )

    is_bounceland = is_land and "return a land you control to its owner's hand" in oracle_low
    requires_five_lands = (
        is_land and "activate only if you control five or more lands" in oracle_low
    )
    is_cradle_land = is_land and "for each creature you control" in oracle_low and "add " in oracle_low
    is_sanctum_land = (
        is_land and "for each enchantment you control" in oracle_low and "add " in oracle_low
    )
    is_nykthos_land = is_land and "devotion to that color" in oracle_low
    is_construct_saga = (
        is_land
        and "saga" in front_type.lower()
        and "construct artifact creature token" in oracle_low
    )
    saga_artifact_tutor = (
        is_land
        and "saga" in front_type.lower()
        and "search your library for an artifact card" in oracle_low
        and "onto the battlefield" in oracle_low
    )
    etb_gy_spell_to_top = (
        is_land
        and "instant or sorcery card from your graveyard on top of your library" in no_reminder_oracle
    )
    gy_copy_permanent_cost = 0
    if is_land and "becomes a copy of target permanent card in your graveyard" in no_reminder_oracle:
        cp_m = re.search(
            r"((?:\{[^}tT]+\})+)\s*:\s*[^\n]*becomes a copy of target permanent card in your graveyard",
            front_oracle,
            flags=re.IGNORECASE,
        )
        if cp_m:
            g_cp, c_cp, _, _ = parse_mana_cost(cp_m.group(1))
            gy_copy_permanent_cost = g_cp + c_cp
    land_mana_amount = 1
    if is_land and (
        is_bounceland
        or requires_five_lands
        or bool(re.search(r"(?:^|\n)\{t\}:\s*add\s*\{[wubrgc]\}\{[wubrgc]\}", oracle_low))
    ):
        land_mana_amount = 2

    # Landfall & extra land drops
    extra_land_drops = (
        2
        if "play two additional lands" in oracle_low
        else (1 if "play an additional land" in oracle_low else 0)
    )
    can_play_lands_from_gy = "play lands from your graveyard" in oracle_low
    landfall_draw = landfall_trigger and "draw a card" in oracle_low
    landfall_mana_or_treasure = landfall_trigger and (
        "add one mana" in oracle_low or "treasure token" in oracle_low
    )
    landfall_tokens = (
        landfall_trigger
        and "create" in oracle_low
        and "token" in oracle_low
        and "treasure" not in oracle_low
    )

    # Impulse draw
    impulse_draw = 0
    recurring_impulse = 0
    if "exile the top" in oracle_low and (
        "you may play" in oracle_low or "you may cast" in oracle_low
    ):
        if is_instant_or_sorcery:
            impulse_draw = (
                3
                if "three cards" in oracle_low
                else (2 if "two cards" in oracle_low else 1)
            )
        elif not is_land:
            if "whenever" in oracle_low or "at the beginning of" in oracle_low:
                recurring_impulse = 1
            else:
                impulse_draw = 1
    elif (
        is_instant_or_sorcery
        and "search target opponent's library for a card and exile it" in no_reminder_oracle
        and "you may play that card" in no_reminder_oracle
    ):
        impulse_draw = 1

    # Cast-triggered draw (Enchantress, Guardian Project/Beast Whisperer, Jhoira, Archmage Emeritus)
    cast_draw_scope: Literal[
        "none", "creature", "enchantment", "artifact", "instant_sorcery", "noncreature"
    ] = "none"
    if not is_instant_or_sorcery and not is_land:
        for line in no_reminder_oracle.splitlines():
            sline = line.strip()
            if "whenever a creature you control enters" in sline and "draw a card" in sline:
                cast_draw_scope = "creature"
                break
            if "whenever you cast" in sline and ("draw a card" in sline or "draws a card" in sline):
                if "enchantment" in sline:
                    cast_draw_scope = "enchantment"
                elif "historic" in sline or "artifact" in sline:
                    cast_draw_scope = "artifact"
                elif "instant or sorcery" in sline or "instant and sorcery" in sline:
                    cast_draw_scope = "instant_sorcery"
                elif "noncreature" in sline:
                    cast_draw_scope = "noncreature"
                elif "creature" in sline:
                    cast_draw_scope = "creature"
                if cast_draw_scope != "none":
                    break
    if cast_draw_scope != "none":
        draw_engine = True

    # ETB value, Panharmonicon doublers & end-step flicker
    etb_draw = 0
    etb_loot = 0
    etb_ramp = 0
    if not is_instant_or_sorcery and not is_land:
        for line in no_reminder_oracle.splitlines():
            sline = line.strip()
            if re.search(r"\bwhen\s+[^\n]+ enters|\bwhenever\s+[^\n]*?\benters or attacks\b", sline):
                if (
                    "draw two cards, then discard two" in sline
                    or "discard two cards, then draw two" in sline
                ):
                    etb_loot = max(etb_loot, 2)
                elif "draw a card, then discard a card" in sline:
                    etb_loot = max(etb_loot, 1)
                elif "draw two cards" in sline:
                    etb_draw = max(etb_draw, 2)
                elif "draw a card" in sline:
                    etb_draw = max(etb_draw, 1)
                if (
                    "search your library for a" in sline
                    and "land" in sline
                    and "onto the battlefield" in sline
                ):
                    etb_ramp = 1
    etb_multiplier = (
        2
        if (
            (
                (
                    "entering causes a triggered ability" in oracle_low
                    or "entering the battlefield causes a triggered ability" in oracle_low
                )
                and "triggers an additional time" in oracle_low
            )
            or "triggered ability of a creature you control of the chosen type triggers, it triggers an additional time"
            in no_reminder_oracle
            or "triggered ability of another creature you control of the chosen type triggers, it triggers an additional time"
            in no_reminder_oracle
        )
        else 1
    )
    flicker_per_turn = (
        1
        if (
            not is_instant_or_sorcery
            and not is_land
            and (
                "at the beginning of your end step" in oracle_low
                or "deals combat damage to a player" in oracle_low
            )
            and "exile" in oracle_low
            and "return" in oracle_low
            and ("to the battlefield" in oracle_low or "onto the battlefield" in oracle_low)
        )
        else 0
    )

    # Aristocrats & Skullclamp
    is_skullclamp = (
        "equipped creature gets +1/-1" in oracle_low and "draw two cards" in oracle_low
    )
    is_mana_altar = (
        2
        if "sacrifice a creature: add {c}{c}" in oracle_low
        else (1 if "sacrifice a creature: add one mana" in oracle_low else 0)
    )
    sac_spell_draw = (
        draw_burst
        if (
            is_instant_or_sorcery
            and "as an additional cost to cast this spell, sacrifice" in oracle_low
            and draw_burst > 0
        )
        else 0
    )
    dies_drain = (
        1
        if (
            "whenever" in oracle_low
            and (
                (
                    ("dies" in oracle_low or "token you control leaves" in oracle_low)
                    and ("loses 1 life" in oracle_low or "deals 1 damage to each opponent" in oracle_low)
                )
                or (
                    "player sacrifices a permanent" in no_reminder_oracle
                    and "deals 1 damage" in no_reminder_oracle
                )
            )
        )
        else 0
    )
    dies_draw = (
        not is_instant_or_sorcery
        and "whenever" in oracle_low
        and "dies" in oracle_low
        and "draw a card" in oracle_low
    )

    # Tutors
    tutor_target: Literal[
        "none",
        "any",
        "creature",
        "artifact",
        "enchantment",
        "artifact_enchantment",
        "instant_sorcery",
        "land",
    ] = "none"
    tutor_to_top = False
    tutor_to_gy = False
    tutor_nonlegendary_only = False
    is_pile_tutor = False
    tutor_max_cmc = 99
    transmute_cost = 0
    transmute_m = re.search(r"\btransmute\s*((?:\{[^}]+\})+)", oracle_low)
    if transmute_m and not is_land:
        g_tm, c_tm, _, _ = parse_mana_cost(transmute_m.group(1))
        transmute_cost = g_tm + c_tm
    is_x_creature_tutor_to_bf = False
    x_tutor_green_only = False
    x_tutor_can_from_gy = False
    activated_tutor_cost = 0
    sac_creature_tutor_cost_life = 0
    if not is_instant_or_sorcery and not is_land:
        sac_tut_m = re.search(
            r"^([^\n:]*sacrifice (?:another )?creature[^\n:]*):\s*search your library for a card\b",
            no_reminder_oracle,
            flags=re.MULTILINE,
        )
        if sac_tut_m:
            life_m = re.search(r"pay (\d+) life", sac_tut_m.group(1))
            sac_creature_tutor_cost_life = int(life_m.group(1)) if life_m else 1

    if (
        not is_fetchland
        and land_ramp_count == 0
        and artifact_ramp_count == 0
        and land_sac_ramp_count == 0
        and pod_tutor_delta == 0
        and etb_ramp == 0
        and upkeep_land_to_hand_type == ""
        and repeatable_bf_tutor_cost == 0
        and sac_treasures_bf_tutor_cost == 0
        and (
            "search your library" in no_reminder_oracle
            or "searches their library for a card" in no_reminder_oracle
        )
    ):
        tutor_to_top = (
            "put that card on top" in no_reminder_oracle
            or "put it on top" in no_reminder_oracle
            or "puts that card on top" in no_reminder_oracle
        )
        tutor_to_gy = (
            "into your graveyard" in no_reminder_oracle
            and "onto the battlefield" not in no_reminder_oracle
            and "into your hand" not in no_reminder_oracle
            and not tutor_to_top
        )
        search_m = re.search(r"search(?:es)? (?:your|their) library[^\n.]*? for ([^\n.,;]+)", no_reminder_oracle)
        search_clause = search_m.group(1) if search_m else no_reminder_oracle
        tutor_nonlegendary_only = tutor_to_gy and "nonlegendary" in search_clause
        tmv_m = re.search(r"mana value (\d+) or less", search_clause)
        if tmv_m:
            tutor_max_cmc = int(tmv_m.group(1))
        if (
            "a card" in search_clause
            or "any card" in search_clause
            or "up to one card" in search_clause
            or "up to two cards" in search_clause
            or "three cards" in search_clause
            or "up to four cards" in search_clause
            or "instead search your library for any card" in no_reminder_oracle
            or re.search(r"\bwhen\b[^\n.]*\benters,\s*search your library for a card,\s*exile it\b", no_reminder_oracle)
        ):
            tutor_target = "any"
            if (
                is_instant_or_sorcery
                and ("three cards" in search_clause or "up to four cards" in search_clause)
                and "into your hand" in no_reminder_oracle
                and "into your graveyard" in no_reminder_oracle
            ):
                is_pile_tutor = True
        elif any(
            w in search_clause
            for w in ("land", "plains", "island", "swamp", "mountain", "forest", "gate", "desert", "cave", "locus")
        ):
            tutor_target = "land"
        elif "creature" in search_clause:
            tutor_target = "creature"
        elif "artifact" in search_clause and "enchantment" in search_clause:
            tutor_target = "artifact_enchantment"
        elif "artifact" in search_clause:
            tutor_target = "artifact"
        elif "enchantment" in search_clause:
            tutor_target = "enchantment"
        elif "instant" in search_clause or "sorcery" in search_clause:
            tutor_target = "instant_sorcery"

        if (
            has_x
            and tutor_target == "creature"
            and "onto the battlefield" in no_reminder_oracle
            and is_instant_or_sorcery
        ):
            is_x_creature_tutor_to_bf = True
            x_tutor_green_only = "green creature card" in search_clause
            x_tutor_can_from_gy = "graveyard" in no_reminder_oracle

        sac_in_tutor_line = any(
            "sacrifice" in ln and "search your library" in ln
            for ln in no_reminder_oracle.splitlines()
        )
        if (
            tutor_target != "none"
            and not is_instant_or_sorcery
            and not is_land
            and sac_creature_tutor_cost_life == 0
            and sac_in_tutor_line
        ):
            act_t_m = re.search(r"\{(\d+)\}\s*,\s*\{t\}[^\n:]*sacrifice[^\n:]*:\s*search your library", no_reminder_oracle) or re.search(
                r"\{(\d+)\}[^:\n]*sacrifice[^\n:]*:\s*search your library", no_reminder_oracle
            )
            activated_tutor_cost = int(act_t_m.group(1)) if act_t_m else 1

    spell_requires_creature_sac = (
        is_instant_or_sorcery
        and "as an additional cost to cast this spell, sacrifice a creature" in no_reminder_oracle
        and pod_tutor_delta == 0
        and sac_spell_draw == 0
        and not ritual_requires_creature_sac
    )

    # Voltron buffs & +1/+1 counter growth
    voltron_buff = 0
    if not is_instant_or_sorcery and not is_land and (
        "Equipment" in front_type
        or ("Aura" in front_type and "enchant creature" in oracle_low)
        or "Background" in front_type
    ):
        v_m = re.search(r"gets \+(\d+)/\+\d+", oracle_low)
        if v_m:
            voltron_buff = int(v_m.group(1))
        if "double strike" in oracle_low or "commander creatures you own" in oracle_low:
            voltron_buff = max(2, voltron_buff + (2 if "double strike" in oracle_low else 0))

    counter_growth_per_turn = (
        1
        if (
            not is_instant_or_sorcery
            and not is_land
            and ("+1/+1 counter" in oracle_low or "proliferate" in oracle_low)
            and ("whenever" in oracle_low or "at the beginning of" in oracle_low)
        )
        else 0
    )

    is_perm = not is_instant_or_sorcery and not is_land
    oracle_ast = parse_oracle_clauses(front_oracle, type_line=front_type)
    pay_life_clauses = [cl for cl in oracle_ast.clauses if cl.effect == "pay_life_draw"] if is_perm else []
    if pay_life_clauses:
        best_pld = max(pay_life_clauses, key=lambda cl: (cl.quantity.base, -cl.cost_mana, -cl.cost_life))
        activated_pay_life_draw_cost = best_pld.cost_life
        activated_pay_life_draw_count = best_pld.quantity.base
        activated_pay_life_draw_mana = best_pld.cost_mana
    else:
        activated_pay_life_draw_cost = 0
        activated_pay_life_draw_count = 0
        activated_pay_life_draw_mana = 0
    extra_beginning_phase = is_perm and any(
        cl.effect == "extra_phase" and cl.scope == "beginning" for cl in oracle_ast.clauses
    )
    ast_extra_upkeep = is_perm and any(
        cl.effect == "extra_phase" and cl.scope == "upkeep" for cl in oracle_ast.clauses
    )
    ast_extra_combat = (not is_land) and any(
        cl.effect == "extra_phase" and cl.scope == "combat" and cl.cost_mana == 0
        for cl in oracle_ast.clauses
    )
    ast_activated_extra_combat_cost = (
        max(
            (
                cl.cost_mana
                for cl in oracle_ast.clauses
                if cl.effect == "extra_phase" and cl.scope == "combat" and cl.cost_mana > 0
            ),
            default=0,
        )
        if is_perm
        else 0
    )
    ast_draw_multiplier = oracle_ast.modifiers.draw_multiplier if is_perm else 1
    ast_damage_multiplier = (
        max(
            [
                oracle_ast.modifiers.damage_multiplier,
                *(cl.quantity.base for cl in oracle_ast.clauses if cl.effect == "damage_multiplier"),
            ]
        )
        if is_perm
        else 1
    )
    ast_cast_trigger_multiplier = oracle_ast.modifiers.cast_trigger_multiplier if is_perm else 1
    ast_etb_ping = (
        max(
            (
                cl.quantity.base
                for cl in oracle_ast.clauses
                if cl.trigger == "etb"
                and cl.effect == "damage_each_opp"
                and cl.scope != "artifact_you_control"
            ),
            default=0,
        )
        if is_perm and not is_devotion_drain and drain_on_event == 0
        else 0
    )
    ast_artifact_etb_ping = (
        max(
            (
                cl.quantity.base
                for cl in oracle_ast.clauses
                if cl.trigger == "etb"
                and cl.effect == "damage_each_opp"
                and cl.scope == "artifact_you_control"
            ),
            default=0,
        )
        if is_perm and drain_on_event == 0
        else 0
    )
    ast_spell_cast_ping = (
        max(
            (
                cl.quantity.base
                for cl in oracle_ast.clauses
                if cl.trigger == "cast" and cl.effect == "damage_each_opp"
            ),
            default=0,
        )
        if is_perm and drain_on_event == 0
        else 0
    )
    ast_spell_cast_ping_noncreature = is_perm and any(
        cl.trigger == "cast" and cl.effect == "damage_each_opp" and cl.scope == "noncreature"
        for cl in oracle_ast.clauses
    )
    topdeck_clauses = [cl for cl in oracle_ast.clauses if cl.effect == "cast_from_top"]
    ast_topdeck_scope: Literal[
        "none", "any", "creature", "artifact", "instant_sorcery", "land"
    ] = (
        topdeck_clauses[0].scope  # type: ignore[assignment]
        if (is_perm and not is_topdeck_engine and topdeck_clauses)
        else "none"
    )
    ast_pillowfort = (
        is_perm
        and not is_stax_piece
        and any(cl.effect == "pillowfort_tax" for cl in oracle_ast.clauses)
    )
    ast_repeatable_edict = is_perm and any(
        cl.effect == "forced_edict" and cl.trigger in ("dies", "upkeep")
        for cl in oracle_ast.clauses
    )
    if (
        not is_interaction
        and not is_wincon
        and any(cl.effect == "forced_edict" for cl in oracle_ast.clauses)
    ):
        is_interaction = True
        interaction_kind = (
            "board_wipe"
            if ("thirteen or more" in oracle_low or ast_repeatable_edict)
            else "spot_removal"
        )
    ast_board_protection = (
        is_perm
        and not grants_creature_shroud_hexproof
        and not grants_protection_or_silence
        and any(cl.effect == "board_protection" for cl in oracle_ast.clauses)
    )
    ast_opp_max_hand_reduction = (
        max(
            (cl.quantity.base for cl in oracle_ast.clauses if cl.effect == "opp_hand_size_mod"),
            default=0,
        )
        if is_perm
        else 0
    )
    opp_disc_each_cls = [
        cl for cl in oracle_ast.clauses if cl.effect == "opp_discard" and cl.scope == "each_opponent"
    ] if not is_land else []
    opp_disc_tgt_cls = [
        cl for cl in oracle_ast.clauses if cl.effect == "opp_discard" and cl.scope == "target_opponent"
    ] if not is_land else []
    ast_opp_discard_each = max((cl.quantity.base for cl in opp_disc_each_cls), default=0)
    ast_opp_discard_target = max((cl.quantity.base for cl in opp_disc_tgt_cls), default=0)
    all_disc_cls = opp_disc_each_cls + opp_disc_tgt_cls
    ast_opp_discard_trigger = (
        max(all_disc_cls, key=lambda cl: (1 if cl.scope == "each_opponent" else 0, cl.quantity.base)).trigger
        if all_disc_cls
        else ""
    )
    ast_opp_extra_draw_lock = is_perm and any(
        cl.effect == "opp_draw_limit" for cl in oracle_ast.clauses
    )
    hand_lock_stax = is_perm and (
        ast_opp_max_hand_reduction >= 5
        or (ast_opp_discard_each >= 7 and ast_opp_discard_trigger == "end_step")
    )

    # First-principles lethal / combat penetration / combo conversion tags
    has_haste = (not is_land and not is_instant_or_sorcery) and (
        "haste" in keywords
        or bool(re.search(r"(?:^|[\n,])\s*haste\b", no_reminder_oracle))
    )
    has_trample = (not is_land and not is_instant_or_sorcery) and (
        "trample" in keywords
        or bool(re.search(r"(?:^|[\n,])\s*trample\b", no_reminder_oracle))
    )
    tokens_have_haste = (not is_land) and (
        "token with haste" in no_reminder_oracle
        or "tokens with haste" in no_reminder_oracle
        or (creates_tokens_on_cast > 0 and "gain haste until end of turn" in no_reminder_oracle)
    )
    grants_team_haste_until_eot = (not is_land) and bool(
        re.search(
            r"(?:creatures|humans|[a-z]+s) you control (?:get [^\n.]* and )?gain haste until end of turn",
            no_reminder_oracle,
        )
    )
    has_x_mana = "{X}" in (mana_cost or "").upper()
    is_x_team_overrun = (
        has_x_mana and "creatures you control get +x/+x" in no_reminder_oracle
    )
    if is_x_team_overrun:
        is_wincon = True
    has_extort = is_perm and (
        "extort" in keywords or bool(re.search(r"\bextort\b", oracle_low))
    )
    opponents_creatures_enter_tapped = is_perm and (
        "creatures your opponents control enter tapped" in no_reminder_oracle
        or "artifacts and creatures your opponents control enter tapped" in no_reminder_oracle
    )
    is_storm_lifegain_reservoir = is_perm and (
        "whenever you cast a spell, you gain 1 life for each spell you've cast this turn"
        in no_reminder_oracle
        and "pay 50 life" in no_reminder_oracle
    )
    bounces_perm_on_spell_cast = is_perm and (
        "whenever you cast a spell" in no_reminder_oracle
        and "return target" in no_reminder_oracle
        and "permanent" in no_reminder_oracle
        and "to its owner's hand" in no_reminder_oracle
    )
    returns_inst_sorc_from_gy = False
    returns_inst_sorc_from_gy_extra_cost = 0
    if is_perm and "return target instant or sorcery" in no_reminder_oracle and "from your graveyard to your hand" in no_reminder_oracle:
        returns_inst_sorc_from_gy = True
        m_lvl = re.search(r"((?:\{[^}]+\})+):\s*level\s*2", no_reminder_oracle)
        if m_lvl:
            lvl_cost = 0
            for sym in re.findall(r"\{([^}]+)\}", m_lvl.group(1)):
                lvl_cost += int(sym) if sym.isdigit() else 1
            returns_inst_sorc_from_gy_extra_cost = lvl_cost
    colored_mana_self_damage = 0
    if ("Artifact" in card_types) and not is_land:
        if re.search(
            r"add \{[wubrg]\}.*?(?:deals \d+ damage to you|you lose \d+ life)|"
            r"pay \d+ life[^:]*:\s*add one mana of any color",
            no_reminder_oracle,
        ):
            colored_mana_self_damage = 1
    grants_team_unblockable = is_perm and (
        "creatures you control can't be blocked" in no_reminder_oracle
        or "creatures you control have protection from the chosen card type" in no_reminder_oracle
    )
    halves_opp_blockers = is_perm and (
        "your opponents can't block with creatures with even mana values" in no_reminder_oracle
    )
    has_mandatory_end_step_draw = (
        end_step_draw > 0 and "you may" not in no_reminder_oracle
    )
    x_cost_multiplier = max(1, (mana_cost or "").upper().count("{X}"))
    x_damage_each_opp_mult = 0
    if has_x_mana:
        if "five times x damage to each of up to x targets" in no_reminder_oracle:
            x_damage_each_opp_mult = 5
        elif "repeat the following process x times. each opponent loses 3 life" in no_reminder_oracle:
            x_damage_each_opp_mult = 3
        elif "each opponent loses twice x life" in no_reminder_oracle:
            x_damage_each_opp_mult = 2
        elif (
            "each opponent loses x life" in no_reminder_oracle
            or "deals x damage to each opponent" in no_reminder_oracle
            or "deals x damage to each of" in no_reminder_oracle
        ):
            x_damage_each_opp_mult = 1

    ast_counter_next_main_mana_mode: Literal["none", "colorless", "any"] = "none"
    ast_counter_treasures_per_mv = False
    ast_counter_tokens_per_mv = False
    for cl in oracle_ast.clauses:
        if cl.trigger == "next_main_phase" and cl.effect == "mana_or_treasure" and cl.quantity.per == "countered_spell_mv":
            ast_counter_next_main_mana_mode = "any" if cl.scope == "any_color_mana" else "colorless"
        elif (
            is_interaction
            and interaction_kind in ("any_counter", "noncreature_counter")
            and cl.effect == "mana_or_treasure"
            and cl.scope == "treasure"
            and cl.quantity.per == "countered_spell_mv"
        ):
            ast_counter_treasures_per_mv = True
        elif (
            is_interaction
            and interaction_kind in ("any_counter", "noncreature_counter")
            and cl.effect == "create_tokens"
            and cl.quantity.per == "countered_spell_mv"
        ):
            ast_counter_tokens_per_mv = True

    x_targets_up_to_x = has_x_mana and "up to x target" in no_reminder_oracle
    x_damage_max_opponents = 3
    if x_damage_each_opp_mult > 0:
        if "up to two target" in no_reminder_oracle:
            x_damage_max_opponents = 2
        elif (
            ("target opponent" in no_reminder_oracle or "target player" in no_reminder_oracle)
            and "each" not in no_reminder_oracle
        ):
            x_damage_max_opponents = 1

    has_x_surge = False
    surge_x_multiplier = 1
    surge_generic_mana = 0
    surge_colored_pips = 0
    surge_m = re.search(r"\bsurge\s+((?:\{[^}]+\})+)", front_oracle, flags=re.IGNORECASE)
    if surge_m and "{X}" in surge_m.group(1).upper():
        has_x_surge = True
        s_cost_str = surge_m.group(1)
        surge_x_multiplier = max(1, s_cost_str.upper().count("{X}"))
        surge_generic_mana, surge_colored_pips, _, _ = parse_mana_cost(s_cost_str)

    is_legendary_sorcery = "Legendary" in front_type and is_instant_or_sorcery
    has_x_draw = (
        has_x_mana
        and is_instant_or_sorcery
        and not draws_commander_cmc
        and bool(re.search(r"\b(?:target player\s+|you\s+)?draws?\s+x\s+cards?\b", no_reminder_oracle))
    )
    x_draw_discards = 0
    if has_x_draw:
        if "then discard two cards" in no_reminder_oracle:
            x_draw_discards = 2
        elif "then discard a card" in no_reminder_oracle:
            x_draw_discards = 1

    x_ten_untaps_lands = 0
    if has_x_mana and "if x is 10 or more" in no_reminder_oracle:
        x10_m = re.search(r"untap up to (one|two|three|four|five|\d+) lands?", no_reminder_oracle)
        if x10_m:
            x_ten_untaps_lands = _parse_word_or_int(x10_m.group(1))

    spawns_x_mv_token_on_noncreature = (
        is_perm
        and "whenever you cast a noncreature spell" in no_reminder_oracle
        and "create an x/x" in no_reminder_oracle
        and "mana value" in no_reminder_oracle
    )

    ast_ritual_per: Literal[
        "none", "creatures_you_control", "tokens", "artifacts", "lands", "graveyard_cards"
    ] = "none"
    ast_ritual_base = 0
    if is_instant_or_sorcery and ritual_net_mana == 0 and "add " in no_reminder_oracle:
        for cl in oracle_ast.clauses:
            if cl.effect == "mana_or_treasure" and cl.quantity.per in (
                "creatures_you_control",
                "tokens",
                "artifacts",
                "lands",
                "graveyard_cards",
            ):
                ast_ritual_per = cl.quantity.per  # type: ignore[assignment]
                ast_ritual_base = max(1, cl.quantity.base)
                break

    untaps_all_lands = is_instant_or_sorcery and any(
        cl.effect == "untap_all" and cl.scope == "lands" for cl in oracle_ast.clauses
    )
    mass_team_copy_until_eot = is_instant_or_sorcery and any(
        cl.effect == "mass_team_copy_eot" for cl in oracle_ast.clauses
    )
    if mass_team_copy_until_eot:
        is_wincon = True

    copy_token_nonlegendary = creates_temp_copy_token and "isn't legendary" in no_reminder_oracle
    copy_token_kicker_cost = 0
    copy_token_kicker_count = 1
    if creates_temp_copy_token:
        kick_m = re.search(r"\bkicker\s+((?:\{[^}]+\})+)", front_oracle, flags=re.IGNORECASE)
        if kick_m:
            g_k, c_k, _, _ = parse_mana_cost(kick_m.group(1))
            copy_token_kicker_cost = g_k + c_k
            kc_m = re.search(
                r"if this spell was kicked,\s*create (two|three|four|five|\d+) of those tokens instead",
                no_reminder_oracle,
            )
            if kc_m:
                copy_token_kicker_count = _parse_word_or_int(kc_m.group(1))

    has_rebound = is_instant_or_sorcery and (
        "rebound" in keywords or bool(re.search(r"(?:^|\n)rebound\b", no_reminder_oracle))
    )
    grants_turn_inst_sorc_flashback = is_instant_or_sorcery and any(
        cl.effect == "grant_gy_flashback" for cl in oracle_ast.clauses
    )
    modal_both_with_commander = (
        is_instant_or_sorcery
        and "if you control a commander as you cast this spell, you may choose both instead"
        in no_reminder_oracle
    )

    class_level2_cost = 0
    if is_perm and grants_creatures_tap_mana and "level 2" in no_reminder_oracle:
        if no_reminder_oracle.find("level 2") < no_reminder_oracle.find("creatures you control have"):
            m_l2 = re.search(r"((?:\{[^}]+\})+):\s*level\s*2", no_reminder_oracle)
            if m_l2:
                g_l2, c_l2, _, _ = parse_mana_cost(m_l2.group(1))
                class_level2_cost = g_l2 + c_l2

    storm_spell_burn_each_opp = is_perm and any(
        cl.effect == "storm_spell_damage" for cl in oracle_ast.clauses
    )
    class_level3_cost = 0
    if storm_spell_burn_each_opp and "level 3" in no_reminder_oracle:
        m_l3 = re.search(r"((?:\{[^}]+\})+):\s*level\s*3", no_reminder_oracle)
        if m_l3:
            g_l3, c_l3, _, _ = parse_mana_cost(m_l3.group(1))
            class_level3_cost = g_l3 + c_l3

    counter_max_target_cmc = 99
    if is_interaction and interaction_kind in ("any_counter", "noncreature_counter"):
        if "mana value 1" in no_reminder_oracle and "or less" not in no_reminder_oracle:
            counter_max_target_cmc = 1
        elif "mana value 2 or less" in no_reminder_oracle:
            counter_max_target_cmc = 2
        elif "mana value 3 or less" in no_reminder_oracle:
            counter_max_target_cmc = 3

    counter_soft_tax = 0
    if is_interaction and interaction_kind in ("any_counter", "noncreature_counter"):
        m_tax = re.search(r"unless its controller pays \{(\d+)\}", no_reminder_oracle)
        if m_tax:
            counter_soft_tax = int(m_tax.group(1))
        elif "flusterstorm" in no_reminder_oracle or "unless its controller pays {1}" in no_reminder_oracle:
            counter_soft_tax = 1

    opp_draw_ping_damage = 0
    if is_perm and "whenever an opponent draws a card" in no_reminder_oracle:
        m_dp = re.search(r"(?:deals (\d+) damage|loses (\d+) life)", no_reminder_oracle)
        if m_dp:
            opp_draw_ping_damage = int(m_dp.group(1) or m_dp.group(2))

    cant_be_countered = "this spell can't be countered" in no_reminder_oracle
    is_storm_opp_mill = (
        ("storm" in keywords or bool(re.search(r"(?:^|\n)storm\b", no_reminder_oracle)))
        and ("target player mills" in no_reminder_oracle or "each opponent mills" in no_reminder_oracle)
    )
    is_perm_etb_opp_mill = (
        is_perm
        and "whenever another permanent" in no_reminder_oracle
        and "enters" in no_reminder_oracle
        and "each opponent mills" in no_reminder_oracle
    )
    is_tap_opp_mill_artifact = (
        ("Artifact" in card_types)
        and not is_land
        and "{t}: target player mills" in no_reminder_oracle
    )
    sac_return_gy_card_cost = 0
    if ("Artifact" in card_types) and not is_land and "return target card from your graveyard to your hand" in no_reminder_oracle:
        m_sr = re.search(r"\{(\d+)\}[^:\n]*sacrifice[^:\n]*:\s*return target card from your graveyard to your hand", no_reminder_oracle)
        if m_sr:
            sac_return_gy_card_cost = int(m_sr.group(1))
    is_x_target_draw_shuffle = (
        has_x_mana
        and "target player draws x cards" in no_reminder_oracle
        and "shuffle" in no_reminder_oracle
    )
    steals_opp_library_card = (
        "search target opponent's library for a card and exile it face down" in no_reminder_oracle
    )
    casts_opp_graveyards = (
        "exile all opponents' graveyards" in no_reminder_oracle
        and "cast spells from among those cards" in no_reminder_oracle
    )
    if is_perm and cost_reducer_amount == 0 and not token_spell_cost_reduction:
        cr_clauses = [cl for cl in oracle_ast.clauses if cl.effect == "cost_reduction"]
        if cr_clauses:
            cost_reducer_amount = cr_clauses[0].quantity.base
            cost_reducer_scope = cr_clauses[0].scope  # type: ignore[assignment]
    ast_dies_drain = (
        max(
            (
                cl.quantity.base
                for cl in oracle_ast.clauses
                if cl.trigger == "dies" and cl.effect == "drain_each_opp"
            ),
            default=0,
        )
        if is_perm and dies_drain == 0
        else 0
    )
    ast_sac_outlet_value = (
        sum(1 for cl in oracle_ast.clauses if cl.trigger == "sacrifice")
        if is_perm and is_mana_altar == 0 and sac_spell_draw == 0
        else 0
    )
    ast_blink_value = (
        sum(1 for cl in oracle_ast.clauses if cl.effect == "blink_flicker")
        if not is_land and flicker_per_turn == 0
        else 0
    )
    ast_voltron_buff = (
        min(
            4,
            sum(
                cl.quantity.base
                for cl in oracle_ast.clauses
                if cl.effect == "voltron_buff"
            ),
        )
        if is_perm and voltron_buff == 0 and lord_power_bonus == 0
        else 0
    )
    ast_token_multiplier = oracle_ast.modifiers.token_multiplier if is_perm else 1
    ast_counter_multiplier = oracle_ast.modifiers.counter_multiplier if is_perm else 1
    ast_counter_additive = oracle_ast.modifiers.counter_additive if is_perm else 0
    ast_etb_multiplier = (
        oracle_ast.modifiers.etb_trigger_multiplier
        if is_perm and etb_multiplier <= 1
        else 1
    )
    ast_dies_multiplier = oracle_ast.modifiers.dies_trigger_multiplier if is_perm else 1

    return CardProfile(
        name=name,
        cmc=cmc,
        power=power,
        generic_mana=generic,
        colored_pips=colored,
        pip_counts=pip_counts,
        has_x_cost=has_x,
        is_commander=is_commander,
        game_changer=game_changer,
        game_changer_category=game_changer_category,
        is_land=is_land,
        is_mdfc_land=is_mdfc_land,
        is_basic=is_basic,
        is_creature=is_creature,
        is_planeswalker=is_planeswalker,
        starting_loyalty=starting_loyalty,
        pw_plus_loyalty=pw_plus_loyalty,
        pw_plus_draw=pw_plus_draw,
        pw_tucks_from_hand=pw_tucks_from_hand,
        pw_plus_tokens=pw_plus_tokens,
        pw_polymorph_cost=pw_polymorph_cost,
        is_boss_planeswalker=is_boss_planeswalker,
        is_polymorph_spell=is_polymorph_spell,
        is_single_target_polymorph=is_single_target_polymorph,
        activated_polymorph_cost=activated_polymorph_cost,
        polymorph_hits_count=polymorph_hits_count,
        polymorph_allows_artifact=polymorph_allows_artifact,
        polymorph_allows_planeswalker=polymorph_allows_planeswalker,
        is_instant_or_sorcery=is_instant_or_sorcery,
        is_spell_fuel=is_instant_or_sorcery or is_fetchland or saga_artifact_tutor,
        has_flash_or_instant=has_flash_or_instant,
        has_evasion=has_evasion,
        free_with_commander=free_with_commander,
        grants_flash=grants_flash,
        opp_turn_cost_reduction=opp_turn_cost_reduction,
        basic_types=basic_types,
        produced_mana=produced,
        is_fetchland=is_fetchland,
        surveil_land=surveil_land,
        basic_scaling_land_type=basic_scaling_land_type,
        basic_scaling_land_cost=basic_scaling_land_cost,
        land_sac_ramp_cost=land_sac_ramp_cost,
        land_sac_ramp_count=land_sac_ramp_count,
        land_sac_ramp_basic_only=land_sac_ramp_basic_only,
        etb_tapped=etb_tapped,
        requires_swamp_for_color=requires_swamp_for_color,
        is_filter_land=is_filter_land,
        is_signet_filter_land=is_signet_filter_land,
        is_cabal_coffers=is_cabal_coffers,
        is_urborg=is_urborg,
        is_yavimaya=is_yavimaya,
        is_dork=is_dork,
        is_bloom_tender=is_bloom_tender,
        is_deathrite=is_deathrite,
        is_arbor_elf=is_arbor_elf,
        dork_mana=dork_mana,
        nonland_mana_bonus=nonland_mana_bonus,
        tap_creature_for_mana=tap_creature_for_mana,
        spawns_artifact_tokens_on_opp_cast=spawns_artifact_tokens_on_opp_cast,
        tap_two_artifacts_for_mana=tap_two_artifacts_for_mana,
        storm_mana_on_cast=storm_mana_on_cast,
        etb_untaps_lands=etb_untaps_lands,
        untaps_power_lands=untaps_power_lands,
        bonus_treasure_amount=bonus_treasure_amount,
        is_land_aura=is_land_aura,
        rock_net_mana=rock_net_mana,
        rock_burst_mana=rock_burst_mana,
        rock_mv=rock_mv,
        mox_pitch_type=mox_pitch_type,
        mox_metalcraft=mox_metalcraft,
        mox_requires_legendary=mox_requires_legendary,
        off_turn_spell_tax=off_turn_spell_tax,
        activated_wishclaw_tutor=activated_wishclaw_tutor,
        discards_random_on_cast=discards_random_on_cast,
        has_bargain_free_cast_4=has_bargain_free_cast_4,
        is_spirit_guide=is_spirit_guide,
        ritual_requires_creature_sac=ritual_requires_creature_sac,
        ritual_scales_sac_cmc=ritual_scales_sac_cmc,
        ritual_threshold_bonus=ritual_threshold_bonus,
        spell_requires_creature_sac=spell_requires_creature_sac,
        artifact_ramp_cost=artifact_ramp_cost,
        artifact_ramp_count=artifact_ramp_count,
        land_ramp_count=land_ramp_count,
        land_ramp_untapped=land_ramp_untapped,
        land_ramp_sacrifices_land=land_ramp_sac,
        land_ramp_basic_only=land_ramp_basic_only,
        has_delve=has_delve,
        self_mill=self_mill,
        etb_self_mill=etb_self_mill,
        recurring_self_mill=recurring_self_mill,
        combat_self_mill=combat_self_mill,
        is_dredge=is_dredge,
        grants_gy_permanent_retrace=grants_gy_permanent_retrace,
        has_free_discard_outlet=has_free_discard_outlet,
        is_looter_engine=is_looter_engine,
        etb_when_milled=etb_when_milled,
        drain_when_milled=drain_when_milled,
        shuffles_gy_when_milled=shuffles_gy_when_milled,
        gy_return_on_landfall=gy_return_on_landfall,
        gy_return_on_gy_creature=gy_return_on_gy_creature,
        gy_return_on_lifegain=gy_return_on_lifegain,
        flashback_sac_creatures=flashback_sac_creatures,
        gy_exile_cards_cost=gy_exile_cards_cost,
        sac_unless_escaped=sac_unless_escaped,
        etb_or_attack_hand_land_drop=etb_or_attack_hand_land_drop,
        etb_or_attack_lifegain=etb_or_attack_lifegain,
        crew_power=crew_power,
        mill_puts_lands_to_bf=mill_puts_lands_to_bf,
        mill_creature_token=mill_creature_token,
        mill_trigger_once_per_turn=mill_trigger_once_per_turn,
        mill_land_token_once_per_turn=mill_land_token_once_per_turn,
        mill_drain_card_types=mill_drain_card_types,
        mill_nonland_counters=mill_nonland_counters,
        gy_creature_ping=gy_creature_ping,
        gy_creature_leave_ping=gy_creature_leave_ping,
        etb_gy_land_to_bf=etb_gy_land_to_bf,
        attack_gy_land_to_bf=attack_gy_land_to_bf,
        tokens_tap_for_mana=tokens_tap_for_mana,
        leave_gy_tokens=leave_gy_tokens,
        leave_gy_creature_only=leave_gy_creature_only,
        leave_gy_investigate=leave_gy_investigate,
        leave_gy_counters=leave_gy_counters,
        landcycling_cost=landcycling_cost,
        landcycling_type=landcycling_type,
        draw_burst=draw_burst,
        draw_greatest_power=draw_greatest_power,
        draw_per_creature=draw_per_creature,
        tap_draw_if_token_created=tap_draw_if_token_created,
        token_enter_once_per_turn_draw=token_enter_once_per_turn_draw,
        tucks_hand_to_top=tucks_hand_to_top,
        wheel_mode=wheel_mode,
        wheel_shuffles_gy=wheel_shuffles_gy,
        topdeck_swap_cost=topdeck_swap_cost,
        untaps_lands=untaps_lands,
        draw_engine=draw_engine,
        end_step_draw=end_step_draw,
        combat_draw_engine=combat_draw_engine,
        combat_draw_per_opponent=combat_draw_per_opponent,
        growing_tap_draw=growing_tap_draw,
        etb_turn_protection=etb_turn_protection,
        pay_life_end_step_draw=pay_life_end_step_draw,
        activated_pay_life_draw_cost=activated_pay_life_draw_cost,
        activated_pay_life_draw_count=activated_pay_life_draw_count,
        activated_pay_life_draw_mana=activated_pay_life_draw_mana,
        has_lifelink=has_lifelink,
        extra_beginning_phase=extra_beginning_phase,
        surveil_on_noncreature_cast=surveil_on_noncreature_cast,
        grants_turn_gy_play=grants_turn_gy_play,
        casts_from_opp_gy=casts_from_opp_gy,
        combat_casts_gy_artifact=combat_casts_gy_artifact,
        flash_draw_engine=flash_draw_engine,
        cantrip=cantrip,
        tasigur_cost_reducer=tasigur_cost_reducer,
        activated_sink_cost=activated_sink_cost,
        sink_returns_gy_nonland=sink_returns_gy_nonland,
        sink_draws_or_ramps=sink_draws_or_ramps,
        activated_look_top_creature_cost=activated_look_top_creature_cost,
        activated_look_top_count=activated_look_top_count,
        repeatable_bf_tutor_cost=repeatable_bf_tutor_cost,
        repeatable_bf_tutor_legendary=repeatable_bf_tutor_legendary,
        is_changeling=is_changeling,
        tap_subtype_treasure=tap_subtype_treasure,
        sac_treasures_bf_tutor_cost=sac_treasures_bf_tutor_cost,
        untaps_artifact_with_two_artifacts=untaps_artifact_with_two_artifacts,
        spawns_tokens_on_opp_cast=spawns_tokens_on_opp_cast,
        spawns_tokens_on_spell=spawns_tokens_on_spell,
        creates_tokens_on_cast=creates_tokens_on_cast,
        has_x_tokens=has_x_tokens,
        combat_tokens=combat_tokens,
        mobilize_tokens=mobilize_tokens,
        prevents_token_sacrifice=prevents_token_sacrifice,
        scales_tokens_per_attacking_subtype=scales_tokens_per_attacking_subtype,
        spawned_token_is_artifact=spawned_token_is_artifact,
        spawned_token_power=spawned_token_power,
        upkeep_tokens=upkeep_tokens,
        each_upkeep_tokens=each_upkeep_tokens,
        combat_populate=combat_populate,
        activated_populate_cost=activated_populate_cost,
        activated_populate_taps=activated_populate_taps,
        activated_x_life_token_cost=activated_x_life_token_cost,
        spell_populates=spell_populates,
        has_x_populate=has_x_populate,
        doubles_tokens_on_cast=doubles_tokens_on_cast,
        populates_on_noncreature_cast=populates_on_noncreature_cast,
        lifegain_on_creature_etb=lifegain_on_creature_etb,
        end_step_lifegain_token_power=end_step_lifegain_token_power,
        end_step_lifegain_token_each=end_step_lifegain_token_each,
        end_step_copy_created_if_ascend=end_step_copy_created_if_ascend,
        lord_power_bonus=lord_power_bonus,
        opp_board_debuff=opp_board_debuff,
        is_anthem_finisher=is_anthem_finisher,
        grants_creatures_tap_mana=grants_creatures_tap_mana,
        attack_charge_mana_per_attacker=attack_charge_mana_per_attacker,
        drain_on_event=drain_on_event,
        untap_multiplier=untap_multiplier,
        creature_untap_multiplier=creature_untap_multiplier,
        equipped_each_combat_untap=equipped_each_combat_untap,
        grants_activated_ability_haste=grants_activated_ability_haste,
        tap_untap_creature_cost=tap_untap_creature_cost,
        pod_tutor_delta=pod_tutor_delta,
        pod_exact_mv=pod_exact_mv,
        is_repeatable_pod=is_repeatable_pod,
        is_reanimate=is_reanimate,
        reanimate_lose_mv_life=reanimate_lose_mv_life,
        reanimate_max_cmc=reanimate_max_cmc,
        reanimate_nonlegendary_only=reanimate_nonlegendary_only,
        reanimate_allows_noncreature=reanimate_allows_noncreature,
        reanimate_copies_from_gy=reanimate_copies_from_gy,
        is_recursion=is_recursion,
        clone_scope=clone_scope,
        creates_temp_copy_token=creates_temp_copy_token,
        flicker_on_noncreature_cast=flicker_on_noncreature_cast,
        exiles_gy_for_abilities=exiles_gy_for_abilities,
        copies_creature_abilities=copies_creature_abilities,
        sac_for_silence=sac_for_silence,
        is_interaction=is_interaction,
        interaction_kind=interaction_kind,
        is_free_interaction=is_free_interaction,
        buyback_cost=buyback_cost,
        buyback_colored_pips=buyback_colored_pips,
        x_counter_min_x=x_counter_min_x,
        grants_protection_or_silence=grants_protection_or_silence,
        grants_creature_shroud_hexproof=grants_creature_shroud_hexproof,
        makes_uncounterable=makes_uncounterable,
        uncounterable_creatures_only=uncounterable_creatures_only,
        uncounterable_legendary_only=uncounterable_legendary_only,
        has_pw_combat_tax=has_pw_combat_tax,
        is_stax_piece=is_stax_piece,
        hand_lock_stax=hand_lock_stax,
        auto_counter_per_turn=auto_counter_per_turn,
        copies_own_spells=copies_own_spells,
        opp_cast_restriction_stax=opp_cast_restriction_stax,
        blocks_even_mv_spells=blocks_even_mv_spells,
        has_chosen_type_protection=has_chosen_type_protection,
        has_intrinsic_self_protection=has_intrinsic_self_protection,
        free_pitch_requires_card=free_pitch_requires_card,
        free_pitch_off_turn_only=free_pitch_off_turn_only,
        free_trap_zero_cost=free_trap_zero_cost,
        phyrexian_free_life_cost=phyrexian_free_life_cost,
        channel_bounce_creature_cost=channel_bounce_creature_cost,
        channel_destroy_art_ench_cost=channel_destroy_art_ench_cost,
        is_bounce_removal=is_bounce_removal,
        is_exile_removal=is_exile_removal,
        is_creature_theft_etb=is_creature_theft_etb,
        tucks_from_hand_to_top=tucks_from_hand_to_top,
        is_wheel_draw=is_wheel_draw,
        exile_heals_power=exile_heals_power,
        is_burden_draw_ring=is_burden_draw_ring,
        is_parasitic_draw=is_parasitic_draw,
        is_parasitic_treasure=is_parasitic_treasure,
        is_ad_nauseam=is_ad_nauseam,
        life_cost_on_cast=life_cost_on_cast,
        life_cost_per_turn=life_cost_per_turn,
        combo_tags=combo_tags,
        is_wincon=is_wincon,
        is_boss_creature=is_boss_creature,
        color_identity=color_identity,
        has_explicit_ci=has_explicit_ci,
        card_colors=card_colors,
        card_types=card_types,
        subtypes=subtypes,
        is_legendary=is_legendary,
        has_vigilance=has_vigilance,
        allows_multiples=allows_multiples,
        is_mass_land_denial=is_mass_land_denial,
        is_extra_turn=is_extra_turn,
        has_partner_or_background=has_partner_or_background,
        has_eminence=has_eminence,
        cmdr_cheat_cost=cmdr_cheat_cost,
        has_convoke=has_convoke,
        has_affinity_artifacts=has_affinity_artifacts,
        affinity_types=affinity_types,
        grants_affinity_artifacts_scope=grants_affinity_artifacts_scope,
        has_improvise=has_improvise,
        grants_improvise_nonartifact=grants_improvise_nonartifact,
        has_undaunted=has_undaunted,
        spawned_token_colors=spawned_token_colors,
        spawned_token_subtypes=spawned_token_subtypes,
        alt_free_pitch=alt_free_pitch,
        cost_reducer_amount=cost_reducer_amount,
        cost_reducer_scope=cost_reducer_scope,
        token_spell_cost_reduction=token_spell_cost_reduction,
        has_adventure=has_adventure,
        adventure_cmc=adventure_cmc,
        adventure_draw=adventure_draw,
        has_graveyard_cast=has_graveyard_cast,
        gy_cast_cost=gy_cast_cost,
        has_cascade=has_cascade,
        discover_limit=discover_limit,
        ritual_net_mana=ritual_net_mana,
        ritual_mana_color=_derive_add_color(produced, oracle_low) if ritual_net_mana > 0 else "C",
        burst_mana_color=_derive_add_color(produced, oracle_low) if rock_burst_mana > 0 else "C",
        counter_grants_target_treasures=counter_grants_target_treasures,
        counter_grants_target_bird=counter_grants_target_bird,
        counter_exiles_target=counter_exiles_target,
        creates_treasures_on_cast=creates_treasures_on_cast,
        recurring_treasures=recurring_treasures,
        land_mana_doubler_scope=land_mana_doubler_scope,
        turn_land_doubler_type=turn_land_doubler_type,
        upkeep_land_to_hand_type=upkeep_land_to_hand_type,
        growing_mana_per_turn=growing_mana_per_turn,
        land_mana_amount=land_mana_amount,
        is_bounceland=is_bounceland,
        requires_five_lands=requires_five_lands,
        is_cradle_land=is_cradle_land,
        is_sanctum_land=is_sanctum_land,
        is_nykthos_land=is_nykthos_land,
        is_construct_saga=is_construct_saga,
        saga_artifact_tutor=saga_artifact_tutor,
        etb_gy_spell_to_top=etb_gy_spell_to_top,
        gy_copy_permanent_cost=gy_copy_permanent_cost,
        extra_land_drops=extra_land_drops,
        can_play_lands_from_gy=can_play_lands_from_gy,
        landfall_draw=landfall_draw,
        landfall_mana_or_treasure=landfall_mana_or_treasure,
        landfall_tokens=landfall_tokens,
        impulse_draw=impulse_draw,
        recurring_impulse=recurring_impulse,
        cast_draw_scope=cast_draw_scope,
        etb_draw=etb_draw,
        etb_ramp=etb_ramp,
        etb_multiplier=etb_multiplier,
        flicker_per_turn=flicker_per_turn,
        is_skullclamp=is_skullclamp,
        is_mana_altar=is_mana_altar,
        sac_spell_draw=sac_spell_draw,
        dies_drain=dies_drain,
        dies_draw=dies_draw,
        tutor_target=tutor_target,
        tutor_to_top=tutor_to_top,
        tutor_to_gy=tutor_to_gy,
        tutor_nonlegendary_only=tutor_nonlegendary_only,
        is_pile_tutor=is_pile_tutor,
        tutor_max_cmc=tutor_max_cmc,
        transmute_cost=transmute_cost,
        is_x_creature_tutor_to_bf=is_x_creature_tutor_to_bf,
        x_tutor_green_only=x_tutor_green_only,
        x_tutor_can_from_gy=x_tutor_can_from_gy,
        activated_tutor_cost=activated_tutor_cost,
        sac_creature_tutor_cost_life=sac_creature_tutor_cost_life,
        draws_commander_cmc=draws_commander_cmc,
        is_devotion_drain=is_devotion_drain,
        devotion_drain_color=devotion_drain_color,
        is_topdeck_engine=is_topdeck_engine,
        transform_power=transform_power,
        transforms_on_board=transforms_on_board,
        has_backface_wincon=has_backface_wincon,
        voltron_buff=voltron_buff,
        counter_growth_per_turn=counter_growth_per_turn,
        ast_etb_ping=ast_etb_ping,
        ast_dies_drain=ast_dies_drain,
        ast_sac_outlet_value=ast_sac_outlet_value,
        ast_blink_value=ast_blink_value,
        ast_voltron_buff=ast_voltron_buff,
        ast_token_multiplier=ast_token_multiplier,
        ast_counter_multiplier=ast_counter_multiplier,
        ast_counter_additive=ast_counter_additive,
        ast_etb_multiplier=ast_etb_multiplier,
        ast_dies_multiplier=ast_dies_multiplier,
        ast_extra_upkeep=ast_extra_upkeep,
        ast_extra_combat=ast_extra_combat,
        ast_activated_extra_combat_cost=ast_activated_extra_combat_cost,
        ast_draw_multiplier=ast_draw_multiplier,
        ast_damage_multiplier=ast_damage_multiplier,
        ast_cast_trigger_multiplier=ast_cast_trigger_multiplier,
        ast_artifact_etb_ping=ast_artifact_etb_ping,
        ast_spell_cast_ping=ast_spell_cast_ping,
        ast_spell_cast_ping_noncreature=ast_spell_cast_ping_noncreature,
        ast_topdeck_scope=ast_topdeck_scope,
        ast_pillowfort=ast_pillowfort,
        ast_repeatable_edict=ast_repeatable_edict,
        ast_board_protection=ast_board_protection,
        ast_opp_max_hand_reduction=ast_opp_max_hand_reduction,
        ast_opp_discard_each=ast_opp_discard_each,
        ast_opp_discard_target=ast_opp_discard_target,
        ast_opp_discard_trigger=ast_opp_discard_trigger,
        ast_opp_extra_draw_lock=ast_opp_extra_draw_lock,
        ast_clause_count=len(oracle_ast.clauses),
        ast_unparsed_clauses=oracle_ast.unparsed,
        has_haste=has_haste,
        has_trample=has_trample,
        tokens_have_haste=tokens_have_haste,
        grants_team_haste_until_eot=grants_team_haste_until_eot,
        is_x_team_overrun=is_x_team_overrun,
        has_extort=has_extort,
        opponents_creatures_enter_tapped=opponents_creatures_enter_tapped,
        is_storm_lifegain_reservoir=is_storm_lifegain_reservoir,
        bounces_perm_on_spell_cast=bounces_perm_on_spell_cast,
        returns_inst_sorc_from_gy=returns_inst_sorc_from_gy,
        returns_inst_sorc_from_gy_extra_cost=returns_inst_sorc_from_gy_extra_cost,
        colored_mana_self_damage=colored_mana_self_damage,
        grants_team_unblockable=grants_team_unblockable,
        halves_opp_blockers=halves_opp_blockers,
        has_mandatory_end_step_draw=has_mandatory_end_step_draw,
        x_damage_each_opp_mult=x_damage_each_opp_mult,
        x_cost_multiplier=x_cost_multiplier,
        x_targets_up_to_x=x_targets_up_to_x,
        x_damage_max_opponents=x_damage_max_opponents,
        has_x_surge=has_x_surge,
        surge_x_multiplier=surge_x_multiplier,
        surge_generic_mana=surge_generic_mana,
        surge_colored_pips=surge_colored_pips,
        is_legendary_sorcery=is_legendary_sorcery,
        has_x_draw=has_x_draw,
        x_draw_discards=x_draw_discards,
        x_ten_untaps_lands=x_ten_untaps_lands,
        spawns_x_mv_token_on_noncreature=spawns_x_mv_token_on_noncreature,
        ast_ritual_per=ast_ritual_per,
        ast_ritual_base=ast_ritual_base,
        untaps_all_lands=untaps_all_lands,
        mass_team_copy_until_eot=mass_team_copy_until_eot,
        copy_token_nonlegendary=copy_token_nonlegendary,
        copy_token_kicker_cost=copy_token_kicker_cost,
        copy_token_kicker_count=copy_token_kicker_count,
        has_rebound=has_rebound,
        grants_turn_inst_sorc_flashback=grants_turn_inst_sorc_flashback,
        modal_both_with_commander=modal_both_with_commander,
        etb_loot=etb_loot,
        class_level2_cost=class_level2_cost,
        storm_spell_burn_each_opp=storm_spell_burn_each_opp,
        class_level3_cost=class_level3_cost,
        ast_counter_next_main_mana_mode=ast_counter_next_main_mana_mode,
        ast_counter_treasures_per_mv=ast_counter_treasures_per_mv,
        ast_counter_tokens_per_mv=ast_counter_tokens_per_mv,
        counter_max_target_cmc=counter_max_target_cmc,
        counter_soft_tax=counter_soft_tax,
        opp_draw_ping_damage=opp_draw_ping_damage,
        cant_be_countered=cant_be_countered,
        is_storm_opp_mill=is_storm_opp_mill,
        is_perm_etb_opp_mill=is_perm_etb_opp_mill,
        is_tap_opp_mill_artifact=is_tap_opp_mill_artifact,
        sac_return_gy_card_cost=sac_return_gy_card_cost,
        is_x_target_draw_shuffle=is_x_target_draw_shuffle,
        steals_opp_library_card=steals_opp_library_card,
        casts_opp_graveyards=casts_opp_graveyards,
    )
