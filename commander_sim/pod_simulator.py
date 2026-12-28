"""4-deck shared-battlefield Commander pod simulator with interactive stack priority."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import random

from pydantic import BaseModel, Field

from commander_sim.combo_models import ComboLine
from commander_sim.tagger import CardProfile


class PodDeckInput(BaseModel):
    """Single deck entering a 4-seat shared-battlefield pod simulation."""

    name: str
    commander: CardProfile
    partner_commander: CardProfile | None = None
    mainboard: list[CardProfile]
    combos: list[ComboLine] = Field(default_factory=list)


class PodSeatReport(BaseModel):
    """Aggregated performance metrics for one seat across all pod games."""

    name: str
    wins: int
    win_rate_pct: float
    combo_wins: int
    combat_wins: int
    alt_wins: int
    median_win_turn: float | None = None
    survival_pct: float
    self_losses: int
    mean_mana_drained: float
    mean_counters_cast: float
    mean_counterwars_won: float
    mean_cards_drawn: float
    mean_damage_dealt: float
    drew_bouncer_games: int = 0
    wins_when_drew_bouncer: int = 0
    win_rate_when_drew_bouncer_pct: float = 0.0
    boss_disrupted_games: int = 0
    wins_after_boss_disrupted: int = 0
    win_rate_after_boss_disrupted_pct: float = 0.0
    bricked_no_bosses_left_pct: float = 0.0


class PodSimulationReport(BaseModel):
    """Summary of a 4-deck shared-battlefield simulation run."""

    games: int
    max_turns: int
    draws: int
    median_game_length: float
    seats: list[PodSeatReport]


@dataclass(slots=True)
class _Perm:
    card: CardProfile
    entered_turn: int
    tapped: bool = False
    is_commander: bool = False
    loyalty: int = 0
    counters: int = 0


@dataclass(slots=True)
class _CompiledPodCombo:
    pieces: tuple[tuple[str, frozenset[str]], ...]
    named_keys: frozenset[str]
    extra_required_cards: int
    extra_mana_needed: int
    produces: tuple[str, ...]


@dataclass(slots=True)
class _SeatState:
    idx: int
    deck: PodDeckInput
    cmdrs: list[CardProfile]
    combos: list[_CompiledPodCombo]
    library: deque[CardProfile] = field(default_factory=deque)
    hand: list[CardProfile] = field(default_factory=list)
    graveyard: list[CardProfile] = field(default_factory=list)
    exile: list[CardProfile] = field(default_factory=list)
    lands: list[_Perm] = field(default_factory=list)
    battlefield: list[_Perm] = field(default_factory=list)
    cmdr_on_board: list[bool] = field(default_factory=list)
    cmdr_casts: list[int] = field(default_factory=list)
    cmdr_loyalty: list[int] = field(default_factory=list)
    cmdr_entered_turn: list[int] = field(default_factory=list)
    tokens: list[tuple[int, int, bool, bool]] = field(default_factory=list)  # (power, entered_turn, haste, flying)
    treasures: int = 0
    tapped_treasures: int = 0
    life: int = 40
    alive: bool = True
    self_loss: bool = False
    mana_available: int = 0
    pending_next_main_colorless: int = 0
    pending_next_main_any: int = 0
    silence_until_turn: int = -1
    bounce_lock: bool = False
    cards_drawn: int = 0
    counters_cast: int = 0
    counterwars_won: int = 0
    mana_drained: int = 0
    damage_dealt: int = 0
    drew_bouncer: bool = False
    bosses_disrupted: int = 0
    bricked_no_bosses: bool = False


def _compile_pod_combos(combos: list[ComboLine]) -> list[_CompiledPodCombo]:
    out: list[_CompiledPodCombo] = []
    for cl in combos:
        pieces = tuple(
            (p.card_name.strip().casefold(), frozenset(p.zones))
            for p in cl.pieces
        )
        out.append(
            _CompiledPodCombo(
                pieces=pieces,
                named_keys=frozenset(pk for pk, _ in pieces),
                extra_required_cards=cl.extra_required_cards,
                extra_mana_needed=cl.extra_mana_needed,
                produces=tuple(pr.lower() for pr in (cl.produces or ())),
            )
        )
    return out


def _seat_color_sources(seat: _SeatState) -> dict[str, int]:
    cols = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0}
    for lp in seat.lands:
        if not lp.tapped:
            for c in lp.card.produced_mana:
                if c in cols:
                    cols[c] += 1
    for p in seat.battlefield:
        if not p.tapped and p.card.rock_net_mana > 0:
            for c in p.card.produced_mana:
                if c in cols:
                    cols[c] += 1
    if seat.treasures > seat.tapped_treasures or seat.pending_next_main_any > 0:
        avail_w = (seat.treasures - seat.tapped_treasures) + seat.pending_next_main_any
        for c in cols:
            cols[c] += avail_w
    return cols


def _seat_untapped_mana(seat: _SeatState, *, include_treasures: bool = True) -> int:
    total = seat.pending_next_main_colorless + seat.pending_next_main_any
    for lp in seat.lands:
        if not lp.tapped:
            total += max(1, lp.card.land_mana_amount)
    for p in seat.battlefield:
        if not p.tapped:
            if p.card.rock_burst_mana > 0:
                total += p.card.rock_burst_mana
            elif p.card.rock_net_mana > 0:
                total += p.card.rock_net_mana
            elif p.card.is_dork and p.entered_turn < 999:
                total += max(1, p.card.dork_mana)
    if include_treasures:
        total += max(0, seat.treasures - seat.tapped_treasures)
    return total


def _spend_seat_mana(seat: _SeatState, amount: int) -> None:
    if amount <= 0:
        return
    rem = amount
    if seat.pending_next_main_colorless > 0:
        u = min(rem, seat.pending_next_main_colorless)
        seat.pending_next_main_colorless -= u
        rem -= u
    if rem > 0 and seat.pending_next_main_any > 0:
        u = min(rem, seat.pending_next_main_any)
        seat.pending_next_main_any -= u
        rem -= u
    for p in seat.battlefield:
        if rem <= 0:
            break
        if not p.tapped and p.card.rock_net_mana > 0 and p.card.rock_burst_mana == 0:
            p.tapped = True
            rem -= p.card.rock_net_mana
    for lp in seat.lands:
        if rem <= 0:
            break
        if not lp.tapped:
            lp.tapped = True
            rem -= max(1, lp.card.land_mana_amount)
    if rem > 0 and seat.treasures > seat.tapped_treasures:
        u = min(rem, seat.treasures - seat.tapped_treasures)
        seat.treasures -= u
        rem -= u
    if rem > 0:
        for p in seat.battlefield:
            if rem <= 0:
                break
            if not p.tapped and p.card.is_dork:
                p.tapped = True
                rem -= max(1, p.card.dork_mana)


def _can_pay_card_colors(card: CardProfile, cols: dict[str, int]) -> bool:
    for c, need in card.pip_counts.items():
        if c in cols and cols[c] < need:
            return False
    return True


def _draw_seat(seat: _SeatState, n: int, *, mandatory: bool = False) -> None:
    for _ in range(n):
        if not seat.library:
            if mandatory:
                seat.alive = False
                seat.self_loss = True
            return
        card = seat.library.popleft()
        if card.bounces_perm_on_spell_cast:
            seat.drew_bouncer = True
        seat.hand.append(card)
        seat.cards_drawn += 1


def _has_creature_type_protection(seat: _SeatState) -> bool:
    return any(p.card.has_chosen_type_protection for p in seat.battlefield)


def _activate_pay_life_draw(
    seat: _SeatState,
    *,
    max_activations: int = 1,
    min_life_buffer: int = 5,
) -> int:
    """Activate free mana Pay-N-life: Draw-N permanents (e.g. Griselbrand) up to max_activations times."""
    drawn = 0
    src = next(
        (
            p
            for p in seat.battlefield
            if p.card.activated_pay_life_draw_cost > 0
            and p.card.activated_pay_life_draw_count > 0
            and p.card.activated_pay_life_draw_mana == 0
        ),
        None,
    )
    if src is None:
        return 0
    cost_l = src.card.activated_pay_life_draw_cost
    cnt_d = src.card.activated_pay_life_draw_count
    for _ in range(max_activations):
        if seat.life <= cost_l + min_life_buffer or len(seat.library) < cnt_d:
            break
        seat.life -= cost_l
        _draw_seat(seat, cnt_d, mandatory=False)
        drawn += cnt_d
    return drawn


def _has_opposing_even_lock(seats: list[_SeatState], caster_idx: int) -> bool:
    for s in seats:
        if s.idx != caster_idx and s.alive:
            if any(p.card.blocks_even_mv_spells for p in s.battlefield):
                return True
    return False


def _has_opposing_enter_tapped(seats: list[_SeatState], caster_idx: int) -> bool:
    for s in seats:
        if s.idx != caster_idx and s.alive:
            if any(p.card.opponents_creatures_enter_tapped for p in s.battlefield):
                return True
    return False
def _is_legal_counter(cand: CardProfile, target_card: CardProfile, turn: int, is_own_turn: bool) -> bool:
    if cand.interaction_kind not in ("any_counter", "noncreature_counter", "redirect_or_veil"):
        return False
    if cand.interaction_kind == "noncreature_counter" and target_card.is_creature:
        return False
    if int(target_card.cmc) > cand.counter_max_target_cmc:
        return False
    if cand.alt_free_pitch and not is_own_turn and turn >= 1:
        return True
    return True


def _apply_tax_triggers(seats: list[_SeatState], caster: _SeatState, spell: CardProfile) -> None:
    for opp in seats:
        if opp.idx == caster.idx or not opp.alive:
            continue
        for p in opp.battlefield:
            if p.card.spawns_artifact_tokens_on_opp_cast:
                # Smothering Tithe / Treasure taxes handled on draw too
                pass
            if p.card.draw_engine and p.card.cmc <= 3 and p.card.opp_cast_restriction_stax is False:
                if not spell.is_creature and (p.card.cmc == 1 or p.card.cmc == 3):
                    _draw_seat(opp, 1, mandatory=False)


def _check_combo_win(
    seat: _SeatState,
    seats: list[_SeatState],
    rng: random.Random,
    *,
    even_lock: bool = False,
) -> tuple[str, CardProfile | None] | None:
    """Return ('combo', primary_spell) if an assembled combo converts to a strict [0,0,0] kill, else None."""
    bf_names = {p.card.name.strip().casefold() for p in seat.battlefield}
    bf_names.update(cm.name.strip().casefold() for i, cm in enumerate(seat.cmdrs) if seat.cmdr_on_board[i])
    hand_names = {c.name.strip().casefold() for c in seat.hand}
    gy_names = {c.name.strip().casefold() for c in seat.graveyard}
    avail_mana = _seat_untapped_mana(seat)
    all_bf = [p.card for p in seat.battlefield] + [cm for i, cm in enumerate(seat.cmdrs) if seat.cmdr_on_board[i]]
    all_known = [*all_bf, *seat.hand]
    has_bouncer = any(c.bounces_perm_on_spell_cast for c in all_bf)

    for cl in seat.combos:
        need_cost = cl.extra_mana_needed
        missing = False
        primary_spell: CardProfile | None = None
        for pk, zones in cl.pieces:
            if pk in bf_names and "B" in zones:
                continue
            if pk in hand_names and ("H" in zones or "B" in zones):
                h_c = next(c for c in seat.hand if c.name.strip().casefold() == pk)
                if even_lock and int(h_c.cmc) % 2 == 0:
                    missing = True
                    break
                need_cost += int(h_c.cmc)
                primary_spell = h_c
                continue
            if pk in gy_names and "G" in zones:
                continue
            missing = True
            break
        if missing or need_cost > avail_mana:
            continue

        prods = cl.produces
        direct = any(
            any(k in pr for k in ("win the game", "damage", "lifeloss", "lose life"))
            or ("mill" in pr and "self-mill" not in pr)
            for pr in prods
        )
        if direct:
            return ("combo", primary_spell)
        if any("infinite turns" in pr or "near-infinite turns" in pr for pr in prods):
            if len(seat.library) >= 3:
                return ("combo", primary_spell)
        if any("infinite card draw for all players" in pr for pr in prods):
            if any(c.opp_draw_ping_damage > 0 for c in [*all_known, *seat.library]):
                return ("combo", primary_spell)
        inf_colorless = any("colorless mana" in pr for pr in prods) or has_bouncer
        inf_colored = any(
            ("colored mana" in pr) or ("infinite" in pr and "mana" in pr and "colorless" not in pr)
            for pr in prods
        )
        inf_storm = any("storm count" in pr for pr in prods) or has_bouncer
        inf_draw = any("infinite card draw" in pr for pr in prods)
        painless_colored = any(
            ("Artifact" in c.card_types) and not c.is_land and c.colored_mana_self_damage == 0 and any(x in ("W", "U", "B", "R", "G") for x in c.produced_mana)
            for c in all_known
        )
        pain_colored = any(
            ("Artifact" in c.card_types) and not c.is_land and c.colored_mana_self_damage > 0 and bool(c.produced_mana)
            for c in all_known
        )
        if inf_colorless and has_bouncer and painless_colored:
            inf_colored = True
        if any(c.activated_look_top_creature_cost > 0 for c in all_bf) and (inf_colorless or inf_colored):
            if any(c.activated_sink_cost > 0 or c.bounces_perm_on_spell_cast for c in [*all_bf, *seat.library]):
                inf_draw = True
        if inf_storm and any(c.is_storm_lifegain_reservoir for c in all_known):
            return ("combo", primary_spell)
        if inf_storm and any(c.is_perm_etb_opp_mill for c in all_known):
            return ("combo", primary_spell)
        if has_bouncer and inf_colorless and any(c.is_tap_opp_mill_artifact for c in all_known):
            return ("combo", primary_spell)
        if inf_storm and any(c.is_storm_opp_mill for c in all_known):
            return ("combo", primary_spell)
        if inf_storm and (inf_colored or pain_colored) and any(c.has_extort for c in all_known):
            return ("combo", primary_spell)
        if inf_draw or (has_bouncer and inf_colored and any(c.pw_plus_draw > 0 for c in all_bf)):
            pool = [*all_known, *seat.library, *seat.graveyard]
            if (
                any(c.is_storm_lifegain_reservoir for c in pool)
                or any(c.is_perm_etb_opp_mill for c in pool)
                or (has_bouncer and any(c.is_tap_opp_mill_artifact for c in pool))
                or any(c.is_storm_opp_mill for c in pool)
                or (inf_colored and any(c.is_x_target_draw_shuffle for c in pool))
                or (has_bouncer and inf_colored and any(c.returns_inst_sorc_from_gy for c in pool) and any(c.steals_opp_library_card for c in pool))
                or ((inf_colored or pain_colored) and any(c.has_extort for c in pool))
                or (inf_colored and any(c.x_damage_each_opp_mult > 0 or c.is_x_team_overrun for c in pool))
                or (has_bouncer and inf_colored and any(c.returns_inst_sorc_from_gy for c in pool) and any(c.tokens_have_haste or c.grants_team_haste_until_eot for c in pool))
            ):
                return ("combo", primary_spell)
        if has_bouncer:
            seat.bounce_lock = True
    return None
