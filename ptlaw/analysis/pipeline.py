"""Extract every reference from the corpus and resolve it against the corpus.

The parser (``ptlaw.parsers.references``) says what the text says. This module
decides what it points at, and is explicit about how it decided:

* ``method`` names the rule that produced the target;
* ``confidence`` is ``high`` only when every level of the target was written out
  or is fixed by an unambiguous relative form ("número anterior");
* whenever context could change the reading (another instrument named earlier in
  the sentence, an elliptical "n.º 2" after another article was cited), the
  reference is ``ambiguous`` and is never counted as a defect.

A reference whose target instrument is not in the corpus is ``not_ingested`` or
``external_named``: unknown is not the same as broken.
"""

from __future__ import annotations

import hashlib
import itertools
import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass

from ptlaw import paths
from ptlaw.analysis import model as M
from ptlaw.corpus import BY_SLUG, CORPUS, NUMBERING_SINCE
from ptlaw.db import connect
from ptlaw.parsers.references import LEVELS, Citation, Token, build_citations, fold, known_names_pattern, name_at, tokenize

_SENTENCE_END = re.compile(r"(?<=[\wÀ-ÿ\)»º])[.;]\s+(?=[A-ZÀ-Ý«])")
_UNIT_KEY = {"numero": "n", "alinea": "al", "subalinea": "sub", "item": "item"}
_POSSESSIVE = re.compile(r"\b(?:su[ao]s?|seus?|respe[c]?tiv[oa]s?)\s+$", re.IGNORECASE)
# A sentence that amends or repeals speaks of the act it changes, named or not: "São
# revogados os artigos 13.º-A, 13.º-B ..." (Decreto-Lei n.º 329-A/95, art. 3.º, of the
# Código de Processo Civil), "A nova redacção da alínea h) do n.º 1 do artigo 88.º"
# (Lei n.º 109-B/2001, art. 32.º, of the Código do IRC).
_AMENDING = re.compile(
    r"\b(?:(?:[ée]|são|ficam?|consideram-se)\s+(?:revogad|alterad|aditad|eliminad|suprimid|renumerad|republicad)[oa]s?"
    r"|revogam?(?:-se)?\b|reda[cç]{1,2}ão|aditamento)",
    re.IGNORECASE,
)
_TABLE = re.compile(r"\b(?:tabelas?|anexos?|quadros?|listas?|mapas?|colunas?)\b", re.IGNORECASE)
_AMENDING_HEADING = re.compile(r"^\W*(?:revoga|altera|adita|republica)|\brevogat[óo]ri[ao]s?\b|\brevogad[ao]s?\b", re.IGNORECASE)
# The clause itself changes what it cites. Narrower than _AMENDING: "na sua redação atual"
# and "alterada e republicada pela Lei ..." sit in ordinary references too.
_OPERATIVE = re.compile(
    r"\b(?:(?:é|são|ficam?|consideram-se)\s+(?:revogad|alterad|aditad|eliminad|suprimid|renumerad|republicad)[oa]s?\b"
    r"|revogam?(?:-se)?\b|a\s+seguinte\s+reda[cç]{1,2}ão|as\s+seguintes\s+altera[cç][õo]es)",
    re.IGNORECASE,
)


def _act_number(numero: str | None) -> tuple[str, str]:
    """DRE's number field as (number, region): "82-E/2014" -> ("82-e", ""),
    "12/2014/M" -> ("12", "m"), "47344" -> ("47344", "")."""
    parts = (numero or "").strip().lower().split("/")
    region = parts[2] if len(parts) == 3 and parts[2] in ("a", "m") else ""
    return re.sub(r"[ .]", "", parts[0]), region


# "Aprova o Código de Procedimento e de Processo Tributário" (sumário of Decreto-Lei
# n.º 433/99, which DRE lists as "Código de Procedimento e Processo Tributário - CPPT");
# "É aprovado o Regime Geral das Infracções Tributárias anexo à presente lei" (Lei
# n.º 15/2001, art. 1.º). "É aprovada a alteração ao Código ..." names nothing.
# "... ao Decreto-Lei n.º 433/99, de 26 de outubro, que aprova o Código ..." speaks of another act.
_APPROVES = re.compile(r"(?<!que\s)\b(?:aprova|(?:é|são)\s+aprovad[oa]s?)\s*,?\s+(?:em\s+anexo[^,;.]{0,80},\s+)?[oa]s?\s+(?:nov[oa]s?\s+)?", re.IGNORECASE)
# Where a name may stop. "Aprova o Regulamento de Aplicação do Regime de Ajudas ..." goes
# on in words that a citation of it would not be read with: not learned.
_NAME_ENDS = re.compile(r"\s*(?:[,.;:(]|$|e\s|que\s|anex|em\s+anexo|publicad|abreviad|aprovad|-\s)")
# "aprova o Código do Imposto Municipal sobre Imóveis e o Código do Imposto Municipal sobre
# as Transmissões Onerosas de Imóveis" (sumário of Decreto-Lei n.º 287/2003)
_AND_ANOTHER = re.compile(r"\s*(?:,|e)\s+[oa]s?\s+(?:nov[oa]s?\s+)?")


def _approved_names(text: str) -> list[str]:
    """The names under which ``text`` says an instrument is approved."""
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text or ""))
    names = []
    for match in _APPROVES.finditer(text):
        position = match.end()
        while True:
            name = name_at(text, position)
            if name is None or not _NAME_ENDS.match(text, position + len(name)):
                break
            # "É aprovado o Estatuto, anexo ao presente diploma" names any statute.
            if len(name.split()) >= (2 if name.startswith("Código") else 3):
                names.append(name)
            more = _AND_ANOTHER.match(text, position + len(name))
            if more is None:
                break
            position = more.end()
    return names


def _name_key(name: str) -> str:
    """How instrument names are compared: folded, and blind to the letters that the 1990
    spelling agreement dropped. Lei n.º 15/2001 approved the "Regime Geral das Infracções
    Tributárias"; today's texts cite the "Regime Geral das Infrações Tributárias"."""
    return re.sub(r"[cp](?=[ct])", "", fold(name))


def _designation_names(name: str) -> list[str]:
    """How an instrument may be cited by name, from DRE's designation:
    "Código de Procedimento e Processo Tributário - CPPT" also goes by the part before the dash."""
    name = re.sub(r"\s+", " ", name or "").strip()
    head = re.sub(r"\s+-\s+[A-ZÀ-Ý]{2,10}$", "", name)
    return [name] if head == name else [name, head]


@dataclass
class Unit:
    id: str
    kind: str
    designation: str
    start: int
    end: int
    parent: "Unit | None"
    children: list["Unit"]


class Corpus:
    """Read-only view of the normalized provisions, indexed for resolution."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.instruments = {row["id"]: dict(row) for row in conn.execute("SELECT * FROM instrument")}
        self.by_slug = {inst["slug"]: inst for inst in self.instruments.values()}
        self.prov: dict[str, sqlite3.Row] = {}
        self.articles: dict[tuple[str, int], list[str]] = defaultdict(list)  # (instrument, body) -> ids in order
        self.children: dict[str, list[str]] = defaultdict(list)
        # Articles in which a número or alínea designation occurs twice: they carry the
        # wording of other provisions, and their own numbering cannot be told from it.
        self.repeating: set[str] = set()
        for row in conn.execute("SELECT * FROM provision ORDER BY instrument_id, ord"):
            self.prov[row["id"]] = row
            if "~" in row["id"] and row["article_id"]:
                self.repeating.add(row["article_id"])
            if row["kind"] == "artigo" and "#b" in row["id"]:
                self.articles[(row["instrument_id"], row["body"])].append(row["id"])
            elif row["provenance"] == "derived:text":
                self.children[row["parent_id"]].append(row["id"])
        # Instruments with at least one article in force.
        self.alive = {self.prov[ids[0]]["instrument_id"] for ids in self.articles.values() if any(self.prov[i]["status"] == "in_force" for i in ids)}
        self.article_pos = {
            art: (key, index) for key, ids in self.articles.items() for index, art in enumerate(ids)
        }
        # Names by which the corpus instruments are cited, e.g. "Código Civil" -> cc.
        self.names: dict[str, str] = {}
        for entry in CORPUS:
            if entry.slug in self.by_slug:
                for name in entry.code_names:
                    self.names[name] = entry.slug
        self.names_folded = {_name_key(name): slug for name, slug in self.names.items()}
        self.known_pattern = known_names_pattern(self.names)
        # For the corpus entries, which body a name or a number means was checked by
        # reading (ptlaw/corpus.py). For every other instrument nobody did: there the
        # body is the one that has the cited article, and two candidates are a doubt.
        self.checked = {inst["id"] for inst in self.instruments.values() if inst["slug"] in BY_SLUG}
        self.bodies: dict[str, list[int]] = defaultdict(list)
        for inst_id, body in sorted(self.articles):
            self.bodies[inst_id].append(body)
        # The other instruments are known by DRE's designation, matched whole, and by the
        # name under which their own summary or first articles approve them.
        self.designations: dict[str, list[str]] = defaultdict(list)
        self.approved: set[tuple[str, str]] = set()  # (name, instrument): the name of what it approves
        for inst in self.instruments.values():
            if inst["id"] not in self.checked:
                approved = _approved_names(inst["sumario"])
                for designation in ("1", "2", "unico"):
                    first = self.prov.get(f"{inst['id']}#b0/art-{designation}")
                    approved += _approved_names(first["text"]) if first is not None else []
                self.approved.update((_name_key(name), inst["id"]) for name in approved)
                for key in {_name_key(name) for name in _designation_names(inst["name"]) + approved}:
                    self.designations[key].append(inst["id"])
        self.by_number: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for inst in self.instruments.values():
            if inst["acronimo"] and inst["numero"]:
                self.by_number[(inst["acronimo"], _act_number(inst["numero"])[0])].append(inst)
        self.catalog: dict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
        for row in conn.execute("SELECT * FROM catalog WHERE error IS NULL AND numero IS NOT NULL"):
            self.catalog[(row["acronimo"], _act_number(row["numero"])[0])].append(row)

    def numbering_since(self, inst: dict) -> str:
        """Citing texts older than this may use a numbering the instrument no longer has."""
        return NUMBERING_SINCE.get(inst["slug"]) or inst["publication_date"] or "0000-00-00"

    def units_of(self, article_id: str) -> list[Unit]:
        """The article's derived units as a tree, in document order."""
        top: list[Unit] = []

        def build(parent_id: str, parent: Unit | None) -> list[Unit]:
            out = []
            for child_id in self.children.get(parent_id, ()):
                row = self.prov[child_id]
                unit = Unit(child_id, row["kind"], row["designation"], row["text_start"], row["text_end"], parent, [])
                unit.children = build(child_id, unit)
                out.append(unit)
            return out

        top = build(article_id, None)
        return top


def _sentences(text: str, start: int, end: int) -> list[tuple[int, int]]:
    bounds, position = [], start
    for match in _SENTENCE_END.finditer(text, start, end):
        bounds.append((position, match.end()))
        position = match.end()
    bounds.append((position, end))
    return bounds


class ArticleContext:
    """Everything the resolver needs to know about where a citation sits."""

    def __init__(self, corpus: Corpus, article: sqlite3.Row) -> None:
        self.corpus = corpus
        self.article = article
        self.text = article["text"] or ""
        self.inst = corpus.instruments[article["instrument_id"]]
        self.units = corpus.units_of(article["id"])
        self.tokens = tokenize(self.text, corpus.known_pattern)
        self.citations = build_citations(self.text, self.tokens)
        self.inst_tokens = [t for t in self.tokens if t.kind == "inst"]

    def unit_at(self, offset: int) -> Unit | None:
        """Smallest unit whose text contains ``offset``."""
        found, level = None, self.units
        while True:
            for unit in level:
                if unit.start <= offset < unit.end:
                    found, level = unit, unit.children
                    break
            else:
                return found

    def own_segment(self, unit: Unit | None) -> tuple[int, int]:
        """The unit's own words: from its start to its first child (or its end)."""
        if unit is None:
            return 0, (self.units[0].start if self.units else len(self.text))
        return unit.start, (unit.children[0].start if unit.children else unit.end)

    def sentence_of(self, offset: int, unit: Unit | None) -> tuple[int, int]:
        start, end = self.own_segment(unit)
        if not (start <= offset < end):
            return start, end
        for lo, hi in _sentences(self.text, start, end):
            if lo <= offset < hi:
                return lo, hi
        return start, end

    def context_spans(self, offset: int, unit: Unit | None) -> list[tuple[int, int]]:
        """Text that can govern a citation at ``offset``: the sentence up to it, plus
        the opening words of every enclosing unit ("... do Código Penal:" before a list)."""
        lo, _ = self.sentence_of(offset, unit)
        spans = [(lo, offset)]
        ancestor = unit.parent if unit is not None else None
        while True:
            start, end = self.own_segment(ancestor)
            spans.append((start, min(end, offset)))
            if ancestor is None:
                break
            ancestor = ancestor.parent
        return spans

    def foreign_instrument_before(self, offset: int, unit: Unit | None) -> Token | None:
        """An instrument other than this one, named where it could govern the citation."""
        spans = self.context_spans(offset, unit)
        for token in reversed(self.inst_tokens):
            if token.inst["class"] in ("self",) or token.start >= offset:
                continue
            if any(lo <= token.start < hi for lo, hi in spans):
                if self.names_this_instrument(token):
                    continue
                return token
        return None

    def names_this_instrument(self, token: Token) -> bool:
        info = token.inst
        if info["class"] == "known":
            return self.corpus.names[info["text"]] == self.inst["slug"]
        if info["class"] == "named":
            return self.inst["id"] in self.corpus.designations.get(_name_key(info["text"]), ())
        if info["class"] == "act":
            return self.inst in _acts_numbered(self.corpus, info)
        return False

    def foreign_instrument_in_article(self, offset: int) -> Token | None:
        """Another instrument named anywhere earlier in the article."""
        for token in reversed(self.inst_tokens):
            if token.end <= offset and token.inst["class"] in ("known", "act", "named", "eu") and not self.names_this_instrument(token):
                return token
        return None

    def previous_instrument(self, offset: int) -> Token | None:
        """Nearest instrument named earlier in the article: the antecedent of "mesmo Código"."""
        for token in reversed(self.inst_tokens):
            if token.end <= offset and token.inst["class"] in ("known", "act", "named", "eu"):
                return token
        return None

    @staticmethod
    def _names_other_article(citation: Citation) -> bool:
        art = citation.artigo
        return art is not None and not (art.kind == "rel" and art.which == "presente")

    def article_cited_before(self, citation: Citation, unit: Unit | None, *, wide: bool = False) -> Citation | None:
        """An earlier citation in the same sentence that names another article.

        ``wide`` also looks at the opening words of the enclosing units
        ("... previstos no artigo anterior: a) ... no caso do n.º 1;")."""
        spans = self.context_spans(citation.start, unit)
        if not wide:
            spans = spans[:1]
        for other in reversed(self.citations):
            if other.end <= citation.start and self._names_other_article(other):
                if any(lo <= other.start < hi for lo, hi in spans):
                    return other
        return None

    def other_article_nearby(self, citation: Citation, unit: Unit | None) -> Citation | None:
        """Any other citation of another article in the same top-level unit.

        Used only to doubt a *missing* target: an elliptical or shared reading is
        then possible, and a possible reading is enough not to call it a defect."""
        top = unit
        while top is not None and top.parent is not None:
            top = top.parent
        lo, hi = (top.start, top.end) if top is not None else (0, len(self.text))
        intro = self.own_segment(None)
        for other in self.citations:
            if other is citation or not self._names_other_article(other):
                continue
            if lo <= other.start < hi or (top is not None and intro[0] <= other.start < intro[1]):
                return other
        return None

    def cited_in_enclosing_intro(self, citation: Citation, unit: Unit | None) -> Citation | None:
        """A citation in the opening words of an enclosing unit: "As situações
        previstas na alínea b) do número anterior ...: a) ... na subalínea iii);"."""
        spans = self.context_spans(citation.start, unit)[1:]
        for other in self.citations:
            if other is not citation and other.end <= citation.start and any(lo <= other.start < hi for lo, hi in spans):
                return other
        return None

    def instrument_later_in_sentence(self, citation: Citation, unit: Unit | None) -> Token | None:
        _, hi = self.sentence_of(citation.start, unit)
        for token in self.inst_tokens:
            if citation.end <= token.start < hi and token.inst["class"] != "self":
                return token
        return None

    def coordinated_instrument(self, index: int) -> str | None:
        """Instrument (or unnamed owner) of a later chain in the same enumeration:
        "do artigo 3.º, da alínea b) do artigo 4.º e do artigo 5.º do Código Penal"."""
        while self.citations[index].coordinated_with_next and index + 1 < len(self.citations):
            index += 1
            following = self.citations[index]
            if following.inst is not None:
                return None if following.inst.inst["class"] == "self" else following.inst.inst["text"]
            if following.tail:
                return following.tail
        return None


@dataclass
class Target:
    """What one reference points at, as far as the resolver got."""

    status: str
    method: str
    confidence: str = "high"
    ref_type: str = "internal"
    instrument: str | None = None
    instrument_text: str | None = None
    body: int | None = None
    article: str | None = None
    numero: str | None = None
    alinea: str | None = None
    sub: str | None = None
    sub_kind: str | None = None
    target_id: str | None = None
    note: str = ""
    from_decree: bool = False  # an approving decree citing the code it approves


class _Stop(Exception):
    """Resolution ended early with a definite status."""

    def __init__(self, status: str, note: str, **fields) -> None:
        self.status, self.note, self.fields = status, note, fields


def resolve_citation(ctx: ArticleContext, index: int) -> list[tuple[Target, bool]]:
    """All references made by citation ``index`` of the article: (target, is_range_end)."""
    citation = ctx.citations[index]
    unit = ctx.unit_at(citation.start)
    out: list[tuple[Target, bool]] = []
    for combo in _combinations(citation):
        target = Target(M.RESOLVED, "explicit")
        try:
            _resolve(ctx, index, citation, unit, combo, target)
        except _Stop as stop:
            target.status, target.note = stop.status, stop.note
            for key, value in stop.fields.items():
                setattr(target, key, value)
        if target.instrument not in (None, ctx.inst["id"]) and target.instrument not in ctx.corpus.checked and target.status in (M.TARGET_MISSING, M.RESOLVED_REVOKED, M.RESOLVED_SUSPENDED):
            # Nobody compared this instrument's numbering with its republications: an
            # older text may cite it in a numbering it no longer has.
            if target.confidence == "high":
                target.confidence = "medium"
            target.note = f"{target.note}; the numbering history of the target instrument was not checked".lstrip("; ")
        if target.from_decree and target.status in (M.RESOLVED_REVOKED, M.RESOLVED_SUSPENDED):
            # "São revogados os artigos ... do Código": the approving or amending law
            # speaks of the code as it stood, or as that very law changed it.
            target.note = f"an approving decree citing its own code as of {ctx.article['version_date']}; the provision is now {target.status.split('_')[1]}"
            target.status = M.HISTORICAL
        if target.status in (M.TARGET_MISSING, M.RESOLVED_REVOKED, M.RESOLVED_SUSPENDED) and _amending_clause(ctx, citation, unit):
            # "São revogados o n.º 5 do artigo 4.º, os artigos 14.º a 18.º-A, 32.º, 33.º e 33.º-A
            # do Decreto Legislativo Regional n.º 5/2003/A" (Decreto Legislativo Regional
            # n.º 37/2008/A, art. 82.º); "Os artigos 162.º, 163.º ... e 173.º do Decreto-Lei
            # n.º 314/78, de 27 de Outubro, passam a ter a seguinte redacção" (Decreto-Lei
            # n.º 185/93, art. 2.º). The clause did its work on the text as it then stood.
            target.note = f"a clause that amends or repeals what it cites; was: {target.status} ({target.note})".replace(" ()", "")
            target.status = M.HISTORICAL
        if ctx.article["status"] == "revoked" and target.status in (M.TARGET_MISSING, M.RESOLVED_REVOKED, M.RESOLVED_SUSPENDED):
            # DRE keeps the last wording of a repealed article. What it cites was
            # right, or wrong, when it was in force; it is not a defect of today's law.
            target.note = f"citing article is itself repealed; was: {target.status} ({target.note})".replace(" ()", "")
            target.status = M.HISTORICAL
        out.append((target, any(item is not None and item.range_role == "end" for item in combo.values())))
    return out


def _amending_clause(ctx: ArticleContext, citation: Citation, unit: Unit | None) -> bool:
    """Whether the citation stands in a clause that amends, adds to or repeals what it cites."""
    if _AMENDING_HEADING.search(ctx.article["epigrafe"] or ""):
        return True  # "Norma revogatória", "Alteração ao Decreto-Lei n.º 12/2004, de 9 de Janeiro"
    spans = [ctx.sentence_of(citation.start, unit), *ctx.context_spans(citation.start, unit)]
    return any(_OPERATIVE.search(ctx.text, lo, hi) for lo, hi in spans)


def _combinations(citation: Citation):
    """One selector per level for every reference the chain makes."""
    levels = {}
    for level in ("artigo", "numero", "alinea", "sub"):
        token = getattr(citation, level)
        if token is not None and token.kind != "rel":
            # "e seguintes" has no determinate end: only its first article is a reference.
            levels[level] = token.items[:1] if token.open_ended else token.items
        else:
            levels[level] = [None]
    for combo in itertools.product(*levels.values()):
        yield dict(zip(levels, combo))


def _resolve(ctx: ArticleContext, index: int, citation: Citation, unit: Unit | None, combo: dict, target: Target) -> None:
    corpus, source_inst, article = ctx.corpus, ctx.inst, ctx.article
    rel = {level: getattr(citation, level) for level in ("artigo", "numero", "alinea") if getattr(citation, level) is not None and getattr(citation, level).kind == "rel"}
    inherited: Citation | None = None

    # ---- which instrument -------------------------------------------------------
    inst_token = citation.inst
    target_inst, body = source_inst, article["body"]
    if inst_token is None and citation.artigo is None and citation.shares_head_with_next:
        # "no n.º 1 e no n.º 3 do artigo 10.º": the head of the next chain is shared.
        inherited = ctx.citations[index + 1]
        inst_token = inherited.inst
        target.method, target.confidence = "shared_head", "medium"

    approved_name = False
    if inst_token is not None:
        info = inst_token.inst
        target.instrument_text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", info["text"]))
        if info["class"] == "anaphor":
            antecedent = ctx.previous_instrument(inst_token.start)
            if antecedent is None:
                if info["kind"] == "codigo" and article["body"] != source_inst["principal_body"]:
                    # In the approving decree, "o Código" is the code it approves.
                    info = {"class": "self", "kind": "codigo", "text": info["text"]}
                else:
                    raise _Stop(M.AMBIGUOUS, f"'{info['text']}' has no antecedent in the article", ref_type="unknown")
            else:
                info = antecedent.inst
                target.method, target.confidence = "anaphora", "medium"
                target.note = f"'{target.instrument_text}' read as '{info['text']}'"
        if info["class"] == "eu":
            raise _Stop(M.EU, f"{info['type']} {info['number']}", ref_type="eu")
        if info["class"] == "named":
            slug = corpus.names_folded.get(_name_key(info["text"]))
            if slug is not None:
                info = {"class": "known", "text": next(n for n, s in corpus.names.items() if s == slug)}
            else:
                same_name = corpus.designations.get(_name_key(info["text"]), [])
                if len(same_name) > 1:
                    # "Código do Procedimento Administrativo" names the code of 1991 and the
                    # one of 2015 that repealed it. The name means the one still in force; a
                    # text older than that one is caught below as historical.
                    alive = [inst_id for inst_id in same_name if inst_id in corpus.alive]
                    if len(alive) != 1:
                        raise _Stop(M.AMBIGUOUS, f"{len(same_name)} instruments carry this name", ref_type="external")
                    same_name = alive
                if not same_name:
                    raise _Stop(M.EXTERNAL_NAMED, "named instrument not in the corpus", ref_type="external")
                approved_name = (_name_key(info["text"]), same_name[0]) in corpus.approved
                info = {"class": "designated", "id": same_name[0]}
        if info["class"] == "designated":
            target_inst = corpus.instruments[info["id"]]
            body = target_inst["principal_body"]
            target.method = target.method if target.method != "explicit" else "named_instrument"
        elif info["class"] == "known":
            target_inst = corpus.by_slug[corpus.names[info["text"]]]
            body = target_inst["principal_body"]
            target.method = target.method if target.method != "explicit" else "named_instrument"
        elif info["class"] == "act":
            target_inst, body = _instrument_by_number(corpus, info), 0
            target.method = target.method if target.method != "explicit" else "numbered_act"
        elif info["class"] == "self":
            target_inst = source_inst
            # "presente Código" said in the approving decree means the code it approves.
            body = source_inst["principal_body"] if info["kind"] == "codigo" else article["body"]
            target.method = target.method if target.method != "explicit" else "self_reference"
    elif rel and any(token.which in ("presente", "anterior", "seguinte") for token in rel.values()):
        target.method = "relative"
    elif citation.artigo is not None or (inherited is not None and inherited.artigo is not None and inherited.artigo.kind != "rel"):
        owner = citation if citation.artigo is not None else inherited
        if owner.tail:
            raise _Stop(M.EXTERNAL_NAMED, f"the article belongs to '{owner.tail}', which is not a recognised instrument", ref_type="external", confidence="medium")
        shared = ctx.coordinated_instrument(index if citation.artigo is not None else index + 1)
        if shared is not None:
            raise _Stop(M.AMBIGUOUS, f"enumeration ends in '{shared}', which may govern this citation too", ref_type="unknown")
        if article["body"] != source_inst["principal_body"]:
            # Articles of an approving or amending decree cite "artigo 5.º" meaning the
            # code they approve, often in the numbering it had before.
            raise _Stop(M.AMBIGUOUS, "bare article number in an approving decree: its own article or one of the annexed code", ref_type="unknown")
        foreign = ctx.foreign_instrument_before(citation.start, unit)
        if foreign is not None:
            raise _Stop(M.AMBIGUOUS, f"another instrument is named earlier in the sentence ('{foreign.inst['text']}')", ref_type="unknown")
        if target.method == "explicit":
            target.method = "implicit_same_instrument"

    target.instrument, target.body = target_inst["id"], body
    same_instrument = target_inst["id"] == source_inst["id"]
    target.ref_type = "internal" if same_instrument else "external"
    # The approving decree names its own code: it may mean the numbering the code
    # had before this decree renumbered it ("artigo 34.º-A do Código do IVA, aprovado pelo ...").
    from_decree = same_instrument and body != article["body"]
    if from_decree:
        target.confidence = "low"
        target.from_decree = True

    # ---- which article ----------------------------------------------------------
    art_token = citation.artigo if citation.artigo is not None else (inherited.artigo if inherited else None)
    art_item = combo["artigo"]
    if art_token is None:
        # "número anterior" is anchored here; a plain "n.º 2" after another article
        # was cited may be short for "n.º 2 of that article".
        anchored = getattr(citation, citation.highest()).kind == "rel"
        if not anchored and _POSSESSIVE.search(ctx.text, max(0, citation.start - 40), citation.start):
            # "Não obstante o disposto no n.º 1 ... da obrigação referida na sua alínea b)":
            # the alínea belongs to whatever "sua" stands for.
            raise _Stop(M.AMBIGUOUS, "possessive form ('sua alínea'): refers to a provision named earlier", ref_type="relative")
        if not anchored:
            if ctx.article_cited_before(citation, unit) is not None:
                raise _Stop(M.AMBIGUOUS, "no article named; another article is cited earlier in the sentence", ref_type="relative")
            if ctx.article_cited_before(citation, unit, wide=True) is not None:
                target.confidence = "medium"
                target.note = "an article is cited in the opening words of the enclosing provision; read as this article"
        article_id = article["id"]
        target.ref_type = "relative"
        if target.method == "explicit":
            target.method = "same_article"
    elif art_token.kind == "rel":
        article_id = _relative_article(ctx, art_token, citation)
        target.ref_type = "relative"
    else:
        if art_item is None:  # inherited head: take its (single) article
            if len(art_token.items) != 1:
                raise _Stop(M.AMBIGUOUS, "shared head names several articles", ref_type="unknown")
            art_item = art_token.items[0]
        target.article = art_item.value
        if not same_instrument and target_inst["id"] not in corpus.checked:
            bodies = corpus.bodies[target_inst["id"]]
            if approved_name and len(bodies) > 1:
                # "É aprovado o Código de Procedimento e de Processo Tributário, que faz parte
                # integrante do presente decreto-lei": the name is that of what is annexed,
                # not of the decree's own articles.
                bodies = [b for b in bodies if b != 0]
            holders = [b for b in bodies if f"{target_inst['id']}#b{b}/art-{art_item.value}" in corpus.prov]
            if len(holders) > 1:
                # The decree and what it approves both have this article, and nobody
                # checked which of them a name or a number means for this instrument.
                raise _Stop(M.AMBIGUOUS, f"artigo {art_item.value} exists in {len(holders)} numbering bodies of {target_inst['name']}", article=target.article)
            if holders:
                body = target.body = holders[0]
        article_id = f"{target_inst['id']}#b{body}/art-{art_item.value}"

    # ---- is the comparison meaningful in time? ----------------------------------
    if not same_instrument:
        since = corpus.numbering_since(target_inst)
        written = article["version_date"] or source_inst["publication_date"] or ""
        if written < since:
            raise _Stop(
                M.HISTORICAL,
                f"citing text dates from {written}; the target's current numbering dates from {since}",
                article=target.article,
            )

    row = corpus.prov.get(article_id)
    if row is None:
        if target.article and any(f"{target_inst['id']}#b{b}/art-{target.article}" in corpus.prov for b in corpus.bodies[target_inst["id"]] if b != body):
            raise _Stop(M.AMBIGUOUS, f"no artigo {target.article} in this numbering body of {target_inst['name']}, but another body of the instrument has one", article=target.article)
        doubt = _doubt(ctx, index, citation, unit, art_token, from_decree)
        if doubt:
            raise _Stop(M.AMBIGUOUS, f"no artigo {target.article} in {target_inst['name']}, but {doubt}", article=target.article)
        raise _Stop(M.TARGET_MISSING, f"no artigo {target.article} in body {body} of {target_inst['name']}", article=target.article)
    target.article = row["designation"]
    target.target_id = article_id

    # ---- números, alíneas, items ------------------------------------------------
    current = article_id
    num_token, num_item = citation.numero, combo["numero"]
    al_token, al_item = citation.alinea, combo["alinea"]
    sub_item = combo["sub"]
    own_article = article_id == article["id"]
    if inherited is not None:
        # "na alínea d) e na alínea e) do n.º 1 do artigo 5.º": levels above the
        # ones written here come from the chain that completes the enumeration.
        lowest_written = min(LEVELS[level] for level in ("numero", "alinea", "sub") if getattr(citation, level) is not None)
        for level in ("numero", "alinea"):
            token = getattr(inherited, level)
            if token is None or getattr(citation, level) is not None or LEVELS[level] <= lowest_written:
                continue
            if token.kind == "rel" or len(token.items) != 1:
                raise _Stop(M.AMBIGUOUS, f"shared head has no single {level}", target_id=article_id)
            if level == "numero":
                num_token, num_item = token, token.items[0]
            else:
                al_token, al_item = token, token.items[0]

    def enclosing(kind: str) -> Unit | None:
        walker = unit
        while walker is not None and walker.kind != kind:
            walker = walker.parent
        return walker

    def child(parent_id: str, kind: str, designation: str) -> str:
        return f"{parent_id}/{_UNIT_KEY[kind]}-{designation}"

    def missing(level: str, what: str) -> None:
        if corpus.prov[current]["status"] == "revoked":
            label = corpus.prov[current]["label"] or f"artigo {row['designation']}"
            raise _Stop(M.RESOLVED_REVOKED, f"{what} not found: {label} is repealed", target_id=current)
        if not row["structure_ok"]:
            raise _Stop(M.UNVERIFIABLE, f"{what} not found, but artigo {row['designation']} could not be split reliably", target_id=article_id)
        doubt = _doubt(ctx, index, citation, unit, art_token, from_decree)
        if doubt:
            raise _Stop(M.AMBIGUOUS, f"{what} not found in artigo {row['designation']}, but {doubt}", target_id=article_id)
        also = ""
        if inherited is not None and target.method == "shared_head" and citation.numero is not None and citation.numero.kind != "rel":
            # "nos termos da alínea e) do n.º 2 e do n.º 3 do artigo 1097.º": the only
            # other reading is n.º 2 of the citing article. Missing there as well
            # means the target is missing however the sentence is read.
            own = child(article["id"], "numero", target.numero)
            if level == "alinea":
                own = child(own, "alinea", target.alinea)
            if own not in corpus.prov and article["status"] != "revoked" and article["structure_ok"]:
                target.confidence = "high"
                also = f"; nor in artigo {article['designation']}, the only other reading"
        raise _Stop(M.TARGET_MISSING, f"{what} not found in artigo {row['designation']}{also}", target_id=article_id)

    if num_token is not None:
        if num_token.kind == "rel":
            current = _relative_unit(ctx, corpus, num_token, enclosing("numero"), "numero", own_article)
            target.numero = corpus.prov[current]["designation"]
        else:
            target.numero = num_item.value
            direct = child(article_id, "numero", num_item.value)
            if direct not in corpus.prov:
                missing("numero", f"n.º {num_item.value}")
            current = direct
    elif al_token is not None or sub_item is not None:
        if own_article and art_token is None:
            here = enclosing("numero")
            if here is not None:
                current, target.numero = here.id, here.designation

    if al_token is not None:
        if al_token.kind == "rel":
            current = _relative_unit(ctx, corpus, al_token, enclosing("alinea"), "alinea", own_article)
            target.alinea = corpus.prov[current]["designation"]
        else:
            target.alinea = al_item.value
            direct = child(current, "alinea", al_item.value)
            if direct in corpus.prov:
                current = direct
            elif num_token is not None:
                missing("alinea", f"alínea {al_item.value}) of n.º {target.numero}")
            else:
                # No número was given. Accept the alínea if exactly one número of the
                # article has it; with several candidates the text is ambiguous.
                holders = [c for c in corpus.children.get(article_id, ()) if child(c, "alinea", al_item.value) in corpus.prov]
                if len(holders) == 1:
                    current = child(holders[0], "alinea", al_item.value)
                    target.numero = corpus.prov[holders[0]]["designation"]
                    target.method, target.confidence = "unique_alinea_in_article", "medium"
                elif holders:
                    raise _Stop(M.AMBIGUOUS, f"alínea {al_item.value}) exists in several números of artigo {row['designation']}", target_id=article_id)
                else:
                    target.confidence = "medium"
                    missing("alinea", f"alínea {al_item.value})")
    elif sub_item is not None and own_article and art_token is None:
        here = enclosing("alinea")
        if here is None:
            raise _Stop(M.AMBIGUOUS, "subalínea cited without its alínea", target_id=article_id)
        current, target.alinea = here.id, here.designation

    if sub_item is not None:
        kind = "item" if sub_item.value.isdigit() else "subalinea"
        target.sub, target.sub_kind = sub_item.value, kind
        direct = child(current, kind, sub_item.value)
        if direct not in corpus.prov:
            missing("sub", f"{'item' if kind == 'item' else 'subalínea'} {sub_item.value})")
        current = direct

    target.target_id = current
    final = corpus.prov[current]
    if final["status"] == "revoked":
        target.status = M.RESOLVED_REVOKED
    elif final["status"] == "suspended" and article["status"] != "suspended":
        # A suspended article citing itself, or another suspended one, is consistent.
        target.status = M.RESOLVED_SUSPENDED


def _doubt(ctx: ArticleContext, index: int, citation: Citation, unit: Unit | None, art_token: Token | None, from_decree: bool) -> str:
    """Why a target that was not found may still not be a defect ("" if no reason).

    A missing target is only reported when the text leaves no other reading."""
    if from_decree:
        return "an approving decree may cite the code in the numbering it had before"
    if ctx.article["id"] in ctx.corpus.repeating:
        # "1 - ... 2 - ... 3 - Se a decisão for favorável, as conclusões do relatório referido
        # no n.º 2 do artigo anterior" (Lei n.º 19/80, art. 1.º, giving the new wording of others)
        return "the article repeats its own numbering: it carries the wording of other provisions"
    # "número anterior", "alínea b) do n.º 12 do artigo anterior": anchored where it stands.
    anchored = getattr(citation, citation.highest()).kind == "rel"
    if citation.inst is None and not anchored:
        lo, hi = ctx.sentence_of(citation.start, unit)
        if _AMENDING.search(ctx.text, lo, hi) or _AMENDING_HEADING.search(ctx.article["epigrafe"] or ""):
            return "the sentence amends or repeals: the provision may belong to the act being changed"
        foreign = ctx.foreign_instrument_in_article(citation.start)
        if foreign is not None:
            return f"'{re.sub(r'<[^>]+>', '', foreign.inst['text'])}', named earlier in the article, may govern it"
    if art_token is None:
        if anchored:
            return ""  # "número anterior": anchored in this article, no other reading
        lo, hi = ctx.sentence_of(citation.start, unit)
        if _TABLE.search(ctx.text, lo, hi):
            # "Às substâncias identificadas com os n.os 5), 15) a 17), 21) ... da mesma tabela"
            # (Decreto-Lei n.º 103/2010, art. 6.º): rows of a table, not números of the article.
            return "the sentence speaks of a table or an annex, whose items are numbered too"
        later = ctx.instrument_later_in_sentence(citation, unit)
        if later is not None:
            # "Os números 2, 3 e 14 e o Anexo I da Portaria n.º 1087-A/2007" (Portaria n.º 174/2014, art. 38.º)
            return f"an instrument named later in the sentence ('{re.sub(r'<[^>]+>', '', later.inst['text'])}') may govern it"
        other = ctx.other_article_nearby(citation, unit) or ctx.cited_in_enclosing_intro(citation, unit)
        if other is not None:
            quote = ctx.text[other.start : other.end]
            return f"it may be elliptical for a provision of '{quote}', cited in the same passage"
        return ""
    if art_token.kind == "artigo" and len(art_token.items) > 1 and citation.lowest() != "artigo":
        return "the número/alínea may not apply to every article of the list"
    if citation.inst is None and citation.artigo is not None:
        later = ctx.instrument_later_in_sentence(citation, unit)
        if later is not None:
            return f"an instrument named later in the sentence ('{later.inst['text']}') may govern it"
        _, hi = ctx.sentence_of(citation.start, unit)
        for other in ctx.citations[index + 1 :]:
            if other.start >= hi:
                break
            if other.tail:
                # "o § 2.º do artigo 255.º, o § único do artigo 259.º e o artigo 268.º do
                # Regulamento Consular" (Código do Notariado, art. 206.º)
                return f"'{other.tail}', which a later citation in the sentence belongs to, may govern it"
    return ""


def _acts_numbered(corpus: Corpus, info: dict) -> list[dict]:
    """The ingested instruments that an act citation ("Lei n.º 7/2009") can mean."""
    candidates = [inst for inst in corpus.by_number.get((info["type"], info["number"]), []) if _act_number(inst["numero"])[1] == info.get("region", "")]
    if info["year"] is not None:
        return [inst for inst in candidates if inst["ano"] == info["year"]]
    # Without a year only an act numbered without one can be meant ("Decreto-Lei n.º 47344").
    return [inst for inst in candidates if "/" not in inst["numero"]]


def _instrument_by_number(corpus: Corpus, info: dict) -> dict:
    key = (info["type"], info["number"])
    candidates = _acts_numbered(corpus, info)
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        raise _Stop(M.AMBIGUOUS, "several instruments carry this number", ref_type="external")
    in_catalog = [row for row in corpus.catalog.get(key, []) if info["year"] is None or row["ano"] == info["year"]]
    note = "act not in the corpus"
    if in_catalog:
        note += f"; DRE consolidates it as {in_catalog[0]['tipo']}/{in_catalog[0]['key']}"
    raise _Stop(M.NOT_INGESTED, note, ref_type="external")


def _relative_article(ctx: ArticleContext, token: Token, citation: Citation) -> str:
    article = ctx.article
    if token.which == "presente":
        return article["id"]
    if token.which == "anafora":
        raise _Stop(M.AMBIGUOUS, "refers back to an article named elsewhere ('mesmo/referido artigo')", ref_type="relative")
    if token.plural:
        raise _Stop(M.UNSUPPORTED, "open set of articles ('artigos anteriores/seguintes')", ref_type="relative")
    key, position = ctx.corpus.article_pos[article["id"]]
    neighbour = position - 1 if token.which == "anterior" else position + 1
    ids = ctx.corpus.articles[key]
    if not 0 <= neighbour < len(ids):
        if article["id"] in ctx.corpus.repeating:
            raise _Stop(M.AMBIGUOUS, f"no artigo {token.which}, but the article repeats its own numbering: it carries the wording of other provisions", ref_type="relative")
        raise _Stop(M.TARGET_MISSING, f"there is no artigo {token.which} to artigo {article['designation']}", ref_type="relative")
    return ids[neighbour]


def _relative_unit(ctx: ArticleContext, corpus: Corpus, token: Token, here: Unit | None, kind: str, own_article: bool) -> str:
    """Target of "número anterior", "alínea seguinte", "presente número"."""
    label = "número" if kind == "numero" else "alínea"
    if token.plural:
        raise _Stop(M.UNSUPPORTED, f"open set ('{label}s {token.which}es')", ref_type="relative")
    if token.which == "anafora":
        raise _Stop(M.AMBIGUOUS, f"refers back to a {label} named elsewhere", ref_type="relative")
    if not own_article:
        raise _Stop(M.AMBIGUOUS, f"relative {label} of another article", ref_type="relative")
    if here is None:
        # Either a drafting slip or an article whose numbering the splitter did not
        # recognise: not certain enough for "high".
        raise _Stop(M.TARGET_MISSING, f"'{label} {token.which}' used outside any {label}", ref_type="relative", target_id=ctx.article["id"], confidence="medium")
    if token.which == "presente":
        return here.id
    siblings = here.parent.children if here.parent is not None else ctx.units
    siblings = [s for s in siblings if s.kind == kind]
    position = next(i for i, s in enumerate(siblings) if s.id == here.id)
    neighbour = position - 1 if token.which == "anterior" else position + 1
    if not 0 <= neighbour < len(siblings):
        if not ctx.article["structure_ok"] or ctx.article["id"] in corpus.repeating:
            raise _Stop(M.UNVERIFIABLE, f"no {label} {token.which}, but the article could not be split reliably", target_id=ctx.article["id"])
        raise _Stop(M.TARGET_MISSING, f"{label} {here.designation} has no {label} {token.which}", ref_type="relative", target_id=ctx.article["id"])
    return siblings[neighbour].id


def extract_and_resolve(*, log=print) -> dict:
    conn = connect(paths.DB_PATH)
    corpus = Corpus(conn)
    rows = []
    stats: Counter = Counter()
    for (inst_id, _body), article_ids in sorted(corpus.articles.items()):
        for article_id in article_ids:
            article = corpus.prov[article_id]
            principal = article["body"] == corpus.instruments[inst_id]["principal_body"]
            scope = "principal" if principal else "other_body"
            try:
                ctx = ArticleContext(corpus, article)
                resolved = [(index, citation, resolve_citation(ctx, index)) for index, citation in enumerate(ctx.citations)]
            except Exception as exc:  # a parser bug must not hide as "no references"
                stats["parser_error"] += 1
                rows.append(_row(article, None, 0, 0, (article["text"] or "")[:80], Target(M.PARSER_ERROR, "none", "low", "unknown", note=repr(exc)), False, scope))
                continue
            quoted = _quoted_spans(ctx.text)
            for _index, citation, targets in resolved:
                unit = ctx.unit_at(citation.start)
                quote = ctx.text[citation.start : citation.end]
                if any(lo <= citation.start < hi for lo, hi in quoted):
                    # Inside «...» the article quotes the wording of another provision
                    # (typically the new text of an amended article). Those citations
                    # belong to the quoted provision, not to this one.
                    targets = [(Target(M.UNSUPPORTED, "none", "low", "unknown", note="inside quoted text («...»)"), False)]
                for target, is_range_end in targets:
                    rows.append(_row(article, unit, citation.start, citation.end, quote, target, is_range_end, scope))
                    stats[target.status] += 1
    # A stable id per reference: citing unit, position, which target of the citation.
    ordinals: Counter = Counter()
    keyed = []
    for row in rows:
        position = (row[0], row[4], row[5])
        ordinals[position] += 1
        keyed.append((reference_uid(row[0], row[4], row[5], ordinals[position], row[8:15]), *row))
    rows = keyed
    with conn:
        conn.execute("DELETE FROM finding")
        conn.execute("DELETE FROM reference")
        conn.executemany(
            "INSERT INTO reference (uid, source_id, source_article_id, source_scope, quote, start, end, ref_type, is_range_end,"
            " target_instrument, target_instrument_text, target_body, target_article, target_numero, target_alinea,"
            " target_sub, target_sub_kind, target_id, method, status, confidence, note)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
    log(f"references: {len(rows)} from {sum(len(v) for v in corpus.articles.values())} articles")
    for status, count in stats.most_common():
        log(f"  {status:24} {count}")
    conn.close()
    return dict(stats)


def reference_uid(source_id: str, start: int, end: int, ordinal: int, target: tuple) -> str:
    """Ten hex digits. ``target`` is (instrument, instrument text, body, article,
    número, alínea, sub): the id changes when the reading of the citation changes."""
    basis = "|".join(str(part) for part in (source_id, start, end, ordinal, *target))
    return hashlib.sha256(basis.encode()).hexdigest()[:10]


# A line that is nothing but an article heading, inside the text of an article: from
# there on the article gives the wording of other provisions without «». ("... a prestação
# de caução.\nArtigo 1489.º\nOposição ao contrato de subordinação\nO disposto no artigo
# anterior ...", Decreto-Lei n.º 329-A/95, art. 1.º.)
_EMBEDDED_HEADING = re.compile(r"^[ \t]*Artigo\s+\d{1,4}\s?\.?\s?[ºo°](?:\s*-\s*[A-Z]{1,3})?[ \t]*\.?[ \t]*$", re.MULTILINE)


def _quoted_spans(text: str) -> list[tuple[int, int]]:
    embedded = _EMBEDDED_HEADING.search(text)
    if embedded:
        return [*_quoted_spans(text[: embedded.start()]), (embedded.start(), len(text))]
    spans, depth, opened = [], 0, 0
    for match in re.finditer("[«»]", text):
        if match.group(0) == "«":
            if depth == 0:
                opened = match.start()
            depth += 1
        elif depth:
            depth -= 1
            if depth == 0:
                spans.append((opened, match.end()))
    if depth:  # never closed: the quotation runs to the end of the article
        spans.append((opened, len(text)))
    return spans


def _row(article, unit: Unit | None, start: int, end: int, quote: str, target: Target, is_range_end: bool, scope: str) -> tuple:
    return (
        unit.id if unit is not None else article["id"], article["id"], scope, quote, start, end, target.ref_type,
        int(is_range_end), target.instrument, target.instrument_text, target.body, target.article, target.numero,
        target.alinea, target.sub, target.sub_kind, target.target_id, target.method, target.status,
        target.confidence, target.note,
    )  # fmt: skip


