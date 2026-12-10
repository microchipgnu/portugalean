"""Structure and reference parsers, on sentences taken from the codes."""

import unittest

from ptlaw.ingestion.normalize import article_designation, parse_amendment
from ptlaw.parsers.references import build_citations, tokenize
from ptlaw.parsers.structure import parse_article

# Código do Trabalho, artigo 463.º (Lei n.º 7/2009).
CT_463 = (
    "1 - O número máximo de delegados sindicais que beneficiam do regime de protecção previsto neste Código é determinado da seguinte forma: \n"
    "a) Em empresa com menos de 50 trabalhadores sindicalizados, um; \n"
    "b) Em empresa com 50 a 99 trabalhadores sindicalizados, dois; \n"
    "c) Em empresa com 100 a 199 trabalhadores sindicalizados, três; \n"
    "d) Em empresa com 200 a 499 trabalhadores sindicalizados, seis; \n"
    "e) Em empresa com 500 ou mais trabalhadores sindicalizados, o número resultante da seguinte fórmula: \n"
    "6 + [(n - 500): 200] \n"
    "2 - Para efeito da alínea e) do número anterior, n é o número de trabalhadores sindicalizados. \n"
    "3 - O resultado apurado nos termos da alínea e) do número anterior é arredondado para a unidade imediatamente superior.\n"
)
# Código Civil, artigo 2192.º, as amended by Lei n.º 49/2018.
CC_2192 = (
    "1 - É nula a disposição feita por maior acompanhado a favor de acompanhante ou administrador legal de bens do disponente, ainda que estejam aprovadas as respetivas contas.\n"
    "2 - É, porém, válida a disposição a favor das mesmas pessoas, quando se trate de descendentes, ascendentes, colaterais até ao terceiro grau, cônjuge do testador ou pessoa com quem este viva em união de facto.\n"
    "3 - (Revogado.)\n"
)


def shape(citation) -> dict:
    out = {}
    for level in ("artigo", "numero", "alinea", "sub"):
        token = getattr(citation, level)
        if token is not None:
            out[level] = f"rel:{token.which}" if token.kind == "rel" else [item.value for item in token.items]
    return out


def cite(text: str) -> list[dict]:
    return [shape(citation) for citation in build_citations(text, tokenize(text))]


class Structure(unittest.TestCase):
    def test_numeros_and_alineas(self):
        structure = parse_article(CT_463)
        self.assertTrue(structure.reliable, structure.anomalies)
        self.assertEqual([unit.designation for unit in structure.units], ["1", "2", "3"])
        self.assertEqual([child.designation for child in structure.units[0].children], ["a", "b", "c", "d", "e"])
        self.assertEqual(structure.units[1].children, [])

    def test_units_are_slices_of_the_article(self):
        structure = parse_article(CT_463)
        second = structure.units[1]
        self.assertTrue(CT_463[second.start : second.end].startswith("2 - Para efeito da alínea e)"))
        alinea_e = structure.units[0].children[-1]
        # The formula on its own line belongs to alínea e), not to a new unit.
        self.assertIn("6 + [(n - 500): 200]", CT_463[alinea_e.start : alinea_e.end])

    def test_repealed_numero(self):
        structure = parse_article(CC_2192)
        self.assertEqual([(unit.designation, unit.revoked) for unit in structure.units], [("1", False), ("2", False), ("3", True)])

    def test_article_without_numeros(self):
        structure = parse_article("É vedado ao tutor:\na) Dispor a título gratuito dos bens do menor;\nb) Tomar de arrendamento bens do menor;\n")
        self.assertEqual([(unit.kind, unit.designation) for unit in structure.units], [("alinea", "a"), ("alinea", "b")])


class Citations(unittest.TestCase):
    def test_ascending_chain(self):
        self.assertEqual(cite("nos termos do disposto no n.º 3 do artigo 364.º, devendo o recorrente"), [{"artigo": ["364"], "numero": ["3"]}])

    def test_relative_numero(self):
        self.assertEqual(cite("O resultado apurado nos termos da alínea e) do número anterior é arredondado"), [{"numero": "rel:anterior", "alinea": ["e"]}])

    def test_two_chains_in_one_sentence(self):
        found = cite("aplica-se o disposto na alínea m) do n.º 1 do artigo 3.º e no artigo 498.º")
        self.assertEqual(found, [{"artigo": ["3"], "numero": ["1"], "alinea": ["m"]}, {"artigo": ["498"]}])

    def test_suffixed_article(self):
        self.assertEqual(cite("ao abrigo do estabelecido no n.º 2 do artigo 28.º-A, consideram-se")[0]["artigo"], ["28-A"])

    def test_list_and_range_of_alineas(self):
        found = cite("isentas ao abrigo das alíneas a) a j), p) e q) do n.º 1 do artigo 14.º")[0]
        self.assertEqual((found["artigo"], found["numero"]), (["14"], ["1"]))
        self.assertEqual([found["alinea"][0], found["alinea"][-2], found["alinea"][-1]], ["a", "p", "q"])
        self.assertIn("j", found["alinea"])

    def test_number_list_stops_at_an_article(self):
        # "n.os 2 e 3, e 136.º": 136.º is an article, not a third número.
        found = cite("o disposto nos artigos 133.º, n.os 2 e 3, e 136.º")
        self.assertNotIn("136", [value for citation in found for value in citation.get("numero", [])])

    def test_shared_head(self):
        citations = build_citations(text := "nos termos da alínea e) do n.º 2 e do n.º 3 do artigo 1097.º", tokenize(text))
        self.assertEqual([shape(c) for c in citations], [{"numero": ["2"], "alinea": ["e"]}, {"artigo": ["1097"], "numero": ["3"]}])
        self.assertTrue(citations[0].shares_head_with_next)

    def test_offsets_give_back_the_exact_words(self):
        text = "É correspondentemente aplicável o disposto no n.º 4 do artigo 256.º"
        citation = build_citations(text, tokenize(text))[0]
        self.assertEqual(text[citation.start : citation.end], "n.º 4 do artigo 256.º")


class Normalizer(unittest.TestCase):
    def test_article_designation(self):
        self.assertEqual(article_designation("Artigo 1422.º-B"), "1422-B")
        self.assertEqual(article_designation("Artigo 10.º"), "10")
        self.assertEqual(article_designation("Artigo único"), "unico")
        self.assertIsNone(article_designation("Disposições finais"))

    def test_amendment_note(self):
        note = "Alterado pelo/a Artigo 2.º do/a [L]Lei n.º 49/2018  - Diário da República n.º 156/2018, Série I de 2018-08-14[/L], em vigor a partir de 2019-02-10"
        parsed = parse_amendment(note)
        self.assertEqual((parsed["action"], parsed["amending_article"], parsed["effective_date"]), ("alterado", "Artigo 2.º", "2019-02-10"))
        self.assertTrue(parsed["amending_title"].startswith("Lei n.º 49/2018"))
        self.assertEqual(parsed["raw"], note)

    def test_unknown_note_is_kept_not_guessed(self):
        self.assertEqual(parse_amendment("Ver nota do editor"), {"action": "other", "raw": "Ver nota do editor"})


if __name__ == "__main__":
    unittest.main()
