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
    turn_burst_mana: int = 0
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


def _seat_artifact_count(seat: _SeatState) -> int:
    return (
        sum(1 for p in seat.battlefield if "Artifact" in p.card.card_types)
        + sum(1 for lp in seat.lands if "Artifact" in lp.card.card_types)
        + sum(
            1
            for i, cm in enumerate(seat.cmdrs)
            if seat.cmdr_on_board[i] and "Artifact" in cm.card_types
        )
        + seat.treasures
    )


def _seat_has_legendary_creature_or_pw(seat: _SeatState) -> bool:
    return any(seat.cmdr_on_board) or any(
        p.card.is_legendary and (p.card.is_creature or p.card.is_planeswalker)
        for p in seat.battlefield
    )


def _rock_active_for_seat(card: CardProfile, art_cnt: int, has_leg: bool) -> bool:
    if card.mox_metalcraft and art_cnt < 3:
        return False
    if card.mox_requires_legendary and not has_leg:
        return False
    return True


def _seat_color_sources(seat: _SeatState) -> dict[str, int]:
    cols = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0}
    art_cnt = _seat_artifact_count(seat)
    has_leg = _seat_has_legendary_creature_or_pw(seat)
    for lp in seat.lands:
        if not lp.tapped:
            for c in lp.card.produced_mana:
                if c in cols:
                    cols[c] += 1
    for p in seat.battlefield:
        if not p.tapped and p.card.rock_net_mana > 0 and _rock_active_for_seat(p.card, art_cnt, has_leg):
            for c in p.card.produced_mana:
                if c in cols:
                    cols[c] += 1
    if seat.treasures > seat.tapped_treasures or seat.pending_next_main_any > 0 or seat.turn_burst_mana > 0:
        avail_w = (seat.treasures - seat.tapped_treasures) + seat.pending_next_main_any + seat.turn_burst_mana
        for c in cols:
            cols[c] += avail_w
    return cols


def _seat_untapped_mana(seat: _SeatState, *, include_treasures: bool = True) -> int:
    total = seat.turn_burst_mana + seat.pending_next_main_colorless + seat.pending_next_main_any
    art_cnt = _seat_artifact_count(seat)
    has_leg = _seat_has_legendary_creature_or_pw(seat)
    for lp in seat.lands:
        if not lp.tapped:
            total += max(1, lp.card.land_mana_amount)
    for p in seat.battlefield:
        if not p.tapped:
            if p.card.rock_burst_mana > 0:
                total += p.card.rock_burst_mana
            elif p.card.rock_net_mana > 0 and _rock_active_for_seat(p.card, art_cnt, has_leg):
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
    if seat.turn_burst_mana > 0:
        u = min(rem, seat.turn_burst_mana)
        seat.turn_burst_mana -= u
        rem -= u
    if rem > 0 and seat.pending_next_main_colorless > 0:
        u = min(rem, seat.pending_next_main_colorless)
        seat.pending_next_main_colorless -= u
        rem -= u
    if rem > 0 and seat.pending_next_main_any > 0:
        u = min(rem, seat.pending_next_main_any)
        seat.pending_next_main_any -= u
        rem -= u
    art_cnt = _seat_artifact_count(seat)
    has_leg = _seat_has_legendary_creature_or_pw(seat)
    for p in seat.battlefield:
        if rem <= 0:
            break
        if (
            not p.tapped
            and p.card.rock_net_mana > 0
            and p.card.rock_burst_mana == 0
            and _rock_active_for_seat(p.card, art_cnt, has_leg)
        ):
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


def _resolve_stack_priority(
    seats: list[_SeatState],
    caster: _SeatState,
    spell: CardProfile,
    turn: int,
    *,
    is_critical: bool,
) -> bool:
    """Return True if spell resolves, False if countered by an opposing seat's real hand."""
    if caster.silence_until_turn == turn:
        return True
    if any(
        p.card.grants_protection_or_silence
        and not p.card.is_instant_or_sorcery
        and p.card.off_turn_spell_tax == 0
        for p in caster.battlefield
    ):
        return True
    if spell.cant_be_countered:
        return True

    off_turn_tax = sum(
        p.card.off_turn_spell_tax
        for s in seats
        if s.alive
        for p in s.battlefield
        if p.card.off_turn_spell_tax > 0
    )

    def _find_best_counter(seat: _SeatState, target_c: CardProfile, is_own_turn: bool) -> tuple[CardProfile, int, bool, bool, int] | None:
        if _has_opposing_even_lock(seats, seat.idx):
            blocked_even = True
        else:
            blocked_even = False
        avail = _seat_untapped_mana(seat)
        cols = _seat_color_sources(seat)
        extra_tax = 0 if is_own_turn else off_turn_tax
        cands: list[tuple[int, int, CardProfile, int, bool, bool, int]] = []
        for hc in seat.hand:
            if blocked_even and int(hc.cmc) % 2 == 0:
                continue
            if not _is_legal_counter(hc, target_c, turn, is_own_turn):
                continue
            cost = int(hc.cmc)
            use_free = False
            needs_pitch = False
            life_cost = hc.life_cost_on_cast
            if hc.cmc == 0:
                cost = 0
                use_free = True
            elif hc.phyrexian_free_life_cost > 0 and seat.life > hc.phyrexian_free_life_cost:
                cost = 0
                life_cost = hc.phyrexian_free_life_cost
                use_free = True
            elif hc.free_with_commander and any(on for on in seat.cmdr_on_board):
                cost = 0
                use_free = True
            elif hc.free_trap_zero_cost and is_critical:
                cost = 0
                use_free = True
            elif (
                hc.free_pitch_requires_card
                and (not hc.free_pitch_off_turn_only or not is_own_turn)
                and seat.life > life_cost
                and any(o is not hc and not o.is_land for o in seat.hand)
            ):
                cost = 0
                use_free = True
                needs_pitch = True
            cost += extra_tax
            if cost <= avail and (use_free or _can_pay_card_colors(hc, cols)):
                prio = 0 if (hc.ast_counter_next_main_mana_mode != "none" and not use_free) else (1 if use_free else 2)
                cands.append((prio, cost, hc, cost, use_free, needs_pitch, life_cost))
        if not cands:
            return None
        cands.sort(key=lambda x: (x[0], x[1], x[2].cmc))
        _, _, best_c, best_cost, is_free, needs_pitch, life_cost = cands[0]
        return best_c, best_cost, is_free, needs_pitch, life_cost

    # Check opposing seats in turn order
    for off in (1, 2, 3):
        opp = seats[(caster.idx + off) % 4]
        if not opp.alive:
            continue
        found = _find_best_counter(opp, spell, is_own_turn=False)
        if found is None and is_critical:
            for _dig in range(2):
                if _activate_pay_life_draw(opp, max_activations=1, min_life_buffer=5) == 0:
                    break
                found = _find_best_counter(opp, spell, is_own_turn=False)
                if found is not None:
                    break
        if found is None:
            continue
        c_card, c_cost, is_free, c_pitch, c_life = found
        # Non-critical plays only get Mana Drained when opp holds open mana
        if not is_critical and not (
            c_card.ast_counter_next_main_mana_mode != "none" and not is_free and spell.cmc >= 3
        ):
            continue
        # Soft tax check: if caster can easily pay tax, skip weak tax counter
        if c_card.counter_soft_tax > 0 and _seat_untapped_mana(caster) >= c_card.counter_soft_tax + 2:
            continue
        _spend_seat_mana(opp, c_cost)
        opp.life = max(0, opp.life - c_life)
        opp.hand.remove(c_card)
        opp.graveyard.append(c_card)
        if c_pitch:
            pitch_c = next((o for o in opp.hand if not o.is_land), None)
            if pitch_c is not None:
                opp.hand.remove(pitch_c)
        opp.counters_cast += 1
        # Check if caster can counter back (digging via Pay-N-life: Draw-N if needed)
        back = _find_best_counter(caster, c_card, is_own_turn=True)
        if back is None and is_critical:
            for _dig in range(2):
                if _activate_pay_life_draw(caster, max_activations=1, min_life_buffer=5) == 0:
                    break
                back = _find_best_counter(caster, c_card, is_own_turn=True)
                if back is not None:
                    break
        if back is not None and is_critical:
            b_card, b_cost, _, b_pitch, b_life = back
            _spend_seat_mana(caster, b_cost)
            caster.life = max(0, caster.life - b_life)
            caster.hand.remove(b_card)
            caster.graveyard.append(b_card)
            if b_pitch:
                pitch_b = next((o for o in caster.hand if not o.is_land), None)
                if pitch_b is not None:
                    caster.hand.remove(pitch_b)
            caster.counters_cast += 1
            caster.counterwars_won += 1
            if b_card.ast_counter_next_main_mana_mode == "colorless":
                caster.pending_next_main_colorless += int(c_card.cmc)
                caster.mana_drained += int(c_card.cmc)
            return True
        if c_card.ast_counter_next_main_mana_mode == "colorless":
            opp.pending_next_main_colorless += int(spell.cmc)
            opp.mana_drained += int(spell.cmc)
        opp.counterwars_won += 1
        return False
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


def _try_instant_disrupt_new_boss(
    seats: list[_SeatState],
    owner: _SeatState,
    boss_perm: _Perm,
    turn: int,
) -> bool:
    """Give opposing alive seats an instant window to bounce/exile/destroy a newly entered boss."""
    prot_creat = _has_creature_type_protection(owner)
    for off in (1, 2, 3):
        opp = seats[(owner.idx + off) % 4]
        if not opp.alive:
            continue
        avail = _seat_untapped_mana(opp)
        cols = _seat_color_sources(opp)
        even_lock = _has_opposing_even_lock(seats, opp.idx)
        leg_cnt = sum(1 for p in opp.battlefield if p.card.is_legendary and p.card.is_creature) + sum(
            1 for i, cm in enumerate(opp.cmdrs) if opp.cmdr_on_board[i] and cm.is_legendary
        )
        # 1. Instant Channel bounce (bypasses even_lock & normal counters; blocked by creature protection only if Channel is a creature)
        for hc in opp.hand:
            if hc.channel_bounce_creature_cost > 0 and not (hc.is_creature and prot_creat):
                ch_cost = max(1, hc.channel_bounce_creature_cost - leg_cnt)
                if ch_cost <= avail and boss_perm in owner.battlefield:
                    _spend_seat_mana(opp, ch_cost)
                    opp.hand.remove(hc)
                    opp.graveyard.append(hc)
                    if boss_perm.card.activated_pay_life_draw_cost > 0 and boss_perm.card.activated_pay_life_draw_mana == 0:
                        _activate_pay_life_draw(owner, max_activations=2, min_life_buffer=7)
                    owner.battlefield.remove(boss_perm)
                    owner.hand.append(boss_perm.card)
                    owner.bosses_disrupted += 1
                    return True
        # 2. Instant-speed spot removal / bounce (respects Void Winnower printed MV & off-turn spell tax)
        off_turn_tax = sum(
            p.card.off_turn_spell_tax
            for s in seats
            if s.alive
            for p in s.battlefield
            if p.card.off_turn_spell_tax > 0
        )
        for hc in opp.hand:
            if not hc.has_flash_or_instant or hc.interaction_kind != "spot_removal":
                continue
            if even_lock and int(hc.cmc) % 2 == 0:
                continue
            cost = (0 if (hc.free_with_commander and any(on for on in opp.cmdr_on_board)) else int(hc.cmc)) + off_turn_tax
            if cost <= avail and (cost == 0 or _can_pay_card_colors(hc, cols)) and boss_perm in owner.battlefield:
                _spend_seat_mana(opp, cost)
                opp.hand.remove(hc)
                opp.graveyard.append(hc)
                if _resolve_stack_priority(seats, opp, hc, turn, is_critical=True):
                    if boss_perm.card.activated_pay_life_draw_cost > 0 and boss_perm.card.activated_pay_life_draw_mana == 0:
                        _activate_pay_life_draw(owner, max_activations=2, min_life_buffer=7)
                    owner.battlefield.remove(boss_perm)
                    owner.bosses_disrupted += 1
                    if hc.is_exile_removal:
                        owner.exile.append(boss_perm.card)
                        if hc.exile_heals_power:
                            owner.life += max(0, boss_perm.card.power)
                    elif hc.is_bounce_removal:
                        owner.hand.append(boss_perm.card)
                    else:
                        owner.graveyard.append(boss_perm.card)
                    return True
    return False


def _polymorph_flip(seat: _SeatState, seats: list[_SeatState], turn: int, count: int = 1) -> None:
    enter_tapped = _has_opposing_enter_tapped(seats, seat.idx)
    flipped = 0
    while flipped < count and seat.library:
        idx = next((i for i, c in enumerate(seat.library) if c.is_creature), None)
        if idx is None:
            if flipped == 0 and not any(p.card.cmc >= 7 and p.card.is_creature for p in seat.battlefield):
                seat.bricked_no_bosses = True
            return
        items = list(seat.library)
        creature = items.pop(idx)
        seat.library = deque(items)
        new_perm = _Perm(card=creature, entered_turn=turn, tapped=enter_tapped)
        seat.battlefield.append(new_perm)
        _try_instant_disrupt_new_boss(seats, seat, new_perm, turn)
        flipped += 1


def _try_remove_opposing_lock_or_boss(
    seat: _SeatState,
    seats: list[_SeatState],
    turn: int,
) -> bool:
    """Attempt to bounce/remove an opposing stax lock or haymaker boss using Channel or spot removal."""
    threats: list[tuple[int, _SeatState, _Perm]] = []
    for o in seats:
        if o.idx == seat.idx or not o.alive:
            continue
        for p in o.battlefield:
            prio = 0
            if p.card.bounces_perm_on_spell_cast:
                prio = 5
            elif p.card.blocks_even_mv_spells:
                prio = 4
            elif p.card.ast_opp_max_hand_reduction >= 5:
                prio = 4
            elif p.card.activated_pay_life_draw_count >= 7:
                prio = 3
            elif p.card.opponents_creatures_enter_tapped:
                prio = 2
            elif p.card.grants_team_unblockable:
                prio = 2
            if prio > 0:
                threats.append((prio, o, p))
    if not threats:
        return False
    threats.sort(key=lambda t: -t[0])
    _, owner, target = threats[0]
    avail = _seat_untapped_mana(seat)
    cols = _seat_color_sources(seat)
    even_lock = _has_opposing_even_lock(seats, seat.idx)
    leg_cnt = sum(1 for p in seat.battlefield if p.card.is_legendary and p.card.is_creature) + sum(
        1 for i, cm in enumerate(seat.cmdrs) if seat.cmdr_on_board[i] and cm.is_legendary
    )

    # 1. Channel land/ability (activated ability: ignores even_lock and normal counters!)
    for hc in seat.hand:
        if target.card.is_creature and hc.channel_bounce_creature_cost > 0:
            ch_cost = max(1, hc.channel_bounce_creature_cost - leg_cnt)
            if ch_cost <= avail:
                _spend_seat_mana(seat, ch_cost)
                seat.hand.remove(hc)
                seat.graveyard.append(hc)
                owner.battlefield.remove(target)
                owner.hand.append(target.card)
                return True
        elif not target.card.is_creature and hc.channel_destroy_art_ench_cost > 0:
            ch_cost = max(1, hc.channel_destroy_art_ench_cost - leg_cnt)
            if ch_cost <= avail:
                _spend_seat_mana(seat, ch_cost)
                seat.hand.remove(hc)
                seat.graveyard.append(hc)
                owner.battlefield.remove(target)
                owner.graveyard.append(target.card)
                return True

    # 2. Legal spot removal / bounce (respects Void Winnower printed MV!)
    for hc in seat.hand:
        if hc.interaction_kind != "spot_removal":
            continue
        if even_lock and int(hc.cmc) % 2 == 0:
            continue
        cost = 0 if (hc.free_with_commander and any(on for on in seat.cmdr_on_board)) else int(hc.cmc)
        if cost <= avail and (cost == 0 or _can_pay_card_colors(hc, cols)):
            _spend_seat_mana(seat, cost)
            seat.hand.remove(hc)
            seat.graveyard.append(hc)
            if _resolve_stack_priority(seats, seat, hc, turn, is_critical=True):
                if target.card.activated_pay_life_draw_cost > 0 and target.card.activated_pay_life_draw_mana == 0:
                    _activate_pay_life_draw(owner, max_activations=2, min_life_buffer=7)
                owner.battlefield.remove(target)
                if target.card.cmc >= 7 and target.card.is_creature:
                    owner.bosses_disrupted += 1
                if hc.is_exile_removal:
                    owner.exile.append(target.card)
                    if hc.exile_heals_power:
                        owner.life += max(0, target.card.power)
                elif hc.is_bounce_removal:
                    owner.hand.append(target.card)
                else:
                    owner.graveyard.append(target.card)
            return True
    return False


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
    art_cnt = _seat_artifact_count(seat)
    has_leg = _seat_has_legendary_creature_or_pw(seat)

    def _active_rock_out(c: CardProfile) -> int:
        if not _rock_active_for_seat(c, art_cnt, has_leg):
            return 0
        return max(c.rock_net_mana, c.rock_burst_mana)

    bounceables = [
        c for c in all_known
        if not c.is_land and not c.is_instant_or_sorcery and not c.bounces_perm_on_spell_cast
        and not (even_lock and int(c.cmc) % 2 == 0)
    ]
    can_bounce_storm = False
    can_bounce_mana = False
    for i in range(len(bounceables)):
        a = bounceables[i]
        out_a = _active_rock_out(a)
        for j in range(i + 1, len(bounceables)):
            b = bounceables[j]
            net = out_a + _active_rock_out(b) - int(a.cmc) - int(b.cmc)
            if net >= 0:
                can_bounce_storm = True
                if net >= 1:
                    can_bounce_mana = True
                    break
        if can_bounce_mana:
            break

    for cl in seat.combos:
        need_cost = cl.extra_mana_needed
        missing = False
        primary_spell: CardProfile | None = None
        uses_bouncer = False
        for pk, zones in cl.pieces:
            matched_c: CardProfile | None = None
            if pk in bf_names and "B" in zones:
                matched_c = next((c for c in all_bf if c.name.strip().casefold() == pk), None)
            elif pk in hand_names and ("H" in zones or "B" in zones):
                h_c = next(c for c in seat.hand if c.name.strip().casefold() == pk)
                if even_lock and int(h_c.cmc) % 2 == 0:
                    missing = True
                    break
                need_cost += int(h_c.cmc)
                primary_spell = h_c
                matched_c = h_c
            elif pk in gy_names and "G" in zones:
                matched_c = next((c for c in seat.graveyard if c.name.strip().casefold() == pk), None)
            else:
                missing = True
                break
            if matched_c is not None:
                if (matched_c.mox_requires_legendary and not has_leg) or (matched_c.mox_metalcraft and art_cnt < 3):
                    missing = True
                    break
                if matched_c.bounces_perm_on_spell_cast:
                    uses_bouncer = True
        if missing or need_cost > avail_mana:
            continue
        if uses_bouncer and not can_bounce_storm:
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
        inf_colorless = any("colorless mana" in pr for pr in prods) or (has_bouncer and can_bounce_mana)
        inf_colored = any(
            ("colored mana" in pr) or ("infinite" in pr and "mana" in pr and "colorless" not in pr)
            for pr in prods
        )
        if uses_bouncer and not can_bounce_mana:
            inf_colorless = False
            inf_colored = False
        inf_storm = any("storm count" in pr for pr in prods) or (has_bouncer and can_bounce_storm)
        inf_draw = any("infinite card draw" in pr for pr in prods)
        painless_colored = any(
            ("Artifact" in c.card_types) and not c.is_land and c.colored_mana_self_damage == 0
            and _active_rock_out(c) > 0 and any(x in ("W", "U", "B", "R", "G") for x in c.produced_mana)
            for c in all_known
        )
        pain_colored = any(
            ("Artifact" in c.card_types) and not c.is_land and c.colored_mana_self_damage > 0
            and _active_rock_out(c) > 0 and bool(c.produced_mana)
            for c in all_known
        )
        if inf_colorless and has_bouncer and can_bounce_mana and painless_colored:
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


def _resolve_pod_tutor(
    seat: _SeatState,
    sp: CardProfile,
    avail: int,
    rng: random.Random,
    *,
    has_bouncer: bool,
    has_tokens: bool,
    has_poly: bool,
) -> CardProfile | None:
    """Search seat.library for the best target matching sp.tutor_target."""
    tgt = sp.tutor_target
    if tgt == "none" or not seat.library:
        return None
    lib_list = list(seat.library)
    cands: list[tuple[int, CardProfile]] = []
    for i, c in enumerate(lib_list):
        if tgt == "instant_sorcery" and not c.is_instant_or_sorcery:
            continue
        if tgt == "artifact_enchantment" and not (("Artifact" in c.card_types) or ("Enchantment" in c.card_types)):
            continue
        if tgt == "artifact" and "Artifact" not in c.card_types:
            continue
        if tgt == "enchantment" and "Enchantment" not in c.card_types:
            continue
        if tgt == "creature" and not c.is_creature:
            continue
        if tgt == "land" and not c.is_land:
            continue
        cands.append((i, c))
    if not cands:
        return None

    def _score(ic: tuple[int, CardProfile]) -> tuple[int, float]:
        c = ic[1]
        if has_bouncer and (c.is_perm_etb_opp_mill or c.is_tap_opp_mill_artifact or c.is_storm_opp_mill or c.has_extort):
            return (10, -c.cmc)
        if has_tokens and c.is_polymorph_spell:
            return (9, -c.cmc)
        if has_poly and not has_tokens and (c.creates_tokens_on_cast > 0 or c.upkeep_tokens > 0):
            return (8, -c.cmc)
        if avail < 4 and (c.rock_net_mana > 0 or c.rock_burst_mana > 0 or c.ritual_net_mana > 0) and c.cmc <= 1:
            return (7, -c.cmc)
        if c.draw_engine:
            return (6, -c.cmc)
        if c.is_free_interaction:
            return (5, -c.cmc)
        return (1, -c.cmc)

    best_i, best_c = max(cands, key=_score)
    lib_list.pop(best_i)
    seat.library = deque(lib_list)
    if best_c.bounces_perm_on_spell_cast:
        seat.drew_bouncer = True
    seat.hand.append(best_c)
    if sp.discards_random_on_cast and seat.hand:
        disc = seat.hand.pop(rng.randrange(len(seat.hand)))
        seat.graveyard.append(disc)
    return best_c


def simulate_pod(
    decks: list[PodDeckInput],
    *,
    games: int = 400,
    max_turns: int = 10,
    seed: int = 42,
) -> PodSimulationReport:
    """Run a 4-deck shared-battlefield Commander simulation with randomized turn order."""
    if len(decks) != 4:
        raise ValueError(f"simulate_pod requires exactly 4 decks, got {len(decks)}")

    rng = random.Random(seed)
    n_seats = 4
    wins = [0] * n_seats
    combo_wins = [0] * n_seats
    combat_wins = [0] * n_seats
    alt_wins = [0] * n_seats
    win_turns: list[list[int]] = [[] for _ in range(n_seats)]
    survived_end = [0] * n_seats
    self_losses = [0] * n_seats
    drained_totals = [0] * n_seats
    counters_totals = [0] * n_seats
    counterwars_totals = [0] * n_seats
    drawn_totals = [0] * n_seats
    dmg_totals = [0] * n_seats
    drew_bouncer_games = [0] * n_seats
    wins_when_drew_bouncer = [0] * n_seats
    boss_disrupted_games = [0] * n_seats
    wins_after_boss_disrupted = [0] * n_seats
    bricked_games = [0] * n_seats
    game_lengths: list[int] = []
    draws = 0

    compiled = [_compile_pod_combos(d.combos) for d in decks]

    for _g in range(games):
        turn_order = rng.sample([0, 1, 2, 3], 4)
        seats: list[_SeatState] = []
        for idx in range(4):
            d = decks[idx]
            cmdrs = [d.commander] + ([d.partner_commander] if d.partner_commander else [])
            lib_list = list(d.mainboard)
            rng.shuffle(lib_list)
            hand = lib_list[:7]
            rest_lib = lib_list[7:]
            # Simple London Mulligan: bottom drawn >=7 MV bosses on mulligan
            mulls = 0
            while mulls < 2:
                n_lands = sum(1 for c in hand if c.is_land or c.is_mdfc_land)
                n_bosses = sum(1 for c in hand if c.is_creature and c.cmc >= 7)
                if n_lands == 0 or n_lands >= 6 or n_bosses >= 2:
                    mulls += 1
                    rng.shuffle(lib_list)
                    hand = lib_list[:7]
                    rest_lib = lib_list[7:]
                else:
                    break
            for _m in range(mulls):
                boss_i = next((i for i, c in enumerate(hand) if c.is_creature and c.cmc >= 7), None)
                if boss_i is not None:
                    rest_lib.append(hand.pop(boss_i))
                elif hand:
                    rest_lib.append(hand.pop())
            st = _SeatState(
                idx=idx,
                deck=d,
                cmdrs=cmdrs,
                combos=compiled[idx],
                library=deque(rest_lib),
                hand=hand,
                cmdr_on_board=[False] * len(cmdrs),
                cmdr_casts=[0] * len(cmdrs),
                cmdr_loyalty=[c.starting_loyalty for c in cmdrs],
                cmdr_entered_turn=[-1] * len(cmdrs),
                cards_drawn=len(hand),
                drew_bouncer=any(c.bounces_perm_on_spell_cast for c in hand),
            )
            seats.append(st)

        winner: int | None = None
        win_kind = ""
        end_turn = max_turns

        for turn in range(1, max_turns + 1):
            for s_idx in turn_order:
                seat = seats[s_idx]
                if not seat.alive:
                    continue

                # 1. Untap & Upkeep (including Urza's Saga Chapter II/III)
                for lp in list(seat.lands):
                    lp.tapped = False
                    if lp.card.saga_artifact_tutor and (turn - lp.entered_turn) >= 2:
                        seat.tokens.append((2, turn, False, False))
                        seat.lands.remove(lp)
                        seat.graveyard.append(lp.card)
                        has_bouncer_now = any(p.card.bounces_perm_on_spell_cast for p in seat.battlefield) or any(c.bounces_perm_on_spell_cast for c in seat.hand)
                        art_cands = [
                            (i, c)
                            for i, c in enumerate(seat.library)
                            if ("Artifact" in c.card_types) and not c.is_land and not c.has_x_cost and c.cmc <= 1 and c.colored_pips == 0
                        ]
                        if art_cands:
                            best_i, best_art = max(
                                art_cands,
                                key=lambda ic: (
                                    6 if (has_bouncer_now and (ic[1].is_perm_etb_opp_mill or ic[1].is_tap_opp_mill_artifact)) else 0,
                                    5 if ic[1].rock_net_mana >= 2 else (4 if ic[1].rock_burst_mana >= 3 else (1 if ic[1].rock_net_mana >= 1 else 0)),
                                    -ic[1].cmc,
                                ),
                            )
                            items = list(seat.library)
                            items.pop(best_i)
                            seat.library = deque(items)
                            seat.battlefield.append(_Perm(card=best_art, entered_turn=turn, tapped=False))
                for p in seat.battlefield:
                    if p.card.rock_burst_mana == 0:
                        p.tapped = False
                    if p.card.is_burden_draw_ring and p.counters > 0:
                        seat.life -= p.counters
                    else:
                        seat.life -= p.card.life_cost_per_turn
                    if p.card.upkeep_tokens > 0:
                        seat.tokens.extend(
                            (p.card.spawned_token_power, turn, False, "flying" in p.card.spawned_token_subtypes)
                            for _ in range(p.card.upkeep_tokens)
                        )
                seat.tapped_treasures = 0
                if seat.life <= 0:
                    seat.alive = False
                    seat.self_loss = True
                    continue

                # 2. Mandatory Draw Step
                if not (turn == 1 and s_idx == turn_order[0]):
                    _draw_seat(seat, 1, mandatory=True)
                    if not seat.alive:
                        continue

                # 3. Land Drop (fetches crack for 1 life)
                land_idx = next((i for i, c in enumerate(seat.hand) if c.is_land or c.is_mdfc_land), None)
                if land_idx is not None:
                    lnd = seat.hand.pop(land_idx)
                    if lnd.is_fetchland and seat.library:
                        seat.life -= 1
                        seat.graveyard.append(lnd)
                        f_idx = next((i for i, c in enumerate(seat.library) if c.is_land and not c.is_fetchland), None)
                        if f_idx is not None:
                            items = list(seat.library)
                            got_l = items.pop(f_idx)
                            seat.library = deque(items)
                            seat.lands.append(_Perm(card=got_l, entered_turn=turn, tapped=got_l.etb_tapped == "always"))
                    else:
                        seat.lands.append(_Perm(card=lnd, entered_turn=turn, tapped=lnd.etb_tapped == "always"))

                # 4. Main Phase: Remove opposing locks/bosses, then play fast mana, rocks, tutors, Polymorphs, engines, commanders
                _try_remove_opposing_lock_or_boss(seat, seats, turn)
                even_lock = _has_opposing_even_lock(seats, s_idx)
                enter_tapped = _has_opposing_enter_tapped(seats, s_idx)
                for _step in range(8):
                    avail = _seat_untapped_mana(seat)
                    cols = _seat_color_sources(seat)
                    # Check combo win before committing more mana
                    cw = _check_combo_win(seat, seats, rng, even_lock=even_lock)
                    if cw is not None:
                        win_k, primary_sp = cw
                        if seat.silence_until_turn != turn:
                            sil_c = next(
                                (
                                    c for c in seat.hand
                                    if c.grants_protection_or_silence
                                    and c.is_instant_or_sorcery
                                    and not (even_lock and int(c.cmc) % 2 == 0)
                                    and int(c.cmc) <= avail
                                    and _can_pay_card_colors(c, cols)
                                ),
                                None,
                            )
                            if sil_c is not None:
                                _spend_seat_mana(seat, int(sil_c.cmc))
                                seat.hand.remove(sil_c)
                                seat.graveyard.append(sil_c)
                                if _resolve_stack_priority(seats, seat, sil_c, turn, is_critical=True):
                                    seat.silence_until_turn = turn
                                avail = _seat_untapped_mana(seat)
                                cols = _seat_color_sources(seat)
                        if _resolve_stack_priority(seats, seat, primary_sp or seat.cmdrs[0], turn, is_critical=True):
                            for o in seats:
                                if o.idx != s_idx:
                                    o.life = 0
                                    o.alive = False
                            winner = s_idx
                            win_kind = win_k
                            end_turn = turn
                            break

                    # Proactive Pay-N-life: Draw-N refill (Griselbrand) + The One Ring tap draw + Proteus Staff + Wishclaw
                    if len(seat.hand) < 9:
                        _activate_pay_life_draw(seat, max_activations=1, min_life_buffer=9)
                    for bp in list(seat.battlefield):
                        if bp.card.is_burden_draw_ring and not bp.tapped:
                            bp.tapped = True
                            bp.counters += 1
                            _draw_seat(seat, bp.counters, mandatory=False)
                        elif bp.card.activated_polymorph_cost > 0 and not bp.tapped and seat.tokens and avail >= bp.card.activated_polymorph_cost:
                            _spend_seat_mana(seat, bp.card.activated_polymorph_cost)
                            avail = _seat_untapped_mana(seat)
                            bp.tapped = True
                            seat.tokens.pop()
                            _polymorph_flip(seat, seats, turn, count=1)
                        elif bp.card.activated_wishclaw_tutor and not bp.tapped and bp.counters > 0 and avail >= 1:
                            _spend_seat_mana(seat, 1)
                            avail = _seat_untapped_mana(seat)
                            bp.tapped = True
                            bp.counters -= 1
                            has_bouncer_now = any(p.card.bounces_perm_on_spell_cast for p in seat.battlefield) or any(c.bounces_perm_on_spell_cast for c in seat.hand)
                            has_poly_now = any(c.is_polymorph_spell for c in seat.hand) or any(cm.pw_polymorph_cost > 0 for i, cm in enumerate(seat.cmdrs) if seat.cmdr_on_board[i])
                            _resolve_pod_tutor(
                                seat,
                                bp.card,
                                avail,
                                rng,
                                has_bouncer=has_bouncer_now,
                                has_tokens=bool(seat.tokens),
                                has_poly=has_poly_now,
                            )
                            opps_alive = [o for o in seats if o.idx != s_idx and o.alive]
                            if opps_alive and bp in seat.battlefield:
                                seat.battlefield.remove(bp)
                                opps_alive[0].battlefield.append(bp)

                    # Free / cheap ramp & rituals first; Undaunted discounts Divergent Transformations
                    opp_alive_cnt = sum(1 for o in seats if o.idx != s_idx and o.alive)
                    played = False

                    def _can_pitch_mox(c: CardProfile) -> bool:
                        if c.mox_pitch_type == "nonland":
                            return any(
                                o is not c and not o.is_land and "Artifact" not in o.card_types
                                for o in seat.hand
                            )
                        if c.mox_pitch_type == "land":
                            return any(o is not c and (o.is_land or o.is_mdfc_land) for o in seat.hand)
                        return True

                    cands = sorted(
                        (
                            c
                            for c in seat.hand
                            if not c.is_land
                            and not c.is_mdfc_land
                            and not c.is_interaction
                            and not (c.grants_protection_or_silence and c.is_instant_or_sorcery)
                            and not (even_lock and int(c.cmc) % 2 == 0)
                            and max(0, int(c.cmc) - (opp_alive_cnt if c.has_undaunted else 0)) <= avail
                            and _can_pay_card_colors(c, cols)
                            and _can_pitch_mox(c)
                        ),
                        key=lambda c: (
                            0 if (c.cmc == 0 or c.rock_net_mana > 0 or c.rock_burst_mana > 0 or c.ritual_net_mana > 0) else (
                                1 if c.creates_tokens_on_cast > 0 else (
                                    2 if (c.is_polymorph_spell or c.draw_engine or c.tutor_target != "none") else 3
                                )
                            ),
                            c.cmc,
                        ),
                    )
                    if cands:
                        sp = cands[0]
                        eff_sp_cost = max(0, int(sp.cmc) - (opp_alive_cnt if sp.has_undaunted else 0))
                        is_crit = bool(sp.is_polymorph_spell or sp.is_ad_nauseam or sp.is_wincon or sp.combo_tags)
                        if is_crit and seat.silence_until_turn != turn:
                            sil_c = next(
                                (
                                    c for c in seat.hand
                                    if c.grants_protection_or_silence
                                    and c.is_instant_or_sorcery
                                    and not (even_lock and int(c.cmc) % 2 == 0)
                                    and int(c.cmc) + eff_sp_cost <= avail
                                    and _can_pay_card_colors(c, cols)
                                ),
                                None,
                            )
                            if sil_c is not None:
                                _spend_seat_mana(seat, int(sil_c.cmc))
                                seat.hand.remove(sil_c)
                                seat.graveyard.append(sil_c)
                                if _resolve_stack_priority(seats, seat, sil_c, turn, is_critical=True):
                                    seat.silence_until_turn = turn
                                avail = _seat_untapped_mana(seat)
                                cols = _seat_color_sources(seat)
                                if sp not in seat.hand or eff_sp_cost > avail:
                                    continue
                        _spend_seat_mana(seat, eff_sp_cost)
                        seat.hand.remove(sp)
                        if sp.mox_pitch_type == "nonland":
                            pitch_o = next(
                                (o for o in seat.hand if not o.is_land and "Artifact" not in o.card_types and not (o.is_creature and o.cmc >= 7)),
                                next((o for o in seat.hand if not o.is_land and "Artifact" not in o.card_types), None),
                            )
                            if pitch_o is not None:
                                seat.hand.remove(pitch_o)
                                seat.exile.append(pitch_o)
                        elif sp.mox_pitch_type == "land":
                            pitch_l = next((o for o in seat.hand if o.is_land or o.is_mdfc_land), None)
                            if pitch_l is not None:
                                seat.hand.remove(pitch_l)
                                seat.graveyard.append(pitch_l)
                        _apply_tax_triggers(seats, seat, sp)
                        if _resolve_stack_priority(seats, seat, sp, turn, is_critical=is_crit):
                            if sp.is_instant_or_sorcery:
                                seat.graveyard.append(sp)
                                if sp.creates_tokens_on_cast > 0:
                                    seat.tokens.extend(
                                        (sp.spawned_token_power, turn, sp.tokens_have_haste, False)
                                        for _ in range(sp.creates_tokens_on_cast)
                                    )
                                if sp.is_polymorph_spell and seat.tokens:
                                    if sp.polymorph_hits_count >= 3:
                                        n_flip = len(seat.tokens)
                                        seat.tokens.clear()
                                        _polymorph_flip(seat, seats, turn, count=n_flip)
                                    else:
                                        n_flip = min(sp.polymorph_hits_count, len(seat.tokens))
                                        for _pf in range(n_flip):
                                            seat.tokens.pop()
                                        _polymorph_flip(seat, seats, turn, count=n_flip)
                                if sp.draw_burst > 0:
                                    _draw_seat(seat, sp.draw_burst, mandatory=False)
                                if sp.impulse_draw > 0:
                                    _draw_seat(seat, sp.impulse_draw, mandatory=False)
                                if sp.tucks_from_hand_to_top > 0:
                                    for _tk in range(min(sp.tucks_from_hand_to_top, len(seat.hand))):
                                        b_idx = next((i for i, c in enumerate(seat.hand) if c.is_creature and c.cmc >= 7), None)
                                        tuck_c = seat.hand.pop(b_idx) if b_idx is not None else seat.hand.pop()
                                        seat.library.appendleft(tuck_c)
                                if sp.tutor_target != "none" and seat.library:
                                    has_bouncer_now = any(p.card.bounces_perm_on_spell_cast for p in seat.battlefield) or any(c.bounces_perm_on_spell_cast for c in seat.hand)
                                    has_poly_now = any(c.is_polymorph_spell for c in seat.hand) or any(cm.pw_polymorph_cost > 0 for i, cm in enumerate(seat.cmdrs) if seat.cmdr_on_board[i])
                                    found_t = _resolve_pod_tutor(
                                        seat,
                                        sp,
                                        avail,
                                        rng,
                                        has_bouncer=has_bouncer_now,
                                        has_tokens=bool(seat.tokens),
                                        has_poly=has_poly_now,
                                    )
                                    if (
                                        found_t is not None
                                        and sp.has_bargain_free_cast_4
                                        and seat.tokens
                                        and found_t.cmc <= 4
                                        and not found_t.is_interaction
                                        and not found_t.is_land
                                        and found_t in seat.hand
                                    ):
                                        seat.tokens.pop()
                                        seat.hand.remove(found_t)
                                        if found_t.is_instant_or_sorcery:
                                            seat.graveyard.append(found_t)
                                            if found_t.creates_tokens_on_cast > 0:
                                                seat.tokens.extend(
                                                    (found_t.spawned_token_power, turn, found_t.tokens_have_haste, False)
                                                    for _ in range(found_t.creates_tokens_on_cast)
                                                )
                                            if found_t.is_polymorph_spell and seat.tokens:
                                                seat.tokens.pop()
                                                _polymorph_flip(seat, seats, turn, count=1)
                                        else:
                                            seat.battlefield.append(_Perm(card=found_t, entered_turn=turn, tapped=False))
                                if sp.ritual_net_mana > 0:
                                    bonus = sp.ritual_threshold_bonus if len(seat.graveyard) >= 7 else 0
                                    seat.turn_burst_mana += int(sp.cmc) + sp.ritual_net_mana + bonus
                            else:
                                new_p = _Perm(
                                    card=sp,
                                    entered_turn=turn,
                                    tapped=enter_tapped and (("Artifact" in sp.card_types) or sp.is_creature),
                                    counters=3 if sp.activated_wishclaw_tutor else 0,
                                )
                                seat.battlefield.append(new_p)
                                if sp.creates_tokens_on_cast > 0:
                                    seat.tokens.extend(
                                        (sp.spawned_token_power, turn, sp.tokens_have_haste, False)
                                        for _ in range(sp.creates_tokens_on_cast)
                                    )
                                if sp.is_creature and sp.cmc >= 7:
                                    _try_instant_disrupt_new_boss(seats, seat, new_p, turn)
                                if sp.etb_draw > 0:
                                    _draw_seat(seat, sp.etb_draw, mandatory=False)
                                if sp.rock_burst_mana > 0:
                                    seat.pending_next_main_colorless += sp.rock_burst_mana
                        else:
                            seat.graveyard.append(sp)
                        played = True
                    # Cast commander if affordable and not on board
                    if not played:
                        for ci, cm in enumerate(seat.cmdrs):
                            if seat.cmdr_on_board[ci]:
                                continue
                            if even_lock and int(cm.cmc) % 2 == 0:
                                continue
                            c_cost = int(cm.cmc) + 2 * seat.cmdr_casts[ci]
                            if c_cost <= avail and _can_pay_card_colors(cm, cols):
                                _spend_seat_mana(seat, c_cost)
                                if _resolve_stack_priority(seats, seat, cm, turn, is_critical=(cm.cmc >= 4)):
                                    seat.cmdr_on_board[ci] = True
                                    seat.cmdr_casts[ci] += 1
                                    seat.cmdr_entered_turn[ci] = turn
                                    seat.cmdr_loyalty[ci] = cm.starting_loyalty
                                    played = True
                                else:
                                    seat.cmdr_casts[ci] += 1
                                    played = True
                                break
                    # Planeswalker commander loyalty abilities (+1 draw 2, -3 polymorph)
                    if not played:
                        for ci, cm in enumerate(seat.cmdrs):
                            if not seat.cmdr_on_board[ci] or not cm.is_planeswalker:
                                continue
                            if cm.pw_polymorph_cost > 0 and seat.cmdr_loyalty[ci] >= cm.pw_polymorph_cost and seat.tokens:
                                seat.cmdr_loyalty[ci] -= cm.pw_polymorph_cost
                                seat.tokens.pop()
                                _polymorph_flip(seat, seats, turn, count=1)
                                break
                            elif cm.pw_plus_draw > 0:
                                seat.cmdr_loyalty[ci] += 1
                                _draw_seat(seat, cm.pw_plus_draw, mandatory=False)
                                if cm.pw_tucks_from_hand and seat.hand:
                                    b_idx = next((i for i, c in enumerate(seat.hand) if c.is_creature and c.cmc >= 7), None)
                                    tuck_c = seat.hand.pop(b_idx) if b_idx is not None else max(seat.hand, key=lambda c: c.cmc)
                                    if tuck_c in seat.hand:
                                        seat.hand.remove(tuck_c)
                                    seat.library.append(tuck_c)
                                break
                    if not played:
                        break

                if winner is not None:
                    break

                # 5. Combat against lowest-life alive opponent using real untapped blockers
                alive_opps = [o for o in seats if o.idx != s_idx and o.alive]
                if alive_opps:
                    atks: list[tuple[int, bool, bool]] = []
                    for p in seat.battlefield:
                        if p.card.is_creature and not p.tapped and (p.entered_turn < turn or p.card.has_haste):
                            atks.append((max(1, p.card.power), p.card.has_evasion, p.card.has_lifelink))
                    for ci, cm in enumerate(seat.cmdrs):
                        if seat.cmdr_on_board[ci] and cm.is_creature and (seat.cmdr_entered_turn[ci] < turn or cm.has_haste):
                            atks.append((max(1, cm.power), cm.has_evasion, cm.has_lifelink))
                    for tp, et, th, tf in seat.tokens:
                        if et < turn or th:
                            atks.append((max(1, tp), tf, False))
                    if atks:
                        unblockable = seat.bounce_lock or any(p.card.grants_team_unblockable for p in seat.battlefield)
                        half_blk = any(p.card.halves_opp_blockers for p in seat.battlefield)
                        target = min(alive_opps, key=lambda o: o.life)
                        if _has_creature_type_protection(target):
                            dmg = 0
                        else:
                            blks = [
                                b for b in target.battlefield
                                if b.card.is_creature and not b.tapped and (not half_blk or int(b.card.cmc) % 2 == 1)
                            ]
                            avail_fly = sum(1 for b in blks if b.card.has_evasion)
                            avail_gnd = len(blks) - avail_fly + len(target.tokens)
                            dmg = 0
                            for ap, afly, alife in atks:
                                if alife:
                                    seat.life += ap
                                if unblockable:
                                    dmg += ap
                                elif afly:
                                    if avail_fly > 0:
                                        avail_fly -= 1
                                    else:
                                        dmg += ap
                                else:
                                    if avail_gnd > 0:
                                        avail_gnd -= 1
                                    else:
                                        dmg += ap
                        if dmg > 0:
                            target.life = max(0, target.life - dmg)
                            seat.damage_dealt += dmg
                            if target.life == 0:
                                target.alive = False

                # Check last-player-standing victory
                if sum(1 for o in seats if o.alive) == 1 and seat.alive:
                    winner = s_idx
                    win_kind = "combat"
                    end_turn = turn
                    break

                # 6. End step & Cleanup discard
                seat.turn_burst_mana = 0
                for p in seat.battlefield:
                    if p.card.end_step_draw > 0:
                        _draw_seat(seat, p.card.end_step_draw, mandatory=p.card.has_mandatory_end_step_draw)
                        if not seat.alive:
                            break
                if seat.alive:
                    max_hand = max(
                        0,
                        7 - sum(
                            p.card.ast_opp_max_hand_reduction
                            for o in seats
                            if o.idx != s_idx and o.alive
                            for p in o.battlefield
                        ),
                    )
                    while len(seat.hand) > max_hand:
                        disc = max(seat.hand, key=lambda c: c.cmc)
                        seat.hand.remove(disc)
                        seat.graveyard.append(disc)

            if winner is not None:
                break

        game_lengths.append(end_turn)
        if winner is None:
            draws += 1
        else:
            wins[winner] += 1
            win_turns[winner].append(end_turn)
            if win_kind == "combo":
                combo_wins[winner] += 1
            elif win_kind == "alt":
                alt_wins[winner] += 1
            else:
                combat_wins[winner] += 1
        for i, st in enumerate(seats):
            if st.alive:
                survived_end[i] += 1
            if st.self_loss:
                self_losses[i] += 1
            drained_totals[i] += st.mana_drained
            counters_totals[i] += st.counters_cast
            counterwars_totals[i] += st.counterwars_won
            drawn_totals[i] += st.cards_drawn
            dmg_totals[i] += st.damage_dealt
            if st.drew_bouncer:
                drew_bouncer_games[i] += 1
                if winner == i:
                    wins_when_drew_bouncer[i] += 1
            if st.bosses_disrupted > 0:
                boss_disrupted_games[i] += 1
                if winner == i:
                    wins_after_boss_disrupted[i] += 1
            if st.bricked_no_bosses:
                bricked_games[i] += 1

    game_lengths.sort()
    seat_reports: list[PodSeatReport] = []
    for i, d in enumerate(decks):
        wt = sorted(win_turns[i])
        med_wt = float(wt[len(wt) // 2]) if wt else None
        seat_reports.append(
            PodSeatReport(
                name=d.name,
                wins=wins[i],
                win_rate_pct=round(100.0 * wins[i] / games, 1),
                combo_wins=combo_wins[i],
                combat_wins=combat_wins[i],
                alt_wins=alt_wins[i],
                median_win_turn=med_wt,
                survival_pct=round(100.0 * survived_end[i] / games, 1),
                self_losses=self_losses[i],
                mean_mana_drained=round(drained_totals[i] / games, 2),
                mean_counters_cast=round(counters_totals[i] / games, 2),
                mean_counterwars_won=round(counterwars_totals[i] / games, 2),
                mean_cards_drawn=round(drawn_totals[i] / games, 1),
                mean_damage_dealt=round(dmg_totals[i] / games, 1),
                drew_bouncer_games=drew_bouncer_games[i],
                wins_when_drew_bouncer=wins_when_drew_bouncer[i],
                win_rate_when_drew_bouncer_pct=round(100.0 * wins_when_drew_bouncer[i] / max(1, drew_bouncer_games[i]), 1),
                boss_disrupted_games=boss_disrupted_games[i],
                wins_after_boss_disrupted=wins_after_boss_disrupted[i],
                win_rate_after_boss_disrupted_pct=round(100.0 * wins_after_boss_disrupted[i] / max(1, boss_disrupted_games[i]), 1),
                bricked_no_bosses_left_pct=round(100.0 * bricked_games[i] / games, 1),
            )
        )

    return PodSimulationReport(
        games=games,
        max_turns=max_turns,
        draws=draws,
        median_game_length=float(game_lengths[len(game_lengths) // 2]),
        seats=seat_reports,
    )
