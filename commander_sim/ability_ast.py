"""Paragraph-scoped Hybrid Clause AST parser for generic Commander mechanics."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

TriggerKind = Literal[
    "etb",
    "dies",
    "attacks",
    "upkeep",
    "cast",
    "sacrifice",
    "static",
    "activated",
]

EffectKind = Literal[
    "damage_each_opp",
    "drain_each_opp",
    "draw",
    "create_tokens",
    "plus_counters",
    "blink_flicker",
    "voltron_buff",
    "token_multiplier",
    "counter_multiplier",
    "etb_multiplier",
    "dies_multiplier",
    "mana_or_treasure",
    "gy_recursion",
]

PerRef = Literal[
    "none",
    "creatures_you_control",
    "graveyard_cards",
    "opponents",
    "attackers",
    "lands",
    "enchantments",
    "artifacts",
    "counters",
    "tokens",
]

_WORD_NUMBERS: dict[str, int] = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "ten": 10,
}

_PURE_KEYWORD_RE = re.compile(
    r"^(?:flying|trample|haste|vigilance|lifelink|deathtouch|menace|reach|first strike|"
    r"double strike|hexproof|shroud|indestructible|flash|defender|ward\b[^,]*|prowess|"
    r"changeling|fear|intimidate|shadow|skulk|landwalk|\w+walk|partner\b.*|equip\b.*|"
    r"cycling\b.*|kicker\b.*|delve|convoke|affinity\b.*|improvise|cascade|storm)(?:,\s*"
    r"(?:flying|trample|haste|vigilance|lifelink|deathtouch|menace|reach|first strike|"
    r"double strike|hexproof|shroud|indestructible|flash|defender|ward\b[^,]*|prowess|"
    r"changeling|fear|intimidate|shadow|skulk|landwalk))*\.?$",
    re.IGNORECASE,
)

_ETB_PING_RE = re.compile(
    r"whenever (?:a|another) creature(?: you control| enters the battlefield| enters).*?"
    r"deals (\d+|one|two|three|four|x) damage to each opponent",
    re.IGNORECASE,
)
_DIES_DRAIN_RE = re.compile(
    r"whenever (?:a|another) creature(?: you control)? dies.*?"
    r"(?:each opponent loses (\d+|one|two|three) life|deals (\d+|one|two|three) damage to (?:each opponent|target player|target opponent))",
    re.IGNORECASE,
)
_DIES_TRIGGER_MULT_RE = re.compile(
    r"(?:a creature dying|creature you control dying|dies) causes a triggered ability.*?triggers? an additional time",
    re.IGNORECASE,
)
_ETB_TRIGGER_MULT_RE = re.compile(
    r"(?:entering|permanents entering).*?triggers? an additional time",
    re.IGNORECASE,
)
_TOKEN_MULT_RE = re.compile(
    r"if (?:an effect would create )?one or more.*?tokens? would be created under your control,\s*(?:it\s+)?(?:creates?\s+)?(?:twice|three times|double|that many plus one)\s+(?:as many|that many)|"
    r"(?:creates?|create)\s+(?:twice|three times)\s+that many of those tokens instead|"
    r"(?:twice|three times)\s+that many of those tokens\s+are created instead",
    re.IGNORECASE,
)
_COUNTER_MULT_RE = re.compile(
    r"if one or more (?:\+1/\+1 )?counters? would be (?:put|placed) on (?:a creature|an artifact or creature|a permanent) you control.*?"
    r"(twice that many|that many plus one)",
    re.IGNORECASE,
)
_SAC_OUTLET_RE = re.compile(
    r"sacrifice (?:a|another) (?:creature|permanent|artifact)\s*:\s*",
    re.IGNORECASE,
)
_BLINK_RE = re.compile(
    r"(?:exile target (?:creature|permanent|artifact|nonland permanent) you control,\s*then return (?:it|that card) to the battlefield|"
    r"exile (?:up to one|another) target creature you control.*?return it to the battlefield)",
    re.IGNORECASE,
)
_VOLTRON_BUFF_RE = re.compile(
    r"(?:equipped|enchanted) creature(?: and [^,]+)? gets? \+(\d+)/\+(\d+)|"
    r"whenever (?:another creature you control enters|a creature you control attacks), it gets \+(\d+)/\+(\d+)|"
    r"(?:equipped|enchanted) creature has (?:double strike|lifelink|trample|flying|unblockable|hexproof|indestructible)|"
    r"(?:creature tokens|creatures) you control get \+(\d+)/\+(\d+)",
    re.IGNORECASE,
)
_PER_EXPR_PATTERNS: tuple[tuple[re.Pattern[str], PerRef], ...] = (
    (re.compile(r"for each(?: other)? creature you control", re.IGNORECASE), "creatures_you_control"),
    (re.compile(r"for each card in your graveyard|for each permanent card in your graveyard", re.IGNORECASE), "graveyard_cards"),
    (re.compile(r"for each opponent", re.IGNORECASE), "opponents"),
    (re.compile(r"for each attacking creature", re.IGNORECASE), "attackers"),
    (re.compile(r"for each land you control", re.IGNORECASE), "lands"),
    (re.compile(r"for each enchantment you control", re.IGNORECASE), "enchantments"),
    (re.compile(r"for each artifact you control", re.IGNORECASE), "artifacts"),
    (re.compile(r"for each (?:counter|\+1/\+1 counter) on", re.IGNORECASE), "counters"),
    (re.compile(r"for each token you control", re.IGNORECASE), "tokens"),
)


class QuantityExpr(BaseModel):
    """Numeric or dynamic scaling quantity inside an ability clause."""

    base: int = 1
    per: PerRef = "none"


class Clause(BaseModel):
    """Single parsed mechanical clause extracted from one Oracle paragraph."""

    trigger: TriggerKind
    effect: EffectKind
    quantity: QuantityExpr = Field(default_factory=QuantityExpr)
    scope: str = "self"
    raw: str = ""


class ReplacementModifiers(BaseModel):
    """Static replacement multipliers extracted from Oracle replacement effects."""

    token_multiplier: int = 1
    counter_multiplier: int = 1
    counter_additive: int = 0
    etb_trigger_multiplier: int = 1
    dies_trigger_multiplier: int = 1


class ParsedOracleAST(BaseModel):
    """Structured paragraph-scoped Oracle parse output + leftover unparsed paragraphs."""

    clauses: list[Clause] = Field(default_factory=list)
    modifiers: ReplacementModifiers = Field(default_factory=ReplacementModifiers)
    unparsed: list[str] = Field(default_factory=list)


def _parse_num_token(tok: str | None, default: int = 1) -> int:
    if not tok:
        return default
    t = tok.strip().lower()
    if t.isdigit():
        return int(t)
    return _WORD_NUMBERS.get(t, default)


def _extract_quantity(para_low: str, default_base: int = 1) -> QuantityExpr:
    for pat, ref in _PER_EXPR_PATTERNS:
        if pat.search(para_low):
            return QuantityExpr(base=default_base, per=ref)
    return QuantityExpr(base=default_base, per="none")


def _detect_trigger(para_low: str) -> TriggerKind:
    if re.search(r"when(?:ever)? .*?\benters\b", para_low):
        return "etb"
    if re.search(r"when(?:ever)? .*?\bdies\b", para_low):
        return "dies"
    if re.search(r"whenever .*?\battacks?\b", para_low):
        return "attacks"
    if "at the beginning of your upkeep" in para_low or "at the beginning of each upkeep" in para_low:
        return "upkeep"
    if re.search(r"whenever you cast\b", para_low):
        return "cast"
    if _SAC_OUTLET_RE.search(para_low) or re.search(r"whenever you sacrifice\b", para_low):
        return "sacrifice"
    if ":" in para_low:
        return "activated"
    return "static"


def parse_oracle_clauses(oracle_text: str, *, type_line: str = "") -> ParsedOracleAST:
    """Parse multi-paragraph Oracle text into structured Clauses & ReplacementModifiers."""
    clauses: list[Clause] = []
    modifiers = ReplacementModifiers()
    unparsed: list[str] = []

    raw_paras = [p.strip() for p in (oracle_text or "").splitlines() if p.strip()]
    tl_low = (type_line or "").lower()

    for raw_p in raw_paras:
        cleaned = re.sub(r"\([^)]*\)", "", raw_p).strip()
        cleaned = re.sub(r"\s+", " ", cleaned)
        if not cleaned:
            continue
        # Strip ability words such as "Alliance — " or "Landfall — "
        no_flavor = re.sub(r"^[A-Za-z0-9' -]{2,32}\s+[—–-]\s+", "", cleaned).strip()
        low = no_flavor.lower()

        if _PURE_KEYWORD_RE.match(low):
            continue

        matched_any = False
        trig = _detect_trigger(low)

        # 1. Replacement multipliers
        if _TOKEN_MULT_RE.search(low):
            mult = 3 if "three times" in low else 2
            modifiers.token_multiplier = max(modifiers.token_multiplier, mult)
            clauses.append(
                Clause(
                    trigger="static",
                    effect="token_multiplier",
                    quantity=QuantityExpr(base=mult),
                    scope="tokens",
                    raw=raw_p,
                )
            )
            matched_any = True

        m_cm = _COUNTER_MULT_RE.search(low)
        if m_cm:
            phrase = m_cm.group(1).lower()
            if "twice" in phrase:
                modifiers.counter_multiplier = max(modifiers.counter_multiplier, 2)
                q = QuantityExpr(base=2)
            else:
                modifiers.counter_additive += 1
                q = QuantityExpr(base=1)
            clauses.append(
                Clause(
                    trigger="static",
                    effect="counter_multiplier",
                    quantity=q,
                    scope="counters",
                    raw=raw_p,
                )
            )
            matched_any = True

        if _ETB_TRIGGER_MULT_RE.search(low):
            modifiers.etb_trigger_multiplier = max(modifiers.etb_trigger_multiplier, 2)
            clauses.append(
                Clause(
                    trigger="static",
                    effect="etb_multiplier",
                    quantity=QuantityExpr(base=2),
                    scope="etb",
                    raw=raw_p,
                )
            )
            matched_any = True

        if _DIES_TRIGGER_MULT_RE.search(low):
            modifiers.dies_trigger_multiplier = max(modifiers.dies_trigger_multiplier, 2)
            clauses.append(
                Clause(
                    trigger="static",
                    effect="dies_multiplier",
                    quantity=QuantityExpr(base=2),
                    scope="dies",
                    raw=raw_p,
                )
            )
            matched_any = True

        # 2. ETB ping to each opponent
        m_ep = _ETB_PING_RE.search(low)
        if m_ep:
            amt = _parse_num_token(m_ep.group(1), 1)
            clauses.append(
                Clause(
                    trigger="etb",
                    effect="damage_each_opp",
                    quantity=_extract_quantity(low, amt),
                    scope="another_creature" if "another creature" in low else "creature_you_control",
                    raw=raw_p,
                )
            )
            matched_any = True

        # 3. Dies drain / damage
        m_dd = _DIES_DRAIN_RE.search(low)
        if m_dd:
            amt = _parse_num_token(m_dd.group(1) or m_dd.group(2), 1)
            clauses.append(
                Clause(
                    trigger="dies",
                    effect="drain_each_opp",
                    quantity=_extract_quantity(low, amt),
                    scope="creature_you_control" if "you control" in low else "any_creature",
                    raw=raw_p,
                )
            )
            matched_any = True

        # 4. Free / cheap sacrifice outlet value
        if _SAC_OUTLET_RE.search(low) and trig == "sacrifice":
            eff: EffectKind = (
                "damage_each_opp"
                if "damage to" in low
                else ("mana_or_treasure" if ("add {" in low or "treasure token" in low) else ("plus_counters" if "+1/+1 counter" in low else "draw"))
            )
            clauses.append(
                Clause(
                    trigger="sacrifice",
                    effect=eff,
                    quantity=_extract_quantity(low, 1),
                    scope="creature_you_control",
                    raw=raw_p,
                )
            )
            matched_any = True

        # 5. Blink / Flicker
        if _BLINK_RE.search(low):
            clauses.append(
                Clause(
                    trigger=trig,
                    effect="blink_flicker",
                    quantity=QuantityExpr(base=1),
                    scope="creature_you_control",
                    raw=raw_p,
                )
            )
            matched_any = True

        # 6. Voltron / combat buff
        m_vb = _VOLTRON_BUFF_RE.search(low)
        if m_vb:
            p_str = m_vb.group(1) or m_vb.group(3) or m_vb.group(5)
            buff = int(p_str) if p_str and p_str.isdigit() else (2 if "double strike" in low else 1)
            clauses.append(
                Clause(
                    trigger=trig,
                    effect="voltron_buff",
                    quantity=_extract_quantity(low, buff),
                    scope="equipped_or_enchanted" if ("equipped" in low or "enchanted" in low or "equipment" in tl_low or "aura" in tl_low) else "creatures_you_control",
                    raw=raw_p,
                )
            )
            matched_any = True

        # 7. General draw / token / +1/+1 counter / mana / recursion fallback classification
        if not matched_any:
            m_tok = re.search(r"create (\d+|a|an|one|two|three|four|x)\s+.*?tokens?", low)
            m_drw = re.search(r"draw (\d+|a|one|two|three|x) cards?", low)
            m_ctr = re.search(r"put (\d+|a|one|two|three|x) \+1/\+1 counters?", low)
            if m_tok:
                clauses.append(
                    Clause(
                        trigger=trig,
                        effect="create_tokens",
                        quantity=_extract_quantity(low, _parse_num_token(m_tok.group(1), 1)),
                        scope="self",
                        raw=raw_p,
                    )
                )
                matched_any = True
            elif m_drw:
                clauses.append(
                    Clause(
                        trigger=trig,
                        effect="draw",
                        quantity=_extract_quantity(low, _parse_num_token(m_drw.group(1), 1)),
                        scope="self",
                        raw=raw_p,
                    )
                )
                matched_any = True
            elif m_ctr:
                clauses.append(
                    Clause(
                        trigger=trig,
                        effect="plus_counters",
                        quantity=_extract_quantity(low, _parse_num_token(m_ctr.group(1), 1)),
                        scope="self",
                        raw=raw_p,
                    )
                )
                matched_any = True
            elif "return target" in low and "from your graveyard to" in low:
                clauses.append(
                    Clause(
                        trigger=trig,
                        effect="gy_recursion",
                        quantity=QuantityExpr(base=1),
                        scope="graveyard",
                        raw=raw_p,
                    )
                )
                matched_any = True
            elif re.search(r"\badd \{|\btreasure token\b", low):
                clauses.append(
                    Clause(
                        trigger=trig,
                        effect="mana_or_treasure",
                        quantity=_extract_quantity(low, 1),
                        scope="self",
                        raw=raw_p,
                    )
                )
                matched_any = True

        if not matched_any:
            unparsed.append(raw_p)

    return ParsedOracleAST(clauses=clauses, modifiers=modifiers, unparsed=unparsed)
