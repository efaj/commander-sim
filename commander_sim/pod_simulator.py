"""4-deck shared-battlefield Commander pod simulator with interactive stack priority."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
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
