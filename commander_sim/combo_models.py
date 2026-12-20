"""Pure-Python Commander Spellbook combo data models and variant parser."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel, Field


class ComboPiece(BaseModel):
    """Single card requirement in a Commander Spellbook combo."""

    card_name: str
    zones: set[str] = Field(default_factory=lambda: {"B", "H"})
    must_be_commander: bool = False


class ComboLine(BaseModel):
    """Normalized combo line (2-card, 3-card, or Commander+) from Commander Spellbook."""

    id: str
    pieces: list[ComboPiece]
    extra_required_cards: int = 0
    extra_mana_needed: int = 0
    bracket_tag: str = ""
    is_early_two_card: bool = False
    produces: list[str] = Field(default_factory=list)
    label: str = ""


def canonical_deck_hash(commanders: list[str], mainboard: list[str]) -> str:
    """Return a deterministic SHA-256 hash for a sorted decklist."""
    payload = {
        "commanders": sorted({c.strip() for c in commanders if c.strip()}),
        "main": sorted({m.strip() for m in mainboard if m.strip()}),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def parse_spellbook_included(variants: list[dict[str, Any]]) -> list[ComboLine]:
    """Parse raw Spellbook `included` variants into deduplicated `ComboLine`s."""
    grouped: dict[tuple[str, ...], ComboLine] = {}

    for var in variants:
        uses = var.get("uses") or []
        if not uses:
            continue
        pieces: list[ComboPiece] = []
        valid = True
        for use in uses:
            card_obj = use.get("card") or {}
            cname = str(card_obj.get("name") or "").strip()
            if not cname:
                valid = False
                break
            raw_zones = {str(z).upper() for z in (use.get("zoneLocations") or []) if z}
            if not raw_zones:
                raw_zones = {"B"}
            pieces.append(
                ComboPiece(
                    card_name=cname,
                    zones=raw_zones,
                    must_be_commander=bool(use.get("mustBeCommander")),
                )
            )
        if not valid or len(pieces) < 2:
            continue

        req_qty = sum(int(req.get("quantity") or 1) for req in (var.get("requires") or []))
        pieces.sort(key=lambda p: (0 if p.must_be_commander else 1, p.card_name))
        extra_mv = int(var.get("manaValueNeeded") or 0)
        b_tag = str(var.get("bracketTag") or "").strip().upper()
        produces = [
            str((prod.get("feature") or {}).get("name") or "").strip()
            for prod in (var.get("produces") or [])
            if (prod.get("feature") or {}).get("name")
        ]
        # Only true <=2-card combos (including template `requires`) with early/ruthless tags or low extra cost count as early B3 flags
        is_two_card = (len(pieces) + req_qty) <= 2
        is_early_two_card = is_two_card and (b_tag in ("R", "4", "5", "C") or extra_mv <= 4)

        key = tuple(sorted(p.card_name.casefold() for p in pieces))
        existing = grouped.get(key)
        if existing is None:
            grouped[key] = ComboLine(
                id=str(var.get("id") or "+".join(key)),
                pieces=pieces,
                extra_required_cards=req_qty,
                extra_mana_needed=extra_mv,
                bracket_tag=b_tag,
                is_early_two_card=is_early_two_card,
                produces=produces,
                label=" + ".join(p.card_name for p in pieces),
            )
        elif (req_qty, extra_mv) <= (existing.extra_required_cards, existing.extra_mana_needed):
            if (req_qty, extra_mv) < (existing.extra_required_cards, existing.extra_mana_needed):
                grouped[key] = ComboLine(
                    id=str(var.get("id") or existing.id),
                    pieces=pieces,
                    extra_required_cards=req_qty,
                    extra_mana_needed=extra_mv,
                    bracket_tag=b_tag or existing.bracket_tag,
                    is_early_two_card=is_early_two_card,
                    produces=produces or existing.produces,
                    label=" + ".join(p.card_name for p in pieces),
                )
            else:
                zone_by_name = {p.card_name.casefold(): p.zones for p in pieces}
                for ep in existing.pieces:
                    ep.zones |= zone_by_name.get(ep.card_name.casefold(), set())
                existing.is_early_two_card = existing.is_early_two_card or is_early_two_card

    out = list(grouped.values())
    out.sort(key=lambda c: (len(c.pieces), c.extra_mana_needed, c.label))
    return out


def filter_combos_for_deck(
    pool_combos: list[ComboLine],
    commanders: list[str],
    mainboard: list[str],
) -> list[ComboLine]:
    """Filter a superset pool's cached `ComboLine`s down to cards present in this specific deck."""
    cmdr_set = {c.strip().casefold() for c in commanders if c.strip()}
    all_set = cmdr_set | {m.strip().casefold() for m in mainboard if m.strip()}
    matched: list[ComboLine] = []
    for combo in pool_combos:
        ok = True
        for piece in combo.pieces:
            low = piece.card_name.strip().casefold()
            if piece.must_be_commander:
                if low not in cmdr_set:
                    ok = False
                    break
            elif low not in all_set:
                ok = False
                break
        if ok:
            matched.append(combo)
    return matched
