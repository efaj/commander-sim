"""Unit tests for the standalone `commander_sim` package and Pyodide JSON bridge."""

from __future__ import annotations

import json
from typing import Any

from commander_sim import (
    audit_deck,
    build_agent_optimization_prompt,
    parse_decklist,
    parse_spellbook_included,
    profile_card,
    resolve_bracket_profile,
    simulate_deck,
)
from commander_sim.browser_entry import parse_deck_input_json, run_browser_simulation_json


def _card(
    name: str,
    *,
    mana_cost: str = "",
    cmc: float = 0.0,
    type_line: str = "Artifact",
    oracle_text: str = "",
    power: str = "",
    color_identity: list[str] | None = None,
    produced_mana: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "mana_cost": mana_cost,
        "cmc": cmc,
        "type_line": type_line,
        "oracle_text": oracle_text,
        "power": power,
        "color_identity": color_identity or [],
        "produced_mana": produced_mana or [],
    }


def _sample_deck_dicts() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cmdr = _card(
        "Arcane Tactician",
        mana_cost="{1}{U}{B}",
        cmc=3.0,
        type_line="Legendary Creature — Human Wizard",
        oracle_text="Whenever you cast an instant or sorcery spell, draw a card.",
        power="2",
        color_identity=["U", "B"],
    )
    main: list[dict[str, Any]] = []
    for i in range(18):
        main.append(
            _card(f"Island {i}", type_line="Basic Land — Island", produced_mana=["U"], color_identity=["U"])
            if i == 0
            else _card("Island", type_line="Basic Land — Island", produced_mana=["U"])
        )
    for _ in range(18):
        main.append(_card("Swamp", type_line="Basic Land — Swamp", produced_mana=["B"]))
    main.append(
        _card(
            "Sol Ring",
            mana_cost="{1}",
            cmc=1.0,
            type_line="Artifact",
            oracle_text="{T}: Add {C}{C}.",
            produced_mana=["C"],
        )
    )
    main.append(
        _card(
            "Counterspell",
            mana_cost="{U}{U}",
            cmc=2.0,
            type_line="Instant",
            oracle_text="Counter target spell.",
            color_identity=["U"],
        )
    )
    for i in range(61):
        main.append(
            _card(
                f"Scholarly Cantrip {i}",
                mana_cost="{1}{U}",
                cmc=2.0,
                type_line="Instant",
                oracle_text="Draw a card.",
                color_identity=["U"],
            )
        )
    return [cmdr], main


def test_parse_decklist_and_json_bridge() -> None:
    raw = "# Commander\n1x Arcane Tactician\n\n# Mainboard\n1x Sol Ring\n35x Island\n"
    parsed = parse_decklist(raw, strict_100=False)
    assert parsed.commanders == ["Arcane Tactician"]
    assert len(parsed.mainboard) == 36
    bridge = json.loads(parse_deck_input_json(raw))
    assert bridge["commanders"] == ["Arcane Tactician"]
    assert bridge["explicit_commander"] is True


def test_simulate_audit_and_prompt() -> None:
    cmdrs, main = _sample_deck_dicts()
    cmdr_p = profile_card(cmdrs[0], is_commander=True)
    main_p = [profile_card(c, is_commander=False) for c in main]

    rep = simulate_deck(cmdr_p, main_p, runs=250, turns=8, seed=42, bracket=3)
    audit = audit_deck(cmdr_p, main_p, bracket=3)
    assert rep.runs == 250
    assert rep.audit.land_count == audit.land_count == 36

    prompt = build_agent_optimization_prompt(
        cmdr_p,
        main_p,
        rep,
        optimization_goal="b3_strict",
        locked_cards=["Sol Ring"],
        deck_name="Test Tactics",
    )
    assert "Sol Ring" in prompt
    assert "Bracket 3" in prompt


def test_browser_entry_single_and_ab() -> None:
    cmdrs, main = _sample_deck_dicts()
    main_b = list(main[:-1]) + [
        _card(
            "Arcane Signet",
            mana_cost="{2}",
            cmc=2.0,
            type_line="Artifact",
            oracle_text="{T}: Add one mana of any color in your commander's color identity.",
            produced_mana=["U", "B"],
        )
    ]
    payload = {
        "bracket": 3,
        "runs": 250,
        "turns": 8,
        "seed": 42,
        "optimization_goal": "b3_anti_meta",
        "constraints_note": "Keep budget reasonable",
        "must_keep_cards": ["Counterspell"],
        "profile_overrides": {"opponent_speed": "faster", "cmdr_cast_disrupt_prob": 0.3},
        "deck_a": {
            "label": "Deck A",
            "deck_name": "Baseline",
            "commanders": cmdrs,
            "mainboard": main,
            "explicit_commander": True,
            "spellbook_included": [],
        },
        "deck_b": {
            "label": "Deck B",
            "deck_name": "Candidate",
            "commanders": cmdrs,
            "mainboard": main_b,
            "explicit_commander": True,
            "spellbook_included": [],
        },
    }
    res = json.loads(run_browser_simulation_json(json.dumps(payload)))
    assert res["bracket"] == 3
    assert res["comparison"]["total_swaps"] == 1
    assert "Arcane Signet" in res["comparison"]["added_in_b"]
    assert "Counterspell" in res["agent_prompt_markdown"]
    assert resolve_bracket_profile(2).bracket == 2
    assert parse_spellbook_included([]) == []


def test_auto_counter_per_turn_not_implied_self_protection() -> None:
    """Baitable once-per-turn spell counters must not imply full intrinsic self-protection."""
    boss = profile_card(
        _card(
            "Synthetic Counter Boss",
            mana_cost="{5}{U}{U}",
            cmc=7.0,
            type_line="Legendary Creature — Praetor",
            oracle_text=(
                "Whenever an opponent casts an artifact, instant, or sorcery spell, "
                "counter that spell. This ability triggers only once each turn."
            ),
            power="5",
            color_identity=["U"],
        )
    )
    assert boss.auto_counter_per_turn is True
    assert boss.has_intrinsic_self_protection is False


def test_activated_pay_life_draw_and_lifelink() -> None:
    """Pay-N-life draw-N creatures should tag and draw substantially more cards in simulation."""
    draw_boss = profile_card(
        _card(
            "Synthetic Life Draw Demon",
            mana_cost="{4}{B}{B}{B}{B}",
            cmc=8.0,
            type_line="Legendary Creature — Demon",
            oracle_text="Flying, lifelink\nPay 7 life: Draw seven cards.",
            power="7",
            color_identity=["B"],
        )
    )
    assert draw_boss.activated_pay_life_draw_cost == 7
    assert draw_boss.activated_pay_life_draw_count == 7
    assert draw_boss.has_lifelink is True

    vanilla_boss = profile_card(
        _card(
            "Synthetic Vanilla Flyer",
            mana_cost="{6}{B}{B}",
            cmc=8.0,
            type_line="Creature — Demon",
            oracle_text="Flying",
            power="7",
            color_identity=["B"],
        )
    )
    cmdr = profile_card(
        _card(
            "Synthetic Reanimate Cmdr",
            mana_cost="{1}{B}",
            cmc=2.0,
            type_line="Legendary Creature — Wizard",
            oracle_text="",
            power="2",
            color_identity=["B"],
        ),
        is_commander=True,
    )
    swamp = profile_card(_card("Swamp", type_line="Basic Land — Swamp", produced_mana=["B"]))
    cheat = profile_card(
        _card(
            "Synthetic Reanimate Spell",
            mana_cost="{B}",
            cmc=1.0,
            type_line="Sorcery",
            oracle_text="Return target creature card from your graveyard to the battlefield. You lose life equal to its mana value.",
            color_identity=["B"],
        )
    )
    entomb = profile_card(
        _card(
            "Synthetic Entomb",
            mana_cost="{B}",
            cmc=1.0,
            type_line="Instant",
            oracle_text="Search your library for a card, put that card into your graveyard, then shuffle.",
            color_identity=["B"],
        )
    )
    mb_d = [swamp for _ in range(40)] + [entomb for _ in range(25)] + [cheat for _ in range(25)] + [draw_boss for _ in range(9)]
    mb_v = [swamp for _ in range(40)] + [entomb for _ in range(25)] + [cheat for _ in range(25)] + [vanilla_boss for _ in range(9)]
    rep_d = simulate_deck(cmdr, mb_d, runs=200, turns=6, seed=42, bracket=4)
    rep_v = simulate_deck(cmdr, mb_v, runs=200, turns=6, seed=42, bracket=4)
    assert rep_d.mean_cards_seen_by_t6 > rep_v.mean_cards_seen_by_t6 + 3.0


def test_extra_beginning_phase_untap_and_draw() -> None:
    """Extra beginning phase creatures should tag and draw more cards with untapped reactive mana."""
    sphinx = profile_card(
        _card(
            "Synthetic Second Phase Sphinx",
            mana_cost="{6}{U}{U}",
            cmc=8.0,
            type_line="Creature — Sphinx",
            oracle_text=(
                "Flying\nAt the beginning of each of your postcombat main phases, "
                "there is an additional beginning phase after this phase."
            ),
            power="6",
            color_identity=["U"],
        )
    )
    assert sphinx.extra_beginning_phase is True

    vanilla = profile_card(
        _card(
            "Synthetic Vanilla Sphinx",
            mana_cost="{6}{U}{U}",
            cmc=8.0,
            type_line="Creature — Sphinx",
            oracle_text="Flying",
            power="6",
            color_identity=["U"],
        )
    )
    cmdr = profile_card(
        _card(
            "Synthetic Poly Cmdr",
            mana_cost="{2}{U}",
            cmc=3.0,
            type_line="Legendary Creature — Wizard",
            oracle_text="",
            power="2",
            color_identity=["U"],
        ),
        is_commander=True,
    )
    island = profile_card(_card("Island", type_line="Basic Land — Island", produced_mana=["U"]))
    token_m = profile_card(
        _card(
            "Synthetic Token Spell",
            mana_cost="{1}{U}",
            cmc=2.0,
            type_line="Sorcery",
            oracle_text="Create two 1/1 blue Illusion creature tokens.",
            color_identity=["U"],
        )
    )
    poly = profile_card(
        _card(
            "Synthetic Polymorph",
            mana_cost="{2}{U}",
            cmc=3.0,
            type_line="Sorcery",
            oracle_text=(
                "Destroy target creature. Its controller reveals cards from the top of their library "
                "until they reveal a creature card, then puts that card onto the battlefield."
            ),
            color_identity=["U"],
        )
    )
    mb_s = [island for _ in range(42)] + [token_m for _ in range(25)] + [poly for _ in range(25)] + [sphinx for _ in range(7)]
    mb_v = [island for _ in range(42)] + [token_m for _ in range(25)] + [poly for _ in range(25)] + [vanilla for _ in range(7)]
    rep_s = simulate_deck(cmdr, mb_s, runs=200, turns=6, seed=42, bracket=4)
    rep_v = simulate_deck(cmdr, mb_v, runs=200, turns=6, seed=42, bracket=4)
    assert rep_s.mean_cards_seen_by_t6 > rep_v.mean_cards_seen_by_t6


def test_hand_lock_stax_suppresses_opponent_interaction_after_discard_cycle() -> None:
    """Opponents reduced to 0 cards in hand must disrupt and threaten far less after discard steps."""
    hand_lock_boss = profile_card(
        _card(
            "Synthetic Hand Lock Praetor",
            mana_cost="{8}{U}{U}",
            cmc=10.0,
            type_line="Legendary Creature — Praetor",
            oracle_text=(
                "Flash\nAt the beginning of your end step, draw seven cards.\n"
                "Each opponent's maximum hand size is reduced by seven."
            ),
            power="5",
            color_identity=["U"],
        )
    )
    assert hand_lock_boss.hand_lock_stax is True
    assert hand_lock_boss.ast_opp_max_hand_reduction == 7

    imm_lock_boss = profile_card(
        _card(
            "Synthetic Immediate Discard Demon",
            mana_cost="{4}{B}{R}",
            cmc=6.0,
            type_line="Creature — Demon",
            oracle_text="At the beginning of each end step, each player discards their hand.",
            power="6",
            color_identity=["B", "R"],
        )
    )
    assert imm_lock_boss.hand_lock_stax is True
    assert imm_lock_boss.ast_opp_discard_each == 7
    assert imm_lock_boss.ast_opp_discard_trigger == "end_step"

    vanilla_boss = profile_card(
        _card(
            "Synthetic Vanilla Draw Seven",
            mana_cost="{8}{U}{U}",
            cmc=10.0,
            type_line="Creature — Sphinx",
            oracle_text="Flash\nAt the beginning of your end step, draw seven cards.",
            power="5",
            color_identity=["U"],
        )
    )
    cmdr = profile_card(
        _card(
            "Synthetic Poly Cmdr",
            mana_cost="{2}{U}",
            cmc=3.0,
            type_line="Legendary Creature — Wizard",
            oracle_text="",
            power="2",
            color_identity=["U"],
        ),
        is_commander=True,
    )
    island = profile_card(_card("Island", type_line="Basic Land — Island", produced_mana=["U"]))
    token_m = profile_card(
        _card(
            "Synthetic Token Spell",
            mana_cost="{1}{U}",
            cmc=2.0,
            type_line="Sorcery",
            oracle_text="Create two 1/1 blue Illusion creature tokens.",
            color_identity=["U"],
        )
    )
    poly = profile_card(
        _card(
            "Synthetic Polymorph",
            mana_cost="{2}{U}",
            cmc=3.0,
            type_line="Sorcery",
            oracle_text=(
                "Destroy target creature. Its controller reveals cards from the top of their library "
                "until they reveal a creature card, then puts that card onto the battlefield."
            ),
            color_identity=["U"],
        )
    )
    mb_hl = [island for _ in range(42)] + [token_m for _ in range(25)] + [poly for _ in range(25)] + [hand_lock_boss for _ in range(7)]
    mb_van = [island for _ in range(42)] + [token_m for _ in range(25)] + [poly for _ in range(25)] + [vanilla_boss for _ in range(7)]
    rep_hl = simulate_deck(cmdr, mb_hl, runs=300, turns=7, seed=42, bracket=5)
    rep_van = simulate_deck(cmdr, mb_van, runs=300, turns=7, seed=42, bracket=5)
    assert rep_hl.pct_survived_by_t6 >= rep_van.pct_survived_by_t6
    assert rep_hl.pct_win_before_loss_by_t6 >= rep_van.pct_win_before_loss_by_t6


def test_even_mv_lock_free_spells_and_mana_drain_ast() -> None:
    """Verify exact printed-MV rules for even-MV locks, free spells, Channel lands, and AST Mana Drain."""
    from commander_sim.ability_ast import parse_oracle_clauses

    even_lock = profile_card(
        _card(
            "Synthetic Even Lock Boss",
            mana_cost="{9}",
            cmc=9.0,
            type_line="Creature — Leviathan",
            oracle_text=(
                "Your opponents can't cast spells with even mana values.\n"
                "Your opponents can't block with creatures with even mana values."
            ),
            power="11",
        )
    )
    assert even_lock.blocks_even_mv_spells is True
    assert even_lock.has_intrinsic_self_protection is False
    assert even_lock.halves_opp_blockers is True

    prot_angel = profile_card(
        _card(
            "Synthetic Chosen Protection Angel",
            mana_cost="{4}{W}{W}{W}",
            cmc=7.0,
            type_line="Creature — Angel",
            oracle_text=(
                "Flying\nAs this creature enters, choose a card type.\n"
                "You and creatures you control have protection from the chosen card type."
            ),
            power="7",
            color_identity=["W"],
        )
    )
    assert prot_angel.blocks_even_mv_spells is False
    assert prot_angel.has_chosen_type_protection is True
    assert prot_angel.grants_team_unblockable is True

    cmdr_free_odd = profile_card(
        _card(
            "Synthetic Odd Free Counter",
            mana_cost="{2}{U}",
            cmc=3.0,
            type_line="Instant",
            oracle_text=(
                "If you control a commander, you may cast this spell without paying its mana cost.\n"
                "Counter target noncreature spell."
            ),
            color_identity=["U"],
        )
    )
    assert cmdr_free_odd.free_with_commander is True
    assert int(cmdr_free_odd.cmc) % 2 == 1

    pitch_odd = profile_card(
        _card(
            "Synthetic Odd Pitch Counter",
            mana_cost="{3}{U}{U}",
            cmc=5.0,
            type_line="Instant",
            oracle_text=(
                "You may pay 1 life and exile a blue card from your hand rather than pay this spell's mana cost.\n"
                "Counter target spell."
            ),
            color_identity=["U"],
        )
    )
    assert pitch_odd.free_pitch_requires_card is True
    assert pitch_odd.free_pitch_off_turn_only is False

    phyr_odd = profile_card(
        _card(
            "Synthetic Odd Phyrexian Counter",
            mana_cost="{U/P}",
            cmc=1.0,
            type_line="Instant",
            oracle_text="Counter target spell with mana value 1.",
            color_identity=["U"],
        )
    )
    assert phyr_odd.phyrexian_free_life_cost == 2
    assert phyr_odd.counter_max_target_cmc == 1

    trap_even = profile_card(
        _card(
            "Synthetic Even Trap Counter",
            mana_cost="{2}{U}{U}",
            cmc=4.0,
            type_line="Instant — Trap",
            oracle_text=(
                "If an opponent cast three or more spells this turn, you may pay {0} rather than pay this spell's mana cost.\n"
                "Exile any number of target spells."
            ),
            color_identity=["U"],
        )
    )
    assert trap_even.free_trap_zero_cost is True
    assert int(trap_even.cmc) % 2 == 0

    ch_land = profile_card(
        _card(
            "Synthetic Channel Land",
            type_line="Legendary Land",
            oracle_text=(
                "{T}: Add {U}.\n"
                "Channel — {3}{U}, Discard this card: Return target artifact, creature, enchantment, or planeswalker "
                "to its owner's hand. This ability costs {1} less to activate for each legendary creature you control."
            ),
            produced_mana=["U"],
        )
    )
    assert ch_land.channel_bounce_creature_cost == 4

    drain_sp = profile_card(
        _card(
            "Synthetic Drain Counter",
            mana_cost="{U}{U}",
            cmc=2.0,
            type_line="Instant",
            oracle_text=(
                "Counter target spell. At the beginning of your next main phase, "
                "add an amount of {C} equal to that spell's mana value."
            ),
            color_identity=["U"],
        )
    )
    assert drain_sp.ast_counter_next_main_mana_mode == "colorless"
    ast = parse_oracle_clauses(
        "Counter target spell. At the beginning of your next main phase, add an amount of {C} equal to that spell's mana value."
    )
    assert any(cl.trigger == "next_main_phase" and cl.quantity.per == "countered_spell_mv" for cl in ast.clauses)


def test_chosen_type_protection_combat_immunity_and_boss_tuck_recovery() -> None:
    """Verify Serra-style creature protection, instant exile, theft tags, and Brainstorm tucking."""
    exile_sp = profile_card(
        _card(
            "Synthetic Exile Removal",
            mana_cost="{W}",
            cmc=1.0,
            type_line="Instant",
            oracle_text="Exile target creature. Its controller gains life equal to its power.",
            color_identity=["W"],
        )
    )
    assert exile_sp.is_exile_removal is True

    theft_drake = profile_card(
        _card(
            "Synthetic Theft Drake",
            mana_cost="{1}{U}",
            cmc=2.0,
            type_line="Creature — Drake",
            oracle_text="Flying\nWhen this creature enters, exchange control of this creature and up to one target creature an opponent controls.",
            power="3",
            color_identity=["U"],
        )
    )
    assert theft_drake.is_creature_theft_etb is True

    brainstorm = profile_card(
        _card(
            "Synthetic Topdeck Cantrip",
            mana_cost="{U}",
            cmc=1.0,
            type_line="Instant",
            oracle_text="Draw three cards, then put two cards from your hand on top of your library in any order.",
            color_identity=["U"],
        )
    )
    assert brainstorm.tucks_from_hand_to_top == 2

    wheel = profile_card(
        _card(
            "Synthetic Wheel",
            mana_cost="{2}{U}",
            cmc=3.0,
            type_line="Sorcery",
            oracle_text="Each player discards their hand, then draws cards equal to the greatest number of cards a player discarded this way.",
            color_identity=["U"],
        )
    )
    assert wheel.is_wheel_draw is True


def test_pod_pay_life_draw_digs_for_stack_interaction() -> None:
    """Verify Pay-7-life Draw-7 permanents actually activate in pods to dig for stack interaction."""
    from commander_sim.pod_simulator import _Perm, _SeatState, _activate_pay_life_draw

    demon = profile_card(
        _card(
            "Synthetic Life Draw Demon",
            mana_cost="{4}{B}{B}{B}{B}",
            cmc=8.0,
            type_line="Legendary Creature — Demon",
            oracle_text="Flying, lifelink\nPay 7 life: Draw seven cards.",
            power="7",
            color_identity=["B"],
        )
    )
    free_counter = profile_card(
        _card(
            "Synthetic Free Counter",
            mana_cost="{3}{U}{U}",
            cmc=5.0,
            type_line="Instant",
            oracle_text="You may pay 1 life and exile a blue card from your hand rather than pay this spell's mana cost.\nCounter target spell.",
            color_identity=["U"],
        )
    )
    from collections import deque

    seat = _SeatState(
        idx=0,
        deck=None,  # type: ignore[arg-type]
        cmdrs=[],
        combos=[],
        library=deque([free_counter] * 10),
        hand=[],
        battlefield=[_Perm(card=demon, entered_turn=1)],
        life=40,
    )
    drawn = _activate_pay_life_draw(seat, max_activations=1, min_life_buffer=5)
    assert drawn == 7
    assert seat.life == 33
    assert len(seat.hand) == 7


def test_legendary_mox_off_turn_tax_and_pod_silence_rituals() -> None:
    """Verify legendary mox gating, bilateral off-turn spell tax, Silence, Wishclaw, and rituals."""
    from collections import deque
    from commander_sim.pod_simulator import _Perm, _SeatState, _resolve_pod_tutor, _resolve_stack_priority, _seat_untapped_mana

    leg_mox = profile_card(
        _card(
            "Synthetic Legendary Mox",
            mana_cost="{0}",
            cmc=0.0,
            type_line="Legendary Artifact",
            oracle_text="{T}: Add one mana of any color among legendary creatures and planeswalkers you control.",
            color_identity=[],
        )
    )
    assert leg_mox.mox_requires_legendary is True
    assert leg_mox.rock_net_mana == 1

    grid_tax = profile_card(
        _card(
            "Synthetic Off-Turn Tax Relic",
            mana_cost="{2}",
            cmc=2.0,
            type_line="Artifact",
            oracle_text="Each spell costs {3} more to cast except during its controller's turn.",
        )
    )
    assert grid_tax.off_turn_spell_tax == 3

    wish_relic = profile_card(
        _card(
            "Synthetic Gift Tutor Relic",
            mana_cost="{1}{B}",
            cmc=2.0,
            type_line="Artifact",
            oracle_text=(
                "This artifact enters with three wish counters on it.\n"
                "{1}, {T}, Remove a wish counter from this artifact: Search your library for a card, "
                "put it into your hand, then shuffle. An opponent gains control of this artifact. "
                "Activate only during your turn."
            ),
            color_identity=["B"],
        )
    )
    assert wish_relic.activated_wishclaw_tutor is True

    free_ctr = profile_card(
        _card(
            "Synthetic Pitch Counter",
            mana_cost="{3}{U}{U}",
            cmc=5.0,
            type_line="Instant",
            oracle_text=(
                "You may pay 1 life and exile a blue card from your hand rather than pay this spell's mana cost.\n"
                "Counter target spell."
            ),
            color_identity=["U"],
        )
    )
    land = profile_card(_card("Synthetic Island", type_line="Basic Land — Island", produced_mana=["U"]))
    dummy_spell = profile_card(_card("Synthetic Blue Spell", mana_cost="{U}", cmc=1.0, type_line="Instant", oracle_text="Draw a card.", color_identity=["U"]))
    cmdr = profile_card(_card("Synthetic Legendary Mage", mana_cost="{2}{U}", cmc=3.0, type_line="Legendary Creature — Wizard", power="2", color_identity=["U"]))

    s0 = _SeatState(idx=0, deck=None, cmdrs=[cmdr], combos=[], battlefield=[_Perm(card=leg_mox, entered_turn=1)], cmdr_on_board=[False])  # type: ignore[arg-type]
    assert _seat_untapped_mana(s0) == 0
    s0.cmdr_on_board[0] = True
    assert _seat_untapped_mana(s0) == 1

    # Bilateral off-turn {3} tax blocks a free counter when opponent has 0 open mana
    s0.battlefield.append(_Perm(card=grid_tax, entered_turn=1))
    s1 = _SeatState(idx=1, deck=None, cmdrs=[cmdr], combos=[], hand=[free_ctr, dummy_spell], cmdr_on_board=[False])  # type: ignore[arg-type]
    s2 = _SeatState(idx=2, deck=None, cmdrs=[cmdr], combos=[], cmdr_on_board=[False])  # type: ignore[arg-type]
    s3 = _SeatState(idx=3, deck=None, cmdrs=[cmdr], combos=[], cmdr_on_board=[False])  # type: ignore[arg-type]
    assert _resolve_stack_priority([s0, s1, s2, s3], s0, dummy_spell, turn=2, is_critical=True) is True
    # With 3 untapped lands, opponent CAN pay the {3} tax on their free counter
    s1.lands = [_Perm(card=land, entered_turn=1) for _ in range(3)]
    assert _resolve_stack_priority([s0, s1, s2, s3], s0, dummy_spell, turn=2, is_critical=True) is False

    # _resolve_pod_tutor searches library directly
    import random
    tutor_sp = profile_card(_card("Synthetic Any Tutor", mana_cost="{B}", cmc=1.0, type_line="Sorcery", oracle_text="Search your library for a card, put it into your hand, then shuffle.", color_identity=["B"]))
    s2.library = deque([land, wish_relic, free_ctr])
    got = _resolve_pod_tutor(s2, tutor_sp, avail=2, rng=random.Random(1), has_bouncer=False, has_tokens=False, has_poly=False)
    assert got is not None and got.name == "Synthetic Pitch Counter"
    assert got in s2.hand

    # _check_combo_win enforces active mox prerequisites and 2-permanent bouncer loop physics
    from commander_sim.pod_simulator import _CompiledPodCombo, _check_combo_win

    bouncer = profile_card(
        _card(
            "Synthetic Bouncer Leviathan",
            mana_cost="{5}{U}{U}",
            cmc=7.0,
            type_line="Creature — Kraken",
            oracle_text="Whenever you cast a spell, return target nonland permanent you don't control to its owner's hand.",
            color_identity=["U"],
        )
    )
    mill_altar = profile_card(
        _card(
            "Synthetic Mill Altar",
            mana_cost="{2}",
            cmc=2.0,
            type_line="Artifact",
            oracle_text="Whenever another permanent you control enters, each opponent mills a card.",
        )
    )
    zero_rock = profile_card(
        _card(
            "Synthetic Zero Rock",
            mana_cost="{0}",
            cmc=0.0,
            type_line="Artifact",
            oracle_text="{T}: Add {C}.",
        )
    )
    bouncer_combo = _CompiledPodCombo(
        pieces=(("synthetic bouncer leviathan", frozenset({"B"})), ("synthetic legendary mox", frozenset({"B"}))),
        named_keys=frozenset({"synthetic bouncer leviathan", "synthetic legendary mox"}),
        extra_required_cards=0,
        extra_mana_needed=0,
        produces=("infinite storm count",),
    )
    s_b = _SeatState(
        idx=0,
        deck=None,  # type: ignore[arg-type]
        cmdrs=[cmdr],
        combos=[bouncer_combo],
        battlefield=[_Perm(card=bouncer, entered_turn=1), _Perm(card=leg_mox, entered_turn=1), _Perm(card=mill_altar, entered_turn=1)],
        cmdr_on_board=[False],
    )
    # Rejected without legendary commander on board
    assert _check_combo_win(s_b, [s_b, s1, s2, s3], random.Random(1)) is None
    # Still rejected with commander but no 2nd 0-MV bounce target
    s_b.cmdr_on_board[0] = True
    assert _check_combo_win(s_b, [s_b, s1, s2, s3], random.Random(1)) is None
    # Accepted once legendary commander + 2nd 0-MV rock + mill outlet are present
    s_b.hand.append(zero_rock)
    assert _check_combo_win(s_b, [s_b, s1, s2, s3], random.Random(1)) is not None


def test_six_color_mana_pool_blocks_off_color_ritual_pips() -> None:
    """Verify floating B/R ritual mana cannot pay W/U/R or explicit C pips."""
    from commander_sim.pod_simulator import _Perm, _SeatState, _can_pay_seat_cost

    wubr_cmdr = profile_card(
        _card(
            "Synthetic Four-Color Architect",
            mana_cost="{1}{W}{U}{B}{R}",
            cmc=5.0,
            type_line="Legendary Planeswalker — Mage",
            color_identity=["W", "U", "B", "R"],
        )
    )
    poly_sp = profile_card(
        _card(
            "Synthetic Polymorph",
            mana_cost="{3}{U}",
            cmc=4.0,
            type_line="Sorcery",
            oracle_text="Destroy target creature. Its controller reveals cards from the top of their library until they reveal a creature card.",
            color_identity=["U"],
        )
    )
    explicit_c = profile_card(
        _card(
            "Synthetic Colorless Pip Spell",
            mana_cost="{1}{C}",
            cmc=2.0,
            type_line="Instant",
            oracle_text="Draw a card.",
        )
    )
    uw_land = profile_card(_card("Synthetic UW Dual", type_line="Land — Plains Island", produced_mana=["W", "U"]))
    ur_land = profile_card(_card("Synthetic UR Dual", type_line="Land — Island Mountain", produced_mana=["U", "R"]))
    rit_b = profile_card(
        _card("Synthetic Dark Ritual", mana_cost="{B}", cmc=1.0, type_line="Instant", oracle_text="Add {B}{B}{B}.", color_identity=["B"], produced_mana=["B"])
    )
    assert rit_b.ritual_mana_color == "B"

    # 3 floating {B} + UW + UR = 5 raw mana, but CANNOT pay {1}{W}{U}{B}{R} (only 2 non-B sources for 3 W/U/R pips!)
    seat = _SeatState(
        idx=0,
        deck=None,  # type: ignore[arg-type]
        cmdrs=[wubr_cmdr],
        combos=[],
        lands=[_Perm(card=uw_land, entered_turn=1), _Perm(card=ur_land, entered_turn=1)],
        cmdr_on_board=[False],
    )
    seat.floating_mana["B"] = 3
    assert _can_pay_seat_cost(seat, wubr_cmdr, 5) is False
    # Same pool CAN pay {3}{U} Polymorph ({B}{B}{B} pays generic {3}, UW/UR pays {U})!
    assert _can_pay_seat_cost(seat, poly_sp, 4) is True
    # Pure floating {B} alone CANNOT pay explicit {C} pip on {1}{C}
    seat_only_b = _SeatState(idx=0, deck=None, cmdrs=[wubr_cmdr], combos=[], cmdr_on_board=[False])  # type: ignore[arg-type]
    seat_only_b.floating_mana["B"] = 3
    assert _can_pay_seat_cost(seat_only_b, explicit_c, 2) is False


def test_explicit_lifo_stack_zone_non_hand_casts_and_counterwars() -> None:
    """Verify LIFO stack moves spells from origin before paying/pitching and routes Mana Drain {C}."""
    from commander_sim.pod_simulator import _Perm, _SeatState, _cast_via_stack

    cmdr = profile_card(_card("Synthetic Mage", mana_cost="{2}{U}", cmc=3.0, type_line="Legendary Creature — Wizard", color_identity=["U"]))
    land = profile_card(_card("Synthetic Island", type_line="Basic Land — Island", produced_mana=["U"]))
    exile_sp = profile_card(_card("Synthetic Exile Spell", mana_cost="{3}{U}", cmc=4.0, type_line="Sorcery", oracle_text="Draw two cards.", color_identity=["U"]))
    drain = profile_card(
        _card(
            "Synthetic Drain",
            mana_cost="{U}{U}",
            cmc=2.0,
            type_line="Instant",
            oracle_text="Counter target spell. At the beginning of your next main phase, add an amount of {C} equal to that spell's mana value.",
            color_identity=["U"],
        )
    )
    s0 = _SeatState(idx=0, deck=None, cmdrs=[cmdr], combos=[], exile=[exile_sp], cmdr_on_board=[False])  # type: ignore[arg-type]
    s1 = _SeatState(idx=1, deck=None, cmdrs=[cmdr], combos=[], hand=[drain], lands=[_Perm(card=land, entered_turn=1), _Perm(card=land, entered_turn=1)], cmdr_on_board=[False])  # type: ignore[arg-type]
    s2 = _SeatState(idx=2, deck=None, cmdrs=[cmdr], combos=[], cmdr_on_board=[False])  # type: ignore[arg-type]
    s3 = _SeatState(idx=3, deck=None, cmdrs=[cmdr], combos=[], cmdr_on_board=[False])  # type: ignore[arg-type]

    resolved = _cast_via_stack([s0, s1, s2, s3], s0, exile_sp, turn=3, origin="exile", is_critical=True, eff_cost=0, free_cast=True)
    assert resolved is False
    assert exile_sp not in s0.exile
    assert exile_sp in s0.graveyard
    assert drain in s1.graveyard
    assert s1.pending_next_main["C"] == 4
    assert s1.pending_next_main["U"] == 0


def test_commander_free_first_mulligan_and_boss_bottoming() -> None:
    """Verify pod opening hand uses Commander free first mulligan and bottoms drawn bosses."""
    import random
    from commander_sim.pod_simulator import PodDeckInput, _prepare_pod_opening_hand

    cmdr = profile_card(_card("Synthetic PolyPW", mana_cost="{1}{W}{U}{B}{R}", cmc=5.0, type_line="Legendary Planeswalker — Mage", oracle_text="-3: Exile target creature. Its controller reveals cards until they reveal a creature card.", color_identity=["W", "U", "B", "R"]))
    boss = profile_card(_card("Synthetic Huge Boss", mana_cost="{6}{U}{U}", cmc=8.0, type_line="Creature — Leviathan", color_identity=["U"]))
    poly = profile_card(_card("Synthetic Poly", mana_cost="{3}{U}", cmc=4.0, type_line="Sorcery", oracle_text="Destroy target creature. Its controller reveals cards from the top of their library until they reveal a creature card.", color_identity=["U"]))
    land = profile_card(_card("Synthetic Dual", type_line="Land", produced_mana=["W", "U", "B", "R"]))
    deck = PodDeckInput(name="poly_test", commander=cmdr, mainboard=[land] * 10 + [boss] * 25 + [poly] * 15)
    hand, lib = _prepare_pod_opening_hand(deck, [cmdr], random.Random(7))
    assert 5 <= len(hand) <= 7
    assert len(hand) + len(lib) == 50


def test_dec14_advisory_warnings_and_bracket_1_to_5_pacing() -> None:
    """Verify Dec 14 soft advisories flag early-win pacing, chaining, stax, and velocity without flipping bracket_legal."""
    from commander_sim import BracketAdvisory, EXPECTED_SETUP_TURNS, evaluate_deck_advisories

    assert EXPECTED_SETUP_TURNS == {1: 9, 2: 8, 3: 7, 4: 5, 5: 0}

    cmdrs, main = _sample_deck_dicts()
    cmdr_p = profile_card(cmdrs[0], is_commander=True)
    main_p = [profile_card(c, is_commander=False) for c in main]

    # Bracket 1 is now a supported profile and returns hard-legal + soft advisory arrays
    rep_b1 = simulate_deck(cmdr_p, main_p, runs=250, turns=10, seed=42, bracket=1)
    assert rep_b1.bracket == 1
    assert rep_b1.expected_setup_turns == 9
    assert rep_b1.audit.bracket_legal is True
    assert isinstance(rep_b1.advisories, list)
    assert len(rep_b1.win_turn_histogram) == 10

    # Synthetic fast-win pacing advisory: 35% early wins before B3 ~7T setup window triggers mismatch
    b3_audit = audit_deck(cmdr_p, main_p, bracket=3)
    fast_advs = evaluate_deck_advisories(
        3,
        b3_audit,
        [cmdr_p, *main_p],
        None,
        pct_win_before_setup_turns=35.0,
        total_win_rate_pct=60.0,
        median_win_turn=6.0,
        p25_win_turn=5.0,
        pct_abrupt_wins=80.0,
    )
    assert all(isinstance(a, BracketAdvisory) for a in fast_advs)
    codes = {a.code for a in fast_advs}
    assert "pacing_too_fast" in codes
    assert "telegraphing_abrupt_b3" in codes
    assert b3_audit.bracket_legal is True

    # Extra-turn chaining advisory in B3 (1 extra-turn spell + 2 recursion/copy spells)
    et_spell = profile_card(
        _card(
            "Synthetic Extra Turn",
            mana_cost="{3}{U}{U}",
            cmc=5.0,
            type_line="Sorcery",
            oracle_text="Take an extra turn after this one.",
            color_identity=["U"],
        )
    )
    rec_1 = profile_card(
        _card(
            "Synthetic Spell Recursion A",
            mana_cost="{2}{U}{U}",
            cmc=4.0,
            type_line="Creature — Human Wizard",
            oracle_text="When this creature enters, return target instant or sorcery card from your graveyard to your hand.",
            color_identity=["U"],
        )
    )
    rec_2 = profile_card(
        _card(
            "Synthetic Spell Copy B",
            mana_cost="{2}{U}",
            cmc=3.0,
            type_line="Enchantment",
            oracle_text="Whenever you cast an instant or sorcery spell, copy it. You may choose new targets for the copy.",
            color_identity=["U"],
        )
    )
    mb_et = [et_spell, rec_1, rec_2, *main_p[:-3]]
    et_audit = audit_deck(cmdr_p, mb_et, bracket=3)
    assert et_audit.bracket_legal is True
    assert any(a.code == "extra_turn_chaining_risk" for a in et_audit.advisories)

    # Stax lock pressure advisory in B2 (hand size reduction -7)
    hand_lock = profile_card(
        _card(
            "Synthetic Hand Lock",
            mana_cost="{8}{U}{U}",
            cmc=10.0,
            type_line="Creature — Leviathan",
            oracle_text="Each opponent's maximum hand size is reduced by seven.",
            color_identity=["U"],
        )
    )
    mb_stax = [hand_lock, *main_p[:-1]]
    stax_audit = audit_deck(cmdr_p, mb_stax, bracket=2)
    assert stax_audit.bracket_legal is True
    assert any(a.code == "stax_lock_pressure" for a in stax_audit.advisories)


def test_cedh_pillar_presets_and_browser_pod_bridge() -> None:
    """Verify all 5 built-in cEDH presets are 100-card singleton and browser pod bridge runs deterministically."""
    from commander_sim import CEDH_PILLAR_PRESETS, CEDH_POD_LINEUPS
    from commander_sim.browser_entry import get_cedh_presets_json, run_browser_pod_simulation_json

    assert set(CEDH_PILLAR_PRESETS.keys()) == {"rog_si", "blue_farm", "kinnan", "tymna_thrasios", "tivit"}
    assert "cedh_midrange_meta" in CEDH_POD_LINEUPS
    for pid, preset in CEDH_PILLAR_PRESETS.items():
        all_names = preset.commanders + preset.mainboard
        assert len(all_names) == 100, f"{pid} must have 100 cards"
        assert len(set(all_names)) == 100, f"{pid} must be singleton"
        assert "Synthetic" not in preset.decklist_text

    presets_json = json.loads(get_cedh_presets_json())
    assert len(presets_json["presets"]) == 5

    cmdrs, main = _sample_deck_dicts()
    seat_payload = {
        "label": "Seat",
        "deck_name": "Sample",
        "commanders": cmdrs,
        "mainboard": main,
        "explicit_commander": True,
        "spellbook_included": [],
    }
    pod_req = {
        "bracket": 3,
        "runs": 100,
        "turns": 6,
        "seed": 7,
        "seats": [
            {**seat_payload, "deck_name": "Seat 1"},
            {**seat_payload, "deck_name": "Seat 2"},
            {**seat_payload, "deck_name": "Seat 3"},
            {**seat_payload, "deck_name": "Seat 4"},
        ],
        "seat_1_deck_b": {**seat_payload, "deck_name": "Seat 1 B"},
    }
    r1 = json.loads(run_browser_pod_simulation_json(json.dumps(pod_req)))
    r2 = json.loads(run_browser_pod_simulation_json(json.dumps(pod_req)))
    assert r1 == r2
    assert r1["mode"] == "pod"
    assert len(r1["pod_a"]["seats"]) == 4
    assert r1["seat_1_comparison"]["total_swaps"] == 0
    assert r1["pod_a"]["seats"][0]["expected_setup_turns"] == 7


def test_bracket_criteria_scorecard_fulfills_and_fails_with_evidence() -> None:
    """Verify the 5-criterion Dec 14 scorecard explains expectations and backs every verdict with data."""
    from commander_sim import BRACKET_OVERVIEWS, BracketCriterionResult, evaluate_bracket_criteria
    from commander_sim.browser_entry import run_browser_pod_simulation_json

    assert set(BRACKET_OVERVIEWS.keys()) == {1, 2, 3, 4, 5}
    cmdrs, main = _sample_deck_dicts()
    cmdr_p = profile_card(cmdrs[0], is_commander=True)
    main_p = [profile_card(c, is_commander=False) for c in main]

    # Single-deck simulation populates all 5 criteria with overview & evidence
    rep_b3 = simulate_deck(cmdr_p, main_p, runs=250, turns=8, seed=42, bracket=3)
    assert rep_b3.bracket_overview
    assert len(rep_b3.criteria_report) == 5
    expected_ids = {
        "deck_restrictions",
        "setup_turns",
        "win_style",
        "table_pressure",
        "velocity_and_turns",
    }
    assert {c.id for c in rep_b3.criteria_report} == expected_ids
    for cr in rep_b3.criteria_report:
        assert isinstance(cr, BracketCriterionResult)
        assert cr.expectation
        assert cr.evidence
        assert cr.verdict_label
    by_id = {c.id: c for c in rep_b3.criteria_report}
    assert by_id["deck_restrictions"].status == "pass"
    assert by_id["setup_turns"].status == "pass"
    assert "0.0%" in by_id["setup_turns"].evidence or "%" in by_id["setup_turns"].evidence

    # Fast combo deck fails Bracket 3 setup_turns and win_style with concrete evidence & B4 suggestion
    b3_audit = audit_deck(cmdr_p, main_p, bracket=3)
    fast_criteria = evaluate_bracket_criteria(
        3,
        b3_audit,
        [cmdr_p, *main_p],
        None,
        runs=500,
        turns=8,
        pct_win_before_setup_turns=34.0,
        total_win_rate_pct=62.0,
        median_win_turn=6.0,
        p25_win_turn=5.0,
        pct_abrupt_wins=82.0,
        mean_board_power_t6=4.0,
    )
    f_by_id = {c.id: c for c in fast_criteria}
    assert f_by_id["setup_turns"].status == "fail"
    assert "34.0%" in f_by_id["setup_turns"].evidence
    assert f_by_id["setup_turns"].suggested_bracket == 4
    assert f_by_id["win_style"].status == "fail"
    assert "82%" in f_by_id["win_style"].evidence

    # Prompt export includes the structured 5-criterion scorecard
    prompt = build_agent_optimization_prompt(cmdr_p, main_p, rep_b3, optimization_goal="b3_strict")
    assert "Bracket 3 Expectations & Data Fit Scorecard" in prompt
    assert "Card & Combo Restrictions" in prompt

    # 4-seat pod simulation populates bracket_overview and 5 criteria per seat
    seat_payload = {
        "label": "Seat",
        "deck_name": "Sample",
        "commanders": cmdrs,
        "mainboard": main,
        "explicit_commander": True,
        "spellbook_included": [],
    }
    pod_res = json.loads(
        run_browser_pod_simulation_json(
            json.dumps(
                {
                    "bracket": 3,
                    "runs": 100,
                    "turns": 6,
                    "seed": 7,
                    "seats": [
                        {**seat_payload, "deck_name": f"Seat {i}"}
                        for i in range(1, 5)
                    ],
                }
            )
        )
    )
    assert pod_res["pod_a"]["bracket_overview"]
    for seat in pod_res["pod_a"]["seats"]:
        assert len(seat["criteria_report"]) == 5


def test_spellslinger_x_burn_x_draw_dynamic_tokens_rituals_and_flashback() -> None:
    """Verify generic AST/tagger tags and simulation execution for non-infinite X-spell decks."""
    x_burn = profile_card(
        _card(
            "Synthetic Big X Burn",
            mana_cost="{X}{X}{X}{R}{R}",
            cmc=2.0,
            type_line="Sorcery",
            oracle_text="This spell deals five times X damage to each of up to X targets.",
            color_identity=["R"],
        )
    )
    assert x_burn.x_damage_each_opp_mult == 5
    assert x_burn.x_targets_up_to_x is True
    assert x_burn.x_cost_multiplier == 3

    surge_burn = profile_card(
        _card(
            "Synthetic Surge X Burn",
            mana_cost="{X}{X}{R}",
            cmc=1.0,
            type_line="Instant",
            oracle_text="Surge {X}{R}\nThis spell deals X damage to each of up to two target creatures and/or players.",
            color_identity=["R"],
        )
    )
    assert surge_burn.has_x_surge is True
    assert surge_burn.surge_x_multiplier == 1
    assert surge_burn.surge_colored_pips == 1
    assert surge_burn.x_damage_max_opponents == 2

    x_draw = profile_card(
        _card(
            "Synthetic X Draw",
            mana_cost="{X}{U}{U}",
            cmc=2.0,
            type_line="Instant",
            oracle_text="Draw X cards, then discard a card.",
            color_identity=["U"],
        )
    )
    assert x_draw.has_x_draw is True
    assert x_draw.x_draw_discards == 1

    creat_rit = profile_card(
        _card(
            "Synthetic Creature Count Ritual",
            mana_cost="{1}{R}",
            cmc=2.0,
            type_line="Instant",
            oracle_text="Add {R} for each creature you control.",
            color_identity=["R"],
        )
    )
    assert creat_rit.ast_ritual_per == "creatures_you_control"
    assert creat_rit.ast_ritual_base == 1
    assert creat_rit.is_ramp_piece is True

    land_untap = profile_card(
        _card(
            "Synthetic Mass Land Untap",
            mana_cost="{2}{U}{U}",
            cmc=4.0,
            type_line="Instant",
            oracle_text="Choose artifact, creature, or land. Tap all untapped permanents of the chosen type target player controls, or untap all tapped permanents of that type that player controls.",
            color_identity=["U"],
        )
    )
    assert land_untap.untaps_all_lands is True
    assert land_untap.is_ramp_piece is True

    team_copy = profile_card(
        _card(
            "Synthetic Mass Team Copy",
            mana_cost="{3}{U}",
            cmc=4.0,
            type_line="Sorcery",
            oracle_text="Choose target creature you control. Each other creature becomes a copy of that creature until end of turn, except it isn't legendary.",
            color_identity=["U"],
        )
    )
    assert team_copy.mass_team_copy_until_eot is True
    assert team_copy.is_wincon is True

    nonleg_copy = profile_card(
        _card(
            "Synthetic Kicked Copy",
            mana_cost="{2}{U}{U}",
            cmc=4.0,
            type_line="Sorcery",
            oracle_text="Kicker {5}\nCreate a token that's a copy of target creature. If this spell was kicked, create five of those tokens instead.",
            color_identity=["U"],
        )
    )
    assert nonleg_copy.copy_token_kicker_cost == 5
    assert nonleg_copy.copy_token_kicker_count == 5

    gy_fb = profile_card(
        _card(
            "Synthetic GY Flashback Granter",
            mana_cost="{3}{R}",
            cmc=4.0,
            type_line="Sorcery",
            oracle_text="Each instant and sorcery card in your graveyard gains flashback until end of turn. The flashback cost is equal to its mana cost.",
            color_identity=["R"],
        )
    )
    assert gy_fb.grants_turn_inst_sorc_flashback is True

    mv_ench = profile_card(
        _card(
            "Synthetic MV Token Enchantment",
            mana_cost="{5}{U}",
            cmc=6.0,
            type_line="Enchantment",
            oracle_text="Whenever you cast a noncreature spell, create an X/X blue Elemental creature token with flying, where X is that spell's mana value.",
            color_identity=["U"],
        )
    )
    assert mv_ench.spawns_x_mv_token_on_noncreature is True
    assert mv_ench.ast_counter_tokens_per_mv is False

    # End-to-end simulation: token-discount commander + X tokens + creature ritual + X burn actually wins in B2
    tok_cmdr = profile_card(
        _card(
            "Synthetic Token Discount Cmdr",
            mana_cost="{3}{U}{R}",
            cmc=5.0,
            type_line="Legendary Creature — Wizard",
            oracle_text="Instant and sorcery spells you cast cost {1} less to cast for each creature token you control.",
            power="4",
            color_identity=["U", "R"],
        ),
        is_commander=True,
    )
    x_tok = profile_card(
        _card(
            "Synthetic X Tokens",
            mana_cost="{X}{R}",
            cmc=1.0,
            type_line="Sorcery",
            oracle_text="Create X 1/1 red Elemental creature tokens with haste.",
            color_identity=["R"],
        )
    )
    ur_land = profile_card(
        _card("Synthetic Dual Land", type_line="Land — Island Mountain", produced_mana=["U", "R"])
    )
    mb_x = [ur_land] * 38 + [x_tok] * 25 + [creat_rit] * 12 + [x_draw] * 12 + [x_burn] * 12
    rep = simulate_deck(tok_cmdr, mb_x, runs=200, turns=15, seed=42, bracket=2)
    assert rep.total_win_rate_pct > 25.0
    assert rep.mean_cards_seen_by_t6 > 12.0


def test_per_bracket_default_turns_and_browser_override() -> None:
    """Verify per-bracket default horizons and user turn override in browser_entry."""
    from commander_sim import DEFAULT_TURNS_BY_BRACKET, default_turns_for_bracket

    assert DEFAULT_TURNS_BY_BRACKET == {1: 16, 2: 15, 3: 12, 4: 10, 5: 8}
    assert default_turns_for_bracket(2) == 15
    assert default_turns_for_bracket(5) == 8

    cmdrs, main = _sample_deck_dicts()
    base_payload = {
        "bracket": 2,
        "runs": 250,
        "seed": 42,
        "deck_a": {
            "label": "Deck A",
            "deck_name": "Baseline",
            "commanders": cmdrs,
            "mainboard": main,
            "explicit_commander": True,
            "spellbook_included": [],
        },
    }
    res_def = json.loads(run_browser_simulation_json(json.dumps(base_payload)))
    assert res_def["turns"] == 15
    assert len(res_def["deck_a"]["report"]["win_turn_histogram"]) == 15

    res_ov = json.loads(run_browser_simulation_json(json.dumps({**base_payload, "turns": 18})))
    assert res_ov["turns"] == 18
    assert len(res_ov["deck_a"]["report"]["win_turn_histogram"]) == 18


def test_how_it_works_docs_source_links_and_ip_hygiene() -> None:
    """Ensure player-facing docs have valid GitHub source line links and zero UB references."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    md_path = root / "docs" / "HOW_IT_WORKS.md"
    readme_path = root / "README.md"
    web_path = root / "web" / "src" / "docs-view.ts"

    assert md_path.exists()
    assert web_path.exists()

    link_re = re.compile(
        r"https://github\.com/efaj/commander-sim/blob/main/([A-Za-z0-9_./-]+)(?:#L(\d+)(?:-L(\d+))?)?"
    )
    banned_terms = (
        "the one ring",
        "universes beyond",
        "warhammer",
        "lord of the rings",
        "final fantasy",
        "doctor who",
        "fallout",
        "marvel",
        "hatsune miku",
        "tataru",
        "magnus the red",
        "marneus",
    )

    for doc_path in (md_path, readme_path, web_path):
        text = doc_path.read_text(encoding="utf-8")
        low = text.lower()
        for term in banned_terms:
            assert term not in low, f"Banned IP term {term!r} found in {doc_path.relative_to(root)}"
        for match in link_re.finditer(text):
            rel, start_s, end_s = match.group(1), match.group(2), match.group(3)
            target = root / rel
            assert target.exists(), f"Broken source link target {rel} in {doc_path.relative_to(root)}"
            if start_s:
                line_count = len(target.read_text(encoding="utf-8").splitlines())
                start_l = int(start_s)
                end_l = int(end_s) if end_s else start_l
                assert 1 <= start_l <= end_l <= line_count, (
                    f"Out-of-range line link {rel}#L{start_l}-L{end_l} "
                    f"(file has {line_count} lines) in {doc_path.relative_to(root)}"
                )

    md_text = md_path.read_text(encoding="utf-8")
    for topic in ("Mulligan", "Tutor", "Parser", "Oracle", "Stack", "Bracket"):
        assert topic in md_text, f"Missing expected topic {topic!r} in docs/HOW_IT_WORKS.md"
