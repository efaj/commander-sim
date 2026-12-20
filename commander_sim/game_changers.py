"""Official December 14, 2026 Commander Brackets Beta Game Changers catalog.

This is the sole simulator module permitted to match exact card names because
Wizards of the Coast's Commander Format Panel Game Changers list is an explicit
named catalog rather than an Oracle-text mechanic.
"""

from __future__ import annotations

from typing import Literal

GameChangerCategory = Literal[
    "Disruption",
    "Tutors",
    "Resource Advantage",
    "Permanent Fast Mana",
    "Combo Pieces",
]

GAME_CHANGERS_DEC_2026: dict[str, GameChangerCategory] = {
    # Disruption (17)
    "Drannith Magistrate": "Disruption",
    "Farewell": "Disruption",
    "Humility": "Disruption",
    "Teferi's Protection": "Disruption",
    "Cyclonic Rift": "Disruption",
    "Fierce Guardianship": "Disruption",
    "Force of Will": "Disruption",
    "Narset, Parter of Veils": "Disruption",
    "Braids, Cabal Minion": "Disruption",
    "Opposition Agent": "Disruption",
    "Tergrid, God of Fright": "Disruption",
    "Aura Shards": "Disruption",
    "Grand Arbiter Augustin IV": "Disruption",
    "Notion Thief": "Disruption",
    "Glacial Chasm": "Disruption",
    "The Tabernacle at Pendrell Vale": "Disruption",
    # Tutors (15)
    "Enlightened Tutor": "Tutors",
    "Gifts Ungiven": "Tutors",
    "Intuition": "Tutors",
    "Mystical Tutor": "Tutors",
    "Demonic Consultation": "Tutors",
    "Demonic Tutor": "Tutors",
    "Entomb": "Tutors",
    "Imperial Seal": "Tutors",
    "Tainted Pact": "Tutors",
    "Vampiric Tutor": "Tutors",
    "Gamble": "Tutors",
    "Crop Rotation": "Tutors",
    "Natural Order": "Tutors",
    "Survival of the Fittest": "Tutors",
    "Worldly Tutor": "Tutors",
    # Resource Advantage (10 named + 1 oracle_id below = 11)
    "Smothering Tithe": "Resource Advantage",
    "Mana Drain": "Resource Advantage",
    "Rhystic Study": "Resource Advantage",
    "Bolas's Citadel": "Resource Advantage",
    "Griselbrand": "Resource Advantage",
    "Necropotence": "Resource Advantage",
    "Jeska's Will": "Resource Advantage",
    "Seedborn Muse": "Resource Advantage",
    "Sylvan Primordial": "Resource Advantage",
    "Field of the Dead": "Resource Advantage",
    # Permanent Fast Mana (12)
    "Serra's Sanctum": "Permanent Fast Mana",
    "Gaea's Cradle": "Permanent Fast Mana",
    "Ancient Tomb": "Permanent Fast Mana",
    "Chrome Mox": "Permanent Fast Mana",
    "Gemstone Caverns": "Permanent Fast Mana",
    "Grim Monolith": "Permanent Fast Mana",
    "Lion's Eye Diamond": "Permanent Fast Mana",
    "Mana Vault": "Permanent Fast Mana",
    "Mishra's Workshop": "Permanent Fast Mana",
    "Mox Amber": "Permanent Fast Mana",
    "Mox Diamond": "Permanent Fast Mana",
    "Mox Opal": "Permanent Fast Mana",
    # Combo Pieces (4)
    "Displacer Kitten": "Combo Pieces",
    "Thassa's Oracle": "Combo Pieces",
    "Ad Nauseam": "Combo Pieces",
    "Underworld Breach": "Combo Pieces",
}

# UB-only official Game Changers keyed by Scryfall oracle_id to keep franchise names out of code.
_GC_BY_ORACLE_ID: dict[str, GameChangerCategory] = {
    "ea5103f5-27e0-4eb1-902c-7f34652d6bf3": "Disruption",
    "3aa83ed2-f48b-4ce6-a614-2c54ddf50538": "Resource Advantage",
}

PERMANENT_FAST_MANA_GCS: frozenset[str] = frozenset(
    name for name, cat in GAME_CHANGERS_DEC_2026.items() if cat == "Permanent Fast Mana"
)

REMOVED_GAME_CHANGERS_DEC_2026: frozenset[str] = frozenset(
    {
        "Biorhythm",
        "Coalition Victory",
        "Consecrated Sphinx",
        "Panoptic Mirror",
    }
)


def _normalize_lookup_key(name: str) -> str:
    """Normalize apostrophes, whitespace, and DFC `//` suffixes for lookup."""
    front = name.split("//", 1)[0].strip()
    return front.replace("\u2019", "'").replace("\u2018", "'").casefold()


_LOWER_LOOKUP: dict[str, GameChangerCategory] = {
    _normalize_lookup_key(name): cat for name, cat in GAME_CHANGERS_DEC_2026.items()
}


def lookup_game_changer_category(
    name: str, *, oracle_id: str | None = None
) -> GameChangerCategory | None:
    """Return the Dec 14, 2026 Game Changer category by name or Scryfall oracle_id."""
    if oracle_id:
        by_oid = _GC_BY_ORACLE_ID.get(str(oracle_id).strip().lower())
        if by_oid is not None:
            return by_oid
    if not name:
        return None
    return _LOWER_LOOKUP.get(_normalize_lookup_key(name))
