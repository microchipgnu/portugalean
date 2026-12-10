"""The initial corpus: nine instruments, addressed by their DRE consolidated keys.

Every key was resolved against DRE on 2026-12-10 (docs/research.md). The names in
``aliases`` are how other legal texts cite the instrument; they drive the
reference resolver. Matching is accent- and case-insensitive.

``code_names`` cite the *code* (the body approved by the diploma, usually an annex);
``diploma_names`` are generated from type/number and cite the approving diploma
itself. The distinction matters: "artigo 2.º do Código Civil" and "artigo 2.º do
Decreto-Lei n.º 47344" are different provisions of the same DRE record.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CorpusEntry:
    slug: str
    tipo: str  # DRE URL segment: /dr/legislacao-consolidada/<tipo>/<key>
    key: str
    name: str
    code_names: tuple[str, ...]

    @property
    def url(self) -> str:
        return f"https://diariodarepublica.pt/dr/legislacao-consolidada/{self.tipo}/{self.key}"


CORPUS: tuple[CorpusEntry, ...] = (
    CorpusEntry(
        "crp", "decreto-aprovacao-constituicao", "1976-34520775",
        "Constituição da República Portuguesa",
        ("Constituição da República Portuguesa", "Constituição da República", "Constituição", "CRP"),
    ),
    CorpusEntry(
        "cc", "decreto-lei", "1966-34509075", "Código Civil",
        ("Código Civil", "CC"),
    ),
    CorpusEntry(
        "cp", "decreto-lei", "1995-34437675", "Código Penal",
        ("Código Penal", "CP"),
    ),
    CorpusEntry(
        "ct", "lei", "2009-34546475", "Código do Trabalho",
        ("Código do Trabalho", "CT"),
    ),
    CorpusEntry(
        "cpc", "lei", "2013-34580575", "Código de Processo Civil",
        ("Código de Processo Civil", "Código do Processo Civil", "CPC"),
    ),
    CorpusEntry(
        "cpp", "decreto-lei", "1987-34570075", "Código de Processo Penal",
        ("Código de Processo Penal", "Código do Processo Penal", "CPP"),
    ),
    CorpusEntry(
        "cirs", "lei", "2014-70048167", "Código do IRS",
        (
            "Código do Imposto sobre o Rendimento das Pessoas Singulares",
            "Código do IRS",
            "CIRS",
        ),
    ),
    CorpusEntry(
        "circ", "lei", "2014-64205634", "Código do IRC",
        (
            "Código do Imposto sobre o Rendimento das Pessoas Coletivas",
            "Código do Imposto sobre o Rendimento das Pessoas Colectivas",
            "Código do IRC",
            "CIRC",
        ),
    ),
    CorpusEntry(
        "civa", "decreto-lei", "2008-34500675", "Código do IVA",
        (
            "Código do Imposto sobre o Valor Acrescentado",
            "Código do IVA",
            "CIVA",
        ),
    ),
)  # fmt: skip

BY_SLUG = {entry.slug: entry for entry in CORPUS}

# A reference written before the target was last renumbered cannot be checked
# against today's article numbers. By default that date is the publication date of
# the diploma DRE consolidates (for a republished code, the republication). The
# Constitution is one record since 1976 but was renumbered by its revisions, last
# by Lei Constitucional n.º 1/97 of 20 September 1997 (196 of its 296 articles
# carry that version date in DRE's data); later revisions kept the numbering.
NUMBERING_SINCE = {"crp": "1997-09-20"}
