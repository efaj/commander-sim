"""4-deck shared-battlefield Commander pod simulator with interactive stack priority."""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field
import random

from pydantic import BaseModel, Field

from commander_sim.advisories import (
    BRACKET_OVERVIEWS,
    EXPECTED_SETUP_TURNS,
    BracketAdvisory,
    BracketCriterionResult,
    evaluate_pod_seat_advisories,
    evaluate_pod_seat_criteria,
    format_advisory_line,
)
from commander_sim.combo_models import ComboLine
from commander_sim.simulator import BRACKET_PROFILES, BracketAudit, audit_deck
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
    expected_setup_turns: int = 0
    win_turn_histogram: dict[int, float] = Field(default_factory=dict)
    pct_win_before_setup_turns: float = 0.0
    p25_win_turn: float | None = None
    pct_abrupt_wins: float = 0.0
    audit: BracketAudit | None = None
    advisories: list[BracketAdvisory] = Field(default_factory=list)
    advisory_warnings: list[str] = Field(default_factory=list)
    bracket_overview: str = ""
    criteria_report: list[BracketCriterionResult] = Field(default_factory=list)


class PodSimulationReport(BaseModel):
    """Summary of a 4-deck shared-battlefield simulation run."""

    games: int
    max_turns: int
    draws: int
    median_game_length: float
    bracket: int = 5
    bracket_label: str = "Bracket 5 (Unlimited)"
    bracket_overview: str = ""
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


def _empty_mana_pool() -> dict[str, int]:
    return {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "ANY": 0}


@dataclass(slots=True)
class _StackItem:
    card: CardProfile
    controller: _SeatState
    origin: str  # "hand" | "command" | "exile" | "graveyard"
    cmdr_index: int | None = None
    target: _StackItem | None = None
    is_critical: bool = False
    countered: bool = False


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
    floating_mana: dict[str, int] = field(default_factory=_empty_mana_pool)
    pending_next_main: dict[str, int] = field(default_factory=_empty_mana_pool)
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


def _source_allowed_colors(seat: _SeatState, card: CardProfile) -> frozenset[str]:
    if card.mox_requires_legendary:
        ci = frozenset(c for cm in seat.cmdrs for c in cm.color_identity if c in ("W", "U", "B", "R", "G"))
        return ci if ci else frozenset({"C"})
    cols = frozenset(c for c in card.produced_mana if c in ("W", "U", "B", "R", "G", "C"))
    if cols:
        return cols
    return frozenset({"C"})


def _gather_untapped_sources(seat: _SeatState) -> list[tuple[_Perm, int, frozenset[str]]]:
    art_cnt = _seat_artifact_count(seat)
    has_leg = _seat_has_legendary_creature_or_pw(seat)
    sources: list[tuple[_Perm, int, frozenset[str]]] = []
    for lp in seat.lands:
        if not lp.tapped:
            sources.append((lp, max(1, lp.card.land_mana_amount), _source_allowed_colors(seat, lp.card)))
    for p in seat.battlefield:
        if p.tapped:
            continue
        if p.card.rock_burst_mana > 0:
            sources.append((p, p.card.rock_burst_mana, _source_allowed_colors(seat, p.card)))
        elif p.card.rock_net_mana > 0 and _rock_active_for_seat(p.card, art_cnt, has_leg):
            sources.append((p, p.card.rock_net_mana, _source_allowed_colors(seat, p.card)))
        elif p.card.is_dork and p.entered_turn < 999:
            sources.append((p, max(1, p.card.dork_mana), _source_allowed_colors(seat, p.card)))
    return sources


def _match_pips_to_sources(
    pips_needed: list[str],
    sources: list[tuple[_Perm, int, frozenset[str]]],
) -> dict[int, int] | None:
    """Return mapping source_idx -> pip_idx if all pips match distinct sources, else None."""
    # Order narrower pips/sources first via DFS augmenting paths
    adj = [
        [si for si, (_, _, allowed) in enumerate(sources) if pip in allowed]
        for pip in pips_needed
    ]
    adj_sorted = [sorted(lst, key=lambda si: (len(sources[si][2]), -sources[si][1])) for lst in adj]
    match_src: dict[int, int] = {}

    def _dfs(pi: int, seen: set[int]) -> bool:
        for si in adj_sorted[pi]:
            if si in seen:
                continue
            seen.add(si)
            if si not in match_src or _dfs(match_src[si], seen):
                match_src[si] = pi
                return True
        return False

    for pi in range(len(pips_needed)):
        if not _dfs(pi, set()):
            return None
    return match_src


def _plan_seat_payment(
    seat: _SeatState,
    card: CardProfile | None,
    total_cost: int,
) -> tuple[dict[str, int], dict[int, int], int, int, int] | None:
    """Return (float_used, matched_srcs, any_used, tr_used, generic_left) or None if unpayable."""
    if total_cost <= 0:
        return ({}, {}, 0, 0, 0)
    raw_pips: dict[str, int] = {}
    if card is not None:
        for col in ("W", "U", "B", "R", "G", "C"):
            cnt = card.pip_counts.get(col, 0)
            if cnt > 0:
                raw_pips[col] = cnt
    pip_sum = sum(raw_pips.values())
    generic_needed = max(0, total_cost - pip_sum)

    float_used: dict[str, int] = {}
    rem_pips: list[str] = []
    for col, need in raw_pips.items():
        have = seat.floating_mana.get(col, 0)
        use = min(have, need)
        if use > 0:
            float_used[col] = use
        for _ in range(need - use):
            rem_pips.append(col)

    sources = _gather_untapped_sources(seat)
    # Match remaining colored/C pips using floating ANY or Treasures only as fallback
    any_avail = seat.floating_mana.get("ANY", 0)
    tr_avail = max(0, seat.treasures - seat.tapped_treasures)
    any_used = 0
    tr_used = 0
    matched_srcs: dict[int, int] = {}

    if rem_pips:
        # Greedily try exact bipartite matching on all remaining pips first
        exact = _match_pips_to_sources(rem_pips, sources)
        if exact is not None:
            matched_srcs = exact
        else:
            # Cover unmatched colored pips with ANY then Treasures
            still: list[str] = []
            # Try matching as many as possible via augmenting paths
            match_src_partial: dict[int, int] = {}
            for pi, pip in enumerate(rem_pips):
                cands = sorted(
                    (si for si, (_, _, allowed) in enumerate(sources) if pip in allowed),
                    key=lambda si: (len(sources[si][2]), -sources[si][1]),
                )
                placed = False

                def _try_p(cur_p: str, cur_cands: list[int], seen: set[int]) -> bool:
                    for si in cur_cands:
                        if si in seen:
                            continue
                        seen.add(si)
                        if si not in match_src_partial:
                            match_src_partial[si] = pi
                            return True
                        prev_pi = match_src_partial[si]
                        prev_pip = rem_pips[prev_pi]
                        prev_cands = [sj for sj, (_, _, a2) in enumerate(sources) if prev_pip in a2]
                        if _try_p(prev_pip, prev_cands, seen):
                            match_src_partial[si] = pi
                            return True
                    return False

                if _try_p(pip, cands, set()):
                    placed = True
                if not placed:
                    still.append(pip)
            matched_srcs = match_src_partial
            for pip in still:
                if any_avail > 0:
                    any_avail -= 1
                    any_used += 1
                elif pip in ("W", "U", "B", "R", "G") and tr_avail > 0:
                    tr_avail -= 1
                    tr_used += 1
                else:
                    return None

    # Verify enough remaining mana covers generic_needed
    leftover_float = sum(
        seat.floating_mana.get(col, 0) - float_used.get(col, 0)
        for col in ("W", "U", "B", "R", "G", "C")
    )
    matched_leftover = sum(max(0, sources[si][1] - 1) for si in matched_srcs)
    unmatched_src_mana = sum(amt for si, (_, amt, _) in enumerate(sources) if si not in matched_srcs)
    avail_for_generic = leftover_float + matched_leftover + unmatched_src_mana + any_avail + tr_avail
    if avail_for_generic < generic_needed:
        return None
    return (float_used, matched_srcs, any_used, tr_used, generic_needed)


def _can_pay_seat_cost(seat: _SeatState, card: CardProfile | None, total_cost: int) -> bool:
    return _plan_seat_payment(seat, card, total_cost) is not None


def _pay_seat_cost(seat: _SeatState, card: CardProfile | None, total_cost: int) -> bool:
    plan = _plan_seat_payment(seat, card, total_cost)
    if plan is None:
        return False
    if total_cost <= 0:
        return True
    float_used, matched_srcs, any_used, tr_used, generic_needed = plan
    sources = _gather_untapped_sources(seat)
    for col, amt in float_used.items():
        seat.floating_mana[col] -= amt
    if any_used > 0:
        seat.floating_mana["ANY"] -= any_used
    if tr_used > 0:
        seat.treasures -= tr_used

    for si in matched_srcs:
        perm, amt, allowed = sources[si]
        perm.tapped = True
        if amt > 1:
            rem_u = amt - 1
            if generic_needed > 0:
                u = min(generic_needed, rem_u)
                generic_needed -= u
                rem_u -= u
            if rem_u > 0:
                fl_col = "C" if allowed == frozenset({"C"}) else next(iter(allowed))
                seat.floating_mana[fl_col] += rem_u

    # Spend generic mana: floating C -> floating W..G -> untapped C-only -> untapped colored (non-U first) -> ANY -> Treasures
    for col in ("C", "W", "R", "G", "B", "U"):
        if generic_needed <= 0:
            break
        hv = seat.floating_mana.get(col, 0)
        if hv > 0:
            u = min(generic_needed, hv)
            seat.floating_mana[col] -= u
            generic_needed -= u

    if generic_needed > 0:
        rem_srcs = sorted(
            (sources[si] for si in range(len(sources)) if si not in matched_srcs and not sources[si][0].tapped),
            key=lambda s: (0 if s[2] == frozenset({"C"}) else 1, 1 if "U" in s[2] else 0, len(s[2]), -s[1]),
        )
        for perm, amt, allowed in rem_srcs:
            if generic_needed <= 0:
                break
            perm.tapped = True
            if amt >= generic_needed:
                rem_u = amt - generic_needed
                generic_needed = 0
                if rem_u > 0:
                    fl_col = "C" if allowed == frozenset({"C"}) else next(iter(allowed))
                    seat.floating_mana[fl_col] += rem_u
            else:
                generic_needed -= amt

    if generic_needed > 0 and seat.floating_mana.get("ANY", 0) > 0:
        u = min(generic_needed, seat.floating_mana["ANY"])
        seat.floating_mana["ANY"] -= u
        generic_needed -= u
    if generic_needed > 0 and seat.treasures > seat.tapped_treasures:
        u = min(generic_needed, seat.treasures - seat.tapped_treasures)
        seat.treasures -= u
        generic_needed -= u
    return True


def _seat_color_sources(seat: _SeatState) -> dict[str, int]:
    cols = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0}
    for c in cols:
        cols[c] += seat.floating_mana.get(c, 0)
    for _, _, allowed in _gather_untapped_sources(seat):
        for c in allowed:
            if c in cols:
                cols[c] += 1
    avail_w = max(0, seat.treasures - seat.tapped_treasures) + seat.floating_mana.get("ANY", 0)
    if avail_w > 0:
        for c in cols:
            cols[c] += avail_w
    return cols


def _seat_untapped_mana(seat: _SeatState, *, include_treasures: bool = True) -> int:
    total = sum(seat.floating_mana.values())
    for _, amt, _ in _gather_untapped_sources(seat):
        total += amt
    if include_treasures:
        total += max(0, seat.treasures - seat.tapped_treasures)
    return total


def _spend_seat_mana(seat: _SeatState, amount: int) -> None:
    _pay_seat_cost(seat, None, amount)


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


def _cast_via_stack(
    seats: list[_SeatState],
    caster: _SeatState,
    spell: CardProfile,
    turn: int,
    *,
    origin: str = "hand",
    is_critical: bool,
    eff_cost: int = 0,
    free_cast: bool = False,
    cmdr_index: int | None = None,
) -> bool:
    """Put spell onto an explicit LIFO stack zone from origin, resolve counterwars, return True if it resolves."""
    # 1. Move spell from its origin zone onto the stack FIRST (prevents self-pitching!)
    if origin == "hand" and spell in caster.hand:
        caster.hand.remove(spell)
    elif origin == "exile" and spell in caster.exile:
        caster.exile.remove(spell)
    elif origin == "graveyard" and spell in caster.graveyard:
        caster.graveyard.remove(spell)
    elif origin == "command" and cmdr_index is not None:
        caster.cmdr_casts[cmdr_index] += 1

    # 2. Pay casting cost + life cost
    if eff_cost > 0 and not free_cast:
        _pay_seat_cost(caster, spell, eff_cost)
    elif eff_cost > 0:
        _pay_seat_cost(caster, None, eff_cost)
    if spell.life_cost_on_cast > 0:
        caster.life = max(0, caster.life - spell.life_cost_on_cast)

    root = _StackItem(
        card=spell,
        controller=caster,
        origin=origin,
        cmdr_index=cmdr_index,
        is_critical=is_critical,
    )
    stack: list[_StackItem] = [root]

    # 3. Fire cast triggers (e.g., Rhystic/Remora)
    _apply_tax_triggers(seats, caster, spell)

    off_turn_tax = sum(
        p.card.off_turn_spell_tax
        for s in seats
        if s.alive
        for p in s.battlefield
        if p.card.off_turn_spell_tax > 0
    )

    def _find_best_counter(
        seat: _SeatState,
        target_c: CardProfile,
        is_own_turn: bool,
    ) -> tuple[CardProfile, int, bool, bool, int] | None:
        blocked_even = _has_opposing_even_lock(seats, seat.idx)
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
            pay_card: CardProfile | None = None if use_free else hc
            cost += extra_tax
            if _can_pay_seat_cost(seat, pay_card, cost):
                prio = 0 if (hc.ast_counter_next_main_mana_mode != "none" and not use_free) else (1 if use_free else 2)
                cands.append((prio, cost, hc, cost, use_free, needs_pitch, life_cost))
        if not cands:
            return None
        cands.sort(key=lambda x: (x[0], x[1], x[2].cmc))
        _, _, best_c, best_cost, is_free, needs_pitch, life_cost = cands[0]
        return best_c, best_cost, is_free, needs_pitch, life_cost

    # 4. LIFO Stack priority & resolution loop
    while stack:
        top = stack[-1]
        protected = (
            top.card.cant_be_countered
            or top.controller.silence_until_turn == turn
            or any(
                p.card.grants_protection_or_silence
                and not p.card.is_instant_or_sorcery
                and p.card.off_turn_spell_tax == 0
                for p in top.controller.battlefield
            )
        )
        added_response = False
        if not protected:
            for off in (1, 2, 3):
                resp = seats[(top.controller.idx + off) % 4]
                if not resp.alive:
                    continue
                if top.target is None:
                    # Anyone else may counter a critical root spell (or Mana Drain >=3 MV)
                    if resp is top.controller:
                        continue
                else:
                    # Defend your own spell on the stack inside a counterwar
                    if resp is not top.target.controller or not root.is_critical:
                        continue
                is_own_turn = resp is caster
                found = _find_best_counter(resp, top.card, is_own_turn=is_own_turn)
                if found is None and top.is_critical:
                    for _dig in range(2):
                        if _activate_pay_life_draw(resp, max_activations=1, min_life_buffer=5) == 0:
                            break
                        found = _find_best_counter(resp, top.card, is_own_turn=is_own_turn)
                        if found is not None:
                            break
                if found is None:
                    continue
                c_card, c_cost, is_free, c_pitch, c_life = found
                if top.target is None and not top.is_critical and not (
                    c_card.ast_counter_next_main_mana_mode != "none" and not is_free and top.card.cmc >= 3
                ):
                    continue
                if c_card.counter_soft_tax > 0 and _seat_untapped_mana(top.controller) >= c_card.counter_soft_tax + 2:
                    continue
                # Move counter from hand to stack BEFORE paying/pitching!
                resp.hand.remove(c_card)
                _pay_seat_cost(resp, None if is_free else c_card, c_cost)
                resp.life = max(0, resp.life - c_life)
                if c_pitch:
                    pitch_c = next((o for o in resp.hand if not o.is_land), None)
                    if pitch_c is not None:
                        resp.hand.remove(pitch_c)
                        resp.exile.append(pitch_c)
                resp.counters_cast += 1
                stack.append(
                    _StackItem(
                        card=c_card,
                        controller=resp,
                        origin="hand",
                        target=top,
                        is_critical=True,
                    )
                )
                added_response = True
                break
        if added_response:
            continue

        # All players passed priority on stack[-1] — resolve it!
        item = stack.pop()
        if item.target is not None:
            if item.target in stack:
                stack.remove(item.target)
                item.target.countered = True
                item.controller.counterwars_won += 1
                # Route countered target to its proper zone
                if item.target.origin == "command":
                    pass
                elif item.card.counter_exiles_target:
                    item.target.controller.exile.append(item.target.card)
                else:
                    item.target.controller.graveyard.append(item.target.card)
                # Generic counterspell resolution side effects
                if item.card.ast_counter_next_main_mana_mode == "colorless":
                    mv_d = int(item.target.card.cmc)
                    item.controller.pending_next_main["C"] += mv_d
                    item.controller.mana_drained += mv_d
                elif item.card.ast_counter_next_main_mana_mode == "any":
                    item.controller.pending_next_main["ANY"] += int(item.target.card.cmc)
                if item.card.counter_grants_target_treasures > 0:
                    item.target.controller.treasures += item.card.counter_grants_target_treasures
                if item.card.counter_grants_target_bird:
                    item.target.controller.tokens.append((2, turn, False, True))
            item.controller.graveyard.append(item.card)
        elif item is root:
            return True

    return not root.countered


def _resolve_stack_priority(
    seats: list[_SeatState],
    caster: _SeatState,
    spell: CardProfile,
    turn: int,
    *,
    is_critical: bool,
) -> bool:
    """Compatibility wrapper over explicit LIFO _cast_via_stack for unit tests and callers."""
    return _cast_via_stack(
        seats,
        caster,
        spell,
        turn,
        origin="external",
        is_critical=is_critical,
        eff_cost=0,
        free_cast=True,
    )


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


def _seat_inst_sorc_discount(seat: _SeatState) -> int:
    disc = 0
    for p in seat.battlefield:
        if p.card.cost_reducer_amount > 0 and p.card.cost_reducer_scope in ("all", "instant_sorcery"):
            disc += p.card.cost_reducer_amount
        if p.card.token_spell_cost_reduction:
            disc += len(seat.tokens)
    for ci, cm in enumerate(seat.cmdrs):
        if not seat.cmdr_on_board[ci]:
            continue
        if cm.cost_reducer_amount > 0 and cm.cost_reducer_scope in ("all", "instant_sorcery"):
            disc += cm.cost_reducer_amount
        if cm.token_spell_cost_reduction:
            disc += len(seat.tokens)
    return disc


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


def _prepare_pod_opening_hand(
    deck: PodDeckInput,
    cmdrs: list[CardProfile],
    rng: random.Random,
) -> tuple[list[CardProfile], deque[CardProfile]]:
    """Commander free-first-mulligan (CR 103.5c) + cEDH gas/fixing/boss-bottoming London Mulligan."""
    has_poly_theme = any(c.pw_polymorph_cost > 0 for c in cmdrs) or (
        sum(1 for c in deck.mainboard if c.is_polymorph_spell) >= 3
    )
    ci_cols = {col for cm in cmdrs for col in cm.color_identity if col in ("W", "U", "B", "R", "G")}
    lib_list = list(deck.mainboard)
    hand: list[CardProfile] = []
    rest_lib: list[CardProfile] = []

    for mulls in range(4):  # 0=7, 1=FREE 7, 2=6, 3=5
        rng.shuffle(lib_list)
        seven = lib_list[:7]
        rest_lib = lib_list[7:]
        land_cnt = sum(1 for c in seven if c.is_land or c.is_mdfc_land)
        low_arts = sum(1 for c in seven if "Artifact" in c.card_types and not c.is_land and c.cmc <= 1)
        active_t1_fast = 0
        for c in seven:
            if c.cmc == 0 and c.rock_net_mana > 0:
                if c.mox_pitch_type == "land" and land_cnt < 2:
                    continue
                if c.mox_pitch_type == "nonland" and not any(o is not c and not o.is_land and "Artifact" not in o.card_types for o in seven):
                    continue
                if c.mox_metalcraft and low_arts < 3:
                    continue
                if c.mox_requires_legendary and not any(cm.cmc <= 2 for cm in cmdrs):
                    continue
                active_t1_fast += 1
            elif c.cmc == 1 and land_cnt >= 1 and (c.rock_net_mana > 0 or c.rock_burst_mana > 0 or c.is_dork):
                active_t1_fast += 1
        early_mana = land_cnt + active_t1_fast
        n_bosses = sum(1 for c in seven if c.is_creature and c.cmc >= 7) if has_poly_theme else 0
        has_tuck = any(c.tucks_from_hand_to_top > 0 for c in seven)
        opener_cols = {
            col
            for c in seven
            if (c.is_land or c.is_mdfc_land or (c.cmc <= 1 and c.rock_net_mana > 0 and not c.mox_requires_legendary))
            for col in c.produced_mana
            if col in ci_cols
        }
        color_ok = len(opener_cols) >= min(2, len(ci_cols))
        has_plan = any(
            (c.draw_engine and c.cmc <= 3)
            or (c.tutor_target != "none" and c.cmc <= 2)
            or (c.is_polymorph_spell and early_mana >= 3)
            or bool(c.combo_tags)
            for c in seven
        ) or (early_mana >= 4 and any(cm.cmc <= 5 for cm in cmdrs))

        if mulls == 0:
            keep = 2 <= land_cnt <= 4 and early_mana >= 2 and color_ok and has_plan and (n_bosses == 0 or (n_bosses == 1 and has_tuck))
        elif mulls == 1:
            keep = 2 <= land_cnt <= 4 and early_mana >= 2 and color_ok and (has_plan or early_mana >= 3) and n_bosses <= 1
        elif mulls == 2:
            keep = 1 <= land_cnt <= 5 and early_mana >= 2 and (has_plan or n_bosses <= 1)
        else:
            keep = True

        if keep:
            hand = list(seven)
            bottom_n = 0 if mulls <= 1 else (mulls - 1)
            for _ in range(bottom_n):
                if not hand:
                    break
                if has_poly_theme:
                    boss_i = next((i for i, c in enumerate(hand) if c.is_creature and c.cmc >= 7), None)
                    if boss_i is not None:
                        rest_lib.append(hand.pop(boss_i))
                        continue
                extra_lands = [i for i, c in enumerate(hand) if c.is_land or c.is_mdfc_land]
                if len(extra_lands) > 3:
                    rest_lib.append(hand.pop(extra_lands[-1]))
                    continue
                worst_i = max(
                    range(len(hand)),
                    key=lambda i: (0 if (hand[i].is_land or hand[i].is_free_interaction) else 1, hand[i].cmc),
                )
                rest_lib.append(hand.pop(worst_i))
            break
    return hand, deque(rest_lib)


def simulate_pod(
    decks: list[PodDeckInput],
    *,
    games: int = 400,
    max_turns: int = 10,
    seed: int = 42,
    bracket: int = 5,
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
            hand, lib_dq = _prepare_pod_opening_hand(d, cmdrs, rng)
            st = _SeatState(
                idx=idx,
                deck=d,
                cmdrs=cmdrs,
                combos=compiled[idx],
                library=lib_dq,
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

                # 4. Main Phase: load delayed floating mana (e.g. Mana Drain {C})
                seat.floating_mana = dict(seat.pending_next_main)
                seat.pending_next_main = _empty_mana_pool()
                _try_remove_opposing_lock_or_boss(seat, seats, turn)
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
                    inst_disc = _seat_inst_sorc_discount(seat)
                    played = False

                    def _eff_sp_mv(c: CardProfile) -> int:
                        red = (opp_alive_cnt if c.has_undaunted else 0) + (
                            inst_disc if c.is_instant_or_sorcery else 0
                        )
                        return max(c.colored_pips, int(c.cmc) - red)

                    def _can_pitch_mox(c: CardProfile) -> bool:
                        if c.mox_pitch_type == "nonland":
                            return any(
                                o is not c and not o.is_land and "Artifact" not in o.card_types
                                for o in seat.hand
                            )
                        if c.mox_pitch_type == "land":
                            return any(o is not c and (o.is_land or o.is_mdfc_land) for o in seat.hand)
                        return True

                    def _ritual_helps_now(rit: CardProfile) -> bool:
                        if rit.ritual_net_mana <= 0:
                            return True
                        if rit.impulse_draw > 0 or rit.draw_burst > 0:
                            return True
                        if not _can_pay_seat_cost(seat, rit, int(rit.cmc)):
                            return False
                        # Snapshot pool/tapped state and test whether casting rit unlocks a real spell/commander
                        saved_fl = dict(seat.floating_mana)
                        saved_lands = [lp.tapped for lp in seat.lands]
                        saved_bf = [p.tapped for p in seat.battlefield]
                        saved_tr = seat.treasures
                        try:
                            _pay_seat_cost(seat, rit, int(rit.cmc))
                            bonus = rit.ritual_threshold_bonus if len(seat.graveyard) >= 7 else 0
                            seat.floating_mana[rit.ritual_mana_color] += int(rit.cmc) + rit.ritual_net_mana + bonus
                            for ci_t, cm_t in enumerate(seat.cmdrs):
                                if not seat.cmdr_on_board[ci_t] and not (even_lock and int(cm_t.cmc) % 2 == 0):
                                    c_cost_t = int(cm_t.cmc) + 2 * seat.cmdr_casts[ci_t]
                                    if _can_pay_seat_cost(seat, cm_t, c_cost_t):
                                        return True
                            for h_t in seat.hand:
                                if h_t is rit or h_t.is_land or h_t.is_mdfc_land or h_t.is_interaction:
                                    continue
                                if even_lock and int(h_t.cmc) % 2 == 0:
                                    continue
                                if h_t.cmc >= 3 or h_t.is_polymorph_spell or h_t.tutor_target != "none":
                                    e_t = _eff_sp_mv(h_t)
                                    if _can_pay_seat_cost(seat, h_t, e_t):
                                        return True
                            return False
                        finally:
                            seat.floating_mana = saved_fl
                            for lp, tv in zip(seat.lands, saved_lands):
                                lp.tapped = tv
                            for p, tv in zip(seat.battlefield, saved_bf):
                                p.tapped = tv
                            seat.treasures = saved_tr

                    cands = sorted(
                        (
                            c
                            for c in seat.hand
                            if not c.is_land
                            and not c.is_mdfc_land
                            and not c.is_interaction
                            and not (c.grants_protection_or_silence and c.is_instant_or_sorcery)
                            and not (even_lock and int(c.cmc) % 2 == 0)
                            and _can_pay_seat_cost(seat, c, _eff_sp_mv(c))
                            and _can_pitch_mox(c)
                            and _ritual_helps_now(c)
                        ),
                        key=lambda c: (
                            0 if (c.cmc == 0 or c.rock_net_mana > 0 or c.rock_burst_mana > 0 or c.ritual_net_mana > 0 or c.ast_ritual_per != "none" or c.untaps_all_lands) else (
                                1 if (c.creates_tokens_on_cast > 0 or c.has_x_tokens) else (
                                    2 if (c.is_polymorph_spell or c.draw_engine or c.has_x_draw or c.tutor_target != "none") else 3
                                )
                            ),
                            c.cmc,
                        ),
                    )
                    if cands:
                        sp = cands[0]
                        eff_sp_cost = _eff_sp_mv(sp)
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
                        if _cast_via_stack(
                            seats,
                            seat,
                            sp,
                            turn,
                            origin="hand",
                            is_critical=is_crit,
                            eff_cost=eff_sp_cost,
                        ):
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
                                    seat.floating_mana[sp.ritual_mana_color] += int(sp.cmc) + sp.ritual_net_mana + bonus
                                elif sp.ast_ritual_per != "none":
                                    if sp.ast_ritual_per == "creatures_you_control":
                                        r_cnt = sum(1 for p in seat.battlefield if p.card.is_creature) + sum(1 for ci_r, on_r in enumerate(seat.cmdr_on_board) if on_r and seat.cmdrs[ci_r].is_creature) + len(seat.tokens)
                                    elif sp.ast_ritual_per == "tokens":
                                        r_cnt = len(seat.tokens)
                                    elif sp.ast_ritual_per == "lands":
                                        r_cnt = len(seat.lands)
                                    else:
                                        r_cnt = len(seat.graveyard)
                                    seat.floating_mana[sp.ritual_mana_color or "R"] += r_cnt * max(1, sp.ast_ritual_base)
                                elif sp.untaps_all_lands:
                                    for lp_u in seat.lands:
                                        lp_u.tapped = False
                                if sp.has_x_tokens:
                                    x_val_p = max(1, min(15, avail - eff_sp_cost + inst_disc))
                                    seat.tokens.extend(
                                        (sp.spawned_token_power, turn, sp.tokens_have_haste or sp.grants_team_haste_until_eot, False)
                                        for _ in range(x_val_p)
                                    )
                                if sp.has_x_draw and len(seat.library) > 5:
                                    x_drw_p = max(1, min(10, avail - eff_sp_cost + inst_disc, len(seat.library) - 5))
                                    _draw_seat(seat, x_drw_p, mandatory=False)
                                if sp.x_damage_each_opp_mult > 0 and sp.has_x_cost:
                                    x_dmg_p = max(1, (avail - eff_sp_cost + inst_disc) // max(1, sp.x_cost_multiplier))
                                    hit_p = x_dmg_p * sp.x_damage_each_opp_mult
                                    for o in seats:
                                        if o.idx != s_idx and o.alive:
                                            o.life -= hit_p
                                            seat.damage_dealt += hit_p
                                            if o.life <= 0:
                                                o.alive = False
                            else:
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
                                    seat.floating_mana[sp.burst_mana_color] += sp.rock_burst_mana
                        played = True
                    # Cast commander if affordable and not on board
                    if not played:
                        for ci, cm in enumerate(seat.cmdrs):
                            if seat.cmdr_on_board[ci]:
                                continue
                            if even_lock and int(cm.cmc) % 2 == 0:
                                continue
                            c_cost = int(cm.cmc) + 2 * seat.cmdr_casts[ci]
                            if _can_pay_seat_cost(seat, cm, c_cost):
                                if _cast_via_stack(
                                    seats,
                                    seat,
                                    cm,
                                    turn,
                                    origin="command",
                                    is_critical=(cm.cmc >= 4),
                                    eff_cost=c_cost,
                                    cmdr_index=ci,
                                ):
                                    seat.cmdr_on_board[ci] = True
                                    seat.cmdr_entered_turn[ci] = turn
                                    seat.cmdr_loyalty[ci] = cm.starting_loyalty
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

                # 5. Empty main-phase floating mana before combat
                seat.floating_mana = _empty_mana_pool()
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
                seat.floating_mana = _empty_mana_pool()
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
    prof = BRACKET_PROFILES.get(bracket, BRACKET_PROFILES[5])
    setup_turns = EXPECTED_SETUP_TURNS.get(prof.bracket, 0)
    overview_text = BRACKET_OVERVIEWS.get(prof.bracket, BRACKET_OVERVIEWS[5])["overview"]
    seat_reports: list[PodSeatReport] = []
    for i, d in enumerate(decks):
        wt = sorted(win_turns[i])
        med_wt = float(wt[len(wt) // 2]) if wt else None
        wt_counts: Counter[int] = Counter(wt)
        win_hist = {t: round(100.0 * wt_counts[t] / games, 1) for t in range(1, max_turns + 1)}
        early_wins = sum(1 for t in wt if t < setup_turns) if setup_turns > 0 else 0
        pct_early = round(100.0 * early_wins / games, 1) if setup_turns > 0 else 0.0
        p25_wt: float | None = None
        cum = 0
        for t_key in range(1, max_turns + 1):
            cum += wt_counts[t_key]
            if (100.0 * cum / games) >= 25.0:
                p25_wt = float(t_key)
                break
        abrupt_pct = (
            round(100.0 * (combo_wins[i] + alt_wins[i]) / wins[i], 1)
            if wins[i] >= 3
            else 0.0
        )
        seat_audit = audit_deck(
            d.commander,
            d.mainboard,
            partner_commander=d.partner_commander,
            bracket=prof.bracket,
            combos=d.combos,
            profile=prof,
        )
        all_seat_cards = [d.commander] + ([d.partner_commander] if d.partner_commander else []) + list(d.mainboard)
        seat_advs = evaluate_pod_seat_advisories(
            prof.bracket,
            seat_audit,
            all_seat_cards,
            d.combos,
            wins=wins[i],
            games=games,
            pct_win_before_setup_turns=pct_early,
            early_wins=early_wins,
            median_win_turn=med_wt,
            p25_win_turn=p25_wt,
            pct_abrupt_wins=abrupt_pct,
        )
        seat_adv_lines = [format_advisory_line(a) for a in seat_advs]
        seat_criteria = evaluate_pod_seat_criteria(
            prof.bracket,
            seat_audit,
            all_seat_cards,
            d.combos,
            wins=wins[i],
            games=games,
            combo_wins=combo_wins[i],
            combat_wins=combat_wins[i],
            alt_wins=alt_wins[i],
            mean_damage_dealt=round(dmg_totals[i] / games, 1),
            mean_counters_cast=round(counters_totals[i] / games, 2),
            mean_counterwars_won=round(counterwars_totals[i] / games, 2),
            survival_pct=round(100.0 * survived_end[i] / games, 1),
            pct_win_before_setup_turns=pct_early,
            early_wins=early_wins,
            median_win_turn=med_wt,
            p25_win_turn=p25_wt,
            pct_abrupt_wins=abrupt_pct,
        )
        seat_audit.advisories = seat_advs
        seat_audit.advisory_warnings = seat_adv_lines
        seat_audit.bracket_overview = overview_text
        seat_audit.criteria_report = seat_criteria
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
                expected_setup_turns=setup_turns,
                win_turn_histogram=win_hist,
                pct_win_before_setup_turns=pct_early,
                p25_win_turn=p25_wt,
                pct_abrupt_wins=abrupt_pct,
                audit=seat_audit,
                advisories=seat_advs,
                advisory_warnings=seat_adv_lines,
                bracket_overview=overview_text,
                criteria_report=seat_criteria,
            )
        )

    return PodSimulationReport(
        games=games,
        max_turns=max_turns,
        draws=draws,
        median_game_length=float(game_lengths[len(game_lengths) // 2]),
        bracket=prof.bracket,
        bracket_label=prof.label,
        bracket_overview=overview_text,
        seats=seat_reports,
    )
