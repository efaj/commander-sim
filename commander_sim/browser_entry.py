"""JSON bridge executed inside Pyodide Web Worker for zero-backend browser simulation."""

from __future__ import annotations

import json
from typing import Any

from commander_sim.combo_models import ComboLine, parse_spellbook_included
from commander_sim.compare import (
    SimProfileOverrides,
    compute_sim_comparison_from_names,
    extract_all_names,
    format_canonical_decklist,
    resolve_bracket_profile,
)
from commander_sim.parser import parse_decklist
from commander_sim.prompt_export import OptimizationGoal, build_agent_optimization_prompt
from commander_sim.simulator import SimulationReport, simulate_deck
from commander_sim.tagger import CardProfile, profile_card


def parse_deck_input_json(raw_text: str) -> str:
    """Parse pasted decklist text and return JSON `{ commanders, mainboard, explicit_commander }`."""
    parsed = parse_decklist(raw_text, strict_100=False, allow_commanderless=False)
    return json.dumps(
        {
            "commanders": parsed.commanders,
            "mainboard": parsed.mainboard,
            "explicit_commander": parsed.explicit_commander,
        }
    )


def _is_basic_land(card_data: dict[str, Any]) -> bool:
    tl = str(card_data.get("type_line") or "").lower()
    return "basic" in tl and "land" in tl


def _infer_commander_indices(entries: list[tuple[str, dict[str, Any]]]) -> list[int]:
    """Fallback commander inference when a pasted list lacks a `# Commander` header."""
    candidates: list[int] = []
    for idx, (_role, cd) in enumerate(entries):
        tl = str(cd.get("type_line") or "").lower()
        ot = str(cd.get("oracle_text") or "").lower()
        is_leg_creat = "legendary" in tl and "creature" in tl
        is_cmdr_pw = "can be your commander" in ot
        if is_leg_creat or is_cmdr_pw:
            candidates.append(idx)
    if not candidates:
        return [0]
    return [candidates[0]]


def _build_deck(
    deck_payload: dict[str, Any],
) -> tuple[str, str, CardProfile, CardProfile | None, list[CardProfile], list[ComboLine], str]:
    label = str(deck_payload.get("label") or "Deck")
    deck_name = str(deck_payload.get("deck_name") or label)
    cmdr_cards: list[dict[str, Any]] = list(deck_payload.get("commanders") or [])
    main_cards: list[dict[str, Any]] = list(deck_payload.get("mainboard") or [])
    explicit_commander = bool(deck_payload.get("explicit_commander", True))

    resolved_entries: list[tuple[str, dict[str, Any]]] = [
        ("commander", cd) for cd in cmdr_cards
    ] + [("basic_land" if _is_basic_land(cd) else "mainboard", cd) for cd in main_cards]

    if len(resolved_entries) < 2:
        raise ValueError(f"{label} needs at least a commander and 1 mainboard card.")

    if not explicit_commander and len(cmdr_cards) <= 1:
        inferred = _infer_commander_indices(resolved_entries)
        if inferred and inferred != [0]:
            inferred_set = set(inferred)
            first_cd = resolved_entries[0][1]
            demoted = ("basic_land" if _is_basic_land(first_cd) else "mainboard", first_cd)
            reordered = [("commander", resolved_entries[i][1]) for i in inferred]
            for i, entry in enumerate(resolved_entries):
                if i in inferred_set:
                    continue
                reordered.append(demoted if i == 0 else entry)
            resolved_entries = reordered

    cmdr_profiles = [profile_card(cd, is_commander=True) for r, cd in resolved_entries if r == "commander"]
    main_profiles = [profile_card(cd, is_commander=False) for r, cd in resolved_entries if r != "commander"]

    if not cmdr_profiles or len(cmdr_profiles) > 2:
        raise ValueError(f"{label} must have 1 or 2 commanders (found {len(cmdr_profiles)}).")
    if not main_profiles:
        raise ValueError(f"{label} has no mainboard cards.")

    raw_variants = deck_payload.get("spellbook_included")
    combos = (
        parse_spellbook_included(list(raw_variants))
        if isinstance(raw_variants, list) and raw_variants
        else []
    )
    if deck_payload.get("combos"):
        combos = [ComboLine.model_validate(item) for item in deck_payload["combos"]]

    cmdr_names = [c.name for c in cmdr_profiles]
    main_names = [c.name for c in main_profiles]
    decklist_text = format_canonical_decklist(cmdr_names, main_names)

    return (
        label,
        deck_name,
        cmdr_profiles[0],
        cmdr_profiles[1] if len(cmdr_profiles) > 1 else None,
        main_profiles,
        combos,
        decklist_text,
    )


def _serialize_deck(
    label: str,
    deck_name: str,
    cmdr: CardProfile,
    partner: CardProfile | None,
    mainboard: list[CardProfile],
    combos: list[ComboLine],
    decklist_text: str,
    report: SimulationReport,
) -> dict[str, Any]:
    cmdr_names = [cmdr.name] + ([partner.name] if partner is not None else [])
    return {
        "label": label,
        "deck_name": deck_name,
        "commander_name": report.commander_name,
        "commanders": cmdr_names,
        "total_cards": len(cmdr_names) + len(mainboard),
        "decklist_text": decklist_text,
        "combos": [c.model_dump(mode="json") for c in combos],
        "report": report.model_dump(mode="json"),
    }


def run_browser_simulation_json(payload_json: str) -> str:
    """Run full deterministic Monte Carlo simulation (+ optional A/B diff & AI prompt) from JSON."""
    payload = json.loads(payload_json)
    bracket = int(payload.get("bracket", 3))
    runs = max(250, min(2000, int(payload.get("runs", 1000))))
    turns = max(4, min(12, int(payload.get("turns", 8))))
    seed = int(payload.get("seed", 42))
    goal: OptimizationGoal = payload.get("optimization_goal", "b3_strict")
    constraints_note = str(payload.get("constraints_note") or "").strip()
    must_keep_cards = [
        str(c).strip() for c in (payload.get("must_keep_cards") or []) if str(c).strip()
    ]
    overrides_raw = payload.get("profile_overrides")
    overrides = SimProfileOverrides.model_validate(overrides_raw) if overrides_raw else None
    profile = resolve_bracket_profile(bracket, overrides)

    deck_a = _build_deck(payload["deck_a"])
    label_a, name_a, cmdr_a, partner_a, main_a, combos_a, text_a = deck_a
    rep_a = simulate_deck(
        cmdr_a,
        main_a,
        partner_commander=partner_a,
        runs=runs,
        turns=turns,
        seed=seed,
        bracket=profile.bracket,
        combos=combos_a,
        profile=profile,
    )

    comparison: dict[str, Any] | None = None
    deck_b_out: dict[str, Any] | None = None
    if payload.get("deck_b"):
        deck_b = _build_deck(payload["deck_b"])
        label_b, name_b, cmdr_b, partner_b, main_b, combos_b, text_b = deck_b
        rep_b = simulate_deck(
            cmdr_b,
            main_b,
            partner_commander=partner_b,
            runs=runs,
            turns=turns,
            seed=seed,
            bracket=profile.bracket,
            combos=combos_b,
            profile=profile,
        )
        comparison = compute_sim_comparison_from_names(
            extract_all_names(cmdr_a, partner_a, main_a),
            rep_a,
            extract_all_names(cmdr_b, partner_b, main_b),
            rep_b,
        )
        prompt_md = build_agent_optimization_prompt(
            cmdr_b,
            main_b,
            rep_b,
            partner_commander=partner_b,
            combos=combos_b,
            optimization_goal=goal,
            constraints_note=constraints_note,
            locked_cards=must_keep_cards,
            deck_name=name_b,
            baseline_report=rep_a,
            diff_added=comparison["added_in_b"],
            diff_removed=comparison["removed_from_a"],
        )
        deck_b_out = _serialize_deck(
            label_b, name_b, cmdr_b, partner_b, main_b, combos_b, text_b, rep_b
        )
    else:
        prompt_md = build_agent_optimization_prompt(
            cmdr_a,
            main_a,
            rep_a,
            partner_commander=partner_a,
            combos=combos_a,
            optimization_goal=goal,
            constraints_note=constraints_note,
            locked_cards=must_keep_cards,
            deck_name=name_a,
        )

    result = {
        "bracket": profile.bracket,
        "bracket_label": profile.label,
        "runs": runs,
        "turns": turns,
        "seed": seed,
        "optimization_goal": goal,
        "cached_a": False,
        "cached_b": False,
        "deck_a": _serialize_deck(
            label_a, name_a, cmdr_a, partner_a, main_a, combos_a, text_a, rep_a
        ),
        "deck_b": deck_b_out,
        "comparison": comparison,
        "locked_cards_applied": must_keep_cards,
        "agent_prompt_markdown": prompt_md,
    }
    return json.dumps(result)
