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
    "combat_begin",
    "end_step",
    "next_main_phase",
    "life_loss",
    "static",
    "activated",
]

EffectKind = Literal[
    "damage_each_opp",
    "drain_each_opp",
    "counter_spell",
    "draw",
    "pay_life_draw",
    "extra_phase",
    "draw_multiplier",
    "damage_multiplier",
    "cast_from_top",
    "cost_reduction",
    "trigger_multiplier",
    "pillowfort_tax",
    "forced_edict",
    "board_protection",
    "opp_hand_size_mod",
    "opp_discard",
    "opp_draw_limit",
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
    "untap_all",
    "grant_gy_flashback",
    "mass_team_copy_eot",
    "storm_spell_damage",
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
    "countered_spell_mv",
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
_ARTIFACT_ETB_PING_RE = re.compile(
    r"whenever (?:an|another) artifact(?: you control)? enters.*?"
    r"(?:deals (\d+|one|two|three) damage to each opponent|each opponent loses (\d+|one|two|three) life)",
    re.IGNORECASE,
)
_POWER_ETB_PING_RE = re.compile(
    r"whenever (?:a|another) creature you control enters,\s*"
    r"(?:it|this [a-z]+) deals damage equal to (?:its|that creature's) power to (?:any target|target|each opponent)",
    re.IGNORECASE,
)
_SPELL_CAST_PING_RE = re.compile(
    r"whenever you cast an? (instant or sorcery|noncreature) spell.*?"
    r"(?:deals (\d+|one|two|three) damage to each opponent|each opponent loses (\d+|one|two|three) life)",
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
_DRAW_MULT_RE = re.compile(
    r"if you would draw a card(?: except the first one[^,]*)?,\s*draw (two|three|\d+) cards instead",
    re.IGNORECASE,
)
_DAMAGE_MULT_RE = re.compile(
    r"if a source(?: you control)? would deal(?: noncombat)? damage to "
    r"(?:an opponent|a permanent or player|any target)[^,]*,\s*it deals (double|twice|triple|three times) that damage",
    re.IGNORECASE,
)
_POWER_DOUBLE_RE = re.compile(
    r"double the power(?: and toughness)? of each(?: other)? creature you control",
    re.IGNORECASE,
)
_GENERAL_TRIGGER_MULT_RE = re.compile(
    r"if (?:you casting or copying an instant or sorcery spell causes )?"
    r"a triggered ability of (?:another |a )?(?:[a-z]+ )*(?:creature|permanent|shaman|wizard) you control"
    r"(?: of the chosen type)? (?:to trigger|triggers),\s*(?:it|that ability) triggers an additional time",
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
_TRIBAL_LORD_RE = re.compile(
    r"^(?:other\s+)?[a-z]+(?:\s+creatures)?\s+you\s+control(?:\s+of\s+the\s+chosen\s+type)?\s+get\s+\+(\d+)/\+(\d+)|"
    r"^each legendary creature you control gets \+(\d+)/\+(\d+)",
    re.IGNORECASE,
)
_CAST_FROM_TOP_RE = re.compile(
    r"you may (?:play lands and cast spells|cast ([a-z ]+?) spells|play lands) from the top of your library",
    re.IGNORECASE,
)
_COST_REDUCTION_RE = re.compile(
    r"(?:the first\s+)?(instant and sorcery|instant or sorcery|artifact|enchantment|creature|noncreature)?\s*"
    r"spells?(?:\s+you\s+cast)?(?:\s+of\s+the\s+chosen\s+type|\s+each\s+turn)?\s+costs?\s+\{(\d+)\}\s+less\s+to\s+cast",
    re.IGNORECASE,
)
_FORCED_EDICT_RE = re.compile(
    r"each (?:other )?(?:player|opponent) sacrifices a (?:nontoken )?creature",
    re.IGNORECASE,
)
_OPP_HAND_REDUCE_RE = re.compile(
    r"each opponent's maximum hand size is reduced by (\d+|one|two|three|four|five|six|seven)",
    re.IGNORECASE,
)
_OPP_HAND_SET_RE = re.compile(
    r"each (?:player's|opponent's) maximum hand size is (zero|\d+|one|two|three|four)",
    re.IGNORECASE,
)
_OPP_DISCARD_HAND_RE = re.compile(
    r"each (?:other )?(?:player|opponent) discards their hand",
    re.IGNORECASE,
)
_OPP_DISCARD_EACH_RE = re.compile(
    r"each (?:other )?(?:player|opponent) discards (\d+|a|an|one|two|three|four) cards?",
    re.IGNORECASE,
)
_OPP_DISCARD_TARGET_RE = re.compile(
    r"target (?:player|opponent) discards (\d+|a|an|one|two|three) cards?|"
    r"target (?:player|opponent) reveals their hand\.[^\n]*?discards that card",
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
    (re.compile(r"equal to that spell's mana value|where x is that spell's mana value", re.IGNORECASE), "countered_spell_mv"),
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
    cost_mana: int = 0
    cost_life: int = 0
    raw: str = ""


class ReplacementModifiers(BaseModel):
    """Static replacement multipliers extracted from Oracle replacement effects."""

    token_multiplier: int = 1
    counter_multiplier: int = 1
    counter_additive: int = 0
    etb_trigger_multiplier: int = 1
    dies_trigger_multiplier: int = 1
    draw_multiplier: int = 1
    damage_multiplier: int = 1
    cast_trigger_multiplier: int = 1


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


def _parse_activated_costs(lhs_low: str) -> tuple[int, int]:
    """Extract (mana_cost, life_cost) from an activated ability's cost prefix."""
    mana = 0
    for sym in re.findall(r"\{([^}]+)\}", lhs_low):
        s = sym.strip().lower()
        if s in ("t", "q", "e", "x"):
            continue
        if s.isdigit():
            mana += int(s)
        elif s.startswith("2/"):
            mana += 2
        elif s in ("w", "u", "b", "r", "g", "c", "s") or "/" in s:
            mana += 1
    m_life = re.search(r"\bpay\s+(\d+)\s+life\b", lhs_low)
    life = int(m_life.group(1)) if m_life else 0
    return mana, life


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
    if "at the beginning of combat" in para_low or "at the beginning of each combat" in para_low:
        return "combat_begin"
    if (
        "at the beginning of your end step" in para_low
        or "at the beginning of each end step" in para_low
        or "at the beginning of each of your postcombat main phases" in para_low
        or "at the beginning of your postcombat main phase" in para_low
    ):
        return "end_step"
    if "at the beginning of your next main phase" in para_low or "at the beginning of your next precombat main phase" in para_low:
        return "next_main_phase"
    if re.search(r"whenever you lose life\b", para_low):
        return "life_loss"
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

        m_dm = _DRAW_MULT_RE.search(low)
        if m_dm:
            mult = _parse_num_token(m_dm.group(1), 2)
            modifiers.draw_multiplier = max(modifiers.draw_multiplier, mult)
            clauses.append(
                Clause(
                    trigger="static",
                    effect="draw_multiplier",
                    quantity=QuantityExpr(base=mult),
                    scope="draw",
                    raw=raw_p,
                )
            )
            matched_any = True

        m_dmg = _DAMAGE_MULT_RE.search(low)
        if m_dmg:
            g1 = m_dmg.group(1).lower()
            mult = 3 if ("triple" in g1 or "three" in g1) else 2
            modifiers.damage_multiplier = max(modifiers.damage_multiplier, mult)
            clauses.append(
                Clause(
                    trigger="static",
                    effect="damage_multiplier",
                    quantity=QuantityExpr(base=mult),
                    scope="damage",
                    raw=raw_p,
                )
            )
            matched_any = True
        elif _POWER_DOUBLE_RE.search(low):
            clauses.append(
                Clause(
                    trigger=trig,
                    effect="damage_multiplier",
                    quantity=QuantityExpr(base=2),
                    scope="combat_power",
                    raw=raw_p,
                )
            )
            matched_any = True

        if _GENERAL_TRIGGER_MULT_RE.search(low):
            if "instant or sorcery" in low:
                modifiers.cast_trigger_multiplier = max(modifiers.cast_trigger_multiplier, 2)
                g_scope = "cast"
            else:
                modifiers.etb_trigger_multiplier = max(modifiers.etb_trigger_multiplier, 2)
                g_scope = "permanent_triggers"
            clauses.append(
                Clause(
                    trigger="static",
                    effect="trigger_multiplier",
                    quantity=QuantityExpr(base=2),
                    scope=g_scope,
                    raw=raw_p,
                )
            )
            matched_any = True

        # 2. ETB / artifact / power / spell-cast pings to each opponent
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

        m_ap = _ARTIFACT_ETB_PING_RE.search(low)
        if m_ap:
            amt = _parse_num_token(m_ap.group(1) or m_ap.group(2), 1)
            clauses.append(
                Clause(
                    trigger="etb",
                    effect="damage_each_opp",
                    quantity=QuantityExpr(base=amt),
                    scope="artifact_you_control",
                    raw=raw_p,
                )
            )
            matched_any = True

        if _POWER_ETB_PING_RE.search(low):
            clauses.append(
                Clause(
                    trigger="etb",
                    effect="damage_each_opp",
                    quantity=QuantityExpr(base=2),
                    scope="creature_power_etb",
                    raw=raw_p,
                )
            )
            matched_any = True

        m_sp = _SPELL_CAST_PING_RE.search(low)
        if m_sp:
            amt = _parse_num_token(m_sp.group(2) or m_sp.group(3), 1)
            sp_scope = "instant_sorcery" if "instant" in m_sp.group(1).lower() else "noncreature"
            clauses.append(
                Clause(
                    trigger="cast",
                    effect="damage_each_opp",
                    quantity=QuantityExpr(base=amt),
                    scope=sp_scope,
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

        # 6. Voltron / combat buff / tribal lords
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
        else:
            m_tl = _TRIBAL_LORD_RE.search(low)
            if m_tl and "this creature gets" not in low:
                p_str = m_tl.group(1) or m_tl.group(3)
                buff = int(p_str) if p_str and p_str.isdigit() else 1
                clauses.append(
                    Clause(
                        trigger="static",
                        effect="voltron_buff",
                        quantity=_extract_quantity(low, buff),
                        scope="creatures_you_control",
                        raw=raw_p,
                    )
                )
                matched_any = True

        # 6b. Activated / triggered life-for-cards
        if ":" in low:
            lhs_a, rhs_a = low.split(":", 1)
            c_mana, c_life = _parse_activated_costs(lhs_a)
            if c_life > 0 and "next end step" not in rhs_a:
                m_pld = re.search(r"\bdraw\s+(\d+|a|an|one|two|three|four|five|six|seven)\s+cards?\b", rhs_a)
                if m_pld:
                    clauses.append(
                        Clause(
                            trigger=trig,
                            effect="pay_life_draw",
                            quantity=QuantityExpr(base=_parse_num_token(m_pld.group(1), 1)),
                            cost_mana=c_mana,
                            cost_life=c_life,
                            scope="self",
                            raw=raw_p,
                        )
                    )
                    matched_any = True
        elif "whenever you lose life, draw that many cards" in low:
            clauses.append(
                Clause(
                    trigger="life_loss",
                    effect="pay_life_draw",
                    quantity=QuantityExpr(base=2),
                    cost_mana=1,
                    cost_life=2,
                    scope="life_loss_trigger",
                    raw=raw_p,
                )
            )
            matched_any = True

        # 6c. Extra beginning / upkeep / combat phases
        if "additional beginning phase" in low or "additional upkeep step" in low or "additional combat phase" in low:
            c_mana, c_life = _parse_activated_costs(low.split(":", 1)[0]) if ":" in low else (0, 0)
            ph_scope = (
                "beginning"
                if "additional beginning phase" in low
                else ("upkeep" if "additional upkeep step" in low else "combat")
            )
            clauses.append(
                Clause(
                    trigger=trig,
                    effect="extra_phase",
                    scope=ph_scope,
                    cost_mana=c_mana,
                    cost_life=c_life,
                    raw=raw_p,
                )
            )
            matched_any = True

        # 6d. Play / cast from top of library
        m_top = _CAST_FROM_TOP_RE.search(low)
        if m_top:
            raw_t = (m_top.group(1) or "").strip().lower()
            if "play lands and cast spells" in m_top.group(0).lower() or raw_t in ("", "nonland"):
                t_scope = "any"
            elif "creature" in raw_t:
                t_scope = "creature"
            elif "artifact" in raw_t:
                t_scope = "artifact"
            elif "instant" in raw_t or "sorcery" in raw_t:
                t_scope = "instant_sorcery"
            else:
                t_scope = "land"
            clauses.append(
                Clause(
                    trigger="static",
                    effect="cast_from_top",
                    scope=t_scope,
                    raw=raw_p,
                )
            )
            matched_any = True

        # 6e. Chosen-type / first-spell cost reducers
        m_cr = _COST_REDUCTION_RE.search(low)
        if m_cr:
            raw_s = (m_cr.group(1) or "").strip().lower()
            if raw_s in ("instant and sorcery", "instant or sorcery"):
                cr_scope = "instant_sorcery"
            elif raw_s in ("artifact", "enchantment", "creature"):
                cr_scope = raw_s
            else:
                cr_scope = "all"
            clauses.append(
                Clause(
                    trigger="static",
                    effect="cost_reduction",
                    quantity=QuantityExpr(base=int(m_cr.group(2))),
                    scope=cr_scope,
                    raw=raw_p,
                )
            )
            matched_any = True

        # 6f. Pillowfort, forced edicts & board protection grants
        if "creatures can't attack you unless their controller pays" in low or "creatures your opponents control enter tapped" in low:
            clauses.append(
                Clause(
                    trigger="static",
                    effect="pillowfort_tax",
                    scope="attack_tax",
                    raw=raw_p,
                )
            )
            matched_any = True

        if _FORCED_EDICT_RE.search(low):
            clauses.append(
                Clause(
                    trigger=trig,
                    effect="forced_edict",
                    scope="each_opp_or_player",
                    raw=raw_p,
                )
            )
            matched_any = True

        # 6g. Opponent hand size modifiers, discards & extra-draw locks
        m_hr = _OPP_HAND_REDUCE_RE.search(low)
        if m_hr:
            amt = _parse_num_token(m_hr.group(1), 7)
            clauses.append(
                Clause(
                    trigger="static",
                    effect="opp_hand_size_mod",
                    quantity=QuantityExpr(base=amt),
                    scope="each_opponent",
                    raw=raw_p,
                )
            )
            matched_any = True
        else:
            m_hs = _OPP_HAND_SET_RE.search(low)
            if m_hs:
                raw_sz = m_hs.group(1).lower()
                target_sz = 0 if raw_sz == "zero" else _parse_num_token(raw_sz, 4)
                red = max(0, 7 - target_sz)
                clauses.append(
                    Clause(
                        trigger="static",
                        effect="opp_hand_size_mod",
                        quantity=QuantityExpr(base=red),
                        scope="each_opponent",
                        raw=raw_p,
                    )
                )
                matched_any = True

        if _OPP_DISCARD_HAND_RE.search(low):
            clauses.append(
                Clause(
                    trigger=trig,
                    effect="opp_discard",
                    quantity=QuantityExpr(base=7),
                    scope="each_opponent",
                    raw=raw_p,
                )
            )
            matched_any = True
        else:
            m_de = _OPP_DISCARD_EACH_RE.search(low)
            if m_de:
                clauses.append(
                    Clause(
                        trigger=trig,
                        effect="opp_discard",
                        quantity=QuantityExpr(base=_parse_num_token(m_de.group(1), 1)),
                        scope="each_opponent",
                        raw=raw_p,
                    )
                )
                matched_any = True
            else:
                m_dt = _OPP_DISCARD_TARGET_RE.search(low)
                if m_dt:
                    amt = _parse_num_token(m_dt.group(1), 1) if m_dt.group(1) else 1
                    clauses.append(
                        Clause(
                            trigger=trig,
                            effect="opp_discard",
                            quantity=QuantityExpr(base=amt),
                            scope="target_opponent",
                            raw=raw_p,
                        )
                    )
                    matched_any = True

        if (
            "each opponent can't draw more than one card each turn" in low
            or "each player can't draw more than one card each turn" in low
            or (
                "whenever an opponent draws a card except the first one" not in low
                and "if an opponent would draw a card except the first one" in low
            )
        ):
            clauses.append(
                Clause(
                    trigger="static",
                    effect="opp_draw_limit",
                    quantity=QuantityExpr(base=1),
                    scope="each_opponent",
                    raw=raw_p,
                )
            )
            matched_any = True

        if re.search(
            r"(?:other )?(?:creatures|permanents) you control have [^\n.]*\b(?:indestructible|hexproof|shroud)\b|"
            r"enchanted (?:creature|permanent) (?:has|is) [^\n.]*\b(?:indestructible|hexproof|shroud)\b",
            low,
        ):
            clauses.append(
                Clause(
                    trigger="static",
                    effect="board_protection",
                    scope="static_shield",
                    raw=raw_p,
                )
            )
            matched_any = True
        elif ":" in low:
            lhs_p, rhs_p = low.split(":", 1)
            if "sacrifice this " in lhs_p and re.search(
                r"creatures you control gain [^\n.]*\b(?:indestructible|hexproof|protection)\b",
                rhs_p,
            ):
                clauses.append(
                    Clause(
                        trigger=trig,
                        effect="board_protection",
                        scope="sacrifice_shield",
                        raw=raw_p,
                    )
                )
                matched_any = True
            elif re.search(
                r"(?:another )?target creature you control gains (?:protection|shroud|hexproof|indestructible)",
                rhs_p,
            ):
                clauses.append(
                    Clause(
                        trigger=trig,
                        effect="board_protection",
                        scope="target_shield",
                        raw=raw_p,
                    )
                )
                matched_any = True

        # 6h. Counterspells with delayed next-main-phase mana or MV-scaled token/treasure refunds
        if re.search(r"\bcounter target [^\n.]*\bspell\b", low):
            clauses.append(
                Clause(
                    trigger="cast",
                    effect="counter_spell",
                    scope="noncreature" if "noncreature spell" in low else "any",
                    raw=raw_p,
                )
            )
            matched_any = True
            if "at the beginning of your next" in low and "main phase" in low and "add " in low:
                clauses.append(
                    Clause(
                        trigger="next_main_phase",
                        effect="mana_or_treasure",
                        quantity=_extract_quantity(low, 1),
                        scope=(
                            "any_color_mana"
                            if ("any combination of colors" in low or "any one color" in low)
                            else "colorless_mana"
                        ),
                        raw=raw_p,
                    )
                )
            m_ct = re.search(r"create (\d+|a|an|one|two|three|four|x)\s+.*?tokens?", low)
            if m_ct:
                clauses.append(
                    Clause(
                        trigger="cast",
                        effect="mana_or_treasure" if "treasure token" in low else "create_tokens",
                        quantity=_extract_quantity(low, _parse_num_token(m_ct.group(1), 1)),
                        scope="treasure" if "treasure token" in low else "self",
                        raw=raw_p,
                    )
                )

        # 6i. Mass untap, turn-wide GY flashback, mass team copy EOT, storm spell damage
        if (
            "untap all lands you control" in low
            or (
                "choose artifact, creature, or land" in low
                and "untap all tapped permanents of that type" in low
            )
        ):
            clauses.append(
                Clause(
                    trigger=trig,
                    effect="untap_all",
                    scope="lands",
                    raw=raw_p,
                )
            )
            matched_any = True
        elif "untap all nonland permanents you control" in low:
            clauses.append(
                Clause(
                    trigger=trig,
                    effect="untap_all",
                    scope="nonland_permanents",
                    raw=raw_p,
                )
            )
            matched_any = True

        if "each instant and sorcery card in your graveyard gains flashback until end of turn" in low:
            clauses.append(
                Clause(
                    trigger=trig,
                    effect="grant_gy_flashback",
                    scope="instant_sorcery",
                    raw=raw_p,
                )
            )
            matched_any = True

        if re.search(
            r"each other creature(?: you control)? becomes a copy of (?:that|target) creature until end of turn",
            low,
        ):
            clauses.append(
                Clause(
                    trigger=trig,
                    effect="mass_team_copy_eot",
                    scope="creatures_you_control",
                    raw=raw_p,
                )
            )
            matched_any = True

        if (
            "whenever you cast an instant or sorcery spell" in low
            and "deals damage to each opponent equal to the number of instant and sorcery spells you've cast this turn"
            in low
        ):
            clauses.append(
                Clause(
                    trigger="cast",
                    effect="storm_spell_damage",
                    scope="instant_sorcery",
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
