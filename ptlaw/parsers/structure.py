"""Split an article's text into números, alíneas, subalíneas and numbered items.

DRE delivers one text block per article. The units inside it are recognised from
the marker that opens a line:

    ``1 - `` / ``1. `` / ``1 – ``     número
    ``a) ``                           alínea
    ``i) `` ``ii) ``                  subalínea (roman)
    ``1) ``                           numbered item of an alínea (the tax codes cite
                                      these as "n.º 1) da alínea b)")

Nothing here rewrites the text. Every unit is a ``[start, end)`` slice of the
original string, so offsets stay valid against the source.

The parser is deliberately conservative. When markers do not form the expected
sequence (1, 2, 3 ... or a, b, c ...) it still returns what it saw, but lists an
anomaly; callers must then not treat "unit not found" as evidence about the law.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Lines are separated by newlines or by literal <br/> tags, depending on the diploma.
_LINE_BREAK = re.compile(r"\r\n|\r|\n|<br\s*/?>", re.IGNORECASE)
# Tables arrive as embedded HTML; their cell text is not article structure.
_OPAQUE = re.compile(r"<table\b.*?</table>", re.IGNORECASE | re.DOTALL)

_NUMERO = re.compile(r"\s*(\d{1,3})\s*(?:\.|-|–|—)\s*(?=\S)")
_ITEM = re.compile(r"\s*(\d{1,3})\)\s*(?=\S)")
_LETTER = re.compile(r"\s*([a-z]{1,4})\)\s*(?=\S|$)")
# "2 - (Revogado.)"; "2 - [Revogado.]" (Código dos Valores Mobiliários, art. 109.º)
_REVOKED = re.compile(r"[(\[]?\s*revogad[oa]s?\s*\.?\s*[)\]]?\s*\.?\s*", re.IGNORECASE)

# The Portuguese alphabet as used for alíneas. k, w and y are skipped in most
# diplomas and used in some; both orders are accepted when checking sequences.
ALPHABET_CLASSIC = "abcdefghijlmnopqrstuvxz"
ALPHABET_FULL = "abcdefghijklmnopqrstuvwxyz"

_ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50}


def roman_value(text: str) -> int | None:
    """Value of a lower-case roman numeral up to 89, or None if it is not one."""
    if not text or any(ch not in _ROMAN for ch in text):
        return None
    total = 0
    for index, ch in enumerate(text):
        value = _ROMAN[ch]
        if index + 1 < len(text) and _ROMAN[text[index + 1]] > value:
            total -= value
        else:
            total += value
    return total if _to_roman(total) == text else None


def _to_roman(number: int) -> str:
    out = []
    for value, symbol in ((50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while number >= value:
            out.append(symbol)
            number -= value
    return "".join(out)


def letter_successors(letter: str) -> set[str]:
    """Letters that may follow ``letter`` in an alínea sequence (either alphabet)."""
    out = set()
    if len(letter) == 1:
        for alphabet in (ALPHABET_CLASSIC, ALPHABET_FULL):
            index = alphabet.find(letter)
            if index >= 0:
                out.add(alphabet[index + 1] if index + 1 < len(alphabet) else "aa")
    elif len(set(letter)) == 1:  # aa, bb, cc ... continue after z
        out |= {succ * len(letter) for succ in letter_successors(letter[0]) if len(succ) == 1}
    return out


@dataclass
class Unit:
    kind: str  # numero | alinea | subalinea | item
    designation: str  # "1", "a", "ii"
    start: int  # offset of the marker in the article text
    end: int = 0
    revoked: bool = False
    children: list["Unit"] = field(default_factory=list)


@dataclass
class ArticleStructure:
    units: list[Unit]  # top-level units: números, or alíneas when there are no números
    anomalies: list[str]

    @property
    def reliable(self) -> bool:
        return not self.anomalies

    def walk(self):
        stack = [(unit, ()) for unit in reversed(self.units)]
        while stack:
            unit, ancestors = stack.pop()
            yield unit, ancestors
            stack.extend((child, ancestors + (unit,)) for child in reversed(unit.children))


def _lines(text: str):
    """Yield (start, end) of each line, never splitting inside a table."""
    opaque = [(m.start(), m.end()) for m in _OPAQUE.finditer(text)]
    position = 0
    for match in _LINE_BREAK.finditer(text):
        if any(lo <= match.start() < hi for lo, hi in opaque):
            continue
        yield position, match.start()
        position = match.end()
    yield position, len(text)


def parse_article(text: str) -> ArticleStructure:
    units: list[Unit] = []
    anomalies: list[str] = []
    numero: Unit | None = None
    alinea: Unit | None = None
    sub: Unit | None = None  # last subalínea or item under `alinea`
    quote_depth = 0  # inside «...» the text quotes another provision's wording
    paren_numeros = False
    opened: list[Unit] = []

    def close_from(level: int, at: int) -> None:
        # level 0: número, 1: alínea, 2: subalínea/item
        for unit in opened:
            if unit.end == 0 and _LEVEL[unit.kind] >= level:
                unit.end = at

    for start, end in _lines(text):
        line = text[start:end]
        inside_quote = quote_depth > 0
        quote_depth = max(0, quote_depth + line.count("«") - line.count("»"))
        if inside_quote or not line.strip():
            continue

        match = _NUMERO.match(line)
        if match and not line.lstrip().startswith("«"):
            value = int(match.group(1))
            expected = int(numero.designation) + 1 if numero else 1
            if value == expected or (numero is None and not units):
                if value != expected:
                    anomalies.append(f"first número is {value}, expected 1")
                if numero is None and units:
                    anomalies.append("número after unnumbered alíneas")
                close_from(0, start)
                numero = Unit("numero", str(value), start, revoked=_is_revoked(line, match.end()))
                units.append(numero)
                opened.append(numero)
                alinea = sub = None
                continue
            if numero is not None and value in (1, 2) and alinea is not None:
                # A new 1, 2 ... inside an alínea is ordinary prose ("2 - ..." in a
                # quoted form), not a número of this article: leave it as text.
                continue
            anomalies.append(f"número {value} where {expected} was expected")
            close_from(0, start)
            numero = Unit("numero", str(value), start, revoked=_is_revoked(line, match.end()))
            units.append(numero)
            opened.append(numero)
            alinea = sub = None
            continue

        match = _ITEM.match(line)
        if match and (paren_numeros or (numero is None and alinea is None and not units)):
            # Some articles number their paragraphs "1) 2) 3)" (Código do IVA, artigo
            # 9.º, cited as "n.º 28) do artigo 9.º"). They are números in all but style.
            value = int(match.group(1))
            expected = int(numero.designation) + 1 if numero else 1
            if value == expected:
                paren_numeros = True
                close_from(0, start)
                numero = Unit("numero", str(value), start, revoked=_is_revoked(line, match.end()))
                units.append(numero)
                opened.append(numero)
                alinea = sub = None
                continue
        if match and alinea is not None:
            value = int(match.group(1))
            expected = int(sub.designation) + 1 if sub is not None and sub.kind == "item" else 1
            if value != expected:
                anomalies.append(f"item {value}) where {expected}) was expected")
            close_from(2, start)
            sub = Unit("item", str(value), start, revoked=_is_revoked(line, match.end()))
            alinea.children.append(sub)
            opened.append(sub)
            continue

        match = _LETTER.match(line)
        if match:
            token = match.group(1)
            as_roman = roman_value(token)
            follows_alinea = alinea is not None and token in letter_successors(alinea.designation)
            expected_roman = (roman_value(sub.designation) or 0) + 1 if sub is not None and sub.kind == "subalinea" else 1
            is_sub = (
                alinea is not None
                and as_roman is not None
                and as_roman == expected_roman
                # "i)" after "h)" and "v)" after "u)" are alíneas, not roman numerals.
                and not (follows_alinea and sub is None)
            )
            if is_sub:
                close_from(2, start)
                sub = Unit("subalinea", token, start, revoked=_is_revoked(line, match.end()))
                alinea.children.append(sub)
                opened.append(sub)
                continue
            if len(token) > 2 and as_roman is None:
                continue  # an ordinary word followed by ")", not a marker
            if alinea is None:
                if token != "a":
                    anomalies.append(f"first alínea is {token}), expected a)")
            elif not follows_alinea:
                anomalies.append(f"alínea {token}) after {alinea.designation})")
            close_from(1, start)
            alinea = Unit("alinea", token, start, revoked=_is_revoked(line, match.end()))
            (numero.children if numero is not None else units).append(alinea)
            opened.append(alinea)
            sub = None
            continue

    close_from(0, len(text))
    _trim_parents(units, len(text))
    return ArticleStructure(units, anomalies)


_LEVEL = {"numero": 0, "alinea": 1, "subalinea": 2, "item": 2}


def _is_revoked(line: str, body_start: int) -> bool:
    return bool(_REVOKED.fullmatch(line[body_start:].strip()))


def _trim_parents(units: list[Unit], text_end: int) -> None:
    """A unit ends where its next sibling starts; make sure every end is set."""
    for index, unit in enumerate(units):
        if unit.end == 0:
            unit.end = units[index + 1].start if index + 1 < len(units) else text_end
        _trim_parents(unit.children, unit.end)
