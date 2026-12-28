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
    if any(p.card.grants_protection_or_silence and not p.card.is_instant_or_sorcery for p in caster.battlefield):
        return True
    if spell.cant_be_countered:
        return True

    def _find_best_counter(seat: _SeatState, target_c: CardProfile, is_own_turn: bool) -> tuple[CardProfile, int, bool, bool, int] | None:
        if _has_opposing_even_lock(seats, seat.idx):
            blocked_even = True
        else:
            blocked_even = False
        avail = _seat_untapped_mana(seat)
        cols = _seat_color_sources(seat)
        cands: list[tuple[int, int, CardProfile, int, bool]] = []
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
        # 2. Instant-speed spot removal / bounce (respects Void Winnower printed MV)
        for hc in opp.hand:
            if not hc.has_flash_or_instant or hc.interaction_kind != "spot_removal":
                continue
            if even_lock and int(hc.cmc) % 2 == 0:
                continue
            cost = 0 if (hc.free_with_commander and any(on for on in opp.cmdr_on_board)) else int(hc.cmc)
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
