"""Commander decklist parser supporting Moxfield, Archidekt, MTGO, and Arena formats."""

from __future__ import annotations

import re
from pydantic import BaseModel, Field

LINE_RE = re.compile(
    r"^\s*(\d+)\s*x?\s+([^\(\[\*\#\n]+?)(?:\s+\([A-Za-z0-9]+\)\s*[\w\-]*)?(?:\s+\[[^\]]+\])*(?:\s+\*[A-Za-z0-9]+\*)*(?:\s+#.*)?\s*$"
)
TAG_RE = re.compile(r"\*(?:F|FE|E|CMDR|COMMANDER)\*", flags=re.IGNORECASE)
SET_NUM_RE = re.compile(r"\s+(?:\([A-Za-z0-9]{2,6}\)(?:\s+[\w\-\★]+)?|\[[^\]]+\]).*$")


class DeckParseError(ValueError):
    """Raised when a decklist cannot be parsed into a valid 100-card Commander deck."""


class ParsedDeck(BaseModel):
    """Structured Commander decklist or flexible print list."""

    commanders: list[str] = Field(default_factory=list)
    mainboard: list[str] = Field(default_factory=list)
    tokens: list[str] = Field(default_factory=list)
    explicit_commander: bool = True

    @property
    def total_cards(self) -> int:
        return len(self.commanders) + len(self.mainboard) + len(self.tokens)


TOKEN_LINE_RE = re.compile(r"^\s*(?:(\d+)\s*x?\s+)?(?:t|token)\s*:\s*(.+?)\s*$", flags=re.IGNORECASE)
TOKEN_COUNT_RE = re.compile(r"^\s*(\d+)\s*x?\s+(.+?)\s*$", flags=re.IGNORECASE)


def _clean_token_entry(raw: str) -> str:
    s = raw.strip()
    s = re.sub(r"^(?:t|token)\s*:\s*", "", s, flags=re.IGNORECASE).strip()
    if " #" in s:
        s = s.split(" #", 1)[0].strip()
    s = re.sub(r"\s*\[[^\]]+\]", "", s).strip()
    s = TAG_RE.sub("", s).strip()
    if len(s) >= 2 and s.startswith('"') and s.endswith('"'):
        s = s[1:-1].strip()
    return s


def _clean_card_name(raw: str) -> str:
    # Strip trailing tags/set info if any remain
    s = TAG_RE.sub("", raw).strip()
    s = SET_NUM_RE.sub("", s).strip()
    # Strip inline Moxfield/Archidekt #tags
    if " #" in s:
        s = s.split(" #", 1)[0].strip()
    # Normalize single-slash MDFC separator to ' // '
    if " // " not in s and "/" in s and not s.startswith("/"):
        parts = [p.strip() for p in s.split("/") if p.strip()]
        if len(parts) == 2 and all(len(p) >= 2 for p in parts):
            s = f"{parts[0]} // {parts[1]}"
    return s


def _classify_section_header(raw_header: str, *, allow_tokens: bool = False) -> str:
    """Map a normalized section/category header to 'commander', 'token', 'ignore', or 'main'."""
    header = raw_header.strip().lower().rstrip(":")
    if "commander" in header:
        return "commander"
    if allow_tokens and "token" in header:
        return "token"
    if any(tok in header for tok in ("sideboard", "maybe", "considering", "token")):
        return "ignore"
    return "main"


_BARE_MAIN_SECTION_HEADERS = {
    "deck",
    "mainboard",
    "main deck",
    "main",
    "creature",
    "creatures",
    "instant",
    "instants",
    "sorcery",
    "sorceries",
    "artifact",
    "artifacts",
    "enchantment",
    "enchantments",
    "land",
    "lands",
    "planeswalker",
    "planeswalkers",
    "battle",
    "battles",
    "mana base",
    "ramp",
    "recursion",
    "win con",
    "win cons",
    "wincons",
    "engine",
    "high power",
    "game changers",
}


def parse_decklist(
    text: str,
    *,
    strict_100: bool = True,
    allow_commanderless: bool = False,
    include_tokens: bool | None = None,
) -> ParsedDeck:
    """Parse a Commander decklist into `commanders` (1-2), `mainboard`, and optional non-strict `tokens`."""
    commanders: list[str] = []
    mainboard: list[str] = []
    tokens: list[str] = []
    eff_include_tokens = (
        (not strict_100 and allow_commanderless) if include_tokens is None else bool(include_tokens)
    )
    section = "main"
    has_counted_lines = bool(re.search(r"^\s*\d+\s*x?\s+\S", text, flags=re.MULTILINE))

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lower = line.lower().rstrip(":")
        if lower in ("commander", "commanders"):
            section = "commander"
            continue
        if lower in ("token", "tokens"):
            section = "token" if eff_include_tokens else "ignore"
            continue
        if lower in ("sideboard", "maybeboard", "considering"):
            section = "ignore"
            continue
        if lower in _BARE_MAIN_SECTION_HEADERS:
            section = "main"
            continue
        if line.startswith("//") or line.startswith("#"):
            section = _classify_section_header(line.lstrip("/# "), allow_tokens=eff_include_tokens)
            continue

        bracket_tags = [t.strip().lower() for t in re.findall(r"\[([^\]]+)\]", line)]
        if any(
            any(ign in tag for ign in ("maybeboard", "sideboard", "considering"))
            for tag in bracket_tags
        ):
            continue
        has_token_tag = any("token" in tag for tag in bracket_tags)

        has_cmdr_tag = bool(
            re.search(r"\*(?:CMDR|COMMANDER)\*|!commander", line, flags=re.IGNORECASE)
        ) or any("commander" in tag for tag in bracket_tags)
        cleaned_line = re.sub(r"!commander", "", line, flags=re.IGNORECASE).strip()

        tok_match = TOKEN_LINE_RE.match(cleaned_line)
        explicit_token_prefix = tok_match is not None
        if explicit_token_prefix:
            if strict_100:
                raise DeckParseError(
                    "Token entries ('t:...') require unchecking Strict 100-Card Commander mode "
                    "(or use Replace Card in a slot)."
                )
            if not eff_include_tokens:
                continue

        if section == "ignore" and not explicit_token_prefix:
            continue
        if has_token_tag and not eff_include_tokens:
            continue

        is_token_entry = eff_include_tokens and (
            section == "token" or has_token_tag or explicit_token_prefix
        )
        if is_token_entry:
            if tok_match is not None:
                count = int(tok_match.group(1)) if tok_match.group(1) else 1
                tok_query = _clean_token_entry(tok_match.group(2))
            else:
                cm = TOKEN_COUNT_RE.match(cleaned_line)
                if cm:
                    count = int(cm.group(1))
                    tok_query = _clean_token_entry(cm.group(2))
                elif has_counted_lines and not has_token_tag:
                    section = _classify_section_header(cleaned_line, allow_tokens=eff_include_tokens)
                    continue
                else:
                    count = 1
                    tok_query = _clean_token_entry(cleaned_line)
            if tok_query and count > 0:
                for _ in range(count):
                    tokens.append(tok_query)
            continue

        m = LINE_RE.match(cleaned_line)
        if m:
            count = int(m.group(1))
            name = _clean_card_name(m.group(2))
        elif has_counted_lines and not has_cmdr_tag:
            # Treat unprefixed non-counted lines (e.g. Archidekt category headings) as sections
            section = _classify_section_header(cleaned_line, allow_tokens=eff_include_tokens)
            continue
        else:
            # Allow bare card name without count -> count 1
            count = 1
            name = _clean_card_name(cleaned_line)

        if not name or count <= 0:
            continue

        if section == "commander" or has_cmdr_tag:
            for _ in range(count):
                commanders.append(name)
        else:
            for _ in range(count):
                mainboard.append(name)

    explicit_commander = True
    if not commanders and mainboard and not (allow_commanderless and not strict_100):
        # If no explicit Commander section was provided, provisionally promote first card
        # (ingest may re-infer the true legal Commander matching the deck's color identity).
        commanders.append(mainboard.pop(0))
        explicit_commander = False

    if allow_commanderless and not strict_100:
        if len(commanders) > 2:
            raise DeckParseError(
                f"Print list allows at most 2 explicit commanders (found {len(commanders)}: {commanders})."
            )
    elif len(commanders) not in (1, 2):
        raise DeckParseError(
            f"Commander deck must have 1 or 2 commanders (found {len(commanders)}: {commanders})."
        )

    total = len(commanders) + len(mainboard) + len(tokens)
    if total == 0:
        raise DeckParseError("Decklist is empty.")
    if strict_100 and total != 100:
        raise DeckParseError(
            f"Commander deck must contain exactly 100 cards total (found {total}: "
            f"{len(commanders)} commander(s) + {len(mainboard)} mainboard)."
        )

    return ParsedDeck(
        commanders=commanders,
        mainboard=mainboard,
        tokens=tokens,
        explicit_commander=explicit_commander,
    )
